import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { DecisionRegisterContentInput, DecisionsArtifact } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const ARTIFACT: DecisionsArtifact = {
  artifact_id: "a1", session_id: "s1", type: "decision_register", version: 1, status: "completed",
  content: { decisions: [{ text: "Ship Friday.", rationale: "", owner: null, date: null, evidence: [{ seq: 0, text: "hi", created_at: 1 }], supported: true }], uncertainties: [] },
  generated_content: null, corrected: false, corrected_at: null, generation: null, error: null, created_at: 1, updated_at: 1,
};

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("decisions API client calls", () => {
  it("generateDecisions POSTs to the decisions endpoint", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.generateDecisions("tok", "s1");
    expect(r.version).toBe(1);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/decisions");
    expect(opts?.method).toBe("POST");
    expect((opts?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  it("getDecisions is a plain GET", async () => {
    const f = stubFetch(ARTIFACT);
    await api.getDecisions("tok", "s1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/decisions");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("correctDecisions PUTs the content wrapped in {version, content}, targeting an explicit version", async () => {
    const f = stubFetch({ ...ARTIFACT, corrected: true });
    const content: DecisionRegisterContentInput = { decisions: [{ text: "edited", rationale: "", owner: "Ravi", date: null, evidence_seqs: [0] }], uncertainties: [] };
    const r = await api.correctDecisions("tok", "s1", 1, content);
    expect(r.corrected).toBe(true);
    const [, opts] = f.mock.calls[0];
    expect(opts?.method).toBe("PUT");
    expect(JSON.parse(opts?.body as string)).toEqual({ version: 1, content });
  });

  it("regenerateDecisions POSTs to the regenerate sub-path", async () => {
    const f = stubFetch({ ...ARTIFACT, version: 2 });
    const r = await api.regenerateDecisions("tok", "s1");
    expect(r.version).toBe(2);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/decisions/regenerate");
    expect(opts?.method).toBe("POST");
  });

  it("decisionsVersions unwraps the {versions} envelope", async () => {
    stubFetch({ versions: [{ version: 1, status: "completed", corrected: false, generation: null, created_at: 1 }] });
    const versions = await api.decisionsVersions("tok", "s1");
    expect(versions).toHaveLength(1);
    expect(versions[0].version).toBe(1);
  });

  it("decisionsVersionDetail GETs the specific version sub-path", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.decisionsVersionDetail("tok", "s1", 2);
    expect(r.version).toBe(1); // (stub body is ARTIFACT; only checking the request shape here)
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/decisions/versions/2");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("a 404 (no decisions yet) surfaces as an ApiError, not a thrown parse error", async () => {
    stubFetch({ error: { code: "not_found", message: "No decision register has been generated for this session yet." } }, 404);
    await expect(api.getDecisions("tok", "s1")).rejects.toMatchObject({ status: 404, code: "not_found" });
  });
});
