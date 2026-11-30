import "./PaneRail.css";

type Props = {
  /** The pane's title, shown rotated in the rail. */
  name: string;
  onShow: () => void;
};

/** A hidden pane: a 36px rail with its name turned 90 degrees and a Show button. */
export function PaneRail({ name, onShow }: Props) {
  return (
    <aside className="pane-rail" aria-label={`${name} (hidden)`}>
      <button type="button" className="pane-control pane-rail__show" onClick={onShow} aria-label={`Show ${name.toLowerCase()}`}>
        Show
      </button>
      <span className="pane-rail__name" aria-hidden="true">
        {name}
      </span>
    </aside>
  );
}
