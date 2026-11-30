import { useMemo, useState } from "react";
import type { Finding } from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import "./HealthView.css";

type Severity = "high" | "medium" | "low";
const ORDER: Record<Severity, number> = { high: 0, medium: 1, low: 2 };
const LABEL: Record<Severity, string> = { high: "High", medium: "Medium", low: "Low" };
const FILTERS: (Severity | "all")[] = ["all", "high", "medium", "low"];

function Issue({ f }: { f: Finding }) {
  const { select, byId } = useWorkspace();
  const d = f.details;
  const sev = d.severity as Severity;
  const fn = d.function_id ? byId.get(d.function_id) : undefined;
  return (
    <article className="issue" data-severity={sev} aria-labelledby={`issue-${f.id}`}>
      <div className="issue__head">
        <p className="issue__severity">{LABEL[sev]}</p>
        <h3 className="issue__title" id={`issue-${f.id}`}>
          {d.title}
        </h3>
        <ReferenceChip file={f.file} start={f.start_line} end={f.end_line} onOpen={fn ? () => select(fn.id) : undefined} />
      </div>
      <p className="issue__explanation">{d.explanation}</p>
      <p className="issue__fix">Suggested fix: {d.fix}</p>
      {Array.isArray(d.related) && d.related.length > 0 && (
        <p className="issue__related">
          Same code as{" "}
          {d.related.map((r: { id: string; name: string; file: string; start_line: number; end_line: number }) => (
            <span key={r.id} className="issue__related-item">
              <code>{r.name}</code> <ReferenceChip file={r.file} start={r.start_line} end={r.end_line} />
            </span>
          ))}
        </p>
      )}
    </article>
  );
}

export function HealthView() {
  const { findings, activeFile } = useWorkspace();
  const [filter, setFilter] = useState<Severity | "all">("all");
  const [fileOnly, setFileOnly] = useState(false);

  const all = useMemo(
    () =>
      findings
        .filter((f) => f.kind === "health")
        .sort(
          (a, b) =>
            ORDER[a.details.severity as Severity] - ORDER[b.details.severity as Severity] ||
            a.file.localeCompare(b.file) ||
            a.start_line - b.start_line,
        ),
    [findings],
  );
  const scoped = fileOnly && activeFile ? all.filter((f) => f.file === activeFile) : all;
  const shown = filter === "all" ? scoped : scoped.filter((f) => f.details.severity === filter);
  const count = (s: Severity | "all") => (s === "all" ? scoped.length : scoped.filter((f) => f.details.severity === s).length);

  let empty = "";
  if (all.length === 0) {
    empty = "No issues found. The checks cover error handling, complexity, length, unused code, and duplicates. Secrets and swallowed errors are in the Security tab.";
  } else if (fileOnly && scoped.length === 0) {
    empty = "No issues found in this file. Pick another file or show issues for the whole project.";
  } else if (shown.length === 0) {
    empty = `No ${LABEL[filter as Severity].toLowerCase()} severity issues${fileOnly ? " in this file" : ""}. Choose All to see every issue.`;
  }

  return (
    <div className="view health">
      <div className="health__toolbar">
        <h2 className="view__heading health__heading">Health</h2>
        <div className="health__filters" role="group" aria-label="Filter issues by severity">
          {FILTERS.map((s) => (
            <button key={s} type="button" className="health__filter" aria-pressed={filter === s} onClick={() => setFilter(s)}>
              {s === "all" ? "All" : LABEL[s]} <span className="health__filter-count">{count(s)}</span>
            </button>
          ))}
        </div>
        <button
          type="button"
          className="health__filter health__file"
          aria-pressed={fileOnly}
          onClick={() => setFileOnly((v) => !v)}
          disabled={!activeFile}
        >
          Only {activeFile ?? "the open file"}
        </button>
      </div>
      <p className="health__count" aria-live="polite">
        {shown.length === 1 ? "1 issue" : `${shown.length} issues`}
        {fileOnly && activeFile ? ` in ${activeFile}` : ""}, sorted by severity
      </p>
      {empty ? (
        <p className="view__empty">{empty}</p>
      ) : (
        <div className="health__list">
          {shown.map((f) => (
            <Issue key={f.id} f={f} />
          ))}
        </div>
      )}
    </div>
  );
}
