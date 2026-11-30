import { useState } from "react";
import type { ClassDetails, Finding, FunctionDetails, Param } from "../api";
import { useWorkspace } from "../state/workspace";
import { ExplainPanel } from "./ExplainPanel";
import { FilePurpose } from "./FilePurpose";
import { ReferenceChip } from "./ReferenceChip";
import "./NotesPane.css";

function paramText(p: Param): string {
  const prefix = p.kind === "var_positional" ? "*" : p.kind === "var_keyword" ? "**" : "";
  let text = prefix + p.name;
  if (p.annotation) text += `: ${p.annotation}`;
  if (p.default !== null) text += p.annotation ? ` = ${p.default}` : `=${p.default}`;
  return text;
}

function SymbolLink({ id, label }: { id: string; label: string }) {
  const { select } = useWorkspace();
  return (
    <button type="button" className="notes__symbol" onClick={() => select(id)}>
      {label}
    </button>
  );
}

function FunctionFacts({ fn }: { fn: Finding }) {
  const { byId } = useWorkspace();
  const d = fn.details as FunctionDetails;
  const visibleParams = d.params.filter((p, i) => !(d.is_method && i === 0 && (p.name === "self" || p.name === "cls")));
  const internal = d.calls.filter((c) => c.target && byId.has(c.target));
  const external = d.calls.filter((c) => !c.target || !byId.has(c.target));
  const kind = [d.is_async ? "Async" : null, d.is_method ? "method" : "function"].filter(Boolean).join(" ");
  const owner = d.parent_class ?? d.parent_function;

  return (
    <>
      <p className="notes__kind">
        {kind.charAt(0).toUpperCase() + kind.slice(1)}
        {owner && (
          <>
            {" "}
            in <code>{owner}</code>
          </>
        )}
      </p>
      <h3 className="notes__title">{fn.name}</h3>

      <dl className="facts">
        <div className="facts__row">
          <dt>Lines</dt>
          <dd>
            <ReferenceChip file={fn.file} start={fn.start_line} end={fn.end_line} />
          </dd>
        </div>
        <div className="facts__row facts__row--stack">
          <dt>Parameters</dt>
          <dd>
            {visibleParams.length === 0 ? (
              <span className="facts__none">None</span>
            ) : (
              <ul className="facts__params">
                {visibleParams.map((p) => (
                  <li key={p.name}>
                    <code>{paramText(p)}</code>
                  </li>
                ))}
              </ul>
            )}
          </dd>
        </div>
        {d.return_annotation && (
          <div className="facts__row">
            <dt>Returns</dt>
            <dd>
              <code>{d.return_annotation}</code>
            </dd>
          </div>
        )}
        <div className="facts__row">
          <dt>Complexity</dt>
          <dd>{d.complexity ?? "Unknown"}</dd>
        </div>
        <div className="facts__row">
          <dt>Size</dt>
          <dd>{d.size_lines} lines</dd>
        </div>
        <div className="facts__row">
          <dt>Docstring</dt>
          <dd>{d.has_docstring ? "Yes" : "No"}</dd>
        </div>
        {d.decorators.length > 0 && (
          <div className="facts__row facts__row--stack">
            <dt>Decorators</dt>
            <dd>
              {d.decorators.map((x) => (
                <code key={x} className="facts__code-line">
                  @{x}
                </code>
              ))}
            </dd>
          </div>
        )}
      </dl>

      <ExplainPanel node={fn} />

      <section className="notes__section" aria-labelledby="calls-heading">
        <h4 id="calls-heading">Calls</h4>
        {fn.details.calls_approximate && <p className="facts__none">Calls are matched by name, so some links may be approximate.</p>}
        {internal.length === 0 ? (
          <p className="facts__none">No calls to functions defined in this project.</p>
        ) : (
          <ul className="refs">
            {internal.map((c) => {
              const target = byId.get(c.target!)!;
              return (
                <li key={`${c.target}:${c.line}`} className="refs__item">
                  <SymbolLink id={target.id} label={target.details.qualname} />
                  <span className="refs__chips">
                    <span className="refs__label">defined</span>
                    <ReferenceChip file={target.file} start={target.start_line} end={target.end_line} />
                    <span className="refs__label">called</span>
                    <ReferenceChip file={fn.file} start={c.line} />
                  </span>
                </li>
              );
            })}
          </ul>
        )}
        {external.length > 0 && (
          <details className="refs__more">
            <summary>
              {external.length} {external.length === 1 ? "call" : "calls"} to library or built-in code
            </summary>
            <ul className="refs">
              {external.map((c, i) => (
                <li key={`${c.name}:${c.line}:${i}`} className="refs__item refs__item--inline">
                  <code>{c.name}</code>
                  <ReferenceChip file={fn.file} start={c.line} />
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <section className="notes__section" aria-labelledby="callers-heading">
        <h4 id="callers-heading">Called by</h4>
        {d.callers.length === 0 ? (
          <p className="facts__none">Nothing in this project calls {fn.name}.</p>
        ) : (
          <ul className="refs">
            {d.callers.map((c) => (
              <li key={`${c.id}:${c.call_line}`} className="refs__item">
                {c.id ? <SymbolLink id={c.id} label={c.name} /> : <span className="refs__module">Module level of {c.file}</span>}
                <span className="refs__chips">
                  {c.id && (
                    <>
                      <span className="refs__label">defined</span>
                      <ReferenceChip file={c.file} start={c.start_line} end={c.end_line} />
                    </>
                  )}
                  <span className="refs__label">calls on</span>
                  <ReferenceChip file={c.file} start={c.call_line} />
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function ClassFacts({ cls }: { cls: Finding }) {
  const { findings, byId } = useWorkspace();
  const d = cls.details as ClassDetails;
  const inheritance = findings.find((f) => f.kind === "oop" && f.details.concept === "inheritance" && f.details.class_id === cls.id);
  const baseIds = new Map<string, string | null>(
    (inheritance?.details.bases ?? []).map((b: { name: string; id: string | null }) => [b.name, b.id]),
  );

  return (
    <>
      <p className="notes__kind">
        {d.is_dataclass ? "Dataclass" : d.type_kind === "struct" ? "Struct" : d.type_kind === "interface" ? "Interface" : "Class"}
      </p>
      <h3 className="notes__title">{cls.name}</h3>
      <dl className="facts">
        <div className="facts__row">
          <dt>Lines</dt>
          <dd>
            <ReferenceChip file={cls.file} start={cls.start_line} end={cls.end_line} />
          </dd>
        </div>
        <div className="facts__row facts__row--stack">
          <dt>Inherits from</dt>
          <dd>
            {d.bases.length === 0 ? (
              <span className="facts__none">Nothing</span>
            ) : (
              <ul className="refs">
                {d.bases.map((b) => {
                  const base = baseIds.get(b) ? byId.get(baseIds.get(b)!) : undefined;
                  return (
                    <li key={b} className="refs__item refs__item--inline">
                      {base ? <SymbolLink id={base.id} label={b} /> : <code>{b}</code>}
                      {base && <ReferenceChip file={base.file} start={base.start_line} end={base.end_line} />}
                    </li>
                  );
                })}
              </ul>
            )}
          </dd>
        </div>
        {d.decorators.length > 0 && (
          <div className="facts__row facts__row--stack">
            <dt>Decorators</dt>
            <dd>
              {d.decorators.map((x) => (
                <code key={x} className="facts__code-line">
                  @{x}
                </code>
              ))}
            </dd>
          </div>
        )}
      </dl>

      <ExplainPanel node={cls} />

      <section className="notes__section" aria-labelledby="methods-heading">
        <h4 id="methods-heading">Methods</h4>
        {d.methods.length === 0 ? (
          <p className="facts__none">This class defines no methods.</p>
        ) : (
          <ul className="refs">
            {d.methods.map((m) => (
              <li key={m.id} className="refs__item refs__item--inline">
                <SymbolLink id={m.id} label={m.name} />
                <ReferenceChip file={cls.file} start={m.start_line} end={m.end_line} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="notes__section" aria-labelledby="attrs-heading">
        <h4 id="attrs-heading">Attributes</h4>
        {d.class_attributes.length + d.instance_attributes.length === 0 ? (
          <p className="facts__none">No attributes are assigned in this class.</p>
        ) : (
          <ul className="refs">
            {d.class_attributes.map((a) => (
              <li key={`c:${a.name}`} className="refs__item refs__item--inline">
                <code>{a.annotation ? `${a.name}: ${a.annotation}` : a.name}</code>
                <span className="refs__label">class attribute</span>
                <ReferenceChip file={cls.file} start={a.line} />
              </li>
            ))}
            {d.instance_attributes.map((a) => (
              <li key={`i:${a.name}`} className="refs__item refs__item--inline">
                <code>self.{a.name}</code>
                <span className="refs__label">set in {a.method}</span>
                <ReferenceChip file={cls.file} start={a.line} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

export function NotesPane({ onHide }: { onHide?: () => void } = {}) {
  const { selectedId, byId, activeFile, summary } = useWorkspace();
  const selected = selectedId ? byId.get(selectedId) : undefined;
  const fileInfo = activeFile ? summary?.file_info?.[activeFile] : undefined;
  const [purposeOpen, setPurposeOpen] = useState(true);

  return (
    <aside className="pane notes" aria-labelledby="notes-heading">
      <div className="pane__bar">
        <h2 className="pane__title" id="notes-heading">
          Notes
        </h2>
        {onHide && (
          <button type="button" className="pane-control" onClick={onHide} aria-label="Hide notes">
            Hide
          </button>
        )}
      </div>
      <div className="pane__body notes__body">
        {fileInfo && (
          <FilePurpose key={fileInfo.path} info={fileInfo} open={purposeOpen} onToggle={() => setPurposeOpen((v) => !v)} />
        )}
        <div aria-live="polite">
        {!selected && (
          <p className="notes__empty">
            Select a function or class in the project tree or the table to see its facts here.
          </p>
        )}
        {selected?.kind === "function" && <FunctionFacts fn={selected} />}
        {selected?.kind === "class" && <ClassFacts cls={selected} />}
        </div>
      </div>
    </aside>
  );
}
