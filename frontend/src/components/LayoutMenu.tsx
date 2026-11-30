import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { PRESETS, type Preset } from "../state/layout";
import "./LayoutMenu.css";

type Props = {
  current: Preset | null;
  onPick: (preset: Preset) => void;
  onReset: () => void;
};

const ORDER: Preset[] = ["balanced", "code", "notes"];

/** App bar menu: three size presets (the current one checked) and Reset layout. */
export function LayoutMenu({ current, onPick, onReset }: Props) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  const items = () => [...(menu.current?.querySelectorAll<HTMLButtonElement>("[role^='menuitem']") ?? [])];

  useEffect(() => {
    if (!open) return;
    const checked = items().find((i) => i.getAttribute("aria-checked") === "true") ?? items()[0];
    checked?.focus();
    const outside = (e: PointerEvent) => {
      if (!menu.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const list = items();
    const i = list.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === "ArrowDown") list[(i + 1) % list.length]?.focus();
    else if (e.key === "ArrowUp") list[(i - 1 + list.length) % list.length]?.focus();
    else if (e.key === "Home") list[0]?.focus();
    else if (e.key === "End") list[list.length - 1]?.focus();
    else if (e.key === "Escape" || e.key === "Tab") {
      if (e.key === "Escape") e.preventDefault();
      close();
      return;
    } else return;
    e.preventDefault();
  };

  return (
    <div className="layout-menu">
      <button
        ref={button}
        type="button"
        className="layout-menu__button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls="layout-menu"
        onClick={() => setOpen((v) => !v)}
      >
        Layout
      </button>
      {open && (
        <div className="layout-menu__list" id="layout-menu" role="menu" aria-label="Layout" ref={menu} onKeyDown={onKeyDown}>
          {ORDER.map((p) => (
            <button
              key={p}
              type="button"
              role="menuitemradio"
              aria-checked={current === p}
              className="layout-menu__item"
              onClick={() => {
                onPick(p);
                close();
              }}
            >
              <span className="layout-menu__check" aria-hidden="true">
                {current === p ? "✓" : ""}
              </span>
              {PRESETS[p].label}
            </button>
          ))}
          <div className="layout-menu__rule" role="separator" />
          <button
            type="button"
            role="menuitem"
            className="layout-menu__item"
            onClick={() => {
              onReset();
              close();
            }}
          >
            <span className="layout-menu__check" aria-hidden="true" />
            Reset layout
          </button>
        </div>
      )}
    </div>
  );
}
