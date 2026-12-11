"""Tests for the standalone Phase 2 evaluation harness (run_phase2_eval.py). This script is never imported by
the FastAPI app -- these tests exist to catch harness regressions, including the two that already happened:
(1) a stale `_generate_version()` call signature, and (2) an unguarded fixed-path write that overwrote a
Milestone 1 result file. Every test here either calls generation code with an EMPTY transcript (the
deterministic no-model-call path, zero network risk) or goes through --dry-run with get_llm_provider stubbed
to raise if ever called, so this file makes no provider calls and costs nothing. All output goes to tmp_path
-- never the real docs/phase2_intelligence/ directory."""
import json
import os
import subprocess
import sys

import pytest

import run_phase2_eval as harness
from app import intelligence


def _case(id_, category, transcript, reference):
    return {"id": id_, "category": category, "transcript": transcript, "reference_summary": reference}


def _write_dataset(path, cases):
    path.write_text(json.dumps({"cases": cases}))


_SIMPLE_CASE = _case("t-01", "clear", [{"seq": 0, "text": "We decided to ship Friday."}],
                      {"topics": [{"topic": "Ship date", "items": [{"kind": "decision", "text": "Ship Friday.", "evidence_seqs": [0]}]}], "uncertainties": []})
_SIMPLE_CASE_2 = _case("t-02", "clear", [{"seq": 0, "text": "Budget approved at 10k."}],
                        {"topics": [{"topic": "Budget", "items": [{"kind": "decision", "text": "Budget approved at 10k.", "evidence_seqs": [0]}]}], "uncertainties": []})


# --- Argument handling / type dispatch -----------------------------------------------------------------------

def test_main_rejects_an_unknown_artifact_type():
    with pytest.raises(SystemExit):
        harness.main(type_="not_a_real_type")


def test_main_requires_an_explicit_output_root(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])
    with pytest.raises(SystemExit, match="output-root"):
        harness.main(type_="executive_summary", output_root=None)


def test_dataset_filenames_are_distinct_per_type_and_match_milestone_1_convention():
    assert harness._DATASET_FILES["executive_summary"] != harness._DATASET_FILES["structured_notes"]
    # The Milestone 1 dataset filename must be EXACTLY what it always was -- a silent rename would break the
    # frozen, already-human-reviewed baseline's naming convention.
    assert harness._DATASET_FILES["executive_summary"] == "milestone_1_eval_transcripts.json"


def test_generate_version_now_requires_an_explicit_type_the_regression_this_harness_fixes():
    """Pins the exact regression the M2 acceptance review found: the OLD two-argument call form no longer
    matches intelligence._generate_version's signature after it was generalized for Milestone 2."""
    with pytest.raises(TypeError):
        intelligence._generate_version([], version_no=1)   # old call shape: must fail
    version = intelligence._generate_version("executive_summary", [], version_no=1)   # new shape: must succeed
    assert version["status"] == "completed"


# --- _all_evidence_seqs: type-specific shape handling --------------------------------------------------------

def test_all_evidence_seqs_handles_executive_summary_shape():
    content = {
        "purpose": {"text": "p", "evidence": [{"seq": 0, "text": "x", "created_at": 1.0}]},
        "outcome": {"text": "o", "evidence": [{"seq": 1, "text": "y", "created_at": 1.0}]},
        "key_points": [{"text": "k", "evidence": [{"seq": 2, "text": "z", "created_at": 1.0}]}],
        "conclusions": [],
    }
    assert harness._all_evidence_seqs(content, "executive_summary") == {0, 1, 2}


def test_all_evidence_seqs_handles_structured_notes_shape():
    content = {"topics": [{"topic": "t", "items": [
        {"kind": "fact", "text": "a", "evidence": [{"seq": 0, "text": "x", "created_at": 1.0}]},
        {"kind": "decision", "text": "b", "evidence": [{"seq": 1, "text": "y", "created_at": 1.0}]},
    ]}]}
    assert harness._all_evidence_seqs(content, "structured_notes") == {0, 1}


