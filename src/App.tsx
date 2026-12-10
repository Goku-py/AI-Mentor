import { useCallback, useState } from "react";
import "./Workbench.css";
import { useSettings } from "./hooks/useSettings";
import { useCode } from "./hooks/useCode";
import ErrorBoundary from "./components/ErrorBoundary";
import ToastContainer from "./components/Toast";
import Toolbar from "./components/Toolbar/Toolbar";
import EditorPane from "./components/Editor/EditorPane";
import OutputPane from "./components/Output/OutputPane";
import MentorPane from "./components/Output/MentorPane";

function NotFound() {
  return (
    <main className="not-found" role="main" aria-labelledby="nf-title">
      <div className="not-found-code" aria-hidden="true">404</div>
      <h1 id="nf-title" className="not-found-title">Page not found</h1>
      <p className="not-found-desc">
        The page you’re looking for doesn’t exist. Return to the editor and keep building.
      </p>
      <a href="/" className="not-found-link">Back to editor</a>
    </main>
  );
}

function readEditorWidth(): number {
  try {
    const saved = Number(window.localStorage.getItem("ai-mentor-editor-width"));
    return Number.isFinite(saved) && saved >= 48 && saved <= 72 ? saved : 62;
  } catch {
    return 62;
  }
}

function saveEditorWidth(width: number) {
  try {
    window.localStorage.setItem("ai-mentor-editor-width", String(width));
  } catch {
    // Layout remains adjustable when browser storage is unavailable.
  }
}

