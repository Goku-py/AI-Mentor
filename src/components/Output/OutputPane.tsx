import { useMemo, useState } from "react";
import { TerminalIcon } from "../Icons";
import type { Issue, MismatchInfo } from "../../types";
import { SUPPORTED_LANGUAGES } from "../../types";
import "./Results.css";

const issueKey = (issue: Issue) => `${issue.code ?? ""}:${issue.line ?? ""}:${issue.message}`;

interface OutputPaneProps {
  output: string;
  errorMsg: string;
  issues: Issue[];
  mismatchInfo: MismatchInfo | null;
  language: string;
  onLanguageChange: (lang: string, keepCurrentCode?: boolean) => void;
  onClearMismatch: () => void;
  mobileActive?: boolean;
  onJumpToLine?: (line: number) => void;
  errorLine?: number | null;
}

function IssueCard({ issue, onJumpToLine }: { issue: Issue; onJumpToLine?: (line: number) => void }) {
  const severity = issue.severity === "error" ? "error" : issue.severity === "warning" ? "warning" : "info";
  const label = severity === "error" ? "Error" : severity === "warning" ? "Warning" : "Note";

  return (
    <article className={`diagnostic-card diagnostic-card--${severity}`}>
      <div className="diagnostic-card__rail" aria-hidden="true" />
      <div className="diagnostic-card__body">
        <div className="diagnostic-card__meta">
          <span className={`diagnostic-severity diagnostic-severity--${severity}`}>
            <span className="diagnostic-severity__dot" aria-hidden="true" />
            {label}
          </span>
          {issue.code && <span className="diagnostic-code">{issue.code}</span>}
          {issue.line != null && (
            onJumpToLine ? (
              <button
                type="button"
                className="issue-line-jump"
                onClick={() => onJumpToLine(issue.line!)}
                aria-label={`Jump to line ${issue.line}`}
                title={`Show line ${issue.line} in the editor`}
              >
                Line {issue.line}
              </button>
            ) : (
              <span className="issue-line-label">Line {issue.line}</span>
            )
          )}
        </div>
        <p className="diagnostic-card__message">{issue.message}</p>
      </div>
    </article>
  );
}

export default function OutputPane({
  output,
  errorMsg,
  issues,
  mismatchInfo,
  language,
  onLanguageChange,
  onClearMismatch,
  mobileActive = true,
  onJumpToLine,
  errorLine,
}: OutputPaneProps) {
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const sortedIssues = useMemo(
    () => [...issues].sort((a, b) => {
      const rank = { error: 0, warning: 1, info: 2 };
      return rank[a.severity] - rank[b.severity] || (a.line ?? 0) - (b.line ?? 0);
    }),
    [issues],
  );
  const errorCount = issues.filter((issue) => issue.severity === "error").length;
  const warningCount = issues.filter((issue) => issue.severity === "warning").length;

  const copyOutput = async () => {
    try {
      await navigator.clipboard.writeText(output);
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
    window.setTimeout(() => setCopyState("idle"), 1800);
  };

  return (
    <section
      id="workspace-output-panel"
      role="tabpanel"
      tabIndex={0}
      className={`output-pane result-pane${mobileActive ? "" : " mobile-inactive"}`}
      aria-labelledby="workspace-output-tab output-pane-title"
    >
      <header className="result-pane__header">
        <div className="result-pane__title-group">
          <span className="result-pane__icon result-pane__icon--output" aria-hidden="true"><TerminalIcon /></span>
          <div>
            <h2 id="output-pane-title" className="result-pane__title">Run results</h2>
            <p className="result-pane__subtitle">Output and diagnostics</p>
          </div>
        </div>
        <div className="result-pane__header-meta" aria-label="Issue summary">
          {errorCount > 0 && <span className="result-count result-count--error">{errorCount} {errorCount === 1 ? "error" : "errors"}</span>}
          {warningCount > 0 && <span className="result-count result-count--warning">{warningCount} {warningCount === 1 ? "warning" : "warnings"}</span>}
          {errorCount === 0 && warningCount === 0 && issues.length === 0 && (
            <span className="result-count result-count--quiet">Ready</span>
          )}
        </div>
      </header>

      <div className="result-pane__content" aria-live="polite" aria-relevant="additions text">
        {mismatchInfo && (
          <div className="language-mismatch" role="status">
            <div className="language-mismatch__copy">
              <strong>Language mismatch</strong>
              <span>Your code looks like {mismatchInfo.detected}, but {language} is selected.</span>
            </div>
            {mismatchInfo.detected !== language && SUPPORTED_LANGUAGES.some((item) => item.id === mismatchInfo.detected) && (
              <button
                type="button"
                className="result-action result-action--accent"
                onClick={() => {
                  onLanguageChange(mismatchInfo.detected, true);
                  onClearMismatch();
                }}
              >
                Switch to {mismatchInfo.detected}
              </button>
            )}
          </div>
        )}

        {!output && !errorMsg && issues.length === 0 && !mismatchInfo && (
          <div className="result-empty-state">
            <span className="result-empty-state__glyph" aria-hidden="true"><TerminalIcon /></span>
            <strong>Your results will appear here</strong>
            <span>Run your code to see its output and any issues.</span>
          </div>
        )}

        {issues.length > 0 && (
          <section className="diagnostics-section" aria-label="Code diagnostics">
            <div className="result-section-heading">
              <h3>Diagnostics</h3>
              <span>{issues.length}</span>
            </div>
            <div className="diagnostic-list">
              {sortedIssues.map((issue) => (
                <IssueCard key={issueKey(issue)} issue={issue} onJumpToLine={onJumpToLine} />
              ))}
            </div>
          </section>
        )}

        {errorMsg && (
          <section className="execution-error-card" aria-label="Execution error">
            <div className="execution-error-card__heading">
              <span className="diagnostic-severity diagnostic-severity--error">
                <span className="diagnostic-severity__dot" aria-hidden="true" />
                Execution error
              </span>
              <div className="execution-error-card__actions">
                {errorLine != null && onJumpToLine && (
                  <button
                    type="button"
                    className="issue-line-jump"
                    onClick={() => onJumpToLine(errorLine)}
                    aria-label={`Jump to line ${errorLine}`}
                  >
                    Line {errorLine}
                  </button>
                )}
                <span className="execution-error-card__hint">Check the highlighted line</span>
              </div>
            </div>
            <pre className="execution-error-card__message"><code>{errorMsg}</code></pre>
          </section>
        )}

        {output && (
          <section className="stdout-section" aria-label="Program output">
            <div className="result-section-heading stdout-section__heading">
              <h3>Standard output</h3>
              <button
                type="button"
                className="result-action result-action--copy"
                onClick={copyOutput}
                aria-label={copyState === "copied" ? "Output copied" : "Copy output"}
                title="Copy output"
              >
                <CopyGlyph />
                {copyState === "copied" ? "Copied" : copyState === "failed" ? "Copy failed" : "Copy"}
              </button>
            </div>
            <pre className="stdout-console"><code>{output}</code></pre>
            <span className="sr-only" role="status" aria-live="polite">
              {copyState === "copied" ? "Output copied to clipboard." : copyState === "failed" ? "Could not copy output." : ""}
            </span>
          </section>
        )}
      </div>
    </section>
  );
}

function CopyGlyph() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <rect x="8" y="8" width="12" height="12" rx="2" />
      <path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3" />
    </svg>
  );
}
