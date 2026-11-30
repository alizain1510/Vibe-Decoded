import { useEffect, useState } from "react";
import { api, ApiError, type Finding, type ProjectOverview, type Summary } from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import { FilesTable } from "./FilesTable";
import { FunctionsTable } from "./FunctionsTable";
import "./OverviewView.css";

type State = { state: "loading" } | { state: "done"; result: ProjectOverview } | { state: "error"; message: string };
const overviews = new Map<string, State>(); // survives tab switches

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

const languagesFound = (summary: Summary) =>
  Object.values(summary.summary.languages ?? {})
    .filter((l) => l.files > 0)
    .sort((a, b) => a.label.localeCompare(b.label));
const pythonOnly = (summary: Summary) => languagesFound(summary).every((l) => l.label === "Python");

/** "4 Python files", or "4 source files (2 JavaScript, 2 TypeScript)" for mixed projects. */
function fileCount(summary: Summary): string {
  const n = summary.summary.totals.files;
  const langs = languagesFound(summary);
  if (langs.length <= 1) {
    const label = langs[0]?.label ?? "Python";
    return plural(n, `${label} file`, `${label} files`);
  }
  return `${plural(n, "source file", "source files")} (${langs.map((l) => `${l.files} ${l.label}`).join(", ")})`;
}

/** A summary written only from analysis facts, shown when the AI paragraph is unavailable. */
function analysisOnlySummary(summary: Summary, findings: Finding[]): string {
  const t = summary.summary.totals;
  const parts = [
    `${summary.project.name} has ${fileCount(summary)} with ` +
      `${plural(t.functions, "function", "functions")} (${plural(t.methods ?? 0, "method", "methods")}) and ` +
      `${plural(t.classes, "class", "classes")}.`,
  ];
  const entries = findings.filter((f) => f.kind === "entry_point");
  if (entries.length) parts.push(`It starts from ${entries.map((e) => e.name.replace(" __main__", "'s __main__ block")).join(", ")}.`);
  const libs = summary.external_libraries.filter((l) => !l.stdlib).map((l) => l.name);
  if (libs.length) parts.push(`It uses ${libs.join(", ")} beyond the standard library.`);
  else parts.push(pythonOnly(summary) ? "It uses only the Python standard library." : "It uses no third-party libraries.");
  return parts.join(" ");
}

