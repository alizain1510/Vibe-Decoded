// Typed client for the FastAPI backend. All requests go through the Vite /api proxy.

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024; // mirrors the server cap; the server is authoritative

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const SERVER_DOWN =
  "The analysis server did not respond. Check that the backend is running on port 8000, then try again.";

// ---- types ------------------------------------------------------------------------

export type Kind = "function" | "class" | "entry_point" | "oop" | "structure" | "algorithm" | "health" | "component";

export type Param = {
  name: string;
  kind: "positional_only" | "positional_or_keyword" | "var_positional" | "keyword_only" | "var_keyword";
  annotation: string | null;
  default: string | null;
};

export type Call = { name: string; line: number; target: string | null };

export type Caller = {
  id: string | null;
  name: string;
  file: string;
  start_line: number;
  end_line: number;
  call_line: number;
};

export type Finding = {
  id: string;
  kind: Kind;
  name: string;
  file: string;
  start_line: number;
  end_line: number;
  details: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
};

export type FunctionDetails = {
  qualname: string;
  module: string;
  def_line: number;
  is_async: boolean;
  is_method: boolean;
  parent_class: string | null;
  parent_function: string | null;
  is_nested: boolean;
  decorators: string[];
  params: Param[];
  return_annotation: string | null;
  size_lines: number;
  complexity: number | null;
  has_docstring: boolean;
  calls: Call[];
  callers: Caller[];
};

export type ClassDetails = {
  qualname: string;
  module: string;
  def_line: number;
  bases: string[];
  metaclass: string | null;
  decorators: string[];
  is_dataclass: boolean;
  type_kind?: "class" | "interface" | "struct"; // tree-sitter languages only
  has_docstring: boolean;
  parent_class: string | null;
  parent_function: string | null;
  methods: { name: string; id: string; start_line: number; end_line: number }[];
  class_attributes: { name: string; line: number; annotation: string | null }[];
  instance_attributes: { name: string; line: number; method: string }[];
  size_lines: number;
};

export type ProjectFile = { path: string; module: string | null; lines: number; language: string };

export type FileRole = "entry_point" | "api" | "models" | "database" | "tests" | "ui" | "config" | "utilities" | "general" | "other";

type Range = { start_line: number; end_line: number };

/** Role, links, and the analysis-only purpose of one file (deterministic, from static analysis). */
export type FileInfo = {
  path: string;
  language: string;
  lines: number;
  role: FileRole;
  role_label: string;
  evidence: { role: FileRole; text: string; start_line: number | null; end_line: number | null }[];
  also_matches: { role: FileRole; role_label: string }[];
  classes: ({ id: string; name: string; type_kind: string } & Range)[];
  functions: ({ id: string; name: string; is_method: boolean } & Range)[];
  class_count: number;
  function_count: number;
  method_count: number;
  standalone_function_count: number;
  key_items: ({ id: string; kind: Kind; name: string } & Range)[];
  constants: string[];
  depends_on: { file: string; lines: number[] }[];
  used_by: { file: string; lines: number[] }[];
  libraries: { name: string; stdlib: boolean }[];
  entry_points: ({ id: string; name: string; concept: string } & Range)[];
  purpose: string;
};

type FilePurposeBase = { path: string; level: Level; language: Language; role: FileRole; role_label: string; fallback_purpose: string; cached: boolean };

export type FilePurpose =
  | (FilePurposeBase & { status: "ok"; model_id: string; purpose: string; description: string; connections: string; removed_sentences: number })
  | (FilePurposeBase & { status: "unavailable"; reason: string; message: string });

export type Totals = Record<string, number>;

export type Summary = {
  project: { id: string; name: string; source: string; url: string | null; created_at: string };
  summary: {
    totals: Totals;
    concepts: Record<string, Record<string, number>>;
    structure_roles: Record<string, number>;
    per_file: Record<string, Record<string, number>>;
    languages: Record<string, { label: string; files: number; lines: number; functions: number; classes: number }>;
    approximate_calls: boolean;
  };
  files: ProjectFile[];
  file_info: Record<string, FileInfo>;
  parse_errors: { file: string; line: number | null; message: string }[];
  external_libraries: { name: string; stdlib: boolean; files: string[] }[];
  skipped_dirs: string[];
  skipped_files: { path: string; reason: string }[];
  skipped_file_count: number;
};

export type SupportedLanguage = { label: string; extensions: string[]; ready: boolean };

export type Created = { project_id: string; name: string; source: string };

