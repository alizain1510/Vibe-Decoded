import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { useWorkspace } from "../state/workspace";
import "./ExportView.css";

const SECTIONS = [
  { id: "readme", label: "README section", hint: "What the project does and how it starts." },
  { id: "description", label: "Description for a report", hint: "One factual paragraph you can paste into a report." },
  { id: "architecture", label: "Architecture overview", hint: "Files, imports between them, classes, and libraries." },
  { id: "files", label: "Files and their purpose", hint: "Each file's role, size, and a one-line purpose." },
  { id: "concepts", label: "Concepts summary", hint: "Data structures, object-oriented concepts, and algorithms with lines." },
  { id: "security", label: "Security summary", hint: "Tests run, findings by severity, and the top findings with lines." },
  { id: "appendix", label: "Line reference appendix", hint: "Every function and class with its file and lines." },
];

type Format = "markdown" | "cheatsheet";

export function ExportView() {
  const { projectId } = useWorkspace();
  const [sections, setSections] = useState<string[]>(SECTIONS.map((s) => s.id));
  const [format, setFormat] = useState<Format>("markdown");
  const [preview, setPreview] = useState<{ text: string; filename: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exported, setExported] = useState<string | null>(null);

  const noSections = format === "markdown" && sections.length === 0;

  useEffect(() => {
    setExported(null);
    if (noSections) {
      setPreview(null);
      return;
    }
    let cancelled = false;
    setError(null);
    api
      .exportDocs(projectId, format, sections)
      .then((p) => !cancelled && setPreview(p))
      .catch((e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : "The docs could not be built. Try again."));
    return () => {
      cancelled = true;
    };
  }, [projectId, format, sections, noSections]);

  function toggle(id: string) {
    setSections((prev) => (prev.includes(id) ? prev.filter((s) => s !== id) : SECTIONS.map((s) => s.id).filter((s) => s === id || prev.includes(s))));
  }

  function download() {
    if (!preview) return;
    const url = URL.createObjectURL(new Blob([preview.text], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = preview.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    setExported(preview.filename);
  }

  return (
    <div className="view export">
      <h2 className="view__heading">Export docs</h2>
      <p className="view__lede">Documentation built from the analysis. Every count and line reference comes from the code.</p>

      <div className="export__options">
        <fieldset className="export__fieldset">
          <legend>Format</legend>
          <label className="export__choice">
            <input type="radio" name="format" checked={format === "markdown"} onChange={() => setFormat("markdown")} />
            <span>
              Full docs (Markdown)
              <span className="export__hint">The sections you choose below.</span>
            </span>
          </label>
          <label className="export__choice">
            <input type="radio" name="format" checked={format === "cheatsheet"} onChange={() => setFormat("cheatsheet")} />
            <span>
              One-page cheat sheet (Markdown)
              <span className="export__hint">Entry points, classes, key functions, and concepts for revision.</span>
            </span>
          </label>
        </fieldset>

        <fieldset className="export__fieldset" disabled={format !== "markdown"}>
          <legend>Sections</legend>
          {SECTIONS.map((s) => (
            <label key={s.id} className="export__choice">
              <input type="checkbox" checked={sections.includes(s.id)} onChange={() => toggle(s.id)} />
              <span>
                {s.label}
                <span className="export__hint">{s.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>
      </div>

      <div className="export__actions">
        <button type="button" className="button button--primary" onClick={download} disabled={!preview || noSections}>
          Export docs
        </button>
        <span aria-live="polite" className="export__done">
          {exported ? `Docs exported as ${exported}.` : ""}
        </span>
      </div>
      {noSections && <p className="view__empty">Choose at least one section to export.</p>}
      {error && (
        <p className="pane__error" role="alert">
          {error}
        </p>
      )}

      {preview && !noSections && (
        <section className="export__preview" aria-labelledby="preview-heading">
          <h3 className="export__preview-heading" id="preview-heading">
            Preview of <code>{preview.filename}</code>
          </h3>
          <pre className="export__markdown" tabIndex={0}>
            {preview.text}
          </pre>
        </section>
      )}
    </div>
  );
}
