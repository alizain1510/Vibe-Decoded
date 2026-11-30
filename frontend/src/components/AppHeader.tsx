import type { ReactNode } from "react";
import "./AppHeader.css";

type Props = {
  projectName?: string;
  onHome?: () => void;
  /** Controls on the right of the bar (the Layout menu in the workspace). */
  actions?: ReactNode;
};

export function AppHeader({ projectName, onHome, actions }: Props) {
  return (
    <header className="app-header">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      {onHome ? (
        <button type="button" className="app-header__wordmark" onClick={onHome}>
          Vibe Decoded
        </button>
      ) : (
        <span className="app-header__wordmark">Vibe Decoded</span>
      )}
      {projectName && (
        <h1 className="app-header__project">
          <span className="visually-hidden">Project: </span>
          <span className="app-header__project-name">{projectName}</span>
        </h1>
      )}
      {actions}
    </header>
  );
}
