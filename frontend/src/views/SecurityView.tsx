import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  ApiError,
  type SecurityExplanation,
  type SecurityFinding,
  type SecurityReport,
  type SecuritySeverity,
  type SecurityTest,
} from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import "./SecurityView.css";

const SEVERITIES: SecuritySeverity[] = ["critical", "high", "medium", "low", "info"];
const SEVERITY_LABEL: Record<SecuritySeverity, string> = { critical: "Critical", high: "High", medium: "Medium", low: "Low", info: "Info" };
const STATIC_NOTE = "These are static checks. Results can include false positives and cannot find every issue.";
const UNAVAILABLE = "AI explanations are unavailable. Showing analysis only.";

type Loaded = { state: "loading" } | { state: "done"; report: SecurityReport } | { state: "error"; message: string };
const reports = new Map<string, Loaded>(); // survives tab switches
type Explained = { state: "loading" } | { state: "done"; result: SecurityExplanation } | { state: "error"; message: string };
const explanations = new Map<string, Explained>();

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function resultText(t: SecurityTest): string {
  if (t.status === "passed") return "Passed";
  if (t.status === "issues") return plural(t.issues, "issue", "issues");
  return "Not run";
}

/** The plain test table: Test, What it checks, Result. Rows with issues filter the findings below. */
function TestsTable({ report, testFilter, onPick }: { report: SecurityReport; testFilter: string; onPick: (id: string) => void }) {
  return (
    <div className="sec-tests">
      <table>
        <caption className="visually-hidden">Static security tests and their results</caption>
        <thead>
          <tr>
            <th scope="col">Test</th>
            <th scope="col">What it checks</th>
            <th scope="col">Result</th>
          </tr>
        </thead>
        <tbody>
          {report.tests.map((t) => (
            <tr key={t.id} data-status={t.status} aria-current={testFilter === t.id ? "true" : undefined}>
              <th scope="row">
                {t.status === "issues" ? (
                  <button type="button" className="sec-tests__pick" aria-pressed={testFilter === t.id} onClick={() => onPick(t.id)}>
                    {t.name}
                  </button>
                ) : (
                  t.name
                )}
              </th>
              <td>
                <span className="sec-tests__checks">{t.checks}</span>
                <span className="sec-tests__meta">Covers: {t.languages}.</span>
                {t.note && <span className="sec-tests__meta">{t.note}</span>}
              </td>
              <td className="sec-tests__result">
                <span className="sec-tests__status">{resultText(t)}</span>
                {t.reason && <span className="sec-tests__meta">{t.reason}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Snippet({ f }: { f: SecurityFinding }) {
  const lines = f.snippet.split("\n");
  const width = String(f.start_line + lines.length - 1).length;
  return (
    <pre className="sec-finding__snippet" aria-label={`Code from ${f.file}`}>
      <code>
        {lines.map((line, i) => (
          <span key={i} className="sec-finding__line">
            {!line.startsWith("... (") && (
              <span className="sec-finding__num" aria-hidden="true">
                {String(f.start_line + i).padStart(width, " ")}
              </span>
            )}
            {line}
            {"\n"}
          </span>
        ))}
      </code>
    </pre>
  );
}

/** The AI part of an opened finding: asked for once, checked, cached for the session. */
function AiExplanation({ f }: { f: SecurityFinding }) {
  const { projectId } = useWorkspace();
  const key = `${projectId}|${f.id}`;
  const [, rerender] = useState(0);

  useEffect(() => {
    if (explanations.has(key)) return;
    explanations.set(key, { state: "loading" });
    rerender((n) => n + 1);
    api
      .explainFinding(projectId, f.id)
      .then((result) => explanations.set(key, { state: "done", result }))
      .catch((e: unknown) =>
        explanations.set(key, { state: "error", message: e instanceof ApiError ? e.message : "The explanation could not be loaded." }),
      )
      .finally(() => rerender((n) => n + 1));
  }, [key, projectId, f.id]);

  const state = explanations.get(key) ?? { state: "loading" };
  const ok = state.state === "done" && state.result.status === "ok" ? state.result : null;
  return (
    <section className="sec-finding__ai" aria-label="Explanation for this code" aria-live="polite">
      <h5 className="sec-finding__label">Explanation for this code</h5>
      {state.state === "loading" && <p className="sec-finding__soft">Writing an explanation from the flagged code.</p>}
      {(state.state === "error" || (state.state === "done" && state.result.status === "unavailable")) && (
        <p className="sec-finding__fallback">{UNAVAILABLE}</p>
      )}
      {ok && (
        <>
          <p className="sec-finding__prose">{ok.summary}</p>
          {ok.steps.length > 0 && (
            <ol className="sec-finding__steps">
              {ok.steps.map((s, i) => (
                <li key={i}>
                  <span>{s.text}</span>
                  {s.verified && s.lines ? (
                    <ReferenceChip file={f.file} start={s.lines[0]} end={s.lines[1]} />
                  ) : (
                    s.note && <span className="sec-finding__soft"> {s.note}</span>
                  )}
                </li>
              ))}
            </ol>
          )}
          {ok.fixed_code && (
            <>
              <p className="sec-finding__soft">Suggested change, written by AI. Check it before using it.</p>
              <pre className="sec-finding__code">
                <code>{ok.fixed_code}</code>
              </pre>
            </>
          )}
          {ok.gotchas.length > 0 && (
            <ul className="sec-finding__gotchas">
              {ok.gotchas.map((g, i) => (
                <li key={i}>{g}</li>
              ))}
            </ul>
          )}
          <p className="sec-finding__soft">
            Written by {ok.model_id} from the flagged code with secrets masked. Line references were checked
            {ok.dropped_citations > 0 ? `; ${plural(ok.dropped_citations, "reference", "references")} outside the code shown removed.` : "."}
          </p>
        </>
      )}
    </section>
  );
}

function Finding({ f, open, onToggle }: { f: SecurityFinding; open: boolean; onToggle: () => void }) {
  const bodyId = `sec-body-${f.id.replace(/[^A-Za-z0-9_-]/g, "_")}`;
  return (
    <article className="sec-finding" data-severity={f.severity} aria-labelledby={`${bodyId}-title`}>
      <div className="sec-finding__head">
        <p className="sec-finding__labels">
          <span className="sec-finding__severity">{SEVERITY_LABEL[f.severity]} severity</span>
          <span className="sec-finding__confidence">{f.confidence} confidence</span>
        </p>
        <h4 className="sec-finding__title" id={`${bodyId}-title`}>
          {f.title}
        </h4>
        <ReferenceChip file={f.file} start={f.start_line} end={f.end_line} />
      </div>
      <p className="sec-finding__meta">
        {f.test_name}. {f.cwe}. {f.owasp_category}.
        {f.also_flagged_by.length > 0 && <> Also flagged by {f.also_flagged_by.join(", ")}.</>}
      </p>
      <button type="button" className="link-button sec-finding__toggle" aria-expanded={open} aria-controls={bodyId} onClick={onToggle}>
        {open ? "Hide details" : "Show details and fix"}
      </button>
      <div id={bodyId} hidden={!open}>
        {open && (
          <>
            <Snippet f={f} />
            <h5 className="sec-finding__label">What was found</h5>
            <p className="sec-finding__prose">{f.explanation}</p>
            <h5 className="sec-finding__label">Why it matters</h5>
            <p className="sec-finding__text">{f.why_it_matters}</p>
            <h5 className="sec-finding__label">How to fix it</h5>
            <p className="sec-finding__text">{f.fix}</p>
            <pre className="sec-finding__code" aria-label="Safe example">
              <code>{f.safe_example}</code>
            </pre>
            <AiExplanation f={f} />
          </>
        )}
      </div>
    </article>
  );
}

export function SecurityView() {
  const { projectId } = useWorkspace();
  const [loaded, setLoaded] = useState<Loaded>(() => reports.get(projectId) ?? { state: "loading" });
  const [severity, setSeverity] = useState<SecuritySeverity | "all">("all");
  const [testFilter, setTestFilter] = useState<string>("all");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const findingsRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (reports.get(projectId)?.state === "done") return;
    let cancelled = false;
    api
      .security(projectId)
      .then((report) => {
        const next: Loaded = { state: "done", report };
        reports.set(projectId, next);
        if (!cancelled) setLoaded(next);
      })
      .catch((e: unknown) => {
        if (!cancelled) setLoaded({ state: "error", message: e instanceof ApiError ? e.message : "The security results could not be loaded." });
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const report = loaded.state === "done" ? loaded.report : null;
  const shown = useMemo(
    () =>
      (report?.findings ?? []).filter((f) => (severity === "all" || f.severity === severity) && (testFilter === "all" || f.test_id === testFilter)),
    [report, severity, testFilter],
  );

  const pickTest = (id: string) => {
    setTestFilter((current) => (current === id ? "all" : id));
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    findingsRef.current?.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  };
  const toggle = (id: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="view security">
      <h2 className="view__heading">Security</h2>
      <p className="security__note">{STATIC_NOTE}</p>

      {loaded.state === "loading" && <p className="view__empty">Running the security tests.</p>}
      {loaded.state === "error" && (
        <p className="view__empty pane__error" role="alert">
          {loaded.message}
        </p>
      )}

      {report && (
        <>
          <section className="security__section" aria-labelledby="sec-tests-heading">
            <h3 className="security__heading" id="sec-tests-heading">
              Security tests
            </h3>
            <TestsTable report={report} testFilter={testFilter} onPick={pickTest} />
            {report.bandit && (
              <p className="security__soft">
                Bandit, an independent Python checker, also ran: {plural(report.bandit.matched, "of its results matches", "of its results match")} a
                finding here (marked "Also flagged by Bandit"), out of {report.bandit.results}.
              </p>
            )}
          </section>

          <section className="security__section" aria-labelledby="sec-findings-heading" ref={findingsRef}>
            <h3 className="security__heading" id="sec-findings-heading">
              Findings <span className="view__count">{shown.length}</span>
            </h3>
            <div className="security__filters">
              <label>
                <span>Severity</span>
                <select className="input" value={severity} onChange={(e) => setSeverity(e.target.value as SecuritySeverity | "all")}>
                  <option value="all">All severities ({report.findings.length})</option>
                  {SEVERITIES.map((s) => (
                    <option key={s} value={s}>
                      {SEVERITY_LABEL[s]} ({report.counts[s] ?? 0})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Test</span>
                <select className="input" value={testFilter} onChange={(e) => setTestFilter(e.target.value)}>
                  <option value="all">All tests</option>
                  {report.tests
                    .filter((t) => t.status === "issues")
                    .map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({t.issues})
                      </option>
                    ))}
                </select>
              </label>
            </div>
            <p className="security__soft" aria-live="polite">
              {plural(shown.length, "finding", "findings")}, sorted by severity, then confidence.
            </p>
            {report.findings.length === 0 ? (
              <p className="view__empty">No findings. That does not prove the code is secure; open the Health tab for other issues.</p>
            ) : shown.length === 0 ? (
              <p className="view__empty">No findings match these filters. Choose All severities and All tests to see every finding.</p>
            ) : (
              <div className="security__list">
                {shown.map((f) => (
                  <Finding key={f.id} f={f} open={open.has(f.id)} onToggle={() => toggle(f.id)} />
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
