from flask import request, jsonify, send_file, current_app
from flask_jwt_extended import jwt_required
from models import db, Student, Admin, Exam, Question, Result, Violation, ActivityLog
from security import get_auth_context, STAFF_ROLES
from . import api_bp
from datetime import datetime
import json
import os
import base64
import uuid
from io import BytesIO

# Import AI detector singleton
try:
    import sys
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
    from ai.detector import get_detector
except Exception as e:
    print("AI Detector failed to initialize, running in fallback mode:", e)
    get_detector = None

# Import reportlab components for PDF report generation
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors


@api_bp.route('/health', methods=['GET'])
def api_health():
    return jsonify({"status": "healthy", "version": "2.0", "time": datetime.utcnow().isoformat()}), 200


# Decorator to restrict endpoints to staff/admins (supports both 1.0 and 2.0 role names)
def admin_required(fn):
    @jwt_required()
    def wrapper(*args, **kwargs):
        ctx = get_auth_context()
        if ctx['role'] not in STAFF_ROLES:
            return jsonify({"msg": "Admin access required"}), 403
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper

# --- EXAMS ENDPOINTS ---

@api_bp.route('/exams', methods=['GET'])
@jwt_required()
def get_exams():
    ctx = get_auth_context()
    role = ctx['role']
    
    # Students only see exams that are active or scheduled
    if role == 'student':
        exams = Exam.query.order_by(Exam.start_time.asc()).all()
        # Find if student has attempts for these exams
        student_id = ctx['user_id']
        results = Result.query.filter_by(student_id=student_id).all()
        attempts = {r.exam_id: r.status for r in results}
        
        exam_list = []
        for e in exams:
            item = e.to_dict()
            item['attempt_status'] = attempts.get(e.id, 'not_started')
            exam_list.append(item)
        return jsonify(exam_list), 200
    else:
        # Admins see all exams
        exams = Exam.query.all()
        return jsonify([e.to_dict() for e in exams]), 200

@api_bp.route('/exams', methods=['POST'])
@admin_required
def create_exam():
    data = request.get_json() or {}
    title = data.get('title')
    description = data.get('description', '')
    duration_minutes = data.get('duration_minutes')
    start_time_str = data.get('start_time')
    end_time_str = data.get('end_time')
    questions_data = data.get('questions', [])

    if not title or not duration_minutes or not start_time_str or not end_time_str:
        return jsonify({"msg": "Missing required exam fields"}), 400

    try:
        start_time = datetime.fromisoformat(start_time_str.replace('Z', ''))
        end_time = datetime.fromisoformat(end_time_str.replace('Z', ''))
    except ValueError:
        return jsonify({"msg": "Invalid start_time or end_time ISO format"}), 400

    ctx = get_auth_context()
    admin_id = ctx['user_id']

    # Create exam
    exam = Exam(
        title=title,
        description=description,
        duration_minutes=int(duration_minutes),
        start_time=start_time,
        end_time=end_time,
        created_by=None
    )
    db.session.add(exam)
    db.session.flush() # get exam.id

    # Create questions
    for q in questions_data:
        question_text = q.get('question_text')
        question_type = q.get('question_type', 'mcq') # mcq, subjective, coding
        options = q.get('options') # List/dict of options
        correct_answer = q.get('correct_answer', '')
        points = q.get('points', 1)

        if not question_text:
            continue

        question = Question(
            exam_id=exam.id,
            question_text=question_text,
            question_type=question_type,
            correct_answer=correct_answer,
            points=int(points)
        )
        if options:
            question.options = options
        db.session.add(question)

    db.session.commit()
    
    # Audit log
    log = ActivityLog(user_id=admin_id, user_role='admin', action=f"Created exam: '{title}'", ip_address=request.remote_addr)
    db.session.add(log)
    db.session.commit()

    return jsonify({"msg": "Exam created successfully", "exam": exam.to_dict()}), 201

