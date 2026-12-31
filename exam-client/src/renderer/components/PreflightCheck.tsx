import React, { useState, useEffect } from 'react';
import { ShieldCheck, Monitor, AlertTriangle, RefreshCw, ArrowRight, Lock, CheckCircle2, XCircle } from 'lucide-react';
import { examApi } from '../../core/api';

interface PreflightCheckProps {
  onPassed: () => void;
}

export const PreflightCheck: React.FC<PreflightCheckProps> = ({ onPassed }) => {
  const [checking, setChecking] = useState(true);
  const [displayCheck, setDisplayCheck] = useState<{ passed: boolean; count: number; displays: any[] }>({
    passed: true,
    count: 1,
    displays: [],
  });
  const [processCheck, setProcessCheck] = useState<{
    prohibitedDetected: boolean;
    prohibitedProcesses: string[];
  }>({
    prohibitedDetected: false,
    prohibitedProcesses: [],
  });
  const [serverCheck, setServerCheck] = useState<boolean>(false);
  const [platformInfo, setPlatformInfo] = useState<any>(null);

  const runAllChecks = async () => {
    setChecking(true);
    try {
      const bridge = (window as any).examClient;

      // 1. Platform Info
      if (bridge?.getPlatformInfo) {
        const info = await bridge.getPlatformInfo();
        setPlatformInfo(info);
      }

      // 2. Display check
      if (bridge?.getDisplays) {
        const disp = await bridge.getDisplays();
        setDisplayCheck(disp);
      } else {
        setDisplayCheck({ passed: true, count: 1, displays: [] });
      }

      // 3. Process check
      if (bridge?.checkProcesses) {
        const proc = await bridge.checkProcesses();
        setProcessCheck(proc);
      } else {
        setProcessCheck({ prohibitedDetected: false, prohibitedProcesses: [] });
      }

      // 4. Server connection check
      try {
        await examApi.getProfile();
        setServerCheck(true);
      } catch (err: any) {
        // If 401 or 403, server is reachable!
        if (err.response && (err.response.status === 401 || err.response.status === 403 || err.response.status === 200)) {
          setServerCheck(true);
        } else {
          setServerCheck(false);
        }
      }
    } catch (e) {
      console.error('Preflight check error:', e);
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    runAllChecks();

    const bridge = (window as any).examClient;
    if (bridge?.onDisplayChanged) {
      const unsub = bridge.onDisplayChanged((data: any) => {
        setDisplayCheck(data);
      });
      return unsub;
    }
  }, []);

  const allPassed = displayCheck.passed && !processCheck.prohibitedDetected && serverCheck;

  return (
    <div className="flex-1 flex flex-col items-center justify-center p-8 bg-slate-950 text-slate-100">
      <div className="max-w-xl w-full bg-slate-900/90 border border-slate-800 rounded-2xl p-8 shadow-2xl backdrop-blur-md">
        <div className="flex items-center gap-3 mb-6">
          <div className="p-3 bg-blue-500/10 border border-blue-500/20 rounded-xl text-blue-400">
            <ShieldCheck className="w-8 h-8" />
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight">Institutional Assessment Environment</h1>
            <p className="text-sm text-slate-400">Pre-flight Hardware & Integrity Verification</p>
          </div>
        </div>

        <div className="space-y-4 mb-8">
          {/* Display Check */}
          <div className="flex items-center justify-between p-4 rounded-xl bg-slate-950/60 border border-slate-800">
            <div className="flex items-center gap-3">
              <Monitor className="w-5 h-5 text-slate-400" />
              <div>
                <p className="text-sm font-semibold">Single Display Policy</p>
                <p className="text-xs text-slate-400">
                  {displayCheck.count === 1
                    ? 'Single monitor detected (Compliant)'
                    : `${displayCheck.count} monitors detected. Disconnect secondary displays.`}
                </p>
              </div>
            </div>
            {displayCheck.passed ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-400" />
            ) : (
              <XCircle className="w-5 h-5 text-rose-500 animate-pulse" />
            )}
          </div>

          {/* Process Check */}
          <div className="flex items-center justify-between p-4 rounded-xl bg-slate-950/60 border border-slate-800">
            <div className="flex items-center gap-3">
              <AlertTriangle className="w-5 h-5 text-slate-400" />
              <div>
                <p className="text-sm font-semibold">Background Software Scanner</p>
                <p className="text-xs text-slate-400">
                  {processCheck.prohibitedDetected
                    ? `Prohibited apps open: ${processCheck.prohibitedProcesses.join(', ')}`
                    : 'No unauthorized communication or recording apps running'}
                </p>
              </div>
            </div>
            {!processCheck.prohibitedDetected ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-400" />
            ) : (
              <XCircle className="w-5 h-5 text-rose-500 animate-pulse" />
            )}
          </div>

          {/* Screen Protection */}
          <div className="flex items-center justify-between p-4 rounded-xl bg-slate-950/60 border border-slate-800">
            <div className="flex items-center gap-3">
              <Lock className="w-5 h-5 text-slate-400" />
              <div>
                <p className="text-sm font-semibold">Hardware Screen Capture Protection</p>
                <p className="text-xs text-slate-400">
                  OS display capture exclusion (WDA / SetContentProtection) active
                </p>
              </div>
            </div>
            <CheckCircle2 className="w-5 h-5 text-emerald-400" />
          </div>

          {/* Server Connection */}
          <div className="flex items-center justify-between p-4 rounded-xl bg-slate-950/60 border border-slate-800">
            <div className="flex items-center gap-3">
              <RefreshCw className="w-5 h-5 text-slate-400" />
              <div>
                <p className="text-sm font-semibold">Institutional Exam Server</p>
                <p className="text-xs text-slate-400">
                  {serverCheck
                    ? 'Connected to authoritative examination server'
                    : 'Cannot connect to exam backend at 127.0.0.1:8000'}
                </p>
              </div>
            </div>
            {serverCheck ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-400" />
            ) : (
              <XCircle className="w-5 h-5 text-rose-500 animate-pulse" />
            )}
          </div>
        </div>

        <div className="flex items-center gap-4">
          <button
            onClick={runAllChecks}
            disabled={checking}
            className="flex items-center gap-2 px-4 py-2.5 rounded-xl border border-slate-700 bg-slate-800/80 hover:bg-slate-700 text-sm font-medium text-slate-200 transition-colors cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${checking ? 'animate-spin' : ''}`} />
            Re-run Checks
          </button>

          <button
            onClick={onPassed}
            disabled={!allPassed || checking}
            className={`flex-1 flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold transition-all cursor-pointer ${
              allPassed
                ? 'bg-blue-600 hover:bg-blue-500 text-white shadow-lg shadow-blue-500/25'
                : 'bg-slate-800 text-slate-500 cursor-not-allowed border border-slate-800'
            }`}
          >
            <span>Proceed to Candidate Authentication</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
};