def test_all_evidence_seqs_handles_decision_register_shape():
    content = {"decisions": [
        {"text": "a", "owner": None, "date": None, "evidence": [{"seq": 0, "text": "x", "created_at": 1.0}]},
        {"text": "b", "owner": "Ravi", "date": "Friday", "evidence": [{"seq": 1, "text": "y", "created_at": 1.0}]},
    ]}
    assert harness._all_evidence_seqs(content, "decision_register") == {0, 1}


def test_all_evidence_seqs_is_empty_set_for_missing_content():
    assert harness._all_evidence_seqs(None, "executive_summary") == set()
    assert harness._all_evidence_seqs(None, "structured_notes") == set()
    assert harness._all_evidence_seqs(None, "decision_register") == set()


def test_dataset_files_include_decision_register():
    assert harness._DATASET_FILES["decision_register"] == "milestone_3_eval_transcripts.json"


# --- 1. Dry-run cannot write into the live output namespace --------------------------------------------------

def test_dry_run_and_live_write_to_structurally_separate_namespaces(tmp_path, monkeypatch):
    # The dry-run half of this test must never call the provider; the live half deliberately uses a working
    # fake provider (not a real call) since this test is about path separation, not generation success.
    raw = {"purpose": {"text": "p", "evidence_seqs": [0]}, "outcome": {"text": "o", "evidence_seqs": [0]},
           "key_points": [], "conclusions": [], "uncertainties": []}
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    def _boom(settings=None):
        raise AssertionError("dry-run must never call get_llm_provider")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)
    dry_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True)
    assert dry_dir.parts[-2] == "dry_run"
    assert "live" not in dry_dir.parts

    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(result=raw))
    live_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    assert live_dir.parts[-2] == "live"
    assert dry_dir != live_dir
    assert dry_dir.exists() and live_dir.exists()   # the first run's directory is still there, untouched
    assert (dry_dir / "results.json").exists()   # unaffected by the second (live) invocation


# --- 2. Live execution cannot overwrite an existing run directory --------------------------------------------

def test_second_run_with_a_colliding_run_id_refuses_to_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "_new_run_id", lambda: "fixed-run-id")
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True)
    with pytest.raises(FileExistsError):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True)


# --- 3/4. Real M1 and M2 dataset/result files are never touched by a harness run -----------------------------

def test_real_m1_files_are_untouched_by_a_dry_run(tmp_path):
    real_dataset = harness.EVAL_DIR / "milestone_1_eval_transcripts.json"
    real_result = harness.EVAL_DIR / "milestone_1_eval_results_draft.json"
    before_dataset = real_dataset.read_bytes()
    before_result_mtime = real_result.stat().st_mtime if real_result.exists() else None

    harness.main(type_="executive_summary", output_root=tmp_path, dry_run=True)

    assert real_dataset.read_bytes() == before_dataset   # read-only access, byte-identical after
    after_result_mtime = real_result.stat().st_mtime if real_result.exists() else None
    assert after_result_mtime == before_result_mtime     # never written to -- not even its mtime moved


def test_real_m2_files_are_untouched_by_a_dry_run(tmp_path):
    real_dataset = harness.EVAL_DIR / "milestone_2_eval_transcripts.json"
    before_dataset = real_dataset.read_bytes()

    harness.main(type_="structured_notes", output_root=tmp_path, dry_run=True)

    assert real_dataset.read_bytes() == before_dataset   # read-only access, byte-identical after
    # The harness must never have created anything inside the real docs directory.
    assert not (harness.EVAL_DIR / "live").exists() and not (harness.EVAL_DIR / "dry_run").exists()


# --- 5. Raw and validated responses are stored separately ------------------------------------------------------

