# Phase 0 — Flutter test environment proposal

Status: **IMPLEMENTED, COMMITTED as `c2d2773` and PUSHED on 2026-12-03 (owner-approved Flutter-only commit); OBSERVED PASSING in GitHub CI (`app` job, runs 47149890445 and 47156416179).** The owner approved regenerating `pubspec.lock` under 3.44.6, and `--enforce-lockfile` is now enabled in CI (section 5). Baseline `reliability-refactor` @ `a46c582`.

Sections 1 and 2 describe the problem and options as found. Section 3 is what was applied. Section 5 holds the open `pubspec.lock` decision.

## 1. The failure (VERIFIED, local run)

As found at `a46c582`, `flutter test` in `st_transcribe_app`: 69 passed, 1 failed (this section and section 2 describe the problem before the fix; the fix is in section 3). The failing test is `test/promo/panel_render_test.dart`: it requires an environment variable `INTER_TTF` pointing at the Inter variable font and fails with `set INTER_TTF to the Inter variable ttf` when it is unset. No product code is involved. The same test would fail on a clean CI checkout, because `.github/workflows/ci.yml` (`app` job) runs plain `flutter test` and nothing sets `INTER_TTF`. When this was written the CI run had not been observed; it has since passed with the fix (section 6).

Findings about the test (VERIFIED by reading):
1. It is a marketing renderer ("Renders Play Store promo panels to PNG. Not shipped in the app"), but it lives in the normal test tree.
2. It loads the Inter font from `INTER_TTF`. Inter is **not** in the repo; the app bundles only `assets/fonts/PlusJakartaSans.ttf`.
3. It reads `../docs/marketing/src/assets/logo-reversed.png`, which is tracked, so that part is reproducible.
4. **Side effect:** it writes `../docs/play_store_assets/panels/01-live.png`, a tracked file. Running the test dirties the working tree and can silently overwrite approved marketing assets.
5. Its assertions check only image width and height, so a blank or wrongly-fonted panel would pass.

## 2. Options considered

| Option | Reproducible | Cost | Note |
|---|---|---|---|
| A. Vendor Inter (SIL OFL 1.1) as a test fixture and let the test fall back to it when `INTER_TTF` is unset | Yes, offline | One binary (a few hundred KB to ~1 MB) plus the OFL licence text in the repo | **Recommended.** The OFL allows redistribution; keep `OFL.txt` beside the font |
| B. CI downloads Inter at run time from a release, verified by a pinned SHA-256 | Yes if the URL stays up | Network dependency in CI, supply-chain surface | Acceptable fallback if binaries are not wanted in git |
| C. Substitute the bundled Plus Jakarta Sans in tests | Yes | Panels would render in a different font than the real marketing output, so the test no longer verifies the real design | Rejected for fidelity |
| D. Exclude or tag-skip the test | n/a | Hides the problem | **Not acceptable per the owner's instruction** |

## 3. Change set (owner-approved; committed as `c2d2773` and pushed)

The original plan is listed first, then what was actually done.

1. Add the Inter variable font and its `OFL.txt` licence under `st_transcribe_app/test/fixtures/fonts/`, with a `README` giving the release and SHA-256. (Done: the file is named `InterVariable.ttf`, Inter 4.1, downloaded from the official release over HTTPS and hashed.)
2. Change the test to resolve the font as: `INTER_TTF` if set, otherwise the fixture path; fail with a clear message only if neither file exists. Remove the `isNotNull` expectation on the environment variable.
3. Stop writing into `docs/play_store_assets/`. Write to `Directory.systemTemp` by default and only write to the docs folder when an explicit `PANEL_OUT` variable is given, so a normal test run never changes tracked files.
4. Strengthen the assertions: the rendered image must have the expected size and must not be blank (for example, more than a minimum number of distinct pixel values). Optionally compare against a committed golden image at a low tolerance; goldens need the same pinned Flutter version (section 4) to be stable across machines.
5. Keep the test in the standard run. It then passes both locally and in CI with no environment setup.

