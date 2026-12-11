import React, { useEffect, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Loader, ShieldCheck, ShieldAlert } from 'lucide-react';
import { useApp } from '../context/AppContext';

export default function SEBLaunchPage() {
  const { examId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { exchangeSebTicket, token } = useApp();
  const [error, setError] = useState('');

  useEffect(() => {
    const ticket = params.get('ticket');
    const proceed = async () => {
      if (ticket) {
        const res = await exchangeSebTicket(ticket);
        if (!res.success) {
          setError(res.message || 'Unable to authenticate SEB launch ticket.');
          return;
        }
        navigate(`/student/exam/${res.examId || examId}`, { replace: true });
        return;
      }
      if (token || localStorage.getItem('proctor_token')) {
        navigate(`/student/exam/${examId}`, { replace: true });
      } else {
        setError('No active session or SEB launch ticket found. Launch from your Student Dashboard.');
      }
    };
    proceed();
  }, [examId]);

  return (
    <div className="min-h-screen bg-darkBg text-white flex items-center justify-center p-6">
      <div className="max-w-md w-full bg-darkCard border border-darkBorder rounded-3xl p-8 text-center space-y-4">
        {error ? (
          <>
            <ShieldAlert className="w-10 h-10 text-rose-400 mx-auto" />
            <h2 className="text-lg font-bold">Safe Exam Browser Launch Error</h2>
            <p className="text-xs text-slate-400">{error}</p>
            <button
              onClick={() => navigate('/login')}
              className="px-5 py-2.5 bg-brandBlue text-white rounded-xl text-xs font-bold"
            >
              Go to Portal Login
            </button>
          </>
        ) : (
          <>
            <div className="w-12 h-12 rounded-2xl bg-brandBlue/10 border border-brandBlue/30 flex items-center justify-center mx-auto">
              <ShieldCheck className="w-6 h-6 text-brandBlue" />
            </div>
            <Loader className="w-6 h-6 text-brandBlue mx-auto animate-spin" />
            <h2 className="text-lg font-bold">Initializing Safe Exam Browser</h2>
            <p className="text-xs text-slate-400">Validating cryptographic Config Key and entering locked examination environment...</p>
          </>
        )}
      </div>
    </div>
  );
}
