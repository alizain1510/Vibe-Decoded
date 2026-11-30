import { useEffect, useState } from "react";
import { TABS, type TabId } from "./components/TabBar";
import { UploadScreen } from "./views/UploadScreen";
import { Workspace } from "./views/Workspace";

// Hash routes: #/ is the upload screen; #/p/<projectId>/<tab> is a project.
type Route = { name: "upload" } | { name: "project"; id: string; tab: TabId };

const TAB_IDS = new Set<string>(TABS.map((t) => t.id));

function parse(hash: string): Route {
  const m = hash.match(/^#\/p\/([a-z0-9-]{6,48})(?:\/([a-z]+))?\/?$/);
  if (!m) return { name: "upload" };
  const tab = (m[2] && TAB_IDS.has(m[2]) ? m[2] : "overview") as TabId;
  return { name: "project", id: m[1], tab };
}

function go(route: Route) {
  window.location.hash = route.name === "project" ? `#/p/${route.id}/${route.tab}` : "#/";
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));

  useEffect(() => {
    const onHash = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  if (route.name === "project") {
    return (
      <Workspace
        key={route.id}
        projectId={route.id}
        tab={route.tab}
        onTabChange={(tab) => go({ ...route, tab })}
        onHome={() => go({ name: "upload" })}
      />
    );
  }
  return <UploadScreen onCreated={(id) => go({ name: "project", id, tab: "overview" })} />;
}
