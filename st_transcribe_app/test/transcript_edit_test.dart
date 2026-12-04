import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:st_transcribe/screens/platform_session_screen.dart';
import 'package:st_transcribe/services/platform_api.dart';
import 'package:st_transcribe/services/transcript_edit.dart';
import 'package:st_transcribe/theme.dart';

final _ended = DateTime(2026, 12, 4, 10);

SessionItem _session({
  bool ended = true,
  bool sharing = false,
  List<String> lines = const ['Hello there.', 'How are you?'],
}) => SessionItem(
  'sess-01',
  'My session',
  DateTime(2026, 12, 4, 9),
  ended ? _ended : null,
  sharing,
  sharing ? 'https://scriptliv.example/s/abc' : null,
  lines,
);

Future<void> _open(
  WidgetTester t, {
  required Future<SessionItem> Function(String) loader,
  Future<SessionItem> Function(String, List<String>)? saver,
  Duration poll = const Duration(milliseconds: 100),
}) async {
  await t.pumpWidget(
    MaterialApp(
      theme: appTheme,
      home: PlatformSessionScreen(
        sessionId: 'sess-01',
        loader: loader,
        saver: saver,
        pollInterval: poll,
        maxFinishWait: const Duration(seconds: 1),
      ),
    ),
  );
  await t.pump();
  await t.pump();
}

Future<void> _startEditing(WidgetTester t) async {
  await t.tap(find.byKey(const Key('edit-text')));
  await t.pump();
}

FilledButton _saveButton(WidgetTester t) =>
    t.widget<FilledButton>(find.byKey(const Key('save-changes')));

