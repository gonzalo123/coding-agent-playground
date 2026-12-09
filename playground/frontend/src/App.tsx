import { useCallback, useState } from "react";
import { ApiError, createWorkspace, destroyWorkspace, listWorkspaces, type Workspace } from "./api";
import Chat from "./components/Chat";
import DiffPane from "./components/DiffPane";
import Header from "./components/Header";
import LogsPane from "./components/LogsPane";
import PreviewPane, { previewUrl } from "./components/PreviewPane";
import { useEventStream } from "./useEventStream";
import { usePolling } from "./usePolling";

const STORAGE_KEY = "cap.selectedWorkspace";
const TABS = ["Preview", "Git Diff", "Logs"] as const;
type Tab = (typeof TABS)[number];
const DIFF_TRIGGERS = ["agent_completed", "agent_cancelled", "agent_error"];

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Request failed");

export default function App() {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(() => localStorage.getItem(STORAGE_KEY));
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("Preview");
  const [reloadKey, setReloadKey] = useState(0);

  const select = useCallback((id: string | null) => {
    setSelectedId(id);
    if (id) localStorage.setItem(STORAGE_KEY, id);
    else localStorage.removeItem(STORAGE_KEY);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const list = await listWorkspaces();
      setWorkspaces(list);
      setLoaded(true);
      setSelectedId((cur) => {
        const next = cur && list.some((w) => w.id === cur) ? cur : (list[0]?.id ?? null);
        if (next !== cur) {
          if (next) localStorage.setItem(STORAGE_KEY, next);
          else localStorage.removeItem(STORAGE_KEY);
        }
        return next;
      });
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  usePolling(refresh, 2000, true);

  const selected = workspaces.find((w) => w.id === selectedId) ?? null;
  const { state, reconnecting } = useEventStream(loaded ? (selected?.id ?? null) : null);
  const diffSignal = state.log.filter((l) => DIFF_TRIGGERS.includes(l.type)).length;
  const url = previewUrl(selected);

  const create = async () => {
    setBusy(true);
    try {
      const ws = await createWorkspace();
      setWorkspaces((prev) => [...prev, ws]);
      select(ws.id);
      await refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const destroy = async () => {
    if (!selected || !window.confirm(`Destroy workspace ${selected.id}?`)) return;
    setBusy(true);
    try {
      await destroyWorkspace(selected.id);
      select(workspaces.find((w) => w.id !== selected.id)?.id ?? null);
      await refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const iconBtn =
    "rounded p-1.5 hover:bg-zinc-100 disabled:text-zinc-300 disabled:hover:bg-transparent";

  return (
    <div className="flex h-screen flex-col bg-zinc-50 text-sm text-zinc-900">
      <Header
        workspaces={workspaces}
        selected={selected}
        busy={busy}
        onSelect={select}
        onCreate={create}
        onDestroy={destroy}
      />
      {error && (
        <div role="alert" className="flex items-center justify-between bg-red-50 px-4 py-2 text-red-800">
          <span>{error}</span>
          <button type="button" aria-label="Dismiss" onClick={() => setError(null)} className="px-2">
            ×
          </button>
        </div>
      )}
      <main className="flex min-h-0 flex-1">
        <div className="flex min-h-0 w-2/5 min-w-[360px] flex-col border-r border-zinc-200">
          <Chat workspace={selected} events={state} reconnecting={reconnecting} onError={setError} />
        </div>
        <div className="flex min-h-0 flex-1 flex-col bg-white">
          <div className="flex items-center gap-1 border-b border-zinc-200 px-2 py-1">
            {TABS.map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                aria-pressed={tab === t}
                className={`rounded px-3 py-1 hover:bg-zinc-100 ${tab === t ? "bg-zinc-100 font-medium" : ""}`}
              >
                {t}
              </button>
            ))}
            <span className="flex-1" />
            <button
              type="button"
              aria-label="Reload preview"
              disabled={!url}
              onClick={() => setReloadKey((k) => k + 1)}
              className={iconBtn}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5" />
              </svg>
            </button>
            {url ? (
              <a
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                aria-label="Open preview in new tab"
                className={iconBtn}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
                </svg>
              </a>
            ) : (
              <span aria-label="Open preview in new tab" aria-disabled="true" className={`${iconBtn} text-zinc-300`}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
                </svg>
              </span>
            )}
          </div>
          <div className="min-h-0 flex-1">
            <div className={`h-full overflow-auto ${tab === "Preview" ? "" : "hidden"}`}>
              <PreviewPane workspace={selected} reloadKey={reloadKey} />
            </div>
            <div className={`h-full overflow-auto ${tab === "Git Diff" ? "" : "hidden"}`}>
              <DiffPane workspaceId={selected?.id ?? null} active={tab === "Git Diff"} refreshSignal={diffSignal} />
            </div>
            <div className={`h-full overflow-auto ${tab === "Logs" ? "" : "hidden"}`}>
              <LogsPane workspace={selected} active={tab === "Logs"} log={state.log} />
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
