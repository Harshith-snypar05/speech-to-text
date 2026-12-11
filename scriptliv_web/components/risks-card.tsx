"use client";
import { useEffect, useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { FeedbackControl } from "@/components/feedback-control";
import { VersionCompare } from "@/components/version-compare";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { RiskItem, RiskItemInput, RisksContent, RisksContentInput, RisksArtifact, RisksVersionItem } from "@/lib/types";

const taCls = "mt-1 w-full resize-y rounded-xl border border-line bg-bg/70 p-3 text-sm text-ink outline-none transition-colors focus:border-violet focus:ring-2 focus:ring-[var(--ring)]";

function toInput(c: RisksContent): RisksContentInput {
  return {
    risks: c.risks.map((r) => ({ issue: r.issue, kind: r.kind, impact: r.impact, mitigation: r.mitigation, owner: r.owner, status: r.status, evidence_seqs: r.evidence.map((e) => e.seq) })),
    uncertainties: c.uncertainties,
  };
}

function EvidenceChips({ evidence }: { evidence: RiskItem["evidence"] }) {
  if (!evidence.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {evidence.map((e) => (
        <span key={e.seq} title={fmtTime(e.created_at)} className="rounded-full bg-surface-alt px-2 py-0.5 text-[11px] text-ink-2">line {e.seq + 1}</span>
      ))}
    </div>
  );
}

const KIND_LABEL: Record<RiskItem["kind"], string> = { risk: "Risk", blocker: "Blocker" };
const KIND_CLS: Record<RiskItem["kind"], string> = { risk: "bg-surface-alt text-ink-2", blocker: "bg-error/10 text-error" };
const STATUS_LABEL: Record<RiskItem["status"], string> = { open: "Open", resolved: "Resolved" };
const STATUS_CLS: Record<RiskItem["status"], string> = { open: "bg-surface-alt text-ink-2", resolved: "bg-violet/10 text-violet" };

function RiskItemView({ item }: { item: RiskItem }) {
  return (
    <div>
      <p className="text-[15px] leading-relaxed">{item.issue}</p>
      {item.impact && <p className="mt-0.5 text-sm text-ink-2">Impact: {item.impact}{!item.impact_supported && " (unconfirmed)"}</p>}
      {item.mitigation && <p className="mt-0.5 text-sm text-ink-2">Mitigation: {item.mitigation}{!item.mitigation_supported && " (unconfirmed)"}</p>}
      <div className="mt-1 flex flex-wrap gap-1 text-[11px]">
        <span className={`rounded-full px-2 py-0.5 ${KIND_CLS[item.kind]}`}>{KIND_LABEL[item.kind]}</span>
        <span className={`rounded-full px-2 py-0.5 ${item.owner ? "bg-violet/10 text-violet" : "bg-surface-alt text-ink-3 italic"}`}>
          {item.owner ?? "No owner stated"}
        </span>
        <span className={`rounded-full px-2 py-0.5 ${STATUS_CLS[item.status]}`}>{STATUS_LABEL[item.status]}</span>
      </div>
      {!item.supported && item.issue && <p className="mt-0.5 text-xs text-warning">Unsupported: no transcript line could be matched to this risk/blocker.</p>}
      <EvidenceChips evidence={item.evidence} />
    </div>
  );
}

/** Risks and Blockers section of the transcript detail page (Phase 2, Milestone 5). A separate artifact from
 *  the Decision Register and Action Items: concerns actually raised in the transcript, never ones merely
 *  inferred as possible. `owner` follows the same never-guess discipline as DecisionItem/ActionItem; `impact`
 *  and `mitigation` are free text kept regardless, but flagged unconfirmed when they could not be grounded in
 *  the item's own cited evidence. Generate/retrieve/edit/regenerate are each a single API call, same shape as
 *  DecisionsCard/ActionItemsCard. */
export function RisksCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [artifact, setArtifact] = useState<RisksArtifact | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<RisksContentInput | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [versions, setVersions] = useState<RisksVersionItem[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.getRisks(token, sessionId)
      .then((r) => { if (!cancelled) setArtifact(r); })
      .catch((e) => { if (!cancelled && !(e instanceof ApiError && e.status === 404)) setErr(e instanceof ApiError ? e.message : "Could not load risks and blockers."); })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  async function run(fn: () => Promise<RisksArtifact>) {
    setBusy(true); setErr(null);
    try { setArtifact(await fn()); return true; } catch (e) { setErr(e instanceof ApiError ? e.message : "That did not work. Try again."); return false; }
    finally { setBusy(false); }
  }
  const generate = () => run(() => api.generateRisks(token, sessionId));
  const regenerate = () => run(() => api.regenerateRisks(token, sessionId));
  const startEdit = () => { if (artifact?.content) { setDraft(toInput(artifact.content)); setEditing(true); } };
  const save = async () => { if (draft && artifact && (await run(() => api.correctRisks(token, sessionId, artifact.version, draft)))) setEditing(false); };
  const loadHistory = () => { setShowHistory(true); setVersions(null); api.risksVersions(token, sessionId).then(setVersions).catch(() => setVersions([])); };

  function setItem(i: number, patch: Partial<RiskItemInput>) {
    if (!draft) return;
    setDraft({ ...draft, risks: draft.risks.map((r, j) => (j === i ? { ...r, ...patch } : r)) });
  }

  if (!loaded) return null;   // nothing to show while the first load is in flight; no placeholder flash

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Risks and Blockers</h2>
        {artifact && (
          <div className="flex items-center gap-2 text-xs text-ink-2">
            <span>Version {artifact.version}{artifact.corrected ? " · edited" : ""}</span>
            <button className="underline" onClick={loadHistory}>History</button>
          </div>
        )}
      </div>

      {err && <Notice tone="error" title={err} />}

      {!artifact && (
        <>
          <p className="text-sm text-ink-2">Extract the risks and blockers actually raised in this transcript, with owner only when explicitly stated.</p>
          <Button onClick={generate} disabled={busy}>{busy ? <Spinner /> : "Generate risks and blockers"}</Button>
        </>
      )}

      {artifact?.status === "failed" && (
        <>
          <Notice tone="warning" title="Generation failed">{artifact.error || "Something went wrong. Try again."}</Notice>
          <Button onClick={regenerate} disabled={busy}>{busy ? <Spinner /> : "Try again"}</Button>
        </>
      )}

      {artifact?.status === "completed" && artifact.content && !editing && (
        <div className="space-y-3">
          {artifact.content.risks.length === 0 && (
            <p className="text-sm italic text-ink-3">No risks or blockers were identified in this transcript.</p>
          )}
          {artifact.content.risks.length > 0 && (
            <ul className="space-y-3">{artifact.content.risks.map((r, i) => <li key={i}><RiskItemView item={r} /></li>)}</ul>
          )}
          {artifact.content.uncertainties.length > 0 && (
            <div>
              <h3 className="text-sm font-semibold">Uncertain / unresolved</h3>
              <ul className="mt-1 list-disc pl-5 text-sm text-ink-2">{artifact.content.uncertainties.map((u, i) => <li key={i}>{u}</li>)}</ul>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" onClick={startEdit}>Edit</Button>
              <Button variant="outline" size="sm" onClick={regenerate} disabled={busy}>{busy ? "Regenerating..." : "Regenerate"}</Button>
            </div>
            <FeedbackControl token={token} sessionId={sessionId} artifactType="risks_blockers" version={artifact.version} />
          </div>
        </div>
      )}

      {editing && draft && (
        <div className="space-y-3">
          {draft.risks.map((r, i) => (
            <div key={i} className="space-y-1 border-b border-line pb-2">
              <textarea value={r.issue} rows={1} className={taCls} onChange={(e) => setItem(i, { issue: e.target.value })} />
              <label className="block text-xs text-ink-2">Impact
                <textarea value={r.impact} rows={1} className={taCls} onChange={(e) => setItem(i, { impact: e.target.value })} />
              </label>
              <label className="block text-xs text-ink-2">Mitigation
                <textarea value={r.mitigation} rows={1} className={taCls} onChange={(e) => setItem(i, { mitigation: e.target.value })} />
              </label>
              <div className="flex gap-2">
                <label className="block flex-1 text-xs text-ink-2">Owner
                  <input value={r.owner ?? ""} className={taCls} placeholder="No owner stated"
                    onChange={(e) => setItem(i, { owner: e.target.value || null })} />
                </label>
                <label className="block text-xs text-ink-2">Kind
                  <select value={r.kind} className={taCls} onChange={(e) => setItem(i, { kind: e.target.value as RiskItemInput["kind"] })}>
                    <option value="risk">Risk</option>
                    <option value="blocker">Blocker</option>
                  </select>
                </label>
                <label className="block text-xs text-ink-2">Status
                  <select value={r.status} className={taCls} onChange={(e) => setItem(i, { status: e.target.value as RiskItemInput["status"] })}>
                    <option value="open">Open</option>
                    <option value="resolved">Resolved</option>
                  </select>
                </label>
              </div>
            </div>
          ))}
          <label className="block text-sm font-medium">Uncertain / unresolved (one per line)
            <textarea value={draft.uncertainties.join("\n")} onChange={(e) => setDraft({ ...draft, uncertainties: e.target.value.split("\n") })} rows={3} className={taCls} />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={save} disabled={busy}>{busy ? "Saving..." : "Save changes"}</Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={busy}>Cancel</Button>
          </div>
        </div>
      )}

      {showHistory && (
        <div className="border-t border-line pt-3 text-sm">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold">Version history</h3>
            <button className="text-xs text-ink-2 underline" onClick={() => setShowHistory(false)}>Close</button>
          </div>
          {!versions ? <Spinner /> : (
            <>
              <ul className="mt-2 space-y-1 text-ink-2">
                {versions.map((v) => <li key={v.version}>v{v.version} · {v.status}{v.corrected ? " · edited" : ""} · {fmtTime(v.created_at)}</li>)}
              </ul>
              <VersionCompare versions={versions} onCompare={(a, b) => api.compareRisksVersions(token, sessionId, a, b)} />
            </>
          )}
        </div>
      )}
    </Card>
  );
}
