import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:st_transcribe/screens/viewer_screen.dart';
import 'package:st_transcribe/services/connection_status.dart';
import 'package:st_transcribe/services/live_transcript_parser.dart';
import 'package:st_transcribe/services/viewer_client.dart';

/// Drives ViewerScreen through its ViewerClientBase seam instead of a real socket: the relay's
/// full-history replay on every new connection (including a reconnect to the same session) is what the
/// owner review flagged as a duplication risk, so this fakes exactly that sequence deterministically.
class _FakeViewerClient implements ViewerClientBase {
  final _text = StreamController<String>.broadcast();
  final _refine = StreamController<({String original, String refined})>.broadcast();
  final _unclear = StreamController<({int seq, UnclearReason reason})>.broadcast();
  final _partial = StreamController<String>.broadcast();
  final _status = StreamController<ConnectionStatus>.broadcast();
  int connectCalls = 0;

  @override
  Stream<String> get onText => _text.stream;
  @override
  Stream<({String original, String refined})> get onRefine => _refine.stream;
  @override
  Stream<({int seq, UnclearReason reason})> get onUnclear => _unclear.stream;
  @override
  Stream<String> get onPartial => _partial.stream;
  @override
  Stream<ConnectionStatus> get onStatus => _status.stream;

  @override
  void connect() => connectCalls++;
  @override
  Future<void> retry() async {}
  @override
  void dispose() {
    _text.close();
    _refine.close();
    _unclear.close();
    _partial.close();
    _status.close();
  }

  void finalText(String t) => _text.add(t);
  void unclear(int seq) => _unclear.add((seq: seq, reason: UnclearReason.tooShort));
  void status(ConnectionStatus s) => _status.add(s);
  void refine(String original, String refined) => _refine.add((original: original, refined: refined));
}

void main() {
  String shownText(WidgetTester t) {
    final finder = find.descendant(of: find.byType(SingleChildScrollView), matching: find.byType(Text));
    return t.widget<Text>(finder).textSpan!.toPlainText();
  }

  testWidgets('a reconnect that replays full history does not duplicate finals or unclear markers', (tester) async {
    final client = _FakeViewerClient();
    await tester.pumpWidget(MaterialApp(home: ViewerScreen(sessionId: 's1', testClient: client)));
    await tester.pump();
    expect(client.connectCalls, 1);

    client.status(ConnectionStatus.connecting);
    await tester.pump();
    client.status(ConnectionStatus.connected);
    client.finalText('hello');
    client.unclear(0);
    await tester.pump();
    expect(shownText(tester), 'hello [inaudible]');

    // A dropped connection: the relay/client stack reports this via networkLost then reconnecting.
    client.status(ConnectionStatus.networkLost);
    client.status(ConnectionStatus.reconnecting);
    await tester.pump();
    expect(shownText(tester), 'hello [inaudible]', reason: 'still showing the last known-good transcript while reconnecting');

    // The relay always replays the SAME full history on a fresh connection to the same session, then
    // continues with anything new. ViewerClient forwards every message faithfully -- it does not dedup --
    // so the screen itself must reset right at ConnectionStatus.connected, before this replay arrives.
    client.status(ConnectionStatus.connected);
    client.finalText('hello');
    client.unclear(0);
    client.finalText('world');
    await tester.pump();

    expect(
      shownText(tester),
      'hello [inaudible] world',
      reason: 'replayed history must reset, not duplicate, what the previous connection already showed',
    );
  });

  testWidgets('a refine after a reconnect only matches the post-reset transcript', (tester) async {
    final client = _FakeViewerClient();
    await tester.pumpWidget(MaterialApp(home: ViewerScreen(sessionId: 's1', testClient: client)));
    await tester.pump();

    client.status(ConnectionStatus.connected);
    client.finalText('stale line');
    await tester.pump();

    client.status(ConnectionStatus.reconnecting);
    await tester.pump();
    client.status(ConnectionStatus.connected); // reset happens here
    await tester.pump();
    client.finalText('fresh line');
    await tester.pump();
    expect(shownText(tester), 'fresh line');

    client.refine('fresh line', 'fresh line, refined');
    await tester.pump();
    await tester.pump();
    expect(shownText(tester), 'fresh line, refined');
  });
}
