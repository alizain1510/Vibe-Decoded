import { useEffect, useMemo, useState } from "react";
import { api, ApiError, type Grade, type Language, type Level, type PracticeSet } from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import "./PracticeView.css";

type Scores = Record<string, Record<string, number>>; // module -> question key -> score (0-100)

const storageKey = (projectId: string) => `vd-practice-${projectId}`;

function loadScores(projectId: string): Scores {
  try {
    return JSON.parse(localStorage.getItem(storageKey(projectId)) ?? "{}") as Scores;
  } catch {
    return {};
  }
}

function saveScores(projectId: string, scores: Scores) {
  try {
    localStorage.setItem(storageKey(projectId), JSON.stringify(scores));
  } catch {
    // Storage can be unavailable (private mode); scores then last for this visit only.
  }
}

type Result = { state: "checking" } | { state: "done"; grade: Grade } | { state: "error"; message: string };
const VERDICT: Record<string, string> = { correct: "Correct", "partly correct": "Partly correct", incorrect: "Not yet correct" };

export function PracticeView() {
  const { projectId, summary, select, openRange } = useWorkspace();
  const modules = useMemo(
    () => (summary?.files ?? []).filter((f) => (summary?.summary.per_file[f.path]?.function ?? 0) > 0).map((f) => f.path),
    [summary],
  );
  const [module, setModule] = useState(() => {
    const perFile = summary?.summary.per_file ?? {};
    return [...modules].sort((a, b) => (perFile[b]?.function ?? 0) - (perFile[a]?.function ?? 0))[0] ?? "";
  });
  const [level, setLevel] = useState<Level>("exam");
  const [language, setLanguage] = useState<Language>("en");
  const [set, setSet] = useState<PracticeSet | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [scores, setScores] = useState<Scores>(() => loadScores(projectId));

  useEffect(() => saveScores(projectId, scores), [projectId, scores]);

  async function start() {
    setLoading(true);
    setError(null);
    setSet(null);
    setResult(null);
    setAnswer("");
    setIndex(0);
    try {
      setSet(await api.practiceQuestions(projectId, module, level, language));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The questions could not be loaded. Try again.");
    }
    setLoading(false);
  }

  const question = set?.questions[index];
  const record = (score: number) => {
    if (!question || !set) return;
    setScores((prev) => ({ ...prev, [set.module]: { ...(prev[set.module] ?? {}), [question.question]: score } }));
  };

  async function check() {
    if (!question) return;
    if (!answer.trim()) {
      setResult({ state: "error", message: "Write an answer first, then check it." });
      return;
    }
    setResult({ state: "checking" });
    try {
      const grade = await api.practiceGrade(projectId, question.node_id, question.question, answer, level, language);
      setResult({ state: "done", grade });
      if (grade.status === "ok") record(grade.score);
    } catch (e) {
      setResult({ state: "error", message: e instanceof ApiError ? e.message : "The answer could not be checked. Try again." });
    }
  }

  function next() {
    setIndex((i) => i + 1);
    setAnswer("");
    setResult(null);
  }

  const done = result?.state === "done" ? result.grade : null;
  const graded = done?.status === "ok" ? done : null;
  const selfMark = done?.status === "unavailable" ? done : null;
  const marked = question && set ? scores[set.module]?.[question.question] : undefined;

  return (
    <div className="view practice">
      <h2 className="view__heading">Practice</h2>
      <p className="view__lede">Questions about your own functions. Write an answer, then check it against the code.</p>

      <div className="practice__controls">
        <label className="practice__field">
          <span>Module</span>
          <select className="input practice__module" value={module} onChange={(e) => setModule(e.target.value)}>
            {modules.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <label className="practice__field">
          <span>Level</span>
          <select className="input" value={level} onChange={(e) => setLevel(e.target.value as Level)}>
            <option value="beginner">Beginner</option>
            <option value="exam">Exam-ready</option>
            <option value="interviewer">Interviewer</option>
          </select>
        </label>
        <label className="practice__field">
          <span>Language</span>
          <select className="input" value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
            <option value="en">English</option>
            <option value="roman_urdu">Roman Urdu</option>
          </select>
        </label>
        <button type="button" className="button button--primary" onClick={start} disabled={loading || !module}>
          Start practice
        </button>
      </div>

      <div aria-live="polite">
        {loading && <p className="practice__status">Writing questions from {module}.</p>}
        {error && (
          <p className="practice__error" role="alert">
            {error}
          </p>
        )}
        {set?.message && <p className="practice__source">{set.message}</p>}
        {set?.status === "empty" && <p className="view__empty">{set.message}</p>}
      </div>

      {set && question && (
        <section className="practice__card" aria-labelledby="practice-question">
          <p className="practice__progress">
            Question {index + 1} of {set.questions.length}, from {set.module}
          </p>
          <h3 className="practice__question" id="practice-question" lang={language === "roman_urdu" ? "ur-Latn" : "en"}>
            {question.question}
          </h3>
          <p className="practice__about">
            About{" "}
            <button type="button" className="practice__node" onClick={() => select(question.node_id)}>
              {question.node_name}
            </button>{" "}
            <ReferenceChip file={question.file} start={question.lines[0]} end={question.lines[1]} />
          </p>
          <label className="practice__answer">
            <span>Your answer</span>
            <textarea className="input" rows={5} value={answer} onChange={(e) => setAnswer(e.target.value)} />
          </label>
          <div className="practice__actions">
            <button type="button" className="button button--primary" onClick={check} disabled={result?.state === "checking"}>
              Check answer
            </button>
            <button type="button" className="button" onClick={() => openRange(question.file, question.lines[0], question.lines[1])}>
              Show the code
            </button>
          </div>

          <div aria-live="polite">
            {result?.state === "checking" && <p className="practice__status">Checking your answer against the code.</p>}
            {result?.state === "error" && (
              <p className="practice__error" role="alert">
                {result.message}
              </p>
            )}
          </div>

          {graded && (
            <div className="practice__feedback" lang={language === "roman_urdu" ? "ur-Latn" : "en"}>
              <h4 className="practice__verdict" data-verdict={graded.verdict}>
                {VERDICT[graded.verdict]} <span className="practice__score">Score {graded.score} of 100</span>
              </h4>
              <p className="practice__prose">{graded.feedback}</p>
              {graded.missing.length > 0 && (
                <>
                  <h5 className="practice__subheading">What was missing</h5>
                  <ul className="practice__missing">
                    {graded.missing.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                </>
              )}
              {graded.lines && <ReferenceChip file={graded.file} start={graded.lines[0]} end={graded.lines[1]} />}
              <p className="practice__note" lang="en">
                Graded by {graded.model_id} against lines {question.lines[0]}-{question.lines[1]} of {question.file}.
              </p>
            </div>
          )}

          {selfMark && (
            <div className="practice__feedback">
              <p className="practice__source">{selfMark.message}</p>
              {question.answer_points.length > 0 && (
                <>
                  <h5 className="practice__subheading">A good answer mentions</h5>
                  <ul className="practice__missing">
                    {question.answer_points.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                </>
              )}
              <div className="practice__actions" role="group" aria-label="Mark your answer">
                <button type="button" className="button" aria-pressed={marked === 100} onClick={() => record(100)}>
                  I got it right
                </button>
                <button type="button" className="button" aria-pressed={marked === 0} onClick={() => record(0)}>
                  Not yet
                </button>
              </div>
            </div>
          )}

          <div className="practice__next">
            {index + 1 < set.questions.length ? (
              <button type="button" className="button" onClick={next}>
                Next question
              </button>
            ) : (
              <button type="button" className="button" onClick={start}>
                Start practice again
              </button>
            )}
          </div>
        </section>
      )}

      <section className="practice__scores" aria-labelledby="scores-heading">
        <h3 className="view__heading practice__scores-heading" id="scores-heading">
          Your understanding by module
        </h3>
        <table className="totals">
          <caption className="visually-hidden">Average score per module from checked answers</caption>
          <thead>
            <tr>
              <th scope="col">Module</th>
              <th scope="col">Answered</th>
              <th scope="col">Score</th>
            </tr>
          </thead>
          <tbody>
            {modules.map((m) => {
              const values = Object.values(scores[m] ?? {});
              const avg = values.length ? Math.round(values.reduce((a, b) => a + b, 0) / values.length) : null;
              return (
                <tr key={m}>
                  <th scope="row">
                    <code>{m}</code>
                  </th>
                  <td>{values.length}</td>
                  <td>{avg === null ? "Not started" : `${avg}%`}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
}
