import { useEffect, useReducer, useState } from "react";
import { EVENT_TYPES } from "./config";
import { type AgentEvent, type EventState, initialState, reduce } from "./events";

type Action = { kind: "reset" } | { kind: "event"; event: AgentEvent };

const reducer = (state: EventState, action: Action): EventState =>
  action.kind === "reset" ? initialState() : reduce(state, action.event);

export function useEventStream(workspaceId: string | null) {
  const [state, dispatch] = useReducer(reducer, undefined, initialState);
  const [reconnecting, setReconnecting] = useState(false);

  useEffect(() => {
    dispatch({ kind: "reset" });
    setReconnecting(false);
    if (!workspaceId) return;
    const es = new EventSource(`/api/workspaces/${encodeURIComponent(workspaceId)}/events`);
    let wasOpen = false;
    es.onopen = () => {
      wasOpen = true;
      setReconnecting(false);
    };
    es.onerror = () => {
      if (wasOpen && es.readyState === EventSource.CONNECTING) setReconnecting(true);
    };
    for (const type of EVENT_TYPES) {
      es.addEventListener(type, (e) => {
        let envelope: Partial<AgentEvent>;
        try {
          envelope = JSON.parse((e as MessageEvent<string>).data);
        } catch {
          return;
        }
        dispatch({ kind: "event", event: { ...envelope, type } });
        if (type === "workspace_failed") es.close();
      });
    }
    return () => es.close();
  }, [workspaceId]);

  return { state, reconnecting };
}
