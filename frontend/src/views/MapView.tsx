import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition, type StylesheetJson } from "cytoscape";
import { api, ApiError, type Graph, type GraphNode } from "../api";
import { ReferenceChip } from "../components/ReferenceChip";
import { useWorkspace } from "../state/workspace";
import "./MapView.css";

type EdgeKind = "calls" | "imports" | "inherits";
const EDGE_KINDS: { id: EdgeKind; label: string }[] = [
  { id: "calls", label: "Calls" },
  { id: "imports", label: "Imports" },
  { id: "inherits", label: "Inheritance" },
];
const NODE_CAP = 120; // functions drawn before "Show all"
const READABLE_ZOOM = 0.6; // labels stay legible at or above this zoom

const graphs = new Map<string, Promise<Graph>>();

function loadGraph(projectId: string): Promise<Graph> {
  let pending = graphs.get(projectId);
  if (!pending) {
    pending = api.graph(projectId);
    pending.catch(() => graphs.delete(projectId));
    graphs.set(projectId, pending);
  }
  return pending;
}

const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Functions kept when capped: the most connected ones by call edges. */
function keptFunctions(graph: Graph, showAll: boolean): Set<string> | null {
  const fns = graph.nodes.filter((n) => n.kind === "function");
  if (showAll || fns.length <= NODE_CAP) return null;
  const degree = new Map<string, number>();
  for (const e of graph.edges) {
    if (e.kind !== "calls") continue;
    degree.set(e.source, (degree.get(e.source) ?? 0) + 1);
    degree.set(e.target, (degree.get(e.target) ?? 0) + 1);
  }
  return new Set(
    [...fns].sort((a, b) => (degree.get(b.id) ?? 0) - (degree.get(a.id) ?? 0)).slice(0, NODE_CAP).map((n) => n.id),
  );
}

/** Compound parent for drawing: files contain classes, classes contain methods. Nested functions sit in their class or file. */
function drawParent(node: GraphNode, byId: Map<string, GraphNode>): string | undefined {
  let parent = node.parent ? byId.get(node.parent) : undefined;
  while (parent && parent.kind === "function") parent = parent.parent ? byId.get(parent.parent) : undefined;
  return parent?.id;
}

type Point = { x: number; y: number };
type Block = { width: number; height: number; place: (origin: Point, out: Record<string, Point>) => void };
const CELL_W = 112; // room for a function circle and its label
const CELL_H = 50;
const GAP = 40; // between blocks inside a file
const FILE_GAP = 80;

/** Lay `count` cells on a grid with at most `maxCols` columns. */
function grid(ids: string[], maxCols: number): Block {
  const cols = Math.max(1, Math.min(maxCols, Math.ceil(Math.sqrt(ids.length))));
  return {
    width: cols * CELL_W,
    height: Math.max(1, Math.ceil(ids.length / cols)) * CELL_H,
    place: (o, out) => ids.forEach((id, i) => (out[id] = { x: o.x + (i % cols) * CELL_W, y: o.y + Math.floor(i / cols) * CELL_H })),
  };
}

/** Shelf-pack blocks into rows no wider than `limit`; returns the packed block. */
function pack(blocks: Block[], limit: number, gap: number): Block {
  const rows: { items: Block[]; width: number; height: number }[] = [];
  for (const b of blocks) {
    const row = rows[rows.length - 1];
    if (row && row.width + gap + b.width <= limit) {
      row.items.push(b);
      row.width += gap + b.width;
      row.height = Math.max(row.height, b.height);
    } else {
      rows.push({ items: [b], width: b.width, height: b.height });
    }
  }
  return {
    width: Math.max(0, ...rows.map((r) => r.width)),
    height: rows.reduce((h, r, i) => h + r.height + (i ? gap : 0), 0),
    place: (o, out) => {
      let y = o.y;
      for (const r of rows) {
        let x = o.x;
        for (const b of r.items) {
          b.place({ x, y }, out);
          x += b.width + gap;
        }
        y += r.height + gap;
      }
    },
  };
}

/**
 * Deterministic layout that mirrors the code's structure: each file is a box; inside it,
 * each class is a block with its methods on a small grid, and top-level functions form one
 * more block. Files are packed in rows whose width is chosen so the whole map has roughly the
 * canvas's shape, which keeps it readable when fitted. Same input, same picture.
 */
