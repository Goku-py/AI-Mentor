import { SparklesIcon } from "../Icons";
import type { Issue, AiMentorStatus } from "../../types";
import { aiMentorStatusCopy } from "../../types";

interface MentorPaneProps {
  isAnalyzing: boolean;
  mentorFeedback: string;
  aiMentorStatus: AiMentorStatus;
  errorMsg: string;
  issues: Issue[];
}

const renderMarkdown = (text: string | null | undefined) => {
  if (!text) return null;
  const parts = text.split(/(```[\s\S]*?```|`[^`]+`|\*\*[^*]+\*\*|\n\n)/g);
  return parts.map((part, i) => {
    if (part === "\n\n") return <br key={i} />;
    if (part.startsWith("```") && part.endsWith("```")) {
      const body = part.slice(3, -3);
      const lines = body.split("\n");
      const first = (lines[0] ?? "").trim();
      // Only drop the first line when it is a fence language tag; an untagged
      // fence starts with real code and must keep it.
      const code = first && /^[\w+#.-]+$/.test(first) ? lines.slice(1).join("\n") : body;
      return <pre key={i}><code>{code}</code></pre>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={i}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    return <span key={i}>{part}</span>;
  });
};

export default function MentorPane({
  isAnalyzing,
  mentorFeedback,
  aiMentorStatus,
  errorMsg,
  issues,
}: MentorPaneProps) {
  return (
    <section className="mentor-pane" aria-label="AI mentor feedback">
      <h2 className="pane-header accent-text">
        <SparklesIcon aria-hidden="true" /> AI Mentor Feedback
      </h2>
      <div className="pane-content mentor-content" role="status" aria-live="polite" aria-atomic="true">
        {isAnalyzing ? (
          <div className="placeholder-text" role="status" aria-label="Analyzing code">
            <div className="loading-skeleton" aria-hidden="true" style={{ width: "100%", maxWidth: 320 }}>
              <div className="skeleton-line" style={{ width: "92%" }} />
              <div className="skeleton-line" style={{ width: "78%" }} />
              <div className="skeleton-line" style={{ width: "85%" }} />
            </div>
            Analyzing code…
          </div>
        ) : aiMentorStatus !== "ok" ? (
          <div className="placeholder-text" style={{ color: "var(--warning)" }}>
            <SparklesIcon />
            {aiMentorStatusCopy[aiMentorStatus]?.title || "AI Mentor is unavailable."}
            <br />
            {aiMentorStatusCopy[aiMentorStatus]?.body || "Check the server AI configuration and try again."}
          </div>
        ) : mentorFeedback && !(mentorFeedback === "LOOKS_GOOD" || mentorFeedback.startsWith("LOOKS_GOOD")) ? (
          <div>{renderMarkdown(mentorFeedback)}</div>
        ) : mentorFeedback && (mentorFeedback === "LOOKS_GOOD" || mentorFeedback.startsWith("LOOKS_GOOD")) ? (
          <div className="placeholder-text">
            <SparklesIcon />
            Your code ran successfully! No errors or logical flaws detected.
            <br />Keep up the great work.
          </div>
        ) : (errorMsg || issues.some((i) => i.severity === "error")) ? (
          <div className="placeholder-text">
            I will help explain any errors and how to fix them!
            <br /><br />
            Check the compiler output below for the exact line and message.
          </div>
        ) : (
          <div className="placeholder-text">
            <SparklesIcon />
            Your code executed cleanly. Make sure to include comments so I can verify your logic.
          </div>
        )}
      </div>
    </section>
  );
}
