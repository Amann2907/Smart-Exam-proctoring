import os
from datetime import timedelta
from flask import Flask, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager

from config import Config, validate_app_config, utcnow
from migrations_manager import run_non_destructive_migrations
from models import (
    Admin,
    College,
    Department,
    Exam,
    ExamPolicy,
    Examination,
    Faculty,
    Question,
    Student,
    db,
)


def create_app(test_config: dict | None = None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    validate_app_config(app.config)

    if (app.config.get('STORAGE_PROVIDER') or 'local') == 'local':
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Allow SEB cryptographic headers + JWT Authorization header across Vercel/Render origins
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": app.config.get('CORS_ORIGINS', ['*']),
                "allow_headers": [
                    "Content-Type",
                    "Authorization",
                    "X-SafeExamBrowser-ConfigKeyHash",
                    "X-SafeExamBrowser-RequestHash",
                ],
                "expose_headers": ["Content-Disposition"],
            }
        },
    )

    db.init_app(app)
    JWTManager(app)

    # Register blueprints
    from auth import auth_bp
    from api import api_bp
    from api.v2_routes import v2_bp
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(v2_bp, url_prefix='/api/v2')

    @app.route('/health', methods=['GET'])
    def health():
        return jsonify({"status": "healthy", "version": "2.0", "time": utcnow().isoformat()}), 200

    # Run additive migrations, backfill legacy data, and ensure default dev records exist
    with app.app_context():
        run_non_destructive_migrations()
        if not app.config.get('TESTING'):
            seed_data()

    return app


def seed_data():
    default_college = College.query.filter_by(code='DEFAULT').first()
    if not default_college:
        default_college = College(
            name='Default Institution',
            code='DEFAULT',
            domain='exam.com',
            timezone='UTC',
            status='active',
        )
        db.session.add(default_college)
        db.session.flush()

    default_dept = Department.query.filter_by(college_id=default_college.id, code='CS').first()
    if not default_dept:
        default_dept = Department(
            college_id=default_college.id,
            code='CS',
            name='Computer Science & Engineering',
        )
        db.session.add(default_dept)
        db.session.flush()

    # 1. Create Default Admin / Super Admin if not exists
    admin = Admin.query.filter_by(email='admin@exam.com').first()
    if not admin:
        admin = Admin(
            name='Dr. Sarah Jenkins',
            email='admin@exam.com',
            role='superadmin',
        )
        admin.set_password('password123')
        db.session.add(admin)
        db.session.flush()

    super_fac = Faculty.query.filter_by(email='admin@exam.com').first()
    if not super_fac:
        super_fac = Faculty(
            college_id=None,
            legacy_admin_id=admin.id,
            employee_id='EMP-0001',
            name=admin.name,
            email=admin.email,
            password_hash=admin.password_hash,
            role='super_admin',
            status='active',
        )
        db.session.add(super_fac)
        db.session.flush()

    # 2. Create Default Student if not exists
    student = Student.query.filter_by(email='student@exam.com').first()
    if not student:
        student = Student(
            college_id=default_college.id,
            department_id=default_dept.id,
            roll_number='2026CS8012',
            name='Alex Rivera',
            email='student@exam.com',
            semester='Sem 6',
            batch_year='2026',
        )
        student.set_password('password123')
        db.session.add(student)
        db.session.flush()

    # 3. Create Default Exam + Examination if none exist
    if Exam.query.count() == 0 and Examination.query.count() == 0:
        now = utcnow()
        exam = Exam(
            title="Computer Science 101 - Final Examination",
            description="This is the final proctored exam covering data structures, networking basics, and simple algorithms.",
            duration_minutes=60,
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(days=7),
            created_by=admin.id,
        )
        db.session.add(exam)
        db.session.flush()

        new_ex = Examination(
            college_id=default_college.id,
            department_id=default_dept.id,
            legacy_exam_id=exam.id,
            course_code='CS101',
            course_name='Data Structures & Networks',
            title=exam.title,
            description=exam.description,
            duration_minutes=60,
            start_time=exam.start_time,
            end_time=exam.end_time,
            status='published',
            created_by_faculty_id=super_fac.id,
        )
        db.session.add(new_ex)
        db.session.flush()
        db.session.add(ExamPolicy(exam_id=new_ex.id, proctoring_mode='standard_browser', require_seb=False))

        q1 = Question(
            exam_id=exam.id,
            examination_id=new_ex.id,
            question_text="What is the worst-case time complexity of searching an element in a Binary Search Tree (BST)?",
            question_type="mcq",
            options={"A": "O(1)", "B": "O(log n)", "C": "O(n)", "D": "O(n log n)"},
            correct_answer="C",
            points=2,
            order_index=0,
        )
        q2 = Question(
            exam_id=exam.id,
            examination_id=new_ex.id,
            question_text="Explain the primary differences between TCP (Transmission Control Protocol) and UDP (User Datagram Protocol) in computer networks.",
            question_type="subjective",
            correct_answer="TCP is connection-oriented, reliable, and guarantees delivery. UDP is connectionless, fast, and does not guarantee packet delivery.",
            points=5,
            order_index=1,
        )
        q3 = Question(
            exam_id=exam.id,
            examination_id=new_ex.id,
            question_text="Write a Python function `reverse_list(head)` that takes the head of a singly linked list and returns the reversed list's head.",
            question_type="coding",
            correct_answer="def reverse_list(head):\n    prev = None\n    curr = head\n    while curr:\n        nxt = curr.next\n        curr.next = prev\n        prev = curr\n        curr = nxt\n    return prev",
            points=8,
            order_index=2,
        )
        db.session.add_all([q1, q2, q3])

    db.session.commit()


if __name__ == '__main__':
    app = create_app()
    port = int(os.environ.get('PORT', '5001'))
    app.run(host='0.0.0.0', port=port, debug=True)
