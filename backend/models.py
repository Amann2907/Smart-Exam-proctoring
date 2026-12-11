from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import json

db = SQLAlchemy()


# ==============================================================================
# LEGACY / CORE COMPATIBILITY MODELS (Preserved for zero data loss)
# ==============================================================================

class Student(db.Model):
    __tablename__ = 'students'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), default='active')  # active, suspended, graduated
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # AegisProctor 2.0 institutional & ERP columns (additive)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='SET NULL'), nullable=True, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id', ondelete='SET NULL'), nullable=True, index=True)
    roll_number = db.Column(db.String(64), nullable=True, index=True)
    registration_no = db.Column(db.String(64), nullable=True, index=True)
    external_erp_id = db.Column(db.String(128), nullable=True, index=True)
    auth_provider = db.Column(db.String(32), default='local')  # local, oidc, erp
    semester = db.Column(db.String(32), nullable=True)
    batch_year = db.Column(db.String(16), nullable=True)
    reference_photo_url = db.Column(db.String(500), nullable=True)
    face_embedding_json = db.Column(db.Text, nullable=True)
    last_synced_at = db.Column(db.DateTime, nullable=True)

    results = db.relationship('Result', backref='student', lazy=True)
    attempts = db.relationship('ExamAttempt', backref='student', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'email': self.email,
            'status': self.status,
            'college_id': self.college_id,
            'department_id': self.department_id,
            'roll_number': self.roll_number,
            'registration_no': self.registration_no,
            'external_erp_id': self.external_erp_id,
            'auth_provider': self.auth_provider or 'local',
            'semester': self.semester,
            'batch_year': self.batch_year,
            'has_face_profile': bool(self.face_embedding_json or self.reference_photo_url),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Admin(db.Model):
    __tablename__ = 'admins'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='invigilator')  # superadmin, invigilator
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    exams = db.relationship('Exam', backref='creator', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'email': self.email,
            'role': self.role,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Exam(db.Model):
    __tablename__ = 'exams'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    duration_minutes = db.Column(db.Integer, nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('admins.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    questions = db.relationship('Question', backref='exam', lazy=True, cascade='all, delete-orphan')
    results = db.relationship('Result', backref='exam', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'duration_minutes': self.duration_minutes,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Question(db.Model):
    __tablename__ = 'questions'
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('exams.id', ondelete='CASCADE'), nullable=True)
    examination_id = db.Column(db.Integer, db.ForeignKey('examinations.id', ondelete='CASCADE'), nullable=True, index=True)
    question_text = db.Column(db.Text, nullable=False)
    question_type = db.Column(db.String(20), nullable=False)  # mcq, subjective, coding
    options_json = db.Column(db.Text, default='null')
    correct_answer = db.Column(db.Text, nullable=False)
    points = db.Column(db.Integer, default=1)
    order_index = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def options(self):
        try:
            return json.loads(self.options_json) if self.options_json else None
        except Exception:
            return None

    @options.setter
    def options(self, val):
        self.options_json = json.dumps(val)

    def to_dict(self):
        return {
            'id': self.id,
            'exam_id': self.examination_id or self.exam_id,
            'examination_id': self.examination_id,
            'question_text': self.question_text,
            'question_type': self.question_type,
            'options': self.options,
            'correct_answer': self.correct_answer,
            'points': self.points,
            'order_index': self.order_index or 0,
        }


class Result(db.Model):
    __tablename__ = 'results'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id', ondelete='CASCADE'), nullable=False)
    exam_id = db.Column(db.Integer, db.ForeignKey('exams.id', ondelete='CASCADE'), nullable=False)
    answers_json = db.Column(db.Text, default='{}')
    score = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(20), default='ongoing')
    suspicious_score = db.Column(db.Float, default=0.0)
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime, nullable=True)

    violations = db.relationship('Violation', backref='result', lazy=True, cascade='all, delete-orphan')

    @property
    def answers(self):
        try:
            return json.loads(self.answers_json) if self.answers_json else {}
        except Exception:
            return {}

    @answers.setter
    def answers(self, val):
        self.answers_json = json.dumps(val)

    def to_dict(self):
        return {
            'id': self.id,
            'student_id': self.student_id,
            'exam_id': self.exam_id,
            'answers': self.answers,
            'score': self.score,
            'status': self.status,
            'suspicious_score': self.suspicious_score,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'submitted_at': self.submitted_at.isoformat() if self.submitted_at else None,
        }


class Violation(db.Model):
    __tablename__ = 'violations'
    id = db.Column(db.Integer, primary_key=True)
    result_id = db.Column(db.Integer, db.ForeignKey('results.id', ondelete='CASCADE'), nullable=False)
    violation_type = db.Column(db.String(50), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    screenshot_url = db.Column(db.String(255), nullable=True)
    severity = db.Column(db.String(20), default='medium')

    def to_dict(self):
        return {
            'id': self.id,
            'result_id': self.result_id,
            'violation_type': self.violation_type,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'screenshot_url': self.screenshot_url,
            'severity': self.severity,
        }


class ActivityLog(db.Model):
    __tablename__ = 'activity_logs'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False)
    user_role = db.Column(db.String(20), nullable=False)
    action = db.Column(db.Text, nullable=False)
    ip_address = db.Column(db.String(45), nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_role': self.user_role,
            'action': self.action,
            'ip_address': self.ip_address,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
        }


# ==============================================================================
# AEGISPROCTOR 2.0 TARGET MODELS
# ==============================================================================

class College(db.Model):
    __tablename__ = 'colleges'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    domain = db.Column(db.String(120), unique=True, nullable=True)
    timezone = db.Column(db.String(64), default='UTC')
    status = db.Column(db.String(20), default='active')  # active, suspended
    logo_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    integrations = db.relationship('CollegeIntegration', backref='college', lazy=True, cascade='all, delete-orphan')
    departments = db.relationship('Department', backref='college', lazy=True, cascade='all, delete-orphan')
    courses = db.relationship('Course', backref='college', lazy=True, cascade='all, delete-orphan')
    faculty_members = db.relationship('Faculty', backref='college', lazy=True)
    students = db.relationship('Student', backref='college', lazy=True)
    examinations = db.relationship('Examination', backref='college', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'code': self.code,
            'domain': self.domain,
            'timezone': self.timezone,
            'status': self.status,
            'logo_url': self.logo_url,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class CollegeIntegration(db.Model):
    __tablename__ = 'college_integrations'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='CASCADE'), nullable=False, index=True)
    erp_vendor = db.Column(db.String(80), default='generic')
    integration_mode = db.Column(db.String(32), default='csv_import')  # rest_api, oidc_sso, csv_import, hybrid
    base_url = db.Column(db.String(500), nullable=True)
    auth_type = db.Column(db.String(32), default='bearer')  # bearer, api_key, basic, oauth2_client_credentials
    encrypted_credentials = db.Column(db.Text, nullable=True)
    oidc_issuer = db.Column(db.String(500), nullable=True)
    oidc_client_id = db.Column(db.String(255), nullable=True)
    field_mapping_json = db.Column(db.Text, default='{}')
    sync_schedule_cron = db.Column(db.String(64), default='0 */6 * * *')
    last_sync_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    sync_logs = db.relationship('SynchronizationLog', backref='integration', lazy=True)

    @property
    def field_mapping(self):
        try:
            return json.loads(self.field_mapping_json) if self.field_mapping_json else {}
        except Exception:
            return {}

    @field_mapping.setter
    def field_mapping(self, val):
        self.field_mapping_json = json.dumps(val or {})

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'erp_vendor': self.erp_vendor,
            'integration_mode': self.integration_mode,
            'base_url': self.base_url,
            'auth_type': self.auth_type,
            'has_credentials': bool(self.encrypted_credentials),
            'oidc_issuer': self.oidc_issuer,
            'oidc_client_id': self.oidc_client_id,
            'field_mapping': self.field_mapping,
            'sync_schedule_cron': self.sync_schedule_cron,
            'last_sync_at': self.last_sync_at.isoformat() if self.last_sync_at else None,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Department(db.Model):
    __tablename__ = 'departments'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='CASCADE'), nullable=False, index=True)
    code = db.Column(db.String(64), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    external_erp_id = db.Column(db.String(128), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('college_id', 'code', name='uq_department_college_code'),)

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'code': self.code,
            'name': self.name,
            'external_erp_id': self.external_erp_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Course(db.Model):
    __tablename__ = 'courses'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='CASCADE'), nullable=False, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id', ondelete='SET NULL'), nullable=True, index=True)
    code = db.Column(db.String(64), nullable=False)
    name = db.Column(db.String(180), nullable=False)
    semester = db.Column(db.String(32), nullable=True)
    credits = db.Column(db.Integer, default=3)
    external_erp_id = db.Column(db.String(128), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('college_id', 'code', name='uq_course_college_code'),)

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'department_id': self.department_id,
            'code': self.code,
            'name': self.name,
            'semester': self.semester,
            'credits': self.credits,
            'external_erp_id': self.external_erp_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Faculty(db.Model):
    __tablename__ = 'faculty'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='SET NULL'), nullable=True, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id', ondelete='SET NULL'), nullable=True, index=True)
    legacy_admin_id = db.Column(db.Integer, nullable=True, index=True)
    employee_id = db.Column(db.String(64), nullable=True, index=True)
    external_erp_id = db.Column(db.String(128), nullable=True, index=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    # Canonical roles: super_admin, college_admin, exam_controller, faculty
    role = db.Column(db.String(32), default='faculty', nullable=False)
    auth_provider = db.Column(db.String(32), default='local')
    status = db.Column(db.String(20), default='active')  # active, suspended
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'department_id': self.department_id,
            'employee_id': self.employee_id,
            'external_erp_id': self.external_erp_id,
            'name': self.name,
            'email': self.email,
            'role': self.role,
            'auth_provider': self.auth_provider,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Examination(db.Model):
    __tablename__ = 'examinations'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='CASCADE'), nullable=False, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id', ondelete='SET NULL'), nullable=True, index=True)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id', ondelete='SET NULL'), nullable=True, index=True)
    legacy_exam_id = db.Column(db.Integer, nullable=True, index=True)
    course_code = db.Column(db.String(64), nullable=True)
    course_name = db.Column(db.String(150), nullable=True)
    external_erp_exam_id = db.Column(db.String(128), nullable=True, index=True)
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text)
    duration_minutes = db.Column(db.Integer, nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(24), default='published')  # draft, published, active, completed, archived
    created_by_faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    policy = db.relationship('ExamPolicy', backref='examination', uselist=False, lazy=True, cascade='all, delete-orphan')
    questions = db.relationship('Question', backref='examination', lazy=True, foreign_keys='Question.examination_id')
    assignments = db.relationship('ExamAssignment', backref='examination', lazy=True, cascade='all, delete-orphan')
    attempts = db.relationship('ExamAttempt', backref='examination', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'department_id': self.department_id,
            'course_id': self.course_id,
            'legacy_exam_id': self.legacy_exam_id,
            'course_code': self.course_code,
            'course_name': self.course_name,
            'external_erp_exam_id': self.external_erp_exam_id,
            'title': self.title,
            'description': self.description,
            'duration_minutes': self.duration_minutes,
            'start_time': self.start_time.isoformat() if self.start_time else None,
            'end_time': self.end_time.isoformat() if self.end_time else None,
            'status': self.status,
            'created_by_faculty_id': self.created_by_faculty_id,
            'policy': self.policy.to_dict() if self.policy else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ExamPolicy(db.Model):
    __tablename__ = 'exam_policies'
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('examinations.id', ondelete='CASCADE'), unique=True, nullable=False)
    proctoring_mode = db.Column(db.String(32), default='standard_browser')  # standard_browser, seb_strict, hybrid
    require_seb = db.Column(db.Boolean, default=False)
    seb_allow_fallback_standard_browser = db.Column(db.Boolean, default=False)
    seb_config_key = db.Column(db.String(128), nullable=True)
    seb_browser_exam_keys_json = db.Column(db.Text, default='[]')
    seb_quit_url = db.Column(db.String(500), nullable=True)
    seb_quit_password = db.Column(db.String(128), nullable=True)
    require_webcam = db.Column(db.Boolean, default=True)
    require_mic = db.Column(db.Boolean, default=True)
    require_face_verification = db.Column(db.Boolean, default=True)
    require_fullscreen = db.Column(db.Boolean, default=True)
    allow_copy_paste = db.Column(db.Boolean, default=False)
    max_tab_switches = db.Column(db.Integer, default=3)
    max_warnings_auto_submit = db.Column(db.Integer, default=5)
    suspicion_flag_threshold = db.Column(db.Float, default=80.0)
    ai_frame_interval_sec = db.Column(db.Integer, default=5)
    max_attempts = db.Column(db.Integer, default=1)
    release_results_to_students = db.Column(db.Boolean, default=True)

    @property
    def seb_browser_exam_keys(self):
        try:
            return json.loads(self.seb_browser_exam_keys_json) if self.seb_browser_exam_keys_json else []
        except Exception:
            return []

    @seb_browser_exam_keys.setter
    def seb_browser_exam_keys(self, val):
        self.seb_browser_exam_keys_json = json.dumps(val or [])

    def to_dict(self):
        return {
            'id': self.id,
            'exam_id': self.exam_id,
            'proctoring_mode': self.proctoring_mode,
            'require_seb': bool(self.require_seb),
            'seb_allow_fallback_standard_browser': bool(self.seb_allow_fallback_standard_browser),
            'seb_config_key': self.seb_config_key,
            'seb_browser_exam_keys': self.seb_browser_exam_keys,
            'seb_quit_url': self.seb_quit_url,
            'require_webcam': bool(self.require_webcam),
            'require_mic': bool(self.require_mic),
            'require_face_verification': bool(self.require_face_verification),
            'require_fullscreen': bool(self.require_fullscreen),
            'allow_copy_paste': bool(self.allow_copy_paste),
            'max_tab_switches': self.max_tab_switches,
            'max_warnings_auto_submit': self.max_warnings_auto_submit,
            'suspicion_flag_threshold': self.suspicion_flag_threshold,
            'ai_frame_interval_sec': self.ai_frame_interval_sec,
            'max_attempts': self.max_attempts,
            'release_results_to_students': bool(self.release_results_to_students),
        }


