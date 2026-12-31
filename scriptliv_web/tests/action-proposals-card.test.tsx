import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { detectMismatch, eligibleOpenItems } from "../components/action-proposals-card";
import type { ActionItemsArtifact, ActionProposal } from "../lib/types";

const ROOT = join(__dirname, "..");
const SRC = readFileSync(join(ROOT, "components/action-proposals-card.tsx"), "utf8");
const API_SRC = readFileSync(join(ROOT, "lib/api.ts"), "utf8");

const apiCalls = vi.hoisted(() => ({ list: [] as string[] }));
vi.mock("@/lib/api", async (orig) => {
  const real = await orig<typeof import("../lib/api")>();
  return {
    ...real,
    api: {
      ...real.api,
      getActionItems: (...a: unknown[]) => { apiCalls.list.push(`getActionItems(${JSON.stringify(a)})`); return new Promise(() => {}); },
      createActionProposal: (...a: unknown[]) => { apiCalls.list.push(`createActionProposal(${JSON.stringify(a)})`); return new Promise(() => {}); },
    },
  };
});

const ARTIFACT: ActionItemsArtifact = {
  artifact_id: "a1", session_id: "s1", type: "action_items", version: 1, status: "completed",
  content: {
    action_items: [
      { task: "Open item", owner: null, due_date: null, status: "open", evidence: [], supported: false },
      { task: "Done item", owner: null, due_date: null, status: "done", evidence: [], supported: false },
      { task: "Cancelled item", owner: null, due_date: null, status: "cancelled", evidence: [], supported: false },
      { task: "Another open item", owner: "Alice", due_date: "2027-01-01", status: "open", evidence: [{ seq: 2, text: "x", created_at: 1 }], supported: true },
    ],
    uncertainties: [],
  },
  generated_content: null, corrected: false, corrected_at: null, generation: null, error: null, created_at: 1, updated_at: 1,
};

const PROPOSAL: ActionProposal = {
  _id: "p1", session_id: "s1", artifact_id: "a1", artifact_version: 1, action_item_index: 0,
  evidence_seqs: [2], connector_id: "c1", destination: "Jira project ENG", operation: "create_issue",
  payload: { fields: { project: { key: "ENG" }, issuetype: { name: "Task" }, summary: "Open item" } },
  suggested_owner: null, requesting_user_id: "u1", approving_user_id: null, approved_at: null,
  status: "pending_approval", external_provider_reference: null, idempotency_key: "idem-1",
  result_detail: null, created_at: 1, updated_at: 1,
};

describe("eligibleOpenItems (pure)", () => {
  it("includes only status=open items, preserving the real array index", () => {
    const result = eligibleOpenItems(ARTIFACT);
    expect(result.map((r) => r.index)).toEqual([0, 3]);
    expect(result.map((r) => r.item.task)).toEqual(["Open item", "Another open item"]);
  });

  it("is empty for a null artifact (no action_items generated yet)", () => {
    expect(eligibleOpenItems(null)).toEqual([]);
  });

  it("is empty when every item is done/cancelled", () => {
    const allDone: ActionItemsArtifact = { ...ARTIFACT, content: { action_items: [ARTIFACT.content!.action_items[1]], uncertainties: [] } };
    expect(eligibleOpenItems(allDone)).toEqual([]);
  });
});

describe("detectMismatch (pure, first-write-wins communication)", () => {
  it("returns null when the persisted target matches what was requested", () => {
    expect(detectMismatch(PROPOSAL, "ENG", "Task")).toBeNull();
  });

  it("returns the requested values when the persisted target differs -- the original was kept", () => {
    const mm = detectMismatch(PROPOSAL, "OPS", "Bug");
    expect(mm).toEqual({ requestedProject: "OPS", requestedIssueType: "Bug" });
  });

  it("detects a mismatch on issue type alone", () => {
    expect(detectMismatch(PROPOSAL, "ENG", "Bug")).toEqual({ requestedProject: "ENG", requestedIssueType: "Bug" });
  });
});

describe("ActionProposalsCard rendering", () => {
  afterEach(() => { apiCalls.list.length = 0; });

  it("initial static render shows the card shell and triggers no API call (data-fetch effects only run post-mount, never during SSR)", async () => {
    const { ActionProposalsCard } = await import("../components/action-proposals-card");
    const html = renderToStaticMarkup(createElement(ActionProposalsCard, { token: "tok", sessionId: "s1" }));
    expect(html).toContain("Jira draft proposals");
    expect(apiCalls.list).toEqual([]);
  });
});

describe("safety: no approval/execution surface anywhere in this component", () => {
  it("shows the permanent DRAFT banner and the pending_approval status, never anything else", () => {
    expect(SRC).toMatch(/DRAFT -- NOT SENT TO JIRA/);
    expect(SRC).toMatch(/proposal\.status/);
    for (const forbidden of ["approved", "executing", "succeeded", "rejected"]) {
      expect(SRC.toLowerCase()).not.toContain(forbidden);
    }
  });

  it("contains no approve/execute/send/create-issue/update-issue/delete-issue control or call", () => {
    for (const forbidden of [/>\s*Approve/i, />\s*Execute/i, />\s*Send to Jira/i, /createJiraIssue/, /updateJiraIssue/, /deleteJiraIssue/, /api\.approve/i, /api\.execute/i]) {
      expect(SRC).not.toMatch(forbidden);
    }
  });

  it("the suggested owner is explicitly labeled as not a resolved Jira assignee", () => {
    expect(SRC).toMatch(/not a resolved Jira assignee/);
  });

  it("explains first-write-wins idempotency to the user", () => {
    expect(SRC).toMatch(/does not\s+replace what was already persisted/);
    expect(SRC).toMatch(/Original target kept/);
  });

  it("never mutates a persisted proposal's payload from the UI -- no PUT/PATCH on proposals in the client", () => {
    expect(API_SRC).not.toMatch(/action-proposals[^`]*method:\s*"(PUT|PATCH|DELETE)"/);
  });

  it("the API client itself has no approval/execution/write endpoint for proposals", () => {
    for (const forbidden of ["approveActionProposal", "executeActionProposal", "updateActionProposal", "deleteActionProposal"]) {
      expect(API_SRC).not.toContain(forbidden);
    }
  });
});
