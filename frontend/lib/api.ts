// Central API client — all requests go through here.
// Automatically attaches JWT token from localStorage.
// On 401, redirects to login.

import axios, { AxiosError, AxiosResponse } from "axios";

export const getBaseUrl = (): string => {
  if (typeof window !== "undefined") {
    const envUrl = process.env.NEXT_PUBLIC_API_URL;
    if (envUrl && !envUrl.includes("localhost:8000")) {
      return envUrl;
    }
    return "/api/v1";
  }
  return process.env.NEXT_PUBLIC_API_URL || "http://backend:8000/api/v1";
};

export const BASE_URL = getBaseUrl();

export const api = axios.create({
  baseURL: BASE_URL,
  headers: { "Content-Type": "application/json" },
  timeout: 15000,
});

// Attach Bearer token from localStorage on every request
api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    let token = localStorage.getItem("access_token");
    if (!token) {
      try {
        const authData = localStorage.getItem("exam-portal-auth");
        if (authData) {
          const parsed = JSON.parse(authData);
          if (parsed?.state?.accessToken) {
            token = parsed.state.accessToken;
            localStorage.setItem("access_token", token as string);
            if (parsed?.state?.refreshToken) {
              localStorage.setItem("refresh_token", parsed.state.refreshToken);
            }
          }
        }
      } catch {}
    }
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

// Fix 3: JWT refresh interceptor — attempt a single token refresh before redirecting.
// This prevents mid-exam 401 redirects caused by access token expiry on long exams.
//
// Flow:
//   1. Request fails with 401.
//   2. If a refresh_token exists, try POST /auth/refresh/.
//   3. On success: store new tokens, retry the original request.
//   4. On failure (expired/invalid refresh): clear all tokens, redirect to /login.
//
// _isRetry flag prevents infinite retry loops.

let _refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  // Only one refresh at a time (deduplicate concurrent 401s)
  if (_refreshPromise) return _refreshPromise;

  _refreshPromise = (async () => {
    try {
      const refresh = typeof window !== "undefined"
        ? localStorage.getItem("refresh_token")
        : null;
      if (!refresh) return null;

      const res = await axios.post(
        `${BASE_URL}/auth/refresh/`,
        { refresh },
        { headers: { "Content-Type": "application/json" } }
      );
      const newAccess: string = res.data?.access || res.data?.data?.access;
      const newRefresh: string | undefined = res.data?.refresh || res.data?.data?.refresh;
      if (!newAccess) return null;

      // Persist new access token and rotated refresh token
      localStorage.setItem("access_token", newAccess);
      if (newRefresh) {
        localStorage.setItem("refresh_token", newRefresh);
      }

      // Also update Zustand persisted store so the UI stays consistent
      try {
        const authData = localStorage.getItem("exam-portal-auth");
        if (authData) {
          const parsed = JSON.parse(authData);
          if (parsed?.state) {
            parsed.state.accessToken = newAccess;
            if (newRefresh) {
              parsed.state.refreshToken = newRefresh;
            }
            localStorage.setItem("exam-portal-auth", JSON.stringify(parsed));
          }
        }
      } catch {}

      return newAccess;
    } catch {
      return null;
    } finally {
      _refreshPromise = null;
    }
  })();

  return _refreshPromise;
}

function clearAuthAndRedirect() {
  if (typeof window === "undefined") return;
  localStorage.removeItem("access_token");
  localStorage.removeItem("refresh_token");
  localStorage.removeItem("user");
  localStorage.removeItem("exam-portal-auth");
  window.location.href = "/login";
}

api.interceptors.response.use(
  (response: AxiosResponse) => response,
  async (error: AxiosError & { config?: any }) => {
    const originalConfig = error.config;

    // Only attempt refresh on 401s that are NOT auth endpoints and NOT already retried
    if (
      error.response?.status === 401 &&
      originalConfig &&
      !originalConfig._isRetry &&
      !originalConfig.url?.includes("/auth/login/") &&
      !originalConfig.url?.includes("/auth/refresh/")
    ) {
      originalConfig._isRetry = true;

      const newToken = await refreshAccessToken();
      if (newToken) {
        // Retry with new token
        originalConfig.headers = originalConfig.headers ?? {};
        originalConfig.headers.Authorization = `Bearer ${newToken}`;
        return api(originalConfig);
      }

      // Refresh failed — clear session and redirect
      clearAuthAndRedirect();
    }

    return Promise.reject(error);
  }
);

// ─── Universal Question Engine Types ─────────────────────────────────────────
export type QuestionType =
  | "mcq_single"
  | "mcq_multi"
  | "true_false"
  | "fill_blank"
  | "short_answer"
  | "long_answer"
  | "numerical"
  | "coding"
  | "sql"
  | "django";

export type QuestionDifficulty = "EASY" | "MEDIUM" | "HARD";

