"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Code2, Loader2, Monitor, Play, RefreshCw, Save, AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import toast from "react-hot-toast";
import { vscodeAuthorApi } from "@/lib/api";
import DjangoLivePreviewPanel from "@/components/DjangoLivePreviewPanel";

type WorkspaceStatus = "initializing" | "ready" | "error";

export default function FacultyVSCodeAuthorPage() {
  const params = useParams<{ paperId: string; questionId: string }>();
  const router = useRouter();
  const paperId = params?.paperId;
  const questionId = Number(params?.questionId);

  const [status, setStatus] = useState<WorkspaceStatus>("initializing");
  const [statusMessage, setStatusMessage] = useState("Starting full VS Code authoring workspace...");
  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const [iframeUrl, setIframeUrl] = useState<string | null>(null);
  const [showPreview, setShowPreview] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResults, setTestResults] = useState<{ total: number; passed: number; results: Array<{ id: number; name: string; passed: boolean; output: string }>; message?: string } | null>(null);
  const [lastSynced, setLastSynced] = useState<string | null>(null);

  const pollRef = useRef<NodeJS.Timeout | null>(null);
  const mountedRef = useRef(true);

  const clearPoll = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  const launch = useCallback(async () => {
    if (!questionId || Number.isNaN(questionId)) return;
    clearPoll();
    setStatus("initializing");
    setStatusMessage("Spinning up full VS Code authoring container...");
    setIframeUrl(null);

    try {
      const res = await vscodeAuthorApi.start(questionId);
      const data = res.data;
      if (data.status === "running" && data.session_token) {
        if (!mountedRef.current) return;
        setSessionToken(data.session_token);
        setIframeUrl(vscodeAuthorApi.getWorkspaceUrl(data.session_token, data.connection_token));
        setStatus("ready");
        setStatusMessage("Connected");
        return;
      }

      pollRef.current = setInterval(async () => {
        try {
          const sRes = await vscodeAuthorApi.status(questionId);
          const sData = sRes.data;
          if (!mountedRef.current) return;
          if (sData.status === "running" && sData.session_token) {
            clearPoll();
            setSessionToken(sData.session_token);
            setIframeUrl(vscodeAuthorApi.getWorkspaceUrl(sData.session_token, sData.connection_token));
            setStatus("ready");
            setStatusMessage("Connected");
          } else if (sData.status === "failed") {
            clearPoll();
            setStatus("error");
            setStatusMessage("VS Code container failed to start.");
          }
        } catch {}
      }, 1500);
    } catch (err: any) {
      if (!mountedRef.current) return;
      setStatus("error");
      setStatusMessage(err?.response?.data?.detail || "Failed to start faculty VS Code workspace.");
    }
  }, [questionId, clearPoll]);

  useEffect(() => {
    mountedRef.current = true;
    launch();
    return () => {
      mountedRef.current = false;
      clearPoll();
    };
  }, [launch, clearPoll]);

  const handleSaveToPaper = async () => {
    if (!questionId) return;
    setSyncing(true);
    try {
      const res = await vscodeAuthorApi.sync(questionId);
      const count = res.data?.file_count ?? 0;
      setLastSynced(new Date().toLocaleTimeString());
      toast.success(`Saved ${count} file(s) to question paper!`);
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || "Failed to sync files to paper.");
    } finally {
      setSyncing(false);
    }
  };

  const handleRunTests = async () => {
    if (!questionId) return;
    setTesting(true);
    try {
      const res = await vscodeAuthorApi.runTests(questionId);
      setTestResults(res.data);
      if (res.data?.total === 0) {
        toast("No test cases defined for this question yet.");
      } else if (res.data?.passed === res.data?.total) {
        toast.success(`All ${res.data.passed}/${res.data.total} test cases passed!`);
      } else {
        toast.error(`${res.data?.passed ?? 0}/${res.data?.total ?? 0} test cases passed.`);
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || "Failed to run tests.");
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="h-[calc(100vh-4.5rem)] flex flex-col bg-[#0a0e1a] text-slate-100 overflow-hidden rounded-xl border border-[#1e2d47]">
      {/* Top Bar */}
      <header className="h-14 border-b border-[#1e2d47] bg-[#0c1322] flex items-center justify-between px-4 gap-3 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => router.push(paperId ? `/admin/papers/${paperId}` : "/admin/papers")}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-300 dark:border-[#1e2d47] bg-white dark:bg-[#0f1629] hover:bg-slate-50 dark:hover:bg-[#151f38] text-xs font-medium text-slate-800 dark:text-slate-200 cursor-pointer"
          >
            <ArrowLeft className="w-3.5 h-3.5" /> Back to Paper
          </button>
          <span className="flex items-center gap-1.5 text-xs font-semibold text-blue-400 bg-blue-500/10 border border-blue-500/30 px-2.5 py-1 rounded-lg">
            <Code2 className="w-3.5 h-3.5" /> Faculty VS Code (Full)
          </span>
          <span className="text-xs text-slate-400 hidden sm:inline">
            Question #{questionId}
          </span>
          <span className={`text-xs flex items-center gap-1.5 ${status === "ready" ? "text-emerald-400" : status === "error" ? "text-rose-400" : "text-amber-400"}`}>
            <span className={`w-2 h-2 rounded-full ${status === "ready" ? "bg-emerald-400" : status === "error" ? "bg-rose-400" : "bg-amber-400 animate-pulse"}`} />
            {status === "ready" ? "Ready" : status === "error" ? "Error" : "Starting..."}
          </span>
          {lastSynced && (
            <span className="text-[11px] text-slate-500 hidden md:inline">Saved {lastSynced}</span>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setShowPreview((p) => !p)}
            disabled={status !== "ready"}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl border text-xs font-semibold cursor-pointer disabled:opacity-50 ${
              showPreview
                ? "bg-blue-600/15 border-blue-500/40 text-blue-700 dark:text-blue-300"
                : "bg-white dark:bg-[#0f1629] border-slate-300 dark:border-[#1e2d47] text-slate-800 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-[#151f38]"
            }`}
          >
            <Monitor className="w-3.5 h-3.5" /> Preview
          </button>
          <button
            type="button"
            onClick={launch}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-300 dark:border-[#1e2d47] bg-white dark:bg-[#0f1629] hover:bg-slate-50 dark:hover:bg-[#151f38] text-xs font-medium text-slate-800 dark:text-slate-300 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Restart
          </button>
          <button
            type="button"
            onClick={handleRunTests}
            disabled={testing || status !== "ready"}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            {testing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
            Run Tests
          </button>
          <button
            type="button"
            onClick={handleSaveToPaper}
            disabled={syncing || status !== "ready"}
            className="flex items-center gap-1.5 px-4 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
          >
            {syncing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
            Save to Paper
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="flex flex-1 min-h-0">
        <div className="flex-1 relative min-w-0 bg-[#1e1e1e]">
          {status === "initializing" && (
            <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-[#0a0f1d] text-center px-6">
              <Loader2 className="w-8 h-8 animate-spin text-blue-400 mb-3" />
              <p className="text-sm font-semibold text-slate-200">{statusMessage}</p>
              <p className="text-xs text-slate-500 mt-1">Full VS Code features enabled for faculty authoring.</p>
            </div>
          )}
          {status === "error" && (
            <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-[#0a0f1d] text-center px-6">
              <AlertTriangle className="w-8 h-8 text-rose-400 mb-3" />
              <p className="text-sm font-semibold text-rose-200 mb-1">Workspace Launch Failed</p>
              <p className="text-xs text-slate-400 mb-4">{statusMessage}</p>
              <button
                type="button"
                onClick={launch}
                className="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-xl text-xs font-semibold cursor-pointer"
              >
                Retry Launch
              </button>
            </div>
          )}
          {iframeUrl && (
            <iframe
              src={iframeUrl}
              title="Faculty VS Code Workspace"
              className="w-full h-full border-0 absolute inset-0"
              allow="clipboard-read; clipboard-write; fullscreen"
            />
          )}
        </div>

        {showPreview && sessionToken && (
          <div className="w-[42%] min-w-[340px] flex flex-col">
            <DjangoLivePreviewPanel baseUrl={vscodeAuthorApi.getPreviewUrl(sessionToken)} allowOpenInNewTab />
          </div>
        )}
      </div>

      {/* Test Results Strip */}
      {testResults && (
        <div className="border-t border-[#1e2d47] bg-[#0c1322] px-4 py-3 max-h-48 overflow-y-auto shrink-0">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold text-slate-200">
              Test Results: {testResults.passed}/{testResults.total} Passed
            </span>
            <button
              type="button"
              onClick={() => setTestResults(null)}
              className="text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
            >
              Close
            </button>
          </div>
          {testResults.results.length === 0 ? (
            <p className="text-xs text-slate-400">{testResults.message || "No test cases defined."}</p>
          ) : (
            <div className="space-y-1.5">
              {testResults.results.map((r) => (
                <div key={r.id} className="flex items-start gap-2 text-xs bg-[#0f1629] border border-[#1e2d47] rounded-lg px-3 py-2">
                  {r.passed ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                  ) : (
                    <XCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
                  )}
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-200">{r.name}</p>
                    <pre className="text-[11px] text-slate-400 whitespace-pre-wrap mt-0.5">{r.output}</pre>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
