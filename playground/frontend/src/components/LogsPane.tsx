import { useState } from "react";
import { getLogs, type Workspace } from "../api";
import type { LogEntry } from "../events";
import { usePolling } from "../usePolling";

const LIVE = ["READY", "RUNNING", "WAITING_FOR_USER"];

const time = (ts: string) => {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? "--:--:--" : d.toLocaleTimeString([], { hour12: false });
};

interface Props {
  workspace: Workspace | null;
  active: boolean;
  log: LogEntry[];
}

export default function LogsPane({ workspace, active, log }: Props) {
  const [service, setService] = useState<"backend" | "frontend">("backend");
  const [lines, setLines] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const id = workspace?.id;
  const live = active && !!workspace && LIVE.includes(workspace.status);

  usePolling(
    () => {
      if (!id) return;
      getLogs(id, service, 200).then(
        (r) => {
          setLines(r.lines);
          setError(null);
        },
        (e) => setError(e instanceof Error ? e.message : "Request failed"),
      );
    },
    3000,
    live,
  );

  return (
    <div className="space-y-4 p-4">
      <section>
        <h2 className="mb-1 font-semibold">Agent events</h2>
        <ul className="max-h-64 overflow-auto rounded border border-zinc-200 bg-white p-2 font-mono text-xs">
          {log.map((l, i) => (
            <li key={i}>
              {time(l.timestamp)} {l.type} {l.summary}
            </li>
          ))}
          {log.length === 0 && <li className="text-zinc-500">No events yet</li>}
        </ul>
      </section>
      <section>
        <div className="mb-1 flex items-center gap-3">
          <h2 className="font-semibold">Application logs</h2>
          <select
            aria-label="Service"
            value={service}
            onChange={(e) => {
              setService(e.target.value as "backend" | "frontend");
              setLines([]);
            }}
            className="rounded border border-zinc-200 px-1 py-0.5"
          >
            <option value="backend">backend</option>
            <option value="frontend">frontend</option>
          </select>
        </div>
        {error && <p className="text-red-700">{error}</p>}
        <pre className="max-h-96 overflow-auto rounded border border-zinc-200 bg-white p-2 font-mono text-xs">
          {lines.join("\n")}
        </pre>
      </section>
    </div>
  );
}
