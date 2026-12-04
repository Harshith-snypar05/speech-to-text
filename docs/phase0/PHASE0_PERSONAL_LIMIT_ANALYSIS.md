# Phase 0 — `personal_limit` investigation (read-only)

Status: DRAFT (first committed in `0adae4f`). Baseline `reliability-refactor` @ `a46c582`. Date 2026-12-03.
Scope: analysis only. Enforcement was **not** re-enabled, no production code was changed, no database was touched. A throwaway reproduction script ran against an in-memory `mongomock` database from the session scratchpad, outside the repo.
Evidence labels: VERIFIED (read or ran it), DOC-CLAIM, UNVERIFIED, ABSENT.

## Summary: what is established and what is not

1. **Reproduced:** the historical promo-period accumulation defect (promo seconds from earlier billing periods counted against the current cap), by script on mongomock.
2. **Corrected in code:** that defect was fixed in commit `d324c1e`, which is already in `a46c582`.
3. **Unexplained:** the remaining reported false-positive symptom (blocked at about 160 minutes against a cap of 1000, and again at a cap of 2000) is not explained by the code. The root cause is **not proven**.
4. **Enforcement remains disabled.** This investigation is **not** permission to re-enable it. Re-enabling needs the gate in §12, a tested fix and explicit owner approval.

## 1. What the feature is supposed to do

A user can set `personal_limit_minutes` in Settings (web `settings/page.tsx`, Flutter `settings_sections.dart`; both send whole minutes, minimum 1; the API accepts 0 to 1,000,000 and treats a falsy value as "no limit"). It is a self-imposed cap on usage in the current billing period. When reached, the user should be refused new sessions (`reason: "personal_limit"`) and recording should stop. VERIFIED from `routers/account.py` `SettingsIn` and the client code.

## 2. Original enforcement logic (now commented out in `usage.py` `_personal_room`)

```
cap_min = settings.personal_limit_minutes          # none or 0 -> infinite room
used    = subscription.included_used_seconds       # plan minutes used this period
        + sum(addon.seconds_used for active add-ons)   # lifetime of each active add-on
        + (promo_used_seconds(...) if promo offer active)   # ledger rows with source="promo"
room    = max(0, cap_min * 60 - used)
```

`room` is used in three places (VERIFIED):
1. `_decide()` — if `room <= 0`, deny with `personal_limit` (connect time and each mid-session grant extension).
2. `_decide()` — grant size is `min(total_remaining, room) - held`.
3. `record()` — both the promo branch and the normal branch clamp seconds to `room`; the excess goes to `unbilled_overshoot` in the ledger.

Relay and clients: `BILLING_DENY_4402` in `parakeet_relay.py:125` passes `personal_limit` through as a connect-time close; the clients render "You reached your personal limit" (`friendly-errors.ts:56`, `session_screen.dart:479`).

## 3. Timeline (git, VERIFIED)

| Commit | Time (+0530) | Change |
|---|---|---|
| `2acf930` | earlier | Feature introduced |
| `26d8b49`, `04b4ba4` | earlier | Inaugural offer ("promo") and its 1000-minute allowance added; promo seconds now count toward the personal limit |
| `d324c1e` | 2026-11-26 15:42 | `promo_used_seconds` given an optional `period_start`; `_personal_room` now sums promo seconds for the current period only (before: lifetime total) |
| `1cd9ad2` | 2026-11-26 17:00 | `_personal_room` made to return `inf`; original block left as comments; 4 tests skipped |

The `_personal_room` docstring states the reason: a user was blocked at about 160 minutes of usage against a cap set to 1000 (and, per their report, briefly 2000); the period-scoping fix was "believed correct" but the live false positive "wasn't root-caused before launch".

## 4. The false-positive block

Reported symptom (owner-relayed, DOC-CLAIM from the docstring): blocked with reason `personal_limit` at about 160 minutes used, cap 1000, and again when briefly raised to 2000.

Facts from code that constrain the explanation:
- `personal_limit` is returned from one place only, `usage._decide` (`grep` over the repo finds no other producer). It is a connect-time or grant-extension denial from the API, not something the relay or a client invents.
- Mid-session relay stops send only `session_limit` or `out_of_minutes` according to my earlier read of `parakeet_relay.py`; I did not re-read it in this pass. So the user saw this at connect time (UNVERIFIED which screen).
- The settings document is read fresh on every call (`db.settings.find_one`), so a stale cached cap is not possible inside the API.
- During the promo offer, `record()` charges the promo ledger only; `included_used_seconds` and add-ons are not touched. So under promo, `used` equals promo seconds plus whatever plan minutes were spent earlier in the period.

