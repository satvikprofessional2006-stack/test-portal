"use client";

import { useEffect, useState, use } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { papersApi, academicApi, examsApi } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import {
  ArrowLeft, BookOpen, Clock, Calendar, Check, Save,
  ShieldAlert, FileText, CheckCircle2, XCircle, Send,
  Plus, Edit3, Trash2, Eye, EyeOff, Lock, ChevronDown,
  ChevronUp, Copy, AlertTriangle, AlertCircle, Sparkles,
  Layers, Code2, MessageSquare, FileSearch, Radio, ExternalLink,
  Archive, RotateCcw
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

interface TestCase {
  id: number;
  input_data: string;
  expected_output: string;
  is_hidden: boolean;
  time_limit_ms?: number;
  memory_limit_mb?: number;
  order: number;
  explanation?: string;
}

interface Question {
  id: number;
  order: number;
  title: string;
  statement: string;
  question_type?: string;
  type_config?: any;
  negative_marks?: number;
  difficulty?: string;
  explanation?: string;
  input_format?: string;
  output_format?: string;
  constraints?: string;
  notes?: string;
  sample_input?: string;
  sample_output?: string;
  sample_explanation?: string;
  marks: number;
  time_limit_ms: number;
  memory_limit_mb: number;
  allowed_languages?: string[];
  test_cases?: TestCase[];
}

interface QuestionPaper {
  id: number;
  title: string;
  subject: number;
  subject_code?: string;
  subject_name?: string;
  department?: number;
  department_name?: string;
  program?: number;
  program_name?: string;
  semester?: number;
  version: number;
  status: "draft" | "submitted" | "approved" | "rejected" | "locked";
  is_archived?: boolean;
  created_by?: number;
  author?: number;
  author_name?: string;
  author_email?: string;
  approved_by?: number;
  approved_by_name?: string;
  approved_at?: string;
  review_notes?: string;
  total_marks: number;
  created_at: string;
  updated_at: string;
  questions?: Question[];
  linked_exam?: {
    id: number;
    title: string;
    status: "draft" | "upcoming" | "live" | "ended";
    status_display: string;
    is_published: boolean;
    scheduled_start?: string;
    scheduled_end?: string;
    can_view?: boolean;
  } | null;
}

export default function QuestionPaperStudioPage({
  params,
}: {
  params: Promise<{ paperId: string }>;
}) {
  const resolvedParams = use(params);
  const paperId = parseInt(resolvedParams.paperId);
  const router = useRouter();
  const { user } = useAuthStore();
  const isAdmin = user?.role === "admin";

  const [paper, setPaper] = useState<QuestionPaper | null>(null);
  const [loading, setLoading] = useState(true);
  const [expandedQuestionIds, setExpandedQuestionIds] = useState<number[]>([]);

  // Modals
  const [showQuestionModal, setShowQuestionModal] = useState(false);
  const [editingQuestion, setEditingQuestion] = useState<Question | null>(null);
  const [previewingQuestion, setPreviewingQuestion] = useState<Question | null>(null);
  const [savingQuestion, setSavingQuestion] = useState(false);
  const [showReviewModal, setShowReviewModal] = useState(false);
  const [reviewAction, setReviewAction] = useState<"approve" | "reject">("approve");
  const [reviewNotes, setReviewNotes] = useState("");
  const [showPublishModal, setShowPublishModal] = useState(false);
  const [showAddTestCaseModal, setShowAddTestCaseModal] = useState(false);
  const [editingTestCase, setEditingTestCase] = useState<TestCase | null>(null);
  const [targetQuestionIdForTestCase, setTargetQuestionIdForTestCase] = useState<number | null>(null);
  const [showEditPaperModal, setShowEditPaperModal] = useState(false);
  const [editPaperForm, setEditPaperForm] = useState({ title: "", total_marks: 100 });

  // Test Case Form State
  const [tcForm, setTcForm] = useState({
    input_data: "",
    schema_sql: "",
    seed_sql: "",
    expected_output: "",
    is_hidden: true,
    order: 1,
    explanation: "",
  });

  // Publish Form State
  const [publishForm, setPublishForm] = useState({
    title: "",
    durationMinutes: 60,
    scheduledStart: "",
    scheduledEnd: "",
    isPublished: true,
  });
  const [publishing, setPublishing] = useState(false);

  const formatApiError = (err: any, fallback: string): string => {
    const data = err?.response?.data;
    if (!data) return err?.message || fallback;
    if (typeof data === "string") return data;

    let rawMsg = "";
    let rawKey = "";

    if (typeof data.errors === "string") {
      rawMsg = data.errors;
    } else if (data.errors && typeof data.errors === "object") {
      if (data.errors.detail) {
        rawMsg = String(data.errors.detail);
      } else {
        const firstKey = Object.keys(data.errors)[0];
        if (firstKey) {
          rawKey = firstKey;
          const val = data.errors[firstKey];
          rawMsg = Array.isArray(val) ? val.join(" ") : String(val);
        }
      }
    } else if (data.detail) {
      rawMsg = String(data.detail);
    } else if (typeof data === "object") {
      const firstKey = Object.keys(data)[0];
      if (firstKey && firstKey !== "success") {
        rawKey = firstKey;
        const val = data[firstKey];
        rawMsg = Array.isArray(val) ? val.join(" ") : String(val);
      }
    }

    if (!rawMsg) return fallback;

    // Friendly human translations
    const lower = rawMsg.toLowerCase();
    if (lower.includes("frozen snapshot") || lower.includes("question_paper_version") || lower.includes("has no approved questions")) {
      return "This question paper has no approved questions yet. Please open the paper, add questions, and approve it before creating an exam.";
    }
    if (lower.includes("examassignment") || lower.includes("cohort")) {
      return "This exam must be assigned to at least one student cohort/section before it can be published.";
    }
    if (lower.includes("cannot create or configure exam from question paper in")) {
      return "Only approved question papers can be published as live exams.";
    }

    // Strip raw technical field prefixes like "Question_paper_version: " or "Question_paper: "
    if (rawKey && !rawMsg.toLowerCase().startsWith(rawKey.toLowerCase())) {
      const cleanKey = rawKey.replace(/_/g, " ");
      const formattedKey = cleanKey.charAt(0).toUpperCase() + cleanKey.slice(1);
      if (rawMsg.startsWith("This ") || rawMsg.startsWith("Question paper ") || rawMsg.startsWith("Cannot ") || rawMsg.startsWith("Please ")) {
        return rawMsg;
      }
      return `${formattedKey}: ${rawMsg}`;
    }

    return rawMsg;
  };

  const fetchPaper = async () => {
    try {
      setLoading(true);
      const res = await papersApi.detail(paperId);
      const data = res.data.data || res.data;
      if (!data || !data.id) {
        toast.error("Question paper not found");
        router.push("/admin/papers");
        return;
      }
      setPaper(data);
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to load question paper"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchPaper();
  }, [paperId]);

  const toggleExpand = (id: number) => {
    setExpandedQuestionIds((prev) =>
      prev.includes(id) ? prev.filter((qId) => qId !== id) : [...prev, id]
    );
  };

  const isAuthorOrAdmin = isAdmin || Boolean(user?.id && (paper?.created_by === user.id || paper?.author === user.id));
  const isEditable = (paper?.status === "draft" || paper?.status === "rejected") && isAuthorOrAdmin;

  // Question CRUD Handlers
  const [modalInitialType, setModalInitialType] = useState<QuestionType>("coding");

  const openCreateQuestion = (type: QuestionType = "coding") => {
    setEditingQuestion(null);
    setModalInitialType(type);
    setShowQuestionModal(true);
  };

  const openEditQuestion = (q: Question) => {
    setEditingQuestion(q);
    setModalInitialType((q.question_type as QuestionType) || "coding");
    setShowQuestionModal(true);
  };

  const handleSaveUniversalQuestion = async (payload: QuestionDataToSave) => {
    try {
      setSavingQuestion(true);
      if (editingQuestion) {
        await papersApi.updateQuestion(paperId, editingQuestion.id, payload);
        toast.success("Question updated successfully");
      } else {
        await papersApi.addQuestion(paperId, payload);
        toast.success("Question added to paper successfully");
      }
      setShowQuestionModal(false);
      setEditingQuestion(null);
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to save question"));
    } finally {
      setSavingQuestion(false);
    }
  };

  const handleDeleteQuestion = async (qId: number, qTitle: string) => {
    if (!window.confirm(`Delete question "${qTitle}" from this question paper?`)) return;
    try {
      await papersApi.deleteQuestion(paperId, qId);
      toast.success("Question deleted");
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to delete question"));
    }
  };

  // Test Case Handlers
  const openAddTestCase = (questionId: number) => {
    setTargetQuestionIdForTestCase(questionId);
    setEditingTestCase(null);
    const q = paper?.questions?.find((item) => item.id === questionId);
    setTcForm({
      input_data:
        q?.question_type === "django"
          ? "from django.test import TestCase\n\nclass TestApp(TestCase):\n    def test_example(self):\n        pass"
          : "",
      schema_sql: "",
      seed_sql: "",
      expected_output: "",
      is_hidden: true,
      order: (q?.test_cases?.length || 0) + 1,
      explanation: "",
    });
    setShowAddTestCaseModal(true);
  };

  const openEditTestCase = (questionId: number, tc: TestCase) => {
    setTargetQuestionIdForTestCase(questionId);
    setEditingTestCase(tc);
    const q = paper?.questions?.find((item) => item.id === questionId);
    let schema_sql = "";
    let seed_sql = "";
    let input_data = tc.input_data;
    if (q?.question_type === "sql" && input_data) {
      try {
        const parsed = JSON.parse(input_data);
        if (parsed && typeof parsed === "object") {
          schema_sql = parsed.schema_sql || "";
          seed_sql = parsed.seed_sql || "";
          input_data = "";
        }
      } catch {
        seed_sql = input_data;
        input_data = "";
      }
    }
    setTcForm({
      input_data,
      schema_sql,
      seed_sql,
      expected_output: tc.expected_output,
      is_hidden: tc.is_hidden,
      order: tc.order,
      explanation: tc.explanation || "",
    });
    setShowAddTestCaseModal(true);
  };

  const handleSaveTestCase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetQuestionIdForTestCase) return;
    const q = paper?.questions?.find((item) => item.id === targetQuestionIdForTestCase);

    let finalPayload: any;
    if (q?.question_type === "sql") {
      if (!tcForm.schema_sql.trim() && !tcForm.seed_sql.trim() && !tcForm.expected_output.trim()) {
        toast.error("Please enter at least Schema SQL, Seed SQL, or Expected Result.");
        return;
      }
      finalPayload = {
        input_data: JSON.stringify({
          schema_sql: tcForm.schema_sql.trim(),
          seed_sql: tcForm.seed_sql.trim(),
        }),
        expected_output: tcForm.expected_output.trim(),
        is_hidden: tcForm.is_hidden,
        order: tcForm.order,
        explanation: tcForm.explanation,
      };
    } else if (q?.question_type === "django") {
      if (!tcForm.input_data.trim()) {
        toast.error("Test suite code is required for Django test cases.");
        return;
      }
      finalPayload = {
        input_data: tcForm.input_data,
        expected_output: "",
        is_hidden: tcForm.is_hidden,
        order: tcForm.order,
        explanation: tcForm.explanation,
      };
    } else {
      if (!tcForm.input_data.trim() || !tcForm.expected_output.trim()) {
        toast.error("Input and expected output are required");
        return;
      }
      finalPayload = {
        input_data: tcForm.input_data,
        expected_output: tcForm.expected_output,
        is_hidden: tcForm.is_hidden,
        order: tcForm.order,
        explanation: tcForm.explanation,
      };
    }

    try {
      if (editingTestCase) {
        await papersApi.updateTestCase(paperId, targetQuestionIdForTestCase, editingTestCase.id, finalPayload);
        toast.success("Test case updated successfully");
      } else {
        await papersApi.addTestCase(paperId, targetQuestionIdForTestCase, finalPayload);
        toast.success("Test case added successfully");
      }
      setShowAddTestCaseModal(false);
      setEditingTestCase(null);
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to save test case"));
    }
  };

  const handleDeleteTestCase = async (questionId: number, tcId: number) => {
    if (!window.confirm("Delete this test case?")) return;
    try {
      await papersApi.deleteTestCase(paperId, questionId, tcId);
      toast.success("Test case removed");
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to delete test case"));
    }
  };

  // Paper Meta Handlers
  const openEditPaperModal = () => {
    if (!paper) return;
    setEditPaperForm({
      title: paper.title,
      total_marks: paper.total_marks,
    });
    setShowEditPaperModal(true);
  };

  const handleSavePaperMeta = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editPaperForm.title.trim()) {
      toast.error("Paper title is required");
      return;
    }
    try {
      await papersApi.update(paperId, {
        title: editPaperForm.title.trim(),
        total_marks: editPaperForm.total_marks,
      });
      toast.success("Question paper updated successfully");
      setShowEditPaperModal(false);
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to update paper"));
    }
  };

  const handleDeletePaper = async () => {
    if (!window.confirm(`Are you sure you want to permanently delete question paper "${paper?.title}"?`)) return;
    try {
      await papersApi.delete(paperId);
      toast.success("Question paper deleted successfully");
      router.push("/admin/papers");
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to delete question paper"));
    }
  };

  // Lifecycle actions
  const handleSubmitForReview = async () => {
    if (!window.confirm("Submit this question paper to Chief Admin for approval?")) return;
    try {
      await papersApi.submit(paperId);
      toast.success("Paper submitted for review!");
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to submit paper"));
    }
  };

  const handleReviewAction = async () => {
    try {
      if (reviewAction === "approve") {
        await papersApi.approve(paperId, reviewNotes);
        toast.success("Question paper approved!");
      } else {
        if (!reviewNotes.trim()) {
          toast.error("Please provide review notes explaining the rejection reason");
          return;
        }
        await papersApi.reject(paperId, reviewNotes);
        toast.success("Question paper rejected back to draft");
      }
      setShowReviewModal(false);
      setReviewNotes("");
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Review failed"));
    }
  };

  const handleCreateNewVersion = async () => {
    if (!window.confirm("Branch a new editable draft version (e.g. v2) from this paper?")) return;
    try {
      const res = await papersApi.newVersion(paperId);
      const newP = res.data.data || res.data;
      toast.success(`Draft version ${newP.version} created!`);
      router.push(`/admin/papers/${newP.id}`);
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to create new version"));
    }
  };

  const openPublishModal = () => {
    if (!paper) return;
    const now = new Date();
    const end = new Date(now.getTime() + 2 * 60 * 60 * 1000);
    const pad = (n: number) => String(n).padStart(2, "0");
    const toLocalISO = (d: Date) =>
      `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;

    setPublishForm({
      title: `${paper.title} Examination`,
      durationMinutes: 60,
      scheduledStart: toLocalISO(now),
      scheduledEnd: toLocalISO(end),
      isPublished: true,
    });
    setShowPublishModal(true);
  };

  const handlePublishExam = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!paper) return;
    try {
      setPublishing(true);
      const start = new Date(publishForm.scheduledStart);
      const end = new Date(publishForm.scheduledEnd);
      if (end <= start) {
        toast.error("End time must be after start time");
        return;
      }
      const durationSeconds = publishForm.durationMinutes * 60;
      const res = await examsApi.create({
        title: publishForm.title.trim(),
        description: `Official examination for ${paper.subject_name || paper.title}`,
        instructions: "1. Read each question carefully.\n2. Submit before the timer expires.\n3. Anti-cheat monitoring is active.",
        scheduled_start: start.toISOString(),
        scheduled_end: end.toISOString(),
        duration_seconds: durationSeconds,
        allowed_languages: ["python", "javascript", "cpp", "c", "java"],
        passing_score: 40,
        max_violations: 5,
        is_published: publishForm.isPublished,
        question_paper: paper.id,
        question_paper_version: paper.version,
        subject: paper.subject,
      });
      const newExam = res.data.data || res.data;
      toast.success(
        publishForm.isPublished
          ? "Exam published successfully! Students can now access it."
          : "Exam created as draft!"
      );
      setShowPublishModal(false);
      router.push(`/admin/exams/${newExam.id}`);
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to publish exam"));
    } finally {
      setPublishing(false);
    }
  };

  const handleArchivePaper = async () => {
    if (!paper) return;
    if (!window.confirm("Archive this question paper? It will be hidden from the active list, but all historical exams and submissions will remain intact.")) return;
    try {
      await papersApi.archive(paper.id);
      toast.success("Question paper archived successfully");
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to archive paper"));
    }
  };

  const handleRestorePaper = async () => {
    if (!paper) return;
    try {
      await papersApi.restore(paper.id);
      toast.success("Question paper restored to active list");
      fetchPaper();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to restore paper"));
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

  if (!paper) return null;

  const questions: Question[] = paper.questions || [];
  const currentTotalMarks = questions.reduce((sum, q) => sum + (q.marks || 0), 0);

  const getStatusBadge = (status: QuestionPaper["status"]) => {
    switch (status) {
      case "draft":
        return <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-semibold bg-slate-500/10 text-slate-400 border border-slate-500/20"><Clock className="h-3.5 w-3.5" /> Draft</span>;
      case "submitted":
        return <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-500 border border-amber-500/20"><Send className="h-3.5 w-3.5" /> Under Review</span>;
      case "approved":
        return <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-500 border border-emerald-500/20"><CheckCircle2 className="h-3.5 w-3.5" /> Approved & Frozen</span>;
      case "rejected":
        return <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-semibold bg-rose-500/10 text-rose-500 border border-rose-500/20"><XCircle className="h-3.5 w-3.5" /> Rejected to Revision</span>;
      case "locked":
        return <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-semibold bg-purple-500/10 text-purple-400 border border-purple-500/20"><Lock className="h-3.5 w-3.5" /> Locked</span>;
      default:
        return null;
    }
  };

  const getLinkedExamBadge = (linkedExam: NonNullable<QuestionPaper["linked_exam"]>) => {
    switch (linkedExam.status) {
      case "live":
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
            </span>
            <Radio className="h-3 w-3" /> Exam Live
          </span>
        );
      case "upcoming":
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-teal-500/15 text-teal-300 border border-teal-500/30">
            <CheckCircle2 className="h-3 w-3 text-teal-400" /> Exam Published
          </span>
        );
      case "ended":
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-slate-500/15 text-slate-400 border border-slate-500/30">
            <Clock className="h-3 w-3" /> Exam Ended
          </span>
        );
      case "draft":
      default:
        return (
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
            <FileText className="h-3 w-3 text-amber-400" /> Exam Draft
          </span>
        );
    }
  };

  return (
    <div className="p-8 max-w-6xl mx-auto space-y-6">
      {/* Back button */}
      <Link
        href="/admin/papers"
        className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-slate-200 transition-colors"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Question Papers Repository
      </Link>

      {/* Rejection Feedback Alert (if rejected) */}
      {paper.status === "rejected" && paper.review_notes && (
        <div className="p-4 rounded-2xl bg-rose-500/10 border border-rose-500/30 flex items-start gap-3 text-rose-300">
          <AlertCircle className="w-5 h-5 shrink-0 text-rose-400 mt-0.5" />
          <div className="text-xs space-y-1">
            <h4 className="font-semibold text-rose-200">Chief Admin Review Feedback (Revision Required):</h4>
            <p className="text-rose-300/90 whitespace-pre-wrap">{paper.review_notes}</p>
            <p className="text-[11px] text-rose-400/80 pt-1">
              You can edit questions, constraints, and test cases below. Once corrected, click <strong>"Submit for Review"</strong>.
            </p>
          </div>
        </div>
      )}

      {/* Header Card */}
      <div className="glass rounded-2xl p-6 border border-[#1e2d47]">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-4">
          <div className="min-w-0 flex-1">
            <div className="flex items-center flex-wrap gap-2.5">
              <h1 className="text-xl font-bold text-slate-100 leading-snug">{paper.title}</h1>
              <span className="px-2 py-0.5 rounded-md text-xs font-mono font-semibold bg-muted text-muted-foreground border border-border whitespace-nowrap shrink-0">
                v{paper.version}
              </span>
              <span className="shrink-0">{getStatusBadge(paper.status)}</span>
              {paper.is_archived && (
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-purple-500/15 text-purple-300 border border-purple-500/30 whitespace-nowrap shrink-0">
                  <Archive className="h-3 w-3" /> Archived
                </span>
              )}
              {paper.linked_exam && <span className="shrink-0">{getLinkedExamBadge(paper.linked_exam)}</span>}
              {isEditable && (
                <button
                  type="button"
                  onClick={openEditPaperModal}
                  className="p-1.5 rounded-lg bg-card/60 hover:bg-muted border border-border text-muted-foreground hover:text-foreground transition-colors cursor-pointer shrink-0"
                  title="Edit paper title and target marks"
                >
                  <Edit3 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-1.5 flex items-center flex-wrap gap-2">
              <span className="font-mono font-bold text-primary">{paper.subject_code}</span>
              <span>— {paper.subject_name}</span>
              <span>• Authored by {paper.author_name || "Faculty"}</span>
            </p>
          </div>

          {/* Action Buttons */}
          <div className="flex items-center justify-end gap-2 flex-wrap shrink-0">
            {/* Submit for Review */}
            {(paper.status === "draft" || paper.status === "rejected") && isAuthorOrAdmin && (
              <button
                onClick={handleSubmitForReview}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:opacity-90 transition-all shadow-sm cursor-pointer whitespace-nowrap shrink-0"
              >
                <Send className="w-3.5 h-3.5" /> Submit for Review
              </button>
            )}

            {/* Admin Review Action */}
            {isAdmin && paper.status === "submitted" && (
              <button
                onClick={() => {
                  setReviewAction("approve");
                  setReviewNotes("");
                  setShowReviewModal(true);
                }}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition-all shadow-sm cursor-pointer"
              >
                <CheckCircle2 className="w-3.5 h-3.5" /> Review Paper
              </button>
            )}

            {/* View Exam Link (when an exam exists) */}
            {isAdmin && paper.linked_exam && (
              <Link
                href={`/admin/exams/${paper.linked_exam.id}`}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white transition-all shadow-sm shadow-blue-900/30 cursor-pointer"
                title={`Open Exam: ${paper.linked_exam.title} (${paper.linked_exam.status_display})`}
              >
                <ExternalLink className="w-3.5 h-3.5" /> View Exam
              </Link>
            )}

            {/* Publish as Live Exam (Approved - Admin Only - When No Exam Created Yet) */}
            {isAdmin && paper.status === "approved" && !paper.linked_exam && !paper.is_archived && (
              <button
                onClick={openPublishModal}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition-all shadow-sm shadow-emerald-900/30 cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" /> Publish as Exam
              </button>
            )}

            {/* Archive / Restore Button */}
            {isAdmin && paper.is_archived && (
              <button
                onClick={handleRestorePaper}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-purple-600 hover:bg-purple-500 text-white transition-all shadow-sm cursor-pointer"
                title="Restore paper to active repository"
              >
                <RotateCcw className="w-3.5 h-3.5" /> Restore Paper
              </button>
            )}
            {isAdmin && !paper.is_archived && (paper.status === "approved" || paper.status === "locked") && (
              <button
                onClick={handleArchivePaper}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition-all shadow-sm cursor-pointer"
                title="Archive historical question paper"
              >
                <Archive className="w-3.5 h-3.5" /> Archive Paper
              </button>
            )}

            {!isAdmin && paper.status === "approved" && (
              <span className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                <CheckCircle2 className="w-3.5 h-3.5" /> Approved by Chief Admin
              </span>
            )}

            {/* Read-Only Academic View badge for other faculty */}
            {!isAuthorOrAdmin && (paper.status === "approved" || paper.status === "locked") && (
              <span className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-blue-500/10 text-blue-400 border border-blue-500/20">
                <Eye className="w-3.5 h-3.5" /> Read-Only Academic View
              </span>
            )}

            {/* Peer Feedback (Author or Admin) */}
            {(paper.status === "approved" || paper.status === "locked") && isAuthorOrAdmin && (
              <Link
                href={`/admin/papers/feedback/${paper.id}`}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-primary/10 text-primary hover:bg-primary/20 border border-primary/20 transition-all cursor-pointer"
              >
                <MessageSquare className="w-3.5 h-3.5" /> Peer Feedback
              </Link>
            )}

            {/* Review Paper (Peer Faculty) */}
            {!isAuthorOrAdmin && (paper.status === "approved" || paper.status === "locked") && (
              <Link
                href={`/admin/papers/review/${paper.id}`}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:bg-primary/90 transition-all shadow-xs cursor-pointer"
              >
                <FileSearch className="w-3.5 h-3.5" /> Review Paper
              </Link>
            )}

            {/* New Version (Approved / Locked) */}
            {(paper.status === "approved" || paper.status === "locked") && isAuthorOrAdmin && (
              <button
                onClick={handleCreateNewVersion}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground transition-all cursor-pointer"
                title="Branch a new editable draft version"
              >
                <Copy className="w-3.5 h-3.5" /> New Ver
              </button>
            )}

            {/* Delete Draft (Draft / Rejected) */}
            {isEditable && (
              <button
                type="button"
                onClick={handleDeletePaper}
                className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-rose-500/10 text-rose-400 hover:bg-rose-500/20 border border-rose-500/20 transition-all cursor-pointer"
                title="Delete this draft paper"
              >
                <Trash2 className="w-3.5 h-3.5" /> Delete Draft
              </button>
            )}
          </div>
        </div>

        {/* Quick Info Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-4 border-t border-[#1e2d47] text-xs">
          <div>
            <p className="text-slate-500">Academic Scope</p>
            <p className="font-semibold text-slate-200 mt-0.5">
              {paper.program_name || paper.department_name || "All Programs"}
            </p>
          </div>
          <div>
            <p className="text-slate-500">Target Semester</p>
            <p className="font-semibold text-slate-200 mt-0.5">
              {paper.semester ? `Semester ${paper.semester}` : "All Semesters"}
            </p>
          </div>
          <div>
            <p className="text-slate-500">Questions Count</p>
            <p className="font-semibold text-slate-200 mt-0.5">{questions.length} Problems</p>
          </div>
          <div>
            <p className="text-slate-500">Marks Benchmark</p>
            <p className="font-semibold text-slate-200 mt-0.5">
              {currentTotalMarks} / {paper.total_marks} Marks
            </p>
          </div>
        </div>
      </div>

      {/* Questions Section */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-bold text-slate-100 flex items-center gap-2">
              <BookOpen className="w-5 h-5 text-blue-400" /> Question Paper Questions ({questions.length})
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Review and inspect every problem statement, constraints, sample inputs, and scoring test cases.
            </p>
          </div>

          {isEditable && (
            <button
              onClick={() => openCreateQuestion()}
              className="flex items-center gap-1.5 bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold px-4 py-2 rounded-xl transition-all shadow-md shadow-blue-900/30 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" /> Add Question
            </button>
          )}
        </div>

        {questions.length === 0 ? (
          <div className="glass rounded-2xl p-12 text-center border border-[#1e2d47]">
            <Code2 className="w-10 h-10 text-slate-600 mx-auto mb-2" />
            <h3 className="text-sm font-medium text-slate-200">No questions added to this paper yet</h3>
            <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
              Add programming problems with problem statements, constraints, sample I/O, and test cases.
            </p>
            {isEditable && (
              <button
                onClick={() => openCreateQuestion()}
                className="inline-flex items-center gap-2 mt-4 px-4 py-2 rounded-xl text-xs font-semibold bg-blue-600/20 text-blue-400 border border-blue-500/30 hover:bg-blue-600/30 transition-all cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> Add First Question
              </button>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            {questions.map((q, idx) => {
              const isExpanded = expandedQuestionIds.includes(q.id);
              const testCases = q.test_cases || [];

              return (
                <div
                  key={q.id}
                  className="glass rounded-2xl border border-[#1e2d47] overflow-hidden transition-all"
                >
                  {/* Question Row Header */}
                  <div
                    onClick={() => toggleExpand(q.id)}
                    className="p-4 flex items-center justify-between cursor-pointer hover:bg-white/[0.02] transition-colors select-none"
                  >
                    <div className="flex items-center gap-3">
                      <span className="w-7 h-7 rounded-lg bg-blue-500/10 border border-blue-500/20 text-blue-400 font-bold text-xs flex items-center justify-center">
                        Q{q.order || idx + 1}
                      </span>
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-sm font-semibold text-slate-200">{q.title}</h3>
                          {(() => {
                            const badge = TYPE_BADGES[q.question_type || "coding"] || TYPE_BADGES.coding;
                            return (
                              <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${badge.color}`}>
                                {badge.label}
                              </span>
                            );
                          })()}
                        </div>
                        <div className="flex items-center gap-2 text-[11px] text-slate-400 mt-0.5">
                          <span className="font-semibold text-emerald-400">{q.marks} Marks</span>
                          {Number(q.negative_marks) > 0 && (
                            <>
                              <span>•</span>
                              <span className="text-rose-400">-{q.negative_marks} Neg</span>
                            </>
                          )}
                          {q.difficulty && (
                            <>
                              <span>•</span>
                              <span className="capitalize text-slate-300 font-medium">{q.difficulty}</span>
                            </>
                          )}
                          {(!q.question_type || q.question_type === "coding") && (
                            <>
                              <span>•</span>
                              <span>{q.time_limit_ms}ms</span>
                              <span>•</span>
                              <span>{testCases.length} Test Cases</span>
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
                        title="Preview Question (Faculty / Student modes)"
                      >
                        <Eye className="w-3.5 h-3.5" />
                      </button>

                      {isEditable && (
                        <>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              openEditQuestion(q);
                            }}
                            className="p-1.5 rounded-lg bg-muted hover:bg-muted/80 text-foreground transition-all cursor-pointer"
                            title="Edit Question"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeleteQuestion(q.id, q.title);
                            }}
                            className="p-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 transition-all cursor-pointer"
                            title="Delete Question"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </>
                      )}
                      <div className="p-1 rounded-lg text-slate-500">
                        {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                      </div>
                    </div>
                  </div>

                  {/* Expanded Problem Details */}
                  {isExpanded && (
                    <div className="p-5 border-t border-[#1e2d47] bg-[#080d1a]/50 space-y-4 text-xs">
                      {q.question_type && q.question_type !== "coding" && q.question_type !== "django" && q.question_type !== "sql" ? (
                        <UniversalQuestionPreview question={q} mode="faculty" />
                      ) : (
                        <>
                          {/* Statement */}
                          <div>
                            <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1.5">
                              Problem Statement
                            </h4>
                            <div className="p-3.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] text-slate-200 whitespace-pre-wrap leading-relaxed">
                              {q.statement}
                            </div>
                          </div>

                          {/* Constraints & Formats */}
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                            {q.input_format && (
                              <div>
                                <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                                  Input Format
                                </h4>
                                <div className="p-2.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] text-slate-300 whitespace-pre-wrap font-mono text-[11px]">
                                  {q.input_format}
                                </div>
                              </div>
                            )}
                            {q.output_format && (
                              <div>
                                <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                                  Output Format
                                </h4>
                                <div className="p-2.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] text-slate-300 whitespace-pre-wrap font-mono text-[11px]">
                                  {q.output_format}
                                </div>
                              </div>
                            )}
                          </div>

                          {q.constraints && (
                            <div>
                              <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                                Constraints
                              </h4>
                              <div className="p-2.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] text-amber-300 font-mono text-[11px]">
                                {q.constraints}
                              </div>
                            </div>
                          )}

                          {/* Sample I/O */}
                          {(q.sample_input || q.sample_output) && (
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2">
                              <div>
                                <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                                  Sample Input
                                </h4>
                                <pre className="p-2.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] text-slate-200 font-mono text-[11px] overflow-x-auto">
                                  {q.sample_input || "(empty)"}
                                </pre>
                              </div>
                              <div>
                                <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-1">
                                  Sample Output
                                </h4>
                                <pre className="p-2.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] text-emerald-400 font-mono text-[11px] overflow-x-auto">
                                  {q.sample_output || "(empty)"}
                                </pre>
                              </div>
                            </div>
                          )}

                          {/* Test Cases */}
                          <div className="pt-3 border-t border-[#1e2d47]">
                            <div className="flex items-center justify-between mb-2">
                              <h4 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                                Evaluation Test Cases ({testCases.length})
                              </h4>
                              {isEditable && (
                                <button
                                  type="button"
                                  onClick={() => openAddTestCase(q.id)}
                                  className="px-2.5 py-1 text-[11px] font-semibold bg-blue-500/10 text-blue-400 hover:bg-blue-500/20 rounded-lg transition-all flex items-center gap-1 cursor-pointer"
                                >
                                  <Plus className="w-3 h-3" /> Add Test Case
                                </button>
                              )}
                            </div>

                            {testCases.length === 0 ? (
                              <p className="text-slate-500 italic text-[11px]">No test cases configured yet.</p>
                            ) : (
                              <div className="space-y-2">
                                {testCases.map((tc, tcIdx) => (
                                  <div
                                    key={tc.id}
                                    className="p-2.5 rounded-xl bg-[#0c1322] border border-[#1e2d47] flex items-center justify-between gap-3 text-[11px]"
                                  >
                                    <div className="flex items-center gap-2">
                                      <span className="font-mono text-slate-500">#{tcIdx + 1}</span>
                                      {tc.is_hidden ? (
                                        <span className="px-1.5 py-0.5 rounded bg-purple-500/10 text-purple-400 border border-purple-500/20 text-[10px] font-semibold flex items-center gap-1">
                                          <EyeOff className="w-2.5 h-2.5" /> Hidden Test
                                        </span>
                                      ) : (
                                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-[10px] font-semibold flex items-center gap-1">
                                          <Eye className="w-2.5 h-2.5" /> Public Sample
                                        </span>
                                      )}
                                      {tc.explanation && (
                                        <span className="text-slate-400 italic">({tc.explanation})</span>
                                      )}
                                    </div>

                                    <div className="flex items-center gap-4">
                                      {q.question_type === "sql" ? (
                                        <div className="font-mono text-slate-400 max-w-xs truncate">
                                          {(() => {
                                            try {
                                              const p = JSON.parse(tc.input_data || "{}");
                                              const sL = (p.schema_sql || "").length;
                                              const dL = (p.seed_sql || "").length;
                                              return `schema: ${sL}c | seed: ${dL}c`;
                                            } catch {
                                              return "SQL fixture";
                                            }
                                          })()}
                                          {" → "}<span className="text-emerald-400">{tc.expected_output.replace(/\n/g, " ")}</span>
                                        </div>
                                      ) : q.question_type === "django" ? (
                                        <div className="font-mono text-slate-400 max-w-xs truncate">
                                          test suite: <span className="text-emerald-400">{tc.input_data.length} chars</span>
                                        </div>
                                      ) : (
                                        <>
                                          <div className="font-mono text-slate-400 max-w-xs truncate">
                                            in: <span className="text-slate-200">{tc.input_data.replace(/\n/g, " ")}</span>
                                          </div>
                                          <div className="font-mono text-slate-400 max-w-xs truncate">
                                            out: <span className="text-emerald-400">{tc.expected_output.replace(/\n/g, " ")}</span>
                                          </div>
                                        </>
                                      )}
                                      {isEditable && (
                                        <div className="flex items-center gap-1">
                                          <button
                                            type="button"
                                            onClick={() => openEditTestCase(q.id, tc)}
                                            className="p-1 rounded text-slate-400 hover:text-primary transition-colors cursor-pointer"
                                            title="Edit test case"
                                          >
                                            <Edit3 className="w-3 h-3" />
                                          </button>
                                          <button
                                            type="button"
                                            onClick={() => handleDeleteTestCase(q.id, tc.id)}
                                            className="p-1 rounded text-rose-400 hover:text-rose-300 transition-colors cursor-pointer"
                                            title="Delete test case"
                                          >
                                            <Trash2 className="w-3 h-3" />
                                          </button>
                                        </div>
                                      )}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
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

      {/* Universal Add / Edit Question Modal */}
      {showQuestionModal && (
        <UniversalQuestionBuilder
          editingQuestion={editingQuestion}
          initialQuestionType={modalInitialType}
          nextOrder={(paper?.questions?.length || 0) + 1}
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

      {/* Add / Edit Test Case Modal */}
      {showAddTestCaseModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">
              {editingTestCase ? "Edit Test Case" : "Add Test Case"}
            </h3>
            <form onSubmit={handleSaveTestCase} className="space-y-4">
            {(() => {
              const targetQ = paper?.questions?.find((item) => item.id === targetQuestionIdForTestCase);
              if (targetQ?.question_type === "sql") {
                return (
                  <>
                    <div>
                      <label className="text-xs font-semibold text-teal-400">Schema SQL</label>
                      <textarea
                        rows={3}
                        value={tcForm.schema_sql}
                        onChange={(e) => setTcForm({ ...tcForm, schema_sql: e.target.value })}
                        placeholder="CREATE TABLE employees (id INT PRIMARY KEY, name VARCHAR(100));"
                        className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono"
                      />
                    </div>
                    <div>
                      <label className="text-xs font-semibold text-blue-400">Seed / Fixture SQL</label>
                      <textarea
                        rows={3}
                        value={tcForm.seed_sql}
                        onChange={(e) => setTcForm({ ...tcForm, seed_sql: e.target.value })}
                        placeholder="INSERT INTO employees VALUES (1, 'Alice');"
                        className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono"
                      />
                    </div>
                    <div>
                      <label className="text-xs font-semibold text-emerald-400">Expected Result</label>
                      <textarea
                        rows={2}
                        value={tcForm.expected_output}
                        onChange={(e) => setTcForm({ ...tcForm, expected_output: e.target.value })}
                        placeholder={"id|name\n1|Alice"}
                        className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono"
                      />
                    </div>
                  </>
                );
              }
              if (targetQ?.question_type === "django") {
                return (
                  <div>
                    <label className="text-xs font-semibold text-emerald-400">Test Suite Code (app/tests.py) <span className="text-red-400">*</span></label>
                    <textarea
                      rows={6}
                      required
                      value={tcForm.input_data}
                      onChange={(e) => setTcForm({ ...tcForm, input_data: e.target.value })}
                      placeholder={"from django.test import TestCase\n\nclass TestApp(TestCase):\n    def test_example(self):\n        pass"}
                      className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono"
                    />
                  </div>
                );
              }
              return (
                <>
                  <div>
                    <label className="text-xs font-semibold text-muted-foreground">stdin (Input Data) <span className="text-red-400">*</span></label>
                    <textarea
                      rows={3}
                      required
                      value={tcForm.input_data}
                      onChange={(e) => setTcForm({ ...tcForm, input_data: e.target.value })}
                      placeholder="Input to feed to student solution..."
                      className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono"
                    />
                  </div>

                  <div>
                    <label className="text-xs font-semibold text-muted-foreground">Expected stdout <span className="text-red-400">*</span></label>
                    <textarea
                      rows={3}
                      required
                      value={tcForm.expected_output}
                      onChange={(e) => setTcForm({ ...tcForm, expected_output: e.target.value })}
                      placeholder="Expected output from student solution..."
                      className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono"
                    />
                  </div>
                </>
              );
            })()}

              <div className="flex items-center justify-between p-3 rounded-xl bg-muted/30 border border-border">
                <div>
                  <p className="text-xs font-semibold text-foreground">Hidden Test Case</p>
                  <p className="text-[11px] text-muted-foreground">Hidden from candidate, used strictly for scoring</p>
                </div>
                <input
                  type="checkbox"
                  checked={tcForm.is_hidden}
                  onChange={(e) => setTcForm({ ...tcForm, is_hidden: e.target.checked })}
                  className="w-4 h-4 rounded text-primary focus:ring-primary cursor-pointer"
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Admin / Faculty Explanation (Optional)</label>
                <input
                  type="text"
                  value={tcForm.explanation}
                  onChange={(e) => setTcForm({ ...tcForm, explanation: e.target.value })}
                  placeholder="e.g. Edge case: zero input or max constraint"
                  className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowAddTestCaseModal(false);
                    setEditingTestCase(null);
                  }}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-500 rounded-xl cursor-pointer shadow-md"
                >
                  {editingTestCase ? "Save Changes" : "Add Test Case"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Paper Metadata Modal */}
      {showEditPaperModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">Edit Question Paper Details</h3>
            <p className="text-xs text-muted-foreground">
              Update the paper title or total marks allocation.
            </p>
            <form onSubmit={handleSavePaperMeta} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Paper Title <span className="text-red-400">*</span></label>
                <input
                  type="text"
                  required
                  value={editPaperForm.title}
                  onChange={(e) => setEditPaperForm({ ...editPaperForm, title: e.target.value })}
                  placeholder="e.g. Midterm 2026 Examination Paper"
                  className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Total Marks <span className="text-red-400">*</span></label>
                <input
                  type="number"
                  min={1}
                  required
                  value={editPaperForm.total_marks}
                  onChange={(e) => setEditPaperForm({ ...editPaperForm, total_marks: Number(e.target.value) })}
                  className="w-full mt-1 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowEditPaperModal(false)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-semibold text-white bg-primary hover:opacity-90 rounded-xl cursor-pointer shadow-md"
                >
                  Save Details
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Review Modal (Admin) */}
      {showReviewModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">Review Question Paper</h3>
            <p className="text-xs text-muted-foreground">
              Reviewing <strong className="text-foreground">{paper.title}</strong> (v{paper.version}) by {paper.author_name}
            </p>

            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setReviewAction("approve")}
                className={`flex-1 py-2 text-xs font-semibold rounded-xl border transition ${
                  reviewAction === "approve"
                    ? "bg-emerald-500/10 border-emerald-500/40 text-emerald-500"
                    : "border-border text-muted-foreground hover:bg-muted"
                }`}
              >
                Approve Paper
              </button>
              <button
                type="button"
                onClick={() => setReviewAction("reject")}
                className={`flex-1 py-2 text-xs font-semibold rounded-xl border transition ${
                  reviewAction === "reject"
                    ? "bg-rose-500/10 border-rose-500/40 text-rose-500"
                    : "border-border text-muted-foreground hover:bg-muted"
                }`}
              >
                Reject to Draft
              </button>
            </div>

            <div>
              <label className="text-xs font-semibold text-muted-foreground">
                Review Notes / Feedback {reviewAction === "reject" && <span className="text-rose-500">*</span>}
              </label>
              <textarea
                rows={3}
                value={reviewNotes}
                onChange={(e) => setReviewNotes(e.target.value)}
                placeholder={reviewAction === "reject" ? "Reason for rejection (required)..." : "Optional approval notes..."}
                className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowReviewModal(false)}
                className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleReviewAction}
                className={`px-4 py-2 text-xs font-semibold text-white rounded-xl ${
                  reviewAction === "approve" ? "bg-emerald-600 hover:bg-emerald-700" : "bg-rose-600 hover:bg-rose-700"
                }`}
              >
                Confirm {reviewAction === "approve" ? "Approval" : "Rejection"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Publish as Exam Modal */}
      {showPublishModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-lg rounded-2xl p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <h3 className="text-base font-bold text-foreground flex items-center gap-2">
                  <Send className="w-4 h-4 text-emerald-400" /> Publish Paper as Live Exam
                </h3>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Convert approved syllabus paper <strong className="text-foreground">{paper.title} (v{paper.version})</strong> into an active student examination
                </p>
              </div>
            </div>

            {(!paper.questions || paper.questions.length === 0) && (
              <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs flex items-start gap-2.5">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                <div>
                  <p className="font-semibold text-amber-200">This paper has no questions yet</p>
                  <p className="text-amber-300/80 mt-0.5">
                    An exam requires questions before it can be launched. Please add questions to the paper and approve it first.
                  </p>
                </div>
              </div>
            )}

            <form onSubmit={handlePublishExam} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Examination Title <span className="text-red-400">*</span></label>
                <input
                  type="text"
                  required
                  value={publishForm.title}
                  onChange={(e) => setPublishForm({ ...publishForm, title: e.target.value })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Window Start <span className="text-red-400">*</span></label>
                  <input
                    type="datetime-local"
                    required
                    value={publishForm.scheduledStart}
                    onChange={(e) => setPublishForm({ ...publishForm, scheduledStart: e.target.value })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Window End <span className="text-red-400">*</span></label>
                  <input
                    type="datetime-local"
                    required
                    value={publishForm.scheduledEnd}
                    onChange={(e) => setPublishForm({ ...publishForm, scheduledEnd: e.target.value })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Candidate Duration (Minutes) <span className="text-red-400">*</span></label>
                <input
                  type="number"
                  min={5}
                  max={600}
                  required
                  value={publishForm.durationMinutes}
                  onChange={(e) => setPublishForm({ ...publishForm, durationMinutes: Number(e.target.value) || 60 })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>

              <div className="flex items-center justify-between p-3 rounded-xl bg-muted/30 border border-border">
                <div>
                  <p className="text-xs font-semibold text-foreground">Publish Immediately</p>
                  <p className="text-[11px] text-muted-foreground">Enrolled cohort students will see this exam right away</p>
                </div>
                <input
                  type="checkbox"
                  checked={publishForm.isPublished}
                  onChange={(e) => setPublishForm({ ...publishForm, isPublished: e.target.checked })}
                  className="w-4 h-4 rounded text-primary focus:ring-primary cursor-pointer"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowPublishModal(false)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={publishing || !paper.questions || paper.questions.length === 0}
                  className="px-4 py-2 text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed rounded-xl flex items-center gap-1.5 cursor-pointer shadow-md"
                >
                  <Send className="w-3.5 h-3.5" />
                  {!paper.questions || paper.questions.length === 0
                    ? "Cannot Publish (0 Questions)"
                    : publishing
                    ? "Publishing..."
                    : "Confirm & Publish Exam"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