class ExamAssignment(db.Model):
    __tablename__ = 'exam_assignments'
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('examinations.id', ondelete='CASCADE'), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id', ondelete='CASCADE'), nullable=False, index=True)
    assigned_by = db.Column(db.Integer, db.ForeignKey('faculty.id', ondelete='SET NULL'), nullable=True)
    eligibility_status = db.Column(db.String(24), default='eligible')  # eligible, exempt, barred
    custom_duration_minutes = db.Column(db.Integer, nullable=True)
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('exam_id', 'student_id', name='uq_exam_assignment'),)

    def to_dict(self):
        return {
            'id': self.id,
            'exam_id': self.exam_id,
            'student_id': self.student_id,
            'assigned_by': self.assigned_by,
            'eligibility_status': self.eligibility_status,
            'custom_duration_minutes': self.custom_duration_minutes,
            'assigned_at': self.assigned_at.isoformat() if self.assigned_at else None,
        }


class ExamAttempt(db.Model):
    __tablename__ = 'exam_attempts'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='CASCADE'), nullable=False, index=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('examinations.id', ondelete='CASCADE'), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id', ondelete='CASCADE'), nullable=False, index=True)
    legacy_result_id = db.Column(db.Integer, nullable=True, index=True)
    attempt_number = db.Column(db.Integer, default=1)
    # Attempt lifecycle: in_progress, submitted, auto_submitted, terminated, finalized
    status = db.Column(db.String(24), default='in_progress', index=True)
    # Separate integrity flag so flagged students can still complete/submit exam
    integrity_status = db.Column(db.String(24), default='clean')  # clean, warning, flagged, cleared, disqualified
    launch_mode = db.Column(db.String(32), default='standard_browser')  # standard_browser, seb
    seb_verified = db.Column(db.Boolean, default=False)
    seb_config_key_hash = db.Column(db.String(128), nullable=True)
    session_token_jti = db.Column(db.String(64), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    user_agent = db.Column(db.String(255), nullable=True)
    suspicious_score = db.Column(db.Float, default=0.0)
    auto_score = db.Column(db.Float, default=0.0)
    final_score = db.Column(db.Float, default=0.0)
    warning_count = db.Column(db.Integer, default=0)
    tab_switch_count = db.Column(db.Integer, default=0)
    pending_warning_message = db.Column(db.Text, nullable=True)
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_heartbeat_at = db.Column(db.DateTime, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime, nullable=True)

    answers = db.relationship('Answer', backref='attempt', lazy=True, cascade='all, delete-orphan')
    violation_events = db.relationship('ViolationEvent', backref='attempt', lazy=True, cascade='all, delete-orphan')
    reviews = db.relationship('FacultyReview', backref='attempt', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'exam_id': self.exam_id,
            'student_id': self.student_id,
            'attempt_number': self.attempt_number,
            'status': self.status,
            'integrity_status': self.integrity_status,
            'launch_mode': self.launch_mode,
            'seb_verified': bool(self.seb_verified),
            'suspicious_score': self.suspicious_score,
            'auto_score': self.auto_score,
            'final_score': self.final_score,
            'warning_count': self.warning_count,
            'tab_switch_count': self.tab_switch_count,
            'pending_warning_message': self.pending_warning_message,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'last_heartbeat_at': self.last_heartbeat_at.isoformat() if self.last_heartbeat_at else None,
            'submitted_at': self.submitted_at.isoformat() if self.submitted_at else None,
        }


class Answer(db.Model):
    __tablename__ = 'answers'
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('exam_attempts.id', ondelete='CASCADE'), nullable=False, index=True)
    question_id = db.Column(db.Integer, db.ForeignKey('questions.id', ondelete='CASCADE'), nullable=False, index=True)
    answer_text = db.Column(db.Text, nullable=True)
    coding_language = db.Column(db.String(32), nullable=True)
    is_correct = db.Column(db.Boolean, nullable=True)
    marks_awarded = db.Column(db.Float, default=0.0)
    graded_by_faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id', ondelete='SET NULL'), nullable=True)
    saved_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('attempt_id', 'question_id', name='uq_attempt_question_answer'),)

    def to_dict(self):
        return {
            'id': self.id,
            'attempt_id': self.attempt_id,
            'question_id': self.question_id,
            'answer_text': self.answer_text,
            'coding_language': self.coding_language,
            'is_correct': self.is_correct,
            'marks_awarded': self.marks_awarded,
            'graded_by_faculty_id': self.graded_by_faculty_id,
            'saved_at': self.saved_at.isoformat() if self.saved_at else None,
        }