## 5. Reproduction (mongomock, scratchpad script, VERIFIED output)

Script: `scratchpad/repro_pl.py` (not in the repo). It re-implements the original `_personal_room` and runs it against ledger rows built by hand.

| Scenario | Setup | Result |
|---|---|---|
| A | Cap 1000 min. 840 min of promo spend in a **previous** period, 160 min in the current one | Pre-`d324c1e` (lifetime sum): room = 0 min, so **blocked at 160 min of this period's usage**. Post-`d324c1e` (period-scoped): room = 840 min, allowed |
| B | Cap 1000 min. `included_used_seconds` = 840 min plus 160 min promo this period | room = 0. The scenario is artificial for a Basic account (plan minutes cap at 300), shown only to demonstrate that plan minutes and promo minutes add together |
| C | Cap 1000 min. 160 min promo this period, nothing else | room = 840, allowed. The normal case works |

## 6. Root-cause assessment

**Confirmed defect (H1): lifetime promo accumulation.** Before `d324c1e`, promo spend from earlier billing periods counted against the current cap, so a user with a long history looked "blocked at about 160 minutes" (their number for the current period) while the counter held much more. Scenario A reproduces exactly that, and the fix is in `a46c582`. VERIFIED by reproduction.

**H1 does not explain the whole report.** The promo allowance is 1000 minutes (`plans.py:75`) and the promo branch of `record()` never writes more than `promo_remaining`, so lifetime promo spend is at most 1000 minutes. A Basic account adds at most 300 plan minutes. With a cap of 2000 the lifetime sum can only reach it if there are large add-ons, a Pro plan with substantial included usage, or a counter that is wrong. So the "briefly 2000, still blocked" part is **unexplained by the code alone**. The root cause is therefore **not fully proven**.

Remaining hypotheses, ranked by how well they fit the evidence:

| Rank | Hypothesis | For | Against / unknown |
|---|---|---|---|
| 1 | The block happened on code that did not yet have `d324c1e` (the running staging process predated the fix or was not restarted) | Fix landed 78 minutes before enforcement was disabled; staging runs as a local process, so a restart is manual (DOC-CLAIM, `start_platform_relay.py` style) | Cannot be checked from the repo; needs process start time against commit time |
| 2 | Add-on or Pro counters large for that account (add-on `seconds_used` is the lifetime of each active add-on, not period-scoped) | Would explain a 2000 cap being hit | Billing is sandbox only; whether that account held add-ons or Pro is unknown |
| 3 | Data inconsistency: duplicate or mis-keyed `settings` rows, or ledger rows with unexpected `source` or `period_start` | Cannot be excluded | `db.py` `_per_user(db.settings)` asks for a unique `user_id` index but silently falls back to a plain index if existing data blocks it, so duplicates are not ruled out (check whether the live index is unique) |
| 4 | Denial reason mislabelled: another path returned a denial the client mapped to "personal limit" | Clients map several 4402 reasons | `personal_limit` has a single producer; low |
| 5 | Period roll resets used seconds so the cap never binds (this is the opposite error) | Real design weakness | Produces false negatives, not the reported false positive |

## 7. Design weaknesses independent of the bug

1. **Three counters mixed into one number.** `included_used_seconds` (period-scoped), add-on `seconds_used` (lifetime of the add-on) and promo ledger rows (scoped by `period_start` only after `d324c1e`) have different scopes. Summing them is fragile.
2. **No observability on denial.** A `personal_limit` response carries no `used_seconds`, `limit_seconds` or `period_start`, and nothing is logged, which is why this could not be root-caused afterwards.
3. **Period roll silently resets the effective cap**, with no UI wording that the limit is per period.
4. **Skipped tests use the feature as a fixture.** `test_overshoot_is_never_charged_beyond_allowance_and_is_recorded` uses `personal_limit_minutes` only to create a tiny allowance, so unrelated overshoot behaviour (never charge beyond allowance, ledger row for overshoot) is currently **untested**.
5. **Platform doc is stale:** `docs/SCRIPTLIV_PLATFORM.md` still says the personal limit blocks sessions.

## 8. Affected tests (all currently skipped, VERIFIED)

