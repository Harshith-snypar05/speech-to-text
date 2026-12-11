import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { RisksContentInput, RisksArtifact } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const ARTIFACT: RisksArtifact = {
  artifact_id: "a1", session_id: "s1", type: "risks_blockers", version: 1, status: "completed",
  content: {
    risks: [{ issue: "Blocked on API keys.", kind: "blocker", impact: "", impact_supported: true,
               mitigation: "", mitigation_supported: true, owner: null, status: "open",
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

describe("risks API client calls", () => {
  it("generateRisks POSTs to the risks endpoint", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.generateRisks("tok", "s1");
    expect(r.version).toBe(1);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/risks");
    expect(opts?.method).toBe("POST");
    expect((opts?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  it("getRisks is a plain GET", async () => {
    const f = stubFetch(ARTIFACT);
    await api.getRisks("tok", "s1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/risks");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("correctRisks PUTs the content wrapped in {version, content}, targeting an explicit version", async () => {
    const f = stubFetch({ ...ARTIFACT, corrected: true });
    const content: RisksContentInput = { risks: [{ issue: "edited", kind: "risk", impact: "", mitigation: "", owner: "Dana", status: "open", evidence_seqs: [0] }], uncertainties: [] };
    const r = await api.correctRisks("tok", "s1", 1, content);
    expect(r.corrected).toBe(true);
    const [, opts] = f.mock.calls[0];
    expect(opts?.method).toBe("PUT");
    expect(JSON.parse(opts?.body as string)).toEqual({ version: 1, content });
  });

  it("regenerateRisks POSTs to the regenerate sub-path", async () => {
    const f = stubFetch({ ...ARTIFACT, version: 2 });
    const r = await api.regenerateRisks("tok", "s1");
    expect(r.version).toBe(2);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/risks/regenerate");
    expect(opts?.method).toBe("POST");
  });

  it("risksVersions unwraps the {versions} envelope", async () => {
    stubFetch({ versions: [{ version: 1, status: "completed", corrected: false, generation: null, created_at: 1 }] });
    const versions = await api.risksVersions("tok", "s1");
    expect(versions).toHaveLength(1);
    expect(versions[0].version).toBe(1);
  });

  it("risksVersionDetail GETs the specific version sub-path", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.risksVersionDetail("tok", "s1", 2);
    expect(r.version).toBe(1); // (stub body is ARTIFACT; only checking the request shape here)
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/risks/versions/2");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("a 404 (no risks yet) surfaces as an ApiError, not a thrown parse error", async () => {
    stubFetch({ error: { code: "not_found", message: "No risks/blockers have been generated for this session yet." } }, 404);
    await expect(api.getRisks("tok", "s1")).rejects.toMatchObject({ status: 404, code: "not_found" });
  });
});
