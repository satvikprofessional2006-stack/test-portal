"use client";

import { useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { useAuthStore } from "@/lib/store";
import { authApi } from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";
import {
  LayoutDashboard, BookOpen, Users, Activity,
  Shield, BarChart3, LogOut, ChevronRight, GraduationCap, FileText, UserCog, Award, ClipboardCheck,
  FileSearch, MessageSquare, PanelLeftClose, PanelLeftOpen
} from "lucide-react";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/admin/dashboard", icon: LayoutDashboard, label: "Dashboard" },
  { href: "/admin/users", icon: UserCog, label: "Identity & Accounts" },
  { href: "/admin/faculty", icon: Award, label: "Faculty Directory" },
  { href: "/admin/students", icon: Users, label: "Students Roster" },
  { href: "/admin/academic", icon: GraduationCap, label: "Academic Hierarchy" },
  { href: "/admin/papers", icon: FileText, label: "Question Papers" },
  { href: "/admin/exams", icon: BookOpen, label: "Exams" },
  { href: "/admin/sessions", icon: Activity, label: "Live Sessions" },
  { href: "/admin/submissions", icon: BarChart3, label: "Submissions" },
  { href: "/admin/security", icon: Shield, label: "Security Logs" },
  { href: "/admin/grading", icon: ClipboardCheck, label: "Grading Workspace" },
];

const FACULTY_NAV_ITEMS = [
  { href: "/admin/dashboard", icon: LayoutDashboard, label: "Dashboard" },
  { href: "/admin/papers", icon: FileText, label: "My Question Papers" },
  { href: "/admin/papers/review-queue", icon: FileSearch, label: "Review Queue" },
  { href: "/admin/papers/feedback-received", icon: MessageSquare, label: "Feedback Received" },
  { href: "/admin/grading", icon: ClipboardCheck, label: "Student Evaluation" },
  { href: "/admin/submissions", icon: BarChart3, label: "Results" },
];

