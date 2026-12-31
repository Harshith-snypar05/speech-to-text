import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { ActionProposal } from "../lib/types";

afterEach(() => vi.unstubAllGlobals());

const PROPOSAL: ActionProposal = {
  _id: "p1", session_id: "s1", artifact_id: "a1", artifact_version: 1, action_item_index: 0,
  evidence_seqs: [3, 4], connector_id: "c1", destination: "Jira project ENG", operation: "create_issue",
  payload: { fields: { project: { key: "ENG" }, issuetype: { name: "Task" }, summary: "Ship it", description: "..." } },
  suggested_owner: "Alice", requesting_user_id: "u1", approving_user_id: null, approved_at: null,
  status: "pending_approval", external_provider_reference: null, idempotency_key: "idem-1",
  result_detail: null, created_at: 1, updated_at: 1,
};

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string, _opts?: RequestInit) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("action proposal API client", () => {
  it("createActionProposal POSTs the full body to the session's action-proposals sub-path", async () => {
    const f = stubFetch(PROPOSAL);
    const r = await api.createActionProposal("tok", "s1", {
      connector_id: "c1", artifact_version: 1, action_item_index: 0, project_key: "ENG", issue_type: "Task",
    });
    expect(r.status).toBe("pending_approval");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/sessions/s1/action-proposals");
    expect(opts?.method).toBe("POST");
    expect(JSON.parse(opts?.body as string)).toEqual({ connector_id: "c1", artifact_version: 1, action_item_index: 0, project_key: "ENG", issue_type: "Task" });
  });

  it("getActionProposal is a plain GET to the top-level action-proposals resource", async () => {
    const f = stubFetch(PROPOSAL);
    await api.getActionProposal("tok", "p1");
    const [url, opts] = f.mock.calls[0];
    expect(String(url)).toContain("/v1/action-proposals/p1");
    expect(opts?.method ?? "GET").toBe("GET");
  });

  it("a 422 (missing Jira configuration) surfaces as an ApiError", async () => {
    stubFetch({ error: { code: "missing_jira_configuration", message: "project_key and issue_type are both required." } }, 422);
    await expect(api.createActionProposal("tok", "s1", { connector_id: "c1", artifact_version: 1, action_item_index: 0, project_key: "", issue_type: "Task" }))
      .rejects.toMatchObject({ status: 422, code: "missing_jira_configuration" });
  });

  it("the client exposes no approve/execute/send/create-issue/update-issue/delete-issue call for proposals", () => {
    const keys = Object.keys(api);
    for (const forbidden of ["approveActionProposal", "executeActionProposal", "sendActionProposal",
      "createJiraIssue", "updateJiraIssue", "deleteJiraIssue", "rejectActionProposal"]) {
      expect(keys).not.toContain(forbidden);
    }
  });
});
