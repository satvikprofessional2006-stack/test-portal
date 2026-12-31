// Zustand auth store — persists to localStorage

import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface AuthUser {
  id: number;
  email: string;
  full_name: string;
  role: "student" | "admin" | "proctor" | "faculty";
  must_change_password?: boolean;
  internal_id?: string | null;
  enrollment_id?: string | null;
}

interface AuthState {
  user: AuthUser | null;
  accessToken: string | null;
  refreshToken: string | null;
  hasHydrated: boolean;
  setHasHydrated: (val: boolean) => void;
  setAuth: (user: AuthUser, access: string, refresh: string) => void;
  clearAuth: () => void;
  setPasswordChanged: () => void;
  isAdmin: () => boolean;
  isFaculty: () => boolean;
  isStudent: () => boolean;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      hasHydrated: false,
      setHasHydrated: (val: boolean) => set({ hasHydrated: val }),
      setAuth: (user, accessToken, refreshToken) => {
        if (typeof window !== "undefined") {
          localStorage.setItem("access_token", accessToken);
          localStorage.setItem("refresh_token", refreshToken);
          try {
            document.cookie = `access_token=${accessToken}; path=/; SameSite=Lax`;
            document.cookie = `jwt_access_token=${accessToken}; path=/; SameSite=Lax`;
          } catch {}
        }
        set({ user, accessToken, refreshToken });
      },
      clearAuth: () => {
        if (typeof window !== "undefined") {
          localStorage.removeItem("access_token");
          localStorage.removeItem("refresh_token");
          try {
            document.cookie = "access_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
            document.cookie = "jwt_access_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
          } catch {}
        }
        set({ user: null, accessToken: null, refreshToken: null });
      },
      setPasswordChanged: () => {
        const currentUser = get().user;
        if (currentUser) {
          set({ user: { ...currentUser, must_change_password: false } });
        }
      },
      isAdmin: () => get().user?.role === "admin",
      isFaculty: () => get().user?.role === "faculty",
      isStudent: () => get().user?.role === "student",
    }),
    {
      name: "exam-portal-auth",
      onRehydrateStorage: () => (state) => {
        state?.setHasHydrated(true);
        if (state?.accessToken && typeof window !== "undefined") {
          localStorage.setItem("access_token", state.accessToken);
          try {
            document.cookie = `access_token=${state.accessToken}; path=/; SameSite=Lax`;
            document.cookie = `jwt_access_token=${state.accessToken}; path=/; SameSite=Lax`;
          } catch {}
        }
        if (state?.refreshToken && typeof window !== "undefined") {
          localStorage.setItem("refresh_token", state.refreshToken);
        }
      },
      partialize: (state) => ({
        user: state.user,
        accessToken: state.accessToken,
        refreshToken: state.refreshToken,
      }),
    }
  )
);

// ─── Ephemeral In-Memory Store (Reset Authorization) ──────────────────────────
// Strictly in-memory React runtime store — NEVER persisted to localStorage or sessionStorage.
interface ResetTokenState {
  otpResetToken: string | null;
  setOtpResetToken: (token: string | null) => void;
  clearOtpResetToken: () => void;
}

export const useResetTokenStore = create<ResetTokenState>((set) => ({
  otpResetToken: null,
  setOtpResetToken: (token) => set({ otpResetToken: token }),
  clearOtpResetToken: () => set({ otpResetToken: null }),
}));

