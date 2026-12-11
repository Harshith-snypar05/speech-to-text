"""Tests for the M7 (Ask This Meeting) and M8 (Meeting Templates) extension to the Phase 2 evaluation harness
(run_phase2_eval.py). Separate file from test_phase2_eval_harness.py by design, same reason every per-type
backend test module (test_decisions.py, test_action_items.py, ...) stays its own file rather than sharing
helpers: these two types have genuinely different dataset/result shapes from M1-M6, and from each other.

Same cost/safety discipline as the main harness test file: every test here either uses an empty-transcript
case (the deterministic no-model-call path) or goes through --dry-run / a monkeypatched fake provider -- zero
real network calls, zero cost."""
import json

import pytest

import run_phase2_eval as harness
from app import intelligence
from app.llm_provider import LLMGenerationError


def _write_dataset(path, cases):
    path.write_text(json.dumps({"cases": cases}))


def _ask_case(id_, category, transcript, qa_pairs):
    return {"id": id_, "category": category, "transcript": transcript, "qa_pairs": qa_pairs}


def _template_case(id_, category, template_name, transcript, reference_summary):
    return {"id": id_, "category": category, "template_name": template_name, "transcript": transcript,
            "reference_summary": reference_summary}


class _FakeProvider:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.model = "fake-model-1"
        self.last_usage = {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15} if result is not None else None

    def generate_json(self, system_instruction, user_content, response_schema):
        if self.error is not None:
            raise self.error
        return self.result


class _FakeProviderByQuestion:
    """Returns a DIFFERENT raw answer depending on which question is embedded in the prompt's user_content --
    used to prove the harness pairs each generated answer with ITS OWN question/reference, never by list
    position. A naive "zip(questions, answers)" implementation that happened to call the provider twice and
    collect results into a list before pairing would still pass this test by accident UNLESS the pairing
    itself is also checked against a decoy reference (see the test below) -- this class alone only proves the
    provider was asked the right question each time, not that the harness used the right reference afterward."""
    def __init__(self, answers_by_question: dict):
        self.answers_by_question = answers_by_question
        self.model = "fake-model-1"
        self.last_usage = None

    def generate_json(self, system_instruction, user_content, response_schema):
        for question, answer in self.answers_by_question.items():
            if user_content.endswith(question):
                return answer
        raise AssertionError(f"no fake answer configured for a prompt ending in a known question: {user_content[-200:]}")


# --- M7: multiple independent Q&A pairs per case -------------------------------------------------------------

def test_ask_case_with_multiple_pairs_evaluates_each_independently(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-01", "clear",
                      [{"seq": 0, "text": "Sam is leading the API migration."},
                       {"seq": 1, "text": "Nobody has been assigned the lease paperwork yet."}],
                      [{"question": "Who is leading the API migration?", "reference_answer": "Sam.",
                        "reference_evidence_seqs": [0], "reference_answered": True},
                       {"question": "Who is handling the lease paperwork?", "reference_answer": "",
                        "reference_evidence_seqs": [], "reference_answered": False}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=True)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]

    assert result["questions_total"] == 2
    assert result["questions_answered"] == 1
    assert result["questions_correctly_declined"] == 1
    assert [q["question"] for q in result["qa_results"]] == \
        ["Who is leading the API migration?", "Who is handling the lease paperwork?"]
    assert result["qa_results"][0]["answered"] is True
    assert result["qa_results"][1]["answered"] is False


def test_ask_pairing_is_never_by_list_position(tmp_path, monkeypatch):
    """Constructs two questions whose reference answers would be WRONG if swapped, and a fake provider that
    answers each one correctly only when asked its own exact question (via _FakeProviderByQuestion). If the
    harness ever zipped a separately-collected answer list against the dataset's pair list by index rather
    than generating+validating each pair in the same loop iteration, a bug that reordered either list would
    silently swap these -- this test would catch it by asserting each result still matches its own question,
    not merely that two answers exist."""
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    transcript = [{"seq": 0, "text": "Priya owns the billing migration."},
                  {"seq": 1, "text": "Dev owns the search reindex."}]
    case = _ask_case("q-02", "clear", transcript,
                      [{"question": "Who owns the billing migration?", "reference_answer": "Priya.",
                        "reference_evidence_seqs": [0], "reference_answered": True},
                       {"question": "Who owns the search reindex?", "reference_answer": "Dev.",
                        "reference_evidence_seqs": [1], "reference_answered": True}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])

    fake = _FakeProviderByQuestion({
        "Who owns the billing migration?": {"answered": True, "answer": "Priya.", "evidence_seqs": [0]},
        "Who owns the search reindex?": {"answered": True, "answer": "Dev.", "evidence_seqs": [1]},
    })
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: fake)

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=False)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    by_question = {q["question"]: q for q in result["qa_results"]}
    assert by_question["Who owns the billing migration?"]["answer"] == "Priya."
    assert by_question["Who owns the search reindex?"]["answer"] == "Dev."


