import { useEffect, useRef } from "react";
import { Compartment, EditorSelection, EditorState, RangeSet, RangeSetBuilder, StateEffect, StateField, type Extension } from "@codemirror/state";
import { Decoration, EditorView, GutterMarker, gutterLineClass, highlightSpecialChars, lineNumbers } from "@codemirror/view";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { languageFor } from "./codeLanguages";
import { tags as t } from "@lezer/highlight";
import "./CodeViewer.css";

type Mark = { start: number; end: number; nonce: number };

// ---- marked range: a line decoration plus a gutter class -----------------------------

const setMark = StateEffect.define<{ start: number; end: number } | null>();

const markField = StateField.define<{ start: number; end: number } | null>({
  create: () => null,
  update(value, tr) {
    for (const e of tr.effects) if (e.is(setMark)) value = e.value;
    return value;
  },
});

const markedLine = Decoration.line({ class: "cm-marked" });

class MarkedGutter extends GutterMarker {
  elementClass = "cm-marked-gutter";
}
const markedGutter = new MarkedGutter();

function clampRange(state: EditorState, m: { start: number; end: number }) {
  const last = state.doc.lines;
  const start = Math.min(Math.max(1, m.start), last);
  const end = Math.min(Math.max(start, m.end), last);
  return { start, end };
}

const markDecorations = EditorView.decorations.compute([markField], (state) => {
  const m = state.field(markField);
  if (!m) return Decoration.none;
  const { start, end } = clampRange(state, m);
  const b = new RangeSetBuilder<Decoration>();
  for (let n = start; n <= end; n++) {
    const from = state.doc.line(n).from;
    b.add(from, from, markedLine);
  }
  return b.finish();
});

const markGutterClasses = gutterLineClass.compute([markField], (state) => {
  const m = state.field(markField);
  if (!m) return RangeSet.empty;
  const { start, end } = clampRange(state, m);
  const b = new RangeSetBuilder<GutterMarker>();
  for (let n = start; n <= end; n++) {
    const from = state.doc.line(n).from;
    b.add(from, from, markedGutter);
  }
  return b.finish();
});

// ---- look: tokens only, no hard-coded colors ---------------------------------------

const highlight = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.definitionKeyword, t.moduleKeyword, t.operatorKeyword], color: "var(--accent)", fontWeight: "500" },
  { tag: [t.string, t.special(t.string)], color: "var(--ink-soft)" },
  { tag: [t.comment, t.lineComment, t.docString], color: "var(--ink-soft)", fontStyle: "italic" },
  { tag: [t.function(t.definition(t.variableName)), t.definition(t.className)], color: "var(--ink)", fontWeight: "600" },
  { tag: [t.number, t.bool, t.null], color: "var(--accent)" },
  { tag: [t.self], color: "var(--ink-soft)" },
]);

const theme = EditorView.theme({
  "&": { height: "100%", backgroundColor: "var(--sheet)", color: "var(--ink)", fontSize: "var(--text-code)" },
  "&.cm-focused": { outline: "var(--focus-width) solid var(--focus-color)", outlineOffset: "-2px" },
  ".cm-scroller": { fontFamily: "var(--font-mono)", lineHeight: "var(--leading-code)", overflow: "auto" },
  ".cm-content": { padding: "var(--space-2) 0", caretColor: "var(--ink)" },
  ".cm-line": { padding: "0 var(--space-4) 0 var(--space-3)" },
  ".cm-gutters": {
    backgroundColor: "var(--sheet)",
    color: "var(--ink-soft)",
    borderRight: "var(--rule-width) solid var(--rule)",
  },
  ".cm-lineNumbers .cm-gutterElement": { padding: "0 var(--space-3) 0 var(--space-4)", minWidth: "48px" },
  ".cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection": {
    backgroundColor: "var(--selection) !important",
  },
});

const wrapping = new Compartment();

function extensions(path: string, label: string, wrap: boolean): Extension[] {
  return [
    wrapping.of(wrap ? EditorView.lineWrapping : []),
    lineNumbers(),
    highlightSpecialChars(),
    EditorState.readOnly.of(true),
    EditorView.contentAttributes.of({ "aria-label": label, "aria-readonly": "true" }),
    ...languageFor(path),
    syntaxHighlighting(highlight),
    markField,
    markDecorations,
    markGutterClasses,
    theme,
  ];
}

// ---- component ---------------------------------------------------------------------

type Props = {
  path: string;
  text: string;
  mark: Mark | null;
  /** Soft-wrap long lines (the code pane's "Wrap lines" toggle). */
  wrap?: boolean;
  /** Code font size in px; the size itself comes from the --text-code variable, this triggers a remeasure. */
  fontSize?: number;
};

/** Read-only code viewer (language chosen by file extension). Line numbers come straight from the text, which is never reformatted. */
export function CodeViewer({ path, text, mark, wrap = false, fontSize }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const fadeTimer = useRef<number | undefined>(undefined);
  const wrapRef = useRef(wrap);
  wrapRef.current = wrap;

  useEffect(() => {
    const v = new EditorView({ parent: host.current!, state: EditorState.create({ doc: "" }) });
    view.current = v;
    return () => {
      window.clearTimeout(fadeTimer.current);
      v.destroy();
      view.current = null;
    };
  }, []);

  useEffect(() => {
    view.current?.setState(EditorState.create({ doc: text, extensions: extensions(path, `Code of ${path}`, wrapRef.current) }));
  }, [path, text]);

  useEffect(() => {
    const v = view.current;
    if (!v) return;
    if (!mark) {
      v.dispatch({ effects: setMark.of(null) });
      return;
    }
    const { start, end } = clampRange(v.state, mark);
    const from = v.state.doc.line(start).from;
    const to = v.state.doc.line(end).to;
    // A freshly created view has not measured itself yet and underestimates its line height,
    // which would centre a range that does not fit and cut off its first lines. Use the CSS value.
    const cssLineHeight = parseFloat(getComputedStyle(v.contentDOM).lineHeight) || 0;
    const visibleLines = v.scrollDOM.clientHeight / Math.max(v.defaultLineHeight, cssLineHeight, 1);
    const fits = end - start + 1 <= visibleLines * 0.85;
    // Marks are whole lines, so show them from column 0: align the line start with a margin wider
    // than the content, which CodeMirror clamps to scrollLeft 0. The default ("nearest") would chase
    // the end of a long line sideways on narrow screens.
    const x = { x: "start" as const, xMargin: v.scrollDOM.scrollWidth + v.scrollDOM.clientWidth };
    v.dispatch({
      effects: [
        setMark.of({ start, end }),
        fits
          ? EditorView.scrollIntoView(EditorSelection.range(from, to), { y: "center", ...x })
          : EditorView.scrollIntoView(from, { y: "start", yMargin: 24, ...x }),
      ],
    });
    // The fade answers the click only; lines re-entering the viewport later do not replay it.
    v.dom.classList.add("vd-fresh");
    window.clearTimeout(fadeTimer.current);
    fadeTimer.current = window.setTimeout(() => v.dom.classList.remove("vd-fresh"), 260);
  }, [mark, text]);

  useEffect(() => {
    view.current?.dispatch({ effects: wrapping.reconfigure(wrap ? EditorView.lineWrapping : []) });
  }, [wrap]);

  // A new font size changes every line's height: measure again so the gutter and scrolling stay right.
  useEffect(() => {
    view.current?.requestMeasure();
  }, [fontSize]);

  return <div className="code-viewer" ref={host} />;
}
