// Renders Play Store promo panels to PNG. Not shipped in the app.
//
// Runs in the normal `flutter test` suite with no setup:
//   * Font: the Inter variable font vendored at test/fixtures/fonts/InterVariable.ttf (SIL OFL 1.1, see the README beside it).
//     Set INTER_TTF=<path> to use a different Inter file instead.
//   * Output: a temporary directory that is deleted afterwards. Tracked marketing assets are never touched by default.
//     To regenerate them deliberately, set PANEL_OUT=<directory>, e.g.
//       PANEL_OUT=../docs/play_store_assets/panels flutter test test/promo/panel_render_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'panels.dart';

const _fixtureFont = 'test/fixtures/fonts/InterVariable.ttf';
const _panelFile = '01-live.png';
const _trackedPanel = '../docs/play_store_assets/panels/$_panelFile';
const _pngMagic = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A];

/// INTER_TTF if set (must exist), otherwise the vendored fixture.
File _resolveFont() {
  final override = Platform.environment['INTER_TTF'];
  if (override != null && override.isNotEmpty) {
    final f = File(override);
    if (!f.existsSync()) fail('INTER_TTF is set but the file does not exist: $override');
    return f;
  }
  final f = File(_fixtureFont);
  if (!f.existsSync()) {
    fail('Inter fixture missing: $_fixtureFont (run tests from st_transcribe_app, or set INTER_TTF)');
  }
  return f;
}

String _fingerprint(File f) => f.existsSync() ? '${f.lengthSync()}:${f.lastModifiedSync().microsecondsSinceEpoch}' : 'absent';

void main() {
  testWidgets('renders promo panels to PNG', (tester) async {
    final fontFile = _resolveFont();
    final loader = FontLoader('Inter')
      ..addFont(Future.value(ByteData.sublistView(fontFile.readAsBytesSync())));
    await loader.load();

    // The font must really be in effect: text laid out in 'Inter' has to measure differently from text in a family
    // that does not exist, otherwise every panel would silently render in the fallback font.
    double width(String family) => (TextPainter(
          text: TextSpan(text: 'Live transcription, shared', style: TextStyle(fontFamily: family, fontSize: 48)),
          textDirection: TextDirection.ltr,
        )..layout())
            .width;
    expect(width('Inter'), isNot(closeTo(width('NoSuchFontFamily'), 0.5)),
        reason: 'Inter did not load; panels would render in the fallback font');

    // Where the PNG goes: a temp dir by default, an explicit directory only with PANEL_OUT.
    final panelOut = Platform.environment['PANEL_OUT'];
    final explicitOut = panelOut != null && panelOut.isNotEmpty;
    final outDir = explicitOut ? Directory(panelOut) : Directory.systemTemp.createTempSync('scriptliv_panels_');
    if (!explicitOut) addTearDown(() => outDir.deleteSync(recursive: true));
    final trackedBefore = _fingerprint(File(_trackedPanel));

    final logo = File('../docs/marketing/src/assets/logo-reversed.png');
    late ui.Image logoImage;
    await tester.runAsync(() async {
      final codec = await ui.instantiateImageCodec(logo.readAsBytesSync());
      logoImage = (await codec.getNextFrame()).image;
    });

    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    final key = GlobalKey();
    await tester.pumpWidget(RepaintBoundary(key: key, child: buildPanel(panelLive(logoImage))));
    await tester.pump();

    await tester.runAsync(() async {
      final boundary = key.currentContext!.findRenderObject() as RenderRepaintBoundary;
      final image = await boundary.toImage(pixelRatio: 1);
      expect(image.width, 1080);
      expect(image.height, 1920);

      // Not blank, not a single flat fill: count distinct colours over a coarse sample grid and require real variety
      // (gradient, glow, anti-aliased text and logo produce thousands; a blank or all-black render produces one).
      final raw = (await image.toByteData(format: ui.ImageByteFormat.rawRgba))!;
      final px = raw.buffer.asUint8List();
      expect(px.length, 1080 * 1920 * 4);
      final colours = <int>{};
      var opaque = 0;
      var samples = 0;
      for (var y = 0; y < 1920; y += 4) {
        for (var x = 0; x < 1080; x += 4) {
          final i = (y * 1080 + x) * 4;
          colours.add((px[i] << 24) | (px[i + 1] << 16) | (px[i + 2] << 8) | px[i + 3]);
          if (px[i + 3] == 255) opaque++;
          samples++;
        }
      }
      expect(colours.length, greaterThan(500), reason: 'render looks blank or flat');
      expect(opaque / samples, greaterThan(0.99), reason: 'panel background should be fully opaque');

      // The top headline band is dark gradient plus light text. Require both dark and light pixels there, so a render
      // with missing text (or missing background) fails.
      var dark = 0, light = 0;
      for (var y = 0; y < 700; y += 2) {
        for (var x = 0; x < 1080; x += 2) {
          final i = (y * 1080 + x) * 4;
          final lum = (px[i] * 299 + px[i + 1] * 587 + px[i + 2] * 114) ~/ 1000;
          if (lum < 60) dark++;
          if (lum > 190) light++;
        }
      }
      expect(dark, greaterThan(1000), reason: 'headline band has no dark background');
      expect(light, greaterThan(200), reason: 'headline band has no light text');

      // Encode, write and read back the PNG.
      final bytes = (await image.toByteData(format: ui.ImageByteFormat.png))!.buffer.asUint8List();
      expect(bytes.sublist(0, 8), _pngMagic);
      expect(bytes.length, greaterThan(20000), reason: 'PNG is implausibly small');
      outDir.createSync(recursive: true);
      final out = File('${outDir.path}${Platform.pathSeparator}$_panelFile');
      out.writeAsBytesSync(bytes);
      final back = await ui.instantiateImageCodec(out.readAsBytesSync());
      final decoded = (await back.getNextFrame()).image;
      expect([decoded.width, decoded.height], [1080, 1920]);
    });

    // A default run must leave the tracked marketing asset exactly as it was.
    if (!explicitOut) {
      expect(_fingerprint(File(_trackedPanel)), trackedBefore, reason: 'default run modified a tracked marketing PNG');
    }
  });
}
