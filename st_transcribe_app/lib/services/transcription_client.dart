import 'dart:async';
import 'dart:math';
import 'dart:typed_data';

import 'package:record/record.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'connection_status.dart';
import 'live_transcript_parser.dart';

/// Streams mic audio to a live-transcription backend over WebSocket and
/// exposes the resulting text as two streams, plus a [ConnectionStatus]
/// stream so the UI always knows why transcription isn't flowing instead
/// of just going silent. Matches the protocol spoken by relays/*.py: raw
/// 16kHz mono PCM16 binary frames in, `{"text": "...", "partial": true}`
/// JSON messages out.
///
/// Reconnects automatically on an unexpected drop (exponential backoff,
/// capped retries) -- the mic keeps capturing throughout so recording
/// never visibly stops, but audio generated during the gap is not
/// buffered or replayed; it's genuinely lost, and [onStatus] reports
/// [ConnectionStatus.reconnecting] for the UI to say so rather than
/// pretending nothing happened.
class TranscriptionClient {
  final String wsUrl;
  final String sessionId;
  final String? micDeviceId;
  final String? accessCode;
  final String? authToken;
  final int maxRetries;
  final Duration connectTimeout;

  TranscriptionClient({
    required this.wsUrl,
    required this.sessionId,
    this.micDeviceId,
    this.accessCode,
    this.authToken,
    this.maxRetries = 5,
    this.connectTimeout = const Duration(seconds: 8),
  });

  final AudioRecorder _recorder = AudioRecorder();
  WebSocketChannel? _channel;
  StreamSubscription<List<int>>? _audioSub;
  StreamSubscription? _socketSub;
  final _textController = StreamController<String>.broadcast();
  final _partialController = StreamController<String>.broadcast();
  final _refineController = StreamController<({String original, String refined})>.broadcast();
  final _unclearController = StreamController<({int seq, UnclearReason reason})>.broadcast();
  final _statusController = StreamController<ConnectionStatus>.broadcast();
  final _levelController = StreamController<double>.broadcast();
  final _parser = LiveTranscriptParser();

  ConnectionStatus _status = ConnectionStatus.connecting;
  String _currentPartial = '';
  bool _userStopped = false;
  bool _paused = false;
  int _generation = 0;
  int _retryCount = 0;

  /// Each completed utterance from the backend (not a running buffer --
  /// callers accumulate if they want the full transcript).
  Stream<String> get onText => _textController.stream;

  /// A refined version of an already delivered line (match it by [original]); lines are never added or removed by it.
  Stream<({String original, String refined})> get onRefine => _refineController.stream;

  /// Speech was detected but could not be transcribed (2026-12-09). Never a final, never transcript text --
  /// render a distinct, non-editable gap indicator at this point in the transcript.
  Stream<({int seq, UnclearReason reason})> get onUnclear => _unclearController.stream;

  /// The current in-progress utterance, growing word-by-word. Clears
  /// (empty string) right before the matching final lands on [onText].
  Stream<String> get onPartial => _partialController.stream;

  /// Real microphone level, 0..1 (RMS of each captured PCM16 chunk). Drives the waveform; never synthetic.
  Stream<double> get onLevel => _levelController.stream;

  /// Connection lifecycle -- drives the UI's status indicator.
  Stream<ConnectionStatus> get onStatus => _statusController.stream;
  ConnectionStatus get status => _status;

  void _setStatus(ConnectionStatus s) {
    _status = s;
    if (!_statusController.isClosed) _statusController.add(s);
  }

  Future<void> start() async {
    if (!await _recorder.hasPermission()) {
      throw StateError('Microphone permission denied');
    }
    _userStopped = false;
    _retryCount = 0;
    final myGen = ++_generation;
    await _connect(myGen, isInitial: true);

    InputDevice? device;
    if (micDeviceId != null) {
      final devices = await _recorder.listInputDevices().catchError((_) => <InputDevice>[]);
      for (final d in devices) {
        if (d.id == micDeviceId) {
          device = d;
          break;
        }
      }
      // If the saved device id isn't found (unplugged, permissions
      // changed), device stays null and the platform default is used --
      // silently falling back rather than failing the whole session.
    }

    final audioStream = await _recorder.startStream(RecordConfig(
      encoder: AudioEncoder.pcm16bits,
      sampleRate: 16000,
      numChannels: 1,
      device: device,
    ));
    _audioSub = audioStream.listen((chunk) {
      // While paused nothing is sent, so the relay meters no audio and no minutes are used.
      if (_paused) return;
      _channel?.sink.add(chunk);
      if (!_levelController.isClosed) _levelController.add(pcm16Rms(chunk));
    });
  }

  bool get isPaused => _paused;

  /// Stops sending audio (the session and its viewers stay connected). A short stretch of silence is sent first
  /// so the relay closes any sentence still in flight instead of leaving it stuck as a partial.
  Future<void> pause() async {
    if (_paused || _userStopped) return;
    _channel?.sink.add(Uint8List(_pauseFlushBytes));
    _paused = true;
    if (!_levelController.isClosed) _levelController.add(0);
    try {
      await _recorder.pause();
    } catch (_) {
      // Some platforms cannot pause a stream; chunks are already dropped above, which is what matters.
    }
  }

  Future<void> resume() async {
    if (!_paused || _userStopped) return;
    try {
      await _recorder.resume();
    } catch (_) {}
    _paused = false;
  }

  // 0.8 s of 16 kHz mono PCM16 silence.
  static const _pauseFlushBytes = 16000 * 2 * 8 ~/ 10;

