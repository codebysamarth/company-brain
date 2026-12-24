import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  adaptIncomingAgentEvent,
  WorkflowWebSocketManager,
} from "../src/lib/websocket-manager";

class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  url: string;
  readyState: number = MockWebSocket.CONNECTING;
  sent: string[] = [];
  onopen: ((ev: any) => void) | null = null;
  onmessage: ((ev: any) => void) | null = null;
  onerror: ((ev: any) => void) | null = null;
  onclose: ((ev: any) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close(code = 1000, reason = "") {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.({ code, reason });
  }

  triggerOpen() {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.({});
  }

  triggerMessage(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) });
  }

  triggerClose(code = 1006, reason = "") {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.({ code, reason });
  }
}

describe("WorkflowWebSocketManager", () => {
  const originalWs = globalThis.WebSocket;

  beforeEach(() => {
    MockWebSocket.instances = [];
    (globalThis as any).WebSocket = MockWebSocket;
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    (globalThis as any).WebSocket = originalWs;
  });

  it("connects with JWT token, replays last_event_id on reconnect, and applies exponential backoff up to 5 attempts", () => {
    const manager = new WorkflowWebSocketManager();
    const received: string[] = [];
    manager.onEvent((ev) => received.push(ev.event_id));

    manager.connect("wf-99", "jwt-token-1");
    expect(MockWebSocket.instances).toHaveLength(1);
    expect(MockWebSocket.instances[0].url).toContain("/wf-99/events?token=jwt-token-1");

    const ws1 = MockWebSocket.instances[0];
    ws1.triggerOpen();
    expect(manager.getState("wf-99")).toBe("connected");

    ws1.triggerMessage({
      event_id: "evt-100",
      event_type: "agent_started",
      workflow_id: "wf-99",
      agent_role: "research",
      timestamp: "2026-12-03T08:00:00Z",
      payload: { agent_id: "agent-research-01", iteration: 1 },
    });
    expect(received).toEqual(["evt-100"]);

    // Unexpected close triggers exponential backoff: 1s, 2s, 4s, 8s, 16s
    const expectedDelays = [1000, 2000, 4000, 8000, 16000];
    ws1.triggerClose(1006);
    expect(manager.getState("wf-99")).toBe("reconnecting");

    for (let i = 0; i < expectedDelays.length; i++) {
      vi.advanceTimersByTime(expectedDelays[i] - 1);
      expect(MockWebSocket.instances).toHaveLength(1 + i);
      vi.advanceTimersByTime(1);
      expect(MockWebSocket.instances).toHaveLength(2 + i);

      const nextWs = MockWebSocket.instances[MockWebSocket.instances.length - 1];
      expect(nextWs.url).toContain("last_event_id=evt-100");
      if (i < expectedDelays.length - 1) {
        nextWs.triggerClose(1006);
        expect(manager.getState("wf-99")).toBe("reconnecting");
      } else {
        nextWs.triggerClose(1006);
      }
    }

    // After 5 attempts exhausted -> disconnected
    expect(manager.getState("wf-99")).toBe("disconnected");
  });

  it("sends last_event_id payload on open after reconnect", () => {
    const manager = new WorkflowWebSocketManager();
    manager.connect("wf-22", "tok-a");
    const ws1 = MockWebSocket.instances[0];
    ws1.triggerOpen();
    ws1.triggerMessage({
      event_id: "evt-prev",
      event_type: "tool_invoked",
      workflow_id: "wf-22",
      agent_role: "analysis",
      timestamp: "2026-12-03T08:00:00Z",
      payload: { tool_name: "compare" },
    });

    ws1.triggerClose(1006);
    vi.advanceTimersByTime(1000);

    const ws2 = MockWebSocket.instances[1];
    ws2.triggerOpen();
    expect(ws2.sent).toContain(JSON.stringify({ last_event_id: "evt-prev" }));
  });

  it("refreshes token on close code 1008", async () => {
    const manager = new WorkflowWebSocketManager();
    const tokenRefresher = vi.fn().mockResolvedValue("fresh-jwt-2");
    manager.configureAuthHandlers({ tokenRefresher });

    manager.connect("wf-auth", "expired-jwt");
    const ws1 = MockWebSocket.instances[0];
    ws1.triggerClose(1008, "Token expired");

    await vi.waitFor(() => {
      expect(tokenRefresher).toHaveBeenCalledTimes(1);
      expect(MockWebSocket.instances).toHaveLength(2);
    });
    expect(MockWebSocket.instances[1].url).toContain("token=fresh-jwt-2");
  });

  it("adapts Team 1b state snapshots cleanly", () => {
    const adapted = adaptIncomingAgentEvent({
      workflow_id: "wf-snap",
      status: "running",
      current_node: "compliance",
      step_count: 2,
      updated_at: "2026-12-03T08:00:00Z",
    });
    expect(adapted?.event_type).toBe("agent_started");
    expect(adapted?.agent_role).toBe("compliance");
    expect((adapted?.payload as any).iteration).toBe(2);
  });
});