export interface McqOption {
  id: string;
  text: string;
  is_correct?: boolean; // Admin/faculty only
}

export interface FillBlankItem {
  id?: string;
  accepted_answers?: string[]; // Admin/faculty only
  case_sensitive?: boolean;
  ignore_whitespace?: boolean;
}

export interface UniversalTypeConfig {
  // MCQ Single & Multi
  options?: McqOption[];
  shuffle_options?: boolean;
  scoring_strategy?: "all_or_nothing" | "proportional";

  // True/False
  correct_answer?: boolean; // Admin/faculty only

  // Fill Blank
  blanks?: FillBlankItem[];

  // Short Answer
  match_strategy?: "exact_normalized" | "regex" | "contains_keywords";
  accepted_answers?: string[]; // Admin/faculty only
  regex_pattern?: string; // Admin/faculty only
  keywords?: string[]; // Admin/faculty only
  case_sensitive?: boolean;

  // Long Answer
  min_words?: number;
  max_words?: number;
  rubric_guide?: string; // Admin/faculty only

  // Numerical
  correct_value?: number; // Admin/faculty only
  tolerance?: number; // Admin/faculty only
  tolerance_type?: "absolute" | "percentage"; // Admin/faculty only
  unit?: string;

  // Coding & Django Scaffold
  scaffold_mode?: "single_file" | "multi_file";
  starter_code?: Record<string, string>;
  starter_files?: Array<{
    path: string;
    content: string;
    is_protected: boolean;
  }>;
  submission_constraints?: {
    max_files?: number;
    max_file_size_bytes?: number;
    max_total_size_bytes?: number;
    max_path_length?: number;
    max_directory_depth?: number;
    allowed_extensions?: string[];
    allow_file_creation?: boolean;
  };
}

export interface UniversalAnswerPayload {
  selected_option_id?: string;
  selected_option_ids?: string[];
  selected_boolean?: boolean | null;
  answers?: Record<string, string>;
  text_answer?: string;
  numerical_value?: number | null;
  language?: string;
  code?: string;
  files?: Record<string, string>;
}

export interface UniversalAnswerDraft {
  id: number;
  session: number;
  question: number;
  question_type: QuestionType;
  answer_payload: UniversalAnswerPayload;
  created_at: string;
  updated_at: string;
}

export interface UniversalEvaluationResult {
  submission_id?: number;
  question_id: number;
  status: "queued" | "evaluating" | "graded" | "pending_review";
  verdict: string;
  score: string | number;
  max_score: string | number;
  is_correct?: boolean | null;
  feedback?: Record<string, any>;
  created_at?: string;
}

// ─── Auth ─────────────────────────────────────────────────────────────────────
export const authApi = {
  login: (email: string, password: string) =>
    api.post("/auth/login/", { email, password }),
  logout: (refresh: string) =>
    api.post("/auth/logout/", { refresh }),
  me: () => api.get("/auth/me/"),
  refresh: (refresh: string) =>
    api.post("/auth/refresh/", { refresh }),
  changePassword: (data: { current_password: string; new_password: string; confirm_password: string }) =>
    api.post("/auth/change-password/", data),
  setupPassword: (data: { token: string; new_password: string; confirm_password: string }) =>
    api.post("/auth/setup/confirm/", data),
  requestPasswordReset: (email: string) =>
    api.post("/auth/password-reset/request/", { email }),
  requestPasswordResetOtp: (email: string) =>
    api.post("/auth/password-reset/otp/request/", { email }),
  verifyPasswordResetOtp: (data: { email: string; code: string }) =>
    api.post("/auth/password-reset/otp/verify/", data),
  confirmPasswordReset: (data: { token: string; new_password: string; confirm_password: string }) =>
    api.post("/auth/password-reset/confirm/", data),
  confirmPasswordResetWithOtp: (data: { token: string; new_password: string; confirm_password: string }) =>
    api.post("/auth/password-reset/confirm/", data),
};

