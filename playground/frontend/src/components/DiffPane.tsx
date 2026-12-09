import { useCallback, useEffect, useState } from "react";
import { ApiError, type DiffResult, getDiff } from "../api";

const MAX_PATCH = 200000;

function lineClass(line: string): string {
  if (line.startsWith("diff --git")) return "font-bold";
  if (line.startsWith("+") && !line.startsWith("+++")) return "text-green-700";
  if (line.startsWith("-") && !line.startsWith("---")) return "text-red-700";
  if (line.startsWith("@@")) return "text-slate-500";
  return "";
}

interface Props {
  workspaceId: string | null;
  active: boolean;
  refreshSignal: number;
}

export default function DiffPane({ workspaceId, active, refreshSignal }: Props) {
  const [diff, setDiff] = useState<DiffResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!workspaceId) return;
    try {
      setDiff(await getDiff(workspaceId));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Request failed");
    }
  }, [workspaceId]);

  useEffect(() => {
    setDiff(null);
    setError(null);
  }, [workspaceId]);

  useEffect(() => {
    if (active) void load();
  }, [active, load, refreshSignal]);

  if (!workspaceId) return <p className="p-4 text-zinc-500">No workspace selected</p>;

  const truncated = diff !== null && diff.patch.length > MAX_PATCH;
  const patch = diff ? diff.patch.slice(0, MAX_PATCH) : "";

  return (
    <div className="space-y-3 p-4">
      <div className="flex items-center gap-3">
        <button type="button" onClick={load} className="rounded border border-zinc-200 px-2 py-1 hover:bg-zinc-100">
          Refresh
        </button>
        {diff && (
          <span className="text-xs text-zinc-500">
            {diff.files.length} files, +{diff.added} −{diff.removed}, base {diff.base_commit.slice(0, 8)}
          </span>
        )}
      </div>
      {error && <p className="text-red-700">{error}</p>}
      {diff && diff.files.length === 0 && diff.patch === "" && <p className="text-zinc-500">No changes yet</p>}
      {diff && diff.files.length > 0 && (
        <ul className="font-mono text-xs">
          {diff.files.map((f) => (
            <li key={f.path}>
              {f.path} <span className="text-zinc-500">{f.status}</span>{" "}
              <span className="text-green-700">+{f.added}</span> <span className="text-red-700">−{f.removed}</span>
              {f.binary && <span className="text-zinc-500"> binary</span>}
            </li>
          ))}
        </ul>
      )}
      {patch && (
        <pre className="overflow-auto rounded border border-zinc-200 bg-white p-2 font-mono text-xs">
          {patch.split("\n").map((line, i) => (
            <div key={i} className={lineClass(line)}>
              {line || " "}
            </div>
          ))}
        </pre>
      )}
      {truncated && <p className="text-amber-700">Patch truncated to {MAX_PATCH} characters.</p>}
    </div>
  );
}
