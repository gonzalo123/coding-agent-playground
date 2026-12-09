import { useEffect, useRef, useState } from "react";
import type { Workspace } from "../api";
import StatusBadge from "./StatusBadge";

interface Props {
  workspaces: Workspace[];
  selected: Workspace | null;
  busy: boolean;
  onSelect: (id: string) => void;
  onCreate: () => void;
  onDestroy: () => void;
}

export default function Header({ workspaces, selected, busy, onSelect, onCreate, onDestroy }: Props) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onMouse = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onMouse);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onMouse);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const item = "block w-full px-3 py-1.5 text-left hover:bg-zinc-100 disabled:text-zinc-400 disabled:hover:bg-transparent";

  return (
    <header className="flex items-center gap-4 border-b border-zinc-200 bg-white px-4 py-2">
      <h1 className="flex items-center gap-2 font-semibold">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M8 7l-5 5 5 5M16 7l5 5-5 5M14 5l-4 14" />
        </svg>
        Coding Agent Playground
      </h1>
      <div ref={ref} className="relative">
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="rounded border border-zinc-200 px-3 py-1 hover:bg-zinc-100"
        >
          {selected ? `${selected.project_id} / ${selected.id}` : "No workspace"} ▾
        </button>
        {open && (
          <div role="menu" className="absolute left-0 z-10 mt-1 min-w-64 rounded border border-zinc-200 bg-white py-1 shadow">
            {workspaces.map((w) => (
              <button
                key={w.id}
                type="button"
                role="menuitemradio"
                aria-checked={selected?.id === w.id}
                className={item}
                onClick={() => {
                  onSelect(w.id);
                  setOpen(false);
                }}
              >
                {selected?.id === w.id ? "● " : "○ "}
                {w.id} <span className="text-xs text-zinc-500">{w.status}</span>
              </button>
            ))}
            {workspaces.length > 0 && <div role="separator" className="my-1 border-t border-zinc-200" />}
            <button
              type="button"
              role="menuitem"
              disabled={busy}
              className={item}
              onClick={() => {
                setOpen(false);
                onCreate();
              }}
            >
              New workspace
            </button>
            <button
              type="button"
              role="menuitem"
              disabled={busy || !selected}
              className={item}
              onClick={() => {
                setOpen(false);
                onDestroy();
              }}
            >
              Destroy workspace
            </button>
          </div>
        )}
      </div>
      {selected && <StatusBadge status={selected.status} error={selected.error} />}
    </header>
  );
}