// ─── Exams ────────────────────────────────────────────────────────────────────
export const examsApi = {
  // Student
  myExams: () => api.get("/exams/my/"),
  examDetail: (id: number) => api.get(`/exams/${id}/detail/`),

  // Admin
  list: (params?: object) => api.get("/exams/", { params }),
  get: (id: number) => api.get(`/exams/${id}/`),
  create: (data: object) => api.post("/exams/", data),
  update: (id: number, data: object) => api.patch(`/exams/${id}/`, data),
  delete: (id: number) => api.delete(`/exams/${id}/`),
  archive: (id: number) => api.post(`/exams/${id}/archive/`),
  restore: (id: number) => api.post(`/exams/${id}/restore/`),

  // Questions
  questions: (examId: number) => api.get(`/exams/${examId}/questions/`),
  createQuestion: (examId: number, data: object) => api.post(`/exams/${examId}/questions/`, data),
  updateQuestion: (examId: number, qId: number, data: object) =>
    api.patch(`/exams/${examId}/questions/${qId}/`, data),
  deleteQuestion: (examId: number, qId: number) =>
    api.delete(`/exams/${examId}/questions/${qId}/`),

  // Test cases
  testCases: (examId: number, qId: number) =>
    api.get(`/exams/${examId}/questions/${qId}/testcases/`),
  createTestCase: (examId: number, qId: number, data: object) =>
    api.post(`/exams/${examId}/questions/${qId}/testcases/`, data),
  deleteTestCase: (examId: number, qId: number, tcId: number) =>
    api.delete(`/exams/${examId}/questions/${qId}/testcases/${tcId}/`),

  // Enrollment & results
  enrollments: (examId: number) => api.get(`/exams/${examId}/enrollments/`),
  enrollStudents: (examId: number, student_ids: number[]) =>
    api.post(`/exams/${examId}/enroll/`, { student_ids }),
  results: (examId: number) => api.get(`/exams/${examId}/results/`),
};

// ─── Sessions ─────────────────────────────────────────────────────────────────
export const sessionsApi = {
  enter: (examId: number) => api.post(`/sessions/enter/${examId}/`),
  getLaunchTicket: (examId: number) => api.post("/sessions/launch-ticket/", { exam_id: examId }),
  exchangeLaunchTicket: (ticket: string, clientVersion: string = "1.0.0") =>
    api.post("/sessions/launch-exchange/", { ticket, client_version: clientVersion }),
  timer: () => api.get("/sessions/timer/"),
  heartbeat: (data?: { current_question_order?: number }) =>
    api.post("/sessions/heartbeat/", data || {}),
  autosave: (data: { question_id: number; language: string; code: string; is_primary_language?: boolean }) =>
    api.post("/sessions/autosave/", data),
  drafts: (questionId: number) => api.get(`/sessions/drafts/${questionId}/`),
  complete: () => api.post("/sessions/complete/"),

  // Universal Answer Drafts & Submissions (All 8 types)
  saveAnswerDraft: (sessionId: number, data: { question_id: number; answer?: UniversalAnswerPayload; answer_payload?: UniversalAnswerPayload }) => {
    const payload = data.answer || data.answer_payload || {};
    return api.post(`/sessions/${sessionId}/answers/draft/`, {
      question_id: data.question_id,
      answer: payload,
    });
  },
  getAnswerDrafts: (sessionId: number, questionId?: number) =>
    api.get(`/sessions/${sessionId}/answers/drafts/`, { params: questionId ? { question_id: questionId } : {} }),
  submitAnswer: (sessionId: number, data: { question_id: number; answer?: UniversalAnswerPayload; answer_payload?: UniversalAnswerPayload }) => {
    const payload = data.answer || data.answer_payload || {};
    return api.post(`/sessions/${sessionId}/answers/submit/`, {
      question_id: data.question_id,
      answer: payload,
    });
  },

  // Admin
  activeSessions: (params?: { status?: string; exam_id?: number }) =>
    api.get("/sessions/active/", { params }),
  terminate: (sessionId: number) => api.post(`/sessions/${sessionId}/terminate/`),
  extend: (sessionId: number, minutes: number = 15) =>
    api.post(`/sessions/${sessionId}/extend/`, { minutes }),
  reset: (sessionId: number) => api.post(`/sessions/${sessionId}/reset/`),
  reopen: (sessionId: number, data?: { extra_minutes?: number; reason?: string; reset_violations?: boolean }) =>
    api.post(`/sessions/${sessionId}/reopen/`, data || {}),
  reopenEnrollment: (enrollmentId: number, data?: { extra_minutes?: number; reason?: string; reset_violations?: boolean }) =>
    api.post(`/sessions/enrollment/${enrollmentId}/reopen/`, data || {}),
};

// ─── Submissions ──────────────────────────────────────────────────────────────
export const submissionsApi = {
  run: (data: { question_id: number; language: string; code?: string; files?: Record<string, string>; stdin?: string }) =>
    api.post("/submissions/run/", data),
  runStatus: (runId: number) => api.get(`/submissions/run/${runId}/`),
  submit: (data: { question_id: number; language: string; code?: string; files?: Record<string, string> }) =>
    api.post("/submissions/submit/", data),
  status: (submissionId: number) => api.get(`/submissions/${submissionId}/`),
  mySubmissions: () => api.get("/submissions/my/"),

  // Admin
  adminList: (params?: { exam_id?: number; student_id?: number; verdict?: string }) =>
    api.get("/submissions/", { params }),
};

// ─── Security ─────────────────────────────────────────────────────────────────
export const securityApi = {
  logEvent: (event_type: string, payload?: object) =>
    api.post("/security/events/", { event_type, payload: payload || {} }),
  adminEvents: (params?: { exam_id?: number; session_id?: number; student_id?: number; severity?: string; event_type?: string }) =>
    api.get("/security/events/admin/", { params }),
};