function structuredLayout(nodes: GraphNode[], byId: Map<string, GraphNode>, aspect: number): Record<string, Point> {
  const childrenOf = new Map<string, GraphNode[]>();
  for (const n of nodes) {
    const parent = drawParent(n, byId);
    if (parent) childrenOf.set(parent, [...(childrenOf.get(parent) ?? []), n]);
  }
  const byLine = (a: GraphNode, b: GraphNode) => a.start_line - b.start_line;
  const fileBlocks: Block[] = nodes
    .filter((n) => n.kind === "file")
    .map((file) => {
      const members = (childrenOf.get(file.id) ?? []).sort(byLine);
      if (members.length === 0) return grid([file.id], 1);
      const blocks = members
        .filter((m) => m.kind === "class")
        .map((cls) => {
          const methods = (childrenOf.get(cls.id) ?? []).sort(byLine).map((m) => m.id);
          return methods.length ? grid(methods, 3) : grid([cls.id], 1);
        });
      const functions = members.filter((m) => m.kind === "function").map((f) => f.id);
      if (functions.length) blocks.push(grid(functions, 4));
      const widest = Math.max(...blocks.map((b) => b.width));
      return pack(blocks, Math.max(widest, 3 * CELL_W * 2), GAP);
    });

  // Try row widths and keep the packing whose shape is closest to the canvas.
  const widest = Math.max(...fileBlocks.map((b) => b.width));
  const total = fileBlocks.reduce((w, b) => w + b.width + FILE_GAP, 0);
  let best: Block | null = null;
  let bestScore = Infinity;
  for (let limit = widest; limit <= total + FILE_GAP; limit += Math.max(CELL_W, (total - widest) / 24 || CELL_W)) {
    const candidate = pack(fileBlocks, limit, FILE_GAP);
    const score = Math.abs(Math.log(candidate.width / Math.max(candidate.height, 1) / aspect));
    if (score < bestScore) {
      best = candidate;
      bestScore = score;
    }
  }
  const out: Record<string, Point> = {};
  (best ?? pack(fileBlocks, total, FILE_GAP)).place({ x: 0, y: 0 }, out);
  return out;
}

function stylesheet(): StylesheetJson {
  const ink = token("--ink");
  const soft = token("--ink-soft");
  const sheet = token("--sheet");
  const page = token("--page");
  const accent = token("--accent");
  const info = token("--info"); // class outlines and import edges
  const mono = token("--font-mono");
  const sans = token("--font-sans");
  return [
    {
      selector: "node",
      style: {
        label: "data(label)",
        color: ink,
        "font-family": mono,
        "font-size": 10,
        "text-wrap": "ellipsis",
        "text-max-width": "140px",
        "background-color": sheet,
        "border-width": 1,
        "border-color": ink,
      },
    },
    {
      selector: 'node[kind = "function"]',
      style: { shape: "ellipse", width: 14, height: 14, "text-valign": "bottom", "text-margin-y": 3, "font-size": 9 },
    },
    {
      selector: 'node[kind = "class"]',
      style: { shape: "round-rectangle", "text-valign": "top", "text-halign": "center", "text-margin-y": -3, "font-family": sans, padding: "10px", "border-color": info },
    },
    {
      selector: 'node[kind = "file"]',
      style: {
        shape: "rectangle",
        "text-valign": "top",
        "text-halign": "center",
        "text-margin-y": -4,
        "font-size": 11,
        "border-style": "dashed",
        "border-color": soft,
        "background-color": page,
        padding: "16px",
      },
    },
    { selector: 'node[kind = "class"]:childless', style: { width: 30, height: 20 } },
    { selector: 'node[kind = "file"]:childless', style: { width: 22, height: 22 } },
    {
      selector: "edge",
      style: {
        width: 1,
        "line-color": soft,
        "target-arrow-color": soft,
        "target-arrow-shape": "triangle",
        "arrow-scale": 0.6,
        "curve-style": "bezier",
        opacity: 0.5,
      },
    },
    { selector: 'edge[kind = "imports"]', style: { "line-style": "dashed", "line-color": info, "target-arrow-color": info } },
    { selector: 'edge[kind = "inherits"]', style: { "line-style": "dotted", "target-arrow-shape": "triangle-tee" } },
    { selector: "edge.near", style: { opacity: 1, width: 1.5, "line-color": ink, "target-arrow-color": ink } },
    { selector: "node.chosen", style: { "border-color": accent, "border-width": 2 } },
    { selector: 'node.chosen[kind = "function"]', style: { "background-color": accent } },
  ];
}

