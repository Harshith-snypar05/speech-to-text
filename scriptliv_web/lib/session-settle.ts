/**
 * Stop-to-saved handoff. The browser reports "stopped" the moment the user presses Stop, but the relay is still flushing
 * the last utterance and sending its closing report, so the saved session can briefly still read as live (`ended_at`
 * empty) with its final line missing. The history page uses this to follow the session until the API says it ended.
 */
export type Settleable = { ended_at: number | null; transcript?: string[] };

export type SettleOptions<T> = {
  intervalMs?: number;
  /** stop waiting after this much time; a recording that is genuinely still live is simply returned as live */
  maxMs?: number;
  sleep?: (ms: number) => Promise<void>;
  onUpdate?: (s: T) => void;
  isCancelled?: () => boolean;
};

const realSleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** A finished session with text can be edited; a live one cannot (the API refuses with 409 session_live). */
export const isEditable = (s: Settleable | null | undefined): boolean => !!s && s.ended_at != null && (s.transcript?.length ?? 0) > 0;

export async function waitForEnded<T extends Settleable>(load: () => Promise<T>, opts: SettleOptions<T> = {}): Promise<T> {
  const { intervalMs = 2000, maxMs = 150_000, sleep = realSleep, onUpdate, isCancelled } = opts;
  let waited = 0;
  let last: T | undefined;
  let lastError: unknown;
  for (;;) {
    try {
      last = await load();
      lastError = undefined;
      if (isCancelled?.()) return last;
      onUpdate?.(last);
      if (last.ended_at != null) return last;
    } catch (e) {
      lastError = e;   // a dropped request while the relay is finishing must not abandon the wait
    }
    if (waited >= maxMs || isCancelled?.()) break;
    await sleep(intervalMs);
    waited += intervalMs;
  }
  if (last === undefined) throw lastError;
  return last;
}
