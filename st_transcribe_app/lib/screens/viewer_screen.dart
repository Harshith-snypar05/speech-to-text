import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../services/app_settings.dart';
import '../services/connection_status.dart';
import '../services/viewer_client.dart';
import '../theme.dart';
import '../widgets/st_logo.dart';

enum _ViewerState {
  connecting,
  reconnecting,
  live,
  ended,
  invalid,
  failed,
  unauthorized,
}

/// Viewer-side experience for someone who opened a shared live-transcript
/// link (`?session=<id>`, optionally `&code=<accessCode>` for a
/// code-protected session). Connects read-only to the same backend relay
/// the speaker is streaming to; the session ends the moment the speaker
/// stops.
class ViewerScreen extends StatefulWidget {
  final String? sessionId;
  final String? accessCode;
  /// Lets a test substitute a fake, so reconnect/dedup behavior can be verified deterministically instead
  /// of depending on a real socket and real backoff timing.
  @visibleForTesting
  final ViewerClientBase? testClient;
  const ViewerScreen({super.key, required this.sessionId, this.accessCode, this.testClient});

  @override
  State<ViewerScreen> createState() => _ViewerScreenState();
}

class _ViewerScreenState extends State<ViewerScreen> {
  _ViewerState _state = _ViewerState.connecting;
  final List<String> _utterances = [];
  // Positions within _utterances (as of arrival) after which an "unclear" gap was reported, in arrival
  // order -- lets a single flat transcript string interleave gaps at the right spot without a union type.
  final List<int> _unclearAfter = [];
  String _currentPartial = '';
  ViewerClientBase? _client;

  String get _transcript {
    final parts = <String>[];
    var markerIdx = 0;
    for (var i = 0; i <= _utterances.length; i++) {
      while (markerIdx < _unclearAfter.length && _unclearAfter[markerIdx] == i) {
        parts.add('[inaudible]');
        markerIdx++;
      }
      if (i < _utterances.length) parts.add(_utterances[i]);
    }
    return parts.join(' ');
  }

  @override
  void initState() {
    super.initState();
    final sessionId = widget.sessionId;
    if (sessionId == null || sessionId.isEmpty) {
      _state = _ViewerState.invalid;
      return;
    }
    final client = widget.testClient ??
        ViewerClient(
          wsUrl: AppSettings.backendUrl.value,
          sessionId: sessionId,
          accessCode: widget.accessCode,
        );
    client.onText.listen((text) {
      if (!mounted) return;
      setState(() {
        _utterances.add(text);
        _state = _ViewerState.live;
      });
    });
    client.onRefine.listen((r) {
      if (!mounted) return;
      final i = _utterances.lastIndexOf(r.original);
      if (i >= 0) setState(() => _utterances[i] = r.refined);
    });
    client.onUnclear.listen((_) {
      if (!mounted) return;
      setState(() {
        _unclearAfter.add(_utterances.length);
        _state = _ViewerState.live;
      });
    });
    client.onPartial.listen((text) {
      if (!mounted) return;
      setState(() {
        _currentPartial = text;
        _state = _ViewerState.live;
      });
    });
    client.onStatus.listen((status) {
      if (!mounted) return;
      setState(() {
        switch (status) {
          case ConnectionStatus.connecting:
            _state = _ViewerState.connecting;
          case ConnectionStatus.connected:
            // The relay replays full history (finals + unclear gaps) on every new connection, including a
            // reconnect on the SAME session_id -- reset here, right before that replay can arrive, so it
            // never gets appended on top of what's already showing (owner review of 82570a6/6f514cc).
            _utterances.clear();
            _unclearAfter.clear();
            _currentPartial = '';
            _state = _ViewerState.live;
          case ConnectionStatus.networkLost:
          case ConnectionStatus.reconnecting:
            _state = _ViewerState.reconnecting;
          case ConnectionStatus.speakerEnded:
            _state = _ViewerState.ended;
          case ConnectionStatus.backendUnavailable:
          case ConnectionStatus.connectionFailed:
            _state = _ViewerState.failed;
          case ConnectionStatus.unauthorized:
            _state = _ViewerState.unauthorized;
          case ConnectionStatus.stopped:
          case ConnectionStatus.outOfMinutes:
          case ConnectionStatus.emailNotVerified:
          case ConnectionStatus.superseded:
            break;
        }
      });
    });
    client.connect();
    _client = client;
  }

  void _retryConnection() => _client?.retry();

  @override
  void dispose() {
    _client?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Scaffold(
      body: SafeArea(
        child: switch (_state) {
          _ViewerState.invalid => _MessageView(
            status: 'Invalid link',
            message: 'This link is missing a session id.',
            dotColor: colors.idleGrayDot,
          ),
          _ViewerState.connecting => const _ConnectingView(),
          _ViewerState.live => _LiveView(
            transcript: _transcript,
            currentPartial: _currentPartial,
          ),
          _ViewerState.reconnecting => _LiveView(
            transcript: _transcript,
            currentPartial: _currentPartial,
            reconnecting: true,
          ),
          _ViewerState.ended => _EndedView(transcript: _transcript),
          _ViewerState.failed => _MessageView(
            status: 'Connection failed',
            message: 'Couldn\'t reach the transcription server. Check your connection and try again.',
            dotColor: colors.recordRed,
            onRetry: _retryConnection,
          ),
          _ViewerState.unauthorized => _MessageView(
            status: 'Access code required',
            message: 'This session needs an access code. Ask the speaker for the correct link or code.',
            dotColor: colors.recordRed,
          ),
        },
      ),
    );
  }
}

