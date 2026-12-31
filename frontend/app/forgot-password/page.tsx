"use client";

import React, { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { authApi } from "@/lib/api";
import { useResetTokenStore } from "@/lib/store";
import { ThemeToggle } from "@/components/ThemeToggle";
import toast from "react-hot-toast";
import {
  Mail, ArrowLeft, ArrowRight, CheckCircle2, AlertCircle, KeyRound, Lock, Eye, EyeOff, RotateCcw, ShieldCheck
} from "lucide-react";

export default function ForgotPasswordPage() {
  const router = useRouter();
  const [step, setStep] = useState<1 | 2 | 3 | "success">(1);
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState<string[]>(["", "", "", "", "", ""]);
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState("");
  const [infoMessage, setInfoMessage] = useState("");
  const [cooldown, setCooldown] = useState(0);

  const otpInputRefs = useRef<(HTMLInputElement | null)[]>([]);

  // Cooldown countdown timer
  useEffect(() => {
    if (cooldown <= 0) return;
    const interval = setInterval(() => {
      setCooldown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(interval);
  }, [cooldown]);

  // Focus first OTP box on entering Step 2
  useEffect(() => {
    if (step === 2) {
      setTimeout(() => {
        otpInputRefs.current[0]?.focus();
      }, 100);
    }
  }, [step]);

  // ── Step 1: Request OTP ──
  const handleRequestOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    const emailValue = email.trim();
    if (!emailValue) {
      setError("Enter a valid university email address.");
      return;
    }

    const emailRegex = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/;
    if (!emailRegex.test(emailValue)) {
      setError("Enter a valid university email address.");
      return;
    }

    setError("");
    setLoading(true);

    try {
      const res = await authApi.requestPasswordResetOtp(emailValue.toLowerCase());
      if (res.data?.dispatched === true || res.data?.delivery_status === "dispatched") {
        setInfoMessage("A 6-digit verification code has been sent to your registered email address.");
        setStep(2);
        setCooldown(60);
        toast.success("Verification code dispatched.");
      } else {
        // Stay on Step 1 with safe non-enumerating instruction
        setError("Unable to send a verification code. Please make sure you're using your registered university email address.");
      }
    } catch (err: any) {
      if (err.response?.status === 429) {
        const wait = err.response?.data?.retry_after || 60;
        setCooldown(wait);
        setError(`Too many requests. Please wait ${wait} seconds before trying again.`);
      } else {
        setError("Unable to send a verification code. Please make sure you're using your registered university email address.");
      }
    } finally {
      setLoading(false);
    }
  };

  // ── Step 2: Handle Resend OTP ──
  const handleResendOtp = async () => {
    if (cooldown > 0 || resending) return;
    setError("");
    setResending(true);

    try {
      const res = await authApi.requestPasswordResetOtp(email.trim().toLowerCase());
      if (res.data?.dispatched === true || res.data?.delivery_status === "dispatched") {
        setInfoMessage("A fresh 6-digit verification code has been sent to your registered email address.");
        setCooldown(60);
        toast.success("A fresh verification code has been sent.");
      } else {
        toast.error("Unable to send verification code.");
      }
    } catch (err: any) {
      if (err.response?.status === 429) {
        const wait = err.response?.data?.retry_after || 60;
        setCooldown(wait);
        setError(`Too many requests. Please wait ${wait} seconds before trying again.`);
      } else {
        setError("Unable to send a verification code. Please make sure you're using your registered university email address.");
      }
    } finally {
      setResending(false);
    }
  };

  // ── Step 2: OTP Input Handlers ──
  const handleOtpChange = (index: number, value: string) => {
    const digit = value.replace(/\D/g, "").slice(-1);
    const newOtp = [...otp];
    newOtp[index] = digit;
    setOtp(newOtp);

    // Auto-advance to next input if digit entered
    if (digit && index < 5) {
      otpInputRefs.current[index + 1]?.focus();
    }
  };

  const handleOtpKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Backspace") {
      if (!otp[index] && index > 0) {
        otpInputRefs.current[index - 1]?.focus();
      }
    } else if (e.key === "ArrowLeft" && index > 0) {
      otpInputRefs.current[index - 1]?.focus();
    } else if (e.key === "ArrowRight" && index < 5) {
      otpInputRefs.current[index + 1]?.focus();
    }
  };

  const handleOtpPaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (!pasted) return;

    const newOtp = [...otp];
    for (let i = 0; i < 6; i++) {
      newOtp[i] = pasted[i] || "";
    }
    setOtp(newOtp);

    // Focus last filled box
    const nextIdx = Math.min(pasted.length, 5);
    otpInputRefs.current[nextIdx]?.focus();
  };

  // ── Step 2: Verify OTP ──
  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    const fullCode = otp.join("");
    if (fullCode.length !== 6) {
      setError("Please enter the complete 6-digit verification code.");
      return;
    }

    setError("");
    setLoading(true);

    try {
      const res = await authApi.verifyPasswordResetOtp({
        email: email.trim().toLowerCase(),
        code: fullCode,
      });

      const token = res.data?.reset_token;
      if (!token) {
        throw new Error("Reset authorization token was not returned.");
      }

      useResetTokenStore.getState().setOtpResetToken(token);
      setResetToken(token);
      toast.success("Verification successful. Please specify a new password.");
      router.push("/reset-password");
    } catch (err: any) {
      const msg =
        err.response?.data?.message ||
        err.response?.data?.errors?.detail ||
        err.response?.data?.errors?.code?.[0] ||
        err.response?.data?.detail ||
        "Invalid or expired verification code. Please check and try again.";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  // ── Step 3: Set New Password ──
  const handleSetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (!newPassword || !confirmPassword) {
      setError("Please fill in all password fields.");
      return;
    }

    if (newPassword.length < 8) {
      setError("New password must be at least 8 characters long.");
      return;
    }

    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setLoading(true);

    try {
      await authApi.confirmPasswordResetWithOtp({
        token: resetToken,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });

      setStep("success");
      toast.success("Password updated successfully!");
    } catch (err: any) {
      const msg =
        err.response?.data?.errors?.detail ||
        err.response?.data?.errors?.new_password?.[0] ||
        err.response?.data?.errors?.token?.[0] ||
        err.response?.data?.detail ||
        "Failed to reset password. Your reset session may have expired. Please start over.";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen w-full flex flex-col items-center justify-center bg-background p-4 sm:p-6 font-sans relative">
      <div className="absolute top-6 right-6 z-30">
        <ThemeToggle />
      </div>

      <div className="w-full max-w-md bg-card border border-border/80 shadow-2xl rounded-2xl p-6 sm:p-8 space-y-6">
        {/* Header */}
        <div className="text-center space-y-2">
          <div className="inline-flex p-3 rounded-2xl bg-primary/10 border border-primary/20 text-primary mb-1">
            <KeyRound className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            {step === 1 && "Password Recovery"}
            {step === 2 && "Enter Verification Code"}
            {step === 3 && "Set New Password"}
            {step === "success" && "Password Reset Complete"}
          </h1>
          <p className="text-xs sm:text-sm text-muted-foreground leading-relaxed">
            {step === 1 && "Enter your registered university email to receive a 6-digit OTP code."}
            {step === 2 && `Enter the 6-digit verification code sent to ${email}.`}
            {step === 3 && "Create a new permanent password for your examination account."}
            {step === "success" && "Your password has been successfully updated."}
          </p>
        </div>

        {/* Progress Dots */}
        {step !== "success" && (
          <div className="flex items-center justify-center gap-2 pt-1 pb-1">
            <div className={`h-1.5 rounded-full transition-all ${step === 1 ? "w-8 bg-primary" : "w-2 bg-primary/40"}`} />
            <div className={`h-1.5 rounded-full transition-all ${step === 2 ? "w-8 bg-primary" : "w-2 bg-primary/40"}`} />
            <div className={`h-1.5 rounded-full transition-all ${step === 3 ? "w-8 bg-primary" : "w-2 bg-primary/40"}`} />
          </div>
        )}

        {/* ── STEP 1: Email Form ── */}
        {step === 1 && (
          <form onSubmit={handleRequestOtp} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground/80 block">
                University Email Address
              </label>
              <div className="relative">
                <Mail className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground/60 pointer-events-none" />
                <input
                  type="email"
                  required
                  placeholder="name@college.edu"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    if (error) setError("");
                  }}
                  autoFocus
                  className="w-full pl-10 pr-4 h-11 text-sm bg-background border border-border/70 text-foreground placeholder:text-muted-foreground/50 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/50 transition-all"
                />
              </div>
            </div>

            {error && (
              <div className="rounded-xl bg-destructive/10 border border-destructive/25 p-3.5 text-xs text-destructive flex items-center gap-2.5">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span className="font-medium leading-relaxed">{error}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full h-11 text-sm font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 shadow-md transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
            >
              {loading ? (
                <span className="flex items-center gap-2">
                  <span className="h-4 w-4 rounded-full border-2 border-primary-foreground/30 border-t-primary-foreground animate-spin" />
                  Sending...
                </span>
              ) : (
                <>
                  <span>Request Verification Code</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>

            <div className="text-center pt-2 border-t border-border/50 text-xs">
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 text-muted-foreground hover:text-foreground transition-colors"
              >
                <ArrowLeft className="h-3 w-3" /> Back to Sign In
              </Link>
            </div>
          </form>
        )}

        {/* ── STEP 2: 6-Digit OTP Form ── */}
        {step === 2 && (
          <form onSubmit={handleVerifyOtp} className="space-y-5" noValidate>
            {infoMessage && (
              <div className="p-3 bg-primary/10 border border-primary/20 rounded-xl text-xs text-foreground/90 flex items-center gap-2.5 leading-relaxed">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-primary" />
                <span className="font-medium">{infoMessage}</span>
              </div>
            )}

            {/* 6 Digit Input Boxes */}
            <div className="space-y-2">
              <label className="text-xs font-semibold text-foreground/80 block text-center">
                6-Digit Verification Code
              </label>
              <div className="flex items-center justify-center gap-2 sm:gap-2.5" onPaste={handleOtpPaste}>
                {otp.map((digit, idx) => (
                  <input
                    key={idx}
                    ref={(el) => {
                      otpInputRefs.current[idx] = el;
                    }}
                    type="text"
                    inputMode="numeric"
                    maxLength={1}
                    value={digit}
                    onChange={(e) => handleOtpChange(idx, e.target.value)}
                    onKeyDown={(e) => handleOtpKeyDown(idx, e)}
                    className="w-11 sm:w-12 h-13 text-center text-xl font-bold font-mono bg-background border border-border/80 text-foreground rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/60 focus:border-primary transition-all shadow-xs"
                  />
                ))}
              </div>
            </div>

            {/* Resend and Cooldown Controls */}
            <div className="flex items-center justify-between text-xs pt-1">
              <button
                type="button"
                onClick={() => {
                  setStep(1);
                  setOtp(["", "", "", "", "", ""]);
                  setError("");
                }}
                className="text-muted-foreground hover:text-foreground transition-colors"
              >
                Change Email
              </button>

              <button
                type="button"
                onClick={handleResendOtp}
                disabled={cooldown > 0 || resending}
                className="inline-flex items-center gap-1.5 text-primary font-semibold hover:underline disabled:opacity-50 disabled:no-underline cursor-pointer"
              >
                {resending ? (
                  <span className="flex items-center gap-1">
                    <RotateCcw className="w-3 h-3 animate-spin" /> Sending...
                  </span>
                ) : cooldown > 0 ? (
                  <span>Resend code in {cooldown}s</span>
                ) : (
                  <span>Resend code</span>
                )}
              </button>
            </div>

            {error && (
              <div className="rounded-xl bg-destructive/10 border border-destructive/25 p-3.5 text-xs text-destructive flex items-center gap-2.5">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span className="font-medium leading-relaxed">{error}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={loading || otp.join("").length !== 6}
              className="w-full h-11 text-sm font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 shadow-md transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
            >
              {loading ? (
                <span className="flex items-center gap-2">
                  <span className="h-4 w-4 rounded-full border-2 border-primary-foreground/30 border-t-primary-foreground animate-spin" />
                  Verifying Code...
                </span>
              ) : (
                <>
                  <span>Verify & Proceed</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>

            <div className="text-center pt-2 border-t border-border/50 text-xs">
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 text-muted-foreground hover:text-foreground transition-colors"
              >
                <ArrowLeft className="h-3 w-3" /> Back to Sign In
              </Link>
            </div>
          </form>
        )}

        {/* ── STEP 3: New Password Form ── */}
        {step === 3 && (
          <form onSubmit={handleSetPassword} className="space-y-4" noValidate>
            <div className="p-3 bg-emerald-500/10 border border-emerald-500/25 rounded-xl flex items-center gap-2 text-xs text-emerald-600 dark:text-emerald-400 font-medium">
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <span>Identity verified. Enter your new permanent password.</span>
            </div>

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
                  placeholder="Re-enter password"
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

            {error && (
              <div className="rounded-xl bg-destructive/10 border border-destructive/25 p-3.5 text-xs text-destructive flex items-center gap-2.5">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span className="font-medium leading-relaxed">{error}</span>
              </div>
            )}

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
                  <span>Save New Password</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </form>
        )}

        {/* ── STEP SUCCESS: Completed ── */}
        {step === "success" && (
          <div className="space-y-5">
            <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/25 p-4 text-xs text-foreground space-y-2">
              <div className="flex items-center gap-2 text-emerald-600 dark:text-emerald-400 font-semibold text-sm">
                <CheckCircle2 className="h-4 w-4" />
                <span>Password Reset Successful</span>
              </div>
              <p className="text-muted-foreground leading-relaxed">
                Your password has been securely reset. All previous sessions and OTP tokens have been invalidated.
              </p>
            </div>

            <Link
              href="/login"
              className="w-full h-11 text-sm font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 shadow-md transition-all flex items-center justify-center gap-2"
            >
              <span>Sign In with New Password</span>
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
