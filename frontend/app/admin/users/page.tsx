"use client";

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import {
  adminUsersApi,
  adminFacultyApi,
  adminStudentsApi,
  academicApi,
} from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import ConfirmModal, { type ConfirmModalState } from "@/components/ConfirmModal";
import StudentBulkImportModal from "@/components/StudentBulkImportModal";
import ActionMenu from "@/components/ActionMenu";
import {
  UserCog, UserPlus, GraduationCap, Search, Filter, RefreshCw,
  Shield, CheckCircle2, XCircle, AlertTriangle, KeyRound, Copy,
  Check, Lock, Eye, AlertCircle, History, X, BookOpen, Layers, Trash2,
  UserX, ArrowRightLeft, FileText, Send, Upload, ChevronLeft, ChevronRight
} from "lucide-react";
import { cn } from "@/lib/utils";

interface UserRecord {
  id: number;
  email: string;
  full_name: string;
  role: "admin" | "faculty" | "proctor" | "student";
  internal_id: string | null;
  enrollment_id: string | null;
  is_active: boolean;
  must_change_password: boolean;
  date_joined: string;
  academic_assignments?: any[];
  academic_profile?: any;
}

interface AuditLogRecord {
  id: number;
  user_email: string;
  user_name: string;
  event_type: string;
  event_type_display: string;
  ip_address: string | null;
  user_agent: string | null;
  success: boolean;
  metadata: any;
  created_at: string;
}

