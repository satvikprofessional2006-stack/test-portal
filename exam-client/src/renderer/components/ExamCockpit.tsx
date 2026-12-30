import React, { useState, useEffect, useRef, useCallback } from 'react';
import MonacoEditor from '@monaco-editor/react';
import {
  Play,
  Send,
  Clock,
  Code2,
  CheckCircle,
  XCircle,
  AlertCircle,
  Terminal,
  BookOpen,
  Loader2,
  Shield,
  Monitor,
  Lock,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
  KeyRound,
} from 'lucide-react';
import { examApi } from '../../core/api';
import { ServerAuthoritativeTimer } from '../../core/timer';
import { ZeroLossAutosaveManager, AutosaveStatus } from '../../core/autosave';
import { ExamHeartbeatService } from '../../core/heartbeat';
import { Exam, Question, ExamSession, SubmissionResult, User } from '../../core/types';

interface ExamCockpitProps {
  user: User;
  exam: Exam;
  onFinishExam: (resultData: any) => void;
  onExitEmergency: () => void;
}

const DEFAULT_TEMPLATES: Record<string, string> = {
  python: `# Write your Python solution here\nimport sys\n\ndef main():\n    input_data = sys.stdin.read().split()\n    if not input_data:\n        return\n    print(" ".join(input_data))\n\nif __name__ == '__main__':\n    main()\n`,
  python3: `# Write your Python solution here\nimport sys\n\ndef main():\n    input_data = sys.stdin.read().split()\n    if not input_data:\n        return\n    print(" ".join(input_data))\n\nif __name__ == '__main__':\n    main()\n`,
  cpp: `#include <iostream>\n#include <vector>\n#include <string>\nusing namespace std;\n\nint main() {\n    ios_base::sync_with_stdio(false);\n    cin.tie(NULL);\n    // Your solution here\n    return 0;\n}\n`,
  cpp17: `#include <iostream>\n#include <vector>\n#include <string>\nusing namespace std;\n\nint main() {\n    ios_base::sync_with_stdio(false);\n    cin.tie(NULL);\n    // Your solution here\n    return 0;\n}\n`,
  c: `#include <stdio.h>\n#include <stdlib.h>\n\nint main() {\n    // Your solution here\n    return 0;\n}\n`,
  java: `import java.util.Scanner;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        // Your solution here\n    }\n}\n`,
  javascript: `const fs = require('fs');\n\nfunction main() {\n    const input = fs.readFileSync(0, 'utf-8').trim();\n    console.log(input);\n}\n\nmain();\n`,
};

export type ExamLifecycleState =
  | 'PRECHECK'
  | 'LOCKDOWN_STARTING'
  | 'LOCKDOWN_ACTIVE'
  | 'EXAM_ACTIVE'
  | 'EXAM_SUBMITTING'
  | 'LOCKDOWN_ENDING'
  | 'EXAM_COMPLETED';

