export type WorkspaceStatus =
  | "CREATING"
  | "STARTING"
  | "READY"
  | "RUNNING"
  | "WAITING_FOR_USER"
  | "FAILED"
  | "STOPPED";

export interface Workspace {
  id: string;
  user_id: string;
  project_id: string;
  status: WorkspaceStatus;
  base_commit: string | null;
  preview_port: number | null;
  preview_url: string | null;
  created_at: string;
  last_activity_at: string;
  error: string | null;
}

export interface DiffFile {
  path: string;
  status: "added" | "modified" | "deleted";
  added: number;
  removed: number;
  binary: boolean;
}

export interface DiffResult {
  base_commit: string;
  status: string;
  files: DiffFile[];
  added: number;
  removed: number;
  patch: string;
}

export interface LogsResult {
  service: string;
  lines: string[];
}

export interface Answer {
  selected: string[];
  text: string | null;
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export async function parseDetail(response: Response): Promise<string> {
  const fallback = response.statusText || `HTTP ${response.status}`;
  let text: string;
  try {
    text = await response.text();
  } catch {
    return fallback;
  }
  try {
    const body = JSON.parse(text);
    const detail = body?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail.map((d) => (typeof d?.msg === "string" ? d.msg : String(d))).join("; ");
    }
  } catch {
    // not JSON
  }
  return text.trim() || fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (e) {
    throw new ApiError(0, e instanceof Error ? e.message : "Network error");
  }
  if (!response.ok) throw new ApiError(response.status, await parseDetail(response));
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const post = (body?: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

const ws = (id: string) => `/api/workspaces/${encodeURIComponent(id)}`;

export const listWorkspaces = () => request<Workspace[]>("/api/workspaces");
export const createWorkspace = () => request<Workspace>("/api/workspaces", post());
export const destroyWorkspace = (id: string) => request<void>(ws(id), { method: "DELETE" });
export const sendPrompt = (id: string, prompt: string) =>
  request<{ run_id: string }>(`${ws(id)}/prompt`, post({ prompt }));
export const answerQuestion = (id: string, questionId: string, answers: Answer[]) =>
  request<unknown>(`${ws(id)}/questions/${encodeURIComponent(questionId)}/answer`, post({ answers }));
export const cancelRun = (id: string) => request<unknown>(`${ws(id)}/cancel`, post());
export const getDiff = (id: string) => request<DiffResult>(`${ws(id)}/diff`);
export const getLogs = (id: string, service: "backend" | "frontend", tail = 200) =>
  request<LogsResult>(`${ws(id)}/logs?service=${service}&tail=${tail}`);
