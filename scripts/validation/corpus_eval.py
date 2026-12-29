"""Manifest-driven evaluation: aggregate + grouped WER and punctuation F1, for two variants (Parakeet-only,
Parakeet + Canary refine), plus refinement latency summary.

Runs no ASR model. Every entry's hypothesis text (hyp_parakeet, hyp_refined) must already exist when it reaches
this module -- produced elsewhere, e.g. by a harness like scripts/local_validation_mac/run/e2e_probe.py run
against a real relay. This file only ever consumes already-produced text; it has no model-loading or inference
code and no path that could acquire any.

Reuses wer_score.corpus_wer/report and punct_score.corpus_punct_f1/report exactly as reviewed and tested --
nothing about WER or punctuation scoring is reimplemented or altered here.

Entry shape (plain dict, matching svarah_manifest.SvarahManifestEntry.to_dict() plus two hypothesis fields):
    {"id": ..., "text": <reference>, "recording_id": ..., "l1": ...,
     "hyp_parakeet": <str>, "hyp_refined": <str>, "refine_latency_s": <float, optional>}
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

from punct_score import CorpusPunctResult, corpus_punct_f1
from punct_score import report as punct_report
from wer_score import CorpusResult, corpus_wer, report as wer_report

VARIANT_FIELD = {"parakeet": "hyp_parakeet", "refined": "hyp_refined"}


def _pairs(entries: list[dict], variant: str) -> list[tuple[str, str, str]]:
    field = VARIANT_FIELD[variant]
    return [(e["id"], e[field], e["text"]) for e in entries]


def evaluate(entries: list[dict], variant: str) -> tuple[CorpusResult, CorpusPunctResult]:
    """variant: "parakeet" or "refined". Returns (wer_result, punct_result) for the whole entry list, unfiltered."""
    pairs = _pairs(entries, variant)
    return corpus_wer(pairs), corpus_punct_f1(pairs)


def breakdown_by(entries: list[dict], variant: str, key: str) -> dict[str, tuple[CorpusResult, CorpusPunctResult]]:
    """Group entries by entry[key] (e.g. "recording_id" or "l1"), evaluate each group separately. Caller is
    responsible for labeling "recording_id" groups honestly as recording-based, not speaker-based -- see
    svarah_manifest.py's module docstring for why that distinction is load-bearing here."""
    groups: dict[str, list[dict]] = {}
    for e in entries:
        groups.setdefault(e.get(key) or "(unknown)", []).append(e)
    return {k: evaluate(v, variant) for k, v in groups.items()}


@dataclass
class LatencyStats:
    n: int
    mean_s: float | None
    median_s: float | None
    p95_s: float | None


def latency_summary(entries: list[dict]) -> LatencyStats:
    """Refinement latency (refine_latency_s), present only for entries that went through Canary. Entries without
    the field are skipped, not treated as 0 -- a missing measurement is not the same as an instant one."""
    values = [e["refine_latency_s"] for e in entries if e.get("refine_latency_s") is not None]
    if not values:
        return LatencyStats(0, None, None, None)
    values_sorted = sorted(values)
    p95_idx = min(int(0.95 * len(values_sorted)), len(values_sorted) - 1)
    return LatencyStats(len(values), statistics.mean(values), statistics.median(values), values_sorted[p95_idx])


def report_full(entries: list[dict]) -> str:
    """Top-level report: aggregate WER + punctuation for both variants, per-accent (l1) breakdown, per-recording
    breakdown (explicitly labeled as not speaker-disjoint), refinement latency. Matches the comparison report
    shape from the 2026-12-08 request (overall WER, punctuation F1, accent-wise WER, speaker-wise WER, latency),
    with "speaker-wise" relabeled "recording-wise" to stay honest about what Svarah's filenames actually give."""
    lines = [f"=== Corpus: {len(entries)} clip(s) ===\n"]

    for variant, label in (("parakeet", "Parakeet only"), ("refined", "Parakeet + Canary refine")):
        wer_r, punct_r = evaluate(entries, variant)
        lines.append(f"--- {label} ---")
        lines.append(wer_report(wer_r))
        lines.append(punct_report(punct_r))
        lines.append("")

    lines.append("--- Refinement latency (Parakeet + Canary) ---")
    lat = latency_summary(entries)
    if lat.n:
        lines.append(f"n={lat.n}  mean={lat.mean_s:.2f}s  median={lat.median_s:.2f}s  p95={lat.p95_s:.2f}s")
    else:
        lines.append("no refine_latency_s values present")
    lines.append("")

    for key, group_label in (("l1", "accent (primary_language)"), ("recording_id", "recording (NOT a verified speaker id -- see svarah_manifest.py)")):
        lines.append(f"--- Breakdown by {group_label}, Parakeet + Canary refine ---")
        for group, (wer_r, _punct_r) in sorted(breakdown_by(entries, "refined", key).items()):
            lines.append(f"  {group}: {wer_report(wer_r).splitlines()[0]}")
        lines.append("")

    return "\n".join(lines)
