import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { MeetingPreparation } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const PREP: MeetingPreparation = {
  session_id: "s1", title: "Standup", started_at: 1, ended_at: 2,
  calendar_context: { status: "none" },
  previous_meeting_context: { available: false, reason: "no reliable signal" },
  artifacts: { executive_summary: { type: "executive_summary", available: false } },
};

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("meeting preparation API client", () => {
  it("getMeetingPreparation is a plain authenticated GET to the preparation sub-path", async () => {
    const f = stubFetch(PREP);
    const r = await api.getMeetingPreparation("tok", "s1");
    expect(r.session_id).toBe("s1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/preparation");
    expect(opts?.method ?? "GET").toBe("GET");
    expect((opts?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  it("a 404 surfaces as an ApiError, not a thrown parse error", async () => {
    stubFetch({ error: { code: "not_found", message: "Session not found." } }, 404);
    await expect(api.getMeetingPreparation("tok", "s1")).rejects.toMatchObject({ status: 404 });
  });

  it("a 401 surfaces as an ApiError with that status", async () => {
    stubFetch({ error: { code: "unauthorized", message: "Sign in required." } }, 401);
    await expect(api.getMeetingPreparation("tok", "s1")).rejects.toMatchObject({ status: 401 });
  });
});
