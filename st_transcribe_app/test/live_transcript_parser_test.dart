import 'package:flutter_test/flutter_test.dart';
import 'package:st_transcribe/services/live_transcript_parser.dart';

void main() {
  late LiveTranscriptParser parser;
  late List<String> finals;
  late List<String> partials;
  late int endedCount;
  late List<String> refines;
  late List<String> unclears;

  void parse(String raw) {
    parser.parse(
      raw,
      onFinal: finals.add,
      onPartial: partials.add,
      onEnded: () => endedCount++,
      onRefine: (o, r) => refines.add('$o=>$r'),
      onUnclear: (seq, reason) => unclears.add('$seq:${reason.name}'),
    );
  }

  setUp(() {
    parser = LiveTranscriptParser();
    finals = [];
    partials = [];
    endedCount = 0;
    refines = [];
    unclears = [];
  });

  test('final message with partial:false triggers onFinal and clears partial', () {
    parse('{"text": "hello world", "partial": false}');
    expect(finals, ['hello world']);
    expect(partials, ['']); // partial is cleared right before the final fires
  });

  test('final message with no partial key defaults to final (defensive -- the relay always sends it explicitly now)', () {
    parse('{"text": "hello world"}');
    expect(finals, ['hello world']);
  });

  test('partial messages accumulate word-by-word, not replace', () {
    parse('{"text": "hello", "partial": true}');
    parse('{"text": "world", "partial": true}');
    expect(partials, ['hello', 'hello world']);
    expect(finals, isEmpty);
  });

  test('final after partials resets the partial accumulator for the next utterance', () {
    parse('{"text": "hello", "partial": true}');
    parse('{"text": "world", "partial": true}');
    parse('{"text": "hello world", "partial": false}');
    parse('{"text": "next", "partial": true}');
    expect(partials.last, 'next'); // not "hello worldnext" or similar leakage
  });

  test('ended message triggers onEnded, not onFinal/onPartial', () {
    parse('{"type": "ended"}');
    expect(endedCount, 1);
    expect(finals, isEmpty);
    expect(partials, isEmpty);
  });

  test('empty text is ignored', () {
    parse('{"text": "", "partial": true}');
    parse('{"text": "   ", "partial": false}');
    expect(finals, isEmpty);
    expect(partials, isEmpty);
  });

  test('malformed JSON is silently ignored, not thrown', () {
    expect(() => parse('not json at all'), returnsNormally);
    expect(finals, isEmpty);
    expect(partials, isEmpty);
  });

  test('message missing text field is ignored', () {
    parse('{"foo": "bar"}');
    expect(finals, isEmpty);
    expect(partials, isEmpty);
  });

  test('text is trimmed', () {
    parse('{"text": "  hello  ", "partial": false}');
    expect(finals, ['hello']);
  });

  test('refine message reports original and refined and never becomes a final or touches the partial', () {
    parse('{"text": "hello", "partial": true}');
    parse('{"type": "refine", "seq": 0, "original": "hello there", "refined": "Hello, there."}');
    expect(refines, ['hello there=>Hello, there.']);
    expect(finals, isEmpty);
    expect(partials, ['hello']); // the live partial is untouched
  });

  test('malformed refine messages are ignored', () {
    parse('{"type": "refine", "original": "a"}');
    parse('{"type": "refine", "original": "a", "refined": "  "}');
    parse('{"type": "refine", "original": 1, "refined": "b"}');
    expect(refines, isEmpty);
    expect(finals, isEmpty);
  });

  // --- Utterance-loss visibility (2026-12-09, docs/validation/UTTERANCE_RELIABILITY_DESIGN.md) -----------

  test('unclear message reports seq and reason, never becomes a final or touches the partial', () {
    parse('{"text": "hello", "partial": true}');
    parse('{"type": "unclear", "seq": 3, "reason": "too_short"}');
    expect(unclears, ['3:tooShort']);
    expect(finals, isEmpty);
    expect(partials, ['hello']); // the live partial is untouched, same as refine
  });

  test('unclear message recognizes every documented reason', () {
    parse('{"type": "unclear", "seq": 1, "reason": "too_short"}');
    parse('{"type": "unclear", "seq": 2, "reason": "too_quiet"}');
    parse('{"type": "unclear", "seq": 3, "reason": "decode_failed"}');
    parse('{"type": "unclear", "seq": 4, "reason": "timeout"}');
    parse('{"type": "unclear", "seq": 5, "reason": "connection"}');
    expect(unclears, ['1:tooShort', '2:tooQuiet', '3:decodeFailed', '4:timeout', '5:connection']);
  });

  test('unclear message with an unrecognized reason still fires with UnclearReason.unknown', () {
    // forward-compatible: a server adding a new reason the app doesn't know yet must not be dropped silently
    parse('{"type": "unclear", "seq": 1, "reason": "something_new"}');
    expect(unclears, ['1:unknown']);
  });

  test('unclear message missing seq is ignored, not thrown', () {
    expect(() => parse('{"type": "unclear", "reason": "too_short"}'), returnsNormally);
    expect(unclears, isEmpty);
  });

  test('an app without onUnclear support safely ignores the message (pre-existing-client compatibility)', () {
    // no onUnclear callback wired up at all -- must not throw, must not be misrendered as a final
    expect(
      () => parser.parse(
        '{"type": "unclear", "seq": 1, "reason": "too_short"}',
        onFinal: finals.add,
        onPartial: partials.add,
        onEnded: () => endedCount++,
      ),
      returnsNormally,
    );
    expect(finals, isEmpty);
    expect(partials, isEmpty);
  });
}
