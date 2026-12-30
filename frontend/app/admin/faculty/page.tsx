"use client";

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import {
  adminFacultyApi,
  adminUsersApi,
  academicApi,
} from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import toast from "react-hot-toast";
import ConfirmModal, { type ConfirmModalState } from "@/components/ConfirmModal";
import ActionMenu from "@/components/ActionMenu";
import {
  Award, UserPlus, Search, RefreshCw, Eye, KeyRound, Copy,
  Check, Lock, AlertTriangle, AlertCircle, X, BookOpen, Layers,
  UserX, ArrowRightLeft, FileText, ChevronRight, GraduationCap,
  Users, CheckCircle2, Ban, ShieldCheck, Mail, Hash, Calendar,
  Building, UserCheck
} from "lucide-react";
import { cn } from "@/lib/utils";

interface FacultyAssignment {
  id: number;
  department_id?: number;
  department?: string;
  department_name?: string;
  program_id?: number;
  program?: string;
  program_name?: string;
  subject_id?: number;
  subject?: string;
  subject_name?: string;
  semester?: number | null;
  section?: string;
  academic_year?: string;
  is_active?: boolean;
}

interface FacultyMember {
  id: number;
  email: string;
  full_name: string;
  role: string;
  internal_id?: string;
  enrollment_id?: string;
  institution?: string;
  department?: string;
  is_active: boolean;
  must_change_password?: boolean;
  date_joined?: string;
  last_login?: string;
  academic_scope?: {
    assignments_count?: number;
    assignments?: FacultyAssignment[];
  };
}

