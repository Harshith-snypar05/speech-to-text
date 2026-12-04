import type { SessionItem } from "@/lib/types";

/**
 * Share, unshare and rename answer with the session's header fields only (no `transcript`). Applying such a response
 * to the page must not throw away the transcript that is already on screen, so keep the previous lines whenever the
 * response carries none. A response that does carry a transcript (load, poll, edit-save) replaces it, even if empty.
 */
export function mergeSession(prev: SessionItem | null, update: SessionItem): SessionItem {
  if (update.transcript !== undefined || !prev) return update;
  return { ...update, transcript: prev.transcript };
}

export type LiveNotice = { title: string; body: string; status: string };

/**
 * What to tell the owner about a session whose `ended_at` is still empty. The API cannot tell "still being recorded"
 * from "stopped, relay still saving the last words" (both read as open), so the page is told which one it is: the
 * Record page sends the owner to the session right after pressing Stop (`?stopped=1`), anything else is treated as
 * a recording that is still going.
 */
export function liveNotice(justStopped: boolean): LiveNotice {
  return justStopped
    ? { title: "Finishing up", body: "Saving the last of your recording. The text will appear here in a moment.", status: "Finishing up. You can edit in a moment." }
    : { title: "Still recording", body: "Text appears here as it is saved. You can edit once the recording stops.", status: "Still recording. You can edit once it stops." };
}

/** Link the Record page uses once the owner has pressed Stop. */
export const stoppedSessionHref = (id: string): string => `/app/history/${encodeURIComponent(id)}?stopped=1`;
export const isJustStopped = (search: string): boolean => new URLSearchParams(search).get("stopped") === "1";
