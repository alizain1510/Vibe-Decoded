import { useCallback, useEffect, useRef, useState } from "react";
import { Group, Panel, useGroupRef, usePanelRef, type Layout, type LayoutChangedMeta } from "react-resizable-panels";
import { AppHeader } from "../components/AppHeader";
import { TAB_PANEL_ID, TabBar, tabButtonId, type TabId } from "../components/TabBar";
import { ProjectTreePane } from "../components/ProjectTreePane";
import { CodePane } from "../components/CodePane";
import { NotesPane } from "../components/NotesPane";
import { LayoutMenu } from "../components/LayoutMenu";
import { PaneRail } from "../components/PaneRail";
import { Splitter } from "../components/Splitter";
import { CODE_FONT, DEFAULT_COLUMNS, PRESETS, defaultRows, useLayoutPrefs, useWideLayout, type Preset } from "../state/layout";
import { WorkspaceProvider, useWorkspace } from "../state/workspace";
import { ConceptsView } from "./ConceptsView";
import { ExportView } from "./ExportView";
import { FlowView } from "./FlowView";
import { HealthView } from "./HealthView";
import { MapView } from "./MapView";
import { OverviewView } from "./OverviewView";
import { PracticeView } from "./PracticeView";
import { SecurityView } from "./SecurityView";
import "./Workspace.css";

type Props = {
  projectId: string;
  tab: TabId;
  onTabChange: (tab: TabId) => void;
  onHome: () => void;
};

export function Workspace(props: Props) {
  return (
    <WorkspaceProvider projectId={props.projectId}>
      <WorkspaceLayout {...props} />
    </WorkspaceProvider>
  );
}

const VIEWS: Record<TabId, () => React.JSX.Element> = {
  overview: OverviewView,
  map: MapView,
  concepts: ConceptsView,
  flow: FlowView,
  health: HealthView,
  security: SecurityView,
  practice: PracticeView,
  export: ExportView,
};

function TabView({ tab }: { tab: TabId }) {
  const View = VIEWS[tab];
  return <View />;
}

// Panel sizes: side panes at least 200px and collapse to a 36px rail; the code column keeps 30%.
const SIDE = { min: "200px", rail: "36px" };
const CODE_BAR = "41px"; // the code pane's title bar and its rule: what stays when the code is hidden