@api_bp.route('/exams/<int:exam_id>', methods=['GET'])
@jwt_required()
def get_exam_detail(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    return jsonify(exam.to_dict()), 200

@api_bp.route('/exams/<int:exam_id>/questions', methods=['GET'])
@jwt_required()
def get_exam_questions(exam_id):
    ctx = get_auth_context()
    student_id = ctx['user_id']
    role = ctx['role']

    exam = Exam.query.get_or_404(exam_id)
    
    # Students get questions and trigger exam initialization
    if role == 'student':
        # Create/find Result attempt record
        result = Result.query.filter_by(student_id=student_id, exam_id=exam_id).first()
        if not result:
            result = Result(student_id=student_id, exam_id=exam_id, status='ongoing', started_at=datetime.utcnow())
            db.session.add(result)
            db.session.commit()
            
            # Log action
            log = ActivityLog(user_id=student_id, user_role='student', action=f"Started exam ID {exam_id}", ip_address=request.remote_addr)
            db.session.add(log)
            db.session.commit()
        elif result.status == 'submitted':
            return jsonify({"msg": "You have already submitted this exam."}), 403

    questions = Question.query.filter_by(exam_id=exam_id).all()
    # Strip correct answers if requested by a student
    res_list = []
    for q in questions:
        q_dict = q.to_dict()
        if role == 'student':
            q_dict.pop('correct_answer', None) # Hide correct answer from students
        res_list.append(q_dict)

    return jsonify({
        "exam": exam.to_dict(),
        "questions": res_list
    }), 200

@api_bp.route('/exams/<int:exam_id>/submit', methods=['POST'])
@jwt_required()
def submit_exam(exam_id):
    ctx = get_auth_context()
    student_id = ctx['user_id']
    role = ctx['role']

    if role != 'student':
        return jsonify({"msg": "Only students can submit exam answers"}), 403

    data = request.get_json() or {}
    answers = data.get('answers', {}) # {"q_id": "answer"}

    result = Result.query.filter_by(student_id=student_id, exam_id=exam_id).filter(Result.status.in_(['ongoing', 'flagged'])).first()
    if not result:
        return jsonify({"msg": "No active exam session found to submit"}), 404

    # Calculate MCQ Score (Auto-grading)
    questions = Question.query.filter_by(exam_id=exam_id).all()
    score = 0.0
    total_points = 0
    for q in questions:
        total_points += q.points
        user_ans = answers.get(str(q.id))
        if user_ans and q.question_type == 'mcq':
            if str(user_ans).strip().lower() == str(q.correct_answer).strip().lower():
                score += q.points

    result.answers = answers
    result.score = score
    result.status = 'submitted'
    result.submitted_at = datetime.utcnow()
    
    db.session.commit()

    # Log action
    log = ActivityLog(user_id=student_id, user_role='student', action=f"Submitted exam ID {exam_id}. Score: {score}/{total_points}", ip_address=request.remote_addr)
    db.session.add(log)
    db.session.commit()

    return jsonify({"msg": "Exam submitted successfully", "score": score, "total_points": total_points}), 200


# --- AI PROCTORING / VIOLATION LOGGING ---

@api_bp.route('/proctor/log-violation', methods=['POST'])
@jwt_required()
def log_violation():
    ctx = get_auth_context()
    student_id = ctx['user_id']

    data = request.get_json() or {}
    exam_id = data.get('exam_id')
    violation_type = data.get('violation_type') # e.g. 'multiple_person', 'tab_switch', etc.
    severity = data.get('severity', 'medium')
    screenshot_b64 = data.get('screenshot') # base64 image data url: "data:image/png;base64,..."

    if not exam_id or not violation_type:
        return jsonify({"msg": "Missing exam_id or violation_type"}), 400

    # Get active result attempt (allow logging even after flagged)
    result = Result.query.filter_by(student_id=student_id, exam_id=exam_id).filter(Result.status.in_(['ongoing', 'flagged'])).first()
    if not result:
        return jsonify({"msg": "No ongoing exam session found for this violation"}), 404

    screenshot_url = None
    if screenshot_b64 and ',' in screenshot_b64:
        try:
            header, encoded = screenshot_b64.split(',', 1)
            file_data = base64.b64decode(encoded)
            
            # Ensure upload dir exists
            os.makedirs(current_app.config['UPLOAD_FOLDER'], exist_ok=True)
            
            filename = f"violation_{result.id}_{uuid.uuid4().hex}.png"
            filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
            
            with open(filepath, 'wb') as f:
                f.write(file_data)
                
            screenshot_url = f"/api/uploads/{filename}"
        except Exception as e:
            print("Failed to save screenshot:", e)

    # Save violation
    violation = Violation(
        result_id=result.id,
        violation_type=violation_type,
        severity=severity,
        screenshot_url=screenshot_url,
        timestamp=datetime.utcnow()
    )
    db.session.add(violation)

    # Increase overall suspicious activity score
    inc = 5.0
    if severity == 'high':
        inc = 20.0
    elif severity == 'medium':
        inc = 10.0
    result.suspicious_score = min(100.0, result.suspicious_score + inc)
    
    # If suspicious score is very high, flag result
    if result.suspicious_score >= 80.0:
        result.status = 'flagged'

    db.session.commit()

    return jsonify({"msg": "Violation logged", "suspicious_score": result.suspicious_score}), 200


# --- ADMIN DASHBOARD & ANALYTICS ---

@api_bp.route('/admin/dashboard-stats', methods=['GET'])
@admin_required
def get_dashboard_stats():
    total_students = Student.query.count()
    total_exams = Exam.query.count()
    
    # Violations metrics
    total_violations = Violation.query.count()
    high_violations = Violation.query.filter_by(severity='high').count()
    
    # Count ongoing exam sessions
    active_exams = Result.query.filter_by(status='ongoing').count()
    
    # Latest 10 violations with student name and exam details
    violations = db.session.query(Violation, Result, Student, Exam).\
        join(Result, Violation.result_id == Result.id).\
        join(Student, Result.student_id == Student.id).\
        join(Exam, Result.exam_id == Exam.id).\
        order_by(Violation.timestamp.desc()).limit(10).all()

    violation_list = []
    for v, r, s, e in violations:
        violation_list.append({
            "id": v.id,
            "student_name": s.name,
            "student_email": s.email,
            "exam_title": e.title,
            "violation_type": v.violation_type,
            "severity": v.severity,
            "timestamp": v.timestamp.isoformat(),
            "screenshot_url": v.screenshot_url
        })

    # Timeline analytics: count violations by date
    # Stub analytics categories
    analytics = {
        "violation_types": {
            "tab_switch": Violation.query.filter_by(violation_type='tab_switch').count(),
            "multiple_person": Violation.query.filter_by(violation_type='multiple_person').count(),
            "mobile_phone": Violation.query.filter_by(violation_type='mobile_phone').count(),
            "eye_gaze_distraction": Violation.query.filter_by(violation_type='eye_gaze_distraction').count(),
            "no_person": Violation.query.filter_by(violation_type='no_person').count(),
            "head_movement": Violation.query.filter_by(violation_type='head_movement').count(),
        },
        "score_distribution": {
            "safe": Result.query.filter(Result.suspicious_score < 30).count(),
            "suspicious": Result.query.filter(Result.suspicious_score.between(30, 70)).count(),
            "critical": Result.query.filter(Result.suspicious_score > 70).count()
        }
    }

    return jsonify({
        "total_students": total_students,
        "total_exams": total_exams,
        "total_violations": total_violations,
        "high_violations": high_violations,
        "active_exams": active_exams,
        "recent_violations": violation_list,
        "analytics": analytics
    }), 200

@api_bp.route('/admin/results', methods=['GET'])
@admin_required
def get_results():
    results = db.session.query(Result, Student, Exam).\
        join(Student, Result.student_id == Student.id).\
        join(Exam, Result.exam_id == Exam.id).\
        order_by(Result.started_at.desc()).all()

    res_list = []
    for r, s, e in results:
        res_list.append({
            "result_id": r.id,
            "student_name": s.name,
            "student_email": s.email,
            "exam_title": e.title,
            "score": r.score,
            "suspicious_score": r.suspicious_score,
            "status": r.status,
            "started_at": r.started_at.isoformat(),
            "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
            "violations_count": len(r.violations)
        })
    return jsonify(res_list), 200

@api_bp.route('/admin/results/<int:result_id>', methods=['GET'])
@admin_required
def get_result_detail(result_id):
    result = Result.query.get_or_404(result_id)
    student = Student.query.get(result.student_id)
    exam = Exam.query.get(result.exam_id)
    violations = Violation.query.filter_by(result_id=result_id).order_by(Violation.timestamp.asc()).all()

    return jsonify({
        "result": result.to_dict(),
        "student": student.to_dict(),
        "exam": exam.to_dict(),
        "violations": [v.to_dict() for v in violations]
    }), 200

@api_bp.route('/admin/results/<int:result_id>/pdf', methods=['GET'])
@admin_required
def generate_pdf_report(result_id):
    result = Result.query.get_or_404(result_id)
    student = Student.query.get(result.student_id)
    exam = Exam.query.get(result.exam_id)
    violations = Violation.query.filter_by(result_id=result_id).order_by(Violation.timestamp.asc()).all()

    # Generate ReportLab PDF
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    
    styles = getSampleStyleSheet()
    
    # Custom Styles
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=24,
        leading=28,
        textColor=colors.HexColor('#2563EB'),
        spaceAfter=15
    )
    
    h2_style = ParagraphStyle(
        'H2',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=16,
        leading=20,
        textColor=colors.HexColor('#7C3AED'),
        spaceBefore=15,
        spaceAfter=10
    )
    
    body_style = styles['Normal']
    
    story = []
    
    # Header Title
    story.append(Paragraph("Smart Exam Proctoring System", title_style))
    story.append(Paragraph("Student Violation & Performance Report", h2_style))
    story.append(Spacer(1, 15))
    
    # Exam & Student Details Table
    details_data = [
        [Paragraph("<b>Student Name:</b>", body_style), Paragraph(student.name, body_style),
         Paragraph("<b>Exam Title:</b>", body_style), Paragraph(exam.title, body_style)],
        [Paragraph("<b>Email:</b>", body_style), Paragraph(student.email, body_style),
         Paragraph("<b>Duration:</b>", body_style), Paragraph(f"{exam.duration_minutes} Mins", body_style)],
        [Paragraph("<b>Score Obtained:</b>", body_style), Paragraph(str(result.score), body_style),
         Paragraph("<b>Submission Date:</b>", body_style), Paragraph(result.submitted_at.strftime('%Y-%m-%d %H:%M:%S') if result.submitted_at else "Incomplete", body_style)],
        [Paragraph("<b>Suspicion Index:</b>", body_style), Paragraph(f"{result.suspicious_score}%", body_style),
         Paragraph("<b>Result Status:</b>", body_style), Paragraph(result.status.upper(), body_style)]
    ]
    
    t_details = Table(details_data, colWidths=[110, 150, 110, 150])
    t_details.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
        ('BACKGROUND', (0,0), (0,-1), colors.HexColor('#F3F4F6')),
        ('BACKGROUND', (2,0), (2,-1), colors.HexColor('#F3F4F6')),
        ('PADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(t_details)
    story.append(Spacer(1, 20))
    
    # Violations Section
    story.append(Paragraph("Detailed Proctoring Log / Violations", h2_style))
    if not violations:
        story.append(Paragraph("No violations recorded during this exam session. Excellent integrity score.", body_style))
    else:
        # Create Violation Table
        violation_table_data = [
            [Paragraph("<b>Time</b>", body_style), Paragraph("<b>Violation Category</b>", body_style), Paragraph("<b>Severity</b>", body_style), Paragraph("<b>Evidence Frame</b>", body_style)]
        ]
        
        for v in violations:
            evidence_cell = "Yes" if v.screenshot_url else "No"
            row = [
                Paragraph(v.timestamp.strftime('%H:%M:%S'), body_style),
                Paragraph(v.violation_type.replace('_', ' ').capitalize(), body_style),
                Paragraph(v.severity.upper(), body_style),
                Paragraph(evidence_cell, body_style)
            ]
            violation_table_data.append(row)
            
        t_violations = Table(violation_table_data, colWidths=[80, 200, 100, 140])
        t_violations.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#E5E7EB')),
            ('PADDING', (0,0), (-1,-1), 6),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#F9FAFB')])
        ]))
        story.append(t_violations)

    # Build PDF
    doc.build(story)
    buffer.seek(0)
    
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"report_{student.name.replace(' ', '_')}_{exam.id}.pdf",
        mimetype='application/pdf'
    )