Widget _topBar(BuildContext context, {required Widget statusWidget}) {
  return Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
    child: Row(
      children: [
        const StLogo(size: 26),
        const SizedBox(width: 8),
        statusWidget,
      ],
    ),
  );
}

class _ConnectingView extends StatelessWidget {
  const _ConnectingView();

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Column(
      children: [
        _topBar(context, statusWidget: const SizedBox.shrink()),
        Expanded(
          child: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                CircularProgressIndicator(color: colors.primaryBlue),
                const SizedBox(height: 20),
                const Text(
                  'Connecting...',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
                ),
                const SizedBox(height: 6),
                Text(
                  'Please wait while we join the live session.',
                  style: TextStyle(color: colors.textSecondary, fontSize: 13),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _MessageView extends StatelessWidget {
  final String status;
  final String message;
  final Color dotColor;
  final VoidCallback? onRetry;
  const _MessageView({
    required this.status,
    required this.message,
    required this.dotColor,
    this.onRetry,
  });

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Column(
      children: [
        _topBar(
          context,
          statusWidget: Row(
            children: [
              Icon(Icons.circle, size: 8, color: dotColor),
              const SizedBox(width: 6),
              Text(
                status,
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  fontSize: 13,
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  message,
                  style: TextStyle(
                    fontSize: 16,
                    height: 1.6,
                    color: colors.textSecondary,
                  ),
                ),
                if (onRetry != null) ...[
                  const SizedBox(height: 12),
                  TextButton(
                    onPressed: onRetry,
                    child: Text(
                      'Retry',
                      style: TextStyle(
                        color: colors.primaryBlue,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _LiveView extends StatefulWidget {
  final String transcript;
  final String currentPartial;
  final bool reconnecting;
  const _LiveView({
    required this.transcript,
    required this.currentPartial,
    this.reconnecting = false,
  });

  @override
  State<_LiveView> createState() => _LiveViewState();
}

class _LiveViewState extends State<_LiveView> {
  final _scrollController = ScrollController();

  @override
  void didUpdateWidget(covariant _LiveView old) {
    super.didUpdateWidget(old);
    if (widget.transcript != old.transcript ||
        widget.currentPartial != old.currentPartial) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _scrollToBottom());
    }
  }

  void _scrollToBottom() {
    if (!_scrollController.hasClients) return;
    // Scroll to the true end so the newest text stays visible. The view's
    // 20px padding keeps it off the very bottom edge.
    _scrollController.animateTo(
      _scrollController.position.maxScrollExtent,
      duration: const Duration(milliseconds: 200),
      curve: Curves.easeOut,
    );
  }

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final isEmpty = widget.transcript.isEmpty && widget.currentPartial.isEmpty;
    return Column(
      children: [
        _topBar(
          context,
          statusWidget: Row(
            children: [
              Icon(
                Icons.circle,
                size: 8,
                color: widget.reconnecting
                    ? const Color(0xFFFFC107)
                    : colors.liveGreen,
              ),
              const SizedBox(width: 6),
              Text(
                widget.reconnecting ? 'Reconnecting...' : 'Live',
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  fontSize: 13,
                ),
              ),
            ],
          ),
        ),
        if (widget.reconnecting)
          Container(
            width: double.infinity,
            margin: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              color: const Color(0xFFFFF4E5),
              borderRadius: BorderRadius.circular(12),
            ),
            child: const Text(
              'Connection lost. Reconnecting -- anything said right now will be missed.',
              style: TextStyle(
                color: Color(0xFF8A5800),
                fontSize: 12.5,
                height: 1.4,
              ),
            ),
          ),
        Expanded(
          child: SingleChildScrollView(
            controller: _scrollController,
            padding: const EdgeInsets.all(20),
            child: isEmpty
                ? Text(
                    'Waiting for the speaker to start talking...',
                    style: TextStyle(
                      fontSize: 16,
                      height: 1.6,
                      color: colors.textSecondary,
                    ),
                  )
                : Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(
                          text: widget.transcript,
                          style: TextStyle(
                            fontSize: 16,
                            height: 1.6,
                            color: colors.textPrimary,
                          ),
                        ),
                        if (widget.currentPartial.isNotEmpty)
                          TextSpan(
                            text:
                                '${widget.transcript.isEmpty ? '' : ' '}${widget.currentPartial}',
                            style: TextStyle(
                              fontSize: 16,
                              height: 1.6,
                              color: colors.textSecondary,
                            ),
                          ),
                      ],
                    ),
                  ),
          ),
        ),
      ],
    );
  }
}

class _EndedView extends StatelessWidget {
  final String transcript;
  const _EndedView({required this.transcript});

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Column(
      children: [
        _topBar(
          context,
          statusWidget: Row(
            children: [
              Icon(Icons.circle, size: 8, color: colors.idleGrayDot),
              const SizedBox(width: 6),
              const Text(
                'Session ended',
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
              ),
            ],
          ),
        ),
        Container(
          width: double.infinity,
          margin: const EdgeInsets.fromLTRB(16, 8, 16, 0),
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: colors.neutralChipBg,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Text(
            'The speaker has ended the session. You can still read the transcript below.',
            style: TextStyle(
              color: colors.textSecondary,
              fontSize: 13,
              height: 1.4,
            ),
          ),
        ),
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Text(
              transcript.isEmpty ? 'No transcript available.' : transcript,
              style: TextStyle(
                fontSize: 16,
                height: 1.6,
                color: colors.textPrimary,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
