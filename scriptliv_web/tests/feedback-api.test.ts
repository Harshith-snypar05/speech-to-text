import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { FeedbackEntry, VersionCompareResult, DecisionRegisterContent } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const FEEDBACK: FeedbackEntry = {
  feedback_id: "f1", session_id: "s1", artifact_type: "decision_register", version: 1, turn_id: null,
  category: "useful", quote: "x", note: "y", created_at: 1,
};

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("evaluation feedback API client calls (Phase 2, Milestone 9)", () => {
  it("submitArtifactFeedback POSTs the feedback body as-is", async () => {
    const f = stubFetch(FEEDBACK);
    const r = await api.submitArtifactFeedback("tok", "s1", { artifact_type: "decision_register", version: 1, category: "useful" });
    expect(r.feedback_id).toBe("f1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/feedback");
    expect(opts?.method).toBe("POST");
    expect(JSON.parse(opts?.body as string)).toEqual({ artifact_type: "decision_register", version: 1, category: "useful" });
  });

  it("listArtifactFeedback unwraps the {feedback} envelope", async () => {
    stubFetch({ feedback: [FEEDBACK] });
    const items = await api.listArtifactFeedback("tok", "s1");
    expect(items).toHaveLength(1);
    expect(items[0].category).toBe("useful");
  });

  it("deleteArtifactFeedback DELETEs the specific feedback id", async () => {
    const f = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", f);
    await api.deleteArtifactFeedback("tok", "s1", "f1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/feedback/f1");
    expect(opts?.method).toBe("DELETE");
  });

  it("an unknown-artifact-type 400 surfaces as an ApiError, not a thrown parse error", async () => {
    stubFetch({ error: { code: "unknown_artifact_type", message: "Unknown artifact_type 'bogus'." } }, 400);
    await expect(api.submitArtifactFeedback("tok", "s1", { artifact_type: "bogus", category: "useful" }))
      .rejects.toMatchObject({ status: 400, code: "unknown_artifact_type" });
  });
});

describe("version-compare API client calls (Phase 2, Milestone 9)", () => {
  const SIDE = { artifact_id: "a1", session_id: "s1", type: "decision_register", version: 1, status: "completed" as const,
    content: null, generated_content: null, corrected: false, corrected_at: null, generation: null, created_at: 1 };
  const RESULT: VersionCompareResult<DecisionRegisterContent> = { artifact_id: "a1", session_id: "s1", type: "decision_register", a: SIDE, b: { ...SIDE, version: 2 } };

  it("compareDecisionsVersions GETs with a/b as query params", async () => {
    const f = stubFetch(RESULT);
    const r = await api.compareDecisionsVersions("tok", "s1", 1, 2);
    expect(r.a.version).toBe(1);
    expect(r.b.version).toBe(2);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/decisions/versions/compare?a=1&b=2");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("compareTemplateVersions includes the template name in its path", async () => {
    const f = stubFetch(RESULT);
    await api.compareTemplateVersions("tok", "s1", "sales_call", 1, 2);
    const [url] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/templates/sales_call/versions/compare?a=1&b=2");
  });

  it("a 404 (one version missing) surfaces as an ApiError", async () => {
    stubFetch({ error: { code: "version_not_found", message: "One or both decision register versions do not exist." } }, 404);
    await expect(api.compareDecisionsVersions("tok", "s1", 1, 99)).rejects.toMatchObject({ status: 404, code: "version_not_found" });
  });
});
