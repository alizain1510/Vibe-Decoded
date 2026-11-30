import { useEffect, useState } from "react";
import { api, ApiError, type Explanation, type Finding, type Language, type Level } from "../api";
import { useWorkspace } from "../state/workspace";
import { ReferenceChip } from "./ReferenceChip";
import "./ExplainPanel.css";

const LEVELS: { id: Level; label: string }[] = [
  { id: "beginner", label: "Beginner" },
  { id: "exam", label: "Exam-ready" },
  { id: "interviewer", label: "Interviewer" },
];
const LANGUAGES: { id: Language; label: string }[] = [
  { id: "en", label: "English" },
  { id: "roman_urdu", label: "Roman Urdu" },
];

type Entry = { state: "loading" } | { state: "done"; result: Explanation } | { state: "error"; message: string };

// Kept outside the component so explanations survive switching between functions.
const results = new Map<string, Entry>();

/** "Explain this function": an AI explanation checked against the node's lines. */
export function ExplainPanel({ node }: { node: Finding }) {
  const { projectId } = useWorkspace();
  const [level, setLevel] = useState<Level>("beginner");
  const [language, setLanguage] = useState<Language>("en");
  const [, rerender] = useState(0);

  const key = `${projectId}|${node.id}|${level}|${language}`;
  const entry = results.get(key);
  const noun = node.kind === "class" ? "class" : "function";

  async function run() {
    results.set(key, { state: "loading" });
    rerender((n) => n + 1);
    try {
      const result = await api.explain(projectId, node.id, level, language);
      results.set(key, { state: "done", result });
    } catch (e) {
      results.set(key, { state: "error", message: e instanceof ApiError ? e.message : "The explanation could not be loaded. Try again." });
    }
    rerender((n) => n + 1);
  }

  // After the first "Explain", switching the level or language fetches that version right away
  // (instantly when it was fetched before), instead of leaving the panel empty until the button is pressed again.
  const explainedBefore = [...results.keys()].some((k) => k.startsWith(`${projectId}|${node.id}|`));
  useEffect(() => {
    if (explainedBefore && !results.has(key)) void run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const result = entry?.state === "done" ? entry.result : null;
  const ok = result?.status === "ok" ? result : null;

  return (
    <section className="explain" aria-labelledby={`explain-${node.id}`}>
      <h4 className="visually-hidden" id={`explain-${node.id}`}>
        Explanation of {node.name}
      </h4>
      <button type="button" className="button button--primary explain__button" onClick={run} disabled={entry?.state === "loading"}>
        Explain this {noun}
      </button>
      <div className="explain__options">
        <label>
          <span>Level</span>
          <select className="input" value={level} onChange={(e) => setLevel(e.target.value as Level)}>
            {LEVELS.map((l) => (
              <option key={l.id} value={l.id}>
                {l.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Language</span>
          <select className="input" value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
            {LANGUAGES.map((l) => (
              <option key={l.id} value={l.id}>
                {l.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div aria-live="polite">
        {entry?.state === "loading" && <p className="explain__status">Writing the explanation from the analysis.</p>}
        {entry?.state === "error" && (
          <p className="explain__error" role="alert">
            {entry.message}
          </p>
        )}
        {result?.status === "unavailable" && <p className="explain__unavailable">{result.message}</p>}
      </div>

      {ok && (
        <article className="explain__body" lang={ok.language === "roman_urdu" ? "ur-Latn" : "en"}>
          <h4 className="explain__heading">Explanation</h4>
          <p className="explain__summary">{ok.summary}</p>
          {!ok.summary_verified && (
            <p className="explain__note">The summary mentions a line outside this {noun}. Rely on the line references below.</p>
          )}
          {ok.steps.length > 0 && (
            <ol className="explain__steps">
              {ok.steps.map((s, i) => (
                <li key={i}>
                  <p>{s.text}</p>
                  {s.verified && s.lines ? (
                    <ReferenceChip file={node.file} start={s.lines[0]} end={s.lines[1]} />
                  ) : (
                    s.note && <p className="explain__note">{s.note}</p>
                  )}
                </li>
              ))}
            </ol>
          )}
          {ok.concepts_used.length > 0 && (
            <>
              <h5 className="explain__subheading">Concepts used</h5>
              <p className="explain__list">{ok.concepts_used.join(", ")}</p>
            </>
          )}
          {ok.gotchas.length > 0 && (
            <>
              <h5 className="explain__subheading">Watch out for</h5>
              <ul className="explain__gotchas">
                {ok.gotchas.map((g) => (
                  <li key={g}>{g}</li>
                ))}
              </ul>
            </>
          )}
          <p className="explain__footer" lang="en">
            Written by {ok.model_id} from the analysis. Every line reference was checked against lines {ok.start_line}-
            {ok.end_line}
            {ok.dropped_citations > 0
              ? `; ${ok.dropped_citations} reference${ok.dropped_citations === 1 ? " that pointed" : "s that pointed"} outside this ${noun} ${ok.dropped_citations === 1 ? "was" : "were"} removed.`
              : "."}
          </p>
        </article>
      )}
    </section>
  );
}
