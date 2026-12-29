"""Tests for the parts of canary_worker.py that don't require a loaded model: prompt construction and the
filler-cleanup regex. transcribe()/_transcribe_array()/load() need the real Canary-Qwen model and are out of
scope here -- no model loading, no audio, per the 2026-12-09 authorization boundary.

stdlib unittest, not pytest (not installed in asr_venv). Run under asr_venv (the module's top-level imports --
torch, soundfile, nemo-adjacent -- require it):
    asr_venv/bin/python3 -m unittest test_canary_worker -v
"""
import unittest
from types import SimpleNamespace

import canary_worker as W


class _FakeModel(SimpleNamespace):
    audio_locator_tag = "<audio>"


class TestBuildPrompt(unittest.TestCase):
    """_build_prompt is the single-user-turn default (2026-12-09 redesign, approach A). See
    TestBuildPromptTwoTurn below for the alternative (approach B) built for comparison but not wired in."""

    def test_with_original_text_uses_refine_prompt(self):
        prompt = W._build_prompt(_FakeModel(), "can you hear me")
        self.assertIn("can you hear me", prompt)
        self.assertIn("<audio>", prompt)

    def test_without_original_text_falls_back_to_blind_prompt(self):
        # defensive path only -- not expected on the current call path, but must not crash or mishandle it
        self.assertEqual(W._build_prompt(_FakeModel(), ""), "Transcribe the following: <audio>")

    def test_carries_original_text_verbatim(self):
        # the prompt must carry the live text verbatim -- this is what makes it a correction task, not a guess
        prompt = W._build_prompt(_FakeModel(), "Read out the transaction history in Yono SBI to me.")
        self.assertIn("Read out the transaction history in Yono SBI to me.", prompt)

    def test_shorter_than_the_leaky_v1_prompt(self):
        # the whole point of the redesign: fewer instruction-shaped words for the model to pattern-complete
        new_len = len(W._build_prompt(_FakeModel(), "x"))
        old_len = len(W._REFINE_PROMPT_V1_LEAKY.format(original="x", tag="<audio>"))
        self.assertLess(new_len, old_len)


class TestBuildPromptTwoTurn(unittest.TestCase):
    """Approach B (two user turns), built for comparison per the 2026-12-09 investigation. Structurally valid
    (both turns use "user", confirmed supported by test_qwen_formatter_constraint.py) but NOT wired into
    _build_prompt/_transcribe_array by default -- whether it actually reduces echoing versus approach A is
    unproven without running the model."""

    def test_returns_two_user_turns(self):
        turns = W.build_prompt_two_turn("can you hear me", "<audio>")
        self.assertEqual(len(turns), 2)
        self.assertTrue(all(t["role"] == "user" for t in turns))

    def test_first_turn_carries_original_text_second_turn_carries_audio_tag(self):
        turns = W.build_prompt_two_turn("can you hear me", "<audio>")
        self.assertIn("can you hear me", turns[0]["content"])
        self.assertIn("<audio>", turns[1]["content"])
        # the audio tag must not appear in the first turn, and the original text must not appear in the second --
        # that's the actual separation this structure is meant to provide
        self.assertNotIn("<audio>", turns[0]["content"])
        self.assertNotIn("can you hear me", turns[1]["content"])


class TestClean(unittest.TestCase):
    def test_strips_disfluencies(self):
        self.assertEqual(W.clean("uh with this plan, uh the poor people"), "with this plan, the poor people")

    def test_handles_empty_and_none(self):
        self.assertEqual(W.clean(""), "")
        self.assertEqual(W.clean(None), "")


if __name__ == "__main__":
    unittest.main()
