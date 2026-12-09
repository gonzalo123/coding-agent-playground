import { describe, expect, it } from "vitest";
import type { EventType } from "./config";
import { type AgentEvent, type EventState, initialState, reduce } from "./events";

const ev = (id: number | undefined, type: EventType, payload: Record<string, unknown> = {}): AgentEvent => ({
  id,
  type,
  timestamp: "2026-01-01T00:00:00Z",
  payload,
});
const run = (events: AgentEvent[], from: EventState = initialState()) => events.reduce(reduce, from);

describe("reduce", () => {
  it("handles agent_started, assistant_text and agent_completed", () => {
    const s = run([
      ev(1, "agent_started", { prompt: "hi" }),
      ev(2, "assistant_text", { text: "hello" }),
    ]);
    expect(s.items).toEqual([
      { kind: "user", text: "hi" },
      { kind: "assistant", text: "hello" },
    ]);
    expect(s.runActive).toBe(true);
    const done = reduce(s, ev(3, "agent_completed", { num_turns: 2, duration_ms: 1500, is_error: false }));
    expect(done.runActive).toBe(false);
    expect(done.items.at(-1)).toEqual({ kind: "notice", level: "info", text: "Completed in 2 turns (1.5s)" });
  });

  it("pairs tool_started with tool_completed", () => {
    const started = ev(1, "tool_started", { tool_use_id: "t1", name: "Read", input: { p: 1 } });
    let s = run([started, ev(2, "tool_completed", { tool_use_id: "t1", is_error: false, output: "ok" })]);
    expect(s.items).toHaveLength(1);
    expect(s.items[0]).toMatchObject({ kind: "tool", status: "done", output: "ok", name: "Read" });
    s = run([started, ev(2, "tool_completed", { tool_use_id: "t1", is_error: true, output: "bad" })]);
    expect(s.items[0]).toMatchObject({ status: "error" });
  });

  it("adds an already completed tool when tool_completed has no tool_started", () => {
    const s = run([ev(1, "tool_completed", { tool_use_id: "x", is_error: false, output: "o" })]);
    expect(s.items).toHaveLength(1);
    expect(s.items[0]).toMatchObject({ kind: "tool", status: "done" });
  });

  it("tracks the question lifecycle", () => {
    const q = ev(1, "question_required", { question_id: "q1", questions: [] });
    for (const status of ["answered", "timeout", "cancelled"]) {
      const s = run([q, ev(2, "question_answered", { question_id: "q1", status })]);
      expect(s.items[0]).toMatchObject({ kind: "question", status });
    }
    const pending = run([q]);
    expect(pending.items[0]).toMatchObject({ status: "pending" });
    const unknown = reduce(pending, ev(2, "question_answered", { question_id: "zzz", status: "answered" }));
    expect(unknown.items).toEqual(pending.items);
  });

  it("is idempotent", () => {
    const once = run([ev(5, "assistant_text", { text: "a" })]);
    expect(reduce(once, ev(5, "assistant_text", { text: "a" }))).toBe(once);
    expect(reduce(once, ev(3, "assistant_text", { text: "old" }))).toBe(once);
    const created = run([ev(0, "workspace_created", {}), ev(0, "workspace_created", {})]);
    expect(created.log).toHaveLength(1);
    const failed = run([
      ev(undefined, "workspace_failed", { message: "boom" }),
      ev(undefined, "workspace_failed", { message: "boom" }),
    ]);
    expect(failed.items).toEqual([{ kind: "notice", level: "error", text: "boom" }]);
  });

  it("handles agent_error and agent_cancelled", () => {
    const s = run([ev(1, "agent_started", { prompt: "p" }), ev(2, "agent_error", { reason: "timeout", message: "slow" })]);
    expect(s.runActive).toBe(false);
    expect(s.items.at(-1)).toMatchObject({ level: "error", text: "Agent error (timeout): slow" });
    const c = run([ev(1, "agent_started", { prompt: "p" }), ev(2, "agent_cancelled")]);
    expect(c.runActive).toBe(false);
    expect(c.items.at(-1)).toEqual({ kind: "notice", level: "info", text: "Run cancelled" });
  });

  it("limits the log to 500 entries", () => {
    const events = Array.from({ length: 600 }, (_, i) => ev(i + 1, "assistant_text", { text: `m${i}` }));
    const s = run(events);
    expect(s.log).toHaveLength(500);
    expect(s.log.at(-1)?.id).toBe(600);
  });
});
