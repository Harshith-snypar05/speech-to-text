"use client";
import { useEffect, useRef, useState } from "react";
import { Button, Card, Notice, Spinner, inputCls } from "@/components/ui";
import { FeedbackControl } from "@/components/feedback-control";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { AskTurn } from "@/lib/types";

function EvidenceChips({ evidence }: { evidence: AskTurn["evidence"] }) {
  if (!evidence.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {evidence.map((e) => (
        <span key={e.seq} title={fmtTime(e.created_at)} className="rounded-full bg-surface-alt px-2 py-0.5 text-[11px] text-ink-2">line {e.seq + 1}</span>
      ))}
    </div>
  );
}

function TurnView({ turn, token, sessionId }: { turn: AskTurn; token: string; sessionId: string }) {
  return (
    <div className="space-y-1 border-b border-line pb-3 last:border-0 last:pb-0">
      <p className="text-sm font-medium">{turn.question}</p>
      {turn.answered ? (
        <>
          <p className="text-[15px] leading-relaxed">{turn.answer}</p>
          <EvidenceChips evidence={turn.evidence} />
        </>
      ) : (
        <p className="text-sm italic text-ink-3">
          {turn.error ? "That didn't work. Try again." : "Not found in this meeting."}
        </p>
      )}
      <FeedbackControl token={token} sessionId={sessionId} artifactType="ask" turnId={turn.turn_id} quote={turn.answer} />
    </div>
  );
}

/** Ask This Meeting section of the transcript detail page (Phase 2, Milestone 7). Unlike every other card on
 *  this page, this is not a generate/edit/regenerate artifact -- it's an append-only conversation: each
 *  question is its own call, answered only from this session's transcript, with "not found in this meeting"
 *  shown plainly instead of a guess whenever the transcript doesn't support an answer. */
export function AskCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [turns, setTurns] = useState<AskTurn[] | null>(null);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const listEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    api.askHistory(token, sessionId)
      .then((r) => { if (!cancelled) setTurns(r); })
      .catch((e) => { if (!cancelled) setErr(e instanceof ApiError ? e.message : "Could not load prior questions."); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  useEffect(() => { listEndRef.current?.scrollIntoView({ block: "nearest" }); }, [turns?.length]);

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    const q = question.trim();
    if (!q || busy) return;
    setBusy(true); setErr(null);
    try {
      const turn = await api.askQuestion(token, sessionId, q);
      setTurns((prev) => [...(prev ?? []), turn]);
      setQuestion("");
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "That did not work. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="space-y-3">
      <h2 className="font-semibold">Ask this meeting</h2>
      <p className="text-sm text-ink-2">Ask a question about this transcript. Answers are grounded in what was actually said, or marked as not found.</p>

      {err && <Notice tone="error" title={err} />}

      {turns === null ? (
        <Spinner />
      ) : turns.length === 0 ? (
        <p className="text-sm italic text-ink-3">No questions asked yet.</p>
      ) : (
        <div className="space-y-3">
          {turns.map((t) => <TurnView key={t.turn_id} turn={t} token={token} sessionId={sessionId} />)}
          <div ref={listEndRef} />
        </div>
      )}

      <form onSubmit={ask} className="flex flex-wrap gap-2 pt-1">
        <input aria-label="Question" value={question} onChange={(e) => setQuestion(e.target.value)} disabled={busy}
               placeholder="e.g. Who owns the API migration?" className={inputCls + " mt-0 min-w-0 flex-1 basis-56"} />
        <Button type="submit" disabled={busy || !question.trim()}>{busy ? <Spinner /> : "Ask"}</Button>
      </form>
    </Card>
  );
}
