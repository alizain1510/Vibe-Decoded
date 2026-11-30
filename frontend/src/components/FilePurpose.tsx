import type { FileInfo } from "../api";
import { useFilePurpose } from "../state/filePurpose";
import { useWorkspace } from "../state/workspace";
import { FileChip, ReferenceChip } from "./ReferenceChip";
import "./FilePurpose.css";

const UNAVAILABLE = "AI explanations are unavailable. Showing analysis only.";

const range = (start: number, end: number) => (start === end ? `${start}` : `${start}-${end}`);

/** "What this file does" for the open file, at the top of the Notes pane: role, one-sentence purpose, linked files, and key items. */
type Props = {
  info: FileInfo;
  /** Collapsed shows only the heading and role. Kept across files. */
  open: boolean;
  onToggle: () => void;
};

export function FilePurpose({ info, open, onToggle }: Props) {
  const { projectId, select } = useWorkspace();
  const purpose = useFilePurpose(projectId, info.path);
  const ok = purpose?.state === "done" && purpose.result.status === "ok" ? purpose.result : null;
  const fallback = purpose?.state === "error" || (purpose?.state === "done" && purpose.result.status === "unavailable");

  return (
    <section className="file-purpose" aria-labelledby="purpose-heading">
      <div className="file-purpose__head">
        <h3 className="file-purpose__title" id="purpose-heading">
          Purpose
        </h3>
        <p className="file-purpose__role">
          <span className="visually-hidden">Role: </span>
          {info.role_label}
        </p>
        <p className="file-purpose__file">
          <span className="visually-hidden">File: </span>
          {info.path}
        </p>
        <p className={`file-purpose__note file-purpose__status${fallback ? " file-purpose__note--fallback" : ""}`} aria-live="polite">
          {fallback ? UNAVAILABLE : purpose?.state === "loading" ? "Writing a purpose from the analysis." : ""}
        </p>
        <button
          type="button"
          className="link-button file-purpose__toggle"
          aria-expanded={open}
          aria-controls="purpose-body"
          onClick={onToggle}
        >
          {open ? "Hide purpose" : "Show purpose"}
        </button>
      </div>

      <div id="purpose-body" hidden={!open}>
        <div>
          <p className="file-purpose__sentence">{ok ? ok.purpose : info.purpose}</p>
          {ok && (ok.description || ok.connections) && (
            <details className="file-purpose__more">
              <summary>Its job and connections</summary>
              {ok.description && <p className="file-purpose__prose">{ok.description}</p>}
              {ok.connections && <p className="file-purpose__prose">{ok.connections}</p>}
              <p className="file-purpose__note">
                Written by {ok.model_id} from the analysis. File names, code names, counts, and lines were checked
                {ok.removed_sentences > 0
                  ? `; ${ok.removed_sentences} ${ok.removed_sentences === 1 ? "sentence that did not match was" : "sentences that did not match were"} removed.`
                  : "."}
              </p>
            </details>
          )}
        </div>

        <dl className="file-purpose__links">
          <div>
            <dt>Depends on</dt>
            <dd>
              {info.depends_on.length ? (
                <ul className="file-purpose__chips">
                  {info.depends_on.map((d) => (
                    <li key={d.file}>
                      <FileChip file={d.file} />
                    </li>
                  ))}
                </ul>
              ) : (
                <span className="file-purpose__none">No other project file</span>
              )}
            </dd>
          </div>
          <div>
            <dt>Used by</dt>
            <dd>
              {info.used_by.length ? (
                <ul className="file-purpose__chips">
                  {info.used_by.map((u) => (
                    <li key={u.file}>
                      <FileChip file={u.file} />
                    </li>
                  ))}
                </ul>
              ) : (
                <span className="file-purpose__none">No project file imports it</span>
              )}
            </dd>
          </div>
          <div>
            <dt>Key items</dt>
            <dd>
              {info.key_items.length ? (
                <ul className="file-purpose__chips">
                  {info.key_items.map((k) => (
                    <li key={k.id}>
                      <ReferenceChip
                        file={info.path}
                        start={k.start_line}
                        end={k.end_line}
                        label={`${k.name} ${range(k.start_line, k.end_line)}`}
                        onOpen={k.kind === "function" || k.kind === "class" ? () => select(k.id) : undefined}
                      />
                    </li>
                  ))}
                </ul>
              ) : (
                <span className="file-purpose__none">No classes or functions</span>
              )}
            </dd>
          </div>
        </dl>

        <details className="file-purpose__more">
          <summary>Why {info.role_label.toLowerCase()}</summary>
          <ul className="file-purpose__evidence">
            {info.evidence.map((e, i) => (
              <li key={i}>
                <span>{e.text}</span>
                {e.start_line !== null && <ReferenceChip file={info.path} start={e.start_line} end={e.end_line ?? e.start_line} />}
              </li>
            ))}
          </ul>
          {info.also_matches.length > 0 && (
            <p className="file-purpose__note">Also has evidence for: {info.also_matches.map((a) => a.role_label.toLowerCase()).join(", ")}.</p>
          )}
        </details>
      </div>
    </section>
  );
}
