import { rangeLabel, useWorkspace } from "../state/workspace";
import "./ReferenceChip.css";

type Props = {
  file: string;
  start: number;
  end?: number;
  /** Extra action when clicked, e.g. selecting the referenced function. */
  onOpen?: () => void;
};

/**
 * The line reference: `utils.py 12-18`. Clicking opens the file in the code viewer,
 * scrolls the range to the middle, and marks it. The chip for the range currently
 * marked in the viewer shows the marker color too.
 */
export function ReferenceChip({ file, start, end = start, onOpen }: Props) {
  const { openRange, highlight } = useWorkspace();
  const label = rangeLabel(file, start, end);
  const current = highlight?.file === file && highlight.start === start && highlight.end === end;
  const spoken = start === end ? `line ${start}` : `lines ${start} to ${end}`;

  return (
    <button
      type="button"
      className="ref-chip"
      aria-current={current ? "true" : undefined}
      aria-label={`Show ${file}, ${spoken}`}
      title={`Show ${file}, ${spoken}`}
      onClick={() => {
        openRange(file, start, end);
        onOpen?.();
      }}
    >
      {label}
    </button>
  );
}
