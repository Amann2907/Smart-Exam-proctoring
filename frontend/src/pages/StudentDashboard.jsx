import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import {
  LogOut, Calendar, Clock, Video, ShieldCheck, Play, Award, Settings,
  Activity, ChevronRight, ShieldAlert, Volume2, FileText, Check, Lock,
  Loader, ArrowLeft, ExternalLink, Download, AlertTriangle
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export default function StudentDashboard() {
  const { user, apiV2, apiOffline, API_V2_URL, verifyFace, showToast, changePassword, logout } = useApp();
  const navigate = useNavigate();

  const [activeView, setActiveView] = useState('dashboard');
  const [selectedExam, setSelectedExam] = useState(null);
  const [exams, setExams] = useState([]);
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(true);

  // System Checks & SEB launch state
  const [cameraStream, setCameraStream] = useState(null);
  const [cameraReady, setCameraReady] = useState(false);
  const [micReady, setMicReady] = useState(false);
  const [latencyLabel, setLatencyLabel] = useState('Testing...');
  const [faceVerified, setFaceVerified] = useState(false);
  const [verificationPhoto, setVerificationPhoto] = useState(null);
  const [verifying, setVerifying] = useState(false);
  const [agreementChecked, setAgreementChecked] = useState(false);
  const [sebTicketInfo, setSebTicketInfo] = useState(null);

  // Password Change
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [profileLoading, setProfileLoading] = useState(false);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);

  useEffect(() => {
    fetchExamsAndResults();
    measureApiLatency();
    return () => stopCamera();
  }, []);

  const measureApiLatency = async () => {
    if (apiOffline) {
      setLatencyLabel('Demo Mode');
      return;
    }
    const t0 = performance.now();
    try {
      await apiV2.get('/health');
      const rtt = Math.round(performance.now() - t0);
      setLatencyLabel(`${rtt} ms RTT (Ready)`);
    } catch {
      setLatencyLabel('Unstable');
    }
  };

  const fetchExamsAndResults = async () => {
    setLoading(true);
    if (apiOffline) {
      setExams([
        {
          id: 1,
          title: 'Computer Science 101 - Final Examination',
          course_code: 'CS101',
          description: 'Data structures, networking basics, and algorithms.',
          duration_minutes: 60,
          start_time: new Date(Date.now() - 600000).toISOString(),
          end_time: new Date(Date.now() + 86400000 * 7).toISOString(),
          attempt_status: 'not_started',
          policy: { proctoring_mode: 'standard_browser', require_seb: false, require_webcam: true, require_mic: true, require_face_verification: true },
          client_os: { os: 'macOS', seb_supported: true },
        },
      ]);
      setResults([]);
      setLoading(false);
      return;
    }
    try {
      const [exRes, resRes] = await Promise.all([
        apiV2.get('/student/exams'),
        apiV2.get('/student/results'),
      ]);
      setExams(exRes.data || []);
      setResults(resRes.data || []);
    } catch (err) {
      showToast(err.response?.data?.msg || 'Failed to load assigned exams', 'error');
    }
    setLoading(false);
  };

  const startCamera = async () => {
    stopCamera();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240 } });
      setCameraStream(stream);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      setCameraReady(true);
    } catch {
      setCameraReady(false);
      showToast('Camera access denied. Enable webcam permissions.', 'error');
    }
  };

  const stopCamera = () => {
    if (cameraStream) {
      cameraStream.getTracks().forEach((track) => track.stop());
      setCameraStream(null);
    }
    setCameraReady(false);
  };

  const testMicrophone = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
      setMicReady(true);
      showToast('Microphone channel ready', 'success');
    } catch {
      setMicReady(false);
      showToast('Microphone permission denied', 'error');
    }
  };

  const captureFacePhoto = async () => {
    if (!videoRef.current || !canvasRef.current) return;
    setVerifying(true);
    const canvas = canvasRef.current;
    canvas.width = 320;
    canvas.height = 240;
    canvas.getContext('2d').drawImage(videoRef.current, 0, 0, 320, 240);
    const photoBase64 = canvas.toDataURL('image/jpeg', 0.8);
    setVerificationPhoto(photoBase64);
    const response = await verifyFace(photoBase64);
    setFaceVerified(Boolean(response.success));
    setVerifying(false);
  };

  const handleStartExam = async (exam) => {
    setSelectedExam(exam);
    setFaceVerified(!exam.policy?.require_face_verification);
    setVerificationPhoto(null);
    setAgreementChecked(false);
    setSebTicketInfo(null);
    setActiveView('join');

    if (exam.policy?.require_seb && !apiOffline) {
      try {
        const res = await apiV2.post(`/exams/${exam.id}/seb-ticket`);
        setSebTicketInfo(res.data);
      } catch (err) {
        showToast(err.response?.data?.msg || 'Failed to generate SEB launch configuration', 'error');
      }
    }

    if (exam.policy?.require_webcam !== false) {
      setTimeout(() => startCamera(), 200);
    }
  };

  const launchStandardExamSession = () => {
    const reqCam = selectedExam?.policy?.require_webcam !== false;
    const reqMic = selectedExam?.policy?.require_mic !== false;
    const reqFace = selectedExam?.policy?.require_face_verification !== false;
    if ((reqCam && !cameraReady) || (reqMic && !micReady) || (reqFace && !faceVerified) || !agreementChecked) {
      showToast('Complete all verification steps and consent first.', 'warning');
      return;
    }
    stopCamera();
    localStorage.setItem('active_exam', JSON.stringify(selectedExam));
    navigate(`/student/exam/${selectedExam.id}`);
  };

  const handleDownloadPdf = async (attemptId) => {
    if (apiOffline) {
      showToast('Demo mode: PDF generation unavailable offline', 'info');
      return;
    }
    try {
      const res = await apiV2.post(`/reports/attempts/${attemptId}/download-token`);
      const originBase = API_V2_URL.replace(/\/api\/v2$/, '');
      window.open(`${originBase}${res.data.download_url}`, '_blank');
    } catch {
      showToast('Failed to generate signed PDF link', 'error');
    }
  };

  const handleProfileSubmit = async (e) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      showToast('New passwords do not match', 'error');
      return;
    }
    setProfileLoading(true);
    const res = await changePassword(oldPassword, newPassword);
    if (res.success) {
      setOldPassword('');
      setNewPassword('');
      setConfirmPassword('');
    }
    setProfileLoading(false);
  };

  const activeReady =
    (!selectedExam?.policy?.require_webcam || cameraReady) &&
    (!selectedExam?.policy?.require_mic || micReady) &&
    (!selectedExam?.policy?.require_face_verification || faceVerified) &&
    agreementChecked;

  return (
    <div className="min-h-screen bg-darkBg text-white font-sans flex overflow-hidden">
      <canvas ref={canvasRef} className="hidden" />

      <aside className="w-64 border-r border-darkBorder bg-darkCard/80 backdrop-blur-md shrink-0 flex-col justify-between hidden md:flex">
        <div className="p-6 space-y-8">
          <div className="flex items-center space-x-2.5">
            <ShieldCheck className="w-7 h-7 text-brandBlue" />
            <span className="font-extrabold text-xl bg-gradient-to-r from-brandBlue to-brandPurple bg-clip-text text-transparent">
              AegisProctor
            </span>
          </div>

          <nav className="space-y-2">
            {[
              { id: 'dashboard', label: 'Portal Dashboard', icon: Activity },
              { id: 'upcoming', label: 'Assigned Exams', icon: Calendar },
              { id: 'results', label: 'Exam Results', icon: Award },
              { id: 'profile', label: 'Profile & Security', icon: Settings },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  onClick={() => { setActiveView(item.id); stopCamera(); }}
                  className={`w-full flex items-center space-x-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                    activeView === item.id ? 'bg-brandBlue text-white shadow-lg' : 'text-slate-400 hover:text-white hover:bg-slate-900/40'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="p-6 border-t border-darkBorder/40">
          <div className="flex items-center space-x-3 mb-4">
            <div className="w-8 h-8 rounded-full bg-brandBlue flex items-center justify-center font-bold text-xs uppercase">
              {user?.name?.charAt(0) || 'S'}
            </div>
            <div className="min-w-0">
              <p className="text-xs font-bold truncate">{user?.name || 'Student'}</p>
              <p className="text-[10px] text-slate-500 truncate">{user?.roll_number || user?.email}</p>
            </div>
          </div>
          <button
            onClick={() => { logout(); navigate('/'); }}
            className="w-full flex items-center justify-center space-x-1 px-4 py-2 border border-darkBorder hover:border-red-500 hover:text-red-400 rounded-lg text-[10px] font-bold text-slate-400 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto min-h-screen relative p-6 sm:p-10">
        <header className="flex md:hidden justify-between items-center pb-6 mb-6 border-b border-darkBorder">
          <div className="flex items-center space-x-2">
            <ShieldCheck className="w-6 h-6 text-brandBlue" />
            <span className="font-extrabold text-lg">AegisProctor</span>
          </div>
          <button onClick={() => { logout(); navigate('/'); }} className="p-1 hover:text-red-400">
            <LogOut className="w-5 h-5" />
          </button>
        </header>

        {loading ? (
          <div className="absolute inset-0 bg-darkBg flex items-center justify-center">
            <div className="w-8 h-8 border-4 border-t-brandBlue border-brandBlue/20 rounded-full animate-spin" />
          </div>
        ) : (
          <AnimatePresence mode="wait">
            {activeView === 'dashboard' && (
              <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-8">
                <div className="p-8 rounded-3xl bg-gradient-to-r from-brandBlue/25 via-brandPurple/15 to-transparent border border-brandBlue/10">
                  <p className="text-[10px] uppercase tracking-widest text-brandBlue font-bold">
                    {user?.college_name || 'Institutional Examination Portal'}
                  </p>
                  <h2 className="text-2xl sm:text-4xl font-extrabold tracking-tight mt-1">Welcome, {user?.name || 'Candidate'}</h2>
                  <p className="text-xs sm:text-sm text-slate-400 mt-2 font-light">
                    Roll No: {user?.roll_number || 'Unassigned'} • Complete hardware & biometric checks before launching exams.
                  </p>
                </div>

                <div className="grid grid-cols-2 lg:grid-cols-4 gap-6">
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-5 space-y-2">
                    <p className="text-[10px] text-slate-500 uppercase font-bold">Assigned Exams</p>
                    <p className="text-3xl font-extrabold">{exams.length}</p>
                  </div>
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-5 space-y-2">
                    <p className="text-[10px] text-slate-500 uppercase font-bold">Completed</p>
                    <p className="text-3xl font-extrabold">{results.length}</p>
                  </div>
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-5 space-y-2">
                    <p className="text-[10px] text-slate-500 uppercase font-bold">Server Latency</p>
                    <p className="text-sm font-extrabold text-emerald-400">{latencyLabel}</p>
                  </div>
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-5 space-y-2">
                    <p className="text-[10px] text-slate-500 uppercase font-bold">Face Profile</p>
                    <p className="text-xs font-extrabold text-brandBlue">
                      {user?.has_face_profile ? 'ENROLLED' : 'CAPTURE AT EXAM'}
                    </p>
                  </div>
                </div>

                <div className="bg-darkCard border border-darkBorder rounded-2xl p-6">
                  <h3 className="text-lg font-bold">Assigned Examinations</h3>
                  <div className="mt-6 space-y-4">
                    {exams.length === 0 ? (
                      <p className="text-xs text-slate-400">No examinations currently assigned to your institutional account.</p>
                    ) : exams.map((exam) => (
                      <div key={exam.id} className="p-5 border border-darkBorder/60 rounded-xl bg-slate-900/20 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                        <div className="space-y-1.5 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h4 className="font-bold text-sm sm:text-base">{exam.title}</h4>
                            <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                              exam.policy?.require_seb ? 'bg-purple-500/15 text-purple-300 border border-purple-500/30' : 'bg-blue-500/15 text-blue-300'
                            }`}>
                              {exam.policy?.require_seb ? 'Safe Exam Browser Required' : 'Standard Browser Security'}
                            </span>
                          </div>
                          <p className="text-xs text-slate-400 line-clamp-1">{exam.description}</p>
                          <div className="flex flex-wrap items-center gap-4 text-xs text-slate-500 pt-1">
                            <span className="flex items-center space-x-1"><Clock className="w-3.5 h-3.5" /> <span>{exam.duration_minutes} Mins</span></span>
                            <span className="flex items-center space-x-1"><Calendar className="w-3.5 h-3.5" /> <span>Window: {new Date(exam.start_time).toLocaleString()}</span></span>
                            <span className="uppercase font-bold text-slate-300">Status: {exam.attempt_status.replace('_', ' ')}</span>
                          </div>
                        </div>

                        <button
                          disabled={['submitted', 'auto_submitted', 'terminated', 'finalized'].includes(exam.attempt_status)}
                          onClick={() => handleStartExam(exam)}
                          className="px-5 py-2.5 bg-brandBlue text-white text-xs font-bold rounded-lg hover:bg-brandBlue/90 disabled:opacity-40 flex items-center space-x-1"
                        >
                          <Play className="w-3 h-3 fill-current" />
                          <span>{exam.attempt_status === 'in_progress' ? 'Resume Exam' : 'Enter Exam'}</span>
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              </motion.div>
            )}

            {activeView === 'upcoming' && (
              <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-6">
                <h3 className="text-xl font-bold">All Assigned Examinations</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  {exams.map((exam) => (
                    <div key={exam.id} className="p-6 border border-darkBorder rounded-2xl bg-darkCard/50 flex flex-col justify-between space-y-4">
                      <div className="space-y-2">
                        <span className="text-[10px] font-bold uppercase text-brandBlue">{exam.course_code || 'COURSE EXAM'}</span>
                        <h4 className="font-bold text-lg">{exam.title}</h4>
                        <p className="text-xs text-slate-400">{exam.description}</p>
                      </div>
                      <div className="pt-4 border-t border-darkBorder/40 flex items-center justify-between">
                        <span className="text-xs text-slate-400">{exam.duration_minutes} Mins • {exam.policy?.require_seb ? 'SEB Strict' : 'Browser Mode'}</span>
                        <button
                          onClick={() => handleStartExam(exam)}
                          className="px-4 py-2 bg-brandBlue text-white text-xs font-bold rounded-xl flex items-center space-x-1"
                        >
                          <span>Verify & Join</span>
                          <ChevronRight className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </motion.div>
            )}

            {activeView === 'join' && selectedExam && (
              <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-8 max-w-5xl mx-auto">
                <div className="flex items-center space-x-3">
                  <button
                    onClick={() => { setActiveView('dashboard'); stopCamera(); }}
                    className="p-2 border border-darkBorder hover:bg-slate-900/60 rounded-xl"
                  >
                    <ArrowLeft className="w-4 h-4" />
                  </button>
                  <div>
                    <h3 className="text-xl font-extrabold">Examination Pre-Check & Launch Gateway</h3>
                    <p className="text-xs text-slate-400 mt-0.5">{selectedExam.title}</p>
                  </div>
                </div>

                {selectedExam.policy?.require_seb && (
                  <div className="p-6 rounded-2xl bg-purple-950/30 border border-purple-500/40 space-y-4">
                    <div className="flex items-start justify-between gap-4">
                      <div className="space-y-1">
                        <h4 className="font-bold text-sm text-purple-200 flex items-center gap-2">
                          <Lock className="w-4 h-4 text-purple-400" />
                          <span>Safe Exam Browser (SEB) Strict Lockdown Enabled</span>
                        </h4>
                        <p className="text-xs text-slate-300 leading-relaxed">
                          This assessment validates cryptographic SEB Config Key headers (`X-SafeExamBrowser-ConfigKeyHash`). Launch directly into SEB using your institutional ticket below.
                        </p>
                      </div>
                      <span className={`px-2.5 py-1 rounded text-[10px] font-bold ${
                        selectedExam.client_os?.seb_supported ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'
                      }`}>
                        OS: {selectedExam.client_os?.os || 'Unknown'}
                      </span>
                    </div>

                    {!selectedExam.client_os?.seb_supported && (
                      <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-200 text-xs flex items-center gap-2">
                        <AlertTriangle className="w-4 h-4 shrink-0" />
                        <span>
                          Safe Exam Browser officially supports Windows, macOS, and iOS/iPadOS.
                          {selectedExam.policy?.seb_allow_fallback_standard_browser
                            ? ' Policy permits Standard Browser fallback on this OS below.'
                            : ' Please switch to a supported Windows or macOS workstation to take this exam.'}
                        </span>
                      </div>
                    )}

                    {sebTicketInfo && (
                      <div className="flex flex-wrap gap-3 pt-1">
                        <a
                          href={sebTicketInfo.sebs_url}
                          className="px-5 py-2.5 bg-gradient-to-r from-brandBlue to-brandPurple text-white text-xs font-bold rounded-xl flex items-center gap-2 shadow-lg"
                        >
                          <ExternalLink className="w-4 h-4" />
                          <span>Launch in Safe Exam Browser</span>
                        </a>
                        <a
                          href={sebTicketInfo.download_url}
                          className="px-4 py-2.5 border border-purple-400/40 hover:bg-purple-900/30 text-purple-200 text-xs font-bold rounded-xl flex items-center gap-2"
                        >
                          <Download className="w-4 h-4" />
                          <span>Download .seb Config</span>
                        </a>
                      </div>
                    )}
                  </div>
                )}

                {(!selectedExam.policy?.require_seb || selectedExam.policy?.seb_allow_fallback_standard_browser) && (
                  <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
                    <div className="lg:col-span-2 space-y-6">
                      <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-4">
                        <h4 className="font-bold text-sm flex items-center space-x-2">
                          <Video className="w-4 h-4 text-brandBlue" />
                          <span>Biometric Face Verification</span>
                        </h4>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                          <div className="aspect-video rounded-xl bg-slate-900 border border-darkBorder overflow-hidden flex items-center justify-center">
                            <video ref={videoRef} autoPlay playsInline muted className={`w-full h-full object-cover ${cameraReady ? 'block' : 'hidden'}`} />
                            {!cameraReady && (
                              <button onClick={startCamera} className="px-4 py-2 border border-darkBorder rounded-lg text-xs font-bold text-slate-400">
                                Connect Webcam
                              </button>
                            )}
                          </div>
                          <div className="aspect-video rounded-xl bg-slate-900 border border-darkBorder overflow-hidden flex items-center justify-center">
                            {verificationPhoto ? (
                              <img src={verificationPhoto} className="w-full h-full object-cover" alt="Captured verification" />
                            ) : (
                              <p className="text-xs text-slate-500">Snapshot Preview</p>
                            )}
                          </div>
                        </div>
                        <div className="flex space-x-3">
                          <button
                            disabled={!cameraReady || verifying}
                            onClick={captureFacePhoto}
                            className="flex-1 py-2.5 bg-brandPurple text-white text-xs font-bold rounded-lg disabled:opacity-30 flex items-center justify-center space-x-2"
                          >
                            {verifying && <Loader className="w-4 h-4 animate-spin" />}
                            <span>Capture & Verify Biometrics</span>
                          </button>
                          <button onClick={startCamera} className="px-4 py-2.5 border border-darkBorder rounded-lg text-xs font-bold text-slate-400">
                            Reset Camera
                          </button>
                        </div>
                      </div>

                      <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 flex items-center justify-between gap-4">
                        <div>
                          <h4 className="font-bold text-sm flex items-center space-x-2">
                            <Volume2 className="w-4 h-4 text-brandPurple" />
                            <span>Microphone Readiness</span>
                          </h4>
                          <p className="text-xs text-slate-500">Verify audio input permission before entering locked view.</p>
                        </div>
                        <button
                          onClick={testMicrophone}
                          className={`px-4 py-2 text-xs font-bold rounded-lg border ${micReady ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30' : 'border-darkBorder bg-slate-900 text-slate-400'}`}
                        >
                          {micReady ? 'MIC APPROVED' : 'TEST MICROPHONE'}
                        </button>
                      </div>

                      <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-3">
                        <h4 className="font-bold text-sm flex items-center space-x-2">
                          <ShieldAlert className="w-4 h-4 text-amber-500" />
                          <span>Examination Integrity Consent</span>
                        </h4>
                        <label className="flex items-start space-x-3 text-xs text-slate-400 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={agreementChecked}
                            onChange={(e) => setAgreementChecked(e.target.checked)}
                            className="mt-0.5 rounded border-darkBorder text-brandBlue"
                          />
                          <span className="leading-relaxed">
                            I consent to continuous webcam AI proctoring, fullscreen enforcement, and violation evidence capture. Tab switching or leaving fullscreen is logged and reviewed by faculty.
                          </span>
                        </label>
                      </div>
                    </div>

                    <div className="space-y-6">
                      <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-3 text-xs">
                        <h4 className="font-bold text-sm mb-2">System Readiness</h4>
                        <div className="flex justify-between py-1 border-b border-darkBorder/40">
                          <span className="text-slate-500">Webcam</span>
                          <span className={cameraReady ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>{cameraReady ? 'ONLINE' : 'REQUIRED'}</span>
                        </div>
                        <div className="flex justify-between py-1 border-b border-darkBorder/40">
                          <span className="text-slate-500">Microphone</span>
                          <span className={micReady ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>{micReady ? 'ONLINE' : 'REQUIRED'}</span>
                        </div>
                        <div className="flex justify-between py-1 border-b border-darkBorder/40">
                          <span className="text-slate-500">Face Check</span>
                          <span className={faceVerified ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>{faceVerified ? 'VERIFIED' : 'REQUIRED'}</span>
                        </div>
                        <div className="flex justify-between py-1">
                          <span className="text-slate-500">Network</span>
                          <span className="text-emerald-400 font-bold">{latencyLabel}</span>
                        </div>
                      </div>

                      <button
                        disabled={!activeReady}
                        onClick={launchStandardExamSession}
                        className="w-full py-4 bg-gradient-to-r from-brandBlue to-brandPurple text-white font-extrabold text-xs uppercase rounded-2xl shadow-xl disabled:opacity-30"
                      >
                        Start Proctored Exam
                      </button>
                    </div>
                  </div>
                )}
              </motion.div>
            )}

            {activeView === 'results' && (
              <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-6">
                <h3 className="text-xl font-bold">Examination Results & Integrity Reports</h3>
                <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 overflow-x-auto">
                  {results.length === 0 ? (
                    <p className="text-xs text-slate-400">No submitted examinations yet.</p>
                  ) : (
                    <table className="w-full text-left text-sm">
                      <thead>
                        <tr className="border-b border-darkBorder/40 text-slate-500 text-xs uppercase font-extrabold">
                          <th className="pb-3">Examination</th>
                          <th className="pb-3 text-center">Score</th>
                          <th className="pb-3 text-center">Suspicion</th>
                          <th className="pb-3 text-center">Integrity</th>
                          <th className="pb-3 text-right">PDF Report</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-darkBorder/30">
                        {results.map((res) => (
                          <tr key={res.attempt_id}>
                            <td className="py-4 font-bold">{res.title}</td>
                            <td className="py-4 text-center font-bold">
                              {res.score === null ? 'Pending Release' : `${res.score} / ${res.total_points}`}
                            </td>
                            <td className="py-4 text-center">
                              <span className={`px-2 py-0.5 rounded text-xs font-bold ${res.suspicious_score >= 50 ? 'bg-red-500/10 text-red-400' : 'bg-emerald-500/10 text-emerald-400'}`}>
                                {res.suspicious_score}%
                              </span>
                            </td>
                            <td className="py-4 text-center text-xs uppercase font-bold text-slate-300">{res.integrity_status}</td>
                            <td className="py-4 text-right">
                              <button
                                onClick={() => handleDownloadPdf(res.attempt_id)}
                                className="inline-flex items-center space-x-1.5 px-3 py-1.5 bg-slate-800 text-xs font-bold rounded-lg text-slate-300 hover:text-white"
                              >
                                <FileText className="w-3.5 h-3.5" />
                                <span>Download PDF</span>
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              </motion.div>
            )}

            {activeView === 'profile' && (
              <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-8 max-w-4xl mx-auto">
                <div className="bg-darkCard border border-darkBorder rounded-2xl p-6">
                  <h3 className="text-lg font-bold">Student Institutional Profile</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 mt-6 text-sm">
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">Name</p><p className="font-semibold mt-0.5">{user?.name}</p></div>
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">Email</p><p className="font-semibold mt-0.5">{user?.email}</p></div>
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">Roll Number</p><p className="font-semibold mt-0.5">{user?.roll_number || 'N/A'}</p></div>
                    <div><p className="text-[10px] text-slate-500 uppercase font-bold">College</p><p className="font-semibold mt-0.5">{user?.college_name || 'N/A'}</p></div>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-6">
                    <h3 className="text-base font-bold flex items-center space-x-2">
                      <Lock className="w-4 h-4 text-brandBlue" />
                      <span>Change Password</span>
                    </h3>
                    <form onSubmit={handleProfileSubmit} className="space-y-4 mt-4">
                      <input type="password" required placeholder="Current Password" value={oldPassword} onChange={(e) => setOldPassword(e.target.value)} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs text-white" />
                      <input type="password" required placeholder="New Password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs text-white" />
                      <input type="password" required placeholder="Confirm New Password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} className="w-full px-3 py-2 bg-slate-900 border border-darkBorder rounded-xl text-xs text-white" />
                      <button type="submit" disabled={profileLoading} className="w-full py-3 bg-brandBlue text-white text-xs font-bold rounded-xl flex items-center justify-center space-x-2">
                        {profileLoading && <Loader className="w-3.5 h-3.5 animate-spin" />}
                        <span>Update Password</span>
                      </button>
                    </form>
                  </div>
                  <div className="bg-darkCard border border-darkBorder rounded-2xl p-6 space-y-4">
                    <h3 className="text-base font-bold flex items-center space-x-2">
                      <ShieldCheck className="w-4 h-4 text-brandPurple" />
                      <span>Identity Status</span>
                    </h3>
                    <div className="flex items-center justify-between p-3.5 bg-slate-900 border border-darkBorder rounded-xl text-xs">
                      <span>Auth Provider</span>
                      <span className="font-bold uppercase text-emerald-400">{user?.auth_provider || 'local'}</span>
                    </div>
                    <div className="flex items-center justify-between p-3.5 bg-slate-900 border border-darkBorder rounded-xl text-xs">
                      <span>Facial Biometric Template</span>
                      <Check className="w-4 h-4 text-emerald-400" />
                    </div>
                  </div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        )}
      </main>
    </div>
  );
}
