"""Local-only mode (LECTURE_LOCAL_ONLY / config privacy.local_only): every route that
would send lecture material off this machine stops BEFORE anything is sent, says why,
and exits non-zero. All clients here are counting fakes: no network, no key, no GPU.

Stage D's default engine is ollama on this machine, so the switch only has to stop an
ollama that is somewhere else.
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

import pytest

from conftest import SCRIPTS

pytest.importorskip("requests")

import _common  # noqa: E402
import asr_gemini_primary  # noqa: E402
import gemini_asr  # noqa: E402
import groq_asr  # noqa: E402
import transcribe_video  # noqa: E402
import vlm_signals as vs  # noqa: E402

GOOD = {"content_type": ["chart"], "visible_labels": ["ROM"], "model_confidence": 0.9}


class _Lecture:
    """Temp lecture dir with N canonical, non-decorative slides (images never decoded)."""

    def __init__(self, n):
        self.td = tempfile.TemporaryDirectory()
        self.dir = self.td.name
        os.makedirs(os.path.join(self.dir, "slides"))
        slides = []
        for i in range(1, n + 1):
            fn = f"frame_{i:04d}.jpg"
            with open(os.path.join(self.dir, "slides", fn), "wb") as f:
                f.write(b"\xff\xd8\xff\xd9")
            slides.append({"slide_id": i, "filename": fn, "timestamp_start": i * 10,
                           "dedup": {"is_canonical": True},
                           "ocr": {"quick_text": "Knee flexion " * 6, "ocr_text_density": 0.2},
                           "entropy": {"quick_text_len": 80, "file_size_kb": 200,
                                       "laplacian_variance": 500}})
        with open(os.path.join(self.dir, "slides_dedup.json"), "w", encoding="utf-8") as f:
            json.dump(slides, f)

    def close(self):
        self.td.cleanup()


ON = {"LECTURE_LOCAL_ONLY": "1"}


class _Base(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.lec = _Lecture(3)
        self.media = os.path.join(self.lec.dir, "talk.wav")
        with open(self.media, "wb") as f:
            f.write(b"RIFF0000WAVE")
        # every way out works on this machine: only the switch stops it
        def http(name):
            def f(*a, **k):
                self.calls.append(name)
                raise vs.requests.ConnectionError("counting fake")
            return f

        real_run = gemini_asr.subprocess.run

        def run(cmd, *a, **k):      # the module is shared: git / nvidia-smi probes are not uploads
            if cmd[0] in ("wsl.exe", "ffmpeg"):
                return http(cmd[0])()
            return real_run(cmd, *a, **k)

        for p in (mock.patch.object(vs.requests, "post", http("requests.post")),
                  mock.patch.object(vs.requests, "get", http("requests.get")),
                  mock.patch.object(gemini_asr.urllib.request, "urlopen", http("urlopen")),
                  mock.patch.object(gemini_asr.subprocess, "run", run),
                  mock.patch.object(groq_asr, "get_groq_key", lambda: "gsk_not_a_real_key"),
                  mock.patch("_common.gpu_lease_ctx", lambda *a, **k: contextlib.nullcontext())):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.lec.close)

    def run_main(self, mod, argv, env=ON):
        """-> (exit code, stderr)"""
        err = io.StringIO()
        base = {k: v for k, v in os.environ.items() if k != "LECTURE_LOCAL_ONLY"}
        with mock.patch.dict(os.environ, {**base, **env}, clear=True), \
                mock.patch.object(sys, "argv", ["x.py", *argv]), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            try:
                rc = mod.main()
            except SystemExit as e:
                rc = e.code
        return rc or 0, err.getvalue()

    def assertStopped(self, rc, err):
        self.assertEqual(self.calls, [], "something was sent")
        self.assertEqual(rc, 2)
        self.assertIn("local-only", err)


class SlideVision(_Base):
    def test_ollama_on_another_host_is_stopped(self):
        with mock.patch.object(vs, "OLLAMA_URL", "http://192.0.2.7:11434/api/generate"):
            rc, err = self.run_main(vs, [self.lec.dir, "--vlm-engine", "local"])
        self.assertStopped(rc, err)
        self.assertIn("OLLAMA_URL", err)
        self.assertIn("--vlm-engine none", err)
        self.assertFalse(os.path.exists(os.path.join(self.lec.dir, "slides_vlm.json")))

    def test_config_switch_counts_too(self):
        with mock.patch.object(vs, "OLLAMA_URL", "http://192.0.2.7:11434/api/generate"), \
                mock.patch.object(_common, "load_config",
                                  lambda *a, **k: {"privacy": {"local_only": True}}):
            rc, err = self.run_main(vs, [self.lec.dir], env={})
        self.assertStopped(rc, err)

    def test_ollama_cloud_model_is_stopped(self):
        for m in ("qwen3-vl:235b-cloud", "some-model:cloud"):
            rc, err = self.run_main(vs, [self.lec.dir, "--vlm-engine", "local", "--model", m])
            self.assertStopped(rc, err)

    def test_local_ollama_and_none_still_run(self):
        with mock.patch.object(vs, "ollama_preflight", return_value=None), \
                mock.patch.object(vs, "call_ollama", return_value=json.dumps(GOOD)) as co:
            rc, err = self.run_main(vs, [self.lec.dir])            # the default engine
        self.assertEqual((rc, co.call_count), (0, 3), err)
        rc, err = self.run_main(vs, [self.lec.dir, "--vlm-engine", "none"])
        self.assertEqual((rc, self.calls), (0, []), err)


class Audio(_Base):
    def test_transcribe_groq(self):
        self.assertStopped(*self.run_main(transcribe_video, [
            self.media, "--lang", "en", "--engine", "groq", "--output-dir", self.lec.dir]))

    def test_groq_module_honours_the_config_switch(self):
        with mock.patch.object(_common, "load_config",
                               lambda *a, **k: {"privacy": {"local_only": True}}), \
                mock.patch.object(groq_asr.subprocess, "run",
                                  side_effect=AssertionError("audio was prepared")), \
                mock.patch.dict(os.environ):
            os.environ.pop("LECTURE_LOCAL_ONLY", None)
            with self.assertRaisesRegex(RuntimeError, "local-only"):
                groq_asr.transcribe_groq(self.media)
        self.assertEqual(self.calls, [])

    def test_groq_command_line(self):
        self.assertStopped(*self.run_main(groq_asr, [self.media]))

    def test_gemini(self):
        self.assertStopped(*self.run_main(gemini_asr, [self.media, "--output-dir", self.lec.dir]))
        self.assertStopped(*self.run_main(asr_gemini_primary, [
            self.media, "-o", self.lec.dir, "--lang", "en"]))

    def test_gemini_senders_refuse_by_themselves(self):
        with mock.patch.dict(os.environ, ON), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                gemini_asr.call_api("m", "k", b"a", "p")
            with self.assertRaises(SystemExit):
                gemini_asr.call_agy(self.media, "p")
        self.assertEqual(self.calls, [])


class UnreadableConfig(unittest.TestCase):
    """config.yaml that cannot be parsed (no pyyaml, a typo) must not lose the switch."""

    def check(self, text):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ):
            os.environ.pop("LECTURE_LOCAL_ONLY", None)
            with open(os.path.join(td, "config.yaml"), "w", encoding="utf-8") as f:
                f.write(text)
            with mock.patch.object(_common, "SKILL_DIR", td), \
                    mock.patch.dict(sys.modules, {"yaml": None}):   # import yaml -> ImportError
                return _common.local_only()

    def test_switch_survives(self):
        self.assertTrue(self.check("privacy:\n  local_only: true  # note\n"))
        self.assertFalse(self.check("privacy:\n  # local_only: true\n  local_only: false\n"))
        self.assertFalse(self.check("paths: {}\n"))


class Inventory(unittest.TestCase):
    """The list of scripts that can send something out. A new one fails here until its
    guard and a test above exist."""
    # _common.py asks the ollama on 127.0.0.1 which models it has; _update_check.py fetches
    # the latest version number. Neither sends anything of the user's.
    KNOWN = {"vlm_signals.py", "groq_asr.py", "gemini_asr.py", "_common.py", "_update_check.py"}
    SENDS = re.compile(r"requests\.(post|put|get|request|Session)|urlopen\(|http\.client|httpx|"
                       r"aiohttp|import socket|import (anthropic|openai)|"
                       r"google\.genai|bin/agy|\bcurl\b|smtplib|ftplib|paramiko")

    def test_no_unlisted_sender(self):
        found = set()
        for root, _d, files in os.walk(SCRIPTS):
            for f in files:
                if f.endswith(".py") and not f.startswith("test_"):
                    with open(os.path.join(root, f), encoding="utf-8") as fh:
                        if self.SENDS.search(fh.read()):
                            found.add(f)
        self.assertEqual(found, self.KNOWN)
