import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import { isJustStopped, liveNotice, mergeSession, stoppedSessionHref } from "../lib/session-state";
import type { SessionItem } from "../lib/types";

const LINES = ["Hello there.", "This is the second line."];
const onScreen: SessionItem = { session_id: "s1", title: "Standup", started_at: 1, ended_at: 50, sharing: false, share_url: null, transcript: LINES };

/** exactly what the API returns from share / unshare / rename: header fields, no `transcript` key */
const headerOnly = (over: Partial<SessionItem>): SessionItem => ({ session_id: "s1", title: "Standup", started_at: 1, ended_at: 50, sharing: false, share_url: null, ...over });

afterEach(() => vi.unstubAllGlobals());

function stubFetch(body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } })));
}

describe("D1: share / unshare / rename responses never wipe the transcript on screen", () => {
  it("Create link keeps the transcript and adopts the new share state", async () => {
    stubFetch(headerOnly({ sharing: true, share_url: "http://x/s/tok" }));
    const r = await api.share("t", "s1");
    expect(r.transcript).toBeUndefined();              // the API really omits it
    const next = mergeSession(onScreen, r);
    expect(next.transcript).toEqual(LINES);
    expect(next.sharing).toBe(true);
    expect(next.share_url).toBe("http://x/s/tok");
  });

  it("Stop sharing keeps the transcript and clears the share state", async () => {
    stubFetch(headerOnly({ sharing: false, share_url: null }));
    const r = await api.unshare("t", "s1");
    const next = mergeSession({ ...onScreen, sharing: true, share_url: "http://x/s/tok" }, r);
    expect(next.transcript).toEqual(LINES);
    expect(next.sharing).toBe(false);
    expect(next.share_url).toBeNull();
  });

  it("rename keeps the transcript and adopts the new title", async () => {
    stubFetch(headerOnly({ title: "Weekly sync" }));
    const r = await api.renameSession("t", "s1", "Weekly sync");
    const next = mergeSession(onScreen, r);
    expect(next.transcript).toEqual(LINES);
    expect(next.title).toBe("Weekly sync");
  });

  it("Export text and Edit text stay available: the merged session still has lines", () => {
    const next = mergeSession(onScreen, headerOnly({ sharing: true, share_url: "u" }));
    expect((next.transcript ?? []).length).toBeGreaterThan(0);
    expect(next.ended_at).not.toBeNull();
  });

  it("a response that does carry a transcript (load, poll, edit-save) replaces it, even with an empty one", () => {
    expect(mergeSession(onScreen, { ...onScreen, transcript: ["Edited."] }).transcript).toEqual(["Edited."]);
    expect(mergeSession(onScreen, { ...onScreen, transcript: [] }).transcript).toEqual([]);
  });

  it("with nothing on screen yet the response is used as is", () => {
    const r = headerOnly({ title: "x" });
    expect(mergeSession(null, r)).toBe(r);
  });

  it("does not mutate the previous state", () => {
    const before = JSON.stringify(onScreen);
    mergeSession(onScreen, headerOnly({ title: "y" }));
    expect(JSON.stringify(onScreen)).toBe(before);
  });
});

describe("D2: a recording that is going is not described as 'finishing'", () => {
  it("opened any other way (history list, shared link, reload): still recording", () => {
    const n = liveNotice(false);
    expect(n.status).toBe("Still recording. You can edit once it stops.");
    expect(n.title).toBe("Still recording");
    expect(n.body).not.toMatch(/finishing|last of your recording/i);
    expect(isJustStopped("")).toBe(false);
    expect(isJustStopped("?other=1")).toBe(false);
    expect(isJustStopped("?stopped=0")).toBe(false);
  });

  it("opened from the Record page right after Stop: finishing up", () => {
    const n = liveNotice(true);
    expect(n.status).toBe("Finishing up. You can edit in a moment.");
    expect(n.title).toBe("Finishing up");
    expect(isJustStopped("?stopped=1")).toBe(true);
  });

  it("the Record page link carries the hint and the id is escaped", () => {
    const href = stoppedSessionHref("abc-123");
    expect(href).toBe("/app/history/abc-123?stopped=1");
    expect(isJustStopped(href.split("?")[1] ? "?" + href.split("?")[1] : "")).toBe(true);
    expect(stoppedSessionHref("a/b")).toBe("/app/history/a%2Fb?stopped=1");
  });
});