class ViolationEvent(db.Model):
    __tablename__ = 'violation_events'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='CASCADE'), nullable=False, index=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('examinations.id', ondelete='CASCADE'), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id', ondelete='CASCADE'), nullable=False, index=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('exam_attempts.id', ondelete='CASCADE'), nullable=False, index=True)
    legacy_violation_id = db.Column(db.Integer, nullable=True, index=True)
    source = db.Column(db.String(32), default='ai_cv')  # ai_cv, browser_security, seb_client
    violation_type = db.Column(db.String(64), nullable=False, index=True)
    severity = db.Column(db.String(20), default='medium')  # low, medium, high, critical
    confidence = db.Column(db.Float, nullable=True)
    review_status = db.Column(db.String(24), default='pending')  # pending, confirmed, dismissed
    metadata_json = db.Column(db.Text, default='{}')
    occurred_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    evidences = db.relationship('EvidenceReference', backref='violation_event', lazy=True, cascade='all, delete-orphan')

    @property
    def metadata_dict(self):
        try:
            return json.loads(self.metadata_json) if self.metadata_json else {}
        except Exception:
            return {}

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'exam_id': self.exam_id,
            'student_id': self.student_id,
            'attempt_id': self.attempt_id,
            'source': self.source,
            'violation_type': self.violation_type,
            'severity': self.severity,
            'confidence': self.confidence,
            'review_status': self.review_status,
            'metadata': self.metadata_dict,
            'occurred_at': self.occurred_at.isoformat() if self.occurred_at else None,
            'evidences': [e.to_dict() for e in self.evidences],
        }


