/** Helpers for the saved-transcript editor: one utterance per line in a single textarea. Mirrors the API's rules
 *  (lines are trimmed, blank lines are dropped, an empty transcript is refused). */

export const MAX_LINE_CHARS = 4000;

export const toDraft = (lines: readonly string[]): string => lines.join("\n");

export const fromDraft = (draft: string): string[] =>
  draft.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);

export const isDirty = (original: readonly string[], draft: string): boolean => {
  const next = fromDraft(draft);
  return next.length !== original.length || next.some((l, i) => l !== original[i].trim());
};

/** A user-facing reason the draft cannot be saved, or null when it can. */
export function draftProblem(draft: string): string | null {
  const lines = fromDraft(draft);
  if (lines.length === 0) return "A transcript cannot be empty. Delete the transcript instead.";
  if (lines.some((l) => l.length > MAX_LINE_CHARS)) return `Each line can hold up to ${MAX_LINE_CHARS} characters. Split the long line.`;
  return null;
}
