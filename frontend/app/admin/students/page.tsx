"use client";

import React, { useEffect, useState, useRef, useMemo } from "react";
import Link from "next/link";
import { usersApi, adminUsersApi, adminStudentsApi, academicApi } from "@/lib/api";
import toast from "react-hot-toast";
import ConfirmModal, { type ConfirmModalState } from "@/components/ConfirmModal";
import StudentBulkImportModal from "@/components/StudentBulkImportModal";
import ActionMenu from "@/components/ActionMenu";
import {
  Users, UserPlus, Upload, Search, Download, Check, AlertCircle, FileSpreadsheet, X, Trash2, Ban,
  CheckCircle2, Copy, ChevronLeft, ChevronRight, RefreshCw, GraduationCap, Award, Mail, MailPlus,
  KeyRound, Pencil, Send, ShieldAlert, Sparkles, Filter, CheckSquare, Square
} from "lucide-react";
import { cn } from "@/lib/utils";

interface Student {
  id: number;
  email: string;
  full_name: string;
  role: string;
  internal_id?: string;
  enrollment_id?: string;
  roll_number?: string;
  institution?: string;
  department?: string;
  batch_year?: number | null;
  date_joined?: string;
  is_active: boolean;
  academic_scope?: {
    department?: string | number;
    department_name?: string;
    program?: string | number;
    program_name?: string;
    current_semester?: number;
    section?: string;
    roll_number?: string;
    academic_year?: string;
    batch_year?: number;
  };
}

