"use client";
import { useEffect, useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { FeedbackControl } from "@/components/feedback-control";
import { VersionCompare } from "@/components/version-compare";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { SummaryArtifact, SummaryClaim, SummaryContent, SummaryContentInput, SummaryVersionItem } from "@/lib/types";

const taCls = "mt-1 w-full resize-y rounded-xl border border-line bg-bg/70 p-3 text-sm text-ink outline-none transition-colors focus:border-violet focus:ring-2 focus:ring-[var(--ring)]";

function toInput(c: SummaryContent): SummaryContentInput {
  const claim = (x: SummaryClaim) => ({ text: x.text, evidence_seqs: x.evidence.map((e) => e.seq) });
  return { purpose: claim(c.purpose), outcome: claim(c.outcome), key_points: c.key_points.map(claim), conclusions: c.conclusions.map(claim), uncertainties: c.uncertainties };
}

function EvidenceChips({ evidence }: { evidence: SummaryClaim["evidence"] }) {
  if (!evidence.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {evidence.map((e) => (
        <span key={e.seq} title={fmtTime(e.created_at)} className="rounded-full bg-surface-alt px-2 py-0.5 text-[11px] text-ink-2">line {e.seq + 1}</span>
      ))}
    </div>
  );
}

function ClaimView({ label, claim }: { label?: string; claim: SummaryClaim }) {
  return (
    <div>
      {label && <h3 className="text-sm font-semibold">{label}</h3>}
      {claim.text
        ? <p className="mt-0.5 text-[15px] leading-relaxed">{claim.text}</p>
        : <p className="mt-0.5 text-sm italic text-ink-3">Not enough information in the transcript.</p>}
      {!claim.supported && claim.text && <p className="mt-0.5 text-xs text-warning">Unsupported: no transcript line could be matched to this claim.</p>}
      <EvidenceChips evidence={claim.evidence} />
    </div>
  );
}

/** Executive Summary section of the transcript detail page (Phase 2, Milestone 1). Generate/retrieve/edit/
 *  regenerate are each a single API call; every claim shown here carries the real transcript lines (evidence)
 *  it is grounded in, or is marked unsupported instead of being hidden. */
export function SummaryCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [artifact, setArtifact] = useState<SummaryArtifact | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<SummaryContentInput | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [versions, setVersions] = useState<SummaryVersionItem[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.getSummary(token, sessionId)
      .then((r) => { if (!cancelled) setArtifact(r); })
      .catch((e) => { if (!cancelled && !(e instanceof ApiError && e.status === 404)) setErr(e instanceof ApiError ? e.message : "Could not load the summary."); })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  async function run(fn: () => Promise<SummaryArtifact>) {
    setBusy(true); setErr(null);
    try { setArtifact(await fn()); return true; } catch (e) { setErr(e instanceof ApiError ? e.message : "That did not work. Try again."); return false; }
    finally { setBusy(false); }
  }
  const generate = () => run(() => api.generateSummary(token, sessionId));
  const regenerate = () => run(() => api.regenerateSummary(token, sessionId));
  const startEdit = () => { if (artifact?.content) { setDraft(toInput(artifact.content)); setEditing(true); } };
  const save = async () => { if (draft && artifact && (await run(() => api.correctSummary(token, sessionId, artifact.version, draft)))) setEditing(false); };
  const loadHistory = () => { setShowHistory(true); setVersions(null); api.summaryVersions(token, sessionId).then(setVersions).catch(() => setVersions([])); };

  if (!loaded) return null;   // nothing to show while the first load is in flight; no placeholder flash

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Executive Summary</h2>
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
          <p className="text-sm text-ink-2">Generate a purpose, outcome and key-points summary grounded in this transcript.</p>
          <Button onClick={generate} disabled={busy}>{busy ? <Spinner /> : "Generate summary"}</Button>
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
          <ClaimView label="Purpose" claim={artifact.content.purpose} />
          <ClaimView label="Outcome" claim={artifact.content.outcome} />
          {artifact.content.key_points.length > 0 && (
            <div>
              <h3 className="text-sm font-semibold">Key points</h3>
              <ul className="mt-1 space-y-2">{artifact.content.key_points.map((c, i) => <li key={i}><ClaimView claim={c} /></li>)}</ul>
            </div>
          )}
          {artifact.content.conclusions.length > 0 && (
            <div>
              <h3 className="text-sm font-semibold">Conclusions</h3>
              <ul className="mt-1 space-y-2">{artifact.content.conclusions.map((c, i) => <li key={i}><ClaimView claim={c} /></li>)}</ul>
            </div>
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
            <FeedbackControl token={token} sessionId={sessionId} artifactType="executive_summary" version={artifact.version} />
          </div>
        </div>
      )}

      {editing && draft && (
        <div className="space-y-3">
          <label className="block text-sm font-medium">Purpose
            <textarea value={draft.purpose.text} onChange={(e) => setDraft({ ...draft, purpose: { ...draft.purpose, text: e.target.value } })} rows={2} className={taCls} />
          </label>
          <label className="block text-sm font-medium">Outcome
            <textarea value={draft.outcome.text} onChange={(e) => setDraft({ ...draft, outcome: { ...draft.outcome, text: e.target.value } })} rows={2} className={taCls} />
          </label>
          {draft.key_points.length > 0 && (
            <div>
              <span className="block text-sm font-medium">Key points</span>
              {draft.key_points.map((kp, i) => (
                <textarea key={i} value={kp.text} rows={1} className={taCls}
                  onChange={(e) => setDraft({ ...draft, key_points: draft.key_points.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} />
              ))}
            </div>
          )}
          {draft.conclusions.length > 0 && (
            <div>
              <span className="block text-sm font-medium">Conclusions</span>
              {draft.conclusions.map((c, i) => (
                <textarea key={i} value={c.text} rows={1} className={taCls}
                  onChange={(e) => setDraft({ ...draft, conclusions: draft.conclusions.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} />
              ))}
            </div>
          )}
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
              <VersionCompare versions={versions} onCompare={(a, b) => api.compareSummaryVersions(token, sessionId, a, b)} />
            </>
          )}
        </div>
      )}
    </Card>
  );
}
