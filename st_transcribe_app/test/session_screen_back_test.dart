import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:record_platform_interface/record_platform_interface.dart';
import 'package:st_transcribe/screens/session_screen.dart';
import 'package:st_transcribe/services/app_settings.dart';
import 'package:st_transcribe/theme.dart';

class _FakeMic extends RecordPlatform {
  bool recording = false;
  bool disposed = false;
  final stops = <String>[];
  @override
  Future<void> create(String recorderId) async {}
  @override
  Future<bool> hasPermission(String recorderId, {bool request = true}) async => true;
  @override
  Future<bool> isRecording(String recorderId) async => recording;
  @override
  Future<bool> isPaused(String recorderId) async => false;
  @override
  Future<Stream<Uint8List>> startStream(String recorderId, RecordConfig config) async {
    recording = true;
    return StreamController<Uint8List>().stream;
  }

  @override
  Future<String?> stop(String recorderId) async {
    if (disposed) throw PlatformException(code: 'record', message: 'Recorder has not yet been created or has already been disposed.');
    recording = false;
    stops.add('stop');
    return null;
  }

  @override
  Future<void> dispose(String recorderId) async => disposed = true;
  @override
  Stream<RecordState> onStateChanged(String recorderId) => const Stream.empty();
  @override
  void setOnConfigChanged(String recorderId, void Function(RecordConfig config)? handler) {}
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// The recording screen has an endless pulse animation, so pumpAndSettle never finishes: step the clock instead.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 300));
  }
}

void main() {
  late HttpServer server;
  late _FakeMic mic;
  final connected = <WebSocket>[];
  final closes = <Completer<void>>[];

  setUp(() async {
    HttpOverrides.global = null; // flutter_test blocks real HTTP/WebSocket traffic by default; this test talks to a loopback server
    mic = _FakeMic();
    RecordPlatform.instance = mic;
    connected.clear();
    closes.clear();
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) async {
      final ws = await WebSocketTransformer.upgrade(req);
      final c = Completer<void>();
      connected.add(ws);
      closes.add(c);
      ws.listen((_) {}, onDone: c.complete);
    });
    AppSettings.backendUrl.value = 'ws://127.0.0.1:${server.port}';
    AppSettings.preventAutoLock.value = false;
  });
  tearDown(() async => server.close(force: true));

  /// Home -> (push) recording screen, as the app does, so Back has somewhere to go.
  Future<void> openRecording(WidgetTester tester) async {
    await tester.pumpWidget(MaterialApp(
      theme: appTheme,
      home: Builder(
        builder: (ctx) => Scaffold(
          body: Center(
            child: TextButton(
              key: const Key('open'),
              onPressed: () => Navigator.of(ctx).push(MaterialPageRoute(builder: (_) => const SessionScreen())),
              child: const Text('Home'),
            ),
          ),
        ),
      ),
    ));
    await tester.tap(find.byKey(const Key('open')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('mic_button')));
    // real sockets: alternate real time (network) with fake-clock pumps (the screen's own futures)
    for (var i = 0; i < 100 && find.byKey(const Key('end_session_button')).evaluate().isEmpty; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.pump(const Duration(milliseconds: 20));
    }
    expect(connected, hasLength(1));
    expect(find.byKey(const Key('end_session_button')), findsOneWidget);
  }

  testWidgets('Back during a recording asks first; "Keep recording" changes nothing', (tester) async {
    await openRecording(tester);
    await tester.binding.handlePopRoute();
    await settle(tester);
    expect(find.text('End this session?'), findsOneWidget);
    await tester.tap(find.byKey(const Key('keep_recording_button')));
    await settle(tester);
    expect(find.text('End this session?'), findsNothing);
    expect(find.byType(SessionScreen), findsOneWidget);
    expect(find.byKey(const Key('end_session_button')), findsOneWidget);
    expect(mic.recording, isTrue);
    expect(closes.single.isCompleted, isFalse);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Back then "End session" stops the mic, closes the socket and returns Home without errors', (tester) async {
    await openRecording(tester);
    await tester.binding.handlePopRoute();
    await settle(tester);
    await tester.tap(find.byKey(const Key('confirm_end_session_button')));
    for (var i = 0; i < 250 && find.byType(SessionScreen).evaluate().isNotEmpty; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.pump(const Duration(milliseconds: 20));
    }
    await tester.runAsync(() => closes.single.future.timeout(const Duration(seconds: 5), onTimeout: () => fail('socket stayed open')));
    await settle(tester);
    expect(find.byType(SessionScreen), findsNothing);
    expect(find.text('Home'), findsOneWidget);
    expect(mic.stops, ['stop']);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Back with no recording just leaves', (tester) async {
    await tester.pumpWidget(MaterialApp(
      theme: appTheme,
      home: Builder(
        builder: (ctx) => Scaffold(
          body: TextButton(key: const Key('open'), onPressed: () => Navigator.of(ctx).push(MaterialPageRoute(builder: (_) => const SessionScreen())), child: const Text('Home')),
        ),
      ),
    ));
    await tester.tap(find.byKey(const Key('open')));
    await settle(tester);
    await tester.binding.handlePopRoute();
    await settle(tester);
    expect(find.text('End this session?'), findsNothing);
    expect(find.byType(SessionScreen), findsNothing);
  });
}
