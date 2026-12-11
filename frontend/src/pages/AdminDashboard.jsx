import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import {
  Users, AlertTriangle, Download, Search, ShieldAlert, Trash2, Plus, Calendar,
  Clock, BarChart3, Moon, Sun, LogOut, X, Radio, FileText, MessageSquare,
  Building2, RefreshCw, Upload, CheckCircle2, XCircle, Lock
} from 'lucide-react';
import { Doughnut, Bar, Line } from 'react-chartjs-2';
import {
  Chart as ChartJS, CategoryScale, LinearScale, BarElement, PointElement,
  LineElement, Title, Tooltip, Legend, ArcElement
} from 'chart.js';
import { motion, AnimatePresence } from 'framer-motion';

ChartJS.register(CategoryScale, LinearScale, BarElement, PointElement, LineElement, Title, Tooltip, Legend, ArcElement);

export default function AdminDashboard() {
  const { apiOffline, API_V2_URL, logout, darkMode, setDarkMode, user, role, showToast, apiV2 } = useApp();
  const navigate = useNavigate();

  const [activeView, setActiveView] = useState('dashboard');
  const [loading, setLoading] = useState(true);

  const [overview, setOverview] = useState(null);
  const [attempts, setAttempts] = useState([]);
  const [exams, setExams] = useState([]);
  const [students, setStudents] = useState([]);
  const [facultyList, setFacultyList] = useState([]);
  const [colleges, setColleges] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [courses, setCourses] = useState([]);
  const [integrations, setIntegrations] = useState([]);
  const [syncLogs, setSyncLogs] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);

  const [searchTerm, setSearchTerm] = useState('');
  const [selectedAttemptId, setSelectedAttemptId] = useState(null);
  const [attemptDetail, setAttemptDetail] = useState(null);
  const [gradingMarks, setGradingMarks] = useState({});
  const [reviewNotes, setReviewNotes] = useState('');

  const [warnTarget, setWarnTarget] = useState(null);
  const [warnMessage, setWarnMessage] = useState('');

  // Create Exam Modal
  const [showCreateExam, setShowCreateExam] = useState(false);
  const [examTitle, setExamTitle] = useState('');
  const [examDesc, setExamDesc] = useState('');
  const [examDuration, setExamDuration] = useState(60);
  const [examStart, setExamStart] = useState('');
  const [examEnd, setExamEnd] = useState('');
  const [proctoringMode, setProctoringMode] = useState('standard_browser');
  const [sebFallback, setSebFallback] = useState(false);
  const [maxTabSwitches, setMaxTabSwitches] = useState(3);
  const [maxWarnings, setMaxWarnings] = useState(5);
  const [assignAllCollege, setAssignAllCollege] = useState(true);
  const [newQuestions, setNewQuestions] = useState([
    { question_text: '', question_type: 'mcq', options: { A: '', B: '', C: '', D: '' }, correct_answer: '', points: 2 }
  ]);

  // Directory & ERP Forms
  const [newCollege, setNewCollege] = useState({ name: '', code: '', domain: '' });
  const [newDept, setNewDept] = useState({ code: '', name: '' });
  const [newCourse, setNewCourse] = useState({ code: '', name: '', department_id: '' });
  const [newStaff, setNewStaff] = useState({ name: '', email: '', password: '', role: 'faculty' });
  const [erpForm, setErpForm] = useState({
    erp_vendor: 'generic', integration_mode: 'rest_api', base_url: '', auth_type: 'bearer',
    token: '', oidc_issuer: '', oidc_client_id: '', oidc_client_secret: '',
    students_endpoint: '/students', departments_endpoint: '/departments', courses_endpoint: '/courses',
  });
  const [csvEntity, setCsvEntity] = useState('students');
  const [csvFile, setCsvFile] = useState(null);
  const [csvPreview, setCsvPreview] = useState(null);

  const isSuperAdmin = role === 'super_admin';
  const isCollegeAdmin = role === 'college_admin' || isSuperAdmin;
  const canManageExams = ['super_admin', 'college_admin', 'exam_controller', 'faculty'].includes(role);

  useEffect(() => {
    fetchAllData();
  }, [activeView]);

  const fetchAllData = async () => {
    setLoading(true);
    if (apiOffline) {
      setOverview({
        total_students: 2, total_exams: 1, active_attempts: 0, flagged_attempts: 0, total_violations: 0,
        analytics: { violation_types: {}, score_distribution: { safe: 1, warning: 0, critical: 0 }, seven_day_trend: { labels: ['D1', 'D2', 'D3'], counts: [0, 0, 0] } },
        recent_violations: [],
      });
      setLoading(false);
      return;
    }

    try {
      const [ovRes, attRes, exRes, stuRes] = await Promise.all([
        apiV2.get('/monitoring/overview'),
        apiV2.get('/monitoring/attempts'),
        apiV2.get('/exams'),
        apiV2.get('/students'),
      ]);
      setOverview(ovRes.data);
      setAttempts(attRes.data || []);
      setExams(exRes.data || []);
      setStudents(stuRes.data || []);

      if (activeView === 'directory' || activeView === 'erp') {
        const calls = [apiV2.get('/colleges'), apiV2.get('/departments'), apiV2.get('/courses')];
        if (isCollegeAdmin) {
          calls.push(apiV2.get('/faculty'), apiV2.get('/integrations'), apiV2.get('/sync-logs'), apiV2.get('/audit-logs'));
        }
        const results = await Promise.all(calls);
        setColleges(results[0].data || []);
        setDepartments(results[1].data || []);
        setCourses(results[2].data || []);
        if (isCollegeAdmin) {
          setFacultyList(results[3].data || []);
          setIntegrations(results[4].data || []);
          setSyncLogs(results[5].data || []);
          setAuditLogs(results[6].data || []);
        }
      }
    } catch (err) {
      showToast(err.response?.data?.msg || 'Failed to load monitoring data', 'error');
    }
    setLoading(false);
  };

  const openAttemptReview = async (attemptId) => {
    setSelectedAttemptId(attemptId);
    setAttemptDetail(null);
    setReviewNotes('');
    try {
      const res = await apiV2.get(`/monitoring/attempts/${attemptId}`);
      setAttemptDetail(res.data);
      const initialMarks = {};
      (res.data.questions_and_answers || []).forEach((qa) => {
        if (qa.answer) initialMarks[qa.question.id] = qa.answer.marks_awarded ?? 0;
      });
      setGradingMarks(initialMarks);
    } catch {
      showToast('Failed to load attempt evidence', 'error');
    }
  };

  const handleReviewViolation = async (violationId, decision) => {
    try {
      await apiV2.post(`/reviews/violations/${violationId}`, { decision });
      showToast(`Violation marked as ${decision.replace('_', ' ')}`, 'success');
      openAttemptReview(selectedAttemptId);
      fetchAllData();
    } catch {
      showToast('Failed to update violation review', 'error');
    }
  };

  const handleFinalizeAttemptReview = async (decision) => {
    try {
      await apiV2.post(`/reviews/attempts/${selectedAttemptId}`, {
        decision,
        question_marks: gradingMarks,
        notes: reviewNotes,
      });
      showToast(`Attempt review saved (${decision})`, 'success');
      openAttemptReview(selectedAttemptId);
      fetchAllData();
    } catch {
      showToast('Failed to finalize review', 'error');
    }
  };

  const handleDownloadPdf = async (attemptId) => {
    try {
      const res = await apiV2.post(`/reports/attempts/${attemptId}/download-token`);
      const originBase = API_V2_URL.replace(/\/api\/v2$/, '');
      window.open(`${originBase}${res.data.download_url}`, '_blank');
    } catch {
      showToast('PDF export failed', 'error');
    }
  };

  const handleExportCsv = async (examId) => {
    try {
      const res = await apiV2.get(`/reports/exams/${examId}/export.csv`, { responseType: 'blob' });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement('a');
      a.href = url;
      a.download = `exam_${examId}_results.csv`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch {
      showToast('CSV export failed', 'error');
    }
  };

  const handleDownloadSebConfig = async (examId) => {
    try {
      const res = await apiV2.get(`/seb/config/${examId}`, { responseType: 'blob' });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement('a');
      a.href = url;
      a.download = `aegis_exam_${examId}.seb`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch {
      showToast('Failed to download .seb config', 'error');
    }
  };

  const handleSendWarning = async () => {
    if (!warnTarget || !warnMessage.trim()) return;
    try {
      await apiV2.post(`/monitoring/attempts/${warnTarget.id}/warn`, { message: warnMessage });
      showToast(`Live warning queued for ${warnTarget.student_name}`, 'success');
      setWarnTarget(null);
      setWarnMessage('');
    } catch {
      showToast('Failed to send warning', 'error');
    }
  };

  const handleTerminateAttempt = async (att) => {
    try {
      await apiV2.post(`/monitoring/attempts/${att.id}/terminate`, { reason: 'Terminated by invigilator during live monitoring.' });
      showToast(`Session terminated for ${att.student_name}`, 'warning');
      fetchAllData();
    } catch {
      showToast('Failed to terminate session', 'error');
    }
  };

  const handleUpdateStudentStatus = async (stuId, curStatus) => {
    const next = curStatus === 'active' ? 'suspended' : 'active';
    try {
      await apiV2.put(`/students/${stuId}/status`, { status: next });
      showToast(`Student status set to ${next}`, 'success');
      fetchAllData();
    } catch {
      showToast('Failed to update student status', 'error');
    }
  };

  const handleCreateExamSubmit = async (e) => {
    e.preventDefault();
    try {
      await apiV2.post('/exams', {
        title: examTitle,
        description: examDesc,
        duration_minutes: Number(examDuration),
        start_time: examStart,
        end_time: examEnd,
        assign_all_college: assignAllCollege,
        policy: {
          proctoring_mode: proctoringMode,
          require_seb: proctoringMode === 'seb_strict',
          seb_allow_fallback_standard_browser: sebFallback,
          max_tab_switches: Number(maxTabSwitches),
          max_warnings_auto_submit: Number(maxWarnings),
        },
        questions: newQuestions,
      });
      showToast('Examination created with policy & SEB config', 'success');
      setShowCreateExam(false);
      fetchAllData();
    } catch (err) {
      showToast(err.response?.data?.msg || 'Error creating examination', 'error');
    }
  };

  const handleCreateCollege = async (e) => {
    e.preventDefault();
    try {
      await apiV2.post('/colleges', newCollege);
      setNewCollege({ name: '', code: '', domain: '' });
      showToast('College created', 'success');
      fetchAllData();
    } catch (err) {
      showToast(err.response?.data?.msg || 'Failed to create college', 'error');
    }
  };

  const handleCreateDept = async (e) => {
    e.preventDefault();
    try {
      await apiV2.post('/departments', newDept);
      setNewDept({ code: '', name: '' });
      showToast('Department added', 'success');
      fetchAllData();
    } catch (err) {
      showToast(err.response?.data?.msg || 'Failed to add department', 'error');
    }
  };

  const handleCreateCourse = async (e) => {
    e.preventDefault();
    try {
      await apiV2.post('/courses', newCourse);
      setNewCourse({ code: '', name: '', department_id: '' });
      showToast('Course added', 'success');
      fetchAllData();
    } catch (err) {
      showToast(err.response?.data?.msg || 'Failed to add course', 'error');
    }
  };

  const handleCreateStaff = async (e) => {
    e.preventDefault();
    try {
      await apiV2.post('/faculty', newStaff);
      setNewStaff({ name: '', email: '', password: '', role: 'faculty' });
      showToast('Staff account provisioned', 'success');
      fetchAllData();
    } catch (err) {
      showToast(err.response?.data?.msg || 'Failed to create staff user', 'error');
    }
  };

  const handleSaveIntegration = async (e) => {
    e.preventDefault();
    try {
      await apiV2.post('/integrations', {
        erp_vendor: erpForm.erp_vendor,
        integration_mode: erpForm.integration_mode,
        base_url: erpForm.base_url,
        auth_type: erpForm.auth_type,
        oidc_issuer: erpForm.oidc_issuer,
        oidc_client_id: erpForm.oidc_client_id,
        credentials: {
          token: erpForm.token || undefined,
          oidc_client_secret: erpForm.oidc_client_secret || undefined,
        },
        field_mapping: {
          endpoints: {
            students: erpForm.students_endpoint,
            departments: erpForm.departments_endpoint,
            courses: erpForm.courses_endpoint,
          },
        },
      });
      showToast('ERP integration configuration encrypted and saved', 'success');
      fetchAllData();
    } catch (err) {
      showToast(err.response?.data?.msg || 'Failed to save integration', 'error');
    }
  };

  const handleCsvUpload = async (dryRun) => {
    if (!csvFile) {
      showToast('Select a .csv or .xlsx file first', 'warning');
      return;
    }
    const fd = new FormData();
    fd.append('file', csvFile);
    try {
      const res = await apiV2.post(`/imports/${csvEntity}?dry_run=${dryRun}`, fd);
      if (dryRun) {
        setCsvPreview(res.data);
        showToast(`Dry-run: ${res.data.valid_rows} valid, ${res.data.invalid_rows} invalid`, 'info');
      } else {
        setCsvPreview(null);
        setCsvFile(null);
        showToast(`Imported: ${res.data.created} created, ${res.data.updated} updated`, 'success');
        fetchAllData();
      }
    } catch (err) {
      showToast(err.response?.data?.msg || 'Import failed', 'error');
    }
  };

  const originBase = API_V2_URL.replace(/\/api\/v2$/, '');
  const filteredAttempts = attempts.filter((a) =>
    (a.student_name || '').toLowerCase().includes(searchTerm.toLowerCase()) ||
    (a.student_email || '').toLowerCase().includes(searchTerm.toLowerCase()) ||
    (a.roll_number || '').toLowerCase().includes(searchTerm.toLowerCase()) ||
    (a.exam_title || '').toLowerCase().includes(searchTerm.toLowerCase())
  );

  const barChartData = {
    labels: overview?.analytics?.violation_types ? Object.keys(overview.analytics.violation_types).map((k) => k.replaceAll('_', ' ').toUpperCase()) : [],
    datasets: [{
      label: 'Incidents',
      data: overview?.analytics?.violation_types ? Object.values(overview.analytics.violation_types) : [],
      backgroundColor: ['#2563EB', '#7C3AED', '#EC4899', '#F59E0B', '#10B981', '#6366F1'],
      borderRadius: 8,
    }],
  };

  const pieChartData = {
    labels: ['Safe (<30%)', 'Warning (30-79%)', 'Flagged (>=80%)'],
    datasets: [{
      data: overview?.analytics?.score_distribution
        ? [overview.analytics.score_distribution.safe, overview.analytics.score_distribution.warning, overview.analytics.score_distribution.critical]
        : [1, 0, 0],
      backgroundColor: ['#10B981', '#F59E0B', '#EF4444'],
      borderWidth: 0,
    }],
  };

  const lineChartData = {
    labels: overview?.analytics?.seven_day_trend?.labels || [],
    datasets: [{
      label: 'Daily Violations',
      data: overview?.analytics?.seven_day_trend?.counts || [],
      borderColor: '#7C3AED',
      backgroundColor: 'rgba(124, 58, 237, 0.15)',
      tension: 0.35,
      fill: true,
    }],
  };

  const navItems = [
    { id: 'dashboard', label: 'Control Center', icon: BarChart3, show: true },
    { id: 'live', label: 'Live Monitor', icon: Radio, show: true },
    { id: 'violations', label: 'Evidence & Review', icon: AlertTriangle, show: true },
    { id: 'exams', label: 'Examinations', icon: Calendar, show: canManageExams },
    { id: 'directory', label: 'Directory & Roles', icon: Users, show: isCollegeAdmin || role === 'exam_controller' },
    { id: 'erp', label: 'ERP, SSO & Logs', icon: Building2, show: isCollegeAdmin },
  ].filter((n) => n.show);

  return (
    <div className={`min-h-screen font-sans flex overflow-hidden ${darkMode ? 'dark bg-darkBg text-white' : 'bg-gray-50 text-gray-800'}`}>
      <aside className="w-64 border-r border-darkBorder/40 bg-darkCard/85 backdrop-blur-md shrink-0 flex-col justify-between hidden lg:flex">
        <div className="p-6 space-y-8">
          <div className="flex items-center space-x-2.5">
            <Radio className="w-6 h-6 text-brandPurple animate-pulse" />
            <span className="font-extrabold text-xl tracking-tight bg-gradient-to-r from-brandBlue to-brandPurple bg-clip-text text-transparent">
              AegisProctor
            </span>
          </div>

          <nav className="space-y-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveView(item.id)}
                  className={`w-full flex items-center space-x-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                    activeView === item.id ? 'bg-brandBlue text-white shadow-lg' : 'text-slate-400 hover:bg-slate-900/35'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="p-6 border-t border-darkBorder/40 flex flex-col gap-4">
          <div className="flex items-center space-x-2">
            <button onClick={() => setDarkMode(!darkMode)} className="p-2 rounded-lg bg-slate-800 hover:opacity-80">
              {darkMode ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-indigo-400" />}
            </button>
            <div className="min-w-0">
              <p className="text-xs font-bold truncate">{user?.name || 'Staff Member'}</p>
              <p className="text-[10px] text-brandBlue uppercase font-bold truncate">{(role || 'faculty').replace('_', ' ')}</p>
            </div>
          </div>
          <button
            onClick={() => { logout(); navigate('/'); }}
            className="w-full flex items-center justify-center space-x-1.5 px-3 py-2 border border-darkBorder hover:border-red-500 hover:text-red-400 rounded-lg text-[10px] font-bold text-slate-400"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto min-h-screen relative p-6 sm:p-10">
        {loading ? (
          <div className="absolute inset-0 bg-darkBg flex items-center justify-center">
            <div className="w-8 h-8 border-4 border-t-brandBlue border-brandBlue/20 rounded-full animate-spin" />
          </div>
        ) : (
          <div className="space-y-8">
            {activeView === 'dashboard' && (
              <>
                <div className="flex items-center justify-between border-b border-darkBorder/40 pb-4">
                  <div>
                    <h2 className="text-2xl font-extrabold">Examination & Proctoring Control Center</h2>
                    <p className="text-xs text-slate-400 mt-1">
                      {user?.college_name || 'Platform Scope'} • Role: <span className="uppercase font-bold text-slate-200">{(role || '').replace('_', ' ')}</span>
                    </p>
                  </div>
                  {canManageExams && (
                    <button onClick={() => setShowCreateExam(true)} className="px-4 py-2 bg-brandBlue text-white text-xs font-bold rounded-xl flex items-center space-x-1">
                      <Plus className="w-4 h-4" /><span>Create Examination</span>
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
                  <div className="bg-darkCard p-6 border border-darkBorder rounded-2xl flex items-center space-x-4">
                    <div className="p-3 bg-brandBlue/10 rounded-xl text-brandBlue"><Users className="w-6 h-6" /></div>
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">Students</p><p className="text-2xl font-extrabold">{overview?.total_students || 0}</p></div>
                  </div>
                  <div className="bg-darkCard p-6 border border-darkBorder rounded-2xl flex items-center space-x-4">
                    <div className="p-3 bg-violet-500/10 rounded-xl text-violet-400"><Radio className="w-6 h-6" /></div>
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">Live Attempts</p><p className="text-2xl font-extrabold">{overview?.active_attempts || 0}</p></div>
                  </div>
                  <div className="bg-darkCard p-6 border border-darkBorder rounded-2xl flex items-center space-x-4">
                    <div className="p-3 bg-amber-500/10 rounded-xl text-amber-500"><AlertTriangle className="w-6 h-6" /></div>
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">Violations</p><p className="text-2xl font-extrabold text-amber-500">{overview?.total_violations || 0}</p></div>
                  </div>
                  <div className="bg-darkCard p-6 border border-darkBorder rounded-2xl flex items-center space-x-4">
                    <div className="p-3 bg-rose-500/10 rounded-xl text-rose-500"><ShieldAlert className="w-6 h-6" /></div>
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">Flagged Attempts</p><p className="text-2xl font-extrabold text-rose-500">{overview?.flagged_attempts || 0}</p></div>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                  <div className="md:col-span-2 bg-darkCard border border-darkBorder rounded-3xl p-6">
                    <h3 className="text-base font-bold mb-4">Violation Categories</h3>
                    <div className="h-56"><Bar data={barChartData} options={{ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } }} /></div>
                  </div>
                  <div className="bg-darkCard border border-darkBorder rounded-3xl p-6">
                    <h3 className="text-base font-bold mb-4">Attempt Risk Distribution</h3>
                    <div className="h-56"><Doughnut data={pieChartData} options={{ responsive: true, maintainAspectRatio: false }} /></div>
                  </div>
                  <div className="md:col-span-3 bg-darkCard border border-darkBorder rounded-3xl p-6">
                    <h3 className="text-base font-bold mb-4">7-Day Violation Telemetry Trend</h3>
                    <div className="h-56"><Line data={lineChartData} options={{ responsive: true, maintainAspectRatio: false }} /></div>
                  </div>
                </div>
              </>
            )}

            {activeView === 'live' && (
              <div className="space-y-6">
                <div className="flex justify-between items-center">
                  <div>
                    <h2 className="text-2xl font-extrabold">Live Examination Monitoring</h2>
                    <p className="text-xs text-slate-400">Real-time attempt telemetry, heartbeats, SEB verification, and remote proctor actions.</p>
                  </div>
                  <button onClick={fetchAllData} className="px-3 py-2 border border-darkBorder rounded-xl text-xs font-bold flex items-center gap-1.5">
                    <RefreshCw className="w-3.5 h-3.5" /><span>Refresh</span>
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                  {attempts.length === 0 ? (
                    <p className="text-xs text-slate-400">No examination attempts recorded yet.</p>
                  ) : attempts.map((att) => (
                    <div key={att.id} className={`bg-darkCard rounded-2xl p-5 border-2 space-y-4 ${
                      att.integrity_status === 'flagged' ? 'border-rose-500/70' : att.suspicious_score >= 30 ? 'border-amber-500/70' : 'border-emerald-500/40'
                    }`}>
                      <div className="flex justify-between items-start">
                        <div>
                          <h4 className="font-bold text-sm">{att.student_name}</h4>
                          <p className="text-[10px] text-slate-400">{att.roll_number || att.student_email}</p>
                        </div>
                        <span className="px-2 py-0.5 rounded bg-slate-900 text-[10px] font-bold uppercase text-slate-300">{att.status}</span>
                      </div>
                      <p className="text-xs text-slate-300 line-clamp-1">{att.exam_title}</p>
                      <div className="text-[11px] space-y-1 text-slate-400 border-t border-darkBorder/40 pt-3">
                        <div className="flex justify-between"><span>Launch Mode</span><span className="font-bold text-slate-200">{att.seb_verified ? 'SEB VERIFIED' : att.launch_mode}</span></div>
                        <div className="flex justify-between"><span>Suspicion Score</span><span className="font-bold text-amber-400">{att.suspicious_score}%</span></div>
                        <div className="flex justify-between"><span>Violations</span><span className="font-bold text-rose-400">{att.violations_count}</span></div>
                      </div>
                      <div className="grid grid-cols-3 gap-2 pt-2">
                        <button onClick={() => openAttemptReview(att.id)} className="py-1.5 bg-slate-800 rounded-lg text-[10px] font-bold">Evidence</button>
                        <button onClick={() => setWarnTarget(att)} className="py-1.5 bg-brandBlue/15 text-brandBlue rounded-lg text-[10px] font-bold">Warn</button>
                        <button disabled={att.status !== 'in_progress'} onClick={() => handleTerminateAttempt(att)} className="py-1.5 bg-rose-500/15 text-rose-400 rounded-lg text-[10px] font-bold disabled:opacity-30">Terminate</button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeView === 'violations' && (
              <div className="bg-darkCard border border-darkBorder rounded-3xl p-6 space-y-6">
                <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                  <div>
                    <h3 className="text-lg font-bold">Student Attempts, Evidence & Faculty Review</h3>
                    <p className="text-xs text-slate-400">Inspect violation screenshots, grade subjective/coding answers, and finalize results.</p>
                  </div>
                </div>
                <div className="relative">
                  <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500 w-4 h-4" />
                  <input
                    type="text"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder="Filter by student name, roll number, email, or exam..."
                    className="w-full pl-10 pr-4 py-2.5 bg-slate-900 border border-darkBorder rounded-xl text-xs text-white"
                  />
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="border-b border-darkBorder/40 text-slate-500 text-xs uppercase font-extrabold">
                        <th className="pb-3">Student</th>
                        <th className="pb-3">Examination</th>
                        <th className="pb-3 text-center">Score</th>
                        <th className="pb-3 text-center">Suspicion</th>
                        <th className="pb-3 text-center">Integrity</th>
                        <th className="pb-3 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-darkBorder/30">
                      {filteredAttempts.map((att) => (
                        <tr key={att.id}>
                          <td className="py-4"><p className="font-bold">{att.student_name}</p><p className="text-xs text-slate-500">{att.roll_number || att.student_email}</p></td>
                          <td className="py-4 text-xs text-slate-300">{att.exam_title}</td>
                          <td className="py-4 text-center font-bold">{att.final_score}</td>
                          <td className="py-4 text-center font-bold text-amber-400">{att.suspicious_score}%</td>
                          <td className="py-4 text-center text-xs uppercase font-bold">{att.integrity_status}</td>
                          <td className="py-4 text-right">
                            <div className="flex justify-end space-x-2">
                              <button onClick={() => openAttemptReview(att.id)} className="px-3 py-1 bg-slate-800 text-xs font-bold rounded">Review Evidence</button>
                              <button onClick={() => handleDownloadPdf(att.id)} className="p-1.5 bg-brandPurple/15 text-brandPurple rounded"><Download className="w-3.5 h-3.5" /></button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {activeView === 'exams' && (
              <div className="bg-darkCard border border-darkBorder rounded-3xl p-6 space-y-6">
                <div className="flex justify-between items-center">
                  <div>
                    <h3 className="text-lg font-bold">Examinations & Proctoring Policies</h3>
                    <p className="text-xs text-slate-400">Manage exam windows, SEB lockdown configurations, and CSV result exports.</p>
                  </div>
                  <button onClick={() => setShowCreateExam(true)} className="px-4 py-2 bg-brandBlue text-white text-xs font-bold rounded-xl flex items-center gap-1">
                    <Plus className="w-4 h-4" /><span>Create Exam</span>
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  {exams.map((ex) => (
                    <div key={ex.id} className="p-5 border border-darkBorder rounded-2xl bg-slate-900/30 space-y-4">
                      <div className="flex justify-between items-start">
                        <div>
                          <h4 className="font-bold text-base">{ex.title}</h4>
                          <p className="text-xs text-slate-400 mt-1">{ex.description}</p>
                        </div>
                        <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${ex.policy?.require_seb ? 'bg-purple-500/20 text-purple-300' : 'bg-blue-500/20 text-blue-300'}`}>
                          {ex.policy?.require_seb ? 'SEB Strict' : 'Browser Security'}
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-4 text-xs text-slate-400">
                        <span className="flex items-center gap-1"><Clock className="w-3.5 h-3.5" />{ex.duration_minutes}m</span>
                        <span>Questions: {ex.question_count || 0}</span>
                        <span>Attempts: {ex.attempt_count || 0}</span>
                      </div>
                      <div className="flex flex-wrap gap-2 pt-2 border-t border-darkBorder/40">
                        <button onClick={() => handleDownloadSebConfig(ex.id)} className="px-3 py-1.5 bg-purple-600/20 text-purple-300 text-xs font-bold rounded-lg flex items-center gap-1">
                          <Lock className="w-3.5 h-3.5" /><span>Download .seb</span>
                        </button>
                        <button onClick={() => handleExportCsv(ex.id)} className="px-3 py-1.5 bg-slate-800 text-slate-200 text-xs font-bold rounded-lg flex items-center gap-1">
                          <FileText className="w-3.5 h-3.5" /><span>Export CSV</span>
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeView === 'directory' && (
              <div className="space-y-8">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <form onSubmit={handleCreateDept} className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-3">
                    <h4 className="font-bold text-sm">Add Department</h4>
                    <input type="text" required placeholder="Code (e.g. CSE)" value={newDept.code} onChange={(e) => setNewDept({ ...newDept, code: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <input type="text" required placeholder="Department Name" value={newDept.name} onChange={(e) => setNewDept({ ...newDept, name: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <button type="submit" className="px-4 py-2 bg-brandBlue text-white rounded-xl text-xs font-bold">Add Department</button>
                  </form>

                  <form onSubmit={handleCreateCourse} className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-3">
                    <h4 className="font-bold text-sm">Add Course ({courses.length} active)</h4>
                    <input type="text" required placeholder="Course Code (e.g. CS201)" value={newCourse.code} onChange={(e) => setNewCourse({ ...newCourse, code: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <input type="text" required placeholder="Course Name" value={newCourse.name} onChange={(e) => setNewCourse({ ...newCourse, name: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <select value={newCourse.department_id} onChange={(e) => setNewCourse({ ...newCourse, department_id: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs">
                      <option value="">Select Department (Optional)</option>
                      {departments.map((d) => <option key={d.id} value={d.id}>{d.code} — {d.name}</option>)}
                    </select>
                    <button type="submit" className="px-4 py-2 bg-brandBlue text-white rounded-xl text-xs font-bold">Add Course</button>
                  </form>
                </div>

                {isCollegeAdmin && (
                  <form onSubmit={handleCreateStaff} className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-4">
                    <h4 className="font-bold text-sm">Provision Staff / Role Account ({facultyList.length} total)</h4>
                    <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                      <input type="text" required placeholder="Full Name" value={newStaff.name} onChange={(e) => setNewStaff({ ...newStaff, name: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                      <input type="email" required placeholder="Email" value={newStaff.email} onChange={(e) => setNewStaff({ ...newStaff, email: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                      <input type="password" required placeholder="Initial Password" value={newStaff.password} onChange={(e) => setNewStaff({ ...newStaff, password: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                      <select value={newStaff.role} onChange={(e) => setNewStaff({ ...newStaff, role: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs">
                        <option value="faculty">Faculty</option>
                        <option value="exam_controller">Examination Controller</option>
                        <option value="college_admin">College Admin</option>
                        {isSuperAdmin && <option value="super_admin">Super Admin</option>}
                      </select>
                    </div>
                    <button type="submit" className="px-4 py-2 bg-brandPurple text-white rounded-xl text-xs font-bold">Provision Staff User</button>
                  </form>
                )}

                <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 overflow-x-auto">
                  <h4 className="font-bold text-base mb-4">Registered Students ({students.length})</h4>
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-darkBorder/40 text-slate-500 uppercase">
                        <th className="pb-2">Name</th><th className="pb-2">Roll No</th><th className="pb-2">Email</th><th className="pb-2">Status</th><th className="pb-2 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-darkBorder/30">
                      {students.map((s) => (
                        <tr key={s.id}>
                          <td className="py-3 font-bold">{s.name}</td>
                          <td className="py-3">{s.roll_number || '—'}</td>
                          <td className="py-3 text-slate-400">{s.email}</td>
                          <td className="py-3 uppercase font-bold">{s.status}</td>
                          <td className="py-3 text-right">
                            <button onClick={() => handleUpdateStudentStatus(s.id, s.status)} className="px-3 py-1 rounded bg-slate-800 text-xs font-bold">
                              {s.status === 'active' ? 'Suspend' : 'Activate'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {activeView === 'erp' && (
              <div className="space-y-8">
                {isSuperAdmin && (
                  <form onSubmit={handleCreateCollege} className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-4">
                    <h4 className="font-bold text-sm">Register New College / Institution ({colleges.length} total)</h4>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <input type="text" required placeholder="College Name" value={newCollege.name} onChange={(e) => setNewCollege({ ...newCollege, name: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                      <input type="text" required placeholder="Code (e.g. MIT01)" value={newCollege.code} onChange={(e) => setNewCollege({ ...newCollege, code: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                      <input type="text" placeholder="Domain (e.g. mit.edu)" value={newCollege.domain} onChange={(e) => setNewCollege({ ...newCollege, domain: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    </div>
                    <button type="submit" className="px-4 py-2 bg-brandBlue text-white rounded-xl text-xs font-bold">Create College</button>
                  </form>
                )}

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                  <form onSubmit={handleSaveIntegration} className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-3">
                    <h4 className="font-bold text-sm">Vendor-Independent ERP & OIDC SSO Configuration</h4>
                    <div className="grid grid-cols-2 gap-3">
                      <select value={erpForm.integration_mode} onChange={(e) => setErpForm({ ...erpForm, integration_mode: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs">
                        <option value="rest_api">REST API Sync</option>
                        <option value="oidc_sso">OIDC SSO</option>
                        <option value="csv_import">CSV / Excel Fallback</option>
                        <option value="hybrid">Hybrid (REST + OIDC)</option>
                      </select>
                      <select value={erpForm.auth_type} onChange={(e) => setErpForm({ ...erpForm, auth_type: e.target.value })} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs">
                        <option value="bearer">Bearer Token</option>
                        <option value="api_key">API Key Header</option>
                        <option value="basic">Basic Auth</option>
                        <option value="oauth2_client_credentials">OAuth2 Client Credentials</option>
                      </select>
                    </div>
                    <input type="text" placeholder="ERP REST Base URL (e.g. https://erp.college.edu/api)" value={erpForm.base_url} onChange={(e) => setErpForm({ ...erpForm, base_url: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <input type="password" placeholder="Encrypted API Bearer Token / Secret" value={erpForm.token} onChange={(e) => setErpForm({ ...erpForm, token: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <input type="text" placeholder="OIDC Issuer URL (e.g. https://sso.college.edu)" value={erpForm.oidc_issuer} onChange={(e) => setErpForm({ ...erpForm, oidc_issuer: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <input type="text" placeholder="OIDC Client ID" value={erpForm.oidc_client_id} onChange={(e) => setErpForm({ ...erpForm, oidc_client_id: e.target.value })} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                    <button type="submit" className="px-4 py-2.5 bg-brandBlue text-white rounded-xl text-xs font-bold">Save Encrypted Integration</button>

                    {integrations.length > 0 && (
                      <div className="pt-3 border-t border-darkBorder/40 space-y-2">
                        {integrations.map((intg) => (
                          <div key={intg.id} className="flex items-center justify-between text-xs p-2.5 bg-slate-900 rounded-xl">
                            <span>{intg.erp_vendor} ({intg.integration_mode})</span>
                            <div className="flex gap-2">
                              <button type="button" onClick={async () => { const r = await apiV2.post(`/integrations/${intg.id}/test`); showToast(r.data.message, r.data.ok ? 'success' : 'error'); }} className="px-2.5 py-1 bg-slate-800 rounded">Test</button>
                              <button type="button" onClick={async () => { await apiV2.post(`/integrations/${intg.id}/sync`); showToast('Sync executed', 'success'); fetchAllData(); }} className="px-2.5 py-1 bg-brandPurple text-white rounded">Sync Now</button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </form>

                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-4">
                    <h4 className="font-bold text-sm flex items-center gap-2"><Upload className="w-4 h-4 text-brandBlue" /><span>CSV / Excel (.xlsx) Bulk Import</span></h4>
                    <select value={csvEntity} onChange={(e) => setCsvEntity(e.target.value)} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs">
                      <option value="students">Students Roster</option>
                      <option value="departments">Departments</option>
                      <option value="courses">Courses</option>
                    </select>
                    <input type="file" accept=".csv,.xlsx" onChange={(e) => setCsvFile(e.target.files?.[0] || null)} className="w-full text-xs text-slate-300" />
                    <div className="flex gap-2">
                      <button type="button" onClick={() => handleCsvUpload(true)} className="px-3 py-2 bg-slate-800 rounded-xl text-xs font-bold">Dry-Run Validate</button>
                      <button type="button" onClick={() => handleCsvUpload(false)} className="px-3 py-2 bg-brandBlue text-white rounded-xl text-xs font-bold">Commit Import</button>
                    </div>
                    {csvPreview && (
                      <div className="p-3 bg-slate-900 rounded-xl text-xs space-y-1">
                        <p>Valid rows: <strong className="text-emerald-400">{csvPreview.valid_rows}</strong> | Invalid rows: <strong className="text-rose-400">{csvPreview.invalid_rows}</strong></p>
                        {csvPreview.errors?.slice(0, 5).map((err, i) => <p key={i} className="text-rose-400">{err}</p>)}
                      </div>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-3">
                    <h4 className="font-bold text-sm">Synchronization Logs ({syncLogs.length})</h4>
                    <div className="space-y-2 max-h-60 overflow-y-auto text-xs">
                      {syncLogs.map((l) => (
                        <div key={l.id} className="p-3 bg-slate-900 rounded-xl flex justify-between">
                          <span>{l.sync_type} ({l.triggered_by}) — {l.records_created} created, {l.records_updated} updated</span>
                          <span className="uppercase font-bold text-emerald-400">{l.status}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-3">
                    <h4 className="font-bold text-sm">Audit Logs ({auditLogs.length})</h4>
                    <div className="space-y-2 max-h-60 overflow-y-auto text-xs">
                      {auditLogs.map((al) => (
                        <div key={al.id} className="p-3 bg-slate-900 rounded-xl">
                          <p className="font-bold">{al.action}</p>
                          <p className="text-[10px] text-slate-400">{al.actor_role} • {new Date(al.created_at).toLocaleString()}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </main>

      {/* Attempt Evidence & Faculty Review Modal */}
      {selectedAttemptId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <div className="w-full max-w-4xl bg-darkCard border border-darkBorder rounded-3xl max-h-[90vh] flex flex-col overflow-hidden">
            <div className="p-6 border-b border-darkBorder flex items-center justify-between">
              <div>
                <h4 className="text-lg font-bold">Evidence Review & Grading</h4>
                <p className="text-xs text-slate-400">Attempt #{selectedAttemptId}</p>
              </div>
              <button onClick={() => setSelectedAttemptId(null)} className="p-1 text-slate-400 hover:text-white"><X className="w-5 h-5" /></button>
            </div>

            <div className="flex-1 overflow-y-auto p-6 space-y-6">
              {!attemptDetail ? (
                <div className="py-12 flex justify-center"><div className="w-6 h-6 border-2 border-brandBlue border-t-transparent rounded-full animate-spin" /></div>
              ) : (
                <>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 p-4 bg-slate-900 rounded-xl text-xs">
                    <div><p className="text-slate-500">Student</p><p className="font-bold">{attemptDetail.student?.name}</p></div>
                    <div><p className="text-slate-500">Score</p><p className="font-bold">{attemptDetail.attempt?.final_score}</p></div>
                    <div><p className="text-slate-500">Suspicion</p><p className="font-bold text-amber-400">{attemptDetail.attempt?.suspicious_score}%</p></div>
                    <div><p className="text-slate-500">Status</p><p className="font-bold uppercase">{attemptDetail.attempt?.integrity_status}</p></div>
                  </div>

                  <div className="space-y-3">
                    <h5 className="font-bold text-sm">Violation Events & Evidence ({attemptDetail.violations?.length || 0})</h5>
                    {attemptDetail.violations?.map((v) => (
                      <div key={v.id} className="p-4 border border-darkBorder rounded-2xl bg-slate-900/40 flex flex-col sm:flex-row justify-between gap-4">
                        <div className="space-y-1">
                          <p className="font-bold text-xs uppercase">{v.violation_type.replaceAll('_', ' ')} ({v.severity})</p>
                          <p className="text-[11px] text-slate-400">Source: {v.source} • Review: <strong className="uppercase">{v.review_status}</strong></p>
                          <div className="flex gap-2 pt-2">
                            <button onClick={() => handleReviewViolation(v.id, 'confirmed_violation')} className="px-2.5 py-1 bg-rose-500/15 text-rose-300 rounded text-[10px] font-bold flex items-center gap-1">
                              <CheckCircle2 className="w-3 h-3" /><span>Confirm</span>
                            </button>
                            <button onClick={() => handleReviewViolation(v.id, 'false_positive')} className="px-2.5 py-1 bg-emerald-500/15 text-emerald-300 rounded text-[10px] font-bold flex items-center gap-1">
                              <XCircle className="w-3 h-3" /><span>Dismiss False Positive</span>
                            </button>
                          </div>
                        </div>
                        {v.evidences?.[0]?.signed_url ? (
                          <img src={`${originBase}${v.evidences[0].signed_url}`} alt="Violation evidence" className="w-36 h-24 object-cover rounded-lg border border-darkBorder" />
                        ) : (
                          <div className="w-36 h-24 bg-slate-950 rounded-lg border border-darkBorder flex items-center justify-center text-[10px] text-slate-500">No Snapshot</div>
                        )}
                      </div>
                    ))}
                  </div>

                  <div className="space-y-3">
                    <h5 className="font-bold text-sm">Candidate Answers & Subjective/Coding Marks</h5>
                    {attemptDetail.questions_and_answers?.map((qa) => (
                      <div key={qa.question.id} className="p-4 border border-darkBorder rounded-xl bg-slate-900/30 space-y-2 text-xs">
                        <p className="font-bold">{qa.question.question_text} ({qa.question.points} pts)</p>
                        <p className="text-slate-300 font-mono whitespace-pre-wrap">{qa.answer?.answer_text || 'No answer submitted'}</p>
                        <div className="flex items-center gap-2">
                          <span className="text-slate-400">Awarded Marks:</span>
                          <input
                            type="number"
                            step="0.5"
                            value={gradingMarks[qa.question.id] ?? 0}
                            onChange={(e) => setGradingMarks({ ...gradingMarks, [qa.question.id]: Number(e.target.value) })}
                            className="w-24 px-2 py-1 bg-slate-950 border border-darkBorder rounded text-white"
                          />
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="space-y-3 border-t border-darkBorder pt-4">
                    <textarea rows={2} value={reviewNotes} onChange={(e) => setReviewNotes(e.target.value)} placeholder="Faculty review notes..." className="w-full p-3 bg-slate-900 border border-darkBorder rounded-xl text-xs text-white" />
                    <div className="flex flex-wrap gap-3">
                      <button onClick={() => handleFinalizeAttemptReview('cleared')} className="px-4 py-2 bg-emerald-600 text-white rounded-xl text-xs font-bold">Save Marks & Clear Attempt</button>
                      <button onClick={() => handleFinalizeAttemptReview('disqualified')} className="px-4 py-2 bg-rose-600 text-white rounded-xl text-xs font-bold">Disqualify Attempt</button>
                      <button onClick={() => handleDownloadPdf(selectedAttemptId)} className="px-4 py-2 bg-brandBlue text-white rounded-xl text-xs font-bold">Download Official PDF</button>
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Live Warning Modal */}
      <AnimatePresence>
        {warnTarget && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
            <motion.div initial={{ scale: 0.9, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.9, opacity: 0 }} className="w-full max-w-sm bg-darkCard border border-darkBorder rounded-3xl p-6 text-white space-y-4">
              <div className="flex items-center space-x-2 text-brandBlue"><MessageSquare className="w-5 h-5" /><h4 className="text-lg font-bold">Send Live Warning</h4></div>
              <p className="text-xs text-slate-400">Delivered to {warnTarget.student_name} on next heartbeat.</p>
              <textarea rows={3} value={warnMessage} onChange={(e) => setWarnMessage(e.target.value)} placeholder="Please keep your face centered in the camera." className="w-full p-3 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
              <div className="flex space-x-3">
                <button onClick={() => setWarnTarget(null)} className="flex-1 py-2 border border-darkBorder rounded-lg text-xs font-bold">Cancel</button>
                <button onClick={handleSendWarning} className="flex-1 py-2 bg-brandBlue rounded-lg text-xs font-bold">Send Warning</button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Create Exam Modal */}
      {showCreateExam && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="w-full max-w-3xl bg-darkCard border border-darkBorder rounded-3xl max-h-[90vh] flex flex-col overflow-hidden">
            <div className="p-6 border-b border-darkBorder flex items-center justify-between">
              <h4 className="text-lg font-bold">Configure Examination & Proctoring Policy</h4>
              <button onClick={() => setShowCreateExam(false)} className="p-1 text-slate-400"><X className="w-5 h-5" /></button>
            </div>
            <form onSubmit={handleCreateExamSubmit} className="flex-1 overflow-y-auto p-6 space-y-5">
              <input type="text" required placeholder="Exam Title" value={examTitle} onChange={(e) => setExamTitle(e.target.value)} className="w-full px-4 py-2.5 bg-slate-900 border border-darkBorder rounded-xl text-xs text-white" />
              <textarea rows={2} placeholder="Description / Syllabus" value={examDesc} onChange={(e) => setExamDesc(e.target.value)} className="w-full px-4 py-2.5 bg-slate-900 border border-darkBorder rounded-xl text-xs text-white" />
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <input type="number" required value={examDuration} onChange={(e) => setExamDuration(e.target.value)} placeholder="Duration (mins)" className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                <input type="datetime-local" required value={examStart} onChange={(e) => setExamStart(e.target.value)} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
                <input type="datetime-local" required value={examEnd} onChange={(e) => setExamEnd(e.target.value)} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs" />
              </div>

              <div className="p-4 bg-slate-900/50 border border-darkBorder rounded-2xl space-y-3 text-xs">
                <p className="font-bold uppercase text-slate-400">Security Policy</p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <select value={proctoringMode} onChange={(e) => setProctoringMode(e.target.value)} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl">
                    <option value="standard_browser">Standard Browser Security</option>
                    <option value="seb_strict">Safe Exam Browser (SEB) Strict</option>
                  </select>
                  <input type="number" value={maxTabSwitches} onChange={(e) => setMaxTabSwitches(e.target.value)} placeholder="Max Tab Switches" className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl" />
                  <input type="number" value={maxWarnings} onChange={(e) => setMaxWarnings(e.target.value)} placeholder="Auto-Submit Warnings" className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl" />
                </div>
                <div className="flex flex-wrap gap-6 pt-1">
                  <label className="flex items-center gap-2"><input type="checkbox" checked={assignAllCollege} onChange={(e) => setAssignAllCollege(e.target.checked)} /><span>Assign all active college students</span></label>
                  {proctoringMode === 'seb_strict' && (
                    <label className="flex items-center gap-2"><input type="checkbox" checked={sebFallback} onChange={(e) => setSebFallback(e.target.checked)} /><span>Allow Standard Browser fallback on Linux/ChromeOS</span></label>
                  )}
                </div>
              </div>

              <div className="space-y-4">
                <div className="flex justify-between items-center">
                  <span className="text-xs font-bold uppercase text-slate-400">Questions</span>
                  <button type="button" onClick={() => setNewQuestions([...newQuestions, { question_text: '', question_type: 'mcq', options: { A: '', B: '', C: '', D: '' }, correct_answer: '', points: 2 }])} className="px-3 py-1 bg-slate-800 rounded text-xs font-bold">+ Add Question</button>
                </div>
                {newQuestions.map((q, idx) => (
                  <div key={idx} className="p-4 border border-darkBorder rounded-xl space-y-3 text-xs">
                    <div className="flex justify-between">
                      <span className="font-bold text-brandBlue">Question #{idx + 1}</span>
                      <button type="button" onClick={() => setNewQuestions(newQuestions.filter((_, i) => i !== idx))} className="text-rose-400 flex items-center gap-1"><Trash2 className="w-3.5 h-3.5" />Remove</button>
                    </div>
                    <textarea required placeholder="Question prompt" value={q.question_text} onChange={(e) => { const u = [...newQuestions]; u[idx].question_text = e.target.value; setNewQuestions(u); }} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-lg" />
                    <div className="grid grid-cols-2 gap-3">
                      <select value={q.question_type} onChange={(e) => { const u = [...newQuestions]; u[idx].question_type = e.target.value; setNewQuestions(u); }} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-lg">
                        <option value="mcq">MCQ</option><option value="subjective">Subjective</option><option value="coding">Coding</option>
                      </select>
                      <input type="number" value={q.points} onChange={(e) => { const u = [...newQuestions]; u[idx].points = e.target.value; setNewQuestions(u); }} className="px-3 py-2 bg-slate-900 border border-darkBorder rounded-lg" />
                    </div>
                    {q.question_type === 'mcq' && (
                      <div className="grid grid-cols-2 gap-2">
                        {['A', 'B', 'C', 'D'].map((opt) => (
                          <input key={opt} required placeholder={`Option ${opt}`} value={q.options[opt]} onChange={(e) => { const u = [...newQuestions]; u[idx].options[opt] = e.target.value; setNewQuestions(u); }} className="px-3 py-1.5 bg-slate-900 border border-darkBorder rounded-lg" />
                        ))}
                      </div>
                    )}
                    <input type="text" required placeholder="Expected Answer Key" value={q.correct_answer} onChange={(e) => { const u = [...newQuestions]; u[idx].correct_answer = e.target.value; setNewQuestions(u); }} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-lg" />
                  </div>
                ))}
              </div>

              <div className="flex gap-3 pt-2">
                <button type="button" onClick={() => setShowCreateExam(false)} className="flex-1 py-3 border border-darkBorder rounded-xl text-xs font-bold">Cancel</button>
                <button type="submit" className="flex-1 py-3 bg-brandBlue text-white rounded-xl text-xs font-bold">Save Examination</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
