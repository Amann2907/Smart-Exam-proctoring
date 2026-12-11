"""Comprehensive test suite for AegisProctor 2.0 backend."""

import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from unittest.mock import patch

import cv2
import numpy as np

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import create_app
from models import db, College, Department, Student, Faculty, Examination, ExamPolicy, ExamAttempt, ViolationEvent
from seb.service import build_seb_config_dict, compute_seb_config_key, verify_seb_request
from erp.csv_adapter import parse_tabular_bytes


def _make_dummy_jpeg_bytes() -> bytes:
    img = np.full((240, 320, 3), 180, dtype=np.uint8)
    ok, buf = cv2.imencode('.jpg', img)
    assert ok
    return buf.tobytes()


class AegisProctorV2Tests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmpdir.name, 'test.db')
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': f'sqlite:///{db_path}',
            'UPLOAD_FOLDER': os.path.join(self.tmpdir.name, 'uploads'),
            'ENABLE_YOLO': False,
            'ENABLE_MEDIAPIPE': False,
        })
        self.client = self.app.test_client()

        with self.app.app_context():
            c1 = College(name='Alpha Institute', code='ALPHA', domain='alpha.edu', status='active')
            c2 = College(name='Beta University', code='BETA', domain='beta.edu', status='active')
            db.session.add_all([c1, c2])
            db.session.flush()
            self.c1_id = c1.id
            self.c2_id = c2.id

            d1 = Department(college_id=c1.id, code='CSE', name='Computer Science')
            db.session.add(d1)
            db.session.flush()
            self.d1_id = d1.id

            sa = Faculty(college_id=None, name='Super Admin', email='super@aegis.io', role='super_admin', status='active')
            sa.set_password('pass1234')
            ca = Faculty(college_id=c1.id, name='College Admin', email='cadmin@alpha.edu', role='college_admin', status='active')
            ca.set_password('pass1234')
            ec = Faculty(college_id=c1.id, name='Exam Controller', email='ec@alpha.edu', role='exam_controller', status='active')
            ec.set_password('pass1234')
            fac = Faculty(college_id=c1.id, department_id=d1.id, name='Faculty One', email='fac@alpha.edu', role='faculty', status='active')
            fac.set_password('pass1234')
            fac_b = Faculty(college_id=c2.id, name='Beta Faculty', email='fac@beta.edu', role='faculty', status='active')
            fac_b.set_password('pass1234')

            s1 = Student(college_id=c1.id, department_id=d1.id, roll_number='ALPHA001', name='Alice', email='alice@alpha.edu', status='active')
            s1.set_password('pass1234')
            s2 = Student(college_id=c2.id, roll_number='BETA001', name='Bob', email='bob@beta.edu', status='active')
            s2.set_password('pass1234')

            db.session.add_all([sa, ca, ec, fac, fac_b, s1, s2])
            db.session.commit()
            self.s1_id = s1.id
            self.s2_id = s2.id

    def tearDown(self):
        self.tmpdir.cleanup()

    def _login(self, identifier, password, college_code=None):
        payload = {'identifier': identifier, 'password': password}
        if college_code:
            payload['college_code'] = college_code
        res = self.client.post('/api/auth/login', json=payload)
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        return res.get_json()

    def test_public_staff_registration_blocked_and_college_login(self):
        # Cannot self-register as admin or super_admin
        res = self.client.post('/api/auth/register', json={
            'name': 'Hacker',
            'email': 'hacker@alpha.edu',
            'password': 'password123',
            'role': 'super_admin',
        })
        self.assertEqual(res.status_code, 403)

        # Student login works via college_code + roll_number
        tok = self._login('ALPHA001', 'pass1234', college_code='ALPHA')
        self.assertEqual(tok['role'], 'student')
        self.assertEqual(tok['user']['college_id'], self.c1_id)

        # Wrong college code rejected
        res_bad = self.client.post('/api/auth/login', json={
            'identifier': 'ALPHA001', 'password': 'pass1234', 'college_code': 'BETA'
        })
        self.assertEqual(res_bad.status_code, 401)

    def test_rbac_and_tenant_isolation(self):
        student_tok = self._login('alice@alpha.edu', 'pass1234')['token']
        fac_tok = self._login('fac@alpha.edu', 'pass1234')['token']
        ec_tok = self._login('ec@alpha.edu', 'pass1234')['token']
        beta_fac_tok = self._login('fac@beta.edu', 'pass1234')['token']

        # Student cannot create colleges or exams
        r1 = self.client.post('/api/v2/colleges', json={'name': 'X', 'code': 'X'}, headers={'Authorization': f'Bearer {student_tok}'})
        self.assertEqual(r1.status_code, 403)

        # Exam controller creates an exam for Alpha
        now = datetime.utcnow()
        r2 = self.client.post('/api/v2/exams', json={
            'title': 'Algorithms Midterm',
            'duration_minutes': 45,
            'start_time': (now - timedelta(minutes=5)).isoformat(),
            'end_time': (now + timedelta(hours=2)).isoformat(),
            'assign_all_college': True,
            'questions': [
                {'question_text': '2+2?', 'question_type': 'mcq', 'options': {'A': '3', 'B': '4'}, 'correct_answer': 'B', 'points': 5}
            ],
        }, headers={'Authorization': f'Bearer {ec_tok}'})
        self.assertEqual(r2.status_code, 201, r2.get_data(as_text=True))
        exam_id = r2.get_json()['id']

        # Beta faculty cannot view Alpha exam
        r3 = self.client.get(f'/api/v2/exams/{exam_id}', headers={'Authorization': f'Bearer {beta_fac_tok}'})
        self.assertEqual(r3.status_code, 403)

        # Alpha faculty can view Alpha exam
        r4 = self.client.get(f'/api/v2/exams/{exam_id}', headers={'Authorization': f'Bearer {fac_tok}'})
        self.assertEqual(r4.status_code, 200)

    def test_exam_lifecycle_autosave_flagged_submit_and_faculty_review(self):
        ec_tok = self._login('ec@alpha.edu', 'pass1234')['token']
        fac_tok = self._login('fac@alpha.edu', 'pass1234')['token']
        stu_tok = self._login('alice@alpha.edu', 'pass1234')['token']

        now = datetime.utcnow()
        ex_res = self.client.post('/api/v2/exams', json={
            'title': 'Networks Quiz',
            'duration_minutes': 30,
            'start_time': (now - timedelta(minutes=1)).isoformat(),
            'end_time': (now + timedelta(hours=1)).isoformat(),
            'assign_all_college': True,
            'questions': [
                {'question_text': 'Port for HTTPS?', 'question_type': 'mcq', 'options': {'A': '80', 'B': '443'}, 'correct_answer': 'B', 'points': 10},
                {'question_text': 'Explain DNS', 'question_type': 'subjective', 'correct_answer': 'Domain Name System', 'points': 10},
            ],
        }, headers={'Authorization': f'Bearer {ec_tok}'})
        exam_id = ex_res.get_json()['id']

        start_res = self.client.post(f'/api/v2/exams/{exam_id}/start', json={}, headers={'Authorization': f'Bearer {stu_tok}'})
        self.assertEqual(start_res.status_code, 200)
        start_data = start_res.get_json()
        attempt_id = start_data['attempt']['id']
        q_mcq_id = start_data['questions'][0]['id']
        q_subj_id = start_data['questions'][1]['id']

        # Auto-save answers
        save_res = self.client.put(f'/api/v2/attempts/{attempt_id}/answers', json={
            'answers': {str(q_mcq_id): 'B', str(q_subj_id): 'Translates hostnames to IPs'}
        }, headers={'Authorization': f'Bearer {stu_tok}'})
        self.assertEqual(save_res.status_code, 200)

        # Log multiple high-severity violations with screenshot evidence so attempt becomes flagged (>=80)
        b64_img = 'data:image/jpeg;base64,' + base64.b64encode(_make_dummy_jpeg_bytes()).decode('ascii')
        for _ in range(5):
            ev_res = self.client.post('/api/v2/proctor/events', json={
                'attempt_id': attempt_id,
                'violation_type': 'tab_switch',
                'severity': 'high',
                'screenshot': b64_img,
            }, headers={'Authorization': f'Bearer {stu_tok}'})
            self.assertEqual(ev_res.status_code, 201)
        self.assertEqual(ev_res.get_json()['integrity_status'], 'flagged')

        # Flagged attempt MUST still be submittable!
        sub_res = self.client.post(f'/api/v2/attempts/{attempt_id}/submit', json={}, headers={'Authorization': f'Bearer {stu_tok}'})
        self.assertEqual(sub_res.status_code, 200)
        self.assertEqual(sub_res.get_json()['score'], 10.0)

        # Faculty fetches attempt detail + evidence + grades subjective + clears integrity
        det_res = self.client.get(f'/api/v2/monitoring/attempts/{attempt_id}', headers={'Authorization': f'Bearer {fac_tok}'})
        self.assertEqual(det_res.status_code, 200)
        det_data = det_res.get_json()
        self.assertEqual(len(det_data['violations']), 5)
        signed_ev_url = det_data['violations'][0]['evidences'][0]['signed_url']

        # Evidence requires auth (unauthenticated direct hit fails, signed URL succeeds)
        ev_id = det_data['violations'][0]['evidences'][0]['id']
        self.assertEqual(self.client.get(f'/api/v2/evidence/{ev_id}').status_code, 401)
        self.assertEqual(self.client.get(signed_ev_url).status_code, 200)

        # Beta faculty cannot view Alpha evidence
        beta_tok = self._login('fac@beta.edu', 'pass1234')['token']
        self.assertEqual(self.client.get(f'/api/v2/evidence/{ev_id}', headers={'Authorization': f'Bearer {beta_tok}'}).status_code, 401)

        # Faculty grades subjective answer and finalizes attempt
        rev_res = self.client.post(f'/api/v2/reviews/attempts/{attempt_id}', json={
            'decision': 'cleared',
            'question_marks': {str(q_subj_id): 8},
            'notes': 'Verified legitimate connection drop',
        }, headers={'Authorization': f'Bearer {fac_tok}'})
        self.assertEqual(rev_res.status_code, 200)
        self.assertEqual(rev_res.get_json()['attempt']['final_score'], 18.0)

        # CSV export & PDF export
        csv_res = self.client.get(f'/api/v2/reports/exams/{exam_id}/export.csv', headers={'Authorization': f'Bearer {fac_tok}'})
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn('alice@alpha.edu', csv_res.get_data(as_text=True))

        pdf_res = self.client.get(f'/api/v2/reports/attempts/{attempt_id}/pdf', headers={'Authorization': f'Bearer {fac_tok}'})
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.data.startswith(b'%PDF'))

    def test_seb_cryptographic_verification_and_plist(self):
        ec_tok = self._login('ec@alpha.edu', 'pass1234')['token']
        stu_tok = self._login('alice@alpha.edu', 'pass1234')['token']
        now = datetime.utcnow()

        ex_res = self.client.post('/api/v2/exams', json={
            'title': 'SEB Strict Exam',
            'duration_minutes': 60,
            'start_time': (now - timedelta(minutes=5)).isoformat(),
            'end_time': (now + timedelta(hours=2)).isoformat(),
            'assign_all_college': True,
            'policy': {'proctoring_mode': 'seb_strict', 'require_seb': True},
            'questions': [{'question_text': 'Q1', 'question_type': 'mcq', 'options': {'A': '1'}, 'correct_answer': 'A', 'points': 1}],
        }, headers={'Authorization': f'Bearer {ec_tok}'})
        exam = ex_res.get_json()
        exam_id = exam['id']
        config_key = exam['policy']['seb_config_key']
        self.assertTrue(len(config_key) == 64)

        # Normal browser (even with spoofed User-Agent) is rejected!
        spoof_res = self.client.post(
            f'/api/v2/exams/{exam_id}/start',
            json={},
            headers={'Authorization': f'Bearer {stu_tok}', 'User-Agent': 'SEB/3.5'},
        )
        self.assertEqual(spoof_res.status_code, 403)

        # Valid X-SafeExamBrowser-ConfigKeyHash succeeds!
        target_url = f"http://localhost/api/v2/exams/{exam_id}/start"
        ck_hash = hashlib.sha256(f"{target_url}{config_key}".encode('utf-8')).hexdigest()
        ok_res = self.client.post(
            f'/api/v2/exams/{exam_id}/start',
            json={},
            headers={
                'Authorization': f'Bearer {stu_tok}',
                'X-SafeExamBrowser-ConfigKeyHash': ck_hash,
            },
        )
        self.assertEqual(ok_res.status_code, 200, ok_res.get_data(as_text=True))
        self.assertTrue(ok_res.get_json()['attempt']['seb_verified'])

        # Issue ticket & download .seb XML plist
        t_res = self.client.post(f'/api/v2/exams/{exam_id}/seb-ticket', headers={'Authorization': f'Bearer {stu_tok}'})
        self.assertEqual(t_res.status_code, 200)
        self.assertTrue(t_res.get_json()['sebs_url'].startswith('sebs://') or t_res.get_json()['sebs_url'].startswith('seb://'))
        cfg_res = self.client.get(f"/api/v2/seb/config/{exam_id}?ticket={t_res.get_json()['ticket']}")
        self.assertEqual(cfg_res.status_code, 200)
        self.assertIn(b'<plist', cfg_res.data)

    def test_csv_import_dry_run_and_commit(self):
        ca_tok = self._login('cadmin@alpha.edu', 'pass1234')['token']
        csv_body = (
            "roll_number,name,email,department_code,semester,batch_year\n"
            "ALPHA101,Charlie Puth,charlie@alpha.edu,CSE,Sem 4,2027\n"
            "ALPHA102,,bad@alpha.edu,CSE,Sem 4,2027\n"
        ).encode('utf-8')

        dry = self.client.post(
            '/api/v2/imports/students?dry_run=true',
            data={'file': (io.BytesIO(csv_body), 'students.csv')},
            headers={'Authorization': f'Bearer {ca_tok}'},
            content_type='multipart/form-data',
        )
        self.assertEqual(dry.status_code, 200)
        self.assertEqual(dry.get_json()['valid_rows'], 1)
        self.assertEqual(dry.get_json()['invalid_rows'], 1)

        commit = self.client.post(
            '/api/v2/imports/students',
            data={'file': (io.BytesIO(csv_body), 'students.csv')},
            headers={'Authorization': f'Bearer {ca_tok}'},
            content_type='multipart/form-data',
        )
        self.assertEqual(commit.status_code, 200)
        self.assertEqual(commit.get_json()['created'], 1)
        self.assertEqual(commit.get_json()['failed'], 1)

    def test_rest_erp_adapter_sync_and_legacy_backfill(self):
        ca_tok = self._login('cadmin@alpha.edu', 'pass1234')['token']
        intg_res = self.client.post('/api/v2/integrations', json={
            'erp_vendor': 'campus-rest',
            'integration_mode': 'rest_api',
            'base_url': 'https://erp.example.edu/api',
            'auth_type': 'bearer',
            'credentials': {'token': 'secret-erp-token'},
            'field_mapping': {
                'endpoints': {
                    'health': '/health',
                    'departments': '/departments',
                    'courses': '/courses',
                    'students': '/students',
                    'examinations': '/exams',
                },
                'pagination': {'data_key': 'items', 'page_size': 50},
            },
        }, headers={'Authorization': f'Bearer {ca_tok}'})
        self.assertEqual(intg_res.status_code, 201)
        intg_id = intg_res.get_json()['id']

        mock_responses = {
            '/departments': {'items': [{'id': 'D-ECE', 'code': 'ECE', 'name': 'Electronics'}]},
            '/courses': {'items': [{'id': 'C-101', 'code': 'ECE101', 'name': 'Circuits', 'department_code': 'ECE', 'semester': 'Sem 2', 'credits': 4}]},
            '/students': {'items': [{'id': 'S-99', 'roll_number': 'ALPHA999', 'name': 'Maya Lin', 'email': 'maya@alpha.edu', 'department_code': 'ECE', 'semester': 'Sem 2', 'status': 'active'}]},
            '/exams': {'items': []},
        }

        def fake_request_json(adapter_self, path, params=None):
            return mock_responses.get(path, {'items': []})

        with patch('erp.rest_adapter.RESTERPAdapter._request_json', new=fake_request_json):
            sync_res = self.client.post(f'/api/v2/integrations/{intg_id}/sync', headers={'Authorization': f'Bearer {ca_tok}'})
            self.assertEqual(sync_res.status_code, 200)
            logs = sync_res.get_json()['logs']
            self.assertEqual(len(logs), 4)
            self.assertTrue(all(l['status'] == 'success' for l in logs))

        with self.app.app_context():
            maya = Student.query.filter_by(email='maya@alpha.edu').first()
            self.assertIsNotNone(maya)
            self.assertEqual(maya.roll_number, 'ALPHA999')

    def test_real_legacy_sqlite_migration_preserves_data(self):
        import sqlite3
        legacy_db = os.path.join(self.tmpdir.name, 'legacy.db')
        conn = sqlite3.connect(legacy_db)
        conn.executescript("""
            CREATE TABLE students (id INTEGER PRIMARY KEY, name VARCHAR(100), email VARCHAR(100) UNIQUE, password_hash VARCHAR(255), status VARCHAR(20), created_at DATETIME);
            CREATE TABLE admins (id INTEGER PRIMARY KEY, name VARCHAR(100), email VARCHAR(100) UNIQUE, password_hash VARCHAR(255), role VARCHAR(20), created_at DATETIME);
            CREATE TABLE activity_logs (id INTEGER PRIMARY KEY, user_id INTEGER, user_role VARCHAR(20), action TEXT, ip_address VARCHAR(45), timestamp DATETIME);
            CREATE TABLE exams (id INTEGER PRIMARY KEY, title VARCHAR(150), description TEXT, duration_minutes INTEGER, start_time DATETIME, end_time DATETIME, created_by INTEGER, created_at DATETIME);
            CREATE TABLE questions (id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL, question_text TEXT, question_type VARCHAR(20), options_json TEXT, correct_answer TEXT, points INTEGER, created_at DATETIME);
            CREATE TABLE results (id INTEGER PRIMARY KEY, student_id INTEGER, exam_id INTEGER, answers_json TEXT, score FLOAT, status VARCHAR(20), suspicious_score FLOAT, started_at DATETIME, submitted_at DATETIME);
            CREATE TABLE violations (id INTEGER PRIMARY KEY, result_id INTEGER, violation_type VARCHAR(50), timestamp DATETIME, screenshot_url VARCHAR(255), severity VARCHAR(20));

            INSERT INTO admins VALUES (1, 'Legacy Admin', 'oldadmin@exam.com', 'hash', 'superadmin', '2026-01-01 00:00:00');
            INSERT INTO students VALUES (1, 'Legacy Student', 'oldstu@exam.com', 'hash', 'active', '2026-01-01 00:00:00');
            INSERT INTO exams VALUES (1, 'Legacy Exam', 'Desc', 60, '2026-01-01 00:00:00', '2026-12-31 00:00:00', 1, '2026-01-01 00:00:00');
            INSERT INTO questions VALUES (1, 1, 'Q1', 'mcq', '{"A":"1"}', 'A', 2, '2026-01-01 00:00:00');
            INSERT INTO results VALUES (1, 1, 1, '{"1":"A"}', 2.0, 'submitted', 10.0, '2026-01-01 00:00:00', '2026-01-01 01:00:00');
            INSERT INTO violations VALUES (1, 1, 'tab_switch', '2026-01-01 00:10:00', '/api/uploads/foo.png', 'high');
            INSERT INTO activity_logs VALUES (1, 1, 'student', 'Legacy login', '127.0.0.1', '2026-01-01 00:00:00');
        """)
        conn.commit()
        conn.close()

        migrated_app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': f'sqlite:///{legacy_db}',
            'ENABLE_YOLO': False,
            'ENABLE_MEDIAPIPE': False,
        })
        with migrated_app.app_context():
            self.assertEqual(Student.query.filter_by(email='oldstu@exam.com').count(), 1)
            self.assertEqual(Faculty.query.filter_by(email='oldadmin@exam.com').count(), 1)
            self.assertEqual(Examination.query.filter_by(title='Legacy Exam').count(), 1)
            self.assertEqual(ExamAttempt.query.filter_by(legacy_result_id=1).count(), 1)
            self.assertEqual(ViolationEvent.query.filter_by(legacy_violation_id=1).count(), 1)


if __name__ == '__main__':
    unittest.main()
