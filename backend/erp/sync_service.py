"""
Idempotent ERP Synchronization Orchestrator for Departments, Courses,
Students, Examinations, and Exam Assignments.
"""

import json
import secrets
from datetime import datetime
from models import (
    db, Department, Course, Student, Examination, ExamPolicy,
    ExamAssignment, SynchronizationLog,
)
from security import decrypt_secret_dict
from .rest_adapter import RESTERPAdapter


def _upsert_departments(college_id: int, rows: list[dict]) -> dict:
    created = updated = failed = 0
    errors = []
    for idx, row in enumerate(rows, start=1):
        code = (row.get('code') or '').strip()
        name = (row.get('name') or '').strip()
        if not code or not name:
            failed += 1
            errors.append(f"Row {idx}: missing required department code or name")
            continue
        ext_id = row.get('external_erp_id') or None
        dept = None
        if ext_id:
            dept = Department.query.filter_by(college_id=college_id, external_erp_id=str(ext_id)).first()
        if not dept:
            dept = Department.query.filter_by(college_id=college_id, code=code).first()

        if dept:
            dept.name = name
            dept.code = code
            if ext_id:
                dept.external_erp_id = str(ext_id)
            updated += 1
        else:
            dept = Department(college_id=college_id, code=code, name=name, external_erp_id=str(ext_id) if ext_id else None)
            db.session.add(dept)
            created += 1
    db.session.commit()
    return {'processed': len(rows), 'created': created, 'updated': updated, 'failed': failed, 'errors': errors}


def _upsert_courses(college_id: int, rows: list[dict]) -> dict:
    created = updated = failed = 0
    errors = []
    for idx, row in enumerate(rows, start=1):
        code = (row.get('code') or '').strip()
        name = (row.get('name') or '').strip()
        if not code or not name:
            failed += 1
            errors.append(f"Row {idx}: missing required course code or name")
            continue
        dept_code = (row.get('department_code') or '').strip()
        dept = Department.query.filter_by(college_id=college_id, code=dept_code).first() if dept_code else None
        ext_id = row.get('external_erp_id') or None
        course = None
        if ext_id:
            course = Course.query.filter_by(college_id=college_id, external_erp_id=str(ext_id)).first()
        if not course:
            course = Course.query.filter_by(college_id=college_id, code=code).first()

        credits_val = 3
        try:
            if row.get('credits') not in (None, ''):
                credits_val = int(row['credits'])
        except (TypeError, ValueError):
            credits_val = 3

        if course:
            course.name = name
            course.code = code
            course.department_id = dept.id if dept else course.department_id
            course.semester = row.get('semester') or course.semester
            course.credits = credits_val
            updated += 1
        else:
            course = Course(
                college_id=college_id,
                department_id=dept.id if dept else None,
                code=code,
                name=name,
                semester=row.get('semester') or None,
                credits=credits_val,
                external_erp_id=str(ext_id) if ext_id else None,
            )
            db.session.add(course)
            created += 1
    db.session.commit()
    return {'processed': len(rows), 'created': created, 'updated': updated, 'failed': failed, 'errors': errors}


def _upsert_students(college_id: int, rows: list[dict], auth_provider: str = 'erp') -> dict:
    created = updated = failed = 0
    errors = []
    for idx, row in enumerate(rows, start=1):
        name = (row.get('name') or '').strip()
        email = (row.get('email') or '').strip().lower()
        roll = (row.get('roll_number') or '').strip()
        if not name or not email:
            failed += 1
            errors.append(f"Row {idx}: missing required student name or email")
            continue

        dept_code = (row.get('department_code') or '').strip()
        dept = Department.query.filter_by(college_id=college_id, code=dept_code).first() if dept_code else None
        ext_id = row.get('external_erp_id') or None

        student = None
        if ext_id:
            student = Student.query.filter_by(college_id=college_id, external_erp_id=str(ext_id)).first()
        if not student:
            student = Student.query.filter_by(email=email).first()

        status_val = (row.get('status') or 'active').strip().lower()
        if status_val not in ('active', 'suspended', 'graduated'):
            status_val = 'active'

        if student:
            student.college_id = college_id
            student.name = name
            student.department_id = dept.id if dept else student.department_id
            student.roll_number = roll or student.roll_number
            student.registration_no = row.get('registration_no') or student.registration_no
            student.semester = row.get('semester') or student.semester
            student.batch_year = row.get('batch_year') or student.batch_year
            student.status = status_val
            if ext_id:
                student.external_erp_id = str(ext_id)
            student.last_synced_at = datetime.utcnow()
            updated += 1
        else:
            student = Student(
                college_id=college_id,
                department_id=dept.id if dept else None,
                name=name,
                email=email,
                roll_number=roll or None,
                registration_no=row.get('registration_no') or None,
                external_erp_id=str(ext_id) if ext_id else None,
                auth_provider=auth_provider,
                semester=row.get('semester') or None,
                batch_year=row.get('batch_year') or None,
                status=status_val,
                last_synced_at=datetime.utcnow(),
            )
            # Initial random unusable password unless provided in import or reset/SSO
            initial_pw = (row.get('password') or '').strip() or secrets.token_urlsafe(24)
            student.set_password(initial_pw)
            db.session.add(student)
            created += 1
    db.session.commit()
    return {'processed': len(rows), 'created': created, 'updated': updated, 'failed': failed, 'errors': errors}


