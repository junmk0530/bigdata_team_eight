import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from galrim import paths


class EnvPriorityTest(unittest.TestCase):
    def load(self, text, **env):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / ".env"
            file.write_text(text, encoding="utf-8")
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(paths, "ENV", file), \
                    mock.patch.object(paths, "_from_env_file", set()):
                paths.load_local_env()
                return dict(os.environ)

    def test_later_line_wins_inside_file(self):
        got = self.load("A=1\nA=2\n")
        self.assertEqual(got["A"], "2")

    def test_terminal_value_beats_file(self):
        got = self.load("LLM_PROVIDER=openai\nLLM_PROVIDER=zai\n", LLM_PROVIDER="cursor")
        self.assertEqual(got["LLM_PROVIDER"], "cursor")

    def test_file_value_used_when_unset(self):
        got = self.load('KEY="abc"\n# 주석\nEMPTY=\n')
        self.assertEqual(got["KEY"], "abc")
        self.assertNotIn("EMPTY", got)


if __name__ == "__main__":
    unittest.main()