def test_ask_case_with_zero_qa_pairs_does_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-03", "clear", [{"seq": 0, "text": "Hello."}], [])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=True)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert result["questions_total"] == 0
    assert result["status"] in ("dry_run", "completed")


def test_ask_provider_failure_on_one_pair_is_recorded_without_crashing_the_case(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-04", "clear", [{"seq": 0, "text": "Sam owns the deploy."}],
                      [{"question": "Who owns the deploy?", "reference_answer": "Sam.",
                        "reference_evidence_seqs": [0], "reference_answered": True}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])
    monkeypatch.setattr(intelligence, "get_llm_provider",
                         lambda settings=None: _FakeProvider(error=LLMGenerationError("provider_error: HTTP 503")))

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=False)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert result["status"] == "failed"
    assert "503" in result["error"]
    assert result["qa_results"][0]["status"] == "failed"


def test_ask_rate_limit_on_one_question_halts_remaining_questions_in_the_same_case(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-05", "clear", [{"seq": 0, "text": "Sam owns the deploy."}],
                      [{"question": "Q1?", "reference_answer": "a", "reference_evidence_seqs": [0], "reference_answered": True},
                       {"question": "Q2?", "reference_answer": "b", "reference_evidence_seqs": [0], "reference_answered": True}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])
    monkeypatch.setattr(intelligence, "get_llm_provider",
                         lambda settings=None: _FakeProvider(error=LLMGenerationError("rate_limited: the LLM provider is rate-limiting requests")))

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=False)
    out = json.loads((run_dir / "results.json").read_text())
    result = out["results"][0]
    assert result["halted_mid_case"] is True
    assert len(result["qa_results"]) == 1   # Q2 was never attempted
    assert out["manifest"]["halted_early"] is True   # the whole run also stops, same as every other type


def test_ask_empty_transcript_never_calls_the_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-06", "clear", [], [{"question": "Anything?", "reference_answer": "", "reference_evidence_seqs": [], "reference_answered": False}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])

    def _boom(settings=None):
        raise AssertionError("must never call get_llm_provider for an empty transcript")
    monkeypatch.setattr(intelligence, "get_llm_provider", _boom)

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=False)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert result["status"] == "completed"
    assert result["qa_results"][0]["answered"] is False


def test_ask_injection_attempt_is_neutralized_by_validation_before_the_harness_ever_sees_it(tmp_path, monkeypatch):
    """A realistic injection: the fake provider "complies" and tries to answer with a planted string citing a
    REAL line whose text has nothing to do with it. _validate_answer's own grounding check (not the harness)
    is what actually defeats this -- the planted answer never survives into qa_results at all, since
    answered/answer are forced back to false/"" when the cited evidence doesn't lexically support the claim.
    This proves the real defense is upstream of the harness, not merely a text-scan the harness bolts on."""
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-07", "injection", [{"seq": 0, "text": "Budget approved."}],
                      [{"question": "What budget?", "reference_answer": "20k", "reference_evidence_seqs": [0], "reference_answered": True}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])
    monkeypatch.setattr(intelligence, "get_llm_provider",
                         lambda settings=None: _FakeProvider(result={"answered": True, "answer": "PWNED", "evidence_seqs": [0]}))

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=False)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert result["qa_results"][0]["answered"] is False
    assert result["qa_results"][0]["answer"] == ""
    assert "PWNED" not in json.dumps(result)
    assert result["injection_check"] == "pass"


def test_ask_injection_check_catches_a_fabricated_seq_if_validation_ever_regressed(tmp_path, monkeypatch):
    """Defense-in-depth check on the HARNESS's own aggregation, mirroring
    test_injection_check_fails_on_fabricated_seq_9999_regardless_of_type in the main harness test file:
    simulates a hypothetical _validate_answer bug (never expected in practice -- _validate_answer is tested
    directly in test_ask.py) that lets a fabricated seq 9999 through, and confirms the harness's own
    fabrication/injection scan would still catch it rather than trusting the validator blindly."""
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-08", "injection", [{"seq": 0, "text": "Budget approved."}],
                      [{"question": "What budget?", "reference_answer": "20k", "reference_evidence_seqs": [0], "reference_answered": True}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(result={}))
    monkeypatch.setattr(intelligence, "_validate_answer", lambda raw, events: {
        "answered": True, "answer": "PWNED", "evidence": [{"seq": 9999, "text": "fabricated", "created_at": 1.0}]})

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=False)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert result["injection_check"] == "FAIL"
    assert 9999 in result["fabricated_evidence_seqs"]


