import { useCallback, useEffect, useState } from "react";

/** Panel sizes in percent, keyed by panel id (the shape react-resizable-panels uses). */
export type Sizes = Record<string, number>;
export type Preset = "balanced" | "code" | "notes";

export type LayoutPrefs = {
  columns: Sizes | null; // tree | code column | notes
  rows: Record<string, Sizes>; // per tab: view above the code
  collapsed: { tree: boolean; notes: boolean };
  codeFont: number; // px, 12-20
  wrap: boolean;
  preset: Preset | null; // null once the reader drags a splitter
};

export const PRESETS: Record<Preset, { label: string; columns: Sizes }> = {
  balanced: { label: "Balanced", columns: { tree: 18, code: 52, notes: 30 } },
  code: { label: "Code focus", columns: { tree: 14, code: 66, notes: 20 } },
  notes: { label: "Notes focus", columns: { tree: 14, code: 44, notes: 42 } },
};
export const DEFAULT_COLUMNS = PRESETS.balanced.columns;
/** The Map needs more height for the graph than lists do. */
export const defaultRows = (tab: string): Sizes => (tab === "map" ? { view: 65, viewer: 35 } : { view: 50, viewer: 50 });
export const CODE_FONT = { min: 12, max: 20, initial: 14 };

const KEY = "vd-layout-v1";
const DEFAULTS: LayoutPrefs = {
  columns: null,
  rows: {},
  collapsed: { tree: false, notes: false },
  codeFont: CODE_FONT.initial,
  wrap: false,
  preset: "balanced",
};

const isSizes = (v: unknown): v is Sizes =>
  !!v && typeof v === "object" && Object.values(v as object).every((n) => typeof n === "number" && n >= 0 && n <= 100);

/** Read saved preferences; anything missing or malformed falls back to the defaults. */
function load(): LayoutPrefs {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return DEFAULTS;
    const p = JSON.parse(raw) as Partial<LayoutPrefs>;
    return {
      columns: isSizes(p.columns) ? p.columns : null,
      rows: p.rows && typeof p.rows === "object" ? Object.fromEntries(Object.entries(p.rows).filter(([, v]) => isSizes(v))) : {},
      collapsed: { tree: p.collapsed?.tree === true, notes: p.collapsed?.notes === true },
      codeFont:
        typeof p.codeFont === "number" ? Math.min(CODE_FONT.max, Math.max(CODE_FONT.min, Math.round(p.codeFont))) : CODE_FONT.initial,
      wrap: p.wrap === true,
      preset: p.preset && p.preset in PRESETS ? p.preset : p.preset === null ? null : "balanced",
    };
  } catch {
    return DEFAULTS;
  }
}

function save(prefs: LayoutPrefs) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(prefs));
  } catch {
    // Private windows and blocked storage: the layout simply is not remembered.
  }
}

/** Layout preferences, remembered in localStorage. */
export function useLayoutPrefs(): [LayoutPrefs, (change: (p: LayoutPrefs) => LayoutPrefs) => void] {
  const [prefs, setPrefs] = useState<LayoutPrefs>(load);
  useEffect(() => save(prefs), [prefs]);
  const update = useCallback((change: (p: LayoutPrefs) => LayoutPrefs) => setPrefs((p) => change(p)), []);
  return [prefs, update];
}

/** True at widths where the panes sit side by side with splitters (900px and up). */
export function useWideLayout(): boolean {
  const query = "(min-width: 900px)";
  const [wide, setWide] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setWide(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return wide;
}
