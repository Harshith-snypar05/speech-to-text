import 'dart:async';
import 'dart:math';

import 'package:web_socket_channel/web_socket_channel.dart';

import 'connection_status.dart';
import 'live_transcript_parser.dart';

/// The surface ViewerScreen actually depends on, extracted so tests can drive a fake implementation
/// instead of a real socket -- a real reconnect's timing (exponential backoff, real TCP handshake) is not
/// something a widget test should depend on to be deterministic.
abstract class ViewerClientBase {
  Stream<String> get onText;
  Stream<({String original, String refined})> get onRefine;
  Stream<({int seq, UnclearReason reason})> get onUnclear;
  Stream<String> get onPartial;
  Stream<ConnectionStatus> get onStatus;
  void connect();
  Future<void> retry();
  void dispose();
}

/// Read-only connection to a live-transcription session: no mic, no audio,
/// just the same text messages the speaker is receiving (including partial
/// word-by-word growth, same semantics as TranscriptionClient), plus a
/// [ConnectionStatus] stream distinguishing "the speaker ended the session"
/// from "we lost the connection and are retrying."
///
/// Reconnects automatically on an unexpected drop (exponential backoff,
/// capped retries). A clean `{"type": "ended"}` from the speaker is treated
/// as final -- no reconnect attempt, the session is genuinely over.
class ViewerClient implements ViewerClientBase {
  final String wsUrl;
  final String sessionId;
  final String? accessCode;
  final int maxRetries;
  final Duration connectTimeout;

  ViewerClient({
    required this.wsUrl,
    required this.sessionId,
    this.accessCode,
    this.maxRetries = 5,
    this.connectTimeout = const Duration(seconds: 8),
  });

  WebSocketChannel? _channel;
  StreamSubscription? _socketSub;
  final _textController = StreamController<String>.broadcast();
  final _partialController = StreamController<String>.broadcast();
  final _refineController = StreamController<({String original, String refined})>.broadcast();
  final _unclearController = StreamController<({int seq, UnclearReason reason})>.broadcast();
  final _statusController = StreamController<ConnectionStatus>.broadcast();
  final _parser = LiveTranscriptParser();

  ConnectionStatus _status = ConnectionStatus.connecting;
  bool _stopped = false;
  bool _ended = false;
  int _generation = 0;
  int _retryCount = 0;

  @override
  Stream<String> get onText => _textController.stream;

  /// A refined version of an already delivered line (match it by [original]); lines are never added or removed by it.
  @override
  Stream<({String original, String refined})> get onRefine => _refineController.stream;

  /// Speech was detected but could not be transcribed (2026-12-09): viewers see the gap too, so a shared
  /// transcript never appears complete when it isn't.
  @override
  Stream<({int seq, UnclearReason reason})> get onUnclear => _unclearController.stream;
  @override
  Stream<String> get onPartial => _partialController.stream;
  @override
  Stream<ConnectionStatus> get onStatus => _statusController.stream;
  ConnectionStatus get status => _status;

  void _setStatus(ConnectionStatus s) {
    _status = s;
    if (!_statusController.isClosed) _statusController.add(s);
  }

  @override
  void connect() {
    _stopped = false;
    _retryCount = 0;
    final myGen = ++_generation;
    _connect(myGen, isInitial: true);
  }

  Future<void> _connect(int myGen, {required bool isInitial}) async {
    if (myGen != _generation) return;
    _setStatus(isInitial ? ConnectionStatus.connecting : ConnectionStatus.reconnecting);
    final uri = Uri.parse(wsUrl).replace(queryParameters: {
      'role': 'viewer',
      'session': sessionId,
      if (accessCode != null) 'code': accessCode,
    });
    final channel = WebSocketChannel.connect(uri);
    try {
      await channel.ready.timeout(connectTimeout);
    } catch (_) {
      channel.sink.close().catchError((_) {});
      if (myGen != _generation) return;
      if (isInitial) {
        _setStatus(ConnectionStatus.backendUnavailable);
        return;
      }
      await _scheduleRetry(myGen);
      return;
    }
    if (myGen != _generation) {
      channel.sink.close().catchError((_) {});
      return;
    }
    await _socketSub?.cancel();
    _channel = channel;
    _retryCount = 0;
    _setStatus(ConnectionStatus.connected);
    _socketSub = channel.stream.listen(
      _onMessage,
      onDone: () => _onSocketGone(myGen),
      onError: (_) => _onSocketGone(myGen),
    );
  }

  void _onMessage(dynamic message) {
    if (message is! String) return;
    _parser.parse(
      message,
      onFinal: (text) {
        if (!_textController.isClosed) _textController.add(text);
      },
      onRefine: (original, refined) {
        if (!_refineController.isClosed) _refineController.add((original: original, refined: refined));
      },
      onUnclear: (seq, reason) {
        if (!_unclearController.isClosed) _unclearController.add((seq: seq, reason: reason));
      },
      onPartial: (text) {
        if (!_partialController.isClosed) _partialController.add(text);
      },
      onEnded: () {
        _ended = true;
        _setStatus(ConnectionStatus.speakerEnded);
      },
    );
  }

  void _onSocketGone(int myGen) {
    if (_stopped || _ended || myGen != _generation) return;
    final closeCode = _channel?.closeCode;
    if (closeCode == 4400 || closeCode == 4401) {
      _setStatus(ConnectionStatus.unauthorized);
      return;
    }
    _setStatus(ConnectionStatus.networkLost);
    _scheduleRetry(myGen);
  }

  Future<void> _scheduleRetry(int myGen) async {
    if (_stopped || _ended || myGen != _generation) return;
    if (_retryCount >= maxRetries) {
      _setStatus(ConnectionStatus.connectionFailed);
      return;
    }
    _retryCount++;
    _setStatus(ConnectionStatus.reconnecting);
    final delayMs = min(500 * pow(2, _retryCount - 1).toInt(), 10000);
    await Future.delayed(Duration(milliseconds: delayMs));
    if (_stopped || _ended || myGen != _generation) return;
    await _connect(myGen, isInitial: false);
  }

  /// Manually retry after retries were exhausted ([ConnectionStatus.connectionFailed]).
  @override
  Future<void> retry() async {
    if (_status != ConnectionStatus.connectionFailed) return;
    _retryCount = 0;
    await _connect(_generation, isInitial: false);
  }

  @override
  void dispose() {
    _stopped = true;
    _generation++;
    _socketSub?.cancel();
    _channel?.sink.close();
    _textController.close();
    _partialController.close();
    _refineController.close();
    _unclearController.close();
    _statusController.close();
  }
}