export default function AdminStudentsPage() {
  const [students, setStudents] = useState<Student[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);

  // Filter Bar state
  const [deptFilter, setDeptFilter] = useState<string>("all");
  const [progFilter, setProgFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  // Academic hierarchy state
  const [departments, setDepartments] = useState<any[]>([]);
  const [programs, setPrograms] = useState<any[]>([]);

  // Add Single Student Modal
  const [showAddModal, setShowAddModal] = useState(false);
  const [addForm, setAddForm] = useState({
    email: "",
    full_name: "",
    password: "",
    roll_number: "",
    institution: "",
    department: "",
    role: "student",
  });
  const [submittingAdd, setSubmittingAdd] = useState(false);

  // Bulk CSV Import Modal
  const [showImportModal, setShowImportModal] = useState(false);

  // Edit Student Modal state (Stage 3 API)
  const [editingStudent, setEditingStudent] = useState<Student | null>(null);
  const [editForm, setEditForm] = useState({
    full_name: "",
    email: "",
    department_id: "",
    program_id: "",
    semester: "",
    section: "",
    batch_year: "",
    is_active: true,
  });
  const [savingEdit, setSavingEdit] = useState(false);

  // Bulk Email Modal state (Stage 4 API)
  const [showBulkEmailModal, setShowBulkEmailModal] = useState(false);
  const [bulkEmailType, setBulkEmailType] = useState<"setup" | "reset">("setup");
  const [bulkTargetMode, setBulkTargetMode] = useState<"all" | "filtered">("all");
  const [bulkDeptId, setBulkDeptId] = useState<string>("");
  const [bulkProgId, setBulkProgId] = useState<string>("");
  const [bulkSemester, setBulkSemester] = useState<string>("");
  const [bulkSection, setBulkSection] = useState<string>("");
  const [bulkBatchYear, setBulkBatchYear] = useState<string>("");

  const [previewCount, setPreviewCount] = useState<number | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [confirmedSend, setConfirmedSend] = useState(false);
  const [dispatching, setDispatching] = useState(false);
  const [dispatchResult, setDispatchResult] = useState<{
    requested: number;
    eligible: number;
    emails_sent: number;
  } | null>(null);

  // Temporary Credentials modal state (Preserved 100%)
  const [createdCredentials, setCreatedCredentials] = useState<{
    user_name: string;
    email: string;
    internal_id: string;
    enrollment_id?: string;
    temporary_password?: string;
    role: string;
  } | null>(null);
  const [copied, setCopied] = useState(false);

  const [actionLoadingId, setActionLoadingId] = useState<number | null>(null);
  const [confirmModal, setConfirmModal] = useState<ConfirmModalState | null>(null);

  // Load Departments & Programs hierarchy
  useEffect(() => {
    async function loadAcademicHierarchy() {
      try {
        const [deptRes, progRes] = await Promise.all([
          academicApi.departments(),
          academicApi.programs(),
        ]);
        const deptList = deptRes.data?.data || deptRes.data?.results || (Array.isArray(deptRes.data) ? deptRes.data : []);
        const progList = progRes.data?.data || progRes.data?.results || (Array.isArray(progRes.data) ? progRes.data : []);
        setDepartments(Array.isArray(deptList) ? deptList : []);
        setPrograms(Array.isArray(progList) ? progList : []);
      } catch (err) {
        console.error("Failed to load academic hierarchy:", err);
      }
    }
    loadAcademicHierarchy();
  }, []);

  const filteredPrograms = useMemo(() => {
    const list = Array.isArray(programs) ? programs : [];
    if (deptFilter === "all") return list;
    return list.filter((p) => String(p.department) === deptFilter || String(p.department_id) === deptFilter);
  }, [programs, deptFilter]);

  // Cascading programs for Edit Student Modal
  const editFilteredPrograms = useMemo(() => {
    const list = Array.isArray(programs) ? programs : [];
    if (!editForm.department_id) return list;
    return list.filter((p) => String(p.department) === editForm.department_id || String(p.department_id) === editForm.department_id);
  }, [programs, editForm.department_id]);

  const selectedEditProgram = useMemo(() => {
    return editFilteredPrograms.find((p) => String(p.id) === editForm.program_id);
  }, [editFilteredPrograms, editForm.program_id]);

  // Cascading programs for Bulk Email Modal
  const bulkFilteredPrograms = useMemo(() => {
    const list = Array.isArray(programs) ? programs : [];
    if (!bulkDeptId) return list;
    return list.filter((p) => String(p.department) === bulkDeptId || String(p.department_id) === bulkDeptId);
  }, [programs, bulkDeptId]);

  const selectedBulkProgram = useMemo(() => {
    return bulkFilteredPrograms.find((p) => String(p.id) === bulkProgId);
  }, [bulkFilteredPrograms, bulkProgId]);

  const fetchStudents = async () => {
    try {
      setLoading(true);
      const params: any = {};
      if (search.trim()) params.search = search.trim();
      if (statusFilter === "active") params.status = "active";
      if (statusFilter === "inactive") params.status = "inactive";
      if (deptFilter !== "all") params.department_id = deptFilter;
      if (progFilter !== "all") params.program_id = progFilter;

      const res = await adminStudentsApi.list(params);
      const list = res.data?.data || res.data?.results || (Array.isArray(res.data) ? res.data : []);
      setStudents(Array.isArray(list) ? list : []);
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to load students roster");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setCurrentPage(1);
  }, [search, deptFilter, progFilter, statusFilter]);

  useEffect(() => {
    fetchStudents();
  }, [search, deptFilter, progFilter, statusFilter]);

  // ── Action: Permanent Delete ──
  const handleDeleteStudent = (student: Student, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    setConfirmModal({
      title: "Permanently Delete Student Account",
      message: `Delete the account for ${student.full_name} (${student.email})?\n\nThis action is irreversible. All login access will be revoked.`,
      confirmLabel: "Delete Account",
      variant: "danger",
      onConfirm: async () => {
        setActionLoadingId(student.id);
        try {
          await adminUsersApi.delete(student.id);
          toast.success(`Account for ${student.full_name} permanently deleted.`);
          await fetchStudents();
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            (typeof err.response?.data?.errors === "string" ? err.response?.data?.errors : null) ||
            err.response?.data?.detail ||
            (err.response?.data?.errors && typeof err.response?.data?.errors === "object"
              ? Object.values(err.response.data.errors).flat().join(" ")
              : null) ||
            "Failed to delete student account.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // ── Action: Toggle Active ──
  const handleToggleActive = async (student: Student) => {
    setActionLoadingId(student.id);
    try {
      if (student.is_active) {
        await adminUsersApi.deactivate(student.id);
        toast.success(`Account for ${student.full_name} deactivated.`);
      } else {
        await adminUsersApi.activate(student.id);
        toast.success(`Account for ${student.full_name} activated.`);
      }
      await fetchStudents();
    } catch (err: any) {
      const msg =
        err.response?.data?.errors?.detail ||
        (typeof err.response?.data?.errors === "string" ? err.response?.data?.errors : null) ||
        err.response?.data?.detail ||
        (err.response?.data?.errors && typeof err.response?.data?.errors === "object"
          ? Object.values(err.response.data.errors).flat().join(" ")
          : null) ||
        "Failed to update account status.";
      toast.error(msg);
    } finally {
      setActionLoadingId(null);
    }
  };

  // ── Action: Generate Temporary Password (Preserved existing path) ──
  const handleGenerateTempPassword = (student: Student) => {
    setConfirmModal({
      title: "Generate Temporary Password",
      message: `Generate a new temporary password for ${student.full_name} (${student.email})?\n\nThis will invalidate their existing password and require them to choose a new password upon first sign-in.`,
      confirmLabel: "Generate Temporary Password",
      variant: "warning",
      onConfirm: async () => {
        setActionLoadingId(student.id);
        try {
          const res = await adminStudentsApi.forceResetPassword(student.id);
          const data = res.data?.data || res.data;
          toast.success("Temporary password generated successfully.");
          setCreatedCredentials({
            user_name: data?.user_name || data?.full_name || student.full_name,
            email: data?.email || student.email,
            internal_id: data?.internal_id || student.internal_id || "",
            enrollment_id: data?.enrollment_id || student.enrollment_id || student.academic_scope?.roll_number || "",
            temporary_password: data?.temporary_password,
            role: "Student",
          });
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            err.response?.data?.detail ||
            "Failed to generate temporary password.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // ── Action: Send Setup Email ──
  const handleSendSetupEmail = (student: Student) => {
    setConfirmModal({
      title: "Send Account Setup Email",
      message: "Send account setup instructions to this student's registered email?",
      confirmLabel: "Send Setup Email",
      variant: "neutral",
      onConfirm: async () => {
        setActionLoadingId(student.id);
        try {
          await adminStudentsApi.sendSetupEmail(student.id);
          toast.success("Email sent successfully.");
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            err.response?.data?.detail ||
            "Failed to send setup email.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // ── Action: Send Reset Email ──
  const handleSendResetEmail = (student: Student) => {
    setConfirmModal({
      title: "Send Password Reset Email",
      message: "Send password reset instructions to this student's registered email?",
      confirmLabel: "Send Reset Email",
      variant: "neutral",
      onConfirm: async () => {
        setActionLoadingId(student.id);
        try {
          await adminStudentsApi.sendResetEmail(student.id);
          toast.success("Email sent successfully.");
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            err.response?.data?.detail ||
            "Failed to send reset email.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // ── Action: Open Edit Student Modal ──
  const openEditModal = (student: Student) => {
    setEditingStudent(student);

    const studentDept = student.academic_scope?.department;
    const matchDept = departments.find(
      (d) => String(d.id) === String(studentDept) || d.code === String(studentDept) || d.name === student.academic_scope?.department_name || d.name === student.department
    );

    const studentProg = student.academic_scope?.program;
    const matchProg = programs.find(
      (p) => String(p.id) === String(studentProg) || p.code === String(studentProg) || p.name === student.academic_scope?.program_name
    );

    setEditForm({
      full_name: student.full_name || "",
      email: student.email || "",
      department_id: matchDept ? String(matchDept.id) : "",
      program_id: matchProg ? String(matchProg.id) : "",
      semester: student.academic_scope?.current_semester ? String(student.academic_scope.current_semester) : "",
      section: student.academic_scope?.section || "",
      batch_year: student.batch_year ? String(student.batch_year) : (student.academic_scope?.batch_year ? String(student.academic_scope.batch_year) : ""),
      is_active: student.is_active,
    });
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingStudent) return;
    if (!editForm.full_name.trim() || !editForm.email.trim()) {
      toast.error("Full Name and Email are required.");
      return;
    }

    setSavingEdit(true);
    try {
      const payload: any = {
        full_name: editForm.full_name.trim(),
        email: editForm.email.trim().toLowerCase(),
        is_active: editForm.is_active,
      };
      if (editForm.department_id) payload.department_id = Number(editForm.department_id);
      if (editForm.program_id) payload.program_id = Number(editForm.program_id);
      if (editForm.semester) payload.semester = Number(editForm.semester);
      if (editForm.section.trim()) payload.section = editForm.section.trim().toUpperCase();
      if (editForm.batch_year.trim()) payload.batch_year = Number(editForm.batch_year.trim());

      await adminStudentsApi.update(editingStudent.id, payload);
      toast.success(`Profile for ${editForm.full_name} updated successfully.`);
      setEditingStudent(null);
      await fetchStudents();
    } catch (err: any) {
      const errors = err.response?.data?.errors;
      const msg =
        errors?.detail ||
        (typeof errors === "object"
          ? Object.entries(errors)
              .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`)
              .join(" | ")
          : null) ||
        err.response?.data?.detail ||
        "Failed to update student profile.";
      toast.error(msg);
    } finally {
      setSavingEdit(false);
    }
  };

  // ── Bulk Email Handlers ──
  const openBulkEmailModal = () => {
    setShowBulkEmailModal(true);
    setBulkEmailType("setup");
    setBulkTargetMode("all");
    setBulkDeptId("");
    setBulkProgId("");
    setBulkSemester("");
    setBulkSection("");
    setBulkBatchYear("");
    setPreviewCount(null);
    setConfirmedSend(false);
    setDispatchResult(null);
  };

  const handlePreviewBulkEmail = async () => {
    setPreviewLoading(true);
    setConfirmedSend(false);
    setDispatchResult(null);
    try {
      const filters: any = {};
      if (bulkTargetMode === "filtered") {
        if (bulkDeptId) filters.department_id = Number(bulkDeptId);
        if (bulkProgId) filters.program_id = Number(bulkProgId);
        if (bulkSemester) filters.semester = Number(bulkSemester);
        if (bulkSection.trim()) filters.section = bulkSection.trim().toUpperCase();
        if (bulkBatchYear.trim()) filters.batch_year = Number(bulkBatchYear.trim());
      }

      const res = await adminStudentsApi.previewBulkEmail(filters, bulkEmailType);
      const count = res.data?.matching_count ?? res.data?.eligible ?? 0;
      setPreviewCount(count);
    } catch (err: any) {
      const errors = err.response?.data?.errors;
      const msg =
        errors?.detail ||
        (typeof errors === "object" ? Object.values(errors).flat().join(" ") : null) ||
        err.response?.data?.detail ||
        "Failed to calculate matching student count.";
      toast.error(msg);
      setPreviewCount(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleDispatchBulkEmail = async () => {
    if (!confirmedSend) {
      toast.error("Please confirm before sending bulk emails.");
      return;
    }
    setDispatching(true);
    try {
      const filters: any = {};
      if (bulkTargetMode === "filtered") {
        if (bulkDeptId) filters.department_id = Number(bulkDeptId);
        if (bulkProgId) filters.program_id = Number(bulkProgId);
        if (bulkSemester) filters.semester = Number(bulkSemester);
        if (bulkSection.trim()) filters.section = bulkSection.trim().toUpperCase();
        if (bulkBatchYear.trim()) filters.batch_year = Number(bulkBatchYear.trim());
      }

      const res = await adminStudentsApi.sendBulkEmail(filters, bulkEmailType);
      setDispatchResult({
        requested: res.data?.requested ?? 0,
        eligible: res.data?.eligible ?? 0,
        emails_sent: res.data?.emails_sent ?? 0,
      });
      toast.success(`Dispatched ${res.data?.emails_sent ?? 0} emails successfully.`);
    } catch (err: any) {
      const errors = err.response?.data?.errors;
      const msg =
        errors?.detail ||
        (typeof errors === "object" ? Object.values(errors).flat().join(" ") : null) ||
        err.response?.data?.detail ||
        "Failed to dispatch bulk emails.";
      toast.error(msg);
    } finally {
      setDispatching(false);
    }
  };

  // ── Existing Copy Credentials (Preserved 100%) ──
  const copyCredentials = () => {
    if (!createdCredentials) return;
    const roleStr = (createdCredentials.role || "Student").toUpperCase();
    const text = `RU Examination Portal Credentials:
Name: ${createdCredentials.user_name}
Role: ${roleStr}
Email: ${createdCredentials.email}
Internal ID: ${createdCredentials.internal_id}
Enrollment ID: ${createdCredentials.enrollment_id || "N/A"}
Temporary Password: ${createdCredentials.temporary_password}
(Password change required on first sign-in)`;

    navigator.clipboard.writeText(text);
    setCopied(true);
    toast.success("Credentials copied to clipboard!");
    setTimeout(() => setCopied(false), 2500);
  };

  // ── Existing Add Student Form (Preserved 100%) ──
  const handleAddStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!addForm.email.trim() || !addForm.full_name.trim()) {
      toast.error("Please fill in required fields (Name and Email)");
      return;
    }

    try {
      setSubmittingAdd(true);
      const payload: any = {
        email: addForm.email.trim().toLowerCase(),
        full_name: addForm.full_name.trim(),
        role: "student",
      };
      if (addForm.password.trim()) payload.password = addForm.password.trim();
      if (addForm.roll_number.trim()) payload.roll_number = addForm.roll_number.trim();
      if (addForm.institution.trim()) payload.institution = addForm.institution.trim();
      if (addForm.department.trim()) payload.department = addForm.department.trim();

      const res = await usersApi.create(payload);
      const data = res.data?.data || res.data;
      const userObj = data?.user || data;
      const internalId = data?.internal_id || userObj?.internal_id;
      const tempPwd = data?.temporary_password || addForm.password;

      if (!internalId || !tempPwd) {
        toast.error("Student account created, but credentials were not returned by server.");
        await fetchStudents();
        return;
      }

      toast.success("Student account created successfully!");
      setShowAddModal(false);
      setCreatedCredentials({
        user_name: data?.user_name || userObj?.full_name || addForm.full_name,
        email: data?.email || userObj?.email || addForm.email,
        internal_id: internalId,
        enrollment_id: data?.enrollment_id || userObj?.enrollment_id || addForm.roll_number || "",
        temporary_password: tempPwd,
        role: "Student",
      });
      setAddForm({
        email: "",
        full_name: "",
        password: "",
        roll_number: "",
        institution: "",
        department: "",
        role: "student",
      });
      fetchStudents();
    } catch (err: any) {
      const errDetail =
        err.response?.data?.errors?.email?.[0] ||
        err.response?.data?.errors?.detail ||
        err.response?.data?.detail ||
        "Failed to create student";
      toast.error(errDetail);
    } finally {
      setSubmittingAdd(false);
    }
  };

  const filteredStudents = useMemo(() => {
    return students.filter((s) => {
      // Status filter
      if (statusFilter === "active" && !s.is_active) return false;
      if (statusFilter === "inactive" && s.is_active) return false;

      // Department filter
      if (deptFilter !== "all") {
        const studentDeptId = s.academic_scope?.department;
        const studentDeptName = s.academic_scope?.department_name || s.department;
        const matchDept = departments.find((d) => String(d.id) === deptFilter || d.code === deptFilter);
        if (matchDept) {
          const isMatch =
            String(studentDeptId) === String(matchDept.id) ||
            studentDeptId === matchDept.code ||
            studentDeptName === matchDept.name ||
            studentDeptName === matchDept.code;
          if (!isMatch) return false;
        }
      }

      // Program filter
      if (progFilter !== "all") {
        const studentProgId = s.academic_scope?.program;
        const studentProgName = s.academic_scope?.program_name;
        const matchProg = programs.find((p) => String(p.id) === progFilter || p.code === progFilter);
        if (matchProg) {
          const isMatch =
            String(studentProgId) === String(matchProg.id) ||
            studentProgId === matchProg.code ||
            studentProgName === matchProg.name ||
            studentProgName === matchProg.code;
          if (!isMatch) return false;
        }
      }

      // Search query
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const name = (s.full_name || "").toLowerCase();
        const email = (s.email || "").toLowerCase();
        const roll = (s.roll_number || s.enrollment_id || s.academic_scope?.roll_number || "").toLowerCase();
        const internalId = (s.internal_id || "").toLowerCase();
        const dept = (s.academic_scope?.department_name || s.department || "").toLowerCase();
        const prog = (s.academic_scope?.program_name || "").toLowerCase();
        return (
          name.includes(q) ||
          email.includes(q) ||
          roll.includes(q) ||
          internalId.includes(q) ||
          dept.includes(q) ||
          prog.includes(q)
        );
      }

      return true;
    });
  }, [students, search, statusFilter, deptFilter, progFilter, departments, programs]);

  const totalPages = Math.ceil(filteredStudents.length / pageSize) || 1;
  const paginatedStudents = useMemo(() => {
    const start = (currentPage - 1) * pageSize;
    return filteredStudents.slice(start, start + pageSize);
  }, [filteredStudents, currentPage, pageSize]);

  return (
    <div className="p-8 max-w-7xl mx-auto">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-100">Students Directory</h1>
          <p className="text-slate-500 mt-1 text-sm">
            Manage student registrations, academic cohorts, and credential onboarding
          </p>
        </div>
        <div className="flex items-center gap-2.5 flex-wrap">
          <button
            type="button"
            onClick={openBulkEmailModal}
            className="flex items-center gap-2 bg-[#131c2e] hover:bg-[#1a273f] text-cyan-400 text-xs font-medium px-4 py-2.5 rounded-xl border border-cyan-900/40 transition-all cursor-pointer shadow-xs"
          >
            <Mail className="w-3.5 h-3.5 text-cyan-400" /> Bulk Student Email
          </button>
          <button
            type="button"
            onClick={() => setShowImportModal(true)}
            className="flex items-center gap-2 bg-[#131c2e] hover:bg-[#1a273f] text-slate-300 text-xs font-medium px-4 py-2.5 rounded-xl border border-[#1e2d47] transition-all cursor-pointer"
          >
            <Upload className="w-3.5 h-3.5 text-blue-400" /> Bulk CSV Import
          </button>
          <button
            type="button"
            onClick={() => setShowAddModal(true)}
            className="flex items-center gap-2 bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium px-4 py-2.5 rounded-xl transition-all shadow-lg shadow-blue-900/30 cursor-pointer"
          >
            <UserPlus className="w-3.5 h-3.5" /> Add Student
          </button>
        </div>
      </div>

      {/* ── Sub-Navigation Tabs ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#1e2d47] pb-1 mb-6">
        <div className="flex items-center gap-2">
          <Link
            href="/admin/users"
            className="px-3.5 py-1.5 text-xs font-medium rounded-lg text-slate-400 hover:text-slate-200 hover:bg-[#131c2e] transition-colors flex items-center gap-1.5"
          >
            <Users className="h-3.5 w-3.5" />
            <span>All Accounts</span>
          </Link>
          <Link
            href="/admin/faculty"
            className="px-3.5 py-1.5 text-xs font-medium rounded-lg text-slate-400 hover:text-slate-200 hover:bg-[#131c2e] transition-colors flex items-center gap-1.5"
          >
            <Award className="h-3.5 w-3.5 text-blue-400" />
            <span>Faculty Directory</span>
          </Link>
          <span className="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-blue-600/20 text-blue-400 border border-blue-500/30 flex items-center gap-1.5">
            <GraduationCap className="h-3.5 w-3.5" />
            <span>Students Roster</span>
          </span>
        </div>
        <div className="text-xs text-slate-400">
          Total Candidates: <span className="font-semibold text-slate-200">{filteredStudents.length}</span>
          {filteredStudents.length !== students.length && (
            <span className="text-slate-500 ml-1">of {students.length}</span>
          )}
        </div>
      </div>

      {/* ── Search & Filter Bar ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-12 gap-3 glass p-3.5 rounded-2xl border border-[#1e2d47] mb-6">
        {/* Search */}
        <div className="md:col-span-4 relative">
          <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by student name, roll number, or email..."
            className="w-full pl-10 pr-4 h-10 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500/50"
          />
        </div>

        {/* Department Filter */}
        <div className="md:col-span-3">
          <select
            value={deptFilter}
            onChange={(e) => {
              setDeptFilter(e.target.value);
              setProgFilter("all");
            }}
            className="w-full h-10 px-3 text-xs bg-[#0c1322] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500/50 cursor-pointer"
          >
            <option value="all">All Departments</option>
            {(Array.isArray(departments) ? departments : []).map((d) => (
              <option key={d.id} value={d.id}>
                {d.code} — {d.name}
              </option>
            ))}
          </select>
        </div>

        {/* Program Filter */}
        <div className="md:col-span-2">
          <select
            value={progFilter}
            onChange={(e) => setProgFilter(e.target.value)}
            className="w-full h-10 px-3 text-xs bg-[#0c1322] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500/50 cursor-pointer"
          >
            <option value="all">All Programs</option>
            {(Array.isArray(filteredPrograms) ? filteredPrograms : []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.code} ({p.degree_type || "Degree"})
              </option>
            ))}
          </select>
        </div>

        {/* Status Filter */}
        <div className="md:col-span-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full h-10 px-3 text-xs bg-[#0c1322] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500/50 cursor-pointer"
          >
            <option value="all">All Statuses</option>
            <option value="active">Active Only</option>
            <option value="inactive">Inactive / Suspended</option>
          </select>
        </div>

        {/* Refresh */}
        <div className="md:col-span-1 flex items-center justify-end">
          <button
            type="button"
            onClick={fetchStudents}
            title="Refresh Roster"
            className="h-10 w-full sm:w-10 rounded-xl border border-[#1e2d47] bg-[#0c1322] hover:bg-[#131c2e] text-slate-200 flex items-center justify-center transition-colors cursor-pointer"
          >
            <RefreshCw className={cn("h-4 w-4 text-slate-400", loading && "animate-spin")} />
          </button>
        </div>
      </div>

      {/* Students Table */}
      {loading ? (
        <div className="space-y-3">
          {[...Array(6)].map((_, i) => (
            <div key={i} className="h-14 rounded-2xl skeleton" />
          ))}
        </div>
      ) : filteredStudents.length === 0 ? (
        <div className="glass rounded-2xl p-12 text-center border border-[#1e2d47]">
          <Users className="w-12 h-12 text-slate-700 mx-auto mb-3" />
          <h3 className="text-base font-medium text-slate-300">
            {students.length === 0 ? "No students registered" : "No students match your search"}
          </h3>
          <p className="text-slate-500 text-sm mt-1">
            {students.length === 0
              ? "Add individual student accounts or upload a CSV file with your student cohort."
              : "Try adjusting your search query or roll number."}
          </p>
          {students.length === 0 && (
            <div className="flex justify-center gap-3 mt-4">
              <button
                type="button"
                onClick={() => setShowAddModal(true)}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-medium bg-blue-600/20 text-blue-400 border border-blue-500/30 hover:bg-blue-600/30 transition-all cursor-pointer"
              >
                <UserPlus className="w-3.5 h-3.5" /> Add Student
              </button>
              <button
                type="button"
                onClick={() => setShowImportModal(true)}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-medium bg-[#131c2e] text-slate-300 border border-[#1e2d47] hover:bg-[#1a273f] transition-all cursor-pointer"
              >
                <Upload className="w-3.5 h-3.5" /> Import CSV
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="glass rounded-2xl overflow-hidden border border-[#1e2d47]">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#0b1220] border-b border-[#1e2d47] text-slate-400">
                <tr>
                  <th className="px-5 py-3.5 font-medium">Candidate Name</th>
                  <th className="px-5 py-3.5 font-medium">Roll / Enrollment ID</th>
                  <th className="px-5 py-3.5 font-medium">Email</th>
                  <th className="px-5 py-3.5 font-medium">Program & Dept</th>
                  <th className="px-5 py-3.5 font-medium">Status</th>
                  <th className="px-5 py-3.5 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1e2d47]">
                {paginatedStudents.map((student) => (
                  <tr key={student.id} className="hover:bg-[#141c2e] transition-colors">
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-3">
                        <div className="w-7 h-7 rounded-full bg-blue-600/20 border border-blue-500/30 flex items-center justify-center text-xs font-semibold text-blue-400 shrink-0">
                          {student.full_name?.[0]?.toUpperCase() || "S"}
                        </div>
                        <div>
                          <span className="font-semibold text-slate-200 block">{student.full_name}</span>
                          {student.internal_id && (
                            <span className="text-[10px] font-mono text-slate-500">ID: {student.internal_id}</span>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="px-5 py-3.5 font-mono text-slate-300">
                      {student.roll_number || student.enrollment_id || student.academic_scope?.roll_number || "—"}
                    </td>
                    <td className="px-5 py-3.5 font-mono text-slate-400">{student.email}</td>
                    <td className="px-5 py-3.5 text-slate-400">
                      {student.academic_scope?.program_name || student.academic_scope?.department_name ? (
                        <div>
                          <p className="text-slate-300 font-medium">
                            {student.academic_scope.program_name || student.institution || "Enrolled"}
                          </p>
                          <p className="text-[11px] text-slate-500">
                            {student.academic_scope.department_name || student.department || "General"}
                            {student.academic_scope.current_semester ? ` • Sem ${student.academic_scope.current_semester}` : ""}
                            {student.academic_scope.section ? ` • Sec ${student.academic_scope.section}` : ""}
                          </p>
                        </div>
                      ) : student.institution ? (
                        <div>
                          <p className="text-slate-300 font-medium">{student.institution}</p>
                          <p className="text-[11px] text-slate-500">{student.department || "General"}</p>
                        </div>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-5 py-3.5">
                      {student.is_active ? (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-emerald-950/40 text-emerald-400 border border-emerald-800/40">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" /> Active
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-rose-950/40 text-rose-400 border border-rose-800/40">
                          <span className="w-1.5 h-1.5 rounded-full bg-rose-400" /> Inactive
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <ActionMenu
                        ariaLabel={`Actions for ${student.full_name}`}
                        items={[
                          {
                            id: "edit",
                            label: "Edit Profile",
                            icon: Pencil,
                            onClick: () => openEditModal(student),
                            disabled: actionLoadingId === student.id,
                          },
                          {
                            id: "temp-password",
                            label: "Generate Temp Password",
                            icon: KeyRound,
                            onClick: () => handleGenerateTempPassword(student),
                            disabled: actionLoadingId === student.id,
                          },
                          {
                            id: "setup-email",
                            label: "Send Setup Email",
                            icon: MailPlus,
                            onClick: () => handleSendSetupEmail(student),
                            disabled: actionLoadingId === student.id,
                          },
                          {
                            id: "reset-email",
                            label: "Send Reset Email",
                            icon: Send,
                            onClick: () => handleSendResetEmail(student),
                            disabled: actionLoadingId === student.id,
                          },
                          {
                            id: "toggle-active",
                            label: student.is_active ? "Deactivate Account" : "Activate Account",
                            icon: student.is_active ? Ban : CheckCircle2,
                            onClick: () => handleToggleActive(student),
                            disabled: actionLoadingId === student.id,
                            separatorBefore: true,
                            destructive: student.is_active,
                          },
                          {
                            id: "delete",
                            label: "Delete Account",
                            icon: Trash2,
                            onClick: () => handleDeleteStudent(student),
                            disabled: actionLoadingId === student.id,
                            destructive: true,
                          },
                        ]}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination Controls */}
          <div className="px-5 py-3.5 bg-[#0b1220] border-t border-[#1e2d47] flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-400">
            <div className="flex items-center gap-2">
              <span>
                Showing <span className="text-slate-200 font-medium">{filteredStudents.length > 0 ? (currentPage - 1) * pageSize + 1 : 0}</span> to{" "}
                <span className="text-slate-200 font-medium">
                  {Math.min(currentPage * pageSize, filteredStudents.length)}
                </span>{" "}
                of <span className="text-slate-200 font-medium">{filteredStudents.length}</span> candidates
              </span>
              <span className="text-slate-600">|</span>
              <div className="flex items-center gap-1.5">
                <span>Per page:</span>
                <select
                  value={pageSize}
                  onChange={(e) => {
                    setPageSize(Number(e.target.value));
                    setCurrentPage(1);
                  }}
                  className="bg-[#0c1322] border border-[#1e2d47] rounded-lg px-2 py-1 text-slate-200 focus:outline-none focus:border-blue-500/50"
                >
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                  <option value={100}>100</option>
                  <option value={200}>200</option>
                  <option value={500}>500</option>
                </select>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-slate-400">
                Page {currentPage} of {totalPages}
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                  disabled={currentPage <= 1}
                  className="p-1.5 rounded-lg border border-[#1e2d47] text-slate-300 hover:bg-[#1a273f] disabled:opacity-30 disabled:pointer-events-none transition cursor-pointer"
                  title="Previous page"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                  disabled={currentPage >= totalPages}
                  className="p-1.5 rounded-lg border border-[#1e2d47] text-slate-300 hover:bg-[#1a273f] disabled:opacity-30 disabled:pointer-events-none transition cursor-pointer"
                  title="Next page"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Modal: Add Single Student (Preserved 100%) ── */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass rounded-2xl w-full max-w-lg border border-[#1e2d47] overflow-hidden shadow-2xl">
            <div className="px-6 py-4 border-b border-[#1e2d47] flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                <UserPlus className="w-4 h-4 text-blue-400" /> Add Student Candidate
              </h3>
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="text-slate-500 hover:text-slate-300 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleAddStudent} className="p-6 space-y-4">
              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">
                  Full Name <span className="text-red-400">*</span>
                </label>
                <input
                  type="text"
                  required
                  value={addForm.full_name}
                  onChange={(e) => setAddForm({ ...addForm, full_name: e.target.value })}
                  placeholder="e.g. Alex Morgan"
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Email Address <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="email"
                    required
                    value={addForm.email}
                    onChange={(e) => setAddForm({ ...addForm, email: e.target.value })}
                    placeholder="student@college.edu"
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Temporary Password <span className="text-slate-500 font-normal">(optional)</span>
                  </label>
                  <input
                    type="password"
                    value={addForm.password}
                    onChange={(e) => setAddForm({ ...addForm, password: e.target.value })}
                    placeholder="Leave blank to auto-generate"
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">
                  Roll / Registration Number
                </label>
                <input
                  type="text"
                  value={addForm.roll_number}
                  onChange={(e) => setAddForm({ ...addForm, roll_number: e.target.value })}
                  placeholder="e.g. CS2026-042"
                  className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Institution / College
                  </label>
                  <input
                    type="text"
                    value={addForm.institution}
                    onChange={(e) => setAddForm({ ...addForm, institution: e.target.value })}
                    placeholder="e.g. IIT Bombay"
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Department
                  </label>
                  <input
                    type="text"
                    value={addForm.department}
                    onChange={(e) => setAddForm({ ...addForm, department: e.target.value })}
                    placeholder="e.g. Computer Science"
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>
              </div>

              <div className="pt-4 flex items-center justify-end gap-3 border-t border-[#1e2d47]">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="px-4 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-200 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submittingAdd}
                  className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-xs font-medium px-5 py-2.5 rounded-xl transition-all shadow-md shadow-blue-900/30 cursor-pointer"
                >
                  {submittingAdd ? "Creating..." : "Create Account"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── Modal: Edit Student Profile (Stage 3 API) ── */}
      {editingStudent && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass rounded-2xl w-full max-w-xl border border-[#1e2d47] overflow-hidden shadow-2xl">
            <div className="px-6 py-4 border-b border-[#1e2d47] flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                <Pencil className="w-4 h-4 text-blue-400" /> Edit Student Account
              </h3>
              <button
                type="button"
                onClick={() => setEditingStudent(null)}
                className="text-slate-500 hover:text-slate-300 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleSaveEdit} className="p-6 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Full Name <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    value={editForm.full_name}
                    onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Email Address <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="email"
                    required
                    value={editForm.email}
                    onChange={(e) => setEditForm({ ...editForm, email: e.target.value })}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>
              </div>

              {/* Department & Cascading Program */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Department
                  </label>
                  <select
                    value={editForm.department_id}
                    onChange={(e) => {
                      setEditForm({
                        ...editForm,
                        department_id: e.target.value,
                        program_id: "",
                        semester: "",
                      });
                    }}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50 cursor-pointer"
                  >
                    <option value="">Select Department...</option>
                    {(Array.isArray(departments) ? departments : []).map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.code} — {d.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Program / Branch
                  </label>
                  <select
                    value={editForm.program_id}
                    onChange={(e) => setEditForm({ ...editForm, program_id: e.target.value })}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50 cursor-pointer"
                  >
                    <option value="">Select Program...</option>
                    {(Array.isArray(editFilteredPrograms) ? editFilteredPrograms : []).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.code} — {p.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Semester, Section, Batch Year */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Semester
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={selectedEditProgram?.total_semesters || 12}
                    value={editForm.semester}
                    onChange={(e) => setEditForm({ ...editForm, semester: e.target.value })}
                    placeholder={`1-${selectedEditProgram?.total_semesters || 8}`}
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Section
                  </label>
                  <input
                    type="text"
                    maxLength={10}
                    value={editForm.section}
                    onChange={(e) => setEditForm({ ...editForm, section: e.target.value.toUpperCase() })}
                    placeholder="e.g. A"
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50 font-mono"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Batch Year
                  </label>
                  <input
                    type="number"
                    min={2000}
                    max={2100}
                    value={editForm.batch_year}
                    onChange={(e) => setEditForm({ ...editForm, batch_year: e.target.value })}
                    placeholder="e.g. 2026"
                    className="w-full px-3.5 py-2.5 bg-[#0c1322] border border-[#1e2d47] rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500/50"
                  />
                </div>
              </div>

              {/* Status */}
              <div className="pt-2">
                <label className="flex items-center gap-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={editForm.is_active}
                    onChange={(e) => setEditForm({ ...editForm, is_active: e.target.checked })}
                    className="rounded border-[#1e2d47] bg-[#0c1322] text-blue-600 focus:ring-0 w-4 h-4"
                  />
                  <span className="text-xs text-slate-300 font-medium">Account is Active and Eligible for Exams</span>
                </label>
              </div>

              <div className="pt-4 flex items-center justify-end gap-3 border-t border-[#1e2d47]">
                <button
                  type="button"
                  onClick={() => setEditingStudent(null)}
                  className="px-4 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-200 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingEdit}
                  className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-xs font-medium px-5 py-2.5 rounded-xl transition-all shadow-md shadow-blue-900/30 cursor-pointer"
                >
                  {savingEdit ? "Saving..." : "Save Changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── Modal: Bulk Student Email Dispatch (Stage 4 API) ── */}
      {showBulkEmailModal && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="glass rounded-2xl w-full max-w-xl border border-[#1e2d47] overflow-hidden shadow-2xl">
            <div className="px-6 py-4 border-b border-[#1e2d47] flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-100 flex items-center gap-2">
                <Mail className="w-4 h-4 text-cyan-400" /> Bulk Student Email Dispatch
              </h3>
              <button
                type="button"
                onClick={() => setShowBulkEmailModal(false)}
                className="text-slate-500 hover:text-slate-300 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-6 space-y-5">
              {/* Dispatch Summary Result if complete */}
              {dispatchResult ? (
                <div className="space-y-4">
                  <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/25 p-4 text-xs text-slate-200 space-y-3">
                    <div className="flex items-center gap-2 text-emerald-400 font-semibold text-sm">
                      <CheckCircle2 className="h-4 w-4" />
                      <span>Bulk Email Dispatch Completed</span>
                    </div>
                    <div className="grid grid-cols-3 gap-2 text-center pt-2">
                      <div className="p-2.5 bg-[#0b1220] rounded-lg border border-[#1e2d47]">
                        <p className="text-slate-500 text-[10px] uppercase font-semibold">Requested</p>
                        <p className="text-base font-bold text-slate-100 mt-0.5">{dispatchResult.requested}</p>
                      </div>
                      <div className="p-2.5 bg-[#0b1220] rounded-lg border border-[#1e2d47]">
                        <p className="text-slate-500 text-[10px] uppercase font-semibold">Eligible</p>
                        <p className="text-base font-bold text-blue-400 mt-0.5">{dispatchResult.eligible}</p>
                      </div>
                      <div className="p-2.5 bg-[#0b1220] rounded-lg border border-[#1e2d47]">
                        <p className="text-slate-500 text-[10px] uppercase font-semibold">Emails Sent</p>
                        <p className="text-base font-bold text-emerald-400 mt-0.5">{dispatchResult.emails_sent}</p>
                      </div>
                    </div>
                    <p className="text-slate-400 text-[11px] leading-relaxed pt-1">
                      Each recipient received an independent, cryptographically signed single-use link.
                    </p>
                  </div>

                  <div className="flex justify-end pt-2">
                    <button
                      type="button"
                      onClick={() => setShowBulkEmailModal(false)}
                      className="px-5 py-2.5 rounded-xl text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white transition-all cursor-pointer"
                    >
                      Done
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  {/* Email Type Radio */}
                  <div className="space-y-2">
                    <label className="block text-xs font-medium text-slate-300">
                      Email Communication Type
                    </label>
                    <div className="grid grid-cols-2 gap-3">
                      <button
                        type="button"
                        onClick={() => {
                          setBulkEmailType("setup");
                          setPreviewCount(null);
                          setConfirmedSend(false);
                        }}
                        className={cn(
                          "p-3 rounded-xl border text-left transition-all cursor-pointer flex flex-col gap-1",
                          bulkEmailType === "setup"
                            ? "bg-blue-600/10 border-blue-500 text-slate-100"
                            : "bg-[#0c1322] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                        )}
                      >
                        <span className="text-xs font-semibold flex items-center gap-1.5 text-blue-400">
                          <MailPlus className="w-3.5 h-3.5" /> Account Setup
                        </span>
                        <span className="text-[11px] text-slate-500">First-time invitation link</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setBulkEmailType("reset");
                          setPreviewCount(null);
                          setConfirmedSend(false);
                        }}
                        className={cn(
                          "p-3 rounded-xl border text-left transition-all cursor-pointer flex flex-col gap-1",
                          bulkEmailType === "reset"
                            ? "bg-cyan-600/10 border-cyan-500 text-slate-100"
                            : "bg-[#0c1322] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                        )}
                      >
                        <span className="text-xs font-semibold flex items-center gap-1.5 text-cyan-400">
                          <Send className="w-3.5 h-3.5" /> Password Reset
                        </span>
                        <span className="text-[11px] text-slate-500">Recovery link for existing users</span>
                      </button>
                    </div>
                  </div>

                  {/* Targeting Mode */}
                  <div className="space-y-2">
                    <label className="block text-xs font-medium text-slate-300">
                      Target Audience
                    </label>
                    <div className="flex items-center gap-4 text-xs text-slate-300">
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="targetMode"
                          checked={bulkTargetMode === "all"}
                          onChange={() => {
                            setBulkTargetMode("all");
                            setPreviewCount(null);
                            setConfirmedSend(false);
                          }}
                          className="text-blue-600 bg-[#0c1322] border-[#1e2d47]"
                        />
                        <span>All Active Students</span>
                      </label>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="targetMode"
                          checked={bulkTargetMode === "filtered"}
                          onChange={() => {
                            setBulkTargetMode("filtered");
                            setPreviewCount(null);
                            setConfirmedSend(false);
                          }}
                          className="text-blue-600 bg-[#0c1322] border-[#1e2d47]"
                        />
                        <span>Targeted Cohort (Filtered)</span>
                      </label>
                    </div>
                  </div>

                  {/* Cascading Filters */}
                  {bulkTargetMode === "filtered" && (
                    <div className="p-4 bg-[#070b14] border border-[#1e2d47] rounded-xl space-y-3">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div>
                          <label className="block text-[11px] font-medium text-slate-400 mb-1">
                            Department
                          </label>
                          <select
                            value={bulkDeptId}
                            onChange={(e) => {
                              setBulkDeptId(e.target.value);
                              setBulkProgId("");
                              setBulkSemester("");
                              setPreviewCount(null);
                              setConfirmedSend(false);
                            }}
                            className="w-full px-3 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-lg text-xs text-slate-200 focus:outline-none focus:border-blue-500/50 cursor-pointer"
                          >
                            <option value="">Any Department</option>
                            {(Array.isArray(departments) ? departments : []).map((d) => (
                              <option key={d.id} value={d.id}>
                                {d.code} — {d.name}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label className="block text-[11px] font-medium text-slate-400 mb-1">
                            Program / Branch
                          </label>
                          <select
                            value={bulkProgId}
                            onChange={(e) => {
                              setBulkProgId(e.target.value);
                              setPreviewCount(null);
                              setConfirmedSend(false);
                            }}
                            className="w-full px-3 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-lg text-xs text-slate-200 focus:outline-none focus:border-blue-500/50 cursor-pointer"
                          >
                            <option value="">Any Program</option>
                            {(Array.isArray(bulkFilteredPrograms) ? bulkFilteredPrograms : []).map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.code} ({p.name})
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                        <div>
                          <label className="block text-[11px] font-medium text-slate-400 mb-1">
                            Semester
                          </label>
                          <input
                            type="number"
                            min={1}
                            max={selectedBulkProgram?.total_semesters || 12}
                            value={bulkSemester}
                            onChange={(e) => {
                              setBulkSemester(e.target.value);
                              setPreviewCount(null);
                              setConfirmedSend(false);
                            }}
                            placeholder="e.g. 3"
                            className="w-full px-3 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-lg text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                          />
                        </div>

                        <div>
                          <label className="block text-[11px] font-medium text-slate-400 mb-1">
                            Section
                          </label>
                          <input
                            type="text"
                            maxLength={10}
                            value={bulkSection}
                            onChange={(e) => {
                              setBulkSection(e.target.value.toUpperCase());
                              setPreviewCount(null);
                              setConfirmedSend(false);
                            }}
                            placeholder="e.g. B"
                            className="w-full px-3 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-lg text-xs text-slate-200 focus:outline-none focus:border-blue-500/50 font-mono"
                          />
                        </div>

                        <div>
                          <label className="block text-[11px] font-medium text-slate-400 mb-1">
                            Batch Year
                          </label>
                          <input
                            type="number"
                            min={2000}
                            max={2100}
                            value={bulkBatchYear}
                            onChange={(e) => {
                              setBulkBatchYear(e.target.value);
                              setPreviewCount(null);
                              setConfirmedSend(false);
                            }}
                            placeholder="e.g. 2025"
                            className="w-full px-3 py-2 bg-[#0c1322] border border-[#1e2d47] rounded-lg text-xs text-slate-200 focus:outline-none focus:border-blue-500/50"
                          />
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Preview Banner */}
                  {previewCount !== null ? (
                    <div className="rounded-xl bg-blue-500/10 border border-blue-500/25 p-4 text-xs space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-blue-400 flex items-center gap-1.5">
                          <CheckCircle2 className="w-4 h-4" /> Recipient Preview Calculated
                        </span>
                        <span className="text-slate-300 font-mono font-bold text-sm">
                          {previewCount} student{previewCount === 1 ? "" : "s"}
                        </span>
                      </div>
                      <p className="text-slate-300">
                        <strong>{previewCount}</strong> student{previewCount === 1 ? "" : "s"} will receive this {bulkEmailType === "setup" ? "account setup" : "password reset"} email.
                      </p>

                      <div className="pt-2">
                        <label className="flex items-center gap-2 text-slate-200 cursor-pointer select-none">
                          <input
                            type="checkbox"
                            checked={confirmedSend}
                            onChange={(e) => setConfirmedSend(e.target.checked)}
                            className="rounded border-[#1e2d47] bg-[#0c1322] text-blue-600 focus:ring-0 w-4 h-4"
                          />
                          <span className="font-medium text-[11px]">
                            I confirm and authorize dispatching {previewCount} individual email{previewCount === 1 ? "" : "s"}.
                          </span>
                        </label>
                      </div>
                    </div>
                  ) : (
                    <div className="flex justify-start">
                      <button
                        type="button"
                        onClick={handlePreviewBulkEmail}
                        disabled={previewLoading}
                        className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-[#131c2e] hover:bg-[#1a273f] text-slate-200 border border-[#1e2d47] transition-all cursor-pointer disabled:opacity-50"
                      >
                        {previewLoading ? (
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Filter className="w-3.5 h-3.5 text-blue-400" />
                        )}
                        <span>{previewLoading ? "Calculating..." : "Preview Recipient Count"}</span>
                      </button>
                    </div>
                  )}

                  <div className="pt-4 flex items-center justify-end gap-3 border-t border-[#1e2d47]">
                    <button
                      type="button"
                      onClick={() => setShowBulkEmailModal(false)}
                      className="px-4 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-slate-200 cursor-pointer"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={handleDispatchBulkEmail}
                      disabled={dispatching || previewCount === null || previewCount === 0 || !confirmedSend}
                      className="bg-blue-600 hover:bg-blue-500 disabled:opacity-40 text-white text-xs font-semibold px-5 py-2.5 rounded-xl transition-all shadow-md shadow-blue-900/30 cursor-pointer flex items-center gap-2"
                    >
                      {dispatching ? (
                        <>
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          <span>Dispatching...</span>
                        </>
                      ) : (
                        <>
                          <Send className="w-3.5 h-3.5" />
                          <span>Dispatch {previewCount !== null ? previewCount : ""} Emails</span>
                        </>
                      )}
                    </button>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ── Bulk CSV Import Modal (Preserved 100%) ── */}
      <StudentBulkImportModal
        isOpen={showImportModal}
        onClose={() => setShowImportModal(false)}
        onSuccess={fetchStudents}
      />

      {/* ── Modal: Temporary Credentials Issued (Preserved 100%) ── */}
      {createdCredentials && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-[#0b1220] border border-[#1e2d47] rounded-2xl shadow-2xl p-6 sm:p-7 space-y-5">
            <div className="text-center space-y-2">
              <div className="inline-flex p-3 rounded-2xl bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <h2 className="text-xl font-bold text-slate-100">Account Provisioned Successfully</h2>
              <p className="text-xs text-slate-400">
                Copy the temporary credentials below and convey them to the student securely.
              </p>
            </div>

            <div className="rounded-xl bg-amber-500/10 border border-amber-500/25 p-3.5 text-xs text-amber-400 space-y-1">
              <p className="font-semibold flex items-center gap-1.5">
                <AlertCircle className="h-4 w-4 shrink-0" />
                Security Policy
              </p>
              <p className="text-[11px] text-slate-300 leading-relaxed">
                This temporary password will <strong>NEVER</strong> be displayed again and is stored only as a cryptographic hash. The user must choose a new password upon first sign-in.
              </p>
            </div>

            <div className="p-4 bg-[#070b14] border border-[#1e2d47] rounded-xl space-y-3 font-mono text-xs">
              <div className="flex justify-between items-center pb-2 border-b border-[#1e2d47]">
                <span className="text-slate-400 font-sans">Full Name:</span>
                <span className="font-semibold text-slate-100 font-sans">{createdCredentials.user_name}</span>
              </div>
              <div className="flex justify-between items-center pb-2 border-b border-[#1e2d47]">
                <span className="text-slate-400 font-sans">Login Email:</span>
                <span className="font-semibold text-slate-100">{createdCredentials.email}</span>
              </div>
              <div className="flex justify-between items-center pb-2 border-b border-[#1e2d47]">
                <span className="text-slate-400 font-sans">Internal System ID:</span>
                <span className="font-semibold text-blue-400">{createdCredentials.internal_id}</span>
              </div>
              <div className="flex justify-between items-center pb-2 border-b border-[#1e2d47]">
                <span className="text-slate-400 font-sans">Enrollment ID:</span>
                <span className="font-semibold text-purple-400">
                  {createdCredentials.enrollment_id || "—"}
                </span>
              </div>
              <div className="flex justify-between items-center pt-1">
                <span className="text-slate-400 font-sans">Temporary Password:</span>
                <span className="font-bold text-emerald-400 text-sm select-all">
                  {createdCredentials.temporary_password}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={copyCredentials}
                className="flex-1 h-11 text-xs font-semibold rounded-xl bg-blue-600 text-white hover:bg-blue-500 transition-all flex items-center justify-center gap-2 cursor-pointer shadow-sm"
              >
                {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                <span>{copied ? "Copied to Clipboard!" : "Copy Full Credentials"}</span>
              </button>
              <button
                type="button"
                onClick={() => setCreatedCredentials(null)}
                className="px-5 h-11 text-xs font-semibold rounded-xl border border-[#1e2d47] hover:bg-[#131c2e] text-slate-300 transition-colors cursor-pointer"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── React Confirm Modal (replaces window.confirm) ── */}
      <ConfirmModal state={confirmModal} onClose={() => setConfirmModal(null)} />
    </div>
  );
}
