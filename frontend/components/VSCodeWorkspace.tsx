"use client";

import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import {
  Code2,
  RefreshCw,
  Terminal,
  ExternalLink,
  CheckCircle2,
  AlertTriangle,
  Loader2,
  FileCode2,
  Maximize2,
} from "lucide-react";
import { vscodeApi } from "@/lib/api";

export interface VSCodeWorkspaceHandle {
  /** Fetch the latest files from the VS Code container workspace */
  syncFiles: () => Promise<Record<string, string>>;
  /** Stop and clean up the VS Code container */
  stop: () => Promise<void>;
}

interface VSCodeWorkspaceProps {
  questionId: number;
  initialFiles?: Record<string, string>;
  onFilesUpdate?: (files: Record<string, string>) => void;
  className?: string;
}

type WorkspaceStatus = "initializing" | "polling" | "ready" | "syncing" | "error" | "stopped";

export const VSCodeWorkspace = forwardRef<VSCodeWorkspaceHandle, VSCodeWorkspaceProps>(
  ({ questionId, initialFiles, onFilesUpdate, className = "" }, ref) => {
    const [status, setStatus] = useState<WorkspaceStatus>("initializing");
    const [statusMessage, setStatusMessage] = useState<string>("Initializing VS Code workspace…");
    const [assignedPort, setAssignedPort] = useState<number | null>(null);
    const [sessionToken, setSessionToken] = useState<string | null>(null);
    const [iframeUrl, setIframeUrl] = useState<string | null>(null);
    const [lastSyncTime, setLastSyncTime] = useState<Date | null>(null);
    const [fileCount, setFileCount] = useState<number>(0);

    const iframeRef = useRef<HTMLIFrameElement | null>(null);
    const pollIntervalRef = useRef<NodeJS.Timeout | null>(null);
    const autoSyncIntervalRef = useRef<NodeJS.Timeout | null>(null);
    const isMountedRef = useRef<boolean>(true);
    const initialFilesRef = useRef(initialFiles);
    initialFilesRef.current = initialFiles;
    const launchedQuestionRef = useRef<number | null>(null);

    const clearTimers = useCallback(() => {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
        pollIntervalRef.current = null;
      }
      if (autoSyncIntervalRef.current) {
        clearInterval(autoSyncIntervalRef.current);
        autoSyncIntervalRef.current = null;
      }
    }, []);

    // ─── Fetch latest files from container ──────────────────────────────────
    const fetchLatestFiles = useCallback(async (): Promise<Record<string, string>> => {
      try {
        const res = await vscodeApi.files(questionId);
        const files = res.data?.files || {};
        const count = res.data?.count || Object.keys(files).length;
        if (isMountedRef.current) {
          setFileCount(count);
          setLastSyncTime(new Date());
          if (onFilesUpdate) {
            onFilesUpdate(files);
          }
        }
        return files;
      } catch (err) {
        console.warn("Failed to fetch VS Code workspace files:", err);
        return {};
      }
    }, [questionId, onFilesUpdate]);

    // ─── Imperative Handle for parent component ──────────────────────────────
    useImperativeHandle(
      ref,
      () => ({
        syncFiles: async () => {
          setStatus("syncing");
          try {
            const files = await fetchLatestFiles();
            if (isMountedRef.current) setStatus("ready");
            return files;
          } catch (err) {
            if (isMountedRef.current) setStatus("ready");
            return {};
          }
        },
        stop: async () => {
          clearTimers();
          try {
            await vscodeApi.stop(questionId);
          } catch (err) {
            console.warn("Error stopping VS Code container:", err);
          }
          if (isMountedRef.current) {
            setStatus("stopped");
            setIframeUrl(null);
          }
        },
      }),
      [fetchLatestFiles, clearTimers, questionId]
    );

    // ─── Poll status until container is ready ────────────────────────────────
    const startPollingStatus = useCallback(() => {
      let attempts = 0;
      const maxAttempts = 40; // 40 * 1.5s = 60s max wait

      pollIntervalRef.current = setInterval(async () => {
        if (!isMountedRef.current) return;
        attempts++;

        try {
          const res = await vscodeApi.status(questionId);
          const data = res.data;

          if (data.status === "running" && data.session_token) {
            clearTimers();
            if (!isMountedRef.current) return;

            setAssignedPort(data.port || null);
            setSessionToken(data.session_token);
            const targetUrl = vscodeApi.getWorkspaceUrl(data.session_token, data.connection_token);
            setIframeUrl(targetUrl);
            setStatus("ready");
            setStatusMessage("Connected to VS Code workspace");

            // Initial file sync after startup
            setTimeout(() => {
              if (isMountedRef.current) {
                fetchLatestFiles();
              }
            }, 2000);

            // Start periodic auto-sync every 20s
            autoSyncIntervalRef.current = setInterval(() => {
              if (isMountedRef.current) {
                fetchLatestFiles();
              }
            }, 20000);

            return;
          }

          if (data.status === "failed") {
            clearTimers();
            if (!isMountedRef.current) return;
            setStatus("error");
            setStatusMessage(data.message || "Failed to launch VS Code workspace container.");
            return;
          }

          if (attempts >= maxAttempts) {
            clearTimers();
            if (!isMountedRef.current) return;
            setStatus("error");
            setStatusMessage("Workspace startup timed out. Click Restart to try again.");
            return;
          }

          setStatus("polling");
          setStatusMessage(
            attempts < 5
              ? "Preparing container environment…"
              : attempts < 15
              ? "Starting OpenVSCode Server…"
              : "Waiting for editor readiness…"
          );
        } catch (err: any) {
          console.warn("VS Code polling error:", err);
          if (attempts >= maxAttempts) {
            clearTimers();
            if (!isMountedRef.current) return;
            setStatus("error");
            setStatusMessage("Failed to connect to workspace service.");
          }
        }
      }, 1500);
    }, [clearTimers, fetchLatestFiles, questionId]);

    // ─── Start container ─────────────────────────────────────────────────────
    const launchWorkspace = useCallback(async () => {
      clearTimers();
      setStatus("initializing");
      setStatusMessage("Spinning up isolated VS Code container…");
      setIframeUrl(null);

      try {
        const res = await vscodeApi.start(questionId, initialFiles);
        const data = res.data;

        if (data.status === "running" && data.session_token) {
          setAssignedPort(data.port || null);
          setSessionToken(data.session_token);
          const targetUrl = vscodeApi.getWorkspaceUrl(data.session_token, data.connection_token);
          setIframeUrl(targetUrl);
          setStatus("ready");
          setStatusMessage("Connected to VS Code workspace");

          // Start auto-sync
          autoSyncIntervalRef.current = setInterval(() => {
            if (isMountedRef.current) {
              fetchLatestFiles();
            }
          }, 20000);
          return;
        }

        // Needs polling
        startPollingStatus();
      } catch (err: any) {
        console.error("Failed to start VS Code workspace:", err);
        if (isMountedRef.current) {
          setStatus("error");
          setStatusMessage(
            err.response?.data?.error ||
              err.message ||
              "Could not start VS Code container. Please try again."
          );
        }
      }
    }, [clearTimers, fetchLatestFiles, questionId, startPollingStatus]);

    // ─── Mount / Unmount lifecycle (launch once per questionId) ──────────────
    useEffect(() => {
      isMountedRef.current = true;
      if (launchedQuestionRef.current !== questionId) {
        launchedQuestionRef.current = questionId;
        launchWorkspace();
      }

      return () => {
        isMountedRef.current = false;
        clearTimers();
      };
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [questionId]);

    // ─── Manual Sync ─────────────────────────────────────────────────────────
    const handleManualSync = async () => {
      if (status !== "ready") return;
      setStatus("syncing");
      await fetchLatestFiles();
      if (isMountedRef.current) setStatus("ready");
    };

    // ─── Reload iframe ───────────────────────────────────────────────────────
    const handleReloadIframe = () => {
      if (iframeRef.current && iframeUrl) {
        iframeRef.current.src = iframeUrl;
      }
    };

    return (
      <div
        className={`flex flex-col h-full w-full bg-[#080d1a] border-l border-[#1e2d47] overflow-hidden select-none ${className}`}
        id="vscode-workspace-container"
      >
        {/* ── Header Toolbar ── */}
        <div className="h-10 bg-[#0d1424] border-b border-[#1e2d47] px-3 flex items-center justify-between text-xs shrink-0 gap-2">
          {/* Left info: Brand & Status */}
          <div className="flex items-center gap-2.5 min-w-0">
            {/* VS Code Brand Badge */}
            <div className="flex items-center gap-1.5 px-2 py-0.5 rounded bg-blue-500/10 border border-blue-500/30 text-blue-400 font-medium">
              <Code2 className="w-3.5 h-3.5 text-blue-400 shrink-0" />
              <span className="text-[11px] font-semibold tracking-wide">VS Code</span>
            </div>

            {/* Status indicator */}
            <div className="flex items-center gap-1.5 truncate">
              {status === "ready" && (
                <span className="inline-flex items-center gap-1.5 text-emerald-400 text-[11px]">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                  <span className="hidden sm:inline">Workspace Ready</span>
                </span>
              )}
              {status === "syncing" && (
                <span className="inline-flex items-center gap-1.5 text-sky-400 text-[11px]">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  <span className="hidden sm:inline">Syncing…</span>
                </span>
              )}
              {(status === "initializing" || status === "polling") && (
                <span className="inline-flex items-center gap-1.5 text-amber-400 text-[11px]">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  <span className="truncate">{statusMessage}</span>
                </span>
              )}
              {status === "error" && (
                <span className="inline-flex items-center gap-1.5 text-rose-400 text-[11px]">
                  <AlertTriangle className="w-3 h-3 text-rose-400 shrink-0" />
                  <span className="truncate">Connection Error</span>
                </span>
              )}
            </div>

            {/* Sync timestamp & files count */}
            {status === "ready" && lastSyncTime && (
              <span className="text-[10px] text-slate-500 hidden md:inline-block font-mono">
                • {fileCount} file{fileCount !== 1 ? "s" : ""} synced{" "}
                {lastSyncTime.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
              </span>
            )}
          </div>

          {/* Right actions */}
          <div className="flex items-center gap-1.5 shrink-0">
            {/* Sync now button */}
            {status === "ready" && (
              <button
                onClick={handleManualSync}
                className="px-2 py-1 bg-[#162035] hover:bg-[#1e2d47] text-slate-300 hover:text-white rounded text-[11px] font-medium flex items-center gap-1 transition-colors border border-[#2a3c5a] cursor-pointer"
                title="Sync all files from VS Code to your exam submission"
              >
                <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                <span>Save/Sync</span>
              </button>
            )}

            {/* Reload frame */}
            {status === "ready" && (
              <button
                onClick={handleReloadIframe}
                className="p-1 hover:bg-[#162035] text-slate-400 hover:text-slate-200 rounded transition-colors"
                title="Reload editor view"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            )}

            {/* Restart workspace */}
            <button
              onClick={launchWorkspace}
              disabled={status === "initializing" || status === "polling"}
              className="px-2 py-1 bg-[#162035] hover:bg-[#1e2d47] disabled:opacity-50 text-slate-300 hover:text-white rounded text-[11px] font-medium flex items-center gap-1 transition-colors border border-[#2a3c5a] cursor-pointer"
              title="Restart the VS Code container"
            >
              <RefreshCw className={`w-3 h-3 ${status === "polling" ? "animate-spin" : ""}`} />
              <span className="hidden sm:inline">Restart</span>
            </button>

            {/* Terminal hint */}
            <div
              className="hidden lg:flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800/60 border border-slate-700/50 text-[10px] text-slate-400 font-mono"
              title="Press Ctrl+` inside the editor or use menu: Terminal > New Terminal"
            >
              <Terminal className="w-2.5 h-2.5 text-slate-400" />
              <span>Ctrl+`</span>
            </div>
          </div>
        </div>

        {/* ── Main Editor Area ── */}
        <div className="flex-1 relative min-h-0 bg-[#1e1e1e]">
          {/* Loading Overlay */}
          {(status === "initializing" || status === "polling") && (
            <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-[#0a0f1d] px-6 text-center">
              {/* Pulsing VS Code Icon */}
              <div className="relative mb-6">
                <div className="w-16 h-16 rounded-2xl bg-blue-600/20 border border-blue-500/40 flex items-center justify-center animate-pulse shadow-lg shadow-blue-500/10">
                  <Code2 className="w-8 h-8 text-blue-400" />
                </div>
                <div className="absolute -bottom-1 -right-1 w-6 h-6 rounded-full bg-[#0a0f1d] flex items-center justify-center">
                  <Loader2 className="w-4 h-4 text-blue-400 animate-spin" />
                </div>
              </div>

              <h3 className="text-base font-semibold text-slate-100 mb-2">
                Starting VS Code Development Workspace
              </h3>
              <p className="text-xs text-slate-400 max-w-sm mb-4 leading-relaxed">
                {statusMessage}
              </p>

              {/* Progress Steps */}
              <div className="w-full max-w-xs space-y-2 bg-[#0e1629] border border-[#1e2d47] p-3 rounded-lg text-left text-xs">
                <div className="flex items-center gap-2 text-slate-300">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                  <span>Isolated sandbox container created</span>
                </div>
                <div className="flex items-center gap-2 text-slate-300">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                  <span>Exam files mounted at /workspace</span>
                </div>
                <div className="flex items-center gap-2 text-blue-300">
                  <Loader2 className="w-3.5 h-3.5 text-blue-400 animate-spin shrink-0" />
                  <span>Binding editor & terminal services…</span>
                </div>
              </div>

              <div className="mt-4 text-[11px] text-slate-500 flex items-center gap-1.5">
                <Terminal className="w-3 h-3" />
                <span>Integrated bash terminal, compilers & full file tree included</span>
              </div>
            </div>
          )}

          {/* Error State */}
          {status === "error" && (
            <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-[#0a0f1d] px-6 text-center">
              <div className="w-12 h-12 rounded-full bg-rose-500/15 border border-rose-500/30 flex items-center justify-center mb-4">
                <AlertTriangle className="w-6 h-6 text-rose-400" />
              </div>
              <h3 className="text-sm font-semibold text-rose-200 mb-1">
                Workspace Launch Failed
              </h3>
              <p className="text-xs text-slate-400 max-w-md mb-4">{statusMessage}</p>
              <button
                onClick={launchWorkspace}
                className="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-xs font-semibold flex items-center gap-2 transition-colors cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Retry Launch</span>
              </button>
            </div>
          )}

          {/* Stopped State */}
          {status === "stopped" && (
            <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-[#0a0f1d] px-6 text-center">
              <p className="text-xs text-slate-400 mb-3">Workspace container has been stopped.</p>
              <button
                onClick={launchWorkspace}
                className="px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded text-xs font-semibold cursor-pointer"
              >
                Restart Workspace
              </button>
            </div>
          )}

          {/* VS Code Iframe Embed */}
          {iframeUrl && (
            <iframe
              ref={iframeRef}
              src={iframeUrl}
              title="VS Code Workspace"
              className="w-full h-full border-0 absolute inset-0 bg-[#1e1e1e]"
              allow="clipboard-read; clipboard-write; fullscreen"
            />
          )}
        </div>
      </div>
    );
  }
);

VSCodeWorkspace.displayName = "VSCodeWorkspace";
export default VSCodeWorkspace;