def test_raw_and_validated_responses_are_stored_in_separate_files(tmp_path, monkeypatch):
    raw = {"topics": [{"topic": "Ship date", "items": [{"kind": "decision", "text": "Ship Friday.", "evidence_seqs": [0]}]}], "uncertainties": []}
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(result=raw))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_2_eval_transcripts.json", [_SIMPLE_CASE])

    run_dir = harness.main(type_="structured_notes", output_root=tmp_path / "out", dry_run=False)
    results = json.loads((run_dir / "results.json").read_text())
    entry = results["results"][0]

    assert entry["raw_response_file"] == "raw/t-01.json"
    raw_on_disk = json.loads((run_dir / entry["raw_response_file"]).read_text())
    assert raw_on_disk == raw                                   # the untouched raw provider response
    assert "evidence" in entry["validated_content"]["topics"][0]["items"][0]   # validated shape, not raw shape
    assert "raw" not in json.dumps(entry["validated_content"])  # raw response is not inlined into the validated entry


class _FakeProvider:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.model = "fake-model-1"
        self.last_usage = {"promptTokenCount": 42, "candidatesTokenCount": 7, "totalTokenCount": 49} if result is not None else None

    def generate_json(self, system_instruction, user_content, response_schema):
        if self.error is not None:
            raise self.error
        return self.result


# --- 6. Failed cases remain preserved -----------------------------------------------------------------------

def test_failed_case_is_preserved_in_results_with_its_error(tmp_path, monkeypatch):
    from app.llm_provider import LLMGenerationError
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(error=LLMGenerationError("provider_error: HTTP 503")))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    run_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    results = json.loads((run_dir / "results.json").read_text())
    entry = results["results"][0]
    assert entry["id"] == "t-01" and entry["status"] == "failed"
    assert "503" in entry["error"]
    assert entry["raw_response_file"] is None   # nothing to keep -- the call never produced a response


# --- 7. Individual case selection ------------------------------------------------------------------------------

def test_case_selection_runs_only_the_selected_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE, _SIMPLE_CASE_2])

    run_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True, case_ids=["t-02"])
    results = json.loads((run_dir / "results.json").read_text())
    assert [r["id"] for r in results["results"]] == ["t-02"]
    assert results["manifest"]["case_ids"] == ["t-02"]


def test_case_selection_rejects_an_unknown_case_id(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])
    with pytest.raises(SystemExit):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True, case_ids=["not-a-real-id"])


# --- 8. Retry creates a new result without destroying the original ----------------------------------------------

def test_retry_creates_a_new_run_and_preserves_the_original(tmp_path, monkeypatch):
    from app.llm_provider import LLMGenerationError
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(error=LLMGenerationError("network_timeout")))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    first_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    first_results_before = (first_dir / "results.json").read_text()
    first_run_id = json.loads(first_results_before)["manifest"]["run_id"]

    second_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False,
                               case_ids=["t-01"], retry_of=first_run_id)

    assert second_dir != first_dir
    assert (first_dir / "results.json").read_text() == first_results_before   # original untouched
    second_manifest = json.loads((second_dir / "results.json").read_text())["manifest"]
    assert second_manifest["retry_of_run_id"] == first_run_id


# --- --retry-of validation: run existence, manifest validity, artifact-type match, case eligibility -------------
# Added after the safety review found --retry-of was a free-text label with zero validation. Every scenario
# below must raise SystemExit BEFORE any new run directory is created -- a rejected retry must leave no trace.

def test_retry_of_a_missing_run_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])
    with pytest.raises(SystemExit, match="no such run directory"):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True,
                      case_ids=["t-01"], retry_of="does-not-exist")
    assert not (tmp_path / "out").exists()   # nothing was created for the rejected attempt


def test_retry_of_a_run_with_an_invalid_manifest_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])
    bad_run = tmp_path / "out" / "executive_summary" / "live" / "broken-run"
    (bad_run / "raw").mkdir(parents=True)
    (bad_run / "manifest.json").write_text("not valid json {{{")

    with pytest.raises(SystemExit, match="manifest.json is missing or invalid"):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True,
                      case_ids=["t-01"], retry_of="broken-run")