  Future<void> _connect(int myGen, {required bool isInitial}) async {
    if (myGen != _generation) return; // superseded by a newer start()/retry
    _setStatus(isInitial ? ConnectionStatus.connecting : ConnectionStatus.reconnecting);
    final uri = Uri.parse(wsUrl).replace(queryParameters: {
      'role': 'speaker',
      'session': sessionId,
      if (accessCode != null) 'code': accessCode,
      if (authToken != null) 'token': authToken!,
    });
    final channel = WebSocketChannel.connect(uri);
    try {
      await channel.ready.timeout(connectTimeout);
    } catch (_) {
      channel.sink.close().catchError((_) {});
      if (myGen != _generation) return;
      if (isInitial) {
        _setStatus(ConnectionStatus.backendUnavailable);
        rethrow;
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
        _currentPartial = '';
        if (!_textController.isClosed) _textController.add(text);
      },
      onRefine: (original, refined) {
        if (!_refineController.isClosed) _refineController.add((original: original, refined: refined));
      },
      onUnclear: (seq, reason) {
        if (!_unclearController.isClosed) _unclearController.add((seq: seq, reason: reason));
      },
      onPartial: (text) {
        _currentPartial = text;
        if (!_partialController.isClosed) _partialController.add(text);
      },
      onEnded: () {}, // the relay never sends "ended" back to the speaker itself
    );
  }

  /// Reason text of the last relay close (e.g. `quota_exhausted`, `allowance_reserved`, `payment_required`).
  String? closeReason;

  void _onSocketGone(int myGen) {
    if (_userStopped || myGen != _generation) return;
    final closeCode = _channel?.closeCode;
    closeReason = _channel?.closeReason;
    if (closeCode == 4402) {
      _setStatus(ConnectionStatus.outOfMinutes);
      return;
    }
    if (closeCode == 4403) {
      _setStatus(ConnectionStatus.emailNotVerified);
      return;
    }
    if (closeCode == 4409) {
      _setStatus(ConnectionStatus.superseded);
      return;
    }
    if (closeCode == 4400 || closeCode == 4401) {
      // Server rejected the connection outright (bad access code /
      // malformed params) -- retrying with the same credentials would
      // just fail again, so this is terminal, not a network blip.
      _setStatus(ConnectionStatus.unauthorized);
      return;
    }
    _setStatus(ConnectionStatus.networkLost);
    _scheduleRetry(myGen);
  }

  Future<void> _scheduleRetry(int myGen) async {
    if (_userStopped || myGen != _generation) return;
    if (_retryCount >= maxRetries) {
      _setStatus(ConnectionStatus.connectionFailed);
      return;
    }
    _retryCount++;
    _setStatus(ConnectionStatus.reconnecting);
    final delayMs = min(500 * pow(2, _retryCount - 1).toInt(), 10000);
    await Future.delayed(Duration(milliseconds: delayMs));
    if (_userStopped || myGen != _generation) return;
    await _connect(myGen, isInitial: false);
  }

  /// Manually retry after retries were exhausted ([ConnectionStatus.connectionFailed]).
  Future<void> retry() async {
    if (_status != ConnectionStatus.connectionFailed) return;
    _retryCount = 0;
    await _connect(_generation, isInitial: false);
  }

  Future<void>? _stopping;
  bool _disposed = false;

  /// Ends the session: stops the mic, then closes the socket so the server sees the speaker leave. Safe to call more
  /// than once or while a stop is already running (callers share the one in-flight stop).
  Future<void> stop() => _stopping ??= _stopOnce().whenComplete(() => _stopping = null);

  Future<void> _stopOnce() async {
    _userStopped = true;
    _paused = false;
    _generation++; // invalidate any in-flight retry/connect attempt
    await _audioSub?.cancel();
    _audioSub = null;
    try {
      if (await _recorder.isRecording() || await _recorder.isPaused()) await _recorder.stop();
    } catch (_) {
      // The mic is already gone. That must never stop the socket below from closing, or the session
      // stays open on the server with nobody speaking.
    }
    // Grace period: only if an utterance is genuinely mid-flight. Closing
    // instantly would race the relay's pause-triggered flush and lose the
    // speaker's own last sentence (it still reaches viewers via broadcast,
    // just not the speaker's own saved transcript).
    if (_channel != null && _currentPartial.isNotEmpty) {
      final gotFinal = Completer<void>();
      final sub = _textController.stream.listen((_) {
        if (!gotFinal.isCompleted) gotFinal.complete();
      });
      await Future.any([gotFinal.future, Future.delayed(const Duration(seconds: 2))]);
      await sub.cancel();
    }
    await _socketSub?.cancel();
    _socketSub = null;
    try {
      await _channel?.sink.close();
    } catch (_) {
      // already closed
    }
    _channel = null;
    _setStatus(ConnectionStatus.stopped);
  }

  /// Releases the client. The session is ended first (mic stopped, socket closed) and only then are the recorder and
  /// the streams torn down: disposing the recorder while the stop was still running made `stop()` throw before it
  /// reached the socket, leaving the session open on the server (Back pressed during a recording).
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    try {
      await stop();
    } catch (_) {
      // nothing more to release on that path
    }
    try {
      await _recorder.dispose();
    } catch (_) {
      // already disposed
    }
    _textController.close();
    _partialController.close();
    _refineController.close();
    _unclearController.close();
    _statusController.close();
    _levelController.close();
  }
}

/// RMS of little-endian PCM16 samples, normalised to 0..1 (0 for empty input).
double pcm16Rms(List<int> bytes) {
  final n = bytes.length ~/ 2;
  if (n == 0) return 0;
  double acc = 0;
  for (var i = 0; i < n; i++) {
    var v = bytes[2 * i] | (bytes[2 * i + 1] << 8);
    if (v >= 0x8000) v -= 0x10000;
    acc += v * v;
  }
  return (sqrt(acc / n) / 32768.0).clamp(0.0, 1.0);
}
