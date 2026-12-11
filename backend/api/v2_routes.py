"""AegisProctor 2.0 API Blueprint (/api/v2)."""

import base64
import csv
import hashlib
import hmac
import io
import json
import os
import urllib.parse
from datetime import datetime, timedelta

from flask import Blueprint, Response, current_app, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func

from ai.detector import get_detector
from erp.csv_adapter import CSV_TEMPLATES, parse_tabular_bytes
from erp.rest_adapter import RESTERPAdapter
from erp.sync_service import run_csv_import, run_erp_sync
from models import (
    Answer,
    AuditLog,
    College,
    CollegeIntegration,
    Course,
    Department,
    EvidenceReference,
    Exam,
    ExamAssignment,
    ExamAttempt,
    Examination,
    ExamPolicy,
    Faculty,
    FacultyReview,
    Question,
    Student,
    SynchronizationLog,
    db,
    ViolationEvent,
    PracticeSubject,
    PracticeQuestion,
    PracticeAttempt,
)
from seb.service import (
    build_seb_config_dict,
    build_sebs_launch_url,
    compute_seb_config_key,
    detect_client_os,
    render_seb_plist_bytes,
    verify_seb_request,
)
from security import (
    create_signed_token,
    decrypt_secret_dict,
    encrypt_secret_dict,
    get_auth_context,
    normalize_role,
    record_audit_log,
    require_roles,
    resolve_college_scope,
    verify_signed_token,
)
from storage.evidence_storage import EvidenceStorageService

v2_bp = Blueprint('v2', __name__)


def _get_detector_instance():
    return get_detector(
        enable_yolo=current_app.config.get('ENABLE_YOLO', True),
        enable_mediapipe=current_app.config.get('ENABLE_MEDIAPIPE', True),
    )


def _sync_policy_seb_key(exam: Examination, policy: ExamPolicy):
    """Build canonical SEB config dict and update policy.seb_config_key."""
    frontend_url = current_app.config.get('FRONTEND_URL', 'http://localhost:5173')
    backend_url = current_app.config.get('BACKEND_PUBLIC_URL', 'http://localhost:5001')
    start_url = f"{frontend_url}/seb/launch/{exam.id}"
    quit_url = policy.seb_quit_url or f"{frontend_url}/seb/exit/{exam.id}"
    policy.seb_quit_url = quit_url

    allowed_domains = [
        urllib.parse.urlparse(frontend_url).netloc,
        urllib.parse.urlparse(backend_url).netloc,
    ]
    seb_dict = build_seb_config_dict(
        exam_id=exam.id,
        exam_title=exam.title,
        start_url=start_url,
        quit_url=quit_url,
        allowed_domains=allowed_domains,
        allow_webcam=policy.require_webcam,
    )
    policy.seb_config_key = compute_seb_config_key(seb_dict)
    return seb_dict


# ==============================================================================
# HEALTH CHECK
# ==============================================================================

@v2_bp.route('/health', methods=['GET'])
def v2_health():
    return jsonify({'status': 'healthy', 'version': '2.0', 'time': datetime.utcnow().isoformat()}), 200


# ==============================================================================
# COLLEGES, DEPARTMENTS, COURSES, FACULTY & STUDENTS (Super Admin / College Admin)
# ==============================================================================

