import React, { useState, useEffect } from 'react';
import { BookOpen, Clock, Award, Shield, AlertTriangle, ArrowRight, Loader2, LogOut, CheckCircle2 } from 'lucide-react';
import { examApi } from '../../core/api';
import { Exam, User } from '../../core/types';

interface ExamListViewProps {
  user: User;
  onSelectExam: (exam: Exam) => void;
  onLogout: () => void;
}

export const ExamListView: React.FC<ExamListViewProps> = ({ user, onSelectExam, onLogout }) => {
  const [exams, setExams] = useState<Exam[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedExamForModal, setSelectedExamForModal] = useState<Exam | null>(null);
  const [starting, setStarting] = useState(false);
  const [lockdownError, setLockdownError] = useState<string | null>(null);

  useEffect(() => {
    fetchExams();
  }, []);

  const fetchExams = async () => {
    setLoading(true);
    try {
      const data = await examApi.listStudentExams();
      setExams(data);
    } catch (err) {
      console.error('Failed to fetch exams:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleStartExam = async (exam: Exam) => {
    setStarting(true);
    setLockdownError(null);
    try {
      const bridge = (window as any).examClient;
      if (bridge?.enterLockdown) {
        const ok = await bridge.enterLockdown();
        if (!ok) {
          let errMsg = 'Failed to establish verified OS-level Assessment Mode.';
          if (bridge?.getLockdownStatus) {
            try {
              const status = await bridge.getLockdownStatus();
              if (status?.nativeAssessment) {
                if (!status.nativeAssessment.isAvailable) {
                  errMsg = 'Native Apple Automatic Assessment Configuration is unavailable on this system or missing required entitlements.';
                } else if (status.nativeAssessment.state === 'FAILED') {
                  errMsg = `Native assessment failed to begin: ${status.nativeAssessment.lastError || 'Apple Assessment entitlement unapproved or missing'}.`;
                }
              }
            } catch {}
          }
          setLockdownError(errMsg);
          setStarting(false);
          return;
        }
      }
      setSelectedExamForModal(null);
      onSelectExam(exam);
    } catch (err: any) {
      console.error('Failed to trigger lockdown:', err);
      setLockdownError(`Lockdown activation error: ${err?.message || 'Unknown error'}`);
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="flex-1 flex flex-col bg-slate-950 text-slate-100 overflow-y-auto">
      {/* Header */}
      <header className="flex items-center justify-between px-8 py-4 border-b border-slate-800 bg-slate-900/60 backdrop-blur-md">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-blue-600/10 border border-blue-500/20 rounded-xl text-blue-400">
            <Shield className="w-5 h-5" />
          </div>
          <div>
            <h1 className="font-bold text-sm text-slate-100">Institutional Examination Client</h1>
            <p className="text-xs text-slate-400">Candidate: {user.first_name} {user.last_name} ({user.email})</p>
          </div>
        </div>

        <button
          onClick={onLogout}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-700 bg-slate-800/80 hover:bg-slate-700 text-xs font-medium text-slate-300 transition-colors cursor-pointer"
        >
          <LogOut className="w-3.5 h-3.5" />
          <span>Exit Session</span>
        </button>
      </header>

      {/* Main Content */}
      <main className="max-w-4xl w-full mx-auto p-8">
        <div className="mb-8">
          <h2 className="text-2xl font-bold tracking-tight">Assigned Examinations</h2>
          <p className="text-sm text-slate-400 mt-1">
            Select an active examination below to enter the secure assessment lockdown cockpit.
          </p>
        </div>

        {loading ? (
          <div className="flex flex-col items-center justify-center p-16">
            <Loader2 className="w-8 h-8 animate-spin text-blue-500 mb-3" />
            <p className="text-sm text-slate-400">Retrieving assigned examination schedule...</p>
          </div>
        ) : exams.length === 0 ? (
          <div className="p-12 text-center rounded-2xl bg-slate-900/50 border border-slate-800">
            <BookOpen className="w-12 h-12 text-slate-600 mx-auto mb-3" />
            <h3 className="text-lg font-semibold text-slate-300">No Active Examinations</h3>
            <p className="text-sm text-slate-500 mt-1">There are currently no active or enrolled examinations for your account.</p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {exams.map(exam => (
              <div
                key={exam.id}
                className="bg-slate-900/80 border border-slate-800 hover:border-blue-500/50 rounded-2xl p-6 transition-all shadow-xl flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between gap-2 mb-3">
                    <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-blue-500/10 border border-blue-500/20 text-blue-400">
                      Assessment Mode
                    </span>
                    <span className="text-xs text-slate-400 flex items-center gap-1 font-mono">
                      <Clock className="w-3.5 h-3.5" />
                      {Math.round(exam.duration_seconds / 60)} mins
                    </span>
                  </div>

                  <h3 className="text-lg font-bold text-slate-100 mb-2">{exam.title}</h3>
                  <p className="text-xs text-slate-400 line-clamp-2 mb-4">
                    {exam.instructions || 'Standard institutional coding examination rules apply.'}
                  </p>
                </div>

                <div>
                  <div className="flex items-center gap-4 py-3 border-t border-slate-800/80 text-xs text-slate-400 mb-4 font-mono">
                    <span className="flex items-center gap-1">
                      <BookOpen className="w-3.5 h-3.5 text-slate-500" />
                      {exam.questions?.length || 0} Questions
                    </span>
                    <span className="flex items-center gap-1">
                      <Award className="w-3.5 h-3.5 text-slate-500" />
                      {exam.questions?.reduce((acc, q) => acc + (q.marks || 0), 0) || 100} Marks
                    </span>
                  </div>

                  <button
                    onClick={() => setSelectedExamForModal(exam)}
                    className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 font-semibold text-xs text-white transition-all shadow-lg shadow-blue-500/25 cursor-pointer"
                  >
                    <span>View Instructions & Start</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>

      {/* Instructions & Lockdown Confirmation Modal */}
      {selectedExamForModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
          <div className="max-w-xl w-full bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-2xl">
            <div className="flex items-center gap-3 mb-4">
              <div className="p-2.5 bg-amber-500/10 border border-amber-500/20 rounded-xl text-amber-400">
                <AlertTriangle className="w-6 h-6" />
              </div>
              <div>
                <h3 className="text-lg font-bold text-slate-100">{selectedExamForModal.title}</h3>
                <p className="text-xs text-slate-400">Secure Examination Instructions & Guidelines</p>
              </div>
            </div>

            <div className="space-y-3 p-4 rounded-xl bg-slate-950/80 border border-slate-800 text-xs text-slate-300 leading-relaxed max-h-60 overflow-y-auto mb-6">
              <div className="flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-blue-400 flex-shrink-0 mt-0.5" />
                <span>
                  <strong>Assessment Lockdown:</strong> Entering this examination will lock the window into exclusive kiosk mode. Shortcut switching (Alt-Tab, Cmd-Tab, Force Quit) is disabled.
                </span>
              </div>
              <div className="flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-blue-400 flex-shrink-0 mt-0.5" />
                <span>
                  <strong>Server-Authoritative Timer:</strong> The countdown is controlled by the examination server. If time expires, all your saved code will automatically be submitted.
                </span>
              </div>
              <div className="flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-blue-400 flex-shrink-0 mt-0.5" />
                <span>
                  <strong>Zero-Loss Autosave:</strong> Your code is continuously autosaved. In the event of a brief disconnection, your work is preserved in the local journal and synced upon reconnect.
                </span>
              </div>
              <div className="flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-blue-400 flex-shrink-0 mt-0.5" />
                <span>
                  <strong>Single Display Required:</strong> Connecting additional displays or attempting screen capture is blocked and reported to institutional proctors.
                </span>
              </div>
            </div>

            {lockdownError && (
              <div className="flex items-start gap-2.5 p-3.5 rounded-xl bg-red-950/50 border border-red-500/40 text-xs text-red-300 mb-6">
                <AlertTriangle className="w-4 h-4 text-red-400 flex-shrink-0 mt-0.5" />
                <div>
                  <div className="font-bold text-red-200">OS Lockdown Required</div>
                  <div className="mt-0.5 text-red-300/90 leading-relaxed">{lockdownError}</div>
                </div>
              </div>
            )}

            <div className="flex items-center gap-3 justify-end">
              <button
                onClick={() => {
                  setSelectedExamForModal(null);
                  setLockdownError(null);
                }}
                disabled={starting}
                className="px-4 py-2 rounded-xl border border-slate-700 hover:bg-slate-800 text-xs font-semibold text-slate-300 transition-colors cursor-pointer"
              >
                Cancel
              </button>
              <button
                onClick={() => handleStartExam(selectedExamForModal)}
                disabled={starting}
                className="flex items-center gap-2 px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-xs font-bold text-white transition-all shadow-lg shadow-blue-500/25 cursor-pointer"
              >
                {starting ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <>
                    <span>Enter Lockdown & Start Exam</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
