import { useEffect, useRef, useState } from "react";
import { ApiError, cancelRun, sendPrompt, type Workspace } from "../api";
import { type EventState, truncate } from "../events";
import Markdown from "./Markdown";
import QuestionForm from "./QuestionForm";

interface Props {
  workspace: Workspace | null;
  events: EventState;
  reconnecting: boolean;
  onError: (message: string) => void;
}

const MAX_PROMPT = 20000;

export default function Chat({ workspace, events, reconnecting, onError }: Props) {
  const [prompt, setPrompt] = useState("");
  const [sending, setSending] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  const status = workspace?.status;
  const working = status === "RUNNING" || status === "WAITING_FOR_USER";
  const canSend = status === "READY";
  const waiting = events.items.some((it) => it.kind === "question" && it.status === "pending");

  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [events.items]);

  const send = async () => {
    const text = prompt.trim();
    if (!workspace || !canSend || sending || !text) return;
    setSending(true);
    try {
      await sendPrompt(workspace.id, text);
      setPrompt("");
    } catch (e) {
      onError(e instanceof ApiError ? e.detail : "Request failed");
    } finally {
      setSending(false);
    }
  };

  const stop = async () => {
    if (!workspace) return;
    try {
      await cancelRun(workspace.id);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) return;
      onError(e instanceof ApiError ? e.detail : "Request failed");
    }
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col">
      <div
        ref={scroller}
        className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4"
        onScroll={(e) => {
          const el = e.currentTarget;
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight <= 80;
        }}
      >
        {events.items.map((it, i) => {
          switch (it.kind) {
            case "user":
              return (
                <div key={i} className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap rounded bg-zinc-800 px-3 py-2 text-white">
                  {it.text}
                </div>
              );
            case "assistant":
              return (
                <div key={i} className="break-words">
                  <Markdown text={it.text} />
                </div>
              );
            case "tool": {
              const input = typeof it.input === "string" ? it.input : JSON.stringify(it.input ?? "");
              return (
                <details key={i} className="font-mono text-xs text-zinc-600">
                  <summary className="cursor-pointer">
                    ▸ {it.name} {truncate(input, 80)}{" "}
                    <span className={it.status === "error" ? "text-red-700" : ""}>
                      {it.status === "running" ? "(running)" : it.status === "done" ? "(done)" : "(error)"}
                    </span>
                  </summary>
                  {it.output && <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap">{it.output}</pre>}
                </details>
              );
            }
            case "notice":
              return (
                <div key={i} className={it.level === "error" ? "text-red-700" : "text-zinc-500"}>
                  {it.text}
                </div>
              );
            case "question":
              return workspace ? (
                <QuestionForm
                  key={it.question_id}
                  workspaceId={workspace.id}
                  questionId={it.question_id}
                  questions={it.questions}
                  status={it.status}
                />
              ) : null;
          }
        })}
        {(events.runActive || reconnecting) && (
          <div className="text-xs text-zinc-500">
            {events.runActive && (waiting ? "● waiting for your answer" : "● working…")}
            {reconnecting && " Reconnecting…"}
          </div>
        )}
      </div>
      <div className="relative border-t border-zinc-200 bg-white p-3">
        <textarea
          value={prompt}
          maxLength={MAX_PROMPT}
          rows={3}
          disabled={!canSend}
          placeholder="Send a message…"
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
          className="w-full resize-none rounded border border-zinc-200 py-2 pl-3 pr-12 disabled:bg-zinc-100"
        />
        {working ? (
          <button
            type="button"
            aria-label="Stop"
            onClick={stop}
            className="absolute bottom-5 right-5 rounded bg-zinc-900 p-2 text-white hover:bg-zinc-700"
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <rect x="5" y="5" width="14" height="14" />
            </svg>
          </button>
        ) : (
          <button
            type="button"
            aria-label="Send"
            disabled={!canSend || sending || !prompt.trim()}
            onClick={send}
            className="absolute bottom-5 right-5 rounded bg-zinc-900 p-2 text-white hover:bg-zinc-700 disabled:bg-zinc-300"
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" aria-hidden="true">
              <path d="M12 20V4M5 11l7-7 7 7" />
            </svg>
          </button>
        )}
      </div>
    </section>
  );
}
