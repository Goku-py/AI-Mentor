import { useState, useEffect, useRef, useCallback } from "react";
import type {
  Issue,
  MismatchInfo,
  AnalyzeResponse,
  AiMentorStatus,
  ExecutionResult,
} from "../types";
import { DEFAULT_CODE, EXTENSION_MAP, MAX_CODE_CHARS, MAX_FILE_SIZE, SUPPORTED_LANGUAGES } from "../types";
import { analyzeCode } from "../services/api";
import { showToast } from "../components/Toast";
import { readStorage, writeStorage } from "../utils/storage";

const inferAiMentorStatus = (feedback: string): AiMentorStatus => {
  if (feedback === "AI_MENTOR_DISABLED") return "disabled";
  if (feedback === "AI_MENTOR_QUOTA_EXCEEDED") return "quota_exceeded";
  if (feedback === "AI_MENTOR_BAD_RESPONSE") return "bad_response";
  if (feedback === "AI_MENTOR_API_ERROR" || feedback === "AI_MENTOR_API_DISABLED") return "api_error";
  return "ok";
};

const hasExecutionError = (execution: ExecutionResult | null | undefined): boolean => {
  if (!execution) return false;
  const error = execution.error;
  return Boolean(error && (typeof error !== "object" || Object.keys(error).length > 0));
};

const formatExecutionError = (execution: ExecutionResult | null | undefined, fallback = "An execution error occurred."): string => {
  if (!execution) return fallback;
  const error = execution.error;
  if (error?.type === "SandboxUnavailable") {
    return [
      "Sandbox unavailable: Docker is not available for code execution on this server.",
      error.explanation || "Production must run untrusted code inside Docker.",
      "For local development, start Docker and ensure the daemon is running.",
    ].join("\n");
  }
  if (error?.type === "ToolNotFound") {
    return [
      "Required language toolchain is not installed on this server.",
      error.explanation || "Install the runtime/compiler for the selected language and try again.",
    ].join("\n");
  }
  return execution.stderr || error?.message || fallback;
};

export interface UseCodeReturn {
  code: string;
  language: string;
  isAnalyzing: boolean;
  errorLine: number | null;
  output: string;
  errorMsg: string;
  mentorFeedback: string;
  aiMentorStatus: AiMentorStatus;
  issues: Issue[];
  mismatchInfo: MismatchInfo | null;
  editorWrapperRef: React.RefObject<HTMLDivElement>;
  fileInputRef: React.RefObject<HTMLInputElement>;
  setCode: (code: string) => void;
  setLanguage: (lang: string) => void;
  handleLanguageChange: (newLang: string, keepCurrentCode?: boolean) => void;
  cycleLanguage: () => void;
  handleRun: () => Promise<void>;
  clearOutput: () => void;
  clearMismatch: () => void;
  handleFileChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
}

const draftStorageKey = (language: string) => `aiMentorDraftCode:${language}`;
const EMPTY_DRAFT_SENTINEL = "\u0000AI_MENTOR_EMPTY_DRAFT";

function readLanguageDraft(language: string): string | null {
  const saved = readStorage(draftStorageKey(language));
  if (saved === EMPTY_DRAFT_SENTINEL) return "";
  // Empty values written by the earlier language-switch behavior were not
  // intentional per-language drafts; let those users see the starter sample.
  return saved ? saved : null;
}

function writeLanguageDraft(language: string, code: string): void {
  writeStorage(draftStorageKey(language), code || EMPTY_DRAFT_SENTINEL);
}

function loadDraft(): { code: string; language: string } {
  const storedLanguage = readStorage("aiMentorDraftLanguage");
  const language = SUPPORTED_LANGUAGES.some((l) => l.id === storedLanguage)
    ? (storedLanguage as string)
    : "python";
  const legacyDraft = readStorage("aiMentorDraftCode");
  return {
    language,
    code: readLanguageDraft(language)
      ?? (storedLanguage === language && legacyDraft ? legacyDraft : null)
      ?? DEFAULT_CODE[language]
      ?? DEFAULT_CODE.python,
  };
}

