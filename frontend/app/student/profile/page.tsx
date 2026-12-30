"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useAuthStore } from "@/lib/store";
import { studentProfileApi, authApi, type UserProfile } from "@/lib/api";
import toast from "react-hot-toast";
import {
  UserCircle2, GraduationCap, Mail, IdCard, Calendar,
  Building2, BookOpen, Clock, ShieldCheck, CheckCircle2,
  AlertCircle, LogOut, ChevronRight, Trophy, History,
  RefreshCw, Layers, Hash
} from "lucide-react";
import { cn } from "@/lib/utils";

// ─── Formatters ──────────────────────────────────────────────────────────────

function fmtDate(iso?: string | null) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

// ─── Info Field Tile ─────────────────────────────────────────────────────────

function ProfileField({
  icon: Icon,
  label,
  value,
  badge,
  badgeCls,
  fallback = "Not Assigned",
}: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value?: string | number | null;
  badge?: string;
  badgeCls?: string;
  fallback?: string;
}) {
  const displayVal = value !== undefined && value !== null && String(value).trim() !== "" ? String(value) : null;

  return (
    <div className="flex items-start gap-3.5 p-4 rounded-xl bg-card/40 border border-border/40 hover:border-border/70 transition-colors">
      <div className="h-9 w-9 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center shrink-0 text-primary">
        <Icon className="w-4 h-4" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">{label}</p>
        <div className="flex items-center gap-2 mt-0.5 flex-wrap">
          {displayVal ? (
            <p className="text-sm font-semibold text-foreground break-all">{displayVal}</p>
          ) : (
            <p className="text-sm font-medium text-muted-foreground/60 italic">{fallback}</p>
          )}
          {badge && (
            <span className={cn("text-[10px] font-bold px-2 py-0.5 rounded-full border", badgeCls || "bg-primary/10 text-primary border-primary/20")}>
              {badge}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

// ─── Main Component ──────────────────────────────────────────────────────────

export default function StudentProfilePage() {
  const router = useRouter();
  const { user, clearAuth, refreshToken, hasHydrated } = useAuthStore();
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Guard
  useEffect(() => {
    if (!hasHydrated) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    if (user.role !== "student") {
      router.replace("/");
      return;
    }
  }, [user, hasHydrated, router]);

  const loadProfile = useCallback(async () => {
    try {
      setLoading(true);
      setError("");
      const res = await studentProfileApi.get();
      const profileData = (res.data as any)?.data || res.data;
      setProfile(profileData);
    } catch (err: any) {
      const msg = err?.response?.data?.errors?.detail || err?.response?.data?.detail || "Failed to load candidate profile.";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user?.role === "student") {
      loadProfile();
    }
  }, [user, loadProfile]);

  const handleLogout = async () => {
    try {
      if (refreshToken) await authApi.logout(refreshToken);
    } catch {}
    clearAuth();
    router.push("/login");
  };

  if (!user) return null;

  // Use live profile or fall back to store user
  const effectiveUser = profile || (user as unknown as UserProfile);
  const scope = profile?.academic_scope;
  const initials = (effectiveUser.full_name || user.full_name || "S")
    .split(" ")
    .map((n) => n[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <div className="flex-1 max-w-5xl mx-auto w-full p-4 sm:p-6 lg:p-8 space-y-6">

      {/* ── Page Header / Breadcrumb ── */}
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-foreground flex items-center gap-2">
            <UserCircle2 className="w-6 h-6 sm:w-7 sm:h-7 text-primary" />
            Candidate Profile
          </h1>
          <p className="text-xs sm:text-sm text-muted-foreground mt-0.5">
            Verified academic identity and portal enrollment details.
          </p>
        </div>
        <button
          onClick={loadProfile}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-border/60 bg-card/60 hover:bg-muted text-xs font-semibold text-foreground transition-colors cursor-pointer disabled:opacity-50"
          title="Refresh profile"
        >
          <RefreshCw className={cn("w-3.5 h-3.5", loading && "animate-spin text-primary")} />
          <span className="hidden sm:inline">Refresh</span>
        </button>
      </div>

      {/* ── Error Banner ── */}
      {error && !loading && (
        <div className="rounded-2xl border border-destructive/30 bg-destructive/10 p-4 sm:p-5 flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-destructive shrink-0 mt-0.5" />
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold text-destructive">Unable to fetch updated profile</p>
            <p className="text-xs text-muted-foreground mt-0.5">{error}</p>
          </div>
          <button
            onClick={loadProfile}
            className="text-xs font-bold px-3 py-1.5 rounded-lg bg-destructive text-destructive-foreground hover:bg-destructive/90 transition-colors"
          >
            Retry
          </button>
        </div>
      )}

      {/* ── Loading Skeleton ── */}
      {loading ? (
        <div className="space-y-6">
          <div className="h-44 rounded-2xl bg-card/40 border border-border/40 animate-pulse" />
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[...Array(6)].map((_, i) => (
              <div key={i} className="h-20 rounded-xl bg-card/30 border border-border/30 animate-pulse" />
            ))}
          </div>
        </div>
      ) : (
        <>
          {/* ── Hero Identity Card ── */}
          <div className="rounded-2xl border border-border/60 bg-gradient-to-br from-card/80 via-card/50 to-background/80 backdrop-blur-md p-6 sm:p-8 shadow-xs relative overflow-hidden">
            {/* Background accent glow */}
            <div className="absolute -right-16 -top-16 w-56 h-56 rounded-full bg-primary/10 blur-3xl pointer-events-none" />

            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-6 relative z-10">
              <div className="flex items-center gap-4 sm:gap-5">
                {/* Large Avatar */}
                <div className="w-16 h-16 sm:w-20 sm:h-20 rounded-2xl bg-primary text-primary-foreground font-black text-xl sm:text-2xl flex items-center justify-center shadow-md shrink-0 ring-4 ring-primary/20">
                  {initials}
                </div>

                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap mb-1">
                    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-primary/10 text-primary border border-primary/20">
                      <GraduationCap className="w-3 h-3" />
                      Candidate
                    </span>
                    {effectiveUser.is_active ? (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                        <CheckCircle2 className="w-3 h-3" />
                        Active
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/10 text-rose-400 border border-rose-500/20">
                        <AlertCircle className="w-3 h-3" />
                        Inactive
                      </span>
                    )}
                  </div>

                  <h2 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground truncate">
                    {effectiveUser.full_name}
                  </h2>

                  <p className="text-xs sm:text-sm text-muted-foreground mt-0.5 flex items-center gap-1.5 truncate">
                    <Mail className="w-3.5 h-3.5 shrink-0" />
                    {effectiveUser.email}
                  </p>
                </div>
              </div>

              {/* ID Badges Summary Pill */}
              <div className="flex flex-row sm:flex-col sm:items-end gap-2 shrink-0 border-t sm:border-t-0 pt-4 sm:pt-0 border-border/40">
                {effectiveUser.enrollment_id && (
                  <div className="text-left sm:text-right">
                    <span className="text-[10px] uppercase font-semibold text-muted-foreground tracking-wider block">Enrollment ID</span>
                    <span className="font-mono text-xs sm:text-sm font-bold text-foreground bg-muted/60 px-2.5 py-1 rounded-lg border border-border/40 inline-block mt-0.5">
                      {effectiveUser.enrollment_id}
                    </span>
                  </div>
                )}
                {(effectiveUser.roll_number || scope?.roll_number) && (
                  <div className="text-left sm:text-right">
                    <span className="text-[10px] uppercase font-semibold text-muted-foreground tracking-wider block">Roll Number</span>
                    <span className="font-mono text-xs sm:text-sm font-bold text-primary bg-primary/10 px-2.5 py-1 rounded-lg border border-primary/20 inline-block mt-0.5">
                      {scope?.roll_number || effectiveUser.roll_number}
                    </span>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* ── Section: Academic Scope ── */}
          <div className="rounded-2xl border border-border/60 bg-card/30 backdrop-blur-md p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border/40">
              <div className="flex items-center gap-2">
                <Building2 className="w-4 h-4 text-primary" />
                <h3 className="text-base font-bold text-foreground">Academic Enrollment</h3>
              </div>
              <span className="text-[11px] font-semibold text-muted-foreground">Server-Authoritative</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
              <ProfileField
                icon={BookOpen}
                label="Degree / Program"
                value={scope?.program_name || scope?.program}
                badge={scope?.program ? `Code: ${scope.program}` : undefined}
                fallback="Program Not Assigned"
              />
              <ProfileField
                icon={Building2}
                label="Department"
                value={scope?.department_name || scope?.department || effectiveUser.department}
                badge={scope?.department ? `Code: ${scope.department}` : undefined}
                fallback="Department Not Assigned"
              />
              <ProfileField
                icon={Layers}
                label="Current Semester"
                value={scope?.current_semester ? `Semester ${scope.current_semester}` : null}
                fallback="—"
              />
              <ProfileField
                icon={Hash}
                label="Section"
                value={scope?.section ? `Section ${scope.section}` : null}
                fallback="—"
              />
              <ProfileField
                icon={Calendar}
                label="Academic Year"
                value={scope?.academic_year}
                fallback="—"
              />
              <ProfileField
                icon={Clock}
                label="Batch Year"
                value={scope?.batch_year || effectiveUser.batch_year}
                fallback="—"
              />
            </div>
          </div>

          {/* ── Section: Account & Security Information ── */}
          <div className="rounded-2xl border border-border/60 bg-card/30 backdrop-blur-md p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border/40">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-primary" />
                <h3 className="text-base font-bold text-foreground">Account & Security Details</h3>
              </div>
              <span className="text-[11px] font-semibold text-emerald-400 flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5" /> Verified Candidate
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
              <ProfileField
                icon={IdCard}
                label="Student Internal ID"
                value={effectiveUser.internal_id}
                fallback="—"
              />
              <ProfileField
                icon={Mail}
                label="Registered Email"
                value={effectiveUser.email}
              />
              <ProfileField
                icon={Building2}
                label="Institution"
                value={effectiveUser.institution}
                fallback="Rishihood University"
              />
              <ProfileField
                icon={Calendar}
                label="Account Created"
                value={fmtDate(effectiveUser.date_joined)}
              />
              <ProfileField
                icon={Clock}
                label="Last Login"
                value={fmtDate(effectiveUser.last_login)}
                fallback="First Session"
              />
              <ProfileField
                icon={ShieldCheck}
                label="Password Status"
                value={effectiveUser.must_change_password ? "Password Change Required" : "Secure"}
                badge={effectiveUser.must_change_password ? "Action Needed" : "Active"}
                badgeCls={effectiveUser.must_change_password ? "bg-amber-500/10 text-amber-400 border-amber-500/20" : "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"}
              />
            </div>
          </div>

          {/* ── Section: Quick Portal Hub ── */}
          <div className="rounded-2xl border border-border/60 bg-card/30 backdrop-blur-md p-5 sm:p-6 space-y-4">
            <div className="pb-3 border-b border-border/40">
              <h3 className="text-base font-bold text-foreground">Student Portal Navigation</h3>
              <p className="text-xs text-muted-foreground mt-0.5">Quick access to candidate assessment modules.</p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              <Link
                href="/student/exams"
                className="group p-4 rounded-xl bg-card/40 border border-border/40 hover:border-primary/40 hover:bg-card/70 transition-all flex items-center justify-between"
              >
                <div className="flex items-center gap-3">
                  <div className="h-9 w-9 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary group-hover:scale-105 transition-transform">
                    <BookOpen className="w-4 h-4" />
                  </div>
                  <div>
                    <p className="text-xs font-bold text-foreground">Exams</p>
                    <p className="text-[11px] text-muted-foreground">Assigned papers</p>
                  </div>
                </div>
                <ChevronRight className="w-4 h-4 text-muted-foreground group-hover:text-primary group-hover:translate-x-0.5 transition-all" />
              </Link>

              <Link
                href="/student/results"
                className="group p-4 rounded-xl bg-card/40 border border-border/40 hover:border-primary/40 hover:bg-card/70 transition-all flex items-center justify-between"
              >
                <div className="flex items-center gap-3">
                  <div className="h-9 w-9 rounded-lg bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400 group-hover:scale-105 transition-transform">
                    <Trophy className="w-4 h-4" />
                  </div>
                  <div>
                    <p className="text-xs font-bold text-foreground">Results</p>
                    <p className="text-[11px] text-muted-foreground">Published scores</p>
                  </div>
                </div>
                <ChevronRight className="w-4 h-4 text-muted-foreground group-hover:text-primary group-hover:translate-x-0.5 transition-all" />
              </Link>

              <Link
                href="/student/history"
                className="group p-4 rounded-xl bg-card/40 border border-border/40 hover:border-primary/40 hover:bg-card/70 transition-all flex items-center justify-between"
              >
                <div className="flex items-center gap-3">
                  <div className="h-9 w-9 rounded-lg bg-blue-500/10 border border-blue-500/20 flex items-center justify-center text-blue-400 group-hover:scale-105 transition-transform">
                    <History className="w-4 h-4" />
                  </div>
                  <div>
                    <p className="text-xs font-bold text-foreground">History</p>
                    <p className="text-[11px] text-muted-foreground">Submission attempts</p>
                  </div>
                </div>
                <ChevronRight className="w-4 h-4 text-muted-foreground group-hover:text-primary group-hover:translate-x-0.5 transition-all" />
              </Link>
            </div>
          </div>

          {/* ── Sign Out Session Card ── */}
          <div className="rounded-2xl border border-border/40 bg-card/20 backdrop-blur-md p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <p className="text-xs font-semibold text-foreground">Candidate Portal Session</p>
              <p className="text-[11px] text-muted-foreground mt-0.5">
                Sign out when you are finished accessing the candidate workspace from shared lab terminals.
              </p>
            </div>
            <button
              onClick={handleLogout}
              id="student-profile-logout-btn"
              className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-xs font-bold bg-destructive/10 text-destructive border border-destructive/20 hover:bg-destructive/20 transition-colors cursor-pointer shrink-0"
            >
              <LogOut className="w-3.5 h-3.5" />
              Sign Out of Portal
            </button>
          </div>
        </>
      )}
    </div>
  );
}
