import type { Workspace } from "../api";

const LIVE = ["READY", "RUNNING", "WAITING_FOR_USER"];

export function previewUrl(ws: Workspace | null): string | null {
  return ws && LIVE.includes(ws.status) && ws.preview_url ? ws.preview_url : null;
}

function message(ws: Workspace | null): string {
  if (!ws) return "No workspace selected";
  if (ws.status === "FAILED") return `Workspace failed: ${ws.error ?? "unknown error"}`;
  if (ws.status === "STOPPED") return "Workspace stopped";
  return "Workspace is starting…";
}

export default function PreviewPane({ workspace, reloadKey }: { workspace: Workspace | null; reloadKey: number }) {
  const url = previewUrl(workspace);
  return url ? (
    <iframe
      key={`${workspace?.id}-${reloadKey}`}
      src={url}
      sandbox="allow-scripts allow-same-origin allow-forms allow-popups"
      referrerPolicy="no-referrer"
      title="Application preview"
      className="h-full w-full bg-white"
    />
  ) : (
    <p className="p-4 text-zinc-500">{message(workspace)}</p>
  );
}
