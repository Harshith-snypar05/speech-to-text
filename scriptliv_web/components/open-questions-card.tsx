"use client";
import { useEffect, useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { FeedbackControl } from "@/components/feedback-control";
import { VersionCompare } from "@/components/version-compare";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { OpenQuestionItem, OpenQuestionItemInput, OpenQuestionsContent, OpenQuestionsContentInput, OpenQuestionsArtifact, OpenQuestionsVersionItem } from "@/lib/types";

const taCls = "mt-1 w-full resize-y rounded-xl border border-line bg-bg/70 p-3 text-sm text-ink outline-none transition-colors focus:border-violet focus:ring-2 focus:ring-[var(--ring)]";

function toInput(c: OpenQuestionsContent): OpenQuestionsContentInput {
  return {
    open_questions: c.open_questions.map((q) => ({
      question: q.question, kind: q.kind, context: q.context, related_to: q.related_to, responsible: q.responsible,
      follow_up: q.follow_up, resolution_status: q.resolution_status, answer: q.answer, evidence_seqs: q.evidence.map((e) => e.seq),
    })),
    uncertainties: c.uncertainties,
  };
}

function EvidenceChips({ evidence }: { evidence: OpenQuestionItem["evidence"] }) {
  if (!evidence.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {evidence.map((e) => (
        <span key={e.seq} title={fmtTime(e.created_at)} className="rounded-full bg-surface-alt px-2 py-0.5 text-[11px] text-ink-2">line {e.seq + 1}</span>
      ))}
    </div>
  );
}

const KIND_LABEL: Record<OpenQuestionItem["kind"], string> = { question: "Question", dependency: "Dependency" };
const KIND_CLS: Record<OpenQuestionItem["kind"], string> = { question: "bg-surface-alt text-ink-2", dependency: "bg-error/10 text-error" };
const STATUS_LABEL: Record<OpenQuestionItem["resolution_status"], string> = { open: "Open", resolved: "Resolved" };
const STATUS_CLS: Record<OpenQuestionItem["resolution_status"], string> = { open: "bg-surface-alt text-ink-2", resolved: "bg-violet/10 text-violet" };

function OpenQuestionItemView({ item }: { item: OpenQuestionItem }) {
  return (
    <div>
      <p className="text-[15px] leading-relaxed">{item.question}</p>
      {item.context && <p className="mt-0.5 text-sm text-ink-2">Context: {item.context}{!item.context_supported && " (unconfirmed)"}</p>}
      {item.related_to && <p className="mt-0.5 text-sm text-ink-2">Related to: {item.related_to}{!item.related_to_supported && " (unconfirmed)"}</p>}
      {item.follow_up && <p className="mt-0.5 text-sm text-ink-2">Follow-up: {item.follow_up}{!item.follow_up_supported && " (unconfirmed)"}</p>}
      {item.resolution_status === "resolved" && item.answer && (
        <p className="mt-0.5 text-sm text-ink-2">Answer: {item.answer}{!item.answer_supported && " (unconfirmed)"}</p>
      )}
      <div className="mt-1 flex flex-wrap gap-1 text-[11px]">
        <span className={`rounded-full px-2 py-0.5 ${KIND_CLS[item.kind]}`}>{KIND_LABEL[item.kind]}</span>
        <span className={`rounded-full px-2 py-0.5 ${item.responsible ? "bg-violet/10 text-violet" : "bg-surface-alt text-ink-3 italic"}`}>
          {item.responsible ?? "No one assigned"}
        </span>
        <span className={`rounded-full px-2 py-0.5 ${STATUS_CLS[item.resolution_status]}`}>{STATUS_LABEL[item.resolution_status]}</span>
      </div>
      {!item.supported && item.question && <p className="mt-0.5 text-xs text-warning">Unsupported: no transcript line could be matched to this question.</p>}
      <EvidenceChips evidence={item.evidence} />
    </div>
  );
}

/** Open Questions and Dependencies section of the transcript detail page (Phase 2, Milestone 6). A separate
 *  artifact from the Decision Register, Action Items and Risks/Blockers: unresolved questions and blocking
 *  dependencies actually raised, never ones merely inferred. `responsible` follows the same never-guess
 *  discipline as DecisionItem/ActionItem/RiskItem's owner; `context`/`related_to`/`follow_up` are free text
 *  kept regardless, but flagged unconfirmed when they could not be grounded in the item's own cited evidence.
 *  `answer` only ever shows for a "resolved" item -- an invented answer to a still-open question is this
 *  milestone's central honesty backstop, enforced server-side, not just hidden here. Generate/retrieve/
 *  edit/regenerate are each a single API call, same shape as DecisionsCard/ActionItemsCard/RisksCard. */
export function OpenQuestionsCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [artifact, setArtifact] = useState<OpenQuestionsArtifact | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<OpenQuestionsContentInput | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [versions, setVersions] = useState<OpenQuestionsVersionItem[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.getOpenQuestions(token, sessionId)
      .then((r) => { if (!cancelled) setArtifact(r); })
      .catch((e) => { if (!cancelled && !(e instanceof ApiError && e.status === 404)) setErr(e instanceof ApiError ? e.message : "Could not load open questions."); })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  async function run(fn: () => Promise<OpenQuestionsArtifact>) {
    setBusy(true); setErr(null);
    try { setArtifact(await fn()); return true; } catch (e) { setErr(e instanceof ApiError ? e.message : "That did not work. Try again."); return false; }
    finally { setBusy(false); }
  }
  const generate = () => run(() => api.generateOpenQuestions(token, sessionId));
  const regenerate = () => run(() => api.regenerateOpenQuestions(token, sessionId));
  const startEdit = () => { if (artifact?.content) { setDraft(toInput(artifact.content)); setEditing(true); } };
  const save = async () => { if (draft && artifact && (await run(() => api.correctOpenQuestions(token, sessionId, artifact.version, draft)))) setEditing(false); };
  const loadHistory = () => { setShowHistory(true); setVersions(null); api.openQuestionsVersions(token, sessionId).then(setVersions).catch(() => setVersions([])); };

  function setItem(i: number, patch: Partial<OpenQuestionItemInput>) {
    if (!draft) return;
    setDraft({ ...draft, open_questions: draft.open_questions.map((q, j) => (j === i ? { ...q, ...patch } : q)) });
  }

  if (!loaded) return null;   // nothing to show while the first load is in flight; no placeholder flash

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Open Questions and Dependencies</h2>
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
          <p className="text-sm text-ink-2">Extract the open questions and dependencies actually raised in this transcript, with a responsible person only when explicitly stated.</p>
          <Button onClick={generate} disabled={busy}>{busy ? <Spinner /> : "Generate open questions"}</Button>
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
          {artifact.content.open_questions.length === 0 && (
            <p className="text-sm italic text-ink-3">No open questions or dependencies were identified in this transcript.</p>
          )}
          {artifact.content.open_questions.length > 0 && (
            <ul className="space-y-3">{artifact.content.open_questions.map((q, i) => <li key={i}><OpenQuestionItemView item={q} /></li>)}</ul>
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
            <FeedbackControl token={token} sessionId={sessionId} artifactType="open_questions" version={artifact.version} />
          </div>
        </div>
      )}

      {editing && draft && (
        <div className="space-y-3">
          {draft.open_questions.map((q, i) => (
            <div key={i} className="space-y-1 border-b border-line pb-2">
              <textarea value={q.question} rows={1} className={taCls} onChange={(e) => setItem(i, { question: e.target.value })} />
              <label className="block text-xs text-ink-2">Context
                <textarea value={q.context} rows={1} className={taCls} onChange={(e) => setItem(i, { context: e.target.value })} />
              </label>
              <label className="block text-xs text-ink-2">Related to
                <textarea value={q.related_to} rows={1} className={taCls} onChange={(e) => setItem(i, { related_to: e.target.value })} />
              </label>
              <label className="block text-xs text-ink-2">Follow-up
                <textarea value={q.follow_up} rows={1} className={taCls} onChange={(e) => setItem(i, { follow_up: e.target.value })} />
              </label>
              <label className="block text-xs text-ink-2">Answer
                <textarea value={q.answer} rows={1} className={taCls} onChange={(e) => setItem(i, { answer: e.target.value })} />
              </label>
              <div className="flex gap-2">
                <label className="block flex-1 text-xs text-ink-2">Responsible
                  <input value={q.responsible ?? ""} className={taCls} placeholder="No one assigned"
                    onChange={(e) => setItem(i, { responsible: e.target.value || null })} />
                </label>
                <label className="block text-xs text-ink-2">Kind
                  <select value={q.kind} className={taCls} onChange={(e) => setItem(i, { kind: e.target.value as OpenQuestionItemInput["kind"] })}>
                    <option value="question">Question</option>
                    <option value="dependency">Dependency</option>
                  </select>
                </label>
                <label className="block text-xs text-ink-2">Status
                  <select value={q.resolution_status} className={taCls} onChange={(e) => setItem(i, { resolution_status: e.target.value as OpenQuestionItemInput["resolution_status"] })}>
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
              <VersionCompare versions={versions} onCompare={(a, b) => api.compareOpenQuestionsVersions(token, sessionId, a, b)} />
            </>
          )}
        </div>
      )}
    </Card>
  );
}