def _upsert_examinations(college_id: int, rows: list[dict]) -> dict:
    created = updated = failed = 0
    errors = []
    for idx, row in enumerate(rows, start=1):
        title = (row.get('title') or '').strip()
        start_str = row.get('start_time')
        end_str = row.get('end_time')
        if not title or not start_str or not end_str:
            failed += 1
            errors.append(f"Row {idx}: missing title, start_time, or end_time")
            continue
        try:
            start_dt = datetime.fromisoformat(str(start_str).replace('Z', ''))
            end_dt = datetime.fromisoformat(str(end_str).replace('Z', ''))
            dur = int(row.get('duration_minutes') or 60)
        except Exception as e:
            failed += 1
            errors.append(f"Row {idx}: invalid date/duration ({e})")
            continue

        dept_code = (row.get('department_code') or '').strip()
        dept = Department.query.filter_by(college_id=college_id, code=dept_code).first() if dept_code else None
        course_code = (row.get('course_code') or '').strip()
        course = Course.query.filter_by(college_id=college_id, code=course_code).first() if course_code else None
        ext_id = row.get('external_erp_exam_id') or None

        exam = Examination.query.filter_by(college_id=college_id, external_erp_exam_id=str(ext_id)).first() if ext_id else None
        if exam:
            exam.title = title
            exam.description = row.get('description') or exam.description
            exam.duration_minutes = dur
            exam.start_time = start_dt
            exam.end_time = end_dt
            exam.department_id = dept.id if dept else exam.department_id
            exam.course_id = course.id if course else exam.course_id
            exam.course_code = course_code or exam.course_code
            updated += 1
        else:
            exam = Examination(
                college_id=college_id,
                department_id=dept.id if dept else None,
                course_id=course.id if course else None,
                course_code=course_code or None,
                course_name=course.name if course else None,
                external_erp_exam_id=str(ext_id) if ext_id else None,
                title=title,
                description=row.get('description') or '',
                duration_minutes=dur,
                start_time=start_dt,
                end_time=end_dt,
                status='published',
            )
            db.session.add(exam)
            db.session.flush()
            db.session.add(ExamPolicy(exam_id=exam.id))
            created += 1
    db.session.commit()
    return {'processed': len(rows), 'created': created, 'updated': updated, 'failed': failed, 'errors': errors}


def run_csv_import(college_id: int, entity_type: str, rows: list[dict],
                   exam_id: int | None = None, actor_id: int | None = None,
                   dry_run: bool = False) -> dict:
    """Validate or execute a CSV/Excel import and record SynchronizationLog when committed."""
    if dry_run:
        errors = []
        valid_count = 0
        for idx, r in enumerate(rows, start=1):
            if entity_type == 'students' and (not r.get('name') or not r.get('email')):
                errors.append(f"Row {idx}: name and email required")
            elif entity_type == 'departments' and (not r.get('code') or not r.get('name')):
                errors.append(f"Row {idx}: code and name required")
            elif entity_type == 'courses' and (not r.get('code') or not r.get('name')):
                errors.append(f"Row {idx}: code and name required")
            elif entity_type == 'assignments' and (not r.get('roll_number') and not r.get('email')):
                errors.append(f"Row {idx}: roll_number or email required")
            else:
                valid_count += 1
        return {
            'dry_run': True,
            'total_rows': len(rows),
            'valid_rows': valid_count,
            'invalid_rows': len(errors),
            'errors': errors[:50],
            'sample': rows[:5],
        }

    log = SynchronizationLog(
        college_id=college_id,
        sync_type=f'csv_{entity_type}',
        triggered_by='manual',
        status='running',
        started_at=datetime.utcnow(),
    )
    db.session.add(log)
    db.session.flush()

    if entity_type == 'departments':
        stats = _upsert_departments(college_id, rows)
    elif entity_type == 'courses':
        stats = _upsert_courses(college_id, rows)
    elif entity_type == 'students':
        stats = _upsert_students(college_id, rows, auth_provider='local')
    elif entity_type == 'assignments' and exam_id:
        stats = _upsert_exam_assignments(college_id, exam_id, rows, actor_id)
    else:
        raise ValueError(f"Unsupported import entity_type: {entity_type}")

    log.records_processed = stats['processed']
    log.records_created = stats['created']
    log.records_updated = stats['updated']
    log.records_failed = stats['failed']
    log.error_summary_json = json.dumps(stats['errors'][:50])
    log.status = 'partial' if stats['failed'] and (stats['created'] + stats['updated']) > 0 else ('failed' if stats['failed'] and stats['processed'] == stats['failed'] else 'success')
    log.completed_at = datetime.utcnow()
    db.session.commit()

    return {'dry_run': False, 'sync_log': log.to_dict(), **stats}