@api_bp.route('/admin/users', methods=['GET'])
@admin_required
def get_users():
    students = Student.query.all()
    admins = Admin.query.all()
    
    user_list = []
    for s in students:
        item = s.to_dict()
        item['role'] = 'student'
        user_list.append(item)
    for a in admins:
        item = a.to_dict()
        user_list.append(item)
        
    return jsonify(user_list), 200

@api_bp.route('/admin/users/<int:student_id>/status', methods=['PUT'])
@admin_required
def update_student_status(student_id):
    student = Student.query.get_or_404(student_id)
    data = request.get_json() or {}
    status = data.get('status')
    
    if status not in ['active', 'suspended']:
        return jsonify({"msg": "Invalid status value"}), 400
        
    student.status = status
    db.session.commit()
    
    ctx = get_auth_context()
    log = ActivityLog(user_id=ctx['user_id'], user_role='admin', action=f"Changed status of student ID {student_id} to '{status}'", ip_address=request.remote_addr)
    db.session.add(log)
    db.session.commit()
    
    return jsonify({"msg": "Student status updated successfully", "student": student.to_dict()}), 200

# Endpoint to serve uploaded violation evidence screenshots safely (auth required)
@api_bp.route('/uploads/<path:filename>', methods=['GET'])
@jwt_required()
def get_uploaded_file(filename):
    upload_root = os.path.abspath(current_app.config['UPLOAD_FOLDER'])
    target = os.path.abspath(os.path.join(upload_root, filename))
    if not target.startswith(upload_root + os.sep) or not os.path.isfile(target):
        return jsonify({"msg": "Evidence file not found"}), 404
    return send_file(target)

