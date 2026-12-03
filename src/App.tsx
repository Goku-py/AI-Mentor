import { useCallback } from "react";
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

export default function App() {
  const settings = useSettings();
  const code = useCode();

  const { fileInputRef, handleLanguageChange: setLanguage } = code;

  // Stable identities: fresh inline arrows on every render would defeat
  // React.memo on Toolbar and re-trigger prop-dependent effects elsewhere.
  const handleLanguageChange = useCallback((lang: string) => setLanguage(lang), [setLanguage]);
  const handleFileUploadClick = useCallback(() => fileInputRef.current?.click(), [fileInputRef]);

  const isNotFound = typeof window !== "undefined" && window.location.pathname !== "/" && window.location.pathname !== "/index.html";
  if (isNotFound) {
    return (
      <ErrorBoundary>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <ToastContainer />
        <div className="app-container">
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
      <div className="app-container">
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

        <main id="main-content" className="main-content" role="main" aria-label="Code editor and output">
          <EditorPane
            code={code.code}
            language={code.language}
            fontSize={settings.fontSize}
            errorLine={code.errorLine}
            editorWrapperRef={code.editorWrapperRef}
            onCodeChange={code.setCode}
            onRun={code.handleRun}
          />
          <div className="side-pane">
            <OutputPane
              output={code.output}
              errorMsg={code.errorMsg}
              issues={code.issues}
              mismatchInfo={code.mismatchInfo}
              language={code.language}
              onLanguageChange={code.handleLanguageChange}
              onClearMismatch={code.clearMismatch}
            />
            <MentorPane
              isAnalyzing={code.isAnalyzing}
              mentorFeedback={code.mentorFeedback}
              aiMentorStatus={code.aiMentorStatus}
              errorMsg={code.errorMsg}
              issues={code.issues}
            />
          </div>
        </main>
      </div>
    </ErrorBoundary>
  );
}
