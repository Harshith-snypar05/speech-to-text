"use client";
import { useEffect, useState } from "react";
import { Badge, Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { MeetingPreparation, MeetingPreparationArtifactSection } from "@/lib/types";

const ARTIFACT_LABEL: Record<string, string> = {
  executive_summary: "Summary", structured_notes: "Notes", decision_register: "Decisions",
  action_items: "Action items", risks_blockers: "Risks", open_questions: "Open questions",
};
const DIGEST_FIELD: Record<string, string> = {
  executive_summary: "key_points", structured_notes: "topics", decision_register: "decisions",
  action_items: "action_items", risks_blockers: "risks", open_questions: "open_questions",
};

export function digest(section: MeetingPreparationArtifactSection): string {
  if (!section.available || !section.content) return "Not generated yet";
  const field = DIGEST_FIELD[section.type];
  const list = field ? section.content[field] : undefined;
  const count = Array.isArray(list) ? list.length : 0;
  return count === 0 ? "Generated -- nothing recorded" : `${count} item${count === 1 ? "" : "s"}${section.corrected ? " (edited)" : ""}`;
}

/** P3.3 Workstream E -- preview of Workstream C's read-only meeting-preparation view. Renders exactly what
 *  the API returns: existing artifacts (or an explicit "not generated yet"), the existing calendar
 *  association (or its absence), and the known "previous meeting" limitation, verbatim. No data is
 *  generated or guessed here -- this component only displays. */
export function MeetingPreparationCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [prep, setPrep] = useState<MeetingPreparation | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [unauthorized, setUnauthorized] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.getMeetingPreparation(token, sessionId)
      .then((r) => { if (!cancelled) setPrep(r); })
      .catch((e) => {
        if (cancelled) return;
        if (e instanceof ApiError && (e.status === 401 || e.status === 403)) setUnauthorized(true);
        else if (e instanceof ApiError && e.status === 404) setUnavailable(true);
        else setErr(e instanceof ApiError ? e.message : "Could not load meeting preparation.");
      })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId]);

  if (!loaded) return (
    <Card className="space-y-3">
      <h2 className="font-semibold">Meeting preparation</h2>
      <Spinner />
    </Card>
  );

  return (
    <Card className="space-y-3">
      <h2 className="font-semibold">Meeting preparation</h2>

      {unauthorized && <Notice tone="error" title="Not available">You don&apos;t have access to this meeting&apos;s preparation view.</Notice>}
      {unavailable && !unauthorized && <Notice tone="warning" title="Unavailable">Meeting preparation isn&apos;t available for this session.</Notice>}
      {err && <Notice tone="error" title={err} />}

      {prep && (
        <div className="space-y-4">
          <div>
            <p className="text-sm text-ink-2">{prep.title}{prep.started_at != null ? ` -- ${fmtTime(prep.started_at)}` : ""}</p>
          </div>

          <div>
            <h3 className="text-sm font-semibold">Calendar context</h3>
            {prep.calendar_context.status === "none" ? (
              <p className="mt-1 text-sm italic text-ink-3">No calendar event is associated with this session.</p>
            ) : (
              <div className="mt-1 space-y-1 text-sm">
                <p>{prep.calendar_context.title}</p>
                <p className="text-ink-2">{prep.calendar_context.start} &ndash; {prep.calendar_context.end}{prep.calendar_context.all_day ? " (all day)" : ""}</p>
                <p className="text-xs text-ink-3">
                  Last known as of {prep.calendar_context.last_known_as_of != null ? fmtTime(prep.calendar_context.last_known_as_of) : "unknown"}.
                  Connector: {prep.calendar_context.connector_status ?? "unknown"}.
                </p>
              </div>
            )}
          </div>

          <div>
            <h3 className="text-sm font-semibold">Previous meeting context</h3>
            <p className="mt-1 text-sm italic text-ink-3">
              {prep.previous_meeting_context.available ? "Available." : `Not available. ${prep.previous_meeting_context.reason ?? ""}`}
            </p>
          </div>

          <div>
            <h3 className="text-sm font-semibold">Artifacts</h3>
            <ul className="mt-1 space-y-1 text-sm">
              {Object.entries(prep.artifacts).map(([type, section]) => (
                <li key={type} className="flex items-center justify-between gap-2">
                  <span>{ARTIFACT_LABEL[type] ?? type}</span>
                  <Badge tone={section.available ? "success" : "neutral"}>{digest(section)}</Badge>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </Card>
  );
}
