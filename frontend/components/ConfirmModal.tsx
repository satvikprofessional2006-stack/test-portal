"use client";

/**
 * ConfirmModal — application-level confirmation dialog.
 *
 * Replaces all native window.confirm() calls in admin pages.
 * Unlike window.confirm(), this component:
 *   - Persists across React re-renders / state changes
 *   - Cannot be dismissed by page reload (it IS a React component)
 *   - Supports loading state during the async action
 *   - Supports a custom danger variant with red confirm button
 *
 * Usage pattern:
 *
 *   // 1. State in parent component:
 *   const [confirmModal, setConfirmModal] = useState<ConfirmModalState | null>(null);
 *
 *   // 2. Trigger it:
 *   setConfirmModal({
 *     title: "Delete Department",
 *     message: "This will remove the department and all linked programs.",
 *     confirmLabel: "Delete",
 *     variant: "danger",
 *     onConfirm: async () => {
 *       await academicApi.deleteDepartment(id);
 *       await loadAll();
 *     },
 *   });
 *
 *   // 3. Render once at the bottom of the page JSX:
 *   <ConfirmModal state={confirmModal} onClose={() => setConfirmModal(null)} />
 */

import { useState } from "react";
import { AlertTriangle, X } from "lucide-react";
import toast from "react-hot-toast";


export interface ConfirmModalState {
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  /** "danger" = red confirm button (destructive). "warning" = amber. Default = "danger". */
  variant?: "danger" | "warning" | "neutral";
  onConfirm: () => Promise<void>;
}

interface Props {
  state: ConfirmModalState | null;
  onClose: () => void;
}

export default function ConfirmModal({ state, onClose }: Props) {
  const [loading, setLoading] = useState(false);

  if (!state) return null;

  const { title, message, confirmLabel = "Confirm", cancelLabel = "Cancel", variant = "danger", onConfirm } = state;

  const handleConfirm = async () => {
    setLoading(true);
    try {
      await onConfirm();
      onClose();
    } catch (err: any) {
      // Surface backend error message as a toast; keep modal closed so user sees the toast
      const msg =
        err?.response?.data?.errors?.detail ||
        err?.response?.data?.detail ||
        (typeof err?.response?.data?.errors === "string" ? err.response.data.errors : null) ||
        err?.message ||
        "An error occurred. Please try again.";
      toast.error(msg, { duration: 6000 });
      onClose();
    } finally {
      setLoading(false);
    }
  };


  const handleBackdrop = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.target === e.currentTarget && !loading) onClose();
  };

  const iconBg =
    variant === "danger" ? "bg-rose-500/10 text-rose-500" :
    variant === "warning" ? "bg-amber-500/10 text-amber-500" :
    "bg-muted text-muted-foreground";

  const confirmBtnCls =
    variant === "danger"
      ? "bg-rose-600 hover:bg-rose-700 text-white focus:ring-rose-500/40"
      : variant === "warning"
      ? "bg-amber-500 hover:bg-amber-600 text-white focus:ring-amber-400/40"
      : "bg-primary hover:bg-primary/90 text-primary-foreground focus:ring-primary/40";

  return (
    <div
      className="fixed inset-0 z-[9999] bg-black/60 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={handleBackdrop}
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-modal-title"
    >
      <div className="w-full max-w-md bg-card border border-border rounded-2xl shadow-2xl p-6 space-y-5 animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="flex items-start gap-3">
          <div className={`shrink-0 p-2.5 rounded-xl ${iconBg}`}>
            <AlertTriangle className="h-5 w-5" />
          </div>
          <div className="flex-1 min-w-0">
            <h2
              id="confirm-modal-title"
              className="text-base font-bold text-foreground leading-tight"
            >
              {title}
            </h2>
            <p className="mt-1.5 text-sm text-muted-foreground leading-relaxed whitespace-pre-line">
              {message}
            </p>
          </div>
          {!loading && (
            <button
              type="button"
              onClick={onClose}
              className="shrink-0 p-1 text-muted-foreground hover:text-foreground rounded-lg transition-colors"
              aria-label="Close"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-1 border-t border-border/60">
          <button
            type="button"
            onClick={onClose}
            disabled={loading}
            className="px-4 py-2 text-sm font-medium rounded-xl border border-border bg-background hover:bg-muted text-foreground transition-colors disabled:opacity-50 cursor-pointer"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={handleConfirm}
            disabled={loading}
            className={`px-4 py-2 text-sm font-semibold rounded-xl transition-colors focus:outline-none focus:ring-2 disabled:opacity-60 cursor-pointer ${confirmBtnCls}`}
          >
            {loading ? (
              <span className="flex items-center gap-2">
                <svg className="animate-spin h-3.5 w-3.5" viewBox="0 0 24 24" fill="none">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
                </svg>
                Working…
              </span>
            ) : (
              confirmLabel
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
