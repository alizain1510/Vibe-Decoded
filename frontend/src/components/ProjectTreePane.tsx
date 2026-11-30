import { useMemo, useState } from "react";
import type { Finding, ProjectFile } from "../api";
import { useWorkspace } from "../state/workspace";
import "./ProjectTreePane.css";

type Dir = { name: string; path: string; dirs: Map<string, Dir>; files: ProjectFile[] };

function buildTree(files: ProjectFile[]): Dir {
  const root: Dir = { name: "", path: "", dirs: new Map(), files: [] };
  for (const f of files) {
    const parts = f.path.split("/");
    let dir = root;
    for (const part of parts.slice(0, -1)) {
      const path = dir.path ? `${dir.path}/${part}` : part;
      if (!dir.dirs.has(part)) dir.dirs.set(part, { name: part, path, dirs: new Map(), files: [] });
      dir = dir.dirs.get(part)!;
    }
    dir.files.push(f);
  }
  return root;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function fileMeta(counts: Record<string, number> | undefined, language: string | undefined): string {
  if (!counts) return language ?? "";
  const parts = [plural(counts.function ?? 0, "function", "functions")];
  if (language) parts.unshift(language);
  if (counts.class) parts.push(plural(counts.class, "class", "classes"));
  return parts.join(", ");
}

/** Classes (with their methods) and top-level functions of one file, in source order. */
function outline(findings: Finding[], file: string) {
  const inFile = findings.filter((f) => f.file === file && (f.kind === "function" || f.kind === "class"));
  const classes = inFile.filter((f) => f.kind === "class" && !f.details.parent_function && !f.details.parent_class);
  const classNames = new Set(inFile.filter((f) => f.kind === "class").map((f) => f.details.qualname));
  // A C++ method defined outside its class (`Circle::area` in shapes.cpp) is listed at the top of its own file.
  const topFunctions = inFile.filter(
    (f) => f.kind === "function" && !f.details.parent_function && (!f.details.parent_class || !classNames.has(f.details.parent_class)),
  );
  const items = [...classes, ...topFunctions].sort((a, b) => a.start_line - b.start_line);
  return items.map((item) => ({
    item,
    children:
      item.kind === "class"
        ? inFile.filter((f) => f.kind === "function" && f.details.parent_class === item.details.qualname)
        : [],
  }));
}

type PaneProps = {
  /** Wide layout only: collapse the pane to a rail. */
  onHide?: () => void;
};

export function ProjectTreePane({ onHide }: PaneProps = {}) {
  const { summary, findings, activeFile, selectedId, openFile, select } = useWorkspace();
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const files = summary?.files ?? [];
  const tree = useMemo(() => buildTree(files), [files]);
  const perFile = summary?.summary.per_file ?? {};
  const fileInfo = summary?.file_info ?? {};
  const languageLabel = (id: string) => summary?.summary.languages?.[id]?.label ?? id;
  const activeOutline = useMemo(() => (activeFile ? outline(findings, activeFile) : []), [findings, activeFile]);

  const toggleDir = (path: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });

  const symbol = (f: Finding, nested: boolean) => (
    <li key={f.id}>
      <button
        type="button"
        className={`tree__symbol${nested ? " tree__symbol--nested" : ""}`}
        aria-current={selectedId === f.id ? "true" : undefined}
        onClick={() => select(f.id)}
      >
        {f.kind === "class" && (
          <span className="tree__symbol-kind">{f.details.type_kind === "struct" || f.details.type_kind === "interface" ? f.details.type_kind : "class"}</span>
        )}
        <span className="tree__symbol-name">{!nested && f.details.parent_class ? f.details.qualname : f.name}</span>
        {f.kind !== "class" && <span className="visually-hidden">{f.details.is_method ? " (method)" : " (function)"}</span>}
      </button>
    </li>
  );

  const renderDir = (dir: Dir, depth: number): React.ReactNode[] => {
    const rows: React.ReactNode[] = [];
    for (const sub of [...dir.dirs.values()].sort((a, b) => a.name.localeCompare(b.name))) {
      const isCollapsed = collapsed.has(sub.path);
      rows.push(
        <li key={`d:${sub.path}`}>
          <button
            type="button"
            className="tree__dir"
            style={{ paddingLeft: `calc(var(--space-4) + ${depth} * var(--space-4))` }}
            aria-expanded={!isCollapsed}
            onClick={() => toggleDir(sub.path)}
          >
            <span className="tree__caret" aria-hidden="true">
              {isCollapsed ? "+" : "-"}
            </span>
            {sub.name}/
          </button>
          {!isCollapsed && <ul className="tree__list">{renderDir(sub, depth + 1)}</ul>}
        </li>,
      );
    }
    for (const f of dir.files) {
      const name = f.path.split("/").pop();
      const isActive = f.path === activeFile;
      rows.push(
        <li key={`f:${f.path}`}>
          <button
            type="button"
            className="tree__item"
            style={{ paddingLeft: `calc(var(--space-4) - var(--rule-active) + ${depth} * var(--space-4))` }}
            aria-current={isActive ? "true" : undefined}
            onClick={() => openFile(f.path)}
          >
            <span className="tree__line">
              <span className="tree__path">{name}</span>
              {fileInfo[f.path] && (
                <span className="tree__role">
                  <span className="visually-hidden">, role: </span>
                  {fileInfo[f.path].role_label}
                </span>
              )}
            </span>
            <span className="tree__meta">{fileMeta(perFile[f.path], f.language ? languageLabel(f.language) : undefined)}</span>
          </button>
          {isActive && activeOutline.length > 0 && (
            <ul className="tree__outline" aria-label={`Classes and functions in ${name}`}>
              {activeOutline.map(({ item, children }) => (
                <li key={item.id}>
                  <ul className="tree__list">
                    {symbol(item, false)}
                    {children.map((c) => symbol(c, true))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </li>,
      );
    }
    return rows;
  };

  return (
    <aside className="pane tree" aria-labelledby="tree-heading">
      <div className="pane__bar">
        <h2 className="pane__title tree__heading" id="tree-heading">
          Project files
        </h2>
        <span className="tree__count">{files.length}</span>
        {onHide && (
          <button type="button" className="pane-control tree__hide" onClick={onHide} aria-label="Hide project files">
            Hide
          </button>
        )}
        <button
          type="button"
          className="tree__toggle"
          aria-expanded={open}
          aria-controls="tree-list"
          onClick={() => setOpen((v) => !v)}
        >
          {open ? "Hide project files" : `Show project files (${files.length})`}
        </button>
      </div>
      <div className="pane__body tree__body" id="tree-list" data-open={open}>
        {files.length === 0 ? (
          <p className="pane__empty">No source files were analyzed in this project.</p>
        ) : (
          <ul className="tree__list tree__root">{renderDir(tree, 0)}</ul>
        )}
      </div>
    </aside>
  );
}
