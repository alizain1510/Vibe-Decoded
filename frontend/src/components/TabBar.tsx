import { useRef, type KeyboardEvent } from "react";
import "./TabBar.css";

export const TABS = [
  { id: "overview", label: "Overview" },
  { id: "map", label: "Map" },
  { id: "concepts", label: "Concepts" },
  { id: "flow", label: "Flow" },
  { id: "health", label: "Health" },
  { id: "security", label: "Security" },
  { id: "practice", label: "Practice" },
  { id: "export", label: "Export" },
] as const;

export type TabId = (typeof TABS)[number]["id"];

type Props = {
  active: TabId;
  onChange: (id: TabId) => void;
};

export const tabButtonId = (id: TabId) => `tab-${id}`;
export const TAB_PANEL_ID = "workspace-panel";

// WAI-ARIA tabs: arrow keys move between tabs, Home/End jump to the ends.
export function TabBar({ active, onChange }: Props) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const index = TABS.findIndex((t) => t.id === active);
    let next = index;
    if (e.key === "ArrowRight") next = (index + 1) % TABS.length;
    else if (e.key === "ArrowLeft") next = (index - 1 + TABS.length) % TABS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = TABS.length - 1;
    else return;
    e.preventDefault();
    const id = TABS[next].id;
    onChange(id);
    refs.current[id]?.focus();
  };

  return (
    <nav className="tab-bar" aria-label="Project views">
      <div className="tab-bar__list" role="tablist" onKeyDown={onKeyDown}>
        {TABS.map((tab) => {
          const selected = tab.id === active;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                refs.current[tab.id] = el;
              }}
              id={tabButtonId(tab.id)}
              type="button"
              role="tab"
              className="tab-bar__tab"
              aria-selected={selected}
              aria-controls={TAB_PANEL_ID}
              tabIndex={selected ? 0 : -1}
              onClick={() => onChange(tab.id)}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