@api_bp.route('/proctor/upload-frame', methods=['POST'])
@jwt_required()
def upload_frame():
    ctx = get_auth_context()
    student_id = ctx['user_id']
    
    data = request.get_json() or {}
    exam_id = data.get('exam_id')
    image_b64 = data.get('image') # Base64 image
    
    if not exam_id or not image_b64:
        return jsonify({"msg": "Missing exam_id or image"}), 400
        
    result = Result.query.filter_by(student_id=student_id, exam_id=exam_id).filter(Result.status.in_(['ongoing', 'flagged'])).first()
    if not result:
        return jsonify({"msg": "No active exam session found"}), 404
        
    violations_detected = []
    detector = get_detector() if get_detector else None
    if detector and ',' in image_b64:
        try:
            header, encoded = image_b64.split(',', 1)
            image_bytes = base64.b64decode(encoded)
            
            # Run AI analysis
            analysis = detector.analyze_frame(image_bytes)
            
            # Ensure upload dir exists
            os.makedirs(current_app.config['UPLOAD_FOLDER'], exist_ok=True)
            
            # Map analysis keys to database Violation types
            mapping = {
                'multiple_person': ('multiple_person', 'high'),
                'no_person': ('no_person', 'medium'),
                'mobile_phone': ('mobile_phone', 'high'),
                'gaze_distraction': ('eye_gaze_distraction', 'medium')
            }
            
            for key, (violation_type, severity) in mapping.items():
                if analysis.get(key):
                    # Save image as evidence
                    filename = f"violation_{violation_type}_{result.id}_{uuid.uuid4().hex}.png"
                    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
                    with open(filepath, 'wb') as f:
                        f.write(image_bytes)
                    screenshot_url = f"/api/uploads/{filename}"
                    
                    # Create violation record
                    v = Violation(
                        result_id=result.id,
                        violation_type=violation_type,
                        severity=severity,
                        screenshot_url=screenshot_url,
                        timestamp=datetime.utcnow()
                    )
                    db.session.add(v)
                    violations_detected.append(violation_type)
                    
                    # Increment suspicious score
                    inc = 15.0 if severity == 'high' else 8.0
                    result.suspicious_score = min(100.0, result.suspicious_score + inc)
                    
            if violations_detected:
                if result.suspicious_score >= 80.0:
                    result.status = 'flagged'
                db.session.commit()
                
            return jsonify({
                "violations": violations_detected,
                "suspicious_score": result.suspicious_score,
                "status": result.status,
                "analysis_details": analysis.get('details', [])
            }), 200
            
        except Exception as e:
            return jsonify({"msg": "Error processing frame", "error": str(e)}), 500
            
    return jsonify({
        "violations": [],
        "suspicious_score": result.suspicious_score,
        "status": result.status,
        "msg": "AI proctoring detector not initialized or image format invalid"
    }), 200