export const ExamCockpit: React.FC<ExamCockpitProps> = ({ user, exam, onFinishExam, onExitEmergency }) => {
  const [lifecycleState, setLifecycleState] = useState<ExamLifecycleState>('PRECHECK');
  const [lifecycleError, setLifecycleError] = useState<string | null>(null);
  const [session, setSession] = useState<ExamSession | null>(null);
  const [currentQIndex, setCurrentQIndex] = useState(0);
  const [language, setLanguage] = useState<string>('python3');
  const [codeMap, setCodeMap] = useState<Record<number, Record<string, string>>>({});
  const [customInput, setCustomInput] = useState<string>('');
  const [outputTab, setOutputTab] = useState<'console' | 'tests'>('console');
  const [consoleOutput, setConsoleOutput] = useState<string>('');
  const [runResult, setRunResult] = useState<SubmissionResult | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [liveProgress, setLiveProgress] = useState<any>(null);
  const [secondsRemaining, setSecondsRemaining] = useState<number>(exam.duration_seconds);
  const [saveStatus, setSaveStatus] = useState<AutosaveStatus>('saved');
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const [showAdminExitModal, setShowAdminExitModal] = useState(false);
  const [proctorEmail, setProctorEmail] = useState('');
  const [proctorPassword, setProctorPassword] = useState('');
  const [proctorReason, setProctorReason] = useState('');
  const [proctorError, setProctorError] = useState('');
  const [isVerifyingProctor, setIsVerifyingProctor] = useState(false);
  const [platformName, setPlatformName] = useState('Assessment Mode');
  const [displayAlert, setDisplayAlert] = useState<string | null>(null);
  const [processAlert, setProcessAlert] = useState<string | null>(null);
  const [lockdownAlert, setLockdownAlert] = useState<string | null>(null);

  const autosaveRef = useRef<ZeroLossAutosaveManager | null>(null);
  const timerRef = useRef<ServerAuthoritativeTimer | null>(null);
  const heartbeatRef = useRef<ExamHeartbeatService | null>(null);

  const currentQuestion = exam.questions[currentQIndex] || null;

  // 1. Initialise Session and Services with Real OS Lifecycle & Attestation
  const initSession = useCallback(async () => {
    try {
      setLifecycleState('PRECHECK');
      setLifecycleError(null);
      const bridge = (window as any).examClient;

      // Stage 1: PRECHECK - Single display & clean environment validation
      if (bridge?.getDisplays) {
        const disp = await bridge.getDisplays();
        if (disp && !disp.passed) {
          setLifecycleError(`Precheck failed: ${disp.count} displays detected. Only 1 display allowed.`);
          return;
        }
      }
      if (bridge?.checkProcesses) {
        const procs = await bridge.checkProcesses();
        if (procs && procs.prohibitedDetected) {
          setLifecycleError(`Precheck failed: Prohibited process running (${procs.prohibitedProcesses.join(', ')}).`);
          return;
        }
      }

      // Stage 2: LOCKDOWN_STARTING - Request OS lockdown container
      setLifecycleState('LOCKDOWN_STARTING');
      let lockdownStatusStr = 'native_assessment_unavailable';
      let nativeAssessmentStatus = null;

      if (bridge?.getPlatformInfo) {
        const info = await bridge.getPlatformInfo();
        setPlatformName(info.providerName || 'Assessment Mode');
      }

      if (bridge?.enterLockdown) {
        const entered = await bridge.enterLockdown();
        if (!entered) {
          throw new Error('Failed to engage native OS assessment lockdown.');
        }
      }

      // Stage 3: LOCKDOWN_ACTIVE - Read genuine native OS state
      setLifecycleState('LOCKDOWN_ACTIVE');
      if (bridge?.getLockdownStatus) {
        try {
          const lStatus = await bridge.getLockdownStatus();
          nativeAssessmentStatus = lStatus?.nativeAssessment;
          if (nativeAssessmentStatus?.isActive) {
            lockdownStatusStr = 'active';
          } else if (nativeAssessmentStatus?.testModeActive) {
            lockdownStatusStr = 'test_mode_active';
          } else {
            lockdownStatusStr = 'native_assessment_unavailable';
          }
        } catch {}
      }

      // Requirement 3 & 4: Do not proceed unless confirmed ACTIVE (or testModeActive in dev)
      if (lockdownStatusStr !== 'active' && lockdownStatusStr !== 'test_mode_active') {
        const detail = nativeAssessmentStatus?.lastError || 'Native assessment session is not in confirmed ACTIVE state.';
        throw new Error(`Assessment lock verification failed: ${detail}`);
      }

      // Stage 4: ATTESTATION - Challenge-Response with server
      let attestation = null;
      try {
        const challengeData = await examApi.getLockdownChallenge(exam.id);
        if (bridge?.createLockdownAttestation) {
          attestation = await bridge.createLockdownAttestation(challengeData);
        }
      } catch (attestErr: any) {
        console.warn('[Attestation] Nonce challenge error:', attestErr);
        throw new Error(attestErr?.message || 'Failed to complete security attestation challenge.');
      }

      if (!attestation || !attestation.native_attestation?.signature) {
        const errDetail = attestation?.native_status?.last_error || 'Native assessment session failed to produce valid cryptographic attestation.';
        throw new Error(`Attestation verification failed: ${errDetail}`);
      }

      // Enter exam session on backend with verified lockdown status & cryptographic attestation
      const sess = await examApi.enterExam(
        exam.id,
        lockdownStatusStr,
        {
          client: 'desktop-exam-client',
          os: navigator.platform,
          nativeAssessment: nativeAssessmentStatus,
        },
        attestation
      );

      setSession(sess);
      setSecondsRemaining(sess.seconds_remaining);

      // Start Server-Authoritative Timer
      const timer = new ServerAuthoritativeTimer(sess.seconds_remaining);
      timer.onTick(sec => setSecondsRemaining(sec));
      timer.onExpired(() => {
        handleAutoSubmit('Exam duration expired.');
      });
      timer.start();
      timerRef.current = timer;

      // Start Zero-Loss Autosave Manager
      const autosave = new ZeroLossAutosaveManager(exam.id, 2500);
      autosave.registerStatusListener(status => setSaveStatus(status));
      autosaveRef.current = autosave;

      // Start Heartbeat Service
      const heartbeat = new ExamHeartbeatService(
        25000,
        () => 'active',
        () => ({ app: 'desktop-client', q: currentQIndex + 1 })
      );
      heartbeat.start();
      heartbeatRef.current = heartbeat;

      // Load draft for current/resumed question
      const targetQIndex = sess.current_question_order && sess.current_question_order > 0
        ? Math.min(exam.questions.length - 1, sess.current_question_order - 1)
        : 0;
      setCurrentQIndex(targetQIndex);
      if (exam.questions.length > 0) {
        await loadQuestionDraft(exam.questions[targetQIndex].id, 'python3', autosave);
      }

      // Stage 5: EXAM_ACTIVE - Lockdown validated and confirmed, questions unlocked
      setLifecycleState('EXAM_ACTIVE');
    } catch (err: any) {
      console.error('Failed to initialize exam session:', err);
      const msg = err?.response?.data?.errors?.detail || err?.response?.data?.message || err?.message || 'Failed to enter exam session.';
      setLifecycleError(msg);
      // Clean up lockdown state if entrance fails
      const bridge = (window as any).examClient;
      if (bridge?.exitLockdown) {
        bridge.exitLockdown().catch(() => {});
      }
    }
  }, [exam.id, exam.questions, currentQIndex]);

  useEffect(() => {
    initSession();

    // Listen for hardware security changes
    const bridge = (window as any).examClient;
    if (bridge?.onDisplayChanged) {
      bridge.onDisplayChanged((data: any) => {
        if (!data.passed) {
          setDisplayAlert(`Secondary display connected (${data.count} displays). Please disconnect external monitors.`);
          examApi.logSecurityEvent('secondary_display_detected', { count: data.count });
        } else {
          setDisplayAlert(null);
        }
      });
    }

    if (bridge?.onProhibitedProcessDetected) {
      bridge.onProhibitedProcessDetected((data: any) => {
        if (data.prohibitedDetected) {
          setProcessAlert(`Prohibited application running: ${data.prohibitedProcesses.join(', ')}. Close immediately.`);
          examApi.logSecurityEvent('prohibited_app_detected', { processes: data.prohibitedProcesses });
        } else {
          setProcessAlert(null);
        }
      });
    }

    if (bridge?.onLockdownLoss) {
      bridge.onLockdownLoss((data: any) => {
        setLockdownAlert(`Exam Lockdown Compromised: ${data.reason || 'Window state changed'}`);
        examApi.logSecurityEvent('lockdown_lost', { reason: data.reason });
      });
    }

    if (bridge?.onLockdownRestored) {
      bridge.onLockdownRestored(() => {
        setLockdownAlert(null);
        examApi.logSecurityEvent('lockdown_restored', {});
      });
    }

    if (bridge?.onNativeAssessmentEvent) {
      bridge.onNativeAssessmentEvent((data: any) => {
        if (data.type === 'interrupted' || data.type === 'failedToBegin') {
          setLockdownAlert(`macOS Assessment Mode Issue: ${data.type} (${data.error || 'code ' + data.errorCode})`);
          examApi.logSecurityEvent('native_assessment_interrupted', { type: data.type, error: data.error, errorCode: data.errorCode });
        }
      });
    }

    return () => {
      timerRef.current?.stop();
      autosaveRef.current?.destroy();
      heartbeatRef.current?.stop();
    };
  }, [initSession]);

  // Load Question Draft
  const loadQuestionDraft = async (
    qId: number,
    lang: string,
    autosaveMgr = autosaveRef.current
  ) => {
    if (!autosaveMgr) return;
    try {
      const recovered = await autosaveMgr.recoverDraft(qId, lang);
      const chosenCode = recovered.code || DEFAULT_TEMPLATES[lang] || '';
      setCodeMap(prev => ({
        ...prev,
        [qId]: { ...(prev[qId] || {}), [lang]: chosenCode },
      }));
      setLanguage(recovered.language || lang);
    } catch {
      setCodeMap(prev => ({
        ...prev,
        [qId]: { ...(prev[qId] || {}), [lang]: DEFAULT_TEMPLATES[lang] || '' },
      }));
    }
  };

  // Switch Question
  const handleSelectQuestion = async (index: number) => {
    if (index === currentQIndex) return;
    // Flush current draft before switching
    if (autosaveRef.current) {
      await autosaveRef.current.flush();
    }
    setCurrentQIndex(index);
    heartbeatRef.current?.setQuestionOrder(index + 1);

    const nextQ = exam.questions[index];
    if (nextQ) {
      await loadQuestionDraft(nextQ.id, language);
    }
  };

  // Code editor change
  const handleEditorChange = (newCode: string | undefined) => {
    const val = newCode || '';
    if (!currentQuestion) return;

    setCodeMap(prev => ({
      ...prev,
      [currentQuestion.id]: {
        ...(prev[currentQuestion.id] || {}),
        [language]: val,
      },
    }));

    autosaveRef.current?.recordChange(currentQuestion.id, language, val);
  };

  // Run Code
  const handleRunCode = async () => {
    if (!currentQuestion) return;
    setIsRunning(true);
    setOutputTab('console');
    setConsoleOutput('Running code against sample test cases...\n');

    const codeToRun = codeMap[currentQuestion.id]?.[language] || '';

    // Flush autosave first
    await autosaveRef.current?.flush();

    try {
      const result = await examApi.runCode({
        question_id: currentQuestion.id,
        language,
        source_code: codeToRun,
        custom_input: customInput || undefined,
      });

      setRunResult(result);
      if (result.compile_output) {
        setConsoleOutput(`[Compilation Error]:\n${result.compile_output}\n`);
      } else if (result.stderr) {
        setConsoleOutput(`[Runtime Error]:\n${result.stderr}\n${result.stdout}`);
      } else {
        setConsoleOutput(`[Output]:\n${result.stdout || '(No output produced)'}\n\nExecution Time: ${result.runtime_ms}ms | Memory: ${Math.round(result.memory_kb / 1024)}MB`);
      }
    } catch (err: any) {
      setConsoleOutput(`[Execution Error]: ${err?.response?.data?.errors?.detail || 'Failed to execute solution.'}`);
    } finally {
      setIsRunning(false);
    }
  };

  // Submit Code for Question
  const handleSubmitCode = async () => {
    if (!currentQuestion) return;
    setIsSubmitting(true);
    setLiveProgress(null);
    setOutputTab('tests');

    const codeToSubmit = codeMap[currentQuestion.id]?.[language] || '';
    await autosaveRef.current?.flush();

    try {
      const result = await examApi.submitCode(
        {
          question_id: currentQuestion.id,
          language,
          source_code: codeToSubmit,
        },
        600,
        50,
        (progress) => {
          setLiveProgress(progress);
        }
      );

      setRunResult(result);
    } catch (err: any) {
      setConsoleOutput(`[Submission Error]: ${err?.response?.data?.errors?.detail || 'Failed to grade submission.'}`);
    } finally {
      setIsSubmitting(false);
      setLiveProgress(null);
    }
  };

  // Complete Exam
  const handleCompleteExam = async () => {
    // 1. Instantly shield sensitive content
    setLifecycleState('EXAM_SUBMITTING');
    setShowSubmitModal(false);
    setIsSubmitting(true);
    try {
      if (autosaveRef.current) {
        await autosaveRef.current.flush();
      }
      const res = await examApi.completeExam();

      // 2. Request native assessment end and wait
      setLifecycleState('LOCKDOWN_ENDING');
      const bridge = (window as any).examClient;
      if (bridge?.exitLockdown) {
        await bridge.exitLockdown();
      }

      // 3. Mark completed and transition out
      setLifecycleState('EXAM_COMPLETED');
      onFinishExam(res);
    } catch (err) {
      console.error('Failed to complete exam:', err);
      setLifecycleState('LOCKDOWN_ENDING');
      const bridge = (window as any).examClient;
      if (bridge?.exitLockdown) {
        await bridge.exitLockdown();
      }
      setLifecycleState('EXAM_COMPLETED');
      onFinishExam({});
    } finally {
      setIsSubmitting(false);
    }
  };

  // Auto-submit on timer expiry
  const handleAutoSubmit = async (reason: string) => {
    setLifecycleState('EXAM_SUBMITTING');
    try {
      if (autosaveRef.current) {
        await autosaveRef.current.flush();
      }
      const res = await examApi.completeExam();
      setLifecycleState('LOCKDOWN_ENDING');
      const bridge = (window as any).examClient;
      if (bridge?.exitLockdown) {
        await bridge.exitLockdown();
      }
      setLifecycleState('EXAM_COMPLETED');
      onFinishExam({ autoSubmitted: true, reason });
    } catch {
      setLifecycleState('LOCKDOWN_ENDING');
      const bridge = (window as any).examClient;
      if (bridge?.exitLockdown) {
        await bridge.exitLockdown();
      }
      setLifecycleState('EXAM_COMPLETED');
      onFinishExam({ autoSubmitted: true, reason });
    }
  };

  // Backend-Verified Proctor Emergency Exit
  const handleAdminExit = async () => {
    if (!proctorEmail.trim() || !proctorPassword.trim()) {
      setProctorError('Proctor email and password are required.');
      return;
    }
    setProctorError('');
    setIsVerifyingProctor(true);

    try {
      const res = await examApi.verifyProctorOverride({
        proctor_email: proctorEmail.trim(),
        proctor_password: proctorPassword,
        reason: proctorReason.trim() || 'Invigilator authorized early emergency exit',
      });

      if (res && res.authorized) {
        const bridge = (window as any).examClient;
        if (bridge?.adminOverrideExit) {
          await bridge.adminOverrideExit();
        }
        onExitEmergency();
      } else {
        setProctorError('Proctor authorization failed. Access denied.');
      }
    } catch (err: any) {
      const msg = err.response?.data?.errors?.detail || err.message || 'Authorization failed. Please check credentials.';
      setProctorError(msg);
    } finally {
      setIsVerifyingProctor(false);
    }
  };

  // Format Timer
  const formatTimer = (sec: number) => {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    return `${h > 0 ? `${h}:` : ''}${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  };

  const isLowTime = secondsRemaining < 300;
  const currentCode = currentQuestion ? codeMap[currentQuestion.id]?.[language] || '' : '';

  if (lifecycleError) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center h-screen w-screen bg-slate-950 text-slate-100 p-8">
        <div className="max-w-md w-full bg-slate-900 border border-rose-500/30 rounded-2xl p-6 shadow-2xl text-center">
          <div className="w-14 h-14 mx-auto rounded-full bg-rose-500/10 border border-rose-500/20 flex items-center justify-center mb-4 text-rose-400">
            <AlertCircle className="w-7 h-7" />
          </div>
          <h2 className="text-lg font-bold text-white mb-2">Assessment Lock Failed</h2>
          <p className="text-sm text-slate-300 mb-6 leading-relaxed">{lifecycleError}</p>
          <div className="flex items-center justify-center gap-3">
            <button
              onClick={initSession}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-xs font-semibold text-white transition-all shadow-md shadow-blue-500/20 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Retry Entry</span>
            </button>
            <button
              onClick={onExitEmergency}
              className="px-4 py-2 rounded-xl border border-slate-700 hover:bg-slate-800 text-xs font-semibold text-slate-300 transition-colors cursor-pointer"
            >
              Exit Application
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (lifecycleState !== 'EXAM_ACTIVE') {
    const statusMap: Record<ExamLifecycleState, { title: string; desc: string }> = {
      PRECHECK: {
        title: 'Hardware & Display Precheck',
        desc: 'Verifying single-display policy and scanning for prohibited background processes...',
      },
      LOCKDOWN_STARTING: {
        title: 'Engaging Assessment Mode',
        desc: 'Activating macOS Automatic Assessment Configuration and OS containment...',
      },
      LOCKDOWN_ACTIVE: {
        title: 'Attesting Assessment Session',
        desc: 'Generating cryptographic challenge-response attestation for server verification...',
      },
      EXAM_ACTIVE: {
        title: 'Assessment Active',
        desc: 'Exam environment confirmed secure.',
      },
      EXAM_SUBMITTING: {
        title: 'Securing & Submitting Responses',
        desc: 'Exam questions masked. Committing student answers to authoritative server...',
      },
      LOCKDOWN_ENDING: {
        title: 'Disengaging Lockdown',
        desc: 'Awaiting native assessment end confirmation from macOS kernel...',
      },
      EXAM_COMPLETED: {
        title: 'Exam Session Concluded',
        desc: 'All responses recorded. Finalizing session state...',
      },
    };

    const currentInfo = statusMap[lifecycleState];

    return (
      <div className="flex-1 flex flex-col items-center justify-center h-screen w-screen bg-slate-950 text-slate-100 p-8">
        <div className="max-w-md w-full bg-slate-900 border border-slate-800 rounded-2xl p-8 shadow-2xl text-center">
          <div className="w-14 h-14 mx-auto rounded-full bg-blue-500/10 border border-blue-500/20 flex items-center justify-center mb-4 text-blue-400">
            <Loader2 className="w-7 h-7 animate-spin" />
          </div>
          <h2 className="text-lg font-bold text-white mb-2">{currentInfo.title}</h2>
          <p className="text-sm text-slate-400 mb-6 leading-relaxed">{currentInfo.desc}</p>
          <div className="flex items-center justify-center gap-2 text-xs font-mono text-slate-500">
            <Shield className="w-3.5 h-3.5 text-blue-400" />
            <span>Phase: {lifecycleState}</span>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col h-screen w-screen bg-slate-950 text-slate-100 overflow-hidden relative">
      {/* Security Curtain: Obscures exam content when lockdown is compromised */}
      {Boolean(displayAlert || lockdownAlert) && (
        <div className="absolute inset-0 z-50 bg-slate-950/95 backdrop-blur-md flex flex-col items-center justify-center p-8 text-center">
          <div className="w-16 h-16 rounded-full bg-rose-500/15 border border-rose-500/30 flex items-center justify-center mb-4 text-rose-400 animate-pulse">
            <AlertCircle className="w-8 h-8" />
          </div>
          <h2 className="text-xl font-bold text-white mb-2">Assessment Security Curtain Active</h2>
          <p className="text-sm text-slate-300 max-w-md mb-6">{displayAlert || lockdownAlert}</p>
          <p className="text-xs text-slate-500 font-mono">Exam questions and answers are protected until the security condition is resolved.</p>
        </div>
      )}

      {/* Top Header Bar */}
      <header className="h-14 border-b border-slate-800 bg-slate-900/90 flex items-center justify-between px-4 z-20">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 px-2.5 py-1 rounded-lg bg-blue-500/10 border border-blue-500/20 text-blue-400 text-xs font-semibold">
            <Lock className="w-3.5 h-3.5" />
            <span>Lockdown Active: {platformName}</span>
          </div>

          <div className="flex items-center gap-2 px-2.5 py-1 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-xs font-semibold">
            <Monitor className="w-3.5 h-3.5" />
            <span>Single Display Verified</span>
          </div>

          <span className="text-xs text-slate-400 font-medium hidden md:inline">
            {exam.title}
          </span>
        </div>

        {/* Center: Server Authoritative Timer */}
        <div
          className={`flex items-center gap-2 px-4 py-1.5 rounded-xl border font-mono text-sm font-bold shadow-inner ${
            isLowTime
              ? 'border-rose-500/50 bg-rose-500/20 text-rose-400 animate-pulse'
              : 'border-slate-800 bg-slate-950 text-slate-200'
          }`}
        >
          <Clock className="w-4 h-4" />
          <span>{formatTimer(secondsRemaining)}</span>
        </div>

        {/* Right: Autosave status & Submit Actions */}
        <div className="flex items-center gap-3">
          {/* Autosave Status */}
          <div className="text-xs flex items-center gap-1.5 px-3 py-1 rounded-lg border border-slate-800 bg-slate-950 font-medium">
            {saveStatus === 'saving' && (
              <span className="flex items-center gap-1 text-slate-400">
                <Loader2 className="w-3 h-3 animate-spin text-blue-400" /> Saving...
              </span>
            )}
            {saveStatus === 'saved' && (
              <span className="flex items-center gap-1 text-emerald-400 font-semibold">
                <CheckCircle className="w-3.5 h-3.5" /> Saved ✓
              </span>
            )}
            {saveStatus === 'unsaved' && (
              <span className="flex items-center gap-1.5 text-amber-400">
                <span className="w-2 h-2 rounded-full bg-amber-400 animate-pulse" /> Unsaved
              </span>
            )}
            {saveStatus === 'error' && (
              <span className="flex items-center gap-1 text-rose-400 font-semibold animate-pulse">
                <AlertCircle className="w-3.5 h-3.5" /> Connection lost — retrying...
              </span>
            )}
          </div>

          {/* Admin Override */}
          <button
            onClick={() => setShowAdminExitModal(true)}
            className="p-1.5 rounded-lg border border-slate-800 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200 transition-colors"
            title="Invigilator Emergency Exit"
          >
            <KeyRound className="w-4 h-4" />
          </button>

          {/* Submit Exam Button */}
          <button
            onClick={() => setShowSubmitModal(true)}
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 font-semibold text-xs text-white transition-all shadow-md shadow-blue-500/20 cursor-pointer"
          >
            <Send className="w-3.5 h-3.5" />
            <span>Submit Exam</span>
          </button>
        </div>
      </header>

      {/* Security Alerts Banner */}
      {(displayAlert || processAlert || lockdownAlert) && (
        <div className="bg-rose-600 text-white px-4 py-2.5 text-xs font-semibold flex items-center justify-between shadow-lg">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 flex-shrink-0 animate-bounce" />
            <span>{displayAlert || processAlert || lockdownAlert}</span>
          </div>
          <span className="uppercase text-[10px] tracking-widest bg-rose-800 px-2.5 py-1 rounded font-bold">
            Enforcement Active
          </span>
        </div>
      )}

      {/* Main Split Layout */}
      <div className="flex-1 flex min-h-0">
        {/* Question Navigation Sidebar */}
        <aside className="w-14 border-r border-slate-800 bg-slate-950 flex flex-col items-center py-3 gap-2 flex-shrink-0">
          {exam.questions.map((q, idx) => (
            <button
              key={q.id}
              onClick={() => handleSelectQuestion(idx)}
              className={`w-9 h-9 rounded-xl font-mono text-xs font-bold transition-all cursor-pointer ${
                idx === currentQIndex
                  ? 'bg-blue-600 text-white shadow-md shadow-blue-500/20'
                  : 'bg-slate-900 border border-slate-800 text-slate-400 hover:border-slate-700 hover:text-slate-200'
              }`}
            >
              Q{idx + 1}
            </button>
          ))}
        </aside>

        {/* Left Pane: Question Statement & Samples */}
        <section className="w-1/2 border-r border-slate-800 flex flex-col bg-slate-900/40 min-h-0">
          {currentQuestion ? (
            <div className="flex-1 overflow-y-auto p-6 space-y-6">
              <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded bg-blue-500/10 text-blue-400 border border-blue-500/20">
                    Question {currentQIndex + 1} of {exam.questions.length}
                  </span>
                  <span className="text-xs font-mono text-slate-400">
                    Marks: {currentQuestion.marks} | Limit: {currentQuestion.time_limit_ms}ms
                  </span>
                </div>
                <h2 className="text-xl font-bold tracking-tight text-slate-100">{currentQuestion.title}</h2>
              </div>

              {/* Statement */}
              <div className="prose prose-invert text-sm text-slate-300 leading-relaxed whitespace-pre-wrap">
                {currentQuestion.statement}
              </div>

              {/* Input / Output Formats */}
              {currentQuestion.input_format && (
                <div className="p-4 rounded-xl bg-slate-950/60 border border-slate-800">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Input Format</h4>
                  <p className="text-xs text-slate-300 whitespace-pre-wrap">{currentQuestion.input_format}</p>
                </div>
              )}

              {currentQuestion.output_format && (
                <div className="p-4 rounded-xl bg-slate-950/60 border border-slate-800">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Output Format</h4>
                  <p className="text-xs text-slate-300 whitespace-pre-wrap">{currentQuestion.output_format}</p>
                </div>
              )}

              {currentQuestion.constraints && (
                <div className="p-4 rounded-xl bg-slate-950/60 border border-slate-800">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Constraints</h4>
                  <p className="text-xs font-mono text-slate-300 whitespace-pre-wrap">{currentQuestion.constraints}</p>
                </div>
              )}

              {/* Samples */}
              {currentQuestion.sample_test_cases && currentQuestion.sample_test_cases.length > 0 && (
                <div className="space-y-4">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400">Sample Test Cases</h4>
                  {currentQuestion.sample_test_cases.map((sample, sIdx) => (
                    <div key={sample.id || sIdx} className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                      <div className="text-xs font-mono font-semibold text-slate-400">Sample {sIdx + 1}</div>
                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <span className="text-[11px] font-semibold text-slate-500 uppercase">Input</span>
                          <pre className="mt-1 p-2 rounded bg-slate-900 border border-slate-800/80 text-xs font-mono text-slate-200 overflow-x-auto">
                            {sample.input_data}
                          </pre>
                        </div>
                        <div>
                          <span className="text-[11px] font-semibold text-slate-500 uppercase">Expected Output</span>
                          <pre className="mt-1 p-2 rounded bg-slate-900 border border-slate-800/80 text-xs font-mono text-slate-200 overflow-x-auto">
                            {sample.expected_output}
                          </pre>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="flex-1 flex items-center justify-center p-8 text-slate-500">
              No question selected.
            </div>
          )}
        </section>

        {/* Right Pane: Monaco Editor & Execution Console */}
        <section className="w-1/2 flex flex-col min-h-0 bg-slate-950">
          {/* Editor Sub-Header */}
          <div className="h-11 border-b border-slate-800 bg-slate-900/60 flex items-center justify-between px-4">
            <div className="flex items-center gap-3">
              <Code2 className="w-4 h-4 text-blue-400" />
              <select
                value={language}
                onChange={e => {
                  const newLang = e.target.value;
                  setLanguage(newLang);
                  if (currentQuestion) {
                    loadQuestionDraft(currentQuestion.id, newLang);
                  }
                }}
                className="bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1 text-xs text-slate-200 focus:outline-none focus:border-blue-500 font-mono"
              >
                <option value="python3">Python (3.x)</option>
                <option value="cpp17">C++ (17)</option>
                <option value="java">Java (17)</option>
                <option value="c">C (GCC)</option>
                <option value="javascript">JavaScript (Node.js)</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => {
                  if (currentQuestion && confirm('Reset code to starter template?')) {
                    handleEditorChange(DEFAULT_TEMPLATES[language] || '');
                  }
                }}
                className="flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-800 hover:bg-slate-800 text-[11px] text-slate-400 hover:text-slate-200 transition-colors"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Reset</span>
              </button>
            </div>
          </div>

          {/* Monaco Editor Canvas */}
          <div className="flex-1 min-h-0 relative">
            <MonacoEditor
              height="100%"
              theme="vs-dark"
              language={
                language === 'python3'
                  ? 'python'
                  : language.startsWith('cpp')
                  ? 'cpp'
                  : language === 'javascript'
                  ? 'javascript'
                  : language === 'c'
                  ? 'c'
                  : 'java'
              }
              value={currentCode}
              onChange={handleEditorChange}
              options={{
                fontSize: 13,
                fontFamily: 'JetBrains Mono, Menlo, Monaco, Courier New, monospace',
                minimap: { enabled: false },
                scrollBeyondLastLine: false,
                automaticLayout: true,
                tabSize: 4,
                lineNumbers: 'on',
                folding: true,
                padding: { top: 12, bottom: 12 },
              }}
            />
          </div>

          {/* Bottom Execution & Output Console */}
          <div className="h-64 border-t border-slate-800 flex flex-col bg-slate-900/90">
            {/* Console Tabs & Actions */}
            <div className="h-10 border-b border-slate-800 flex items-center justify-between px-3 bg-slate-950">
              <div className="flex items-center gap-1">
                <button
                  onClick={() => setOutputTab('console')}
                  className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                    outputTab === 'console'
                      ? 'bg-slate-800 text-blue-400'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <Terminal className="w-3.5 h-3.5" />
                  <span>Execution Output</span>
                </button>

                <button
                  onClick={() => setOutputTab('tests')}
                  className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                    outputTab === 'tests'
                      ? 'bg-slate-800 text-blue-400'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <CheckCircle className="w-3.5 h-3.5" />
                  <span>Test Results</span>
                </button>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={handleRunCode}
                  disabled={isRunning}
                  className="flex items-center gap-1.5 px-3 py-1 rounded-xl border border-slate-700 bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200 transition-colors cursor-pointer disabled:opacity-50"
                >
                  {isRunning ? <Loader2 className="w-3 h-3 animate-spin" /> : <Play className="w-3 h-3 text-emerald-400" />}
                  <span>Run Code</span>
                </button>

                <button
                  onClick={handleSubmitCode}
                  disabled={isSubmitting}
                  className="flex items-center gap-1.5 px-3 py-1 rounded-xl bg-blue-600 hover:bg-blue-500 text-xs font-semibold text-white transition-colors cursor-pointer disabled:opacity-50"
                >
                  {isSubmitting ? <Loader2 className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3" />}
                  <span>Submit Solution</span>
                </button>
              </div>
            </div>

            {/* Tab Contents */}
            <div className="flex-1 overflow-y-auto p-3 font-mono text-xs text-slate-300">
              {outputTab === 'console' ? (
                <div className="h-full flex flex-col">
                  {/* Custom Stdin Input */}
                  <div className="mb-2">
                    <label className="text-[10px] uppercase font-bold text-slate-500 tracking-wider">Custom Stdin</label>
                    <textarea
                      value={customInput}
                      onChange={e => setCustomInput(e.target.value)}
                      placeholder="Optional standard input passed to your program..."
                      rows={2}
                      className="w-full mt-1 bg-slate-950 border border-slate-800 rounded p-2 text-xs font-mono text-slate-200 focus:outline-none focus:border-blue-500 resize-none"
                    />
                  </div>
                  {/* Console Log */}
                  <pre className="flex-1 bg-slate-950 p-2.5 rounded border border-slate-800/80 overflow-y-auto whitespace-pre-wrap">
                    {consoleOutput || 'Ready. Click "Run Code" to compile and execute your solution.'}
                  </pre>
                </div>
              ) : (
                <div className="space-y-3">
                  {isSubmitting ? (
                    liveProgress && liveProgress.test_case_results && liveProgress.test_case_results.length > 0 ? (
                      <div className="space-y-3">
                        <div className="flex items-center justify-between pb-2 border-b border-slate-800">
                          <div className="flex items-center gap-2">
                            <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
                            <span className="text-xs font-semibold text-slate-200">Evaluating Test Cases (Live Judge)...</span>
                          </div>
                          <span className="text-xs font-semibold text-blue-400">
                            {liveProgress.passed_test_cases ?? liveProgress.test_case_results.filter((tc: any) => tc.verdict === 'accepted' || tc.status === 'accepted').length} / {liveProgress.total_test_cases || liveProgress.test_case_results.length} Test Cases Passed
                          </span>
                        </div>
                        <div className="space-y-2">
                          {liveProgress.test_case_results.map((tc: any, tcIdx: number) => {
                            const isFinished = tc.status !== 'running' && tc.status !== 'pending' && tc.verdict !== 'running' && tc.verdict !== 'pending';
                            const isPassed = tc.verdict === 'accepted' || tc.status === 'accepted';
                            const isWaiting = tc.status === 'pending' || tc.verdict === 'pending';

                            return (
                              <div
                                key={tc.id || tc.test_case_order || tcIdx}
                                className={`flex items-center justify-between p-2.5 rounded border text-xs transition-all duration-200 ${
                                  !isFinished
                                    ? 'bg-slate-900/60 border-slate-800 text-slate-400'
                                    : isPassed
                                    ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                                    : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                                }`}
                              >
                                <div className="flex items-center gap-2">
                                  {!isFinished ? (
                                    isWaiting ? (
                                      <span className="text-slate-500">○</span>
                                    ) : (
                                      <Loader2 className="w-3.5 h-3.5 animate-spin text-blue-400" />
                                    )
                                  ) : isPassed ? (
                                    <CheckCircle className="w-4 h-4 text-emerald-400" />
                                  ) : (
                                    <XCircle className="w-4 h-4 text-rose-500" />
                                  )}
                                  <span className="font-medium text-slate-200">Test Case {tc.test_case_order || tcIdx + 1}</span>
                                  <span className="text-slate-600">—</span>
                                  <span className={
                                    !isFinished
                                      ? (isWaiting ? 'text-slate-500' : 'text-blue-400 animate-pulse font-medium')
                                      : isPassed
                                      ? 'text-emerald-400 font-semibold'
                                      : 'text-rose-400 font-semibold'
                                  }>
                                    {!isFinished ? (isWaiting ? 'Waiting' : 'Testing...') : isPassed ? 'Passed' : 'Failed'}
                                  </span>
                                </div>
                                {isFinished && tc.time_ms !== null && tc.time_ms !== undefined && (
                                  <span className="text-slate-400 font-mono text-[11px]">{tc.time_ms}ms</span>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    ) : (
                      <div className="p-6 text-center space-y-3">
                        <Loader2 className="w-6 h-6 animate-spin text-blue-400 mx-auto" />
                        <div className="text-sm font-semibold text-slate-200">Evaluating Test Cases...</div>
                        <p className="text-xs text-slate-400">Judging solution in isolated sandbox container.</p>
                      </div>
                    )
                  ) : runResult ? (
                    <div>
                      <div className="flex items-center justify-between mb-3">
                        <span
                          className={`text-xs font-bold px-2.5 py-1 rounded-full ${
                            runResult.verdict === 'accepted'
                              ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                              : 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
                          }`}
                        >
                          Verdict: {runResult.verdict.toUpperCase().replace(/_/g, ' ')}
                        </span>
                        {runResult.test_case_results && (
                          <span className="text-xs font-semibold text-slate-300">
                            {runResult.test_case_results.filter((tc: any) => tc.passed || tc.verdict === 'accepted' || tc.status === 'accepted').length} / {runResult.test_case_results.length} Test Cases Passed
                          </span>
                        )}
                        <span className="text-slate-400 text-xs">Score: {runResult.score} Marks</span>
                      </div>

                      {runResult.test_case_results && (
                        <div className="space-y-2">
                          {runResult.test_case_results.map((tc: any, tcIdx: number) => {
                            const isPassed = tc.passed || tc.verdict === 'accepted' || tc.status === 'accepted';
                            const runtime = tc.runtime_ms ?? tc.time_ms ?? 0;
                            return (
                              <div
                                key={tc.id || tc.test_case_order || tcIdx}
                                className={`flex items-center justify-between p-2.5 rounded border text-xs ${
                                  isPassed
                                    ? 'bg-emerald-500/5 border-emerald-500/20'
                                    : 'bg-rose-500/5 border-rose-500/20'
                                }`}
                              >
                                <div className="flex items-center gap-2">
                                  {isPassed ? (
                                    <CheckCircle className="w-4 h-4 text-emerald-400" />
                                  ) : (
                                    <XCircle className="w-4 h-4 text-rose-500" />
                                  )}
                                  <span className="font-medium text-slate-200">Test Case {tc.test_case_order || tcIdx + 1}</span>
                                  <span className="text-slate-500">—</span>
                                  <span className={isPassed ? 'text-emerald-400 font-semibold' : 'text-rose-400 font-semibold'}>
                                    {isPassed ? 'Passed' : 'Failed'}
                                  </span>
                                </div>
                                <span className="text-slate-400 font-mono text-[11px]">{runtime}ms</span>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="p-4 text-center text-slate-500">
                      No submission results yet. Click "Submit Solution" to grade your code.
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </section>
      </div>

      {/* Submit Confirmation Modal */}
      {showSubmitModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
          <div className="max-w-md w-full bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-2xl">
            <h3 className="text-lg font-bold text-slate-100 mb-2">Confirm Final Submission</h3>
            <p className="text-xs text-slate-400 mb-6 leading-relaxed">
              Are you sure you want to end and submit your examination? All your autosaved code solutions across all questions will be recorded and graded. You cannot re-enter once submitted.
            </p>
            <div className="flex items-center justify-end gap-3">
              <button
                onClick={() => setShowSubmitModal(false)}
                className="px-4 py-2 rounded-xl border border-slate-700 hover:bg-slate-800 text-xs font-semibold text-slate-300 transition-colors"
              >
                Return to Exam
              </button>
              <button
                onClick={handleCompleteExam}
                className="px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-xs font-bold text-white transition-all shadow-lg shadow-blue-500/25"
              >
                Yes, Submit Final Exam
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Invigilator Emergency Exit Modal (Backend-Verified) */}
      {showAdminExitModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 backdrop-blur-sm p-4">
          <div className="max-w-md w-full bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-2xl">
            <div className="flex items-center gap-3 mb-4">
              <div className="p-2.5 bg-rose-500/10 border border-rose-500/20 rounded-xl text-rose-400">
                <KeyRound className="w-6 h-6" />
              </div>
              <div>
                <h3 className="text-lg font-bold text-slate-100">Proctor / Invigilator Override</h3>
                <p className="text-xs text-slate-400">Institutional Proctor Verification Required</p>
              </div>
            </div>

            {proctorError && (
              <div className="mb-4 p-2.5 rounded bg-rose-500/10 border border-rose-500/20 text-xs text-rose-400">
                {proctorError}
              </div>
            )}

            <div className="space-y-3 mb-6">
              <div>
                <label className="block text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                  Proctor Email
                </label>
                <input
                  type="email"
                  value={proctorEmail}
                  onChange={e => setProctorEmail(e.target.value)}
                  placeholder="proctor@institution.edu"
                  className="w-full bg-slate-950 border border-slate-800 rounded-xl px-4 py-2 text-sm text-slate-100 focus:outline-none focus:border-rose-500"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                  Proctor Password
                </label>
                <input
                  type="password"
                  value={proctorPassword}
                  onChange={e => setProctorPassword(e.target.value)}
                  placeholder="Enter proctor password..."
                  className="w-full bg-slate-950 border border-slate-800 rounded-xl px-4 py-2 text-sm text-slate-100 focus:outline-none focus:border-rose-500"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                  Reason for Emergency Exit
                </label>
                <input
                  type="text"
                  value={proctorReason}
                  onChange={e => setProctorReason(e.target.value)}
                  placeholder="e.g. Student medical emergency or authorized withdrawal"
                  className="w-full bg-slate-950 border border-slate-800 rounded-xl px-4 py-2 text-sm text-slate-100 focus:outline-none focus:border-rose-500"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-3">
              <button
                onClick={() => {
                  setShowAdminExitModal(false);
                  setProctorEmail('');
                  setProctorPassword('');
                  setProctorReason('');
                  setProctorError('');
                }}
                disabled={isVerifyingProctor}
                className="px-4 py-2 rounded-xl border border-slate-700 text-xs font-semibold text-slate-300 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={handleAdminExit}
                disabled={isVerifyingProctor}
                className="px-5 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-bold text-white shadow-lg shadow-rose-600/25 disabled:opacity-50 flex items-center gap-2"
              >
                {isVerifyingProctor ? 'Verifying...' : 'Authorize Exit'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
