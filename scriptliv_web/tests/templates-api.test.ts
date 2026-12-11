import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { TemplateContentInput, TemplateArtifact } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const ARTIFACT: TemplateArtifact = {
  artifact_id: "a1", session_id: "s1", type: "meeting_template:sales_call", version: 1, status: "completed",
  content: {
    template_name: "sales_call", field_kinds: { pain_points: "claims", next_steps: "commitments" },
    fields: {
      pain_points: [{ text: "Pricing is too high.", evidence: [{ seq: 0, text: "hi", created_at: 1 }], supported: true }],
      next_steps: [{ text: "Send pricing doc.", evidence: [], supported: false, owner: null, date: null }],
    },
    uncertainties: [],
  },
  generated_content: null, corrected: false, corrected_at: null, generation: null, error: null, created_at: 1, updated_at: 1,
};

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("templates API client calls", () => {
  it("listTemplates unwraps the {templates} envelope", async () => {
    stubFetch({ templates: ["sales_call", "interview"] });
    const names = await api.listTemplates("tok", "s1");
    expect(names).toEqual(["sales_call", "interview"]);
  });

  it("generateTemplate POSTs to the template's own sub-path", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.generateTemplate("tok", "s1", "sales_call");
    expect(r.version).toBe(1);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/templates/sales_call");
    expect(opts?.method).toBe("POST");
    expect((opts?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
  });

  it("getTemplate is a plain GET", async () => {
    const f = stubFetch(ARTIFACT);
    await api.getTemplate("tok", "s1", "sales_call");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/templates/sales_call");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("correctTemplate PUTs the content wrapped in {version, content}, targeting an explicit version", async () => {
    const f = stubFetch({ ...ARTIFACT, corrected: true });
    const content: TemplateContentInput = {
      fields: { pain_points: [{ text: "edited", owner: null, date: null, evidence_seqs: [0] }] },
      uncertainties: [],
    };
    const r = await api.correctTemplate("tok", "s1", "sales_call", 1, content);
    expect(r.corrected).toBe(true);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/templates/sales_call");
    expect(opts?.method).toBe("PUT");
    expect(JSON.parse(opts?.body as string)).toEqual({ version: 1, content });
  });

  it("regenerateTemplate POSTs to the regenerate sub-path", async () => {
    const f = stubFetch({ ...ARTIFACT, version: 2 });
    const r = await api.regenerateTemplate("tok", "s1", "sales_call");
    expect(r.version).toBe(2);
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/templates/sales_call/regenerate");
    expect(opts?.method).toBe("POST");
  });

  it("templateVersions unwraps the {versions} envelope", async () => {
    stubFetch({ versions: [{ version: 1, status: "completed", corrected: false, generation: null, created_at: 1 }] });
    const versions = await api.templateVersions("tok", "s1", "sales_call");
    expect(versions).toHaveLength(1);
    expect(versions[0].version).toBe(1);
  });

  it("templateVersionDetail GETs the specific version sub-path", async () => {
    const f = stubFetch(ARTIFACT);
    const r = await api.templateVersionDetail("tok", "s1", "sales_call", 2);
    expect(r.version).toBe(1); // (stub body is ARTIFACT; only checking the request shape here)
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/templates/sales_call/versions/2");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("a 404 (no template yet) surfaces as an ApiError, not a thrown parse error", async () => {
    stubFetch({ error: { code: "not_found", message: "No sales_call template has been generated for this session yet." } }, 404);
    await expect(api.getTemplate("tok", "s1", "sales_call")).rejects.toMatchObject({ status: 404, code: "not_found" });
  });

  it("a 400 (unknown template) surfaces as an ApiError", async () => {
    stubFetch({ error: { code: "unknown_template", message: "Unknown template 'bogus'." } }, 400);
    await expect(api.generateTemplate("tok", "s1", "bogus")).rejects.toMatchObject({ status: 400, code: "unknown_template" });
  });
});