export default function App() {
  const settings = useSettings();
  const code = useCode();
  const [activeWorkspaceView, setActiveWorkspaceView] = useState<"editor" | "output" | "mentor">("editor");
  const [editorWidth, setEditorWidth] = useState(readEditorWidth);

  const { fileInputRef, handleLanguageChange: setLanguage } = code;

  // Stable identities: fresh inline arrows on every render would defeat
  // React.memo on Toolbar and re-trigger prop-dependent effects elsewhere.
  const handleLanguageChange = useCallback((lang: string) => setLanguage(lang), [setLanguage]);
  const handleFileUploadClick = useCallback(() => fileInputRef.current?.click(), [fileInputRef]);
  const handleJumpToLine = (line: number) => {
    const textarea = code.editorWrapperRef.current?.querySelector("textarea");
    if (!textarea) return;
    const start = code.code.split("\n").slice(0, Math.max(0, line - 1)).join("\n").length;
    const offset = line > 1 ? start + 1 : 0;
    const end = code.code.indexOf("\n", offset);
    textarea.setSelectionRange(offset, end < 0 ? code.code.length : end);
    textarea.scrollTop = Math.max(0, line - 1) * settings.fontSize * 1.6;
    setActiveWorkspaceView("editor");
    window.requestAnimationFrame(() => textarea.focus());
  };
  const handleSplitPointerMove = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (event.buttons !== 1) return;
    const grid = event.currentTarget.parentElement;
    if (!grid) return;
    const bounds = grid.getBoundingClientRect();
    const next = Math.min(72, Math.max(48, ((event.clientX - bounds.left) / bounds.width) * 100));
    setEditorWidth(next);
    saveEditorWidth(next);
  }, []);
  const handleSplitKeyDown = useCallback((event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const delta = event.key === "ArrowLeft" ? -3 : 3;
    setEditorWidth((current) => {
      const next = Math.min(72, Math.max(48, current + delta));
      saveEditorWidth(next);
      return next;
    });
  }, []);
  const handleWorkspaceTabKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const views = ["editor", "output", "mentor"] as const;
    const current = views.indexOf(activeWorkspaceView);
    const next = event.key === "Home"
      ? 0
      : event.key === "End"
        ? views.length - 1
        : (current + (event.key === "ArrowRight" ? 1 : views.length - 1)) % views.length;
    const nextView = views[next];
    setActiveWorkspaceView(nextView);
    event.currentTarget.parentElement
      ?.querySelector<HTMLButtonElement>(`[data-workspace-view="${nextView}"]`)
      ?.focus();
  };

  const isNotFound = typeof window !== "undefined" && window.location.pathname !== "/" && window.location.pathname !== "/index.html";
  if (isNotFound) {
    return (
      <ErrorBoundary>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <ToastContainer />
        <div className="app-container workbench-shell">
          <input
            type="file"
            accept=".py,.java,.c,.cpp,.cc,.cxx"
            className="sr-only"
            tabIndex={-1}
            ref={code.fileInputRef}
            onChange={code.handleFileChange}
            aria-hidden="true"
            aria-label="Upload code file"
          />
          <Toolbar
            canRun={Boolean(code.code.trim())}
            language={code.language}
            fontSize={settings.fontSize}
            darkMode={settings.darkMode}
            isFullscreen={settings.isFullscreen}
            isAnalyzing={code.isAnalyzing}
            onRun={code.handleRun}
            onCycleLanguage={code.cycleLanguage}
            onLanguageChange={handleLanguageChange}
            onIncreaseFont={settings.increaseFont}
            onDecreaseFont={settings.decreaseFont}
            onToggleDarkMode={settings.toggleDarkMode}
            onToggleFullscreen={settings.toggleFullscreen}
            onClearOutput={code.clearOutput}
            onFileUploadClick={handleFileUploadClick}
          />
          <NotFound />
        </div>
      </ErrorBoundary>
    );
  }

  return (
    <ErrorBoundary>
      <a className="skip-link" href="#main-content">Skip to content</a>
      <ToastContainer />
      <div className="app-container workbench-shell">
        <input
          type="file"
          accept=".py,.java,.c,.cpp,.cc,.cxx"
          className="sr-only"
          tabIndex={-1}
          ref={code.fileInputRef}
          onChange={code.handleFileChange}
          aria-hidden="true"
          aria-label="Upload code file"
        />

        <Toolbar
          canRun={Boolean(code.code.trim())}
          language={code.language}
          fontSize={settings.fontSize}
          darkMode={settings.darkMode}
          isFullscreen={settings.isFullscreen}
          isAnalyzing={code.isAnalyzing}
          onRun={code.handleRun}
          onCycleLanguage={code.cycleLanguage}
          onLanguageChange={handleLanguageChange}
          onIncreaseFont={settings.increaseFont}
          onDecreaseFont={settings.decreaseFont}
          onToggleDarkMode={settings.toggleDarkMode}
          onToggleFullscreen={settings.toggleFullscreen}
          onClearOutput={code.clearOutput}
          onFileUploadClick={handleFileUploadClick}
        />

        <main id="main-content" className="main-content workbench-main" role="main" aria-label="Code editor and output">
          <div className="mobile-workspace-tabs" role="tablist" aria-label="Workspace views">
            <button type="button" role="tab" id="workspace-editor-tab" data-workspace-view="editor" aria-controls="workspace-editor-panel" tabIndex={activeWorkspaceView === "editor" ? 0 : -1} aria-selected={activeWorkspaceView === "editor"} onKeyDown={handleWorkspaceTabKeyDown} onClick={() => setActiveWorkspaceView("editor")}>Editor</button>
            <button type="button" role="tab" id="workspace-output-tab" data-workspace-view="output" aria-controls="workspace-output-panel" tabIndex={activeWorkspaceView === "output" ? 0 : -1} aria-selected={activeWorkspaceView === "output"} onKeyDown={handleWorkspaceTabKeyDown} onClick={() => setActiveWorkspaceView("output")}>Output</button>
            <button type="button" role="tab" id="workspace-mentor-tab" data-workspace-view="mentor" aria-controls="workspace-mentor-panel" tabIndex={activeWorkspaceView === "mentor" ? 0 : -1} aria-selected={activeWorkspaceView === "mentor"} onKeyDown={handleWorkspaceTabKeyDown} onClick={() => setActiveWorkspaceView("mentor")}>AI Mentor</button>
          </div>
          <div className={`workspace-grid workspace-view-${activeWorkspaceView}`} style={{ "--editor-width": `${editorWidth}%` } as React.CSSProperties}>
            <section id="workspace-editor-panel" role="tabpanel" aria-labelledby="workspace-editor-tab" className={`editor-region ${activeWorkspaceView === "editor" ? "mobile-active" : "mobile-inactive"}`} aria-label="Editor workspace" tabIndex={0}>
              <EditorPane
                code={code.code}
                language={code.language}
                fontSize={settings.fontSize}
                errorLine={code.errorLine}
                editorWrapperRef={code.editorWrapperRef}
                onCodeChange={code.setCode}
                onRun={code.handleRun}
              />
            </section>
            <div
              className="workspace-divider"
              role="slider"
              aria-label="Resize editor and results panels"
              aria-orientation="vertical"
              aria-valuemin={48}
              aria-valuemax={72}
              aria-valuenow={Math.round(editorWidth)}
              aria-valuetext={`${Math.round(editorWidth)}% editor width`}
              tabIndex={0}
              onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
              onPointerMove={handleSplitPointerMove}
              onKeyDown={handleSplitKeyDown}
            />
            <aside className="workspace-inspector" aria-label="Run results and AI feedback">
            <OutputPane
              output={code.output}
              errorMsg={code.errorMsg}
              issues={code.issues}
              errorLine={code.errorLine}
              mismatchInfo={code.mismatchInfo}
              language={code.language}
              onLanguageChange={code.handleLanguageChange}
              onClearMismatch={code.clearMismatch}
              mobileActive={activeWorkspaceView === "output"}
              onJumpToLine={handleJumpToLine}
            />
            <MentorPane
              isAnalyzing={code.isAnalyzing}
              mentorFeedback={code.mentorFeedback}
              aiMentorStatus={code.aiMentorStatus}
              errorMsg={code.errorMsg}
              issues={code.issues}
              mobileActive={activeWorkspaceView === "mentor"}
            />
            </aside>
          </div>
        </main>
      </div>
    </ErrorBoundary>
  );
}
