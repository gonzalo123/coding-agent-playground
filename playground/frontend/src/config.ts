// Kept false: sandbox/worker/questions.py has FREE_TEXT_SUPPORTED = False and
// sandbox/sdk_validation/FINDINGS.md did not exercise free text against the provider.
export const FREE_TEXT_ANSWERS = false;

export const EVENT_TYPES = [
  "workspace_created",
  "workspace_ready",
  "workspace_failed",
  "preview_ready",
  "agent_started",
  "assistant_text",
  "tool_started",
  "tool_completed",
  "question_required",
  "question_answered",
  "agent_completed",
  "agent_error",
  "agent_cancelled",
] as const;

export type EventType = (typeof EVENT_TYPES)[number];
