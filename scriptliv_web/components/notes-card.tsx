"use client";
import { useEffect, useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { FeedbackControl } from "@/components/feedback-control";
import { VersionCompare } from "@/components/version-compare";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { NoteItem, NoteItemInput, NoteKind, NotesArtifact, NotesContent, NotesContentInput, NotesVersionItem } from "@/lib/types";

const taCls = "mt-1 w-full resize-y rounded-xl border border-line bg-bg/70 p-3 text-sm text-ink outline-none transition-colors focus:border-violet focus:ring-2 focus:ring-[var(--ring)]";

const KIND_LABEL: Record<NoteKind, string> = { fact: "Fact", proposal: "Proposal", decision: "Decision", unresolved: "Unresolved" };
const KIND_CLS: Record<NoteKind, string> = {
  fact: "bg-surface-alt text-ink-2",
  proposal: "bg-violet/10 text-violet",
  decision: "bg-success/10 text-success",
  unresolved: "bg-warning/10 text-warning",
};

function toInput(c: NotesContent): NotesContentInput {
  return {
    topics: c.topics.map((t) => ({ topic: t.topic, items: t.items.map((i) => ({ kind: i.kind, text: i.text, evidence_seqs: i.evidence.map((e) => e.seq) })) })),
    uncertainties: c.uncertainties,
  };
}

function EvidenceChips({ evidence }: { evidence: NoteItem["evidence"] }) {
  if (!evidence.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {evidence.map((e) => (
        <span key={e.seq} title={fmtTime(e.created_at)} className="rounded-full bg-surface-alt px-2 py-0.5 text-[11px] text-ink-2">line {e.seq + 1}</span>
      ))}
    </div>
  );
}

function NoteItemView({ item }: { item: NoteItem }) {
  return (
    <div>
      <div className="flex items-baseline gap-2">
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${KIND_CLS[item.kind]}`}>{KIND_LABEL[item.kind]}</span>
        <p className="text-[15px] leading-relaxed">{item.text}</p>
      </div>
      {!item.supported && item.text && <p className="mt-0.5 text-xs text-warning">Unsupported: no transcript line could be matched to this item.</p>}
      <EvidenceChips evidence={item.evidence} />
    </div>
  );
}

/** Structured Meeting Notes section of the transcript detail page (Phase 2, Milestone 2). A separate artifact
 *  from the Executive Summary: the discussion is organized by topic, and each item is classified as a fact,
 *  proposal, decision, or unresolved point so disagreement and open questions are preserved rather than
 *  smoothed into a flat summary. Generate/retrieve/edit/regenerate are each a single API call; every item
 *  carries the real transcript lines (evidence) it is grounded in, or is marked unsupported instead of hidden. */
export function NotesCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [artifact, setArtifact] = useState<NotesArtifact | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<NotesContentInput | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [versions, setVersions] = useState<NotesVersionItem[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.getNotes(token, sessionId)
      .then((r) => { if (!cancelled) setArtifact(r); })
      .catch((e) => { if (!cancelled && !(e instanceof ApiError && e.status === 404)) setErr(e instanceof ApiError ? e.message : "Could not load the notes."); })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  async function run(fn: () => Promise<NotesArtifact>) {
    setBusy(true); setErr(null);
    try { setArtifact(await fn()); return true; } catch (e) { setErr(e instanceof ApiError ? e.message : "That did not work. Try again."); return false; }
    finally { setBusy(false); }
  }
  const generate = () => run(() => api.generateNotes(token, sessionId));
  const regenerate = () => run(() => api.regenerateNotes(token, sessionId));
  const startEdit = () => { if (artifact?.content) { setDraft(toInput(artifact.content)); setEditing(true); } };
  const save = async () => { if (draft && artifact && (await run(() => api.correctNotes(token, sessionId, artifact.version, draft)))) setEditing(false); };
  const loadHistory = () => { setShowHistory(true); setVersions(null); api.notesVersions(token, sessionId).then(setVersions).catch(() => setVersions([])); };

  function setItem(ti: number, ii: number, patch: Partial<NoteItemInput>) {
    if (!draft) return;
    setDraft({ ...draft, topics: draft.topics.map((t, j) => j !== ti ? t : { ...t, items: t.items.map((it, k) => k !== ii ? it : { ...it, ...patch }) }) });
  }

  if (!loaded) return null;   // nothing to show while the first load is in flight; no placeholder flash

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Structured Notes</h2>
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
          <p className="text-sm text-ink-2">Generate topic-organized notes grounded in this transcript, distinguishing facts, proposals, decisions and unresolved points.</p>
          <Button onClick={generate} disabled={busy}>{busy ? <Spinner /> : "Generate notes"}</Button>
        </>
      )}

      {artifact?.status === "failed" && (
        <>
          <Notice tone="warning" title="Generation failed">{artifact.error || "Something went wrong. Try again."}</Notice>
          <Button onClick={regenerate} disabled={busy}>{busy ? <Spinner /> : "Try again"}</Button>
        </>
      )}

      {artifact?.status === "completed" && artifact.content && !editing && (
        <div className="space-y-4">
          {artifact.content.topics.length === 0 && (
            <p className="text-sm italic text-ink-3">No distinct topics were found in this transcript.</p>
          )}
          {artifact.content.topics.map((topic, i) => (
            <div key={i}>
              <h3 className="text-sm font-semibold">{topic.topic}</h3>
              <ul className="mt-1 space-y-2">{topic.items.map((item, j) => <li key={j}><NoteItemView item={item} /></li>)}</ul>
            </div>
          ))}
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
            <FeedbackControl token={token} sessionId={sessionId} artifactType="structured_notes" version={artifact.version} />
          </div>
        </div>
      )}

      {editing && draft && (
        <div className="space-y-4">
          {draft.topics.map((topic, ti) => (
            <div key={ti}>
              <label className="block text-sm font-medium">Topic
                <input value={topic.topic} className={taCls}
                  onChange={(e) => setDraft({ ...draft, topics: draft.topics.map((t, j) => (j === ti ? { ...t, topic: e.target.value } : t)) })} />
              </label>
              {topic.items.map((item, ii) => (
                <div key={ii} className="mt-2 flex items-start gap-2">
                  <select value={item.kind} className="mt-1 rounded-lg border border-line bg-bg/70 p-2 text-xs"
                    onChange={(e) => setItem(ti, ii, { kind: e.target.value as NoteKind })}>
                    {(Object.keys(KIND_LABEL) as NoteKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
                  </select>
                  <textarea value={item.text} rows={1} className={taCls} onChange={(e) => setItem(ti, ii, { text: e.target.value })} />
                </div>
              ))}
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
              <VersionCompare versions={versions} onCompare={(a, b) => api.compareNotesVersions(token, sessionId, a, b)} />
            </>
          )}
        </div>
      )}
    </Card>
  );
}