class EvidenceReference(db.Model):
    __tablename__ = 'evidence_references'
    id = db.Column(db.Integer, primary_key=True)
    violation_event_id = db.Column(db.Integer, db.ForeignKey('violation_events.id', ondelete='CASCADE'), nullable=False, index=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('exam_attempts.id', ondelete='CASCADE'), nullable=False, index=True)
    storage_provider = db.Column(db.String(32), default='local')  # local, s3, r2, cloudinary
    object_key = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(64), default='image/jpeg')
    sha256_checksum = db.Column(db.String(64), nullable=True)
    file_size_bytes = db.Column(db.Integer, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'violation_event_id': self.violation_event_id,
            'attempt_id': self.attempt_id,
            'storage_provider': self.storage_provider,
            'object_key': self.object_key,
            'mime_type': self.mime_type,
            'sha256_checksum': self.sha256_checksum,
            'file_size_bytes': self.file_size_bytes,
            'url': f"/api/v2/evidence/{self.id}",
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class FacultyReview(db.Model):
    __tablename__ = 'faculty_reviews'
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey('exam_attempts.id', ondelete='CASCADE'), nullable=False, index=True)
    violation_event_id = db.Column(db.Integer, db.ForeignKey('violation_events.id', ondelete='SET NULL'), nullable=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('faculty.id', ondelete='SET NULL'), nullable=True)
    decision = db.Column(db.String(32), nullable=False)  # confirmed_violation, false_positive, cleared, disqualified, score_override
    score_override = db.Column(db.Float, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    reviewed_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'attempt_id': self.attempt_id,
            'violation_event_id': self.violation_event_id,
            'reviewer_id': self.reviewer_id,
            'decision': self.decision,
            'score_override': self.score_override,
            'notes': self.notes,
            'reviewed_at': self.reviewed_at.isoformat() if self.reviewed_at else None,
        }


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='SET NULL'), nullable=True, index=True)
    actor_id = db.Column(db.Integer, nullable=False)
    actor_role = db.Column(db.String(32), nullable=False)
    action = db.Column(db.String(255), nullable=False)
    entity_type = db.Column(db.String(64), nullable=True)
    entity_id = db.Column(db.String(64), nullable=True)
    old_value_json = db.Column(db.Text, nullable=True)
    new_value_json = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    user_agent = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'actor_id': self.actor_id,
            'actor_role': self.actor_role,
            'action': self.action,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'old_value': json.loads(self.old_value_json) if self.old_value_json else None,
            'new_value': json.loads(self.new_value_json) if self.new_value_json else None,
            'ip_address': self.ip_address,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class SynchronizationLog(db.Model):
    __tablename__ = 'synchronization_logs'
    id = db.Column(db.Integer, primary_key=True)
    college_id = db.Column(db.Integer, db.ForeignKey('colleges.id', ondelete='CASCADE'), nullable=False, index=True)
    integration_id = db.Column(db.Integer, db.ForeignKey('college_integrations.id', ondelete='SET NULL'), nullable=True)
    sync_type = db.Column(db.String(32), nullable=False)  # departments, courses, students, examinations, assignments, csv_import
    triggered_by = db.Column(db.String(32), default='manual')  # manual, scheduler, webhook
    status = db.Column(db.String(24), default='running')  # running, success, partial, failed
    records_processed = db.Column(db.Integer, default=0)
    records_created = db.Column(db.Integer, default=0)
    records_updated = db.Column(db.Integer, default=0)
    records_failed = db.Column(db.Integer, default=0)
    error_summary_json = db.Column(db.Text, default='[]')
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    completed_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {
            'id': self.id,
            'college_id': self.college_id,
            'integration_id': self.integration_id,
            'sync_type': self.sync_type,
            'triggered_by': self.triggered_by,
            'status': self.status,
            'records_processed': self.records_processed,
            'records_created': self.records_created,
            'records_updated': self.records_updated,
            'records_failed': self.records_failed,
            'errors': json.loads(self.error_summary_json) if self.error_summary_json else [],
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
        }


