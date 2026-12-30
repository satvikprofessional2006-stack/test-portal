export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: "student" | "admin";
}

export interface Question {
  id: number;
  order: number;
  title: string;
  statement: string;
  input_format: string;
  output_format: string;
  constraints: string;
  notes: string;
  sample_input: string;
  sample_output: string;
  sample_explanation: string;
  time_limit_ms: number;
  memory_limit_mb: number;
  marks: number;
  allowed_languages: string[] | null;
  sample_test_cases: {
    id: number;
    input_data: string;
    expected_output: string;
    explanation?: string;
  }[];
}

export interface Exam {
  id: number;
  title: string;
  instructions: string;
  duration_seconds: number;
  allowed_languages: string[];
  max_violations: number;
  require_lockdown_client: boolean;
  disconnect_grace_seconds: number;
  allow_student_recovery: boolean;
  questions: Question[];
}

export interface ExamSession {
  id: number;
  exam: number;
  student: number;
  status: "not_started" | "active" | "submitted" | "completed" | "auto_submitted" | "expired" | "timed_out" | "terminated" | "disconnected" | "recovery_required";
  seconds_remaining: number;
  expires_at: string;
  started_at: string;
  submitted_at: string | null;
  violation_count: number;
  max_violations: number;
  is_flagged: boolean;
  flag_reason: string;
  lockdown_status: string;
  last_saved_at: string | null;
  current_question_order?: number;
}

export interface RunCodeResult {
  id: number;
  verdict: string;
  stdout: string;
  stderr: string;
  compiler_output: string;
  compile_output?: string;
  exit_code: number | null;
  time_ms: number | null;
  runtime_ms?: number | null;
  memory_kb?: number;
}

export interface SubmissionTestCaseResult {
  id?: number;
  test_case_id?: number;
  passed?: boolean;
  verdict: string;
  time_ms?: number | null;
  runtime_ms?: number | null;
  memory_mb?: number | null;
  memory_kb?: number;
  stdout?: string;
  stderr?: string;
  error_message?: string;
  output_matched?: boolean;
}

export interface SubmissionResult {
  id: number;
  question?: number;
  language?: string;
  submitted_at?: string;
  verdict: string;
  score: number | string;
  passed_test_cases?: number;
  total_test_cases?: number;
  compiler_output: string;
  compile_output?: string;
  judged_at?: string | null;
  time_ms?: number;
  runtime_ms?: number;
  memory_kb?: number;
  stdout?: string;
  stderr?: string;
  test_results?: SubmissionTestCaseResult[];
  test_case_results?: SubmissionTestCaseResult[];
}

export interface DraftRecord {
  id?: number;
  question_id: number;
  language: string;
  code: string;
  is_primary_language: boolean;
  updated_at?: string;
  timestamp?: number;
}
