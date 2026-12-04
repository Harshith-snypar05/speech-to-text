import { describe, expect, it } from "vitest";
import { isEditable, waitForEnded } from "../lib/session-settle";
import { fromDraft, isDirty, toDraft } from "../lib/transcript-edit";

type S = { ended_at: number | null; transcript: string[] };
const live = (...t: string[]): S => ({ ended_at: null, transcript: t });
const done = (...t: string[]): S => ({ ended_at: 100, transcript: t });

/** loads each scripted response in turn, then repeats the last one; an Error entry makes that request fail */
function script(...steps: (S | Error)[]) {
  let i = 0;
  const calls = { n: 0 };
  return { calls, load: async () => { calls.n++; const s = steps[Math.min(i++, steps.length - 1)]; if (s instanceof Error) throw s; return s; } };
}
const clock = () => { const slept: number[] = []; return { slept, sleep: async (ms: number) => { slept.push(ms); } }; };

describe("stop -> final save -> history -> edit eligibility", () => {
  it("a session that is still finalizing is not editable, then becomes editable with its last line", async () => {
    const api = script(live("Hello there."), live("Hello there."), done("Hello there.", "That was the last sentence."));
    const c = clock();
    const seen: S[] = [];
    const final = await waitForEnded(api.load, { intervalMs: 500, sleep: c.sleep, onUpdate: (s) => seen.push(s) });

    expect(isEditable(seen[0])).toBe(false);            // history opened right after Stop: relay still flushing
    expect(seen[0].transcript).toEqual(["Hello there."]);
    expect(c.slept).toEqual([500, 500]);                // polled until the closing report landed
    expect(final.ended_at).not.toBeNull();
    expect(final.transcript).toEqual(["Hello there.", "That was the last sentence."]);   // the final utterance was not lost
    expect(isEditable(final)).toBe(true);

    // the editor opens on the full saved text and an edit is a real change
    const draft = toDraft(final.transcript);
    expect(isDirty(final.transcript, draft)).toBe(false);
    expect(fromDraft(draft.replace("last", "final"))).toEqual(["Hello there.", "That was the final sentence."]);
  });

  it("an already finished session needs no waiting", async () => {
    const api = script(done("a"));
    const c = clock();
    expect((await waitForEnded(api.load, { sleep: c.sleep })).ended_at).toBe(100);
    expect(api.calls.n).toBe(1);
    expect(c.slept).toEqual([]);
  });

  it("a recording that really is still live is returned as live once the wait runs out", async () => {
    const api = script(live("a"));
    const c = clock();
    const r = await waitForEnded(api.load, { intervalMs: 1000, maxMs: 3000, sleep: c.sleep });
    expect(r.ended_at).toBeNull();
    expect(isEditable(r)).toBe(false);
    expect(c.slept).toEqual([1000, 1000, 1000]);
  });

  it("a dropped request while finishing does not abandon the wait", async () => {
    const api = script(live("a"), new Error("network"), done("a", "b"));
    const r = await waitForEnded(api.load, { sleep: clock().sleep });
    expect(r.transcript).toEqual(["a", "b"]);
  });

  it("gives up with the error when nothing ever loaded", async () => {
    const api = script(new Error("network"));
    await expect(waitForEnded(api.load, { intervalMs: 1, maxMs: 2, sleep: clock().sleep })).rejects.toThrow("network");
  });

  it("stops polling and reports nothing once the page has gone away", async () => {
    const api = script(live("a"));
    let cancelled = false;
    const seen: S[] = [];
    const c = clock();
    const sleep = async (ms: number) => { await c.sleep(ms); cancelled = true; };
    await waitForEnded(api.load, { sleep, isCancelled: () => cancelled, onUpdate: (s) => seen.push(s) });
    expect(seen).toHaveLength(1);
    expect(api.calls.n).toBe(2);
  });

  it("empty finished sessions are not editable (nothing to edit)", () => {
    expect(isEditable(done())).toBe(false);
    expect(isEditable(null)).toBe(false);
  });
});
