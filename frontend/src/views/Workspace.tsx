import { useEffect, useRef, useState } from "react";
import { AppHeader } from "../components/AppHeader";
import { TAB_PANEL_ID, TabBar, tabButtonId, type TabId } from "../components/TabBar";
import { ProjectTreePane } from "../components/ProjectTreePane";
import { CodePane } from "../components/CodePane";
import { NotesPane } from "../components/NotesPane";
import { WorkspaceProvider, useWorkspace } from "../state/workspace";
import { ConceptsView } from "./ConceptsView";
import { ExportView } from "./ExportView";
import { FlowView } from "./FlowView";
import { HealthView } from "./HealthView";
import { MapView } from "./MapView";
import { OverviewView } from "./OverviewView";
import { PracticeView } from "./PracticeView";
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
  practice: PracticeView,
  export: ExportView,
};

function TabView({ tab }: { tab: TabId }) {
  const View = VIEWS[tab];
  return <View />;
}

function WorkspaceLayout({ tab, onTabChange, onHome }: Props) {
  const ws = useWorkspace();
  const codeRef = useRef<HTMLElement>(null);
  const [codeOpen, setCodeOpen] = useState(true);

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

  const name = ws.summary?.project.name;
  return (
    <div className="workspace">
      <AppHeader projectName={name ?? (ws.status.state === "loading" ? "Loading project" : undefined)} onHome={onHome} />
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

      {ws.status.state === "ready" && (
        <div className="workspace__panes">
          <ProjectTreePane />
          <main className="pane workspace__main" id="main" data-tab={tab} data-code={codeOpen ? "open" : "closed"}>
            <section
              className="workspace__view"
              id={TAB_PANEL_ID}
              role="tabpanel"
              aria-labelledby={tabButtonId(tab)}
              tabIndex={0}
            >
              <TabView tab={tab} />
            </section>
            <CodePane ref={codeRef} open={codeOpen} onToggle={() => setCodeOpen((v) => !v)} />
          </main>
          <NotesPane />
        </div>
      )}
    </div>
  );
}
