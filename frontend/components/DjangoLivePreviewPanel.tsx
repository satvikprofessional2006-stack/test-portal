"use client";

import { useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ExternalLink,
  Layers,
  Loader2,
  Maximize2,
  Minimize2,
  Monitor,
  RefreshCw,
  Send,
} from "lucide-react";

interface DjangoLivePreviewPanelProps {
  /** Base proxy URL, e.g. /ws-proxy/vscode/faculty_1_q_240/preview/ */
  baseUrl: string;
  /** Optional close callback when expanded/dismissed */
  onClose?: () => void;
  /** Show Open-in-new-tab icon (enabled for faculty, hidden for candidates to prevent tab-switch strikes) */
  allowOpenInNewTab?: boolean;
}

export default function DjangoLivePreviewPanel({ baseUrl, allowOpenInNewTab = false }: DjangoLivePreviewPanelProps) {
  const normalizedBase = baseUrl.endsWith("/") ? baseUrl.slice(0, -1) : baseUrl;
  const [activeTab, setActiveTab] = useState<"preview" | "api">("preview");
  const [pathInput, setPathInput] = useState("http://localhost:8000/");
  const [currentPath, setCurrentPath] = useState("/");
  const [historyStack, setHistoryStack] = useState<string[]>(["/"]);
  const [historyIdx, setHistoryIdx] = useState(0);
  const [reloadKey, setReloadKey] = useState(0);
  const [expanded, setExpanded] = useState(false);

  // API Tester state
  const [method, setMethod] = useState<"GET" | "POST" | "PUT" | "DELETE">("GET");
  const [apiPath, setApiPath] = useState("/tasks/");
  const [requestBody, setRequestBody] = useState('{\n  "title": "Sample Task",\n  "completed": false\n}');
  const [apiLoading, setApiLoading] = useState(false);
  const [apiStatus, setApiStatus] = useState<number | null>(null);
  const [apiResponse, setApiResponse] = useState<string>("");

  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  const toRelativePath = (raw: string) => {
    const trimmed = raw.trim().replace(/^https?:\/\/localhost:8000/i, "").replace(/^https?:\/\/127\.0\.0\.1:8000/i, "");
    if (!trimmed) return "/";
    return trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
  };

  const iframeSrc = `${normalizedBase}${currentPath}`;

  const handleNavigate = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const rel = toRelativePath(pathInput);
    const nextStack = historyStack.slice(0, historyIdx + 1);
    nextStack.push(rel);
    setHistoryStack(nextStack);
    setHistoryIdx(nextStack.length - 1);
    setCurrentPath(rel);
    setPathInput(`http://localhost:8000${rel}`);
    setReloadKey((k) => k + 1);
  };

  const handleHistoryBack = () => {
    if (historyIdx <= 0) return;
    const nextIdx = historyIdx - 1;
    const nextPath = historyStack[nextIdx];
    setHistoryIdx(nextIdx);
    setCurrentPath(nextPath);
    setPathInput(`http://localhost:8000${nextPath}`);
    setReloadKey((k) => k + 1);
  };

  const handleHistoryForward = () => {
    if (historyIdx >= historyStack.length - 1) return;
    const nextIdx = historyIdx + 1;
    const nextPath = historyStack[nextIdx];
    setHistoryIdx(nextIdx);
    setCurrentPath(nextPath);
    setPathInput(`http://localhost:8000${nextPath}`);
    setReloadKey((k) => k + 1);
  };

  const handleSendApi = async () => {
    setApiLoading(true);
    setApiStatus(null);
    setApiResponse("");
    try {
      const rel = toRelativePath(apiPath);
      const opts: RequestInit = {
        method,
        credentials: "include",
        headers: method === "GET" || method === "DELETE" ? {} : { "Content-Type": "application/json" },
      };
      if (method === "POST" || method === "PUT") {
        opts.body = requestBody;
      }
      const res = await fetch(`${normalizedBase}${rel}`, opts);
      setApiStatus(res.status);
      const text = await res.text();
      try {
        setApiResponse(JSON.stringify(JSON.parse(text), null, 2));
      } catch {
        setApiResponse(text.slice(0, 4000));
      }
    } catch (err: any) {
      setApiResponse(err?.message || "Failed to reach server. Make sure python manage.py runserver is running.");
    } finally {
      setApiLoading(false);
    }
  };

  return (
    <div
      className={`flex flex-col bg-white text-slate-900 border-l border-slate-200 ${
        expanded ? "fixed inset-4 z-50 rounded-2xl shadow-2xl border" : "w-full h-full"
      }`}
    >
      {/* Tab Header */}
      <div className="h-11 px-3 border-b border-slate-200 bg-white flex items-center justify-between shrink-0">
        <div className="flex items-center gap-1 h-full">
          <button
            type="button"
            onClick={() => setActiveTab("preview")}
            className={`h-full px-3 flex items-center gap-1.5 text-xs font-semibold border-b-2 transition-colors cursor-pointer ${
              activeTab === "preview"
                ? "border-[#2563eb] text-[#2563eb]"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            <Monitor className="w-3.5 h-3.5" /> Live Preview
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("api")}
            className={`h-full px-3 flex items-center gap-1.5 text-xs font-semibold border-b-2 transition-colors cursor-pointer ${
              activeTab === "api"
                ? "border-[#2563eb] text-[#2563eb]"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            <Layers className="w-3.5 h-3.5" /> API Tester
          </button>
        </div>
        <button
          type="button"
          onClick={() => setExpanded((p) => !p)}
          className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 cursor-pointer"
          title={expanded ? "Restore" : "Expand"}
        >
          {expanded ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
        </button>
      </div>

      {activeTab === "preview" ? (
        <>
          {/* Browser Address Toolbar */}
          <form
            onSubmit={handleNavigate}
            className="h-11 px-2.5 border-b border-slate-200 bg-slate-50 flex items-center gap-1.5 shrink-0"
          >
            <button
              type="button"
              onClick={handleHistoryBack}
              disabled={historyIdx <= 0}
              className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
              title="Back"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={handleHistoryForward}
              disabled={historyIdx >= historyStack.length - 1}
              className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
              title="Forward"
            >
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setReloadKey((k) => k + 1)}
              className="p-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-200/70 cursor-pointer"
              title="Reload"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
            <input
              type="text"
              value={pathInput}
              onChange={(e) => setPathInput(e.target.value)}
              className="flex-1 min-w-0 h-7 px-2.5 rounded-lg border border-slate-300 bg-white text-xs text-slate-800 focus:outline-none focus:border-[#2563eb]"
            />
            {allowOpenInNewTab && (
              <a
                href={iframeSrc}
                target="_blank"
                rel="noreferrer"
                className="p-1.5 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-200/70 cursor-pointer"
                title="Open in new tab"
              >
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            )}
          </form>

          {/* Live Preview Iframe */}
          <iframe
            key={reloadKey}
            ref={iframeRef}
            src={iframeSrc}
            title="Django Live Preview"
            className="w-full flex-1 border-0 bg-white"
          />
        </>
      ) : (
        /* Built-in API Tester */
        <div className="flex-1 flex flex-col p-3 gap-3 overflow-y-auto bg-slate-50">
          <div className="flex items-center gap-2">
            <select
              value={method}
              onChange={(e) => setMethod(e.target.value as any)}
              className="h-8 px-2 rounded-lg border border-slate-300 bg-white text-xs font-bold text-slate-800"
            >
              <option value="GET">GET</option>
              <option value="POST">POST</option>
              <option value="PUT">PUT</option>
              <option value="DELETE">DELETE</option>
            </select>
            <input
              type="text"
              value={apiPath}
              onChange={(e) => setApiPath(e.target.value)}
              placeholder="/tasks/"
              className="flex-1 h-8 px-2.5 rounded-lg border border-slate-300 bg-white text-xs font-mono text-slate-800 focus:outline-none focus:border-[#2563eb]"
            />
            <button
              type="button"
              onClick={handleSendApi}
              disabled={apiLoading}
              className="h-8 px-3 rounded-lg bg-[#2563eb] hover:bg-blue-700 text-white text-xs font-semibold flex items-center gap-1 cursor-pointer disabled:opacity-50"
            >
              {apiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
              Send
            </button>
          </div>

          {(method === "POST" || method === "PUT") && (
            <div>
              <label className="block text-[11px] font-semibold text-slate-600 mb-1">JSON Body</label>
              <textarea
                value={requestBody}
                onChange={(e) => setRequestBody(e.target.value)}
                rows={5}
                className="w-full p-2.5 rounded-lg border border-slate-300 bg-white text-xs font-mono text-slate-800 focus:outline-none focus:border-[#2563eb]"
              />
            </div>
          )}

          <div className="flex-1 flex flex-col min-h-[140px]">
            <div className="flex items-center justify-between mb-1">
              <span className="text-[11px] font-semibold text-slate-600">Response</span>
              {apiStatus !== null && (
                <span
                  className={`text-[11px] font-bold px-2 py-0.5 rounded-full ${
                    apiStatus >= 200 && apiStatus < 300
                      ? "bg-emerald-100 text-emerald-700"
                      : "bg-rose-100 text-rose-700"
                  }`}
                >
                  HTTP {apiStatus}
                </span>
              )}
            </div>
            <pre className="flex-1 p-2.5 rounded-lg border border-slate-300 bg-white text-xs font-mono text-slate-800 overflow-auto whitespace-pre-wrap">
              {apiResponse || "Click Send to test an endpoint on your running Django server."}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
