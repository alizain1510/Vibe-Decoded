import { Separator } from "react-resizable-panels";
import "./Splitter.css";

type Props = {
  /** "columns" sits between side-by-side panes; "rows" between stacked ones. */
  between: "columns" | "rows";
  label: string;
};

/**
 * A draggable divider: an 8px hit area drawn as a 1px line with a short grip mark.
 * Focus it and use the arrow keys to resize; double-click resets the neighboring pane to its default size.
 */
export function Splitter({ between, label }: Props) {
  return (
    <Separator className={`splitter splitter--${between}`} aria-label={label} title={`${label}. Drag, or focus and use the arrow keys. Double-click to reset.`}>
      <span className="splitter__grip" aria-hidden="true" />
    </Separator>
  );
}