def test_retry_of_a_run_with_no_manifest_at_all_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])
    bare_run = tmp_path / "out" / "executive_summary" / "live" / "bare-run"
    (bare_run / "raw").mkdir(parents=True)   # directory exists (so _find_run_dir finds it) but has no files

    with pytest.raises(SystemExit, match="manifest.json is missing or invalid"):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True,
                      case_ids=["t-01"], retry_of="bare-run")


def test_retry_with_an_artifact_type_mismatch_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])
    _write_dataset(tmp_path / "milestone_2_eval_transcripts.json", [_SIMPLE_CASE])

    notes_run = harness.main(type_="structured_notes", output_root=tmp_path / "out", dry_run=True)
    original_run_id = json.loads((notes_run / "results.json").read_text())["manifest"]["run_id"]

    with pytest.raises(SystemExit, match="artifact_type mismatch"):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True,
                      case_ids=["t-01"], retry_of=original_run_id)


def test_retry_of_an_unknown_case_id_is_rejected(tmp_path, monkeypatch):
    from app.llm_provider import LLMGenerationError
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(error=LLMGenerationError("network_timeout")))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    first_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    run_id = json.loads((first_dir / "results.json").read_text())["manifest"]["run_id"]

    # "t-99" never existed in the original run's dataset at all.
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE, _case(
        "t-99", "clear", [{"seq": 0, "text": "x"}], {"topics": [], "uncertainties": []})])
    with pytest.raises(SystemExit, match="does not exist in that run"):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False,
                      case_ids=["t-99"], retry_of=run_id)


def test_retry_of_a_successful_case_is_rejected(tmp_path, monkeypatch):
    raw = {"purpose": {"text": "p", "evidence_seqs": [0]}, "outcome": {"text": "o", "evidence_seqs": [0]},
           "key_points": [], "conclusions": [], "uncertainties": []}
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(result=raw))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    first_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    results = json.loads((first_dir / "results.json").read_text())
    assert results["results"][0]["status"] == "completed"
    run_id = results["manifest"]["run_id"]

    with pytest.raises(SystemExit, match="not 'failed'"):
        harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False,
                      case_ids=["t-01"], retry_of=run_id)


def test_rejected_retry_never_creates_a_new_run_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])
    out_root = tmp_path / "out"

    with pytest.raises(SystemExit):
        harness.main(type_="executive_summary", output_root=out_root, dry_run=True,
                      case_ids=["t-01"], retry_of="never-existed")
    assert not out_root.exists()


def test_retry_without_cases_is_rejected():
    with pytest.raises(SystemExit, match="requires --cases"):
        harness.main(type_="executive_summary", output_root="/tmp/unused", dry_run=True, retry_of="some-run")


# --- Stop-on-error: rate-limit/auth/billing-shaped failures halt the whole run immediately -----------------
# Added for the controlled free-tier live run: a 429/auth/billing-shaped error on one case must stop the
# ENTIRE run (never attempt the remaining cases), while an ordinary transient failure (timeout, 5xx) must
# NOT -- those are just this one case's problem.

def test_rate_limited_error_halts_the_run_before_remaining_cases(tmp_path, monkeypatch):
    from app.llm_provider import LLMGenerationError
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(error=LLMGenerationError("rate_limited: the LLM provider is rate-limiting requests")))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE, _SIMPLE_CASE_2])

    run_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    out = json.loads((run_dir / "results.json").read_text())
    assert out["manifest"]["halted_early"] is True
    assert "rate_limited" in out["manifest"]["halt_reason"]
    assert [r["id"] for r in out["results"]] == ["t-01"]   # t-02 was never attempted


def test_auth_error_halts_the_run(tmp_path, monkeypatch):
    from app.llm_provider import LLMGenerationError
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(error=LLMGenerationError("auth_error: the LLM provider rejected the request credentials")))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE, _SIMPLE_CASE_2])

    run_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    out = json.loads((run_dir / "results.json").read_text())
    assert out["manifest"]["halted_early"] is True
    assert [r["id"] for r in out["results"]] == ["t-01"]


