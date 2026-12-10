import { memo, useRef } from "react";
import {
  FullscreenIcon,
  LanguageIcon,
  MoonIcon,
  PlayIcon,
  SunIcon,
  TrashIcon,
  UploadIcon,
} from "../Icons";
import LanguageSelector from "../Editor/LanguageSelector";
import "./Toolbar.css";

interface ToolbarProps {
  // Derived boolean, not the code string: passing the whole document would
  // invalidate React.memo on every keystroke.
  canRun: boolean;
  language: string;
  fontSize: number;
  darkMode: boolean;
  isFullscreen: boolean;
  isAnalyzing: boolean;
  onRun: () => void;
  onCycleLanguage: () => void;
  onLanguageChange: (lang: string) => void;
  onIncreaseFont: () => void;
  onDecreaseFont: () => void;
  onToggleDarkMode: () => void;
  onToggleFullscreen: () => void;
  onClearOutput: () => void;
  onFileUploadClick: () => void;
}

function Toolbar({
  canRun,
  language,
  fontSize,
  darkMode,
  isFullscreen,
  isAnalyzing,
  onRun,
  onCycleLanguage,
  onLanguageChange,
  onIncreaseFont,
  onDecreaseFont,
  onToggleDarkMode,
  onToggleFullscreen,
  onClearOutput,
  onFileUploadClick,
}: ToolbarProps) {
  const moreMenuRef = useRef<HTMLDetailsElement>(null);
  const closeMoreMenu = () => {
    if (moreMenuRef.current) moreMenuRef.current.open = false;
  };

  const runLabel = isAnalyzing ? "Running…" : "Run";

  return (
    <header className="toolbar-header">
      <div className="toolbar-brand">
        <span className="toolbar-brand-mark" aria-hidden="true">
          <img src="/favicon.svg" alt="" />
        </span>
        <div className="toolbar-brand-copy">
          <h1 className="toolbar-title">AI Code Mentor</h1>
          <span className="toolbar-subtitle">Coding workspace</span>
        </div>
      </div>

      <nav className="toolbar-actions" aria-label="Editor controls">
        <div className="toolbar-primary">
          <LanguageSelector language={language} onLanguageChange={onLanguageChange} />
          <button
            className="toolbar-icon-button toolbar-upload"
            type="button"
            title="Upload a code file"
            aria-label="Upload code file"
            onClick={onFileUploadClick}
          >
            <UploadIcon />
            <span>Open file</span>
          </button>
          <button
            className="toolbar-run-button"
            type="button"
            onClick={onRun}
            disabled={isAnalyzing || !canRun}
            aria-label={runLabel}
            title="Run code (Ctrl+Enter)"
          >
            <PlayIcon />
            <span>{isAnalyzing ? "Running…" : "Run"}</span>
            <kbd className="toolbar-shortcut" aria-hidden="true">Ctrl ↵</kbd>
          </button>
        </div>

        <details
          className="toolbar-more"
          ref={moreMenuRef}
        >
          <summary
            aria-label="More editor actions"
            title="More editor actions"
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                closeMoreMenu();
                moreMenuRef.current?.querySelector("summary")?.focus();
              }
            }}
          >
            <span aria-hidden="true">···</span>
          </summary>
          <div className="toolbar-menu" role="group" aria-label="More editor actions">
            <div className="toolbar-menu-heading">Editor settings</div>
            <div className="toolbar-menu-row" aria-label={`Editor font size ${fontSize} pixels`}>
              <span className="toolbar-menu-label">Font size</span>
              <div className="toolbar-font-controls">
                <button
                  type="button"
                  className="toolbar-menu-button toolbar-font-button"
                  onClick={() => { onDecreaseFont(); closeMoreMenu(); }}
                  aria-label="Decrease editor font size"
                  title="Decrease font size"
                >
                  A−
                </button>
                <span className="toolbar-font-value" aria-hidden="true">{fontSize}</span>
                <button
                  type="button"
                  className="toolbar-menu-button toolbar-font-button"
                  onClick={() => { onIncreaseFont(); closeMoreMenu(); }}
                  aria-label="Increase editor font size"
                  title="Increase font size"
                >
                  A+
                </button>
              </div>
            </div>
            <button
              className="toolbar-menu-button toolbar-menu-action"
              type="button"
              onClick={() => { onToggleDarkMode(); closeMoreMenu(); }}
              aria-label={darkMode ? "Switch to light mode" : "Switch to dark mode"}
            >
              {darkMode ? <SunIcon /> : <MoonIcon />}
              <span>{darkMode ? "Light appearance" : "Dark appearance"}</span>
            </button>
            <button
              className="toolbar-menu-button toolbar-menu-action"
              type="button"
              onClick={() => { onCycleLanguage(); closeMoreMenu(); }}
              aria-label="Switch to the next programming language"
            >
              <LanguageIcon />
              <span>Next language</span>
            </button>
            <button
              className="toolbar-menu-button toolbar-menu-action"
              type="button"
              onClick={() => { onToggleFullscreen(); closeMoreMenu(); }}
              aria-label={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
            >
              <FullscreenIcon exit={isFullscreen} />
              <span>{isFullscreen ? "Exit fullscreen" : "Fullscreen"}</span>
            </button>
            <div className="toolbar-menu-divider" />
            <button
              className="toolbar-menu-button toolbar-menu-action toolbar-clear-action"
              type="button"
              onClick={() => { onClearOutput(); closeMoreMenu(); }}
              aria-label="Clear output"
            >
              <TrashIcon />
              <span>Clear output</span>
            </button>
          </div>
        </details>
      </nav>
    </header>
  );
}

export default memo(Toolbar);
