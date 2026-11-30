import { forwardRef, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { useWorkspace } from "../state/workspace";
import { CodeViewer } from "./CodeViewer";
import "./CodePane.css";

type Loaded = { path: string; text: string } | { path: string; error: string } | null;

type Props = {
  /** When false only the bar shows, so the view above gets the whole column. */
  open: boolean;
  onToggle: () => void;
};

/** File path bar plus the CodeMirror viewer for the active file. */
export const CodePane = forwardRef<HTMLElement, Props>(function CodePane({ open, onToggle }, ref) {
  const { projectId, activeFile, highlight, summary } = useWorkspace();
  const [loaded, setLoaded] = useState<Loaded>(null);

  useEffect(() => {
    if (!activeFile) return;
    let cancelled = false;
    api
      .file(projectId, activeFile)
      .then((text) => !cancelled && setLoaded({ path: activeFile, text }))
      .catch((e: unknown) => {
        if (cancelled) return;
        const message = e instanceof ApiError ? e.message : "The file could not be loaded. Try again.";
        setLoaded({ path: activeFile, error: message });
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, activeFile]);

  const ready = loaded && loaded.path === activeFile ? loaded : null;
  const mark = highlight && highlight.file === activeFile ? highlight : null;
  const lineCount = summary?.files.find((f) => f.path === activeFile)?.lines;

  return (
    <section className="pane-section code-pane" aria-labelledby="code-heading" ref={ref}>
      <div className="pane__bar code-pane__bar">
        <h2 className="code-pane__path" id="code-heading">
          <span className="visually-hidden">Code: </span>
          {activeFile ?? "No file open"}
        </h2>
        <div className="code-pane__actions">
          <span className="code-pane__meta" aria-live="polite">
            {mark
              ? mark.start === mark.end
                ? `Line ${mark.start}${lineCount ? ` of ${lineCount}` : ""}`
                : `Lines ${mark.start}-${mark.end}${lineCount ? ` of ${lineCount}` : ""}`
              : lineCount
                ? `${lineCount} lines`
                : ""}
          </span>
          <button
            type="button"
            className="link-button code-pane__toggle"
            aria-expanded={open}
            aria-controls="code-body"
            onClick={onToggle}
          >
            {open ? "Hide code" : "Show code"}
          </button>
        </div>
      </div>
      <div className="code-pane__body" id="code-body" hidden={!open}>
        {!activeFile && <p className="pane__empty">Pick a file from the project tree to read it here.</p>}
        {activeFile && !ready && <p className="pane__empty">Loading {activeFile}</p>}
        {ready && "error" in ready && (
          <p className="pane__empty pane__error" role="alert">
            {ready.error}
          </p>
        )}
        {open && ready && "text" in ready && <CodeViewer path={ready.path} text={ready.text} mark={mark} />}
      </div>
    </section>
  );
});
