"""Non-destructive schema migration & legacy backfill manager for SQLite and MySQL."""

import json
from datetime import datetime
from sqlalchemy import inspect, text
from models import (
    db, College, Department, Student, Admin, Faculty, Exam, Examination,
    ExamPolicy, ExamAssignment, Question, Result, ExamAttempt, Answer,
    Violation, ViolationEvent, EvidenceReference, ActivityLog, AuditLog,
    PracticeSubject, PracticeQuestion, PracticeAttempt,
)


def _add_column_if_missing(table_name: str, column_name: str, column_ddl: str):
    """Add a column via ALTER TABLE only if it does not already exist."""
    inspector = inspect(db.engine)
    if not inspector.has_table(table_name):
        return
    existing = {col['name'] for col in inspector.get_columns(table_name)}
    if column_name not in existing:
        db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_ddl}"))
        db.session.commit()


def _ensure_schema_migrations_table():
    db.session.execute(text(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version VARCHAR(64) PRIMARY KEY,
            applied_at DATETIME NOT NULL
        )
        """
    ))
    db.session.commit()


def _is_migration_applied(version: str) -> bool:
    row = db.session.execute(
        text("SELECT version FROM schema_migrations WHERE version = :v"),
        {"v": version},
    ).fetchone()
    return row is not None


def _mark_migration_applied(version: str):
    db.session.execute(
        text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :t)"),
        {"v": version, "t": datetime.utcnow()},
    )
    db.session.commit()


def run_non_destructive_migrations():
    """
    Create missing 2.0 tables, apply additive ALTER TABLE columns on legacy tables,
    and backfill legacy rows into 2.0 entities without deleting or overwriting data.
    """
    # 1. Create any new tables that do not yet exist
    db.create_all()

    _ensure_schema_migrations_table()

    # 2. Additive columns for existing `students` & `questions` tables
    if not _is_migration_applied('2026_12_03_001_additive_columns'):
        student_cols = [
            ('college_id', 'INTEGER NULL'),
            ('department_id', 'INTEGER NULL'),
            ('roll_number', 'VARCHAR(64) NULL'),
            ('registration_no', 'VARCHAR(64) NULL'),
            ('external_erp_id', 'VARCHAR(128) NULL'),
            ('auth_provider', "VARCHAR(32) DEFAULT 'local'"),
            ('semester', 'VARCHAR(32) NULL'),
            ('batch_year', 'VARCHAR(16) NULL'),
            ('reference_photo_url', 'VARCHAR(500) NULL'),
            ('face_embedding_json', 'TEXT NULL'),
            ('last_synced_at', 'DATETIME NULL'),
        ]
        for col, ddl in student_cols:
            _add_column_if_missing('students', col, ddl)

        _add_column_if_missing('questions', 'examination_id', 'INTEGER NULL')
        _add_column_if_missing('questions', 'order_index', 'INTEGER DEFAULT 0')
        _mark_migration_applied('2026_12_03_001_additive_columns')

    # 3. Non-destructive backfill of legacy data into 2.0 entities
    if not _is_migration_applied('2026_12_03_002_legacy_backfill'):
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

        default_dept = Department.query.filter_by(college_id=default_college.id, code='GEN').first()
        if not default_dept:
            default_dept = Department(
                college_id=default_college.id,
                code='GEN',
                name='General & Computer Science',
            )
            db.session.add(default_dept)
            db.session.flush()

        # Backfill students missing college_id
        for s in Student.query.all():
            if not s.college_id:
                s.college_id = default_college.id
            if not s.department_id:
                s.department_id = default_dept.id
            if not s.roll_number:
                s.roll_number = f"STU-{s.id:04d}"

        # Backfill admins -> faculty
        admin_to_faculty = {}
        for a in Admin.query.all():
            fac = Faculty.query.filter_by(email=a.email).first()
            if not fac:
                canonical_role = 'super_admin' if a.role == 'superadmin' else 'faculty'
                fac = Faculty(
                    college_id=None if canonical_role == 'super_admin' else default_college.id,
                    department_id=None if canonical_role == 'super_admin' else default_dept.id,
                    legacy_admin_id=a.id,
                    employee_id=f"EMP-{a.id:04d}",
                    name=a.name,
                    email=a.email,
                    password_hash=a.password_hash,
                    role=canonical_role,
                    status='active',
                    created_at=a.created_at,
                )
                db.session.add(fac)
                db.session.flush()
            admin_to_faculty[a.id] = fac.id

        # Backfill exams -> examinations + exam_policies + link questions
        exam_map = {}
        for ex in Exam.query.all():
            new_ex = Examination.query.filter_by(legacy_exam_id=ex.id).first()
            if not new_ex:
                new_ex = Examination(
                    college_id=default_college.id,
                    department_id=default_dept.id,
                    legacy_exam_id=ex.id,
                    title=ex.title,
                    description=ex.description,
                    duration_minutes=ex.duration_minutes,
                    start_time=ex.start_time,
                    end_time=ex.end_time,
                    status='published',
                    created_by_faculty_id=admin_to_faculty.get(ex.created_by),
                    created_at=ex.created_at,
                )
                db.session.add(new_ex)
                db.session.flush()
                policy = ExamPolicy(exam_id=new_ex.id, proctoring_mode='standard_browser', require_seb=False)
                db.session.add(policy)
            exam_map[ex.id] = new_ex.id

        for q in Question.query.all():
            if not q.examination_id and q.exam_id in exam_map:
                q.examination_id = exam_map[q.exam_id]

        # Backfill results -> exam_attempts + answers
        result_to_attempt = {}
        for r in Result.query.all():
            att = ExamAttempt.query.filter_by(legacy_result_id=r.id).first()
            target_exam_id = exam_map.get(r.exam_id)
            if not att and target_exam_id:
                mapped_status = 'in_progress' if r.status == 'ongoing' else 'submitted'
                integrity = 'flagged' if r.status == 'flagged' or (r.suspicious_score or 0) >= 80 else 'clean'
                att = ExamAttempt(
                    college_id=default_college.id,
                    exam_id=target_exam_id,
                    student_id=r.student_id,
                    legacy_result_id=r.id,
                    attempt_number=1,
                    status=mapped_status,
                    integrity_status=integrity,
                    launch_mode='standard_browser',
                    suspicious_score=r.suspicious_score or 0.0,
                    auto_score=r.score or 0.0,
                    final_score=r.score or 0.0,
                    started_at=r.started_at,
                    submitted_at=r.submitted_at,
                )
                db.session.add(att)
                db.session.flush()
                for q_id_str, ans_val in (r.answers or {}).items():
                    if str(q_id_str).isdigit():
                        db.session.add(Answer(
                            attempt_id=att.id,
                            question_id=int(q_id_str),
                            answer_text=str(ans_val),
                        ))
            if att:
                result_to_attempt[r.id] = att

        # Backfill violations -> violation_events + evidence_references
        for v in Violation.query.all():
            ve = ViolationEvent.query.filter_by(legacy_violation_id=v.id).first()
            att = result_to_attempt.get(v.result_id)
            if not ve and att:
                ve = ViolationEvent(
                    college_id=att.college_id,
                    exam_id=att.exam_id,
                    student_id=att.student_id,
                    attempt_id=att.id,
                    legacy_violation_id=v.id,
                    source='browser_security' if 'tab' in v.violation_type or 'copy' in v.violation_type else 'ai_cv',
                    violation_type=v.violation_type,
                    severity=v.severity or 'medium',
                    occurred_at=v.timestamp or datetime.utcnow(),
                )
                db.session.add(ve)
                db.session.flush()
                if v.screenshot_url:
                    obj_key = v.screenshot_url.replace('/api/uploads/', '')
                    db.session.add(EvidenceReference(
                        violation_event_id=ve.id,
                        attempt_id=att.id,
                        storage_provider='local',
                        object_key=obj_key,
                        mime_type='image/png',
                    ))

        # Backfill activity_logs -> audit_logs
        if AuditLog.query.count() == 0:
            for al in ActivityLog.query.all():
                db.session.add(AuditLog(
                    college_id=default_college.id,
                    actor_id=al.user_id,
                    actor_role=al.user_role,
                    action=al.action,
                    ip_address=al.ip_address,
                    created_at=al.timestamp or datetime.utcnow(),
                ))

        db.session.commit()
        _mark_migration_applied('2026_12_03_002_legacy_backfill')

    # 4. Seed Practice Tests module with CSE BTech starter questions
    if not _is_migration_applied('2026_12_03_003_practice_tests_seed'):
        _seed_practice_module()
        _mark_migration_applied('2026_12_03_003_practice_tests_seed')

    # 5. Seed CSE BTech Core Subjects Examination with 50 MCQs
    if not _is_migration_applied('2026_12_03_004_cse_btech_exam'):
        _seed_cse_btech_examination()
        _mark_migration_applied('2026_12_03_004_cse_btech_exam')



def _seed_practice_module():
    """Seed Practice Tests subjects and starter CSE BTech MCQs."""
    subjects_data = [
        {
            'code': 'DSA',
            'name': 'Data Structures and Algorithms',
            'description': 'Core concepts: arrays, trees, graphs, sorting, complexity analysis',
            'icon': 'Binary',
            'color': 'emerald',
        },
        {
            'code': 'DBMS',
            'name': 'Database Management Systems',
            'description': 'SQL, normalization, transactions, indexing, relational algebra',
            'icon': 'Database',
            'color': 'blue',
        },
        {
            'code': 'OS',
            'name': 'Operating Systems',
            'description': 'Processes, threads, scheduling, memory management, synchronization',
            'icon': 'Cpu',
            'color': 'purple',
        },
        {
            'code': 'CN',
            'name': 'Computer Networks',
            'description': 'OSI model, TCP/IP, routing, protocols, network security',
            'icon': 'Network',
            'color': 'cyan',
        },
        {
            'code': 'OOP',
            'name': 'Object-Oriented Programming',
            'description': 'Classes, inheritance, polymorphism, encapsulation, design patterns',
            'icon': 'Code',
            'color': 'amber',
        },
    ]

    subject_map = {}
    for subj_data in subjects_data:
        subj = PracticeSubject.query.filter_by(code=subj_data['code']).first()
        if not subj:
            subj = PracticeSubject(**subj_data)
            db.session.add(subj)
            db.session.flush()
        subject_map[subj_data['code']] = subj.id

    # Starter MCQs
    questions_data = [
        # Data Structures
        {
            'subject': 'DSA',
            'question_text': 'What is the worst-case time complexity of searching for a value in an unbalanced binary search tree?',
            'option_a': 'O(1)',
            'option_b': 'O(log n)',
            'option_c': 'O(n)',
            'option_d': 'O(n log n)',
            'correct_option': 'C',
            'explanation': 'An unbalanced BST can degrade into a chain (linked list structure), making search linear O(n) in the worst case.',
            'difficulty': 'medium',
        },
        {
            'subject': 'DSA',
            'question_text': 'Which data structure follows the LIFO (Last In, First Out) principle?',
            'option_a': 'Queue',
            'option_b': 'Stack',
            'option_c': 'Graph',
            'option_d': 'Heap',
            'correct_option': 'B',
            'explanation': 'Stack follows LIFO: the last item pushed onto the stack is the first item to be removed (popped).',
            'difficulty': 'easy',
        },
        # Algorithms
        {
            'subject': 'DSA',
            'question_text': 'Binary search requires the input array to be:',
            'option_a': 'Sorted',
            'option_b': 'A linked list',
            'option_c': 'Reversed',
            'option_d': 'Containing unique elements only',
            'correct_option': 'A',
            'explanation': 'Binary search works by repeatedly dividing the search interval in half, which requires the array to be sorted.',
            'difficulty': 'easy',
        },
        # DBMS
        {
            'subject': 'DBMS',
            'question_text': 'Which constraint ensures that each row in a table has a unique, non-null identifier?',
            'option_a': 'Foreign key',
            'option_b': 'Primary key',
            'option_c': 'Check constraint',
            'option_d': 'Default constraint',
            'correct_option': 'B',
            'explanation': 'A primary key uniquely identifies each row in a table and cannot contain NULL values.',
            'difficulty': 'easy',
        },
        {
            'subject': 'DBMS',
            'question_text': 'A foreign key is primarily used to:',
            'option_a': 'Encrypt a column',
            'option_b': 'Link rows across tables',
            'option_c': 'Sort query results',
            'option_d': 'Remove duplicate rows',
            'correct_option': 'B',
            'explanation': 'A foreign key references a primary key in another table, establishing a relationship between the two tables.',
            'difficulty': 'easy',
        },
        # Operating Systems
        {
            'subject': 'OS',
            'question_text': 'A context switch occurs when the operating system:',
            'option_a': 'Changes the active process or thread',
            'option_b': 'Formats a disk',
            'option_c': 'Compiles a program',
            'option_d': 'Clears the cache',
            'correct_option': 'A',
            'explanation': 'Context switching is when the OS saves the state of one process/thread and loads the state of another to execute it.',
            'difficulty': 'medium',
        },
        # Computer Networks
        {
            'subject': 'CN',
            'question_text': 'Which transport protocol provides reliable, ordered delivery of data?',
            'option_a': 'UDP',
            'option_b': 'IP',
            'option_c': 'TCP',
            'option_d': 'ARP',
            'correct_option': 'C',
            'explanation': 'TCP (Transmission Control Protocol) provides reliable, ordered, and error-checked delivery of byte streams.',
            'difficulty': 'easy',
        },
        # OOP
        {
            'subject': 'OOP',
            'question_text': 'When a subclass provides its own implementation of a method defined in its superclass, this is called:',
            'option_a': 'Overloading',
            'option_b': 'Overriding',
            'option_c': 'Encapsulation',
            'option_d': 'Composition',
            'correct_option': 'B',
            'explanation': 'Method overriding allows a subclass to provide a specific implementation of a method already defined in its parent class.',
            'difficulty': 'easy',
        },
    ]

    for q_data in questions_data:
        subj_code = q_data.pop('subject')
        subj_id = subject_map.get(subj_code)
        if not subj_id:
            continue
        exists = PracticeQuestion.query.filter_by(
            subject_id=subj_id,
            question_text=q_data['question_text']
        ).first()
        if not exists:
            q_data['subject_id'] = subj_id
            db.session.add(PracticeQuestion(**q_data))

    db.session.commit()


def _seed_cse_btech_examination():
    """
    Create a published CSE BTech Core Subjects Examination with 50 MCQs,
    10 each from DSA, DBMS, OS, CN, and OOP. Assign to all CSE students.
    Idempotent: will not duplicate if already exists.
    """
    # Check if exam already exists
    existing = Examination.query.filter_by(title='CSE BTech Core Subjects Examination').first()
    if existing:
        return  # Already seeded

    # Get or create default college and CSE department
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

    cse_dept = Department.query.filter_by(college_id=default_college.id, code='CSE').first()
    if not cse_dept:
        cse_dept = Department(
            college_id=default_college.id,
            code='CSE',
            name='Computer Science and Engineering',
        )
        db.session.add(cse_dept)
        db.session.flush()

    # Get a faculty member to be creator (use first super_admin or faculty)
    creator = Faculty.query.filter(Faculty.role.in_(['super_admin', 'college_admin', 'faculty'])).first()

    # Create the examination
    from datetime import datetime, timezone, timedelta
    exam_start = datetime.now(timezone.utc)
    exam_end = exam_start + timedelta(days=90)  # 90-day window

    new_exam = Examination(
        college_id=default_college.id,
        department_id=cse_dept.id,
        title='CSE BTech Core Subjects Examination',
        description='Comprehensive assessment covering Data Structures & Algorithms, Database Management Systems, Operating Systems, Computer Networks, and Object-Oriented Programming.',
        duration_minutes=90,
        start_time=exam_start,
        end_time=exam_end,
        status='published',
        created_by_faculty_id=creator.id if creator else None,
    )
    db.session.add(new_exam)
    db.session.flush()

    # Create exam policy with standard browser proctoring
    policy = ExamPolicy(
        exam_id=new_exam.id,
        proctoring_mode='standard_browser',
        require_seb=False,
        seb_allow_fallback_standard_browser=True,
        require_fullscreen=True,
        require_webcam=True,
        require_mic=True,
        require_face_verification=True,
        allow_copy_paste=False,
        max_tab_switches=3,
        max_warnings_auto_submit=5,
        ai_frame_interval_sec=5,
    )
    db.session.add(policy)

    # 50 MCQs: 10 each from DSA, DBMS, OS, CN, OOP
    questions_data = [
        # === DATA STRUCTURES & ALGORITHMS (10 questions) ===
        {
            'subject': 'DSA',
            'question_text': 'What is the worst-case time complexity of searching in an unbalanced binary search tree?',
            'options': {'A': 'O(1)', 'B': 'O(log n)', 'C': 'O(n)', 'D': 'O(n log n)'},
            'correct_answer': 'C',
        },
        {
            'subject': 'DSA',
            'question_text': 'Which data structure follows the LIFO (Last In, First Out) principle?',
            'options': {'A': 'Queue', 'B': 'Stack', 'C': 'Graph', 'D': 'Heap'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DSA',
            'question_text': 'Binary search requires the input array to be:',
            'options': {'A': 'Sorted', 'B': 'A linked list', 'C': 'Reversed', 'D': 'Containing unique elements only'},
            'correct_answer': 'A',
        },
        {
            'subject': 'DSA',
            'question_text': 'The average time complexity of quicksort is:',
            'options': {'A': 'O(n)', 'B': 'O(n log n)', 'C': 'O(n²)', 'D': 'O(log n)'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DSA',
            'question_text': 'Which traversal method visits nodes in a Binary Search Tree in sorted order?',
            'options': {'A': 'Preorder', 'B': 'Inorder', 'C': 'Postorder', 'D': 'Level-order'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DSA',
            'question_text': 'A hash table with separate chaining handles collisions by:',
            'options': {'A': 'Linear probing', 'B': 'Double hashing', 'C': 'Storing multiple items at the same index using linked lists', 'D': 'Rehashing the entire table'},
            'correct_answer': 'C',
        },
        {
            'subject': 'DSA',
            'question_text': 'The space complexity of merge sort is:',
            'options': {'A': 'O(1)', 'B': 'O(log n)', 'C': 'O(n)', 'D': 'O(n²)'},
            'correct_answer': 'C',
        },
        {
            'subject': 'DSA',
            'question_text': 'In a max heap, the parent node is always:',
            'options': {'A': 'Smaller than its children', 'B': 'Greater than or equal to its children', 'C': 'Equal to its children', 'D': 'Unrelated to its children'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DSA',
            'question_text': "Dijkstra's algorithm is used to find:",
            'options': {'A': 'Minimum spanning tree', 'B': 'Shortest path from a source to all vertices', 'C': 'Maximum flow', 'D': 'Topological sort'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DSA',
            'question_text': 'Which of the following is NOT a stable sorting algorithm?',
            'options': {'A': 'Merge Sort', 'B': 'Bubble Sort', 'C': 'Quick Sort', 'D': 'Insertion Sort'},
            'correct_answer': 'C',
        },

        # === DATABASE MANAGEMENT SYSTEMS (10 questions) ===
        {
            'subject': 'DBMS',
            'question_text': 'Which constraint ensures that each row in a table has a unique, non-null identifier?',
            'options': {'A': 'Foreign key', 'B': 'Primary key', 'C': 'Check constraint', 'D': 'Default constraint'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DBMS',
            'question_text': 'A foreign key is primarily used to:',
            'options': {'A': 'Encrypt a column', 'B': 'Link rows across tables', 'C': 'Sort query results', 'D': 'Remove duplicate rows'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DBMS',
            'question_text': 'Which normal form eliminates partial dependency?',
            'options': {'A': '1NF', 'B': '2NF', 'C': '3NF', 'D': 'BCNF'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DBMS',
            'question_text': 'ACID properties in databases stand for:',
            'options': {'A': 'Atomicity, Consistency, Isolation, Durability', 'B': 'Availability, Consistency, Integrity, Durability', 'C': 'Atomicity, Concurrency, Isolation, Delivery', 'D': 'Availability, Concurrency, Integrity, Delivery'},
            'correct_answer': 'A',
        },
        {
            'subject': 'DBMS',
            'question_text': 'Which SQL clause is used to filter rows after grouping?',
            'options': {'A': 'WHERE', 'B': 'FILTER', 'C': 'HAVING', 'D': 'GROUP BY'},
            'correct_answer': 'C',
        },
        {
            'subject': 'DBMS',
            'question_text': 'An index in a database is primarily used to:',
            'options': {'A': 'Encrypt data', 'B': 'Speed up data retrieval', 'C': 'Compress table size', 'D': 'Create backups'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DBMS',
            'question_text': 'Which join returns all records when there is a match in either left or right table?',
            'options': {'A': 'INNER JOIN', 'B': 'LEFT JOIN', 'C': 'RIGHT JOIN', 'D': 'FULL OUTER JOIN'},
            'correct_answer': 'D',
        },
        {
            'subject': 'DBMS',
            'question_text': 'A transaction that is partially completed and then fails is handled by:',
            'options': {'A': 'COMMIT', 'B': 'ROLLBACK', 'C': 'SAVEPOINT', 'D': 'GRANT'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DBMS',
            'question_text': 'In a relational database, a view is:',
            'options': {'A': 'A physical table', 'B': 'A virtual table based on a SELECT query', 'C': 'An index', 'D': 'A stored procedure'},
            'correct_answer': 'B',
        },
        {
            'subject': 'DBMS',
            'question_text': 'Two-phase locking protocol ensures:',
            'options': {'A': 'Data compression', 'B': 'Serializability in concurrent transactions', 'C': 'Faster query execution', 'D': 'Reduced storage cost'},
            'correct_answer': 'B',
        },

        # === OPERATING SYSTEMS (10 questions) ===
        {
            'subject': 'OS',
            'question_text': 'A context switch occurs when the operating system:',
            'options': {'A': 'Changes the active process or thread', 'B': 'Formats a disk', 'C': 'Compiles a program', 'D': 'Clears the cache'},
            'correct_answer': 'A',
        },
        {
            'subject': 'OS',
            'question_text': 'Which scheduling algorithm may cause starvation?',
            'options': {'A': 'Round Robin', 'B': 'First-Come, First-Served', 'C': 'Priority Scheduling', 'D': 'Shortest Job First'},
            'correct_answer': 'C',
        },
        {
            'subject': 'OS',
            'question_text': 'A deadlock can occur if all of the following conditions hold EXCEPT:',
            'options': {'A': 'Mutual exclusion', 'B': 'Hold and wait', 'C': 'Preemption', 'D': 'Circular wait'},
            'correct_answer': 'C',
        },
        {
            'subject': 'OS',
            'question_text': 'Virtual memory allows:',
            'options': {'A': 'Programs to execute without being fully loaded in RAM', 'B': 'Faster CPU processing', 'C': 'More threads per process', 'D': 'Hardware-level encryption'},
            'correct_answer': 'A',
        },
        {
            'subject': 'OS',
            'question_text': 'A page fault occurs when:',
            'options': {'A': 'A process terminates unexpectedly', 'B': 'A requested page is not in main memory', 'C': 'The CPU overheats', 'D': 'Disk storage is full'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OS',
            'question_text': 'The kernel is:',
            'options': {'A': 'A user application', 'B': 'The core part of the operating system managing resources', 'C': 'A file system', 'D': 'A type of CPU'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OS',
            'question_text': 'Which memory management technique divides memory into fixed-size blocks?',
            'options': {'A': 'Segmentation', 'B': 'Paging', 'C': 'Swapping', 'D': 'Caching'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OS',
            'question_text': 'A semaphore is used for:',
            'options': {'A': 'File compression', 'B': 'Process synchronization', 'C': 'Network communication', 'D': 'Disk formatting'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OS',
            'question_text': 'Thrashing occurs when:',
            'options': {'A': 'CPU utilization is very high', 'B': 'The system spends most of its time swapping pages rather than executing', 'C': 'Too many threads are created', 'D': 'Disk space is exhausted'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OS',
            'question_text': 'The main purpose of an I/O scheduler is to:',
            'options': {'A': 'Encrypt data', 'B': 'Optimize the order of I/O requests', 'C': 'Allocate CPU time', 'D': 'Manage network packets'},
            'correct_answer': 'B',
        },

        # === COMPUTER NETWORKS (10 questions) ===
        {
            'subject': 'CN',
            'question_text': 'Which transport protocol provides reliable, ordered delivery of data?',
            'options': {'A': 'UDP', 'B': 'IP', 'C': 'TCP', 'D': 'ARP'},
            'correct_answer': 'C',
        },
        {
            'subject': 'CN',
            'question_text': 'The OSI model has how many layers?',
            'options': {'A': '4', 'B': '5', 'C': '6', 'D': '7'},
            'correct_answer': 'D',
        },
        {
            'subject': 'CN',
            'question_text': 'Which protocol is used to resolve IP addresses to MAC addresses?',
            'options': {'A': 'DNS', 'B': 'ARP', 'C': 'DHCP', 'D': 'ICMP'},
            'correct_answer': 'B',
        },
        {
            'subject': 'CN',
            'question_text': 'A subnet mask is used to:',
            'options': {'A': 'Encrypt network traffic', 'B': 'Divide an IP address into network and host portions', 'C': 'Compress data', 'D': 'Assign domain names'},
            'correct_answer': 'B',
        },
        {
            'subject': 'CN',
            'question_text': 'HTTP operates on which layer of the OSI model?',
            'options': {'A': 'Transport', 'B': 'Network', 'C': 'Application', 'D': 'Data Link'},
            'correct_answer': 'C',
        },
        {
            'subject': 'CN',
            'question_text': 'Which of the following is a connectionless protocol?',
            'options': {'A': 'TCP', 'B': 'FTP', 'C': 'UDP', 'D': 'HTTP'},
            'correct_answer': 'C',
        },
        {
            'subject': 'CN',
            'question_text': 'The default port for HTTPS is:',
            'options': {'A': '80', 'B': '443', 'C': '8080', 'D': '21'},
            'correct_answer': 'B',
        },
        {
            'subject': 'CN',
            'question_text': 'A router operates at which OSI layer?',
            'options': {'A': 'Physical', 'B': 'Data Link', 'C': 'Network', 'D': 'Transport'},
            'correct_answer': 'C',
        },
        {
            'subject': 'CN',
            'question_text': 'What does DNS stand for?',
            'options': {'A': 'Dynamic Network System', 'B': 'Domain Name System', 'C': 'Data Node Service', 'D': 'Distributed Name Server'},
            'correct_answer': 'B',
        },
        {
            'subject': 'CN',
            'question_text': 'Which protocol is used by ping to test network connectivity?',
            'options': {'A': 'TCP', 'B': 'UDP', 'C': 'ICMP', 'D': 'FTP'},
            'correct_answer': 'C',
        },

        # === OBJECT-ORIENTED PROGRAMMING (10 questions) ===
        {
            'subject': 'OOP',
            'question_text': 'When a subclass provides its own implementation of a method defined in its superclass, this is called:',
            'options': {'A': 'Overloading', 'B': 'Overriding', 'C': 'Encapsulation', 'D': 'Composition'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OOP',
            'question_text': 'Encapsulation in OOP means:',
            'options': {'A': 'Hiding implementation details and exposing only necessary interfaces', 'B': 'Creating multiple classes', 'C': 'Using global variables', 'D': 'Avoiding inheritance'},
            'correct_answer': 'A',
        },
        {
            'subject': 'OOP',
            'question_text': 'Which OOP principle allows a class to inherit properties and methods from another class?',
            'options': {'A': 'Abstraction', 'B': 'Polymorphism', 'C': 'Inheritance', 'D': 'Encapsulation'},
            'correct_answer': 'C',
        },
        {
            'subject': 'OOP',
            'question_text': 'Polymorphism allows:',
            'options': {'A': 'Only one form of a method', 'B': 'Multiple forms of a method or object', 'C': 'No method overriding', 'D': 'Direct access to private members'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OOP',
            'question_text': 'An abstract class:',
            'options': {'A': 'Can be instantiated directly', 'B': 'Cannot have any concrete methods', 'C': 'Cannot be instantiated and may contain abstract methods', 'D': 'Is the same as an interface'},
            'correct_answer': 'C',
        },
        {
            'subject': 'OOP',
            'question_text': 'The keyword used to prevent a method from being overridden in Java is:',
            'options': {'A': 'static', 'B': 'final', 'C': 'private', 'D': 'sealed'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OOP',
            'question_text': 'A constructor in OOP is:',
            'options': {'A': 'A method that destroys an object', 'B': 'A special method used to initialize objects', 'C': 'A static method', 'D': 'A type of loop'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OOP',
            'question_text': 'Which of the following supports multiple inheritance in most programming languages?',
            'options': {'A': 'Classes', 'B': 'Interfaces', 'C': 'Abstract classes', 'D': 'Final classes'},
            'correct_answer': 'B',
        },
        {
            'subject': 'OOP',
            'question_text': 'The "this" keyword in OOP refers to:',
            'options': {'A': 'The parent class', 'B': 'A static variable', 'C': 'The current instance of the class', 'D': 'A global variable'},
            'correct_answer': 'C',
        },
        {
            'subject': 'OOP',
            'question_text': 'Method overloading is an example of:',
            'options': {'A': 'Runtime polymorphism', 'B': 'Compile-time polymorphism', 'C': 'Inheritance', 'D': 'Encapsulation'},
            'correct_answer': 'B',
        },
    ]

    # Create questions
    for idx, q_data in enumerate(questions_data):
        q_data.pop('subject')  # Remove subject key
        question = Question(
            examination_id=new_exam.id,
            question_type='mcq',
            question_text=q_data['question_text'],
            options_json=json.dumps(q_data['options']),
            correct_answer=q_data['correct_answer'],
            points=1,
            order_index=idx,
        )
        db.session.add(question)

    db.session.flush()

    # Assign to all CSE students (and any student with no department as fallback)
    all_students = Student.query.filter(
        (Student.department_id == cse_dept.id) | (Student.department_id == None)
    ).all()

    for student in all_students:
        existing_assignment = ExamAssignment.query.filter_by(
            exam_id=new_exam.id,
            student_id=student.id
        ).first()
        if not existing_assignment:
            assignment = ExamAssignment(
                exam_id=new_exam.id,
                student_id=student.id,
                assigned_at=datetime.now(timezone.utc),
            )
            db.session.add(assignment)

    db.session.commit()
