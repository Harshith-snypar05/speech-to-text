import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { digest } from "../components/meeting-preparation-card";
import type { MeetingPreparationArtifactSection } from "../lib/types";

const ROOT = join(__dirname, "..");
const SRC = readFileSync(join(ROOT, "components/meeting-preparation-card.tsx"), "utf8");

const apiCalls = vi.hoisted(() => ({ list: [] as string[] }));
vi.mock("@/lib/api", async (orig) => {
  const real = await orig<typeof import("../lib/api")>();
  return {
    ...real,
    api: { ...real.api, getMeetingPreparation: (...a: unknown[]) => { apiCalls.list.push(JSON.stringify(a)); return new Promise(() => {}); } },
  };
});

describe("digest (pure)", () => {
  it("reports 'not generated yet' for an unavailable section", () => {
    expect(digest({ type: "executive_summary", available: false })).toBe("Not generated yet");
  });

  it("reports an item count for an available section with content", () => {
    const section: MeetingPreparationArtifactSection = { type: "decision_register", available: true, content: { decisions: [{}, {}] } };
    expect(digest(section)).toBe("2 items");
  });

  it("singularizes a count of one", () => {
    const section: MeetingPreparationArtifactSection = { type: "risks_blockers", available: true, content: { risks: [{}] } };
    expect(digest(section)).toBe("1 item");
  });

  it("reports zero distinctly from unavailable -- generated, but genuinely empty", () => {
    const section: MeetingPreparationArtifactSection = { type: "open_questions", available: true, content: { open_questions: [] } };
    expect(digest(section)).toBe("Generated -- nothing recorded");
  });

  it("marks a corrected section", () => {
    const section: MeetingPreparationArtifactSection = { type: "structured_notes", available: true, content: { topics: [{}] }, corrected: true };
    expect(digest(section)).toBe("1 item (edited)");
  });
});

describe("MeetingPreparationCard rendering", () => {
  afterEach(() => { apiCalls.list.length = 0; });

  it("initial static render shows the card shell and triggers no API call (data-fetch effects only run post-mount, never during SSR)", async () => {
    const { MeetingPreparationCard } = await import("../components/meeting-preparation-card");
    const html = renderToStaticMarkup(createElement(MeetingPreparationCard, { token: "tok", sessionId: "s1" }));
    expect(html).toContain("Meeting preparation");
    expect(apiCalls.list).toEqual([]);
  });
});

describe("source-level safety checks", () => {
  it("fetches with the real session-scoped call, correctly addressed", () => {
    expect(SRC).toMatch(/api\.getMeetingPreparation\(token,\s*sessionId\)/);
  });

  it("never writes to or calls Google Calendar from this component", () => {
    expect(SRC).not.toMatch(/listCalendarEvents|createEvent|updateEvent|deleteEvent|CalendarApi\./);
  });

  it("the previous-meeting-context limitation is rendered honestly, not papered over", () => {
    expect(SRC).toMatch(/previous_meeting_context\.available/);
    expect(SRC).toMatch(/Not available/);
  });
});