# --- USER EXPLICIT APIs MAP ---

@api_bp.route('/verify-face', methods=['POST'])
@jwt_required()
def verify_face():
    ctx = get_auth_context()
    data = request.get_json() or {}
    photo_b64 = data.get('photo') or ''
    if ',' in photo_b64:
        _, encoded = photo_b64.split(',', 1)
    else:
        encoded = photo_b64
    if not encoded or not get_detector:
        return jsonify({"status": "failed", "match": False, "confidence": 0.0, "msg": "Missing photo or detector"}), 400
    student = Student.query.get(ctx['user_id'])
    res = get_detector().verify_face_frame(base64.b64decode(encoded), reference_embedding_json=student.face_embedding_json if student else None)
    return jsonify({
        "status": "success" if res['match'] else "failed",
        "match": res['match'],
        "confidence": res['confidence'],
        "msg": res['msg']
    }), (200 if res['match'] else 422)

@api_bp.route('/start-exam', methods=['POST'])
@jwt_required()
def start_exam():
    ctx = get_auth_context()
    student_id = ctx['user_id']
    
    data = request.get_json() or {}
    exam_id = data.get('exam_id')
    if not exam_id:
        return jsonify({"msg": "Missing exam_id"}), 400
        
    result = Result.query.filter_by(student_id=student_id, exam_id=exam_id).first()
    if not result:
        result = Result(student_id=student_id, exam_id=exam_id, status='ongoing', started_at=datetime.utcnow())
        db.session.add(result)
        db.session.commit()
        
    return jsonify({
        "status": "success",
        "result_id": result.id,
        "msg": f"Exam session ID {exam_id} initialized"
    }), 200

