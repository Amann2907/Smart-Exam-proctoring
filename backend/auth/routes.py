import secrets
from flask import current_app, jsonify, redirect, request
from flask_jwt_extended import create_access_token, create_refresh_token, jwt_required
from sqlalchemy import or_
from models import db, Admin, College, CollegeIntegration, Faculty, Student
from security import (
    create_signed_token,
    decrypt_secret_dict,
    get_auth_context,
    normalize_role,
    record_audit_log,
    verify_signed_token,
)
from erp.oidc_service import (
    build_authorization_url,
    exchange_code_and_verify_id_token,
    fetch_oidc_discovery,
    generate_pkce_pair,
)
from . import auth_bp


def _issue_tokens_for_faculty(fac: Faculty) -> dict:
    claims = {
        'role': normalize_role(fac.role),
        'college_id': fac.college_id,
        'email': fac.email,
        'user_type': 'faculty',
    }
    access_token = create_access_token(identity=str(fac.id), additional_claims=claims)
    refresh_token = create_refresh_token(identity=str(fac.id), additional_claims=claims)
    college = College.query.get(fac.college_id) if fac.college_id else None
    user_dict = fac.to_dict()
    user_dict['college_name'] = college.name if college else 'Platform Global'
    user_dict['college_code'] = college.code if college else None
    return {
        'token': access_token,
        'refresh_token': refresh_token,
        'role': normalize_role(fac.role),
        'user_type': 'faculty',
        'user': user_dict,
    }


def _issue_tokens_for_student(student: Student) -> dict:
    claims = {
        'role': 'student',
        'college_id': student.college_id,
        'email': student.email,
        'user_type': 'student',
    }
    access_token = create_access_token(identity=str(student.id), additional_claims=claims)
    refresh_token = create_refresh_token(identity=str(student.id), additional_claims=claims)
    college = College.query.get(student.college_id) if student.college_id else None
    user_dict = student.to_dict()
    user_dict['college_name'] = college.name if college else None
    user_dict['college_code'] = college.code if college else None
    return {
        'token': access_token,
        'refresh_token': refresh_token,
        'role': 'student',
        'user_type': 'student',
        'user': user_dict,
    }


@auth_bp.route('/colleges', methods=['GET'])
def list_public_colleges():
    """Public list of active institutions for college-based student & staff login."""
    colleges = College.query.filter_by(status='active').order_by(College.name.asc()).all()
    payload = []
    for c in colleges:
        oidc = CollegeIntegration.query.filter_by(
            college_id=c.id, is_active=True
        ).filter(CollegeIntegration.oidc_issuer.isnot(None)).first()
        item = c.to_dict()
        item['sso_enabled'] = bool(oidc and oidc.oidc_issuer and oidc.oidc_client_id)
        payload.append(item)
    return jsonify(payload), 200


@auth_bp.route('/register', methods=['POST'])
def register():
    """
    Public registration is strictly limited to student accounts.
    Staff roles (super_admin, college_admin, exam_controller, faculty)
    cannot self-register and must be provisioned by an administrator.
    """
    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    requested_role = normalize_role(data.get('role', 'student'))
    college_code = (data.get('college_code') or 'DEFAULT').strip().upper()
    roll_number = (data.get('roll_number') or '').strip() or None

    if requested_role != 'student':
        return jsonify({
            'msg': 'Self-registration is restricted to students. Contact your College Admin for staff access.'
        }), 403

    if not name or not email or not password:
        return jsonify({'msg': 'Missing required fields (name, email, password)'}), 400

    if len(password) < 6:
        return jsonify({'msg': 'Password must be at least 6 characters long'}), 400

    college = College.query.filter_by(code=college_code, status='active').first()
    if not college:
        college = College.query.filter_by(status='active').first()
    if not college:
        return jsonify({'msg': 'No active institution configured'}), 400

    if Student.query.filter_by(email=email).first():
        return jsonify({'msg': 'Email already exists'}), 400

    if roll_number and Student.query.filter_by(college_id=college.id, roll_number=roll_number).first():
        return jsonify({'msg': 'Roll number already registered in this college'}), 400

    student = Student(
        college_id=college.id,
        name=name,
        email=email,
        roll_number=roll_number,
        auth_provider='local',
        status='active',
    )
    student.set_password(password)
    db.session.add(student)
    db.session.flush()

    record_audit_log(
        db.session,
        {'user_id': student.id, 'role': 'student', 'college_id': college.id},
        'Student registered via portal',
        entity_type='student',
        entity_id=student.id,
    )
    db.session.commit()

    return jsonify({'msg': 'Student registered successfully', 'user': student.to_dict()}), 201


