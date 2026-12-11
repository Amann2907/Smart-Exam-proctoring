import React, { useState, useEffect, useRef } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import {
  ShieldAlert, AlertOctagon, Clock, Code, Send, MonitorCheck, Download, CheckCircle2, Maximize2
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export default function ExamPage() {
  const { examId: routeExamId } = useParams();
  const { apiOffline, apiV2, API_V2_URL, showToast } = useApp();
  const navigate = useNavigate();

  const [exam, setExam] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [attempt, setAttempt] = useState(null);
  const [questions, setQuestions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [answers, setAnswers] = useState({});
  const [languages, setLanguages] = useState({});
  const [saveState, setSaveState] = useState('Saved');

  const [timeLeft, setTimeLeft] = useState(3600);
  const [suspiciousScore, setSuspiciousScore] = useState(0);
  const [integrityStatus, setIntegrityStatus] = useState('clean');
  const [warningsCount, setWarningsCount] = useState(0);
  const [warningMsg, setWarningMsg] = useState('');
  const [showWarningModal, setShowWarningModal] = useState(false);
  const [needsFullscreen, setNeedsFullscreen] = useState(false);

  const [examFinished, setExamFinished] = useState(false);
  const [finalScore, setFinalScore] = useState(0);
  const [totalPoints, setTotalPoints] = useState(0);
  const [quitUrl, setQuitUrl] = useState(null);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const proctorIntervalRef = useRef(null);
  const heartbeatIntervalRef = useRef(null);
  const lastFocusEventRef = useRef(0);
  const attemptIdRef = useRef(null);
  const examFinishedRef = useRef(false);

  useEffect(() => {
    examFinishedRef.current = examFinished;
  }, [examFinished]);

  useEffect(() => {
    const activeStr = localStorage.getItem('active_exam');
    const parsedExam = activeStr ? JSON.parse(activeStr) : null;
    const resolvedExamId = routeExamId ? Number(routeExamId) : parsedExam?.id;
    if (!resolvedExamId) {
      showToast('No active exam selected.', 'error');
      navigate('/student/dashboard');
      return;
    }

    initAttempt(resolvedExamId);
    enterFullScreen();

    navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240 } })
      .then((stream) => {
        streamRef.current = stream;
        if (videoRef.current) videoRef.current.srcObject = stream;
      })
      .catch(() => {
        showToast('Webcam unavailable — camera monitoring disabled.', 'warning');
      });

    return () => {
      if (streamRef.current) streamRef.current.getTracks().forEach((t) => t.stop());
      if (proctorIntervalRef.current) clearInterval(proctorIntervalRef.current);
      if (heartbeatIntervalRef.current) clearInterval(heartbeatIntervalRef.current);
    };
  }, [routeExamId]);

  const initAttempt = async (examId) => {
    setLoading(true);
    if (apiOffline) {
      setExam({ id: examId, title: 'Demo Exam Session', duration_minutes: 60 });
      setPolicy({ require_fullscreen: true, allow_copy_paste: false, max_warnings_auto_submit: 5, ai_frame_interval_sec: 5 });
      setAttempt({ id: 999, launch_mode: 'standard_browser', seb_verified: false });
      attemptIdRef.current = 999;
      setQuestions([
        { id: 101, question_text: 'Worst-case BST search complexity?', question_type: 'mcq', options: { A: 'O(1)', B: 'O(log n)', C: 'O(n)', D: 'O(n log n)' }, points: 2 },
      ]);
      setLoading(false);
      return;
    }

    try {
      const res = await apiV2.post(`/exams/${examId}/start`, { page_url: window.location.href });
      const data = res.data;
      setExam(data.exam);
      setPolicy(data.policy);
      setAttempt(data.attempt);
      attemptIdRef.current = data.attempt.id;
      setSuspiciousScore(data.attempt.suspicious_score || 0);
      setIntegrityStatus(data.attempt.integrity_status || 'clean');
      setWarningsCount(data.attempt.warning_count || 0);
      setQuestions(data.questions || []);
      setTimeLeft(data.remaining_seconds ?? (data.exam.duration_minutes * 60));

      const restoredAns = {};
      const restoredLangs = {};
      Object.entries(data.saved_answers || {}).forEach(([qid, obj]) => {
        restoredAns[qid] = obj.answer_text || '';
        if (obj.coding_language) restoredLangs[qid] = obj.coding_language;
      });
      setAnswers(restoredAns);
      setLanguages(restoredLangs);
    } catch (err) {
      showToast(err.response?.data?.msg || 'Unable to start exam session', 'error');
      navigate('/student/dashboard');
    }
    setLoading(false);
  };

  // Browser security listeners (debounced to prevent double-counting blur + visibilitychange)
  useEffect(() => {
    if (loading || examFinished || !policy) return;

    const triggerDebouncedFocusViolation = (vType, desc) => {
      const now = Date.now();
      if (now - lastFocusEventRef.current < 2000) return;
      lastFocusEventRef.current = now;
      triggerViolation(vType, 'high', desc);
    };

    const handleFullscreenChange = () => {
      if (policy.require_fullscreen && !document.fullscreenElement && !examFinishedRef.current) {
        setNeedsFullscreen(true);
        triggerDebouncedFocusViolation('fullscreen_exit', 'Student exited fullscreen mode');
      } else {
        setNeedsFullscreen(false);
      }
    };

    const handleVisibilityChange = () => {
      if (document.hidden && !examFinishedRef.current) {
        triggerDebouncedFocusViolation('tab_switch', 'Student switched browser tab');
      }
    };

    const handleWindowBlur = () => {
      if (!examFinishedRef.current) {
        triggerDebouncedFocusViolation('window_blur', 'Examination window lost focus');
      }
    };

    const preventClipboard = (e) => {
      if (policy.allow_copy_paste) return;
      e.preventDefault();
      triggerViolation('copy_paste_attempt', 'medium', 'Clipboard copy/paste disabled');
    };

    const preventContextMenu = (e) => {
      e.preventDefault();
    };

    const preventShortcuts = (e) => {
      const key = e.key.toLowerCase();
      if (
        e.key === 'F12' ||
        ((e.ctrlKey || e.metaKey) && e.shiftKey && ['i', 'j', 'c'].includes(key)) ||
        ((e.ctrlKey || e.metaKey) && key === 'u')
      ) {
        e.preventDefault();
        triggerViolation('devtools_shortcut_attempt', 'high', 'Prohibited developer shortcut attempted');
      }
    };

    document.addEventListener('fullscreenchange', handleFullscreenChange);
    document.addEventListener('visibilitychange', handleVisibilityChange);
    window.addEventListener('blur', handleWindowBlur);
    document.addEventListener('copy', preventClipboard);
    document.addEventListener('paste', preventClipboard);
    document.addEventListener('cut', preventClipboard);
    document.addEventListener('contextmenu', preventContextMenu);
    document.addEventListener('keydown', preventShortcuts);

    return () => {
      document.removeEventListener('fullscreenchange', handleFullscreenChange);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.removeEventListener('blur', handleWindowBlur);
      document.removeEventListener('copy', preventClipboard);
      document.removeEventListener('paste', preventClipboard);
      document.removeEventListener('cut', preventClipboard);
      document.removeEventListener('contextmenu', preventContextMenu);
      document.removeEventListener('keydown', preventShortcuts);
    };
  }, [loading, examFinished, policy]);

  // Timer countdown
  useEffect(() => {
    if (loading || examFinished || !exam) return;
    if (timeLeft <= 0) {
      handleSubmitExam(true);
      return;
    }
    const timer = setInterval(() => setTimeLeft((prev) => prev - 1), 1000);
    return () => clearInterval(timer);
  }, [timeLeft, examFinished, loading, exam]);

  // Auto-save answers debounced every 2.5s
  useEffect(() => {
    if (loading || examFinished || !attemptIdRef.current || apiOffline) return;
    setSaveState('Saving...');
    const timer = setTimeout(async () => {
      try {
        await apiV2.put(`/attempts/${attemptIdRef.current}/answers`, { answers, languages });
        setSaveState('Saved to cloud');
      } catch {
        setSaveState('Retrying save...');
      }
    }, 2500);
    return () => clearTimeout(timer);
  }, [answers, languages]);

  // AI frame upload + heartbeat intervals
  useEffect(() => {
    if (loading || examFinished || !attemptIdRef.current || !policy) return;
    const intervalMs = Math.max(3, policy.ai_frame_interval_sec || 5) * 1000;
    proctorIntervalRef.current = setInterval(captureAndUploadFrame, intervalMs);
    heartbeatIntervalRef.current = setInterval(sendHeartbeat, 15000);
    return () => {
      clearInterval(proctorIntervalRef.current);
      clearInterval(heartbeatIntervalRef.current);
    };
  }, [loading, examFinished, policy]);

  // Policy-driven auto-submit
  useEffect(() => {
    const limit = policy?.max_warnings_auto_submit || 5;
    if (!loading && !examFinished && warningsCount >= limit) {
      showToast('Maximum integrity warnings reached — auto-submitting examination.', 'error');
      handleSubmitExam(true);
    }
  }, [warningsCount]);

  const enterFullScreen = () => {
    const el = document.documentElement;
    if (el.requestFullscreen) el.requestFullscreen().catch(() => {});
  };

  const captureFrameBase64 = () => {
    if (!videoRef.current || !canvasRef.current || !streamRef.current) return null;
    const canvas = canvasRef.current;
    canvas.width = 320;
    canvas.height = 240;
    canvas.getContext('2d').drawImage(videoRef.current, 0, 0, 320, 240);
    return canvas.toDataURL('image/jpeg', 0.7);
  };

  const captureAndUploadFrame = async () => {
    if (examFinishedRef.current || !attemptIdRef.current || apiOffline) return;
    const image = captureFrameBase64();
    if (!image) return;
    try {
      const res = await apiV2.post('/proctor/frames', { attempt_id: attemptIdRef.current, image });
      setSuspiciousScore(res.data.suspicious_score);
      setWarningsCount(res.data.warning_count);
      setIntegrityStatus(res.data.integrity_status);
      if (res.data.violations?.length > 0) {
        setWarningMsg(`AI Proctor detected: ${res.data.violations.join(', ').replaceAll('_', ' ')}.`);
        setShowWarningModal(true);
      }
    } catch {
      // Transient upload error ignored
    }
  };

  const sendHeartbeat = async () => {
    if (examFinishedRef.current || !attemptIdRef.current || apiOffline) return;
    try {
      const res = await apiV2.post(`/attempts/${attemptIdRef.current}/heartbeat`);
      if (res.data.pending_warning_message) {
        setWarningMsg(`Invigilator Notice: ${res.data.pending_warning_message}`);
        setShowWarningModal(true);
      }
      if (res.data.status === 'terminated') {
        showToast('Your examination was terminated by the invigilator.', 'error');
        setExamFinished(true);
      }
    } catch {
      // Ignore transient heartbeat errors
    }
  };

  const triggerViolation = async (type, severity, description) => {
    if (examFinishedRef.current || !attemptIdRef.current) return;
    setWarningMsg(`Security Alert: ${description}`);
    setShowWarningModal(true);

    if (apiOffline) {
      setWarningsCount((w) => w + 1);
      setSuspiciousScore((s) => Math.min(100, s + 15));
      return;
    }

    try {
      const res = await apiV2.post('/proctor/events', {
        attempt_id: attemptIdRef.current,
        violation_type: type,
        severity,
        description,
        source: attempt?.launch_mode === 'seb' ? 'seb_client' : 'browser_security',
        screenshot: captureFrameBase64(),
      });
      setSuspiciousScore(res.data.suspicious_score);
      setWarningsCount(res.data.warning_count);
      setIntegrityStatus(res.data.integrity_status);
    } catch {
      setWarningsCount((w) => w + 1);
    }
  };

  const handleSubmitExam = async (autoSubmitted = false) => {
    if (examFinishedRef.current) return;
    examFinishedRef.current = true;
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    }
    setExamFinished(true);

    if (apiOffline) {
      setFinalScore(2);
      setTotalPoints(2);
      return;
    }

    try {
      const res = await apiV2.post(`/attempts/${attemptIdRef.current}/submit`, {
        answers,
        languages,
        auto_submitted: autoSubmitted,
      });
      setFinalScore(res.data.score);
      setTotalPoints(res.data.total_points);
      setQuitUrl(res.data.quit_url || null);
      showToast('Exam submitted successfully!', 'success');
    } catch {
      showToast('Submission failed — contact exam controller.', 'error');
    }
  };

  const handleDownloadPdf = async () => {
    if (apiOffline || !attemptIdRef.current) return;
    try {
      const res = await apiV2.post(`/reports/attempts/${attemptIdRef.current}/download-token`);
      const originBase = API_V2_URL.replace(/\/api\/v2$/, '');
      window.open(`${originBase}${res.data.download_url}`, '_blank');
    } catch {
      showToast('Unable to download report', 'error');
    }
  };

  const activeQuestion = questions[currentIdx];
  const formatTime = (secs) => `${Math.floor(secs / 60).toString().padStart(2, '0')}:${(secs % 60).toString().padStart(2, '0')}`;
  const borderStatusClass = suspiciousScore >= 60 ? 'border-red-500' : suspiciousScore >= 30 ? 'border-amber-500' : 'border-emerald-500';

  if (loading) {
    return (
      <div className="min-h-screen bg-darkBg text-white flex items-center justify-center flex-col space-y-4">
        <div className="w-12 h-12 border-4 border-t-brandBlue border-brandBlue/20 rounded-full animate-spin" />
        <p className="text-slate-400 text-sm">Initializing secured examination session...</p>
      </div>
    );
  }

  if (examFinished) {
    return (
      <div className="min-h-screen bg-darkBg text-white flex items-center justify-center p-6">
        <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} className="w-full max-w-lg bg-darkCard border border-darkBorder rounded-3xl p-8 text-center space-y-6">
          <div className="w-20 h-20 bg-emerald-500/10 rounded-full flex items-center justify-center mx-auto text-emerald-400 border border-emerald-500/30">
            <CheckCircle2 className="w-10 h-10" />
          </div>
          <div>
            <h2 className="text-3xl font-extrabold">Examination Submitted</h2>
            <p className="text-sm text-slate-400 mt-1">All responses and proctoring logs have been stored.</p>
          </div>
          <div className="grid grid-cols-2 gap-4 p-4 bg-slate-900 border border-darkBorder rounded-2xl text-xs">
            <div>
              <p className="text-slate-500 uppercase font-bold">Auto-Graded Score</p>
              <p className="text-lg font-bold mt-0.5">{finalScore} / {totalPoints} Pts</p>
            </div>
            <div>
              <p className="text-slate-500 uppercase font-bold">Integrity Status</p>
              <p className={`text-lg font-bold uppercase mt-0.5 ${integrityStatus === 'flagged' ? 'text-rose-400' : 'text-emerald-400'}`}>
                {integrityStatus}
              </p>
            </div>
          </div>
          <div className="flex flex-col sm:flex-row gap-3">
            <button onClick={handleDownloadPdf} className="flex-1 py-3 bg-brandBlue text-white text-xs font-bold rounded-xl flex items-center justify-center space-x-1.5">
              <Download className="w-4 h-4" />
              <span>Download Audit PDF</span>
            </button>
            {quitUrl ? (
              <a href={quitUrl} className="flex-1 py-3 bg-purple-600 text-white text-xs font-bold rounded-xl flex items-center justify-center">
                Exit Safe Exam Browser
              </a>
            ) : (
              <button onClick={() => navigate('/student/dashboard')} className="flex-1 py-3 border border-darkBorder hover:bg-slate-800 text-xs font-bold rounded-xl text-slate-300">
                Return to Portal
              </button>
            )}
          </div>
        </motion.div>
      </div>
    );
  }

  return (
    <div className={`min-h-screen bg-darkBg text-white font-sans flex flex-col h-screen overflow-hidden border-4 ${borderStatusClass}`}>
      <canvas ref={canvasRef} className="hidden" />

      <header className="px-6 py-3.5 bg-darkCard border-b border-darkBorder flex items-center justify-between shrink-0">
        <div className="flex items-center space-x-2.5">
          <ShieldAlert className="w-5 h-5 text-rose-500 animate-pulse" />
          <span className="font-extrabold text-xs uppercase tracking-wider text-slate-300">
            {attempt?.seb_verified ? 'SEB Cryptographically Verified' : 'Browser Security Active'}
          </span>
        </div>
        <h2 className="font-bold text-xs text-slate-300 line-clamp-1">{exam?.title}</h2>
        <div className="flex items-center space-x-2 px-3 py-1 bg-slate-900 border border-darkBorder rounded-lg text-amber-400 font-bold text-xs">
          <Clock className="w-4 h-4" />
          <span>{formatTime(timeLeft)}</span>
        </div>
      </header>

      <div className="flex-1 flex overflow-hidden">
        <div className="w-80 border-r border-darkBorder bg-darkCard/40 flex flex-col justify-between shrink-0 hidden lg:flex">
          <div className="p-5 space-y-5">
            <h3 className="font-bold text-xs uppercase tracking-wider text-slate-400">Live AI Proctoring</h3>
            <div className="aspect-video rounded-xl bg-slate-900 border border-darkBorder overflow-hidden relative">
              <video ref={videoRef} autoPlay playsInline muted className="w-full h-full object-cover transform -scale-x-100" />
              <div className="absolute top-2 left-2 flex items-center space-x-1.5 bg-black/60 px-2 py-0.5 rounded text-[10px] font-bold">
                <span className="w-2 h-2 bg-red-500 rounded-full animate-ping" />
                <span>PROCTOR ONLINE</span>
              </div>
            </div>
            <div className="space-y-4 pt-3 border-t border-darkBorder/40">
              <div>
                <div className="flex justify-between text-xs text-slate-400 mb-1">
                  <span>Suspicion Score</span>
                  <span className={suspiciousScore >= 50 ? 'text-rose-400 font-bold' : 'text-emerald-400 font-bold'}>{suspiciousScore}%</span>
                </div>
                <div className="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                  <div className={`h-full transition-all ${suspiciousScore >= 60 ? 'bg-red-500' : suspiciousScore >= 30 ? 'bg-amber-500' : 'bg-emerald-500'}`} style={{ width: `${suspiciousScore}%` }} />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="p-2.5 bg-slate-900 border border-darkBorder/50 rounded-lg">
                  <p className="text-[10px] text-slate-500 uppercase">Integrity</p>
                  <p className="font-bold uppercase text-emerald-400 mt-0.5">{integrityStatus}</p>
                </div>
                <div className="p-2.5 bg-slate-900 border border-darkBorder/50 rounded-lg">
                  <p className="text-[10px] text-slate-500 uppercase">Warnings</p>
                  <p className="font-bold text-slate-200 mt-0.5">{warningsCount} / {policy?.max_warnings_auto_submit || 5}</p>
                </div>
              </div>
            </div>
          </div>

          <div className="p-5 border-t border-darkBorder bg-slate-950/40 text-xs text-slate-400 space-y-1.5">
            <div className="flex items-center space-x-1.5 text-emerald-400 font-semibold">
              <MonitorCheck className="w-4 h-4" />
              <span>{saveState}</span>
            </div>
            <p className="text-[11px]">YOLOv8 + MediaPipe Gaze & Head Pose Active.</p>
          </div>
        </div>

        <div className="flex-1 flex flex-col overflow-hidden bg-slate-950/20">
          <div className="flex-1 overflow-y-auto p-8 max-w-4xl mx-auto w-full space-y-6">
            {activeQuestion ? (
              <>
                <div className="flex items-center justify-between border-b border-darkBorder/50 pb-4">
                  <span className="text-xs font-bold text-brandBlue uppercase tracking-wider">
                    Question {currentIdx + 1} of {questions.length}
                  </span>
                  <span className="px-2 py-0.5 bg-slate-900 border border-darkBorder/50 rounded text-[10px] text-slate-400 font-bold">
                    {activeQuestion.points} Points
                  </span>
                </div>

                <div className="text-lg font-bold leading-relaxed">{activeQuestion.question_text}</div>

                <div className="pt-4">
                  {activeQuestion.question_type === 'mcq' && activeQuestion.options && (
                    <div className="space-y-3">
                      {Object.entries(activeQuestion.options).map(([key, label]) => {
                        const isSelected = answers[String(activeQuestion.id)] === key;
                        return (
                          <button
                            key={key}
                            onClick={() => setAnswers((p) => ({ ...p, [String(activeQuestion.id)]: key }))}
                            className={`w-full text-left p-4 rounded-xl border transition-all flex items-center space-x-4 ${
                              isSelected ? 'border-brandBlue bg-brandBlue/10 text-white' : 'border-darkBorder bg-darkCard/40 hover:bg-slate-900'
                            }`}
                          >
                            <span className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold ${isSelected ? 'bg-brandBlue text-white' : 'bg-slate-800 text-slate-400'}`}>
                              {key}
                            </span>
                            <span className="text-xs font-semibold">{label}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {activeQuestion.question_type === 'subjective' && (
                    <textarea
                      rows={8}
                      value={answers[String(activeQuestion.id)] || ''}
                      onChange={(e) => setAnswers((p) => ({ ...p, [String(activeQuestion.id)]: e.target.value }))}
                      placeholder="Write your response..."
                      className="w-full p-4 bg-slate-900 border border-darkBorder rounded-xl outline-none focus:border-brandBlue text-xs text-slate-200"
                    />
                  )}

                  {activeQuestion.question_type === 'coding' && (
                    <div className="border border-darkBorder rounded-xl overflow-hidden bg-slate-900/40">
                      <div className="bg-slate-950 px-4 py-2 border-b border-darkBorder/40 flex items-center justify-between text-xs text-slate-400">
                        <div className="flex items-center space-x-1"><Code className="w-4 h-4 text-brandBlue" /><span>Code Editor</span></div>
                        <select
                          value={languages[String(activeQuestion.id)] || 'python'}
                          onChange={(e) => setLanguages((p) => ({ ...p, [String(activeQuestion.id)]: e.target.value }))}
                          className="bg-slate-900 border border-darkBorder rounded px-2 py-0.5 text-[10px]"
                        >
                          <option value="python">Python 3</option>
                          <option value="javascript">JavaScript</option>
                          <option value="cpp">C++ 17</option>
                        </select>
                      </div>
                      <textarea
                        rows={12}
                        value={answers[String(activeQuestion.id)] || ''}
                        onChange={(e) => setAnswers((p) => ({ ...p, [String(activeQuestion.id)]: e.target.value }))}
                        placeholder="# Write your solution code here"
                        className="w-full p-4 bg-slate-950/80 font-mono text-xs outline-none text-emerald-400/90 resize-none"
                      />
                    </div>
                  )}
                </div>
              </>
            ) : (
              <p className="text-center text-slate-400 text-sm">No questions configured for this exam.</p>
            )}
          </div>

          <div className="px-8 py-4 border-t border-darkBorder bg-darkCard/20 flex items-center justify-between shrink-0">
            <button disabled={currentIdx === 0} onClick={() => setCurrentIdx((p) => p - 1)} className="px-4 py-2 rounded-lg border border-darkBorder text-xs font-bold disabled:opacity-30">
              Previous
            </button>
            <span className="text-[10px] text-slate-400 font-bold uppercase tracking-wider">{saveState}</span>
            <button disabled={currentIdx >= questions.length - 1} onClick={() => setCurrentIdx((p) => p + 1)} className="px-4 py-2 rounded-lg bg-slate-800 border border-slate-700 text-xs font-bold disabled:opacity-30">
              Next
            </button>
          </div>
        </div>

        <div className="w-64 border-l border-darkBorder bg-darkCard/20 p-5 flex flex-col justify-between shrink-0">
          <div>
            <h3 className="font-bold text-xs uppercase tracking-wider text-slate-400 mb-4">Question Matrix</h3>
            <div className="grid grid-cols-4 gap-2">
              {questions.map((q, idx) => {
                const answered = Boolean(answers[String(q.id)]);
                return (
                  <button
                    key={q.id}
                    onClick={() => setCurrentIdx(idx)}
                    className={`h-9 rounded-lg font-bold text-xs border ${idx === currentIdx ? 'ring-2 ring-brandBlue border-brandBlue' : ''} ${answered ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30' : 'bg-slate-900 text-slate-400 border-darkBorder'}`}
                  >
                    {idx + 1}
                  </button>
                );
              })}
            </div>
          </div>

          <button
            onClick={() => handleSubmitExam(false)}
            className="w-full py-3 bg-rose-600 hover:bg-rose-500 font-bold text-xs text-white rounded-xl flex items-center justify-center space-x-1.5"
          >
            <Send className="w-3.5 h-3.5" />
            <span>Submit Examination</span>
          </button>
        </div>
      </div>

      {needsFullscreen && !examFinished && (
        <div className="fixed inset-0 z-40 bg-black/90 backdrop-blur-md flex items-center justify-center p-6">
          <div className="max-w-sm w-full bg-darkCard border border-amber-500/50 rounded-3xl p-6 text-center space-y-4">
            <Maximize2 className="w-10 h-10 text-amber-400 mx-auto" />
            <h4 className="text-lg font-bold">Fullscreen Mode Required</h4>
            <p className="text-xs text-slate-400">Return to fullscreen mode to continue answering examination questions.</p>
            <button onClick={() => { enterFullScreen(); setNeedsFullscreen(false); }} className="w-full py-2.5 bg-brandBlue text-white text-xs font-bold rounded-xl">
              Re-enter Fullscreen
            </button>
          </div>
        </div>
      )}

      <AnimatePresence>
        {showWarningModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-md p-4">
            <motion.div initial={{ scale: 0.9, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.9, opacity: 0 }} className="w-full max-w-sm bg-darkCard border-2 border-rose-500 rounded-3xl p-6 text-center space-y-4">
              <AlertOctagon className="w-12 h-12 text-rose-500 mx-auto" />
              <h4 className="text-lg font-extrabold text-rose-400">Integrity Warning #{warningsCount}</h4>
              <p className="text-xs text-slate-300 leading-relaxed">{warningMsg}</p>
              <button onClick={() => setShowWarningModal(false)} className="w-full py-2.5 bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold rounded-lg">
                Acknowledge
              </button>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  );
}
