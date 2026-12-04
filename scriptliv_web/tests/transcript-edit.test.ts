import { describe, expect, it } from "vitest";
import { MAX_LINE_CHARS, draftProblem, fromDraft, isDirty, toDraft } from "../lib/transcript-edit";

describe("transcript editor helpers", () => {
  it("round-trips lines through the draft", () => {
    const lines = ["Hello there.", "How are you?"];
    expect(fromDraft(toDraft(lines))).toEqual(lines);
  });

  it("trims, drops blank lines and accepts CRLF", () => {
    expect(fromDraft("  a  \r\n\r\n   \r\nb\n")).toEqual(["a", "b"]);
  });

  it("is not dirty when only whitespace or blank lines changed", () => {
    expect(isDirty(["a", "b"], "a\n\n b ")).toBe(false);
  });

  it("is dirty on edited text, a removed line or an added line", () => {
    expect(isDirty(["a", "b"], "a\nB")).toBe(true);
    expect(isDirty(["a", "b"], "a")).toBe(true);
    expect(isDirty(["a", "b"], "a\nb\nc")).toBe(true);
  });

  it("refuses an empty transcript and over-long lines, mirroring the API", () => {
    expect(draftProblem("  \n ")).toMatch(/cannot be empty/);
    expect(draftProblem("x".repeat(MAX_LINE_CHARS + 1))).toMatch(/up to 4000/);
    expect(draftProblem("x".repeat(MAX_LINE_CHARS))).toBeNull();
    expect(draftProblem("fine")).toBeNull();
  });
});