@auth_bp.route('/login', methods=['POST'])
def login():
    """
    Supports:
    - College-scoped student authentication via email OR roll_number + college_code
    - Staff authentication (super_admin, college_admin, exam_controller, faculty)
    - Legacy email/password compatibility
    """
    data = request.get_json() or {}
    identifier = (data.get('identifier') or data.get('email') or '').strip()
    password = data.get('password') or ''
    college_code = (data.get('college_code') or '').strip().upper()

    if not identifier or not password:
        return jsonify({'msg': 'Missing email/roll number or password'}), 400

    ident_lower = identifier.lower()
    college = None
    if college_code:
        college = College.query.filter_by(code=college_code).first()
        if not college:
            return jsonify({'msg': f'Unknown institution code: {college_code}'}), 404
        if college.status != 'active':
            return jsonify({'msg': 'This institution is currently suspended'}), 403

    # 1. Check Faculty / Staff (super_admin can log in with or without college_code)
    fac_query = Faculty.query.filter_by(email=ident_lower)
    fac = fac_query.first()
    if fac and fac.check_password(password):
        if fac.status != 'active':
            return jsonify({'msg': 'Staff account is suspended'}), 403
        if college and fac.role != 'super_admin' and fac.college_id != college.id:
            return jsonify({'msg': 'Account does not belong to the selected college'}), 403
        payload = _issue_tokens_for_faculty(fac)
        record_audit_log(
            db.session,
            {'user_id': fac.id, 'role': normalize_role(fac.role), 'college_id': fac.college_id},
            'Staff login successful',
            entity_type='faculty',
            entity_id=fac.id,
        )
        db.session.commit()
        return jsonify(payload), 200

    # 2. Check Students (by email, roll_number, or registration_no, scoped to college if selected)
    stu_query = Student.query.filter(
        or_(
            Student.email == ident_lower,
            Student.roll_number == identifier,
            Student.registration_no == identifier,
        )
    )
    if college:
        stu_query = stu_query.filter(Student.college_id == college.id)

    student = stu_query.first()
    if student and student.check_password(password):
        if student.status == 'suspended':
            return jsonify({'msg': 'This student account has been suspended'}), 403
        payload = _issue_tokens_for_student(student)
        record_audit_log(
            db.session,
            {'user_id': student.id, 'role': 'student', 'college_id': student.college_id},
            'Student login successful',
            entity_type='student',
            entity_id=student.id,
        )
        db.session.commit()
        return jsonify(payload), 200

    # 3. Fallback check against legacy Admin table if not yet synced to Faculty
    legacy_admin = Admin.query.filter_by(email=ident_lower).first()
    if legacy_admin and legacy_admin.check_password(password):
        mapped_role = 'super_admin' if legacy_admin.role == 'superadmin' else 'faculty'
        claims = {
            'role': mapped_role,
            'college_id': None if mapped_role == 'super_admin' else 1,
            'email': legacy_admin.email,
            'user_type': 'faculty',
        }
        token = create_access_token(identity=str(legacy_admin.id), additional_claims=claims)
        return jsonify({
            'token': token,
            'role': mapped_role,
            'user_type': 'faculty',
            'user': {**legacy_admin.to_dict(), 'role': mapped_role},
        }), 200

    return jsonify({'msg': 'Invalid credentials'}), 401


