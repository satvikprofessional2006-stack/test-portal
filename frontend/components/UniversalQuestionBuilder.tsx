"use client";

import { useState, useEffect } from "react";
import {
  QuestionType,
  QuestionDifficulty,
  McqOption,
  FillBlankItem,
  UniversalTypeConfig,
} from "@/lib/api";
import toast from "react-hot-toast";
import {
  CheckSquare,
  ListOrdered,
  ToggleLeft,
  FormInput,
  FileText,
  AlignLeft,
  Hash,
  Code2,
  Database,
  Server,
  Plus,
  Trash2,
  AlertTriangle,
  HelpCircle,
  Eye,
  EyeOff,
  Layers,
  Sparkles,
  CheckCircle2,
  XCircle,
  FolderTree,
  FileCode,
  Lock,
  Unlock,
} from "lucide-react";

export const DEFAULT_DJANGO_STARTER_FILES = [
  {
    path: "manage.py",
    is_protected: true,
    content: `#!/usr/bin/env python\nimport os\nimport sys\n\ndef main():\n    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'project.settings')\n    try:\n        from django.core.management import execute_from_command_line\n    except ImportError as exc:\n        raise ImportError("Couldn't import Django.") from exc\n    execute_from_command_line(sys.argv)\n\nif __name__ == '__main__':\n    main()\n`,
  },
  {
    path: "project/settings.py",
    is_protected: true,
    content: `import os\nfrom pathlib import Path\n\nBASE_DIR = Path(__file__).resolve().parent.parent\nSECRET_KEY = 'ephemeral-in-memory-judge-key-not-for-production'\nDEBUG = True\nALLOWED_HOSTS = ['*']\n\nINSTALLED_APPS = [\n    'django.contrib.auth',\n    'django.contrib.contenttypes',\n    'django.contrib.sessions',\n    'django.contrib.messages',\n    'rest_framework',\n    'app',\n]\n\nDATABASES = {\n    'default': {\n        'ENGINE': 'django.db.backends.sqlite3',\n        'NAME': ':memory:',\n    }\n}\n\nROOT_URLCONF = 'project.urls'\nDEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'\nUSE_TZ = True\n`,
  },
  {
    path: "project/urls.py",
    is_protected: true,
    content: `from django.urls import path, include\n\nurlpatterns = [\n    path('', include('app.urls')),\n]\n`,
  },
  {
    path: "app/__init__.py",
    is_protected: true,
    content: ``,
  },
  {
    path: "app/models.py",
    is_protected: false,
    content: `from django.db import models\n\n# Create your database models here.\n`,
  },
  {
    path: "app/views.py",
    is_protected: false,
    content: `from django.shortcuts import render\nfrom rest_framework.views import APIView\nfrom rest_framework.response import Response\nfrom rest_framework import status\n\n# Create your API views here.\n`,
  },
  {
    path: "app/serializers.py",
    is_protected: false,
    content: `from rest_framework import serializers\n\n# Create your model serializers here.\n`,
  },
  {
    path: "app/urls.py",
    is_protected: false,
    content: `from django.urls import path\nfrom . import views\n\nurlpatterns = [\n    # Define URL routes here\n]\n`,
  },
];


export interface QuestionDataToSave {
  title: string;
  statement: string;
  order: number;
  marks: number;
  negative_marks?: number;
  difficulty?: QuestionDifficulty;
  explanation?: string;
  question_type: QuestionType;
  type_config: UniversalTypeConfig;
  // Coding-only fields
  time_limit_ms?: number;
  memory_limit_mb?: number;
  input_format?: string;
  output_format?: string;
  constraints?: string;
  notes?: string;
  sample_input?: string;
  sample_output?: string;
  sample_explanation?: string;
  allowed_languages?: string[];
  test_cases?: Array<{
    input_data: string;
    expected_output: string;
    is_hidden: boolean;
    explanation?: string;
    order?: number;
  }>;
}

export type { QuestionType };

export const DEFAULT_DJANGO_TEST_SUITE = `from django.test import TestCase

class TestApp(TestCase):
    def test_example(self):
        pass`;

export interface BuilderTestCase {
  input_data: string;
  schema_sql?: string;
  seed_sql?: string;
  expected_output: string;
  is_hidden: boolean;
  explanation?: string;
  is_legacy?: boolean;
}

export function createDefaultTestCase(
  type: QuestionType,
  isHidden: boolean = false
): BuilderTestCase {
  if (type === "sql") {
    return {
      input_data: "",
      schema_sql: "",
      seed_sql: "",
      expected_output: "",
      is_hidden: isHidden,
      explanation: isHidden ? "Hidden SQL grading test" : "Public sample SQL test",
      is_legacy: false,
    };
  }
  if (type === "django") {
    return {
      input_data: DEFAULT_DJANGO_TEST_SUITE,
      schema_sql: "",
      seed_sql: "",
      expected_output: "",
      is_hidden: isHidden,
      explanation: isHidden ? "Hidden grading test suite" : "Public sample test suite",
      is_legacy: false,
    };
  }
  // Standard coding
  return {
    input_data: isHidden ? "5\n10 20 30 40 50" : "4\n1 2 3 4",
    schema_sql: "",
    seed_sql: "",
    expected_output: isHidden ? "150" : "10",
    is_hidden: isHidden,
    explanation: isHidden ? "Hidden grading test case" : "Sample public test case",
    is_legacy: false,
  };
}

export function createDefaultTestCases(type: QuestionType): BuilderTestCase[] {
  if (!["coding", "sql", "django"].includes(type)) {
    return [];
  }
  return [
    createDefaultTestCase(type, false),
    createDefaultTestCase(type, true),
  ];
}

export function hydrateTestCases(
  editingQuestion: any,
  currentType: QuestionType
): BuilderTestCase[] {
  if (editingQuestion?.test_cases && editingQuestion.test_cases.length > 0) {
    return editingQuestion.test_cases.map((tc: any) => {
      let schema_sql = tc.schema_sql || "";
      let seed_sql = tc.seed_sql || "";
      let input_data = tc.input_data || "";
      let is_legacy = false;

      if (currentType === "sql") {
        if (!schema_sql && !seed_sql && input_data) {
          try {
            const parsed = JSON.parse(input_data);
            if (parsed && typeof parsed === "object" && (parsed.schema_sql !== undefined || parsed.seed_sql !== undefined)) {
              schema_sql = parsed.schema_sql || "";
              seed_sql = parsed.seed_sql || "";
              input_data = "";
            } else {
              is_legacy = true;
            }
          } catch {
            const upper = input_data.toUpperCase();
            if (
              upper.includes("CREATE") ||
              upper.includes("INSERT") ||
              upper.includes("SELECT") ||
              upper.includes("TABLE")
            ) {
              seed_sql = input_data;
              input_data = "";
            } else {
              is_legacy = true;
            }
          }
        } else if (schema_sql || seed_sql) {
          input_data = "";
        }
        return {
          input_data,
          schema_sql,
          seed_sql,
          expected_output: tc.expected_output || "",
          is_hidden: Boolean(tc.is_hidden),
          explanation: tc.explanation || "",
          is_legacy,
        };
      }

      if (currentType === "django") {
        if (
          input_data &&
          !input_data.includes("def ") &&
          !input_data.includes("class ") &&
          !input_data.includes("import ") &&
          !input_data.includes("test")
        ) {
          is_legacy = true;
        }
        return {
          input_data: input_data || DEFAULT_DJANGO_TEST_SUITE,
          schema_sql: "",
          seed_sql: "",
          expected_output: is_legacy ? (tc.expected_output || "") : "",
          is_hidden: Boolean(tc.is_hidden),
          explanation: tc.explanation || "",
          is_legacy,
        };
      }

      return {
        input_data,
        schema_sql: "",
        seed_sql: "",
        expected_output: tc.expected_output || "",
        is_hidden: Boolean(tc.is_hidden),
        explanation: tc.explanation || "",
        is_legacy: false,
      };
    });
  }

  return createDefaultTestCases(currentType);
}

interface UniversalQuestionBuilderProps {
  editingQuestion?: any | null;
  initialQuestionType?: QuestionType;
  nextOrder: number;
  onSave: (data: QuestionDataToSave) => Promise<void>;
  onCancel: () => void;
  isSaving: boolean;
}

const QUESTION_TYPES: Array<{
  type: QuestionType;
  label: string;
  icon: any;
  description: string;
  badgeColor: string;
}> = [
  {
    type: "mcq_single",
    label: "Single Choice / MCQ",
    icon: ListOrdered,
    description: "One correct option among multiple choices",
    badgeColor: "bg-purple-500/10 text-purple-400 border-purple-500/20",
  },
  {
    type: "mcq_multi",
    label: "Multiple Select",
    icon: CheckSquare,
    description: "One or more correct options with flexible scoring",
    badgeColor: "bg-amber-500/10 text-amber-400 border-amber-500/20",
  },
  {
    type: "true_false",
    label: "True / False",
    icon: ToggleLeft,
    description: "Binary truth evaluation statement",
    badgeColor: "bg-cyan-500/10 text-cyan-400 border-cyan-500/20",
  },
  {
    type: "fill_blank",
    label: "Fill in the Blank",
    icon: FormInput,
    description: "One or more missing terms with synonym support",
    badgeColor: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
  },
  {
    type: "short_answer",
    label: "Short Answer",
    icon: FileText,
    description: "Concise string match, keywords, or regex pattern",
    badgeColor: "bg-blue-500/10 text-blue-400 border-blue-500/20",
  },
  {
    type: "long_answer",
    label: "Long Answer",
    icon: AlignLeft,
    description: "Descriptive essay requiring manual faculty grading",
    badgeColor: "bg-indigo-500/10 text-indigo-400 border-indigo-500/20",
  },
  {
    type: "numerical",
    label: "Numerical",
    icon: Hash,
    description: "Numeric result with absolute or percentage tolerance",
    badgeColor: "bg-orange-500/10 text-orange-400 border-orange-500/20",
  },
  {
    type: "coding",
    label: "Coding",
    icon: Code2,
    description: "Algorithmic program tested via sandboxed test cases",
    badgeColor: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
  },
  {
    type: "sql",
    label: "SQL Query",
    icon: Database,
    description: "Relational query tested against ephemeral isolated database sandbox",
    badgeColor: "bg-teal-500/10 text-teal-400 border-teal-500/20",
  },
  {
    type: "django",
    label: "Django App",
    icon: Server,
    description: "Django framework project evaluated via automated test suite",
    badgeColor: "bg-emerald-600/10 text-emerald-300 border-emerald-600/20",
  },
];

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

