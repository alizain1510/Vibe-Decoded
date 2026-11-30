import { useMemo, useState } from "react";
import type { Finding, FunctionDetails } from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import "./FunctionsTable.css";

type SortKey = "name" | "file" | "params" | "complexity";
type Sort = { key: SortKey; dir: "ascending" | "descending" };

const ROW_CAP = 200;

const COLUMNS: { key: SortKey | null; label: string; numeric?: boolean }[] = [
  { key: "name", label: "Name" },
  { key: "file", label: "File and lines" },
  { key: "params", label: "Parameters" },
  { key: "complexity", label: "Complexity", numeric: true },
];

function params(f: Finding): string[] {
  const d = f.details as FunctionDetails;
  return d.params
    .filter((p, i) => !(d.is_method && i === 0 && (p.name === "self" || p.name === "cls")))
    .map((p) => (p.kind === "var_positional" ? `*${p.name}` : p.kind === "var_keyword" ? `**${p.name}` : p.name));
}

function compare(a: Finding, b: Finding, key: SortKey): number {
  switch (key) {
    case "name":
      return a.details.qualname.localeCompare(b.details.qualname);
    case "params":
      return params(a).length - params(b).length;
    case "complexity":
      return (a.details.complexity ?? 0) - (b.details.complexity ?? 0);
    case "file":
    default:
      return a.file.localeCompare(b.file) || a.start_line - b.start_line;
  }
}

/** Every function and method, as a sortable table. Lines are reference chips. */
export function FunctionsTable() {
  const { findings, selectedId, select } = useWorkspace();
  const [sort, setSort] = useState<Sort>({ key: "file", dir: "ascending" });
  const [showAll, setShowAll] = useState(false);

  const rows = useMemo(() => {
    const fns = findings.filter((f) => f.kind === "function");
    const sorted = [...fns].sort((a, b) => compare(a, b, sort.key) || compare(a, b, "file"));
    return sort.dir === "descending" ? sorted.reverse() : sorted;
  }, [findings, sort]);

  const visible = showAll ? rows : rows.slice(0, ROW_CAP);

  const toggle = (key: SortKey) =>
    setSort((s) =>
      s.key === key
        ? { key, dir: s.dir === "ascending" ? "descending" : "ascending" }
        : { key, dir: key === "complexity" ? "descending" : "ascending" },
    );

  if (rows.length === 0) {
    return <p className="view__empty">This project has no functions. Open a file from the project tree to read its code.</p>;
  }

  return (
    <div className="fn-table">
      <div>
        <table>
          <caption className="visually-hidden">
            Functions and methods, sorted by {sort.key} ({sort.dir})
          </caption>
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th
                  key={c.label}
                  scope="col"
                  className={c.numeric ? "num" : undefined}
                  aria-sort={c.key && sort.key === c.key ? sort.dir : undefined}
                >
                  {c.key ? (
                    <button type="button" className="fn-table__sort" onClick={() => toggle(c.key!)}>
                      {c.label}
                      <span className="fn-table__dir" aria-hidden="true">
                        {sort.key === c.key
                          ? c.numeric || c.key === "params"
                            ? sort.dir === "ascending" ? " (low-high)" : " (high-low)"
                            : sort.dir === "ascending" ? " (a-z)" : " (z-a)"
                          : ""}
                      </span>
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((f) => {
              const p = params(f);
              const d = f.details as FunctionDetails;
              return (
                <tr key={f.id} aria-current={selectedId === f.id ? "true" : undefined}>
                  <th scope="row">
                    <button type="button" className="fn-table__name" onClick={() => select(f.id)}>
                      {d.qualname.split(".").map((part, i) => (
                        <span key={i}>
                          {i > 0 && (
                            <>
                              .<wbr />
                            </>
                          )}
                          {part}
                        </span>
                      ))}
                    </button>
                  </th>
                  <td>
                    <ReferenceChip file={f.file} start={f.start_line} end={f.end_line} />
                  </td>
                  <td>
                    {p.length === 0 ? <span className="fn-table__none">None</span> : <code>{p.join(", ")}</code>}
                  </td>
                  <td className="num">
                    <span className="fn-table__cx-label">Complexity </span>
                    {d.complexity ?? ""}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.length > ROW_CAP && (
        <button type="button" className="button fn-table__more" onClick={() => setShowAll((v) => !v)}>
          {showAll ? `Show the first ${ROW_CAP}` : `Show all ${rows.length} functions`}
        </button>
      )}
    </div>
  );
}
