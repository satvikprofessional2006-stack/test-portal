import axios from 'axios';
import { User, Exam, ExamSession, Question, SubmissionResult, DraftRecord } from './types';

const API_BASE_URL =
  (typeof window !== 'undefined' && (window as any).examClient?.backendUrl) ||
  ((import.meta as any).env?.VITE_BACKEND_URL) ||
  'http://127.0.0.1:8000';

const client = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

let authToken: string | null = null;

export function setAuthToken(token: string | null) {
  authToken = token;
  if (token) {
    client.defaults.headers.common['Authorization'] = `Bearer ${token}`;
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem('exam_client_token', token);
    }
  } else {
    delete client.defaults.headers.common['Authorization'];
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem('exam_client_token');
    }
  }
}

export function setBaseUrl(url: string) {
  if (url) {
    client.defaults.baseURL = url;
  }
}

// Restore token if exists
if (typeof localStorage !== 'undefined') {
  const savedToken = localStorage.getItem('exam_client_token');
  if (savedToken) {
    setAuthToken(savedToken);
  }
}

export const examApi = {
  // Handshake & Deep Link Launch Exchange (P5)
  exchangeLaunchTicket: async (ticket: string, clientVersion = '1.0.0'): Promise<{
    session_token: string;
    student: User;
    exam: Exam;
    challenge: any;
    min_version: string;
  }> => {
    const res = await client.post('/api/v1/sessions/launch-exchange/', {
      ticket,
      client_version: clientVersion,
    });
    const data = res.data.data;
    if (data.session_token) {
      setAuthToken(data.session_token);
    }
    const studentUser: User = {
      id: data.student.id,
      email: data.student.email,
      first_name: data.student.full_name ? data.student.full_name.split(' ')[0] : 'Student',
      last_name: data.student.full_name ? data.student.full_name.split(' ').slice(1).join(' ') : '',
      role: 'student',
    };
    return {
      session_token: data.session_token,
      student: studentUser,
      exam: data.exam,
      challenge: data.challenge,
      min_version: data.min_version,
    };
  },

  // Auth
  login: async (email: string, password: string): Promise<{ token: string; user: User }> => {
    const res = await client.post('/api/v1/auth/login/', { email, password });
    const data = res.data;
    const token = data.access || data.data?.tokens?.access || data.token;
    const user: User = data.data?.user || data.user || {
      id: data.user_id,
      email: data.email,
      first_name: data.full_name ? data.full_name.split(' ')[0] : 'Student',
      last_name: data.full_name ? data.full_name.split(' ').slice(1).join(' ') : '',
      role: data.role || 'student',
    };
    setAuthToken(token);
    return { token, user };
  },

  getProfile: async (): Promise<User> => {
    const res = await client.get('/api/v1/auth/me/');
    return res.data.data;
  },

  // Exams
  listStudentExams: async (): Promise<Exam[]> => {
    const res = await client.get('/api/v1/exams/my/');
    return res.data.results || res.data.data || (Array.isArray(res.data) ? res.data : []);
  },

  getExamDetail: async (examId: number): Promise<Exam> => {
    const res = await client.get(`/api/v1/exams/${examId}/detail/`);
    return res.data.data || res.data;
  },

  // Session
  getLockdownChallenge: async (examId: number): Promise<any> => {
    const res = await client.post(`/api/v1/sessions/lockdown-challenge/${examId}/`);
    return res.data.data;
  },

  enterExam: async (
    examId: number,
    lockdownStatus = 'active',
    deviceInfo = {},
    attestation?: any
  ): Promise<ExamSession> => {
    const res = await client.post(`/api/v1/sessions/enter/${examId}/`, {
      lockdown_status: lockdownStatus,
      device_info: deviceInfo,
      ...(attestation ? { attestation } : {}),
    });
    return res.data.data;
  },

  getTimer: async (): Promise<{
    seconds_remaining: number;
    status: string;
    expires_at: string;
    server_time: string;
    last_saved_at: string | null;
  }> => {
    const res = await client.get('/api/v1/sessions/timer/');
    return res.data.data;
  },

  sendHeartbeat: async (payload: {
    current_question_order?: number;
    lockdown_status?: string;
    device_info?: any;
    network_info?: any;
  }): Promise<any> => {
    const res = await client.post('/api/v1/sessions/heartbeat/', payload);
    return res.data.data;
  },

  // Autosave & Drafts
  autosave: async (payload: {
    question_id: number;
    language: string;
    code: string;
    is_primary_language?: boolean;
  }): Promise<{ last_saved_at: string }> => {
    const res = await client.post('/api/v1/sessions/autosave/', payload);
    return res.data.data;
  },

  getDrafts: async (questionId: number): Promise<DraftRecord[]> => {
    const res = await client.get(`/api/v1/sessions/drafts/${questionId}/`);
    return res.data.data || [];
  },

  // Code Execution (Queue + Polling Architecture)
  runCode: async (
    payload: {
      question_id: number;
      language: string;
      code?: string;
      source_code?: string;
      stdin?: string;
      custom_input?: string;
    },
    pollIntervalMs = 800,
    maxAttempts = 35
  ): Promise<any> => {
    const code = payload.code || payload.source_code || '';
    const stdin = payload.stdin || payload.custom_input || '';

    // 1. Post to async queue
    const queueRes = await client.post('/api/v1/submissions/run/', {
      question_id: payload.question_id,
      language: payload.language,
      code,
      stdin,
    });

    const runId = queueRes.data.data?.run_request_id;
    if (!runId) {
      throw new Error('Failed to queue run request: No run_request_id returned.');
    }

    // 2. Poll until finished
    for (let i = 0; i < maxAttempts; i++) {
      await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
      const statusRes = await client.get(`/api/v1/submissions/run/${runId}/`);
      const data = statusRes.data.data;
      if (data && data.verdict && data.verdict !== 'pending' && data.verdict !== 'running') {
        return {
          ...data,
          compile_output: data.compiler_output || '',
          runtime_ms: data.time_ms ?? 0,
        };
      }
    }
    throw new Error('Run execution timed out waiting for worker response.');
  },

  getRunStatus: async (runId: number): Promise<any> => {
    const res = await client.get(`/api/v1/submissions/run/${runId}/`);
    const data = res.data.data;
    return {
      ...data,
      compile_output: data.compiler_output || '',
      runtime_ms: data.time_ms ?? 0,
    };
  },

  // Code Submission (Queue + Polling Architecture)
  submitCode: async (
    payload: {
      question_id: number;
      language: string;
      code?: string;
      source_code?: string;
    },
    pollIntervalMs = 600,
    maxAttempts = 50,
    onProgress?: (progress: any) => void
  ): Promise<any> => {
    const code = payload.code || payload.source_code || '';

    // 1. Post to async submission queue
    const queueRes = await client.post('/api/v1/submissions/submit/', {
      question_id: payload.question_id,
      language: payload.language,
      code,
    });

    const subId = queueRes.data.data?.submission_id;
    if (!subId) {
      throw new Error('Failed to queue submission: No submission_id returned.');
    }

    // 2. Poll until judged
    for (let i = 0; i < maxAttempts; i++) {
      await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
      const statusRes = await client.get(`/api/v1/submissions/${subId}/`);
      const data = statusRes.data.data;
      if (data) {
        const enriched = {
          ...data,
          compile_output: data.compiler_output || '',
          test_case_results: data.test_results || [],
        };
        if (onProgress) {
          onProgress(enriched);
        }
        if (data.verdict && data.verdict !== 'pending' && data.verdict !== 'running') {
          return enriched;
        }
      }
    }
    throw new Error('Submission judging timed out waiting for worker response.');
  },

  getSubmissionStatus: async (submissionId: number): Promise<any> => {
    const res = await client.get(`/api/v1/submissions/${submissionId}/`);
    const data = res.data.data;
    return {
      ...data,
      compile_output: data.compiler_output || '',
      test_case_results: data.test_results || [],
    };
  },

  completeExam: async (): Promise<any> => {
    const res = await client.post('/api/v1/sessions/complete/');
    return res.data.data;
  },

  // Security Events
  logSecurityEvent: async (eventType: string, details: Record<string, any> = {}): Promise<any> => {
    const res = await client.post('/api/v1/security/events/', {
      event_type: eventType,
      details,
      timestamp: new Date().toISOString(),
    });
    return res.data.data;
  },

  // Proctor Override Authorization (Backend-verified, no hardcoded PIN)
  verifyProctorOverride: async (payload: {
    proctor_email: string;
    proctor_password: string;
    reason?: string;
  }): Promise<{
    authorized: boolean;
    proctor_name?: string;
    proctor_email?: string;
    timestamp?: string;
  }> => {
    const res = await client.post('/api/v1/security/proctor-override/', payload);
    return res.data.data;
  },
};
