"""Tests for core/refine_leakage.py and its integration into core/refiner.refine_text. Synthetic strings only --
no model, no audio. The 2026-12-09 pilot rerun that motivated this module is the source of the "leaked" fixtures
below (paraphrased from real log lines, not invented)."""
from core import refiner as R
from core.refine_leakage import detect_instruction_leakage

LEAKY_V1_ECHO = (
    "Read out the transaction history in YonoSBI to me. Listen and produce a corrected version. Fix only "
    "misrecognitions, keep every word that is correct, preserve names, acronyms and technical terms exactly "
    "as spoken, and add standard punctuation and sentence boundaries. Do not add information that isn't in "
    "the audio. Read out the transaction history in YonoSBI to me."
)


class TestDetectInstructionLeakage:
    # 1. valid correction of a misrecognized word -- must NOT be flagged
    def test_valid_word_correction_not_flagged(self):
        assert detect_instruction_leakage("Can you list all the vaccination centers where COVAX is available") is None

    # 2. correct preservation of names/acronyms -- must NOT be flagged merely for containing them
    def test_names_and_acronyms_not_flagged(self):
        assert detect_instruction_leakage("Read out the transaction history in YonoSBI to me.") is None
        assert detect_instruction_leakage("NASA and ISRO both launched missions to study the Moon.") is None

    # 3. valid punctuation improvement -- must NOT be flagged
    def test_punctuation_improvement_not_flagged(self):
        assert detect_instruction_leakage("Doing nothing, getting idle and staying at home.") is None

    # 4. full instruction echo (verbatim pilot log line) -- MUST be flagged
    def test_full_instruction_echo_flagged(self):
        reason = detect_instruction_leakage(LEAKY_V1_ECHO)
        assert reason is not None and reason.startswith("leaked_phrase:")

    # 5. partial instruction echo -- a fragment alone must still be caught
    def test_partial_instruction_echo_flagged(self):
        assert detect_instruction_leakage("Last. Listen and produce a corrected version, fix only.") is not None
        assert detect_instruction_leakage("Zamp. preserve names, acronyms and technical terms exactly as spoken.") is not None

    # 6. instruction text embedded inside an otherwise valid transcript -- must be caught regardless of position
    def test_embedded_instruction_echo_flagged(self):
        text = "The important industries in our district. Listen and produce a corrected version. and they are facing lack of skilled labour."
        assert detect_instruction_leakage(text) is not None

    # 7. explanatory preamble -- MUST be flagged even with no overlap with the known instruction phrases
    def test_explanatory_preamble_flagged(self):
        assert detect_instruction_leakage("Here is the corrected transcript: hello world") is not None
        assert detect_instruction_leakage("Sure, the transcript says hello world.") is not None
        assert detect_instruction_leakage("Transcript: hello world") is not None

    # 8. empty output -- MUST be flagged
    def test_empty_output_flagged(self):
        assert detect_instruction_leakage("") == "empty_output"
        assert detect_instruction_leakage("   ") == "empty_output"
        assert detect_instruction_leakage(None) == "empty_output"

    # 9. malformed output -- MUST be flagged
    def test_malformed_output_flagged(self):
        assert detect_instruction_leakage("...") == "malformed_output"
        assert detect_instruction_leakage("!!??") == "malformed_output"

    # conservativeness: a real utterance sharing ONE word with an instruction phrase must not be flagged
    def test_single_shared_word_not_flagged(self):
        assert detect_instruction_leakage("I have five apples, that is correct.") is None
        assert detect_instruction_leakage("My name is written on the output sheet.") is None
        assert detect_instruction_leakage("He said nothing about the punctuation of his essay.") is None


class TestRefineTextFallback:
    # 10. safe fallback to Parakeet (refine_text returns None) when leakage is detected
    def test_refine_text_rejects_leaked_output_keeps_original(self):
        original = "Read out the transaction history in Yono SBI to me."
        assert R.refine_text(original, LEAKY_V1_ECHO) is None

    def test_refine_text_rejects_preamble(self):
        assert R.refine_text("hello world", "Here is the corrected transcript: hello world") is None

    def test_refine_text_rejects_empty(self):
        assert R.refine_text("hello world", "") is None

    def test_refine_text_still_accepts_clean_correction(self):
        # leakage gate must not block genuinely good output -- existing behavior preserved
        assert R.refine_text("hello can you hear me", "Hello, can you hear me?") == "Hello, can you hear me?"