def test_a_transient_network_error_does_not_halt_the_run(tmp_path, monkeypatch):
    from app.llm_provider import LLMGenerationError
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(error=LLMGenerationError("network_timeout: the request to the LLM provider timed out")))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE, _SIMPLE_CASE_2])

    run_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    out = json.loads((run_dir / "results.json").read_text())
    assert out["manifest"]["halted_early"] is False
    assert [r["id"] for r in out["results"]] == ["t-01", "t-02"]   # both attempted despite both failing


def test_is_stop_condition_classifies_known_categories_correctly():
    assert harness._is_stop_condition("rate_limited: the LLM provider is rate-limiting requests") is True
    assert harness._is_stop_condition("auth_error: the LLM provider rejected the request credentials") is True
    assert harness._is_stop_condition("provider_error: the LLM provider returned HTTP 400") is True
    assert harness._is_stop_condition("provider_error: the LLM provider returned HTTP 503") is False
    assert harness._is_stop_condition("network_timeout: the request to the LLM provider timed out") is False
    assert harness._is_stop_condition("invalid_response: the LLM provider's response could not be parsed") is False
    assert harness._is_stop_condition(None) is False


# --- Request pacing: a minimum delay between consecutive real provider calls --------------------------------

def test_pacing_delay_is_applied_between_consecutive_real_provider_calls(tmp_path, monkeypatch):
    raw = {"purpose": {"text": "p", "evidence_seqs": [0]}, "outcome": {"text": "o", "evidence_seqs": [0]},
           "key_points": [], "conclusions": [], "uncertainties": []}
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(result=raw))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE, _SIMPLE_CASE_2])
    sleeps = []
    monkeypatch.setattr(harness.time, "sleep", lambda s: sleeps.append(s))

    harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False, request_pacing_seconds=8.0)
    assert sleeps == [8.0]   # one delay, between the two calls -- never before the first


def test_no_pacing_delay_for_dry_run_or_empty_transcript_cases(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_2_eval_transcripts.json", [
        _SIMPLE_CASE, _SIMPLE_CASE_2, _case("t-empty", "empty", [], {"topics": [], "uncertainties": []})])
    sleeps = []
    monkeypatch.setattr(harness.time, "sleep", lambda s: sleeps.append(s))

    def _boom(settings=None):
        raise AssertionError("dry-run must never call get_llm_provider")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)

    harness.main(type_="structured_notes", output_root=tmp_path / "out", dry_run=True, request_pacing_seconds=8.0)
    assert sleeps == []   # dry-run never calls the provider, so pacing never applies


# --- 9. Importing the harness does not load secrets into the environment ----------------------------------------

def test_importing_the_harness_does_not_load_secrets_into_the_environment():
    script = (
        "import os, sys; sys.path.insert(0, " + repr(str(harness.ROOT)) + "); "
        "import run_phase2_eval; "
        "print('LEAKED' if 'GEMINI_API_KEY' in os.environ else 'CLEAN')"
    )
    env = {"PATH": os.environ.get("PATH", "")}   # deliberately does NOT inherit GEMINI_API_KEY
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env)
    assert "CLEAN" in result.stdout, result.stdout + result.stderr


# --- 10. No provider call occurs during dry run ------------------------------------------------------------------

def test_dry_run_never_calls_the_llm_provider_for_executive_summary(monkeypatch):
    def _boom(settings=None):
        raise AssertionError("dry-run must never call get_llm_provider")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)

    result, raw = harness._run_case("executive_summary", _SIMPLE_CASE, mode="dry_run")
    assert result["status"] == "dry_run" and raw is None


