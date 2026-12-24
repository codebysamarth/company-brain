import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  configureAuthLogoutDependencies,
  isJwtExpired,
  useAuthStore,
} from "../src/store/auth-store";
import { useSessionStore } from "../src/store/session-store";
import { useActivityStore } from "../src/store/activity-store";
import {
  addEventToBuffer,
  appendOlderEventsToBuffer,
  filterEvents,
  MAX_BUFFER_SIZE,
} from "../src/lib/activity-buffer";
import { AgentEvent } from "../src/types/websocket";

function makeFakeJwt(payload: Record<string, unknown>): string {
  const encode = (obj: Record<string, unknown>) =>
    Buffer.from(JSON.stringify(obj)).toString("base64url");
  return `${encode({ alg: "HS256", typ: "JWT" })}.${encode(payload)}.sig`;
}

function makeEvent(id: string, overrides: Partial<AgentEvent> = {}): AgentEvent {
  return {
    event_id: id,
    event_type: "agent_started",
    workflow_id: "wf-1",
    agent_role: "research",
    timestamp: "2026-12-03T08:00:00Z",
    payload: { agent_id: "agent-research-01", iteration: 1 },
    ...overrides,
  };
}

describe("auth-store", () => {
  beforeEach(() => {
    useAuthStore.getState().clearAuth();
    window.sessionStorage.clear();
  });

  it("decodes JWT claims on login and keeps accessToken out of sessionStorage", () => {
    const exp = Math.floor(Date.now() / 1000) + 900;
    const iat = Math.floor(Date.now() / 1000);
    const token = makeFakeJwt({
      sub: "user-123",
      username: "operator",
      role: "operator",
      permissions: ["workflows:trigger", "workflows:view"],
      exp,
      iat,
    });

    useAuthStore.getState().login({
      access_token: token,
      refresh_token: "refresh-abc",
      token_type: "bearer",
      expires_in: 900,
    });

    const state = useAuthStore.getState();
    expect(state.isAuthenticated).toBe(true);
    expect(state.user?.role).toBe("operator");
    expect(state.accessToken).toBe(token);

    const persisted = window.sessionStorage.getItem("auth-storage") || "";
    expect(persisted).toContain("refresh-abc");
    expect(persisted).not.toContain(token);
  });

  it("detects expired JWT claims and revokes/clears session on logout", async () => {
    const expiredJwt = makeFakeJwt({
      sub: "u1",
      username: "viewer",
      role: "viewer",
      permissions: ["workflows:view"],
      exp: Math.floor(Date.now() / 1000) - 60,
      iat: Math.floor(Date.now() / 1000) - 120,
    });
    expect(isJwtExpired({ sub: "u1", username: "viewer", role: "viewer", permissions: [], exp: 1, iat: 1 })).toBe(true);
    expect(
      isJwtExpired({
        sub: "u1",
        username: "viewer",
        role: "viewer",
        permissions: [],
        exp: Math.floor(Date.now() / 1000) + 600,
        iat: Math.floor(Date.now() / 1000),
      })
    ).toBe(false);

    const revokeToken = vi.fn().mockResolvedValue(undefined);
    const clearSession = vi.fn();
    configureAuthLogoutDependencies({ revokeToken, clearSession });

    useAuthStore.getState().login({
      access_token: expiredJwt,
      refresh_token: "refresh-xyz",
      token_type: "bearer",
      expires_in: 900,
    });

    await useAuthStore.getState().logout();
    expect(revokeToken).toHaveBeenCalledWith(expiredJwt, "refresh-xyz");
    expect(clearSession).toHaveBeenCalledTimes(1);
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });
});

describe("session-store", () => {
  beforeEach(() => {
    useSessionStore.getState().clearSession();
  });

  it("persists navigationState, form drafts, and active workflow subscriptions", () => {
    const store = useSessionStore.getState();
    store.setNavigationState("lastPath", "/workflows?id=wf-42");
    store.setFormData("audit-checklist-create-draft", { templateName: "Q4 Audit" });
    store.addWorkflowSubscription("wf-42");
    store.addWorkflowSubscription("wf-42"); // duplicate ignored

    const updated = useSessionStore.getState();
    expect(updated.navigationState.lastPath).toBe("/workflows?id=wf-42");
    expect(updated.getFormData<{ templateName: string }>("audit-checklist-create-draft")?.templateName).toBe(
      "Q4 Audit"
    );
    expect(updated.activeWorkflowSubscriptions).toEqual(["wf-42"]);

    updated.clearFormData("audit-checklist-create-draft");
    updated.removeWorkflowSubscription("wf-42");
    expect(useSessionStore.getState().getFormData("audit-checklist-create-draft")).toBeNull();
    expect(useSessionStore.getState().activeWorkflowSubscriptions).toEqual([]);
  });
});

describe("activity-buffer and activity-store", () => {
  beforeEach(() => {
    useActivityStore.getState().clearEvents();
    useActivityStore.getState().resetFilters();
  });

  it("caps buffer at 500 events newest-first and deduplicates event_id", () => {
    let buffer: AgentEvent[] = [];
    for (let i = 1; i <= 510; i++) {
      buffer = addEventToBuffer(buffer, makeEvent(`evt-${i}`));
    }
    expect(buffer).toHaveLength(MAX_BUFFER_SIZE);
    expect(buffer[0].event_id).toBe("evt-510");
    expect(buffer[buffer.length - 1].event_id).toBe("evt-11");

    // Duplicate event_id ignored
    const afterDup = addEventToBuffer(buffer, makeEvent("evt-510"));
    expect(afterDup).toBe(buffer);

    // Appending older events preserves uniqueness and cap
    const appended = appendOlderEventsToBuffer(
      [makeEvent("evt-2")],
      [makeEvent("evt-2"), makeEvent("evt-1")]
    );
    expect(appended.map((e) => e.event_id)).toEqual(["evt-2", "evt-1"]);
  });

  it("filters events by workflowId, agentRole, and eventType", () => {
    const events = [
      makeEvent("e1", { workflow_id: "wf-a", agent_role: "research", event_type: "agent_started" }),
      makeEvent("e2", { workflow_id: "wf-b", agent_role: "compliance", event_type: "tool_invoked" }),
      makeEvent("e3", { workflow_id: "wf-a", agent_role: "compliance", event_type: "agent_completed" }),
    ];

    expect(filterEvents(events, { workflowId: "wf-a" })).toHaveLength(2);
    expect(filterEvents(events, { agentRole: "compliance" })).toHaveLength(2);
    expect(
      filterEvents(events, {
        workflowId: "wf-a",
        agentRole: "compliance",
        eventType: "agent_completed",
      }).map((e) => e.event_id)
    ).toEqual(["e3"]);
  });
});
