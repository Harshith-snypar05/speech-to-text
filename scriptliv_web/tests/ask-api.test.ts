import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { AskTurn } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const TURN: AskTurn = {
  turn_id: "t1", session_id: "s1", question: "Who owns the migration?", answer: "Sam does.", answered: true,
  evidence: [{ seq: 0, text: "Sam owns the migration.", created_at: 1 }], error: null, created_at: 1,
};

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("ask-this-meeting API client calls", () => {
  it("askQuestion POSTs the question to the ask endpoint", async () => {
    const f = stubFetch(TURN);
    const r = await api.askQuestion("tok", "s1", "Who owns the migration?");
    expect(r.answered).toBe(true);
    expect(r.answer).toBe("Sam does.");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/ask");
    expect(opts?.method).toBe("POST");
    expect((opts?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
    expect(JSON.parse(opts?.body as string)).toEqual({ question: "Who owns the migration?" });
  });

  it("askHistory unwraps the {turns} envelope", async () => {
    stubFetch({ turns: [TURN] });
    const turns = await api.askHistory("tok", "s1");
    expect(turns).toHaveLength(1);
    expect(turns[0].turn_id).toBe("t1");
  });

  it("askHistory is a plain GET", async () => {
    const f = stubFetch({ turns: [] });
    await api.askHistory("tok", "s1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/ask");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("a not-found-in-meeting answer surfaces answered:false, not an error", async () => {
    stubFetch({ ...TURN, answer: "", answered: false, evidence: [] });
    const r = await api.askQuestion("tok", "s1", "What is the budget?");
    expect(r.answered).toBe(false);
    expect(r.answer).toBe("");
  });

  it("a 409 (session still live) surfaces as an ApiError", async () => {
    stubFetch({ error: { code: "session_live", message: "This session is still recording." } }, 409);
    await expect(api.askQuestion("tok", "s1", "anything")).rejects.toMatchObject({ status: 409, code: "session_live" });
  });
});