export type GraphNode = {
  id: string;
  kind: "file" | "class" | "function";
  label: string;
  file: string;
  start_line: number;
  end_line: number;
  parent: string | null;
};
export type GraphEdge = {
  id: string;
  kind: "calls" | "imports" | "inherits";
  source: string;
  target: string;
  file: string;
  lines: number[];
};
export type Graph = { nodes: GraphNode[]; edges: GraphEdge[] };

export type FlowStep = {
  step: number;
  depth: number;
  id: string;
  name: string;
  kind: string;
  file: string;
  start_line: number;
  end_line: number;
  caller_id: string | null;
  call_line: number | null;
  call_lines: number[];
  recursive: boolean;
  repeated: boolean;
  depth_limited: boolean;
};
export type PracticeQuestion = {
  id: string;
  node_id: string;
  node_name: string;
  file: string;
  question: string;
  lines: [number, number];
  answer_points: string[];
  line_source: "ai" | "analysis";
};
export type PracticeSet = {
  status: "ok" | "empty";
  source: "ai" | "analysis";
  module: string;
  message: string | null;
  questions: PracticeQuestion[];
};
export type Grade =
  | {
      status: "ok";
      score: number;
      verdict: "correct" | "partly correct" | "incorrect";
      feedback: string;
      feedback_verified: boolean;
      missing: string[];
      lines: [number, number] | null;
      file: string;
      model_id: string;
    }
  | { status: "unavailable"; message: string; file: string };

export type Flow = { entry: { id: string; name: string; file: string }; max_depth: number; steps: FlowStep[]; truncated: boolean };

export type Level = "beginner" | "exam" | "interviewer";
export type Language = "en" | "roman_urdu";

export type ExplanationStep = { text: string; lines: [number, number] | null; verified: boolean; note: string | null };

type ExplanationBase = { node_id: string; level: Level; language: Language; start_line: number; end_line: number; cached: boolean };

export type Explanation =
  | (ExplanationBase & {
      status: "ok";
      model_id: string;
      summary: string;
      summary_verified: boolean;
      steps: ExplanationStep[];
      concepts_used: string[];
      gotchas: string[];
      dropped_citations: number;
    })
  | (ExplanationBase & { status: "unavailable"; reason: string; message: string });

export type SecuritySeverity = "critical" | "high" | "medium" | "low" | "info";
export type SecurityConfidence = "high" | "medium" | "low";

export type SecurityTest = {
  id: string;
  name: string;
  checks: string;
  languages: string;
  note: string | null;
  status: "passed" | "issues" | "not_run";
  issues: number;
  reason: string | null;
};

export type SecurityFinding = {
  id: string;
  test_id: string;
  test_name: string;
  title: string;
  severity: SecuritySeverity;
  confidence: SecurityConfidence;
  cwe: string;
  owasp_category: string;
  file: string;
  start_line: number;
  end_line: number;
  snippet: string;
  explanation: string;
  why_it_matters: string;
  fix: string;
  safe_example: string;
  also_flagged_by: string[];
  flow?: { source_line: number; source: string; sink_line: number; sink: string };
};

export type SecurityReport = {
  note: string;
  tests: SecurityTest[];
  findings: SecurityFinding[];
  counts: Record<SecuritySeverity, number>;
  bandit: { results: number; matched: number } | null;
  config_files: string[];
};

type SecurityExplanationBase = {
  finding_id: string;
  level: Level;
  language: Language;
  start_line: number;
  end_line: number;
  cached: boolean;
  fallback: { explanation: string; why_it_matters: string; fix: string; safe_example: string };
};

export type SecurityExplanation =
  | (SecurityExplanationBase & {
      status: "ok";
      model_id: string;
      summary: string;
      summary_verified: boolean;
      steps: ExplanationStep[];
      gotchas: string[];
      dropped_citations: number;
      fixed_code: string;
      shown_lines: [number, number];
    })
  | (SecurityExplanationBase & { status: "unavailable"; reason: string; message: string });

export type ProjectOverview =
  | {
      status: "ok";
      model_id: string;
      summary: string;
      removed_sentences: string[];
      key_parts: { text: string; file: string | null; lines: [number, number] | null; verified: boolean; note: string | null }[];
      dropped_citations: number;
      cached: boolean;
    }
  | { status: "unavailable"; reason: string; message: string; cached: boolean };

// ---- requests ---------------------------------------------------------------------

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    // Not JSON; fall through.
  }
  if (response.status === 404) return "That was not found. Upload the project again.";
  if (response.status >= 500) return SERVER_DOWN;
  return `The request failed with status ${response.status}. Try again.`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError(SERVER_DOWN, 0);
  }
  if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
  return (await response.json()) as T;
}