// ─── Admin: Users ─────────────────────────────────────────────────────────────
export const usersApi = {
  list: (params?: { role?: string; search?: string; pagination?: boolean | string; page_size?: number }) =>
    api.get("/auth/users/", { params: { pagination: false, ...params } }),
  /**
   * Returns ALL faculty accounts (unpaginated) from the dedicated
   * /auth/faculty/ endpoint. Use this instead of list({role:"faculty"})
   * which is capped by the global PAGE_SIZE and will miss faculty when
   * total users exceed the page limit.
   */
  facultyList: (params?: { department?: number; search?: string }) =>
    api.get("/auth/faculty/", { params }),
  create: (data: object) => api.post("/auth/users/", data),
  /** @deprecated Use adminStudentsApi.importBulkCSV directly */
  importCSV: (file: File) => adminStudentsApi.importBulkCSV(file),
};

// ─── University Academic Hierarchy ──────────────────────────────────────────
export const academicApi = {
  // Chief Admin
  departments: () => api.get("/academic/departments/"),
  createDepartment: (data: { code: string; name: string; description?: string }) =>
    api.post("/academic/departments/", data),
  updateDepartment: (id: number, data: Partial<{ code: string; name: string; description?: string; is_active?: boolean }>) =>
    api.patch(`/academic/departments/${id}/`, data),
  deleteDepartment: (id: number, params?: { cascade?: boolean }) =>
    api.delete(`/academic/departments/${id}/`, { params }),

  programs: (deptId?: number) =>
    api.get("/academic/programs/", { params: deptId ? { department: deptId } : {} }),
  createProgram: (data: { department: number; code: string; university_enrollment_program_code?: string; name: string; degree_type?: string; total_semesters?: number }) =>
    api.post("/academic/programs/", data),
  updateProgram: (id: number, data: Partial<{ department: number; code: string; university_enrollment_program_code?: string; name: string; degree_type?: string; total_semesters?: number; is_active?: boolean }>) =>
    api.patch(`/academic/programs/${id}/`, data),
  deleteProgram: (id: number, params?: { cascade?: boolean }) =>
    api.delete(`/academic/programs/${id}/`, { params }),

  subjects: (params?: { department?: number; program?: number; semester?: number }) =>
    api.get("/academic/subjects/", { params }),
  createSubject: (data: { department: number; program?: number; code: string; name: string; semester?: number; credits?: number }) =>
    api.post("/academic/subjects/", data),
  updateSubject: (id: number, data: Partial<{ department: number; program?: number; code: string; name: string; semester?: number; credits?: number; is_active?: boolean }>) =>
    api.patch(`/academic/subjects/${id}/`, data),
  deleteSubject: (id: number, params?: { cascade?: boolean }) =>
    api.delete(`/academic/subjects/${id}/`, { params }),

  facultyAssignments: (params?: { faculty?: number; subject?: number; department?: number; program?: number; semester?: number; section?: string }) =>
    api.get("/academic/faculty-assignments/", { params }),
  createFacultyAssignment: (data: { faculty: number; department: number; program?: number; subject: number; semester?: number; section?: string; academic_year?: string }) =>
    api.post("/academic/faculty-assignments/", data),
  deleteFacultyAssignment: (id: number) =>
    api.delete(`/academic/faculty-assignments/${id}/`),

  studentEnrollments: (params?: { department?: number; program?: number; semester?: number }) =>
    api.get("/academic/student-enrollments/", { params }),
  createStudentEnrollment: (data: { student: number; department: number; program: number; current_semester: number; section?: string; roll_number?: string; academic_year?: string }) =>
    api.post("/academic/student-enrollments/", data),
  deleteStudentEnrollment: (id: number) =>
    api.delete(`/academic/student-enrollments/${id}/`),

  // Faculty scoped
  mySubjects: () => api.get("/academic/faculty/my-subjects/"),
};

