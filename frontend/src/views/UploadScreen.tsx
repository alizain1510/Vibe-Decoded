import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import { api, ApiError, MAX_UPLOAD_BYTES, type Created } from "../api";
import { AppHeader } from "../components/AppHeader";
import "./UploadScreen.css";

type Props = {
  onCreated: (projectId: string) => void;
};

type Busy =
  | { stage: "uploading"; name: string; sent: number; total: number }
  | { stage: "analyzing"; what: string }
  | null;

const mb = (bytes: number) => (bytes / (1024 * 1024)).toFixed(1);

function checkZip(file: File): string | null {
  if (!file.name.toLowerCase().endsWith(".zip")) {
    return `${file.name} is not a .zip archive. Compress your project folder as a .zip and choose that file.`;
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `${file.name} is ${mb(file.size)} MB and the limit is 5 MB. Remove virtual environments, data files, and images, then zip it again.`;
  }
  if (file.size === 0) return `${file.name} is empty. Choose the .zip of your project folder.`;
  return null;
}

export function UploadScreen({ onCreated }: Props) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [languages, setLanguages] = useState<string[]>([]);

  useEffect(() => {
    api
      .languages()
      .then((all) => setLanguages(all.filter((l) => l.ready).map((l) => l.label)))
      .catch(() => setLanguages([]));
  }, []);

  async function run(task: () => Promise<Created>) {
    setError(null);
    try {
      const created = await task();
      onCreated(created.project_id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something stopped the analysis. Try again.");
      setBusy(null);
    }
  }

  function startZip(file: File | undefined) {
    if (!file || busy) return;
    const problem = checkZip(file);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy({ stage: "uploading", name: file.name, sent: 0, total: file.size });
    run(() =>
      api.uploadZip(file, (sent, total) => {
        if (sent >= total) setBusy({ stage: "analyzing", what: file.name });
        else setBusy({ stage: "uploading", name: file.name, sent, total });
      }),
    );
  }

  function submitUrl(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const value = url.trim();
    if (!value) {
      setError("Paste a GitHub link first, for example https://github.com/name/project.");
      return;
    }
    if (!/^https:\/\/github\.com\/[^/\s]+\/[^/\s]+/.test(value)) {
      setError("That link is not a GitHub repository URL. Paste a link like https://github.com/name/project.");
      return;
    }
    setBusy({ stage: "analyzing", what: value.replace(/^https:\/\/github\.com\//, "") });
    run(() => api.analyzeUrl(value));
  }

  function trySample() {
    if (busy) return;
    setBusy({ stage: "analyzing", what: "the sample project" });
    run(() => api.loadSample());
  }

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    startZip(e.dataTransfer.files[0]);
  };

  return (
    <div className="upload-page">
      <AppHeader />
      <main className="upload" id="main">
        <h1 className="upload__title">See how a project works, line by line.</h1>
        <p className="upload__lede">
          Upload a project and get a verified explanation of its functions, classes, data
          structures and design, with exact line numbers.
        </p>

        <section aria-labelledby="upload-zip-label">
          <h2 className="visually-hidden" id="upload-zip-label">
            Upload a zip file
          </h2>
          <div
            className="dropzone"
            data-dragging={dragging}
            data-busy={busy !== null}
            onDragOver={(e) => {
              e.preventDefault();
              if (!busy) setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            onClick={() => !busy && fileInput.current?.click()}
          >
            <p className="dropzone__prompt">
              Drop a .zip file here or{" "}
              <button
                type="button"
                className="link-button"
                disabled={busy !== null}
                onClick={(e) => {
                  e.stopPropagation();
                  fileInput.current?.click();
                }}
              >
                choose a file
              </button>
            </p>
            <p className="dropzone__hint">Accepts a .zip archive up to 5 MB with at most 150 source files.</p>
            {languages.length > 0 && (
              <p className="dropzone__hint">Supported languages: {languages.join(", ")}.</p>
            )}
            <input
              ref={fileInput}
              className="visually-hidden"
              type="file"
              accept=".zip,application/zip"
              tabIndex={-1}
              aria-hidden="true"
              onChange={(e) => {
                startZip(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </div>
        </section>

        <form className="repo-form" onSubmit={submitUrl} noValidate>
          <label className="repo-form__label" htmlFor="repo-url">
            Or paste a public GitHub link
          </label>
          <div className="repo-form__row">
            <input
              id="repo-url"
              className="input repo-form__input"
              type="url"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              placeholder="https://github.com/name/project"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={busy !== null}
              aria-describedby={error ? "upload-error" : undefined}
            />
            <button type="submit" className="button button--primary" disabled={busy !== null}>
              Analyze project
            </button>
          </div>
        </form>

        <p className="upload__sample">
          <button type="button" className="link-button" onClick={trySample} disabled={busy !== null}>
            Try the sample project
          </button>
        </p>

        <div className="upload__status" aria-live="polite">
          {busy?.stage === "uploading" && (
            <div className="progress">
              <p>
                Uploading {busy.name}: {mb(busy.sent)} of {mb(busy.total)} MB
              </p>
              <progress max={busy.total} value={busy.sent} aria-label="Upload progress" />
            </div>
          )}
          {busy?.stage === "analyzing" && (
            <div className="progress">
              <p>Analyzing {busy.what}. This usually takes a few seconds.</p>
              <progress aria-label="Analysis in progress" />
            </div>
          )}
        </div>
        {error && (
          <p className="upload__error" id="upload-error" role="alert">
            {error}
          </p>
        )}

        <ul className="guarantees" aria-label="How Vibe Decoded works">
          <li>Counts and line numbers come from static analysis of your code.</li>
          <li>AI explanations are written from those verified facts.</li>
          <li>Your code is never run.</li>
        </ul>
      </main>
    </div>
  );
}
