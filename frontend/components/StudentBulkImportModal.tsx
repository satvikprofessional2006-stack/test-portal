"use client";

import React, { useState, useRef } from "react";
import { adminStudentsApi } from "@/lib/api";
import toast from "react-hot-toast";
import {
  FileSpreadsheet,
  Upload,
  Download,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  X,
  Copy,
  Check,
  ArrowRight,
  RotateCcw,
  Loader2,
  ShieldAlert,
} from "lucide-react";
import { useAuthStore } from "@/lib/store";

interface RowError {
  row: number;
  field: string;
  message: string;
}

interface ValidRow {
  row_number: number;
  full_name: string;
  email: string;
  enrollment_id: string;
  department_code: string;
  department_name: string;
  program_code: string;
  program_name: string;
  semester: number;
  section: string;
  academic_year: string;
}

interface CreatedStudent {
  id: number;
  full_name: string;
  email: string;
  internal_id: string;
  enrollment_id: string;
  department: string;
  program: string;
  semester: number;
  section: string;
  temporary_password?: string;
}

interface StudentBulkImportModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

export default function StudentBulkImportModal({
  isOpen,
  onClose,
  onSuccess,
}: StudentBulkImportModalProps) {
  const { user: currentUser } = useAuthStore();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [step, setStep] = useState<"upload" | "preview" | "importing" | "summary">("upload");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [validating, setValidating] = useState(false);
  const [importing, setImporting] = useState(false);

  // Validation results
  const [validationErrors, setValidationErrors] = useState<RowError[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const [totalRows, setTotalRows] = useState(0);
  const [validCount, setValidCount] = useState(0);
  const [previewRows, setPreviewRows] = useState<ValidRow[]>([]);

  const effectiveValidCount =
    validCount > 0
      ? validCount
      : validationErrors.length === 0 && !fileError
      ? (previewRows.length || totalRows)
      : 0;

  // Summary results
  const [createdStudents, setCreatedStudents] = useState<CreatedStudent[]>([]);
  const [importedAt, setImportedAt] = useState<string>("");
  const [importedBy, setImportedBy] = useState<string>("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [rosterCopied, setRosterCopied] = useState(false);

  if (!isOpen) return null;

  const resetState = () => {
    setStep("upload");
    setSelectedFile(null);
    setValidating(false);
    setImporting(false);
    setValidationErrors([]);
    setFileError(null);
    setTotalRows(0);
    setValidCount(0);
    setPreviewRows([]);
    setCreatedStudents([]);
    setImportedAt("");
    setImportedBy("");
    setCopiedId(null);
    setRosterCopied(false);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleClose = () => {
    resetState();
    onClose();
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      if (!file.name.toLowerCase().endsWith(".csv")) {
        toast.error("Please upload a .csv spreadsheet file.");
        return;
      }
      setSelectedFile(file);
      setFileError(null);
      setValidationErrors([]);
    }
  };

  const handleValidateCSV = async () => {
    if (!selectedFile) {
      toast.error("Please select a CSV file first.");
      return;
    }

    setValidating(true);
    setFileError(null);
    setValidationErrors([]);

    try {
      const res = await adminStudentsApi.validateBulkCSV(selectedFile);
      const data = res.data?.data || res.data;
      const tRows = data?.total_rows ?? (Array.isArray(data?.preview_rows) ? data.preview_rows.length : 0);
      const vCount = data?.valid_rows_count ?? data?.valid_count ?? (Array.isArray(data?.preview_rows) ? data.preview_rows.length : tRows);
      setTotalRows(tRows);
      setValidCount(vCount);
      setPreviewRows(data?.preview_rows || []);
      setValidationErrors([]);
      setFileError(null);
      setStep("preview");
      toast.success("CSV validated successfully! All rows passed.");
    } catch (err: any) {
      const respData = err.response?.data?.data || err.response?.data;
      const fErr =
        err.response?.data?.message ||
        err.response?.data?.errors?.file ||
        err.response?.data?.errors?.detail ||
        respData?.file_error ||
        "CSV validation failed.";

      setFileError(typeof fErr === "string" ? fErr : JSON.stringify(fErr));
      const errors = respData?.errors || respData?.row_errors || [];
      setValidationErrors(Array.isArray(errors) ? errors : []);
      setTotalRows(respData?.total_rows || 0);
      setValidCount(respData?.valid_rows_count ?? respData?.valid_count ?? 0);
      setPreviewRows(respData?.preview_rows || []);
      setStep("preview");
      toast.error("Validation failed. Please review the row-level errors.");
    } finally {
      setValidating(false);
    }
  };

  const handleConfirmImport = async () => {
    if (!selectedFile) return;

    setImporting(true);
    setStep("importing");

    try {
      const res = await adminStudentsApi.importBulkCSV(selectedFile);
      const data = res.data?.data || res.data;
      const students: CreatedStudent[] = data?.students || data?.created_students || [];

      setCreatedStudents(students);
      setImportedAt(data?.imported_at || new Date().toISOString());
      setImportedBy(data?.imported_by || currentUser?.email || "Admin");
      setStep("summary");
      toast.success(`Successfully provisioned ${students.length} student accounts!`);
      if (onSuccess) onSuccess();
    } catch (err: any) {
      setStep("preview");
      const msg =
        err.response?.data?.errors?.detail ||
        err.response?.data?.message ||
        err.response?.data?.detail ||
        "Import execution failed.";
      toast.error(typeof msg === "string" ? msg : JSON.stringify(msg));
    } finally {
      setImporting(false);
    }
  };

  const downloadSampleTemplate = () => {
    const csvContent =
      "full_name,email,enrollment_id,department,program,semester,section,academic_year\n" +
      "Aarav Sharma,aarav.sharma@university.edu,2502140101,CSE,BTECH_CSE,1,A,2026-27\n" +
      "Priya Verma,priya.verma@university.edu,2502140102,CSE,BTECH_CSE,1,B,2026-27\n" +
      "Rohan Iyer,rohan.iyer@university.edu,2502140103,CSE,BTECH_CSE,1,A,2026-27\n";

    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", "student_bulk_import_template.csv");
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const downloadCredentialsCSV = () => {
    if (!createdStudents.length) return;

    let csvText = "Full Name,Email,Internal ID,Enrollment ID,Department,Program,Semester,Section,Temporary Password\n";
    for (const s of createdStudents) {
      csvText += `"${s.full_name}","${s.email}","${s.internal_id}","${s.enrollment_id}","${s.department}","${s.program}",${s.semester},"${s.section}","${s.temporary_password || ""}"\n`;
    }

    const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", `provisioned_students_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    toast.success("Credentials CSV downloaded!");
  };

  const copyRosterToClipboard = () => {
    if (!createdStudents.length) return;

    let text = `RU Examination Portal — Student Provisioning Roster\nImported: ${importedAt}\nBy: ${importedBy}\nTotal Accounts: ${createdStudents.length}\n\n`;
    for (const s of createdStudents) {
      text += `Name: ${s.full_name}\nEmail: ${s.email}\nInternal ID: ${s.internal_id}\nEnrollment ID: ${s.enrollment_id}\nProgram: ${s.program} (Sem ${s.semester}, Sec ${s.section})\nTemp Password: ${s.temporary_password}\n----------------------------------------\n`;
    }

    navigator.clipboard.writeText(text);
    setRosterCopied(true);
    toast.success("Full credential roster copied to clipboard!");
    setTimeout(() => setRosterCopied(false), 2500);
  };

  const copySinglePassword = (id: string, pwd?: string) => {
    if (!pwd) return;
    navigator.clipboard.writeText(pwd);
    setCopiedId(id);
    toast.success("Password copied!");
    setTimeout(() => setCopiedId(null), 2000);
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
      <div className="w-full max-w-3xl bg-card border border-border rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
        {/* Header */}
        <div className="px-6 py-4.5 border-b border-border/70 flex items-center justify-between bg-muted/20">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-primary/10 border border-primary/20 text-primary">
              <FileSpreadsheet className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-foreground">
                Student Bulk CSV Import & Provisioning
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Pre-validate cohorts, enforce academic hierarchy constraints, and provision credentials atomically.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="p-1.5 text-muted-foreground hover:text-foreground rounded-lg hover:bg-muted transition cursor-pointer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Step Progress Bar */}
        <div className="px-6 py-2.5 bg-muted/40 border-b border-border/50 flex items-center justify-between text-xs">
          <div className="flex items-center gap-2">
            <span
              className={`flex items-center justify-center h-5 w-5 rounded-full text-[10px] font-bold ${
                step === "upload"
                  ? "bg-primary text-primary-foreground"
                  : "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400"
              }`}
            >
              1
            </span>
            <span className={step === "upload" ? "font-semibold text-foreground" : "text-muted-foreground"}>
              Upload & Format
            </span>
          </div>
          <ArrowRight className="h-3 w-3 text-muted-foreground/40" />
          <div className="flex items-center gap-2">
            <span
              className={`flex items-center justify-center h-5 w-5 rounded-full text-[10px] font-bold ${
                step === "preview"
                  ? "bg-primary text-primary-foreground"
                  : step === "importing" || step === "summary"
                  ? "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400"
                  : "bg-muted text-muted-foreground"
              }`}
            >
              2
            </span>
            <span className={step === "preview" ? "font-semibold text-foreground" : "text-muted-foreground"}>
              Preflight Validation
            </span>
          </div>
          <ArrowRight className="h-3 w-3 text-muted-foreground/40" />
          <div className="flex items-center gap-2">
            <span
              className={`flex items-center justify-center h-5 w-5 rounded-full text-[10px] font-bold ${
                step === "summary"
                  ? "bg-emerald-500 text-white"
                  : "bg-muted text-muted-foreground"
              }`}
            >
              3
            </span>
            <span className={step === "summary" ? "font-semibold text-foreground" : "text-muted-foreground"}>
              Roster & Credentials
            </span>
          </div>
        </div>

        {/* Modal Body */}
        <div className="p-6 overflow-y-auto flex-1 space-y-5">
          {/* STEP 1: UPLOAD */}
          {step === "upload" && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-primary/5 border border-primary/15 text-xs space-y-2">
                <div className="flex items-center gap-2 font-semibold text-primary">
                  <ShieldAlert className="h-4 w-4" />
                  <span>Institutional Bulk Ingestion Policy</span>
                </div>
                <p className="text-muted-foreground leading-relaxed text-[11px]">
                  All student accounts imported via CSV are validated before creation. Passwords are generated
                  automatically following institutional cryptographic requirements and require forced reset on first sign-in.
                  Do <strong>NOT</strong> include plaintext passwords in the CSV file.
                </p>
              </div>

              {/* Format Guide */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-foreground">Required CSV Columns</span>
                  <button
                    type="button"
                    onClick={downloadSampleTemplate}
                    className="inline-flex items-center gap-1.5 text-xs text-primary hover:underline font-medium cursor-pointer"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download Sample Template (.csv)
                  </button>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] font-mono">
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-primary font-bold block">full_name</span>
                    <span className="text-muted-foreground text-[10px]">Candidate Full Name</span>
                  </div>
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-primary font-bold block">email</span>
                    <span className="text-muted-foreground text-[10px]">Unique University Email</span>
                  </div>
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-primary font-bold block">enrollment_id</span>
                    <span className="text-muted-foreground text-[10px]">Admission / Roll Number</span>
                  </div>
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-primary font-bold block">department</span>
                    <span className="text-muted-foreground text-[10px]">Dept Code (e.g. CSE)</span>
                  </div>
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-primary font-bold block">program</span>
                    <span className="text-muted-foreground text-[10px]">Branch Code (BTECH_CSE)</span>
                  </div>
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-muted-foreground font-semibold block">semester (opt)</span>
                    <span className="text-muted-foreground text-[10px]">Default: 1</span>
                  </div>
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-muted-foreground font-semibold block">section (opt)</span>
                    <span className="text-muted-foreground text-[10px]">Default: A</span>
                  </div>
                  <div className="p-2 rounded-lg bg-muted/50 border border-border/60">
                    <span className="text-muted-foreground font-semibold block">academic_year</span>
                    <span className="text-muted-foreground text-[10px]">Default: 2026-27</span>
                  </div>
                </div>
              </div>

              {/* Dropzone */}
              <div
                onClick={() => fileInputRef.current?.click()}
                className="border-2 border-dashed border-border/80 hover:border-primary/60 rounded-2xl p-7 text-center cursor-pointer bg-muted/20 hover:bg-primary/5 transition-all space-y-2.5"
              >
                <div className="h-12 w-12 rounded-2xl bg-primary/10 text-primary flex items-center justify-center mx-auto border border-primary/20">
                  <Upload className="h-6 w-6" />
                </div>
                <div>
                  <p className="text-xs font-semibold text-foreground">
                    {selectedFile ? selectedFile.name : "Click or drag CSV file here"}
                  </p>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    {selectedFile
                      ? `${(selectedFile.size / 1024).toFixed(1)} KB — Ready for preflight validation`
                      : "Supports standard CSV formatted spreadsheets with academic placement"}
                  </p>
                </div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv,text/csv"
                  className="hidden"
                  onChange={handleFileChange}
                />
              </div>
            </div>
          )}

          {/* STEP 2: PREFLIGHT VALIDATION & PREVIEW */}
          {step === "preview" && (
            <div className="space-y-4">
              {/* Summary Cards */}
              <div className="grid grid-cols-3 gap-3">
                <div className="p-3.5 rounded-xl bg-muted/40 border border-border text-center">
                  <span className="text-xs text-muted-foreground block font-medium">Total Rows</span>
                  <span className="text-xl font-bold text-foreground">{totalRows}</span>
                </div>
                <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-center">
                  <span className="text-xs text-emerald-600 dark:text-emerald-400 block font-medium">Valid Rows</span>
                  <span className="text-xl font-bold text-emerald-600 dark:text-emerald-400">{effectiveValidCount}</span>
                </div>
                <div
                  className={`p-3.5 rounded-xl border text-center ${
                    validationErrors.length > 0 || fileError
                      ? "bg-rose-500/10 border-rose-500/25 text-rose-600 dark:text-rose-400"
                      : "bg-muted/40 border-border text-muted-foreground"
                  }`}
                >
                  <span className="text-xs block font-medium">Errors Found</span>
                  <span className="text-xl font-bold">
                    {validationErrors.length + (fileError ? 1 : 0)}
                  </span>
                </div>
              </div>

              {/* File Error Notice */}
              {fileError && (
                <div className="p-3.5 rounded-xl bg-destructive/10 border border-destructive/25 text-xs text-destructive flex items-center gap-2.5">
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  <span className="font-semibold">{fileError}</span>
                </div>
              )}

              {/* Row-by-Row Errors Table */}
              {validationErrors.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-destructive">
                    <AlertTriangle className="h-4 w-4" />
                    <span>Row-Level Errors Detected ({validationErrors.length})</span>
                  </div>
                  <p className="text-[11px] text-muted-foreground leading-relaxed">
                    Zero accounts have been created. The platform enforces an all-or-nothing policy to prevent partial imports and broken enrollments. Please resolve these errors in your CSV file and re-upload.
                  </p>
                  <div className="border border-border/80 rounded-xl overflow-hidden max-h-56 overflow-y-auto">
                    <table className="w-full text-xs font-mono">
                      <thead className="bg-muted/60 text-muted-foreground font-semibold border-b border-border/70 sticky top-0">
                        <tr>
                          <th className="py-2 px-3 text-left w-16">Row</th>
                          <th className="py-2 px-3 text-left w-32">Field</th>
                          <th className="py-2 px-3 text-left">Error Description</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/50 bg-card">
                        {validationErrors.map((err, i) => (
                          <tr key={i} className="hover:bg-rose-500/5">
                            <td className="py-2 px-3 font-bold text-destructive">Row {err.row}</td>
                            <td className="py-2 px-3 text-foreground capitalize">{err.field}</td>
                            <td className="py-2 px-3 text-muted-foreground">{err.message}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Valid Preview Rows Table */}
              {validationErrors.length === 0 && !fileError && previewRows.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-600 dark:text-emerald-400">
                      <CheckCircle2 className="h-4 w-4" />
                      <span>Ready to Ingest ({previewRows.length} sample records displayed)</span>
                    </div>
                  </div>
                  <div className="border border-border/80 rounded-xl overflow-hidden max-h-56 overflow-y-auto font-mono text-xs">
                    <table className="w-full text-left">
                      <thead className="bg-muted/60 text-muted-foreground font-semibold border-b border-border/70 sticky top-0">
                        <tr>
                          <th className="py-2 px-3">#</th>
                          <th className="py-2 px-3">Student Name</th>
                          <th className="py-2 px-3">Email</th>
                          <th className="py-2 px-3">Enrollment ID</th>
                          <th className="py-2 px-3">Dept</th>
                          <th className="py-2 px-3">Program</th>
                          <th className="py-2 px-3">Sem</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/50 bg-card">
                        {previewRows.map((r, i) => (
                          <tr key={i} className="hover:bg-muted/30">
                            <td className="py-2 px-3 text-muted-foreground">{r.row_number}</td>
                            <td className="py-2 px-3 font-semibold text-foreground font-sans">{r.full_name}</td>
                            <td className="py-2 px-3 text-muted-foreground">{r.email}</td>
                            <td className="py-2 px-3 text-primary font-bold">{r.enrollment_id}</td>
                            <td className="py-2 px-3 text-foreground">{r.department_code}</td>
                            <td className="py-2 px-3 text-foreground">{r.program_code}</td>
                            <td className="py-2 px-3 text-foreground">{r.semester}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-amber-700 dark:text-amber-400 space-y-1">
                    <p className="font-semibold flex items-center gap-1.5">
                      <AlertTriangle className="h-4 w-4 shrink-0" />
                      Atomic Execution Guarantee
                    </p>
                    <p className="text-[11px] leading-relaxed">
                      Clicking confirm will atomically provision all {effectiveValidCount} student accounts, generate unique
                      internal system IDs, and issue one-time temporary passwords requiring password change upon first sign-in.
                    </p>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* STEP 3: IMPORTING */}
          {step === "importing" && (
            <div className="py-12 flex flex-col items-center justify-center space-y-4 text-center">
              <div className="h-14 w-14 rounded-2xl bg-primary/10 text-primary flex items-center justify-center border border-primary/20 animate-pulse">
                <Loader2 className="h-7 w-7 animate-spin" />
              </div>
              <div className="space-y-1">
                <h3 className="text-base font-bold text-foreground">Provisioning Student Identities</h3>
                <p className="text-xs text-muted-foreground max-w-sm">
                  Creating accounts, validating academic enrollments, and generating cryptographically secure credentials...
                </p>
              </div>
            </div>
          )}

          {/* STEP 4: SUMMARY & CREDENTIAL HANDOVER */}
          {step === "summary" && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/25 flex items-center gap-3">
                <div className="p-2 rounded-full bg-emerald-500 text-white">
                  <CheckCircle2 className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-foreground">
                    Cohort Provisioning Completed Successfully
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    {createdStudents.length} student accounts provisioned by <strong>{importedBy}</strong> at{" "}
                    {new Date(importedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}.
                  </p>
                </div>
              </div>

              {/* Handover Notice */}
              <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-amber-700 dark:text-amber-400 space-y-1">
                <p className="font-semibold flex items-center gap-1.5">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  Important Credential Security Note
                </p>
                <p className="text-[11px] leading-relaxed">
                  These temporary passwords will <strong>NEVER</strong> be displayed again and are stored in the database
                  strictly as cryptographic hashes. Download the credentials CSV or copy the roster now to convey login details to students.
                </p>
              </div>

              {/* Action Buttons */}
              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  onClick={downloadCredentialsCSV}
                  className="flex-1 h-10 px-4 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center justify-center gap-2 cursor-pointer shadow-sm"
                >
                  <Download className="h-4 w-4" />
                  <span>Download Credentials CSV</span>
                </button>
                <button
                  type="button"
                  onClick={copyRosterToClipboard}
                  className="flex-1 h-10 px-4 text-xs font-semibold rounded-xl border border-border bg-card hover:bg-muted text-foreground transition-colors flex items-center justify-center gap-2 cursor-pointer"
                >
                  {rosterCopied ? <Check className="h-4 w-4 text-emerald-500" /> : <Copy className="h-4 w-4" />}
                  <span>{rosterCopied ? "Roster Copied!" : "Copy Full Roster"}</span>
                </button>
              </div>

              {/* Credentials Table */}
              <div className="border border-border/80 rounded-xl overflow-hidden max-h-64 overflow-y-auto font-mono text-xs">
                <table className="w-full text-left">
                  <thead className="bg-muted/60 text-muted-foreground font-semibold border-b border-border/70 sticky top-0">
                    <tr>
                      <th className="py-2 px-3">Name</th>
                      <th className="py-2 px-3">Email</th>
                      <th className="py-2 px-3">Internal ID</th>
                      <th className="py-2 px-3">Enrollment</th>
                      <th className="py-2 px-3">Temporary Password</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50 bg-card">
                    {createdStudents.map((s) => (
                      <tr key={s.id} className="hover:bg-muted/30">
                        <td className="py-2 px-3 font-semibold text-foreground font-sans">{s.full_name}</td>
                        <td className="py-2 px-3 text-muted-foreground">{s.email}</td>
                        <td className="py-2 px-3 text-primary font-bold">{s.internal_id}</td>
                        <td className="py-2 px-3 text-muted-foreground">{s.enrollment_id}</td>
                        <td className="py-2 px-3">
                          <div className="flex items-center gap-1.5">
                            <span className="font-bold text-emerald-600 dark:text-emerald-400 select-all">
                              {s.temporary_password}
                            </span>
                            <button
                              type="button"
                              onClick={() => copySinglePassword(String(s.id), s.temporary_password)}
                              className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted transition cursor-pointer"
                              title="Copy Password"
                            >
                              {copiedId === String(s.id) ? (
                                <Check className="h-3 w-3 text-emerald-500" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        {/* Modal Footer Controls */}
        <div className="px-6 py-4 border-t border-border/70 bg-muted/20 flex items-center justify-between">
          {step === "upload" && (
            <>
              <button
                type="button"
                onClick={handleClose}
                className="px-4 py-2 text-xs font-semibold rounded-xl border border-border text-foreground hover:bg-muted transition-colors cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleValidateCSV}
                disabled={!selectedFile || validating}
                className="px-5 py-2 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50 shadow-sm"
              >
                {validating && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>{validating ? "Validating..." : "Validate CSV"}</span>
              </button>
            </>
          )}

          {step === "preview" && (
            <>
              <button
                type="button"
                onClick={() => setStep("upload")}
                className="px-4 py-2 text-xs font-semibold rounded-xl border border-border text-foreground hover:bg-muted transition-colors flex items-center gap-1.5 cursor-pointer"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Upload Different File</span>
              </button>
              {validationErrors.length === 0 && !fileError && effectiveValidCount > 0 ? (
                <button
                  type="button"
                  onClick={handleConfirmImport}
                  disabled={importing}
                  className="px-5 py-2 text-xs font-semibold rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white transition-all flex items-center gap-2 cursor-pointer shadow-md shadow-emerald-900/20"
                >
                  <span>Confirm & Provision ({effectiveValidCount} Students)</span>
                  <ArrowRight className="h-4 w-4" />
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setStep("upload")}
                  className="px-5 py-2 text-xs font-semibold rounded-xl bg-destructive text-destructive-foreground hover:bg-destructive/90 transition-all cursor-pointer shadow-sm"
                >
                  Fix Errors in CSV & Re-upload
                </button>
              )}
            </>
          )}

          {step === "summary" && (
            <div className="w-full flex justify-end">
              <button
                type="button"
                onClick={handleClose}
                className="px-6 py-2 text-xs font-semibold rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 transition-all cursor-pointer shadow-sm"
              >
                Done & Close
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
