import { useEffect, useSyncExternalStore } from "react";
import { api, ApiError, type FilePurpose } from "../api";

/** AI purpose per file, fetched lazily (only for files that are opened) and kept for the session. */
export type PurposeState = { state: "loading" } | { state: "done"; result: FilePurpose } | { state: "error"; message: string };

const store = new Map<string, PurposeState>();
const listeners = new Set<() => void>();
let version = 0;

const keyOf = (projectId: string, path: string) => `${projectId}\u0000${path}`;

function put(key: string, value: PurposeState) {
  store.set(key, value);
  version++;
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function load(projectId: string, path: string) {
  const key = keyOf(projectId, path);
  const current = store.get(key);
  if (current && current.state !== "error") return;
  put(key, { state: "loading" });
  api
    .filePurpose(projectId, path)
    .then((result) => put(key, { state: "done", result }))
    .catch((e: unknown) => put(key, { state: "error", message: e instanceof ApiError ? e.message : "The purpose could not be loaded." }));
}

/** The purpose of one file; asks the server the first time the file is shown. */
export function useFilePurpose(projectId: string, path: string | null): PurposeState | null {
  useEffect(() => {
    if (path) load(projectId, path);
  }, [projectId, path]);
  useSyncExternalStore(subscribe, () => version);
  return path ? (store.get(keyOf(projectId, path)) ?? { state: "loading" }) : null;
}

/** Checked AI purpose sentences already written this session, by path. Never sends a request. */
export function useKnownPurposes(projectId: string): Map<string, string> {
  useSyncExternalStore(subscribe, () => version);
  const out = new Map<string, string>();
  const prefix = `${projectId}\u0000`;
  for (const [key, value] of store) {
    if (key.startsWith(prefix) && value.state === "done" && value.result.status === "ok") out.set(key.slice(prefix.length), value.result.purpose);
  }
  return out;
}