const PROCTOR_NAV_ITEMS = [
  { href: "/admin/sessions", icon: Activity, label: "Live Sessions (Proctor)" },
];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, clearAuth, refreshToken, hasHydrated } = useAuthStore();
  const [timeStr, setTimeStr] = useState("");

  const isFaculty = user?.role === "faculty";
  const isAdmin = user?.role === "admin";
  const isProctor = user?.role === "proctor";

  useEffect(() => {
    if (!hasHydrated) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    if (user.role !== "admin" && user.role !== "faculty" && user.role !== "proctor") {
      router.replace("/student/exams");
      return;
    }
    // Protect admin-only routes from faculty
    const FACULTY_ALLOWED_PATHS = [
      "/admin/dashboard",
      "/admin/papers",
      "/admin/grading",
      "/admin/submissions",
    ];
    const isFacultyAllowed = FACULTY_ALLOWED_PATHS.some(
      (p) => pathname === p || pathname.startsWith(p + "/")
    );
    if (user.role === "faculty" && !isFacultyAllowed) {
      router.replace("/admin/papers");
      return;
    }

    // Protect non-proctor routes from proctor (only allowed on /admin/sessions)
    const PROCTOR_ALLOWED_PATHS = [
      "/admin/sessions",
    ];
    const isProctorAllowed = PROCTOR_ALLOWED_PATHS.some(
      (p) => pathname === p || pathname.startsWith(p + "/")
    );
    if (user.role === "proctor" && !isProctorAllowed) {
      router.replace("/admin/sessions");
      return;
    }
  }, [user, hasHydrated, pathname, router]);

  useEffect(() => {
    try {
      const saved = localStorage.getItem("admin_sidebar_open");
      if (saved === "false") setSidebarOpen(false);
    } catch {}
  }, []);

  const [sidebarOpen, setSidebarOpen] = useState(true);
  const toggleSidebar = () => {
    setSidebarOpen((prev) => {
      const next = !prev;
      try { localStorage.setItem("admin_sidebar_open", String(next)); } catch {}
      return next;
    });
  };

  useEffect(() => {
    const tick = () =>
      setTimeStr(
        new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        })
      );
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, []);

  const handleLogout = async () => {
    try {
      if (refreshToken) await authApi.logout(refreshToken);
    } catch {}
    clearAuth();
    router.push("/login");
  };

  if (!hasHydrated || !user || (user.role !== "admin" && user.role !== "faculty" && user.role !== "proctor")) {
    return (
      <div className="h-screen w-screen flex items-center justify-center bg-background">
        <div className="h-8 w-8 rounded-full border-2 border-primary border-t-transparent animate-spin" />
      </div>
    );
  }

  const activeNavItems = isFaculty
    ? FACULTY_NAV_ITEMS
    : isProctor
    ? PROCTOR_NAV_ITEMS
    : NAV_ITEMS;

  return (
    <div className="h-screen w-screen overflow-hidden bg-background flex flex-col font-sans">
      {/* ── Top Header ── */}
      <header className="h-14 shrink-0 z-30 flex items-center justify-between bg-card/60 backdrop-blur-md text-foreground border-b border-border/60 px-5 shadow-xs transition-colors duration-200">
        {/* Logo */}
        <Link
          href={isFaculty ? "/admin/papers" : isProctor ? "/admin/sessions" : "/admin/dashboard"}
          className="flex items-center gap-3 hover:opacity-85 transition-opacity cursor-pointer"
        >
          <img
            src="/Rishihood_University_idxo_lfgcw_2.png"
            alt="RU Logo"
            className="h-8 w-8 object-contain"
          />
          <div>
            <p className="text-sm font-bold leading-tight tracking-tight text-foreground">
              RU Exam Portal
            </p>
            <div className="flex items-center gap-1.5">
              <Shield className="h-2.5 w-2.5 text-primary" />
              <p className="text-[11px] text-primary font-semibold leading-tight">
                {isFaculty ? "Faculty Portal" : "Admin Control Panel"}
              </p>
            </div>
          </div>
        </Link>

        {/* Right Header items */}
        <div className="flex items-center gap-3">
          {timeStr && (
            <div className="hidden sm:flex items-center gap-2 text-xs font-mono text-muted-foreground bg-black/5 dark:bg-white/10 border border-black/10 dark:border-white/15 px-3 py-1 rounded-full">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" />
              {timeStr}
            </div>
          )}

          <ThemeToggle />

          <div className="flex items-center gap-2.5 pl-2 border-l border-border/40 ml-1">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary text-primary-foreground font-bold text-xs shadow-sm shrink-0">
              {user.full_name[0]?.toUpperCase() || "A"}
            </div>
            <span className="hidden md:block text-xs font-semibold text-foreground">
              {user.full_name}
            </span>
            <button
              onClick={handleLogout}
              title="Sign out"
              aria-label="Log out"
              className="h-8 w-8 rounded-xl flex items-center justify-center text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors cursor-pointer"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {/* ── Main Body with Sidebar ── */}
      <div className="flex flex-col md:flex-row flex-1 overflow-hidden min-h-0">
        {/* Desktop Sidebar (collapsible) */}
        <aside className={cn(
          "hidden md:flex shrink-0 flex-col bg-card/30 backdrop-blur-md border-r border-border/60 select-none h-full overflow-hidden transition-all duration-200",
          sidebarOpen ? "w-56" : "w-0 border-r-0"
        )}>
          <nav className="flex flex-col gap-1 p-3 flex-1 overflow-y-auto min-h-0">
            <div className="flex items-center justify-between px-2 pt-1 pb-2">
              <p className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground/70">
                Navigation
              </p>
              <button
                type="button"
                onClick={toggleSidebar}
                title="Collapse navigation"
                aria-label="Collapse navigation"
                className="h-6 w-6 rounded-lg flex items-center justify-center text-muted-foreground hover:text-foreground hover:bg-black/5 dark:hover:bg-white/10 transition-colors cursor-pointer"
              >
                <PanelLeftClose className="h-3.5 w-3.5" />
              </button>
            </div>
            {activeNavItems.map(({ href, icon: Icon, label }) => {
              const isPaperRoot = href === "/admin/papers";
              const active = isPaperRoot
                ? pathname === "/admin/papers" || (pathname.startsWith("/admin/papers/") && !pathname.startsWith("/admin/papers/review-queue") && !pathname.startsWith("/admin/papers/feedback-received") && !pathname.startsWith("/admin/papers/review/") && !pathname.startsWith("/admin/papers/feedback/"))
                : href === "/admin/papers/review-queue"
                ? pathname === "/admin/papers/review-queue" || pathname.startsWith("/admin/papers/review/")
                : href === "/admin/papers/feedback-received"
                ? pathname === "/admin/papers/feedback-received" || pathname.startsWith("/admin/papers/feedback/")
                : pathname === href || pathname.startsWith(href + "/");
              return (
                <Link
                  key={href}
                  href={href}
                  className={cn(
                    "relative flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-xs font-semibold transition-all text-left outline-none cursor-pointer",
                    active
                      ? "text-primary font-bold bg-primary/10 border border-primary/20 shadow-2xs"
                      : "text-muted-foreground hover:text-foreground hover:bg-card/60"
                  )}
                >
                  <Icon
                    className={cn(
                      "h-4 w-4 shrink-0 transition-colors",
                      active ? "text-primary" : "text-muted-foreground"
                    )}
                  />
                  <span className="truncate">{label}</span>
                </Link>
              );
            })}
          </nav>

          <div className="px-4 py-3 border-t border-border/40">
            <p className="text-[10px] text-muted-foreground/60 text-center tracking-wide font-medium">
              Rishihood University Examination System
            </p>
          </div>
        </aside>

        {/* Floating Expand Tab when sidebar is collapsed */}
        {!sidebarOpen && (
          <button
            type="button"
            onClick={toggleSidebar}
            title="Expand navigation"
            aria-label="Expand navigation"
            className="hidden md:flex fixed left-0 top-[72px] z-30 h-9 w-7 items-center justify-center rounded-r-xl border border-l-0 border-slate-300/80 bg-white/95 backdrop-blur-md text-slate-600 hover:text-slate-900 shadow-sm transition-colors cursor-pointer"
          >
            <PanelLeftOpen className="h-3.5 w-3.5" />
          </button>
        )}

        {/* Content Area */}
        <main className="flex-1 overflow-y-auto p-4 md:p-8 min-h-0 bg-background">
          {children}
        </main>
      </div>
    </div>
  );
}
