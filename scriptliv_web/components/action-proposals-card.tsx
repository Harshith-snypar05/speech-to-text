"use client";
import { useEffect, useState } from "react";
import { Badge, Button, Card, Field, Notice, Spinner, inputCls } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { ActionItem, ActionItemsArtifact, ActionProposal } from "@/lib/types";

/** Pure, render-independent: which open action items (with their stable array index -- the same index the
 *  backend uses as `action_item_index`) are eligible for a draft. Exported for direct unit testing, same
 *  pattern this project already uses for `lib/admin-access.ts`. */
export function eligibleOpenItems(artifact: ActionItemsArtifact | null): { item: ActionItem; index: number }[] {
  return (artifact?.content?.action_items ?? []).map((item, index) => ({ item, index })).filter((x) => x.item.status === "open");
}

/** Pure: did the just-persisted proposal's target differ from what the caller just requested? First-write-wins
 *  (Workstream D) means a repeat generation call never changes an existing proposal's payload -- this detects
 *  that divergence so the UI can say so accurately instead of silently showing a payload that looks like it
 *  matches the form. */
export function detectMismatch(proposal: ActionProposal, requestedProjectKey: string, requestedIssueType: string): { requestedProject: string; requestedIssueType: string } | null {
  const persistedProjectKey = (proposal.payload.fields.project as { key?: string } | undefined)?.key ?? "";
  const persistedIssueType = (proposal.payload.fields.issuetype as { name?: string } | undefined)?.name ?? "";
  if (persistedProjectKey === requestedProjectKey && persistedIssueType === requestedIssueType) return null;
  return { requestedProject: requestedProjectKey, requestedIssueType: requestedIssueType };
}

/** P3.3 Workstream E -- preview-only UI for Workstream D's ActionProposal drafts. There is no approve,
 *  execute, send, create-issue, update-issue, or delete-issue control anywhere in this file, and no call to
 *  any such endpoint -- the only two calls made are `createActionProposal` (POST, idempotent, always
 *  returns a `pending_approval` document) and `getActionProposal` (GET, read-only). Every rendered proposal
 *  carries a permanent "DRAFT -- NOT SENT TO JIRA" label; nothing in this component ever hides it. */