@v2_bp.route('/colleges', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def list_colleges():
    ctx = get_auth_context()
    if ctx['role'] == 'super_admin':
        colleges = College.query.order_by(College.name.asc()).all()
    else:
        colleges = College.query.filter_by(id=ctx['college_id']).all()
    return jsonify([c.to_dict() for c in colleges]), 200


@v2_bp.route('/colleges', methods=['POST'])
@require_roles('super_admin')
def create_college():
    ctx = get_auth_context()
    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    code = (data.get('code') or '').strip().upper()
    if not name or not code:
        return jsonify({'msg': 'College name and code are required'}), 400
    if College.query.filter_by(code=code).first():
        return jsonify({'msg': 'College code already exists'}), 400

    college = College(
        name=name,
        code=code,
        domain=(data.get('domain') or '').strip().lower() or None,
        timezone=data.get('timezone') or 'UTC',
        status='active',
    )
    db.session.add(college)
    db.session.flush()
    record_audit_log(db.session, ctx, f"Created college {code}", 'college', college.id, college_id=college.id)
    db.session.commit()
    return jsonify(college.to_dict()), 201


@v2_bp.route('/colleges/<int:college_id>', methods=['PUT'])
@require_roles('super_admin', 'college_admin')
def update_college(college_id):
    ctx = get_auth_context()
    if ctx['role'] != 'super_admin' and ctx['college_id'] != college_id:
        return jsonify({'msg': 'Forbidden'}), 403
    college = College.query.get_or_404(college_id)
    data = request.get_json() or {}
    for field in ('name', 'domain', 'timezone', 'logo_url'):
        if field in data:
            setattr(college, field, data[field])
    if 'status' in data and ctx['role'] == 'super_admin' and data['status'] in ('active', 'suspended'):
        college.status = data['status']
    record_audit_log(db.session, ctx, f"Updated college {college.code}", 'college', college.id, college_id=college.id)
    db.session.commit()
    return jsonify(college.to_dict()), 200


@v2_bp.route('/departments', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def list_departments():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = Department.query
    if cid:
        q = q.filter_by(college_id=cid)
    return jsonify([d.to_dict() for d in q.order_by(Department.name.asc()).all()]), 200


@v2_bp.route('/departments', methods=['POST'])
@require_roles('super_admin', 'college_admin')
def create_department():
    ctx = get_auth_context()
    data = request.get_json() or {}
    cid = resolve_college_scope(ctx, data.get('college_id')) or ctx['college_id']
    code = (data.get('code') or '').strip().upper()
    name = (data.get('name') or '').strip()
    if not cid or not code or not name:
        return jsonify({'msg': 'college_id, code, and name are required'}), 400
    if Department.query.filter_by(college_id=cid, code=code).first():
        return jsonify({'msg': 'Department code already exists in this college'}), 400
    dept = Department(college_id=cid, code=code, name=name)
    db.session.add(dept)
    db.session.flush()
    record_audit_log(db.session, ctx, f"Created department {code}", 'department', dept.id, college_id=cid)
    db.session.commit()
    return jsonify(dept.to_dict()), 201


@v2_bp.route('/courses', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def list_courses():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = Course.query
    if cid:
        q = q.filter_by(college_id=cid)
    return jsonify([c.to_dict() for c in q.order_by(Course.code.asc()).all()]), 200


@v2_bp.route('/courses', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def create_course():
    ctx = get_auth_context()
    data = request.get_json() or {}
    cid = resolve_college_scope(ctx, data.get('college_id')) or ctx['college_id']
    code = (data.get('code') or '').strip().upper()
    name = (data.get('name') or '').strip()
    if not cid or not code or not name:
        return jsonify({'msg': 'college_id, code, and name are required'}), 400
    if Course.query.filter_by(college_id=cid, code=code).first():
        return jsonify({'msg': 'Course code already exists in this college'}), 400
    course = Course(
        college_id=cid,
        department_id=data.get('department_id'),
        code=code,
        name=name,
        semester=data.get('semester'),
        credits=int(data.get('credits') or 3),
    )
    db.session.add(course)
    db.session.flush()
    record_audit_log(db.session, ctx, f"Created course {code}", 'course', course.id, college_id=cid)
    db.session.commit()
    return jsonify(course.to_dict()), 201


@v2_bp.route('/faculty', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def list_faculty():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = Faculty.query
    if cid:
        q = q.filter_by(college_id=cid)
    return jsonify([f.to_dict() for f in q.order_by(Faculty.created_at.desc()).all()]), 200


@v2_bp.route('/faculty', methods=['POST'])
@require_roles('super_admin', 'college_admin')
def create_faculty():
    ctx = get_auth_context()
    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    role = normalize_role(data.get('role', 'faculty'))
    cid = resolve_college_scope(ctx, data.get('college_id')) or ctx['college_id']

    if role == 'student':
        return jsonify({'msg': 'Use /students endpoint for student accounts'}), 400
    if role == 'super_admin' and ctx['role'] != 'super_admin':
        return jsonify({'msg': 'Only Super Admin can create Super Admin accounts'}), 403
    if not name or not email or not password:
        return jsonify({'msg': 'name, email, and password are required'}), 400
    if Faculty.query.filter_by(email=email).first():
        return jsonify({'msg': 'Email already exists'}), 400

    fac = Faculty(
        college_id=None if role == 'super_admin' else cid,
        department_id=data.get('department_id'),
        employee_id=data.get('employee_id'),
        name=name,
        email=email,
        role=role,
        status='active',
    )
    fac.set_password(password)
    db.session.add(fac)
    db.session.flush()
    record_audit_log(db.session, ctx, f"Provisioned {role} user {email}", 'faculty', fac.id, college_id=fac.college_id)
    db.session.commit()
    return jsonify(fac.to_dict()), 201


@v2_bp.route('/faculty/<int:faculty_id>/status', methods=['PUT'])
@require_roles('super_admin', 'college_admin')
def update_faculty_status(faculty_id):
    ctx = get_auth_context()
    fac = Faculty.query.get_or_404(faculty_id)
    if ctx['role'] != 'super_admin' and fac.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json() or {}
    status = data.get('status')
    if status not in ('active', 'suspended'):
        return jsonify({'msg': 'Invalid status'}), 400
    fac.status = status
    record_audit_log(db.session, ctx, f"Updated faculty {fac.email} status to {status}", 'faculty', fac.id, college_id=fac.college_id)
    db.session.commit()
    return jsonify(fac.to_dict()), 200


@v2_bp.route('/students', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def list_students():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = Student.query
    if cid:
        q = q.filter_by(college_id=cid)
    dept_id = request.args.get('department_id')
    if dept_id:
        q = q.filter_by(department_id=int(dept_id))
    return jsonify([s.to_dict() for s in q.order_by(Student.created_at.desc()).all()]), 200


@v2_bp.route('/students', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def create_student():
    ctx = get_auth_context()
    data = request.get_json() or {}
    cid = resolve_college_scope(ctx, data.get('college_id')) or ctx['college_id']
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or 'Welcome@123'
    if not cid or not name or not email:
        return jsonify({'msg': 'college_id, name, and email are required'}), 400
    if Student.query.filter_by(email=email).first():
        return jsonify({'msg': 'Email already exists'}), 400

    student = Student(
        college_id=cid,
        department_id=data.get('department_id'),
        roll_number=(data.get('roll_number') or '').strip() or None,
        registration_no=(data.get('registration_no') or '').strip() or None,
        semester=data.get('semester'),
        batch_year=data.get('batch_year'),
        name=name,
        email=email,
        status='active',
    )
    student.set_password(password)
    db.session.add(student)
    db.session.flush()
    record_audit_log(db.session, ctx, f"Provisioned student {email}", 'student', student.id, college_id=cid)
    db.session.commit()
    return jsonify(student.to_dict()), 201


@v2_bp.route('/students/<int:student_id>/status', methods=['PUT'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def update_student_status(student_id):
    ctx = get_auth_context()
    student = Student.query.get_or_404(student_id)
    if ctx['role'] != 'super_admin' and student.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json() or {}
    status = data.get('status')
    if status not in ('active', 'suspended', 'graduated'):
        return jsonify({'msg': 'Invalid status'}), 400
    student.status = status
    record_audit_log(db.session, ctx, f"Updated student {student.email} status to {status}", 'student', student.id, college_id=student.college_id)
    db.session.commit()
    return jsonify(student.to_dict()), 200


# ==============================================================================
# ERP INTEGRATIONS, SYNC LOGS & CSV/EXCEL IMPORTS
# ==============================================================================

@v2_bp.route('/integrations', methods=['GET'])
@require_roles('super_admin', 'college_admin')
def list_integrations():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = CollegeIntegration.query
    if cid:
        q = q.filter_by(college_id=cid)
    return jsonify([i.to_dict() for i in q.all()]), 200


@v2_bp.route('/integrations', methods=['POST'])
@require_roles('super_admin', 'college_admin')
def upsert_integration():
    ctx = get_auth_context()
    data = request.get_json() or {}
    cid = resolve_college_scope(ctx, data.get('college_id')) or ctx['college_id']
    if not cid:
        return jsonify({'msg': 'college_id is required'}), 400

    integration = None
    if data.get('id'):
        integration = CollegeIntegration.query.get_or_404(int(data['id']))
        if ctx['role'] != 'super_admin' and integration.college_id != ctx['college_id']:
            return jsonify({'msg': 'Forbidden'}), 403
    else:
        integration = CollegeIntegration(college_id=cid)
        db.session.add(integration)

    integration.erp_vendor = data.get('erp_vendor') or integration.erp_vendor or 'generic'
    integration.integration_mode = data.get('integration_mode') or integration.integration_mode or 'csv_import'
    integration.base_url = data.get('base_url') or None
    integration.auth_type = data.get('auth_type') or 'bearer'
    integration.oidc_issuer = data.get('oidc_issuer') or None
    integration.oidc_client_id = data.get('oidc_client_id') or None
    integration.sync_schedule_cron = data.get('sync_schedule_cron') or '0 */6 * * *'
    integration.is_active = bool(data.get('is_active', True))
    if 'field_mapping' in data:
        integration.field_mapping = data['field_mapping']
    if data.get('credentials'):
        integration.encrypted_credentials = encrypt_secret_dict(data['credentials'])

    db.session.flush()
    record_audit_log(db.session, ctx, f"Saved ERP integration ({integration.erp_vendor})", 'college_integration', integration.id, college_id=cid)
    db.session.commit()
    return jsonify(integration.to_dict()), 201


@v2_bp.route('/integrations/<int:integration_id>/test', methods=['POST'])
@require_roles('super_admin', 'college_admin')
def test_integration(integration_id):
    ctx = get_auth_context()
    integration = CollegeIntegration.query.get_or_404(integration_id)
    if ctx['role'] != 'super_admin' and integration.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    creds = decrypt_secret_dict(integration.encrypted_credentials or '')
    adapter = RESTERPAdapter(integration, creds)
    return jsonify(adapter.test_connection()), 200


@v2_bp.route('/integrations/<int:integration_id>/sync', methods=['POST'])
@require_roles('super_admin', 'college_admin')
def trigger_integration_sync(integration_id):
    ctx = get_auth_context()
    integration = CollegeIntegration.query.get_or_404(integration_id)
    if ctx['role'] != 'super_admin' and integration.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json(silent=True) or {}
    sync_types = data.get('sync_types')
    logs = run_erp_sync(integration, sync_types=sync_types, triggered_by='manual')
    record_audit_log(db.session, ctx, f"Triggered ERP sync for integration {integration.id}", 'college_integration', integration.id, college_id=integration.college_id)
    db.session.commit()
    return jsonify({'logs': logs}), 200


@v2_bp.route('/sync-logs', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def list_sync_logs():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = SynchronizationLog.query
    if cid:
        q = q.filter_by(college_id=cid)
    logs = q.order_by(SynchronizationLog.started_at.desc()).limit(100).all()
    return jsonify([l.to_dict() for l in logs]), 200


@v2_bp.route('/imports/templates/<string:entity_type>', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def download_csv_template(entity_type):
    template = CSV_TEMPLATES.get(entity_type)
    if not template:
        return jsonify({'msg': 'Unknown template type'}), 404
    return Response(
        template,
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={entity_type}_template.csv'},
    )


@v2_bp.route('/imports/<string:entity_type>', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def import_csv_or_excel(entity_type):
    ctx = get_auth_context()
    if entity_type not in CSV_TEMPLATES:
        return jsonify({'msg': 'Unsupported import entity'}), 400

    cid = resolve_college_scope(ctx, request.form.get('college_id') or (request.json or {}).get('college_id') if request.is_json else request.form.get('college_id'))
    cid = cid or ctx['college_id']
    if not cid:
        return jsonify({'msg': 'college_id is required'}), 400

    dry_run = (request.args.get('dry_run', 'false').lower() == 'true')
    exam_id = request.form.get('exam_id') or request.args.get('exam_id')

    if 'file' in request.files:
        f = request.files['file']
        rows = parse_tabular_bytes(f.read(), f.filename)
    elif request.is_json and isinstance((request.get_json() or {}).get('rows'), list):
        rows = request.get_json()['rows']
    else:
        return jsonify({'msg': 'Upload a .csv/.xlsx file or provide JSON rows'}), 400

    res = run_csv_import(
        college_id=int(cid),
        entity_type=entity_type,
        rows=rows,
        exam_id=int(exam_id) if exam_id else None,
        actor_id=ctx['user_id'],
        dry_run=dry_run,
    )
    if not dry_run:
        record_audit_log(db.session, ctx, f"Imported {entity_type} via CSV/Excel", 'synchronization', res.get('sync_log', {}).get('id'), college_id=int(cid))
        db.session.commit()
    return jsonify(res), 200


@v2_bp.route('/audit-logs', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller')
def list_audit_logs():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = AuditLog.query
    if cid:
        q = q.filter_by(college_id=cid)
    logs = q.order_by(AuditLog.created_at.desc()).limit(150).all()
    return jsonify([l.to_dict() for l in logs]), 200


# ==============================================================================
# EXAMINATIONS, POLICIES, QUESTIONS & ASSIGNMENTS
# ==============================================================================

@v2_bp.route('/exams', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def list_examinations():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = Examination.query
    if cid:
        q = q.filter_by(college_id=cid)
    exams = q.order_by(Examination.start_time.desc()).all()
    out = []
    for ex in exams:
        item = ex.to_dict()
        item['question_count'] = Question.query.filter_by(examination_id=ex.id).count()
        item['assignment_count'] = ExamAssignment.query.filter_by(exam_id=ex.id).count()
        item['attempt_count'] = ExamAttempt.query.filter_by(exam_id=ex.id).count()
        out.append(item)
    return jsonify(out), 200


@v2_bp.route('/exams', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def create_examination():
    ctx = get_auth_context()
    data = request.get_json() or {}
    cid = resolve_college_scope(ctx, data.get('college_id')) or ctx['college_id'] or 1
    title = (data.get('title') or '').strip()
    start_str = data.get('start_time')
    end_str = data.get('end_time')
    duration = data.get('duration_minutes')

    if not title or not start_str or not end_str or not duration:
        return jsonify({'msg': 'Missing required exam fields (title, duration_minutes, start_time, end_time)'}), 400

    try:
        start_dt = datetime.fromisoformat(start_str.replace('Z', ''))
        end_dt = datetime.fromisoformat(end_str.replace('Z', ''))
    except ValueError:
        return jsonify({'msg': 'Invalid start_time or end_time ISO format'}), 400

    # Create shadow legacy Exam row so existing legacy queries & SQLite FK constraints stay valid
    legacy_exam = Exam(
        title=title,
        description=data.get('description', ''),
        duration_minutes=int(duration),
        start_time=start_dt,
        end_time=end_dt,
    )
    db.session.add(legacy_exam)
    db.session.flush()

    exam = Examination(
        college_id=int(cid),
        department_id=data.get('department_id'),
        course_id=data.get('course_id'),
        legacy_exam_id=legacy_exam.id,
        course_code=data.get('course_code'),
        course_name=data.get('course_name'),
        title=title,
        description=data.get('description', ''),
        duration_minutes=int(duration),
        start_time=start_dt,
        end_time=end_dt,
        status=data.get('status', 'published'),
        created_by_faculty_id=ctx['user_id'] if ctx['user_type'] == 'faculty' else None,
    )
    db.session.add(exam)
    db.session.flush()

    policy_data = data.get('policy') or {}
    proctoring_mode = policy_data.get('proctoring_mode') or ('seb_strict' if policy_data.get('require_seb') else 'standard_browser')
    policy = ExamPolicy(
        exam_id=exam.id,
        proctoring_mode=proctoring_mode,
        require_seb=bool(policy_data.get('require_seb', proctoring_mode == 'seb_strict')),
        seb_allow_fallback_standard_browser=bool(policy_data.get('seb_allow_fallback_standard_browser', False)),
        seb_quit_url=policy_data.get('seb_quit_url'),
        require_webcam=bool(policy_data.get('require_webcam', True)),
        require_mic=bool(policy_data.get('require_mic', True)),
        require_face_verification=bool(policy_data.get('require_face_verification', True)),
        require_fullscreen=bool(policy_data.get('require_fullscreen', True)),
        allow_copy_paste=bool(policy_data.get('allow_copy_paste', False)),
        max_tab_switches=int(policy_data.get('max_tab_switches', 3)),
        max_warnings_auto_submit=int(policy_data.get('max_warnings_auto_submit', 5)),
        suspicion_flag_threshold=float(policy_data.get('suspicion_flag_threshold', 80.0)),
        ai_frame_interval_sec=int(policy_data.get('ai_frame_interval_sec', 5)),
        release_results_to_students=bool(policy_data.get('release_results_to_students', True)),
    )
    if policy_data.get('seb_browser_exam_keys'):
        policy.seb_browser_exam_keys = policy_data['seb_browser_exam_keys']
    _sync_policy_seb_key(exam, policy)
    if policy_data.get('seb_config_key'):
        policy.seb_config_key = policy_data['seb_config_key']
    db.session.add(policy)

    for idx, q in enumerate(data.get('questions', [])):
        if not q.get('question_text'):
            continue
        question = Question(
            exam_id=legacy_exam.id,
            examination_id=exam.id,
            question_text=q['question_text'],
            question_type=q.get('question_type', 'mcq'),
            correct_answer=q.get('correct_answer', ''),
            points=int(q.get('points', 1)),
            order_index=idx,
        )
        if q.get('options'):
            question.options = q['options']
        db.session.add(question)

    # Optional auto-assign entire department or college if requested
    if data.get('assign_all_college'):
        for stu in Student.query.filter_by(college_id=int(cid), status='active').all():
            db.session.add(ExamAssignment(exam_id=exam.id, student_id=stu.id, assigned_by=ctx['user_id']))
    elif exam.department_id:
        for stu in Student.query.filter_by(college_id=int(cid), department_id=exam.department_id, status='active').all():
            db.session.add(ExamAssignment(exam_id=exam.id, student_id=stu.id, assigned_by=ctx['user_id']))

    record_audit_log(db.session, ctx, f"Created examination '{exam.title}'", 'examination', exam.id, college_id=exam.college_id)
    db.session.commit()
    return jsonify(exam.to_dict()), 201


@v2_bp.route('/exams/<int:exam_id>', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def get_examination_detail(exam_id):
    ctx = get_auth_context()
    exam = Examination.query.get_or_404(exam_id)
    if ctx['role'] != 'super_admin' and exam.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    questions = Question.query.filter_by(examination_id=exam.id).order_by(Question.order_index.asc(), Question.id.asc()).all()
    assignments = ExamAssignment.query.filter_by(exam_id=exam.id).all()
    payload = exam.to_dict()
    payload['questions'] = [q.to_dict() for q in questions]
    payload['assignments'] = [a.to_dict() for a in assignments]
    return jsonify(payload), 200


@v2_bp.route('/exams/<int:exam_id>/policy', methods=['PUT'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def update_exam_policy(exam_id):
    ctx = get_auth_context()
    exam = Examination.query.get_or_404(exam_id)
    if ctx['role'] != 'super_admin' and exam.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    policy = exam.policy or ExamPolicy(exam_id=exam.id)
    if not exam.policy:
        db.session.add(policy)
    data = request.get_json() or {}
    bool_fields = (
        'require_seb', 'seb_allow_fallback_standard_browser', 'require_webcam',
        'require_mic', 'require_face_verification', 'require_fullscreen',
        'allow_copy_paste', 'release_results_to_students',
    )
    for bf in bool_fields:
        if bf in data:
            setattr(policy, bf, bool(data[bf]))
    for int_f in ('max_tab_switches', 'max_warnings_auto_submit', 'ai_frame_interval_sec', 'max_attempts'):
        if int_f in data:
            setattr(policy, int_f, int(data[int_f]))
    if 'proctoring_mode' in data:
        policy.proctoring_mode = data['proctoring_mode']
    if 'suspicion_flag_threshold' in data:
        policy.suspicion_flag_threshold = float(data['suspicion_flag_threshold'])
    if 'seb_quit_url' in data:
        policy.seb_quit_url = data['seb_quit_url']
    if 'seb_browser_exam_keys' in data:
        policy.seb_browser_exam_keys = data['seb_browser_exam_keys']
    _sync_policy_seb_key(exam, policy)
    if data.get('seb_config_key'):
        policy.seb_config_key = data['seb_config_key']

    record_audit_log(db.session, ctx, f"Updated exam policy for exam {exam.id}", 'exam_policy', exam.id, college_id=exam.college_id)
    db.session.commit()
    return jsonify(policy.to_dict()), 200


@v2_bp.route('/exams/<int:exam_id>/questions', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def add_question_to_exam(exam_id):
    ctx = get_auth_context()
    exam = Examination.query.get_or_404(exam_id)
    if ctx['role'] != 'super_admin' and exam.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json() or {}
    if not data.get('question_text'):
        return jsonify({'msg': 'question_text is required'}), 400
    q = Question(
        exam_id=exam.legacy_exam_id,
        examination_id=exam.id,
        question_text=data['question_text'],
        question_type=data.get('question_type', 'mcq'),
        correct_answer=data.get('correct_answer', ''),
        points=int(data.get('points', 1)),
        order_index=int(data.get('order_index', 0)),
    )
    if data.get('options'):
        q.options = data['options']
    db.session.add(q)
    db.session.commit()
    return jsonify(q.to_dict()), 201


@v2_bp.route('/exams/<int:exam_id>/assignments', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def assign_students_to_exam(exam_id):
    ctx = get_auth_context()
    exam = Examination.query.get_or_404(exam_id)
    if ctx['role'] != 'super_admin' and exam.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json() or {}
    student_ids = data.get('student_ids') or []
    if data.get('department_id'):
        dept_students = Student.query.filter_by(college_id=exam.college_id, department_id=int(data['department_id']), status='active').all()
        student_ids.extend([s.id for s in dept_students])
    if data.get('assign_all_college'):
        all_students = Student.query.filter_by(college_id=exam.college_id, status='active').all()
        student_ids.extend([s.id for s in all_students])

    added = 0
    for sid in set(int(x) for x in student_ids):
        stu = Student.query.filter_by(id=sid, college_id=exam.college_id).first()
        if not stu:
            continue
        if not ExamAssignment.query.filter_by(exam_id=exam.id, student_id=stu.id).first():
            db.session.add(ExamAssignment(exam_id=exam.id, student_id=stu.id, assigned_by=ctx['user_id']))
            added += 1
    db.session.commit()
    return jsonify({'assigned_added': added}), 200


# ==============================================================================
# SAFE EXAM BROWSER (SEB) CONFIG & LAUNCH TICKETS
# ==============================================================================

@v2_bp.route('/exams/<int:exam_id>/seb-ticket', methods=['POST'])
@require_roles('student')
def issue_seb_launch_ticket(exam_id):
    """Issue a short-lived signed ticket for SEB sebs:// config download and session launch."""
    ctx = get_auth_context()
    exam = Examination.query.get_or_404(exam_id)
    if exam.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403

    ticket = create_signed_token({
        'exam_id': exam.id,
        'student_id': ctx['user_id'],
        'college_id': ctx['college_id'],
    }, salt='seb-launch')

    backend_url = current_app.config.get('BACKEND_PUBLIC_URL', 'http://localhost:5001')
    download_url = f"{backend_url}/api/v2/seb/config/{exam.id}?ticket={ticket}"
    sebs_url = build_sebs_launch_url(download_url)
    os_info = detect_client_os(request.user_agent.string)

    return jsonify({
        'exam_id': exam.id,
        'ticket': ticket,
        'download_url': download_url,
        'sebs_url': sebs_url,
        'client_os': os_info,
        'config_key': exam.policy.seb_config_key if exam.policy else None,
    }), 200


@v2_bp.route('/seb/config/<int:exam_id>', methods=['GET'])
def download_seb_config(exam_id):
    """
    Serve exam-specific .seb XML configuration file.
    Authorizes either via valid ?ticket= (student launch) or staff JWT header.
    """
    exam = Examination.query.get_or_404(exam_id)
    ticket = request.args.get('ticket')
    authorized = False
    if ticket:
        payload = verify_signed_token(ticket, salt='seb-launch', max_age=900)
        if payload and payload.get('exam_id') == exam_id:
            authorized = True
    if not authorized:
        try:
            from flask_jwt_extended import verify_jwt_in_request
            verify_jwt_in_request()
            ctx = get_auth_context()
            if ctx['role'] in ('super_admin', 'college_admin', 'exam_controller', 'faculty'):
                authorized = True
        except Exception:
            pass
    if not authorized:
        return jsonify({'msg': 'Valid launch ticket or staff authorization required'}), 401

    policy = exam.policy or ExamPolicy(exam_id=exam.id)
    seb_dict = _sync_policy_seb_key(exam, policy)
    if ticket:
        seb_dict['startURL'] = f"{seb_dict['startURL']}?ticket={urllib.parse.quote(ticket)}"
    plist_bytes = render_seb_plist_bytes(seb_dict)
    return Response(
        plist_bytes,
        mimetype='application/seb',
        headers={'Content-Disposition': f'attachment; filename=aegis_exam_{exam.id}.seb'},
    )


@v2_bp.route('/seb/exchange-ticket', methods=['POST'])
def exchange_seb_launch_ticket():
    """
    Inside Safe Exam Browser, students opening the startURL with ?ticket=
    receive a fresh student JWT so they don't have to re-enter credentials inside SEB.
    """
    data = request.get_json() or {}
    ticket = data.get('ticket') or ''
    payload = verify_signed_token(ticket, salt='seb-launch', max_age=900)
    if not payload:
        return jsonify({'msg': 'Invalid or expired SEB launch ticket'}), 401
    student = Student.query.get_or_404(payload['student_id'])
    if student.status == 'suspended':
        return jsonify({'msg': 'Student account suspended'}), 403
    from auth.routes import _issue_tokens_for_student
    auth_payload = _issue_tokens_for_student(student)
    auth_payload['exam_id'] = payload['exam_id']
    return jsonify(auth_payload), 200


# ==============================================================================
# STUDENT EXAM PORTAL, RUNTIME, AUTO-SAVE & HEARTBEAT
# ==============================================================================

@v2_bp.route('/student/exams', methods=['GET'])
@require_roles('student')
def student_assigned_exams():
    ctx = get_auth_context()
    student = Student.query.get_or_404(ctx['user_id'])
    os_info = detect_client_os(request.user_agent.string)

    # Exams explicitly assigned OR open to student's college when no explicit assignments exist
    exams = Examination.query.filter(
        Examination.college_id == student.college_id,
        Examination.status.in_(['published', 'active']),
    ).order_by(Examination.start_time.asc()).all()

    out = []
    for ex in exams:
        total_assignments = ExamAssignment.query.filter_by(exam_id=ex.id).count()
        assignment = ExamAssignment.query.filter_by(exam_id=ex.id, student_id=student.id).first()
        if total_assignments > 0:
            if not assignment or assignment.eligibility_status == 'barred':
                continue
        elif ex.department_id and student.department_id and ex.department_id != student.department_id:
            continue

        attempts = ExamAttempt.query.filter_by(exam_id=ex.id, student_id=student.id).order_by(ExamAttempt.attempt_number.desc()).all()
        latest_attempt = attempts[0] if attempts else None
        policy_dict = ex.policy.to_dict() if ex.policy else ExamPolicy(exam_id=ex.id).to_dict()

        item = ex.to_dict()
        item['policy'] = policy_dict
        item['attempt_count'] = len(attempts)
        item['attempt_status'] = latest_attempt.status if latest_attempt else 'not_started'
        item['latest_attempt'] = latest_attempt.to_dict() if latest_attempt else None
        item['client_os'] = os_info
        out.append(item)

    return jsonify(out), 200


@v2_bp.route('/student/results', methods=['GET'])
@require_roles('student')
def student_past_results():
    ctx = get_auth_context()
    attempts = ExamAttempt.query.filter_by(student_id=ctx['user_id']).filter(
        ExamAttempt.status.in_(['submitted', 'auto_submitted', 'terminated', 'finalized'])
    ).order_by(ExamAttempt.submitted_at.desc()).all()
    out = []
    for att in attempts:
        ex = Examination.query.get(att.exam_id)
        if not ex:
            continue
        if ex.policy and not ex.policy.release_results_to_students and att.status != 'finalized':
            score_val = None
        else:
            score_val = att.final_score
        total_pts = db.session.query(func.coalesce(func.sum(Question.points), 0)).filter_by(examination_id=ex.id).scalar()
        out.append({
            'attempt_id': att.id,
            'exam_id': ex.id,
            'title': ex.title,
            'score': score_val,
            'total_points': total_pts,
            'suspicious_score': att.suspicious_score,
            'status': att.status,
            'integrity_status': att.integrity_status,
            'submitted_at': att.submitted_at.isoformat() if att.submitted_at else None,
        })
    return jsonify(out), 200


@v2_bp.route('/exams/<int:exam_id>/start', methods=['POST'])
@require_roles('student')
def start_exam_attempt(exam_id):
    ctx = get_auth_context()
    student = Student.query.get_or_404(ctx['user_id'])
    exam = Examination.query.get_or_404(exam_id)
    if exam.college_id != student.college_id:
        return jsonify({'msg': 'Exam belongs to another institution'}), 403

    now = datetime.utcnow()
    if now < exam.start_time or now > exam.end_time:
        return jsonify({'msg': 'Examination window is currently closed'}), 403

    policy = exam.policy or ExamPolicy(exam_id=exam.id)
    os_info = detect_client_os(request.user_agent.string)
    data = request.get_json(silent=True) or {}

    # Check SEB cryptographic requirement
    seb_verified = False
    seb_ck_hash = None
    launch_mode = 'standard_browser'

    if policy.require_seb:
        backend_url = current_app.config.get('BACKEND_PUBLIC_URL', 'http://localhost:5001')
        frontend_url = current_app.config.get('FRONTEND_URL', 'http://localhost:5173')
        candidate_urls = [
            request.url,
            f"{backend_url}{request.path}",
            f"{frontend_url}{request.path}",
            data.get('page_url') or '',
        ]
        seb_res = verify_seb_request(
            headers=dict(request.headers),
            candidate_urls=candidate_urls,
            expected_config_key=policy.seb_config_key,
            allowed_bek_keys=policy.seb_browser_exam_keys,
        )
        if seb_res.get('verified'):
            seb_verified = True
            seb_ck_hash = seb_res.get('config_key_hash')
            launch_mode = 'seb'
        elif not (policy.seb_allow_fallback_standard_browser and not os_info['seb_supported']):
            return jsonify({
                'msg': 'This exam requires Safe Exam Browser (SEB). Cryptographic verification failed.',
                'seb_required': True,
                'reason': seb_res.get('reason'),
                'client_os': os_info,
            }), 403

    # Reuse active in_progress attempt or create new attempt within max_attempts
    active = ExamAttempt.query.filter_by(exam_id=exam.id, student_id=student.id, status='in_progress').first()
    if active:
        active.last_heartbeat_at = now
        if seb_verified:
            active.seb_verified = True
            active.launch_mode = 'seb'
            active.seb_config_key_hash = seb_ck_hash
        db.session.commit()
    else:
        existing_count = ExamAttempt.query.filter_by(exam_id=exam.id, student_id=student.id).count()
        if existing_count >= (policy.max_attempts or 1):
            return jsonify({'msg': 'Maximum allowed attempts reached for this examination'}), 403
        active = ExamAttempt(
            college_id=student.college_id,
            exam_id=exam.id,
            student_id=student.id,
            attempt_number=existing_count + 1,
            status='in_progress',
            integrity_status='clean',
            launch_mode=launch_mode,
            seb_verified=seb_verified,
            seb_config_key_hash=seb_ck_hash,
            ip_address=request.headers.get('X-Forwarded-For', request.remote_addr),
            user_agent=(request.user_agent.string or '')[:255],
            started_at=now,
            last_heartbeat_at=now,
        )
        db.session.add(active)
        db.session.flush()
        record_audit_log(db.session, ctx, f"Started attempt {active.id} ({launch_mode})", 'exam_attempt', active.id, college_id=student.college_id)
        db.session.commit()

    questions = Question.query.filter_by(examination_id=exam.id).order_by(Question.order_index.asc(), Question.id.asc()).all()
    q_list = []
    for q in questions:
        qd = q.to_dict()
        qd.pop('correct_answer', None)
        q_list.append(qd)

    saved_answers = {
        str(a.question_id): {'answer_text': a.answer_text or '', 'coding_language': a.coding_language or 'python'}
        for a in Answer.query.filter_by(attempt_id=active.id).all()
    }

    elapsed = (now - active.started_at).total_seconds()
    remaining_seconds = max(0, int(exam.duration_minutes * 60 - elapsed))

    return jsonify({
        'attempt': active.to_dict(),
        'exam': exam.to_dict(),
        'policy': policy.to_dict(),
        'questions': q_list,
        'saved_answers': saved_answers,
        'remaining_seconds': remaining_seconds,
    }), 200


@v2_bp.route('/attempts/<int:attempt_id>/answers', methods=['PUT'])
@require_roles('student')
def autosave_answers(attempt_id):
    ctx = get_auth_context()
    attempt = ExamAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != ctx['user_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    if attempt.status != 'in_progress':
        return jsonify({'msg': f'Attempt is already {attempt.status}'}), 409

    data = request.get_json() or {}
    answers = data.get('answers') or {}
    languages = data.get('languages') or {}

    for q_id_str, ans_val in answers.items():
        if not str(q_id_str).isdigit():
            continue
        qid = int(q_id_str)
        ans = Answer.query.filter_by(attempt_id=attempt.id, question_id=qid).first()
        if not ans:
            ans = Answer(attempt_id=attempt.id, question_id=qid)
            db.session.add(ans)
        ans.answer_text = '' if ans_val is None else str(ans_val)
        if q_id_str in languages:
            ans.coding_language = str(languages[q_id_str])
        ans.saved_at = datetime.utcnow()

    attempt.last_heartbeat_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'saved': True, 'saved_at': attempt.last_heartbeat_at.isoformat()}), 200


@v2_bp.route('/attempts/<int:attempt_id>/heartbeat', methods=['POST'])
@require_roles('student')
def attempt_heartbeat(attempt_id):
    ctx = get_auth_context()
    attempt = ExamAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != ctx['user_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    attempt.last_heartbeat_at = datetime.utcnow()
    pending_msg = attempt.pending_warning_message
    if pending_msg:
        attempt.pending_warning_message = None
    db.session.commit()
    return jsonify({
        'status': attempt.status,
        'integrity_status': attempt.integrity_status,
        'suspicious_score': attempt.suspicious_score,
        'warning_count': attempt.warning_count,
        'pending_warning_message': pending_msg,
    }), 200


@v2_bp.route('/attempts/<int:attempt_id>/submit', methods=['POST'])
@require_roles('student')
def submit_exam_attempt(attempt_id):
    ctx = get_auth_context()
    attempt = ExamAttempt.query.get_or_404(attempt_id)
    if attempt.student_id != ctx['user_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    if attempt.status in ('submitted', 'auto_submitted', 'terminated', 'finalized'):
        return jsonify({'msg': 'Attempt already submitted', 'attempt': attempt.to_dict()}), 200

    data = request.get_json(silent=True) or {}
    answers_payload = data.get('answers') or {}
    languages_payload = data.get('languages') or {}
    auto_submitted = bool(data.get('auto_submitted', False))

    for q_id_str, ans_val in answers_payload.items():
        if not str(q_id_str).isdigit():
            continue
        qid = int(q_id_str)
        ans = Answer.query.filter_by(attempt_id=attempt.id, question_id=qid).first()
        if not ans:
            ans = Answer(attempt_id=attempt.id, question_id=qid)
            db.session.add(ans)
        ans.answer_text = '' if ans_val is None else str(ans_val)
        if q_id_str in languages_payload:
            ans.coding_language = str(languages_payload[q_id_str])

    db.session.flush()

    questions = Question.query.filter_by(examination_id=attempt.exam_id).all()
    auto_score = 0.0
    total_points = 0
    for q in questions:
        total_points += q.points or 0
        ans = Answer.query.filter_by(attempt_id=attempt.id, question_id=q.id).first()
        if ans and q.question_type == 'mcq':
            matched = (ans.answer_text or '').strip().lower() == (q.correct_answer or '').strip().lower()
            ans.is_correct = matched
            ans.marks_awarded = float(q.points) if matched else 0.0
            auto_score += ans.marks_awarded

    attempt.auto_score = auto_score
    attempt.final_score = auto_score
    attempt.status = 'auto_submitted' if auto_submitted else 'submitted'
    attempt.submitted_at = datetime.utcnow()

    exam = Examination.query.get(attempt.exam_id)
    quit_url = exam.policy.seb_quit_url if (exam and exam.policy) else None
    record_audit_log(db.session, ctx, f"Submitted attempt {attempt.id} (score={auto_score}/{total_points})", 'exam_attempt', attempt.id, college_id=attempt.college_id)
    db.session.commit()

    return jsonify({
        'msg': 'Examination submitted successfully',
        'attempt': attempt.to_dict(),
        'score': auto_score,
        'total_points': total_points,
        'quit_url': quit_url if attempt.launch_mode == 'seb' else None,
    }), 200


# ==============================================================================
# PROCTORING: FACE VERIFICATION, AI FRAMES, BROWSER EVENTS & EVIDENCE
# ==============================================================================

@v2_bp.route('/proctor/verify-face', methods=['POST'])
@require_roles('student')
def verify_student_face():
    ctx = get_auth_context()
    student = Student.query.get_or_404(ctx['user_id'])
    data = request.get_json() or {}
    photo_b64 = data.get('photo') or ''
    if ',' in photo_b64:
        _, encoded = photo_b64.split(',', 1)
    else:
        encoded = photo_b64
    if not encoded:
        return jsonify({'match': False, 'confidence': 0.0, 'msg': 'Missing verification photo'}), 400

    image_bytes = base64.b64decode(encoded)
    det = _get_detector_instance()
    res = det.verify_face_frame(image_bytes, reference_embedding_json=student.face_embedding_json)

    # Enroll baseline embedding on first verified capture if none stored yet
    if res.get('match') and not student.face_embedding_json and res.get('embedding_json'):
        student.face_embedding_json = res['embedding_json']
        db.session.commit()

    return jsonify({
        'status': 'success' if res['match'] else 'failed',
        'match': res['match'],
        'confidence': res['confidence'],
        'msg': res['msg'],
    }), (200 if res['match'] else 422)


def _record_violation_with_evidence(
    attempt: ExamAttempt,
    source: str,
    violation_type: str,
    severity: str,
    confidence: float | None = None,
    metadata: dict | None = None,
    image_bytes: bytes | None = None,
    mime_type: str = 'image/jpeg',
):
    event = ViolationEvent(
        college_id=attempt.college_id,
        exam_id=attempt.exam_id,
        student_id=attempt.student_id,
        attempt_id=attempt.id,
        source=source,
        violation_type=violation_type,
        severity=severity,
        confidence=confidence,
        metadata_json=json.dumps(metadata or {}),
        occurred_at=datetime.utcnow(),
    )
    db.session.add(event)
    db.session.flush()

    if image_bytes:
        stored = EvidenceStorageService.save_evidence(
            image_bytes=image_bytes,
            college_id=attempt.college_id,
            exam_id=attempt.exam_id,
            attempt_id=attempt.id,
            violation_type=violation_type,
            mime_type=mime_type,
        )
        ev = EvidenceReference(
            violation_event_id=event.id,
            attempt_id=attempt.id,
            storage_provider=stored['storage_provider'],
            object_key=stored['object_key'],
            mime_type=stored['mime_type'],
            sha256_checksum=stored['sha256_checksum'],
            file_size_bytes=stored['file_size_bytes'],
            expires_at=stored['expires_at'],
        )
        db.session.add(ev)

    weight_map = {'low': 5.0, 'medium': 10.0, 'high': 18.0, 'critical': 25.0}
    attempt.suspicious_score = min(100.0, (attempt.suspicious_score or 0.0) + weight_map.get(severity, 10.0))
    attempt.warning_count = (attempt.warning_count or 0) + 1
    if 'tab_switch' in violation_type or 'fullscreen' in violation_type:
        attempt.tab_switch_count = (attempt.tab_switch_count or 0) + 1

    exam = Examination.query.get(attempt.exam_id)
    threshold = exam.policy.suspicion_flag_threshold if (exam and exam.policy) else 80.0
    if attempt.suspicious_score >= threshold:
        attempt.integrity_status = 'flagged'
    elif attempt.suspicious_score >= 30.0 and attempt.integrity_status == 'clean':
        attempt.integrity_status = 'warning'
    return event


@v2_bp.route('/proctor/frames', methods=['POST'])
@require_roles('student')
def process_proctor_frame():
    ctx = get_auth_context()
    data = request.get_json() or {}
    attempt_id = data.get('attempt_id')
    image_b64 = data.get('image') or ''
    if not attempt_id or not image_b64:
        return jsonify({'msg': 'Missing attempt_id or image'}), 400

    attempt = ExamAttempt.query.get_or_404(int(attempt_id))
    if attempt.student_id != ctx['user_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    if attempt.status != 'in_progress':
        return jsonify({'violations': [], 'status': attempt.status, 'suspicious_score': attempt.suspicious_score}), 200

    mime_type = 'image/jpeg'
    if ',' in image_b64:
        header, encoded = image_b64.split(',', 1)
        if 'image/png' in header:
            mime_type = 'image/png'
    else:
        encoded = image_b64
    image_bytes = base64.b64decode(encoded)

    det = _get_detector_instance()
    analysis = det.analyze_frame(image_bytes)
    cooldown = current_app.config.get('AI_VIOLATION_COOLDOWN_SEC', 10)

    mapping = {
        'multiple_person': ('multiple_person', 'high'),
        'no_person': ('no_person', 'medium'),
        'mobile_phone': ('mobile_phone', 'high'),
        'prohibited_object': ('prohibited_object', 'high'),
        'gaze_distraction': ('eye_gaze_distraction', 'medium'),
        'head_movement': ('head_movement', 'low'),
    }

    emitted = []
    for key, (vtype, severity) in mapping.items():
        if analysis.get(key) and det.should_emit_violation(attempt.id, vtype, cooldown_sec=cooldown):
            _record_violation_with_evidence(
                attempt=attempt,
                source='ai_cv',
                violation_type=vtype,
                severity=severity,
                confidence=analysis.get('confidences', {}).get(key),
                metadata={'details': analysis.get('details', [])},
                image_bytes=image_bytes,
                mime_type=mime_type,
            )
            emitted.append(vtype)

    attempt.last_heartbeat_at = datetime.utcnow()
    db.session.commit()

    return jsonify({
        'violations': emitted,
        'suspicious_score': attempt.suspicious_score,
        'warning_count': attempt.warning_count,
        'status': attempt.status,
        'integrity_status': attempt.integrity_status,
        'analysis_details': analysis.get('details', []),
    }), 200


@v2_bp.route('/proctor/events', methods=['POST'])
@require_roles('student')
def log_browser_security_event():
    ctx = get_auth_context()
    data = request.get_json() or {}
    attempt_id = data.get('attempt_id')
    violation_type = data.get('violation_type')
    if not attempt_id or not violation_type:
        return jsonify({'msg': 'Missing attempt_id or violation_type'}), 400

    attempt = ExamAttempt.query.get_or_404(int(attempt_id))
    if attempt.student_id != ctx['user_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    if attempt.status != 'in_progress':
        return jsonify({'msg': 'Attempt is not in progress'}), 200

    image_bytes = None
    mime_type = 'image/jpeg'
    screenshot_b64 = data.get('screenshot') or ''
    if ',' in screenshot_b64:
        header, encoded = screenshot_b64.split(',', 1)
        if 'image/png' in header:
            mime_type = 'image/png'
        try:
            image_bytes = base64.b64decode(encoded)
        except Exception:
            image_bytes = None

    _record_violation_with_evidence(
        attempt=attempt,
        source=data.get('source', 'browser_security'),
        violation_type=violation_type,
        severity=data.get('severity', 'high'),
        metadata={'description': data.get('description', '')},
        image_bytes=image_bytes,
        mime_type=mime_type,
    )
    db.session.commit()
    return jsonify({
        'suspicious_score': attempt.suspicious_score,
        'warning_count': attempt.warning_count,
        'tab_switch_count': attempt.tab_switch_count,
        'integrity_status': attempt.integrity_status,
    }), 201


@v2_bp.route('/evidence/<int:evidence_id>', methods=['GET'])
def get_authenticated_evidence(evidence_id):
    """
    Serve evidence screenshot strictly to authorized staff (same college)
    or the owning student, via JWT header or short-lived signed ?token=.
    """
    ev = EvidenceReference.query.get_or_404(evidence_id)
    attempt = ExamAttempt.query.get_or_404(ev.attempt_id)

    token_param = request.args.get('token')
    authorized = False
    if token_param:
        payload = verify_signed_token(token_param, salt='evidence-access', max_age=300)
        if payload and payload.get('evidence_id') == ev.id:
            authorized = True
    if not authorized:
        try:
            from flask_jwt_extended import verify_jwt_in_request
            verify_jwt_in_request()
            ctx = get_auth_context()
            if ctx['role'] == 'super_admin':
                authorized = True
            elif ctx['role'] in ('college_admin', 'exam_controller', 'faculty') and ctx['college_id'] == attempt.college_id:
                authorized = True
            elif ctx['role'] == 'student' and ctx['user_id'] == attempt.student_id:
                authorized = True
        except Exception:
            pass

    if not authorized:
        return jsonify({'msg': 'Unauthorized evidence access'}), 401

    raw = EvidenceStorageService.fetch_evidence_bytes(ev.storage_provider, ev.object_key)
    if raw is None:
        return jsonify({'msg': 'Evidence object not found'}), 404
    return Response(raw, mimetype=ev.mime_type or 'image/jpeg')


# ==============================================================================
# FACULTY LIVE MONITORING, EVIDENCE REVIEW & REPORTS
# ==============================================================================

@v2_bp.route('/monitoring/overview', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def monitoring_overview():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))

    stu_q = Student.query
    ex_q = Examination.query
    att_q = ExamAttempt.query
    vio_q = ViolationEvent.query
    if cid:
        stu_q = stu_q.filter_by(college_id=cid)
        ex_q = ex_q.filter_by(college_id=cid)
        att_q = att_q.filter_by(college_id=cid)
        vio_q = vio_q.filter_by(college_id=cid)

    total_students = stu_q.count()
    total_exams = ex_q.count()
    active_attempts = att_q.filter_by(status='in_progress').count()
    flagged_attempts = att_q.filter_by(integrity_status='flagged').count()
    total_violations = vio_q.count()

    # Breakdown by violation_type
    type_counts_rows = vio_q.with_entities(ViolationEvent.violation_type, func.count(ViolationEvent.id)).group_by(ViolationEvent.violation_type).all()
    violation_types = {vt: cnt for vt, cnt in type_counts_rows}

    # Real 7-day trend
    today = datetime.utcnow().date()
    trend_labels = []
    trend_counts = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        day_start = datetime(d.year, d.month, d.day)
        day_end = day_start + timedelta(days=1)
        cnt = vio_q.filter(ViolationEvent.occurred_at >= day_start, ViolationEvent.occurred_at < day_end).count()
        trend_labels.append(d.strftime('%b %d'))
        trend_counts.append(cnt)

    safe_cnt = att_q.filter(ExamAttempt.suspicious_score < 30).count()
    warn_cnt = att_q.filter(ExamAttempt.suspicious_score.between(30, 79.99)).count()
    crit_cnt = att_q.filter(ExamAttempt.suspicious_score >= 80).count()

    recent_events = vio_q.order_by(ViolationEvent.occurred_at.desc()).limit(12).all()
    recent_list = []
    for v in recent_events:
        stu = Student.query.get(v.student_id)
        ex = Examination.query.get(v.exam_id)
        recent_list.append({
            **v.to_dict(),
            'student_name': stu.name if stu else 'Unknown',
            'student_email': stu.email if stu else '',
            'roll_number': stu.roll_number if stu else '',
            'exam_title': ex.title if ex else '',
        })

    return jsonify({
        'total_students': total_students,
        'total_exams': total_exams,
        'active_attempts': active_attempts,
        'flagged_attempts': flagged_attempts,
        'total_violations': total_violations,
        'analytics': {
            'violation_types': violation_types,
            'score_distribution': {'safe': safe_cnt, 'warning': warn_cnt, 'critical': crit_cnt},
            'seven_day_trend': {'labels': trend_labels, 'counts': trend_counts},
        },
        'recent_violations': recent_list,
    }), 200


@v2_bp.route('/monitoring/attempts', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def list_monitored_attempts():
    ctx = get_auth_context()
    cid = resolve_college_scope(ctx, request.args.get('college_id'))
    q = ExamAttempt.query
    if cid:
        q = q.filter_by(college_id=cid)
    if request.args.get('exam_id'):
        q = q.filter_by(exam_id=int(request.args['exam_id']))
    if request.args.get('status'):
        q = q.filter_by(status=request.args['status'])

    attempts = q.order_by(ExamAttempt.started_at.desc()).limit(200).all()
    out = []
    for att in attempts:
        stu = Student.query.get(att.student_id)
        ex = Examination.query.get(att.exam_id)
        v_count = ViolationEvent.query.filter_by(attempt_id=att.id).count()
        out.append({
            **att.to_dict(),
            'student_name': stu.name if stu else 'Unknown',
            'student_email': stu.email if stu else '',
            'roll_number': stu.roll_number if stu else '',
            'exam_title': ex.title if ex else '',
            'violations_count': v_count,
        })
    return jsonify(out), 200


@v2_bp.route('/monitoring/attempts/<int:attempt_id>', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def get_monitored_attempt_detail(attempt_id):
    ctx = get_auth_context()
    att = ExamAttempt.query.get_or_404(attempt_id)
    if ctx['role'] != 'super_admin' and att.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    stu = Student.query.get(att.student_id)
    ex = Examination.query.get(att.exam_id)
    questions = Question.query.filter_by(examination_id=att.exam_id).order_by(Question.order_index.asc(), Question.id.asc()).all()
    ans_map = {a.question_id: a for a in Answer.query.filter_by(attempt_id=att.id).all()}

    qa_list = []
    for q in questions:
        a = ans_map.get(q.id)
        qa_list.append({
            'question': q.to_dict(),
            'answer': a.to_dict() if a else None,
        })

    violations = ViolationEvent.query.filter_by(attempt_id=att.id).order_by(ViolationEvent.occurred_at.asc()).all()
    v_list = []
    for v in violations:
        vd = v.to_dict()
        for ev in vd.get('evidences', []):
            ev['signed_url'] = f"/api/v2/evidence/{ev['id']}?token={create_signed_token({'evidence_id': ev['id']}, salt='evidence-access')}"
        v_list.append(vd)

    reviews = [r.to_dict() for r in FacultyReview.query.filter_by(attempt_id=att.id).order_by(FacultyReview.reviewed_at.desc()).all()]

    return jsonify({
        'attempt': att.to_dict(),
        'student': stu.to_dict() if stu else None,
        'exam': ex.to_dict() if ex else None,
        'questions_and_answers': qa_list,
        'violations': v_list,
        'reviews': reviews,
    }), 200


@v2_bp.route('/monitoring/attempts/<int:attempt_id>/warn', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def send_live_warning(attempt_id):
    ctx = get_auth_context()
    att = ExamAttempt.query.get_or_404(attempt_id)
    if ctx['role'] != 'super_admin' and att.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json() or {}
    msg = (data.get('message') or '').strip()
    if not msg:
        return jsonify({'msg': 'Warning message cannot be empty'}), 400
    att.pending_warning_message = msg
    record_audit_log(db.session, ctx, f"Sent live warning to attempt {att.id}", 'exam_attempt', att.id, new_value={'message': msg}, college_id=att.college_id)
    db.session.commit()
    return jsonify({'msg': 'Warning queued for candidate', 'attempt_id': att.id}), 200


@v2_bp.route('/monitoring/attempts/<int:attempt_id>/terminate', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def terminate_live_attempt(attempt_id):
    ctx = get_auth_context()
    att = ExamAttempt.query.get_or_404(attempt_id)
    if ctx['role'] != 'super_admin' and att.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json(silent=True) or {}
    att.status = 'terminated'
    att.integrity_status = 'disqualified'
    att.submitted_at = datetime.utcnow()
    att.pending_warning_message = data.get('reason') or 'Examination terminated by proctor due to integrity policy violation.'
    db.session.add(FacultyReview(
        attempt_id=att.id,
        reviewer_id=ctx['user_id'] if ctx['user_type'] == 'faculty' else None,
        decision='disqualified',
        notes=att.pending_warning_message,
    ))
    record_audit_log(db.session, ctx, f"Terminated attempt {att.id}", 'exam_attempt', att.id, college_id=att.college_id)
    db.session.commit()
    return jsonify({'msg': 'Attempt terminated', 'attempt': att.to_dict()}), 200


@v2_bp.route('/reviews/violations/<int:violation_id>', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def review_violation_event(violation_id):
    ctx = get_auth_context()
    v = ViolationEvent.query.get_or_404(violation_id)
    if ctx['role'] != 'super_admin' and v.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    att = ExamAttempt.query.get_or_404(v.attempt_id)
    data = request.get_json() or {}
    decision = data.get('decision')  # confirmed_violation, false_positive
    if decision not in ('confirmed_violation', 'false_positive'):
        return jsonify({'msg': 'decision must be confirmed_violation or false_positive'}), 400

    v.review_status = 'confirmed' if decision == 'confirmed_violation' else 'dismissed'
    if decision == 'false_positive':
        # Reduce suspicion score proportionally
        att.suspicious_score = max(0.0, (att.suspicious_score or 0.0) - 10.0)
        if att.suspicious_score < 30.0 and att.integrity_status != 'disqualified':
            att.integrity_status = 'cleared'

    review = FacultyReview(
        attempt_id=att.id,
        violation_event_id=v.id,
        reviewer_id=ctx['user_id'] if ctx['user_type'] == 'faculty' else None,
        decision=decision,
        notes=data.get('notes'),
    )
    db.session.add(review)
    record_audit_log(db.session, ctx, f"Reviewed violation {v.id} as {decision}", 'violation_event', v.id, college_id=v.college_id)
    db.session.commit()
    return jsonify({'violation': v.to_dict(), 'attempt': att.to_dict(), 'review': review.to_dict()}), 200


@v2_bp.route('/reviews/attempts/<int:attempt_id>', methods=['POST'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def review_and_grade_attempt(attempt_id):
    ctx = get_auth_context()
    att = ExamAttempt.query.get_or_404(attempt_id)
    if ctx['role'] != 'super_admin' and att.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403
    data = request.get_json() or {}

    # Optional per-question marks grading (for subjective/coding)
    question_marks = data.get('question_marks') or {}
    if question_marks:
        for q_id_str, marks in question_marks.items():
            if not str(q_id_str).isdigit():
                continue
            ans = Answer.query.filter_by(attempt_id=att.id, question_id=int(q_id_str)).first()
            if ans:
                ans.marks_awarded = float(marks)
                ans.graded_by_faculty_id = ctx['user_id'] if ctx['user_type'] == 'faculty' else None
        db.session.flush()
        total = db.session.query(func.coalesce(func.sum(Answer.marks_awarded), 0.0)).filter_by(attempt_id=att.id).scalar()
        att.final_score = float(total)

    decision = data.get('decision', 'cleared')  # cleared, disqualified, score_override
    if 'score_override' in data and data['score_override'] is not None:
        att.final_score = float(data['score_override'])

    if decision == 'cleared':
        att.integrity_status = 'cleared'
        att.status = 'finalized'
    elif decision == 'disqualified':
        att.integrity_status = 'disqualified'
        att.status = 'finalized'
    elif decision == 'score_override':
        att.status = 'finalized'

    review = FacultyReview(
        attempt_id=att.id,
        reviewer_id=ctx['user_id'] if ctx['user_type'] == 'faculty' else None,
        decision=decision,
        score_override=att.final_score,
        notes=data.get('notes'),
    )
    db.session.add(review)
    record_audit_log(db.session, ctx, f"Finalized review for attempt {att.id}: {decision}", 'exam_attempt', att.id, college_id=att.college_id)
    db.session.commit()
    return jsonify({'attempt': att.to_dict(), 'review': review.to_dict()}), 200


@v2_bp.route('/reports/attempts/<int:attempt_id>/download-token', methods=['POST'])
@jwt_required()
def issue_pdf_download_token(attempt_id):
    ctx = get_auth_context()
    att = ExamAttempt.query.get_or_404(attempt_id)
    if ctx['role'] == 'student':
        if att.student_id != ctx['user_id']:
            return jsonify({'msg': 'Forbidden'}), 403
    elif ctx['role'] != 'super_admin' and att.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403

    token = create_signed_token({'attempt_id': att.id, 'viewer_id': ctx['user_id']}, salt='pdf-report')
    return jsonify({'download_url': f"/api/v2/reports/attempts/{att.id}/pdf?token={token}"}), 200


@v2_bp.route('/reports/attempts/<int:attempt_id>/pdf', methods=['GET'])
def export_attempt_pdf(attempt_id):
    att = ExamAttempt.query.get_or_404(attempt_id)
    token_param = request.args.get('token')
    authorized = False
    if token_param:
        payload = verify_signed_token(token_param, salt='pdf-report', max_age=300)
        if payload and payload.get('attempt_id') == att.id:
            authorized = True
    if not authorized:
        try:
            from flask_jwt_extended import verify_jwt_in_request
            verify_jwt_in_request()
            ctx = get_auth_context()
            if ctx['role'] == 'super_admin' or (ctx['role'] in ('college_admin', 'exam_controller', 'faculty') and ctx['college_id'] == att.college_id) or (ctx['role'] == 'student' and ctx['user_id'] == att.student_id):
                authorized = True
        except Exception:
            pass
    if not authorized:
        return jsonify({'msg': 'Unauthorized report access'}), 401

    student = Student.query.get(att.student_id)
    exam = Examination.query.get(att.exam_id)
    college = College.query.get(att.college_id)
    violations = ViolationEvent.query.filter_by(attempt_id=att.id).order_by(ViolationEvent.occurred_at.asc()).all()
    reviews = FacultyReview.query.filter_by(attempt_id=att.id).order_by(FacultyReview.reviewed_at.desc()).all()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('DocTitle', parent=styles['Heading1'], fontName='Helvetica-Bold', fontSize=20, textColor=colors.HexColor('#2563EB'), spaceAfter=10)
    h2_style = ParagraphStyle('H2', parent=styles['Heading2'], fontName='Helvetica-Bold', fontSize=14, textColor=colors.HexColor('#7C3AED'), spaceBefore=12, spaceAfter=8)
    body = styles['Normal']

    story = [
        Paragraph("AegisProctor 2.0 — Examination Audit & Integrity Report", title_style),
        Paragraph(f"Institution: {college.name if college else 'N/A'} ({college.code if college else ''})", body),
        Spacer(1, 12),
    ]

    details_data = [
        [Paragraph("<b>Student:</b>", body), Paragraph(f"{student.name} ({student.roll_number or 'N/A'})", body),
         Paragraph("<b>Exam:</b>", body), Paragraph(exam.title if exam else 'N/A', body)],
        [Paragraph("<b>Email:</b>", body), Paragraph(student.email if student else '', body),
         Paragraph("<b>Launch Mode:</b>", body), Paragraph(f"{att.launch_mode.upper()} (SEB Verified: {'Yes' if att.seb_verified else 'No'})", body)],
        [Paragraph("<b>Final Score:</b>", body), Paragraph(str(att.final_score), body),
         Paragraph("<b>Status / Integrity:</b>", body), Paragraph(f"{att.status.upper()} / {att.integrity_status.upper()}", body)],
        [Paragraph("<b>Suspicion Score:</b>", body), Paragraph(f"{att.suspicious_score}%", body),
         Paragraph("<b>Submitted At:</b>", body), Paragraph(att.submitted_at.strftime('%Y-%m-%d %H:%M UTC') if att.submitted_at else 'In Progress', body)],
    ]
    t = Table(details_data, colWidths=[95, 165, 105, 165])
    t.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#F3F4F6')),
        ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#F3F4F6')),
        ('PADDING', (0, 0), (-1, -1), 6),
    ]))
    story.extend([t, Spacer(1, 16), Paragraph(f"Violation Events ({len(violations)})", h2_style)])

    if not violations:
        story.append(Paragraph("No violation events recorded during this attempt.", body))
    else:
        v_rows = [[Paragraph("<b>Time</b>", body), Paragraph("<b>Source</b>", body), Paragraph("<b>Type</b>", body), Paragraph("<b>Severity</b>", body), Paragraph("<b>Review</b>", body)]]
        for v in violations:
            v_rows.append([
                Paragraph(v.occurred_at.strftime('%H:%M:%S') if v.occurred_at else '', body),
                Paragraph(v.source, body),
                Paragraph(v.violation_type.replace('_', ' '), body),
                Paragraph(v.severity.upper(), body),
                Paragraph(v.review_status.upper(), body),
            ])
        vt = Table(v_rows, colWidths=[70, 95, 175, 85, 105])
        vt.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E5E7EB')),
            ('PADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(vt)

    if reviews:
        story.extend([Spacer(1, 14), Paragraph("Faculty Review Decisions", h2_style)])
        for r in reviews:
            story.append(Paragraph(f"• {r.decision.upper()} ({r.reviewed_at.strftime('%Y-%m-%d %H:%M') if r.reviewed_at else ''}): {r.notes or 'No remarks'}", body))

    doc.build(story)
    buffer.seek(0)
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"aegis_report_attempt_{att.id}.pdf",
        mimetype='application/pdf',
    )


@v2_bp.route('/reports/exams/<int:exam_id>/export.csv', methods=['GET'])
@require_roles('super_admin', 'college_admin', 'exam_controller', 'faculty')
def export_exam_csv(exam_id):
    ctx = get_auth_context()
    exam = Examination.query.get_or_404(exam_id)
    if ctx['role'] != 'super_admin' and exam.college_id != ctx['college_id']:
        return jsonify({'msg': 'Forbidden'}), 403

    attempts = ExamAttempt.query.filter_by(exam_id=exam.id).order_by(ExamAttempt.started_at.asc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        'attempt_id', 'student_name', 'roll_number', 'email', 'launch_mode', 'seb_verified',
        'status', 'integrity_status', 'auto_score', 'final_score', 'suspicious_score',
        'warning_count', 'tab_switch_count', 'started_at', 'submitted_at',
    ])
    for att in attempts:
        stu = Student.query.get(att.student_id)
        writer.writerow([
            att.id,
            stu.name if stu else '',
            stu.roll_number if stu else '',
            stu.email if stu else '',
            att.launch_mode,
            att.seb_verified,
            att.status,
            att.integrity_status,
            att.auto_score,
            att.final_score,
            att.suspicious_score,
            att.warning_count,
            att.tab_switch_count,
            att.started_at.isoformat() if att.started_at else '',
            att.submitted_at.isoformat() if att.submitted_at else '',
        ])
    return Response(
        buf.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=exam_{exam.id}_results.csv'},
    )



# ==============================================================================
# PRACTICE TESTS MODULE (Student-Facing Learning)
# ==============================================================================

@v2_bp.route('/practice/subjects', methods=['GET'])
@jwt_required()
def list_practice_subjects():
    """List all active practice test subjects."""
    from models import PracticeSubject
    subjects = PracticeSubject.query.filter_by(is_active=True).all()
    return jsonify([s.to_dict() for s in subjects]), 200


@v2_bp.route('/practice/subjects/<int:subject_id>/start', methods=['POST'])
@jwt_required()
def start_practice_quiz(subject_id):
    """Start a new practice quiz for a subject (returns questions WITHOUT answers)."""
    from models import PracticeSubject, PracticeQuestion, PracticeAttempt, Student
    ctx = get_auth_context()
    
    if ctx['user_type'] != 'student':
        return jsonify({'msg': 'Practice tests are only available to students'}), 403
    
    subject = PracticeSubject.query.get(subject_id)
    if not subject or not subject.is_active:
        return jsonify({'msg': 'Subject not found or inactive'}), 404
    
    # Get all active questions for this subject
    questions = PracticeQuestion.query.filter_by(
        subject_id=subject_id,
        is_active=True
    ).all()
    
    if not questions:
        return jsonify({'msg': 'No questions available for this subject'}), 404
    
    # Create new attempt record
    attempt = PracticeAttempt(
        student_id=ctx['user_id'],
        subject_id=subject_id,
        total_questions=len(questions),
    )
    db.session.add(attempt)
    db.session.commit()
    
    # Return questions WITHOUT correct answers
    return jsonify({
        'attempt_id': attempt.id,
        'subject': subject.to_dict(),
        'questions': [q.to_dict(include_answer=False) for q in questions],
    }), 200


@v2_bp.route('/practice/attempts/<int:attempt_id>/submit', methods=['POST'])
@jwt_required()
def submit_practice_quiz(attempt_id):
    """Submit practice quiz answers and return graded results with explanations."""
    from models import PracticeAttempt, PracticeQuestion
    ctx = get_auth_context()
    data = request.get_json() or {}
    
    attempt = PracticeAttempt.query.get(attempt_id)
    if not attempt:
        return jsonify({'msg': 'Attempt not found'}), 404
    
    if attempt.student_id != ctx['user_id']:
        return jsonify({'msg': 'Unauthorized'}), 403
    
    if attempt.submitted_at:
        return jsonify({'msg': 'Quiz already submitted'}), 400
    
    # Grade the answers
    answers = data.get('answers', {})  # {question_id: selected_option}
    correct_count = 0
    results = []
    
    for question_id_str, selected_option in answers.items():
        question = PracticeQuestion.query.get(int(question_id_str))
        if question and question.subject_id == attempt.subject_id:
            is_correct = (selected_option.upper() == question.correct_option.upper())
            if is_correct:
                correct_count += 1
            
            results.append({
                'question_id': question.id,
                'question_text': question.question_text,
                'option_a': question.option_a,
                'option_b': question.option_b,
                'option_c': question.option_c,
                'option_d': question.option_d,
                'selected_option': selected_option.upper(),
                'correct_option': question.correct_option,
                'is_correct': is_correct,
                'explanation': question.explanation,
                'difficulty': question.difficulty,
            })
    
    # Update attempt record
    attempt.answers = answers
    attempt.correct_answers = correct_count
    attempt.score_percentage = (correct_count / attempt.total_questions * 100) if attempt.total_questions > 0 else 0
    attempt.submitted_at = datetime.utcnow()
    db.session.commit()
    
    return jsonify({
        'attempt_id': attempt.id,
        'total_questions': attempt.total_questions,
        'correct_answers': correct_count,
        'score_percentage': round(attempt.score_percentage, 1),
        'results': results,
    }), 200


@v2_bp.route('/practice/history', methods=['GET'])
@jwt_required()
def get_practice_history():
    """Get student's practice attempt history."""
    from models import PracticeAttempt, PracticeSubject
    ctx = get_auth_context()
    
    if ctx['user_type'] != 'student':
        return jsonify({'msg': 'Practice history only available to students'}), 403
    
    attempts = PracticeAttempt.query.filter_by(student_id=ctx['user_id']).order_by(PracticeAttempt.started_at.desc()).all()
    
    history = []
    for att in attempts:
        subject = PracticeSubject.query.get(att.subject_id)
        history.append({
            **att.to_dict(),
            'subject_name': subject.name if subject else 'Unknown Subject',
            'subject_code': subject.code if subject else 'N/A',
        })
    
    return jsonify(history), 200
