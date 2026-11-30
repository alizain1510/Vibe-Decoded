import { useMemo, useState } from "react";
import type { FileInfo } from "../api";
import { useKnownPurposes } from "../state/filePurpose";
import { useWorkspace } from "../state/workspace";
import "./FilesTable.css";

type SortKey = "file" | "role" | "lines" | "functions" | "classes";
type Sort = { key: SortKey; dir: "ascending" | "descending" };

const COLUMNS: { key: SortKey | null; label: string; numeric?: boolean }[] = [
  { key: "file", label: "File" },
  { key: "role", label: "Role" },
  { key: null, label: "Purpose" },
  { key: "lines", label: "Lines", numeric: true },
  { key: "functions", label: "Functions", numeric: true },
  { key: "classes", label: "Classes", numeric: true },
];

function compare(a: FileInfo, b: FileInfo, key: SortKey): number {
  switch (key) {
    case "role":
      return a.role_label.localeCompare(b.role_label);
    case "lines":
      return a.lines - b.lines;
    case "functions":
      return a.function_count - b.function_count;
    case "classes":
      return a.class_count - b.class_count;
    case "file":
    default:
      return a.path.localeCompare(b.path);
  }
}

/** Every file with its role and a one-sentence purpose, as a sortable table. Rows open the file. */
export function FilesTable() {
  const { projectId, summary, activeFile, openFile } = useWorkspace();
  const known = useKnownPurposes(projectId);
  const [sort, setSort] = useState<Sort>({ key: "file", dir: "ascending" });

  const rows = useMemo(() => {
    const files = Object.values(summary?.file_info ?? {});
    const sorted = [...files].sort((a, b) => compare(a, b, sort.key) || compare(a, b, "file"));
    return sort.dir === "descending" ? sorted.reverse() : sorted;
  }, [summary, sort]);

  const toggle = (key: SortKey) =>
    setSort((s) =>
      s.key === key
        ? { key, dir: s.dir === "ascending" ? "descending" : "ascending" }
        : { key, dir: key === "file" || key === "role" ? "ascending" : "descending" },
    );

  if (rows.length === 0) {
    return <p className="view__empty">No source files were analyzed. Upload a project with supported files to see what each file does.</p>;
  }

  return (
    <div className="files-table">
      <div className="files-table__scroll">
      <table>
        <caption className="visually-hidden">
          Files with their role and purpose, sorted by {sort.key} ({sort.dir})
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
                  <button type="button" className="files-table__sort" onClick={() => toggle(c.key!)}>
                    {c.label}
                    <span className="files-table__dir" aria-hidden="true">
                      {sort.key === c.key
                        ? c.numeric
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
          {rows.map((f) => (
            <tr key={f.path} aria-current={activeFile === f.path ? "true" : undefined}>
              <th scope="row">
                <button type="button" className="files-table__file" onClick={() => openFile(f.path)}>
                  {f.path.split("/").map((part, i) => (
                    <span key={i}>
                      {i > 0 && (
                        <>
                          /<wbr />
                        </>
                      )}
                      {part}
                    </span>
                  ))}
                </button>
              </th>
              <td className="files-table__role">{f.role_label}</td>
              <td className="files-table__purpose">{known.get(f.path) ?? f.purpose}</td>
              <td className="num">
                {f.lines}
                <span className="files-table__unit"> lines</span>
              </td>
              <td className="num">
                {f.function_count}
                <span className="files-table__unit"> {f.function_count === 1 ? "function" : "functions"}</span>
              </td>
              <td className="num">
                {f.class_count}
                <span className="files-table__unit"> {f.class_count === 1 ? "class" : "classes"}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      <p className="files-table__note">
        Roles come from evidence in the code. A purpose written by AI appears once you open the file; until then the row shows a
        sentence built from the analysis.
      </p>
    </div>
  );
}
