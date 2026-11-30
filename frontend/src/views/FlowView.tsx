import { useEffect, useMemo, useState } from "react";
import { api, ApiError, type Flow } from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import "./FlowView.css";

const DEPTHS = [2, 3, 4, 5, 6, 8, 10];

export function FlowView() {
  const { projectId, findings, byId, select, summary } = useWorkspace();
  const approximate = summary?.summary.approximate_calls ?? false;
  const entries = useMemo(() => {
    // Each entry point starts from a function the flow can follow: its own function (routes,
    // click), the function it sits in (argparse), or the __main__ block itself.
    const startOf = (f: (typeof findings)[number]): string | null => {
      if (f.details.function_id) return f.details.function_id;
      if (Array.isArray(f.details.calls)) return f.id; // __main__ blocks, package.json entry files
      const owner = findings.find((x) => x.kind === "function" && x.file === f.file && x.details.qualname === f.details.owner);
      return owner?.id ?? null;
    };
    const points = findings
      .filter((f) => f.kind === "entry_point")
      .sort((a, b) => Number(Array.isArray(b.details.calls)) - Number(Array.isArray(a.details.calls)))
      .flatMap((f) => {
        const id = startOf(f);
        return id ? [{ id, label: f.name }] : [];
      });
    const functions = findings
      .filter((f) => f.kind === "function")
      .map((f) => ({ id: f.id, label: `${f.details.qualname} (${f.file})` }))
      .sort((a, b) => a.label.localeCompare(b.label));
    return { points, functions };
  }, [findings]);

  const [entry, setEntry] = useState<string>(() => entries.points[0]?.id ?? entries.functions[0]?.id ?? "");
  const [depth, setDepth] = useState(6);
  const [flow, setFlow] = useState<Flow | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!entry) return;
    let cancelled = false;
    setError(null);
    api
      .flow(projectId, entry, depth)
      .then((f) => !cancelled && setFlow(f))
      .catch((e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : "The call chain could not be loaded."));
    return () => {
      cancelled = true;
    };
  }, [projectId, entry, depth]);

  const callerFile = (callerId: string | null) => {
    if (!callerId) return null;
    return byId.get(callerId)?.file ?? flow?.steps.find((s) => s.id === callerId)?.file ?? null;
  };

  if (!entry) {
    return (
      <div className="view">
        <h2 className="view__heading">Flow</h2>
        <p className="view__empty">This project has no functions to follow. Open the Overview tab to see what was analyzed.</p>
      </div>
    );
  }

  return (
    <div className="view flow">
      <h2 className="view__heading">Flow</h2>
      <div className="flow__controls">
        <label className="flow__field">
          <span>Start from</span>
          <select className="input flow__select" value={entry} onChange={(e) => setEntry(e.target.value)}>
            {entries.points.length > 0 && (
              <optgroup label="Entry points">
                {entries.points.map((p) => (
                  <option key={`e:${p.id}`} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </optgroup>
            )}
            <optgroup label="Functions">
              {entries.functions.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.label}
                </option>
              ))}
            </optgroup>
          </select>
        </label>
        <label className="flow__field flow__field--depth">
          <span>Depth</span>
          <select className="input" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
            {DEPTHS.map((d) => (
              <option key={d} value={d}>
                {d} levels
              </option>
            ))}
          </select>
        </label>
      </div>

      {error && (
        <p className="pane__error" role="alert">
          {error}
        </p>
      )}
      {flow && (
        <>
          <p className="flow__summary" aria-live="polite">
            {flow.steps.length === 1
              ? `${flow.entry.name} does not call any function defined in this project.`
              : `${flow.steps.length} steps, in the order the code makes the calls.`}
          </p>
          {approximate && <p className="flow__note">Calls are matched by name, so some links may be approximate.</p>}
          <ol className="flow__steps">
            {flow.steps.map((s) => {
              const fn = byId.get(s.id);
              const file = callerFile(s.caller_id);
              return (
                <li key={`${s.step}`} className="flow__step" style={{ "--depth": Math.min(s.depth, 8) } as React.CSSProperties}>
                  <span className="flow__num">{s.step}</span>
                  <div className="flow__body">
                    <div className="flow__line">
                      {fn ? (
                        <button type="button" className="flow__name" onClick={() => select(fn.id)}>
                          {s.name}
                        </button>
                      ) : (
                        <span className="flow__name flow__name--plain">{s.name}</span>
                      )}
                      <ReferenceChip file={s.file} start={s.start_line} end={s.end_line} />
                    </div>
                    {s.call_line !== null && file && (
                      <p className="flow__meta">
                        Called on <ReferenceChip file={file} start={s.call_line} />
                        {s.call_lines.length > 1 && ` and ${s.call_lines.length - 1} more ${s.call_lines.length === 2 ? "line" : "lines"}`}
                      </p>
                    )}
                    {s.recursive && <p className="flow__note">Calls back into a function already in this chain (recursion), so it is not expanded again.</p>}
                    {s.repeated && <p className="flow__note">Already followed above, so it is not expanded again.</p>}
                    {s.depth_limited && <p className="flow__note">Stops here. Increase the depth to see what it calls.</p>}
                  </div>
                </li>
              );
            })}
          </ol>
          {flow.truncated && <p className="flow__note">The chain was cut after {flow.steps.length} steps.</p>}
        </>
      )}
    </div>
  );
}
