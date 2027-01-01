"""A model name agy no longer knows is recognised on the FIRST try (one clear line, then the API fallback);
every other agy error keeps its 3 tries. wsl.exe is a fake: no agy, no network, no quota.

    python -B -m unittest scripts/test_agy_model.py -v
"""
import contextlib
import io
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gemini_asr  # noqa: E402

# agy 1.6.7 in WSL, verbatim (2027-01-02)
BAD = ('error: invalid model selection (--model "Old Model (Medium)" --effort ""): model Old Model (Medium) is not '
       'recognized as a known model or custom model in settings\nAvailable models:\n  Gemini Neon (High)\n'
       '  Gemini Neon (Medium)\n')
OTHER = "error: INTERNAL (code 500): Internal error encountered."
GOOD = "[00:00] " + "a sentence of the talk. " * 20


class AgyModel(unittest.TestCase):
    def call(self, *outputs):
        """-> (result or exception, number of agy runs, stdout)"""
        runs, queue, buf = [], list(outputs), io.StringIO()

        def run(cmd, *a, **k):
            if cmd[-1].endswith(".sh") and cmd[-2] == "bash":   # the agy run; others stage / remove the script
                runs.append(cmd)
                return types.SimpleNamespace(stdout=queue.pop(0).encode())
            return types.SimpleNamespace(stdout=b"")

        with mock.patch.object(gemini_asr.subprocess, "run", run), \
                mock.patch.object(gemini_asr, "require_network_allowed", lambda *a: None), \
                mock.patch.object(gemini_asr, "AGY_MODEL", "Old Model (Medium)"), \
                contextlib.redirect_stdout(buf):
            try:
                res = gemini_asr.call_agy(os.path.abspath("x.mp3"), "p")
            except RuntimeError as e:
                res = e
        return res, len(runs), buf.getvalue()

    def test_unknown_model_is_not_retried(self):
        res, n, _ = self.call(BAD, BAD, BAD)
        self.assertEqual(n, 1)
        self.assertIsInstance(res, RuntimeError)   # gemini_range catches this and goes to the API
        msg = str(res)
        self.assertNotIn("\n", msg)
        self.assertIn("'Old Model (Medium)'", msg)
        self.assertIn("agy models", msg)

    def test_other_errors_still_get_three_tries(self):
        res, n, _ = self.call(OTHER, OTHER, OTHER)
        self.assertEqual(n, 3)
        self.assertIn("after 3 tries", str(res))

    def test_retry_then_success(self):
        res, n, _ = self.call(OTHER, GOOD)
        self.assertEqual((n, res), (2, GOOD.strip()))

    def test_transcript_that_quotes_the_error_is_kept(self):
        spoken = GOOD + "\n[00:30] " + BAD.splitlines()[0]
        res, n, _ = self.call(spoken)
        self.assertEqual((n, res), (1, spoken.strip()))

    def test_fallback_prints_the_line_and_uses_the_api(self):
        a = types.SimpleNamespace(output_dir=None, media="m.wav", via="agy", model="api-model")

        def run(cmd, *x, **k):
            if cmd[0] == "ffmpeg":
                with open(cmd[-1], "wb") as f:
                    f.write(b"mp3")
            return types.SimpleNamespace(stdout=BAD.encode() if cmd[-2:-1] == ["bash"] else b"")

        buf = io.StringIO()
        with mock.patch.object(gemini_asr.subprocess, "run", run), \
                mock.patch.object(gemini_asr, "require_network_allowed", lambda *x: None), \
                mock.patch.object(gemini_asr, "call_api", lambda *x: "from api"), \
                contextlib.redirect_stdout(buf):
            got = gemini_asr.gemini_range(a, 0, 10, "p", ["k"], "t")
        self.assertEqual(got, ("from api", "api"))
        self.assertEqual(len(buf.getvalue().strip().splitlines()), 1)
        self.assertIn(gemini_asr.AGY_MODEL, buf.getvalue())


if __name__ == "__main__":
    unittest.main()
