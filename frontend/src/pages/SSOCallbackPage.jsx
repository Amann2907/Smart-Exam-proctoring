import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Loader, ShieldAlert } from 'lucide-react';
import { STAFF_ROLES, useApp } from '../context/AppContext';

export default function SSOCallbackPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { exchangeSsoTicket } = useApp();
  const [error, setError] = useState('');

  useEffect(() => {
    const ticket = params.get('ticket');
    if (!ticket) {
      setError('Missing SSO authentication ticket.');
      return;
    }
    exchangeSsoTicket(ticket).then((res) => {
      if (res.success) {
        if (STAFF_ROLES.includes(res.role)) {
          navigate('/admin/dashboard', { replace: true });
        } else {
          navigate('/student/dashboard', { replace: true });
        }
      } else {
        setError(res.message || 'Institutional SSO verification failed.');
      }
    });
  }, []);

  return (
    <div className="min-h-screen bg-darkBg text-white flex items-center justify-center p-6">
      <div className="max-w-md w-full bg-darkCard border border-darkBorder rounded-3xl p-8 text-center space-y-4">
        {error ? (
          <>
            <ShieldAlert className="w-10 h-10 text-rose-400 mx-auto" />
            <h2 className="text-lg font-bold">SSO Sign-In Failed</h2>
            <p className="text-xs text-slate-400">{error}</p>
            <button
              onClick={() => navigate('/login')}
              className="px-5 py-2.5 bg-brandBlue text-white rounded-xl text-xs font-bold"
            >
              Return to Login
            </button>
          </>
        ) : (
          <>
            <Loader className="w-10 h-10 text-brandBlue mx-auto animate-spin" />
            <h2 className="text-lg font-bold">Completing Institutional SSO</h2>
            <p className="text-xs text-slate-400">Verifying OIDC claims and establishing encrypted session...</p>
          </>
        )}
      </div>
    </div>
  );
}
