"use client";
import { ArrowLeft, Check, Copy, FileText, Link2, Link2Off, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Button, Card, Empty, Notice, Spinner, inputCls } from "@/components/ui";
import { SummaryCard } from "@/components/summary-card";
import { NotesCard } from "@/components/notes-card";
import { DecisionsCard } from "@/components/decisions-card";
import { ActionItemsCard } from "@/components/action-items-card";
import { RisksCard } from "@/components/risks-card";
import { OpenQuestionsCard } from "@/components/open-questions-card";
import { AskCard } from "@/components/ask-card";
import { MeetingTemplateCard } from "@/components/meeting-template-card";
import { MeetingPreparationCard } from "@/components/meeting-preparation-card";
import { ActionProposalsCard } from "@/components/action-proposals-card";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { download, fmtTime, shareLink } from "@/lib/format";
import { waitForEnded } from "@/lib/session-settle";
import { isJustStopped, liveNotice, mergeSession } from "@/lib/session-state";
import { draftProblem, fromDraft, isDirty, toDraft } from "@/lib/transcript-edit";
import type { SessionItem } from "@/lib/types";

export default function SessionDetail() {
  const { id } = useParams<{ id: string }>();
  const { token } = useAuth();
  const router = useRouter();
  const [s, setS] = useState<SessionItem | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState("");
  const [copied, setCopied] = useState(false);
  const [confirmDel, setConfirmDel] = useState(false);
  const [editingText, setEditingText] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [following, setFollowing] = useState(false);
  const [justStopped, setJustStopped] = useState(false);
  const editingRef = useRef(false);
  editingRef.current = editingText;

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const stopped = isJustStopped(window.location.search);   // sent by the Record page right after Stop
    setJustStopped(stopped);
    const load = () => api.session(token, id);
    load().then(async (r) => {
      if (cancelled) return;
      setS(r); setTitle(r.title);
      if (r.ended_at != null) return;
      // Just stopped: the relay is still saving the last words. Follow the session until it ends, so the full text shows
      // and editing unlocks without the user having to reload.
      setFollowing(true);
      try {
        await waitForEnded(load, { isCancelled: () => cancelled, onUpdate: (u) => { if (!editingRef.current) setS(u); } });
      } catch { /* the page already shows what loaded; the user can reload */ }
      if (!cancelled) setFollowing(false);
    }).catch((e) => setErr(e instanceof ApiError && e.status === 404 ? "Transcript not found." : "Could not load this transcript."));
    return () => { cancelled = true; };
  }, [token, id]);

  async function run<T>(fn: () => Promise<T>, ok?: (r: T) => void) {
    setMsg(null);
    try { ok?.(await fn()); } catch (e) { setMsg(e instanceof ApiError ? e.message : "That did not work. Try again."); }
  }
  const rename = () => run(() => api.renameSession(token!, id, title.trim()), (r) => { setS((p) => mergeSession(p, r)); setEditing(false); });
  const toggleShare = () => run(() => (s?.sharing ? api.unshare(token!, id) : api.share(token!, id)), (r) => setS((p) => mergeSession(p, r)));
  const remove = () => run(() => api.deleteSession(token!, id), () => router.replace("/app/history"));
  async function copy() {
    if (!s?.share_url) return;
    try { await navigator.clipboard.writeText(shareLink(s.share_url)); setCopied(true); setTimeout(() => setCopied(false), 1500); }
    catch { setMsg("Could not copy. Select the link and copy it by hand."); }
  }

  const lines = s?.transcript ?? [];
  const live = s?.ended_at == null;
  const notice = liveNotice(justStopped && following);
  const dirty = isDirty(lines, draft);
  const problem = draftProblem(draft);
  async function saveText() {
    if (problem || !dirty) return;
    setSaving(true);
    await run(() => api.saveTranscript(token!, id, fromDraft(draft)), (r) => { setS(r); setEditingText(false); setSaved(true); });
    setSaving(false);
  }

  return (
    <div className="space-y-5">
      <Link href="/app/history" className="inline-flex items-center gap-1 text-sm text-ink-2 hover:text-ink"><ArrowLeft className="size-4" /> Transcripts</Link>
      {err && <Notice tone="error" title={err} />}
      {!s && !err && <Spinner />}
      {s && (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1 basis-56">
              {editing ? (
                <form onSubmit={(e) => { e.preventDefault(); void rename(); }} className="flex flex-wrap gap-2">
                  <input aria-label="Title" autoFocus maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls + " mt-0 min-w-0 flex-1"} />
                  <Button type="submit" size="md">Save</Button>
                  <Button type="button" variant="ghost" onClick={() => { setEditing(false); setTitle(s.title); }}>Cancel</Button>
                </form>
              ) : (
                <div className="flex items-center gap-2">
                  <h1 className="min-w-0 break-words text-2xl font-semibold [overflow-wrap:anywhere]">{s.title || "Untitled session"}</h1>
                  <button aria-label="Rename" onClick={() => setEditing(true)} className="grid size-8 place-items-center rounded-lg text-ink-2 hover:bg-surface-alt"><Pencil className="size-4" /></button>
                </div>
              )}
              <p className="text-xs text-ink-2">{fmtTime(s.started_at)}</p>
            </div>
            <Button variant="outline" disabled={!lines.length} onClick={() => download(`${s.title || "transcript"}.txt`, lines.join("\n"))}><FileText className="size-4" /> Export text</Button>
          </div>

          {msg && <Notice tone="error" title={msg} />}

          <Card className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-semibold">Share this transcript</h2>
                <p className="text-sm text-ink-2">{s.sharing ? "Anyone with the link can read it, live or after. They never use your minutes." : "Sharing is off. Only you can see this transcript."}</p>
              </div>
              <Button variant={s.sharing ? "outline" : "primary"} onClick={toggleShare}>
                {s.sharing ? <><Link2Off className="size-4" /> Stop sharing</> : <><Link2 className="size-4" /> Create link</>}
              </Button>
            </div>
            {s.sharing && s.share_url && (
              <div className="flex flex-wrap gap-2">
                <input readOnly aria-label="Share link" value={shareLink(s.share_url)} onFocus={(e) => e.currentTarget.select()} className={inputCls + " mt-0 min-w-0 flex-1 basis-full sm:basis-0"} />
                <Button variant="outline" onClick={copy}>{copied ? <><Check className="size-4" /> Copied</> : <><Copy className="size-4" /> Copy</>}</Button>
              </div>
            )}
          </Card>

          {lines.length === 0 ? (live && following ? <Notice tone="info" title={notice.title}>{notice.body}</Notice> : <Empty title="No transcript text">Nothing was transcribed in this session.</Empty>) : editingText ? (
            <Card className="space-y-3">
              <label htmlFor="transcript-edit" className="block text-sm font-medium">Edit transcript</label>
              <p className="text-xs text-ink-2">One line per spoken passage. Clear a line to remove it. {s.sharing ? "Viewers of your share link will see your edits." : ""}</p>
              <textarea id="transcript-edit" autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} rows={Math.min(24, Math.max(8, draft.split("\n").length + 1))}
                className="w-full resize-y rounded-2xl border border-line bg-bg/70 p-4 text-[15px] leading-relaxed text-ink outline-none transition-colors focus:border-violet focus:ring-2 focus:ring-[var(--ring)]" />
              {problem && dirty && <p role="alert" className="text-sm text-error">{problem}</p>}
              <div className="flex flex-wrap gap-2">
                <Button onClick={saveText} disabled={!dirty || !!problem || saving}>{saving ? "Saving..." : "Save changes"}</Button>
                <Button variant="ghost" disabled={saving} onClick={() => { setEditingText(false); setDraft(toDraft(lines)); setMsg(null); }}>Cancel</Button>
              </div>
            </Card>
          ) : (
            <Card className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                {saved ? <span className="text-xs text-ink-2" role="status">Changes saved</span> : <span />}
                {live
                  ? <span className="text-xs text-ink-2" role="status">{notice.status}</span>
                  : <Button variant="outline" size="sm" onClick={() => { setDraft(toDraft(lines)); setSaved(false); setEditingText(true); }}><Pencil className="size-4" /> Edit text</Button>}
              </div>
              {lines.map((t, i) => <p key={i} className="leading-relaxed">{t}</p>)}
            </Card>
          )}

          {!live && token && <SummaryCard token={token} sessionId={id} />}
          {!live && token && <NotesCard token={token} sessionId={id} />}
          {!live && token && <DecisionsCard token={token} sessionId={id} />}
          {!live && token && <ActionItemsCard token={token} sessionId={id} />}
          {!live && token && <RisksCard token={token} sessionId={id} />}
          {!live && token && <OpenQuestionsCard token={token} sessionId={id} />}
          {!live && token && <AskCard token={token} sessionId={id} />}
          {!live && token && <MeetingTemplateCard token={token} sessionId={id} />}
          {!live && token && <MeetingPreparationCard token={token} sessionId={id} />}
          {!live && token && <ActionProposalsCard token={token} sessionId={id} />}

          <div className="pt-2">
            {confirmDel ? (
              <div className="flex flex-wrap items-center gap-3 rounded-xl border border-error/30 bg-error/10 p-3 text-sm">
                <span>Delete this transcript and its share link? This cannot be undone.</span>
                <Button variant="danger" size="sm" onClick={remove}>Delete</Button>
                <Button variant="ghost" size="sm" onClick={() => setConfirmDel(false)}>Keep</Button>
              </div>
            ) : (
              <Button variant="ghost" onClick={() => setConfirmDel(true)} className="text-error"><Trash2 className="size-4" /> Delete transcript</Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}