@auth_bp.route('/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh_token():
    ctx = get_auth_context()
    if ctx['user_type'] == 'student':
        student = Student.query.get_or_404(ctx['user_id'])
        return jsonify(_issue_tokens_for_student(student)), 200
    fac = Faculty.query.get_or_404(ctx['user_id'])
    return jsonify(_issue_tokens_for_faculty(fac)), 200


@auth_bp.route('/change-password', methods=['POST'])
@jwt_required()
def change_password():
    ctx = get_auth_context()
    data = request.get_json() or {}
    old_pw = data.get('old_password') or ''
    new_pw = data.get('new_password') or ''

    if len(new_pw) < 6:
        return jsonify({'msg': 'New password must be at least 6 characters'}), 400

    user = Student.query.get(ctx['user_id']) if ctx['user_type'] == 'student' else Faculty.query.get(ctx['user_id'])
    if not user:
        return jsonify({'msg': 'User not found'}), 404
    if not user.check_password(old_pw):
        return jsonify({'msg': 'Current password is incorrect'}), 401

    user.set_password(new_pw)
    record_audit_log(db.session, ctx, 'Password changed', entity_type=ctx['user_type'], entity_id=user.id)
    db.session.commit()
    return jsonify({'msg': 'Password updated successfully'}), 200


@auth_bp.route('/forgot-password', methods=['POST'])
def forgot_password():
    data = request.get_json() or {}
    email = (data.get('email') or '').strip().lower()
    if not email:
        return jsonify({'msg': 'Email is required'}), 400
    return jsonify({
        'msg': 'If the institutional account exists, password recovery instructions have been queued.'
    }), 200


@auth_bp.route('/me', methods=['GET'])
@jwt_required()
def me():
    ctx = get_auth_context()
    if ctx['user_type'] == 'student':
        user = Student.query.get(ctx['user_id'])
        if not user:
            return jsonify({'msg': 'User not found'}), 404
        data = user.to_dict()
        college = College.query.get(user.college_id) if user.college_id else None
        data['college_name'] = college.name if college else None
        return jsonify({'user': data, 'role': 'student', 'user_type': 'student'}), 200

    user = Faculty.query.get(ctx['user_id']) or Admin.query.get(ctx['user_id'])
    if not user:
        return jsonify({'msg': 'User not found'}), 404
    data = user.to_dict()
    return jsonify({'user': data, 'role': ctx['role'], 'user_type': 'faculty'}), 200


# ==============================================================================
# OAUTH 2.0 / OPENID CONNECT (OIDC) INSTITUTIONAL SSO
# ==============================================================================

@auth_bp.route('/sso/<string:college_code>/authorize', methods=['GET'])
def sso_authorize(college_code):
    """Initiate OIDC Authorization Code + PKCE login for a configured college."""
    college = College.query.filter_by(code=college_code.upper(), status='active').first()
    if not college:
        return jsonify({'msg': 'Active college not found'}), 404

    integration = CollegeIntegration.query.filter_by(
        college_id=college.id, is_active=True
    ).filter(CollegeIntegration.oidc_issuer.isnot(None)).first()
    if not integration or not integration.oidc_issuer or not integration.oidc_client_id:
        return jsonify({'msg': 'OIDC SSO is not configured for this institution'}), 400

    discovery = fetch_oidc_discovery(integration.oidc_issuer)
    verifier, challenge = generate_pkce_pair()
    nonce = secrets.token_urlsafe(16)
    state_token = create_signed_token({
        'college_id': college.id,
        'integration_id': integration.id,
        'verifier': verifier,
        'nonce': nonce,
    }, salt='oidc-state')

    redirect_uri = f"{current_app.config['BACKEND_PUBLIC_URL']}/api/auth/sso/callback"
    auth_url = build_authorization_url(
        discovery,
        client_id=integration.oidc_client_id,
        redirect_uri=redirect_uri,
        state=state_token,
        nonce=nonce,
        code_challenge=challenge,
    )
    if request.args.get('format') == 'json':
        return jsonify({'authorize_url': auth_url}), 200
    return redirect(auth_url)


@auth_bp.route('/sso/callback', methods=['GET'])
def sso_callback():
    """Handle OIDC provider callback, verify ID Token, and redirect to frontend with one-time exchange ticket."""
    code = request.args.get('code')
    state_raw = request.args.get('state')
    if not code or not state_raw:
        return jsonify({'msg': 'Missing authorization code or state'}), 400

    state_data = verify_signed_token(state_raw, salt='oidc-state', max_age=600)
    if not state_data:
        return jsonify({'msg': 'Invalid or expired SSO state'}), 400

    integration = CollegeIntegration.query.get_or_404(state_data['integration_id'])
    creds = decrypt_secret_dict(integration.encrypted_credentials or '')
    discovery = fetch_oidc_discovery(integration.oidc_issuer)
    redirect_uri = f"{current_app.config['BACKEND_PUBLIC_URL']}/api/auth/sso/callback"

    claims = exchange_code_and_verify_id_token(
        discovery=discovery,
        client_id=integration.oidc_client_id,
        client_secret=creds.get('oidc_client_secret'),
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=state_data['verifier'],
        expected_nonce=state_data['nonce'],
    )

    email = (claims.get('email') or claims.get('preferred_username') or '').strip().lower()
    if not email:
        return jsonify({'msg': 'OIDC token missing email claim'}), 400

    # Match Faculty or Student in this college
    fac = Faculty.query.filter_by(college_id=integration.college_id, email=email).first()
    if fac:
        ticket = create_signed_token({'user_type': 'faculty', 'user_id': fac.id}, salt='sso-exchange')
    else:
        student = Student.query.filter_by(college_id=integration.college_id, email=email).first()
        if not student:
            # JIT provision student if enabled in field_mapping.sso_jit_provision
            if not integration.field_mapping.get('sso_jit_provision'):
                return jsonify({'msg': 'Account not provisioned in AegisProctor. Contact College Admin.'}), 403
            student = Student(
                college_id=integration.college_id,
                name=claims.get('name') or email.split('@')[0],
                email=email,
                roll_number=claims.get('roll_number'),
                external_erp_id=claims.get('sub'),
                auth_provider='oidc',
                status='active',
            )
            student.set_password(secrets.token_urlsafe(24))
            db.session.add(student)
            db.session.commit()
        ticket = create_signed_token({'user_type': 'student', 'user_id': student.id}, salt='sso-exchange')

    frontend_url = current_app.config['FRONTEND_URL']
    return redirect(f"{frontend_url}/sso-callback?ticket={ticket}")


@auth_bp.route('/sso/exchange', methods=['POST'])
def sso_exchange():
    """Exchange one-time signed SSO ticket for AegisProctor JWT tokens."""
    data = request.get_json() or {}
    ticket = data.get('ticket')
    payload = verify_signed_token(ticket or '', salt='sso-exchange', max_age=120)
    if not payload:
        return jsonify({'msg': 'Invalid or expired SSO ticket'}), 401

    if payload['user_type'] == 'faculty':
        fac = Faculty.query.get_or_404(payload['user_id'])
        return jsonify(_issue_tokens_for_faculty(fac)), 200

    student = Student.query.get_or_404(payload['user_id'])
    return jsonify(_issue_tokens_for_student(student)), 200
