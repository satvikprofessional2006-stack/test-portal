"use client";

import { useEffect, useState, useMemo } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { papersApi, academicApi, examsApi } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import ActionMenu from "@/components/ActionMenu";
import {
  FileText, Plus, Search, CheckCircle2, Clock, XCircle,
  Lock, ArrowUpRight, Copy, BookOpen, Send, AlertTriangle, Eye, Calendar, Sparkles, GraduationCap, Trash2,
  Radio, ExternalLink, Archive, RotateCcw
} from "lucide-react";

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
  review_notes?: string;
  total_marks: number;
  created_at: string;
  updated_at: string;
  question_count?: number;
  questions?: any[];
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

export default function QuestionPapersPage() {
  const router = useRouter();
  const { user, hasHydrated } = useAuthStore();
  const isAdmin = user?.role === "admin";
  const isFaculty = user?.role === "faculty";

  const [papers, setPapers] = useState<QuestionPaper[]>([]);
  const [mySubjects, setMySubjects] = useState<any[]>([]);
  const [allSubjects, setAllSubjects] = useState<any[]>([]);
  const [departments, setDepartments] = useState<any[]>([]);
  const [programs, setPrograms] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [facultyTab, setFacultyTab] = useState<"papers" | "subjects">("papers");

  // Modals
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showReviewModal, setShowReviewModal] = useState(false);
  const [showDetailModal, setShowDetailModal] = useState(false);
  const [selectedPaper, setSelectedPaper] = useState<QuestionPaper | null>(null);
  const [reviewAction, setReviewAction] = useState<"approve" | "reject">("approve");
  const [reviewNotes, setReviewNotes] = useState("");

  // Publish as Exam Modal state
  const [showPublishModal, setShowPublishModal] = useState(false);
  const [publishingPaper, setPublishingPaper] = useState<QuestionPaper | null>(null);
  const [publishForm, setPublishForm] = useState({
    title: "",
    durationMinutes: 60,
    scheduledStart: "",
    scheduledEnd: "",
    isPublished: true,
  });
  const [publishing, setPublishing] = useState(false);

  // Create Form: Scoped 6-field academic hierarchy
  const [createForm, setCreateForm] = useState({
    title: "",
    department: 0,
    program: 0,
    semester: 0,
    subject: 0,
    academic_year: "2026-27",
    total_marks: 100,
  });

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

  const loadData = async () => {
    if (!hasHydrated) return;
    try {
      setLoading(true);
      const isFac = user?.role === "faculty";
      const paperParams: any = {};
      if (statusFilter === "archived") {
        paperParams.status = "archived";
      } else if (statusFilter !== "all") {
        paperParams.status = statusFilter;
      }
      if (search.trim()) {
        paperParams.search = search.trim();
      }

      const [papersRes, subjectsRes, deptsRes, progsRes] = await Promise.allSettled([
        papersApi.list(paperParams),
        isFac ? academicApi.mySubjects() : academicApi.subjects(),
        academicApi.departments(),
        academicApi.programs(),
      ]);

      if (papersRes.status === "fulfilled") {
        const d = papersRes.value.data;
        setPapers(d.data || d.results || (Array.isArray(d) ? d : []));
      }

      if (subjectsRes.status === "fulfilled") {
        const d = subjectsRes.value.data;
        const list = d.data || d.results || (Array.isArray(d) ? d : []);
        if (isFac) {
          setMySubjects(list);
        } else {
          setAllSubjects(list);
        }
      }

      if (deptsRes.status === "fulfilled") {
        const d = deptsRes.value.data;
        setDepartments(d.data || d.results || (Array.isArray(d) ? d : []));
      }

      if (progsRes.status === "fulfilled") {
        const d = progsRes.value.data;
        setPrograms(d.data || d.results || (Array.isArray(d) ? d : []));
      }
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to load question papers"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [hasHydrated, user?.id, user?.role, statusFilter]);

  const handleCreatePaper = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!createForm.title.trim()) {
      toast.error("Please enter a paper title.");
      return;
    }
    if (!createForm.department) {
      toast.error("Please select a department.");
      return;
    }
    if (!createForm.subject) {
      toast.error("Please select a subject.");
      return;
    }
    try {
      await papersApi.create({
        title: createForm.title.trim(),
        subject: createForm.subject,
        department: createForm.department || undefined,
        program: createForm.program || undefined,
        semester: createForm.semester || undefined,
        total_marks: createForm.total_marks || 100,
        academic_year: createForm.academic_year || undefined,
      });
      toast.success("Question paper draft created successfully");
      setShowCreateModal(false);
      setCreateForm({
        title: "",
        department: 0,
        program: 0,
        semester: 0,
        subject: 0,
        academic_year: "2026-27",
        total_marks: 100,
      });
      loadData();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error creating paper"));
    }
  };

  const handleSubmitForReview = async (paperId: number) => {
    if (!window.confirm("Submit this paper for Chief Admin review? You will not be able to edit it while under review.")) return;
    try {
      await papersApi.submit(paperId);
      toast.success("Question paper submitted for review");
      loadData();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to submit paper"));
    }
  };

  const handleReview = async () => {
    if (!selectedPaper) return;
    try {
      if (reviewAction === "approve") {
        await papersApi.approve(selectedPaper.id, reviewNotes);
        toast.success("Paper approved successfully");
      } else {
        if (!reviewNotes) {
          toast.error("Please provide review notes explaining the rejection");
          return;
        }
        await papersApi.reject(selectedPaper.id, reviewNotes);
        toast.success("Paper rejected back to draft");
      }
      setShowReviewModal(false);
      setReviewNotes("");
      loadData();
    } catch (err: any) {
      toast.error(formatApiError(err, "Review action failed"));
    }
  };

  const handleCreateNewVersion = async (paperId: number) => {
    if (!window.confirm("Create a new editable version from this paper?")) return;
    try {
      await papersApi.newVersion(paperId);
      toast.success("New draft version created");
      loadData();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to create new version"));
    }
  };

  const handleArchivePaper = async (paperId: number) => {
    if (!window.confirm("Archive this question paper? It will be hidden from the active list, but all historical exams and submissions will remain intact.")) return;
    try {
      await papersApi.archive(paperId);
      toast.success("Question paper archived successfully");
      loadData();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to archive paper"));
    }
  };

  const handleRestorePaper = async (paperId: number) => {
    try {
      await papersApi.restore(paperId);
      toast.success("Question paper restored to active list");
      loadData();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to restore paper"));
    }
  };

  const openPublishModal = (paper: QuestionPaper) => {
    setPublishingPaper(paper);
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
    if (!publishingPaper) return;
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
        description: `Official examination for ${publishingPaper.subject_name || publishingPaper.title}`,
        instructions: "1. Read each question carefully.\n2. Submit code before timer expires.\n3. Anti-cheat monitoring is active.",
        scheduled_start: start.toISOString(),
        scheduled_end: end.toISOString(),
        duration_seconds: durationSeconds,
        allowed_languages: ["python", "javascript", "cpp", "c", "java"],
        passing_score: 40,
        max_violations: 5,
        is_published: publishForm.isPublished,
        question_paper: publishingPaper.id,
        question_paper_version: publishingPaper.version,
        subject: publishingPaper.subject,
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

  const handleDeletePaper = async (paperId: number, paperTitle: string) => {
    if (!window.confirm(`Delete question paper "${paperTitle}"?`)) return;
    try {
      await papersApi.delete(paperId);
      toast.success("Question paper deleted successfully");
      loadData();
    } catch (err: any) {
      toast.error(formatApiError(err, "Failed to delete question paper"));
    }
  };

  const getStatusBadge = (status: QuestionPaper["status"]) => {
    switch (status) {
      case "draft":
        return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-500/10 text-slate-400 border border-slate-500/20"><Clock className="h-3 w-3" /> Draft</span>;
      case "submitted":
        return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-amber-500/10 text-amber-500 border border-amber-500/20"><Send className="h-3 w-3" /> Under Review</span>;
      case "approved":
        return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/10 text-emerald-500 border border-emerald-500/20"><CheckCircle2 className="h-3 w-3" /> Approved</span>;
      case "rejected":
        return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-rose-500/10 text-rose-500 border border-rose-500/20"><XCircle className="h-3 w-3" /> Rejected</span>;
      case "locked":
        return <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-purple-500/10 text-purple-400 border border-purple-500/20"><Lock className="h-3 w-3" /> Locked</span>;
      default:
        return null;
    }
  };

  const getLinkedExamBadge = (linkedExam: NonNullable<QuestionPaper["linked_exam"]>) => {
    switch (linkedExam.status) {
      case "live":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
            </span>
            <Radio className="h-2.5 w-2.5" /> Exam Live
          </span>
        );
      case "upcoming":
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-teal-500/15 text-teal-300 border border-teal-500/30">
            <CheckCircle2 className="h-2.5 w-2.5 text-teal-400" /> Exam Published
          </span>
        );
      case "ended":
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-500/15 text-slate-400 border border-slate-500/30">
            <Clock className="h-2.5 w-2.5" /> Exam Ended
          </span>
        );
      case "draft":
      default:
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
            <FileText className="h-2.5 w-2.5 text-amber-400" /> Exam Draft
          </span>
        );
    }
  };

  const filteredPapers = papers.filter((p) => {
    const matchesSearch =
      p.title.toLowerCase().includes(search.toLowerCase()) ||
      (p.subject_name || "").toLowerCase().includes(search.toLowerCase()) ||
      (p.subject_code || "").toLowerCase().includes(search.toLowerCase());
    if (!matchesSearch) return false;
    if (statusFilter === "archived") return Boolean(p.is_archived);
    if (p.is_archived) return false;
    if (statusFilter !== "all" && p.status !== statusFilter) return false;
    return true;
  });

  // Strictly scoped: Faculty only sees assigned subjects; Chief Admin sees all university subjects
  interface ScopedAssignment {
    assignmentId?: number;
    subjectId: number;
    subjectCode: string;
    subjectName: string;
    departmentId: number;
    departmentCode: string;
    departmentName: string;
    programId: number;
    programCode: string;
    programName: string;
    semester: number;
    academicYear: string;
  }

  const normalizedAssignments = useMemo<ScopedAssignment[]>(() => {
    if (isFaculty) {
      // Faculty is strictly scoped to active assignments
      return mySubjects.map((item: any) => ({
        assignmentId: item.assignment_id,
        subjectId: Number(item.subject_id ?? item.subject ?? item.id ?? 0),
        subjectCode: String(item.subject_code ?? item.code ?? ""),
        subjectName: String(item.subject_name ?? item.name ?? ""),
        departmentId: Number(item.department_id ?? item.department ?? 0),
        departmentCode: String(item.department_code ?? ""),
        departmentName: String(item.department_name ?? item.department_code ?? ""),
        programId: Number(item.program_id ?? item.program ?? 0),
        programCode: String(item.program_code ?? ""),
        programName: String(item.program_name ?? item.program_code ?? ""),
        semester: Number(item.semester ?? 0),
        academicYear: String(item.academic_year ?? "2026-27"),
      })).filter((a) => a.subjectId > 0 && a.subjectCode);
    }

    // Admin scope: Map all university subjects with department & program metadata
    return allSubjects.map((item: any) => {
      const deptId = Number(item.department_id ?? item.department ?? 0);
      const progId = Number(item.program_id ?? item.program ?? 0);
      const deptObj = departments.find((d: any) => d.id === deptId);
      const progObj = programs.find((p: any) => p.id === progId);

      return {
        subjectId: Number(item.id ?? item.subject_id ?? 0),
        subjectCode: String(item.code ?? item.subject_code ?? ""),
        subjectName: String(item.name ?? item.subject_name ?? ""),
        departmentId: deptId,
        departmentCode: String(item.department_code || deptObj?.code || ""),
        departmentName: String(item.department_name || deptObj?.name || deptObj?.code || ""),
        programId: progId,
        programCode: String(item.program_code || progObj?.code || ""),
        programName: String(item.program_name || progObj?.name || progObj?.code || ""),
        semester: Number(item.semester ?? 0),
        academicYear: "2026-27",
      };
    }).filter((a) => a.subjectId > 0 && a.subjectCode);
  }, [isFaculty, mySubjects, allSubjects, departments, programs]);

  // 1. Available Departments (server-scoped to assignments)
  const availableDepartments = useMemo(() => {
    const map = new Map<number, { id: number; code: string; name: string }>();
    normalizedAssignments.forEach((a) => {
      if (a.departmentId > 0 && !map.has(a.departmentId)) {
        map.set(a.departmentId, {
          id: a.departmentId,
          code: a.departmentCode,
          name: a.departmentName || a.departmentCode || `Department #${a.departmentId}`,
        });
      }
    });
    if (isAdmin && departments.length > 0) {
      departments.forEach((d: any) => {
        if (d.id > 0 && !map.has(d.id)) {
          map.set(d.id, {
            id: d.id,
            code: d.code || "",
            name: d.name || d.code || `Department #${d.id}`,
          });
        }
      });
    }
    return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name));
  }, [normalizedAssignments, isAdmin, departments]);

  // 2. Available Programs / Branches (server-scoped to selected department)
  const availablePrograms = useMemo(() => {
    const map = new Map<number, { id: number; code: string; name: string }>();
    normalizedAssignments
      .filter((a) => !createForm.department || a.departmentId === createForm.department)
      .forEach((a) => {
        if (a.programId > 0 && !map.has(a.programId)) {
          map.set(a.programId, {
            id: a.programId,
            code: a.programCode,
            name: a.programName || a.programCode || `Program #${a.programId}`,
          });
        }
      });
    if (isAdmin && programs.length > 0) {
      programs
        .filter((p: any) => !createForm.department || p.department === createForm.department || p.department_id === createForm.department)
        .forEach((p: any) => {
          if (p.id > 0 && !map.has(p.id)) {
            map.set(p.id, {
              id: p.id,
              code: p.code || "",
              name: p.name || p.code || `Program #${p.id}`,
            });
          }
        });
    }
    return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name));
  }, [normalizedAssignments, createForm.department, isAdmin, programs]);

  // 3. Available Semesters (server-scoped to department + program)
  const availableSemesters = useMemo(() => {
    const s = new Set<number>();
    normalizedAssignments
      .filter((a) => {
        const matchDept = !createForm.department || a.departmentId === createForm.department;
        const matchProg = !createForm.program || a.programId === createForm.program;
        return matchDept && matchProg;
      })
      .forEach((a) => {
        if (a.semester > 0) s.add(a.semester);
      });
    if (s.size === 0 && isAdmin) {
      for (let i = 1; i <= 8; i++) s.add(i);
    }
    return Array.from(s).sort((a, b) => a - b);
  }, [normalizedAssignments, createForm.department, createForm.program, isAdmin]);

  // 4. Available Subjects (server-scoped to department + program + semester)
  const availableSubjects = useMemo(() => {
    const map = new Map<number, ScopedAssignment>();
    normalizedAssignments
      .filter((a) => {
        const matchDept = !createForm.department || a.departmentId === createForm.department;
        const matchProg = !createForm.program || a.programId === createForm.program;
        const matchSem = !createForm.semester || a.semester === createForm.semester;
        return matchDept && matchProg && matchSem;
      })
      .forEach((a) => {
        if (a.subjectId > 0 && !map.has(a.subjectId)) {
          map.set(a.subjectId, a);
        }
      });
    return Array.from(map.values()).sort((a, b) => a.subjectCode.localeCompare(b.subjectCode));
  }, [normalizedAssignments, createForm.department, createForm.program, createForm.semester]);

  // 5. Available Academic Years (server-scoped to selected subject/assignments)
  const availableAcademicYears = useMemo(() => {
    const s = new Set<string>();
    normalizedAssignments
      .filter((a) => {
        const matchDept = !createForm.department || a.departmentId === createForm.department;
        const matchProg = !createForm.program || a.programId === createForm.program;
        const matchSem = !createForm.semester || a.semester === createForm.semester;
        const matchSub = !createForm.subject || a.subjectId === createForm.subject;
        return matchDept && matchProg && matchSem && matchSub;
      })
      .forEach((a) => {
        if (a.academicYear) s.add(a.academicYear);
      });
    if (s.size === 0) {
      s.add("2026-27");
      s.add("2025-26");
    }
    return Array.from(s).sort().reverse();
  }, [normalizedAssignments, createForm.department, createForm.program, createForm.semester, createForm.subject]);

  const handleOpenCreateModal = () => {
    const firstAssn = normalizedAssignments[0];
    const initialDept = availableDepartments.length === 1 ? availableDepartments[0].id : (firstAssn?.departmentId || 0);
    const initialProg = firstAssn?.programId || 0;
    const initialSem = firstAssn?.semester || 0;
    const initialSubId = firstAssn?.subjectId || 0;
    const initialAy = firstAssn?.academicYear || "2026-27";

    setCreateForm({
      title: firstAssn ? `${firstAssn.subjectName} Question Paper` : "",
      department: initialDept,
      program: initialProg,
      semester: initialSem,
      subject: initialSubId,
      academic_year: initialAy,
      total_marks: 100,
    });
    setShowCreateModal(true);
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
            <FileText className="h-7 w-7 text-primary" />
            Academic Question Papers
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            {isFaculty
              ? "Author and manage question papers strictly for your assigned academic subjects"
              : "Chief Admin repository: Review, approve, lock, and version university question papers"}
          </p>
        </div>

        <button
          onClick={handleOpenCreateModal}
          className="flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground text-xs font-semibold rounded-xl hover:opacity-90 transition shadow-sm cursor-pointer self-start sm:self-auto"
        >
          <Plus className="h-4 w-4" /> Create Question Paper
        </button>
      </div>

      {/* Faculty Mode Tab Switcher */}
      {isFaculty && (
        <div className="flex items-center gap-2 border-b border-border">
          <button
            onClick={() => setFacultyTab("papers")}
            className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-all flex items-center gap-2 cursor-pointer ${facultyTab === "papers"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
          >
            <FileText className="w-4 h-4" /> Question Papers ({papers.length})
          </button>
          <button
            onClick={() => setFacultyTab("subjects")}
            className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-all flex items-center gap-2 cursor-pointer ${facultyTab === "subjects"
              ? "border-primary text-primary"
              : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
          >
            <GraduationCap className="w-4 h-4" /> My Assigned Subjects ({mySubjects.length})
          </button>
        </div>
      )}

      {/* Tab: My Assigned Subjects (Faculty View) */}
      {isFaculty && facultyTab === "subjects" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-xs text-muted-foreground">
              Academic subjects officially assigned to you. You are authorized to author, revise, and submit examination question papers for these subjects.
            </p>
          </div>

          {mySubjects.length === 0 ? (
            <div className="p-12 text-center rounded-2xl bg-card border border-border">
              <GraduationCap className="w-10 h-10 text-muted-foreground mx-auto mb-2 opacity-50" />
              <h3 className="text-sm font-semibold text-foreground">No active subject assignments</h3>
              <p className="text-xs text-muted-foreground mt-1 max-w-sm mx-auto">
                The Chief Administrator has not linked your profile to any academic course yet.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {mySubjects.map((sub, idx) => (
                <div
                  key={sub.assignment_id || sub.subject_id || idx}
                  className="p-5 rounded-2xl bg-card border border-border hover:border-primary/50 transition-all shadow-xs space-y-3 flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2 mb-2">
                      <span className="font-mono text-xs font-black text-primary px-2 py-0.5 rounded-md bg-primary/10 border border-primary/20">
                        {sub.subject_code}
                      </span>
                      <span className="text-[11px] text-muted-foreground font-semibold">
                        Sem {sub.semester || "—"}{sub.section ? ` • Sec ${sub.section}` : ""}
                      </span>
                    </div>
                    <h3 className="text-sm font-bold text-foreground leading-snug">
                      {sub.subject_name}
                    </h3>
                    <div className="mt-2 space-y-1 text-[11px] text-muted-foreground">
                      <p>Department: <span className="text-foreground font-medium">{sub.department_name || sub.department_code}</span></p>
                      {sub.program_name && (
                        <p>Program: <span className="text-foreground font-medium">{sub.program_name}</span></p>
                      )}
                      {sub.academic_year && (
                        <p>Academic Year: <span className="text-foreground font-medium">{sub.academic_year}</span></p>
                      )}
                    </div>
                  </div>

                  <div className="pt-3 border-t border-border/60 flex items-center justify-between">
                    <span className="text-[11px] text-emerald-500 font-semibold flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Authorized
                    </span>
                    <button
                      onClick={() => {
                        setCreateForm({
                          title: `${sub.subject_name || sub.name} Question Paper`,
                          department: sub.department_id || sub.department || 0,
                          program: sub.program_id || sub.program || 0,
                          semester: sub.semester || 1,
                          subject: sub.subject_id || sub.subject || sub.id,
                          academic_year: sub.academic_year || "2026-27",
                          total_marks: 100,
                        });
                        setShowCreateModal(true);
                      }}
                      className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-primary text-primary-foreground hover:opacity-90 transition-all shadow-xs cursor-pointer flex items-center gap-1"
                    >
                      <Plus className="w-3.5 h-3.5" /> Author Paper
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Main Papers Section */}
      {(!isFaculty || facultyTab === "papers") && (
        <div className="space-y-4">

          {/* Filters & Search */}
          <div className="flex flex-col sm:flex-row gap-3 items-center justify-between">
            <div className="relative w-full sm:w-80">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
              <input
                type="text"
                placeholder="Search papers by title or subject..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-xs bg-card border border-border rounded-xl text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              />
            </div>

            <div className="flex items-center gap-1.5 overflow-x-auto w-full sm:w-auto">
              {["all", "draft", "submitted", "approved", "rejected", "locked", "archived"].map((st) => (
                <button
                  key={st}
                  onClick={() => setStatusFilter(st)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold capitalize transition cursor-pointer ${statusFilter === st
                    ? st === "archived"
                      ? "bg-purple-600 text-white"
                      : "bg-primary text-primary-foreground"
                    : "bg-card text-muted-foreground hover:bg-muted border border-border"
                    }`}
                >
                  {st === "submitted" ? "Under Review" : st === "archived" ? "Archived" : st}
                </button>
              ))}
            </div>
          </div>

          {/* Papers Table */}
          {loading ? (
            <div className="flex justify-center p-12">
              <div className="h-8 w-8 rounded-full border-2 border-primary border-t-transparent animate-spin" />
            </div>
          ) : (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Paper Title & Version</th>
                    <th className="py-3 px-4">Subject</th>
                    <th className="py-3 px-4">Academic Scope</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Author</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {filteredPapers.map((paper) => {
                    const isAuthorOrAdmin = isAdmin || Boolean(user?.id && (paper.created_by === user.id || paper.author === user.id));
                    return (
                      <tr key={paper.id} className="hover:bg-muted/30 transition">
                        <td className="py-3.5 px-4">
                          <Link
                            href={`/admin/papers/${paper.id}`}
                            className="font-semibold text-foreground flex items-center gap-2 hover:text-primary transition-colors group"
                            title="Open paper studio to review questions, statements, and test cases"
                          >
                            <FileText className="h-4 w-4 text-primary shrink-0" />
                            <span className="group-hover:underline">{paper.title}</span>
                          </Link>
                          <div className="text-[11px] text-muted-foreground mt-0.5 pl-6">
                            v{paper.version} • {paper.total_marks} marks
                          </div>
                        </td>
                        <td className="py-3.5 px-4 text-muted-foreground">
                          <div className="font-mono font-semibold text-foreground text-[11px]">{paper.subject_code}</div>
                          <div className="text-[11px] text-muted-foreground">{paper.subject_name}</div>
                        </td>
                        <td className="py-3.5 px-4 text-muted-foreground">
                          <div>{paper.department_name || "—"}</div>
                          <div className="text-[11px] text-muted-foreground/70">
                            {paper.program_name ? `${paper.program_name} (Sem ${paper.semester || "All"})` : "All Programs"}
                          </div>
                        </td>
                        <td className="py-3.5 px-4">
                          <div className="flex flex-col gap-1 items-start">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              {getStatusBadge(paper.status)}
                              {paper.is_archived && (
                                <span className="px-2 py-0.5 text-[10px] font-semibold bg-purple-500/15 text-purple-300 border border-purple-500/30 rounded-lg flex items-center gap-1">
                                  <Archive className="h-3 w-3" /> Archived
                                </span>
                              )}
                            </div>
                            {paper.linked_exam && (
                              <div className="mt-1 flex flex-col gap-0.5">
                                {getLinkedExamBadge(paper.linked_exam)}
                                <span
                                  className="text-[10px] text-muted-foreground/90 font-mono truncate max-w-[150px] block"
                                  title={`Exam: ${paper.linked_exam.title}`}
                                >
                                  {paper.linked_exam.title}
                                </span>
                              </div>
                            )}
                          </div>
                          {paper.review_notes && paper.status === "rejected" && (
                            <div className="text-[10px] text-rose-400 mt-1 max-w-xs truncate" title={paper.review_notes}>
                              Note: {paper.review_notes}
                            </div>
                    )}
                  </td>
                <td className="py-3.5 px-4">
                  <div className="font-medium text-foreground">{paper.author_name}</div>
                  <div className="text-[10px] text-muted-foreground">{paper.author_email}</div>
                </td>
                <td className="py-3.5 px-4 text-right">
                  <div className="flex items-center justify-end gap-1.5">
                    {!isAdmin && paper.status === "approved" && (
                      <span className="px-2 py-0.5 text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded-lg flex items-center gap-1">
                        <CheckCircle2 className="h-3 w-3" /> Approved
                      </span>
                    )}
                    <ActionMenu
                      ariaLabel={`Actions for ${paper.title}`}
                      items={[
                        {
                          id: "view-edit",
                          label: isAuthorOrAdmin && (paper.status === "draft" || paper.status === "rejected") ? "Edit Paper" : "View Paper",
                          icon: Eye,
                          onClick: () => router.push(`/admin/papers/${paper.id}`),
                        },
                        {
                          id: "submit-review",
                          label: "Submit for Review",
                          icon: Send,
                          onClick: () => handleSubmitForReview(paper.id),
                          hidden: !((paper.status === "draft" || paper.status === "rejected") && isAuthorOrAdmin),
                        },
                        {
                          id: "review",
                          label: "Review Paper",
                          icon: CheckCircle2,
                          onClick: async () => {
                            setSelectedPaper(paper);
                            setReviewAction("approve");
                            setReviewNotes("");
                            setShowReviewModal(true);
                            try {
                              const res = await papersApi.detail(paper.id);
                              setSelectedPaper(res.data.data || res.data);
                            } catch { }
                          },
                          hidden: !(isAdmin && paper.status === "submitted"),
                        },
                        {
                          id: "publish-exam",
                          label: "Publish as Exam",
                          icon: Send,
                          onClick: () => openPublishModal(paper),
                          hidden: !(isAdmin && paper.status === "approved" && !paper.linked_exam),
                        },
                        {
                          id: "view-exam",
                          label: "View Linked Exam",
                          icon: ExternalLink,
                          onClick: () => router.push(`/admin/exams/${paper.linked_exam!.id}`),
                          hidden: !(isAdmin && paper.linked_exam),
                        },
                        {
                          id: "new-version",
                          label: "Create New Version",
                          icon: Copy,
                          onClick: () => handleCreateNewVersion(paper.id),
                          hidden: !((paper.status === "approved" || paper.status === "locked") && isAuthorOrAdmin && !paper.is_archived),
                        },
                        {
                          id: "restore",
                          label: "Restore Paper",
                          icon: RotateCcw,
                          onClick: () => handleRestorePaper(paper.id),
                          hidden: !(isAdmin && paper.is_archived),
                          separatorBefore: true,
                        },
                        {
                          id: "archive",
                          label: "Archive Paper",
                          icon: Archive,
                          onClick: () => handleArchivePaper(paper.id),
                          hidden: !(isAdmin && !paper.is_archived && (paper.status === "approved" || paper.status === "locked")),
                          separatorBefore: true,
                        },
                        {
                          id: "delete",
                          label: "Delete Draft",
                          icon: Trash2,
                          onClick: () => handleDeletePaper(paper.id, paper.title),
                          hidden: !((paper.status === "draft" || paper.status === "rejected") && isAuthorOrAdmin),
                          separatorBefore: true,
                          destructive: true,
                        },
                      ]}
                    />
                  </div>
                </td>
              </tr>
              );
              })}

                  {filteredPapers.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-muted-foreground">
                        No question papers found matching your criteria.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )
          }
        </div >
      )}

      {/* Create Paper Modal: 6-Field Academic Architecture */}
      {
        showCreateModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
            <div className="bg-card border border-border w-full max-w-lg rounded-2xl p-6 shadow-xl space-y-4 max-h-[92vh] overflow-y-auto">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-foreground">Create Question Paper Draft</h3>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    {isFaculty
                      ? "Author a question paper strictly scoped to your assigned academic subjects."
                      : "Configure target academic scope and subject for this university question paper."}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="text-muted-foreground hover:text-foreground text-sm font-semibold p-1 cursor-pointer"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleCreatePaper} className="space-y-3.5">
                {/* 1. Paper Title */}
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Paper Title</label>
                  <input
                    type="text"
                    required
                    value={createForm.title}
                    onChange={(e) => setCreateForm({ ...createForm, title: e.target.value })}
                    placeholder="e.g. Midterm 2026 Paper A"
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                  />
                </div>

                {/* 2. Department */}
                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-muted-foreground">Department</label>
                    {availableDepartments.length > 0 && (
                      <span className="text-[10px] text-muted-foreground">
                        {availableDepartments.length} available
                      </span>
                    )}
                  </div>
                  <select
                    required
                    value={createForm.department}
                    onChange={(e) => {
                      const deptId = Number(e.target.value);
                      const matchingProgs = normalizedAssignments.filter((a) => a.departmentId === deptId);
                      const uniqueProgs = Array.from(new Set(matchingProgs.map((a) => a.programId).filter(Boolean)));
                      const nextProg = uniqueProgs.length === 1 ? uniqueProgs[0] : 0;

                      const matchingSems = nextProg ? matchingProgs.filter((a) => a.programId === nextProg) : matchingProgs;
                      const uniqueSems = Array.from(new Set(matchingSems.map((a) => a.semester).filter(Boolean)));
                      const nextSem = uniqueSems.length === 1 ? uniqueSems[0] : 0;

                      const matchingSubs = nextSem ? matchingSems.filter((a) => a.semester === nextSem) : [];
                      const uniqueSubs = Array.from(new Set(matchingSubs.map((a) => a.subjectId).filter(Boolean)));
                      const nextSub = uniqueSubs.length === 1 ? uniqueSubs[0] : 0;
                      const chosenSub = matchingSubs.find((a) => a.subjectId === nextSub);

                      setCreateForm((prev) => ({
                        ...prev,
                        department: deptId,
                        program: nextProg,
                        semester: nextSem,
                        subject: nextSub,
                        academic_year: chosenSub?.academicYear || prev.academic_year || "2026-27",
                        title: chosenSub && (!prev.title || prev.title.endsWith("Question Paper"))
                          ? `${chosenSub.subjectName} Question Paper`
                          : prev.title,
                      }));
                    }}
                    style={{ colorScheme: "dark" }}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-card border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
                  >
                    <option value={0} disabled style={{ backgroundColor: "#1e293b", color: "#94a3b8" }}>
                      {availableDepartments.length === 0 ? "No assigned departments..." : "Select Department..."}
                    </option>
                    {availableDepartments.map((d) => (
                      <option key={d.id} value={d.id} style={{ backgroundColor: "#1e293b", color: "#f8fafc" }}>
                        {d.name} ({d.code})
                      </option>
                    ))}
                  </select>
                </div>

                {/* 3. Program / Branch */}
                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-muted-foreground">Program / Branch</label>
                    {availablePrograms.length > 0 && (
                      <span className="text-[10px] text-muted-foreground">
                        {availablePrograms.length} available
                      </span>
                    )}
                  </div>
                  <select
                    required
                    value={createForm.program}
                    onChange={(e) => {
                      const progId = Number(e.target.value);
                      const matchingSems = normalizedAssignments.filter(
                        (a) => (!createForm.department || a.departmentId === createForm.department) && a.programId === progId
                      );
                      const uniqueSems = Array.from(new Set(matchingSems.map((a) => a.semester).filter(Boolean)));
                      const nextSem = uniqueSems.length === 1 ? uniqueSems[0] : 0;

                      const matchingSubs = nextSem ? matchingSems.filter((a) => a.semester === nextSem) : [];
                      const uniqueSubs = Array.from(new Set(matchingSubs.map((a) => a.subjectId).filter(Boolean)));
                      const nextSub = uniqueSubs.length === 1 ? uniqueSubs[0] : 0;
                      const chosenSub = matchingSubs.find((a) => a.subjectId === nextSub);

                      setCreateForm((prev) => ({
                        ...prev,
                        program: progId,
                        semester: nextSem,
                        subject: nextSub,
                        academic_year: chosenSub?.academicYear || prev.academic_year || "2026-27",
                        title: chosenSub && (!prev.title || prev.title.endsWith("Question Paper"))
                          ? `${chosenSub.subjectName} Question Paper`
                          : prev.title,
                      }));
                    }}
                    style={{ colorScheme: "dark" }}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-card border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
                  >
                    <option value={0} disabled style={{ backgroundColor: "#1e293b", color: "#94a3b8" }}>
                      {availablePrograms.length === 0 ? "Select department first..." : "Select Program / Branch..."}
                    </option>
                    {availablePrograms.map((p) => (
                      <option key={p.id} value={p.id} style={{ backgroundColor: "#1e293b", color: "#f8fafc" }}>
                        {p.name} ({p.code})
                      </option>
                    ))}
                  </select>
                </div>

                {/* 4. Semester */}
                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-muted-foreground">Semester</label>
                    {availableSemesters.length > 0 && (
                      <span className="text-[10px] text-muted-foreground">
                        {availableSemesters.length} available
                      </span>
                    )}
                  </div>
                  <select
                    required
                    value={createForm.semester}
                    onChange={(e) => {
                      const sem = Number(e.target.value);
                      const matchingSubs = normalizedAssignments.filter(
                        (a) =>
                          (!createForm.department || a.departmentId === createForm.department) &&
                          (!createForm.program || a.programId === createForm.program) &&
                          a.semester === sem
                      );
                      const uniqueSubs = Array.from(new Set(matchingSubs.map((a) => a.subjectId).filter(Boolean)));
                      const nextSub = uniqueSubs.length === 1 ? uniqueSubs[0] : 0;
                      const chosenSub = matchingSubs.find((a) => a.subjectId === nextSub);

                      setCreateForm((prev) => ({
                        ...prev,
                        semester: sem,
                        subject: nextSub,
                        academic_year: chosenSub?.academicYear || prev.academic_year || "2026-27",
                        title: chosenSub && (!prev.title || prev.title.endsWith("Question Paper"))
                          ? `${chosenSub.subjectName} Question Paper`
                          : prev.title,
                      }));
                    }}
                    style={{ colorScheme: "dark" }}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-card border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
                  >
                    <option value={0} disabled style={{ backgroundColor: "#1e293b", color: "#94a3b8" }}>
                      {availableSemesters.length === 0 ? "Select program first..." : "Select Semester..."}
                    </option>
                    {availableSemesters.map((s) => (
                      <option key={s} value={s} style={{ backgroundColor: "#1e293b", color: "#f8fafc" }}>
                        Semester {s}
                      </option>
                    ))}
                  </select>
                </div>

                {/* 5. Subject */}
                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-muted-foreground">Subject</label>
                    {availableSubjects.length > 0 && (
                      <span className="text-[10px] text-emerald-400 font-medium">
                        {availableSubjects.length} available
                      </span>
                    )}
                  </div>
                  <select
                    required
                    value={createForm.subject}
                    onChange={(e) => {
                      const subId = Number(e.target.value);
                      const chosen = normalizedAssignments.find((a) => a.subjectId === subId);
                      if (!chosen) return;
                      setCreateForm((prev) => ({
                        ...prev,
                        subject: subId,
                        department: chosen.departmentId || prev.department,
                        program: chosen.programId || prev.program,
                        semester: chosen.semester || prev.semester,
                        academic_year: chosen.academicYear || prev.academic_year || "2026-27",
                        title: !prev.title || prev.title.endsWith("Question Paper")
                          ? `${chosen.subjectName} Question Paper`
                          : prev.title,
                      }));
                    }}
                    style={{ colorScheme: "dark" }}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-card border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
                  >
                    <option value={0} disabled style={{ backgroundColor: "#1e293b", color: "#94a3b8" }}>
                      {availableSubjects.length === 0 ? "Select semester first..." : "Select Subject..."}
                    </option>
                    {availableSubjects.map((s) => (
                      <option key={s.subjectId} value={s.subjectId} style={{ backgroundColor: "#1e293b", color: "#f8fafc" }}>
                        {s.subjectCode} — {s.subjectName}
                      </option>
                    ))}
                  </select>
                  {isFaculty && normalizedAssignments.length === 0 && (
                    <div className="mt-1.5 p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/20 text-[11px] text-amber-400 flex items-center justify-between">
                      <span>No assigned subjects found yet.</span>
                      <button
                        type="button"
                        onClick={loadData}
                        className="underline font-semibold hover:text-amber-200 cursor-pointer"
                      >
                        Retry Loading
                      </button>
                    </div>
                  )}
                </div>

                {/* 6. Academic Year */}
                <div>
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-muted-foreground">Academic Year</label>
                    {availableAcademicYears.length > 0 && (
                      <span className="text-[10px] text-muted-foreground">
                        {availableAcademicYears.length} available
                      </span>
                    )}
                  </div>
                  <select
                    required
                    value={createForm.academic_year}
                    onChange={(e) => setCreateForm({ ...createForm, academic_year: e.target.value })}
                    style={{ colorScheme: "dark" }}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-card border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
                  >
                    {availableAcademicYears.map((ay) => (
                      <option key={ay} value={ay} style={{ backgroundColor: "#1e293b", color: "#f8fafc" }}>
                        {ay}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Action Buttons */}
                <div className="flex justify-end gap-2 pt-2 border-t border-border/50">
                  <button
                    type="button"
                    onClick={() => setShowCreateModal(false)}
                    className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={!createForm.subject || !createForm.department || !createForm.title.trim()}
                    className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl disabled:opacity-50 hover:opacity-90 transition cursor-pointer"
                  >
                    Create Draft Paper
                  </button>
                </div>
              </form>
            </div>
          </div>
        )
      }

      {/* Review Modal (Admin) */}
      {
        showReviewModal && selectedPaper && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
            <div className="bg-card border border-border w-full max-w-lg rounded-2xl p-6 shadow-xl space-y-4">
              <h3 className="text-base font-bold text-foreground">Review Question Paper</h3>
              <p className="text-xs text-muted-foreground">
                Reviewing <strong className="text-foreground">{selectedPaper.title}</strong> (v{selectedPaper.version}) by {selectedPaper.author_name}
              </p>

              {/* Questions Preview for Review */}
              <div className="border border-border rounded-xl p-3 bg-muted/20 space-y-2 max-h-52 overflow-y-auto">
                <div className="flex items-center justify-between text-xs font-semibold text-foreground border-b border-border pb-1">
                  <span>Questions in Paper ({selectedPaper.questions?.length || 0})</span>
                  <Link
                    href={`/admin/papers/${selectedPaper.id}`}
                    target="_blank"
                    className="text-[11px] text-blue-400 hover:underline flex items-center gap-1 font-normal"
                  >
                    Full Paper Studio <ArrowUpRight className="w-3 h-3" />
                  </Link>
                </div>
                {(!selectedPaper.questions || selectedPaper.questions.length === 0) ? (
                  <p className="text-[11px] text-muted-foreground italic py-2 text-center">No questions added to this paper yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {selectedPaper.questions.map((q: any, i: number) => (
                      <div key={q.id || i} className="p-2 rounded-lg bg-card border border-border text-[11px]">
                        <div className="flex items-center justify-between font-semibold text-foreground">
                          <span>Q{q.order || i + 1}: {q.title}</span>
                          <span className="text-primary font-mono">{q.marks} Marks</span>
                        </div>
                        <p className="text-muted-foreground text-[10px] line-clamp-2 mt-0.5">{q.statement}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setReviewAction("approve")}
                  className={`flex-1 py-2 text-xs font-semibold rounded-xl border transition ${reviewAction === "approve"
                    ? "bg-emerald-500/10 border-emerald-500/40 text-emerald-500"
                    : "border-border text-muted-foreground hover:bg-muted"
                    }`}
                >
                  Approve Paper
                </button>
                <button
                  type="button"
                  onClick={() => setReviewAction("reject")}
                  className={`flex-1 py-2 text-xs font-semibold rounded-xl border transition ${reviewAction === "reject"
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
                  onClick={handleReview}
                  className={`px-4 py-2 text-xs font-semibold text-white rounded-xl ${reviewAction === "approve" ? "bg-emerald-600 hover:bg-emerald-700" : "bg-rose-600 hover:bg-rose-700"
                    }`}
                >
                  Confirm {reviewAction === "approve" ? "Approval" : "Rejection"}
                </button>
              </div>
            </div>
          </div>
        )
      }

      {/* Publish as Exam Modal */}
      {
        showPublishModal && publishingPaper && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
            <div className="bg-card border border-border w-full max-w-lg rounded-2xl p-6 shadow-xl space-y-4">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div>
                  <h3 className="text-base font-bold text-foreground flex items-center gap-2">
                    <Send className="w-4 h-4 text-emerald-400" /> Publish Paper as Live Exam
                  </h3>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    Convert approved syllabus paper <strong className="text-foreground">{publishingPaper.title} (v{publishingPaper.version})</strong> into an active student examination
                  </p>
                </div>
              </div>

              {/* Paper summary card */}
              <div className="p-3.5 rounded-xl bg-muted/40 border border-border text-xs space-y-1.5">
                <div className="flex items-center justify-between font-semibold">
                  <span className="text-foreground">{publishingPaper.title}</span>
                  <span className="font-mono text-primary font-bold">{publishingPaper.subject_code}</span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-muted-foreground text-[11px]">
                  <div>Subject: <strong className="text-foreground">{publishingPaper.subject_name || "Assigned"}</strong></div>
                  <div>Total Marks: <strong className="text-foreground">{publishingPaper.total_marks}</strong></div>
                  <div>Scope: <strong className="text-foreground">{publishingPaper.program_name || publishingPaper.department_name || "All Programs"}</strong></div>
                  <div>Semester: <strong className="text-foreground">{publishingPaper.semester ? `Sem ${publishingPaper.semester}` : "All Semesters"}</strong></div>
                </div>
              </div>

              {publishingPaper.question_count === 0 && (
                <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                  <div>
                    <p className="font-semibold text-amber-200">This paper has no questions yet</p>
                    <p className="text-amber-300/80 mt-0.5">
                      An exam requires questions before it can be launched. Please open the paper, add questions, and approve it first.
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

                <div className="flex items-center justify-between pt-2">
                  <Link
                    href={`/admin/exams/new?paperId=${publishingPaper.id}`}
                    className="text-xs text-blue-400 hover:text-blue-300 underline"
                    onClick={() => setShowPublishModal(false)}
                  >
                    Advanced Exam Settings →
                  </Link>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => setShowPublishModal(false)}
                      className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={publishing || publishingPaper.question_count === 0}
                      className="px-4 py-2 text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed rounded-xl flex items-center gap-1.5 cursor-pointer shadow-md"
                    >
                      <Send className="w-3.5 h-3.5" />
                      {publishingPaper.question_count === 0
                        ? "Cannot Publish (0 Questions)"
                        : publishing
                          ? "Publishing..."
                          : "Confirm & Publish Exam"}
                    </button>
                  </div>
                </div>
              </form>
            </div>
          </div>
        )
      }
    </div >
  );
}