function getNextUniqueId<T extends { id?: string }>(items: T[], prefix: string): string {
  const existingIds = new Set(items.map((item) => item.id).filter(Boolean) as string[]);
  let counter = 1;
  for (const item of items) {
    if (!item.id) continue;
    const match = item.id.match(new RegExp(`^${prefix}(\\d+)$`));
    if (match) {
      const num = parseInt(match[1], 10);
      if (num >= counter) {
        counter = num + 1;
      }
    }
  }
  while (existingIds.has(`${prefix}${counter}`)) {
    counter++;
  }
  return `${prefix}${counter}`;
}

function ensureUniqueIds<T extends { id?: string }>(items: T[], prefix: string): Array<T & { id: string }> {
  const seen = new Set<string>();
  let counter = 1;
  return items.map((item) => {
    let id = item.id ? String(item.id).trim() : "";
    if (!id || seen.has(id)) {
      while (seen.has(`${prefix}${counter}`)) {
        counter++;
      }
      id = `${prefix}${counter}`;
      counter++;
    }
    seen.add(id);
    return { ...item, id };
  });
}

export default function UniversalQuestionBuilder({
  editingQuestion,
  initialQuestionType,
  nextOrder,
  onSave,
  onCancel,
  isSaving,
}: UniversalQuestionBuilderProps) {
  // Shared Form State
  const effectiveInitialType: QuestionType =
    editingQuestion?.question_type || initialQuestionType || "coding";
  const [questionType, setQuestionType] = useState<QuestionType>(effectiveInitialType);
  const [title, setTitle] = useState(editingQuestion?.title || "");
  const [statement, setStatement] = useState(editingQuestion?.statement || "");
  const [order, setOrder] = useState<number>(editingQuestion?.order || nextOrder);
  const [marks, setMarks] = useState<number>(editingQuestion?.marks ?? 10);
  const [negativeMarks, setNegativeMarks] = useState<number>(
    editingQuestion?.negative_marks ?? 0
  );
  const [difficulty, setDifficulty] = useState<QuestionDifficulty>(
    (editingQuestion?.difficulty as QuestionDifficulty) || "MEDIUM"
  );
  const [explanation, setExplanation] = useState(editingQuestion?.explanation || "");

  // 1. MCQ Single State
  const [mcqOptions, setMcqOptions] = useState<McqOption[]>(() => {
    if (editingQuestion?.type_config?.options && editingQuestion.question_type === "mcq_single") {
      return ensureUniqueIds(editingQuestion.type_config.options, "opt_");
    }
    return [
      { id: "opt_1", text: "Option A", is_correct: true },
      { id: "opt_2", text: "Option B", is_correct: false },
      { id: "opt_3", text: "Option C", is_correct: false },
      { id: "opt_4", text: "Option D", is_correct: false },
    ];
  });
  const [mcqShuffle, setMcqShuffle] = useState<boolean>(
    editingQuestion?.type_config?.shuffle_options ?? false
  );

  // 2. MCQ Multi State
  const [multiOptions, setMultiOptions] = useState<McqOption[]>(() => {
    if (editingQuestion?.type_config?.options && editingQuestion.question_type === "mcq_multi") {
      return ensureUniqueIds(editingQuestion.type_config.options, "opt_");
    }
    return [
      { id: "opt_1", text: "Option A", is_correct: true },
      { id: "opt_2", text: "Option B", is_correct: true },
      { id: "opt_3", text: "Option C", is_correct: false },
      { id: "opt_4", text: "Option D", is_correct: false },
    ];
  });
  const [multiStrategy, setMultiStrategy] = useState<"all_or_nothing" | "proportional">(
    editingQuestion?.type_config?.scoring_strategy || "all_or_nothing"
  );
  const [multiShuffle, setMultiShuffle] = useState<boolean>(
    editingQuestion?.type_config?.shuffle_options ?? false
  );

  // 3. True / False State
  const [tfCorrect, setTfCorrect] = useState<boolean>(
    editingQuestion?.type_config?.correct_answer ?? true
  );

  // 4. Fill in the Blank State
  const [blanks, setBlanks] = useState<
    Array<{
      id: string;
      acceptedAnswersStr: string;
      case_sensitive: boolean;
      ignore_whitespace: boolean;
    }>
  >(() => {
    if (editingQuestion?.type_config?.blanks && editingQuestion.question_type === "fill_blank") {
      const mapped = editingQuestion.type_config.blanks.map((b: any, idx: number) => ({
        id: b.id || `blank_${idx + 1}`,
        acceptedAnswersStr: (b.accepted_answers || []).join(", "),
        case_sensitive: Boolean(b.case_sensitive),
        ignore_whitespace: b.ignore_whitespace !== false,
      }));
      return ensureUniqueIds(mapped, "blank_");
    }
    return [
      {
        id: "blank_1",
        acceptedAnswersStr: "compiler, compilation",
        case_sensitive: false,
        ignore_whitespace: true,
      },
    ];
  });

  // 5. Short Answer State
  const [shortStrategy, setShortStrategy] = useState<
    "exact_normalized" | "regex" | "contains_keywords"
  >(editingQuestion?.type_config?.match_strategy || "exact_normalized");
  const [shortAcceptedStr, setShortAcceptedStr] = useState<string>(() => {
    if (editingQuestion?.type_config?.accepted_answers) {
      return editingQuestion.type_config.accepted_answers.join(", ");
    }
    return "";
  });
  const [shortRegex, setShortRegex] = useState<string>(
    editingQuestion?.type_config?.regex_pattern || ""
  );
  const [shortKeywordsStr, setShortKeywordsStr] = useState<string>(() => {
    if (editingQuestion?.type_config?.keywords) {
      return editingQuestion.type_config.keywords.join(", ");
    }
    return "";
  });
  const [shortCaseSensitive, setShortCaseSensitive] = useState<boolean>(
    editingQuestion?.type_config?.case_sensitive ?? false
  );
  const [regexValid, setRegexValid] = useState<boolean>(true);

  // Check regex validity dynamically
  useEffect(() => {
    if (!shortRegex) {
      setRegexValid(true);
      return;
    }
    try {
      new RegExp(shortRegex);
      setRegexValid(true);
    } catch {
      setRegexValid(false);
    }
  }, [shortRegex]);

  // 6. Long Answer State
  const [minWords, setMinWords] = useState<number>(
    editingQuestion?.type_config?.min_words ?? 50
  );
  const [maxWords, setMaxWords] = useState<number>(
    editingQuestion?.type_config?.max_words ?? 500
  );
  const [rubricGuide, setRubricGuide] = useState<string>(
    editingQuestion?.type_config?.rubric_guide || ""
  );

  // 7. Numerical State
  const [numericCorrect, setNumericCorrect] = useState<string>(
    editingQuestion?.type_config?.correct_value !== undefined
      ? String(editingQuestion.type_config.correct_value)
      : "42"
  );
  const [numericTolerance, setNumericTolerance] = useState<string>(
    editingQuestion?.type_config?.tolerance !== undefined
      ? String(editingQuestion.type_config.tolerance)
      : "0.01"
  );
  const [numericTolType, setNumericTolType] = useState<"absolute" | "percentage">(
    editingQuestion?.type_config?.tolerance_type || "absolute"
  );
  const [numericUnit, setNumericUnit] = useState<string>(
    editingQuestion?.type_config?.unit || ""
  );

  // 8. Coding State
  const [timeLimitMs, setTimeLimitMs] = useState<number>(
    editingQuestion?.time_limit_ms ?? 2000
  );
  const [memoryLimitMb, setMemoryLimitMb] = useState<number>(
    editingQuestion?.memory_limit_mb ?? 256
  );
  const [inputFormat, setInputFormat] = useState<string>(
    editingQuestion?.input_format || ""
  );
  const [outputFormat, setOutputFormat] = useState<string>(
    editingQuestion?.output_format || ""
  );
  const [constraints, setConstraints] = useState<string>(
    editingQuestion?.constraints || ""
  );
  const [notes, setNotes] = useState<string>(editingQuestion?.notes || "");
  const [sampleInput, setSampleInput] = useState<string>(
    editingQuestion?.sample_input || ""
  );
  const [sampleOutput, setSampleOutput] = useState<string>(
    editingQuestion?.sample_output || ""
  );
  const [sampleExplanation, setSampleExplanation] = useState<string>(
    editingQuestion?.sample_explanation || ""
  );
  const [allowedLanguages, setAllowedLanguages] = useState<string[]>(
    editingQuestion?.allowed_languages || ["python", "javascript", "cpp"]
  );
  const [codingTestCases, setCodingTestCases] = useState<BuilderTestCase[]>(() => {
    return hydrateTestCases(editingQuestion, effectiveInitialType);
  });

  // 9. Scaffold & Starter Code State
  const [singleStarterCode, setSingleStarterCode] = useState<string>(() => {
    if (editingQuestion?.type_config?.starter_code) {
      const sc = editingQuestion.type_config.starter_code;
      if (typeof sc === "string") {
        if (effectiveInitialType === "sql" && (sc.includes("def ") || sc.includes("STUDENT_CODE") || sc.includes("python"))) {
          return "";
        }
        return sc;
      }
      if (effectiveInitialType === "sql") {
        const sqlCode = sc.sql || sc.default || "";
        if (sqlCode.includes("def ") || sqlCode.includes("STUDENT_CODE") || sqlCode.includes("python")) {
          return "";
        }
        return sqlCode;
      }
      if (effectiveInitialType === "django") {
        return "";
      }
      return sc.python || sc.python3 || sc.default || Object.values(sc)[0] || "";
    }
    return "";
  });
  const [singleStarterLang, setSingleStarterLang] = useState<string>(
    effectiveInitialType === "sql" ? "sql" : "python"
  );

  const [djangoProjectFiles, setDjangoProjectFiles] = useState<
    Array<{ path: string; content: string; is_protected: boolean }>
  >(() => {
    if (editingQuestion?.type_config?.starter_files && Array.isArray(editingQuestion.type_config.starter_files)) {
      return editingQuestion.type_config.starter_files;
    }
    return DEFAULT_DJANGO_STARTER_FILES;
  });
  const [activeDjangoFile, setActiveDjangoFile] = useState<string>("app/models.py");
  const [newFilePath, setNewFilePath] = useState<string>("");
  const [isAddingFile, setIsAddingFile] = useState<boolean>(false);
  const [scaffoldPreviewMode, setScaffoldPreviewMode] = useState<boolean>(false);

  const activeDjangoFileObj = djangoProjectFiles.find((f) => f.path === activeDjangoFile) || djangoProjectFiles[0];

  const updateActiveDjangoFileContent = (content: string) => {
    setDjangoProjectFiles((prev) =>
      prev.map((f) => (f.path === activeDjangoFile ? { ...f, content } : f))
    );
  };

  const handleImportDjangoFolder = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const fileList = Array.from(e.target.files || []);
    e.target.value = "";
    if (fileList.length === 0) return;

    const ignoredSegments = new Set(["__pycache__", ".git", "node_modules", ".venv", "venv", ".vscode"]);
    const allowedExt = /\.(py|html|htm|css|js|ts|json|txt|md|cfg|ini|yml|yaml|sql|xml|svg)$/i;
    const imported: Array<{ path: string; content: string; is_protected: boolean }> = [];

    for (const file of fileList) {
      const rawRel = (file as any).webkitRelativePath || file.name;
      // Strip the top-level selected folder name so paths match project root
      const parts = rawRel.split("/");
      const relPath = parts.length > 1 ? parts.slice(1).join("/") : parts[0];
      if (!relPath || parts.some((p: string) => ignoredSegments.has(p))) continue;
      if (!allowedExt.test(relPath)) continue;
      if (file.size > 262144) continue;
      if (imported.length >= 50) break;
      try {
        const content = await file.text();
        imported.push({ path: relPath, content, is_protected: false });
      } catch {}
    }

    if (imported.length === 0) {
      toast.error("No valid source files found in the selected folder.");
      return;
    }

    setDjangoProjectFiles(imported);
    setActiveDjangoFile(imported[0].path);
    toast.success(`Imported ${imported.length} project file(s) from folder.`);
  };

  const toggleDjangoFileProtected = (path: string) => {
    setDjangoProjectFiles((prev) =>
      prev.map((f) => (f.path === path ? { ...f, is_protected: !f.is_protected } : f))
    );
  };

  const handleAddNewDjangoFile = () => {
    const trimmed = newFilePath.trim().replace(/\\/g, "/").replace(/^\/+/, "");
    if (!trimmed) {
      toast.error("Please enter a valid relative file path.");
      return;
    }
    if (djangoProjectFiles.some((f) => f.path === trimmed)) {
      toast.error(`File '${trimmed}' already exists.`);
      return;
    }
    setDjangoProjectFiles((prev) => [
      ...prev,
      { path: trimmed, content: "", is_protected: false },
    ]);
    setActiveDjangoFile(trimmed);
    setNewFilePath("");
    setIsAddingFile(false);
    toast.success(`Added file: ${trimmed}`);
  };

  const handleRemoveDjangoFile = (path: string) => {
    if (["manage.py", "project/settings.py", "project/urls.py"].includes(path)) {
      toast.error("Essential Django configuration files cannot be removed.");
      return;
    }
    setDjangoProjectFiles((prev) => prev.filter((f) => f.path !== path));
    if (activeDjangoFile === path) {
      setActiveDjangoFile("app/models.py");
    }
    toast.success(`Removed: ${path}`);
  };

  // Switch Question Type handler — resets/normalizes test case structure & starter profiles cleanly
  const handleTypeSelect = (newType: QuestionType) => {
    if (newType === questionType) return;
    const oldType = questionType;
    setQuestionType(newType);

    // 1. Reset test cases to clean type-aware defaults across question type transitions
    if (
      ["sql", "django", "coding"].includes(newType) ||
      ["sql", "django", "coding"].includes(oldType)
    ) {
      setCodingTestCases(createDefaultTestCases(newType));
    }

    // 2. Starter code, project scaffold, and language profile normalization
    if (newType === "sql") {
      setSingleStarterLang("sql");
      // Never leak Python or generic coding boilerplate into SQL
      if (
        singleStarterCode.includes("def ") ||
        singleStarterCode.includes("STUDENT_CODE") ||
        singleStarterCode.includes("import ") ||
        singleStarterCode.includes("class ") ||
        oldType === "coding" ||
        oldType === "django"
      ) {
        setSingleStarterCode("");
      }
    } else if (newType === "django") {
      setSingleStarterLang("python");
      setSingleStarterCode("");
      // Reset Django project files to default scaffold if transitioning into Django fresh
      if (!editingQuestion || editingQuestion.question_type !== "django") {
        setDjangoProjectFiles(DEFAULT_DJANGO_STARTER_FILES);
        setActiveDjangoFile("app/models.py");
      }
    } else if (newType === "coding") {
      setSingleStarterLang("python");
      if (
        oldType === "sql" ||
        oldType === "django" ||
        singleStarterCode.includes("SELECT") ||
        singleStarterCode.includes("CREATE") ||
        singleStarterCode.includes("INSERT") ||
        singleStarterCode.includes("--")
      ) {
        setSingleStarterCode("");
      }
    } else {
      setSingleStarterCode("");
    }
  };

  // MCQ Helpers
  const addMcqOption = () => {
    const nextId = getNextUniqueId(mcqOptions, "opt_");
    setMcqOptions([...mcqOptions, { id: nextId, text: `Option ${String.fromCharCode(65 + mcqOptions.length)}`, is_correct: false }]);
  };

  const removeMcqOption = (idx: number) => {
    if (mcqOptions.length <= 2) {
      toast.error("MCQ questions require at least 2 options.");
      return;
    }
    const updated = mcqOptions.filter((_, i) => i !== idx);
    // If the removed option was the correct one, make the first option correct
    if (mcqOptions[idx].is_correct && updated.length > 0) {
      updated[0].is_correct = true;
    }
    setMcqOptions(updated);
  };

  const setMcqCorrect = (idx: number) => {
    setMcqOptions(
      mcqOptions.map((opt, i) => ({
        ...opt,
        is_correct: i === idx,
      }))
    );
  };

  // Multi Select Helpers
  const addMultiOption = () => {
    const nextId = getNextUniqueId(multiOptions, "opt_");
    setMultiOptions([...multiOptions, { id: nextId, text: `Option ${String.fromCharCode(65 + multiOptions.length)}`, is_correct: false }]);
  };

  const removeMultiOption = (idx: number) => {
    if (multiOptions.length <= 2) {
      toast.error("Multiple select questions require at least 2 options.");
      return;
    }
    setMultiOptions(multiOptions.filter((_, i) => i !== idx));
  };

  const toggleMultiCorrect = (idx: number) => {
    setMultiOptions(
      multiOptions.map((opt, i) =>
        i === idx ? { ...opt, is_correct: !opt.is_correct } : opt
      )
    );
  };

  // Blank Helpers
  const addBlank = () => {
    const nextId = getNextUniqueId(blanks, "blank_");
    setBlanks([
      ...blanks,
      {
        id: nextId,
        acceptedAnswersStr: "",
        case_sensitive: false,
        ignore_whitespace: true,
      },
    ]);
  };

  const removeBlank = (idx: number) => {
    if (blanks.length <= 1) {
      toast.error("Fill in the blank requires at least 1 blank.");
      return;
    }
    setBlanks(blanks.filter((_, i) => i !== idx));
  };

  // Test Case Helpers (Coding / SQL / Django)
  const addTestCase = (hidden: boolean) => {
    setCodingTestCases((prev) => [
      ...prev,
      createDefaultTestCase(questionType, hidden),
    ]);
  };

  const removeTestCase = (idx: number) => {
    setCodingTestCases(codingTestCases.filter((_, i) => i !== idx));
  };

  // Form Validation & Submission
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!title.trim()) {
      toast.error("Question title is required.");
      return;
    }
    if (!statement.trim()) {
      toast.error("Question statement is required.");
      return;
    }
    if (marks <= 0) {
      toast.error("Marks must be greater than zero.");
      return;
    }

    let builtTypeConfig: UniversalTypeConfig = {};

    // Validate type-specific data
    if (questionType === "mcq_single") {
      if (mcqOptions.length < 2) {
        toast.error("Single Choice MCQ requires at least 2 options.");
        return;
      }
      for (const opt of mcqOptions) {
        if (!opt.text.trim()) {
          toast.error("All MCQ option choices must have non-empty text.");
          return;
        }
      }
      const correctCount = mcqOptions.filter((o) => o.is_correct).length;
      if (correctCount !== 1) {
        toast.error("Please mark exactly ONE correct answer for Single Choice MCQ.");
        return;
      }
      builtTypeConfig = {
        options: ensureUniqueIds(
          mcqOptions.map((o) => ({
            id: o.id.trim(),
            text: o.text.trim(),
            is_correct: Boolean(o.is_correct),
          })),
          "opt_"
        ),
        shuffle_options: mcqShuffle,
      };
    } else if (questionType === "mcq_multi") {
      if (multiOptions.length < 2) {
        toast.error("Multiple Select requires at least 2 options.");
        return;
      }
      for (const opt of multiOptions) {
        if (!opt.text.trim()) {
          toast.error("All option choices must have non-empty text.");
          return;
        }
      }
      const correctCount = multiOptions.filter((o) => o.is_correct).length;
      if (correctCount < 1) {
        toast.error("Please mark at least ONE correct answer for Multiple Select.");
        return;
      }
      builtTypeConfig = {
        options: ensureUniqueIds(
          multiOptions.map((o) => ({
            id: o.id.trim(),
            text: o.text.trim(),
            is_correct: Boolean(o.is_correct),
          })),
          "opt_"
        ),
        scoring_strategy: multiStrategy,
        shuffle_options: multiShuffle,
      };
    } else if (questionType === "true_false") {
      builtTypeConfig = {
        correct_answer: tfCorrect,
      };
    } else if (questionType === "fill_blank") {
      if (blanks.length === 0) {
        toast.error("At least one blank is required.");
        return;
      }
      const parsedBlanks: FillBlankItem[] = [];
      for (let i = 0; i < blanks.length; i++) {
        const b = blanks[i];
        const answers = b.acceptedAnswersStr
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        if (answers.length === 0) {
          toast.error(`Blank #${i + 1} must have at least one accepted answer.`);
          return;
        }
        parsedBlanks.push({
          id: b.id.trim() || `blank_${i + 1}`,
          accepted_answers: answers,
          case_sensitive: b.case_sensitive,
          ignore_whitespace: b.ignore_whitespace,
        });
      }
      builtTypeConfig = {
        blanks: ensureUniqueIds(parsedBlanks, "blank_"),
      };
    } else if (questionType === "short_answer") {
      if (shortStrategy === "exact_normalized") {
        const answers = shortAcceptedStr
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        if (answers.length === 0) {
          toast.error("Please enter at least one accepted answer.");
          return;
        }
        builtTypeConfig = {
          match_strategy: "exact_normalized",
          accepted_answers: answers,
          case_sensitive: shortCaseSensitive,
        };
      } else if (shortStrategy === "regex") {
        if (!shortRegex.trim()) {
          toast.error("Please provide a valid regex pattern.");
          return;
        }
        if (!regexValid) {
          toast.error("Regex syntax is invalid. Please correct the pattern.");
          return;
        }
        builtTypeConfig = {
          match_strategy: "regex",
          regex_pattern: shortRegex.trim(),
          case_sensitive: shortCaseSensitive,
        };
      } else if (shortStrategy === "contains_keywords") {
        const kws = shortKeywordsStr
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        if (kws.length === 0) {
          toast.error("Please enter at least one required keyword.");
          return;
        }
        builtTypeConfig = {
          match_strategy: "contains_keywords",
          keywords: kws,
          case_sensitive: shortCaseSensitive,
        };
      }
    } else if (questionType === "long_answer") {
      if (minWords < 0 || maxWords < minWords) {
        toast.error("Max words must be greater than or equal to min words.");
        return;
      }
      builtTypeConfig = {
        min_words: minWords,
        max_words: maxWords,
        rubric_guide: rubricGuide.trim(),
      };
    } else if (questionType === "numerical") {
      const val = parseFloat(numericCorrect);
      if (isNaN(val) || !isFinite(val)) {
        toast.error("Correct value must be a finite number.");
        return;
      }
      const tol = parseFloat(numericTolerance);
      if (isNaN(tol) || tol < 0 || !isFinite(tol)) {
        toast.error("Tolerance must be a non-negative number.");
        return;
      }
      builtTypeConfig = {
        correct_value: val,
        tolerance: tol,
        tolerance_type: numericTolType,
        unit: numericUnit.trim() || undefined,
      };
    } else if (questionType === "django") {
      const editableCount = djangoProjectFiles.filter((f) => !f.is_protected).length;
      if (editableCount === 0) {
        toast.error("At least one project file must be marked editable for candidates.");
        return;
      }
      builtTypeConfig = {
        scaffold_mode: "multi_file",
        starter_files: djangoProjectFiles,
        submission_constraints: {
          max_files: 50,
          max_file_size_bytes: 262144,
          max_total_size_bytes: 1048576,
          max_path_length: 200,
          max_directory_depth: 5,
          allowed_extensions: [".py", ".html", ".css", ".js", ".json", ".txt", ".sql", ".md"],
          allow_file_creation: false,
        },
      };
    } else if (questionType === "sql") {
      // SQL: single-file scaffold for the student query editor
      builtTypeConfig = {
        scaffold_mode: "single_file",
        starter_code: singleStarterCode.trim()
          ? {
              sql: singleStarterCode,
              default: singleStarterCode,
            }
          : { sql: "-- Write your SQL query here\nSELECT * FROM ...;", default: "-- Write your SQL query here\nSELECT * FROM ...;" },
      };
    } else if (questionType === "coding") {
      builtTypeConfig = {
        scaffold_mode: "single_file",
        starter_code: singleStarterCode.trim()
          ? {
              [singleStarterLang || "python"]: singleStarterCode,
              default: singleStarterCode,
            }
          : {},
      };
    }

    // Build test_cases payload — SQL uses JSON-encoded fixture in input_data
    let finalTestCases: QuestionDataToSave["test_cases"] = [];
    if (questionType === "sql") {
      finalTestCases = codingTestCases
        .filter((tc) => {
          // A SQL test case needs at least a schema or seed SQL
          const hasFixture = (tc.schema_sql || "").trim() || (tc.seed_sql || "").trim();
          return hasFixture || tc.expected_output.trim();
        })
        .map((tc, idx) => ({
          input_data:
            tc.schema_sql !== undefined || tc.seed_sql !== undefined
              ? JSON.stringify({
                  schema_sql: (tc.schema_sql || "").trim(),
                  seed_sql: (tc.seed_sql || "").trim(),
                })
              : tc.input_data,
          expected_output: tc.expected_output.trim(),
          is_hidden: tc.is_hidden,
          explanation: tc.explanation || "",
          order: idx + 1,
        }));
    } else if (questionType === "django") {
      finalTestCases = codingTestCases
        .filter((tc) => tc.input_data.trim())
        .map((tc, idx) => ({
          input_data: tc.input_data,
          expected_output: "",  // Django judge doesn't use expected_output
          is_hidden: tc.is_hidden,
          explanation: tc.explanation || "",
          order: idx + 1,
        }));
    } else {
      finalTestCases = codingTestCases.filter(
        (tc) => tc.input_data.trim() && tc.expected_output.trim()
      );
    }

    const payload: QuestionDataToSave = {
      title: title.trim(),
      statement: statement.trim(),
      order,
      marks: Number(marks),
      negative_marks: Number(negativeMarks) || 0,
      difficulty,
      explanation: explanation.trim(),
      question_type: questionType,
      type_config: builtTypeConfig,
      ...(["coding", "sql", "django"].includes(questionType)
        ? {
            time_limit_ms: Number(timeLimitMs) || 2000,
            memory_limit_mb: Number(memoryLimitMb) || 256,
            // Input/output format descriptions — only meaningful for coding questions
            input_format: questionType === "coding" ? inputFormat.trim() : "",
            output_format: questionType === "coding" ? outputFormat.trim() : "",
            constraints: constraints.trim(),
            notes: notes.trim(),
            // Sample I/O — only meaningful for coding
            sample_input: questionType === "coding" ? sampleInput.trim() : "",
            sample_output: questionType === "coding" ? sampleOutput.trim() : "",
            sample_explanation: questionType === "coding" ? sampleExplanation.trim() : "",
            allowed_languages:
              questionType === "sql"
                ? ["sql"]
                : questionType === "django"
                ? ["django"]
                : allowedLanguages,
            test_cases: finalTestCases,
          }
        : {
            time_limit_ms: 2000,
            memory_limit_mb: 256,
          }),
    };

    await onSave(payload);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4 overflow-y-auto">
      <div className="bg-[#0b1329] border border-[#1e2d47] w-full max-w-4xl rounded-2xl shadow-2xl overflow-hidden my-8 flex flex-col max-h-[92vh]">
        {/* Modal Header */}
        <div className="p-5 border-b border-[#1e2d47] bg-[#0d1733] flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-lg font-bold text-slate-100 flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-blue-400" />
              {editingQuestion ? `Edit Question: ${editingQuestion.title}` : "Add Universal Question"}
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Select question type, configure automated or manual evaluation rules, and set scoring.
            </p>
          </div>
          <button
            type="button"
            onClick={onCancel}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-white/5 transition-colors cursor-pointer"
          >
            <XCircle className="w-5 h-5" />
          </button>
        </div>

        {/* Modal Form Body */}
        <form onSubmit={handleSubmit} className="p-6 overflow-y-auto space-y-6 flex-1 text-xs">
          {/* 1. Question Type Selector */}
          <div>
            <label className="text-xs font-semibold text-slate-300 block mb-2 uppercase tracking-wider">
              1. Question Type <span className="text-rose-400">*</span>
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {QUESTION_TYPES.map((qt) => {
                const Icon = qt.icon;
                const isSelected = questionType === qt.type;
                return (
                  <button
                    key={qt.type}
                    type="button"
                    onClick={() => handleTypeSelect(qt.type)}
                    className={`p-3 rounded-xl border text-left transition-all cursor-pointer flex flex-col justify-between ${
                      isSelected
                        ? "bg-blue-600/20 border-blue-500 shadow-md shadow-blue-500/10 text-white"
                        : "bg-[#0f172a] border-[#1e2d47] text-slate-400 hover:border-slate-600 hover:text-slate-200"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <Icon className={`w-4 h-4 ${isSelected ? "text-blue-400" : "text-slate-400"}`} />
                      {isSelected && <CheckCircle2 className="w-3.5 h-3.5 text-blue-400" />}
                    </div>
                    <span className="font-semibold text-xs text-slate-200 block">{qt.label}</span>
                    <span className="text-[10px] text-slate-400 mt-1 leading-tight line-clamp-2">
                      {qt.description}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 2. Shared Fields */}
          <div className="space-y-4 pt-2 border-t border-[#1e2d47]">
            <h3 className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
              2. Shared Metadata & Scoring
            </h3>

            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
              <div className="sm:col-span-2">
                <label className="font-semibold text-slate-300">
                  Question Title <span className="text-rose-400">*</span>
                </label>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Inversion Count in an Array"
                  className="w-full mt-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="font-semibold text-slate-300">
                  Marks <span className="text-rose-400">*</span>
                </label>
                <input
                  type="number"
                  min={1}
                  max={200}
                  step={0.5}
                  required
                  value={marks}
                  onChange={(e) => setMarks(Number(e.target.value))}
                  className="w-full mt-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="font-semibold text-slate-300">Negative Marks</label>
                <input
                  type="number"
                  min={0}
                  max={100}
                  step={0.25}
                  value={negativeMarks}
                  onChange={(e) => setNegativeMarks(Number(e.target.value))}
                  className="w-full mt-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="font-semibold text-slate-300">Difficulty</label>
                <select
                  value={difficulty}
                  onChange={(e) => setDifficulty(e.target.value as QuestionDifficulty)}
                  className="w-full mt-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500"
                >
                  <option value="EASY">Easy</option>
                  <option value="MEDIUM">Medium</option>
                  <option value="HARD">Hard</option>
                </select>
              </div>

              <div>
                <label className="font-semibold text-slate-300">Question Order #</label>
                <input
                  type="number"
                  min={1}
                  value={order}
                  onChange={(e) => setOrder(Number(e.target.value))}
                  className="w-full mt-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500"
                />
              </div>

              <div>
                <label className="font-semibold text-slate-300">Faculty Explanation (Optional)</label>
                <input
                  type="text"
                  value={explanation}
                  onChange={(e) => setExplanation(e.target.value)}
                  placeholder="Rationale shown after grades release"
                  className="w-full mt-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500"
                />
              </div>
            </div>

            <div>
              <label className="font-semibold text-slate-300">
                Problem Statement / Prompt <span className="text-rose-400">*</span>
              </label>
              <textarea
                rows={3}
                required
                value={statement}
                onChange={(e) => setStatement(e.target.value)}
                placeholder="State the question clearly..."
                className="w-full mt-1 px-3 py-2 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none focus:border-blue-500 leading-relaxed font-mono"
              />
            </div>
          </div>

          {/* 3. Type-Specific Configuration */}
          <div className="p-4 rounded-2xl bg-[#080d1a] border border-[#1e2d47] space-y-4">
            {/* MCQ Single Choice */}
            {questionType === "mcq_single" && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="font-semibold text-slate-200 flex items-center gap-2">
                    <ListOrdered className="w-4 h-4 text-purple-400" /> Single Choice Options
                  </h4>
                  <div className="flex items-center gap-3">
                    <label className="flex items-center gap-1.5 text-slate-400 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={mcqShuffle}
                        onChange={(e) => setMcqShuffle(e.target.checked)}
                        className="rounded border-slate-700 bg-slate-800 text-blue-500"
                      />
                      Shuffle options for students
                    </label>
                    <button
                      type="button"
                      onClick={addMcqOption}
                      className="px-2.5 py-1 text-xs font-semibold bg-blue-500/10 text-blue-400 hover:bg-blue-500/20 border border-blue-500/30 rounded-lg transition-all flex items-center gap-1 cursor-pointer"
                    >
                      <Plus className="w-3 h-3" /> Add Option
                    </button>
                  </div>
                </div>

                <p className="text-[11px] text-slate-400">
                  Select the radio button on the option that is the <strong>correct answer</strong>.
                </p>

                <div className="space-y-2">
                  {mcqOptions.map((opt, idx) => (
                    <div
                      key={opt.id ? `mcq-opt-${opt.id}-${idx}` : `mcq-opt-${idx}`}
                      className={`p-2.5 rounded-xl border flex items-center gap-3 transition-colors ${
                        opt.is_correct
                          ? "bg-emerald-950/20 border-emerald-500/40"
                          : "bg-[#0d1424] border-[#1e2d47]"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => setMcqCorrect(idx)}
                        className={`w-5 h-5 rounded-full border flex items-center justify-center transition-colors cursor-pointer shrink-0 ${
                          opt.is_correct
                            ? "border-emerald-500 bg-emerald-500 text-white"
                            : "border-slate-600 bg-slate-800 text-transparent hover:border-slate-400"
                        }`}
                        title="Mark as correct answer"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                      </button>

                      <span className="font-mono text-slate-500 w-6 shrink-0">
                        {String.fromCharCode(65 + idx)}.
                      </span>

                      <input
                        type="text"
                        value={opt.text}
                        onChange={(e) => {
                          const updated = [...mcqOptions];
                          updated[idx].text = e.target.value;
                          setMcqOptions(updated);
                        }}
                        placeholder={`Option ${String.fromCharCode(65 + idx)} text`}
                        className="flex-1 bg-transparent border-0 text-slate-200 focus:outline-none text-xs"
                      />

                      {opt.is_correct && (
                        <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 shrink-0">
                          Correct Answer
                        </span>
                      )}

                      <button
                        type="button"
                        onClick={() => removeMcqOption(idx)}
                        className="p-1 text-slate-500 hover:text-rose-400 transition-colors cursor-pointer shrink-0"
                        title="Delete option"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* MCQ Multiple Select */}
            {questionType === "mcq_multi" && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="font-semibold text-slate-200 flex items-center gap-2">
                    <CheckSquare className="w-4 h-4 text-amber-400" /> Multiple Select Options
                  </h4>
                  <div className="flex items-center gap-3">
                    <label className="flex items-center gap-1.5 text-slate-400 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={multiShuffle}
                        onChange={(e) => setMultiShuffle(e.target.checked)}
                        className="rounded border-slate-700 bg-slate-800 text-blue-500"
                      />
                      Shuffle options
                    </label>
                    <button
                      type="button"
                      onClick={addMultiOption}
                      className="px-2.5 py-1 text-xs font-semibold bg-blue-500/10 text-blue-400 hover:bg-blue-500/20 border border-blue-500/30 rounded-lg transition-all flex items-center gap-1 cursor-pointer"
                    >
                      <Plus className="w-3 h-3" /> Add Option
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  <div>
                    <label className="font-semibold text-slate-300">Scoring Strategy</label>
                    <select
                      value={multiStrategy}
                      onChange={(e) =>
                        setMultiStrategy(e.target.value as "all_or_nothing" | "proportional")
                      }
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none"
                    >
                      <option value="all_or_nothing">All or Nothing (Full credit only on exact match)</option>
                      <option value="proportional">Proportional (Partial marks per correct option)</option>
                    </select>
                  </div>
                </div>

                <p className="text-[11px] text-slate-400">
                  Check all options that are <strong>correct answers</strong> (minimum 1 required).
                </p>

                <div className="space-y-2">
                  {multiOptions.map((opt, idx) => (
                    <div
                      key={opt.id ? `multi-opt-${opt.id}-${idx}` : `multi-opt-${idx}`}
                      className={`p-2.5 rounded-xl border flex items-center gap-3 transition-colors ${
                        opt.is_correct
                          ? "bg-amber-950/20 border-amber-500/40"
                          : "bg-[#0d1424] border-[#1e2d47]"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => toggleMultiCorrect(idx)}
                        className={`w-5 h-5 rounded-md border flex items-center justify-center transition-colors cursor-pointer shrink-0 ${
                          opt.is_correct
                            ? "border-amber-500 bg-amber-500 text-white"
                            : "border-slate-600 bg-slate-800 text-transparent hover:border-slate-400"
                        }`}
                        title="Toggle correct answer"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                      </button>

                      <span className="font-mono text-slate-500 w-6 shrink-0">
                        {String.fromCharCode(65 + idx)}.
                      </span>

                      <input
                        type="text"
                        value={opt.text}
                        onChange={(e) => {
                          const updated = [...multiOptions];
                          updated[idx].text = e.target.value;
                          setMultiOptions(updated);
                        }}
                        placeholder={`Option ${String.fromCharCode(65 + idx)} text`}
                        className="flex-1 bg-transparent border-0 text-slate-200 focus:outline-none text-xs"
                      />

                      {opt.is_correct && (
                        <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20 shrink-0">
                          Correct
                        </span>
                      )}

                      <button
                        type="button"
                        onClick={() => removeMultiOption(idx)}
                        className="p-1 text-slate-500 hover:text-rose-400 transition-colors cursor-pointer shrink-0"
                        title="Delete option"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* True / False */}
            {questionType === "true_false" && (
              <div className="space-y-3">
                <h4 className="font-semibold text-slate-200 flex items-center gap-2">
                  <ToggleLeft className="w-4 h-4 text-cyan-400" /> True / False Configuration
                </h4>
                <p className="text-[11px] text-slate-400">
                  Select the correct boolean value for the statement above:
                </p>

                <div className="grid grid-cols-2 gap-4 max-w-md">
                  <button
                    type="button"
                    onClick={() => setTfCorrect(true)}
                    className={`p-3 rounded-xl border flex items-center justify-center gap-2 font-semibold transition-all cursor-pointer ${
                      tfCorrect === true
                        ? "bg-emerald-500/20 border-emerald-500 text-emerald-300"
                        : "bg-[#0d1424] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                    }`}
                  >
                    <CheckCircle2 className="w-4 h-4" /> True (Correct Answer)
                  </button>

                  <button
                    type="button"
                    onClick={() => setTfCorrect(false)}
                    className={`p-3 rounded-xl border flex items-center justify-center gap-2 font-semibold transition-all cursor-pointer ${
                      tfCorrect === false
                        ? "bg-rose-500/20 border-rose-500 text-rose-300"
                        : "bg-[#0d1424] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                    }`}
                  >
                    <XCircle className="w-4 h-4" /> False (Correct Answer)
                  </button>
                </div>
              </div>
            )}

            {/* Fill in the Blank */}
            {questionType === "fill_blank" && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="font-semibold text-slate-200 flex items-center gap-2">
                    <FormInput className="w-4 h-4 text-emerald-400" /> Fill in the Blank Management
                  </h4>
                  <button
                    type="button"
                    onClick={addBlank}
                    className="px-2.5 py-1 text-xs font-semibold bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20 border border-emerald-500/30 rounded-lg transition-all flex items-center gap-1 cursor-pointer"
                  >
                    <Plus className="w-3 h-3" /> Add Blank
                  </button>
                </div>

                <p className="text-[11px] text-slate-400">
                  Define the accepted answers for each blank. Use comma-separated values for acceptable synonyms.
                </p>

                <div className="space-y-3">
                  {blanks.map((b, idx) => (
                    <div
                      key={b.id ? `blank-${b.id}-${idx}` : `blank-${idx}`}
                      className="p-3 rounded-xl bg-[#0d1424] border border-[#1e2d47] space-y-2.5"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-emerald-400 flex items-center gap-1.5">
                          Blank #{idx + 1}
                        </span>
                        <button
                          type="button"
                          onClick={() => removeBlank(idx)}
                          className="p-1 text-slate-500 hover:text-rose-400 transition-colors cursor-pointer"
                          title="Remove blank"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      <div>
                        <label className="text-[11px] text-slate-400">Accepted Answers (comma-separated synonyms)</label>
                        <input
                          type="text"
                          value={b.acceptedAnswersStr}
                          onChange={(e) => {
                            const updated = [...blanks];
                            updated[idx].acceptedAnswersStr = e.target.value;
                            setBlanks(updated);
                          }}
                          placeholder="e.g. compilation, compiler, compile"
                          className="w-full mt-1 px-3 py-1.5 bg-[#080d1a] border border-[#1e2d47] rounded-lg text-slate-200 focus:outline-none text-xs font-mono"
                        />
                      </div>

                      <div className="flex items-center gap-4 text-[11px] text-slate-400">
                        <label className="flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={b.case_sensitive}
                            onChange={(e) => {
                              const updated = [...blanks];
                              updated[idx].case_sensitive = e.target.checked;
                              setBlanks(updated);
                            }}
                            className="rounded border-slate-700 bg-slate-800 text-emerald-500"
                          />
                          Case Sensitive
                        </label>

                        <label className="flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={b.ignore_whitespace}
                            onChange={(e) => {
                              const updated = [...blanks];
                              updated[idx].ignore_whitespace = e.target.checked;
                              setBlanks(updated);
                            }}
                            className="rounded border-slate-700 bg-slate-800 text-emerald-500"
                          />
                          Ignore Extra Whitespace
                        </label>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Short Answer */}
            {questionType === "short_answer" && (
              <div className="space-y-3">
                <h4 className="font-semibold text-slate-200 flex items-center gap-2">
                  <FileText className="w-4 h-4 text-blue-400" /> Short Answer Configuration
                </h4>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="font-semibold text-slate-300">Match Strategy</label>
                    <select
                      value={shortStrategy}
                      onChange={(e) =>
                        setShortStrategy(
                          e.target.value as "exact_normalized" | "regex" | "contains_keywords"
                        )
                      }
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none"
                    >
                      <option value="exact_normalized">Exact Normalized (Trims whitespace & checks synonyms)</option>
                      <option value="regex">Regular Expression (Pattern match)</option>
                      <option value="contains_keywords">Contains Keywords (All keywords required)</option>
                    </select>
                  </div>

                  <div className="flex items-end pb-1.5">
                    <label className="flex items-center gap-1.5 text-slate-400 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={shortCaseSensitive}
                        onChange={(e) => setShortCaseSensitive(e.target.checked)}
                        className="rounded border-slate-700 bg-slate-800 text-blue-500"
                      />
                      Case Sensitive Evaluation
                    </label>
                  </div>
                </div>

                {shortStrategy === "exact_normalized" && (
                  <div>
                    <label className="font-semibold text-slate-300">
                      Accepted Answers (comma-separated)
                    </label>
                    <input
                      type="text"
                      value={shortAcceptedStr}
                      onChange={(e) => setShortAcceptedStr(e.target.value)}
                      placeholder="e.g. polymorphism, dynamic binding"
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                    />
                  </div>
                )}

                {shortStrategy === "regex" && (
                  <div>
                    <div className="flex items-center justify-between">
                      <label className="font-semibold text-slate-300">Regex Pattern</label>
                      <span
                        className={`text-[10px] font-semibold px-2 py-0.5 rounded-md ${
                          regexValid
                            ? "bg-emerald-500/10 text-emerald-400"
                            : "bg-rose-500/10 text-rose-400"
                        }`}
                      >
                        {regexValid ? "Valid Regular Expression" : "Invalid Pattern Syntax"}
                      </span>
                    </div>
                    <input
                      type="text"
                      value={shortRegex}
                      onChange={(e) => setShortRegex(e.target.value)}
                      placeholder="e.g. ^(O\(n\)|linear)$"
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                    />
                  </div>
                )}

                {shortStrategy === "contains_keywords" && (
                  <div>
                    <label className="font-semibold text-slate-300">
                      Required Keywords (comma-separated)
                    </label>
                    <input
                      type="text"
                      value={shortKeywordsStr}
                      onChange={(e) => setShortKeywordsStr(e.target.value)}
                      placeholder="e.g. encapsulation, abstraction, class"
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                    />
                  </div>
                )}
              </div>
            )}

            {/* Long Answer */}
            {questionType === "long_answer" && (
              <div className="space-y-3">
                <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-2.5 text-amber-300">
                  <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                  <div className="text-[11px] leading-relaxed">
                    <strong>Manual Evaluation Required:</strong> This question type yields subjective essays and is not auto-graded. Faculty will review and assign marks upon exam completion.
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="font-semibold text-slate-300">Minimum Words</label>
                    <input
                      type="number"
                      min={0}
                      value={minWords}
                      onChange={(e) => setMinWords(Number(e.target.value))}
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="font-semibold text-slate-300">Maximum Words</label>
                    <input
                      type="number"
                      min={10}
                      value={maxWords}
                      onChange={(e) => setMaxWords(Number(e.target.value))}
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label className="font-semibold text-slate-300">Rubric / Grading Guide (Faculty Only)</label>
                  <textarea
                    rows={3}
                    value={rubricGuide}
                    onChange={(e) => setRubricGuide(e.target.value)}
                    placeholder="Describe points breakdown, key concepts expected, and grading guidelines..."
                    className="w-full mt-1 px-3 py-2 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none text-xs"
                  />
                </div>
              </div>
            )}

            {/* Numerical */}
            {questionType === "numerical" && (
              <div className="space-y-3">
                <h4 className="font-semibold text-slate-200 flex items-center gap-2">
                  <Hash className="w-4 h-4 text-orange-400" /> Numerical Answer Configuration
                </h4>

                <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                  <div className="sm:col-span-2">
                    <label className="font-semibold text-slate-300">
                      Correct Value <span className="text-rose-400">*</span>
                    </label>
                    <input
                      type="number"
                      step="any"
                      required
                      value={numericCorrect}
                      onChange={(e) => setNumericCorrect(e.target.value)}
                      placeholder="e.g. 3.14159"
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                    />
                  </div>

                  <div>
                    <label className="font-semibold text-slate-300">Tolerance (±)</label>
                    <input
                      type="number"
                      step="any"
                      min={0}
                      required
                      value={numericTolerance}
                      onChange={(e) => setNumericTolerance(e.target.value)}
                      placeholder="0.01"
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                    />
                  </div>

                  <div>
                    <label className="font-semibold text-slate-300">Tolerance Type</label>
                    <select
                      value={numericTolType}
                      onChange={(e) => setNumericTolType(e.target.value as "absolute" | "percentage")}
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none"
                    >
                      <option value="absolute">Absolute (± val)</option>
                      <option value="percentage">Percentage (± %)</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="font-semibold text-slate-300">Unit Suffix (Optional)</label>
                  <input
                    type="text"
                    value={numericUnit}
                    onChange={(e) => setNumericUnit(e.target.value)}
                    placeholder="e.g. m/s, kg, Joules"
                    className="w-full max-w-xs mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                  />
                </div>
              </div>
            )}

            {/* Coding / SQL / Django */}
            {["coding", "sql", "django"].includes(questionType) && (
              <div className="space-y-4">
                <h4 className="font-semibold text-slate-200 flex items-center gap-2">
                  {questionType === "sql" ? (
                    <><Database className="w-4 h-4 text-teal-400" /> Database Query Constraints & Test Fixtures</>
                  ) : questionType === "django" ? (
                    <><Server className="w-4 h-4 text-emerald-400" /> Django Application Constraints & Test Cases</>
                  ) : (
                    <><Code2 className="w-4 h-4 text-emerald-400" /> Programming Constraints & Test Cases</>
                  )}
                </h4>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="font-semibold text-slate-300">Time Limit (ms)</label>
                    <input
                      type="number"
                      min={500}
                      max={15000}
                      step={500}
                      value={timeLimitMs}
                      onChange={(e) => setTimeLimitMs(Number(e.target.value))}
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                    />
                  </div>

                  <div>
                    <label className="font-semibold text-slate-300">Memory Limit (MB)</label>
                    <input
                      type="number"
                      min={64}
                      max={1024}
                      step={64}
                      value={memoryLimitMb}
                      onChange={(e) => setMemoryLimitMb(Number(e.target.value))}
                      className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono"
                    />
                  </div>
                </div>

                {/* Input/Output Format — only for standard coding questions */}
                {questionType === "coding" && (
                  <>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div>
                        <label className="font-semibold text-slate-300">Input Format</label>
                        <textarea
                          rows={2}
                          value={inputFormat}
                          onChange={(e) => setInputFormat(e.target.value)}
                          placeholder="e.g. First line contains N..."
                          className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono text-[11px]"
                        />
                      </div>

                      <div>
                        <label className="font-semibold text-slate-300">Output Format</label>
                        <textarea
                          rows={2}
                          value={outputFormat}
                          onChange={(e) => setOutputFormat(e.target.value)}
                          placeholder="e.g. Print single integer..."
                          className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono text-[11px]"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div>
                        <label className="font-semibold text-slate-300">Sample Input</label>
                        <textarea
                          rows={2}
                          value={sampleInput}
                          onChange={(e) => setSampleInput(e.target.value)}
                          className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono text-[11px]"
                        />
                      </div>

                      <div>
                        <label className="font-semibold text-slate-300">Sample Output</label>
                        <textarea
                          rows={2}
                          value={sampleOutput}
                          onChange={(e) => setSampleOutput(e.target.value)}
                          className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono text-[11px]"
                        />
                      </div>
                    </div>
                  </>
                )}

                <div>
                  <label className="font-semibold text-slate-300">Constraints / Notes</label>
                  <input
                    type="text"
                    value={constraints}
                    onChange={(e) => setConstraints(e.target.value)}
                    placeholder={questionType === "sql" ? "e.g. Tables will always be populated" : questionType === "django" ? "e.g. Use Django ORM only" : "e.g. 1 <= N <= 10^5"}
                    className="w-full mt-1 px-3 py-1.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 focus:outline-none font-mono text-[11px]"
                  />
                </div>

                {/* Allowed Languages */}
                <div>
                  <label className="font-semibold text-slate-300 block mb-1.5">
                    Permitted Execution Profile
                  </label>
                  {questionType === "sql" ? (
                    <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold bg-teal-500/20 border border-teal-500 text-teal-300">
                      <Database className="w-3.5 h-3.5" />
                      SQL / MySQL (Isolated Sandboxed DB)
                    </div>
                  ) : questionType === "django" ? (
                    <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600/20 border border-emerald-500 text-emerald-300">
                      <Server className="w-3.5 h-3.5" />
                      Django Framework (Automated Test Runner)
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {AVAILABLE_LANGUAGES.map((lang) => {
                        const isAllowed = allowedLanguages.includes(lang.id);
                        return (
                          <button
                            key={lang.id}
                            type="button"
                            onClick={() => {
                              setAllowedLanguages(
                                isAllowed
                                  ? allowedLanguages.filter((l) => l !== lang.id)
                                  : [...allowedLanguages, lang.id]
                              );
                            }}
                            className={`px-3 py-1 rounded-lg text-xs font-semibold border transition-all cursor-pointer ${
                              isAllowed
                                ? "bg-blue-600/20 border-blue-500 text-blue-300"
                                : "bg-[#0d1424] border-[#1e2d47] text-slate-400 hover:border-slate-600"
                            }`}
                          >
                            {lang.label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* ─── Faculty Starter Code & Project Scaffold ─── */}
                {questionType === "django" ? (
                  <div className="space-y-3 pt-3 border-t border-[#1e2d47]">
                    <div className="flex items-center justify-between">
                      <div>
                        <h5 className="font-semibold text-slate-200 flex items-center gap-2">
                          <FolderTree className="w-4 h-4 text-emerald-400" />
                          Django Multi-File Project Scaffold
                        </h5>
                        <p className="text-[11px] text-slate-400">
                          Configure project files. Mark protected files (read-only for candidates) vs editable files (where candidates write models, views, etc.).
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setScaffoldPreviewMode(!scaffoldPreviewMode)}
                        className={`px-3 py-1.5 rounded-lg text-xs font-semibold border flex items-center gap-1.5 transition-all cursor-pointer ${
                          scaffoldPreviewMode
                            ? "bg-amber-500/20 text-amber-300 border-amber-500/40"
                            : "bg-[#0d1424] text-slate-300 border-[#1e2d47] hover:border-slate-500"
                        }`}
                      >
                        <Eye className="w-3.5 h-3.5 shrink-0" />
                        <span className="whitespace-nowrap">{scaffoldPreviewMode ? "Exit Preview" : "Preview"}</span>
                      </button>
                      {editingQuestion?.id ? (
                        <a
                          href={`/admin/papers/${editingQuestion.paper || 0}/author/${editingQuestion.id}`}
                          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border bg-blue-600/20 text-blue-300 border-blue-500/40 hover:bg-blue-600/30 transition-all cursor-pointer whitespace-nowrap"
                        >
                          <Code2 className="w-3.5 h-3.5" /> Open in VS Code
                        </a>
                      ) : (
                        <button
                          type="button"
                          onClick={async () => {
                            toast.loading("Saving draft question...", { id: "open-vscode" });
                            try {
                              await onSave({
                                title: title.trim() || "Untitled Django Question",
                                statement: statement.trim() || "Build the Django application as instructed.",
                                question_type: "django",
                                order: nextOrder || 1,
                                marks: Number(marks) || 10,
                                type_config: {
                                  scaffold_mode: "multi_file",
                                  starter_files: djangoProjectFiles,
                                },
                              });
                              toast.success("Draft saved! Click Edit → Open in VS Code.", { id: "open-vscode" });
                            } catch {
                              toast.error("Please fill required fields and save first.", { id: "open-vscode" });
                            }
                          }}
                          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border bg-blue-600/20 text-blue-300 border-blue-500/40 hover:bg-blue-600/30 transition-all cursor-pointer whitespace-nowrap"
                        >
                          <Code2 className="w-3.5 h-3.5" /> Open in VS Code
                        </button>
                      )}
                    </div>

                    {/* Project File Manager */}
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3 bg-[#080d1a] border border-[#1e2d47] rounded-xl p-3 min-h-[300px]">
                      {/* File Tree / Explorer */}
                      <div className="space-y-1.5 border-r border-[#1e2d47] pr-3 md:col-span-1">
                        <div className="flex items-center justify-between pb-1.5 border-b border-[#1e2d47]">
                          <span className="text-[11px] uppercase tracking-wider text-slate-400 font-bold flex items-center gap-1.5">
                            <FileCode className="w-3.5 h-3.5 text-blue-400" /> Project Tree
                          </span>
                          {!scaffoldPreviewMode && (
                            <div className="flex items-center gap-2">
                              <label className="text-[11px] font-semibold text-blue-400 hover:text-blue-300 flex items-center gap-1 cursor-pointer">
                                <span>Import Folder</span>
                                <input
                                  type="file"
                                  // @ts-ignore webkitdirectory is supported by all modern browsers
                                  webkitdirectory=""
                                  multiple
                                  className="hidden"
                                  onChange={handleImportDjangoFolder}
                                />
                              </label>
                              <button
                                type="button"
                                onClick={() => setIsAddingFile(true)}
                                className="text-[11px] font-semibold text-emerald-400 hover:text-emerald-300 flex items-center gap-0.5 cursor-pointer"
                              >
                                <Plus className="w-3 h-3" /> New
                              </button>
                            </div>
                          )}
                        </div>

                        {isAddingFile && (
                          <div className="p-2 rounded-lg bg-[#0d1424] border border-[#1e2d47] space-y-2">
                            <input
                              type="text"
                              placeholder="e.g. templates/index.html"
                              value={newFilePath}
                              onChange={(e) => setNewFilePath(e.target.value)}
                              className="w-full px-2 py-1 bg-[#080d1a] border border-[#1e2d47] rounded text-slate-200 text-xs font-mono focus:outline-none"
                            />
                            <div className="flex justify-end gap-1.5">
                              <button
                                type="button"
                                onClick={() => { setIsAddingFile(false); setNewFilePath(""); }}
                                className="px-2 py-0.5 text-[10px] text-slate-400 hover:text-slate-200"
                              >
                                Cancel
                              </button>
                              <button
                                type="button"
                                onClick={handleAddNewDjangoFile}
                                className="px-2 py-0.5 text-[10px] bg-emerald-600 hover:bg-emerald-500 text-white rounded font-semibold"
                              >
                                Add File
                              </button>
                            </div>
                          </div>
                        )}

                        <div className="space-y-1 max-h-[260px] overflow-y-auto">
                          {djangoProjectFiles.map((file) => {
                            const isActive = activeDjangoFile === file.path;
                            return (
                              <div
                                key={file.path}
                                onClick={() => setActiveDjangoFile(file.path)}
                                className={`p-2 rounded-lg flex items-center justify-between gap-1 text-xs cursor-pointer transition-all ${
                                  isActive
                                    ? "bg-blue-600/20 border border-blue-500/40 text-blue-200 font-medium"
                                    : "bg-[#0d1424] hover:bg-[#111a2e] text-slate-300 border border-transparent"
                                }`}
                              >
                                <div className="flex items-center gap-2 truncate">
                                  {file.is_protected ? (
                                    <span title="Protected File (Read-Only for Candidate)">
                                      <Lock className="w-3 h-3 text-amber-400 shrink-0" />
                                    </span>
                                  ) : (
                                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" title="Editable File" />
                                  )}
                                  <span className="truncate font-mono text-[11px]">{file.path}</span>
                                </div>

                                {!scaffoldPreviewMode && (
                                  <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                                    <button
                                      type="button"
                                      onClick={() => toggleDjangoFileProtected(file.path)}
                                      title={file.is_protected ? "Click to mark editable" : "Click to mark protected"}
                                      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold cursor-pointer ${
                                        file.is_protected
                                          ? "text-amber-400 hover:bg-amber-400/10"
                                          : "text-emerald-400 hover:bg-emerald-400/10"
                                      }`}
                                    >
                                      {file.is_protected ? "Protected" : "Editable"}
                                    </button>
                                    {!["manage.py", "project/settings.py", "project/urls.py", "app/models.py", "app/views.py"].includes(file.path) && (
                                      <button
                                        type="button"
                                        onClick={() => handleRemoveDjangoFile(file.path)}
                                        className="text-slate-500 hover:text-rose-400 p-0.5"
                                      >
                                        <Trash2 className="w-3 h-3" />
                                      </button>
                                    )}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>

                      {/* Active File Editor */}
                      <div className="md:col-span-2 flex flex-col space-y-2">
                        <div className="flex items-center justify-between pb-1 border-b border-[#1e2d47]">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs text-slate-200 font-semibold">{activeDjangoFile}</span>
                            {activeDjangoFileObj?.is_protected ? (
                              <span className="px-2 py-0.5 rounded text-[10px] bg-amber-500/10 text-amber-400 border border-amber-500/20 font-semibold flex items-center gap-1">
                                <Lock className="w-2.5 h-2.5" /> Protected (Read-Only)
                              </span>
                            ) : (
                              <span className="px-2 py-0.5 rounded text-[10px] bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-semibold">
                                Candidate Editable
                              </span>
                            )}
                          </div>
                          {scaffoldPreviewMode && (
                            <span className="text-[10px] text-amber-400/80 font-mono">
                              [Student View - {activeDjangoFileObj?.is_protected ? "Locked" : "Editable"}]
                            </span>
                          )}
                        </div>

                        <textarea
                          rows={11}
                          value={activeDjangoFileObj?.content || ""}
                          readOnly={scaffoldPreviewMode && activeDjangoFileObj?.is_protected}
                          onChange={(e) => updateActiveDjangoFileContent(e.target.value)}
                          placeholder={`Enter initial content for ${activeDjangoFile}...`}
                          className={`w-full flex-1 p-2.5 bg-[#0d1424] border border-[#1e2d47] rounded-xl text-slate-200 font-mono text-[11px] focus:outline-none focus:border-blue-500 leading-relaxed resize-none ${
                            scaffoldPreviewMode && activeDjangoFileObj?.is_protected ? "opacity-75 cursor-not-allowed bg-[#080d1a]" : ""
                          }`}
                        />
                      </div>
                    </div>
                  </div>
                ) : questionType === "sql" ? (
                  <div className="space-y-3 pt-3 border-t border-[#1e2d47]">
                    <div className="flex items-center justify-between">
                      <div>
                        <h5 className="font-semibold text-slate-200 flex items-center gap-2">
                          <Database className="w-4 h-4 text-cyan-400" />
                          SQL Query Starter Template (Optional)
                        </h5>
                        <p className="text-[11px] text-slate-400">
                          Initial query template or comments prefilled in the candidate&apos;s SQL query editor.
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="px-2.5 py-1 bg-cyan-500/10 text-cyan-300 border border-cyan-500/20 rounded-lg text-xs font-mono font-semibold">
                          SQL / MySQL
                        </span>
                      </div>
                    </div>

                    <textarea
                      rows={5}
                      value={singleStarterCode}
                      onChange={(e) => setSingleStarterCode(e.target.value)}
                      placeholder={"-- Write your SQL query here\nSELECT * FROM ...;"}
                      className="w-full p-2.5 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 font-mono text-xs focus:outline-none focus:border-cyan-500 leading-relaxed"
                    />
                  </div>
                ) : questionType === "coding" ? (
                  <div className="space-y-3 pt-3 border-t border-[#1e2d47]">
                    <div className="flex items-center justify-between">
                      <div>
                        <h5 className="font-semibold text-slate-200 flex items-center gap-2">
                          <Code2 className="w-4 h-4 text-emerald-400" />
                          Starter Code & Scaffold (Optional)
                        </h5>
                        <p className="text-[11px] text-slate-400">
                          Initial boilerplate shown to candidates. Use <code className="text-amber-400"># STUDENT_CODE_START</code> and <code className="text-amber-400"># STUDENT_CODE_END</code> to lock outer driver or test harness code.
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <select
                          value={singleStarterLang}
                          onChange={(e) => setSingleStarterLang(e.target.value)}
                          className="px-2.5 py-1 bg-[#0d1424] border border-[#1e2d47] rounded-lg text-slate-200 text-xs font-mono focus:outline-none"
                        >
                          <option value="python">Python</option>
                          <option value="javascript">JavaScript</option>
                          <option value="cpp">C++</option>
                          <option value="java">Java</option>
                        </select>
                        <button
                          type="button"
                          onClick={() => setScaffoldPreviewMode(!scaffoldPreviewMode)}
                          className={`px-3 py-1 rounded-lg text-xs font-semibold border flex items-center gap-1.5 transition-all cursor-pointer ${
                            scaffoldPreviewMode
                              ? "bg-amber-500/20 text-amber-300 border-amber-500/40"
                              : "bg-[#0d1424] text-slate-300 border-[#1e2d47] hover:border-slate-500"
                          }`}
                        >
                          <Eye className="w-3.5 h-3.5" />
                          {scaffoldPreviewMode ? "Exit Preview" : "Candidate Preview"}
                        </button>
                      </div>
                    </div>

                    <textarea
                      rows={7}
                      value={singleStarterCode}
                      onChange={(e) => setSingleStarterCode(e.target.value)}
                      placeholder={`def solve(arr, target):\n    # STUDENT_CODE_START\n    # TODO: Candidate logic\n    pass\n    # STUDENT_CODE_END\n\nif __name__ == '__main__':\n    # Protected driver logic`}
                      className="w-full p-2.5 bg-[#080d1a] border border-[#1e2d47] rounded-xl text-slate-200 font-mono text-xs focus:outline-none focus:border-blue-500 leading-relaxed"
                    />
                  </div>
                ) : null}

                {/* Test Cases List */}
                <div className="space-y-3 pt-2 border-t border-[#1e2d47]">
                  <div className="flex items-center justify-between">
                    <h5 className="font-semibold text-slate-300">
                      {questionType === "django"
                        ? "Automated Django Test Cases"
                        : questionType === "sql"
                        ? `SQL Evaluation Fixtures (${codingTestCases.length})`
                        : `Initial Test Cases (${codingTestCases.length})`}
                    </h5>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => addTestCase(false)}
                        className="px-2.5 py-1 text-xs font-semibold bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20 border border-emerald-500/30 rounded-lg transition-all flex items-center gap-1 cursor-pointer"
                      >
                        <Plus className="w-3 h-3" /> Public Sample
                      </button>
                      <button
                        type="button"
                        onClick={() => addTestCase(true)}
                        className="px-2.5 py-1 text-xs font-semibold bg-purple-500/10 text-purple-400 hover:bg-purple-500/20 border border-purple-500/30 rounded-lg transition-all flex items-center gap-1 cursor-pointer"
                      >
                        <Plus className="w-3 h-3" /> Hidden Test
                      </button>
                    </div>
                  </div>

                  <div className="space-y-2">
                    {codingTestCases.map((tc, idx) => (
                      <div
                        key={idx}
                        className="p-3 rounded-xl bg-[#0d1424] border border-[#1e2d47] space-y-2 text-xs"
                      >
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-slate-500">#{idx + 1}</span>
                            {tc.is_hidden ? (
                              <span className="px-1.5 py-0.5 rounded bg-purple-500/10 text-purple-400 border border-purple-500/20 text-[10px] font-semibold flex items-center gap-1">
                                <EyeOff className="w-3 h-3" /> Hidden Test
                              </span>
                            ) : (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-[10px] font-semibold flex items-center gap-1">
                                <Eye className="w-3 h-3" /> Public Sample
                              </span>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() => removeTestCase(idx)}
                            className="text-slate-500 hover:text-rose-400 p-1 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        {/* Legacy unconverted data alert */}
                        {tc.is_legacy && (
                          <div className="p-2 bg-amber-500/10 border border-amber-500/30 rounded-lg text-amber-300 text-[11px] space-y-1.5">
                            <div className="flex items-center gap-1.5">
                              <AlertTriangle className="w-3.5 h-3.5 shrink-0 text-amber-400" />
                              <span>
                                {questionType === "sql"
                                  ? "Legacy test case format detected with generic stdin text. Please review and enter Schema SQL, Seed SQL, and Expected Result below."
                                  : questionType === "django"
                                  ? "Legacy test case format detected with generic stdin text. Please provide executable Django TestCase code below."
                                  : "Legacy test case format detected."}
                              </span>
                            </div>
                            {tc.input_data && (
                              <div className="p-1.5 bg-[#080d1a] border border-amber-500/20 rounded font-mono text-[10px] text-slate-300">
                                <span className="text-amber-400 block font-semibold mb-0.5">Legacy Raw Input Data (Preserved):</span>
                                <pre className="whitespace-pre-wrap">{tc.input_data}</pre>
                              </div>
                            )}
                          </div>
                        )}

                        {/* ── SQL-specific fixture fields ── */}
                        {questionType === "sql" ? (
                          <div className="space-y-2 font-mono text-[11px]">
                            <div>
                              <span className="text-teal-400 block mb-0.5 font-semibold">Schema SQL:</span>
                              <textarea
                                rows={3}
                                value={tc.schema_sql || ""}
                                placeholder={"CREATE TABLE employees (\n  id INT PRIMARY KEY,\n  name VARCHAR(100),\n  salary DECIMAL(10,2)\n);"}
                                onChange={(e) => {
                                  const updated = [...codingTestCases];
                                  updated[idx] = { ...updated[idx], schema_sql: e.target.value };
                                  setCodingTestCases(updated);
                                }}
                                className="w-full p-2 bg-[#080d1a] border border-teal-900/40 rounded-lg text-slate-200 focus:outline-none focus:border-teal-500/60"
                              />
                            </div>
                            <div>
                              <span className="text-blue-400 block mb-0.5 font-semibold">Seed / Fixture SQL:</span>
                              <textarea
                                rows={3}
                                value={tc.seed_sql || ""}
                                placeholder={"INSERT INTO employees VALUES (1, 'Alice', 75000), (2, 'Bob', 90000);"}
                                onChange={(e) => {
                                  const updated = [...codingTestCases];
                                  updated[idx] = { ...updated[idx], seed_sql: e.target.value };
                                  setCodingTestCases(updated);
                                }}
                                className="w-full p-2 bg-[#080d1a] border border-blue-900/40 rounded-lg text-slate-200 focus:outline-none focus:border-blue-500/60"
                              />
                            </div>
                            <div>
                              <span className="text-emerald-400 block mb-0.5 font-semibold">Expected Result:</span>
                              <textarea
                                rows={2}
                                value={tc.expected_output}
                                placeholder={"name|salary\nBob|90000.00"}
                                onChange={(e) => {
                                  const updated = [...codingTestCases];
                                  updated[idx] = { ...updated[idx], expected_output: e.target.value };
                                  setCodingTestCases(updated);
                                }}
                                className="w-full p-2 bg-[#080d1a] border border-emerald-900/40 rounded-lg text-emerald-300 focus:outline-none focus:border-emerald-500/60"
                              />
                            </div>
                          </div>
                        ) : questionType === "django" ? (
                          /* ── Django: only test suite code, NO expected outcome field ── */
                          <div className="font-mono text-[11px]">
                            <span className="text-emerald-400 block mb-0.5 font-semibold">Test Suite Code (app/tests.py):</span>
                            <textarea
                              rows={6}
                              value={tc.input_data}
                              placeholder={"from django.test import TestCase\n\nclass TestApp(TestCase):\n    def test_example(self):\n        pass"}
                              onChange={(e) => {
                                const updated = [...codingTestCases];
                                updated[idx] = { ...updated[idx], input_data: e.target.value };
                                setCodingTestCases(updated);
                              }}
                              className="w-full p-2 bg-[#080d1a] border border-emerald-900/40 rounded-lg text-slate-200 focus:outline-none focus:border-emerald-500/60"
                            />
                            <p className="text-slate-500 mt-1 text-[10px]">The judge executes <code className="text-emerald-400">python manage.py test app</code> inside the sandbox. All <code className="text-emerald-400">TestCase</code> classes will be evaluated.</p>
                          </div>
                        ) : (
                          /* ── Standard coding: Input Data + Expected Output ── */
                          <div className="grid grid-cols-2 gap-2 font-mono text-[11px]">
                            <div>
                              <span className="text-slate-500 block mb-0.5">Input Data:</span>
                              <textarea
                                rows={2}
                                value={tc.input_data}
                                placeholder="1 2 3"
                                onChange={(e) => {
                                  const updated = [...codingTestCases];
                                  updated[idx] = { ...updated[idx], input_data: e.target.value };
                                  setCodingTestCases(updated);
                                }}
                                className="w-full p-2 bg-[#080d1a] border border-[#1e2d47] rounded-lg text-slate-200 focus:outline-none"
                              />
                            </div>
                            <div>
                              <span className="text-slate-500 block mb-0.5">Expected Output:</span>
                              <textarea
                                rows={2}
                                value={tc.expected_output}
                                placeholder="42"
                                onChange={(e) => {
                                  const updated = [...codingTestCases];
                                  updated[idx] = { ...updated[idx], expected_output: e.target.value };
                                  setCodingTestCases(updated);
                                }}
                                className="w-full p-2 bg-[#080d1a] border border-[#1e2d47] rounded-lg text-emerald-400 focus:outline-none"
                              />
                            </div>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Form Action Footer */}
          <div className="flex items-center justify-end gap-3 pt-4 border-t border-[#1e2d47]">
            <button
              type="button"
              onClick={onCancel}
              className="px-4 py-2 text-xs font-semibold text-slate-400 hover:text-slate-200 transition-colors cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className="flex items-center gap-1.5 px-5 py-2.5 rounded-xl text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white transition-all shadow-md shadow-blue-900/30 cursor-pointer disabled:opacity-50"
            >
              {isSaving ? "Saving Question..." : editingQuestion ? "Update Question" : "Save Question to Paper"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
