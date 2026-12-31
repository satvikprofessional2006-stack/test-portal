"use client";

import { useEffect, useState, use } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { examsApi, usersApi, sessionsApi, examAssignmentsApi, academicApi } from "@/lib/api";
import toast from "react-hot-toast";
import {
  ArrowLeft, BookOpen, Clock, Calendar, Users, Plus,
  Trash2, Edit3, CheckCircle2, AlertCircle, FileCode, Check,
  ExternalLink, BarChart2, ShieldAlert, ChevronDown, ChevronUp, Eye, EyeOff, Lock, Play,
  X, RefreshCw, PlusCircle, AlertTriangle, FileText, Save, Settings2, GraduationCap, Building2, Layers
} from "lucide-react";
import UniversalQuestionBuilder, { QuestionDataToSave, QuestionType } from "@/components/UniversalQuestionBuilder";
import UniversalQuestionPreview from "@/components/UniversalQuestionPreview";

const TYPE_BADGES: Record<string, { label: string; color: string }> = {
  mcq_single: { label: "Single Choice", color: "bg-purple-500/10 text-purple-400 border-purple-500/20" },
  mcq_multi: { label: "Multiple Select", color: "bg-amber-500/10 text-amber-400 border-amber-500/20" },
  true_false: { label: "True / False", color: "bg-cyan-500/10 text-cyan-400 border-cyan-500/20" },
  fill_blank: { label: "Fill in Blanks", color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" },
  short_answer: { label: "Short Answer", color: "bg-blue-500/10 text-blue-400 border-blue-500/20" },
  long_answer: { label: "Long Answer", color: "bg-indigo-500/10 text-indigo-400 border-indigo-500/20" },
  numerical: { label: "Numerical", color: "bg-orange-500/10 text-orange-400 border-orange-500/20" },
  coding: { label: "Coding", color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" },
  sql: { label: "SQL Query", color: "bg-teal-500/10 text-teal-400 border-teal-500/20" },
  django: { label: "Django App", color: "bg-emerald-600/10 text-emerald-300 border-emerald-600/20" },
};

const AVAILABLE_LANGUAGES = [
  { id: "python", label: "Python 3" },
  { id: "c", label: "C" },
  { id: "cpp", label: "C++17" },
  { id: "java", label: "Java 17" },
  { id: "javascript", label: "JavaScript" },
  { id: "go", label: "Go" },
  { id: "rust", label: "Rust" },
  { id: "csharp", label: "C#" },
  { id: "kotlin", label: "Kotlin" },
  { id: "typescript", label: "TypeScript" },
  { id: "r", label: "R" },
  { id: "php", label: "PHP" },
];

function toDatetimeLocal(isoString?: string | null): string {
  if (!isoString) return "";
  const d = new Date(isoString);
  if (isNaN(d.getTime())) return "";
  const pad = (n: number) => n.toString().padStart(2, "0");
  const year = d.getFullYear();
  const month = pad(d.getMonth() + 1);
  const day = pad(d.getDate());
  const hours = pad(d.getHours());
  const minutes = pad(d.getMinutes());
  return `${year}-${month}-${day}T${hours}:${minutes}`;
}

interface TestCase {
  id: number;
  input_data: string;
  expected_output: string;
  is_hidden: boolean;
  time_limit_ms: number;
  memory_limit_mb: number;
  order: number;
}

interface Question {
  id: number;
  order: number;
  title: string;
  statement: string;
  marks: number;
  negative_marks?: number;
  question_type?: string;
  type_config?: any;
  difficulty?: string;
  explanation?: string;
  input_format?: string;
  output_format?: string;
  constraints?: string;
  notes?: string;
  sample_input?: string;
  sample_output?: string;
  sample_explanation?: string;
  time_limit_ms?: number;
  memory_limit_mb?: number;
  allowed_languages?: string[];
  test_cases?: TestCase[];
}

interface Enrollment {
  id: number;
  student: number;
  student_name: string;
  student_email: string;
  roll_number: string;
  status: string;
  final_score: number | null;
  enrolled_at: string;
  session_id?: number | null;
  session_status?: string | null;
  is_flagged?: boolean;
}

interface StudentUser {
  id: number;
  email: string;
  full_name: string;
  roll_number?: string;
}

export default function ExamDetailPage({ params }: { params: Promise<{ examId: string }> }) {
  const resolvedParams = use(params);
  const examId = parseInt(resolvedParams.examId);
  const router = useRouter();

  const [exam, setExam] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<"questions" | "students" | "cohorts" | "settings">("questions");

  const [expandedQuestionIds, setExpandedQuestionIds] = useState<number[]>([]);

  const toggleExpandQuestion = (id: number) => {
    setExpandedQuestionIds((prev) =>
      prev.includes(id) ? prev.filter((qId) => qId !== id) : [...prev, id]
    );
  };

  // Universal Question Builder & Preview state
  const [showQuestionModal, setShowQuestionModal] = useState(false);
  const [editingQuestion, setEditingQuestion] = useState<any | null>(null);
  const [modalInitialType, setModalInitialType] = useState<QuestionType>("coding");
  const [previewingQuestion, setPreviewingQuestion] = useState<any | null>(null);
  const [savingQuestion, setSavingQuestion] = useState(false);

  const openCreateQuestion = (type: QuestionType = "coding") => {
    setEditingQuestion(null);
    setModalInitialType(type);
    setShowQuestionModal(true);
  };

  const openEditQuestion = (q: any) => {
    setEditingQuestion(q);
    setModalInitialType((q.question_type as QuestionType) || "coding");
    setShowQuestionModal(true);
  };

  // Enrollments & students state
  const [enrollments, setEnrollments] = useState<Enrollment[]>([]);
  const [availableStudents, setAvailableStudents] = useState<StudentUser[]>([]);
  const [showEnrollModal, setShowEnrollModal] = useState(false);
  const [selectedStudentIds, setSelectedStudentIds] = useState<number[]>([]);
  const [enrolling, setEnrolling] = useState(false);

  // Cohort Assignments state
  const [cohortAssignments, setCohortAssignments] = useState<any[]>([]);
  const [showAssignCohortModal, setShowAssignCohortModal] = useState(false);
  const [cohortDepartments, setCohortDepartments] = useState<any[]>([]);
  const [cohortPrograms, setCohortPrograms] = useState<any[]>([]);
  const [selectedCohortDept, setSelectedCohortDept] = useState<number | "">("");
  const [selectedCohortProg, setSelectedCohortProg] = useState<number | "">("");
  const [selectedCohortSem, setSelectedCohortSem] = useState<number | "">("");
  const [assigningCohort, setAssigningCohort] = useState(false);

  // Reopen Modal state
  const [reopenModalEnrollment, setReopenModalEnrollment] = useState<Enrollment | null>(null);
  const [reopenExtraMinutes, setReopenExtraMinutes] = useState<number>(15);
  const [reopenReason, setReopenReason] = useState<string>("Accidental submission / technical glitch resolved");
  const [reopenResetViolations, setReopenResetViolations] = useState<boolean>(true);
  const [reopening, setReopening] = useState(false);

  // Settings form state
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editInstructions, setEditInstructions] = useState("");
  const [editScheduledStart, setEditScheduledStart] = useState("");
  const [editScheduledEnd, setEditScheduledEnd] = useState("");
  const [editDurationMinutes, setEditDurationMinutes] = useState(60);
  const [editAllowedLanguages, setEditAllowedLanguages] = useState<string[]>([
    "python",
    "javascript",
    "cpp",
  ]);
  const [editPassingScore, setEditPassingScore] = useState<number>(40);
  const [editMaxViolations, setEditMaxViolations] = useState(5);
  const [editStrikeLimitEnabled, setEditStrikeLimitEnabled] = useState(true);
  const [editEarlyLoginMinutes, setEditEarlyLoginMinutes] = useState<number>(30);
  const [editDisconnectGraceSeconds, setEditDisconnectGraceSeconds] = useState<number>(300);
  const [editAllowStudentRecovery, setEditAllowStudentRecovery] = useState<boolean>(true);
  const [editRequireLockdownClient, setEditRequireLockdownClient] = useState<boolean>(false);
  const [editIsPublished, setEditIsPublished] = useState<boolean>(false);
  const [savingSettings, setSavingSettings] = useState(false);

  const toggleEditLanguage = (langId: string) => {
    setEditAllowedLanguages((prev) =>
      prev.includes(langId) ? prev.filter((id) => id !== langId) : [...prev, langId]
    );
  };

  const fetchExamDetails = async () => {
    try {
      setLoading(true);
      const res = await examsApi.get(examId);
      const current = res.data.data || res.data;

      if (!current || !current.id) {
        toast.error("Exam not found");
        router.push("/admin/exams");
        return;
      }

      setExam(current);
      setEditTitle(current.title || "");
      setEditDescription(current.description || "");
      setEditInstructions(current.instructions || "");
      setEditScheduledStart(toDatetimeLocal(current.scheduled_start));
      setEditScheduledEnd(toDatetimeLocal(current.scheduled_end));
      setEditDurationMinutes(
        current.duration_seconds ? Math.round(current.duration_seconds / 60) : 60
      );
      setEditAllowedLanguages(
        Array.isArray(current.allowed_languages) && current.allowed_languages.length > 0
          ? current.allowed_languages
          : ["python", "javascript", "cpp"]
      );
      setEditPassingScore(
        current.passing_score !== undefined && current.passing_score !== null
          ? Number(current.passing_score)
          : 40
      );
      const mv = current.max_violations ?? 5;
      setEditStrikeLimitEnabled(mv > 0);
      setEditMaxViolations(mv > 0 ? mv : 5);
      setEditEarlyLoginMinutes(current.early_login_minutes ?? 30);
      setEditDisconnectGraceSeconds(current.disconnect_grace_seconds ?? 300);
      setEditAllowStudentRecovery(current.allow_student_recovery ?? true);
      setEditRequireLockdownClient(current.require_lockdown_client ?? false);
      setEditIsPublished(current.is_published ?? false);

      // Load enrollments
      try {
        const enrRes = await examsApi.enrollments(examId);
        setEnrollments(enrRes.data.results || enrRes.data || []);
      } catch {}

      // Load cohort assignments
      try {
        const cohortRes = await examAssignmentsApi.list(examId);
        setCohortAssignments(cohortRes.data.results || cohortRes.data || []);
      } catch {}
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to load exam");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchExamDetails();
  }, [examId]);

  const handleTogglePublish = async () => {
    if (!exam) return;
    const questionsCount = exam.questions?.length ?? 0;
    if (!exam.is_published && questionsCount === 0) {
      toast.error("Cannot publish an examination with 0 questions. Please add questions first.");
      return;
    }
    try {
      const updated = !exam.is_published;
      await examsApi.update(exam.id, { is_published: updated });
      toast.success(updated ? "Exam published!" : "Exam saved as draft");
      setExam((prev: any) => ({ ...prev, is_published: updated }));
    } catch (err: any) {
      const errData = err.response?.data;
      const msg =
        errData?.errors?.detail ||
        (errData?.errors ? Object.values(errData.errors).flat().join(", ") : null) ||
        "Failed to update status";
      toast.error(msg);
    }
  };

  const handleSaveUniversalQuestion = async (payload: QuestionDataToSave) => {
    try {
      setSavingQuestion(true);
      if (editingQuestion) {
        await examsApi.updateQuestion(examId, editingQuestion.id, payload);
        toast.success("Question updated successfully");
      } else {
        await examsApi.createQuestion(examId, payload);
        toast.success("Question added to examination successfully");
      }
      setShowQuestionModal(false);
      setEditingQuestion(null);
      fetchExamDetails();
    } catch (err: any) {
      const errorMsg =
        err.response?.data?.errors?.detail ||
        (typeof err.response?.data?.errors === "object"
          ? JSON.stringify(err.response.data.errors)
          : "Failed to save question");
      toast.error(errorMsg);
    } finally {
      setSavingQuestion(false);
    }
  };

  const handleDeleteQuestion = async (qId: number, qTitle: string) => {
    if (!window.confirm(`Delete question "${qTitle}"?`)) return;
    try {
      await examsApi.deleteQuestion(examId, qId);
      toast.success("Question deleted");
      setExam((prev: any) => ({
        ...prev,
        questions: prev.questions.filter((q: any) => q.id !== qId),
      }));
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to delete question");
    }
  };

  const openEnrollModal = async () => {
    setShowEnrollModal(true);
    try {
      const res = await usersApi.list({ role: "student" });
      const students = res.data.results || res.data || [];
      setAvailableStudents(students);
      setSelectedStudentIds([]);
    } catch {
      toast.error("Failed to load students roster");
    }
  };

  const handleEnrollSubmit = async () => {
    if (selectedStudentIds.length === 0) {
      toast.error("Please select at least one student");
      return;
    }
    try {
      setEnrolling(true);
      await examsApi.enrollStudents(examId, selectedStudentIds);
      toast.success(`Enrolled ${selectedStudentIds.length} students!`);
      setShowEnrollModal(false);
      // Refresh enrollments
      const enrRes = await examsApi.enrollments(examId);
      setEnrollments(enrRes.data.results || enrRes.data || []);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to enroll students");
    } finally {
      setEnrolling(false);
    }
  };

  // Cohort assignment actions
  const openAssignCohortModal = async () => {
    setShowAssignCohortModal(true);
    try {
      const deptRes = await academicApi.departments();
      setCohortDepartments(deptRes.data.results || deptRes.data || []);
    } catch {
      toast.error("Failed to load departments");
    }
  };

  const handleCohortDeptChange = async (deptId: number | "") => {
    setSelectedCohortDept(deptId);
    setSelectedCohortProg("");
    setSelectedCohortSem("");
    if (!deptId) {
      setCohortPrograms([]);
      return;
    }
    try {
      const progRes = await academicApi.programs(deptId);
      setCohortPrograms(progRes.data.results || progRes.data || []);
    } catch {
      toast.error("Failed to load programs");
    }
  };

  const handleAssignCohort = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCohortDept) {
      toast.error("Please select a department");
      return;
    }
    setAssigningCohort(true);
    try {
      const payload: any = {
        department: Number(selectedCohortDept),
      };
      if (selectedCohortProg) payload.program = Number(selectedCohortProg);
      if (selectedCohortSem) payload.semester = Number(selectedCohortSem);

      await examAssignmentsApi.create(examId, payload);
      toast.success("Academic cohort assigned successfully");
      setShowAssignCohortModal(false);
      setSelectedCohortDept("");
      setSelectedCohortProg("");
      setSelectedCohortSem("");

      const cohortRes = await examAssignmentsApi.list(examId);
      setCohortAssignments(cohortRes.data.results || cohortRes.data || []);
    } catch (err: any) {
      const errData = err.response?.data;
      const msg =
        errData?.errors?.detail ||
        (errData?.errors ? Object.values(errData.errors).flat().join(", ") : null) ||
        "Failed to assign cohort";
      toast.error(msg);
    } finally {
      setAssigningCohort(false);
    }
  };

  const handleDeleteCohort = async (assignmentId: number) => {
    if (!window.confirm("Remove this academic cohort assignment?")) return;
    try {
      await examAssignmentsApi.delete(assignmentId);
      toast.success("Cohort assignment removed");
      setCohortAssignments((prev) => prev.filter((c) => c.id !== assignmentId));
    } catch (err: any) {
      const errData = err.response?.data;
      const msg =
        errData?.errors?.detail ||
        (errData?.errors ? Object.values(errData.errors).flat().join(", ") : null) ||
        "Failed to remove cohort assignment";
      toast.error(msg);
    }
  };

  const openReopenModal = (enr: Enrollment) => {
    setReopenModalEnrollment(enr);
    setReopenExtraMinutes(15);
    setReopenReason(
      enr.is_flagged
        ? "Proctor cleared flag and authorized exam resumption"
        : enr.status === "completed" || ["submitted", "completed", "auto_submitted"].includes(enr.session_status || "")
        ? "Accidental submission / technical glitch resolved"
        : "Proctor authorized exam resumption"
    );
    setReopenResetViolations(true);
  };

  const handleConfirmReopen = async () => {
    if (!reopenModalEnrollment) return;
    try {
      setReopening(true);
      if (reopenModalEnrollment.session_id) {
        await sessionsApi.reopen(reopenModalEnrollment.session_id, {
          extra_minutes: reopenExtraMinutes,
          reason: reopenReason,
          reset_violations: reopenResetViolations,
        });
      } else {
        await sessionsApi.reopenEnrollment(reopenModalEnrollment.id, {
          extra_minutes: reopenExtraMinutes,
          reason: reopenReason,
          reset_violations: reopenResetViolations,
        });
      }
      toast.success(`Exam session reopened! ${reopenModalEnrollment.student_name} can now resume.`);
      setReopenModalEnrollment(null);
      // Refresh enrollments roster immediately
      const enrRes = await examsApi.enrollments(examId);
      setEnrollments(enrRes.data.results || enrRes.data || []);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to reopen session");
    } finally {
      setReopening(false);
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editTitle.trim()) {
      toast.error("Please enter an exam title");
      return;
    }
    if (!editScheduledStart || !editScheduledEnd) {
      toast.error("Please specify both scheduled start and end times");
      return;
    }

    const startDate = new Date(editScheduledStart);
    const endDate = new Date(editScheduledEnd);

    if (isNaN(startDate.getTime()) || isNaN(endDate.getTime())) {
      toast.error("Invalid scheduled start or end date");
      return;
    }

    if (endDate <= startDate) {
      toast.error("End time must be strictly after start time");
      return;
    }

    const durationSeconds = editDurationMinutes * 60;
    const windowSeconds = (endDate.getTime() - startDate.getTime()) / 1000;
    if (durationSeconds > windowSeconds) {
      toast.error("Candidate duration cannot exceed the overall scheduled window length");
      return;
    }

    if (editAllowedLanguages.length === 0) {
      toast.error("Select at least one allowed programming language");
      return;
    }

    try {
      setSavingSettings(true);
      const payload: any = {
        title: editTitle.trim(),
        description: editDescription.trim(),
        instructions: editInstructions.trim(),
        scheduled_start: startDate.toISOString(),
        scheduled_end: endDate.toISOString(),
        duration_seconds: durationSeconds,
        allowed_languages: editAllowedLanguages,
        passing_score: editPassingScore,
        max_violations: editStrikeLimitEnabled ? editMaxViolations : 0,
        early_login_minutes: editEarlyLoginMinutes,
        disconnect_grace_seconds: editDisconnectGraceSeconds,
        allow_student_recovery: editAllowStudentRecovery,
        require_lockdown_client: editRequireLockdownClient,
        is_published: editIsPublished,
      };

      const res = await examsApi.update(examId, payload);
      const updatedExam = res.data.data || res.data;
      toast.success("Exam schedule and settings updated successfully!");
      setExam(updatedExam);
    } catch (err: any) {
      const errorMsg =
        err.response?.data?.errors?.detail ||
        (typeof err.response?.data?.errors === "object"
          ? Object.entries(err.response.data.errors)
              .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`)
              .join("; ")
          : "Failed to save settings");
      toast.error(errorMsg);
    } finally {
      setSavingSettings(false);
    }
  };

  if (loading) {
    return (
      <div className="p-8 max-w-6xl mx-auto space-y-6">
        <div className="h-8 w-48 rounded-xl skeleton" />
        <div className="h-44 rounded-2xl skeleton" />
        <div className="h-96 rounded-2xl skeleton" />
      </div>
    );
  }

  if (!exam) return null;

  const start = new Date(exam.scheduled_start);
  const end = new Date(exam.scheduled_end);
  const now = new Date();
  const isLive = exam.is_published && now >= start && now <= end;
  const questions: Question[] = exam.questions || [];

  return (
    <div className="p-8 max-w-6xl mx-auto">
      {/* Back button */}
      <Link
        href="/admin/exams"
        className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-slate-200 transition-colors mb-6"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Exams
      </Link>

      {/* Header Banner */}
      <div className="glass rounded-2xl p-6 border border-[#1e2d47] mb-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-4">
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-bold text-slate-100">{exam.title}</h1>
              {isLive ? (
                <span className="text-xs px-2.5 py-0.5 rounded-full bg-emerald-900/40 text-emerald-400 border border-emerald-600/50 flex items-center gap-1.5 animate-pulse">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" /> Live Now
                </span>
              ) : exam.is_published ? (
                <span className="text-xs px-2.5 py-0.5 rounded-full bg-blue-900/30 text-blue-400 border border-blue-700/50">
                  Published
                </span>
              ) : (
                <span className="text-xs px-2.5 py-0.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/30 font-medium">
                  Draft
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-1 max-w-2xl">{exam.description || "No description."}</p>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleTogglePublish}
              title={
                !exam.is_published && questions.length === 0
                  ? "Add at least one question before publishing"
                  : exam.is_published
                  ? "Click to unpublish"
                  : "Click to publish"
              }
              className={`text-xs px-3.5 py-2 rounded-xl border font-medium transition-all ${
                exam.is_published
                  ? "bg-slate-800/80 text-slate-300 border-slate-700 hover:bg-slate-700 cursor-pointer"
                  : questions.length === 0
                  ? "bg-slate-800/40 text-slate-500 border-slate-800 cursor-not-allowed"
                  : "bg-emerald-600/20 text-emerald-400 border-emerald-500/30 hover:bg-emerald-600/30 cursor-pointer"
              }`}
            >
              {exam.is_published ? "Unpublish (Draft)" : "Publish Exam"}
            </button>
            <Link
              href={`/admin/sessions?exam_id=${exam.id}`}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-medium bg-blue-600/20 text-blue-400 border border-blue-500/30 hover:bg-blue-600/30 transition-all"
            >
              <BarChart2 className="w-3.5 h-3.5" /> Live Monitor
            </Link>
          </div>
        </div>

        {/* Quick Info Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-4 border-t border-[#1e2d47] text-xs">
          <div>
            <p className="text-slate-500">Duration</p>
            <p className="font-semibold text-slate-200 mt-0.5">
              {Math.round(exam.duration_seconds / 60)} minutes
            </p>
          </div>
          <div>
            <p className="text-slate-500">Scheduled Time</p>
            <p className="font-semibold text-slate-200 mt-0.5">
              {start.toLocaleDateString([], { month: "short", day: "numeric" })} {start.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
            </p>
          </div>
          <div>
            <p className="text-slate-500">Questions</p>
            <p className="font-semibold text-slate-200 mt-0.5">{questions.length} problems</p>
          </div>
          <div>
            <p className="text-slate-500">Enrolled Students</p>
            <p className="font-semibold text-slate-200 mt-0.5">{enrollments.length} candidates</p>
          </div>
        </div>

        {exam.question_paper && (
          <div className="mt-3 pt-3 border-t border-[#1e2d47] flex items-center justify-between text-xs text-slate-400">
            <div className="flex items-center gap-2">
              <FileText className="w-3.5 h-3.5 text-blue-400" />
              <span>Sourced from Approved Question Paper:</span>
              <span className="font-semibold text-slate-200">
                Paper #{exam.question_paper} (v{exam.question_paper_version})
              </span>
            </div>
            <Link
              href="/admin/papers"
              className="text-blue-400 hover:text-blue-300 text-[11px] flex items-center gap-1 font-medium"
            >
              View Papers Repository →
            </Link>
          </div>
        )}
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-2 border-b border-[#1e2d47] mb-6">
        <button
          onClick={() => setActiveTab("questions")}
          className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-all flex items-center gap-2 ${
            activeTab === "questions"
              ? "border-blue-500 text-blue-400"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <BookOpen className="w-4 h-4" /> Questions ({questions.length})
        </button>
        <button
          onClick={() => setActiveTab("students")}
          className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-all flex items-center gap-2 ${
            activeTab === "students"
              ? "border-blue-500 text-blue-400"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <Users className="w-4 h-4" /> Enrolled Students ({enrollments.length})
        </button>
        <button
          onClick={() => setActiveTab("cohorts")}
          className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-all flex items-center gap-2 ${
            activeTab === "cohorts"
              ? "border-blue-500 text-blue-400"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <GraduationCap className="w-4 h-4" /> Academic Cohorts ({cohortAssignments.length})
        </button>
        <button
          onClick={() => setActiveTab("settings")}
          className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-all flex items-center gap-2 ${
            activeTab === "settings"
              ? "border-blue-500 text-blue-400"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <Edit3 className="w-4 h-4" /> Exam Settings
        </button>
      </div>

      {/* Tab: Questions */}
      {activeTab === "questions" && (
        <div className="space-y-4">
          {/* Locked Notice if exam is bound to question paper snapshot */}
          {exam.question_paper && (
            <div className="flex items-center gap-3 p-3.5 rounded-xl bg-blue-500/10 border border-blue-500/30 text-blue-300 text-xs">
              <Lock className="w-4 h-4 shrink-0 text-blue-400" />
              <span>
                <strong>Bound to Question Paper Snapshot:</strong> Questions are frozen from Question Paper #{exam.question_paper} (v{exam.question_paper_version}). Question list is immutable to preserve snapshot integrity.
              </span>
            </div>
          )}

          {/* Locked Notice if exam is live or has attempts */}
          {(isLive || exam.is_archived) && (
            <div className="flex items-center gap-3 p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs">
              <Lock className="w-4 h-4 shrink-0 text-amber-400" />
              <span>
                <strong>Editing Locked:</strong> This exam is {exam.is_archived ? "archived" : "currently live"}. Question modifications are restricted to preserve academic integrity.
              </span>
            </div>
          )}

          <div className="flex items-center justify-between">
            <p className="text-xs text-slate-400">
              Exam questions ordered by sequence. Click any question to inspect its problem statement, options, or test cases.
            </p>
            {!exam.question_paper && !isLive && !exam.is_archived && (
              <button
                type="button"
                onClick={() => openCreateQuestion("coding")}
                className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium px-4 py-2 rounded-xl transition-all shadow-md shadow-blue-900/30 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> Add Question
              </button>
            )}
          </div>

          {questions.length === 0 ? (
            <div className="glass rounded-2xl p-12 text-center border border-[#1e2d47]">
              <FileCode className="w-10 h-10 text-slate-600 mx-auto mb-2" />
              <h3 className="text-sm font-medium text-slate-200">No questions added yet</h3>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                Add questions using the Universal Question Builder (MCQ, True/False, Numerical, Short/Long Answer, or Coding).
              </p>
              {!exam.question_paper && !isLive && !exam.is_archived && (
                <button
                  type="button"
                  onClick={() => openCreateQuestion("coding")}
                  className="inline-flex items-center gap-2 mt-4 px-4 py-2 rounded-xl text-xs font-medium bg-blue-600/20 text-blue-400 border border-blue-500/30 hover:bg-blue-600/30 transition-all cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" /> Add First Question
                </button>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              {questions.map((q, idx) => {
                const isExpanded = expandedQuestionIds.includes(q.id);
                const testCaseList = q.test_cases || [];
                const badge = TYPE_BADGES[q.question_type || "coding"] || TYPE_BADGES.coding;

                return (
                  <div
                    key={q.id}
                    className={`glass rounded-2xl border transition-all ${
                      isExpanded ? "border-blue-500/50 bg-slate-900/40" : "border-[#1e2d47] hover:border-blue-500/30"
                    }`}
                  >
                    {/* Header Row */}
                    <div className="p-4 sm:p-5 flex items-center justify-between gap-4">
                      <div
                        onClick={() => toggleExpandQuestion(q.id)}
                        className="flex items-center gap-4 cursor-pointer flex-1 min-w-0"
                      >
                        <div className="w-9 h-9 rounded-xl bg-blue-600/20 text-blue-400 border border-blue-500/30 flex items-center justify-center font-bold text-xs shrink-0">
                          Q{q.order || idx + 1}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <h4 className="text-sm font-semibold text-slate-200 truncate">{q.title}</h4>
                            <span className={`px-2 py-0.5 rounded-md text-[10px] font-semibold border ${badge.color}`}>
                              {badge.label}
                            </span>
                            <span className="text-[11px] px-2 py-0.5 rounded-md bg-blue-500/10 text-blue-400 border border-blue-500/20">
                              {q.marks} Marks
                            </span>
                            {Number(q.negative_marks) > 0 && (
                              <span className="text-[11px] px-2 py-0.5 rounded-md bg-rose-500/10 text-rose-400 border border-rose-500/20">
                                -{q.negative_marks} Neg
                              </span>
                            )}
                            {(!q.question_type || q.question_type === "coding") && (
                              <span className="text-[11px] px-2 py-0.5 rounded-md bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                                {testCaseList.length} Test Cases
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-3 text-xs text-slate-500 mt-1">
                            {(!q.question_type || q.question_type === "coding") && (
                              <>
                                <span>Time Limit: {q.time_limit_ms}ms</span>
                                <span>•</span>
                                <span>Memory: {q.memory_limit_mb}MB</span>
                              </>
                            )}
                            {q.difficulty && (
                              <>
                                <span>•</span>
                                <span className="capitalize text-slate-400">{q.difficulty}</span>
                              </>
                            )}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setPreviewingQuestion(q);
                          }}
                          className="p-1.5 rounded-lg bg-blue-500/10 hover:bg-blue-500/20 text-blue-400 transition-all cursor-pointer"
                          title="Preview Question"
                        >
                          <Eye className="w-3.5 h-3.5" />
                        </button>
                        {!exam.question_paper && !isLive && !exam.is_archived && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              openEditQuestion(q);
                            }}
                            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition-all cursor-pointer"
                            title="Edit Question"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                        )}
                        <button
                          onClick={() => toggleExpandQuestion(q.id)}
                          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800/80 hover:bg-slate-700 border border-slate-700 transition-all"
                        >
                          {isExpanded ? (
                            <>
                              Collapse <ChevronUp className="w-3.5 h-3.5" />
                            </>
                          ) : (
                            <>
                              Inspect <ChevronDown className="w-3.5 h-3.5" />
                            </>
                          )}
                        </button>
                        {!exam.question_paper && !isLive && !exam.is_archived && (
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeleteQuestion(q.id, q.title);
                            }}
                            className="p-2 text-slate-500 hover:text-red-400 rounded-lg hover:bg-red-500/10 transition-colors cursor-pointer"
                            title="Delete Question"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Expandable Details Section */}
                    {isExpanded && (
                      <div className="border-t border-[#1e2d47] p-5 bg-slate-950/40 rounded-b-2xl space-y-4">
                        {q.question_type && q.question_type !== "coding" ? (
                          <UniversalQuestionPreview question={q} mode="faculty" />
                        ) : (
                          <>
                            {/* Problem Statement Preview */}
                            {q.statement && (
                              <div className="text-xs">
                                <p className="text-slate-400 font-semibold mb-1">Problem Statement:</p>
                                <p className="text-slate-300 whitespace-pre-wrap bg-slate-900/60 p-3 rounded-xl border border-slate-800/80 max-h-40 overflow-y-auto">
                                  {q.statement}
                                </p>
                              </div>
                            )}

                            {/* Test Cases Header */}
                            <div className="flex items-center justify-between pt-1">
                              <h5 className="text-xs font-bold text-slate-200 uppercase tracking-wider flex items-center gap-2">
                                <FileCode className="w-3.5 h-3.5 text-blue-400" />
                                Configured Test Cases ({testCaseList.length})
                              </h5>
                              <span className="text-[11px] text-slate-400">
                                {testCaseList.filter((tc: any) => !tc.is_hidden).length} public sample,{" "}
                                {testCaseList.filter((tc: any) => tc.is_hidden).length} hidden evaluation
                              </span>
                            </div>

                            {/* Test Cases Grid */}
                            {testCaseList.length === 0 ? (
                              <div className="p-4 rounded-xl bg-slate-900/50 border border-dashed border-slate-800 text-center text-xs text-slate-500">
                                No test cases configured yet for this question.
                              </div>
                            ) : (
                              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                                {testCaseList.map((tc: any, tcIdx: number) => (
                                  <div
                                    key={tc.id || tcIdx}
                                    className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 hover:border-slate-700 transition-all text-xs space-y-2.5"
                                  >
                                    <div className="flex items-center justify-between">
                                      <span className="font-semibold text-slate-200">
                                        Test Case #{tc.order || tcIdx + 1}
                                      </span>
                                      {tc.is_hidden ? (
                                        <span className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/30">
                                          <EyeOff className="w-3 h-3" /> Hidden (Evaluation)
                                        </span>
                                      ) : (
                                        <span className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                                          <Eye className="w-3 h-3" /> Public (Sample)
                                        </span>
                                      )}
                                    </div>

                                    {/* Input Box */}
                                    <div>
                                      <span className="text-[10px] text-slate-500 uppercase tracking-wider font-bold">Standard Input:</span>
                                      <pre className="mt-1 p-2 rounded-lg bg-slate-950 font-mono text-[11px] text-slate-300 border border-slate-800/80 whitespace-pre-wrap max-h-24 overflow-y-auto">
                                        {tc.input_data || "(Empty input)"}
                                      </pre>
                                    </div>

                                    {/* Expected Output Box */}
                                    <div>
                                      <span className="text-[10px] text-slate-500 uppercase tracking-wider font-bold">Expected Output:</span>
                                      <pre className="mt-1 p-2 rounded-lg bg-slate-950 font-mono text-[11px] text-emerald-300 border border-slate-800/80 whitespace-pre-wrap max-h-24 overflow-y-auto">
                                        {tc.expected_output || "(Empty output)"}
                                      </pre>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Tab: Enrolled Students */}
      {activeTab === "students" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-xs text-slate-400">
              Students permitted to take this exam. You can enroll candidates individually or in bulk.
            </p>
            <button
              onClick={openEnrollModal}
              className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium px-4 py-2 rounded-xl transition-all shadow-md shadow-blue-900/30"
            >
              <Plus className="w-3.5 h-3.5" /> Enroll Students
            </button>
          </div>

          {enrollments.length === 0 ? (
            <div className="glass rounded-2xl p-12 text-center border border-[#1e2d47]">
              <Users className="w-10 h-10 text-slate-600 mx-auto mb-2" />
              <h3 className="text-sm font-medium text-slate-200">No students enrolled yet</h3>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                Enroll candidates from your student roster so they can see and access this exam.
              </p>
              <button
                onClick={openEnrollModal}
                className="inline-flex items-center gap-2 mt-4 px-4 py-2 rounded-xl text-xs font-medium bg-blue-600/20 text-blue-400 border border-blue-500/30 hover:bg-blue-600/30 transition-all"
              >
                <Plus className="w-3.5 h-3.5" /> Enroll Candidates
              </button>
            </div>
          ) : (
            <div className="glass rounded-2xl overflow-hidden border border-[#1e2d47]">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#0b1220] border-b border-[#1e2d47] text-slate-400">
                  <tr>
                    <th className="px-5 py-3 font-medium">Candidate Name</th>
                    <th className="px-5 py-3 font-medium">Email</th>
                    <th className="px-5 py-3 font-medium">Roll Number</th>
                    <th className="px-5 py-3 font-medium">Status</th>
                    <th className="px-5 py-3 font-medium">Score</th>
                    <th className="px-5 py-3 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1e2d47]">
                  {enrollments.map((enr) => (
                    <tr key={enr.id} className="hover:bg-[#141c2e] transition-colors">
                      <td className="px-5 py-3.5 font-medium text-slate-200">{enr.student_name}</td>
                      <td className="px-5 py-3.5 text-slate-400 font-mono">{enr.student_email}</td>
                      <td className="px-5 py-3.5 text-slate-400 font-mono">
                        {enr.roll_number || "—"}
                      </td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span
                            className={`px-2 py-0.5 rounded text-[11px] font-medium capitalize ${
                              enr.status === "completed"
                                ? "bg-emerald-950/40 text-emerald-400 border border-emerald-800/40"
                                : enr.status === "started" || enr.status === "in_progress"
                                ? "bg-blue-950/40 text-blue-400 border border-blue-800/40"
                                : "bg-slate-800 text-slate-400 border border-slate-700"
                            }`}
                          >
                            {enr.status}
                          </span>
                          {enr.session_status && enr.session_status !== enr.status && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800/80 text-slate-400 border border-slate-700">
                              {enr.session_status}
                            </span>
                          )}
                          {enr.is_flagged && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-red-950/60 text-red-400 border border-red-800 font-semibold animate-pulse">
                              Flagged
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-5 py-3.5 font-semibold text-slate-200">
                        {enr.final_score !== null ? `${enr.final_score} pts` : "—"}
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        {(() => {
                          const isInactiveEnded =
                            enr.status === "completed" ||
                            ["submitted", "completed", "auto_submitted", "terminated", "timed_out"].includes(
                              enr.session_status || ""
                            ) ||
                            enr.is_flagged;

                          const isActive =
                            enr.session_status === "active" ||
                            (enr.status === "started" && !enr.session_status);

                          if (isInactiveEnded) {
                            return (
                              <button
                                onClick={() => openReopenModal(enr)}
                                className="px-3 py-1.5 rounded-lg text-xs font-bold bg-emerald-600/20 text-emerald-400 border border-emerald-500/40 hover:bg-emerald-600/30 transition-all inline-flex items-center gap-1.5 cursor-pointer shadow-sm hover:border-emerald-500"
                                title="Allow candidate to resume exam from where they left off"
                              >
                                <Play className="w-3 h-3 fill-emerald-400" /> Allow Resume
                              </button>
                            );
                          }

                          if (isActive) {
                            return (
                              <div className="flex items-center justify-end gap-2">
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold bg-emerald-950/40 text-emerald-400 border border-emerald-800/40">
                                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" /> Active
                                </span>
                                <button
                                  onClick={() => openReopenModal(enr)}
                                  className="px-2 py-1 rounded-lg text-[11px] font-medium bg-blue-950/40 text-blue-400 border border-blue-800/40 hover:bg-blue-900/50 transition-colors inline-flex items-center gap-1 cursor-pointer"
                                  title="Add extra time or adjust session"
                                >
                                  +Time
                                </button>
                                <Link
                                  href={`/admin/sessions?exam_id=${examId}`}
                                  className="px-2 py-1 rounded-lg text-[11px] font-medium bg-[#131c2e] text-slate-300 border border-[#1e2d47] hover:border-slate-500 transition-colors inline-flex items-center gap-1"
                                >
                                  Live View
                                </Link>
                              </div>
                            );
                          }

                          // Enrolled, not yet started
                          return (
                            <button
                              onClick={() => openReopenModal(enr)}
                              className="px-2.5 py-1 rounded-lg text-[11px] font-medium bg-slate-800 text-slate-300 border border-slate-700 hover:bg-slate-700 hover:text-white transition-all cursor-pointer inline-flex items-center gap-1"
                              title="Authorize candidate to start / sit exam"
                            >
                              <Play className="w-2.5 h-2.5" /> Start Attempt
                            </button>
                          );
                        })()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Tab: Academic Cohorts */}
      {activeTab === "cohorts" && (
        <div className="space-y-4">
          {exam.is_academic && cohortAssignments.length === 0 && (
            <div className="flex items-center gap-3 p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400" />
              <span>
                <strong>Academic Exam Requirement:</strong> This exam is marked as Academic. At least one cohort assignment is required before it can be published.
              </span>
            </div>
          )}

          <div className="flex items-center justify-between">
            <p className="text-xs text-slate-400">
              Assigned academic cohorts (departments, programs, and semesters) eligible to sit for this examination.
            </p>
            <button
              onClick={openAssignCohortModal}
              className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium px-4 py-2 rounded-xl transition-all shadow-md shadow-blue-900/30"
            >
              <Plus className="w-3.5 h-3.5" /> Assign Cohort
            </button>
          </div>

          {cohortAssignments.length === 0 ? (
            <div className="glass rounded-2xl p-12 text-center border border-[#1e2d47]">
              <GraduationCap className="w-10 h-10 text-slate-600 mx-auto mb-2" />
              <h3 className="text-sm font-medium text-slate-200">No Academic Cohorts Assigned</h3>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                Assign departments, programs, or semesters whose enrolled students will automatically be eligible for this exam.
              </p>
              <button
                onClick={openAssignCohortModal}
                className="inline-flex items-center gap-2 mt-4 px-4 py-2 rounded-xl text-xs font-medium bg-blue-600/20 text-blue-400 border border-blue-500/30 hover:bg-blue-600/30 transition-all"
              >
                <Plus className="w-3.5 h-3.5" /> Assign First Cohort
              </button>
            </div>
          ) : (
            <div className="glass rounded-2xl border border-[#1e2d47] overflow-hidden">
              <table className="w-full text-left text-xs text-slate-300">
                <thead className="bg-[#0b1220] border-b border-[#1e2d47] text-slate-400 uppercase text-[10px] tracking-wider">
                  <tr>
                    <th className="px-5 py-3 font-medium">Department</th>
                    <th className="px-5 py-3 font-medium">Program / Branch</th>
                    <th className="px-5 py-3 font-medium">Semester</th>
                    <th className="px-5 py-3 font-medium">Assigned At</th>
                    <th className="px-5 py-3 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1e2d47]">
                  {cohortAssignments.map((assignment: any) => (
                    <tr key={assignment.id} className="hover:bg-[#141c2e] transition-colors">
                      <td className="px-5 py-3.5 font-medium text-slate-200">
                        {assignment.department_name || assignment.department_code || `Dept #${assignment.department}`}
                      </td>
                      <td className="px-5 py-3.5 text-slate-300">
                        {assignment.program_name
                          ? `${assignment.program_name} (${assignment.program_code})`
                          : assignment.program
                          ? `Program #${assignment.program}`
                          : <span className="text-slate-500 italic">All Programs in Dept</span>}
                      </td>
                      <td className="px-5 py-3.5 font-mono">
                        {assignment.semester ? (
                          <span className="px-2 py-0.5 rounded bg-blue-500/10 text-blue-400 border border-blue-500/20">
                            Semester {assignment.semester}
                          </span>
                        ) : (
                          <span className="text-slate-500 italic">All Semesters</span>
                        )}
                      </td>
                      <td className="px-5 py-3.5 text-slate-500 text-[11px]">
                        {assignment.created_at ? new Date(assignment.created_at).toLocaleDateString() : "—"}
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <button
                          onClick={() => handleDeleteCohort(assignment.id)}
                          className="p-1.5 text-slate-500 hover:text-red-400 rounded-lg hover:bg-red-500/10 transition-colors"
                          title="Remove Cohort Assignment"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Tab: Settings */}
      {activeTab === "settings" && (
        <form onSubmit={handleSaveSettings} className="space-y-6 max-w-4xl">
          {/* Section 1: Examination Timing & Scheduling */}
          <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-5">
            <div className="flex items-center justify-between border-b border-[#1e2d47] pb-3">
              <div className="flex items-center gap-2">
                <Clock className="w-4 h-4 text-blue-400" />
                <h3 className="text-sm font-semibold text-slate-100">
                  Examination Timing & Scheduling
                </h3>
              </div>
              <span className="text-[11px] text-blue-400 bg-blue-500/10 px-2.5 py-0.5 rounded-full border border-blue-500/20 font-medium">
                Server-Authoritative Clock
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-blue-400" />
                  Window Opens (Start Time)
                </label>
                <input
                  type="datetime-local"
                  required
                  value={editScheduledStart}
                  onChange={(e) => setEditScheduledStart(e.target.value)}
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                />
                <p className="text-[11px] text-slate-500 mt-1">
                  Earliest moment candidates are permitted to enter and begin the exam.
                </p>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-amber-400" />
                  Window Closes (End Time)
                </label>
                <input
                  type="datetime-local"
                  required
                  value={editScheduledEnd}
                  onChange={(e) => setEditScheduledEnd(e.target.value)}
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                />
                <p className="text-[11px] text-slate-500 mt-1">
                  Hard cutoff deadline. All in-progress student sessions auto-submit when this time is reached.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-emerald-400" />
                  Candidate Duration (Minutes)
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={5}
                    max={1440}
                    required
                    value={editDurationMinutes}
                    onChange={(e) => setEditDurationMinutes(Math.max(1, parseInt(e.target.value) || 0))}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                  <span className="text-xs text-slate-400 font-mono whitespace-nowrap">
                    {Math.floor(editDurationMinutes / 60)}h {editDurationMinutes % 60}m
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  Once a student starts, their countdown timer is set to this duration (bounded by window close).
                </p>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <RefreshCw className="w-3.5 h-3.5 text-sky-400" />
                  Disconnect Grace Period (Seconds)
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={30}
                    max={3600}
                    required
                    value={editDisconnectGraceSeconds}
                    onChange={(e) => setEditDisconnectGraceSeconds(Math.max(10, parseInt(e.target.value) || 300))}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                  <span className="text-xs text-slate-400 font-mono whitespace-nowrap">
                    {Math.round(editDisconnectGraceSeconds / 60)} min
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  Allowance window for candidate reconnection before a disconnect strike is issued.
                </p>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-blue-400" />
                  Candidate Early Login Window (Minutes Prior to Start)
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    min={0}
                    max={120}
                    required
                    value={editEarlyLoginMinutes}
                    onChange={(e) => setEditEarlyLoginMinutes(Math.max(0, parseInt(e.target.value) || 0))}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                  <span className="text-xs text-slate-400 font-mono whitespace-nowrap">
                    {editEarlyLoginMinutes} mins
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  Candidates are permitted to log in and enter the exam lobby this many minutes before scheduled start time (Default: 30 minutes).
                </p>
              </div>
            </div>

            {/* Calculated Timing Summary Banner */}
            {editScheduledStart && editScheduledEnd && (
              <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 text-xs flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-slate-300">
                  <span className="text-slate-500 font-medium">Scheduled Window Span:</span>
                  <span className="font-semibold text-slate-100">
                    {(() => {
                      const s = new Date(editScheduledStart);
                      const e = new Date(editScheduledEnd);
                      if (isNaN(s.getTime()) || isNaN(e.getTime()) || e <= s) return "Invalid window";
                      const diffMins = Math.round((e.getTime() - s.getTime()) / 60000);
                      const h = Math.floor(diffMins / 60);
                      const m = diffMins % 60;
                      return `${h}h ${m}m (${diffMins} minutes total)`;
                    })()}
                  </span>
                </div>
                <div className="flex items-center gap-2 text-slate-300">
                  <span className="text-slate-500 font-medium">Candidate Test Time:</span>
                  <span className="font-semibold text-emerald-400">
                    {editDurationMinutes} minutes
                  </span>
                </div>
              </div>
            )}
          </div>

          {/* Section 2: General Information */}
          <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-4">
            <div className="flex items-center gap-2 border-b border-[#1e2d47] pb-3">
              <FileText className="w-4 h-4 text-blue-400" />
              <h3 className="text-sm font-semibold text-slate-100">General Information</h3>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">Exam Title</label>
              <input
                type="text"
                required
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">Description</label>
              <textarea
                rows={3}
                value={editDescription}
                onChange={(e) => setEditDescription(e.target.value)}
                placeholder="Institutional course details, instructions, or exam remarks..."
                className="w-full px-3.5 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Instructions for Candidates
              </label>
              <textarea
                rows={4}
                value={editInstructions}
                onChange={(e) => setEditInstructions(e.target.value)}
                placeholder="Enter rules, permissible tools, submission warnings..."
                className="w-full px-3.5 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
              />
            </div>
          </div>

          {/* Section 3: Allowed Programming Languages */}
          <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-4">
            <div className="flex items-center justify-between border-b border-[#1e2d47] pb-3">
              <div className="flex items-center gap-2">
                <FileCode className="w-4 h-4 text-blue-400" />
                <h3 className="text-sm font-semibold text-slate-100">
                  Permitted Programming Languages
                </h3>
              </div>
              <span className="text-[11px] text-slate-400">
                {editAllowedLanguages.length} selected
              </span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {AVAILABLE_LANGUAGES.map((lang) => {
                const isSelected = editAllowedLanguages.includes(lang.id);
                return (
                  <button
                    key={lang.id}
                    type="button"
                    onClick={() => toggleEditLanguage(lang.id)}
                    className={`flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium border transition-all text-left ${
                      isSelected
                        ? "bg-blue-600/20 border-blue-500 text-blue-300"
                        : "bg-[#0c1322] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                    }`}
                  >
                    <div
                      className={`w-3.5 h-3.5 rounded flex items-center justify-center border transition-all ${
                        isSelected
                          ? "bg-blue-600 border-blue-500 text-white"
                          : "border-slate-600 bg-slate-900"
                      }`}
                    >
                      {isSelected && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                    </div>
                    {lang.label}
                  </button>
                );
              })}
            </div>
            <p className="text-[11px] text-slate-500">
              Only checked languages will appear in the candidate&apos;s code editor dropdown.
            </p>
          </div>

          {/* Section 4: Security & Integrity Controls */}
          <div className="glass rounded-2xl p-6 border border-[#1e2d47] space-y-5">
            <div className="flex items-center gap-2 border-b border-[#1e2d47] pb-3">
              <ShieldAlert className="w-4 h-4 text-amber-400" />
              <h3 className="text-sm font-semibold text-slate-100">
                Security & Integrity Controls
              </h3>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
                    <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
                    Maximum Allowed Violations (Strikes)
                  </label>
                  <button
                    type="button"
                    onClick={() => setEditStrikeLimitEnabled((prev) => !prev)}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                      editStrikeLimitEnabled ? "bg-blue-600" : "bg-slate-700"
                    }`}
                    role="switch"
                    aria-checked={editStrikeLimitEnabled}
                    aria-label="Enable strike limit"
                  >
                    <span
                      className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
                        editStrikeLimitEnabled ? "translate-x-4" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>
                {editStrikeLimitEnabled ? (
                  <>
                    <input
                      type="number"
                      min={1}
                      max={50}
                      required
                      value={editMaxViolations}
                      onChange={(e) => {
                        const v = parseInt(e.target.value, 10);
                        setEditMaxViolations(Number.isNaN(v) ? 5 : Math.max(1, Math.min(50, v)));
                      }}
                      className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                    />
                    <p className="text-[11px] text-slate-500 mt-1">
                      Candidate session auto-submits and flags at this limit.
                    </p>
                  </>
                ) : (
                  <p className="text-[11px] text-emerald-400 px-3 py-2.5 rounded-xl bg-emerald-950/30 border border-emerald-800/40">
                    No strike limit — students will not be auto-submitted for violations.
                  </p>
                )}
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  Minimum Passing Score (%)
                </label>
                <input
                  type="number"
                  min={0}
                  max={100}
                  required
                  value={editPassingScore}
                  onChange={(e) => setEditPassingScore(Math.max(0, Math.min(100, parseFloat(e.target.value) || 0)))}
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                />
                <p className="text-[11px] text-slate-500 mt-1">
                  Required percentage mark to pass this examination.
                </p>
              </div>
            </div>

            {/* Checkbox Toggles */}
            <div className="space-y-3 pt-2">
              <label className="flex items-start gap-3 p-3.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] cursor-pointer hover:border-slate-700 transition-all">
                <input
                  type="checkbox"
                  checked={editAllowStudentRecovery}
                  onChange={(e) => setEditAllowStudentRecovery(e.target.checked)}
                  className="mt-0.5 rounded border-slate-700 text-blue-600 focus:ring-0"
                />
                <div className="text-xs">
                  <p className="font-semibold text-slate-200">Allow Student Session Recovery</p>
                  <p className="text-slate-500 mt-0.5">
                    Permits candidates to resume their active session if their browser crashes or network reconnects within the active window.
                  </p>
                </div>
              </label>

              <label className="flex items-start gap-3 p-3.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] cursor-pointer hover:border-slate-700 transition-all">
                <input
                  type="checkbox"
                  checked={editRequireLockdownClient}
                  onChange={(e) => setEditRequireLockdownClient(e.target.checked)}
                  className="mt-0.5 rounded border-slate-700 text-blue-600 focus:ring-0"
                />
                <div className="text-xs">
                  <div className="flex items-center gap-2">
                    <p className="font-semibold text-slate-200">Enforce macOS Assessment Mode Lockdown</p>
                    <span className="text-[10px] px-2 py-0.2 rounded bg-amber-500/20 text-amber-300 font-mono">macOS Client</span>
                  </div>
                  <p className="text-slate-500 mt-0.5">
                    Requires candidates to take the exam via the dedicated Electron macOS client with hardware Assessment Mode engaged.
                  </p>
                </div>
              </label>

              <label className="flex items-start gap-3 p-3.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] cursor-pointer hover:border-slate-700 transition-all">
                <input
                  type="checkbox"
                  checked={editIsPublished}
                  onChange={(e) => setEditIsPublished(e.target.checked)}
                  className="mt-0.5 rounded border-slate-700 text-emerald-600 focus:ring-0"
                />
                <div className="text-xs">
                  <p className="font-semibold text-slate-200">Publish Examination</p>
                  <p className="text-slate-500 mt-0.5">
                    When published, enrolled students can see this exam on their dashboard and launch it during the scheduled window.
                  </p>
                </div>
              </label>
            </div>
          </div>

          {/* Action Bar */}
          <div className="flex items-center justify-between pt-2">
            <Link
              href="/admin/exams"
              className="text-xs font-medium text-slate-400 hover:text-slate-200 transition-colors"
            >
              Cancel
            </Link>
            <button
              type="submit"
              disabled={savingSettings}
              className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-xs font-semibold px-6 py-3 rounded-xl transition-all shadow-lg shadow-blue-900/30"
            >
              <Save className="w-4 h-4" />
              {savingSettings ? "Saving Settings..." : "Save All Changes"}
            </button>
          </div>
        </form>
      )}

      {/* Enroll Students Modal */}
      {showEnrollModal && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass rounded-2xl w-full max-w-xl border border-[#1e2d47] overflow-hidden shadow-2xl flex flex-col max-h-[80vh]">
            <div className="px-6 py-4 border-b border-[#1e2d47] flex items-center justify-between">
              <div>
                <h3 className="text-base font-semibold text-slate-100">Enroll Students</h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Select registered candidates to grant exam access
                </p>
              </div>
              <button
                onClick={() => setShowEnrollModal(false)}
                className="text-slate-500 hover:text-slate-300 text-sm"
              >
                ✕
              </button>
            </div>

            <div className="p-4 flex-1 overflow-y-auto divide-y divide-[#1e2d47]">
              {availableStudents.length === 0 ? (
                <p className="text-xs text-slate-500 text-center py-6">
                  No registered student accounts found. Add students in the Students tab first.
                </p>
              ) : (
                <>
                  <div className="pb-3 flex items-center justify-between text-xs text-slate-400">
                    <span>{availableStudents.length} Students Available</span>
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedStudentIds(
                          selectedStudentIds.length === availableStudents.length
                            ? []
                            : availableStudents.map((s) => s.id)
                        )
                      }
                      className="text-blue-400 hover:text-blue-300"
                    >
                      {selectedStudentIds.length === availableStudents.length
                        ? "Deselect All"
                        : "Select All"}
                    </button>
                  </div>
                  {availableStudents.map((student) => {
                    const isSelected = selectedStudentIds.includes(student.id);
                    const alreadyEnrolled = enrollments.some((e) => e.student === student.id);

                    return (
                      <div
                        key={student.id}
                        onClick={() => {
                          if (alreadyEnrolled) return;
                          setSelectedStudentIds((prev) =>
                            isSelected
                              ? prev.filter((id) => id !== student.id)
                              : [...prev, student.id]
                          );
                        }}
                        className={`py-2.5 px-3 flex items-center justify-between rounded-xl cursor-pointer transition-colors ${
                          alreadyEnrolled
                            ? "opacity-40 cursor-not-allowed"
                            : isSelected
                            ? "bg-blue-600/10 border border-blue-500/20"
                            : "hover:bg-[#141c2e]"
                        }`}
                      >
                        <div>
                          <p className="text-xs font-semibold text-slate-200">
                            {student.full_name}{" "}
                            {student.roll_number && (
                              <span className="font-mono text-slate-500">
                                ({student.roll_number})
                              </span>
                            )}
                          </p>
                          <p className="text-[11px] text-slate-400 font-mono">{student.email}</p>
                        </div>
                        {alreadyEnrolled ? (
                          <span className="text-[10px] text-slate-500 font-medium">Already Enrolled</span>
                        ) : (
                          <div
                            className={`w-4 h-4 rounded border flex items-center justify-center ${
                              isSelected
                                ? "bg-blue-600 border-blue-500 text-white"
                                : "border-slate-600"
                            }`}
                          >
                            {isSelected && <Check className="w-3 h-3" />}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </>
              )}
            </div>

            <div className="px-6 py-4 border-t border-[#1e2d47] flex items-center justify-between">
              <span className="text-xs text-slate-400">
                {selectedStudentIds.length} candidate(s) selected
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setShowEnrollModal(false)}
                  className="px-4 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-200"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={selectedStudentIds.length === 0 || enrolling}
                  onClick={handleEnrollSubmit}
                  className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-xs font-medium px-5 py-2 rounded-xl transition-all shadow-md shadow-blue-900/30"
                >
                  {enrolling ? "Enrolling..." : "Enroll Selected"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Allow Resume Modal ── */}
      {reopenModalEnrollment && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass rounded-2xl w-full max-w-lg border border-[#1e2d47] overflow-hidden shadow-2xl">
            <div className="px-6 py-4 border-b border-[#1e2d47] flex items-center justify-between bg-[#0b1220]">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-xl bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 flex items-center justify-center">
                  <Play className="w-4 h-4 fill-emerald-400" />
                </div>
                <div>
                  <h3 className="text-base font-semibold text-slate-100">
                    Allow Student to Resume Exam
                  </h3>
                  <p className="text-xs text-slate-400">
                    Candidate will resume their attempt with saved code drafts and progress intact
                  </p>
                </div>
              </div>
              <button
                onClick={() => setReopenModalEnrollment(null)}
                className="text-slate-500 hover:text-slate-300 p-1 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-6 space-y-4">
              {/* Candidate Info Box */}
              <div className="p-4 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-slate-500">Candidate:</span>
                  <span className="font-semibold text-slate-200">
                    {reopenModalEnrollment.student_name} ({reopenModalEnrollment.student_email})
                  </span>
                </div>
                {reopenModalEnrollment.roll_number && (
                  <div className="flex justify-between">
                    <span className="text-slate-500">Roll Number:</span>
                    <span className="font-mono text-slate-300">{reopenModalEnrollment.roll_number}</span>
                  </div>
                )}
                <div className="flex justify-between">
                  <span className="text-slate-500">Exam:</span>
                  <span className="font-semibold text-slate-200">{exam.title}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Current Status:</span>
                  <span className="font-semibold capitalize text-amber-400">
                    {reopenModalEnrollment.session_status || reopenModalEnrollment.status}
                    {reopenModalEnrollment.is_flagged ? " (Flagged)" : ""}
                  </span>
                </div>
                <div className="flex justify-between pt-1 border-t border-slate-800/80">
                  <span className="text-slate-500">Work Integrity:</span>
                  <span className="font-semibold text-emerald-400">
                    ✓ All saved code drafts, test results & question position preserved
                  </span>
                </div>
              </div>

              {/* Extra Minutes Input & Presets */}
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1.5">
                  Extra Time to Grant (Minutes)
                </label>
                <div className="flex items-center gap-2 mb-2">
                  {[10, 15, 30, 45, 60].map((mins) => (
                    <button
                      key={mins}
                      type="button"
                      onClick={() => setReopenExtraMinutes(mins)}
                      className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all ${
                        reopenExtraMinutes === mins
                          ? "bg-blue-600 text-white shadow-sm"
                          : "bg-slate-800 text-slate-300 hover:bg-slate-700 border border-slate-700"
                      }`}
                    >
                      +{mins}m
                    </button>
                  ))}
                </div>
                <input
                  type="number"
                  min={0}
                  max={180}
                  value={reopenExtraMinutes}
                  onChange={(e) => setReopenExtraMinutes(parseInt(e.target.value) || 0)}
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50 font-mono"
                />
                <p className="text-[11px] text-slate-500 mt-1">
                  Any unexpired remaining time is kept and these extra minutes are added.
                </p>
              </div>

              {/* Reason / Notes */}
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1">
                  Authorization Reason / Proctor Note
                </label>
                <input
                  type="text"
                  value={reopenReason}
                  onChange={(e) => setReopenReason(e.target.value)}
                  placeholder="e.g., Submitted by mistake / computer rebooted"
                  className="w-full px-3.5 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                />
              </div>

              {/* Reset Violations Checkbox */}
              <label className="flex items-center gap-2.5 p-3 rounded-xl bg-slate-900/50 border border-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={reopenResetViolations}
                  onChange={(e) => setReopenResetViolations(e.target.checked)}
                  className="w-4 h-4 rounded text-blue-600 focus:ring-blue-500 bg-slate-800 border-slate-700"
                />
                <div className="text-xs">
                  <p className="font-semibold text-slate-200">Reset violation strikes & clear flags</p>
                  <p className="text-[11px] text-slate-500">
                    Clears any security lockout or violation threshold so the candidate can code without immediate re-termination.
                  </p>
                </div>
              </label>

              {/* Actions */}
              <div className="flex items-center justify-end gap-3 pt-3 border-t border-[#1e2d47]">
                <button
                  type="button"
                  onClick={() => setReopenModalEnrollment(null)}
                  className="px-4 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-200 bg-[#131c2e] border border-[#1e2d47]"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={reopening}
                  onClick={handleConfirmReopen}
                  className="px-5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white flex items-center gap-2 transition-all shadow-md shadow-emerald-900/30 disabled:opacity-50 cursor-pointer"
                >
                  {reopening ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" /> Authorizing...
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="w-3.5 h-3.5" /> Authorize & Allow Resume
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Assign Cohort Modal ── */}
      {showAssignCohortModal && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass rounded-2xl w-full max-w-md border border-[#1e2d47] overflow-hidden shadow-2xl">
            <div className="px-6 py-4 border-b border-[#1e2d47] flex items-center justify-between bg-[#0b1220]">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-xl bg-blue-500/20 text-blue-400 border border-blue-500/30 flex items-center justify-center">
                  <GraduationCap className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-base font-semibold text-slate-100">
                    Assign Academic Cohort
                  </h3>
                  <p className="text-xs text-slate-400">
                    Specify department, program, and semester
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowAssignCohortModal(false)}
                className="text-slate-500 hover:text-slate-300 p-1 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleAssignCohort} className="p-6 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1.5">
                  Department <span className="text-red-400">*</span>
                </label>
                <select
                  required
                  value={selectedCohortDept}
                  onChange={(e) => handleCohortDeptChange(e.target.value ? Number(e.target.value) : "")}
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                >
                  <option value="">Select Department...</option>
                  {cohortDepartments.map((dept) => (
                    <option key={dept.id} value={dept.id}>
                      {dept.name} ({dept.code})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1.5">
                  Program / Branch (Optional)
                </label>
                <select
                  value={selectedCohortProg}
                  onChange={(e) => {
                    setSelectedCohortProg(e.target.value ? Number(e.target.value) : "");
                    setSelectedCohortSem("");
                  }}
                  disabled={!selectedCohortDept}
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50 disabled:opacity-50"
                >
                  <option value="">All Programs in Department</option>
                  {cohortPrograms.map((prog) => (
                    <option key={prog.id} value={prog.id}>
                      {prog.name} ({prog.code})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-200 mb-1.5">
                  Semester (Optional)
                </label>
                <input
                  type="number"
                  min={1}
                  max={selectedCohortProg ? cohortPrograms.find(p => p.id === selectedCohortProg)?.total_semesters || 12 : 12}
                  value={selectedCohortSem}
                  onChange={(e) => setSelectedCohortSem(e.target.value ? Number(e.target.value) : "")}
                  placeholder="e.g. 3 (leave blank for all semesters)"
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50 font-mono"
                />
              </div>

              <div className="flex items-center justify-end gap-3 pt-4 border-t border-[#1e2d47]">
                <button
                  type="button"
                  onClick={() => setShowAssignCohortModal(false)}
                  className="px-4 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-200 bg-[#131c2e] border border-[#1e2d47]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={assigningCohort || !selectedCohortDept}
                  className="px-5 py-2 rounded-xl text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white flex items-center gap-2 transition-all shadow-md shadow-blue-900/30 disabled:opacity-50 cursor-pointer"
                >
                  {assigningCohort ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" /> Assigning...
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="w-3.5 h-3.5" /> Assign Cohort
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      {/* Universal Add / Edit Question Modal */}
      {showQuestionModal && (
        <UniversalQuestionBuilder
          editingQuestion={editingQuestion}
          initialQuestionType={modalInitialType}
          nextOrder={(questions?.length || 0) + 1}
          onSave={handleSaveUniversalQuestion}
          onCancel={() => {
            setShowQuestionModal(false);
            setEditingQuestion(null);
          }}
          isSaving={savingQuestion}
        />
      )}

      {/* Universal Question Preview Modal */}
      {previewingQuestion && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4 overflow-y-auto">
          <div className="w-full max-w-3xl my-8">
            <UniversalQuestionPreview
              question={previewingQuestion}
              mode="faculty"
              onClose={() => setPreviewingQuestion(null)}
            />
          </div>
        </div>
      )}
    </div>
  );
}
