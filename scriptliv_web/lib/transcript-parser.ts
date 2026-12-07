/** The closed set of reasons a relay-side "unclear" event can carry (core/protocol.py's
 * _VALID_UNCLEAR_REASONS). "unknown" covers a future server value this build doesn't recognize yet --
 * see docs/validation/UTTERANCE_RELIABILITY_DESIGN.md. */
export type UnclearReason = "too_short" | "too_quiet" | "decode_failed" | "timeout" | "connection" | "unknown";

const KNOWN_UNCLEAR_REASONS: ReadonlySet<string> = new Set(["too_short", "too_quiet", "decode_failed", "timeout", "connection"]);

function parseUnclearReason(raw: unknown): UnclearReason {
  return typeof raw === "string" && KNOWN_UNCLEAR_REASONS.has(raw) ? (raw as UnclearReason) : "unknown";
}

/**
 * Parses the relay wire protocol: `{"text": "...", "partial": true|false}` and `{"type": "ended"}`.
 * Partials arrive as incremental words and accumulate until the matching final, which replaces them.
 * Same semantics as the Flutter LiveTranscriptParser, so both clients show identical text.
 */
export interface ParserHandlers {
  onFinal: (text: string) => void;
  onPartial: (text: string) => void;
  onEnded: () => void;
  /** a better version of a line already delivered as a final; matched by its `original` text */
  onRefine?: (original: string, refined: string) => void;
  /** speech was detected but could not be transcribed (2026-12-09); never a final, never transcript text --
   * render a distinct, non-editable gap indicator, not fake transcript content. */
  onUnclear?: (seq: number, reason: UnclearReason) => void;
}

export class LiveTranscriptParser {
  private partialWords: string[] = [];

  reset() {
    this.partialWords = [];
  }

  parse(raw: string, h: ParserHandlers) {
    let data: unknown;
    try {
      data = JSON.parse(raw);
    } catch {
      return;
    }
    if (typeof data !== "object" || data === null) return;
    const d = data as { type?: string; text?: unknown; partial?: unknown; original?: unknown; refined?: unknown; seq?: unknown; reason?: unknown };
    if (d.type === "ended") {
      h.onEnded();
      return;
    }
    if (d.type === "refine") {
      // never a new line and never touches the live partial
      if (h.onRefine && typeof d.original === "string" && typeof d.refined === "string" && d.refined.trim()) h.onRefine(d.original, d.refined.trim());
      return;
    }
    if (d.type === "unclear") {
      // Has no "text" key by design (core/protocol.py), so a build predating this falls through to the
      // text/partial branch below and safely ignores it instead of crashing or misrendering it.
      if (h.onUnclear && typeof d.seq === "number") h.onUnclear(d.seq, parseUnclearReason(d.reason));
      return;
    }
    const text = typeof d.text === "string" ? d.text.trim() : "";
    if (!text) return;
    if (d.partial === true) {
      this.partialWords.push(text);
      h.onPartial(this.partialWords.join(" "));
    } else {
      this.partialWords = [];
      h.onPartial(""); // clear first so the partial is never shown next to its own final
      h.onFinal(text);
    }
  }
}
