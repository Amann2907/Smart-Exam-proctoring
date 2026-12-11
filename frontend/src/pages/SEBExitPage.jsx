import React from 'react';
import { CheckCircle2 } from 'lucide-react';
import { useNavigate } from 'react-router-dom';

export default function SEBExitPage() {
  const navigate = useNavigate();
  return (
    <div className="min-h-screen bg-darkBg text-white flex items-center justify-center p-6">
      <div className="max-w-md w-full bg-darkCard border border-darkBorder rounded-3xl p-8 text-center space-y-5">
        <div className="w-16 h-16 rounded-full bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center mx-auto text-emerald-400">
          <CheckCircle2 className="w-8 h-8" />
        </div>
        <h2 className="text-2xl font-extrabold">Exam Session Closed</h2>
        <p className="text-xs text-slate-400 leading-relaxed">
          Your responses and integrity telemetry have been finalized. If Safe Exam Browser does not exit automatically, you may now close the browser window.
        </p>
        <button
          onClick={() => navigate('/student/dashboard')}
          className="px-6 py-3 bg-brandBlue text-white rounded-xl text-xs font-bold"
        >
          Return to Student Portal
        </button>
      </div>
    </div>
  );
}
