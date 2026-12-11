"use client";
import { useEffect, useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { FeedbackControl } from "@/components/feedback-control";
import { VersionCompare } from "@/components/version-compare";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { DecisionItem, DecisionItemInput, DecisionRegisterContent, DecisionRegisterContentInput, DecisionsArtifact, DecisionsVersionItem } from "@/lib/types";

const taCls = "mt-1 w-full resize-y rounded-xl border border-line bg-bg/70 p-3 text-sm text-ink outline-none transition-colors focus:border-violet focus:ring-2 focus:ring-[var(--ring)]";

function toInput(c: DecisionRegisterContent): DecisionRegisterContentInput {
  return {
    decisions: c.decisions.map((d) => ({ text: d.text, rationale: d.rationale, owner: d.owner, date: d.date, evidence_seqs: d.evidence.map((e) => e.seq) })),
    uncertainties: c.uncertainties,
  };
}

function EvidenceChips({ evidence }: { evidence: DecisionItem["evidence"] }) {
  if (!evidence.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {evidence.map((e) => (
        <span key={e.seq} title={fmtTime(e.created_at)} className="rounded-full bg-surface-alt px-2 py-0.5 text-[11px] text-ink-2">line {e.seq + 1}</span>
      ))}
    </div>
  );
}

function DecisionItemView({ item }: { item: DecisionItem }) {
  return (
    <div>
      <p className="text-[15px] leading-relaxed">{item.text}</p>
      {item.rationale && <p className="mt-0.5 text-sm text-ink-2">Why: {item.rationale}</p>}
      <div className="mt-1 flex flex-wrap gap-1 text-[11px]">
        <span className={`rounded-full px-2 py-0.5 ${item.owner ? "bg-violet/10 text-violet" : "bg-surface-alt text-ink-3 italic"}`}>
          {item.owner ?? "No owner stated"}
        </span>
        <span className={`rounded-full px-2 py-0.5 ${item.date ? "bg-violet/10 text-violet" : "bg-surface-alt text-ink-3 italic"}`}>
          {item.date ?? "No date stated"}
        </span>
      </div>
      {!item.supported && item.text && <p className="mt-0.5 text-xs text-warning">Unsupported: no transcript line could be matched to this decision.</p>}
      <EvidenceChips evidence={item.evidence} />
    </div>
  );
}

/** Decision Register section of the transcript detail page (Phase 2, Milestone 3). A separate artifact from
 *  the Executive Summary and Structured Notes: a flat list of decisions actually made, each with an owner and
 *  date ONLY when the transcript explicitly stated one -- never guessed. Generate/retrieve/edit/regenerate are
 *  each a single API call; every decision carries the real transcript lines (evidence) it is grounded in, or
 *  is marked unsupported instead of hidden. */
export function DecisionsCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [artifact, setArtifact] = useState<DecisionsArtifact | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<DecisionRegisterContentInput | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [versions, setVersions] = useState<DecisionsVersionItem[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.getDecisions(token, sessionId)
      .then((r) => { if (!cancelled) setArtifact(r); })
      .catch((e) => { if (!cancelled && !(e instanceof ApiError && e.status === 404)) setErr(e instanceof ApiError ? e.message : "Could not load the decision register."); })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  async function run(fn: () => Promise<DecisionsArtifact>) {
    setBusy(true); setErr(null);
    try { setArtifact(await fn()); return true; } catch (e) { setErr(e instanceof ApiError ? e.message : "That did not work. Try again."); return false; }
    finally { setBusy(false); }
  }
  const generate = () => run(() => api.generateDecisions(token, sessionId));
  const regenerate = () => run(() => api.regenerateDecisions(token, sessionId));
  const startEdit = () => { if (artifact?.content) { setDraft(toInput(artifact.content)); setEditing(true); } };
  const save = async () => { if (draft && artifact && (await run(() => api.correctDecisions(token, sessionId, artifact.version, draft)))) setEditing(false); };
  const loadHistory = () => { setShowHistory(true); setVersions(null); api.decisionsVersions(token, sessionId).then(setVersions).catch(() => setVersions([])); };

  function setItem(i: number, patch: Partial<DecisionItemInput>) {
    if (!draft) return;
    setDraft({ ...draft, decisions: draft.decisions.map((d, j) => (j === i ? { ...d, ...patch } : d)) });
  }

  if (!loaded) return null;   // nothing to show while the first load is in flight; no placeholder flash

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Decision Register</h2>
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
          <p className="text-sm text-ink-2">Extract the decisions actually made in this transcript, with owner and date only when explicitly stated.</p>
          <Button onClick={generate} disabled={busy}>{busy ? <Spinner /> : "Generate decisions"}</Button>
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
          {artifact.content.decisions.length === 0 && (
            <p className="text-sm italic text-ink-3">No decisions were identified in this transcript.</p>
          )}
          {artifact.content.decisions.length > 0 && (
            <ul className="space-y-3">{artifact.content.decisions.map((d, i) => <li key={i}><DecisionItemView item={d} /></li>)}</ul>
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
            <FeedbackControl token={token} sessionId={sessionId} artifactType="decision_register" version={artifact.version} />
          </div>
        </div>
      )}

      {editing && draft && (
        <div className="space-y-3">
          {draft.decisions.map((d, i) => (
            <div key={i} className="space-y-1 border-b border-line pb-2">
              <textarea value={d.text} rows={1} className={taCls} onChange={(e) => setItem(i, { text: e.target.value })} />
              <label className="block text-xs text-ink-2">Rationale
                <textarea value={d.rationale} rows={1} className={taCls} onChange={(e) => setItem(i, { rationale: e.target.value })} />
              </label>
              <div className="flex gap-2">
                <label className="block flex-1 text-xs text-ink-2">Owner
                  <input value={d.owner ?? ""} className={taCls} placeholder="No owner stated"
                    onChange={(e) => setItem(i, { owner: e.target.value || null })} />
                </label>
                <label className="block flex-1 text-xs text-ink-2">Date
                  <input value={d.date ?? ""} className={taCls} placeholder="No date stated"
                    onChange={(e) => setItem(i, { date: e.target.value || null })} />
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
              <VersionCompare versions={versions} onCompare={(a, b) => api.compareDecisionsVersions(token, sessionId, a, b)} />
            </>
          )}
        </div>
      )}
    </Card>
  );
}
