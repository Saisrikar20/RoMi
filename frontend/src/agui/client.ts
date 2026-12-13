import { A2UISurfaceState } from "../a2ui/A2UIRenderer";

export interface AGUIEvent {
  type: string;
  threadId?: string;
  runId?: string;
  messageId?: string;
  delta?: string;
  name?: string;
  value?: any;
  snapshot?: any;
  message?: string;
  [key: string]: any;
}

export interface StreamCallbacks {
  onRunStarted?: (event: AGUIEvent) => void;
  onTextStart?: (messageId: string) => void;
  onTextDelta?: (delta: string, messageId?: string) => void;
  onTextEnd?: (messageId?: string) => void;
  onSurfaceUpdate?: (surface: A2UISurfaceState) => void;
  onRunFinished?: (event: AGUIEvent) => void;
  onRunError?: (error: string) => void;
}

function applyA2UIPayload(
  payload: any,
  surfaceState: A2UISurfaceState
): boolean {
  if (!payload || typeof payload !== "object") return false;
  let updated = false;

  if (payload.surfaceUpdate) {
    surfaceState.surfaceId =
      payload.surfaceUpdate.surfaceId || surfaceState.surfaceId || "default";
    for (const c of payload.surfaceUpdate.components || []) {
      surfaceState.components[c.id] = c;
    }
    updated = true;
  }

  if (payload.dataModelUpdate) {
    for (const item of payload.dataModelUpdate.contents || []) {
      if ("valueString" in item) surfaceState.dataModel[item.key] = item.valueString;
      if ("valueBoolean" in item) surfaceState.dataModel[item.key] = item.valueBoolean;
      if ("valueList" in item) surfaceState.dataModel[item.key] = item.valueList;
      if ("valueNumber" in item) surfaceState.dataModel[item.key] = item.valueNumber;
      if ("valueObject" in item) surfaceState.dataModel[item.key] = item.valueObject;
    }
    updated = true;
  }

  if (payload.beginRendering) {
    surfaceState.root = payload.beginRendering.root || surfaceState.root;
    updated = true;
  }

  return updated;
}

export async function streamAGUIChat(
  params: {
    message: string;
    token: string;
    threadId?: string;
    include_historical?: boolean;
    signal?: AbortSignal;
  },
  callbacks: StreamCallbacks
): Promise<void> {
  const res = await fetch("/api/agui/chat", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${params.token}`,
    },
    body: JSON.stringify({
      message: params.message,
      threadId: params.threadId,
      include_historical: params.include_historical ?? false,
    }),
    signal: params.signal,
  });

  if (!res.ok) {
    let errText = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      errText = errJson.detail || errText;
    } catch {
      // ignore parse error
    }
    callbacks.onRunError?.(errText);
    return;
  }

  const reader = res.body?.getReader();
  if (!reader) {
    callbacks.onRunError?.("No response stream available");
    return;
  }

  const decoder = new TextDecoder();
  let buffer = "";
  const surfaceState: A2UISurfaceState = {
    surfaceId: "",
    root: "root",
    components: {},
    dataModel: {},
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line || !line.startsWith("data:")) continue;
      const jsonStr = line.slice(5).trim();
      if (!jsonStr || jsonStr === "[DONE]") continue;

      let event: AGUIEvent;
      try {
        event = JSON.parse(jsonStr);
      } catch {
        continue;
      }

      switch (event.type) {
        case "RUN_STARTED":
          callbacks.onRunStarted?.(event);
          break;
        case "TEXT_MESSAGE_START":
          callbacks.onTextStart?.(event.messageId || "");
          break;
        case "TEXT_MESSAGE_CONTENT":
          if (typeof event.delta === "string") {
            callbacks.onTextDelta?.(event.delta, event.messageId);
          }
          break;
        case "TEXT_MESSAGE_END":
          callbacks.onTextEnd?.(event.messageId);
          break;
        case "CUSTOM": {
          const payload = event.value ?? event;
          if (applyA2UIPayload(payload, surfaceState)) {
            callbacks.onSurfaceUpdate?.({
              ...surfaceState,
              components: { ...surfaceState.components },
              dataModel: { ...surfaceState.dataModel },
            });
          }
          break;
        }
        case "STATE_SNAPSHOT": {
          const snap = event.snapshot ?? event;
          if (applyA2UIPayload(snap, surfaceState)) {
            callbacks.onSurfaceUpdate?.({
              ...surfaceState,
              components: { ...surfaceState.components },
              dataModel: { ...surfaceState.dataModel },
            });
          }
          break;
        }
        case "RUN_FINISHED":
          callbacks.onRunFinished?.(event);
          break;
        case "RUN_ERROR":
          callbacks.onRunError?.(event.message || "Agent run failed");
          break;
        default: {
          // Fallback for direct A2UI payloads
          if (applyA2UIPayload(event, surfaceState)) {
            callbacks.onSurfaceUpdate?.({
              ...surfaceState,
              components: { ...surfaceState.components },
              dataModel: { ...surfaceState.dataModel },
            });
          }
          break;
        }
      }
    }
  }
}
