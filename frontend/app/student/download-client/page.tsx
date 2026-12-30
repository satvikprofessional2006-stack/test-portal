"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/lib/store";
import { clientApi, type ClientReleaseInfo } from "@/lib/api";
import {
  Download, Shield, Laptop, CheckCircle2, AlertTriangle,
  ArrowLeft, HelpCircle, Terminal, Cpu, HardDrive, RefreshCw
} from "lucide-react";
import toast from "react-hot-toast";

export default function DownloadClientPage() {
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();
  const [clientInfo, setClientInfo] = useState<ClientReleaseInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    if (!hasHydrated) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    loadClientInfo();
  }, [user, hasHydrated, router]);

  const loadClientInfo = async () => {
    try {
      setLoading(true);
      const res = await clientApi.getInfo();
      if (res.data?.success && res.data?.data) {
        setClientInfo(res.data.data);
      }
    } catch (err) {
      console.warn("Could not fetch remote client info, using default metadata", err);
      // Fallback metadata
      setClientInfo({
        version: "1.0.0",
        min_version: "1.0.0",
        download_url: "/api/v1/client/download/",
        direct_dmg_url: "/downloads/Institutional%20Exam%20Client-1.0.0-arm64.dmg",
        platform: "macOS",
        supported_os: "macOS 12+ (Monterey, Ventura, Sonoma, Sequoia)",
        architectures: ["Apple Silicon / arm64 (M1/M2/M3/M4)"],
        file_size: 98130460,
        filename: "Institutional-Exam-Client-1.0.0-arm64.dmg",
        release_name: "Institutional Exam Client v1.0.0 (macOS)",
      });
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = () => {
    setDownloading(true);
    toast.success("Starting download of Institutional Exam Client...");
    // Trigger direct download
    const url = clientInfo?.download_url || "/api/v1/client/download/";
    window.location.href = url;
    setTimeout(() => setDownloading(false), 4000);
  };

  const formatBytes = (bytes: number) => {
    if (!bytes) return "98 MB";
    const mb = bytes / (1024 * 1024);
    return `${mb.toFixed(1)} MB`;
  };

  return (
    <div className="flex-1 max-w-5xl mx-auto w-full p-4 sm:p-6 lg:p-8 space-y-8">
      {/* Back to exams button */}
      <div>
        <Link
          href="/student/exams"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground transition-colors"
        >
          <ArrowLeft className="w-4 h-4" /> Back to Assigned Examinations
        </Link>
      </div>

      {/* Hero Header Banner */}
      <div className="rounded-3xl border border-border/70 bg-gradient-to-b from-card/80 via-card/50 to-background/50 backdrop-blur-xl p-6 sm:p-10 shadow-lg relative overflow-hidden">
        <div className="absolute top-0 right-0 w-96 h-96 bg-primary/5 rounded-full blur-3xl pointer-events-none -mr-20 -mt-20" />

        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-8">
          <div className="space-y-3 max-w-2xl">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-primary/10 border border-primary/25 text-primary text-xs font-semibold">
              <Shield className="w-3.5 h-3.5" /> Official Exam Assessment Software
            </div>
            <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-foreground">
              Institutional Exam Client
            </h1>
            <p className="text-sm sm:text-base text-muted-foreground leading-relaxed">
              Protected examinations require the official desktop Exam Client. It enables a distraction-free, 
              secure lockdown environment with native assessment mode directly on your Mac.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-2 text-xs text-muted-foreground">
              <span className="flex items-center gap-1.5 font-medium bg-muted/60 px-2.5 py-1 rounded-lg border border-border/40">
                <Laptop className="w-3.5 h-3.5 text-primary" /> macOS 12+ (Monterey, Ventura, Sonoma, Sequoia)
              </span>
              <span className="flex items-center gap-1.5 font-medium bg-muted/60 px-2.5 py-1 rounded-lg border border-border/40">
                <Cpu className="w-3.5 h-3.5 text-primary" /> Apple Silicon / arm64 (M1/M2/M3/M4)
              </span>
              <span className="flex items-center gap-1.5 font-medium bg-muted/60 px-2.5 py-1 rounded-lg border border-border/40">
                <HardDrive className="w-3.5 h-3.5 text-primary" /> ~{formatBytes(clientInfo?.file_size || 98130460)}
              </span>
            </div>
          </div>

          <div className="shrink-0 flex flex-col items-center gap-2">
            <button
              onClick={handleDownload}
              disabled={downloading}
              id="download-exam-client-btn"
              className="w-full sm:w-auto px-7 py-4 rounded-2xl bg-primary hover:bg-primary/90 text-primary-foreground font-bold text-sm shadow-xl shadow-primary/25 hover:shadow-primary/40 transition-all flex items-center justify-center gap-3 cursor-pointer group disabled:opacity-70"
            >
              {downloading ? (
                <>
                  <RefreshCw className="w-5 h-5 animate-spin" />
                  <span>Downloading...</span>
                </>
              ) : (
                <>
                  <Download className="w-5 h-5 group-hover:translate-y-0.5 transition-transform" />
                  <span>Download for macOS (.dmg)</span>
                </>
              )}
            </button>
            <p className="text-[11px] text-muted-foreground text-center">
              Version {clientInfo?.version || "1.0.0"} • Apple Silicon / arm64 (M1/M2/M3/M4)
            </p>
          </div>
        </div>
      </div>

      {/* Step by Step Installation Guide */}
      <div className="space-y-4">
        <h2 className="text-xl font-bold tracking-tight text-foreground flex items-center gap-2">
          <CheckCircle2 className="w-5 h-5 text-primary" /> Installation Instructions
        </h2>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          {/* Step 1 */}
          <div className="rounded-2xl border border-border/60 bg-card/40 backdrop-blur-md p-6 flex flex-col justify-between space-y-4">
            <div className="space-y-2">
              <div className="w-8 h-8 rounded-xl bg-primary/10 text-primary font-bold flex items-center justify-center text-sm border border-primary/20">
                1
              </div>
              <h3 className="text-base font-bold text-foreground">Download the Installer</h3>
              <p className="text-xs text-muted-foreground leading-relaxed">
                Click the download button above to get the disk image file (<code className="text-primary font-mono text-[11px]">.dmg</code>) to your Downloads folder.
              </p>
            </div>
            <div className="text-[11px] text-muted-foreground bg-muted/40 p-2.5 rounded-xl border border-border/40 font-mono">
              Institutional-Exam-Client-1.0.0-arm64.dmg
            </div>
          </div>

          {/* Step 2 */}
          <div className="rounded-2xl border border-border/60 bg-card/40 backdrop-blur-md p-6 flex flex-col justify-between space-y-4">
            <div className="space-y-2">
              <div className="w-8 h-8 rounded-xl bg-primary/10 text-primary font-bold flex items-center justify-center text-sm border border-primary/20">
                2
              </div>
              <h3 className="text-base font-bold text-foreground">Drag to Applications</h3>
              <p className="text-xs text-muted-foreground leading-relaxed">
                Open the downloaded <code className="text-primary font-mono text-[11px]">.dmg</code> file and drag the <span className="font-semibold text-foreground">Institutional Exam Client</span> icon into your Mac&apos;s <span className="font-semibold text-foreground">Applications</span> folder.
              </p>
            </div>
            <div className="text-[11px] text-muted-foreground bg-muted/40 p-2.5 rounded-xl border border-border/40">
              ✓ Installs standard macOS application
            </div>
          </div>

          {/* Step 3 */}
          <div className="rounded-2xl border border-border/60 bg-card/40 backdrop-blur-md p-6 flex flex-col justify-between space-y-4">
            <div className="space-y-2">
              <div className="w-8 h-8 rounded-xl bg-primary/10 text-primary font-bold flex items-center justify-center text-sm border border-primary/20">
                3
              </div>
              <h3 className="text-base font-bold text-foreground">Launch Protected Exam</h3>
              <p className="text-xs text-muted-foreground leading-relaxed">
                Return to the portal and click <span className="font-semibold text-primary">&quot;Start Protected Exam&quot;</span>. Your browser will prompt to open the application automatically.
              </p>
            </div>
            <Link
              href="/student/exams"
              className="inline-flex items-center justify-center gap-1.5 text-xs font-bold px-3 py-2 rounded-xl bg-primary/10 text-primary hover:bg-primary/20 border border-primary/25 transition-colors"
            >
              Return to Exams <ArrowLeft className="w-3.5 h-3.5 rotate-180" />
            </Link>
          </div>
        </div>
      </div>

      {/* Troubleshooting & Security Notes */}
      <div className="rounded-2xl border border-border/60 bg-card/30 backdrop-blur-md p-6 sm:p-8 space-y-6">
        <h3 className="text-base font-bold text-foreground flex items-center gap-2">
          <HelpCircle className="w-4 h-4 text-primary" /> Troubleshooting &amp; macOS Setup Tips
        </h3>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-xs text-muted-foreground">
          <div className="space-y-2 bg-background/50 p-4 rounded-xl border border-border/40">
            <p className="font-semibold text-foreground flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 text-amber-500" /> First-time macOS Security Prompt
            </p>
            <p className="leading-relaxed">
              If macOS displays <em>&quot;Institutional Exam Client can&apos;t be opened because Apple cannot check it for malicious software&quot;</em> during university staging rehearsal:
            </p>
            <ol className="list-decimal list-inside space-y-1 pt-1 text-slate-300">
              <li>Open <span className="font-semibold text-foreground">System Settings</span> &rarr; <span className="font-semibold text-foreground">Privacy &amp; Security</span>.</li>
              <li>Scroll down to the <strong>Security</strong> section.</li>
              <li>Click <strong>&quot;Open Anyway&quot;</strong> next to Institutional Exam Client.</li>
            </ol>
          </div>

          <div className="space-y-2 bg-background/50 p-4 rounded-xl border border-border/40">
            <p className="font-semibold text-foreground flex items-center gap-1.5">
              <Terminal className="w-3.5 h-3.5 text-blue-500" /> Browser Protocol Prompt
            </p>
            <p className="leading-relaxed">
              When you click <strong>&quot;Start Protected Exam&quot;</strong>, your browser may ask:
              <br />
              <strong className="text-foreground">&quot;Allow this site to open the examportal link?&quot;</strong>
            </p>
            <p className="leading-relaxed pt-1">
              Select <strong>Always Allow</strong> so future protected exams transition smoothly with one click.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
