/// Helpers for the saved-transcript editor: one utterance per line in a single text field. Mirrors the API's rules
/// (and the website's scriptliv_web/lib/transcript-edit.ts): lines are trimmed, blank lines are dropped and an empty
/// transcript is refused. The API stays the authority; this only avoids a round trip for obvious problems.
const int maxTranscriptLineChars = 4000;

String toDraft(List<String> lines) => lines.join('\n');

List<String> fromDraft(String draft) => [
  for (final l in draft.split(RegExp(r'\r?\n')))
    if (l.trim().isNotEmpty) l.trim(),
];

bool isDirty(List<String> original, String draft) {
  final next = fromDraft(draft);
  if (next.length != original.length) return true;
  for (var i = 0; i < next.length; i++) {
    if (next[i] != original[i].trim()) return true;
  }
  return false;
}

/// A user-facing reason the draft cannot be saved, or null when it can.
String? draftProblem(String draft) {
  final lines = fromDraft(draft);
  if (lines.isEmpty) {
    return 'A transcript cannot be empty. Delete the transcript instead.';
  }
  if (lines.any((l) => l.length > maxTranscriptLineChars)) {
    return 'Each line can hold up to $maxTranscriptLineChars characters. Split the long line.';
  }
  return null;
}

/// A finished session with text can be edited; a live one cannot (the API refuses with 409 session_live).
bool isEditableSession(DateTime? endedAt, int lineCount) =>
    endedAt != null && lineCount > 0;
