"""Security, RBAC, encryption, and signed token helpers for AegisProctor 2.0."""

import base64
import hashlib
import json
from functools import wraps
from flask import current_app, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request
from cryptography.fernet import Fernet
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


ROLE_ALIASES = {
    'superadmin': 'super_admin',
    'super_admin': 'super_admin',
    'admin': 'college_admin',
    'college_admin': 'college_admin',
    'exam_controller': 'exam_controller',
    'controller': 'exam_controller',
    'invigilator': 'faculty',
    'faculty': 'faculty',
    'student': 'student',
}

STAFF_ROLES = {'super_admin', 'college_admin', 'exam_controller', 'faculty'}
ALL_ROLES = STAFF_ROLES | {'student'}


def normalize_role(role: str) -> str:
    """Map legacy and external role strings to canonical AegisProctor 2.0 roles."""
    if not role:
        return 'student'
    return ROLE_ALIASES.get(str(role).strip().lower(), 'student')


def _get_fernet() -> Fernet:
    """Return a Fernet instance using FERNET_ENCRYPTION_KEY or deterministic dev fallback."""
    configured = current_app.config.get('FERNET_ENCRYPTION_KEY')
    if configured:
        key_bytes = configured.encode('utf-8') if isinstance(configured, str) else configured
        return Fernet(key_bytes)
    secret = current_app.config['SECRET_KEY'].encode('utf-8')
    derived = base64.urlsafe_b64encode(hashlib.sha256(secret).digest())
    return Fernet(derived)


def encrypt_secret_dict(payload: dict) -> str:
    """Encrypt a dictionary of integration credentials using Fernet."""
    if not payload:
        return ''
    raw = json.dumps(payload).encode('utf-8')
    return _get_fernet().encrypt(raw).decode('utf-8')


def decrypt_secret_dict(token_str: str) -> dict:
    """Decrypt a Fernet-encrypted credential payload back to a dictionary."""
    if not token_str:
        return {}
    raw = _get_fernet().decrypt(token_str.encode('utf-8'))
    return json.loads(raw.decode('utf-8'))


def create_signed_token(payload: dict, salt: str = 'aegis-action') -> str:
    """Create a short-lived HMAC-signed token for PDF downloads, evidence, or SEB launch."""
    serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    return serializer.dumps(payload, salt=salt)


def verify_signed_token(token: str, salt: str = 'aegis-action', max_age: int = 300) -> dict | None:
    """Verify a signed token and return its payload or None if invalid/expired."""
    serializer = URLSafeTimedSerializer(current_app.config['SECRET_KEY'])
    try:
        return serializer.loads(token, salt=salt, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None


def get_auth_context() -> dict:
    """Extract normalized identity and claims from the active JWT."""
    raw_identity = get_jwt_identity()
    claims = get_jwt()

    # Support both new string `sub` + additional_claims and legacy dict identity
    if isinstance(raw_identity, dict):
        user_id = raw_identity.get('id')
        role = normalize_role(claims.get('role') or raw_identity.get('role'))
        email = claims.get('email') or raw_identity.get('email')
        college_id = claims.get('college_id') or raw_identity.get('college_id')
        user_type = claims.get('user_type') or ('student' if role == 'student' else 'faculty')
    else:
        try:
            user_id = int(raw_identity)
        except (TypeError, ValueError):
            user_id = raw_identity
        role = normalize_role(claims.get('role'))
        email = claims.get('email')
        college_id = claims.get('college_id')
        user_type = claims.get('user_type') or ('student' if role == 'student' else 'faculty')

    return {
        'user_id': user_id,
        'role': role,
        'email': email,
        'college_id': college_id,
        'user_type': user_type,
    }


def require_roles(*allowed_roles: str):
    """Decorator enforcing JWT authentication and canonical role membership."""
    normalized_allowed = {normalize_role(r) for r in allowed_roles}

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            ctx = get_auth_context()
            if ctx['role'] not in normalized_allowed:
                return jsonify({
                    'msg': 'Forbidden: insufficient role permissions',
                    'required_roles': sorted(normalized_allowed),
                    'current_role': ctx['role'],
                }), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def resolve_college_scope(ctx: dict, requested_college_id=None):
    """
    Resolve effective college_id for tenant isolation.
    Super Admins may filter by requested_college_id or inspect across all colleges (None).
    All other roles are locked to their token's college_id.
    """
    if ctx['role'] == 'super_admin':
        if requested_college_id is None or requested_college_id == '':
            return None
        return int(requested_college_id)
    return ctx['college_id']


def record_audit_log(db_session, ctx_or_actor: dict | None, action: str,
                     entity_type: str = None, entity_id: int | str = None,
                     old_value=None, new_value=None, college_id: int = None):
    """Write a structured entry to audit_logs (and legacy activity_logs when safe)."""
    from models import AuditLog

    actor_id = (ctx_or_actor or {}).get('user_id') or 0
    actor_role = (ctx_or_actor or {}).get('role') or 'system'
    effective_college_id = college_id if college_id is not None else (ctx_or_actor or {}).get('college_id')

    entry = AuditLog(
        college_id=effective_college_id,
        actor_id=int(actor_id) if str(actor_id).isdigit() else 0,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        old_value_json=json.dumps(old_value, default=str) if old_value is not None else None,
        new_value_json=json.dumps(new_value, default=str) if new_value is not None else None,
        ip_address=request.headers.get('X-Forwarded-For', request.remote_addr),
        user_agent=(request.user_agent.string or '')[:255] if request else None,
    )
    db_session.add(entry)
