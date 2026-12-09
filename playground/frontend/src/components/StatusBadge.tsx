import type { WorkspaceStatus } from "../api";

const COLORS: Record<WorkspaceStatus, string> = {
  READY: "bg-green-100 text-green-800",
  RUNNING: "bg-blue-100 text-blue-800",
  WAITING_FOR_USER: "bg-amber-100 text-amber-800",
  FAILED: "bg-red-100 text-red-800",
  CREATING: "bg-zinc-100 text-zinc-700",
  STARTING: "bg-zinc-100 text-zinc-700",
  STOPPED: "bg-zinc-100 text-zinc-700",
};

export default function StatusBadge({ status, error }: { status: WorkspaceStatus; error: string | null }) {
  return (
    <span
      className={`rounded px-2 py-0.5 text-xs font-medium ${COLORS[status] ?? COLORS.STOPPED}`}
      title={error ?? undefined}
    >
      {status}
    </span>
  );
}
