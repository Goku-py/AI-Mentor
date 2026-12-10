import { useEffect, useMemo, useRef, useState } from "react";
import Prism from "prismjs";
import Editor from "react-simple-code-editor";
import { CodeIcon } from "../Icons";
import "./EditorPane.css";

function escapeHtml(unsafe: string): string {
  return unsafe
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

const DEBOUNCE_MS = 120;

interface EditorPaneProps {
  code: string;
  language: string;
  fontSize: number;
  errorLine: number | null;
  editorWrapperRef: React.RefObject<HTMLDivElement>;
  onCodeChange: (code: string) => void;
  onRun?: () => void;
}

export default function EditorPane({
  code,
  language,
  fontSize,
  errorLine,
  editorWrapperRef,
  onCodeChange,
  onRun,
}: EditorPaneProps) {
  // Tokenising the whole document through Prism on every keystroke is what
  // made the editor unusable near the 1MB ceiling. The textarea stays
  // uncontrolled and responsive; only the highlight layer lags behind.
  const [highlighted, setHighlighted] = useState("");
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      const grammar =
        language === "cpp" || language === "c"
          ? Prism.languages.cpp || Prism.languages.clike
          : language === "java"
            ? Prism.languages.java || Prism.languages.clike
            : Prism.languages.python;
      setHighlighted(
        grammar ? Prism.highlight(code, grammar, language) : escapeHtml(code),
      );
    }, DEBOUNCE_MS);
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [code, language]);

  // Error line shading is cheap and must feel instant, so it is applied to the
  // debounced markup rather than re-highlighting.
  const highlightWithErrorLine = useMemo(
    () =>
      highlighted
        .split("\n")
        .map((line, idx) => `<span class="${errorLine === idx + 1 ? "error-line" : ""}">${line || " "}</span>`)
        .join("\n"),
    [highlighted, errorLine],
  );

  const lineNumbers = useMemo(
    () => code.replace(/\n+$/, "").split("\n").length,
    [code],
  );

  // Re-focus after a language switch without keying the <Editor>: key={language}
  // remounted the textarea and threw focus away.
  const textareaId = "code-editor-textarea";
  useEffect(() => {
    document.getElementById(textareaId)?.focus();
  }, [language]);

  return (
    <section className="editor-pane editor-pane-modern" aria-label="Code editor">
      <header className="editor-pane-heading">
        <h2 className="editor-pane-title">
          <CodeIcon aria-hidden="true" />
          <span>Editor</span>
        </h2>
        <div className="editor-pane-meta">
          <span className="editor-language-badge">{language.toUpperCase()}</span>
          <span className="editor-shortcut-hint">
            <span>Run code</span>
            <kbd>Ctrl</kbd><span aria-hidden="true">+</span><kbd>Enter</kbd>
          </span>
        </div>
      </header>
      <div
        className="editor-container editor-code-viewport"
        role="group"
        aria-label={`Code editor, language ${language}`}
      >
        <div
          className="line-numbers editor-line-numbers"
          aria-hidden="true"
          style={{ fontSize: fontSize + "px" }}
        >
          {Array.from({ length: lineNumbers }, (_, i) => (
            <div key={i} style={{ height: "1.6em" }}>{i + 1}</div>
          ))}
        </div>
        <div className="editor-surface" ref={editorWrapperRef}>
          <label htmlFor={textareaId} className="sr-only">Code editor</label>
          <span id="editor-shortcut-description" className="sr-only">
            Press Control plus Enter to run your code.
          </span>
          <Editor
            value={code}
            onValueChange={(newCode: string) => {
              onCodeChange(newCode.replace(/\r\n/g, "\n").replace(/\r/g, "\n"));
            }}
            onKeyDown={(e: React.KeyboardEvent) => {
              if (e.ctrlKey && e.key === "Enter") {
                e.preventDefault();
                onRun?.();
              }
            }}
            textareaId={textareaId}
            highlight={() => highlightWithErrorLine}
            padding={18}
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: fontSize,
              lineHeight: 1.6,
              minHeight: "100%",
              width: "100%",
              whiteSpace: "pre",
            }}
            textareaClassName="code-textarea"
          />
        </div>
      </div>
    </section>
  );
}
