"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import type { FeedbackCategory } from "@/lib/types";

const CATEGORIES: { value: FeedbackCategory; label: string }[] = [
  { value: "useful", label: "Useful" },
  { value: "incorrect", label: "Incorrect" },
  { value: "incomplete", label: "Incomplete" },
  { value: "unsupported", label: "Unsupported" },
];

/** Evaluation Feedback (Phase 2, Milestone 9): a small, shared control attachable to any artifact card --
 *  flags the whole artifact's current version (or, for Ask This Meeting, one specific turn) as
 *  incorrect/incomplete/unsupported/useful. One component, reused by every card, rather than eight near-copies. */
export function FeedbackControl({ token, sessionId, artifactType, version, turnId, quote }: {
  token: string; sessionId: string; artifactType: string; version?: number; turnId?: string; quote?: string;
}) {
  const [sent, setSent] = useState<FeedbackCategory | null>(null);
  const [busy, setBusy] = useState(false);

  async function send(category: FeedbackCategory) {
    setBusy(true);
    try {
      await api.submitArtifactFeedback(token, sessionId, { artifact_type: artifactType, version, turn_id: turnId, category, quote: quote ?? "" });
      setSent(category);
    } catch {
      // Feedback is a nice-to-have on top of the primary view -- a failed submit never blocks anything else.
    }
    setBusy(false);
  }

  if (sent) return <span className="text-[11px] italic text-ink-3">Feedback sent: {sent}</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {CATEGORIES.map((c) => (
        <button key={c.value} type="button" disabled={busy} onClick={() => send(c.value)}
          className="rounded-full border border-line px-2 py-0.5 text-[11px] text-ink-2 transition-colors hover:bg-surface-alt disabled:opacity-50">
          {c.label}
        </button>
      ))}
    </div>
  );
}
