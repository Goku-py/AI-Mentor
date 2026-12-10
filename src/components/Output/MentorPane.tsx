import { SparklesIcon } from "../Icons";
import type { Issue, AiMentorStatus } from "../../types";
import { aiMentorStatusCopy } from "../../types";
import "./Results.css";

interface MentorPaneProps {
  isAnalyzing: boolean;
  mentorFeedback: string;
  aiMentorStatus: AiMentorStatus;
  errorMsg: string;
  issues: Issue[];
  mobileActive?: boolean;
}

const renderMarkdown = (text: string | null | undefined) => {
  if (!text) return null;
  const parts = text.split(/(```[\s\S]*?```|`[^`]+`|\*\*[^*]+\*\*|\n\n)/g);
  return parts.map((part, index) => {
    if (part === "\n\n") return <br key={index} />;
    if (part.startsWith("```") && part.endsWith("```")) {
      const body = part.slice(3, -3);
      const lines = body.split("\n");
      const first = (lines[0] ?? "").trim();
      const code = first && /^[\w+#.-]+$/.test(first) ? lines.slice(1).join("\n") : body;
      return <pre key={index}><code>{code}</code></pre>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    return <span key={index}>{part}</span>;
  });
};

function SparkleMark() {
  return <span className="result-pane__icon result-pane__icon--mentor" aria-hidden="true"><SparklesIcon /></span>;
}

export default function MentorPane({
  isAnalyzing,
  mentorFeedback,
  aiMentorStatus,
  errorMsg,
  issues,
  mobileActive = true,
}: MentorPaneProps) {
  const isGood = mentorFeedback === "LOOKS_GOOD" || mentorFeedback.startsWith("LOOKS_GOOD");
  const hasFeedback = Boolean(mentorFeedback && !mentorFeedback.startsWith("AI_MENTOR_"));
  const isUnavailable = aiMentorStatus !== "ok";
  const copy = aiMentorStatusCopy[aiMentorStatus];
  const statusBody = aiMentorStatus === "invalid_key"
    ? "The configured AI provider key was rejected. Update the server key and restart the app."
    : copy?.body;

  return (
    <section
      id="workspace-mentor-panel"
      role="tabpanel"
      tabIndex={0}
      className={`mentor-pane result-pane${mobileActive ? "" : " mobile-inactive"}`}
      aria-labelledby="workspace-mentor-tab mentor-pane-title"
    >
      <header className="result-pane__header">
        <div className="result-pane__title-group">
          <SparkleMark />
          <div>
            <h2 id="mentor-pane-title" className="result-pane__title">AI Mentor</h2>
            <p className="result-pane__subtitle">Explanation and next step</p>
          </div>
        </div>
        <span className={`mentor-status${isAnalyzing ? " mentor-status--busy" : isUnavailable ? " mentor-status--unavailable" : " mentor-status--ready"}`}>
          <span className="mentor-status__dot" aria-hidden="true" />
          {isAnalyzing ? "Thinking" : isUnavailable ? "Unavailable" : "Ready"}
        </span>
      </header>

      <div className="result-pane__content mentor-content" role="region" aria-label="AI mentor response">
        {isAnalyzing ? (
          <div className="mentor-loading" role="status" aria-live="polite">
            <div className="mentor-loading__sparkle" aria-hidden="true"><SparklesIcon /></div>
            <div className="mentor-loading__copy">
              <strong>Reviewing your code</strong>
              <span>Looking for a useful explanation and hint…</span>
              <div className="mentor-skeleton" aria-hidden="true">
                <i />
                <i />
                <i />
              </div>
            </div>
          </div>
        ) : isUnavailable ? (
          <div className="mentor-unavailable" role="status" aria-live="polite">
            <span className="mentor-unavailable__icon" aria-hidden="true"><SparklesIcon /></span>
            <div>
              <h3>{copy?.title || "AI Mentor is unavailable."}</h3>
              <p>{statusBody || "Your code results are still available in the Output panel."}</p>
            </div>
          </div>
        ) : isGood ? (
          <div className="mentor-success" role="status" aria-live="polite">
            <span className="mentor-success__icon" aria-hidden="true">✓</span>
            <div>
              <h3>Looks good</h3>
              <p>Your code ran successfully. No runtime errors were detected.</p>
            </div>
          </div>
        ) : hasFeedback ? (
          <article className="mentor-response" aria-live="polite">
            <div className="mentor-response__intro">
              <span className="mentor-response__eyebrow">A hint to help you debug</span>
              <h3>What to look at</h3>
            </div>
            <div className="mentor-response__body">{renderMarkdown(mentorFeedback)}</div>
          </article>
        ) : errorMsg || issues.some((issue) => issue.severity === "error") ? (
          <div className="mentor-empty">
            <SparkleMark />
            <h3>Let’s work through the error</h3>
            <p>Review the diagnostic and line number in Run results. The hint will appear here after analysis.</p>
          </div>
        ) : (
          <div className="mentor-empty">
            <SparkleMark />
            <h3>Your coding coach is ready</h3>
            <p>Run your code to get a concise explanation and a hint for the next step.</p>
          </div>
        )}
      </div>
    </section>
  );
}
