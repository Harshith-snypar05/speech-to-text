import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:record_platform_interface/record_platform_interface.dart';
import 'package:st_transcribe/services/connection_status.dart';
import 'package:st_transcribe/services/transcription_client.dart';

/// Stand-in microphone with the real plugin's failure mode: once disposed, `stop` throws
/// `PlatformException(record, Recorder has not yet been created or has already been disposed.)`.
class FakeRecord extends RecordPlatform {
  final events = <String>[];
  bool recording = false;
  bool disposed = false;
  bool stopFails = false;
  StreamController<Uint8List>? _audio;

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
    events.add('startStream');
    return (_audio = StreamController<Uint8List>()).stream;
  }

  @override
  Future<String?> stop(String recorderId) async {
    if (disposed || stopFails) {
      throw PlatformException(code: 'record', message: 'Recorder has not yet been created or has already been disposed.');
    }
    recording = false;
    events.add('stop');
    await _audio?.close();
    return null;
  }

  @override
  Future<void> dispose(String recorderId) async {
    disposed = true;
    events.add('dispose');
  }

  @override
  Stream<RecordState> onStateChanged(String recorderId) => const Stream.empty();
  @override
  void setOnConfigChanged(String recorderId, void Function(RecordConfig config)? handler) {}
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  late HttpServer server;
  late FakeRecord mic;
  final sockets = <WebSocket>[];
  final closed = <Completer<void>>[];

  setUp(() async {
    mic = FakeRecord();
    RecordPlatform.instance = mic;
    sockets.clear();
    closed.clear();
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) async {
      final ws = await WebSocketTransformer.upgrade(req);
      final done = Completer<void>();
      sockets.add(ws);
      closed.add(done);
      ws.listen((_) {}, onDone: done.complete);
    });
  });
  tearDown(() async => server.close(force: true));

  TranscriptionClient newClient() => TranscriptionClient(wsUrl: 'ws://127.0.0.1:${server.port}', sessionId: 's1');

  Future<void> waitForSocket() async {
    for (var i = 0; i < 100 && sockets.isEmpty; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    expect(sockets, hasLength(1));
  }

  test('dispose() while recording (screen popped with Back) stops the mic first and closes the socket', () async {
    final client = newClient();
    await client.start();
    await waitForSocket();
    client.dispose(); // not awaited, exactly as State.dispose() calls it
    await closed.single.future.timeout(const Duration(seconds: 5), onTimeout: () => fail('socket stayed open: the session would stay live on the server'));
    expect(mic.events, ['startStream', 'stop', 'dispose'], reason: 'the recorder must be stopped before it is released');
  });

  test('a mic that fails to stop does not keep the socket open', () async {
    final client = newClient();
    await client.start();
    await waitForSocket();
    mic.stopFails = true;
    await client.stop();
    await closed.single.future.timeout(const Duration(seconds: 5), onTimeout: () => fail('socket stayed open after a failed mic stop'));
    expect(client.status, ConnectionStatus.stopped);
  });

  test('stop() then dispose() is safe, and concurrent stops share one run', () async {
    final client = newClient();
    await client.start();
    await waitForSocket();
    await Future.wait([client.stop(), client.stop()]);
    await client.dispose();
    await client.dispose();
    await closed.single.future.timeout(const Duration(seconds: 5));
    expect(mic.events.where((e) => e == 'stop'), hasLength(1));
    expect(mic.events.where((e) => e == 'dispose'), hasLength(1));
  });
}
