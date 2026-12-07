import 'dart:convert';

/// The closed set of reasons a relay-side "unclear" event can carry (core/protocol.py's
/// _VALID_UNCLEAR_REASONS). An app can always fall back to a generic indicator for a value
/// it doesn't specifically recognize -- see docs/validation/UTTERANCE_RELIABILITY_DESIGN.md.
enum UnclearReason { tooShort, tooQuiet, decodeFailed, timeout, connection, unknown }

UnclearReason _parseUnclearReason(String? raw) {
  switch (raw) {
    case 'too_short':
      return UnclearReason.tooShort;
    case 'too_quiet':
      return UnclearReason.tooQuiet;
    case 'decode_failed':
      return UnclearReason.decodeFailed;
    case 'timeout':
      return UnclearReason.timeout;
    case 'connection':
      return UnclearReason.connection;
    default:
      return UnclearReason.unknown;
  }
}

/// Parses the relay wire protocol (`{"text": ..., "partial": bool}` /
/// `{"type": "ended"}`) into callbacks. Identical logic was previously
/// duplicated between TranscriptionClient and ViewerClient.
class LiveTranscriptParser {
  final List<String> _partialWords = [];

  void parse(
    String raw, {
    required void Function(String text) onFinal,
    required void Function(String text) onPartial,
    required void Function() onEnded,
    void Function(String original, String refined)? onRefine,
    void Function(int seq, UnclearReason reason)? onUnclear,
  }) {
    Map<String, dynamic> data;
    try {
      data = jsonDecode(raw) as Map<String, dynamic>;
    } catch (_) {
      return; // non-JSON or malformed message; ignore
    }
    if (data['type'] == 'ended') {
      onEnded();
      return;
    }
    if (data['type'] == 'refine') {
      // A later, better version of a line already delivered as a final. Never touches the live partial.
      final original = data['original'];
      final refined = data['refined'];
      if (onRefine != null && original is String && refined is String && refined.trim().isNotEmpty) {
        onRefine(original, refined.trim());
      }
      return;
    }
    if (data['type'] == 'unclear') {
      // Speech was detected but could not be transcribed (2026-12-09,
      // docs/validation/UTTERANCE_RELIABILITY_DESIGN.md). Never a final, never touches the live partial,
      // and -- critically -- never rendered as transcript text; the caller is expected to show a distinct,
      // non-editable gap indicator instead. Has no "text" key by design, so an app built before this existed
      // would already fall through to the text/partial branch below and safely ignore it.
      final seq = data['seq'];
      if (onUnclear != null && seq is int) {
        onUnclear(seq, _parseUnclearReason(data['reason'] as String?));
      }
      return;
    }
    final text = (data['text'] as String?)?.trim();
    if (text == null || text.isEmpty) return;
    if (data['partial'] == true) {
      _partialWords.add(text);
      onPartial(_partialWords.join(' '));
    } else {
      _partialWords.clear();
      onPartial('');
      onFinal(text);
    }
  }
}