# ==============================================================================
# PRACTICE TESTS MODULE (Separate from Proctored Examinations)
# ==============================================================================

class PracticeSubject(db.Model):
    __tablename__ = 'practice_subjects'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    icon = db.Column(db.String(50), default='BookOpen')
    color = db.Column(db.String(20), default='blue')
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    questions = db.relationship('PracticeQuestion', backref='subject', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'code': self.code,
            'name': self.name,
            'description': self.description,
            'icon': self.icon,
            'color': self.color,
            'is_active': self.is_active,
            'question_count': len(self.questions),
        }


class PracticeQuestion(db.Model):
    __tablename__ = 'practice_questions'
    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(db.Integer, db.ForeignKey('practice_subjects.id', ondelete='CASCADE'), nullable=False, index=True)
    question_text = db.Column(db.Text, nullable=False)
    option_a = db.Column(db.String(500), nullable=False)
    option_b = db.Column(db.String(500), nullable=False)
    option_c = db.Column(db.String(500), nullable=False)
    option_d = db.Column(db.String(500), nullable=False)
    correct_option = db.Column(db.String(1), nullable=False)  # A, B, C, or D
    explanation = db.Column(db.Text, nullable=False)
    difficulty = db.Column(db.String(20), default='medium')  # easy, medium, hard
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self, include_answer=False):
        base = {
            'id': self.id,
            'subject_id': self.subject_id,
            'question_text': self.question_text,
            'option_a': self.option_a,
            'option_b': self.option_b,
            'option_c': self.option_c,
            'option_d': self.option_d,
            'difficulty': self.difficulty,
        }
        if include_answer:
            base['correct_option'] = self.correct_option
            base['explanation'] = self.explanation
        return base


class PracticeAttempt(db.Model):
    __tablename__ = 'practice_attempts'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id', ondelete='CASCADE'), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey('practice_subjects.id', ondelete='CASCADE'), nullable=False, index=True)
    total_questions = db.Column(db.Integer, default=0)
    correct_answers = db.Column(db.Integer, default=0)
    score_percentage = db.Column(db.Float, default=0.0)
    answers_json = db.Column(db.Text, default='{}')  # {question_id: selected_option}
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime, nullable=True)

    @property
    def answers(self):
        try:
            return json.loads(self.answers_json) if self.answers_json else {}
        except Exception:
            return {}

    @answers.setter
    def answers(self, val):
        self.answers_json = json.dumps(val or {})

    def to_dict(self):
        return {
            'id': self.id,
            'student_id': self.student_id,
            'subject_id': self.subject_id,
            'total_questions': self.total_questions,
            'correct_answers': self.correct_answers,
            'score_percentage': round(self.score_percentage, 1),
            'answers': self.answers,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'submitted_at': self.submitted_at.isoformat() if self.submitted_at else None,
        }
