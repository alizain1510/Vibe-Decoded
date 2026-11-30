import { rangeLabel, useWorkspace } from "../state/workspace";
import "./ReferenceChip.css";

type Props = {
  file: string;
  start: number;
  end?: number;
  /** Text to show instead of `file 12-18`, e.g. a class name with its lines. */
  label?: string;
  /** Extra action when clicked, e.g. selecting the referenced function. */
  onOpen?: () => void;
};

/**
 * The line reference: `utils.py 12-18`. Clicking opens the file in the code viewer,
 * scrolls the range to the middle, and marks it. The chip for the range currently
 * marked in the viewer shows the marker color too.
 */
export function ReferenceChip({ file, start, end = start, label, onOpen }: Props) {
  const { openRange, highlight } = useWorkspace();
  const current = highlight?.file === file && highlight.start === start && highlight.end === end;
  const spoken = start === end ? `line ${start}` : `lines ${start} to ${end}`;
  const name = label ? `${label.split(" ")[0]} in ${file}` : file;

  return (
    <button
      type="button"
      className="ref-chip"
      aria-current={current ? "true" : undefined}
      aria-label={`Show ${name}, ${spoken}`}
      title={`Show ${name}, ${spoken}`}
      onClick={() => {
        openRange(file, start, end);
        onOpen?.();
      }}
    >
      {label ?? rangeLabel(file, start, end)}
    </button>
  );
}

/** A file reference: opens the whole file in the code viewer. */
export function FileChip({ file }: { file: string }) {
  const { openFile, activeFile } = useWorkspace();
  return (
    <button
      type="button"
      className="ref-chip"
      aria-current={activeFile === file ? "true" : undefined}
      aria-label={`Open ${file}`}
      title={`Open ${file}`}
      onClick={() => openFile(file)}
    >
      {file}
    </button>
  );
}