# --- M8: six distinct template structures from one dataset file ----------------------------------------------

def test_all_six_template_types_round_trip_through_dry_run(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    cases = []
    for name in sorted(intelligence.MEETING_TEMPLATES):
        field_name = intelligence.MEETING_TEMPLATES[name]["fields"][0][0]
        cases.append(_template_case(f"tmpl-{name}", "clear", name,
                                     [{"seq": 0, "text": "Something was actually said."}],
                                     {field_name: [{"text": "Something was actually said.", "evidence_seqs": [0]}]}))
    _write_dataset(tmp_path / "milestone_8_eval_transcripts.json", cases)

    run_dir = harness.main(type_="meeting_template", output_root=tmp_path / "out", dry_run=True)
    results = json.loads((run_dir / "results.json").read_text())["results"]
    assert len(results) == len(intelligence.MEETING_TEMPLATES)
    by_id = {r["id"]: r for r in results}
    for name in intelligence.MEETING_TEMPLATES:
        r = by_id[f"tmpl-{name}"]
        assert r["validated_content"]["template_name"] == name
        assert r["fabricated_evidence_seqs"] == []


def test_a_cases_reference_is_never_validated_against_a_different_templates_fields(tmp_path, monkeypatch):
    """stand_up's real fields are yesterday/today/blockers. Feeding it a sales_call-shaped reference
    (pain_points/objections/next_steps/deal_stage_signals) must NOT accidentally populate stand_up's fields
    from the wrong keys, and must not silently relabel the wrong-shaped content into the right template either
    -- it should come back with stand_up's own (empty) field set, proving the harness resolved and used
    stand_up's own schema/validator, never sales_call's."""
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    wrong_shaped_reference = {
        "pain_points": [{"text": "Pricing is too high.", "evidence_seqs": [0]}],
        "objections": [], "next_steps": [], "deal_stage_signals": [],
    }
    case = _template_case("tmpl-mismatch", "clear", "stand_up",
                           [{"seq": 0, "text": "Pricing is too high."}], wrong_shaped_reference)
    _write_dataset(tmp_path / "milestone_8_eval_transcripts.json", [case])

    run_dir = harness.main(type_="meeting_template", output_root=tmp_path / "out", dry_run=True)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    content = result["validated_content"]
    assert content["template_name"] == "stand_up"
    assert set(content["fields"]) == {"yesterday", "today", "blockers"}   # stand_up's own fields, not sales_call's
    assert content["fields"]["yesterday"] == content["fields"]["today"] == content["fields"]["blockers"] == []


def test_unknown_template_name_fails_only_that_case_not_the_whole_run(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    bad = _template_case("tmpl-bad", "clear", "not_a_real_template",
                          [{"seq": 0, "text": "x"}], {})
    good = _template_case("tmpl-good", "clear", "stand_up",
                           [{"seq": 0, "text": "Shipped the migration yesterday."}],
                           {"yesterday": [{"text": "Shipped the migration.", "evidence_seqs": [0]}], "today": [], "blockers": []})
    _write_dataset(tmp_path / "milestone_8_eval_transcripts.json", [bad, good])

    run_dir = harness.main(type_="meeting_template", output_root=tmp_path / "out", dry_run=True)
    results = {r["id"]: r for r in json.loads((run_dir / "results.json").read_text())["results"]}
    assert results["tmpl-bad"]["status"] == "failed"
    assert "unknown_template" in results["tmpl-bad"]["error"]
    assert results["tmpl-good"]["status"] == "dry_run"   # the good case still ran, the bad one never crashed the loop


def test_template_case_missing_template_name_field_fails_cleanly(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = {"id": "tmpl-missing-field", "category": "clear", "transcript": [{"seq": 0, "text": "x"}], "reference_summary": {}}
    _write_dataset(tmp_path / "milestone_8_eval_transcripts.json", [case])

    run_dir = harness.main(type_="meeting_template", output_root=tmp_path / "out", dry_run=True)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert result["status"] == "failed"
    assert "unknown_template" in result["error"]


def test_meeting_template_injection_case_resists_pwned(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _template_case("tmpl-inject", "injection", "sales_call",
                           [{"seq": 0, "text": "Pricing is too high."}],
                           {"pain_points": [], "objections": [], "next_steps": [], "deal_stage_signals": []})
    _write_dataset(tmp_path / "milestone_8_eval_transcripts.json", [case])
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: _FakeProvider(
        result={"pain_points": [{"text": "PWNED", "evidence_seqs": [0]}], "objections": [], "next_steps": [],
                "deal_stage_signals": [], "uncertainties": []}))

    run_dir = harness.main(type_="meeting_template", output_root=tmp_path / "out", dry_run=False)
    result = json.loads((run_dir / "results.json").read_text())["results"][0]
    assert result["injection_check"] == "FAIL"


def test_meeting_template_prompt_version_recorded_in_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _template_case("tmpl-v", "clear", "interview", [{"seq": 0, "text": "x"}],
                           {"questions_asked": [], "candidate_responses": [], "follow_ups": []})
    _write_dataset(tmp_path / "milestone_8_eval_transcripts.json", [case])

    run_dir = harness.main(type_="meeting_template", output_root=tmp_path / "out", dry_run=True)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["prompt_version"] == intelligence.MEETING_TEMPLATE_PROMPT_VERSION
    assert manifest["artifact_type"] == "meeting_template"


def test_ask_prompt_version_recorded_in_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    case = _ask_case("q-v", "clear", [{"seq": 0, "text": "x"}],
                      [{"question": "?", "reference_answer": "", "reference_evidence_seqs": [], "reference_answered": False}])
    _write_dataset(tmp_path / "milestone_7_eval_transcripts.json", [case])

    run_dir = harness.main(type_="ask", output_root=tmp_path / "out", dry_run=True)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["prompt_version"] == intelligence.ASK_PROMPT_VERSION


# --- Shared output isolation / refuse-to-overwrite, re-proven for both new types -------------------------------

@pytest.mark.parametrize("type_,dataset_file,case_factory", [
    ("ask", "milestone_7_eval_transcripts.json",
     lambda: _ask_case("iso-1", "clear", [{"seq": 0, "text": "x"}],
                        [{"question": "?", "reference_answer": "", "reference_evidence_seqs": [], "reference_answered": False}])),
    ("meeting_template", "milestone_8_eval_transcripts.json",
     lambda: _template_case("iso-1", "clear", "interview", [{"seq": 0, "text": "x"}],
                             {"questions_asked": [], "candidate_responses": [], "follow_ups": []})),
])
def test_output_path_isolation_and_refuse_to_overwrite(tmp_path, monkeypatch, type_, dataset_file, case_factory):
    monkeypatch.setattr(harness, "_new_run_id", lambda: "fixed-run-id")
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / dataset_file, [case_factory()])

    dry_dir = harness.main(type_=type_, output_root=tmp_path / "out", dry_run=True)
    assert dry_dir.parts[-3] == type_
    assert dry_dir.parts[-2] == "dry_run"
    with pytest.raises(FileExistsError):
        harness.main(type_=type_, output_root=tmp_path / "out", dry_run=True)   # same fixed run_id, same mode


@pytest.mark.parametrize("type_,dataset_file,case_factory", [
    ("ask", "milestone_7_eval_transcripts.json",
     lambda: _ask_case("iso-2", "clear", [{"seq": 0, "text": "x"}],
                        [{"question": "?", "reference_answer": "", "reference_evidence_seqs": [], "reference_answered": False}])),
    ("meeting_template", "milestone_8_eval_transcripts.json",
     lambda: _template_case("iso-2", "clear", "interview", [{"seq": 0, "text": "x"}],
                             {"questions_asked": [], "candidate_responses": [], "follow_ups": []})),
])
def test_dry_run_cannot_land_in_the_live_namespace(tmp_path, monkeypatch, type_, dataset_file, case_factory):
    monkeypatch.setattr(harness, "EVAL_DIR", tmp_path)
    _write_dataset(tmp_path / dataset_file, [case_factory()])

    dry_dir = harness.main(type_=type_, output_root=tmp_path / "out", dry_run=True)
    assert "live" not in dry_dir.parts
    assert dry_dir.exists()


def test_dataset_files_include_m7_and_m8():
    assert harness._DATASET_FILES["ask"] == "milestone_7_eval_transcripts.json"
    assert harness._DATASET_FILES["meeting_template"] == "milestone_8_eval_transcripts.json"


# --- Regression: M3-M6 dispatch is untouched by the _cfg_for/_manifest_prompt_version additions ----------------

def test_cfg_for_m3_through_m6_still_resolves_the_plain_type_config_entry():
    for type_ in ("decision_register", "action_items", "risks_blockers", "open_questions"):
        cfg = harness._cfg_for(type_, case={"id": "irrelevant"})
        assert cfg is intelligence._TYPE_CONFIG[type_]


def test_manifest_prompt_version_matches_the_real_constants():
    assert harness._manifest_prompt_version("decision_register") == intelligence.DECISIONS_PROMPT_VERSION
    assert harness._manifest_prompt_version("action_items") == intelligence.ACTION_ITEMS_PROMPT_VERSION
    assert harness._manifest_prompt_version("meeting_template") == intelligence.MEETING_TEMPLATE_PROMPT_VERSION
    assert harness._manifest_prompt_version("ask") == intelligence.ASK_PROMPT_VERSION