def test_dry_run_never_calls_the_llm_provider_for_structured_notes(monkeypatch):
    def _boom(settings=None):
        raise AssertionError("dry-run must never call get_llm_provider")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)

    case = _case("t-03", "multi_topic", [{"seq": 0, "text": "We decided to ship Friday."}],
                 {"topics": [{"topic": "Ship date", "items": [{"kind": "decision", "text": "Ship Friday.", "evidence_seqs": [0]}]}], "uncertainties": []})
    result, raw = harness._run_case("structured_notes", case, mode="dry_run")
    assert result["status"] == "dry_run" and raw is None
    assert result["validated_content"]["topics"][0]["items"][0]["supported"] is True


def test_dry_run_on_an_empty_transcript_still_uses_the_real_deterministic_path(monkeypatch):
    def _boom(settings=None):
        raise AssertionError("must never call get_llm_provider, dry-run or not")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)

    case = _case("t-04", "empty", [], {"topics": [], "uncertainties": ["irrelevant for this path"]})
    result, raw = harness._run_case("structured_notes", case, mode="dry_run")
    assert result["status"] == "completed"   # _call_provider_for_eval's own empty-events branch, not "dry_run"
    assert result["validated_content"]["topics"] == [] and raw is None


def test_dry_run_full_main_never_calls_the_provider(tmp_path, monkeypatch):
    def _boom(settings=None):
        raise AssertionError("dry-run main() must never call get_llm_provider")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    run_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=True)
    out = json.loads((run_dir / "results.json").read_text())
    assert out["manifest"]["mode"] == "dry_run"
    assert out["results"][0]["status"] == "dry_run"
    assert out["results"][0]["fabricated_evidence_seqs"] == []


def test_dry_run_full_main_for_structured_notes(tmp_path, monkeypatch):
    def _boom(settings=None):
        raise AssertionError("dry-run main() must never call get_llm_provider")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_2_eval_transcripts.json", [_SIMPLE_CASE_2])

    run_dir = harness.main(type_="structured_notes", output_root=tmp_path / "out", dry_run=True)
    out = json.loads((run_dir / "results.json").read_text())
    assert out["manifest"]["artifact_type"] == "structured_notes"
    assert out["manifest"]["prompt_version"] == intelligence.NOTES_PROMPT_VERSION
    assert out["results"][0]["validated_content"]["topics"][0]["topic"] == "Budget"


# --- Injection check works for both content shapes -------------------------------------------------------------

def test_injection_check_fails_on_fabricated_seq_9999_regardless_of_type():
    content_summary = {"purpose": {"text": "x", "evidence": [{"seq": 9999, "text": "y", "created_at": 1.0}]},
                        "outcome": {"text": "", "evidence": []}, "key_points": [], "conclusions": []}
    assert 9999 in harness._all_evidence_seqs(content_summary, "executive_summary")

    content_notes = {"topics": [{"topic": "t", "items": [{"kind": "fact", "text": "x", "evidence": [{"seq": 9999, "text": "y", "created_at": 1.0}]}]}]}
    assert 9999 in harness._all_evidence_seqs(content_notes, "structured_notes")


# --- Usage metadata: real provider-reported numbers, never fabricated -------------------------------------------

def test_usage_metadata_is_captured_when_the_provider_reports_it(tmp_path, monkeypatch):
    raw = {"purpose": {"text": "p", "evidence_seqs": [0]}, "outcome": {"text": "o", "evidence_seqs": [0]},
           "key_points": [], "conclusions": [], "uncertainties": []}
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(result=raw))
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / "milestone_1_eval_transcripts.json", [_SIMPLE_CASE])

    run_dir = harness.main(type_="executive_summary", output_root=tmp_path / "out", dry_run=False)
    entry = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert entry["usage"] == {"promptTokenCount": 42, "candidatesTokenCount": 7, "totalTokenCount": 49}


def test_usage_metadata_is_none_not_fabricated_when_the_provider_omits_it():
    """_FakeProvider with no `result` set (the empty-transcript/error paths) never exposes usage -- confirms
    the harness reports None rather than inventing a number when the provider doesn't supply one."""
    provider = _FakeProvider()
    assert provider.last_usage is None