| Test | File:line | What it protects |
|---|---|---|
| `test_personal_limit_still_applies` | `tests/test_promo.py:88` | Offer minutes count toward the limit; room arithmetic |
| `test_personal_limit_does_not_carry_over_a_prior_period` | `tests/test_promo.py:100` | The `d324c1e` fix (scenario A, period-scoped) |
| `test_personal_limit_blocks_new_sessions` | `tests/test_usage.py:92` | Deny reason `personal_limit` at connect |
| `test_overshoot_is_never_charged_beyond_allowance_and_is_recorded` | `tests/test_usage.py:134` | Overshoot accounting; uses the feature only as a fixture |

## 9. Proposed fix (NOT implemented; needs approval)

1. **One source of truth.** Compute `personal usage` only from `usage_ledger` rows where `user_id` matches, `period_start == current period_start`, and `source in {included, addon, promo}`. Do not add `included_used_seconds` or add-on `seconds_used` on top. Every charged second already has exactly one ledger row, so this cannot double count and has one scope.
2. **Explicit denial detail.** Return `used_seconds`, `limit_seconds` and `period_start` in the deny payload; log one structured line per `personal_limit` denial (user id hashed, no transcript content).
3. **Kill switch.** An env flag `SCRIPTLIV_PERSONAL_LIMIT_ENFORCE`, default off, read at call time. Re-enabling becomes configuration, not a code revert, and rollback is instant.
4. **Decouple the test fixture** from the feature: add a test helper that shrinks the Basic plan allowance (monkeypatch `PLANS`) so the overshoot test no longer needs `personal_limit_minutes`, and unskip it independently.
5. **Wording:** state in Settings that the limit applies to the current billing period.

## 10. Regression tests to add with the fix

- Cap 1000, 840 min promo in a prior period plus 160 min now: allowed, room 840 (replaces the skipped test at `test_promo.py:100`).
- Same scenario, 2000 cap, large add-on `seconds_used` that predates the period: allowed (add-on lifetime must not leak in).
- Period roll: used resets, room returns to cap; ledger rows from the prior period never counted.
- Cap exactly reached: next `authorize` denies with `personal_limit` and the payload carries `used_seconds == limit_seconds`.
- `record()` never writes more than room; the excess lands in `unbilled_overshoot` (the unskipped overshoot test).
- Cap 0 or null means no limit; cap 1 works; concurrent sessions cannot jointly exceed the cap.
- Property test: random sequences of `record()` and period rolls never produce a room outside `[0, cap]`.
- Kill switch off: `_personal_room` returns infinity regardless of settings.

## 11. Production data needed before re-enabling (read-only; owner decides who runs them)

For the affected account only; no credentials or transcript text involved:
1. `settings` document: `personal_limit_minutes` and its history if any.
2. `subscriptions` document: `plan`, `period_start`, `included_used_seconds`.
3. `addons` for that user: `seconds_total`, `seconds_used`, `expires_at`.
4. `usage_ledger` rows grouped by `source` and `period_start` with sums.
5. Staging API process start time versus commit time `d324c1e`.
6. API logs around the block, if retained.

## 12. Gate to re-enable

Enforcement should come back only when: the root cause is confirmed or the fix makes the counter provably single-sourced; the four tests are unskipped and passing; the kill switch exists; the denial payload carries the numbers; and the owner approves. Until then it stays off and user-facing copy must not promise that a personal limit works.

## 13. Status update 2026-12-03 (read-only checks; nothing run against data)

- **No historical process evidence.** Every python, node and ngrok process on the machine started on 2026-12-03 after the 12:59 boot, so what the staging API ran on 11-26 cannot be observed.
- **No log evidence.** The only API log, `scriptliv_api/logs/api.out`, was last written on 11-10, 16 days before the 11-26 block.
- **Root cause stays UNPROVEN.** Hypothesis 1 (the block ran on code without `d324c1e`) can be neither confirmed nor disproven. No hypothesis in §6 is confirmed or ruled out.
- **Queries Q1 to Q5 (§11)** are approved in scope but must be run by an authorized operator. Rules: masked user id; results shared in chat only; no connection strings, credentials or emails. I have no database access and did not run them. Items 5 and 6 of §11 (process start time versus commit time, API logs) are the checks done above, with the result stated here.
- **No fix is approved.** The §9 proposal and any "defense-in-depth" change remain proposals only, and enforcement stays off.
- **Denial observability gap unchanged.** A denied request carries no used or limit numbers and nothing is logged, so a repeat of the 11-26 block could not be diagnosed after the fact (§7, §12).