export default function FacultyDirectoryPage() {
  const { user: currentUser } = useAuthStore();
  const [faculty, setFaculty] = useState<FacultyMember[]>([]);
  const [loading, setLoading] = useState(true);

  // Filters
  const [search, setSearch] = useState("");
  const [deptFilter, setDeptFilter] = useState<string>("all");
  const [progFilter, setProgFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  // Academic hierarchy for filter dropdowns & provisioning
  const [departments, setDepartments] = useState<any[]>([]);
  const [programs, setPrograms] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);

  // Modals & Drawers
  const [selectedFaculty, setSelectedFaculty] = useState<FacultyMember | null>(null);
  const [isDetailDrawerOpen, setIsDetailDrawerOpen] = useState(false);
  const [isFacultyModalOpen, setIsFacultyModalOpen] = useState(false);
  const [confirmModal, setConfirmModal] = useState<ConfirmModalState | null>(null);

  // Password reset result modal
  const [resetResult, setResetResult] = useState<{
    email: string;
    temporary_password?: string;
  } | null>(null);
  const [copied, setCopied] = useState(false);

  // Created credentials modal (from provisioning)
  const [createdCredentials, setCreatedCredentials] = useState<{
    user_name: string;
    email: string;
    role: string;
    internal_id: string;
    temporary_password?: string;
    assignments_count?: number;
  } | null>(null);

  // Action state
  const [actionLoadingId, setActionLoadingId] = useState<number | null>(null);

  // Offboarding modal state
  const [isOffboardModalOpen, setIsOffboardModalOpen] = useState(false);
  const [offboardTargetUser, setOffboardTargetUser] = useState<FacultyMember | null>(null);
  const [offboardImpact, setOffboardImpact] = useState<any | null>(null);
  const [offboardLoading, setOffboardLoading] = useState(false);
  const [offboardSubmitting, setOffboardSubmitting] = useState(false);
  const [offboardReason, setOffboardReason] = useState("");
  const [paperTransfers, setPaperTransfers] = useState<Record<number, number | "">>({});
  const [assignmentTransfers, setAssignmentTransfers] = useState<Record<number, number | "">>({});

  // Faculty Provisioning Form
  const [facultyForm, setFacultyForm] = useState({
    full_name: "",
    email: "",
    department_id: "",
    program_id: "",
    semester: "",
    subject_ids: [] as number[],
  });
  const [facultySubmitting, setFacultySubmitting] = useState(false);

  // Load Departments & Hierarchy
  useEffect(() => {
    async function loadAcademicHierarchy() {
      try {
        const [deptRes, progRes, subjRes] = await Promise.all([
          academicApi.departments(),
          academicApi.programs(),
          academicApi.subjects(),
        ]);
        const deptList = deptRes.data?.data || deptRes.data?.results || (Array.isArray(deptRes.data) ? deptRes.data : []);
        const progList = progRes.data?.data || progRes.data?.results || (Array.isArray(progRes.data) ? progRes.data : []);
        const subjList = subjRes.data?.data || subjRes.data?.results || (Array.isArray(subjRes.data) ? subjRes.data : []);

        setDepartments(Array.isArray(deptList) ? deptList : []);
        setPrograms(Array.isArray(progList) ? progList : []);
        setSubjects(Array.isArray(subjList) ? subjList : []);
      } catch (err) {
        console.error("Failed to load academic hierarchy selectors:", err);
      }
    }
    loadAcademicHierarchy();
  }, []);

  // Filter programs based on selected department for filters
  const filteredPrograms = React.useMemo(() => {
    const list = Array.isArray(programs) ? programs : [];
    if (deptFilter === "all") return list;
    return list.filter((p) => String(p.department) === deptFilter || String(p.department_id) === deptFilter);
  }, [programs, deptFilter]);

  // Load Faculty List with Server-Side Filtering
  const fetchFaculty = useCallback(async () => {
    setLoading(true);
    try {
      const params: any = {};
      if (search.trim()) params.search = search.trim();
      if (statusFilter === "active") params.status = "active";
      if (statusFilter === "inactive") params.status = "inactive";
      if (deptFilter !== "all") params.department_id = deptFilter;
      if (progFilter !== "all") params.program_id = progFilter;

      const res = await adminFacultyApi.list(params);
      const list = res.data?.data || res.data?.results || (Array.isArray(res.data) ? res.data : []);
      const safeList = Array.isArray(list) ? list : [];
      setFaculty(safeList);

      // Keep detail drawer synchronized if open
      if (selectedFaculty) {
        const updated = safeList.find((f: FacultyMember) => f.id === selectedFaculty.id);
        if (updated) setSelectedFaculty(updated);
      }
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to load faculty directory.");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, deptFilter, progFilter, selectedFaculty]);

  useEffect(() => {
    fetchFaculty();
  }, [search, statusFilter, deptFilter, progFilter]);

  // Copy helper
  const handleCopy = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    toast.success("Copied to clipboard!");
    setTimeout(() => setCopied(false), 2500);
  };

  // Open Faculty Details Drawer
  const handleViewDetails = (member: FacultyMember) => {
    setSelectedFaculty(member);
    setIsDetailDrawerOpen(true);
  };

  // Toggle Activate / Deactivate
  const handleToggleActive = (member: FacultyMember, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    if (member.id === currentUser?.id) {
      toast.error("You cannot deactivate your own account.");
      return;
    }
    const isActivating = !member.is_active;
    const actionLabel = isActivating ? "Activate" : "Deactivate";

    setConfirmModal({
      title: `${actionLabel} Faculty Account`,
      message: `${actionLabel} account for ${member.full_name} (${member.email})?\n\n${
        isActivating
          ? "The faculty member will regain portal login and examination privileges."
          : "The faculty member will lose portal access immediately."
      }`,
      confirmLabel: actionLabel,
      variant: isActivating ? "neutral" : "warning",
      onConfirm: async () => {
        setActionLoadingId(member.id);
        try {
          if (isActivating) {
            await adminUsersApi.activate(member.id);
            toast.success(`Account for ${member.full_name} activated.`);
          } else {
            await adminUsersApi.deactivate(member.id);
            toast.success(`Account for ${member.full_name} deactivated.`);
          }
          await fetchFaculty();
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            err.response?.data?.detail ||
            "Failed to update faculty account status.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // Force Password Reset
  const handleForcePasswordReset = (member: FacultyMember, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();

    setConfirmModal({
      title: "Force Password Reset",
      message: `Force a temporary password reset for ${member.full_name} (${member.email})?\n\nA new temporary credential will be generated and the faculty member will be required to change their password on next login.`,
      confirmLabel: "Generate Temporary Password",
      variant: "warning",
      onConfirm: async () => {
        setActionLoadingId(member.id);
        try {
          const res = await adminUsersApi.forcePasswordReset(member.id);
          const data = res.data?.data || res.data;
          setResetResult({
            email: member.email,
            temporary_password: data?.temporary_password,
          });
          toast.success(`Password reset forced for ${member.full_name}`);
          await fetchFaculty();
        } catch (err: any) {
          const msg =
            err.response?.data?.errors?.detail ||
            err.response?.data?.detail ||
            "Failed to force password reset.";
          toast.error(msg);
        } finally {
          setActionLoadingId(null);
        }
      },
    });
  };

  // Open Offboard Modal
  const handleOpenOffboardModal = async (member: FacultyMember, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();

    if (member.id === currentUser?.id) {
      toast.error("You cannot offboard your own account.");
      return;
    }
    if (member.role === "admin") {
      toast.error("Administrator accounts cannot be offboarded.");
      return;
    }

    setOffboardTargetUser(member);
    setIsOffboardModalOpen(true);
    setOffboardLoading(true);
    setOffboardReason("");
    setPaperTransfers({});
    setAssignmentTransfers({});
    setOffboardImpact(null);

    try {
      const res = await adminUsersApi.offboardImpact(member.id);
      setOffboardImpact(res.data?.data || res.data || null);
    } catch (err: any) {
      const msg = err.response?.data?.errors?.detail || "Failed to calculate offboarding impact.";
      toast.error(msg);
      setIsOffboardModalOpen(false);
    } finally {
      setOffboardLoading(false);
    }
  };

  // Submit Offboard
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

      toast.success(res.data?.message || `Faculty ${offboardTargetUser.full_name} offboarded successfully.`);
      setIsOffboardModalOpen(false);
      if (isDetailDrawerOpen) setIsDetailDrawerOpen(false);
      await fetchFaculty();
    } catch (err: any) {
      const msg =
        err.response?.data?.errors?.detail ||
        err.response?.data?.detail ||
        "Failed to offboard faculty member.";
      toast.error(msg);
    } finally {
      setOffboardSubmitting(false);
    }
  };

  // Submit Provisioning Form
  const handleFacultySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!facultyForm.full_name.trim() || !facultyForm.email.trim() || !facultyForm.department_id) {
      toast.error("Please fill in full name, university email, and department.");
      return;
    }

    setFacultySubmitting(true);
    try {
      const payload: any = {
        full_name: facultyForm.full_name.trim(),
        email: facultyForm.email.trim().toLowerCase(),
        department_id: Number(facultyForm.department_id),
      };
      if (facultyForm.program_id) payload.program_id = Number(facultyForm.program_id);
      if (facultyForm.semester) payload.semester = Number(facultyForm.semester);
      if (facultyForm.subject_ids.length > 0) payload.subject_ids = facultyForm.subject_ids;

      const res = await adminFacultyApi.create(payload);
      const data = res.data?.data || res.data;
      const userObj = data?.user || data;
      const internalId = data?.internal_id || userObj?.internal_id;
      const tempPwd = data?.temporary_password;

      if (!internalId || !tempPwd) {
        toast.error("Faculty created, but temporary credentials were not returned by server.");
        await fetchFaculty();
        return;
      }

      toast.success("Faculty account provisioned successfully!");
      setIsFacultyModalOpen(false);
      setCreatedCredentials({
        user_name: data?.user_name || userObj?.full_name || facultyForm.full_name,
        email: data?.email || userObj?.email || facultyForm.email,
        role: "Faculty",
        internal_id: internalId,
        temporary_password: tempPwd,
        assignments_count: data?.assignments_count,
      });
      setFacultyForm({
        full_name: "",
        email: "",
        department_id: "",
        program_id: "",
        semester: "",
        subject_ids: [],
      });
      await fetchFaculty();
    } catch (err: any) {
      const msg =
        err.response?.data?.errors?.detail ||
        err.response?.data?.errors?.email?.[0] ||
        err.response?.data?.detail ||
        "Failed to create faculty account.";
      toast.error(msg);
    } finally {
      setFacultySubmitting(false);
    }
  };

  // Helper for available subjects in faculty modal
  const modalAvailableSubjects = React.useMemo(() => {
    if (!facultyForm.department_id) return [];
    return subjects.filter((s) => {
      const matchesDept = String(s.department) === facultyForm.department_id || String(s.department_id) === facultyForm.department_id;
      const matchesProg = !facultyForm.program_id || String(s.program) === facultyForm.program_id || String(s.program_id) === facultyForm.program_id;
      const matchesSem = !facultyForm.semester || String(s.semester) === facultyForm.semester;
      return matchesDept && matchesProg && matchesSem;
    });
  }, [subjects, facultyForm.department_id, facultyForm.program_id, facultyForm.semester]);

  // Other active faculty list for transfer targets in offboarding
  const otherFaculty = React.useMemo(() => {
    return faculty.filter((f) => f.id !== offboardTargetUser?.id && f.is_active);
  }, [faculty, offboardTargetUser]);

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ── */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border/60 pb-5">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-500">
              <Award className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-2xl font-bold tracking-tight text-foreground">
                  Faculty Directory
                </h1>
                <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-blue-500/15 text-blue-600 dark:text-blue-400 border border-blue-500/25">
                  Institutional Roster
                </span>
              </div>
              <p className="text-xs sm:text-sm text-muted-foreground mt-1">
                Authoritative faculty directory, academic teaching assignments, credential lifecycle, and offboarding workflows.
              </p>
            </div>
          </div>
        </div>

        {/* Action Button */}
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setIsFacultyModalOpen(true)}
            className="px-4 py-2.5 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-2 shadow-sm cursor-pointer"
          >
            <UserPlus className="h-4 w-4" />
            <span>Add Faculty</span>
          </button>
        </div>
      </div>

      {/* ── Sub-Navigation Tabs ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border/60 pb-1">
        <div className="flex items-center gap-2">
          <Link
            href="/admin/users"
            className="px-3.5 py-1.5 text-xs font-medium rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted/60 transition-colors flex items-center gap-1.5"
          >
            <Users className="h-3.5 w-3.5" />
            <span>All Accounts</span>
          </Link>
          <span className="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-primary/15 text-primary border border-primary/20 flex items-center gap-1.5">
            <Award className="h-3.5 w-3.5 text-primary" />
            <span>Faculty Directory</span>
          </span>
          <Link
            href="/admin/students"
            className="px-3.5 py-1.5 text-xs font-medium rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted/60 transition-colors flex items-center gap-1.5"
          >
            <GraduationCap className="h-3.5 w-3.5" />
            <span>Students Roster</span>
          </Link>
        </div>
        <div className="text-xs text-muted-foreground">
          Total Faculty: <span className="font-semibold text-foreground">{faculty.length}</span>
        </div>
      </div>

      {/* ── Search & Filter Bar ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-12 gap-3 bg-card/60 backdrop-blur-md border border-border/70 p-3.5 rounded-2xl shadow-2xs">
        {/* Search */}
        <div className="md:col-span-4 relative">
          <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground/60 pointer-events-none" />
          <input
            type="text"
            placeholder="Search by faculty name, email, or internal ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-3.5 h-10 text-xs bg-background border border-border/70 rounded-xl text-foreground placeholder:text-muted-foreground/50 focus:outline-none focus:ring-2 focus:ring-primary/40"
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
            className="w-full h-10 px-3 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 cursor-pointer"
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
            className="w-full h-10 px-3 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 cursor-pointer"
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
            className="w-full h-10 px-3 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 cursor-pointer"
          >
            <option value="all">All Statuses</option>
            <option value="active">Active Only</option>
            <option value="inactive">Inactive / Offboarded</option>
          </select>
        </div>

        {/* Refresh */}
        <div className="md:col-span-1 flex items-center justify-end">
          <button
            type="button"
            onClick={fetchFaculty}
            title="Refresh Directory"
            className="h-10 w-full sm:w-10 rounded-xl border border-border/80 bg-background hover:bg-muted/60 text-foreground flex items-center justify-center transition-colors cursor-pointer"
          >
            <RefreshCw className={cn("h-4 w-4 text-muted-foreground", loading && "animate-spin")} />
          </button>
        </div>
      </div>

      {/* ── Faculty Table ── */}
      <div className="bg-card border border-border/70 rounded-2xl overflow-hidden shadow-2xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-muted/40 border-b border-border/60 text-muted-foreground uppercase text-[10px] tracking-wider font-semibold">
              <tr>
                <th className="py-3.5 px-4">Faculty Member</th>
                <th className="py-3.5 px-3">Internal ID</th>
                <th className="py-3.5 px-3">Department & Programs</th>
                <th className="py-3.5 px-3">Teaching Scope</th>
                <th className="py-3.5 px-3">Status</th>
                <th className="py-3.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/50">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-muted-foreground">
                    <div className="flex flex-col items-center gap-2">
                      <div className="h-6 w-6 rounded-full border-2 border-primary border-t-transparent animate-spin" />
                      <span>Loading faculty directory...</span>
                    </div>
                  </td>
                </tr>
              ) : faculty.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-muted-foreground">
                    <Award className="h-10 w-10 text-muted-foreground/40 mx-auto mb-2" />
                    <p className="font-semibold text-foreground text-sm">No faculty members found</p>
                    <p className="text-xs mt-1">Try adjusting your search criteria or filter options.</p>
                  </td>
                </tr>
              ) : (
                faculty.map((member) => {
                  const assignments = member.academic_scope?.assignments || [];
                  const activeAssignments = assignments.filter((a) => a.is_active !== false);
                  const assignmentCount = member.academic_scope?.assignments_count ?? activeAssignments.length;

                  // Unique departments and programs from assignments
                  const depts = Array.from(
                    new Set(assignments.map((a) => a.department).filter(Boolean))
                  );
                  const progs = Array.from(
                    new Set(assignments.map((a) => a.program).filter(Boolean))
                  );

                  return (
                    <tr
                      key={member.id}
                      onClick={() => handleViewDetails(member)}
                      className="hover:bg-muted/40 transition-colors group cursor-pointer"
                    >
                      {/* Name & Email */}
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-3">
                          <div className="h-8 w-8 rounded-full bg-blue-500/10 border border-blue-500/25 flex items-center justify-center font-bold text-xs text-blue-600 dark:text-blue-400 shrink-0">
                            {member.full_name?.charAt(0)?.toUpperCase() || "F"}
                          </div>
                          <div className="min-w-0">
                            <span className="font-semibold text-foreground block truncate group-hover:text-primary transition-colors">
                              {member.full_name}
                            </span>
                            <span className="text-muted-foreground text-[11px] block truncate">
                              {member.email}
                            </span>
                          </div>
                        </div>
                      </td>

                      {/* Internal ID */}
                      <td className="py-3.5 px-3">
                        {member.internal_id ? (
                          <span className="font-mono text-[11px] px-2 py-0.5 rounded-md bg-muted/60 border border-border text-foreground font-semibold">
                            {member.internal_id}
                          </span>
                        ) : (
                          <span className="text-muted-foreground/60 text-[11px] italic">None</span>
                        )}
                      </td>

                      {/* Department & Programs */}
                      <td className="py-3.5 px-3">
                        <div className="space-y-1">
                          {depts.length > 0 ? (
                            <div className="flex flex-wrap gap-1">
                              {depts.map((d) => (
                                <span
                                  key={d}
                                  className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-muted border border-border/80 text-foreground"
                                >
                                  {d}
                                </span>
                              ))}
                            </div>
                          ) : member.department ? (
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-muted border border-border/80 text-foreground">
                              {member.department}
                            </span>
                          ) : (
                            <span className="text-muted-foreground/60 text-[11px] italic">Unassigned</span>
                          )}

                          {progs.length > 0 && (
                            <div className="text-[10px] text-muted-foreground truncate max-w-[180px]">
                              {progs.join(", ")}
                            </div>
                          )}
                        </div>
                      </td>

                      {/* Teaching Assignments */}
                      <td className="py-3.5 px-3">
                        <div className="flex flex-wrap items-center gap-1.5 max-w-[240px]">
                          {activeAssignments.slice(0, 3).map((a) => (
                            <span
                              key={a.id}
                              title={`${a.subject_name || a.subject} (${a.department || ""})`}
                              className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20"
                            >
                              {a.subject}
                            </span>
                          ))}
                          {assignmentCount > 3 && (
                            <span className="text-[10px] text-muted-foreground font-semibold">
                              +{assignmentCount - 3} more
                            </span>
                          )}
                          {assignmentCount === 0 && (
                            <span className="text-muted-foreground/60 text-[11px] italic">No active subjects</span>
                          )}
                        </div>
                      </td>

                      {/* Account Status Badge */}
                      <td className="py-3.5 px-3">
                        {member.is_active ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/25">
                            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" />
                            ACTIVE
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/25">
                            <span className="h-1.5 w-1.5 rounded-full bg-rose-500" />
                            INACTIVE
                          </span>
                        )}
                      </td>

                      {/* Actions */}
                      <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                        <ActionMenu
                          ariaLabel={`Actions for ${member.full_name}`}
                          items={[
                            {
                              id: "view",
                              label: "View Faculty Details",
                              icon: Eye,
                              onClick: () => handleViewDetails(member),
                            },
                            {
                              id: "reset",
                              label: "Force Password Reset",
                              icon: KeyRound,
                              onClick: () => handleForcePasswordReset(member, { stopPropagation: () => {} } as React.MouseEvent),
                              disabled: actionLoadingId === member.id,
                            },
                            {
                              id: "toggle-active",
                              label: member.is_active ? "Deactivate Account" : "Activate Account",
                              icon: member.is_active ? Ban : CheckCircle2,
                              onClick: () => handleToggleActive(member, { stopPropagation: () => {} } as React.MouseEvent),
                              disabled: actionLoadingId === member.id || member.id === currentUser?.id,
                              separatorBefore: true,
                              destructive: member.is_active,
                            },
                            {
                              id: "offboard",
                              label: "Offboard Faculty",
                              icon: UserX,
                              onClick: () => handleOpenOffboardModal(member, { stopPropagation: () => {} } as React.MouseEvent),
                              disabled: !member.is_active || member.id === currentUser?.id,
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
      </div>

      {/* ── Faculty Detail Drawer / Modal ── */}
      {isDetailDrawerOpen && selectedFaculty && (
        <div
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 sm:p-6"
          onClick={() => setIsDetailDrawerOpen(false)}
        >
          <div
            className="bg-card border border-border/80 rounded-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto shadow-2xl flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Drawer Header */}
            <div className="flex items-center justify-between p-5 border-b border-border/70 sticky top-0 bg-card/95 backdrop-blur-sm z-10">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-full bg-blue-500/10 border border-blue-500/25 flex items-center justify-center font-bold text-base text-blue-600 dark:text-blue-400">
                  {selectedFaculty.full_name?.charAt(0)?.toUpperCase() || "F"}
                </div>
                <div>
                  <h3 className="font-bold text-base text-foreground leading-tight">
                    {selectedFaculty.full_name}
                  </h3>
                  <p className="text-xs text-muted-foreground">{selectedFaculty.email}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setIsDetailDrawerOpen(false)}
                className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Drawer Body */}
            <div className="p-6 space-y-6">
              {/* Account Overview Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-muted/30 p-4 rounded-xl border border-border/60">
                <div>
                  <span className="text-[10px] uppercase font-bold text-muted-foreground tracking-wider block">
                    Account Status
                  </span>
                  <div className="mt-1">
                    {selectedFaculty.is_active ? (
                      <span className="inline-flex items-center gap-1 text-xs font-bold text-emerald-600 dark:text-emerald-400">
                        <CheckCircle2 className="h-3.5 w-3.5" /> ACTIVE
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs font-bold text-rose-600 dark:text-rose-400">
                        <Ban className="h-3.5 w-3.5" /> INACTIVE
                      </span>
                    )}
                  </div>
                </div>

                <div>
                  <span className="text-[10px] uppercase font-bold text-muted-foreground tracking-wider block">
                    Internal Faculty ID
                  </span>
                  <span className="font-mono text-xs font-bold text-foreground mt-1 block">
                    {selectedFaculty.internal_id || "None"}
                  </span>
                </div>

                <div>
                  <span className="text-[10px] uppercase font-bold text-muted-foreground tracking-wider block">
                    Role
                  </span>
                  <span className="text-xs font-bold text-blue-600 dark:text-blue-400 uppercase mt-1 block">
                    {selectedFaculty.role}
                  </span>
                </div>

                <div>
                  <span className="text-[10px] uppercase font-bold text-muted-foreground tracking-wider block">
                    Password State
                  </span>
                  <span className="text-xs font-medium text-foreground mt-1 block">
                    {selectedFaculty.must_change_password ? "Reset Pending" : "Normal"}
                  </span>
                </div>
              </div>

              {/* Timestamp Meta */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs text-muted-foreground bg-muted/20 p-3 rounded-lg border border-border/40">
                <div className="flex items-center gap-2">
                  <Calendar className="h-3.5 w-3.5 text-muted-foreground/70" />
                  <span>Joined: {selectedFaculty.date_joined ? new Date(selectedFaculty.date_joined).toLocaleDateString() : "Unknown"}</span>
                </div>
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-3.5 w-3.5 text-muted-foreground/70" />
                  <span>Last Login: {selectedFaculty.last_login ? new Date(selectedFaculty.last_login).toLocaleString() : "Never"}</span>
                </div>
              </div>

              {/* Academic Assignments Section */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                    <BookOpen className="h-3.5 w-3.5 text-primary" />
                    <span>Authoritative Academic Assignments</span>
                  </h4>
                  <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-primary/10 text-primary border border-primary/20">
                    {selectedFaculty.academic_scope?.assignments?.length ?? 0} Subject(s) Assigned
                  </span>
                </div>

                {(!selectedFaculty.academic_scope?.assignments || selectedFaculty.academic_scope.assignments.length === 0) ? (
                  <div className="p-6 text-center border border-dashed border-border rounded-xl text-muted-foreground text-xs">
                    <p>No academic subject assignments currently active for this faculty member.</p>
                  </div>
                ) : (
                  <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                    {selectedFaculty.academic_scope.assignments.map((assignment) => (
                      <div
                        key={assignment.id}
                        className="p-3 rounded-xl border border-border/70 bg-card hover:bg-muted/30 transition flex items-center justify-between text-xs"
                      >
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-bold text-primary">
                              {assignment.subject}
                            </span>
                            <span className="font-semibold text-foreground">
                              {assignment.subject_name}
                            </span>
                          </div>
                          <div className="flex items-center gap-2 text-muted-foreground text-[11px]">
                            <span>Dept: {assignment.department || assignment.department_name}</span>
                            {assignment.program && <span>• Program: {assignment.program}</span>}
                            {assignment.semester && <span>• Sem {assignment.semester}</span>}
                            {assignment.section && <span>• Sec {assignment.section}</span>}
                          </div>
                        </div>

                        <div className="text-right">
                          <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-muted text-muted-foreground border border-border">
                            {assignment.academic_year || "2026-27"}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Quick Actions inside Drawer */}
              <div className="border-t border-border pt-4">
                <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground mb-3">
                  Account Lifecycle Actions
                </h4>
                <div className="flex flex-wrap gap-2.5">
                  <button
                    type="button"
                    onClick={(e) => handleToggleActive(selectedFaculty, e)}
                    className={cn(
                      "px-3.5 py-2 text-xs font-semibold rounded-xl border transition flex items-center gap-1.5 cursor-pointer",
                      selectedFaculty.is_active
                        ? "bg-rose-500/10 text-rose-600 hover:bg-rose-500/20 border-rose-500/25"
                        : "bg-emerald-500/10 text-emerald-600 hover:bg-emerald-500/20 border-emerald-500/25"
                    )}
                  >
                    {selectedFaculty.is_active ? <Ban className="h-3.5 w-3.5" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                    <span>{selectedFaculty.is_active ? "Deactivate Account" : "Activate Account"}</span>
                  </button>

                  <button
                    type="button"
                    onClick={(e) => handleForcePasswordReset(selectedFaculty, e)}
                    className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-amber-500/10 hover:bg-amber-500/20 text-amber-600 dark:text-amber-400 border border-amber-500/25 transition flex items-center gap-1.5 cursor-pointer"
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    <span>Force Password Reset</span>
                  </button>

                  {selectedFaculty.is_active && (
                    <button
                      type="button"
                      onClick={(e) => handleOpenOffboardModal(selectedFaculty, e)}
                      className="px-3.5 py-2 text-xs font-semibold rounded-xl bg-rose-600 hover:bg-rose-700 text-white transition flex items-center gap-1.5 cursor-pointer shadow-sm ml-auto"
                    >
                      <UserX className="h-3.5 w-3.5" />
                      <span>Initiate Faculty Offboarding</span>
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Provision Faculty Modal ── */}
      {isFacultyModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => !facultySubmitting && setIsFacultyModalOpen(false)}
        >
          <div
            className="bg-card border border-border/80 rounded-2xl w-full max-w-lg shadow-2xl p-6"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-border/60 pb-3 mb-4">
              <div className="flex items-center gap-2">
                <div className="p-1.5 rounded-lg bg-primary/10 text-primary">
                  <UserPlus className="h-4 w-4" />
                </div>
                <h3 className="font-bold text-base text-foreground">Provision Faculty Account</h3>
              </div>
              <button
                type="button"
                onClick={() => setIsFacultyModalOpen(false)}
                className="p-1 text-muted-foreground hover:text-foreground rounded-md transition"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleFacultySubmit} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-foreground block mb-1">
                  Full Name <span className="text-rose-500">*</span>
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Dr. Jane Smith"
                  value={facultyForm.full_name}
                  onChange={(e) => setFacultyForm({ ...facultyForm, full_name: e.target.value })}
                  className="w-full px-3 py-2 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40"
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-foreground block mb-1">
                  University Email <span className="text-rose-500">*</span>
                </label>
                <input
                  type="email"
                  required
                  placeholder="e.g. jsmith@university.edu"
                  value={facultyForm.email}
                  onChange={(e) => setFacultyForm({ ...facultyForm, email: e.target.value })}
                  className="w-full px-3 py-2 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-foreground block mb-1">
                    Department <span className="text-rose-500">*</span>
                  </label>
                  <select
                    required
                    value={facultyForm.department_id}
                    onChange={(e) =>
                      setFacultyForm({
                        ...facultyForm,
                        department_id: e.target.value,
                        program_id: "",
                        subject_ids: [],
                      })
                    }
                    className="w-full px-3 py-2 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 cursor-pointer"
                  >
                    <option value="">Select Department</option>
                    {(Array.isArray(departments) ? departments : []).map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.code} — {d.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="text-xs font-semibold text-foreground block mb-1">
                    Program / Branch
                  </label>
                  <select
                    value={facultyForm.program_id}
                    onChange={(e) =>
                      setFacultyForm({
                        ...facultyForm,
                        program_id: e.target.value,
                        subject_ids: [],
                      })
                    }
                    className="w-full px-3 py-2 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 cursor-pointer"
                  >
                    <option value="">Optional / All</option>
                    {(Array.isArray(programs) ? programs : [])
                      .filter((p) => !facultyForm.department_id || String(p.department) === facultyForm.department_id || String(p.department_id) === facultyForm.department_id)
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.code} — {p.name}
                        </option>
                      ))}
                  </select>
                </div>
              </div>

              {/* Subject Multi-select */}
              {facultyForm.department_id && (
                <div>
                  <label className="text-xs font-semibold text-foreground block mb-1">
                    Assign Teaching Subjects
                  </label>
                  <div className="max-h-36 overflow-y-auto border border-border/70 rounded-xl p-2 bg-background space-y-1">
                    {modalAvailableSubjects.length === 0 ? (
                      <p className="text-muted-foreground text-xs p-2">No subjects found for this selection.</p>
                    ) : (
                      modalAvailableSubjects.map((s) => {
                        const isSelected = facultyForm.subject_ids.includes(s.id);
                        return (
                          <div
                            key={s.id}
                            onClick={() => {
                              const newIds = isSelected
                                ? facultyForm.subject_ids.filter((id) => id !== s.id)
                                : [...facultyForm.subject_ids, s.id];
                              setFacultyForm({ ...facultyForm, subject_ids: newIds });
                            }}
                            className={cn(
                              "flex items-center justify-between p-1.5 rounded-lg text-xs cursor-pointer transition",
                              isSelected
                                ? "bg-primary/10 text-primary font-semibold border border-primary/20"
                                : "hover:bg-muted text-foreground"
                            )}
                          >
                            <span>{s.code} — {s.name}</span>
                            {isSelected && <Check className="h-3.5 w-3.5 text-primary" />}
                          </div>
                        );
                      })
                    )}
                  </div>
                  <span className="text-[11px] text-muted-foreground mt-1 block">
                    {facultyForm.subject_ids.length} subject(s) selected for initial assignment.
                  </span>
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
                <button
                  type="button"
                  onClick={() => setIsFacultyModalOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-xl border border-border text-foreground hover:bg-muted transition cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={facultySubmitting}
                  className="px-4 py-2 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition flex items-center gap-1.5 cursor-pointer shadow-sm"
                >
                  {facultySubmitting ? "Provisioning..." : "Provision Faculty"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── Created Credentials Presentation Modal ── */}
      {createdCredentials && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-card border border-border/80 rounded-2xl w-full max-w-md shadow-2xl p-6 space-y-4">
            <div className="flex items-center gap-2 text-emerald-500">
              <CheckCircle2 className="h-6 w-6" />
              <h3 className="font-bold text-lg text-foreground">Faculty Account Provisioned</h3>
            </div>
            <p className="text-xs text-muted-foreground">
              A temporary password has been generated. Please provide these credentials to the faculty member. They will be forced to set a permanent password upon first login.
            </p>

            <div className="space-y-2 bg-muted/40 p-3.5 rounded-xl border border-border/60 text-xs font-mono">
              <div>
                <span className="text-muted-foreground block text-[10px] uppercase font-bold">Faculty Name</span>
                <span className="text-foreground font-semibold">{createdCredentials.user_name}</span>
              </div>
              <div>
                <span className="text-muted-foreground block text-[10px] uppercase font-bold">Email Login</span>
                <span className="text-foreground">{createdCredentials.email}</span>
              </div>
              <div>
                <span className="text-muted-foreground block text-[10px] uppercase font-bold">Internal Faculty ID</span>
                <span className="text-primary font-bold">{createdCredentials.internal_id}</span>
              </div>
              <div>
                <span className="text-muted-foreground block text-[10px] uppercase font-bold">Temporary Password</span>
                <div className="flex items-center justify-between mt-0.5">
                  <span className="text-emerald-500 font-bold tracking-wider">
                    {createdCredentials.temporary_password}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleCopy(createdCredentials.temporary_password || "")}
                    className="p-1 text-muted-foreground hover:text-foreground transition cursor-pointer"
                    title="Copy Temporary Password"
                  >
                    {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
                  </button>
                </div>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setCreatedCredentials(null)}
              className="w-full py-2.5 text-xs font-semibold bg-primary text-primary-foreground rounded-xl hover:bg-primary/90 transition cursor-pointer shadow-sm"
            >
              Done & Close
            </button>
          </div>
        </div>
      )}

      {/* ── Force Reset Result Modal ── */}
      {resetResult && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-card border border-border/80 rounded-2xl w-full max-w-md shadow-2xl p-6 space-y-4">
            <div className="flex items-center gap-2 text-amber-500">
              <KeyRound className="h-6 w-6" />
              <h3 className="font-bold text-lg text-foreground">Temporary Password Issued</h3>
            </div>
            <p className="text-xs text-muted-foreground">
              A temporary password was generated for <strong>{resetResult.email}</strong>. The faculty member must change it on their next login.
            </p>

            <div className="p-3 bg-muted/40 rounded-xl border border-border/60 flex items-center justify-between font-mono text-sm">
              <span className="text-amber-500 font-bold">{resetResult.temporary_password}</span>
              <button
                type="button"
                onClick={() => handleCopy(resetResult.temporary_password || "")}
                className="p-1.5 text-muted-foreground hover:text-foreground rounded-md transition cursor-pointer"
                title="Copy Password"
              >
                {copied ? <Check className="h-4 w-4 text-emerald-500" /> : <Copy className="h-4 w-4" />}
              </button>
            </div>

            <button
              type="button"
              onClick={() => setResetResult(null)}
              className="w-full py-2.5 text-xs font-semibold bg-primary text-primary-foreground rounded-xl hover:bg-primary/90 transition cursor-pointer shadow-sm"
            >
              Close
            </button>
          </div>
        </div>
      )}

      {/* ── Faculty Offboard Impact & Execution Modal ── */}
      {isOffboardModalOpen && offboardTargetUser && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-card border border-border/80 rounded-2xl w-full max-w-2xl max-h-[90vh] overflow-y-auto shadow-2xl p-6 space-y-5">
            <div className="flex items-center justify-between border-b border-border/60 pb-3">
              <div className="flex items-center gap-2 text-rose-500">
                <UserX className="h-5 w-5" />
                <h3 className="font-bold text-base text-foreground">
                  Faculty Offboarding — Impact & Transfer
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setIsOffboardModalOpen(false)}
                className="p-1 text-muted-foreground hover:text-foreground rounded-md transition"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {offboardLoading ? (
              <div className="py-12 text-center text-muted-foreground flex flex-col items-center gap-2">
                <div className="h-6 w-6 rounded-full border-2 border-primary border-t-transparent animate-spin" />
                <span className="text-xs">Analyzing faculty dependencies & authored papers...</span>
              </div>
            ) : (
              <form onSubmit={handleOffboardSubmit} className="space-y-4">
                {/* Target Faculty Banner */}
                <div className="p-3 bg-muted/40 rounded-xl border border-border/60 text-xs">
                  <div className="font-bold text-foreground">
                    {offboardTargetUser.full_name} ({offboardTargetUser.email})
                  </div>
                  <div className="text-muted-foreground mt-0.5">
                    Internal ID: {offboardTargetUser.internal_id || "None"} • Role: Faculty
                  </div>
                </div>

                {/* Warnings */}
                {offboardImpact?.warnings?.length > 0 && (
                  <div className="p-3 bg-amber-500/10 border border-amber-500/25 rounded-xl space-y-1">
                    <div className="flex items-center gap-1.5 text-amber-600 dark:text-amber-400 font-bold text-xs">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      <span>Operational Notices</span>
                    </div>
                    {offboardImpact.warnings.map((w: string, idx: number) => (
                      <p key={idx} className="text-xs text-amber-700 dark:text-amber-300">
                        • {w}
                      </p>
                    ))}
                  </div>
                )}

                {/* Authored Question Papers Breakdown */}
                {offboardImpact?.papers?.by_subject?.length > 0 && (
                  <div className="space-y-2">
                    <label className="text-xs font-bold text-foreground uppercase tracking-wider block">
                      Transfer Authored Question Papers ({offboardImpact.papers.total} total)
                    </label>
                    <div className="space-y-2 max-h-48 overflow-y-auto">
                      {offboardImpact.papers.by_subject.map((grp: any) => (
                        <div
                          key={grp.subject_id}
                          className="p-3 rounded-xl border border-border/70 bg-background space-y-2 text-xs"
                        >
                          <div className="flex items-center justify-between font-semibold">
                            <span>{grp.subject_code} — {grp.subject_name}</span>
                            <span className="text-muted-foreground font-normal">
                              {grp.papers.length} paper(s)
                            </span>
                          </div>
                          <div>
                            <select
                              value={paperTransfers[grp.subject_id] ?? ""}
                              onChange={(e) =>
                                setPaperTransfers({
                                  ...paperTransfers,
                                  [grp.subject_id]: e.target.value === "" ? "" : Number(e.target.value),
                                })
                              }
                              className="w-full px-2.5 py-1.5 text-xs bg-muted/40 border border-border rounded-lg text-foreground cursor-pointer"
                            >
                              <option value="">Keep archived under original author</option>
                              {otherFaculty.map((f) => (
                                <option key={f.id} value={f.id}>
                                  Transfer to: {f.full_name} ({f.email})
                                </option>
                              ))}
                            </select>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Mandatory Offboarding Reason */}
                <div>
                  <label className="text-xs font-bold text-foreground block mb-1">
                    Offboarding Reason / Institutional Record <span className="text-rose-500">*</span>
                  </label>
                  <textarea
                    required
                    rows={3}
                    placeholder="Document why this faculty member is being offboarded (e.g., contract end, department reassignment, resignation)..."
                    value={offboardReason}
                    onChange={(e) => setOffboardReason(e.target.value)}
                    className="w-full px-3 py-2 text-xs bg-background border border-border/70 rounded-xl text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 resize-none"
                  />
                </div>

                <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-border">
                  <button
                    type="button"
                    onClick={() => setIsOffboardModalOpen(false)}
                    className="px-4 py-2 text-xs font-semibold rounded-xl border border-border text-foreground hover:bg-muted transition cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={offboardSubmitting}
                    className="px-4 py-2 text-xs font-semibold rounded-xl bg-rose-600 hover:bg-rose-700 text-white transition flex items-center gap-1.5 cursor-pointer shadow-sm"
                  >
                    {offboardSubmitting ? "Executing Offboarding..." : "Confirm & Execute Offboarding"}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}

      {/* ── React Confirm Modal ── */}
      <ConfirmModal state={confirmModal} onClose={() => setConfirmModal(null)} />
    </div>
  );
}
