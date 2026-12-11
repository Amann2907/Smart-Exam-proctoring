import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { STAFF_ROLES, useApp } from '../context/AppContext';
import {
  ShieldCheck, Mail, Lock, User, ArrowLeft, Loader, Building2, Hash, Globe
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export default function LoginPage() {
  const { login, register, apiOffline, API_URL, showToast, darkMode } = useApp();
  const navigate = useNavigate();

  const [isRegister, setIsRegister] = useState(false);
  const [colleges, setColleges] = useState([]);
  const [collegeCode, setCollegeCode] = useState('');
  const [name, setName] = useState('');
  const [rollNumber, setRollNumber] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');

  const [showForgot, setShowForgot] = useState(false);
  const [forgotEmail, setForgotEmail] = useState('');
  const [forgotMsg, setForgotMsg] = useState('');

  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    if (apiOffline) {
      setColleges([{ id: 1, name: 'Default Institution', code: 'DEFAULT', sso_enabled: false }]);
      return;
    }
    axios.get(`${API_URL}/auth/colleges`)
      .then((res) => {
        setColleges(res.data || []);
        if (res.data?.length === 1) {
          setCollegeCode(res.data[0].code);
        }
      })
      .catch(() => {});
  }, [apiOffline, API_URL]);

  const selectedCollege = colleges.find((c) => c.code === collegeCode);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMsg('');
    setLoading(true);

    if (isRegister) {
      const res = await register(name, identifier, password, collegeCode || 'DEFAULT', rollNumber);
      if (res.success) {
        setIsRegister(false);
        setName('');
        setPassword('');
      } else {
        setErrorMsg(res.message || 'Registration failed');
      }
    } else {
      const res = await login(identifier, password, collegeCode);
      if (res.success) {
        if (STAFF_ROLES.includes(res.role)) {
          navigate('/admin/dashboard');
        } else {
          navigate('/student/dashboard');
        }
      } else {
        setErrorMsg(res.message || 'Invalid credentials');
      }
    }
    setLoading(false);
  };

  const handleSsoRedirect = () => {
    if (!collegeCode) {
      showToast('Select your college first to launch institutional SSO', 'warning');
      return;
    }
    window.location.href = `${API_URL}/auth/sso/${encodeURIComponent(collegeCode)}/authorize`;
  };

  const handleForgotSubmit = async (e) => {
    e.preventDefault();
    setForgotMsg('');
    if (apiOffline) {
      setForgotMsg('Demo mode: password recovery simulated for ' + forgotEmail);
      return;
    }
    try {
      const res = await axios.post(`${API_URL}/auth/forgot-password`, { email: forgotEmail });
      setForgotMsg(res.data.msg || 'Recovery instructions queued.');
      showToast(res.data.msg || 'Recovery queued', 'success');
    } catch {
      setForgotMsg('Unable to reach authentication server.');
    }
  };

  return (
    <div className={`min-h-screen grid grid-cols-1 lg:grid-cols-2 relative font-sans overflow-hidden transition-colors duration-300 ${darkMode ? 'dark bg-darkBg text-white' : 'bg-gray-50 text-gray-800'}`}>
      <div className="absolute top-0 right-0 w-[500px] h-[500px] bg-brandBlue/10 rounded-full filter blur-[120px] pointer-events-none" />
      <div className="absolute bottom-0 left-0 w-[500px] h-[500px] bg-brandPurple/10 rounded-full filter blur-[120px] pointer-events-none" />

      <div className="hidden lg:flex flex-col justify-between p-12 bg-gradient-to-br from-slate-900 via-darkBg to-slate-950 border-r border-darkBorder/40 relative">
        <button
          onClick={() => navigate('/')}
          className="flex items-center space-x-2 text-slate-400 hover:text-white transition-colors w-fit"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Landing</span>
        </button>

        <div className="my-auto space-y-6 max-w-md">
          <div className="p-3.5 bg-brandBlue/10 rounded-2xl w-fit border border-brandBlue/30">
            <ShieldCheck className="w-12 h-12 text-brandBlue" />
          </div>
          <h2 className="text-4xl font-extrabold tracking-tight leading-tight">
            AegisProctor 2.0 Campus Integrity Platform
          </h2>
          <p className="text-slate-400 font-light text-base leading-relaxed">
            Multi-college examination portal with institutional ERP sync, OIDC SSO, Safe Exam Browser lockdown, and real-time OpenCV + YOLOv8 monitoring.
          </p>
          {apiOffline && (
            <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/20 text-amber-300 text-xs leading-relaxed">
              <strong>Demo Fallback Mode:</strong> Backend server is unreachable. Use <code>student@exam.com</code> or <code>admin@exam.com</code> to preview UI flows.
            </div>
          )}
        </div>

        <div className="text-xs text-slate-500">
          AegisProctor 2.0 • Role-Based Institutional Access
        </div>
      </div>

      <div className="flex items-center justify-center p-6 sm:p-12 z-10">
        <div className="w-full max-w-md bg-white/40 dark:bg-darkCard/50 border border-gray-200 dark:border-darkBorder/40 rounded-3xl p-8 backdrop-blur-xl shadow-2xl relative">
          <button
            onClick={() => navigate('/')}
            className="flex lg:hidden items-center space-x-2 text-slate-400 hover:text-white transition-colors mb-6 text-sm"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Home</span>
          </button>

          <div className="mb-6">
            <h3 className="text-2xl font-bold">
              {isRegister ? 'Student Registration' : 'Institutional Sign In'}
            </h3>
            <p className="text-xs text-slate-400 mt-1.5">
              {isRegister
                ? 'Register a student profile under your institution.'
                : 'Sign in with your college email, roll number, or institutional SSO.'}
            </p>
          </div>

          <div className="grid grid-cols-2 bg-slate-200 dark:bg-slate-900 p-1 rounded-xl border border-darkBorder/40 mb-6">
            <button
              type="button"
              onClick={() => { setIsRegister(false); setErrorMsg(''); }}
              className={`py-2 text-xs font-bold rounded-lg transition-all ${!isRegister ? 'bg-brandBlue text-white shadow-lg' : 'text-slate-400 hover:text-white'}`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => { setIsRegister(true); setErrorMsg(''); }}
              className={`py-2 text-xs font-bold rounded-lg transition-all ${isRegister ? 'bg-brandBlue text-white shadow-lg' : 'text-slate-400 hover:text-white'}`}
            >
              Student Sign Up
            </button>
          </div>

          {errorMsg && (
            <div className="p-3 mb-4 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-400 text-xs">
              {errorMsg}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-[10px] font-bold uppercase text-slate-400 tracking-wider mb-1.5">
                College / Institution {!isRegister && '(Optional for Super Admin)'}
              </label>
              <div className="relative">
                <Building2 className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 w-4 h-4" />
                <select
                  value={collegeCode}
                  onChange={(e) => setCollegeCode(e.target.value)}
                  required={isRegister}
                  className="w-full pl-10 pr-4 py-3 bg-slate-900 border border-darkBorder/40 rounded-xl outline-none focus:border-brandBlue text-xs text-white"
                >
                  <option value="">All / Global Platform Account</option>
                  {colleges.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.name} ({c.code})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {isRegister && (
              <>
                <div>
                  <label className="block text-[10px] font-bold uppercase text-slate-400 tracking-wider mb-1.5">Full Name</label>
                  <div className="relative">
                    <User className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 w-4 h-4" />
                    <input
                      type="text"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Alex Rivera"
                      className="w-full pl-10 pr-4 py-3 bg-slate-900 border border-darkBorder/40 rounded-xl outline-none focus:border-brandBlue text-xs text-white"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-[10px] font-bold uppercase text-slate-400 tracking-wider mb-1.5">Roll Number</label>
                  <div className="relative">
                    <Hash className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 w-4 h-4" />
                    <input
                      type="text"
                      value={rollNumber}
                      onChange={(e) => setRollNumber(e.target.value)}
                      placeholder="2026CS8012"
                      className="w-full pl-10 pr-4 py-3 bg-slate-900 border border-darkBorder/40 rounded-xl outline-none focus:border-brandBlue text-xs text-white"
                    />
                  </div>
                </div>
              </>
            )}

            <div>
              <label className="block text-[10px] font-bold uppercase text-slate-400 tracking-wider mb-1.5">
                {isRegister ? 'Institutional Email' : 'Email or Roll Number'}
              </label>
              <div className="relative">
                <Mail className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 w-4 h-4" />
                <input
                  type={isRegister ? 'email' : 'text'}
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder={isRegister ? 'student@university.edu' : 'email or roll number'}
                  className="w-full pl-10 pr-4 py-3 bg-slate-900 border border-darkBorder/40 rounded-xl outline-none focus:border-brandBlue text-xs text-white"
                />
              </div>
            </div>

            <div>
              <label className="block text-[10px] font-bold uppercase text-slate-400 tracking-wider mb-1.5">Password</label>
              <div className="relative">
                <Lock className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 w-4 h-4" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full pl-10 pr-4 py-3 bg-slate-900 border border-darkBorder/40 rounded-xl outline-none focus:border-brandBlue text-xs text-white"
                />
              </div>
            </div>

            {!isRegister && (
              <div className="flex items-center justify-end text-[11px]">
                <button
                  type="button"
                  onClick={() => setShowForgot(true)}
                  className="text-slate-400 hover:text-white"
                >
                  Forgot Password?
                </button>
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-3.5 font-bold text-white bg-gradient-to-r from-brandBlue to-brandPurple rounded-xl shadow-lg hover:opacity-90 active:scale-[0.98] transition-all flex items-center justify-center space-x-2"
            >
              {loading ? (
                <>
                  <Loader className="w-4 h-4 animate-spin" />
                  <span>Authenticating...</span>
                </>
              ) : (
                <span>{isRegister ? 'Create Student Account' : 'Sign In'}</span>
              )}
            </button>

            {!isRegister && selectedCollege?.sso_enabled && (
              <button
                type="button"
                onClick={handleSsoRedirect}
                className="w-full py-3 font-bold text-slate-200 bg-slate-800 hover:bg-slate-700 border border-darkBorder rounded-xl transition-all flex items-center justify-center space-x-2 text-xs"
              >
                <Globe className="w-4 h-4 text-brandBlue" />
                <span>Sign in with {selectedCollege.name} SSO</span>
              </button>
            )}
          </form>
        </div>
      </div>

      <AnimatePresence>
        {showForgot && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
            <motion.div
              initial={{ scale: 0.9, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.9, opacity: 0 }}
              className="w-full max-w-sm bg-darkCard border border-darkBorder rounded-2xl p-6 shadow-2xl text-white"
            >
              <h4 className="text-lg font-bold">Password Recovery</h4>
              <p className="text-xs text-slate-400 mt-1">Provide your institutional email address.</p>
              {forgotMsg && (
                <div className="p-3 my-3 bg-brandBlue/10 border border-brandBlue/30 text-brandBlue rounded-lg text-xs">
                  {forgotMsg}
                </div>
              )}
              <form onSubmit={handleForgotSubmit} className="space-y-4 mt-4">
                <input
                  type="email"
                  required
                  placeholder="name@university.edu"
                  value={forgotEmail}
                  onChange={(e) => setForgotEmail(e.target.value)}
                  className="w-full px-4 py-2.5 bg-slate-900 border border-darkBorder/40 rounded-xl outline-none focus:border-brandBlue text-xs text-white"
                />
                <div className="flex space-x-3">
                  <button
                    type="button"
                    onClick={() => { setShowForgot(false); setForgotMsg(''); }}
                    className="flex-1 py-2 text-xs font-bold border border-darkBorder rounded-lg hover:bg-slate-800"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="flex-1 py-2 text-xs bg-brandBlue rounded-lg hover:opacity-90 font-bold text-white"
                  >
                    Send Request
                  </button>
                </div>
              </form>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  );
}