// ─── Question Papers ────────────────────────────────────────────────────────
export const papersApi = {
  list: (params?: { subject?: number; status?: string; department?: number; program?: number; semester?: number; archived?: boolean; is_archived?: boolean; search?: string }) =>
    api.get("/exams/papers/", { params }),
  detail: (id: number) => api.get(`/exams/papers/${id}/`),
  create: (data: { title: string; subject: number; department?: number; program?: number; semester?: number; total_marks?: number; academic_year?: string }) =>
    api.post("/exams/papers/", data),
  update: (id: number, data: object) => api.patch(`/exams/papers/${id}/`, data),
  delete: (id: number) => api.delete(`/exams/papers/${id}/`),
  archive: (id: number) => api.post(`/exams/papers/${id}/archive/`),
  restore: (id: number) => api.post(`/exams/papers/${id}/restore/`),
  submit: (id: number) => api.post(`/exams/papers/${id}/submit/`),
  approve: (id: number, review_notes?: string) =>
    api.post(`/exams/papers/${id}/approve/`, { review_notes }),
  reject: (id: number, review_notes: string) =>
    api.post(`/exams/papers/${id}/reject/`, { review_notes }),
  newVersion: (id: number) => api.post(`/exams/papers/${id}/new-version/`),
  versions: (id: number) => api.get(`/exams/papers/${id}/versions/`),
  addQuestion: (paperId: number, data: object) =>
    api.post(`/exams/papers/${paperId}/questions/`, data),
  updateQuestion: (paperId: number, questionId: number, data: object) =>
    api.patch(`/exams/papers/${paperId}/questions/${questionId}/`, data),
  deleteQuestion: (paperId: number, questionId: number) =>
    api.delete(`/exams/papers/${paperId}/questions/${questionId}/`),
  addTestCase: (paperId: number, questionId: number, data: object) =>
    api.post(`/exams/papers/${paperId}/questions/${questionId}/testcases/`, data),
  updateTestCase: (paperId: number, questionId: number, tcId: number, data: object) =>
    api.patch(`/exams/papers/${paperId}/questions/${questionId}/testcases/${tcId}/`, data),
  deleteTestCase: (paperId: number, questionId: number, tcId: number) =>
    api.delete(`/exams/papers/${paperId}/questions/${questionId}/testcases/${tcId}/`),
  reviewQueue: () => api.get<{ success: boolean; data: any[] }>("/exams/papers/review-queue/"),
  reviewDetail: (paperId: number) => api.get<{ success: boolean; data: any }>(`/exams/papers/${paperId}/review/`),
  submitReview: (paperId: number, data: { overall_feedback?: string; question_feedbacks?: Array<{ question_id: number; comment: string }>; submit?: boolean }) =>
    api.post(`/exams/papers/${paperId}/review/`, data),
  feedbackReceivedList: () => api.get<{ success: boolean; data: any[] }>("/exams/papers/feedback-received/"),
  feedbackDetail: (paperId: number) => api.get<{ success: boolean; data: any }>(`/exams/papers/${paperId}/feedback/`),
};

// ─── Exam Assignments ───────────────────────────────────────────────────────
export const examAssignmentsApi = {
  list: (examId: number) => api.get(`/exams/${examId}/assignments/`),
  create: (examId: number, data: { department: number; program?: number; semester?: number; section?: string; academic_year?: string }) =>
    api.post(`/exams/${examId}/assignments/`, data),
  delete: (assignmentId: number) => api.delete(`/exams/assignments/${assignmentId}/`),
};

// ─── Identity & User Provisioning ───────────────────────────────────────────
export const adminUsersApi = {
  list: (params?: {
    role?: string;
    is_active?: boolean;
    status?: string;
    search?: string;
    page?: number;
    page_size?: number;
    pagination?: boolean | string;
    department_id?: number | string;
    program_id?: number | string;
  }) => api.get("/auth/users/", { params }),
  detail: (id: number) => api.get(`/auth/users/${id}/`),
  activate: (id: number) => api.post(`/auth/users/${id}/activate/`),
  deactivate: (id: number) => api.post(`/auth/users/${id}/deactivate/`),
  offboardImpact: (id: number) => api.get(`/auth/users/${id}/offboard-impact/`),
  offboard: (id: number, data: { reason: string; paper_transfers?: any[]; assignment_transfers?: any[] }) =>
    api.post(`/auth/users/${id}/offboard/`, data),
  forcePasswordReset: (id: number) => api.post(`/auth/users/${id}/force-password-reset/`),
  delete: (id: number) => api.delete(`/auth/users/${id}/`),
  auditLogs: (params?: { user_id?: number; event_type?: string }) =>
    api.get("/auth/audit-logs/", { params }),
};

export const adminFacultyApi = {
  list: (params?: {
    search?: string;
    department_id?: number | string;
    department?: number | string;
    program_id?: number | string;
    program?: number | string;
    subject_id?: number | string;
    status?: string;
    is_active?: boolean;
  }) => api.get("/auth/faculty/", { params }),
  create: (data: {
    email: string;
    full_name: string;
    department_id: number;
    program_id?: number | null;
    subject_ids?: number[];
    semester?: number | null;
  }) => api.post("/auth/faculty/", data),
};