function GraphCanvas({ graph, kinds, showAll, fitSignal }: { graph: Graph; kinds: Set<EdgeKind>; showAll: boolean; fitSignal: number }) {
  const { selectedId, select, openFile } = useWorkspace();
  const host = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const handlers = useRef({ select, openFile });
  handlers.current = { select, openFile };
  const selectedRef = useRef(selectedId);
  selectedRef.current = selectedId;

  useEffect(() => {
    const byId = new Map(graph.nodes.map((n) => [n.id, n]));
    const kept = keptFunctions(graph, showAll);
    const visible = graph.nodes.filter((n) => n.kind !== "function" || !kept || kept.has(n.id));
    const ids = new Set(visible.map((n) => n.id));
    const elements: ElementDefinition[] = [
      ...visible.map((n) => ({
        group: "nodes" as const,
        data: { id: n.id, label: n.kind === "file" ? n.label : n.label.split(".").pop(), kind: n.kind, parent: drawParent(n, byId) },
      })),
      ...graph.edges
        .filter((e) => ids.has(e.source) && ids.has(e.target) && e.source !== e.target)
        .map((e) => ({ group: "edges" as const, data: { id: e.id, source: e.source, target: e.target, kind: e.kind } })),
    ];

    const box = host.current?.getBoundingClientRect();
    const aspect = box && box.height > 0 ? box.width / box.height : 1.6;
    const cy = cytoscape({
      container: host.current,
      elements,
      style: stylesheet(),
      layout: { name: "preset", positions: structuredLayout(visible, byId, aspect), fit: true, padding: 32 },
      minZoom: 0.1,
      maxZoom: 3,
      boxSelectionEnabled: false,
      autounselectify: true,
    });
    // Open at a readable zoom: everything if it fits legibly, otherwise the top-left of the
    // project (or the selected node). "Fit to view" still shows the whole map.
    if (cy.zoom() < READABLE_ZOOM) {
      cy.zoom(READABLE_ZOOM);
      const focus = selectedRef.current ? cy.getElementById(selectedRef.current) : null;
      if (focus && focus.nonempty()) cy.center(focus);
      else {
        const bb = cy.elements().boundingBox();
        cy.pan({ x: 32 - bb.x1 * READABLE_ZOOM, y: 32 - bb.y1 * READABLE_ZOOM });
      }
    }
    cy.on("tap", "node", (evt) => {
      const node = evt.target;
      const kind = node.data("kind");
      const original = byId.get(node.id());
      if (!original) return;
      if (kind === "file") handlers.current.openFile(original.file);
      else handlers.current.select(original.id);
    });
    cyRef.current = cy;
    // Dev builds only: lets browser tests click real node positions.
    if (import.meta.env.DEV && host.current) (host.current as HTMLDivElement & { __cy?: Core }).__cy = cy;
    document.fonts?.ready.then(() => cy.style(stylesheet()));
    const observer = new ResizeObserver(() => cy.resize());
    if (host.current) observer.observe(host.current);
    return () => {
      observer.disconnect();
      cy.destroy();
      cyRef.current = null;
    };
  }, [graph, showAll]);

  useEffect(() => {
    cyRef.current?.edges().forEach((e) => {
      e.style("display", kinds.has(e.data("kind")) ? "element" : "none");
    });
  }, [kinds, graph, showAll]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.elements().removeClass("chosen near");
    if (selectedId) {
      const node = cy.getElementById(selectedId);
      if (node.nonempty()) {
        node.addClass("chosen");
        node.connectedEdges().addClass("near");
        const bb = node.renderedBoundingBox();
        if (bb.x1 < 0 || bb.y1 < 0 || bb.x2 > cy.width() || bb.y2 > cy.height()) cy.center(node);
      }
    }
  }, [selectedId, graph, showAll]);

  useEffect(() => {
    if (fitSignal) cyRef.current?.fit(undefined, 24);
  }, [fitSignal]);

  return <div className="map__canvas" ref={host} aria-hidden="true" />;
}

