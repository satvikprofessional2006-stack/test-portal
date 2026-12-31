"use client";

/**
 * Student Portal shared layout.
 *
 * Provides the top header + bottom tab navigation for all student-facing pages
 * EXCEPT the exam workspace (/student/exam/[examId]), which renders full-screen
 * and includes its own isolated chrome.
 *
 * Navigation tabs:
 *   Exams   → /student/exams
 *   Results → /student/results
 *   History → /student/history
 *   Profile → /student/profile
 */

import { useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";
import Link from "next/link";
import { useAuthStore } from "@/lib/store";
import { ThemeToggle } from "@/components/ThemeToggle";
import {
  GraduationCap, LogOut,
  BookOpen, Trophy, History, UserCircle2, Download
} from "lucide-react";
import { cn } from "@/lib/utils";

// ─── Nav items ────────────────────────────────────────────────────────────────

const NAV_ITEMS = [
  { href: "/student/exams",           label: "Exams",       Icon: BookOpen     },
  { href: "/student/download-client", label: "Exam Client", Icon: Download     },
  { href: "/student/results",         label: "Results",     Icon: Trophy       },
  { href: "/student/history",         label: "History",     Icon: History      },
  { href: "/student/profile",         label: "Profile",     Icon: UserCircle2  },
];

// ─── Layout ───────────────────────────────────────────────────────────────────

export default function StudentPortalLayout({ children }: { children: React.ReactNode }) {
  const router   = useRouter();
  const pathname = usePathname();
  const { user, clearAuth, refreshToken, hasHydrated } = useAuthStore();

  const handleLogout = async () => {
    try {
      const { authApi } = await import("@/lib/api");
      if (refreshToken) await authApi.logout(refreshToken);
    } catch {}
    clearAuth();
    router.push("/login");
  };

  // Guard: redirect non-students (only after hydration)
  useEffect(() => {
    if (!hasHydrated) return;
    if (!user) { router.replace("/login"); return; }
    if (user.role !== "student") { router.replace("/"); return; }
  }, [user, hasHydrated, router]);

  // If the current route is the exam workspace, render children with no chrome
  const isExamWorkspace = pathname === "/student/exam" || pathname?.startsWith("/student/exam/");
  if (isExamWorkspace) {
    return <>{children}</>;
  }

  if (!user) return null;

  const initials = user.full_name?.[0]?.toUpperCase() || "S";

  return (
    <div className="min-h-screen bg-background flex flex-col font-sans">

      {/* ── Top Header ── */}
      <header className="h-14 shrink-0 z-30 flex items-center justify-between bg-card/60 backdrop-blur-md text-foreground border-b border-border/60 px-5 shadow-xs transition-colors duration-200">
        {/* Left: branding */}
        <div className="flex items-center gap-3">
          <img
            src="/Rishihood_University_idxo_lfgcw_2.png"
            alt="RU Logo"
            className="h-8 w-8 object-contain"
          />
          <div>
            <p className="text-sm font-bold leading-tight tracking-tight text-foreground">RU Exam Portal</p>
            <div className="flex items-center gap-1.5">
              <GraduationCap className="h-2.5 w-2.5 text-primary" />
              <p className="text-[11px] text-primary font-semibold leading-tight">Candidate Workspace</p>
            </div>
          </div>
        </div>

        {/* Center: Desktop nav tabs (md+) */}
        <nav className="hidden md:flex items-center gap-1" aria-label="Student portal navigation">
          {NAV_ITEMS.map(({ href, label, Icon }) => {
            const active = pathname === href || pathname?.startsWith(href + "/");
            return (
              <Link
                key={href}
                href={href}
                id={`student-nav-${label.toLowerCase()}`}
                className={cn(
                  "flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold transition-all duration-150",
                  active
                    ? "bg-primary/10 text-primary border border-primary/20 shadow-xs"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted"
                )}
              >
                <Icon className="w-3.5 h-3.5" />
                {label}
              </Link>
            );
          })}
        </nav>

        {/* Right: theme + user */}
        <div className="flex items-center gap-3">
          <ThemeToggle />
          <div className="flex items-center gap-2.5 pl-2 border-l border-border/40 ml-1">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary text-primary-foreground font-bold text-xs shadow-sm shrink-0">
              {initials}
            </div>
            <span className="hidden lg:block text-xs font-semibold text-foreground">{user.full_name}</span>
            <button
              onClick={handleLogout}
              id="student-logout-btn"
              title="Sign out"
              aria-label="Log out"
              className="h-8 w-8 rounded-xl flex items-center justify-center text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors cursor-pointer"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {/* ── Page Content ── */}
      <main className="flex-1 min-h-0 pb-16 md:pb-0">
        {children}
      </main>

      {/* ── Mobile Bottom Tab Bar (< md) ── */}
      <nav
        className="md:hidden fixed bottom-0 left-0 right-0 z-30 bg-card/90 backdrop-blur-md border-t border-border/60 flex items-stretch"
        aria-label="Student portal mobile navigation"
      >
        {NAV_ITEMS.map(({ href, label, Icon }) => {
          const active = pathname === href || pathname?.startsWith(href + "/");
          return (
            <Link
              key={href}
              href={href}
              id={`student-mobile-nav-${label.toLowerCase()}`}
              className={cn(
                "flex-1 relative flex flex-col items-center justify-center py-2.5 gap-0.5 transition-colors duration-150",
                active ? "text-primary" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Icon className={cn("w-5 h-5", active && "stroke-[2.5]")} />
              <span className={cn("text-[10px] font-semibold", active && "font-bold")}>
                {label}
              </span>
              {active && (
                <span className="absolute bottom-0 w-8 h-0.5 bg-primary rounded-full" />
              )}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