@api_bp.route('/submit-exam', methods=['POST'])
@jwt_required()
def submit_exam_alt():
    ctx = get_auth_context()
    student_id = ctx['user_id']
    
    data = request.get_json() or {}
    exam_id = data.get('exam_id')
    answers = data.get('answers', {})
    
    if not exam_id:
        return jsonify({"msg": "Missing exam_id"}), 400
        
    result = Result.query.filter_by(student_id=student_id, exam_id=exam_id).filter(Result.status.in_(['ongoing', 'flagged'])).first()
    if not result:
        return jsonify({"msg": "No active attempt found"}), 404
        
    result.answers = answers
    result.status = 'submitted'
    result.submitted_at = datetime.utcnow()
    db.session.commit()
    
    return jsonify({
        "status": "success",
        "msg": "Exam submitted successfully",
        "score": result.score
    }), 200

@api_bp.route('/detect-cheating', methods=['POST'])
@jwt_required()
def detect_cheating():
    return log_violation()

@api_bp.route('/exam-report', methods=['GET'])
@jwt_required()
def exam_report():
    result_id = request.args.get('result_id')
    if not result_id:
        # Get latest result of active student
        ctx = get_auth_context()
        student_id = ctx['user_id']
        latest = Result.query.filter_by(student_id=student_id).order_by(Result.started_at.desc()).first()
        if not latest:
            return jsonify({"msg": "No reports found for student"}), 404
        result_id = latest.id
    return generate_pdf_report(int(result_id))

@api_bp.route('/student-profile', methods=['GET'])
@jwt_required()
def student_profile():
    ctx = get_auth_context()
    student_id = ctx['user_id']
    student = Student.query.get_or_404(student_id)
    
    # Calculate ongoing and completed exams
    completed_count = Result.query.filter_by(student_id=student_id, status='submitted').count()
    
    data = student.to_dict()
    data['completed_exams_count'] = completed_count
    return jsonify(data), 200

@api_bp.route('/admin-dashboard', methods=['GET'])
@admin_required
def admin_dashboard_stats():
    return get_dashboard_stats()

@api_bp.route('/violations', methods=['GET'])
@admin_required
def get_violations_logs():
    violations = db.session.query(Violation, Result, Student, Exam).\
        join(Result, Violation.result_id == Result.id).\
        join(Student, Result.student_id == Student.id).\
        join(Exam, Result.exam_id == Exam.id).\
        order_by(Violation.timestamp.desc()).all()
        
    violation_list = []
    for v, r, s, e in violations:
        violation_list.append({
            "id": v.id,
            "student_name": s.name,
            "student_email": s.email,
            "exam_title": e.title,
            "violation_type": v.violation_type,
            "severity": v.severity,
            "timestamp": v.timestamp.isoformat(),
            "screenshot_url": v.screenshot_url
        })
    return jsonify(violation_list), 200