/** Upload a zip with progress callbacks. XHR is used because fetch cannot report upload progress. */
function uploadZip(file: File, onProgress: (sent: number, total: number) => void): Promise<Created> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/projects");
    xhr.responseType = "json";
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded, e.total);
    };
    xhr.onload = () => {
      const body = xhr.response;
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Created);
      else if (typeof body?.detail === "string") reject(new ApiError(body.detail, xhr.status));
      else reject(new ApiError(xhr.status >= 500 || xhr.status === 0 ? SERVER_DOWN : `Upload failed with status ${xhr.status}.`, xhr.status));
    };
    xhr.onerror = () => reject(new ApiError(SERVER_DOWN, 0));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

const fileCache = new Map<string, Promise<string>>();

export const api = {
  health: () => request<{ status: string }>("/api/health"),

  languages: () => request<{ languages: SupportedLanguage[] }>("/api/languages").then((r) => r.languages),

  uploadZip,

  analyzeUrl: (url: string) =>
    request<Created>("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }),

  loadSample: () => request<Created>("/api/projects/sample", { method: "POST" }),

  summary: (id: string) => request<Summary>(`/api/projects/${encodeURIComponent(id)}/summary`),

  findings: (id: string) =>
    request<{ findings: Finding[]; count: number }>(`/api/projects/${encodeURIComponent(id)}/findings`).then(
      (r) => r.findings,
    ),

  graph: (id: string) => request<Graph>(`/api/projects/${encodeURIComponent(id)}/graph`),

  practiceQuestions: (id: string, module: string, level: Level, language: Language) =>
    request<PracticeSet>(`/api/projects/${encodeURIComponent(id)}/practice/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ module, level, language }),
    }),

  practiceGrade: (id: string, nodeId: string, question: string, answer: string, level: Level, language: Language) =>
    request<Grade>(`/api/projects/${encodeURIComponent(id)}/practice/grade`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: nodeId, question, answer, level, language }),
    }),

  /** Markdown text and its download filename. */
  exportDocs: async (id: string, format: "markdown" | "cheatsheet", sections: string[]) => {
    const params = new URLSearchParams({ format });
    if (format === "markdown") params.set("sections", sections.join(","));
    let response: Response;
    try {
      response = await fetch(`/api/projects/${encodeURIComponent(id)}/export?${params}`);
    } catch {
      throw new ApiError(SERVER_DOWN, 0);
    }
    if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
    const disposition = response.headers.get("content-disposition") ?? "";
    const filename = disposition.match(/filename="([^"]+)"/)?.[1] ?? "docs.md";
    return { text: await response.text(), filename };
  },

  flow: (id: string, entry: string, maxDepth: number) =>
    request<Flow>(
      `/api/projects/${encodeURIComponent(id)}/flow?entry=${encodeURIComponent(entry)}&max_depth=${maxDepth}`,
    ),

  overview: (id: string, level: Level = "beginner", language: Language = "en") =>
    request<ProjectOverview>(`/api/projects/${encodeURIComponent(id)}/explain`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: "project", level, language }),
    }),

  /** What one file does, written by the AI from the file's facts and checked. Asked for when a file is opened. */
  filePurpose: (id: string, path: string, level: Level = "beginner", language: Language = "en") =>
    request<FilePurpose>(`/api/projects/${encodeURIComponent(id)}/file-purpose`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, level, language }),
    }),

  security: (id: string) => request<SecurityReport>(`/api/projects/${encodeURIComponent(id)}/security`),

  /** A checked AI explanation and fix for one security finding; asked for when the finding is opened. */
  explainFinding: (id: string, findingId: string, level: Level = "beginner", language: Language = "en") =>
    request<SecurityExplanation>(`/api/projects/${encodeURIComponent(id)}/security/explain`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ finding_id: findingId, level, language }),
    }),

  explain: (id: string, nodeId: string, level: Level, language: Language) =>
    request<Explanation>(`/api/projects/${encodeURIComponent(id)}/explain`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: nodeId, level, language }),
    }),

  /** Raw source, decoded with the charset the server reports. Cached per project and path. */
  file: (id: string, path: string): Promise<string> => {
    const key = `${id}\u0000${path}`;
    let pending = fileCache.get(key);
    if (!pending) {
      const url = `/api/projects/${encodeURIComponent(id)}/files/${path.split("/").map(encodeURIComponent).join("/")}`;
      pending = fetch(url)
        .catch(() => {
          throw new ApiError(SERVER_DOWN, 0);
        })
        .then(async (r) => {
          if (!r.ok) throw new ApiError(await errorMessage(r), r.status);
          return r.text();
        });
      pending.catch(() => fileCache.delete(key));
      fileCache.set(key, pending);
    }
    return pending;
  },
};