void main() {
  group('draft helpers', () {
    test(
      'round-trip lines',
      () => expect(fromDraft(toDraft(['a', 'b'])), ['a', 'b']),
    );
    test(
      'trim, drop blank lines, accept CRLF',
      () => expect(fromDraft('  a  \r\n\r\n   \r\nb\n'), ['a', 'b']),
    );
    test(
      'whitespace-only changes are not dirty',
      () => expect(isDirty(['a', 'b'], 'a\n\n b '), isFalse),
    );
    test('edited, removed and added lines are dirty', () {
      expect(isDirty(['a', 'b'], 'a\nB'), isTrue);
      expect(isDirty(['a', 'b'], 'a'), isTrue);
      expect(isDirty(['a', 'b'], 'a\nb\nc'), isTrue);
    });
    test('empty and over-long drafts are refused, mirroring the API', () {
      expect(draftProblem('  \n '), contains('cannot be empty'));
      expect(
        draftProblem('x' * (maxTranscriptLineChars + 1)),
        contains('up to 4000'),
      );
      expect(draftProblem('x' * maxTranscriptLineChars), isNull);
      expect(draftProblem('fine'), isNull);
    });
    test('only a finished session with text is editable', () {
      expect(isEditableSession(_ended, 2), isTrue);
      expect(isEditableSession(null, 2), isFalse);
      expect(isEditableSession(_ended, 0), isFalse);
    });
  });

  group('saved transcript editing', () {
    testWidgets('a live session cannot be edited and says why', (t) async {
      await _open(t, loader: (_) async => _session(ended: false));
      expect(find.byKey(const Key('edit-text')), findsNothing);
      expect(
        find.text('Finishing up. You can edit in a moment.'),
        findsOneWidget,
      );
      await t.pumpWidget(const SizedBox());
    });

    testWidgets(
      'a session that was just stopped is followed until it ends, then editing unlocks',
      (t) async {
        var calls = 0;
        await _open(
          t,
          loader: (_) async => ++calls < 3
              ? _session(ended: false, lines: ['Hello there.'])
              : _session(),
        );
        expect(find.byKey(const Key('edit-text')), findsNothing);
        await t.pump(const Duration(milliseconds: 100));
        await t.pump();
        await t.pump(const Duration(milliseconds: 100));
        await t.pump();
        expect(find.byKey(const Key('edit-text')), findsOneWidget);
        expect(
          find.text('How are you?'),
          findsOneWidget,
        ); // the full text arrived without a reload
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets(
      'a finished session offers Edit; the editor starts with the saved text and Save disabled',
      (t) async {
        await _open(t, loader: (_) async => _session());
        await _startEditing(t);
        expect(find.text('Edit transcript'), findsOneWidget);
        expect(
          t
              .widget<TextField>(find.byKey(const Key('transcript-editor')))
              .controller!
              .text,
          'Hello there.\nHow are you?',
        );
        expect(_saveButton(t).onPressed, isNull);
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets('a finished session with no text has nothing to edit', (
      t,
    ) async {
      await _open(t, loader: (_) async => _session(lines: const []));
      expect(
        t.widget<TextButton>(find.byKey(const Key('edit-text'))).onPressed,
        isNull,
      );
      await t.pumpWidget(const SizedBox());
    });

    testWidgets(
      'Save enables on a real change and a blanked-out transcript is refused with a reason',
      (t) async {
        await _open(t, loader: (_) async => _session());
        await _startEditing(t);
        await t.enterText(
          find.byKey(const Key('transcript-editor')),
          'Hello there.\nHow are you today?',
        );
        await t.pump();
        expect(_saveButton(t).onPressed, isNotNull);
        await t.enterText(find.byKey(const Key('transcript-editor')), '  \n ');
        await t.pump();
        expect(_saveButton(t).onPressed, isNull);
        expect(find.byKey(const Key('edit-problem')), findsOneWidget);
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets('an over-long line is refused', (t) async {
      await _open(t, loader: (_) async => _session());
      await _startEditing(t);
      await t.enterText(
        find.byKey(const Key('transcript-editor')),
        'x' * (maxTranscriptLineChars + 1),
      );
      await t.pump();
      expect(_saveButton(t).onPressed, isNull);
      expect(find.textContaining('up to 4000'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    });

    testWidgets('saving sends the edited lines and shows the saved text', (
      t,
    ) async {
      List<String>? sent;
      await _open(
        t,
        loader: (_) async => _session(),
        saver: (id, lines) async {
          sent = lines;
          return _session(lines: lines);
        },
      );
      await _startEditing(t);
      await t.enterText(
        find.byKey(const Key('transcript-editor')),
        '  Hello there!  \n\nHow are you today?\n',
      );
      await t.pump();
      await t.tap(find.byKey(const Key('save-changes')));
      await t.pump();
      await t.pump();
      expect(sent, ['Hello there!', 'How are you today?']);
      expect(find.byKey(const Key('transcript-editor')), findsNothing);
      expect(find.text('Hello there!'), findsOneWidget);
      expect(find.text('How are you today?'), findsOneWidget);
      expect(find.byKey(const Key('saved-status')), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    });

    testWidgets('cancel with no changes closes the editor without asking', (
      t,
    ) async {
      await _open(t, loader: (_) async => _session());
      await _startEditing(t);
      await t.tap(find.byKey(const Key('cancel-edit')));
      await t.pump();
      expect(find.byKey(const Key('transcript-editor')), findsNothing);
      expect(find.text('Discard your changes?'), findsNothing);
      await t.pumpWidget(const SizedBox());
    });

    testWidgets(
      'cancel with changes asks first; discard restores the saved text, keep editing keeps the draft',
      (t) async {
        await _open(t, loader: (_) async => _session());
        await _startEditing(t);
        await t.enterText(
          find.byKey(const Key('transcript-editor')),
          'Something else',
        );
        await t.pump();

        await t.tap(find.byKey(const Key('cancel-edit')));
        await t.pumpAndSettle();
        expect(find.text('Discard your changes?'), findsOneWidget);
        await t.tap(find.text('Keep editing'));
        await t.pumpAndSettle();
        expect(find.byKey(const Key('transcript-editor')), findsOneWidget);
        expect(
          t
              .widget<TextField>(find.byKey(const Key('transcript-editor')))
              .controller!
              .text,
          'Something else',
        );

        await t.tap(find.byKey(const Key('cancel-edit')));
        await t.pumpAndSettle();
        await t.tap(find.text('Discard'));
        await t.pumpAndSettle();
        expect(find.byKey(const Key('transcript-editor')), findsNothing);
        expect(find.text('Hello there.'), findsOneWidget);
        expect(find.text('Something else'), findsNothing);
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets('the system back button also asks before throwing away edits', (
      t,
    ) async {
      await t.pumpWidget(
        MaterialApp(
          theme: appTheme,
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute(
                    builder: (_) => PlatformSessionScreen(
                      sessionId: 'sess-01',
                      loader: (_) async => _session(),
                      pollInterval: const Duration(milliseconds: 100),
                    ),
                  ),
                ),
                child: const Text('open'),
              ),
            ),
          ),
        ),
      );
      await t.tap(find.text('open'));
      await t.pumpAndSettle();
      await _startEditing(t);
      await t.enterText(find.byKey(const Key('transcript-editor')), 'Changed');
      await t.pump();
      await t.binding.handlePopRoute();
      await t.pumpAndSettle();
      expect(find.text('Discard your changes?'), findsOneWidget);
      await t.tap(find.text('Discard'));
      await t.pumpAndSettle();
      expect(find.text('open'), findsOneWidget); // left the screen
    });

    testWidgets(
      'viewers are warned when the transcript is shared, and not otherwise',
      (t) async {
        await _open(t, loader: (_) async => _session(sharing: true));
        await _startEditing(t);
        expect(find.byKey(const Key('share-edit-warning')), findsOneWidget);
        expect(
          find.textContaining('Anyone with the link will see your edits'),
          findsOneWidget,
        );
        await t.pumpWidget(const SizedBox());

        await _open(t, loader: (_) async => _session());
        await _startEditing(t);
        expect(find.byKey(const Key('share-edit-warning')), findsNothing);
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets(
      'a session-still-live conflict shows the API message and keeps the draft',
      (t) async {
        await _open(
          t,
          loader: (_) async => _session(),
          saver: (_, _) async => throw ApiException(
            409,
            'session_live',
            'This session is still recording. Stop it before editing the transcript.',
          ),
        );
        await _startEditing(t);
        await t.enterText(
          find.byKey(const Key('transcript-editor')),
          'My edit',
        );
        await t.pump();
        await t.tap(find.byKey(const Key('save-changes')));
        await t.pump();
        await t.pump();
        expect(
          find.text(
            'This session is still recording. Stop it before editing the transcript.',
          ),
          findsOneWidget,
        );
        expect(
          t
              .widget<TextField>(find.byKey(const Key('transcript-editor')))
              .controller!
              .text,
          'My edit',
        );
        expect(_saveButton(t).onPressed, isNotNull); // can retry
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets('API validation errors are shown as the API worded them', (
      t,
    ) async {
      await _open(
        t,
        loader: (_) async => _session(),
        saver: (_, _) async => throw ApiException(
          422,
          'transcript_too_large',
          'That transcript is too long to save.',
        ),
      );
      await _startEditing(t);
      await t.enterText(find.byKey(const Key('transcript-editor')), 'My edit');
      await t.pump();
      await t.tap(find.byKey(const Key('save-changes')));
      await t.pump();
      await t.pump();
      expect(find.text('That transcript is too long to save.'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    });

    for (final c in [
      (401, 'Your sign-in has expired. Sign in again to save your changes.'),
      (403, 'You do not have permission to edit this transcript.'),
      (404, 'This transcript no longer exists.'),
    ]) {
      testWidgets('a ${c.$1} on save is explained and the draft is kept', (
        t,
      ) async {
        await _open(
          t,
          loader: (_) async => _session(),
          saver: (_, _) async => throw ApiException(c.$1, 'x', 'raw'),
        );
        await _startEditing(t);
        await t.enterText(
          find.byKey(const Key('transcript-editor')),
          'My edit',
        );
        await t.pump();
        await t.tap(find.byKey(const Key('save-changes')));
        await t.pump();
        await t.pump();
        expect(find.text(c.$2), findsOneWidget);
        expect(
          t
              .widget<TextField>(find.byKey(const Key('transcript-editor')))
              .controller!
              .text,
          'My edit',
        );
        await t.pumpWidget(const SizedBox());
      });
    }

    testWidgets(
      'a network failure on save keeps the draft and allows a retry that succeeds',
      (t) async {
        var attempts = 0;
        await _open(
          t,
          loader: (_) async => _session(),
          saver: (_, lines) async {
            if (++attempts == 1) throw Exception('socket');
            return _session(lines: lines);
          },
        );
        await _startEditing(t);
        await t.enterText(
          find.byKey(const Key('transcript-editor')),
          'My edit',
        );
        await t.pump();
        await t.tap(find.byKey(const Key('save-changes')));
        await t.pump();
        await t.pump();
        expect(find.textContaining('Check your connection'), findsOneWidget);
        await t.tap(find.byKey(const Key('save-changes')));
        await t.pump();
        await t.pump();
        expect(find.byKey(const Key('transcript-editor')), findsNothing);
        expect(find.text('My edit'), findsOneWidget);
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets(
      'while saving the editor is locked and Save cannot be tapped twice',
      (t) async {
        var calls = 0;
        final gate = Future<void>.delayed(const Duration(milliseconds: 500));
        await _open(
          t,
          loader: (_) async => _session(),
          saver: (_, lines) async {
            calls++;
            await gate;
            return _session(lines: lines);
          },
        );
        await _startEditing(t);
        await t.enterText(
          find.byKey(const Key('transcript-editor')),
          'My edit',
        );
        await t.pump();
        await t.tap(find.byKey(const Key('save-changes')));
        await t.pump();
        expect(find.text('Saving...'), findsOneWidget);
        expect(_saveButton(t).onPressed, isNull);
        expect(
          t
              .widget<OutlinedButton>(find.byKey(const Key('cancel-edit')))
              .onPressed,
          isNull,
        );
        await t.pump(const Duration(milliseconds: 600));
        await t.pump();
        expect(calls, 1);
        await t.pumpWidget(const SizedBox());
      },
    );

    testWidgets('a failed load offers Retry, and Retry loads the session', (
      t,
    ) async {
      var calls = 0;
      await _open(
        t,
        loader: (_) async =>
            ++calls == 1 ? throw Exception('offline') : _session(),
      );
      expect(find.text('Could not load this transcript.'), findsOneWidget);
      await t.tap(find.text('Retry'));
      await t.pump();
      await t.pump();
      expect(find.text('Hello there.'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    });
  });
}