export const adminStudentsApi = {
  list: (params?: {
    department_id?: number | string;
    program_id?: number | string;
    semester?: number | string;
    search?: string;
    status?: string;
    is_active?: boolean;
  }) => api.get("/auth/students/", { params }),
  create: (data: {
    email: string;
    full_name: string;
    enrollment_id: string;
    department_id: number;
    program_id: number;
    semester: number;
    section?: string;
    academic_year?: string;
  }) => api.post("/auth/students/", data),
  validateBulkCSV: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.post("/auth/students/bulk-import/validate/", form, {
      headers: { "Content-Type": "multipart/form-data" },
    });
  },
  importBulkCSV: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.post("/auth/students/bulk-import/", form, {
      headers: { "Content-Type": "multipart/form-data" },
    });
  },
  get: (studentId: number) => api.get(`/auth/students/${studentId}/`),
  update: (
    studentId: number,
    data: {
      full_name?: string;
      email?: string;
      department_id?: number | null;
      program_id?: number | null;
      semester?: number | null;
      section?: string | null;
      batch_year?: number | null;
      is_active?: boolean;
    }
  ) => api.patch(`/auth/students/${studentId}/`, data),
  sendSetupEmail: (studentId: number) =>
    api.post(`/auth/students/${studentId}/send-setup-email/`),
  sendResetEmail: (studentId: number) =>
    api.post(`/auth/students/${studentId}/send-reset-email/`),
  previewBulkEmail: (
    filters: {
      department_id?: number | string;
      program_id?: number | string;
      semester?: number | string;
      section?: string;
      batch_year?: number | string;
    },
    emailType: "setup" | "reset"
  ) => api.post("/auth/students/bulk-email/preview/", { email_type: emailType, filters }),
  sendBulkEmail: (
    filters: {
      department_id?: number | string;
      program_id?: number | string;
      semester?: number | string;
      section?: string;
      batch_year?: number | string;
    },
    emailType: "setup" | "reset"
  ) => api.post("/auth/students/bulk-email/", { email_type: emailType, filters }),
  forceResetPassword: (studentId: number) =>
    api.post(`/auth/users/${studentId}/force-password-reset/`),
};

// Standalone P6 helper exports
export const sendSetupEmail = (studentId: number) => adminStudentsApi.sendSetupEmail(studentId);
export const sendResetEmail = (studentId: number) => adminStudentsApi.sendResetEmail(studentId);
export const previewBulkEmail = (
  filters: {
    department_id?: number | string;
    program_id?: number | string;
    semester?: number | string;
    section?: string;
    batch_year?: number | string;
  },
  emailType: "setup" | "reset"
) => adminStudentsApi.previewBulkEmail(filters, emailType);
export const sendBulkEmail = (
  filters: {
    department_id?: number | string;
    program_id?: number | string;
    semester?: number | string;
    section?: string;
    batch_year?: number | string;
  },
  emailType: "setup" | "reset"
) => adminStudentsApi.sendBulkEmail(filters, emailType);
export const setupPassword = (token: string, newPassword: string, confirmPassword: string) =>
  authApi.setupPassword({ token, new_password: newPassword, confirm_password: confirmPassword });
export const requestPasswordResetOtp = (email: string) => authApi.requestPasswordResetOtp(email);
export const verifyPasswordResetOtp = (email: string, code: string) => authApi.verifyPasswordResetOtp({ email, code });
export const confirmPasswordResetWithOtp = (token: string, newPassword: string, confirmPassword: string) =>
  authApi.confirmPasswordResetWithOtp({ token, new_password: newPassword, confirm_password: confirmPassword });



// ─── Phase 9: Faculty Grading Workspace ──────────────────────────────────────

export interface GradingExam {
  id: number;
  title: string;
  subject: string | null;
  subject_code: string | null;
  scheduled_start: string;
  scheduled_end: string;
  is_published: boolean;
  total_enrollments: number;
  completed_sessions: number;
  pending_manual_review_count: number;
  result_lock_status: "open" | "locked" | "published";
}

export interface GradingStudentResult {
  enrollment_id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  roll_number: string;
  section?: string;
  status: string;
  final_score: number | null;
  max_score: number;
  has_pending_manual_review: boolean;
  completed_at: string | null;
}

export interface GradingQuestionReview {
  question_id: number;
  question_order: number;
  question_title: string;
  question_type: string;
  marks: number | string;
  negative_marks: number | string;
  submission_id: number | null;
  answer_payload: Record<string, any> | null;
  verdict: string | null;
  auto_score: number | string | null;
  manual_evaluation_id: number | null;
  original_auto_score: number | string | null;
  manual_score: number | string | null;
  adjustment_delta: number | string | null;
  final_score: number | string | null;
  is_manually_graded: boolean;
  faculty_notes: string;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  requires_manual_review: boolean;
}

export interface GradingStudentDetail {
  enrollment_id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  roll_number: string;
  enrollment_status: string;
  final_score: number | string | null;
  max_score: number | string;
  computed_total_final: number | string;
  result_lock_status: "open" | "locked" | "published";
  can_modify: boolean;
  questions: GradingQuestionReview[];
}