/** Keyboard-accessible alternative: every file, class, and function with its connections. */
function MapList({ graph }: { graph: Graph }) {
  const { select, openFile, selectedId } = useWorkspace();
  const counts = useMemo(() => {
    const calls = new Map<string, number>();
    const callers = new Map<string, number>();
    const imports = new Map<string, string[]>();
    for (const e of graph.edges) {
      if (e.kind === "calls") {
        calls.set(e.source, (calls.get(e.source) ?? 0) + 1);
        callers.set(e.target, (callers.get(e.target) ?? 0) + 1);
      } else if (e.kind === "imports") {
        imports.set(e.source, [...(imports.get(e.source) ?? []), e.target.replace(/^file:/, "")]);
      }
    }
    return { calls, callers, imports };
  }, [graph]);
  const files = graph.nodes.filter((n) => n.kind === "file");

  return (
    <div className="map-list">
      {files.map((file) => {
        const members = graph.nodes.filter((n) => n.kind !== "file" && n.file === file.file);
        const imported = counts.imports.get(file.id) ?? [];
        return (
          <section key={file.id} className="map-list__file" aria-label={file.label}>
            <h3 className="map-list__heading">
              <button type="button" className="map-list__file-button" onClick={() => openFile(file.file)}>
                {file.label}
              </button>
            </h3>
            <p className="map-list__meta">{imported.length ? `Imports ${imported.join(", ")}` : "Imports no project files"}</p>
            <ul className="map-list__items">
              {members.map((n) => (
                <li key={n.id} className="map-list__item" aria-current={selectedId === n.id ? "true" : undefined}>
                  <span className="map-list__kind">{n.kind}</span>
                  <button type="button" className="map-list__name" onClick={() => select(n.id)}>
                    {n.label}
                  </button>
                  <ReferenceChip file={n.file} start={n.start_line} end={n.end_line} />
                  {n.kind === "function" && (
                    <span className="map-list__meta">
                      calls {counts.calls.get(n.id) ?? 0}, called by {counts.callers.get(n.id) ?? 0}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

export function MapView() {
  const { projectId, summary } = useWorkspace();
  const approximate = summary?.summary.approximate_calls ?? false;
  const [graph, setGraph] = useState<Graph | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kinds, setKinds] = useState<Set<EdgeKind>>(new Set(["calls", "imports"]));
  const [showAll, setShowAll] = useState(false);
  const [mode, setMode] = useState<"graph" | "list">("graph");
  const [fitSignal, setFitSignal] = useState(0);

  useEffect(() => {
    let cancelled = false;
    loadGraph(projectId)
      .then((g) => !cancelled && setGraph(g))
      .catch((e: unknown) => !cancelled && setError(e instanceof ApiError ? e.message : "The map could not be loaded. Try again."));
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const functionCount = graph?.nodes.filter((n) => n.kind === "function").length ?? 0;
  const capped = functionCount > NODE_CAP && !showAll;
  const toggle = (k: EdgeKind) =>
    setKinds((prev) => {
      const next = new Set(prev);
      if (next.has(k)) next.delete(k);
      else next.add(k);
      return next;
    });

  return (
    <div className="view map">
      <div className="map__toolbar">
        <h2 className="view__heading map__heading">Map</h2>
        <div className="map__toggles" role="group" aria-label="Connections to show">
          {EDGE_KINDS.map((k) => (
            <button
              key={k.id}
              type="button"
              className="map__toggle"
              aria-pressed={kinds.has(k.id)}
              onClick={() => toggle(k.id)}
              disabled={mode === "list"}
            >
              {k.label}
            </button>
          ))}
        </div>
        <div className="map__actions">
          {mode === "graph" && (
            <button type="button" className="button" onClick={() => setFitSignal((n) => n + 1)}>
              Fit to view
            </button>
          )}
          <button type="button" className="button" onClick={() => setMode((m) => (m === "graph" ? "list" : "graph"))}>
            {mode === "graph" ? "View as list" : "View as graph"}
          </button>
        </div>
      </div>

      {error && (
        <p className="view__empty pane__error" role="alert">
          {error}
        </p>
      )}
      {!graph && !error && <p className="view__empty">Loading the map</p>}

      {graph && approximate && <p className="map__cap">Calls are matched by name, so some links may be approximate.</p>}

      {graph && capped && mode === "graph" && (
        <p className="map__cap">
          Showing the {NODE_CAP} most connected of {functionCount} functions.{" "}
          <button type="button" className="link-button" onClick={() => setShowAll(true)}>
            Show all {functionCount} functions
          </button>
        </p>
      )}

      {graph && mode === "graph" && (
        <>
          <p className="visually-hidden">
            A graph of {graph.nodes.length} files, classes, and functions. Use View as list to browse it with the keyboard.
          </p>
          <GraphCanvas graph={graph} kinds={kinds} showAll={showAll} fitSignal={fitSignal} />
          <ul className="map__legend" aria-label="Legend">
            <li>
              <span className="map__shape map__shape--file" aria-hidden="true" /> File
            </li>
            <li>
              <span className="map__shape map__shape--class" aria-hidden="true" /> Class
            </li>
            <li>
              <span className="map__shape map__shape--function" aria-hidden="true" /> Function
            </li>
            <li>
              <span className="map__line" aria-hidden="true" /> Call
            </li>
            <li>
              <span className="map__line map__line--dashed" aria-hidden="true" /> Import
            </li>
            <li className="map__legend-hint">Select a node to see its notes and code.</li>
          </ul>
        </>
      )}
      {graph && mode === "list" && <MapList graph={graph} />}
    </div>
  );
}
