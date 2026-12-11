"""
Centralized Environment Configuration & Startup Validation for AegisProctor 2.0.
Reads all secrets strictly from environment variables (or local .env in dev).
"""

import base64
import os
import secrets
from datetime import datetime, timedelta, UTC
from cryptography.fernet import Fernet

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Load local .env file only for non-overwriting local development convenience
_ENV_PATH = os.path.join(BASE_DIR, '.env')
if os.path.isfile(_ENV_PATH):
    with open(_ENV_PATH, 'r', encoding='utf-8') as _f:
        for _line in _f:
            _line = _line.strip()
            if not _line or _line.startswith('#') or '=' not in _line:
                continue
            _k, _v = _line.split('=', 1)
            _k = _k.strip()
            _v = _v.strip().strip('"').strip("'")
            if _k and _k not in os.environ:
                os.environ[_k] = _v

# Ephemeral dev-only runtime secrets (never reused across restarts or production)
_DEV_EPHEMERAL_SECRET = secrets.token_urlsafe(48)
_DEV_EPHEMERAL_JWT_SECRET = secrets.token_urlsafe(48)

PLACEHOLDER_SECRETS = {
    'change-this-to-a-64-char-random-secret-key-for-production',
    'change-this-to-a-64-char-jwt-secret-key-for-production',
    'your-super-secret-key-change-me',
    'jwt-secret-key-change-me-for-production',
    'smart-exam-proctoring-super-secret-key-12345',
    'jwt-proctoring-secret-key-54321',
}


class ConfigValidationError(RuntimeError):
    """Raised when required environment configuration is missing or invalid."""


def is_production_env(config_map: dict | None = None) -> bool:
    """Return True if running in production mode (Render, FLASK_ENV=production, or strict mode)."""
    env = config_map or os.environ
    return (
        str(env.get('FLASK_ENV', '')).lower() == 'production'
        or str(env.get('APP_ENV', '')).lower() == 'production'
        or str(env.get('RENDER', '')).lower() == 'true'
        or str(env.get('AEGIS_STRICT_CONFIG', '')).lower() == 'true'
    )


def build_database_uri(env=None) -> str:
    """Resolve SQLAlchemy database URI from DATABASE_URL or DB_* fields."""
    src = env or os.environ
    database_url = (src.get('DATABASE_URL') or '').strip()
    if database_url:
        if database_url.startswith('mysql://'):
            return database_url.replace('mysql://', 'mysql+pymysql://', 1)
        return database_url

    db_type = (src.get('DB_TYPE') or 'sqlite').strip().lower()
    if db_type == 'mysql':
        user = src.get('DB_USER', 'root')
        pw = src.get('DB_PASSWORD', '')
        host = src.get('DB_HOST', 'localhost')
        port = src.get('DB_PORT', '3306')
        name = src.get('DB_NAME', 'smart_proctoring')
        return f"mysql+pymysql://{user}:{pw}@{host}:{port}/{name}?charset=utf8mb4"

    return f"sqlite:///{os.path.join(BASE_DIR, 'proctoring.db')}"


def parse_cors_origins(raw_origins: str | None, strict_prod: bool = False) -> list[str]:
    """Parse comma-separated CORS origins; reject wildcard '*' in production."""
    if not raw_origins:
        return [] if strict_prod else ['http://localhost:5173', 'http://127.0.0.1:5173']
    items = [o.strip().rstrip('/') for o in raw_origins.split(',') if o.strip()]
    return items


def validate_storage_configuration(cfg: dict, strict_prod: bool) -> list[str]:
    """Validate STORAGE_PROVIDER and its required credentials."""
    errors = []
    provider = (cfg.get('STORAGE_PROVIDER') or ('local' if not strict_prod else '')).strip().lower()
    valid_providers = {'r2', 's3', 'cloudinary', 'local'}

    if not provider:
        errors.append("STORAGE_PROVIDER is required in production (supported: r2, s3, cloudinary).")
        return errors
    if provider not in valid_providers:
        errors.append(f"Unsupported STORAGE_PROVIDER '{provider}'. Expected one of: r2, s3, cloudinary, local.")
        return errors

    if strict_prod and provider == 'local':
        # Allow local storage on Render if disk is mounted
        if not os.environ.get('RENDER_DISK_PATH'):
            errors.append(
                "STORAGE_PROVIDER='local' requires a Render persistent disk mount. "
                "Configure 'r2', 's3', or 'cloudinary' for cloud storage, or add a disk to your Render service."
            )

    if provider in ('r2', 's3'):
        required = ['STORAGE_BUCKET', 'STORAGE_ACCESS_KEY', 'STORAGE_SECRET_KEY']
        if provider == 'r2':
            required.append('STORAGE_ENDPOINT')
        for key in required:
            if not (cfg.get(key) or '').strip():
                errors.append(f"{key} is required when STORAGE_PROVIDER='{provider}'.")
    elif provider == 'cloudinary':
        for key in ('STORAGE_BUCKET', 'STORAGE_ACCESS_KEY', 'STORAGE_SECRET_KEY'):
            if not (cfg.get(key) or '').strip():
                errors.append(
                    f"{key} is required when STORAGE_PROVIDER='cloudinary' "
                    "(STORAGE_BUCKET=cloud_name, STORAGE_ACCESS_KEY=api_key, STORAGE_SECRET_KEY=api_secret)."
                )
    return errors