export interface GradingAuditEntry {
  id: number;
  action_type: string;
  old_score: number | string | null;
  new_score: number | string | null;
  adjustment_amount: number | string | null;
  reason: string;
  performed_by: number;
  performed_by_name: string;
  performed_by_email: string;
  question_title: string;
  question_order: number;
  timestamp: string;
}

export const gradingApi = {
  /** Faculty: list accessible exams with grading context */
  examList: () => api.get<{ success: boolean; data: GradingExam[] }>("/grading/exams/"),

  /** Faculty: list student results for an exam */
  examResults: (examId: number) =>
    api.get<{ success: boolean; data: GradingStudentResult[] }>(`/grading/exams/${examId}/results/`),

  /** Faculty: student question-by-question review */
  studentResultDetail: (examId: number, enrollmentId: number) =>
    api.get<{ success: boolean; data: GradingStudentDetail }>(
      `/grading/exams/${examId}/results/${enrollmentId}/`
    ),

  /** Faculty: manually grade a long-answer submission */
  manualGrade: (submissionId: number, data: { manual_score: number; reason: string; faculty_notes?: string }) =>
    api.post(`/grading/submissions/${submissionId}/grade/`, data),

  /** Faculty: apply signed score adjustment to an auto-evaluated submission */
  adjustScore: (submissionId: number, data: { adjustment_delta: number; reason: string; faculty_notes?: string }) =>
    api.post(`/grading/submissions/${submissionId}/adjust/`, data),

  /** Faculty/Admin: get audit history for a submission */
  auditHistory: (submissionId: number) =>
    api.get<{ success: boolean; data: GradingAuditEntry[] }>(`/grading/submissions/${submissionId}/audit/`),

  /** Admin: get current lock status for an exam */
  getLockStatus: (examId: number) =>
    api.get(`/grading/exams/${examId}/lock/`),

  /** Admin: lock, unlock, or publish exam results */
  setLockStatus: (examId: number, action: "lock" | "unlock" | "publish", reason?: string) =>
    api.post(`/grading/exams/${examId}/lock/`, { action, reason }),

  /** Admin: override grade on a locked result */
  overrideGrade: (submissionId: number, data: { manual_score: number; reason: string; faculty_notes?: string }) =>
    api.post(`/grading/submissions/${submissionId}/override-grade/`, data),
};

export const previewApi = {
  start: (questionId: number, files: Record<string, string>) =>
    api.post("/execution/preview/start/", { question_id: questionId, files }),
  status: (questionId: number) =>
    api.get(`/execution/preview/status/?question_id=${questionId}`),
  ping: (questionId: number) =>
    api.post("/execution/preview/ping/", { question_id: questionId }),
  stop: (questionId: number) =>
    api.post("/execution/preview/stop/", { question_id: questionId }),
  /** Stage 6: Sync changed files into the running preview container. */
  sync: (questionId: number, files: Record<string, string>) =>
    api.post("/execution/preview/sync/", { question_id: questionId, files }),
  getProxyUrl: (sessionToken: string, subpath: string = "") => {
    const cleanSubpath = subpath ? (subpath.startsWith("/") ? subpath.slice(1) : subpath) : "";
    return `${BASE_URL}/preview/proxy/${sessionToken}/${cleanSubpath}`;
  },
};

export const vscodeApi = {
  start: (questionId: number, files?: Record<string, string>) =>
    api.post("/execution/vscode/start/", { question_id: questionId, files }),
  status: (questionId: number) =>
    api.get<{ status: string; port?: number; session_token?: string; connection_token?: string; message?: string }>(
      `/execution/vscode/status/?question_id=${questionId}`
    ),
  files: (questionId: number) =>
    api.get<{ files: Record<string, string>; count: number }>(
      `/execution/vscode/files/?question_id=${questionId}`
    ),
  stop: (questionId: number) =>
    api.post("/execution/vscode/stop/", { question_id: questionId }),
  getWorkspaceUrl: (sessionToken: string | number, connectionToken?: string) => {
    const tokenParam = connectionToken ? `&tkn=${encodeURIComponent(connectionToken)}` : "";
    return `/ws-proxy/vscode/${encodeURIComponent(String(sessionToken))}/?folder=/workspace${tokenParam}`;
  },
};



// ─── Student Results API ──────────────────────────────────────────────────────

/** A single published result entry in the student results list. */
export interface StudentResult {
  exam_id: number;
  exam_title: string;
  subject: string | null;
  scheduled_start: string;
  scheduled_end: string;
  marks_obtained: number | null;
  max_marks: number;
  percentage: number | null;
  /** "pass" | "fail" | null — only present when passing_score is configured */
  grade_status: "pass" | "fail" | null;
  published_at: string | null;
  enrollment_status: string;
}

/** Per-question breakdown entry in the student result detail. */
export interface StudentResultQuestion {
  order: number;
  title: string;
  question_type: string;
  marks: number;
  marks_earned: number | null;
  verdict: string | null;
}

