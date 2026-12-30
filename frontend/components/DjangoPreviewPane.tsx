"use client";

/**
 * DjangoPreviewPane — Phase 15 Stage 5
 *
 * Replaces the Stage 2 placeholder inside the three-pane Django workspace.
 *
 * State machine:
 *   idle → starting → running → stopping → idle
 *                  ↘ error
 *                  ↘ expired
 *
 * Security invariants (enforced):
 *   - The iframe src is always the Stage 4 authenticated proxy URL (token-only).
 *   - Container IP, Docker port, and internal addresses are never used by this component.
 *   - The browser never supplies destination host/port to the backend.
 *   - All preview access goes through /api/v1/preview/proxy/<token>/.
 *
 * Heartbeat:
 *   - POST /execution/preview/ping/ every HEARTBEAT_INTERVAL_MS while running.
 *   - Stops automatically when component unmounts or preview stops.
 *   - No duplicate timers.
 *
 * Lifecycle bindings:
 *   - Keyed by questionId. When the question changes the parent resets this
 *     component via the key prop, clearing all state automatically.
 *   - The parent is responsible for calling stopAndReset() on question change
 *     and exam submission (exposed via ref handle).
 */

import {
  useState,
  useEffect,
  useRef,
  useCallback,
  useImperativeHandle,
  forwardRef,
} from "react";
import {
  Monitor,
  Play,
  Square,
  RefreshCw,
  Loader2,
  AlertCircle,
  Clock,
  WifiOff,
  ShieldAlert,
  CheckCircle2,
  X,
} from "lucide-react";
import { previewApi } from "@/lib/api";

// ─── Constants ────────────────────────────────────────────────────────────────

/** How often to send a heartbeat ping (ms). Backend timeout is 120 s. */
const HEARTBEAT_INTERVAL_MS = 25_000;

/** How often to poll the status endpoint while the container is starting (ms). */
const POLL_INTERVAL_MS = 2_000;

/** Max time we wait for the container to reach RUNNING before giving up (ms). */
const START_TIMEOUT_MS = 90_000;

// ─── Types ────────────────────────────────────────────────────────────────────

type PreviewState =
  | "idle"
  | "starting"
  | "running"
  | "stopping"
  | "error"
  | "expired";

interface PreviewStateData {
  state: PreviewState;
  /** UUID token from the backend (used to build the proxy URL). */
  token: string | null;
  /** Human-readable message for the current state. */
  message: string;
  /** Seconds until preview expires (for running sessions). */
  secondsRemaining: number | null;
  /** Internal preview ID (not exposed in the iframe URL). */
  previewId: number | null;
}

export interface DjangoPreviewPaneHandle {
  /** Called by the parent when the exam is submitted or the question changes. */
  stopAndReset: () => Promise<void>;
}