def validate_app_config(app_config: dict) -> None:
    """
    Validate environment configuration on startup.
    In production mode, fails fast with detailed errors for any missing/weak/invalid variables.
    Always validates explicit cloud storage credentials if a cloud STORAGE_PROVIDER is chosen.
    """
    if app_config.get('TESTING'):
        return

    strict = is_production_env(app_config) or is_production_env()
    errors = []

    secret_key = (app_config.get('SECRET_KEY') or '').strip()
    jwt_secret = (app_config.get('JWT_SECRET_KEY') or '').strip()
    fernet_key = (app_config.get('FERNET_ENCRYPTION_KEY') or '').strip()
    db_uri = (app_config.get('SQLALCHEMY_DATABASE_URI') or '').strip()
    cors_origins = app_config.get('CORS_ORIGINS') or []

    if strict:
        if not secret_key or secret_key in PLACEHOLDER_SECRETS or len(secret_key) < 32:
            errors.append("SECRET_KEY must be set to a unique >=32-character secret in production.")
        if not jwt_secret or jwt_secret in PLACEHOLDER_SECRETS or len(jwt_secret) < 32:
            errors.append("JWT_SECRET_KEY must be set to a unique >=32-character secret in production.")
        if not fernet_key:
            errors.append("FERNET_ENCRYPTION_KEY is required in production to encrypt ERP/OIDC credentials.")
        else:
            try:
                Fernet(fernet_key.encode('utf-8'))
            except Exception:
                errors.append("FERNET_ENCRYPTION_KEY is invalid (must be a 32-byte URL-safe base64 Fernet key).")

        if not db_uri or db_uri.startswith('sqlite'):
            errors.append("DATABASE_URL (PostgreSQL or MySQL) is required in production; SQLite is not permitted on Render.")
        elif 'postgresql' not in db_uri and 'mysql' not in db_uri:
            errors.append("DATABASE_URL must point to a PostgreSQL or MySQL database.")

        if not cors_origins or '*' in cors_origins:
            errors.append("CORS_ORIGINS must explicitly list allowed frontend origin(s) in production (wildcard '*' is forbidden).")
        if not (app_config.get('FRONTEND_URL') or '').strip():
            errors.append("FRONTEND_URL is required in production.")
        if not (app_config.get('BACKEND_PUBLIC_URL') or '').strip():
            errors.append("BACKEND_PUBLIC_URL is required in production.")
    else:
        if fernet_key:
            try:
                Fernet(fernet_key.encode('utf-8'))
            except Exception:
                errors.append("FERNET_ENCRYPTION_KEY is invalid (must be a 32-byte URL-safe base64 Fernet key).")

    # Validate storage credentials whenever strict OR a cloud provider is explicitly selected
    provider = (app_config.get('STORAGE_PROVIDER') or 'local').strip().lower()
    if strict or provider != 'local':
        errors.extend(validate_storage_configuration(app_config, strict))

    if errors:
        raise ConfigValidationError(
            "AegisProctor configuration validation failed:\n - " + "\n - ".join(errors)
        )


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or _DEV_EPHEMERAL_SECRET
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or _DEV_EPHEMERAL_JWT_SECRET
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=int(os.environ.get('JWT_EXPIRES_HOURS', '4')))
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=7)
    JWT_TOKEN_LOCATION = ['headers']

    FERNET_ENCRYPTION_KEY = os.environ.get('FERNET_ENCRYPTION_KEY', '')

    _STRICT = is_production_env()
    CORS_ORIGINS = parse_cors_origins(os.environ.get('CORS_ORIGINS'), strict_prod=_STRICT)

    FRONTEND_URL = (os.environ.get('FRONTEND_URL') or ('' if _STRICT else 'http://localhost:5173')).rstrip('/')
    BACKEND_PUBLIC_URL = (os.environ.get('BACKEND_PUBLIC_URL') or ('' if _STRICT else 'http://localhost:5001')).rstrip('/')

    SQLALCHEMY_DATABASE_URI = build_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {
            'pool_pre_ping': True,
            'pool_recycle': int(os.environ.get('DB_POOL_RECYCLE', '280')),
            'pool_size': int(os.environ.get('DB_POOL_SIZE', '10')),
            'max_overflow': int(os.environ.get('DB_MAX_OVERFLOW', '20')),
            'pool_timeout': int(os.environ.get('DB_POOL_TIMEOUT', '30')),
        }
        if not SQLALCHEMY_DATABASE_URI.startswith('sqlite')
        else {'pool_pre_ping': True}
    )

    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB limit
    STORAGE_PROVIDER = (os.environ.get('STORAGE_PROVIDER') or ('local' if not _STRICT else '')).strip().lower()
    STORAGE_BUCKET = os.environ.get('STORAGE_BUCKET', '')
    STORAGE_REGION = os.environ.get('STORAGE_REGION', 'auto')
    STORAGE_ENDPOINT = os.environ.get('STORAGE_ENDPOINT', '')
    STORAGE_ACCESS_KEY = os.environ.get('STORAGE_ACCESS_KEY', '')
    STORAGE_SECRET_KEY = os.environ.get('STORAGE_SECRET_KEY', '')
    STORAGE_PUBLIC_BASE_URL = os.environ.get('STORAGE_PUBLIC_BASE_URL', '')
    EVIDENCE_RETENTION_DAYS = int(os.environ.get('EVIDENCE_RETENTION_DAYS', '90'))

    ENABLE_YOLO = os.environ.get('ENABLE_YOLO', 'true').lower() == 'true'
    ENABLE_MEDIAPIPE = os.environ.get('ENABLE_MEDIAPIPE', 'true').lower() == 'true'
    AI_VIOLATION_COOLDOWN_SEC = int(os.environ.get('AI_VIOLATION_COOLDOWN_SEC', '10'))


# Utility function for timezone-aware UTC datetime
def utcnow():
    """Return current UTC datetime (replacement for deprecated datetime.utcnow())"""
    return datetime.now(UTC)
