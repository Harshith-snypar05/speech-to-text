# Test font fixture: Inter

Used only by `test/promo/panel_render_test.dart` so the promo-panel rendering test runs without any environment setup.
It is not bundled into the app (it is not listed under `flutter: assets:` or `fonts:` in `pubspec.yaml`).

| Item | Value |
|---|---|
| Font | Inter variable (roman), file `InterVariable.ttf` |
| Release | Inter 4.1 (tag `v4.1`, published 2024-11-16) |
| Source | https://github.com/rsms/inter/releases/download/v4.1/Inter-4.1.zip |
| Release archive SHA-256 | `9883FDD4A49D4FB66BD8177BA6625EF9A64AA45899767DDE3D36AA425756B11E` (33,707,794 bytes; size matches the GitHub release asset listing) |
| `InterVariable.ttf` SHA-256 | `4989B125924991B90D05B2D16E0E388C48F7D5BB8B30539BBF9C755278D0CCAF` (879,708 bytes) |
| Licence | SIL Open Font License 1.1, copyright (c) 2016 The Inter Project Authors. Original text in `OFL.txt` (the upstream `LICENSE.txt`, unmodified) |
| `OFL.txt` SHA-256 | `262481E844521B326F5ECD053E59B98C8B2DA78C8EE1BDBB6E8174305E54935A` (4,380 bytes) |

Upstream publishes no checksum for the archive. The hashes above were computed when the archive was downloaded over HTTPS from the official release; the font and licence were extracted from it unchanged.

To verify: `sha256sum InterVariable.ttf OFL.txt` (or `Get-FileHash`) must match the table.

The OFL requires the licence text to travel with the font, so `OFL.txt` must stay beside `InterVariable.ttf`.

To use a different Inter build for a local run, set `INTER_TTF` to its path. Otherwise this fixture is used.

`.gitattributes` in this folder disables line-ending conversion (`-text`), so `OFL.txt` keeps its upstream bytes on Windows checkouts and the hashes above stay valid.
