import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, type Finding, type Summary } from "../api";

export type Highlight = { file: string; start: number; end: number; nonce: number };

type Status = { state: "loading" } | { state: "error"; message: string; status: number } | { state: "ready" };

export type Workspace = {
  projectId: string;
  status: Status;
  summary: Summary | null;
  findings: Finding[];
  byId: Map<string, Finding>;
  activeFile: string | null;
  highlight: Highlight | null;
  selectedId: string | null;
  /** Open a file in the viewer and mark a line range. */
  openRange: (file: string, start: number, end: number) => void;
  openFile: (file: string) => void;
  /** Select a function or class for the Notes pane and show its lines. */
  select: (id: string) => void;
};

const WorkspaceContext = createContext<Workspace | null>(null);

export function WorkspaceProvider({ projectId, children }: { projectId: string; children: ReactNode }) {
  const [status, setStatus] = useState<Status>({ state: "loading" });
  const [summary, setSummary] = useState<Summary | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [activeFile, setActiveFile] = useState<string | null>(null);
  const [highlight, setHighlight] = useState<Highlight | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setStatus({ state: "loading" });
    Promise.all([api.summary(projectId), api.findings(projectId)])
      .then(([s, f]) => {
        if (cancelled) return;
        setSummary(s);
        setFindings(f);
        setActiveFile(s.files[0]?.path ?? null);
        setStatus({ state: "ready" });
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        const err = e instanceof ApiError ? e : new ApiError(String(e), 0);
        setStatus({ state: "error", message: err.message, status: err.status });
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const byId = useMemo(() => new Map(findings.map((f) => [f.id, f])), [findings]);

  const openRange = useCallback((file: string, start: number, end: number) => {
    setActiveFile(file);
    setHighlight({ file, start, end, nonce: Date.now() + Math.random() });
  }, []);

  const openFile = useCallback((file: string) => {
    setActiveFile(file);
    setHighlight(null);
  }, []);

  const select = useCallback(
    (id: string) => {
      const f = byId.get(id);
      if (!f) return;
      setSelectedId(id);
      openRange(f.file, f.start_line, f.end_line);
    },
    [byId, openRange],
  );

  const value = useMemo<Workspace>(
    () => ({
      projectId,
      status,
      summary,
      findings,
      byId,
      activeFile,
      highlight,
      selectedId,
      openRange,
      openFile,
      select,
    }),
    [projectId, status, summary, findings, byId, activeFile, highlight, selectedId, openRange, openFile, select],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): Workspace {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return ctx;
}

export function rangeLabel(file: string, start: number, end: number): string {
  return start === end ? `${file} ${start}` : `${file} ${start}-${end}`;
}