def _upsert_exam_assignments(college_id: int, exam_id: int, rows: list[dict], actor_id: int | None) -> dict:
    created = updated = failed = 0
    errors = []
    for idx, row in enumerate(rows, start=1):
        email = (row.get('email') or '').strip().lower()
        roll = (row.get('roll_number') or '').strip()
        student = None
        if email:
            student = Student.query.filter_by(college_id=college_id, email=email).first()
        if not student and roll:
            student = Student.query.filter_by(college_id=college_id, roll_number=roll).first()
        if not student:
            failed += 1
            errors.append(f"Row {idx}: student not found ({email or roll})")
            continue

        elig = (row.get('eligibility_status') or 'eligible').strip().lower()
        if elig not in ('eligible', 'exempt', 'barred'):
            elig = 'eligible'
        custom_dur = None
        if row.get('custom_duration_minutes'):
            try:
                custom_dur = int(row['custom_duration_minutes'])
            except ValueError:
                pass

        existing = ExamAssignment.query.filter_by(exam_id=exam_id, student_id=student.id).first()
        if existing:
            existing.eligibility_status = elig
            existing.custom_duration_minutes = custom_dur
            updated += 1
        else:
            db.session.add(ExamAssignment(
                exam_id=exam_id,
                student_id=student.id,
                assigned_by=actor_id,
                eligibility_status=elig,
                custom_duration_minutes=custom_dur,
            ))
            created += 1
    db.session.commit()
    return {'processed': len(rows), 'created': created, 'updated': updated, 'failed': failed, 'errors': errors}


def run_erp_sync(integration, sync_types: list[str] | None = None, triggered_by: str = 'manual') -> list[dict]:
    """Execute REST API synchronization for a CollegeIntegration record."""
    creds = decrypt_secret_dict(integration.encrypted_credentials or '')
    adapter = RESTERPAdapter(integration, creds)
    targets = sync_types or ['departments', 'courses', 'students', 'examinations']
    since = integration.last_sync_at.isoformat() if integration.last_sync_at else None
    results = []

    for sync_type in targets:
        log = SynchronizationLog(
            college_id=integration.college_id,
            integration_id=integration.id,
            sync_type=sync_type,
            triggered_by=triggered_by,
            status='running',
            started_at=datetime.utcnow(),
        )
        db.session.add(log)
        db.session.flush()
        try:
            if sync_type == 'departments':
                stats = _upsert_departments(integration.college_id, adapter.fetch_departments(since))
            elif sync_type == 'courses':
                stats = _upsert_courses(integration.college_id, adapter.fetch_courses(since))
            elif sync_type == 'students':
                stats = _upsert_students(integration.college_id, adapter.fetch_students(since))
            elif sync_type == 'examinations':
                stats = _upsert_examinations(integration.college_id, adapter.fetch_examinations(since))
            else:
                raise ValueError(f"Unknown sync_type: {sync_type}")

            log.records_processed = stats['processed']
            log.records_created = stats['created']
            log.records_updated = stats['updated']
            log.records_failed = stats['failed']
            log.error_summary_json = json.dumps(stats['errors'][:50])
            log.status = 'partial' if stats['failed'] else 'success'
        except Exception as e:
            log.status = 'failed'
            log.error_summary_json = json.dumps([str(e)])
        log.completed_at = datetime.utcnow()
        db.session.commit()
        results.append(log.to_dict())

    integration.last_sync_at = datetime.utcnow()
    db.session.commit()
    return results