export function useCode(): UseCodeReturn {
  const [initialDraft] = useState(loadDraft);
  const [code, setCode] = useState<string>(initialDraft.code);
  const [language, setLanguage] = useState<string>(initialDraft.language);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [errorLine, setErrorLine] = useState<number | null>(null);
  const [output, setOutput] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [mentorFeedback, setMentorFeedback] = useState("");
  const [aiMentorStatus, setAiMentorStatus] = useState<AiMentorStatus>("ok");
  const [issues, setIssues] = useState<Issue[]>([]);
  const [mismatchInfo, setMismatchInfo] = useState<MismatchInfo | null>(null);
  const editorWrapperRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Abort in-flight request on unmount
  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  // Debounce: a 100 KB document must not synchronously hit localStorage on
  // every keystroke. 250 ms is short enough to survive an accidental reload.
  useEffect(() => {
    const timer = setTimeout(() => {
      writeStorage("aiMentorDraftCode", code);
      writeStorage("aiMentorDraftLanguage", language);
      writeLanguageDraft(language, code);
    }, 250);
    return () => clearTimeout(timer);
  }, [code, language]);

  // Load Prism language on language change
  useEffect(() => {
    const loadPrismLanguage = async () => {
      if (language === "python") {
        await import("prismjs/components/prism-python");
      } else if (language === "java") {
        await import("prismjs/components/prism-clike");
        await import("prismjs/components/prism-java");
      } else if (language === "c" || language === "cpp") {
        await import("prismjs/components/prism-clike");
        await import("prismjs/components/prism-c");
        await import("prismjs/components/prism-cpp");
      }
    };
    loadPrismLanguage();
  }, [language]);

  // Scroll to error line
  useEffect(() => {
    if (errorLine == null || !editorWrapperRef.current) return;

    const textarea = editorWrapperRef.current.querySelector("textarea.code-textarea") as HTMLTextAreaElement | null;
    if (!textarea) return;

    const computed = window.getComputedStyle(textarea);
    const lineHeight = parseFloat(computed.lineHeight) || 16 * 1.6;
    const targetScrollTop = Math.max(
      (errorLine - 1) * lineHeight - (textarea.clientHeight / 2) + (lineHeight / 2),
      0,
    );

    textarea.scrollTop = targetScrollTop;
  }, [errorLine]);

  const handleRun = useCallback(async () => {
    // Abort any previous in-flight request
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setIsAnalyzing(true);
    setOutput("");
    setErrorMsg("");
    setMentorFeedback("AI Mentor analyzing...");
    setAiMentorStatus("ok");
    setIssues([]);
    setErrorLine(null);
    setMismatchInfo(null);

    try {
      const response = await analyzeCode(code, language, controller.signal);

      let data: AnalyzeResponse;
      try {
        data = (await response.json()) as AnalyzeResponse;
      } catch {
        setErrorMsg("Invalid JSON response from server.");
        setMentorFeedback("");
        setIsAnalyzing(false);
        return;
      }

      const meta = data.meta;

      if (meta?.issues) setIssues(meta.issues);

      if (meta?.mismatch) {
        setMismatchInfo({
          selected: meta.language || language,
          detected: meta.mismatch.detected || "unknown",
        });
        setOutput(data.output || "");
        setErrorMsg("");
      }

      if (!meta?.mismatch && meta?.execution) {
        setOutput(meta.execution.stdout || "");

        // Only a real execution failure belongs in the error banner. Static
        // issues are already listed by OutputPane; folding them in here used to
        // print "An execution error occurred." over perfectly clean runs.
        if (hasExecutionError(meta.execution) || (meta.execution.returncode ?? 0) !== 0) {
          setErrorMsg(formatExecutionError(meta.execution));
        }
      } else if (!meta?.mismatch && !data.success) {
        setErrorMsg(data.error || "Analysis failed.");
      }

      const apiErrorLine = meta?.execution?.error?.line;
      if (apiErrorLine != null) {
        const parsedLine = Number(apiErrorLine);
        if (Number.isFinite(parsedLine) && parsedLine > 0) {
          setErrorLine(Math.floor(parsedLine));
        }
      }

      if (meta?.ai_mentor_feedback) {
        setMentorFeedback(meta.ai_mentor_feedback);
        setAiMentorStatus(
          (meta.ai_mentor_status as AiMentorStatus) || inferAiMentorStatus(meta.ai_mentor_feedback),
        );
      } else {
        setMentorFeedback("");
        setAiMentorStatus((meta?.ai_mentor_status as AiMentorStatus) || "ok");
      }
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setErrorMsg("Network error: Could not reach the server.");
      setMentorFeedback("");
    } finally {
      if (!controller.signal.aborted) {
        setIsAnalyzing(false);
      }
    }
  }, [code, language]);

  // Switching language or loading a file makes the previous run's output
  // meaningless; leaving it on screen reads as if the new code produced it.
  const resetAnalysis = useCallback(() => {
    setOutput("");
    setErrorMsg("");
    setMentorFeedback("");
    setAiMentorStatus("ok");
    setIssues([]);
    setMismatchInfo(null);
    setErrorLine(null);
  }, []);

  const handleLanguageChange = useCallback((newLang: string, keepCurrentCode = false) => {
    if (!SUPPORTED_LANGUAGES.some((item) => item.id === newLang)) return;
    if (newLang === language) return;

    // Keep each language's work separate. If it has no saved draft yet, show
    // its starter sample instead of carrying code written in another language.
    writeLanguageDraft(language, code);
    const nextCode = keepCurrentCode
      ? code
      : readLanguageDraft(newLang) ?? DEFAULT_CODE[newLang] ?? "";
    if (keepCurrentCode) writeLanguageDraft(newLang, nextCode);
    resetAnalysis();
    setLanguage(newLang);
    setCode(nextCode);
  }, [code, language, resetAnalysis]);

  const cycleLanguage = useCallback(() => {
    const langs = SUPPORTED_LANGUAGES.map((l) => l.id);
    const idx = langs.indexOf(language as (typeof SUPPORTED_LANGUAGES)[number]["id"]);
    handleLanguageChange(langs[(idx + 1) % langs.length]);
  }, [language, handleLanguageChange]);

  const clearOutput = resetAnalysis;

  const clearMismatch = useCallback(() => {
    setMismatchInfo(null);
  }, []);

  const handleFileChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const input = e.target;
    const file = input.files?.[0];
    // Reset first: without this, re-selecting the same file fires no change
    // event and silently does nothing.
    input.value = "";
    if (!file) return;

    if (file.size > MAX_FILE_SIZE) {
      showToast("File too large. Maximum size is 1MB.");
      return;
    }

    const ext = file.name.split(".").pop()?.toLowerCase() || "";
    const detectedLang = EXTENSION_MAP[ext];
    if (!detectedLang) {
      showToast("Unsupported file type: " + ext);
      return;
    }
    const reader = new FileReader();
    reader.onload = (evt: ProgressEvent<FileReader>) => {
      if (typeof evt.target?.result === "string") {
        if (evt.target.result.length > MAX_CODE_CHARS) {
          showToast(`File is too long. The server accepts at most ${MAX_CODE_CHARS} characters.`);
          return;
        }
        resetAnalysis();
        setCode(evt.target.result.replace(/\r\n/g, "\n").replace(/\r/g, "\n"));
        setLanguage(detectedLang);
      }
    };
    reader.readAsText(file);
  }, [resetAnalysis]);

  return {
    code,
    language,
    isAnalyzing,
    errorLine,
    output,
    errorMsg,
    mentorFeedback,
    aiMentorStatus,
    issues,
    mismatchInfo,
    editorWrapperRef,
    fileInputRef,
    setCode,
    setLanguage,
    handleLanguageChange,
    cycleLanguage,
    handleRun,
    clearOutput,
    clearMismatch,
    handleFileChange,
  };
}

export { inferAiMentorStatus, hasExecutionError, formatExecutionError };
