import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AppProvider, STAFF_ROLES, useApp } from './context/AppContext';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import StudentDashboard from './pages/StudentDashboard';
import ExamPage from './pages/ExamPage';
import AdminDashboard from './pages/AdminDashboard';
import SSOCallbackPage from './pages/SSOCallbackPage';
import SEBLaunchPage from './pages/SEBLaunchPage';
import SEBExitPage from './pages/SEBExitPage';

function ToastContainer() {
  const { toasts } = useApp();
  return (
    <div className="fixed bottom-6 right-6 z-50 flex flex-col gap-3 max-w-sm pointer-events-none">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`p-4 rounded-xl shadow-2xl border backdrop-blur-lg flex items-center gap-3 transition-all duration-300 pointer-events-auto ${
            t.type === 'success' ? 'bg-emerald-950/85 border-emerald-500/40 text-emerald-200' :
            t.type === 'error' ? 'bg-rose-950/85 border-rose-500/40 text-rose-200' :
            t.type === 'warning' ? 'bg-amber-950/85 border-amber-500/40 text-amber-200' :
            'bg-slate-900/85 border-darkBorder text-slate-200'
          }`}
        >
          {t.type === 'success' && <span className="w-2 h-2 rounded-full bg-emerald-400 animate-ping" />}
          {t.type === 'error' && <span className="w-2 h-2 rounded-full bg-rose-400 animate-pulse" />}
          {t.type === 'warning' && <span className="w-2 h-2 rounded-full bg-amber-400 animate-bounce" />}
          {t.type === 'info' && <span className="w-2 h-2 rounded-full bg-brandBlue" />}
          <span className="text-xs font-bold tracking-wide">{t.message}</span>
        </div>
      ))}
    </div>
  );
}

function StudentRoute({ children }) {
  const { role } = useApp();
  const token = localStorage.getItem('proctor_token') || '';
  const storedRole = role || localStorage.getItem('proctor_role');
  if (!token) {
    return <Navigate to="/login" replace />;
  }
  if (storedRole !== 'student') {
    return <Navigate to="/admin/dashboard" replace />;
  }
  return children;
}

function StaffRoute({ children }) {
  const { role } = useApp();
  const token = localStorage.getItem('proctor_token') || '';
  const storedRole = role || localStorage.getItem('proctor_role');
  if (!token) {
    return <Navigate to="/login" replace />;
  }
  if (!STAFF_ROLES.includes(storedRole) && storedRole !== 'admin') {
    return <Navigate to="/student/dashboard" replace />;
  }
  return children;
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/sso-callback" element={<SSOCallbackPage />} />
      <Route path="/seb/launch/:examId" element={<SEBLaunchPage />} />
      <Route path="/seb/exit/:examId" element={<SEBExitPage />} />

      <Route
        path="/student/dashboard"
        element={
          <StudentRoute>
            <StudentDashboard />
          </StudentRoute>
        }
      />

      <Route
        path="/student/exam/:examId?"
        element={
          <StudentRoute>
            <ExamPage />
          </StudentRoute>
        }
      />

      <Route
        path="/admin/dashboard"
        element={
          <StaffRoute>
            <AdminDashboard />
          </StaffRoute>
        }
      />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <div className="relative min-h-screen">
          <AppRoutes />
          <ToastContainer />
        </div>
      </BrowserRouter>
    </AppProvider>
  );
}
