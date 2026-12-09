import type { EventType } from "./config";

export interface QuestionOption {
  label: string;
  description?: string;
}

export interface Question {
  question: string;
  header: string;
  multiSelect: boolean;
  options: QuestionOption[];
}

export interface AgentEvent {
  id?: number | null;
  type: EventType;
  workspace_id?: string;
  run_id?: string | null;
  timestamp?: string;
  payload?: Record<string, unknown>;
}

export type QuestionStatus = "pending" | "answered" | "timeout" | "cancelled";

export type ChatItem =
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string }
  | {
      kind: "tool";
      tool_use_id: string;
      name: string;
      input: unknown;
      status: "running" | "done" | "error";
      output?: string;
    }
  | { kind: "question"; question_id: string; questions: Question[]; status: QuestionStatus }
  | { kind: "notice"; level: "info" | "error"; text: string };

export interface LogEntry {
  id: number | null;
  type: string;
  timestamp: string;
  summary: string;
}

export interface EventState {
  lastId: number;
  createdHandled: boolean;
  items: ChatItem[];
  log: LogEntry[];
  runActive: boolean;
}

const MAX_LOG = 500;
const MAX_SUMMARY = 120;

export function initialState(): EventState {
  return { lastId: 0, createdHandled: false, items: [], log: [], runActive: false };
}

const str = (v: unknown): string => (typeof v === "string" ? v : v == null ? "" : JSON.stringify(v));

export function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function summarize(event: AgentEvent): string {
  const p = event.payload ?? {};
  switch (event.type) {
    case "workspace_created":
      return str(p.preview_url);
    case "workspace_failed":
    case "agent_error":
      return str(p.message);
    case "agent_started":
      return str(p.prompt);
    case "assistant_text":
      return str(p.text);
    case "tool_started":
    case "tool_completed":
      return str(p.name) || str(p.tool_use_id);
    case "question_required":
    case "question_answered":
      return str(p.question_id);
    default:
      return "";
  }
}

function setTool(items: ChatItem[], id: string, apply: (t: Extract<ChatItem, { kind: "tool" }>) => ChatItem) {
  return items.map((it) => (it.kind === "tool" && it.tool_use_id === id ? apply(it) : it));
}

function applyEvent(state: EventState, event: AgentEvent): EventState {
  const p = event.payload ?? {};
  switch (event.type) {
    case "agent_started":
      return { ...state, items: [...state.items, { kind: "user", text: str(p.prompt) }], runActive: true };
    case "assistant_text":
      return { ...state, items: [...state.items, { kind: "assistant", text: str(p.text) }] };
    case "tool_started": {
      const tool: ChatItem = {
        kind: "tool",
        tool_use_id: str(p.tool_use_id),
        name: str(p.name),
        input: p.input,
        status: "running",
      };
      return { ...state, items: [...state.items, tool] };
    }
    case "tool_completed": {
      const id = str(p.tool_use_id);
      const status = p.is_error ? "error" : "done";
      const output = str(p.output);
      if (state.items.some((it) => it.kind === "tool" && it.tool_use_id === id)) {
        return { ...state, items: setTool(state.items, id, (t) => ({ ...t, status, output })) };
      }
      const tool: ChatItem = {
        kind: "tool",
        tool_use_id: id,
        name: str(p.name),
        input: p.input,
        status,
        output,
      };
      return { ...state, items: [...state.items, tool] };
    }
    case "question_required": {
      const item: ChatItem = {
        kind: "question",
        question_id: str(p.question_id),
        questions: (p.questions as Question[]) ?? [],
        status: "pending",
      };
      return { ...state, items: [...state.items, item] };
    }
    case "question_answered": {
      const qid = str(p.question_id);
      const status = p.status as QuestionStatus;
      return {
        ...state,
        items: state.items.map((it) => (it.kind === "question" && it.question_id === qid ? { ...it, status } : it)),
      };
    }
    case "agent_completed": {
      const turns = Number(p.num_turns ?? 0);
      const secs = (Number(p.duration_ms ?? 0) / 1000).toFixed(1);
      const text = `Completed in ${turns} turns (${secs}s)${p.is_error ? " with errors" : ""}`;
      return { ...state, runActive: false, items: [...state.items, { kind: "notice", level: "info", text }] };
    }
    case "agent_error": {
      const text = `Agent error (${str(p.reason)}): ${str(p.message)}`;
      return { ...state, runActive: false, items: [...state.items, { kind: "notice", level: "error", text }] };
    }
    case "agent_cancelled":
      return {
        ...state,
        runActive: false,
        items: [...state.items, { kind: "notice", level: "info", text: "Run cancelled" }],
      };
    case "workspace_failed": {
      const text = str(p.message);
      const dup = state.items.some((it) => it.kind === "notice" && it.level === "error" && it.text === text);
      return {
        ...state,
        runActive: false,
        items: dup ? state.items : [...state.items, { kind: "notice", level: "error", text }],
      };
    }
    default:
      return state;
  }
}

export function reduce(state: EventState, event: AgentEvent): EventState {
  const id = event.id ?? null;
  if (id !== null && id > 0 && id <= state.lastId) return state;
  if (event.type === "workspace_created") {
    if (state.createdHandled) return state;
    state = { ...state, createdHandled: true };
  }
  if (id === null && event.type === "workspace_failed") {
    const text = str(event.payload?.message);
    if (state.items.some((it) => it.kind === "notice" && it.level === "error" && it.text === text)) return state;
  }
  const next = applyEvent(state, event);
  const entry: LogEntry = {
    id,
    type: event.type,
    timestamp: event.timestamp ?? "",
    summary: truncate(summarize(event), MAX_SUMMARY),
  };
  return {
    ...next,
    lastId: id !== null && id > 0 ? id : next.lastId,
    log: [...next.log, entry].slice(-MAX_LOG),
  };
}
