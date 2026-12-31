"use client";

import React, { useEffect, useState, useMemo, Suspense } from "react";
import { useRouter, useSearchParams, usePathname } from "next/navigation";
import { academicApi, usersApi } from "@/lib/api";
import toast from "react-hot-toast";
import ConfirmModal, { type ConfirmModalState } from "@/components/ConfirmModal";
import {
  GraduationCap, Plus, Search, Building2, GitBranch,
  BookOpen, UserCheck, Users, Trash2, CheckCircle2,
  ArrowLeft, Edit3, ChevronRight, X, Sparkles, Layers,
  Calendar, Award, AlertTriangle
} from "lucide-react";

interface Department {
  id: number;
  code: string;
  name: string;
  description?: string;
  is_active: boolean;
  program_count?: number;
  subject_count?: number;
}

interface Program {
  id: number;
  department: number;
  department_name?: string;
  department_code?: string;
  code: string;
  university_enrollment_program_code?: string;
  name: string;
  degree_type: string;
  total_semesters: number;
  is_active: boolean;
}

interface Subject {
  id: number;
  department: number;
  department_name?: string;
  department_code?: string;
  program?: number;
  program_name?: string;
  program_code?: string;
  code: string;
  name: string;
  semester: number;
  credits: number;
  description?: string;
  is_active: boolean;
}

interface FacultyAssignment {
  id: number;
  faculty: number;
  faculty_name?: string;
  faculty_email?: string;
  department: number;
  department_name?: string;
  department_code?: string;
  program?: number;
  program_name?: string;
  program_code?: string;
  subject: number;
  subject_name?: string;
  subject_code?: string;
  semester?: number;
  section?: string;
  academic_year: string;
  is_active: boolean;
}

interface StudentEnrollment {
  id: number;
  student: number;
  student_name?: string;
  student_email?: string;
  department: number;
  department_name?: string;
  department_code?: string;
  program: number;
  program_name?: string;
  program_code?: string;
  current_semester: number;
  section: string;
  roll_number: string;
  academic_year: string;
  is_active: boolean;
}

function AcademicHierarchyContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  // Data states
  const [departments, setDepartments] = useState<Department[]>([]);
  const [programs, setPrograms] = useState<Program[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [facultyAssignments, setFacultyAssignments] = useState<FacultyAssignment[]>([]);
  const [studentEnrollments, setStudentEnrollments] = useState<StudentEnrollment[]>([]);
  const [allUsers, setAllUsers] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");

  // Sub-tabs at specific levels
  const [deptTab, setDeptTab] = useState<"programs" | "subjects" | "faculty" | "students">("programs");
  const [programTab, setProgramTab] = useState<"semesters" | "subjects" | "faculty" | "students">("semesters");
  const [semesterTab, setSemesterTab] = useState<"subjects" | "faculty" | "students">("subjects");

  // Confirm dialog (replaces window.confirm)
  const [confirmModal, setConfirmModal] = useState<ConfirmModalState | null>(null);

  // Creation Modals
  const [showDeptModal, setShowDeptModal] = useState(false);
  const [showProgModal, setShowProgModal] = useState(false);
  const [showSubjModal, setShowSubjModal] = useState(false);
  const [showFacultyModal, setShowFacultyModal] = useState(false);
  const [showStudentModal, setShowStudentModal] = useState(false);

  // Edit Modals
  const [editDeptModal, setEditDeptModal] = useState<Department | null>(null);
  const [editProgModal, setEditProgModal] = useState<Program | null>(null);
  const [editSubjModal, setEditSubjModal] = useState<Subject | null>(null);

  // Creation Forms
  const [deptForm, setDeptForm] = useState({ code: "", name: "" });
  const [progForm, setProgForm] = useState({
    department: 0,
    code: "",
    university_enrollment_program_code: "",
    name: "",
    degree_type: "B.Tech",
    total_semesters: 8,
  });
  const [subjForm, setSubjForm] = useState({ department: 0, program: 0, code: "", name: "", semester: 1, credits: 4 });
  const [facForm, setFacForm] = useState({ faculty: 0, department: 0, program: 0, subject: 0, semester: 1, section: "A", academic_year: "2026-27" });
  const [studForm, setStudForm] = useState({ student: 0, department: 0, program: 0, current_semester: 1, section: "A", roll_number: "", academic_year: "2026-27" });

  // Load all academic data
  const loadAll = async () => {
    try {
      setLoading(true);
      const [deptRes, progRes, subjRes, facRes, studRes] = await Promise.all([
        academicApi.departments(),
        academicApi.programs(),
        academicApi.subjects(),
        academicApi.facultyAssignments(),
        academicApi.studentEnrollments(),
      ]);

      const deptList: Department[] = deptRes.data.data || deptRes.data.results || (Array.isArray(deptRes.data) ? deptRes.data : []);
      const progList: Program[] = progRes.data.data || progRes.data.results || (Array.isArray(progRes.data) ? progRes.data : []);
      const subjList: Subject[] = subjRes.data.data || subjRes.data.results || (Array.isArray(subjRes.data) ? subjRes.data : []);
      const facList: FacultyAssignment[] = facRes.data.data || facRes.data.results || (Array.isArray(facRes.data) ? facRes.data : []);
      const studList: StudentEnrollment[] = studRes.data.data || studRes.data.results || (Array.isArray(studRes.data) ? studRes.data : []);

      setDepartments(deptList);
      setPrograms(progList);
      setSubjects(subjList);
      setFacultyAssignments(facList);
      setStudentEnrollments(studList);

      try {
        // Use the dedicated /auth/faculty/ endpoint — it returns ALL faculty in
        // a single unpaginated response. The generic /auth/users/ list is
        // capped at PAGE_SIZE (50) so it silently drops faculty when total
        // users exceed that limit.
        const facUsersRes = await usersApi.facultyList();
        const facUsers = facUsersRes.data.data || facUsersRes.data.results || (Array.isArray(facUsersRes.data) ? facUsersRes.data : []);
        setAllUsers(facUsers);
      } catch {}
    } catch (err: any) {
      toast.error(err.response?.data?.errors?.detail || "Failed to load academic data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  // Hierarchy Navigation Resolution from Query Parameters
  const deptParam = searchParams.get("dept");
  const progParam = searchParams.get("program");
  const semParam = searchParams.get("sem");
  const subjParam = searchParams.get("subject");

  const currentDepartment = useMemo(() => {
    if (!deptParam) return null;
    return departments.find((d) => d.id === Number(deptParam)) || null;
  }, [deptParam, departments]);

  const currentProgram = useMemo(() => {
    if (!progParam) return null;
    return programs.find((p) => p.id === Number(progParam)) || null;
  }, [progParam, programs]);

  const currentSemester = useMemo(() => {
    if (!semParam) return null;
    const num = Number(semParam);
    return isNaN(num) ? null : num;
  }, [semParam]);

  const currentSubject = useMemo(() => {
    if (!subjParam) return null;
    return subjects.find((s) => s.id === Number(subjParam)) || null;
  }, [subjParam, subjects]);

  // Tampering / Invalid URL Relationship Detection
  const urlMismatchError = useMemo(() => {
    if (loading) return null;
    if (deptParam && !currentDepartment) {
      return `Department ID "${deptParam}" was not found or has been removed.`;
    }
    if (progParam) {
      if (!currentProgram) {
        return `Program ID "${progParam}" was not found or has been removed.`;
      }
      if (currentDepartment && currentProgram.department !== currentDepartment.id) {
        return `Relationship Mismatch: Program "${currentProgram.name}" (${currentProgram.code}) belongs to Department ID ${currentProgram.department}, not ${currentDepartment.name} (${currentDepartment.code}).`;
      }
    }
    if (semParam) {
      const num = Number(semParam);
      if (isNaN(num) || num < 1 || (currentProgram && num > currentProgram.total_semesters)) {
        return `Invalid Semester: Semester "${semParam}" is outside the valid range (1 - ${currentProgram?.total_semesters || 8}) for ${currentProgram?.name || "this program"}.`;
      }
    }
    if (subjParam) {
      if (!currentSubject) {
        return `Subject ID "${subjParam}" was not found or has been removed.`;
      }
      if (currentDepartment && currentSubject.department !== currentDepartment.id) {
        return `Relationship Mismatch: Subject "${currentSubject.name}" (${currentSubject.code}) belongs to Department ID ${currentSubject.department}, not ${currentDepartment.name} (${currentDepartment.code}).`;
      }
      if (currentProgram && currentSubject.program && currentSubject.program !== currentProgram.id) {
        return `Relationship Mismatch: Subject "${currentSubject.name}" (${currentSubject.code}) is bound to another program, not ${currentProgram.name} (${currentProgram.code}).`;
      }
      if (currentSemester && currentSubject.semester !== currentSemester) {
        return `Relationship Mismatch: Subject "${currentSubject.name}" (${currentSubject.code}) belongs to Semester ${currentSubject.semester}, not Semester ${currentSemester}.`;
      }
    }
    return null;
  }, [loading, deptParam, progParam, semParam, subjParam, currentDepartment, currentProgram, currentSemester, currentSubject]);

  // Navigation Helper
  const navigateTo = (params: { dept?: number | null; program?: number | null; sem?: number | null; subject?: number | null }) => {
    const q = new URLSearchParams();
    if (params.dept) q.set("dept", String(params.dept));
    if (params.program) q.set("program", String(params.program));
    if (params.sem) q.set("sem", String(params.sem));
    if (params.subject) q.set("subject", String(params.subject));
    const qs = q.toString();
    router.push(qs ? `${pathname}?${qs}` : pathname);
    setSearch("");
  };

  // Scoped Data
  const deptPrograms = useMemo(() => {
    if (!currentDepartment) return [];
    return programs.filter((p) => p.department === currentDepartment.id);
  }, [programs, currentDepartment]);

  const deptSubjects = useMemo(() => {
    if (!currentDepartment) return [];
    return subjects.filter((s) => s.department === currentDepartment.id);
  }, [subjects, currentDepartment]);

  const deptFaculty = useMemo(() => {
    if (!currentDepartment) return [];
    return facultyAssignments.filter((f) => f.department === currentDepartment.id);
  }, [facultyAssignments, currentDepartment]);

  const deptStudents = useMemo(() => {
    if (!currentDepartment) return [];
    return studentEnrollments.filter((e) => e.department === currentDepartment.id);
  }, [studentEnrollments, currentDepartment]);

  // Program-scoped Data
  const progSubjects = useMemo(() => {
    if (!currentProgram) return [];
    return deptSubjects.filter((s) => s.program === currentProgram.id || !s.program);
  }, [deptSubjects, currentProgram]);

  const progFaculty = useMemo(() => {
    if (!currentProgram) return [];
    return deptFaculty.filter((f) => f.program === currentProgram.id || !f.program);
  }, [deptFaculty, currentProgram]);

  const progStudents = useMemo(() => {
    if (!currentProgram) return [];
    return deptStudents.filter((e) => e.program === currentProgram.id);
  }, [deptStudents, currentProgram]);

  // Semester-scoped Data
  const semSubjects = useMemo(() => {
    if (!currentSemester) return [];
    return progSubjects.filter((s) => s.semester === currentSemester);
  }, [progSubjects, currentSemester]);

  const semFaculty = useMemo(() => {
    if (!currentSemester) return [];
    return progFaculty.filter((f) => {
      if (f.semester === currentSemester) return true;
      const subj = subjects.find((s) => s.id === f.subject);
      return subj?.semester === currentSemester;
    });
  }, [progFaculty, subjects, currentSemester]);

  const semStudents = useMemo(() => {
    if (!currentSemester) return [];
    return progStudents.filter((e) => e.current_semester === currentSemester);
  }, [progStudents, currentSemester]);

  // Subject-scoped Data
  const subjectFaculty = useMemo(() => {
    if (!currentSubject) return [];
    return facultyAssignments.filter((f) => f.subject === currentSubject.id);
  }, [facultyAssignments, currentSubject]);

  const subjectStudents = useMemo(() => {
    if (!currentSubject) return [];
    return studentEnrollments.filter((e) => {
      if (e.department !== currentSubject.department) return false;
      if (currentSubject.program && e.program !== currentSubject.program) return false;
      return e.current_semester === currentSubject.semester;
    });
  }, [studentEnrollments, currentSubject]);

  // Map for fast faculty lookup by subject ID
  const facultyBySubjectId = useMemo(() => {
    const map: Record<number, FacultyAssignment[]> = {};
    facultyAssignments.forEach((fa) => {
      if (!map[fa.subject]) map[fa.subject] = [];
      map[fa.subject].push(fa);
    });
    return map;
  }, [facultyAssignments]);

  const facultyUsers = useMemo(() => {
    return allUsers.filter((u) => u.role === "faculty" || u.role === "admin");
  }, [allUsers]);

  const studentUsers = useMemo(() => {
    return allUsers.filter((u) => u.role === "student");
  }, [allUsers]);

  // Contextual Modal Openers (Auto-inherits context)
  const openContextualAddProgram = () => {
    setProgForm({
      department: currentDepartment ? currentDepartment.id : 0,
      code: "",
      university_enrollment_program_code: "",
      name: "",
      degree_type: "B.Tech",
      total_semesters: 8,
    });
    setShowProgModal(true);
  };

  const openContextualAddSubject = () => {
    setSubjForm({
      department: currentDepartment ? currentDepartment.id : 0,
      program: currentProgram ? currentProgram.id : 0,
      code: "",
      name: "",
      semester: currentSemester || 1,
      credits: 4,
    });
    setShowSubjModal(true);
  };

  const openContextualAssignFaculty = (presetSubjectId?: number) => {
    setFacForm({
      faculty: 0,
      department: currentDepartment ? currentDepartment.id : 0,
      program: currentProgram ? currentProgram.id : 0,
      subject: presetSubjectId || (currentSubject ? currentSubject.id : 0),
      semester: currentSemester || (currentSubject ? currentSubject.semester : 1),
      section: "A",
      academic_year: "2026-27",
    });
    setShowFacultyModal(true);
  };

  const openContextualEnrollStudent = () => {
    setStudForm({
      student: 0,
      department: currentDepartment ? currentDepartment.id : 0,
      program: currentProgram ? currentProgram.id : 0,
      current_semester: currentSemester || 1,
      section: "A",
      roll_number: "",
      academic_year: "2026-27",
    });
    setShowStudentModal(true);
  };

  // Helper to extract clear, readable error messages from DRF API responses
  const formatApiError = (err: any, fallback: string): string => {
    const data = err?.response?.data;
    if (!data) return err?.message || fallback;
    if (typeof data === "string") return data;
    if (typeof data.errors === "string") return data.errors;
    if (data.errors && typeof data.errors === "object") {
      if (data.errors.detail) return String(data.errors.detail);
      const firstKey = Object.keys(data.errors)[0];
      if (firstKey) {
        const val = data.errors[firstKey];
        const msg = Array.isArray(val) ? val.join(" ") : String(val);
        return `${firstKey.charAt(0).toUpperCase() + firstKey.slice(1)}: ${msg}`;
      }
    }
    if (data.detail) return String(data.detail);
    if (typeof data === "object") {
      const firstKey = Object.keys(data)[0];
      if (firstKey && firstKey !== "success") {
        const val = data[firstKey];
        const msg = Array.isArray(val) ? val.join(" ") : String(val);
        return `${firstKey.charAt(0).toUpperCase() + firstKey.slice(1)}: ${msg}`;
      }
    }
    return fallback;
  };

  // Creation Submit Handlers
  const handleCreateDept = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await academicApi.createDepartment({
        code: deptForm.code.trim(),
        name: deptForm.name.trim(),
      });
      toast.success("Department created successfully");
      setShowDeptModal(false);
      setDeptForm({ code: "", name: "" });
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error creating department"));
    }
  };

  const handleCreateProgram = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await academicApi.createProgram({
        ...progForm,
        code: progForm.code.trim().toUpperCase(),
        university_enrollment_program_code: progForm.university_enrollment_program_code.trim(),
        name: progForm.name.trim(),
        total_semesters: Number(progForm.total_semesters),
      });
      toast.success("Branch/Program created successfully");
      setShowProgModal(false);
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error creating program"));
    }
  };

  const handleCreateSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await academicApi.createSubject({
        ...subjForm,
        code: subjForm.code.trim(),
        name: subjForm.name.trim(),
        semester: Number(subjForm.semester),
        credits: Number(subjForm.credits),
        program: subjForm.program || undefined,
      });
      toast.success("Subject created successfully");
      setShowSubjModal(false);
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error creating subject"));
    }
  };

  const handleCreateFacultyAssignment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await academicApi.createFacultyAssignment({
        ...facForm,
        semester: Number(facForm.semester),
        program: facForm.program || undefined,
        section: facForm.section?.trim().toUpperCase() || undefined,
      });
      toast.success("Faculty assigned successfully");
      setShowFacultyModal(false);
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error assigning faculty"));
    }
  };

  const handleCreateStudentEnrollment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await academicApi.createStudentEnrollment({
        ...studForm,
        current_semester: Number(studForm.current_semester),
        roll_number: studForm.roll_number.trim(),
      });
      toast.success("Student enrolled in academic cohort");
      setShowStudentModal(false);
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error enrolling student"));
    }
  };

  // Update Handlers
  const handleUpdateDept = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editDeptModal) return;
    try {
      await academicApi.updateDepartment(editDeptModal.id, {
        code: editDeptModal.code.trim(),
        name: editDeptModal.name.trim(),
      });
      toast.success("Department updated successfully");
      setEditDeptModal(null);
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error updating department"));
    }
  };

  const handleUpdateProgram = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editProgModal) return;
    try {
      await academicApi.updateProgram(editProgModal.id, {
        department: editProgModal.department,
        code: editProgModal.code.trim().toUpperCase(),
        university_enrollment_program_code: editProgModal.university_enrollment_program_code?.trim() || undefined,
        name: editProgModal.name.trim(),
        degree_type: editProgModal.degree_type,
        total_semesters: Number(editProgModal.total_semesters),
      });
      toast.success("Program updated successfully");
      setEditProgModal(null);
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error updating program"));
    }
  };

  const handleUpdateSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editSubjModal) return;
    try {
      await academicApi.updateSubject(editSubjModal.id, {
        department: editSubjModal.department,
        code: editSubjModal.code.trim(),
        name: editSubjModal.name.trim(),
        semester: Number(editSubjModal.semester),
        credits: Number(editSubjModal.credits),
        program: editSubjModal.program || undefined,
      });
      toast.success("Subject updated successfully");
      setEditSubjModal(null);
      loadAll();
    } catch (err: any) {
      toast.error(formatApiError(err, "Error updating subject"));
    }
  };

  // Delete Handlers — use React ConfirmModal, NOT window.confirm()
  const handleDeleteDepartment = (id: number, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();

    // Pre-check: inspect already-loaded state for any linked records.
    // If linked records exist, do NOT show confirmation modal — show error toast immediately.
    const deptObj          = departments.find(d => d.id === id);
    const linkedPrograms   = programs.filter(p => p.department === id);
    const linkedSubjects   = subjects.filter(s => s.department === id);
    const linkedFaculty    = facultyAssignments.filter(fa => fa.department === id);
    const linkedStudents   = studentEnrollments.filter(se => se.department === id);

    const progCount = Math.max(linkedPrograms.length, deptObj?.program_count ?? 0);
    const subjCount = Math.max(linkedSubjects.length, deptObj?.subject_count ?? 0);

    const hasLinked =
      progCount > 0 ||
      subjCount > 0 ||
      linkedFaculty.length > 0 ||
      linkedStudents.length > 0;

    if (hasLinked) {
      toast.error(
        "Cannot delete department. This department has linked records (programs, subjects, faculty, or students). Please remove or reassign them first.",
        { duration: 6000 }
      );
      return;
    }

    // Department has no linked records — show confirmation modal.
    setConfirmModal({
      title: "Delete Department",
      message: "Are you sure you want to delete this department?\n\nThis cannot be undone.",
      confirmLabel: "Delete Department",
      variant: "danger",
      onConfirm: async () => {
        // No cascade param — backend will block if any records exist
        await academicApi.deleteDepartment(id);
        toast.success("Department deleted successfully");
        await loadAll();
        if (currentDepartment?.id === id) navigateTo({});
      },
    });
  };


  const handleDeleteProgram = (id: number, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    setConfirmModal({
      title: "Delete Program / Branch",
      message: "Linked subjects and faculty assignments will also be deleted if no active exams or enrolled students exist.\n\nThis cannot be undone.",
      confirmLabel: "Delete Program",
      variant: "danger",
      onConfirm: async () => {
        await academicApi.deleteProgram(id, { cascade: true });
        toast.success("Program deleted successfully");
        await loadAll();
        if (currentProgram?.id === id) navigateTo({ dept: currentDepartment?.id });
      },
    });
  };

  const handleDeleteSubject = (id: number, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    setConfirmModal({
      title: "Delete Subject",
      message: "Linked faculty assignments will also be revoked.\n\nThis cannot be undone.",
      confirmLabel: "Delete Subject",
      variant: "danger",
      onConfirm: async () => {
        await academicApi.deleteSubject(id, { cascade: true });
        toast.success("Subject deleted successfully");
        await loadAll();
        if (currentSubject?.id === id) {
          if (currentSemester && currentProgram) {
            navigateTo({ dept: currentDepartment?.id, program: currentProgram?.id, sem: currentSemester });
          } else if (currentProgram) {
            navigateTo({ dept: currentDepartment?.id, program: currentProgram?.id });
          } else {
            navigateTo({ dept: currentDepartment?.id });
          }
        }
      },
    });
  };

  const handleDeleteAssignment = (id: number, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    setConfirmModal({
      title: "Revoke Faculty Assignment",
      message: "This will remove the faculty member's access to this subject/program. They will no longer be listed as an instructor for this assignment.",
      confirmLabel: "Revoke Assignment",
      variant: "warning",
      onConfirm: async () => {
        await academicApi.deleteFacultyAssignment(id);
        toast.success("Assignment revoked successfully");
        await loadAll();
      },
    });
  };

  const handleDeleteStudentEnrollment = (id: number, e?: React.MouseEvent) => {
    e?.preventDefault();
    e?.stopPropagation();
    setConfirmModal({
      title: "Remove Student from Cohort",
      message: "The student will be unenrolled from this cohort. Their historical exam records will be preserved.",
      confirmLabel: "Remove Student",
      variant: "warning",
      onConfirm: async () => {
        await academicApi.deleteStudentEnrollment(id);
        toast.success("Student removed from cohort successfully");
        await loadAll();
      },
    });
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* ─── Breadcrumbs ─────────────────────────────────────────────────── */}
      <nav aria-label="Academic Hierarchy Breadcrumbs" className="flex items-center flex-wrap gap-1.5 text-xs text-muted-foreground pb-2 border-b border-border/60">
        <button
                  type="button"
          onClick={() => navigateTo({})}
          className={`flex items-center gap-1 hover:text-foreground transition cursor-pointer ${
            !currentDepartment ? "font-semibold text-foreground" : ""
          }`}
        >
          <GraduationCap className="h-4 w-4 text-primary" />
          <span>Academic Hierarchy</span>
        </button>

        {currentDepartment && (
          <>
            <ChevronRight className="h-3.5 w-3.5 text-muted-foreground/60 shrink-0" />
            <button
                  type="button"
              onClick={() => navigateTo({ dept: currentDepartment.id })}
              className={`hover:text-foreground transition cursor-pointer font-medium ${
                !currentProgram && !currentSubject ? "font-semibold text-primary" : ""
              }`}
            >
              {currentDepartment.code}
            </button>
          </>
        )}

        {currentProgram && (
          <>
            <ChevronRight className="h-3.5 w-3.5 text-muted-foreground/60 shrink-0" />
            <button
                  type="button"
              onClick={() => navigateTo({ dept: currentDepartment?.id, program: currentProgram.id })}
              className={`hover:text-foreground transition cursor-pointer font-medium ${
                !currentSemester && !currentSubject ? "font-semibold text-primary" : ""
              }`}
            >
              {currentProgram.code}
            </button>
          </>
        )}

        {currentSemester && (
          <>
            <ChevronRight className="h-3.5 w-3.5 text-muted-foreground/60 shrink-0" />
            <button
                  type="button"
              onClick={() => navigateTo({ dept: currentDepartment?.id, program: currentProgram?.id, sem: currentSemester })}
              className={`hover:text-foreground transition cursor-pointer font-medium ${
                !currentSubject ? "font-semibold text-primary" : ""
              }`}
            >
              Semester {currentSemester}
            </button>
          </>
        )}

        {currentSubject && (
          <>
            <ChevronRight className="h-3.5 w-3.5 text-muted-foreground/60 shrink-0" />
            <span className="font-semibold text-primary">
              {currentSubject.code}
            </span>
          </>
        )}
      </nav>

      {/* ─── INVALID ACADEMIC CONTEXT / URL TAMPERING GUARD ────────────── */}
      {urlMismatchError ? (
        <div className="rounded-2xl border border-destructive/30 bg-destructive/5 p-8 text-center space-y-4 my-6">
          <div className="mx-auto w-12 h-12 rounded-xl bg-destructive/10 text-destructive flex items-center justify-center">
            <AlertTriangle className="h-6 w-6" />
          </div>
          <div className="space-y-1">
            <h2 className="text-base font-bold text-foreground">Invalid Academic Context</h2>
            <p className="text-xs text-muted-foreground max-w-lg mx-auto leading-relaxed">{urlMismatchError}</p>
          </div>
          <div className="pt-2">
            <button
                  type="button"
              onClick={() => navigateTo({})}
              className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl hover:opacity-90 transition cursor-pointer shadow-xs"
            >
              Return to Academic Hierarchy
            </button>
          </div>
        </div>
      ) : currentSubject ? (
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <button
                  type="button"
                onClick={() => {
                  if (currentSemester && currentProgram) {
                    navigateTo({ dept: currentDepartment?.id, program: currentProgram.id, sem: currentSemester });
                  } else if (currentProgram) {
                    navigateTo({ dept: currentDepartment?.id, program: currentProgram.id });
                  } else {
                    navigateTo({ dept: currentDepartment?.id });
                  }
                }}
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition mb-2 cursor-pointer font-medium"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Back to{" "}
                {currentSemester ? `Semester ${currentSemester}` : currentProgram ? currentProgram.code : currentDepartment?.code}
              </button>
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
                  <BookOpen className="h-6 w-6 text-primary" />
                  {currentSubject.name}
                </h1>
                <span className="font-mono text-xs px-2.5 py-0.5 rounded-md bg-primary/10 text-primary border border-primary/20 font-semibold">
                  {currentSubject.code}
                </span>
              </div>
              <p className="text-xs text-muted-foreground mt-1.5">
                Department: <strong className="text-foreground">{currentSubject.department_name}</strong> • Program:{" "}
                <strong className="text-foreground">{currentSubject.program_name || "All Branches"}</strong> • Semester:{" "}
                <strong className="text-foreground">{currentSubject.semester}</strong> • Credits:{" "}
                <strong className="text-foreground">{currentSubject.credits}</strong>
              </p>
            </div>

            <div className="flex items-center gap-2 self-start sm:self-auto">
              <button
                  type="button"
                onClick={() => openContextualAssignFaculty(currentSubject.id)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-primary text-primary-foreground rounded-xl hover:opacity-90 transition cursor-pointer shadow-xs"
              >
                <Plus className="h-3.5 w-3.5" /> Assign Faculty
              </button>
              <button
                  type="button"
                onClick={() => setEditSubjModal(currentSubject)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground rounded-xl transition border border-border cursor-pointer"
              >
                <Edit3 className="h-3.5 w-3.5" /> Edit
              </button>
              <button
                  type="button"
                onClick={() => handleDeleteSubject(currentSubject.id)}
                className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-xl transition cursor-pointer"
                title="Delete Subject"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Assigned Faculty Section */}
          <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
            <div className="flex items-center justify-between border-b border-border/60 pb-3">
              <div className="flex items-center gap-2">
                <UserCheck className="h-4 w-4 text-emerald-500" />
                <h3 className="font-semibold text-sm text-foreground">
                  Assigned Faculty Members ({subjectFaculty.length})
                </h3>
              </div>
              <button
                  type="button"
                onClick={() => openContextualAssignFaculty(currentSubject.id)}
                className="text-xs text-primary font-semibold hover:underline flex items-center gap-1 cursor-pointer"
              >
                <Plus className="h-3.5 w-3.5" /> Add Faculty Assignment
              </button>
            </div>

            <div className="divide-y divide-border/50">
              {subjectFaculty.map((fa) => (
                <div key={fa.id} className="py-3 flex items-center justify-between text-xs">
                  <div>
                    <div className="font-semibold text-foreground text-sm flex items-center gap-2">
                      <span>{fa.faculty_name}</span>
                      {fa.section && (
                        <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-primary/10 text-primary border border-primary/20">
                          Sec {fa.section}
                        </span>
                      )}
                    </div>
                    <div className="text-muted-foreground">{fa.faculty_email}</div>
                  </div>
                  <div className="flex items-center gap-4">
                    <div className="text-right">
                      <span className="font-mono text-[11px] text-muted-foreground">{fa.academic_year}</span>
                    </div>
                    <button
                  type="button"
                      onClick={() => handleDeleteAssignment(fa.id)}
                      className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition cursor-pointer"
                      title="Revoke Assignment"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              ))}
              {subjectFaculty.length === 0 && (
                <div className="py-8 text-center text-xs text-muted-foreground">
                  No faculty assigned to teach this subject yet. Click "Add Faculty Assignment" to assign a teacher.
                </div>
              )}
            </div>
          </div>

          {/* Enrolled Students for this Subject */}
          <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
            <div className="flex items-center justify-between border-b border-border/60 pb-3">
              <div className="flex items-center gap-2">
                <Users className="h-4 w-4 text-amber-500" />
                <h3 className="font-semibold text-sm text-foreground">
                  Enrolled Students in Cohort ({subjectStudents.length})
                </h3>
              </div>
            </div>

            <table className="w-full text-left text-xs">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border/60">
                <tr>
                  <th className="py-2.5 px-3">Student Name</th>
                  <th className="py-2.5 px-3">Roll Number</th>
                  <th className="py-2.5 px-3">Section</th>
                  <th className="py-2.5 px-3">Academic Year</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {subjectStudents.map((st) => (
                  <tr key={st.id} className="hover:bg-muted/20">
                    <td className="py-2.5 px-3">
                      <div className="font-medium text-foreground">{st.student_name}</div>
                      <div className="text-[10px] text-muted-foreground">{st.student_email}</div>
                    </td>
                    <td className="py-2.5 px-3 font-mono font-medium">{st.roll_number || "—"}</td>
                    <td className="py-2.5 px-3">Sec {st.section}</td>
                    <td className="py-2.5 px-3 text-muted-foreground">{st.academic_year}</td>
                  </tr>
                ))}
                {subjectStudents.length === 0 && (
                  <tr>
                    <td colSpan={4} className="py-6 text-center text-muted-foreground">
                      No enrolled students found in this subject cohort.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : currentSemester && currentProgram && currentDepartment ? (
        /* ─── LEVEL 3: SEMESTER DETAILS VIEW ─────────────────────────────── */
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <button
                  type="button"
                onClick={() => navigateTo({ dept: currentDepartment.id, program: currentProgram.id })}
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition mb-2 cursor-pointer font-medium"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Back to {currentProgram.name}
              </button>
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
                  <Calendar className="h-6 w-6 text-primary" />
                  Semester {currentSemester}
                </h1>
                <span className="font-mono text-xs px-2.5 py-0.5 rounded-md bg-primary/10 text-primary border border-primary/20 font-semibold">
                  {currentProgram.code}
                </span>
              </div>
              <p className="text-xs text-muted-foreground mt-1">
                {currentProgram.name} • {currentDepartment.name}
              </p>
            </div>

            <div className="flex items-center gap-2 self-start sm:self-auto">
              <button
                  type="button"
                onClick={openContextualAddSubject}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-primary text-primary-foreground rounded-xl hover:opacity-90 transition cursor-pointer shadow-xs"
              >
                <Plus className="h-3.5 w-3.5" /> Add Subject to Sem {currentSemester}
              </button>
            </div>
          </div>

          {/* Subtabs for Semester View */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
            <div className="flex gap-1.5 bg-muted/40 p-1 rounded-xl border border-border/50">
              {[
                { key: "subjects", label: "Subjects / Courses", count: semSubjects.length },
                { key: "faculty", label: "Faculty Teaching", count: semFaculty.length },
                { key: "students", label: "Cohort Students", count: semStudents.length },
              ].map(({ key, label, count }) => (
                <button
                  type="button"
                  key={key}
                  onClick={() => { setSemesterTab(key as any); setSearch(""); }}
                  className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                    semesterTab === key
                      ? "bg-card text-foreground shadow-xs border border-border/80"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <span>{label}</span>
                  <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                    semesterTab === key ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground"
                  }`}>
                    {count}
                  </span>
                </button>
              ))}
            </div>

            <div className="relative w-full sm:w-64">
              <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                placeholder={`Search ${semesterTab}...`}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-4 py-1.5 text-xs bg-card border border-border rounded-xl text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              />
            </div>
          </div>

          {/* Semester Subjects */}
          {semesterTab === "subjects" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Subject Code</th>
                    <th className="py-3 px-4">Subject Name</th>
                    <th className="py-3 px-4">Credits</th>
                    <th className="py-3 px-4">Assigned Faculty</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {semSubjects
                    .filter((s) => s.name.toLowerCase().includes(search.toLowerCase()) || s.code.toLowerCase().includes(search.toLowerCase()))
                    .map((s) => {
                      const assigned = facultyBySubjectId[s.id] || [];
                      return (
                        <tr
                          key={s.id}
                          onClick={() => navigateTo({ dept: currentDepartment.id, program: currentProgram.id, sem: currentSemester, subject: s.id })}
                          className="hover:bg-muted/40 transition group cursor-pointer"
                        >
                          <td className="py-3.5 px-4 font-mono font-bold text-primary">{s.code}</td>
                          <td className="py-3.5 px-4">
                            <span className="font-semibold text-foreground group-hover:text-primary transition-colors">
                              {s.name}
                            </span>
                          </td>
                          <td className="py-3.5 px-4 text-muted-foreground">{s.credits} Credits</td>
                          <td className="py-3.5 px-4" onClick={(e) => e.stopPropagation()}>
                            {assigned.length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {assigned.map((a) => (
                                  <span key={a.id} className="px-2 py-0.5 rounded-md text-[10px] font-medium bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
                                    {a.faculty_name}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <button
                  type="button"
                                onClick={() => openContextualAssignFaculty(s.id)}
                                className="text-[11px] text-amber-500 hover:underline flex items-center gap-1 font-medium cursor-pointer"
                              >
                                <Plus className="h-3 w-3" /> Assign Faculty
                              </button>
                            )}
                          </td>
                          <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                            <div className="flex items-center justify-end gap-1">
                              <button
                  type="button"
                                onClick={() => navigateTo({ dept: currentDepartment.id, program: currentProgram.id, sem: currentSemester, subject: s.id })}
                                className="px-2.5 py-1 text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground rounded-lg transition border border-border cursor-pointer"
                              >
                                Details →
                              </button>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setEditSubjModal(s);
                                }}
                                className="p-1.5 text-muted-foreground hover:text-foreground hover:bg-muted rounded-lg transition"
                                title="Edit Subject"
                              >
                                <Edit3 className="h-4 w-4" />
                              </button>
                              <button
                                type="button"
                                onClick={(e) => handleDeleteSubject(s.id, e)}
                                className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition"
                                title="Delete Subject"
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  {semSubjects.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-muted-foreground">
                        No subjects found in Semester {currentSemester}. Click "Add Subject" to configure one.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Semester Faculty */}
          {semesterTab === "faculty" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Faculty Member</th>
                    <th className="py-3 px-4">Subject</th>
                    <th className="py-3 px-4">Academic Year</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {semFaculty.map((fa) => (
                    <tr key={fa.id} className="hover:bg-muted/30 transition">
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-foreground">{fa.faculty_name}</div>
                        <div className="text-[10px] text-muted-foreground">{fa.faculty_email}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono font-bold text-primary">{fa.subject_name || `Subject #${fa.subject}`}</td>
                      <td className="py-3.5 px-4 text-foreground">{fa.academic_year}</td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                  type="button"
                          onClick={() => handleDeleteAssignment(fa.id)}
                          className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition cursor-pointer"
                          title="Revoke Assignment"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {semFaculty.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-8 text-center text-muted-foreground">
                        No faculty members assigned to Semester {currentSemester} subjects.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Semester Students */}
          {semesterTab === "students" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Student</th>
                    <th className="py-3 px-4">Roll Number</th>
                    <th className="py-3 px-4">Section</th>
                    <th className="py-3 px-4">Academic Year</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {semStudents.map((st) => (
                    <tr key={st.id} className="hover:bg-muted/30 transition">
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-foreground">{st.student_name}</div>
                        <div className="text-[10px] text-muted-foreground">{st.student_email}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono font-bold text-foreground">{st.roll_number || "—"}</td>
                      <td className="py-3.5 px-4">Section {st.section}</td>
                      <td className="py-3.5 px-4 text-foreground">{st.academic_year}</td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                  type="button"
                          onClick={() => handleDeleteStudentEnrollment(st.id)}
                          className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition cursor-pointer"
                          title="Remove Student"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {semStudents.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-muted-foreground">
                        No students enrolled in Semester {currentSemester} cohort.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : currentProgram && currentDepartment ? (
        /* ─── LEVEL 2: PROGRAM / BRANCH DETAILS VIEW ─────────────────────── */
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <button
                  type="button"
                onClick={() => navigateTo({ dept: currentDepartment.id })}
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition mb-2 cursor-pointer font-medium"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Back to {currentDepartment.name}
              </button>
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
                  <GitBranch className="h-6 w-6 text-primary" />
                  {currentProgram.name}
                </h1>
                <span className="font-mono text-xs px-2.5 py-0.5 rounded-md bg-primary/10 text-primary border border-primary/20 font-semibold">
                  {currentProgram.code}
                </span>
              </div>
              <p className="text-xs text-muted-foreground mt-1">
                Department: {currentDepartment.name} • Degree: {currentProgram.degree_type.toUpperCase()} • Duration: {currentProgram.total_semesters} Semesters
              </p>
            </div>

            <div className="flex items-center gap-2 self-start sm:self-auto">
              <button
                  type="button"
                onClick={openContextualAddSubject}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-primary text-primary-foreground rounded-xl hover:opacity-90 transition cursor-pointer shadow-xs"
              >
                <Plus className="h-3.5 w-3.5" /> Add Subject
              </button>
              <button
                  type="button"
                onClick={() => setEditProgModal(currentProgram)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground rounded-xl transition border border-border cursor-pointer"
              >
                <Edit3 className="h-3.5 w-3.5" /> Edit Program
              </button>
              <button
                  type="button"
                onClick={() => handleDeleteProgram(currentProgram.id)}
                className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-xl transition cursor-pointer"
                title="Delete Program"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Tabs for Program */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
            <div className="flex gap-1.5 bg-muted/40 p-1 rounded-xl border border-border/50">
              {[
                { key: "semesters", label: "Semesters Hierarchy", count: currentProgram.total_semesters },
                { key: "subjects", label: "All Program Subjects", count: progSubjects.length },
                { key: "faculty", label: "Faculty Assignments", count: progFaculty.length },
                { key: "students", label: "Enrolled Students", count: progStudents.length },
              ].map(({ key, label, count }) => (
                <button
                  type="button"
                  key={key}
                  onClick={() => { setProgramTab(key as any); setSearch(""); }}
                  className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                    programTab === key
                      ? "bg-card text-foreground shadow-xs border border-border/80"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <span>{label}</span>
                  <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                    programTab === key ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground"
                  }`}>
                    {count}
                  </span>
                </button>
              ))}
            </div>
          </div>

          {/* Semesters Hierarchy Grid */}
          {programTab === "semesters" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
              {Array.from({ length: currentProgram.total_semesters }, (_, i) => i + 1).map((sem) => {
                const sSubjs = progSubjects.filter((s) => s.semester === sem);
                const sFaculty = progFaculty.filter((f) => {
                  if (f.semester === sem) return true;
                  const subj = subjects.find((s) => s.id === f.subject);
                  return subj?.semester === sem;
                });
                const sStudents = progStudents.filter((st) => st.current_semester === sem);

                return (
                  <div
                    key={sem}
                    onClick={() => navigateTo({ dept: currentDepartment.id, program: currentProgram.id, sem })}
                    className="p-5 rounded-2xl bg-card border border-border hover:border-primary/40 hover:shadow-md transition-all cursor-pointer group space-y-3"
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <div className="h-8 w-8 rounded-xl bg-primary/10 flex items-center justify-center font-bold text-primary text-sm group-hover:scale-105 transition-transform">
                          {sem}
                        </div>
                        <h4 className="font-bold text-sm text-foreground group-hover:text-primary transition-colors">
                          Semester {sem}
                        </h4>
                      </div>
                      <ChevronRight className="h-4 w-4 text-muted-foreground group-hover:text-primary transition-colors" />
                    </div>

                    <div className="space-y-1.5 text-xs text-muted-foreground pt-1">
                      <div className="flex justify-between">
                        <span>Subjects / Courses:</span>
                        <strong className="text-foreground">{sSubjs.length}</strong>
                      </div>
                      <div className="flex justify-between">
                        <span>Assigned Faculty:</span>
                        <strong className="text-foreground">{sFaculty.length}</strong>
                      </div>
                      <div className="flex justify-between">
                        <span>Enrolled Students:</span>
                        <strong className="text-foreground">{sStudents.length}</strong>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* All Program Subjects */}
          {programTab === "subjects" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Subject Code</th>
                    <th className="py-3 px-4">Subject Name</th>
                    <th className="py-3 px-4">Semester</th>
                    <th className="py-3 px-4">Credits</th>
                    <th className="py-3 px-4">Assigned Faculty</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {progSubjects.map((s) => {
                    const assigned = facultyBySubjectId[s.id] || [];
                    return (
                      <tr
                        key={s.id}
                        onClick={() => navigateTo({ dept: currentDepartment.id, program: currentProgram.id, sem: s.semester, subject: s.id })}
                        className="hover:bg-muted/40 transition group cursor-pointer"
                      >
                        <td className="py-3.5 px-4 font-mono font-bold text-primary">{s.code}</td>
                        <td className="py-3.5 px-4 font-semibold text-foreground group-hover:text-primary transition-colors">
                          {s.name}
                        </td>
                        <td className="py-3.5 px-4 text-foreground">Sem {s.semester}</td>
                        <td className="py-3.5 px-4 text-muted-foreground">{s.credits} Credits</td>
                        <td className="py-3.5 px-4" onClick={(e) => e.stopPropagation()}>
                          {assigned.length > 0 ? (
                            <div className="flex flex-wrap gap-1">
                              {assigned.map((a) => (
                                <span key={a.id} className="px-2 py-0.5 rounded-md text-[10px] font-medium bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
                                  {a.faculty_name}
                                </span>
                              ))}
                            </div>
                          ) : (
                            <span className="text-[11px] text-muted-foreground italic">No faculty assigned</span>
                          )}
                        </td>
                        <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                          <button
                  type="button"
                            onClick={() => navigateTo({ dept: currentDepartment.id, program: currentProgram.id, sem: s.semester, subject: s.id })}
                            className="px-2.5 py-1 text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground rounded-lg transition border border-border cursor-pointer"
                          >
                            Details →
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {progSubjects.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-muted-foreground">
                        No subjects configured for this program.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Program Faculty */}
          {programTab === "faculty" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Faculty Member</th>
                    <th className="py-3 px-4">Assigned Subject</th>
                    <th className="py-3 px-4">Semester</th>
                    <th className="py-3 px-4">Academic Year</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {progFaculty.map((fa) => (
                    <tr key={fa.id} className="hover:bg-muted/30 transition">
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-foreground">{fa.faculty_name}</div>
                        <div className="text-[10px] text-muted-foreground">{fa.faculty_email}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono font-bold text-primary">{fa.subject_name || `Subject #${fa.subject}`}</td>
                      <td className="py-3.5 px-4 text-foreground">Sem {fa.semester || "—"}</td>
                      <td className="py-3.5 px-4 text-foreground">{fa.academic_year}</td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                  type="button"
                          onClick={() => handleDeleteAssignment(fa.id)}
                          className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition cursor-pointer"
                          title="Revoke Assignment"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {progFaculty.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-muted-foreground">
                        No faculty members assigned to this program's subjects.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Program Students */}
          {programTab === "students" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Student</th>
                    <th className="py-3 px-4">Roll Number</th>
                    <th className="py-3 px-4">Semester & Section</th>
                    <th className="py-3 px-4">Academic Year</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {progStudents.map((st) => (
                    <tr key={st.id} className="hover:bg-muted/30 transition">
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-foreground">{st.student_name}</div>
                        <div className="text-[10px] text-muted-foreground">{st.student_email}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono font-bold text-foreground">{st.roll_number || "—"}</td>
                      <td className="py-3.5 px-4 text-muted-foreground">Sem {st.current_semester} (Sec {st.section})</td>
                      <td className="py-3.5 px-4 text-foreground">{st.academic_year}</td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                  type="button"
                          onClick={() => handleDeleteStudentEnrollment(st.id)}
                          className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition cursor-pointer"
                          title="Remove Student"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {progStudents.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-muted-foreground">
                        No students enrolled in this program cohort.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : currentDepartment ? (
        /* ─── LEVEL 1: DEPARTMENT DETAILS VIEW ────────────────────────────── */
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <button
                  type="button"
                onClick={() => navigateTo({})}
                className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition mb-2 cursor-pointer font-medium"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Back to All Departments
              </button>
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
                  <Building2 className="h-6 w-6 text-primary" />
                  {currentDepartment.name}
                </h1>
                <span className="font-mono text-xs px-2.5 py-0.5 rounded-md bg-primary/10 text-primary border border-primary/20 font-semibold">
                  {currentDepartment.code}
                </span>
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/10 text-emerald-500">
                  <CheckCircle2 className="h-3 w-3" /> Active
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2 self-start sm:self-auto">
              <button
                  type="button"
                onClick={openContextualAddProgram}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-primary text-primary-foreground rounded-xl hover:opacity-90 transition cursor-pointer shadow-xs"
              >
                <Plus className="h-3.5 w-3.5" /> Add Branch / Program
              </button>
              <button
                  type="button"
                onClick={() => setEditDeptModal(currentDepartment)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground rounded-xl transition border border-border cursor-pointer"
              >
                <Edit3 className="h-3.5 w-3.5" /> Edit Department
              </button>
            </div>
          </div>

          {/* Subtabs for Department */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
            <div className="flex gap-1.5 bg-muted/40 p-1 rounded-xl border border-border/50">
              {[
                { key: "programs", label: "Branches / Programs", count: deptPrograms.length },
                { key: "subjects", label: "Department Subjects", count: deptSubjects.length },
                { key: "faculty", label: "Faculty Assignments", count: deptFaculty.length },
                { key: "students", label: "Student Enrollments", count: deptStudents.length },
              ].map(({ key, label, count }) => (
                <button
                  type="button"
                  key={key}
                  onClick={() => { setDeptTab(key as any); setSearch(""); }}
                  className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                    deptTab === key
                      ? "bg-card text-foreground shadow-xs border border-border/80"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <span>{label}</span>
                  <span className={`px-1.5 py-0.5 rounded-full text-[10px] font-bold ${
                    deptTab === key ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground"
                  }`}>
                    {count}
                  </span>
                </button>
              ))}
            </div>

            <div className="relative w-full sm:w-64">
              <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                placeholder={`Search ${deptTab}...`}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-4 py-1.5 text-xs bg-card border border-border rounded-xl text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              />
            </div>
          </div>

          {/* Department Programs List */}
          {deptTab === "programs" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Program Code</th>
                    <th className="py-3 px-4">Univ. Enrollment Code</th>
                    <th className="py-3 px-4">Branch / Program Name</th>
                    <th className="py-3 px-4">Degree</th>
                    <th className="py-3 px-4">Semesters</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {deptPrograms
                    .filter((p) =>
                      p.name.toLowerCase().includes(search.toLowerCase()) ||
                      p.code.toLowerCase().includes(search.toLowerCase()) ||
                      (p.university_enrollment_program_code && p.university_enrollment_program_code.includes(search))
                    )
                    .map((prog) => (
                      <tr
                        key={prog.id}
                        onClick={() => navigateTo({ dept: currentDepartment.id, program: prog.id })}
                        className="hover:bg-muted/40 transition group cursor-pointer"
                      >
                        <td className="py-3.5 px-4 font-mono font-bold text-primary">{prog.code}</td>
                        <td className="py-3.5 px-4 font-mono">
                          {prog.university_enrollment_program_code ? (
                            <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-blue-500/10 text-blue-400 border border-blue-500/20 font-bold">
                              {prog.university_enrollment_program_code}
                            </span>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                        <td className="py-3.5 px-4">
                          <span className="font-semibold text-foreground group-hover:text-primary transition-colors">
                            {prog.name}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 uppercase text-foreground">{prog.degree_type}</td>
                        <td className="py-3.5 px-4 text-muted-foreground">{prog.total_semesters} Semesters</td>
                        <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => navigateTo({ dept: currentDepartment.id, program: prog.id })}
                              className="px-2.5 py-1 text-xs font-semibold bg-primary text-primary-foreground rounded-lg transition cursor-pointer"
                            >
                              Explore Program →
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setEditProgModal(prog);
                              }}
                              className="p-1.5 text-muted-foreground hover:text-foreground hover:bg-muted rounded-lg transition"
                              title="Edit Program"
                            >
                              <Edit3 className="h-4 w-4" />
                            </button>
                            <button
                              type="button"
                              onClick={(e) => handleDeleteProgram(prog.id, e)}
                              className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition"
                              title="Delete Program"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  {deptPrograms.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-muted-foreground">
                        No programs found in this department. Click "Add Branch / Program" to start.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Department Subjects List */}
          {deptTab === "subjects" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Subject Code</th>
                    <th className="py-3 px-4">Subject Name</th>
                    <th className="py-3 px-4">Branch / Scope</th>
                    <th className="py-3 px-4">Semester</th>
                    <th className="py-3 px-4">Credits</th>
                    <th className="py-3 px-4">Assigned Faculty</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {deptSubjects
                    .filter((s) => s.name.toLowerCase().includes(search.toLowerCase()) || s.code.toLowerCase().includes(search.toLowerCase()))
                    .map((s) => {
                      const assigned = facultyBySubjectId[s.id] || [];
                      return (
                        <tr
                          key={s.id}
                          onClick={() => navigateTo({ dept: currentDepartment.id, program: s.program || undefined, sem: s.semester, subject: s.id })}
                          className="hover:bg-muted/40 transition group cursor-pointer"
                        >
                          <td className="py-3.5 px-4 font-mono font-bold text-primary">{s.code}</td>
                          <td className="py-3.5 px-4 font-semibold text-foreground group-hover:text-primary transition-colors">
                            {s.name}
                          </td>
                          <td className="py-3.5 px-4 text-muted-foreground">{s.program_name || "Department-wide"}</td>
                          <td className="py-3.5 px-4 text-foreground">Sem {s.semester}</td>
                          <td className="py-3.5 px-4 text-muted-foreground">{s.credits} Credits</td>
                          <td className="py-3.5 px-4" onClick={(e) => e.stopPropagation()}>
                            {assigned.length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {assigned.map((a) => (
                                  <span key={a.id} className="px-2 py-0.5 rounded-md text-[10px] font-medium bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
                                    {a.faculty_name}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <span className="text-[11px] text-muted-foreground italic">No faculty assigned</span>
                            )}
                          </td>
                          <td className="py-3.5 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                            <button
                  type="button"
                              onClick={() => navigateTo({ dept: currentDepartment.id, program: s.program || undefined, sem: s.semester, subject: s.id })}
                              className="px-2.5 py-1 text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground rounded-lg transition border border-border cursor-pointer"
                            >
                              Details →
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  {deptSubjects.length === 0 && (
                    <tr>
                      <td colSpan={7} className="py-8 text-center text-muted-foreground">
                        No subjects found in this department.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Department Faculty List */}
          {deptTab === "faculty" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Faculty Member</th>
                    <th className="py-3 px-4">Assigned Subject</th>
                    <th className="py-3 px-4">Program / Branch</th>
                    <th className="py-3 px-4">Academic Year</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {deptFaculty.map((fa) => (
                    <tr key={fa.id} className="hover:bg-muted/30 transition">
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-foreground">{fa.faculty_name}</div>
                        <div className="text-[10px] text-muted-foreground">{fa.faculty_email}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono font-bold text-primary">{fa.subject_name || `Subject #${fa.subject}`}</td>
                      <td className="py-3.5 px-4 text-muted-foreground">{fa.program_name || "Department-wide"}</td>
                      <td className="py-3.5 px-4 text-foreground">{fa.academic_year}</td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                  type="button"
                          onClick={() => handleDeleteAssignment(fa.id)}
                          className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition cursor-pointer"
                          title="Revoke Assignment"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {deptFaculty.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-muted-foreground">
                        No faculty members assigned in this department.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Department Students List */}
          {deptTab === "students" && (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3 px-4">Student</th>
                    <th className="py-3 px-4">Roll Number</th>
                    <th className="py-3 px-4">Program</th>
                    <th className="py-3 px-4">Semester & Section</th>
                    <th className="py-3 px-4">Academic Year</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {deptStudents.map((st) => (
                    <tr key={st.id} className="hover:bg-muted/30 transition">
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-foreground">{st.student_name}</div>
                        <div className="text-[10px] text-muted-foreground">{st.student_email}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono font-bold text-foreground">{st.roll_number || "—"}</td>
                      <td className="py-3.5 px-4 text-foreground font-semibold">{st.program_name}</td>
                      <td className="py-3.5 px-4 text-muted-foreground">Sem {st.current_semester} (Sec {st.section})</td>
                      <td className="py-3.5 px-4 text-foreground">{st.academic_year}</td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                  type="button"
                          onClick={() => handleDeleteStudentEnrollment(st.id)}
                          className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition cursor-pointer"
                          title="Remove Student"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {deptStudents.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-muted-foreground">
                        No students enrolled in this department.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        /* ─── LEVEL 0: DEPARTMENTS LANDING PAGE ───────────────────────────── */
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
                <GraduationCap className="h-7 w-7 text-primary" />
                University Academic Hierarchy
              </h1>
              <p className="text-sm text-muted-foreground mt-1">
                Canonical Governance: Departments → Programs → Semesters → Subjects
              </p>
            </div>

            <button
                  type="button"
              onClick={() => setShowDeptModal(true)}
              className="flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground text-xs font-semibold rounded-xl hover:opacity-90 transition shadow-sm cursor-pointer self-start sm:self-auto"
            >
              <Plus className="h-4 w-4" /> Add Department
            </button>
          </div>

          {/* Search bar */}
          <div className="relative w-full sm:w-80">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search departments..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-xs bg-card border border-border rounded-xl text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
            />
          </div>

          {/* Departments Table */}
          {loading ? (
            <div className="flex justify-center p-12">
              <div className="h-8 w-8 rounded-full border-2 border-primary border-t-transparent animate-spin" />
            </div>
          ) : (
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-muted/50 text-muted-foreground uppercase tracking-wider font-semibold border-b border-border">
                  <tr>
                    <th className="py-3.5 px-4">Code</th>
                    <th className="py-3.5 px-4">Department Name</th>
                    <th className="py-3.5 px-4">Programs</th>
                    <th className="py-3.5 px-4">Subjects</th>
                    <th className="py-3.5 px-4">Faculty</th>
                    <th className="py-3.5 px-4">Students</th>
                    <th className="py-3.5 px-4">Status</th>
                    <th className="py-3.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {departments
                    .filter((d) => d.name.toLowerCase().includes(search.toLowerCase()) || d.code.toLowerCase().includes(search.toLowerCase()))
                    .map((dept) => {
                      const dProgs = programs.filter((p) => p.department === dept.id);
                      const dSubjs = subjects.filter((s) => s.department === dept.id);
                      const dFaculty = facultyAssignments.filter((f) => f.department === dept.id);
                      const dStudents = studentEnrollments.filter((e) => e.department === dept.id);

                      return (
                        <tr
                          key={dept.id}
                          onClick={() => navigateTo({ dept: dept.id })}
                          className="hover:bg-muted/40 transition group cursor-pointer"
                        >
                          <td className="py-4 px-4 font-mono font-bold text-primary text-sm">
                            {dept.code}
                          </td>
                          <td className="py-4 px-4">
                            <span className="font-semibold text-foreground text-sm group-hover:text-primary transition-colors">
                              {dept.name}
                            </span>
                          </td>
                          <td className="py-4 px-4">
                            <span className="font-semibold text-foreground">{dProgs.length}</span>
                          </td>
                          <td className="py-4 px-4">
                            <span className="font-semibold text-foreground">{dSubjs.length}</span>
                          </td>
                          <td className="py-4 px-4">
                            <span className="font-semibold text-foreground">
                              {new Set(dFaculty.map((f) => f.faculty)).size}
                            </span>
                          </td>
                          <td className="py-4 px-4">
                            <span className="font-semibold text-foreground">{dStudents.length}</span>
                          </td>
                          <td className="py-4 px-4">
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/10 text-emerald-500">
                              <CheckCircle2 className="h-3 w-3" /> Active
                            </span>
                          </td>
                          <td className="py-4 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                            <div className="flex items-center justify-end gap-1">
                              <button
                  type="button"
                                onClick={() => navigateTo({ dept: dept.id })}
                                className="px-3 py-1.5 text-xs font-semibold bg-muted hover:bg-muted/80 text-foreground rounded-xl transition cursor-pointer border border-border flex items-center gap-1"
                              >
                                Explore Hierarchy <ChevronRight className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setEditDeptModal(dept);
                                }}
                                className="p-1.5 text-muted-foreground hover:text-foreground hover:bg-muted rounded-lg transition"
                                title="Edit Department"
                              >
                                <Edit3 className="h-4 w-4" />
                              </button>
                              <button
                                type="button"
                                onClick={(e) => handleDeleteDepartment(dept.id, e)}
                                className="p-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-lg transition"
                                title="Delete Department"
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  {departments.length === 0 && (
                    <tr>
                      <td colSpan={8} className="py-8 text-center text-muted-foreground">
                        No departments found. Click "Add Department" to start.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* ─── MODALS ──────────────────────────────────────────────────────── */}

      {/* Add Department Modal */}
      {showDeptModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">Create Department</h3>
            <form onSubmit={handleCreateDept} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Code (e.g. CSE, ECE, ME)</label>
                <input
                  type="text"
                  required
                  value={deptForm.code}
                  onChange={(e) => setDeptForm({ ...deptForm, code: e.target.value })}
                  placeholder="CSE"
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Department Full Name</label>
                <input
                  type="text"
                  required
                  value={deptForm.name}
                  onChange={(e) => setDeptForm({ ...deptForm, name: e.target.value })}
                  placeholder="Computer Science & Engineering"
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowDeptModal(false)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl cursor-pointer hover:opacity-90 transition"
                >
                  Save Department
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Department Modal */}
      {editDeptModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-foreground">Edit Department</h3>
              <button
                  type="button" onClick={() => setEditDeptModal(null)} className="text-muted-foreground hover:text-foreground">
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleUpdateDept} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Code</label>
                <input
                  type="text"
                  required
                  value={editDeptModal.code}
                  onChange={(e) => setEditDeptModal({ ...editDeptModal, code: e.target.value })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Department Full Name</label>
                <input
                  type="text"
                  required
                  value={editDeptModal.name}
                  onChange={(e) => setEditDeptModal({ ...editDeptModal, name: e.target.value })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditDeptModal(null)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl cursor-pointer"
                >
                  Update Department
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Add Program Modal */}
      {showProgModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">Create Branch / Program</h3>
            <form onSubmit={handleCreateProgram} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Department</label>
                {currentDepartment ? (
                  <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                    <span>{currentDepartment.name} ({currentDepartment.code})</span>
                    <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                  </div>
                ) : (
                  <select
                    required
                    value={progForm.department}
                    onChange={(e) => setProgForm({ ...progForm, department: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value={0}>Select Department...</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>{d.name} ({d.code})</option>
                    ))}
                  </select>
                )}
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-foreground flex items-center justify-between">
                    <span>Program Code</span>
                    <span className="text-[10px] text-muted-foreground font-normal">Internal</span>
                  </label>
                  <p className="text-[10px] text-muted-foreground mb-1">e.g. BTECH-CSE</p>
                  <input
                    type="text"
                    required
                    value={progForm.code}
                    onChange={(e) => setProgForm({ ...progForm, code: e.target.value.toUpperCase() })}
                    placeholder="BTECH-CSE"
                    className="w-full px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono font-semibold uppercase"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-primary flex items-center justify-between">
                    <span>Program Code (Enrollment)</span>
                    <span className="text-[10px] text-primary/80 font-normal">Required</span>
                  </label>
                  <p className="text-[10px] text-muted-foreground mb-1">Exactly 3 numeric digits (unique)</p>
                  <input
                    type="text"
                    required
                    maxLength={3}
                    pattern="\d{3}"
                    value={progForm.university_enrollment_program_code}
                    onChange={(e) => setProgForm({ ...progForm, university_enrollment_program_code: e.target.value.replace(/\D/g, "").slice(0, 3) })}
                    placeholder="Enter 3-digit program code"
                    className="w-full px-3 py-2 text-xs bg-primary/5 border border-primary/40 focus:border-primary rounded-xl text-foreground font-mono font-bold text-center tracking-widest"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Program Full Name</label>
                <input
                  type="text"
                  required
                  value={progForm.name}
                  onChange={(e) => setProgForm({ ...progForm, name: e.target.value })}
                  placeholder="B.Tech Computer Science and Engineering"
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Degree Type</label>
                  <select
                    value={progForm.degree_type}
                    onChange={(e) => setProgForm({ ...progForm, degree_type: e.target.value })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value="B.Tech">B.Tech</option>
                    <option value="M.Tech">M.Tech</option>
                    <option value="BCA">BCA</option>
                    <option value="MCA">MCA</option>
                    <option value="B.Sc">B.Sc</option>
                    <option value="M.Sc">M.Sc</option>
                    <option value="Ph.D">Ph.D</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Total Semesters</label>
                  <input
                    type="number"
                    min={1}
                    max={12}
                    value={progForm.total_semesters}
                    onChange={(e) => setProgForm({ ...progForm, total_semesters: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowProgModal(false)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!progForm.department}
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl disabled:opacity-50 cursor-pointer"
                >
                  Save Program
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Program Modal */}
      {editProgModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-foreground">Edit Program</h3>
              <button
                  type="button" onClick={() => setEditProgModal(null)} className="text-muted-foreground hover:text-foreground">
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleUpdateProgram} className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-foreground flex items-center justify-between">
                    <span>Program Code</span>
                    <span className="text-[10px] text-muted-foreground font-normal">Internal</span>
                  </label>
                  <p className="text-[10px] text-muted-foreground mb-1">e.g. BTECH-CSE</p>
                  <input
                    type="text"
                    required
                    value={editProgModal.code}
                    onChange={(e) => setEditProgModal({ ...editProgModal, code: e.target.value.toUpperCase() })}
                    className="w-full px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono font-semibold uppercase"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-primary flex items-center justify-between">
                    <span>Program Code (Enrollment)</span>
                    <span className="text-[10px] text-primary/80 font-normal">Required</span>
                  </label>
                  <p className="text-[10px] text-muted-foreground mb-1">Exactly 3 numeric digits (unique)</p>
                  <input
                    type="text"
                    required
                    maxLength={3}
                    pattern="\d{3}"
                    value={editProgModal.university_enrollment_program_code || ""}
                    onChange={(e) => setEditProgModal({ ...editProgModal, university_enrollment_program_code: e.target.value.replace(/\D/g, "").slice(0, 3) })}
                    placeholder="Enter 3-digit program code"
                    className="w-full px-3 py-2 text-xs bg-primary/5 border border-primary/40 focus:border-primary rounded-xl text-foreground font-mono font-bold text-center tracking-widest"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Program Full Name</label>
                <input
                  type="text"
                  required
                  value={editProgModal.name}
                  onChange={(e) => setEditProgModal({ ...editProgModal, name: e.target.value })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Degree Type</label>
                  <select
                    value={editProgModal.degree_type}
                    onChange={(e) => setEditProgModal({ ...editProgModal, degree_type: e.target.value })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value="B.Tech">B.Tech</option>
                    <option value="M.Tech">M.Tech</option>
                    <option value="BCA">BCA</option>
                    <option value="MCA">MCA</option>
                    <option value="B.Sc">B.Sc</option>
                    <option value="M.Sc">M.Sc</option>
                    <option value="Ph.D">Ph.D</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Total Semesters</label>
                  <input
                    type="number"
                    min={1}
                    max={12}
                    value={editProgModal.total_semesters}
                    onChange={(e) => setEditProgModal({ ...editProgModal, total_semesters: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditProgModal(null)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl cursor-pointer"
                >
                  Update Program
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Add Subject Modal */}
      {showSubjModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">Create Subject / Course</h3>
            <form onSubmit={handleCreateSubject} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Department</label>
                {currentDepartment ? (
                  <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                    <span>{currentDepartment.name} ({currentDepartment.code})</span>
                    <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                  </div>
                ) : (
                  <select
                    required
                    value={subjForm.department}
                    onChange={(e) => setSubjForm({ ...subjForm, department: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value={0}>Select Department...</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>{d.name} ({d.code})</option>
                    ))}
                  </select>
                )}
              </div>
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Branch / Program</label>
                {currentProgram ? (
                  <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                    <span>{currentProgram.name} ({currentProgram.code})</span>
                    <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                  </div>
                ) : (
                  <select
                    value={subjForm.program}
                    onChange={(e) => setSubjForm({ ...subjForm, program: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value={0}>Department-wide (All Programs)</option>
                    {programs
                      .filter((p) => !subjForm.department || p.department === subjForm.department)
                      .map((p) => (
                        <option key={p.id} value={p.id}>{p.name} ({p.code})</option>
                      ))}
                  </select>
                )}
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Subject Code</label>
                  <input
                    type="text"
                    required
                    value={subjForm.code}
                    onChange={(e) => setSubjForm({ ...subjForm, code: e.target.value })}
                    placeholder="CS301"
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Semester</label>
                  {currentSemester ? (
                    <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                      <span>Semester {currentSemester}</span>
                      <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                    </div>
                  ) : (
                    <input
                      type="number"
                      min={1}
                      max={12}
                      value={subjForm.semester}
                      onChange={(e) => setSubjForm({ ...subjForm, semester: Number(e.target.value) })}
                      className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                    />
                  )}
                </div>
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div className="col-span-2">
                  <label className="text-xs font-semibold text-muted-foreground">Subject Name</label>
                  <input
                    type="text"
                    required
                    value={subjForm.name}
                    onChange={(e) => setSubjForm({ ...subjForm, name: e.target.value })}
                    placeholder="Database Management Systems"
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Credits</label>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={subjForm.credits}
                    onChange={(e) => setSubjForm({ ...subjForm, credits: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowSubjModal(false)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!subjForm.department}
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl disabled:opacity-50 cursor-pointer"
                >
                  Save Subject
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Subject Modal */}
      {editSubjModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-foreground">Edit Subject</h3>
              <button
                  type="button" onClick={() => setEditSubjModal(null)} className="text-muted-foreground hover:text-foreground">
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleUpdateSubject} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Subject Code</label>
                <input
                  type="text"
                  required
                  value={editSubjModal.code}
                  onChange={(e) => setEditSubjModal({ ...editSubjModal, code: e.target.value })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Subject Full Name</label>
                <input
                  type="text"
                  required
                  value={editSubjModal.name}
                  onChange={(e) => setEditSubjModal({ ...editSubjModal, name: e.target.value })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Semester</label>
                  <input
                    type="number"
                    min={1}
                    max={12}
                    value={editSubjModal.semester}
                    onChange={(e) => setEditSubjModal({ ...editSubjModal, semester: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Credits</label>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={editSubjModal.credits}
                    onChange={(e) => setEditSubjModal({ ...editSubjModal, credits: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditSubjModal(null)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl cursor-pointer"
                >
                  Update Subject
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Assign Faculty Modal (Server-Authoritative Contextual Scoping) */}
      {showFacultyModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">Assign Faculty to Subject</h3>
            <form onSubmit={handleCreateFacultyAssignment} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Faculty Member</label>
                <select
                  required
                  value={facForm.faculty}
                  onChange={(e) => setFacForm({ ...facForm, faculty: Number(e.target.value) })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                >
                  <option value={0}>Select Faculty...</option>
                  {facultyUsers.map((u) => (
                    <option key={u.id} value={u.id}>{u.full_name} ({u.email})</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Department Context</label>
                {currentDepartment ? (
                  <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                    <span>{currentDepartment.name} ({currentDepartment.code})</span>
                    <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                  </div>
                ) : (
                  <select
                    required
                    value={facForm.department}
                    onChange={(e) => setFacForm({ ...facForm, department: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value={0}>Select Department...</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>{d.name} ({d.code})</option>
                    ))}
                  </select>
                )}
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Subject Context</label>
                {facForm.subject && (currentSubject?.id === facForm.subject || subjects.find((s) => s.id === facForm.subject)) ? (
                  <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                    <span>
                      {subjects.find((s) => s.id === facForm.subject)?.name} ({subjects.find((s) => s.id === facForm.subject)?.code})
                    </span>
                    <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                  </div>
                ) : (
                  <select
                    required
                    value={facForm.subject}
                    onChange={(e) => {
                      const subjId = Number(e.target.value);
                      const matched = subjects.find((s) => s.id === subjId);
                      setFacForm({
                        ...facForm,
                        subject: subjId,
                        program: matched?.program || facForm.program || 0,
                        semester: matched?.semester || facForm.semester || 1,
                      });
                    }}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value={0}>Select Subject...</option>
                    {subjects
                      .filter((s) => {
                        if (facForm.department && s.department !== facForm.department) return false;
                        if (currentProgram && s.program && s.program !== currentProgram.id) return false;
                        if (currentSemester && s.semester !== currentSemester) return false;
                        return true;
                      })
                      .map((s) => (
                        <option key={s.id} value={s.id}>{s.name} ({s.code}) - Sem {s.semester}</option>
                      ))}
                  </select>
                )}
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Section</label>
                <input
                  type="text"
                  value={facForm.section}
                  onChange={(e) => setFacForm({ ...facForm, section: e.target.value.toUpperCase() })}
                  placeholder="e.g. A, B, C"
                  maxLength={10}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground font-mono"
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Academic Year</label>
                <input
                  type="text"
                  required
                  value={facForm.academic_year}
                  onChange={(e) => setFacForm({ ...facForm, academic_year: e.target.value })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowFacultyModal(false)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!facForm.faculty || !facForm.subject || !facForm.department}
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl disabled:opacity-50 cursor-pointer"
                >
                  Grant Assignment
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Enroll Student Modal */}
      {showStudentModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border w-full max-w-md rounded-2xl p-6 shadow-xl space-y-4">
            <h3 className="text-base font-bold text-foreground">Enroll Student in Academic Cohort</h3>
            <form onSubmit={handleCreateStudentEnrollment} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-muted-foreground">Student User</label>
                <select
                  required
                  value={studForm.student}
                  onChange={(e) => setStudForm({ ...studForm, student: Number(e.target.value) })}
                  className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                >
                  <option value={0}>Select Student...</option>
                  {studentUsers.map((u) => (
                    <option key={u.id} value={u.id}>{u.full_name} ({u.email})</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Department</label>
                {currentDepartment ? (
                  <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                    <span>{currentDepartment.name} ({currentDepartment.code})</span>
                    <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                  </div>
                ) : (
                  <select
                    required
                    value={studForm.department}
                    onChange={(e) => setStudForm({ ...studForm, department: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value={0}>Select Department...</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>{d.name} ({d.code})</option>
                    ))}
                  </select>
                )}
              </div>

              <div>
                <label className="text-xs font-semibold text-muted-foreground">Branch / Program</label>
                {currentProgram ? (
                  <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                    <span>{currentProgram.name} ({currentProgram.code})</span>
                    <span className="text-[10px] text-primary bg-primary/10 px-2 py-0.5 rounded font-mono">Inherited Context</span>
                  </div>
                ) : (
                  <select
                    required
                    value={studForm.program}
                    onChange={(e) => setStudForm({ ...studForm, program: Number(e.target.value) })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  >
                    <option value={0}>Select Branch...</option>
                    {programs
                      .filter((p) => !studForm.department || p.department === studForm.department)
                      .map((p) => (
                        <option key={p.id} value={p.id}>{p.name} ({p.code})</option>
                      ))}
                  </select>
                )}
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Semester</label>
                  {currentSemester ? (
                    <div className="mt-1.5 px-3 py-2 text-xs bg-muted border border-border rounded-xl text-foreground font-semibold flex items-center justify-between">
                      <span>Sem {currentSemester}</span>
                    </div>
                  ) : (
                    <input
                      type="number"
                      min={1}
                      max={12}
                      value={studForm.current_semester}
                      onChange={(e) => setStudForm({ ...studForm, current_semester: Number(e.target.value) })}
                      className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                    />
                  )}
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Section</label>
                  <input
                    type="text"
                    value={studForm.section}
                    onChange={(e) => setStudForm({ ...studForm, section: e.target.value })}
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-muted-foreground">Roll No</label>
                  <input
                    type="text"
                    value={studForm.roll_number}
                    onChange={(e) => setStudForm({ ...studForm, roll_number: e.target.value })}
                    placeholder="2026CSE001"
                    className="w-full mt-1.5 px-3 py-2 text-xs bg-muted/50 border border-border rounded-xl text-foreground"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowStudentModal(false)}
                  className="px-4 py-2 text-xs text-muted-foreground hover:bg-muted rounded-xl cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!studForm.student || !studForm.program || !studForm.department}
                  className="px-4 py-2 text-xs font-semibold bg-primary text-primary-foreground rounded-xl disabled:opacity-50 cursor-pointer"
                >
                  Enroll Student
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── React Confirm Modal (replaces window.confirm) ── */}
      <ConfirmModal state={confirmModal} onClose={() => setConfirmModal(null)} />
    </div>
  );
}

export default function AcademicHierarchyPage() {
  return (
    <Suspense fallback={
      <div className="flex justify-center p-12">
        <div className="h-8 w-8 rounded-full border-2 border-primary border-t-transparent animate-spin" />
      </div>
    }>
      <AcademicHierarchyContent />
    </Suspense>
  );
}
