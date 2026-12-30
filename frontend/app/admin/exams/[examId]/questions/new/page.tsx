"use client";

import { useState, useEffect, use } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { examsApi, QuestionType } from "@/lib/api";
import toast from "react-hot-toast";
import { ArrowLeft, BookOpen } from "lucide-react";
import UniversalQuestionBuilder, { QuestionDataToSave } from "@/components/UniversalQuestionBuilder";

export default function NewQuestionPage({
  params,
}: {
  params: Promise<{ examId: string }>;
}) {
  const resolvedParams = use(params);
  const examId = parseInt(resolvedParams.examId);
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialType = (searchParams?.get("type") as QuestionType) || undefined;

  const [exam, setExam] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    async function loadExam() {
      try {
        setLoading(true);
        const res = await examsApi.get(examId);
        const data = res.data.data || res.data;
        if (!data || !data.id) {
          toast.error("Examination not found");
          router.push("/admin/exams");
          return;
        }
        if (data.question_paper) {
          toast.error("Questions are locked to the approved question paper snapshot.");
          router.push(`/admin/exams/${examId}`);
          return;
        }
        setExam(data);
      } catch (err: any) {
        toast.error("Failed to load examination");
        router.push(`/admin/exams/${examId}`);
      } finally {
        setLoading(false);
      }
    }
    loadExam();
  }, [examId, router]);

  const handleSave = async (payload: QuestionDataToSave) => {
    try {
      setSubmitting(true);
      await examsApi.createQuestion(examId, payload);
      toast.success("Question added to examination successfully!");
      router.push(`/admin/exams/${examId}`);
    } catch (err: any) {
      const errorMsg =
        err.response?.data?.errors?.detail ||
        (typeof err.response?.data?.errors === "object"
          ? JSON.stringify(err.response.data.errors)
          : "Failed to create question");
      toast.error(errorMsg);
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="p-8 max-w-4xl mx-auto space-y-4">
        <div className="h-6 w-32 rounded-lg skeleton" />
        <div className="h-10 w-64 rounded-xl skeleton" />
        <div className="h-96 rounded-2xl skeleton" />
      </div>
    );
  }

  const nextOrder = (exam?.questions?.length || 0) + 1;

  return (
    <div className="p-8 max-w-5xl mx-auto">
      <Link
        href={`/admin/exams/${examId}`}
        className="inline-flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-slate-200 transition-colors mb-6"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Examination ({exam?.title || "Exam"})
      </Link>

      <div className="mb-6">
        <div className="flex items-center gap-2">
          <BookOpen className="w-5 h-5 text-blue-400" />
          <h1 className="text-2xl font-bold text-slate-100">Add Question to Examination</h1>
        </div>
        <p className="text-slate-400 mt-1 text-sm">
          Select any question type: Single Choice MCQ, Multiple Select, True/False, Fill in Blank, Short/Long Answer, Numerical, or Sandboxed Coding.
        </p>
      </div>

      <UniversalQuestionBuilder
        editingQuestion={null}
        initialQuestionType={initialType}
        nextOrder={nextOrder}
        onSave={handleSave}
        onCancel={() => router.push(`/admin/exams/${examId}`)}
        isSaving={submitting}
      />
    </div>
  );
}