As committed in `c2d2773` (VERIFIED locally):
- New `st_transcribe_app/test/fixtures/fonts/InterVariable.ttf` (Inter 4.1, tag v4.1, 879,708 bytes, SHA-256 `4989B125...0CCAF`), `OFL.txt` (upstream licence, unmodified, SHA-256 `262481E8...4935A`) and `README.md` (release, source URL, archive SHA-256 `9883FDD4...B11E`, verification steps). Upstream publishes no checksum, so hashes were computed at download over HTTPS.
- `test/promo/panel_render_test.dart` rewritten: `INTER_TTF` optional with the fixture as fallback; output to a temp directory deleted afterwards; `PANEL_OUT=<dir>` is the only way to write elsewhere; assertions now cover size, raw RGBA length, colour variety, opacity, dark and light pixels in the headline band, PNG signature and size, read-back decode, a check that Inter really loaded (text width differs from a non-existent family), and an unchanged-fingerprint check on the tracked `01-live.png`.
- `.github/workflows/ci.yml`, `app` job: `flutter-version: 3.44.6` added and `flutter pub get --enforce-lockfile` (after the owner-approved lock regeneration, section 5).
- `pubspec.lock` regenerated under 3.44.6; `test/fixtures/fonts/.gitattributes` (`* -text`) keeps the font and licence byte-identical on Windows.
- Result with `INTER_TTF` and `PANEL_OUT` unset: `flutter analyze --no-fatal-infos` 4 info, 0 errors (all pre-existing); `flutter test` 71 of 71 pass; `flutter pub get --enforce-lockfile` succeeds and leaves the lock unchanged; tracked panel PNG hashes identical before and after; no temp directories left behind. The GitHub CI `app` job was verified afterwards (section 6).

## 4. Proposed pinned Flutter version for CI

Evidence: local toolchain is Flutter **3.44.6** (stable, revision `ee80f08bbf`, 2026-07-08), Dart **3.12.2**; `pubspec.yaml` requires `sdk: ^3.12.0`. CI currently uses `channel: stable` with no version, so any new stable release changes analysis, rendering and goldens without any commit.

Proposal for the `app` job:
```
- uses: subosito/flutter-action@v2
  with:
    flutter-version: 3.44.6
    channel: stable
    cache: true
```
plus `flutter pub get --enforce-lockfile` so CI fails when `pubspec.lock` and `pubspec.yaml` disagree. Record the version in the repo (README or a `.fvmrc`) so developers match it. Changing the pin becomes a reviewed commit.

## 5. Related finding: `pubspec.lock` drift (RESOLVED locally: lock regenerated under 3.44.6, owner-approved)

VERIFIED 2026-12-03. `flutter pub get` on Flutter 3.44.6 rewrites four transitive packages in the committed `pubspec.lock`:

| Package | Committed | Resolved on 3.44.6 |
|---|---|---|
| matcher | 0.12.20 | 0.12.19 |
| meta | 1.19.0 | 1.18.0 |
| test_api | 0.7.12 | 0.7.11 |
| vector_math | 2.4.4 | 2.2.0 |

These are exactly the versions the 3.44.6 SDK's own `flutter` and `flutter_test` packages pin. So the committed lock was produced by a **newer Flutter SDK than 3.44.6**. Last lock change: `0f79b66` (2026-11-20). No direct dependency differs.

Consequences:
- With CI pinned to 3.44.6, plain `flutter pub get` works (it silently re-resolves), but `--enforce-lockfile` would fail.
- Every local `flutter analyze` or `flutter test` run on 3.44.6 dirties `pubspec.lock`. I restored it each time (hash `848e204f...19ac`).

Options (not chosen; no dependency was updated):
1. Regenerate the lock under 3.44.6 and commit it deliberately (four transitive downgrades), then enable `--enforce-lockfile`. Keeps the pin the owner approved.
2. Pin CI to the newer SDK that produced the lock. Contradicts the approved 3.44.6 pin; needs a new approval and the exact version.
3. Leave as is and do not enforce the lockfile. Leaves silent drift.

Decision: owner approved option 1. Done in `c2d2773`: lock regenerated on 3.44.6; the diff touched only the four packages above; `flutter pub get --enforce-lockfile` succeeds; analyze (4 info, 0 errors) and 71 of 71 tests pass; the lock hash (`f79d8bf6...313a`) was unchanged after verification. CI `app` job now runs `flutter pub get --enforce-lockfile`.

## 6. Remaining verification

1. Run the `app` job in CI on the branch once pushed and observe it. DONE 2026-12-03: pushed with `0adae4f`; the `app` job passed in run 47149890445 (`flutter pub get --enforce-lockfile`, `flutter analyze --no-fatal-infos`, `flutter test` all succeeded) and again in run 47156416179 at `38ddb65`. These are step conclusions only: CI logs were not readable (HTTP 403), so CI test counts were not seen.
2. Line endings: a `.gitattributes` (`* -text`) beside the font keeps the bytes unchanged; staged blob hashes matched the README.
