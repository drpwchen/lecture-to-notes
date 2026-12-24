"""Groq chunked upload: finished chunks survive a failure, 429 waits as told.
The HTTP call is a fake; nothing is uploaded.

    python -B -m unittest scripts/test_groq_resume.py -v
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import groq_asr  # noqa: E402  (first: it sets the output to UTF-8)

import requests  # noqa: E402


class _Resp:
    def __init__(self, status=200, text="", headers=None):
        self.status_code, self.text_, self.headers = status, text, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self):
        return {"segments": [{"start": 1.0, "end": 2.0, "text": self.text_}]}


class Resume(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.media = os.path.join(self.td.name, "talk.wav")
        with open(self.media, "wb") as f:
            f.write(b"x")
        self.sent, self.script, self.sleeps, self.n_chunks = [], {}, [], 4

        def compress(src, dst):
            with open(dst, "wb") as f:
                f.write(b"m" * 100)

        def split(src, out):
            r = []
            for i in range(self.n_chunks):
                p = os.path.join(out, f"groq_chunk_{i:03d}.mp3")
                with open(p, "wb") as f:
                    f.write(b"chunk%d" % i)
                r.append((p, i * 1200))
            return r

        def post(url, headers=None, data=None, files=None, timeout=None):
            name = files["file"][1].read().decode()
            self.sent.append(name)
            todo = self.script.get(name)
            return todo.pop(0) if todo else _Resp(text=name)

        for p in (mock.patch.object(groq_asr, "_compress", compress),
                  mock.patch.object(groq_asr, "_split", split),
                  mock.patch.object(groq_asr, "SIZE_CAP_BYTES", 10),
                  mock.patch.object(groq_asr, "get_groq_key", lambda: "gsk_not_a_real_key"),
                  mock.patch.object(requests, "post", post),
                  mock.patch("time.sleep", self.sleeps.append),
                  mock.patch.dict(os.environ, {"LECTURE_LOCAL_ONLY": "0"})):
            p.start()
            self.addCleanup(p.stop)

    def go(self, **kw):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                r = groq_asr.transcribe_groq(self.media, language="en", **kw)
            except requests.HTTPError as e:
                r = e
        return r, err.getvalue()

    def fail_third(self):
        self.script = {"chunk2": [_Resp(500)]}
        r, err = self.go()
        self.assertIsInstance(r, requests.HTTPError)
        self.assertEqual(self.sent, ["chunk0", "chunk1", "chunk2"])
        self.sent.clear()
        return err

    def test_rerun_sends_only_what_is_missing(self):
        err = self.fail_third()
        self.assertIn("2 of 4", err)
        r, _ = self.go()
        self.assertEqual(self.sent, ["chunk2", "chunk3"])
        self.assertEqual([(s["text"], s["start"]) for s in r],
                         [("chunk0", 1.0), ("chunk1", 1201.0), ("chunk2", 2401.0), ("chunk3", 3601.0)])
        self.assertEqual(os.listdir(self.td.name), ["talk.wav"])   # no leftovers after success

    def test_other_settings_do_not_reuse_saved_chunks(self):
        self.fail_third()
        self.go(prompt="glossary")
        self.assertEqual(self.sent, ["chunk0", "chunk1", "chunk2", "chunk3"])

    def test_broken_save_file_means_start_over(self):
        self.fail_third()
        with open(os.path.join(self.td.name, groq_asr.PARTS_NAME), "w") as f:
            f.write("{not json")
        r, _ = self.go()
        self.assertEqual((len(self.sent), len(r)), (4, 4))

    def test_429_waits_as_long_as_the_server_says(self):
        self.script = {"chunk1": [_Resp(429, headers={"retry-after": "17"})]}
        r, _ = self.go()
        self.assertEqual(len(r), 4)
        self.assertEqual(self.sent, ["chunk0", "chunk1", "chunk1", "chunk2", "chunk3"])
        self.assertEqual(len(self.sleeps), 1)
        self.assertTrue(17 <= self.sleeps[0] <= 19, self.sleeps)

    def test_429_with_a_very_long_wait_stops_and_keeps_the_work(self):
        self.script = {"chunk1": [_Resp(429, headers={"retry-after": "7200"})]}
        r, err = self.go()
        self.assertIsInstance(r, requests.HTTPError)
        self.assertEqual(self.sleeps, [])
        self.assertIn("120 min", err)
        self.sent.clear()
        self.go()
        self.assertEqual(self.sent, ["chunk1", "chunk2", "chunk3"])

    def test_429_forever_gives_up(self):
        self.script = {"chunk0": [_Resp(429)] * 50}
        r, _ = self.go()
        self.assertIsInstance(r, requests.HTTPError)
        self.assertLess(len(self.sleeps), 10)


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class RealAudio(unittest.TestCase):
    """The saved chunks are found by their bytes, so compressing and cutting the same
    recording twice has to give the same bytes. Real ffmpeg, fake upload."""

    def test_resume_with_real_chunks(self):
        with tempfile.TemporaryDirectory() as td:
            media = os.path.join(td, "talk.wav")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "aevalsrc=sin(2*PI*t*(200+20*t)):d=25", media], check=True)
            sizes, fail = [], [3]

            def post(url, headers=None, data=None, files=None, timeout=None):
                sizes.append(len(files["file"][1].read()))
                return _Resp(500) if len(sizes) in fail else _Resp(text="x")

            with mock.patch.object(groq_asr, "SIZE_CAP_BYTES", 10), \
                    mock.patch.object(groq_asr, "CHUNK_SECONDS", 6), \
                    mock.patch.object(groq_asr, "get_groq_key", lambda: "gsk_not_a_real_key"), \
                    mock.patch.object(requests, "post", post), \
                    mock.patch.dict(os.environ, {"LECTURE_LOCAL_ONLY": "0"}), \
                    contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(requests.HTTPError):
                    groq_asr.transcribe_groq(media)
                self.assertEqual(len(sizes), 3)
                r = groq_asr.transcribe_groq(media)
            self.assertGreaterEqual(len(r), 4)
            self.assertEqual(len(sizes), 3 + len(r) - 2)     # 2 finished chunks not sent again


if __name__ == "__main__":
    unittest.main()