interface DjangoPreviewPaneProps {
  /** The Django question ID this pane is bound to. */
  questionId: number;
  /** Current in-editor project files — sent on "Run Preview" click. */
  projectFiles: Record<string, string>;
  /** Called when the close (✕) button is clicked. */
  onClose: () => void;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

/**
 * Build the proxy iframe URL.
 * NEVER includes container IP or Docker port.
 * Always routes through the Stage 4 authenticated proxy.
 */
function buildProxyUrl(token: string): string {
  const baseProxyUrl = previewApi.getProxyUrl(token, "");
  if (typeof window !== "undefined") {
    let accessToken = localStorage.getItem("access_token");
    if (!accessToken) {
      try {
        const stored = localStorage.getItem("exam-portal-auth");
        if (stored) {
          const parsed = JSON.parse(stored);
          accessToken = parsed?.state?.accessToken;
        }
      } catch {}
    }
    if (accessToken) {
      try {
        document.cookie = `access_token=${accessToken}; path=/; SameSite=Lax`;
        document.cookie = `jwt_access_token=${accessToken}; path=/; SameSite=Lax`;
      } catch {}
      return `${baseProxyUrl}?auth=${encodeURIComponent(accessToken)}`;
    }
  }
  return baseProxyUrl;
}

/** Student-safe error message — never exposes Docker internals. */
function humanizeError(raw: string): string {
  if (!raw) return "An unexpected error occurred. Please try again.";
  const lower = raw.toLowerCase();
  if (lower.includes("migrations") || lower.includes("migrate"))
    return "Django migrations failed. Check your models.py for errors.";
  if (lower.includes("module") && lower.includes("not found"))
    return "A required Python module is missing. Check your requirements.";
  if (lower.includes("syntax"))
    return "Python syntax error detected. Check your code for typos.";
  if (lower.includes("timeout") || lower.includes("timed out"))
    return "Preview startup timed out. Your app may have an error preventing it from starting.";
  if (lower.includes("failed to start") || lower.includes("startup"))
    return "Django dev server failed to start. Check your settings.py and urls.py.";
  // Generic fallback — never leak internal paths, IPs, or stack traces
  return "Preview container failed to start. Please try again.";
}

function formatSeconds(s: number): string {
  const m = Math.floor(s / 60);
  const sec = s % 60;
  return `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

// ─── Component ────────────────────────────────────────────────────────────────

const DjangoPreviewPane = forwardRef<
  DjangoPreviewPaneHandle,
  DjangoPreviewPaneProps
>(function DjangoPreviewPane({ questionId, projectFiles, onClose }, ref) {
  const [ps, setPs] = useState<PreviewStateData>({
    state: "idle",
    token: null,
    message: "",
    secondsRemaining: null,
    previewId: null,
  });

  const [iframeLoaded, setIframeLoaded] = useState(false);
  const [iframeError, setIframeError] = useState(false);

  // Stage 6: File Sync / Live Reload state
  const [syncStatus, setSyncStatus] = useState<"idle" | "syncing" | "synced" | "error">("idle");
  const [syncError, setSyncError] = useState<string | null>(null);

  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const syncDebounceTimerRef = useRef<NodeJS.Timeout | null>(null);
  const lastSyncedFilesRef = useRef<Record<string, string>>({});
  const isSyncingRef = useRef(false);

  const heartbeatTimerRef = useRef<NodeJS.Timeout | null>(null);
  const pollTimerRef = useRef<NodeJS.Timeout | null>(null);
  const startTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const isMountedRef = useRef(true);

  // ── Cleanup ────────────────────────────────────────────────────────────────

  const clearAllTimers = useCallback(() => {
    if (heartbeatTimerRef.current) {
      clearInterval(heartbeatTimerRef.current);
      heartbeatTimerRef.current = null;
    }
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    if (startTimeoutRef.current) {
      clearTimeout(startTimeoutRef.current);
      startTimeoutRef.current = null;
    }
    if (syncDebounceTimerRef.current) {
      clearTimeout(syncDebounceTimerRef.current);
      syncDebounceTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      clearAllTimers();
    };
  }, [clearAllTimers]);

  // ── Heartbeat ──────────────────────────────────────────────────────────────

  const stopHeartbeat = useCallback(() => {
    if (heartbeatTimerRef.current) {
      clearInterval(heartbeatTimerRef.current);
      heartbeatTimerRef.current = null;
    }
  }, []);

  const startHeartbeat = useCallback(() => {
    if (heartbeatTimerRef.current) return; // Guard: no duplicates
    heartbeatTimerRef.current = setInterval(async () => {
      if (!isMountedRef.current) return;
      try {
        const res = await previewApi.ping(questionId);
        const data = res.data;
        if (
          data?.status === "expired" ||
          data?.status === "stopped" ||
          res.status === 410
        ) {
          stopHeartbeat();
          if (isMountedRef.current) {
            setPs({
              state: "expired",
              token: null,
              message: "Preview session expired.",
              secondsRemaining: null,
              previewId: null,
            });
          }
        } else if (data?.seconds_remaining != null && isMountedRef.current) {
          setPs((prev) => ({
            ...prev,
            secondsRemaining: data.seconds_remaining,
          }));
        }
      } catch (err: any) {
        const status = err?.response?.status;
        if (status === 410 || status === 404) {
          stopHeartbeat();
          if (isMountedRef.current) {
            setPs({
              state: "expired",
              token: null,
              message: "Preview session expired or was stopped.",
              secondsRemaining: null,
              previewId: null,
            });
          }
        }
        // Other errors (network): silently ignore; backend has 120 s grace
      }
    }, HEARTBEAT_INTERVAL_MS);
  }, [questionId, stopHeartbeat]);

  const projectFilesRef = useRef(projectFiles);
  projectFilesRef.current = projectFiles;

  // ── Reload iframe ──────────────────────────────────────────────────────────

  const handleReloadIframe = useCallback(() => {
    if (iframeRef.current) {
      try {
        iframeRef.current.contentWindow?.location.reload();
      } catch {
        iframeRef.current.src = iframeRef.current.src;
      }
    }
  }, []);

  // ── File Sync / Live Reload (Stage 6) ──────────────────────────────────────

  useEffect(() => {
    if (ps.state !== "running") return;
    if (!projectFiles || Object.keys(projectFiles).length === 0) return;

    // Detect changed files compared to lastSyncedFilesRef
    const changed: Record<string, string> = {};
    for (const [path, content] of Object.entries(projectFiles)) {
      if (lastSyncedFilesRef.current[path] !== content) {
        changed[path] = content;
      }
    }

    if (Object.keys(changed).length === 0) return;

    // Debounce 400ms (within 300-500ms requirement)
    if (syncDebounceTimerRef.current) {
      clearTimeout(syncDebounceTimerRef.current);
    }

    syncDebounceTimerRef.current = setTimeout(async () => {
      if (!isMountedRef.current || ps.state !== "running") return;
      if (isSyncingRef.current) return;

      isSyncingRef.current = true;
      setSyncStatus("syncing");
      setSyncError(null);

      try {
        await previewApi.sync(questionId, changed);
        if (!isMountedRef.current) return;

        // Record successfully synced files
        for (const [path, content] of Object.entries(changed)) {
          lastSyncedFilesRef.current[path] = content;
        }

        setSyncStatus("synced");
        setTimeout(() => {
          if (isMountedRef.current) setSyncStatus("idle");
        }, 2500);

        // Reload iframe after brief pause to allow Django dev server auto-reload
        setTimeout(() => {
          if (!isMountedRef.current) return;
          handleReloadIframe();
        }, 300);
      } catch (err: any) {
        if (!isMountedRef.current) return;
        const httpStatus = err?.response?.status;
        const data = err?.response?.data;

        if (httpStatus === 410 || httpStatus === 404) {
          stopHeartbeat();
          setPs({
            state: "expired",
            token: null,
            message: "Preview session expired or container was stopped.",
            secondsRemaining: null,
            previewId: null,
          });
        } else {
          setSyncStatus("error");
          setSyncError(data?.error || "File sync failed.");
          setTimeout(() => {
            if (isMountedRef.current) setSyncStatus("idle");
          }, 4000);
        }
      } finally {
        isSyncingRef.current = false;
      }
    }, 400);

    return () => {
      if (syncDebounceTimerRef.current) {
        clearTimeout(syncDebounceTimerRef.current);
      }
    };
  }, [projectFiles, ps.state, questionId, stopHeartbeat, handleReloadIframe]);

  // ── Status polling ─────────────────────────────────────────────────────────

  const startPolling = useCallback(
    (qId: number) => {
      if (pollTimerRef.current) clearInterval(pollTimerRef.current);

      pollTimerRef.current = setInterval(async () => {
        if (!isMountedRef.current) return;
        try {
          const res = await previewApi.status(qId);
          const data = res.data;
          if (!isMountedRef.current) return;

          if (data.status === "running") {
            clearInterval(pollTimerRef.current!);
            pollTimerRef.current = null;
            if (startTimeoutRef.current) {
              clearTimeout(startTimeoutRef.current);
              startTimeoutRef.current = null;
            }
            lastSyncedFilesRef.current = { ...projectFilesRef.current };
            setIframeLoaded(false);
            setIframeError(false);
            setPs({
              state: "running",
              token: data.token,
              message: "Preview is running.",
              secondsRemaining: data.seconds_remaining ?? null,
              previewId: data.preview_id,
            });
            startHeartbeat();
          } else if (
            data.status === "failed" ||
            data.status === "stopped" ||
            data.status === "expired"
          ) {
            clearInterval(pollTimerRef.current!);
            pollTimerRef.current = null;
            if (startTimeoutRef.current) {
              clearTimeout(startTimeoutRef.current);
              startTimeoutRef.current = null;
            }
            setPs({
              state: data.status === "failed" ? "error" : "expired",
              token: null,
              message: humanizeError(data.error || data.message || ""),
              secondsRemaining: null,
              previewId: null,
            });
          }
          // "starting" or "stopping" → keep polling
        } catch (err: any) {
          if (!isMountedRef.current) return;
          const httpStatus = err?.response?.status;
          if (httpStatus === 403 || httpStatus === 401) {
            clearAllTimers();
            setPs({
              state: "error",
              token: null,
              message: "Session expired or unauthorized. Please refresh and re-enter the exam.",
              secondsRemaining: null,
              previewId: null,
            });
          }
          // 404 / transient: keep polling
        }
      }, POLL_INTERVAL_MS);
    },
    [startHeartbeat, clearAllTimers]
  );

  // ── Stop Preview ───────────────────────────────────────────────────────────

  const handleStopPreview = useCallback(async () => {
    if (ps.state === "idle" || ps.state === "stopping") return;

    stopHeartbeat();
    if (pollTimerRef.current) { clearInterval(pollTimerRef.current); pollTimerRef.current = null; }
    if (startTimeoutRef.current) { clearTimeout(startTimeoutRef.current); startTimeoutRef.current = null; }
    if (syncDebounceTimerRef.current) { clearTimeout(syncDebounceTimerRef.current); syncDebounceTimerRef.current = null; }

    setSyncStatus("idle");
    setSyncError(null);
    lastSyncedFilesRef.current = {};
    setPs((prev) => ({ ...prev, state: "stopping", message: "Stopping preview…" }));

    try {
      await previewApi.stop(questionId);
    } catch {
      // Idempotent: ignore stop errors
    }

    if (isMountedRef.current) {
      setIframeLoaded(false);
      setIframeError(false);
      setPs({ state: "idle", token: null, message: "Preview stopped.", secondsRemaining: null, previewId: null });
    }
  }, [ps.state, questionId, stopHeartbeat]);

  // ── Run Preview ────────────────────────────────────────────────────────────

  const handleRunPreview = useCallback(async () => {
    if (ps.state === "starting" || ps.state === "stopping") return;

    // Restart: stop first if already running
    if (ps.state === "running") {
      await handleStopPreview();
    }

    clearAllTimers();
    lastSyncedFilesRef.current = { ...projectFiles };
    setSyncStatus("idle");
    setSyncError(null);
    setIframeLoaded(false);
    setIframeError(false);
    setPs({ state: "starting", token: null, message: "Sending current files to backend…", secondsRemaining: null, previewId: null });

    try {
      const res = await previewApi.start(questionId, projectFiles);
      if (!isMountedRef.current) return;
      const data = res.data;

      if (data.status === "running") {
        // Synchronous (dev mode)
        lastSyncedFilesRef.current = { ...projectFiles };
        setPs({ state: "running", token: data.token, message: "Preview is running.", secondsRemaining: data.seconds_remaining ?? null, previewId: data.preview_id });
        startHeartbeat();
        return;
      }

      setPs({ state: "starting", token: data.token, message: "Preview container is starting, please wait…", secondsRemaining: null, previewId: data.preview_id });
      startPolling(questionId);

      startTimeoutRef.current = setTimeout(() => {
        if (!isMountedRef.current) return;
        clearAllTimers();
        setPs({ state: "error", token: null, message: "Preview startup timed out after 90 seconds. Your app may have a startup error.", secondsRemaining: null, previewId: null });
      }, START_TIMEOUT_MS);

    } catch (err: any) {
      if (!isMountedRef.current) return;
      clearAllTimers();
      const httpStatus = err?.response?.status;
      const data = err?.response?.data;

      if (httpStatus === 409) {
        // Already starting/running — attach to it
        setPs({ state: "starting", token: data?.token ?? null, message: "A preview is already starting. Waiting for readiness…", secondsRemaining: null, previewId: data?.preview_id ?? null });
        startPolling(questionId);
        return;
      }
      if (httpStatus === 400) {
        setPs({ state: "error", token: null, message: data?.error || "File validation failed. Check your project files and try again.", secondsRemaining: null, previewId: null });
        return;
      }
      if (httpStatus === 403) {
        setPs({ state: "error", token: null, message: "Session expired or not authorized. Please refresh the page.", secondsRemaining: null, previewId: null });
        return;
      }
      setPs({ state: "error", token: null, message: humanizeError(data?.error || "") || "Failed to start preview. Please try again.", secondsRemaining: null, previewId: null });
    }
  }, [ps.state, questionId, projectFiles, clearAllTimers, startHeartbeat, startPolling, handleStopPreview]);

  // ── Expose handle to parent ────────────────────────────────────────────────

  useImperativeHandle(ref, () => ({
    stopAndReset: async () => {
      clearAllTimers();
      setSyncStatus("idle");
      setSyncError(null);
      lastSyncedFilesRef.current = {};
      try {
        if (ps.state === "running" || ps.state === "starting") {
          await previewApi.stop(questionId);
        }
      } catch {}
      if (isMountedRef.current) {
        setIframeLoaded(false);
        setIframeError(false);
        setPs({ state: "idle", token: null, message: "", secondsRemaining: null, previewId: null });
      }
    },
  }), [ps.state, questionId, clearAllTimers]);

  // ── Render ─────────────────────────────────────────────────────────────────

  const proxyUrl = ps.state === "running" && ps.token ? buildProxyUrl(ps.token) : null;
  const isDisabled = ps.state === "starting" || ps.state === "stopping";

  return (
    <div className="flex flex-col h-full min-h-0 bg-[#080d1a]" id="django-preview-pane">

      {/* Header */}
      <div className="h-8 border-b border-border/50 bg-[#0a0e18] px-3 flex items-center justify-between shrink-0">
        <span className="text-[11px] font-semibold text-slate-400 flex items-center gap-1.5">
          <Monitor className="w-3.5 h-3.5 text-violet-400" />
          Django Preview
          {ps.state === "running" && ps.secondsRemaining != null && (
            <span className="ml-1 text-[10px] text-slate-600 font-mono">
              <Clock className="w-2.5 h-2.5 inline mr-0.5 text-slate-600" />
              {formatSeconds(ps.secondsRemaining)}
            </span>
          )}
        </span>
        <div className="flex items-center gap-1.5">
          {ps.state === "starting" && (
            <span className="flex items-center gap-1 text-[10px] text-amber-400 bg-amber-500/10 px-1.5 py-0.5 rounded border border-amber-500/20 font-mono">
              <Loader2 className="w-2.5 h-2.5 animate-spin" />Starting…
            </span>
          )}
          {ps.state === "running" && syncStatus === "syncing" && (
            <span className="flex items-center gap-1 text-[10px] text-sky-400 bg-sky-500/10 px-1.5 py-0.5 rounded border border-sky-500/20 font-mono animate-pulse">
              <Loader2 className="w-2.5 h-2.5 animate-spin" />Syncing…
            </span>
          )}
          {ps.state === "running" && syncStatus === "synced" && (
            <span className="flex items-center gap-1 text-[10px] text-emerald-400 bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20 font-mono">
              <CheckCircle2 className="w-2.5 h-2.5" />Synced
            </span>
          )}
          {ps.state === "running" && syncStatus === "error" && (
            <span className="flex items-center gap-1 text-[10px] text-amber-400 bg-amber-500/10 px-1.5 py-0.5 rounded border border-amber-500/20 font-mono" title={syncError || "Sync error"}>
              <AlertCircle className="w-2.5 h-2.5" />Sync error
            </span>
          )}
          {ps.state === "running" && syncStatus === "idle" && (
            <span className="flex items-center gap-1 text-[10px] text-emerald-400 bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20 font-mono">
              <CheckCircle2 className="w-2.5 h-2.5" />Live
            </span>
          )}
          {ps.state === "stopping" && (
            <span className="flex items-center gap-1 text-[10px] text-slate-400 bg-slate-500/10 px-1.5 py-0.5 rounded border border-slate-500/20 font-mono">
              <Loader2 className="w-2.5 h-2.5 animate-spin" />Stopping
            </span>
          )}
          {ps.state === "error" && (
            <span className="flex items-center gap-1 text-[10px] text-rose-400 bg-rose-500/10 px-1.5 py-0.5 rounded border border-rose-500/20 font-mono">
              <AlertCircle className="w-2.5 h-2.5" />Error
            </span>
          )}
          {ps.state === "expired" && (
            <span className="flex items-center gap-1 text-[10px] text-slate-500 bg-slate-500/10 px-1.5 py-0.5 rounded border border-slate-500/20 font-mono">
              <Clock className="w-2.5 h-2.5" />Expired
            </span>
          )}
          <button onClick={onClose} className="text-slate-600 hover:text-slate-300 text-xs transition-colors cursor-pointer" title="Close preview pane" id="preview-close-btn">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Toolbar */}
      <div className="h-10 border-b border-border/40 bg-[#0c1020] px-3 flex items-center gap-2 shrink-0">
        <button
          id="preview-run-btn"
          onClick={handleRunPreview}
          disabled={isDisabled}
          title={ps.state === "running" ? "Restart preview with current files" : "Run preview with current files"}
          className={`flex items-center gap-1.5 text-[11px] px-3 py-1.5 rounded-lg border font-semibold transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${
            ps.state === "running"
              ? "bg-violet-600/20 border-violet-500/40 text-violet-300 hover:bg-violet-600/30"
              : "bg-violet-600/15 border-violet-500/30 text-violet-400 hover:bg-violet-600/25 hover:border-violet-500/50"
          }`}
        >
          {ps.state === "starting" ? <Loader2 className="w-3 h-3 animate-spin" /> : ps.state === "running" ? <RefreshCw className="w-3 h-3" /> : <Play className="w-3 h-3" />}
          {ps.state === "running" ? "Restart Preview" : "Run Preview"}
        </button>

        {ps.state === "running" && (
          <button
            id="preview-reload-btn"
            onClick={handleReloadIframe}
            title="Reload preview iframe"
            className="flex items-center gap-1.5 text-[11px] px-2.5 py-1.5 rounded-lg border font-semibold border-slate-700/60 bg-slate-800/40 text-slate-300 hover:text-white hover:bg-slate-700/50 transition-all cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" />Reload
          </button>
        )}

        {(ps.state === "running" || ps.state === "starting") && (
          <button
            id="preview-stop-btn"
            onClick={handleStopPreview}
            title="Stop preview and remove container"
            className="flex items-center gap-1.5 text-[11px] px-3 py-1.5 rounded-lg border font-semibold border-slate-600/50 bg-transparent text-slate-400 hover:text-rose-400 hover:border-rose-500/40 hover:bg-rose-500/10 transition-all cursor-pointer"
          >
            <Square className="w-3 h-3" />Stop
          </button>
        )}

        <div className="ml-auto flex items-center gap-1 text-[9px] text-slate-700 font-mono">
          <ShieldAlert className="w-2.5 h-2.5 text-slate-700" />
          Secured proxy
        </div>
      </div>

      {/* Body */}
      <div className="flex-1 relative min-h-0 overflow-hidden">

        {/* Idle / Expired */}
        {(ps.state === "idle" || ps.state === "expired") && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-5 p-6 text-center">
            <div className={`w-14 h-14 rounded-2xl flex items-center justify-center border ${ps.state === "expired" ? "bg-slate-800/40 border-slate-700/30" : "bg-violet-500/10 border-violet-500/20"}`}>
              {ps.state === "expired" ? <Clock className="w-7 h-7 text-slate-600" /> : <Monitor className="w-7 h-7 text-violet-400/60" />}
            </div>
            <div className="space-y-1.5">
              <p className="text-sm font-semibold text-slate-300">{ps.state === "expired" ? "Preview Expired" : "Live Preview"}</p>
              <p className="text-xs text-slate-600 leading-relaxed max-w-[220px]">
                {ps.state === "expired"
                  ? "Your preview session expired. Click Run Preview to start a new one."
                  : "Click Run Preview to start your Django application and view it here."}
              </p>
            </div>
            <button id="preview-idle-run-btn" onClick={handleRunPreview} className="flex items-center gap-2 px-4 py-2 rounded-xl bg-violet-600/20 border border-violet-500/30 text-violet-300 text-xs font-semibold hover:bg-violet-600/30 transition-all cursor-pointer">
              <Play className="w-3.5 h-3.5" />Run Preview
            </button>
          </div>
        )}

        {/* Starting */}
        {ps.state === "starting" && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-5 p-6 text-center">
            <div className="relative">
              <div className="w-16 h-16 rounded-2xl bg-violet-500/10 border border-violet-500/20 flex items-center justify-center">
                <Monitor className="w-8 h-8 text-violet-400/70" />
              </div>
              <div className="absolute -bottom-1 -right-1 w-6 h-6 rounded-full bg-[#080d1a] flex items-center justify-center">
                <Loader2 className="w-4 h-4 text-violet-400 animate-spin" />
              </div>
            </div>
            <div className="space-y-1.5">
              <p className="text-sm font-semibold text-slate-200">Starting Preview…</p>
              <p className="text-xs text-slate-500 leading-relaxed max-w-[230px]">
                {ps.message || "Running Django migrations and starting the dev server. This takes 15–30 seconds."}
              </p>
            </div>
            <div className="flex gap-1.5">
              {["Migrate", "Startup", "Ready"].map((step, i) => (
                <div key={step} className="flex items-center gap-1 text-[10px] text-slate-600 px-2 py-0.5 rounded bg-slate-800/50 border border-slate-700/30">
                  <Loader2 className={`w-2 h-2 animate-spin ${i === 0 ? "text-violet-400" : "text-slate-700"}`} />
                  {step}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Stopping */}
        {ps.state === "stopping" && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 p-6 text-center">
            <Loader2 className="w-8 h-8 text-slate-500 animate-spin" />
            <p className="text-sm text-slate-400">Stopping preview…</p>
          </div>
        )}

        {/* Error */}
        {ps.state === "error" && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-5 p-6 text-center">
            <div className="w-14 h-14 rounded-2xl bg-rose-500/10 border border-rose-500/20 flex items-center justify-center">
              <AlertCircle className="w-7 h-7 text-rose-400" />
            </div>
            <div className="space-y-1.5">
              <p className="text-sm font-semibold text-rose-300">Preview Failed</p>
              <p className="text-xs text-slate-500 leading-relaxed max-w-[230px]">{ps.message}</p>
            </div>
            <button id="preview-error-retry-btn" onClick={handleRunPreview} className="flex items-center gap-2 px-4 py-2 rounded-xl bg-rose-600/15 border border-rose-500/30 text-rose-300 text-xs font-semibold hover:bg-rose-600/25 transition-all cursor-pointer">
              <RefreshCw className="w-3.5 h-3.5" />Try Again
            </button>
          </div>
        )}

        {/* Running: iframe */}
        {ps.state === "running" && proxyUrl && (
          <>
            {!iframeLoaded && !iframeError && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-[#080d1a] z-10">
                <Loader2 className="w-6 h-6 text-violet-400 animate-spin" />
                <p className="text-xs text-slate-500">Loading preview…</p>
              </div>
            )}
            {iframeError && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 bg-[#080d1a] z-10 p-6 text-center">
                <WifiOff className="w-8 h-8 text-slate-600" />
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-slate-400">Preview Unavailable</p>
                  <p className="text-xs text-slate-600 max-w-[220px]">The preview could not be loaded. Click Restart Preview to try again.</p>
                </div>
              </div>
            )}
            {/*
             * iframe sandbox:
             *   allow-scripts      — Django JS (CSRF, admin, etc.)
             *   allow-same-origin  — cookies / session
             *   allow-forms        — Django form POSTs
             * NOT granted: allow-top-navigation, allow-popups, allow-modals, allow-downloads
             * src is ONLY the Stage 4 proxy URL — zero IP/port leakage.
             */}
            <iframe
              ref={iframeRef}
              id="django-preview-iframe"
              key={proxyUrl}
              src={proxyUrl}
              title="Django Application Preview"
              sandbox="allow-scripts allow-same-origin allow-forms"
              className="w-full h-full border-0"
              style={{ display: iframeError ? "none" : "block" }}
              onLoad={() => { setIframeLoaded(true); setIframeError(false); }}
              onError={() => { setIframeError(true); }}
            />
          </>
        )}
      </div>
    </div>
  );
});

export default DjangoPreviewPane;
