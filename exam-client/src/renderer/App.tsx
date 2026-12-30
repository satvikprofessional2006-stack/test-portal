import React, { useState, useEffect } from 'react';
import { PreflightCheck } from './components/PreflightCheck';
import { LoginView } from './components/LoginView';
import { ExamListView } from './components/ExamListView';
import { ExamCockpit } from './components/ExamCockpit';
import { ResultsView } from './components/ResultsView';
import { User, Exam } from '../core/types';
import { setAuthToken, setBaseUrl, examApi } from '../core/api';

type AppStep = 'preflight' | 'login' | 'exams' | 'cockpit' | 'results';

export const App: React.FC = () => {
  const [step, setStep] = useState<AppStep>('preflight');
  const [user, setUser] = useState<User | null>(null);
  const [selectedExam, setSelectedExam] = useState<Exam | null>(null);
  const [examResult, setExamResult] = useState<any>(null);

  // Deep Link Handoff State (P5)
  const [launchingDeepLink, setLaunchingDeepLink] = useState(false);
  const [deepLinkError, setDeepLinkError] = useState<string | null>(null);

  useEffect(() => {
    const bridge = (window as any).examClient;
    if (!bridge) return;

    const handleLaunch = async (data: { examId: string; ticket: string; server?: string }) => {
      if (!data?.ticket) return;
      try {
        setLaunchingDeepLink(true);
        setDeepLinkError(null);
        if (data.server) {
          setBaseUrl(data.server);
        }
        const exchange = await examApi.exchangeLaunchTicket(data.ticket, '1.0.0');
        setUser(exchange.student);
        setSelectedExam(exchange.exam);
        setStep('cockpit');
      } catch (err: any) {
        console.error('[DeepLink] Exchange failed:', err);
        const detail =
          err?.response?.data?.errors?.detail ||
          err?.message ||
          'Failed to validate exam launch ticket.';
        setDeepLinkError(detail);
      } finally {
        setLaunchingDeepLink(false);
      }
    };

    if (bridge.getPendingLaunch) {
      bridge.getPendingLaunch().then((pending: any) => {
        if (pending) handleLaunch(pending);
      });
    }

    if (bridge.onLaunchDeepLink) {
      const unsub = bridge.onLaunchDeepLink(handleLaunch);
      return () => unsub();
    }
  }, []);

  const handlePreflightPassed = () => {
    setStep('login');
  };

  const handleLoginSuccess = (authenticatedUser: User) => {
    setUser(authenticatedUser);
    setStep('exams');
  };

  const handleSelectExam = (exam: Exam) => {
    setSelectedExam(exam);
    setStep('cockpit');
  };

  const handleFinishExam = (resultData: any) => {
    setExamResult(resultData);
    setStep('results');
  };

  const handleLogout = () => {
    setAuthToken(null);
    setUser(null);
    setSelectedExam(null);
    setStep('login');
  };

  const handleExitApp = () => {
    const bridge = (window as any).examClient;
    if (bridge?.exitLockdown) {
      bridge.exitLockdown();
    }
    setStep('preflight');
  };

  return (
    <div className="h-screen w-screen bg-slate-950 flex flex-col overflow-hidden">
      {launchingDeepLink && (
        <div className="fixed inset-0 z-50 bg-slate-950 flex flex-col items-center justify-center p-6 text-center">
          <div className="w-12 h-12 border-4 border-violet-500 border-t-transparent rounded-full animate-spin mb-4" />
          <h2 className="text-xl font-bold text-white mb-2">Connecting to Exam Session...</h2>
          <p className="text-sm text-slate-400 max-w-sm">
            Verifying secure one-time launch ticket, client version, and assessment environment.
          </p>
        </div>
      )}

      {deepLinkError && (
        <div className="fixed inset-0 z-50 bg-slate-950 flex flex-col items-center justify-center p-6 text-center">
          <div className="max-w-md w-full rounded-2xl bg-slate-900 border border-rose-500/40 p-6 space-y-4">
            <div className="w-12 h-12 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-center justify-center text-rose-400 mx-auto font-bold text-xl">
              !
            </div>
            <h2 className="text-lg font-bold text-white">Protected Exam Launch Failed</h2>
            <p className="text-xs text-rose-300 leading-relaxed">{deepLinkError}</p>
            <div className="pt-2 flex items-center justify-center gap-3">
              <button
                onClick={() => { setDeepLinkError(null); setStep('login'); }}
                className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200 cursor-pointer"
              >
                Go to Standard Login
              </button>
              <button
                onClick={handleExitApp}
                className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white cursor-pointer"
              >
                Exit App
              </button>
            </div>
          </div>
        </div>
      )}

      {step === 'preflight' && <PreflightCheck onPassed={handlePreflightPassed} />}

      {step === 'login' && <LoginView onLoginSuccess={handleLoginSuccess} />}

      {step === 'exams' && user && (
        <ExamListView
          user={user}
          onSelectExam={handleSelectExam}
          onLogout={handleLogout}
        />
      )}

      {step === 'cockpit' && user && selectedExam && (
        <ExamCockpit
          user={user}
          exam={selectedExam}
          onFinishExam={handleFinishExam}
          onExitEmergency={handleExitApp}
        />
      )}

      {step === 'results' && user && selectedExam && (
        <ResultsView
          user={user}
          exam={selectedExam}
          resultData={examResult}
          onExit={handleExitApp}
        />
      )}
    </div>
  );
};