export default function UsersProvisioningPage() {
  const { user: currentUser } = useAuthStore();

  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [totalCount, setTotalCount] = useState(0);

  // Modals state
  const [confirmModal, setConfirmModal] = useState<ConfirmModalState | null>(null);
  const [isFacultyModalOpen, setIsFacultyModalOpen] = useState(false);
  const [isStudentModalOpen, setIsStudentModalOpen] = useState(false);
  const [isBulkStudentModalOpen, setIsBulkStudentModalOpen] = useState(false);
  const [isAuditModalOpen, setIsAuditModalOpen] = useState(false);
  const [createdCredentials, setCreatedCredentials] = useState<{
    user_name: string;
    email: string;
    role: string;
    internal_id: string;
    enrollment_id?: string;
    temporary_password?: string;
    assignments_count?: number;
  } | null>(null);

  // Academic hierarchy state for selectors
  const [departments, setDepartments] = useState<any[]>([]);
  const [programs, setPrograms] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);

  // Faculty form state
  const [facultyForm, setFacultyForm] = useState({
    full_name: "",
    email: "",
    department_id: "",
    program_id: "",
    semester: "",
    subject_ids: [] as number[],
  });
  const [facultySubmitting, setFacultySubmitting] = useState(false);

  // Student form state
  const [studentForm, setStudentForm] = useState({
    full_name: "",
    email: "",
    enrollment_id: "",
    department_id: "",
    program_id: "",
    semester: "1",
    section: "A",
    academic_year: "2026-2027",
  });
  const [studentSubmitting, setStudentSubmitting] = useState(false);

  // Audit logs state
  const [auditLogs, setAuditLogs] = useState<AuditLogRecord[]>([]);
  const [loadingAudit, setLoadingAudit] = useState(false);

  // Action states
  const [actionLoadingId, setActionLoadingId] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const [copiedPassword, setCopiedPassword] = useState(false);

  // Offboard Modal State
  const [isOffboardModalOpen, setIsOffboardModalOpen] = useState(false);
  const [offboardTargetUser, setOffboardTargetUser] = useState<UserRecord | null>(null);
  const [offboardImpact, setOffboardImpact] = useState<any | null>(null);
  const [offboardLoading, setOffboardLoading] = useState(false);
  const [offboardSubmitting, setOffboardSubmitting] = useState(false);
  const [offboardReason, setOffboardReason] = useState("");
  const [paperTransfers, setPaperTransfers] = useState<Record<number, number | "">>({});
  const [assignmentTransfers, setAssignmentTransfers] = useState<Record<number, number | "">>({});

  // Reset page when filters change
  useEffect(() => {
    setCurrentPage(1);
  }, [roleFilter, statusFilter, search]);

  // Load Users
  const fetchUsers = useCallback(async () => {
    setLoading(true);
    try {
      const params: any = {
        page: currentPage,
        page_size: pageSize,
      };
      if (roleFilter !== "all") params.role = roleFilter;
      if (statusFilter === "active") {
        params.is_active = true;
        params.status = "active";
      }
      if (statusFilter === "inactive") {
        params.is_active = false;
        params.status = "inactive";
      }
      if (search.trim()) params.search = search.trim();

      const res = await adminUsersApi.list(params);
      const results = res.data?.results || res.data?.data || (Array.isArray(res.data) ? res.data : []);
      const count = res.data?.count ?? (Array.isArray(results) ? results.length : 0);
      setUsers(Array.isArray(results) ? results : []);
      setTotalCount(count);
    } catch (err: any) {
      toast.error("Failed to load user directory.");
    } finally {
      setLoading(false);
    }
  }, [roleFilter, statusFilter, search, currentPage, pageSize]);

  useEffect(() => {
    fetchUsers();
  }, [fetchUsers]);

  // Load academic data on modal open
  useEffect(() => {
    academicApi.departments().then((res) => {
      setDepartments(res.data?.results || res.data || []);
    }).catch(() => {});
  }, []);

  const handleDeptChange = async (deptId: string, formType: "faculty" | "student") => {
    if (formType === "faculty") {
      setFacultyForm((f) => ({ ...f, department_id: deptId, program_id: "", subject_ids: [] }));
    } else {
      setStudentForm((f) => ({ ...f, department_id: deptId, program_id: "" }));
    }

    if (deptId) {
      try {
        const [progRes, subjRes] = await Promise.all([
          academicApi.programs(Number(deptId)),
          academicApi.subjects({ department: Number(deptId) }),
        ]);
        setPrograms(progRes.data?.results || progRes.data || []);
        setSubjects(subjRes.data?.results || subjRes.data || []);
      } catch {}
    } else {
      setPrograms([]);
      setSubjects([]);
    }
  };

  const handleProgramChange = async (progId: string, formType: "faculty" | "student") => {
    if (formType === "faculty") {
      setFacultyForm((f) => ({ ...f, program_id: progId, subject_ids: [] }));
      const deptId = facultyForm.department_id;
      if (deptId) {
        try {
          const res = await academicApi.subjects({
            department: Number(deptId),
            program: progId ? Number(progId) : undefined,
          });
          setSubjects(res.data?.results || res.data || []);
        } catch {}
      }
    } else {
      setStudentForm((f) => ({ ...f, program_id: progId }));
    }
  };

  // Create Faculty Submission
  const handleFacultySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!facultyForm.full_name.trim() || !facultyForm.email.trim() || !facultyForm.department_id) {
      toast.error("Full name, university email, and department are required.");
      return;
    }

    setFacultySubmitting(true);
    try {
      const res = await adminFacultyApi.create({
        full_name: facultyForm.full_name.trim(),
        email: facultyForm.email.trim().toLowerCase(),
        department_id: Number(facultyForm.department_id),
        program_id: facultyForm.program_id ? Number(facultyForm.program_id) : undefined,
        semester: facultyForm.semester ? Number(facultyForm.semester) : undefined,
        subject_ids: facultyForm.subject_ids,
      });

      const payload = res.data?.data || res.data;
      const userObj = payload?.user || payload;
      const internalId = payload?.internal_id || userObj?.internal_id;
      const tempPwd = payload?.temporary_password;

      if (!internalId || !tempPwd) {
        toast.error("Faculty account created, but credentials were not returned by server.");
        await fetchUsers();
        return;
      }

      toast.success("Faculty account provisioned successfully!");
      setIsFacultyModalOpen(false);
      setCreatedCredentials({
        user_name: payload?.user_name || userObj?.full_name || facultyForm.full_name,
        email: payload?.email || userObj?.email || facultyForm.email,
        role: payload?.role || "Faculty",
        internal_id: internalId,
        temporary_password: tempPwd,
        assignments_count: payload?.assignments_count,
      });
      setFacultyForm({
        full_name: "",
        email: "",
        department_id: "",
        program_id: "",
        semester: "",
        subject_ids: [],
      });
      fetchUsers();
    } catch (err: any) {
      const msg =
        err.response?.data?.errors?.detail ||
        err.response?.data?.errors?.email?.[0] ||
        err.response?.data?.errors?.subject_ids?.[0] ||
        err.response?.data?.detail ||
        "Failed to create faculty account.";
      toast.error(msg);
    } finally {
      setFacultySubmitting(false);
    }
  };

  // Create Student Submission
  const handleStudentSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (
      !studentForm.full_name.trim() ||
      !studentForm.email.trim() ||
      !studentForm.enrollment_id.trim() ||
      !studentForm.department_id ||
      !studentForm.program_id
    ) {
      toast.error("All required student identity fields must be filled.");
      return;
    }

    setStudentSubmitting(true);
    try {
      const res = await adminStudentsApi.create({
        full_name: studentForm.full_name.trim(),
        email: studentForm.email.trim().toLowerCase(),
        enrollment_id: studentForm.enrollment_id.trim(),
        department_id: Number(studentForm.department_id),
        program_id: Number(studentForm.program_id),
        semester: Number(studentForm.semester),
        section: studentForm.section.trim(),
        academic_year: studentForm.academic_year.trim(),
      });

      const sPayload = res.data?.data || res.data;
      const sUserObj = sPayload?.user || sPayload;
      const sInternalId = sPayload?.internal_id || sUserObj?.internal_id;
      const sTempPwd = sPayload?.temporary_password;

      if (!sInternalId || !sTempPwd) {
        toast.error("Student account created, but credentials were not returned by server.");
        await fetchUsers();
        return;
      }

      toast.success("Student account provisioned successfully!");
      setIsStudentModalOpen(false);
      setCreatedCredentials({
        user_name: sPayload?.user_name || sUserObj?.full_name || studentForm.full_name,
        email: sPayload?.email || sUserObj?.email || studentForm.email,
        role: sPayload?.role || "Student",
        internal_id: sInternalId,
        enrollment_id: sPayload?.enrollment_id || sUserObj?.enrollment_id || studentForm.enrollment_id,
        temporary_password: sTempPwd,
      });
      setStudentForm({
        full_name: "",
        email: "",
        enrollment_id: "",
        department_id: "",
        program_id: "",
        semester: "1",
        section: "A",
        academic_year: "2026-2027",
      });
      fetchUsers();
    } catch (err: any) {
      const msg =
        err.response?.data?.errors?.detail ||
        err.response?.data?.errors?.email?.[0] ||
        err.response?.data?.errors?.enrollment_id?.[0] ||
        err.response?.data?.detail ||
        "Failed to create student account.";
      toast.error(msg);
    } finally {
      setStudentSubmitting(false);
    }
  };

  // Activate / Deactivate
  const handleToggleActive = (user: UserRecord, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    if (user.id === currentUser?.id) {
      toast.error("Administrators cannot deactivate their own account.");
      return;
    }
    const action = user.is_active ? "deactivate" : "activate";
    const actionLabel = user.is_active ? "Deactivate" : "Activate";
    setConfirmModal({
      title: `${actionLabel} Account`,
      message: `${actionLabel} the account for ${user.full_name} (${user.email})?\n\n${user.is_active ? "The user will lose access immediately." : "The user will regain login access."}`,
      confirmLabel: actionLabel,
      variant: user.is_active ? "warning" : "neutral",
      onConfirm: async () => {
        setActionLoadingId(user.id);
        try {
          if (user.is_active) {
            await adminUsersApi.deactivate(user.id);
            toast.success(`Account for ${user.full_name} deactivated.`);
          } else {
            await adminUsersApi.activate(user.id);
            toast.success(`Account for ${user.full_name} activated.`);
          }
          await fetchUsers();
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            (typeof err.response?.data?.errors === "string" ? err.response?.data?.errors : null) ||
            err.response?.data?.detail ||
            (err.response?.data?.errors && typeof err.response?.data?.errors === "object"
              ? Object.values(err.response.data.errors).flat().join(" ")
              : null) ||
            "Operation failed.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // Force Password Reset
  const handleForceReset = (user: UserRecord, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    setConfirmModal({
      title: "Force Password Reset",
      message: `Generate a new temporary password for ${user.full_name} (${user.email})?\n\nThe user will be required to change it on next login.`,
      confirmLabel: "Force Reset",
      variant: "warning",
      onConfirm: async () => {
        setActionLoadingId(user.id);
        try {
          const res = await adminUsersApi.forcePasswordReset(user.id);
          const rData = res.data?.data || res.data;
          const tempPwd = rData?.temporary_password;
          if (!tempPwd) {
            toast.error("Password reset succeeded, but temporary password was not returned by server.");
            return;
          }
          toast.success("Password reset forced successfully.");
          setCreatedCredentials({
            user_name: rData?.user_name || user.full_name,
            email: rData?.email || user.email,
            role: rData?.role || user.role || "User",
            internal_id: rData?.internal_id || user.internal_id || "",
            enrollment_id: rData?.enrollment_id || user.enrollment_id,
            temporary_password: tempPwd,
          });
          await fetchUsers();
        } catch (err: any) {
          const msg = err.response?.data?.errors?.detail || "Failed to force reset.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // Permanently delete a user account
  const handleDeleteUser = (user: UserRecord, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    if (user.id === currentUser?.id) {
      toast.error("You cannot delete your own account.");
      return;
    }
    if (user.role === "admin") {
      toast.error("Administrator accounts cannot be deleted. Deactivate instead.");
      return;
    }
    if (user.role === "faculty") {
      handleOpenOffboardModal(user);
      return;
    }
    setConfirmModal({
      title: "Permanently Delete Account",
      message: `Delete the account for ${user.full_name} (${user.email})?\n\nThis action is irreversible. All login access will be revoked.`,
      confirmLabel: "Delete Account",
      variant: "danger",
      onConfirm: async () => {
        setActionLoadingId(user.id);
        try {
          await adminUsersApi.delete(user.id);
          toast.success(`Account for ${user.full_name} permanently deleted.`);
          await fetchUsers();
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            (typeof err.response?.data?.errors === "string" ? err.response?.data?.errors : null) ||
            err.response?.data?.detail ||
            (err.response?.data?.errors && typeof err.response?.data?.errors === "object"
              ? Object.values(err.response.data.errors).flat().join(" ")
              : null) ||
            "Failed to delete user.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // Open Offboard Modal
  const handleOpenOffboardModal = async (user: UserRecord) => {
    if (user.id === currentUser?.id) {
      toast.error("You cannot offboard your own account.");
      return;
    }
    if (user.role === "admin") {
      toast.error("Administrator accounts cannot be offboarded.");
      return;
    }

    setOffboardTargetUser(user);
    setIsOffboardModalOpen(true);
    setOffboardLoading(true);
    setOffboardReason("");
    setPaperTransfers({});
    setAssignmentTransfers({});
    setOffboardImpact(null);

    try {
      const res = await adminUsersApi.offboardImpact(user.id);
      setOffboardImpact(res.data?.data || res.data || null);
    } catch (err: any) {
      const msg = err.response?.data?.errors?.detail || "Failed to calculate offboarding impact.";
      toast.error(msg);
      setIsOffboardModalOpen(false);
    } finally {
      setOffboardLoading(false);
    }
  };

  // Submit Offboarding
  const handleOffboardSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!offboardTargetUser) return;
    if (!offboardReason.trim()) {
      toast.error("A reason/note is required for offboarding. Please document what happened.");
      return;
    }

    setOffboardSubmitting(true);
    try {
      const paper_transfers = Object.entries(paperTransfers)
        .filter(([_, facultyId]) => facultyId !== "")
        .map(([subjectId, facultyId]) => ({
          subject_id: Number(subjectId),
          to_faculty_id: Number(facultyId),
        }));

      const assignment_transfers = Object.entries(assignmentTransfers)
        .filter(([_, facultyId]) => facultyId !== "")
        .map(([assignmentId, facultyId]) => ({
          assignment_id: Number(assignmentId),
          to_faculty_id: Number(facultyId),
        }));

      const res = await adminUsersApi.offboard(offboardTargetUser.id, {
        reason: offboardReason.trim(),
        paper_transfers,
        assignment_transfers,
      });

      toast.success(res.data?.message || "User successfully offboarded.");
      setIsOffboardModalOpen(false);
      await fetchUsers();
    } catch (err: any) {
      const msg = err.response?.data?.errors?.detail || err.response?.data?.detail || "Offboarding failed.";
      toast.error(msg);
    } finally {
      setOffboardSubmitting(false);
    }
  };

  // Open Audit Log Drawer
  const handleOpenAuditLogs = async () => {
    setIsAuditModalOpen(true);
    setLoadingAudit(true);
    try {
      const res = await adminUsersApi.auditLogs();
      setAuditLogs(res.data?.results || res.data || []);
    } catch (err) {
      toast.error("Failed to load authentication audit logs.");
    } finally {
      setLoadingAudit(false);
    }
  };

  const copyCredentials = () => {
    if (!createdCredentials) return;
    const roleStr = (createdCredentials.role || "User").toUpperCase();
    const text = `RU Examination Portal Credentials:
Name: ${createdCredentials.user_name || ""}
Role: ${roleStr}
Email: ${createdCredentials.email || ""}
Internal ID: ${createdCredentials.internal_id || ""}
${createdCredentials.enrollment_id ? `Enrollment ID: ${createdCredentials.enrollment_id}\n` : ""}Temporary Password: ${createdCredentials.temporary_password || ""}
(Password change required on first sign-in)`;

    navigator.clipboard.writeText(text);
    setCopied(true);
    toast.success("Credentials copied to clipboard!");
    setTimeout(() => setCopied(false), 2500);
  };

  const copyPasswordOnly = (e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    if (!createdCredentials?.temporary_password) return;
    navigator.clipboard.writeText(createdCredentials.temporary_password);
    setCopiedPassword(true);
    toast.success("Temporary password copied!");
    setTimeout(() => setCopiedPassword(false), 2500);
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ── */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border/60 pb-5">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-primary/10 border border-primary/20 text-primary">
              <UserCog className="h-5 w-5" />
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-foreground">
              Identity & User Provisioning
            </h1>
          </div>
          <p className="text-xs sm:text-sm text-muted-foreground mt-1">
            Institutional account lifecycle, role scoping, credential generation, and authentication audit logs.
          </p>
        </div>

        {/* Action Buttons */}
        <div className="flex flex-wrap items-center gap-2.5">
          <button
                  type="button"
            onClick={handleOpenAuditLogs}
            className="px-3.5 py-2 text-xs font-semibold rounded-xl border border-border/80 bg-card hover:bg-muted/50 text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer"
          >
            <History className="h-3.5 w-3.5 text-muted-foreground" />
            <span>Audit Trail</span>
          </button>

          <button
            type="button"
            onClick={() => setIsStudentModalOpen(true)}
            className="px-3.5 py-2 text-xs font-semibold rounded-xl border border-border/80 bg-card hover:bg-muted/50 text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer"
          >
            <GraduationCap className="h-3.5 w-3.5 text-primary" />
            <span>Provision Student</span>
          </button>

          <button
            type="button"
            onClick={() => setIsBulkStudentModalOpen(true)}
            className="px-3.5 py-2 text-xs font-semibold rounded-xl border border-border/80 bg-card hover:bg-muted/50 text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer"
          >
            <Upload className="h-3.5 w-3.5 text-blue-500" />
            <span>Bulk Import Students</span>
          </button>

          <button
                  type="button"
            onClick={() => setIsFacultyModalOpen(true)}
            className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-1.5 shadow-sm cursor-pointer"
          >
            <UserPlus className="h-3.5 w-3.5" />
            <span>Create Faculty</span>
          </button>
        </div>
      </div>

      {/* ── Directory Sub-Navigation ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border/60 pb-1">
        <div className="flex items-center gap-2">
          <span className="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-primary/15 text-primary border border-primary/20">
            All Accounts Directory
          </span>
          <Link
            href="/admin/faculty"
            className="px-3.5 py-1.5 text-xs font-semibold rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted/60 transition-colors flex items-center gap-1.5"
          >
            <GraduationCap className="h-3.5 w-3.5 text-blue-500" />
            <span>Faculty Directory</span>
          </Link>
          <Link
            href="/admin/students"
            className="px-3.5 py-1.5 text-xs font-semibold rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted/60 transition-colors flex items-center gap-1.5"
          >
            <span>Students Roster</span>
          </Link>
        </div>
        <div className="text-xs text-muted-foreground">
          Total Accounts: <span className="font-semibold text-foreground">{totalCount}</span>
        </div>
      </div>

      {/* ── Filter Bar ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-12 gap-3 bg-card/60 backdrop-blur-md border border-border/70 p-3.5 rounded-2xl shadow-2xs">
        {/* Search */}
        <div className="md:col-span-5 relative">
          <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground/60 pointer-events-none" />
          <input
            type="text"
            placeholder="Search by name, email, internal ID, or enrollment ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-3.5 h-10 text-xs bg-background border border-border/70 rounded-xl text-foreground placeholder:text-muted-foreground/50 focus:outline-none focus:ring-2 focus:ring-primary/40"
          />
        </div>

        {/* Role Filter */}
        <div className="md:col-span-3">
          <select
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="w-full h-10 px-3 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 cursor-pointer"
          >
            <option value="all">All Roles</option>
            <option value="faculty">Faculty</option>
            <option value="student">Student</option>
            <option value="admin">Chief Admin</option>
            <option value="proctor">Proctor</option>
          </select>
        </div>

        {/* Status Filter */}
        <div className="md:col-span-3">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full h-10 px-3 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 cursor-pointer"
          >
            <option value="all">All Account Statuses</option>
            <option value="active">Active Accounts Only</option>
            <option value="inactive">Inactive / Deactivated Only</option>
          </select>
        </div>

        {/* Refresh */}
        <div className="md:col-span-1 flex items-center justify-end">
          <button
                  type="button"
            onClick={fetchUsers}
            title="Refresh Directory"
            className="h-10 w-full sm:w-10 rounded-xl border border-border/80 bg-background hover:bg-muted/60 text-foreground flex items-center justify-center transition-colors cursor-pointer"
          >
            <RefreshCw className={cn("h-4 w-4 text-muted-foreground", loading && "animate-spin")} />
          </button>
        </div>
      </div>

      {/* ── Users Table ── */}
      <div className="bg-card border border-border/70 rounded-2xl overflow-hidden shadow-2xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-muted/40 border-b border-border/60 text-muted-foreground uppercase text-[10px] tracking-wider font-semibold">
              <tr>
                <th className="py-3.5 px-4">User</th>
                <th className="py-3.5 px-3">Role</th>
                <th className="py-3.5 px-3">Internal System ID</th>
                <th className="py-3.5 px-3">Enrollment ID</th>
                <th className="py-3.5 px-3">Account State</th>
                <th className="py-3.5 px-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/50">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-muted-foreground">
                    <div className="flex flex-col items-center gap-2">
                      <div className="h-6 w-6 rounded-full border-2 border-primary border-t-transparent animate-spin" />
                      <span>Loading user directory...</span>
                    </div>
                  </td>
                </tr>
              ) : users.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-muted-foreground">
                    <p className="font-semibold text-foreground text-sm">No accounts found</p>
                    <p className="text-xs mt-1">Try adjusting your search criteria or role filters.</p>
                  </td>
                </tr>
              ) : (
                users.map((u) => {
                  const roleBadgeStyles: Record<string, string> = {
                    admin: "bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/25",
                    faculty: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/25",
                    student: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/25",
                    proctor: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/25",
                  };

                  return (
                    <tr key={u.id} className="hover:bg-muted/30 transition-colors">
                      {/* Name & Email */}
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-2.5">
                          <div className="h-8 w-8 rounded-full bg-primary/10 border border-primary/20 text-primary font-bold text-xs flex items-center justify-center shrink-0">
                            {u.full_name[0]?.toUpperCase() || "U"}
                          </div>
                          <div className="min-w-0">
                            <p className="font-semibold text-foreground truncate">{u.full_name}</p>
                            <p className="text-muted-foreground text-[11px] truncate font-mono">{u.email}</p>
                          </div>
                        </div>
                      </td>

                      {/* Role */}
                      <td className="py-3.5 px-3">
                        <span
                          className={cn(
                            "inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border",
                            roleBadgeStyles[u.role] || "bg-muted text-muted-foreground"
                          )}
                        >
                          {u.role === "admin" ? "Chief Admin" : u.role}
                        </span>
                      </td>

                      {/* Internal ID */}
                      <td className="py-3.5 px-3">
                        {u.internal_id ? (
                          <span className="font-mono text-[11px] font-semibold text-foreground bg-muted/60 px-2 py-1 rounded-md border border-border/60">
                            {u.internal_id}
                          </span>
                        ) : (
                          <span className="text-muted-foreground/60 text-[11px]">—</span>
                        )}
                      </td>

                      {/* Enrollment ID */}
                      <td className="py-3.5 px-3">
                        {u.enrollment_id ? (
                          <span className="font-mono text-[11px] text-foreground bg-primary/5 px-2 py-1 rounded-md border border-primary/20">
                            {u.enrollment_id}
                          </span>
                        ) : (
                          <span className="text-muted-foreground/60 text-[11px]">—</span>
                        )}
                      </td>

                      {/* State */}
                      <td className="py-3.5 px-3">
                        <div className="flex flex-col gap-1">
                          <span
                            className={cn(
                              "inline-flex items-center gap-1 text-[11px] font-medium",
                              u.is_active ? "text-emerald-600 dark:text-emerald-400" : "text-destructive"
                            )}
                          >
                            <span
                              className={cn(
                                "h-1.5 w-1.5 rounded-full",
                                u.is_active ? "bg-emerald-500" : "bg-destructive"
                              )}
                            />
                            {u.is_active ? "Active" : "Deactivated"}
                          </span>

                          {u.must_change_password && (
                            <span className="inline-flex items-center gap-1 text-[10px] font-medium text-amber-600 dark:text-amber-400">
                              <AlertTriangle className="h-3 w-3" /> Must change password
                            </span>
                          )}
                        </div>
                      </td>

                      {/* Actions */}
                      <td className="py-3.5 px-3 text-right">
                        <ActionMenu
                          ariaLabel={`Actions for ${u.full_name}`}
                          items={[
                            {
                              id: "force-reset",
                              label: "Force Password Reset",
                              icon: KeyRound,
                              onClick: () => handleForceReset(u),
                              disabled: actionLoadingId === u.id,
                            },
                            {
                              id: "toggle-active",
                              label: u.is_active ? "Deactivate Account" : "Activate Account",
                              icon: u.is_active ? XCircle : CheckCircle2,
                              onClick: () => handleToggleActive(u),
                              disabled: actionLoadingId === u.id,
                              hidden: u.id === currentUser?.id,
                              separatorBefore: true,
                              destructive: u.is_active,
                            },
                            {
                              id: "offboard-faculty",
                              label: "Offboard Faculty",
                              icon: UserX,
                              onClick: () => handleOpenOffboardModal(u),
                              disabled: actionLoadingId === u.id,
                              hidden: u.id === currentUser?.id || u.role !== "faculty",
                              destructive: true,
                            },
                            {
                              id: "offboard-user",
                              label: "Offboard Account",
                              icon: UserX,
                              onClick: () => handleOpenOffboardModal(u),
                              disabled: actionLoadingId === u.id,
                              hidden: u.id === currentUser?.id || u.role === "admin" || u.role === "faculty",
                              destructive: true,
                            },
                            {
                              id: "delete",
                              label: "Delete Account",
                              icon: Trash2,
                              onClick: () => handleDeleteUser(u),
                              disabled: actionLoadingId === u.id,
                              hidden: u.id === currentUser?.id || u.role === "admin" || u.role === "faculty",
                              destructive: true,
                            },
                          ]}
                        />
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className="px-4 py-3 bg-muted/20 border-t border-border/60 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-muted-foreground">
          <div className="flex items-center gap-2">
            <span>
              Showing{" "}
              <span className="text-foreground font-medium">
                {totalCount > 0 ? (currentPage - 1) * pageSize + 1 : 0}
              </span>{" "}
              to{" "}
              <span className="text-foreground font-medium">
                {Math.min(currentPage * pageSize, totalCount)}
              </span>{" "}
              of <span className="text-foreground font-medium">{totalCount}</span> accounts
            </span>
            <span className="text-border">|</span>
            <div className="flex items-center gap-1.5">
              <span>Per page:</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setCurrentPage(1);
                }}
                className="bg-background border border-border/70 rounded-lg px-2 py-1 text-foreground focus:outline-none focus:ring-1 focus:ring-primary/40 cursor-pointer"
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
            <span>
              Page {currentPage} of {Math.max(1, Math.ceil(totalCount / pageSize))}
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                disabled={currentPage <= 1 || loading}
                className="p-1.5 rounded-lg border border-border/70 text-foreground hover:bg-muted/60 disabled:opacity-30 disabled:pointer-events-none transition cursor-pointer"
                title="Previous page"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setCurrentPage((p) => Math.min(Math.ceil(totalCount / pageSize), p + 1))}
                disabled={currentPage >= Math.ceil(totalCount / pageSize) || loading}
                className="p-1.5 rounded-lg border border-border/70 text-foreground hover:bg-muted/60 disabled:opacity-30 disabled:pointer-events-none transition cursor-pointer"
                title="Next page"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* ── Modal: Create Faculty Account ── */}
      {isFacultyModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
          <div className="w-full max-w-xl bg-card border border-border rounded-2xl shadow-2xl p-6 sm:p-7 space-y-5 my-8">
            <div className="flex items-center justify-between pb-3 border-b border-border/60">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-blue-500/10 text-blue-500">
                  <UserPlus className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-foreground">Create Faculty Account</h2>
                  <p className="text-xs text-muted-foreground">
                    Provision an academic instructor account with Department & Subject assignments.
                  </p>
                </div>
              </div>
              <button
                  type="button"
                onClick={() => setIsFacultyModalOpen(false)}
                className="text-muted-foreground hover:text-foreground p-1 rounded-lg"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleFacultySubmit} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="Prof. Rajesh Sharma"
                    value={facultyForm.full_name}
                    onChange={(e) => setFacultyForm({ ...facultyForm, full_name: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    University Email *
                  </label>
                  <input
                    type="email"
                    required
                    placeholder="rsharma@university.edu"
                    value={facultyForm.email}
                    onChange={(e) => setFacultyForm({ ...facultyForm, email: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>
              </div>

              {/* Department */}
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground/80 block">
                  Department *
                </label>
                <select
                  required
                  value={facultyForm.department_id}
                  onChange={(e) => handleDeptChange(e.target.value, "faculty")}
                  className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                >
                  <option value="">Select Department</option>
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.code} — {d.name}
                    </option>
                  ))}
                </select>
              </div>

              {/* Program & Semester */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Program / Branch (Optional)
                  </label>
                  <select
                    value={facultyForm.program_id}
                    onChange={(e) => handleProgramChange(e.target.value, "faculty")}
                    disabled={!facultyForm.department_id}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none disabled:opacity-50"
                  >
                    <option value="">All Programs in Department</option>
                    {programs.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.code} — {p.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Semester Context (Optional)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={12}
                    placeholder="e.g. 4"
                    value={facultyForm.semester}
                    onChange={(e) => setFacultyForm({ ...facultyForm, semester: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>
              </div>

              {/* Subjects Multi-select */}
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground/80 block">
                  Assign Subjects (Academic Scope)
                </label>
                {subjects.length === 0 ? (
                  <p className="text-xs text-muted-foreground p-3 bg-muted/30 rounded-xl border border-border/50">
                    {facultyForm.department_id
                      ? "No subjects available for the selected department/program."
                      : "Please select a department above to view assignable subjects."}
                  </p>
                ) : (
                  <div className="max-h-40 overflow-y-auto border border-border rounded-xl p-2.5 space-y-1.5 bg-background">
                    {subjects.map((sub) => {
                      const checked = facultyForm.subject_ids.includes(sub.id);
                      return (
                        <label
                          key={sub.id}
                          className={cn(
                            "flex items-center gap-2.5 p-2 rounded-lg text-xs cursor-pointer transition-colors",
                            checked ? "bg-primary/10 text-primary font-medium" : "hover:bg-muted/50 text-foreground"
                          )}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) => {
                              if (e.target.checked) {
                                setFacultyForm({
                                  ...facultyForm,
                                  subject_ids: [...facultyForm.subject_ids, sub.id],
                                });
                              } else {
                                setFacultyForm({
                                  ...facultyForm,
                                  subject_ids: facultyForm.subject_ids.filter((id) => id !== sub.id),
                                });
                              }
                            }}
                            className="rounded text-primary focus:ring-primary h-3.5 w-3.5"
                          />
                          <span className="font-mono font-semibold">{sub.code}</span>
                          <span>{sub.name}</span>
                          {sub.semester && (
                            <span className="ml-auto text-[10px] text-muted-foreground">Sem {sub.semester}</span>
                          )}
                        </label>
                      );
                    })}
                  </div>
                )}
              </div>

              <div className="p-3 bg-muted/40 rounded-xl text-[11px] text-muted-foreground">
                A collision-safe institutional <strong>Internal Faculty ID</strong> and secure temporary password will be automatically generated upon creation.
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setIsFacultyModalOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-xl border border-border text-foreground hover:bg-muted transition-colors cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={facultySubmitting}
                  className="px-4 py-2 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all cursor-pointer disabled:opacity-60"
                >
                  {facultySubmitting ? "Provisioning..." : "Provision Faculty Account"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── Modal: Provision Single Student ── */}
      {isStudentModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
          <div className="w-full max-w-xl bg-card border border-border rounded-2xl shadow-2xl p-6 sm:p-7 space-y-5 my-8">
            <div className="flex items-center justify-between pb-3 border-b border-border/60">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-emerald-500/10 text-emerald-500">
                  <GraduationCap className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-foreground">Provision Student Account</h2>
                  <p className="text-xs text-muted-foreground">
                    Enroll a single student with official college enrollment ID and academic placement.
                  </p>
                </div>
              </div>
              <button
                  type="button"
                onClick={() => setIsStudentModalOpen(false)}
                className="text-muted-foreground hover:text-foreground p-1 rounded-lg"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleStudentSubmit} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="Candidate Student"
                    value={studentForm.full_name}
                    onChange={(e) => setStudentForm({ ...studentForm, full_name: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    University Email *
                  </label>
                  <input
                    type="email"
                    required
                    placeholder="student@university.edu"
                    value={studentForm.email}
                    onChange={(e) => setStudentForm({ ...studentForm, email: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>
              </div>

              {/* College Enrollment ID */}
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground/80 block">
                  Official College Enrollment ID *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. 2502140110"
                  value={studentForm.enrollment_id}
                  onChange={(e) => setStudentForm({ ...studentForm, enrollment_id: e.target.value })}
                  className="w-full px-3 h-10 text-xs font-mono bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                />
                <p className="text-[10px] text-muted-foreground">
                  Official institutional ID from admission roster (distinct from internal database ID).
                </p>
              </div>

              {/* Department & Program */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Department *
                  </label>
                  <select
                    required
                    value={studentForm.department_id}
                    onChange={(e) => handleDeptChange(e.target.value, "student")}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  >
                    <option value="">Select Department</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.code} — {d.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Program / Branch *
                  </label>
                  <select
                    required
                    value={studentForm.program_id}
                    onChange={(e) => handleProgramChange(e.target.value, "student")}
                    disabled={!studentForm.department_id}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none disabled:opacity-50"
                  >
                    <option value="">Select Program</option>
                    {programs.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.code} — {p.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Semester, Section, Academic Year */}
              <div className="grid grid-cols-3 gap-3">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Semester *
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={12}
                    required
                    value={studentForm.semester}
                    onChange={(e) => setStudentForm({ ...studentForm, semester: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Section
                  </label>
                  <input
                    type="text"
                    value={studentForm.section}
                    onChange={(e) => setStudentForm({ ...studentForm, section: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground/80 block">
                    Academic Year
                  </label>
                  <input
                    type="text"
                    value={studentForm.academic_year}
                    onChange={(e) => setStudentForm({ ...studentForm, academic_year: e.target.value })}
                    className="w-full px-3 h-10 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setIsStudentModalOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-xl border border-border text-foreground hover:bg-muted transition-colors cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={studentSubmitting}
                  className="px-4 py-2 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all cursor-pointer disabled:opacity-60"
                >
                  {studentSubmitting ? "Provisioning..." : "Provision Student"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── Modal: Temporary Credentials Issued ── */}
      {createdCredentials && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-card border border-border rounded-2xl shadow-2xl p-6 sm:p-7 space-y-5">
            <div className="text-center space-y-2">
              <div className="inline-flex p-3 rounded-2xl bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <h2 className="text-xl font-bold text-foreground">Account Provisioned Successfully</h2>
              <p className="text-xs text-muted-foreground">
                Copy the temporary credentials below and convey them to the user securely.
              </p>
            </div>

            <div className="rounded-xl bg-amber-500/10 border border-amber-500/25 p-3.5 text-xs text-amber-700 dark:text-amber-400 space-y-1">
              <p className="font-semibold flex items-center gap-1.5">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                Security Warning
              </p>
              <p className="text-[11px] leading-relaxed">
                This temporary password will <strong>NEVER</strong> be displayed again and is stored only as a cryptographic hash. The user will be required to choose a new password upon first sign-in.
              </p>
            </div>

            <div className="p-4 bg-muted/40 border border-border/80 rounded-xl space-y-3 font-mono text-xs">
              <div className="flex justify-between items-center pb-2 border-b border-border/50">
                <span className="text-muted-foreground font-sans">Full Name:</span>
                <span className="font-semibold text-foreground font-sans">{createdCredentials.user_name}</span>
              </div>
              <div className="flex justify-between items-center pb-2 border-b border-border/50">
                <span className="text-muted-foreground font-sans">Login Email:</span>
                <span className="font-semibold text-foreground">{createdCredentials.email}</span>
              </div>
              <div className="flex justify-between items-center pb-2 border-b border-border/50">
                <span className="text-muted-foreground font-sans">Internal System ID:</span>
                <span className="font-semibold text-primary">{createdCredentials.internal_id}</span>
              </div>
              {createdCredentials.enrollment_id && (
                <div className="flex justify-between items-center pb-2 border-b border-border/50">
                  <span className="text-muted-foreground font-sans">Enrollment ID:</span>
                  <span className="font-semibold text-foreground">{createdCredentials.enrollment_id}</span>
                </div>
              )}
              <div className="flex justify-between items-center pt-1">
                <span className="text-muted-foreground font-sans">Temporary Password:</span>
                <div className="flex items-center gap-2">
                  <span className="font-bold text-emerald-600 dark:text-emerald-400 text-sm select-all">
                    {createdCredentials.temporary_password}
                  </span>
                  <button
                    type="button"
                    onClick={copyPasswordOnly}
                    className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted/80 transition cursor-pointer"
                    title="Copy Temporary Password"
                  >
                    {copiedPassword ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
                  </button>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              <button
                  type="button"
                onClick={copyCredentials}
                className="flex-1 h-11 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center justify-center gap-2 cursor-pointer shadow-sm"
              >
                {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                <span>{copied ? "Copied to Clipboard!" : "Copy Full Credentials"}</span>
              </button>
              <button
                  type="button"
                onClick={() => setCreatedCredentials(null)}
                className="px-5 h-11 text-xs font-semibold rounded-xl border border-border hover:bg-muted text-foreground transition-colors cursor-pointer"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── Slide-over: Audit Logs ── */}
      {isAuditModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex justify-end">
          <div className="w-full max-w-2xl bg-card border-l border-border h-full flex flex-col shadow-2xl overflow-hidden">
            {/* Header */}
            <div className="p-5 border-b border-border/60 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-primary/10 text-primary">
                  <History className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="font-bold text-base text-foreground">Authentication Audit Trail</h3>
                  <p className="text-xs text-muted-foreground">Immutable record of logins, password actions, and account events.</p>
                </div>
              </div>
              <button
                  type="button"
                onClick={() => setIsAuditModalOpen(false)}
                className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* List */}
            <div className="flex-1 overflow-y-auto p-5 space-y-3">
              {loadingAudit ? (
                <div className="py-12 text-center text-muted-foreground">
                  <div className="h-6 w-6 rounded-full border-2 border-primary border-t-transparent animate-spin mx-auto mb-2" />
                  <span className="text-xs">Loading audit trail...</span>
                </div>
              ) : auditLogs.length === 0 ? (
                <div className="py-12 text-center text-muted-foreground text-xs">
                  No authentication audit logs recorded yet.
                </div>
              ) : (
                auditLogs.map((log) => {
                  const eventColors: Record<string, string> = {
                    login_success: "text-emerald-500 bg-emerald-500/10 border-emerald-500/20",
                    login_failed: "text-destructive bg-destructive/10 border-destructive/20",
                    password_change: "text-blue-500 bg-blue-500/10 border-blue-500/20",
                    password_reset_request: "text-amber-500 bg-amber-500/10 border-amber-500/20",
                    password_reset_completed: "text-purple-500 bg-purple-500/10 border-purple-500/20",
                    account_activated: "text-emerald-500 bg-emerald-500/10 border-emerald-500/20",
                    account_deactivated: "text-destructive bg-destructive/10 border-destructive/20",
                    force_password_reset: "text-amber-500 bg-amber-500/10 border-amber-500/20",
                    temporary_credential_issued: "text-primary bg-primary/10 border-primary/20",
                  };

                  return (
                    <div
                      key={log.id}
                      className="p-3.5 rounded-xl border border-border/60 bg-muted/20 hover:bg-muted/40 transition-colors text-xs space-y-1.5"
                    >
                      <div className="flex items-center justify-between">
                        <span
                          className={cn(
                            "px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border",
                            eventColors[log.event_type] || "bg-muted text-muted-foreground border-border"
                          )}
                        >
                          {log.event_type_display}
                        </span>
                        <span className="text-[11px] text-muted-foreground font-mono">
                          {new Date(log.created_at).toLocaleString()}
                        </span>
                      </div>

                      <div className="flex items-center justify-between pt-1">
                        <div>
                          <p className="font-semibold text-foreground">{log.user_name || "Unknown User"}</p>
                          <p className="text-[11px] text-muted-foreground font-mono">{log.user_email}</p>
                        </div>
                        {log.ip_address && (
                          <span className="text-[10px] text-muted-foreground/70 font-mono bg-background px-2 py-0.5 rounded border border-border/50">
                            IP: {log.ip_address}
                          </span>
                        )}
                      </div>

                      {log.metadata && Object.keys(log.metadata).length > 0 && (
                        <div className="text-[10px] text-muted-foreground font-mono bg-background/80 p-2 rounded border border-border/50 break-all">
                          {JSON.stringify(log.metadata)}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* ── Modal: Faculty / User Offboarding Assessment & Transfer ── */}
      {isOffboardModalOpen && offboardTargetUser && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
          <div className="w-full max-w-2xl bg-card border border-border rounded-2xl shadow-2xl p-6 sm:p-7 space-y-5 my-8">
            {/* Header */}
            <div className="flex items-center justify-between pb-3 border-b border-border/60">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-amber-500/10 text-amber-500 border border-amber-500/20">
                  <UserX className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-foreground">Offboard User Account</h2>
                  <p className="text-xs text-muted-foreground">
                    Safely offboard <span className="font-semibold text-foreground">{offboardTargetUser.full_name}</span> ({offboardTargetUser.email})
                  </p>
                </div>
              </div>
              <button
                  type="button"
                onClick={() => setIsOffboardModalOpen(false)}
                className="text-muted-foreground hover:text-foreground p-1 rounded-lg"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {offboardLoading ? (
              <div className="py-12 text-center text-muted-foreground">
                <div className="h-6 w-6 rounded-full border-2 border-primary border-t-transparent animate-spin mx-auto mb-2" />
                <span className="text-xs">Analyzing user records & pre-offboarding impact...</span>
              </div>
            ) : offboardImpact ? (
              <form onSubmit={handleOffboardSubmit} className="space-y-5">
                {/* ── Security Policy Info Box ── */}
                <div className="p-3.5 bg-blue-500/10 border border-blue-500/25 rounded-xl text-xs text-blue-700 dark:text-blue-300 space-y-1">
                  <p className="font-semibold flex items-center gap-1.5">
                    <Shield className="h-4 w-4 shrink-0" /> Preserved Historical Audit Trail
                  </p>
                  <p className="text-[11px] leading-relaxed">
                    This account will be deactivated and portal access revoked. Previous question papers, test results, and audit history will remain intact in the system.
                  </p>
                </div>

                {/* ── Warnings ── */}
                {offboardImpact.warnings && offboardImpact.warnings.length > 0 && (
                  <div className="p-3.5 bg-amber-500/10 border border-amber-500/25 rounded-xl text-xs text-amber-700 dark:text-amber-400 space-y-1.5">
                    <p className="font-semibold flex items-center gap-1.5">
                      <AlertTriangle className="h-4 w-4 shrink-0 text-amber-500" /> Pre-offboard Advisory Warnings
                    </p>
                    <ul className="list-disc list-inside text-[11px] space-y-0.5 pl-1">
                      {offboardImpact.warnings.map((w: string, i: number) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* ── Impact Overview ── */}
                <div className="grid grid-cols-3 gap-3">
                  <div className="p-3 rounded-xl bg-muted/40 border border-border/60 text-center">
                    <p className="text-[10px] text-muted-foreground font-semibold uppercase">Question Papers</p>
                    <p className="text-lg font-bold text-foreground mt-0.5">{offboardImpact.papers?.total || 0}</p>
                  </div>
                  <div className="p-3 rounded-xl bg-muted/40 border border-border/60 text-center">
                    <p className="text-[10px] text-muted-foreground font-semibold uppercase font-sans">Active Assignments</p>
                    <p className="text-lg font-bold text-foreground mt-0.5">{offboardImpact.assignments?.length || 0}</p>
                  </div>
                  <div className="p-3 rounded-xl bg-muted/40 border border-border/60 text-center">
                    <p className="text-[10px] text-muted-foreground font-semibold uppercase">Exam Sessions</p>
                    <p className="text-lg font-bold text-foreground mt-0.5">{offboardImpact.exam_sessions?.total || 0}</p>
                  </div>
                </div>

                {/* ── Paper Transfer Choices ── */}
                {offboardImpact.papers?.by_subject?.length > 0 && (
                  <div className="space-y-2.5">
                    <label className="text-xs font-bold text-foreground flex items-center justify-between">
                      <span className="flex items-center gap-1.5">
                        <ArrowRightLeft className="h-3.5 w-3.5 text-primary" /> Transfer Question Paper Ownership (Optional)
                      </span>
                      <span className="text-[10px] text-muted-foreground font-normal">Select active faculty recipient per subject</span>
                    </label>

                    <div className="space-y-2 max-h-48 overflow-y-auto p-2 border border-border/70 rounded-xl bg-background">
                      {offboardImpact.papers.by_subject.map((group: any) => (
                        <div key={group.subject_id} className="p-2.5 rounded-lg border border-border/50 bg-muted/20 text-xs space-y-1.5">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-foreground">
                              <span className="font-mono text-primary font-bold mr-1.5">{group.subject_code}</span>
                              {group.subject_name}
                            </span>
                            <span className="text-[10px] bg-primary/10 text-primary px-2 py-0.5 rounded-full font-semibold">
                              {group.papers.length} Paper(s)
                            </span>
                          </div>

                          <select
                            value={paperTransfers[group.subject_id] ?? ""}
                            onChange={(e) =>
                              setPaperTransfers({
                                ...paperTransfers,
                                [group.subject_id]: e.target.value ? Number(e.target.value) : "",
                              })
                            }
                            className="w-full h-8 px-2.5 text-[11px] bg-background border border-border rounded-lg text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                          >
                            <option value="">Keep archived under offboarded faculty ({offboardTargetUser.full_name})</option>
                            {users
                              .filter((f) => f.role === "faculty" && f.is_active && f.id !== offboardTargetUser.id)
                              .map((f) => (
                                <option key={f.id} value={f.id}>
                                  Transfer to: {f.full_name} ({f.email})
                                </option>
                              ))}
                          </select>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* ── Teaching Assignments Transfer Choices ── */}
                {offboardImpact.assignments?.length > 0 && (
                  <div className="space-y-2.5">
                    <label className="text-xs font-bold text-foreground flex items-center justify-between">
                      <span className="flex items-center gap-1.5">
                        <BookOpen className="h-3.5 w-3.5 text-emerald-500" /> Reassign Teaching Assignments
                      </span>
                      <span className="text-[10px] text-muted-foreground font-normal">Unassigned assignments will be revoked</span>
                    </label>

                    <div className="space-y-2 max-h-48 overflow-y-auto p-2 border border-border/70 rounded-xl bg-background">
                      {offboardImpact.assignments.map((asgn: any) => (
                        <div key={asgn.id} className="p-2.5 rounded-lg border border-border/50 bg-muted/20 text-xs space-y-1.5">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-foreground">
                              <span className="font-mono text-emerald-600 dark:text-emerald-400 font-bold mr-1.5">{asgn.subject_code}</span>
                              {asgn.subject_name}
                            </span>
                            <span className="text-[10px] text-muted-foreground">
                              Sem {asgn.semester || "—"} ({asgn.academic_year || "Current"})
                            </span>
                          </div>

                          <select
                            value={assignmentTransfers[asgn.id] ?? ""}
                            onChange={(e) =>
                              setAssignmentTransfers({
                                ...assignmentTransfers,
                                [asgn.id]: e.target.value ? Number(e.target.value) : "",
                              })
                            }
                            className="w-full h-8 px-2.5 text-[11px] bg-background border border-border rounded-lg text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                          >
                            <option value="">Revoke assignment (No transfer)</option>
                            {users
                              .filter((f) => f.role === "faculty" && f.is_active && f.id !== offboardTargetUser.id)
                              .map((f) => (
                                <option key={f.id} value={f.id}>
                                  Transfer assignment to: {f.full_name} ({f.email})
                                </option>
                              ))}
                          </select>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* ── Mandatory Reason / Note ── */}
                <div className="space-y-1.5">
                  <label className="text-xs font-bold text-foreground block">
                    Offboarding Reason & Administrative Audit Note *
                  </label>
                  <textarea
                    required
                    rows={3}
                    placeholder="Document the official reason (e.g. Faculty resignation, completion of tenure, departmental transfer, account revocation)..."
                    value={offboardReason}
                    onChange={(e) => setOffboardReason(e.target.value)}
                    className="w-full p-3 text-xs bg-background border border-border rounded-xl text-foreground focus:ring-2 focus:ring-primary/40 focus:outline-none"
                  />
                  <p className="text-[10px] text-muted-foreground">
                    This note will be permanently logged in the institutional authentication audit log for compliance.
                  </p>
                </div>

                {/* Submit Actions */}
                <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-border/60">
                  <button
                    type="button"
                    onClick={() => setIsOffboardModalOpen(false)}
                    className="px-4 py-2 text-xs font-semibold rounded-xl border border-border text-foreground hover:bg-muted transition-colors cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={offboardSubmitting || !offboardReason.trim()}
                    className="px-5 py-2 text-xs font-semibold rounded-xl bg-amber-600 hover:bg-amber-700 text-white transition-all cursor-pointer disabled:opacity-50 flex items-center gap-1.5 shadow-sm"
                  >
                    {offboardSubmitting ? (
                      <>
                        <div className="h-3.5 w-3.5 rounded-full border-2 border-white border-t-transparent animate-spin" />
                        <span>Offboarding...</span>
                      </>
                    ) : (
                      <>
                        <UserX className="h-3.5 w-3.5" />
                        <span>Complete Offboarding & Revoke Access</span>
                      </>
                    )}
                  </button>
                </div>
              </form>
            ) : (
              <div className="py-8 text-center text-muted-foreground text-xs">
                Failed to load impact details.
              </div>
            )}
          </div>
        </div>
      )}

      {/* ── Student Bulk CSV Import Modal ── */}
      <StudentBulkImportModal
        isOpen={isBulkStudentModalOpen}
        onClose={() => setIsBulkStudentModalOpen(false)}
        onSuccess={fetchUsers}
      />

      {/* ── React Confirm Modal (replaces window.confirm) ── */}
      <ConfirmModal state={confirmModal} onClose={() => setConfirmModal(null)} />
    </div>
  );
}