/** Full result detail for a single exam. */
export interface StudentResultDetail extends StudentResult {
  questions: StudentResultQuestion[];
}

export const studentResultsApi = {
  /**
   * GET /api/v1/grading/student/results/
   * Returns the authenticated student's published exam results.
   */
  list: () =>
    api.get<{ success: boolean; data: StudentResult[] }>("/grading/student/results/"),

  /**
   * GET /api/v1/grading/student/results/<exam_id>/
   * Returns the student's published result for one exam with question breakdown.
   */
  detail: (examId: number) =>
    api.get<{ success: boolean; data: StudentResultDetail }>(`/grading/student/results/${examId}/`),
};

// ─── Student History API ──────────────────────────────────────────────────────

/** A single enriched submission entry in the student history list. */
export interface StudentHistoryEntry {
  submission_id: number;
  // Exam context
  exam_id: number;
  exam_title: string;
  subject: string | null;
  scheduled_start: string;
  // Question context
  question_id: number;
  question_title: string;
  question_type: string;
  question_order: number;
  marks: number;
  // Submission result
  language: string;
  verdict: string | null;
  score: number | null;
  max_score: number | null;
  passed_test_cases: number | null;
  total_test_cases: number | null;
  status: string;
  submitted_at: string;
  judged_at: string | null;
}

export interface StudentHistoryFilters {
  exam_id?: number;
  verdict?: string;
  question_type?: string;
}

export const studentHistoryApi = {
  /**
   * GET /api/v1/submissions/history/
   * Returns the authenticated student's enriched submission history.
   * All filters are optional.
   */
  list: (filters?: StudentHistoryFilters) => {
    const params = new URLSearchParams();
    if (filters?.exam_id) params.set("exam_id", String(filters.exam_id));
    if (filters?.verdict) params.set("verdict", filters.verdict);
    if (filters?.question_type) params.set("question_type", filters.question_type);
    const qs = params.toString();
    return api.get<{ success: boolean; count: number; data: StudentHistoryEntry[] }>(
      `/submissions/history/${qs ? `?${qs}` : ""}`
    );
  },
};

// ─── Student Profile API ─────────────────────────────────────────────

export interface StudentAcademicScope {
  department: string | null;
  department_name: string | null;
  program: string | null;
  program_name: string | null;
  current_semester: number | null;
  section: string | null;
  roll_number: string | null;
  academic_year: string | null;
  batch_year?: number | null;
}

export interface UserProfile {
  id: number;
  email: string;
  full_name: string;
  role: string;
  internal_id?: string | null;
  enrollment_id?: string | null;
  roll_number?: string | null;
  institution?: string | null;
  department?: string | null;
  batch_year?: number | null;
  is_active: boolean;
  must_change_password?: boolean;
  date_joined: string;
  last_login: string | null;
  academic_scope?: StudentAcademicScope | null;
}

export const studentProfileApi = {
  get: () => api.get<{ success: boolean; data: UserProfile }>("/auth/me/"),
};

// ─── Exam Client Distribution API (P5) ────────────────────────────────────────
export interface ClientReleaseInfo {
  version: string;
  min_version: string;
  download_url: string;
  direct_dmg_url: string;
  platform: string;
  supported_os: string;
  architectures: string[];
  file_size: number;
  filename: string;
  release_name: string;
}

export const clientApi = {
  getInfo: () => api.get<{ success: boolean; data: ClientReleaseInfo }>("/client/info/"),
  getDownloadUrl: () => "/api/v1/client/download/",
  getDirectDmgUrl: () => "/downloads/Institutional%20Exam%20Client-1.0.0-arm64.dmg",
};



// ─── Faculty Authoring VS Code API ───────────────────────────────────────────
export const vscodeAuthorApi = {
  start: (questionId: number, files?: Record<string, string>) =>
    api.post("/execution/vscode/author/start/", { question_id: questionId, files }),
  status: (questionId: number) =>
    api.get(`/execution/vscode/author/status/?question_id=${questionId}`),
  sync: (questionId: number) =>
    api.post("/execution/vscode/author/sync/", { question_id: questionId }),
  stop: (questionId: number) =>
    api.post("/execution/vscode/author/stop/", { question_id: questionId }),
  runTests: (questionId: number) =>
    api.post("/execution/vscode/author/test/", { question_id: questionId }),
  getWorkspaceUrl: (sessionToken: string, connectionToken?: string) => {
    const tokenParam = connectionToken ? `&tkn=${encodeURIComponent(connectionToken)}` : "";
    return `/ws-proxy/vscode/${encodeURIComponent(sessionToken)}/?folder=/workspace${tokenParam}`;
  },
  getPreviewUrl: (sessionToken: string) =>
    `/ws-proxy/vscode/${encodeURIComponent(sessionToken)}/preview/`,
};