export function ActionProposalsCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [artifact, setArtifact] = useState<ActionItemsArtifact | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loadErr, setLoadErr] = useState<string | null>(null);

  const [connectorId, setConnectorId] = useState("");
  const [projectKey, setProjectKey] = useState("");
  const [issueType, setIssueType] = useState("");

  const [proposals, setProposals] = useState<Record<number, ActionProposal>>({});
  const [mismatch, setMismatch] = useState<Record<number, { requestedProject: string; requestedIssueType: string }>>({});
  const [busyIndex, setBusyIndex] = useState<number | null>(null);
  const [itemErr, setItemErr] = useState<Record<number, string>>({});

  useEffect(() => {
    let cancelled = false;
    api.getActionItems(token, sessionId)
      .then((r) => { if (!cancelled) setArtifact(r); })
      .catch((e) => {
        if (cancelled) return;
        if (!(e instanceof ApiError && e.status === 404)) setLoadErr(e instanceof ApiError ? e.message : "Could not load action items.");
      })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  async function generate(index: number) {
    if (!artifact || !connectorId.trim() || !projectKey.trim() || !issueType.trim()) return;
    setBusyIndex(index);
    setItemErr((p) => ({ ...p, [index]: "" }));
    try {
      const doc = await api.createActionProposal(token, sessionId, {
        connector_id: connectorId.trim(), artifact_version: artifact.version, action_item_index: index,
        project_key: projectKey.trim(), issue_type: issueType.trim(),
      });
      const mm = detectMismatch(doc, projectKey.trim(), issueType.trim());
      if (mm) setMismatch((p) => ({ ...p, [index]: mm }));
      else setMismatch((p) => { const n = { ...p }; delete n[index]; return n; });
      setProposals((p) => ({ ...p, [index]: doc }));
    } catch (e) {
      setItemErr((p) => ({ ...p, [index]: e instanceof ApiError ? e.message : "Could not generate a draft proposal." }));
    } finally {
      setBusyIndex(null);
    }
  }

  async function reload(index: number) {
    const existing = proposals[index];
    if (!existing) return;
    try {
      const doc = await api.getActionProposal(token, existing._id);
      setProposals((p) => ({ ...p, [index]: doc }));
    } catch (e) {
      setItemErr((p) => ({ ...p, [index]: e instanceof ApiError ? e.message : "Could not reload this proposal." }));
    }
  }

  if (!loaded) return (
    <Card className="space-y-3">
      <h2 className="font-semibold">Jira draft proposals</h2>
      <Spinner />
    </Card>
  );

  const openItems = eligibleOpenItems(artifact);

  return (
    <Card className="space-y-4">
      <div>
        <h2 className="font-semibold">Jira draft proposals</h2>
        <p className="mt-1 text-xs text-ink-2">
          Drafts a local Jira issue payload from an open action item. Nothing is ever sent to Jira from here --
          generating a draft creates no issue, and re-generating with a different project or issue type does not
          replace what was already persisted; the original is always shown.
        </p>
      </div>

      {loadErr && <Notice tone="error" title={loadErr} />}

      {!artifact && !loadErr && (
        <p className="text-sm italic text-ink-3">No action items have been generated for this session yet.</p>
      )}

      {artifact && openItems.length === 0 && (
        <p className="text-sm italic text-ink-3">No open action items are eligible for a draft proposal.</p>
      )}

      {artifact && openItems.length > 0 && (
        <>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <Field label="Connector ID"><input className={inputCls} value={connectorId} onChange={(e) => setConnectorId(e.target.value)} placeholder="connector id" /></Field>
            <Field label="Project key"><input className={inputCls} value={projectKey} onChange={(e) => setProjectKey(e.target.value)} placeholder="ENG" /></Field>
            <Field label="Issue type"><input className={inputCls} value={issueType} onChange={(e) => setIssueType(e.target.value)} placeholder="Task" /></Field>
          </div>

          <ul className="space-y-4">
            {openItems.map(({ item, index }) => {
              const proposal = proposals[index];
              const mm = mismatch[index];
              return (
                <li key={index} className="space-y-2 border-t border-line pt-3">
                  <p className="text-[15px] leading-relaxed">{item.task}</p>

                  {itemErr[index] && <Notice tone="error" title={itemErr[index]} />}

                  {!proposal && (
                    <Button size="sm" variant="outline" disabled={busyIndex === index || !connectorId.trim() || !projectKey.trim() || !issueType.trim()} onClick={() => generate(index)}>
                      {busyIndex === index ? "Generating..." : "Generate draft"}
                    </Button>
                  )}

                  {proposal && (
                    <div className="space-y-2 rounded-xl border border-warning/30 bg-warning/5 p-3">
                      <Badge tone="warning">DRAFT -- NOT SENT TO JIRA</Badge>
                      <p className="text-xs text-ink-2">Status: {proposal.status}</p>

                      {mm && (
                        <Notice tone="info" title="Original target kept">
                          You requested project &quot;{mm.requestedProject}&quot; / issue type &quot;{mm.requestedIssueType}&quot;, but a
                          draft for this exact action item already existed. The original persisted target below is shown --
                          it was not replaced.
                        </Notice>
                      )}

                      <div className="text-sm">
                        <p><span className="font-medium">Destination:</span> {proposal.destination}</p>
                        <p><span className="font-medium">Operation:</span> {proposal.operation}</p>
                        <p>
                          <span className="font-medium">Suggested owner:</span>{" "}
                          {proposal.suggested_owner ?? <span className="italic text-ink-3">none stated</span>}
                          <span className="ml-1 text-xs italic text-ink-3">(a suggestion only -- not a resolved Jira assignee)</span>
                        </p>
                        {!("duedate" in proposal.payload.fields) && <p className="text-xs italic text-ink-3">No due date -- omitted from the draft, not invented.</p>}
                      </div>

                      <div className="text-xs text-ink-2">
                        <p className="font-medium text-ink">Provenance</p>
                        <p>Artifact {proposal.artifact_id}, version {proposal.artifact_version}, action item #{proposal.action_item_index}</p>
                        <p>Evidence line(s): {proposal.evidence_seqs.length ? proposal.evidence_seqs.map((s) => s + 1).join(", ") : "none"}</p>
                      </div>

                      <details className="text-xs">
                        <summary className="cursor-pointer font-medium text-ink">Exact Jira payload (never sent)</summary>
                        <pre className="mt-1 overflow-x-auto rounded-lg bg-surface-alt p-2">{JSON.stringify(proposal.payload, null, 2)}</pre>
                      </details>

                      <Button size="sm" variant="ghost" onClick={() => reload(index)}>Reload</Button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </Card>
  );
}
