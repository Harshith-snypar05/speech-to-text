import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { OpenQuestionsContentInput, OpenQuestionsArtifact } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const ARTIFACT: OpenQuestionsArtifact = {
  artifact_id: "a1", session_id: "s1", type: "open_questions", version: 1, status: "completed",
  content: {
    open_questions: [{ question: "Do we need legal sign-off?", kind: "question", context: "", context_supported: true,
               related_to: "", related_to_supported: true, responsible: null,
               follow_up: "", follow_up_supported: true, resolution_status: "open", answer: "", answer_supported: true,
               evidence: [{ seq: 0, text: "hi", created_at: 1 }], supported: true }],
    uncertainties: [],
  },
  generated_content: null, corrected: false, corrected_at: null, generation: null, error: null, created_at: 1, updated_at: 1,
};

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("open questions API client calls", () => {
  it("generateOpenQuestions POSTs to the open-questions endpoint", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.generateOpenQuestions("tok", "s1");
    expect(r.version).toBe(1);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/open-questions");
    expect(opts?.method).toBe("POST");
    expect((opts?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  it("getOpenQuestions is a plain GET", async () => {
    const f = stubFetch(ARTIFACT);
    await api.getOpenQuestions("tok", "s1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/open-questions");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("correctOpenQuestions PUTs the content wrapped in {version, content}, targeting an explicit version", async () => {
    const f = stubFetch({ ...ARTIFACT, corrected: true });
    const content: OpenQuestionsContentInput = { open_questions: [{ question: "edited", kind: "question", context: "", related_to: "", responsible: "Dana", follow_up: "", resolution_status: "open", answer: "", evidence_seqs: [0] }], uncertainties: [] };
    const r = await api.correctOpenQuestions("tok", "s1", 1, content);
    expect(r.corrected).toBe(true);
    const [, opts] = f.mock.calls[0];
    expect(opts?.method).toBe("PUT");
    expect(JSON.parse(opts?.body as string)).toEqual({ version: 1, content });
  });

  it("regenerateOpenQuestions POSTs to the regenerate sub-path", async () => {
    const f = stubFetch({ ...ARTIFACT, version: 2 });
    const r = await api.regenerateOpenQuestions("tok", "s1");
    expect(r.version).toBe(2);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/open-questions/regenerate");
    expect(opts?.method).toBe("POST");
  });

  it("openQuestionsVersions unwraps the {versions} envelope", async () => {
    stubFetch({ versions: [{ version: 1, status: "completed", corrected: false, generation: null, created_at: 1 }] });
    const versions = await api.openQuestionsVersions("tok", "s1");
    expect(versions).toHaveLength(1);
    expect(versions[0].version).toBe(1);
  });

  it("openQuestionsVersionDetail GETs the specific version sub-path", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.openQuestionsVersionDetail("tok", "s1", 2);
    expect(r.version).toBe(1); // (stub body is ARTIFACT; only checking the request shape here)
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/open-questions/versions/2");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("a 404 (no open questions yet) surfaces as an ApiError, not a thrown parse error", async () => {
    stubFetch({ error: { code: "not_found", message: "No open questions have been generated for this session yet." } }, 404);
    await expect(api.getOpenQuestions("tok", "s1")).rejects.toMatchObject({ status: 404, code: "not_found" });
  });
});
