"use client";

import React, { useState, useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { authApi } from "@/lib/api";
import { useResetTokenStore } from "@/lib/store";
import toast from "react-hot-toast";
import { ThemeToggle } from "@/components/ThemeToggle";
import {
  Lock, Eye, EyeOff, KeyRound, AlertCircle, CheckCircle2, ArrowLeft, ArrowRight
} from "lucide-react";

function ResetPasswordContent() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [token, setToken] = useState<string | null>(null);
  const [checkedSource, setCheckedSource] = useState(false);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  useEffect(() => {
    // 1. From URL query parameter (?token=...)
    const urlToken = searchParams.get("token");
    if (urlToken && urlToken.trim()) {
      setToken(urlToken.trim());
      setCheckedSource(true);
      return;
    }

    // 2. From OTP verification in-memory store
    const inMemoryToken = useResetTokenStore.getState().otpResetToken;
    if (inMemoryToken && inMemoryToken.trim()) {
      setToken(inMemoryToken.trim());
      setCheckedSource(true);
      return;
    }

    setToken(null);
    setCheckedSource(true);
  }, [searchParams]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (!token || !token.trim()) {
      setError("Your password reset link is missing or has expired.");
      return;
    }

    if (!newPassword || !confirmPassword) {
      setError("Please fill in all password fields.");
      return;
    }

    if (newPassword.length < 8) {
      setError("New password must be at least 8 characters long.");
      return;
    }

    if (newPassword !== confirmPassword) {
      setError("New password and confirmation password do not match.");
      return;
    }

    setLoading(true);

    try {
      await authApi.confirmPasswordReset({
        token: token.trim(),
        new_password: newPassword,
        confirm_password: confirmPassword,
      });

      // Clear ephemeral in-memory token upon successful reset
      useResetTokenStore.getState().clearOtpResetToken();
      setSuccess(true);
      toast.success("Password reset successfully! Please sign in with your new password.");
    } catch (err: any) {
      const msg =
        err.response?.data?.errors?.detail ||
        err.response?.data?.errors?.token?.[0] ||
        err.response?.data?.errors?.new_password?.[0] ||
        err.response?.data?.detail ||
        "Invalid or expired password reset token. Please request a new link.";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  if (!checkedSource) {
    return (
      <div className="w-full max-w-md bg-card border border-border/80 shadow-2xl rounded-2xl p-6 sm:p-8 flex items-center justify-center">
        <span className="text-xs text-muted-foreground">Verifying link...</span>
      </div>
    );
  }

  return (
    <div className="w-full max-w-md bg-card border border-border/80 shadow-2xl rounded-2xl p-6 sm:p-8 space-y-6">
      <div className="text-center space-y-2">
        <div className="inline-flex p-3 rounded-2xl bg-primary/10 border border-primary/20 text-primary mb-1">
          <KeyRound className="h-6 w-6" />
        </div>
        <h1 className="text-2xl font-bold tracking-tight text-foreground">
          Reset Your Password
        </h1>
        <p className="text-xs sm:text-sm text-muted-foreground leading-relaxed">
          Create a new permanent password for your DHRONA Exam Portal account.
        </p>
      </div>

      {error && (
        <div className="rounded-xl bg-destructive/10 border border-destructive/25 p-3.5 text-xs text-destructive flex items-center gap-2.5">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span className="font-medium">{error}</span>
        </div>
      )}

      {success ? (
        <div className="space-y-5">
          <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/25 p-4 text-xs text-foreground space-y-2">
            <div className="flex items-center gap-2 text-emerald-600 dark:text-emerald-400 font-semibold text-sm">
              <CheckCircle2 className="h-4 w-4" />
              <span>Password Reset Complete</span>
            </div>
            <p className="text-muted-foreground leading-relaxed">
              Your password has been securely updated. All previous active sessions and reset tokens have been invalidated.
            </p>
          </div>

          <Link
            href="/login"
            className="w-full h-11 text-sm font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 shadow-md transition-all flex items-center justify-center gap-2"
          >
            <span>Sign in with New Password</span>
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      ) : !token ? (
        <div className="space-y-5">
          <div className="rounded-xl bg-destructive/10 border border-destructive/25 p-4 text-xs text-foreground space-y-2">
            <div className="flex items-center gap-2 text-destructive font-semibold text-sm">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>Reset Link Missing or Expired</span>
            </div>
            <p className="text-muted-foreground leading-relaxed">
              Your password reset link is missing or has expired.
            </p>
          </div>

          <Link
            href="/forgot-password"
            className="w-full h-11 text-sm font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 shadow-md transition-all flex items-center justify-center gap-2 cursor-pointer"
          >
            <span>Request New Reset Link</span>
            <ArrowRight className="h-4 w-4" />
          </Link>

          <div className="text-center pt-2 border-t border-border/50 text-xs">
            <Link
              href="/login"
              className="inline-flex items-center gap-1.5 text-muted-foreground hover:text-foreground transition-colors"
            >
              <ArrowLeft className="h-3 w-3" /> Back to Sign in
            </Link>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          {/* New Password */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-foreground/80 block">
              New Permanent Password
            </label>
            <div className="relative">
              <Lock className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground/60 pointer-events-none" />
              <input
                type={showPassword ? "text" : "password"}
                required
                placeholder="Minimum 8 characters"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                autoFocus
                className="w-full pl-10 pr-11 h-11 text-sm bg-background border border-border/70 text-foreground placeholder:text-muted-foreground/50 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/50 transition-all"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                className="absolute right-3.5 top-1/2 -translate-y-1/2 text-muted-foreground/60 hover:text-foreground transition-colors cursor-pointer"
                tabIndex={-1}
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Confirm Password */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-foreground/80 block">
              Confirm New Password
            </label>
            <div className="relative">
              <Lock className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground/60 pointer-events-none" />
              <input
                type={showPassword ? "text" : "password"}
                required
                placeholder="Re-enter new password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full pl-10 pr-4 h-11 text-sm bg-background border border-border/70 text-foreground placeholder:text-muted-foreground/50 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/50 transition-all"
              />
            </div>
          </div>

          <div className="p-3 bg-muted/40 border border-border/50 rounded-xl space-y-1 text-[11px] text-muted-foreground">
            <p className="font-semibold text-foreground/80">Requirements:</p>
            <ul className="list-disc list-inside space-y-0.5">
              <li className={newPassword.length >= 8 ? "text-emerald-500 font-medium" : ""}>
                Minimum 8 characters
              </li>
              <li className={newPassword && confirmPassword && newPassword === confirmPassword ? "text-emerald-500 font-medium" : ""}>
                Passwords must match
              </li>
            </ul>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full h-11 text-sm font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 shadow-md transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
          >
            {loading ? (
              <span className="flex items-center gap-2">
                <span className="h-4 w-4 rounded-full border-2 border-primary-foreground/30 border-t-primary-foreground animate-spin" />
                Updating Password...
              </span>
            ) : (
              <>
                <span>Update Password</span>
                <ArrowRight className="h-4 w-4" />
              </>
            )}
          </button>

          <div className="flex items-center justify-between pt-2 border-t border-border/50 text-xs">
            <Link
              href="/forgot-password"
              className="text-muted-foreground hover:text-foreground transition-colors"
            >
              Request new token
            </Link>
            <Link
              href="/login"
              className="inline-flex items-center gap-1 text-primary hover:underline font-medium"
            >
              <ArrowLeft className="h-3 w-3" /> Back to Sign in
            </Link>
          </div>
        </form>
      )}
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="min-h-screen w-full flex flex-col items-center justify-center bg-background p-4 sm:p-6 font-sans relative">
      <div className="absolute top-6 right-6 z-30">
        <ThemeToggle />
      </div>
      <Suspense fallback={<div className="text-muted-foreground text-sm">Loading...</div>}>
        <ResetPasswordContent />
      </Suspense>
    </div>
  );
}