function WorkspaceLayout({ tab, onTabChange, onHome }: Props) {
  const ws = useWorkspace();
  const codeRef = useRef<HTMLElement>(null);
  const [codeOpen, setCodeOpen] = useState(true);
  const wide = useWideLayout();
  const [prefs, update] = useLayoutPrefs();
  const [maximized, setMaximized] = useState(false);

  const columnsRef = useGroupRef();
  const rowsRef = useGroupRef();
  const treeRef = usePanelRef();
  const notesRef = usePanelRef();
  const viewRef = usePanelRef();
  const viewerRef = usePanelRef();
  const tabRef = useRef(tab);
  tabRef.current = tab;
  const maximizedRef = useRef(maximized);
  maximizedRef.current = maximized;
  const beforeMax = useRef<{ tree: boolean; notes: boolean } | null>(null);

  // Clicking a line reference or opening a file means "show me the code": reopen it if hidden.
  useEffect(() => {
    setCodeOpen(true);
  }, [ws.highlight, ws.activeFile]);

  // On narrow screens the code sits below the view; bring it into sight when a chip is clicked.
  useEffect(() => {
    if (!ws.highlight || !codeRef.current) return;
    if (!window.matchMedia("(max-width: 767px)").matches) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    codeRef.current.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }, [ws.highlight]);

  const ready = ws.status.state === "ready";
  const split = wide && ready;

  // ---- wide layout: keep the panels and the saved preferences in step ----------------------------

  // Restore hidden panes once the panels exist.
  useEffect(() => {
    if (!split) return;
    if (prefs.collapsed.tree) treeRef.current?.collapse();
    if (prefs.collapsed.notes) notesRef.current?.collapse();
    // Only when the panels are first created; later changes go through the handlers below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [split]);

  // "Hide code" / "Show code" (and chips reopening the code) collapse or expand the code panel.
  useEffect(() => {
    const panel = viewerRef.current;
    if (!split || !panel) return;
    if (codeOpen && panel.isCollapsed()) panel.expand();
    if (!codeOpen && !panel.isCollapsed()) panel.collapse();
  }, [codeOpen, split, viewerRef]);

  // Each tab remembers how tall its view is above the code (hidden code stays hidden when the tab changes).
  const codeOpenRef = useRef(codeOpen);
  codeOpenRef.current = codeOpen;
  useEffect(() => {
    if (!split || !codeOpenRef.current) return;
    rowsRef.current?.setLayout(prefs.rows[tab] ?? defaultRows(tab));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, split]);

  // Maximize: the code fills the work area (side panes fold to their rails, the view folds away); toggle back to restore.
  useEffect(() => {
    if (!split) return;
    const tree = treeRef.current;
    const notes = notesRef.current;
    const view = viewRef.current;
    if (maximized) {
      beforeMax.current = { tree: !!tree?.isCollapsed(), notes: !!notes?.isCollapsed() };
      tree?.collapse();
      notes?.collapse();
      view?.collapse();
      setCodeOpen(true);
    } else if (beforeMax.current) {
      if (!beforeMax.current.tree) tree?.expand();
      if (!beforeMax.current.notes) notes?.expand();
      view?.expand();
      beforeMax.current = null;
    }
  }, [maximized, split, treeRef, notesRef, viewRef]);

  // Switching tabs leaves maximize mode, so the new view is visible.
  useEffect(() => {
    setMaximized(false);
  }, [tab]);

  const onColumnsChanged = useCallback(
    (layout: Layout, meta: LayoutChangedMeta) => {
      if (maximizedRef.current) return;
      const sizes = meta.requestedLayout ?? layout;
      update((p) => ({ ...p, columns: sizes, preset: meta.isUserInteraction ? null : p.preset }));
    },
    [update],
  );

  const onRowsChanged = useCallback(
    (layout: Layout, meta: LayoutChangedMeta) => {
      if (maximizedRef.current || viewerRef.current?.isCollapsed() || viewRef.current?.isCollapsed()) return;
      const sizes = meta.requestedLayout ?? layout;
      update((p) => ({ ...p, rows: { ...p.rows, [tabRef.current]: sizes } }));
    },
    [update, viewerRef, viewRef],
  );

  const syncCollapsed = (pane: "tree" | "notes") => () => {
    if (maximizedRef.current) return;
    const collapsed = !!(pane === "tree" ? treeRef : notesRef).current?.isCollapsed();
    update((p) => (p.collapsed[pane] === collapsed ? p : { ...p, collapsed: { ...p.collapsed, [pane]: collapsed } }));
  };

  const showPane = (pane: "tree" | "notes") => {
    const panel = (pane === "tree" ? treeRef : notesRef).current;
    if (maximized) setMaximized(false);
    panel?.expand();
    // Restored from storage there is no previous size to return to: open at the default width.
    if (panel && panel.getSize().inPixels < 200) panel.resize(`${DEFAULT_COLUMNS[pane]}%`);
  };

  // Dragging the code panel down to its title bar hides the code; dragging it open shows it again.
  const onViewerResize = () => {
    if (maximizedRef.current || !viewerRef.current) return;
    setCodeOpen(!viewerRef.current.isCollapsed());
  };

  const pickPreset = (preset: Preset) => {
    setMaximized(false);
    beforeMax.current = null;
    columnsRef.current?.setLayout(PRESETS[preset].columns);
    update((p) => ({ ...p, columns: PRESETS[preset].columns, preset, collapsed: { tree: false, notes: false } }));
  };

  const resetLayout = () => {
    setMaximized(false);
    beforeMax.current = null;
    setCodeOpen(true);
    columnsRef.current?.setLayout(DEFAULT_COLUMNS);
    rowsRef.current?.setLayout(defaultRows(tab));
    update((p) => ({ ...p, columns: null, rows: {}, collapsed: { tree: false, notes: false }, preset: "balanced" }));
  };

  // ---- the pieces, shared by the wide and the narrow layout ---------------------------------------

  const name = ws.summary?.project.name;
  const view = (
    <section className="workspace__view" id={TAB_PANEL_ID} role="tabpanel" aria-labelledby={tabButtonId(tab)} tabIndex={0}>
      <TabView tab={tab} />
    </section>
  );
  const code = (
    <CodePane
      ref={codeRef}
      open={codeOpen}
      onToggle={() => setCodeOpen((v) => !v)}
      view={
        split
          ? {
              maximized,
              onMaximize: () => setMaximized((m) => !m),
              wrap: prefs.wrap,
              onWrap: () => update((p) => ({ ...p, wrap: !p.wrap })),
              fontSize: prefs.codeFont,
              onFont: (delta) =>
                update((p) => ({ ...p, codeFont: Math.min(CODE_FONT.max, Math.max(CODE_FONT.min, p.codeFont + delta)) })),
              minFont: CODE_FONT.min,
              maxFont: CODE_FONT.max,
            }
          : undefined
      }
    />
  );

  return (
    <div className="workspace">
      <AppHeader
        projectName={name ?? (ws.status.state === "loading" ? "Loading project" : undefined)}
        onHome={onHome}
        actions={split ? <LayoutMenu current={prefs.preset} onPick={pickPreset} onReset={resetLayout} /> : undefined}
      />
      <TabBar active={tab} onChange={onTabChange} />

      {ws.status.state === "loading" && (
        <main className="workspace__status" id="main">
          <p role="status">Loading the analysis</p>
        </main>
      )}

      {ws.status.state === "error" && (
        <main className="workspace__status" id="main">
          <p role="alert" className="workspace__error">
            {ws.status.message}
          </p>
          <p>
            <button type="button" className="link-button" onClick={onHome}>
              Analyze another project
            </button>
          </p>
        </main>
      )}

      {ready && !wide && (
        <div className="workspace__panes">
          <ProjectTreePane />
          <main className="pane workspace__main" id="main" data-tab={tab} data-code={codeOpen ? "open" : "closed"}>
            {view}
            {code}
          </main>
          <NotesPane />
        </div>
      )}

      {split && (
        <Group
          className="workspace__columns"
          orientation="horizontal"
          groupRef={columnsRef}
          defaultLayout={prefs.columns ?? DEFAULT_COLUMNS}
          onLayoutChanged={onColumnsChanged}
          resizeTargetMinimumSize={{ coarse: 20, fine: 8 }}
          data-maximized={maximized || undefined}
        >
          <Panel
            id="tree"
            className="ws-panel"
            panelRef={treeRef}
            collapsible
            collapsedSize={SIDE.rail}
            minSize={SIDE.min}
            defaultSize={`${DEFAULT_COLUMNS.tree}%`}
            onResize={syncCollapsed("tree")}
          >
            {prefs.collapsed.tree || maximized ? (
              <PaneRail name="Project files" onShow={() => showPane("tree")} />
            ) : (
              <ProjectTreePane onHide={() => treeRef.current?.collapse()} />
            )}
          </Panel>
          <Splitter between="columns" label="Resize the project files pane" />
          <Panel id="code" className="ws-panel" minSize="30%" defaultSize={`${DEFAULT_COLUMNS.code}%`}>
            <main className="pane workspace__main workspace__main--split" id="main" data-tab={tab}>
              <Group
                className="workspace__rows"
                orientation="vertical"
                groupRef={rowsRef}
                defaultLayout={prefs.rows[tab] ?? defaultRows(tab)}
                onLayoutChanged={onRowsChanged}
                resizeTargetMinimumSize={{ coarse: 20, fine: 8 }}
              >
                <Panel id="view" className="ws-panel" panelRef={viewRef} collapsible collapsedSize="0px" minSize="140px">
                  {view}
                </Panel>
                <Splitter between="rows" label="Resize the view and the code" />
                <Panel
                  id="viewer"
                  className="ws-panel"
                  panelRef={viewerRef}
                  collapsible
                  collapsedSize={CODE_BAR}
                  minSize="160px"
                  onResize={onViewerResize}
                >
                  {code}
                </Panel>
              </Group>
            </main>
          </Panel>
          <Splitter between="columns" label="Resize the notes pane" />
          <Panel
            id="notes"
            className="ws-panel"
            panelRef={notesRef}
            collapsible
            collapsedSize={SIDE.rail}
            minSize={SIDE.min}
            defaultSize={`${DEFAULT_COLUMNS.notes}%`}
            onResize={syncCollapsed("notes")}
          >
            {prefs.collapsed.notes || maximized ? (
              <PaneRail name="Notes" onShow={() => showPane("notes")} />
            ) : (
              <NotesPane onHide={() => notesRef.current?.collapse()} />
            )}
          </Panel>
        </Group>
      )}
    </div>
  );
}
