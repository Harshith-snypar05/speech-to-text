"""Confirms, at runtime, the central constraint behind the 2026-12-09 prompt redesign: the configured Canary
prompt_format ("qwen", per the cached model config.json) only supports "user"/"assistant" roles -- "system" is
not available, so a system/user instruction split (one of the two approaches under consideration) is not
possible for this model.

Imports only the lightweight formatter class -- no SALM, no .from_pretrained, no model weights, no GPU. This
import needs torch + nemo, which are only installed in asr_venv (not stt-compare-venv, where the rest of
core/refiner.py's tests run) -- hence this is its own file, run with stdlib unittest (pytest is not installed in
asr_venv either), separately from the pytest-based suite:

    asr_venv/bin/python3 -m unittest test_qwen_formatter_constraint -v   (run from this directory)
"""
import unittest

from nemo.collections.common.prompts.qwen import QwenPromptFormatter


class TestQwenFormatterConstraint(unittest.TestCase):
    def test_only_user_and_assistant_roles_exist(self):
        self.assertEqual(QwenPromptFormatter.get_roles(), ["user", "assistant"])

    def test_user_template_exists(self):
        self.assertTrue(QwenPromptFormatter.get_template("user"))

    def test_system_role_raises_keyerror(self):
        with self.assertRaises(KeyError):
            QwenPromptFormatter.get_template("system")


if __name__ == "__main__":
    unittest.main()