function ProjectSummary() {
  const { projectId, summary, findings } = useWorkspace();
  const [state, setState] = useState<State>(() => overviews.get(projectId) ?? { state: "loading" });

  useEffect(() => {
    if (overviews.get(projectId)?.state === "done") return;
    let cancelled = false;
    overviews.set(projectId, { state: "loading" });
    api
      .overview(projectId)
      .then((result) => {
        const next: State = { state: "done", result };
        overviews.set(projectId, next);
        if (!cancelled) setState(next);
      })
      .catch((e: unknown) => {
        const next: State = { state: "error", message: e instanceof ApiError ? e.message : "The summary could not be loaded." };
        overviews.delete(projectId);
        if (!cancelled) setState(next);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const fallback = summary ? analysisOnlySummary(summary, findings) : "";
  const ok = state.state === "done" && state.result.status === "ok" ? state.result : null;

  return (
    <section className="overview__section" aria-labelledby="what-heading">
      <h2 className="view__heading" id="what-heading">
        What this project does
      </h2>
      <div aria-live="polite">
        {state.state === "loading" && <p className="overview__status">Writing a summary from the analysis.</p>}
        {ok && (
          <>
            <p className="overview__prose">{ok.summary}</p>
            {ok.key_parts.length > 0 && (
              <ul className="overview__parts">
                {ok.key_parts.map((p, i) => (
                  <li key={i}>
                    <span className="overview__part-text">{p.text}</span>
                    {p.verified && p.file && p.lines ? (
                      <ReferenceChip file={p.file} start={p.lines[0]} end={p.lines[1]} />
                    ) : (
                      p.note && <span className="overview__note">{p.note}</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
            <p className="overview__note">
              Written by {ok.model_id} from the analysis. Counts and line references were checked
              {ok.removed_sentences.length > 0
                ? `; ${plural(ok.removed_sentences.length, "sentence", "sentences")} with a wrong count ${ok.removed_sentences.length === 1 ? "was" : "were"} removed.`
                : "."}
            </p>
          </>
        )}
        {state.state === "done" && state.result.status === "unavailable" && (
          <>
            <p className="overview__unavailable">{state.result.message}</p>
            <p className="overview__prose">{fallback}</p>
          </>
        )}
        {state.state === "error" && (
          <>
            <p className="overview__error" role="alert">
              {state.message}
            </p>
            <p className="overview__prose">{fallback}</p>
          </>
        )}
      </div>
    </section>
  );
}

function EntryPoints() {
  const { findings } = useWorkspace();
  const entries = findings.filter((f) => f.kind === "entry_point");
  return (
    <section className="overview__section" aria-labelledby="entry-heading">
      <h2 className="view__heading" id="entry-heading">
        Entry points <span className="view__count">{entries.length}</span>
      </h2>
      {entries.length === 0 ? (
        <p className="view__empty">
          No entry point was found: there is no main method, __main__ block, web route, or command-line parser. Browse the functions
          below instead.
        </p>
      ) : (
        <ul className="overview__entries">
          {entries.map((e) => (
            <li key={e.id}>
              <ReferenceChip file={e.file} start={e.start_line} end={e.end_line} />
              <span>{e.details.evidence}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function TotalsTable() {
  const { summary } = useWorkspace();
  if (!summary) return null;
  const t = summary.summary.totals;
  const thirdParty = summary.external_libraries.filter((l) => !l.stdlib).map((l) => l.name);
  const stdlib = summary.external_libraries.filter((l) => l.stdlib).map((l) => l.name);
  const rows: [string, string][] = [
    ...(languagesFound(summary).length <= 1
      ? [[`${languagesFound(summary)[0]?.label ?? "Python"} files`, String(t.files)] as [string, string]]
      : [
          ["Source files", String(t.files)] as [string, string],
          ["Languages", languagesFound(summary).map((l) => `${l.label} (${plural(l.files, "file", "files")})`).join(", ")] as [string, string],
        ]),
    ["Lines", String(t.lines)],
    ["Functions", `${t.functions}, of which ${plural(t.methods ?? 0, "is a method", "are methods")}`],
    ["Classes", `${t.classes}${t.dataclasses ? `, of which ${plural(t.dataclasses, "is a dataclass", "are dataclasses")}` : ""}`],
    ["Entry points", String(t.entry_points ?? 0)],
    ["Object-oriented concepts", String(t.oop_concepts ?? 0)],
    ["Data structure uses", String(t.data_structures ?? 0)],
    ["Algorithms and patterns", String(t.algorithms ?? 0)],
    ["Third-party libraries", thirdParty.length ? thirdParty.join(", ") : "None"],
    ["Standard library modules", stdlib.length ? stdlib.join(", ") : "None"],
  ];
  if (t.parse_errors) rows.push(["Files that could not be parsed", String(t.parse_errors)]);
  return (
    <section className="overview__section" aria-labelledby="totals-heading">
      <h2 className="view__heading" id="totals-heading">
        Totals
      </h2>
      <table className="totals">
        <caption className="visually-hidden">Totals counted by static analysis</caption>
        <tbody>
          {rows.map(([label, value]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export function OverviewView() {
  const { summary } = useWorkspace();
  const total = summary?.summary.totals.functions ?? 0;
  return (
    <div className="view">
      <ProjectSummary />
      <EntryPoints />
      <TotalsTable />
      <section className="overview__section" aria-labelledby="files-heading">
        <h2 className="view__heading" id="files-heading">
          Files <span className="view__count">{summary?.files.length ?? 0}</span>
        </h2>
        <FilesTable />
      </section>
      <section className="overview__section" aria-labelledby="functions-heading">
        <h2 className="view__heading" id="functions-heading">
          Functions <span className="view__count">{total}</span>
        </h2>
        <FunctionsTable />
      </section>
    </div>
  );
}
