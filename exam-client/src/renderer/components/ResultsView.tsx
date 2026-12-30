import React from 'react';
import { CheckCircle2, ShieldCheck, Award, LogOut, ArrowRight } from 'lucide-react';
import { User, Exam } from '../../core/types';

interface ResultsViewProps {
  user: User;
  exam: Exam;
  resultData: any;
  onExit: () => void;
}

export const ResultsView: React.FC<ResultsViewProps> = ({ user, exam, resultData, onExit }) => {
  return (
    <div className="flex-1 flex flex-col items-center justify-center p-8 bg-slate-950 text-slate-100">
      <div className="max-w-md w-full bg-slate-900/90 border border-slate-800 rounded-2xl p-8 shadow-2xl backdrop-blur-md text-center">
        <div className="mx-auto w-16 h-16 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 flex items-center justify-center mb-6">
          <CheckCircle2 className="w-10 h-10" />
        </div>

        <h1 className="text-2xl font-bold tracking-tight text-slate-100 mb-2">Examination Completed</h1>
        <p className="text-sm text-slate-400 mb-6">
          Your solutions for <strong className="text-slate-200">{exam.title}</strong> have been successfully recorded and submitted to the evaluation server.
        </p>

        <div className="space-y-3 p-4 rounded-xl bg-slate-950/80 border border-slate-800 text-left text-xs text-slate-300 font-mono mb-8">
          <div className="flex justify-between">
            <span className="text-slate-500">Candidate:</span>
            <span className="text-slate-200">{user.first_name} {user.last_name}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Exam Title:</span>
            <span className="text-slate-200">{exam.title}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Status:</span>
            <span className="text-emerald-400 font-semibold">
              {resultData?.autoSubmitted ? 'Auto-Submitted (Timer Expiry)' : 'Successfully Submitted'}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Timestamp:</span>
            <span className="text-slate-200">{new Date().toLocaleTimeString()}</span>
          </div>
        </div>

        <button
          onClick={onExit}
          className="w-full flex items-center justify-center gap-2 py-3 px-4 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-sm font-semibold transition-all cursor-pointer"
        >
          <LogOut className="w-4 h-4" />
          <span>Exit Assessment Client</span>
        </button>
      </div>
    </div>
  );
};
