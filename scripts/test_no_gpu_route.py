"""Audio + PDF on a machine without a graphics card: run the commands route_inputs.py
prints, one by one, as real subprocesses, and end at the HTML viewer.

Groq is a fake injected through PYTHONPATH (a sitecustomize that replaces requests.post and
counts calls); everything else — ffmpeg, PyMuPDF, pandoc — is real. No network, no key.

    python -B -m unittest scripts/test_no_gpu_route.py -v
"""
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import route_inputs as ri  # noqa: E402

FAKE = '''
import json, os, requests, urllib.request
def post(url, **kw):
    assert url.startswith("https://api.groq.com/"), url
    with open(os.environ["FAKE_GROQ_LOG"], "a") as f:
        f.write("sent\\n")
    class R:
        status_code = 200
        headers = {}
        def raise_for_status(self): pass
        def json(self):
            words = ["neck tilt left and right", "shoulder roll backwards", "wrist stretch",
                     "breathe slowly and rest"]
            return {"segments": [{"start": i * 5.0, "end": i * 5.0 + 5, "text": w}
                                 for i, w in enumerate(words)]}
    return R()
def blocked(*a, **k):
    raise RuntimeError("network used")
requests.post = post
requests.get = blocked
urllib.request.urlopen = blocked
'''


def _plan(d, no_gpu=True, env=None, asr="groq"):
    clean = {k: v for k, v in os.environ.items() if k != "LECTURE_LOCAL_ONLY"}
    with mock.patch.dict(os.environ, {**clean, **(env or {"LECTURE_LOCAL_ONLY": "0"})}, clear=True):
        return ri.build_plan(ri.classify(d), d, os.path.join(d, "_lecture"), no_gpu=no_gpu, asr=asr)


def _step(plan, start):
    return next(s for s in plan["steps"] if s["what"].startswith(start))


class PlanShape(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d = td.name
        for f in ("talk.m4a", "deck.pdf"):
            open(os.path.join(self.d, f), "wb").close()

    def test_no_gpu_plan(self):
        plan = _plan(self.d)
        text = "\n".join(s["cmd"] or "" for s in plan["steps"])
        for need in ("render_pdf.py", "--engine groq", "--vlm-engine none", "--export"):
            self.assertIn(need, text)
        self.assertNotIn("gpu_check", text)
        self.assertFalse(any(s["gpu"] for s in plan["steps"]))
        self.assertEqual({h for s in plan["steps"] for h in s["placeholders"]}, {"<LANG>"})
        self.assertEqual(_step(plan, "transcribe")["network"], "internet")

    def test_default_plan_keeps_its_engines_and_ends_in_html(self):
        plan = _plan(self.d, no_gpu=False)
        self.assertEqual(_step(plan, "VLM")["args"], [os.path.join(self.d, "_lecture")])
        self.assertNotIn("--engine", _step(plan, "transcribe")["args"])
        self.assertTrue(_step(plan, "GPU pre-flight")["runnable"])
        self.assertIn("--export", _step(plan, "web viewer export")["args"])
        self.assertTrue(any("--no-gpu" in w for w in plan["warnings"]))

    def test_local_only_plan_sends_nothing(self):
        for no_gpu in (True, False):
            plan = _plan(self.d, no_gpu=no_gpu, env={"LECTURE_LOCAL_ONLY": "1"})
            self.assertFalse([s["what"] for s in plan["steps"] if s["network"] == "internet"])
            self.assertNotIn("groq", "\n".join(s["cmd"] or "" for s in plan["steps"]))

    def test_transcript_only_and_multi_source(self):
        os.remove(os.path.join(self.d, "deck.pdf"))
        whats = [s["what"] for s in _plan(self.d)["steps"]]
        self.assertTrue(any(w.startswith("Stage F") for w in whats))
        self.assertTrue(any(w.startswith("web viewer export") for w in whats))
        open(os.path.join(self.d, "b.m4a"), "wb").close()
        plan = _plan(self.d)
        self.assertIn("pick the timeline transcript", [s["what"] for s in plan["steps"]])
        self.assertEqual(_step(plan, "web viewer export")["placeholders"], ["<TIMELINE_RECORDING>"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("pandoc")
                     and importlib.util.find_spec("fitz") and importlib.util.find_spec("requests"),
                     "needs ffmpeg, pandoc, PyMuPDF and requests")
class EndToEnd(unittest.TestCase):
    def test_printed_commands_reach_the_html(self):
        import fitz
        td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(td.cleanup)
        d = os.path.join(td.name, "my talk (1)")       # spaces + brackets on purpose
        fake = os.path.join(td.name, "fake")
        os.makedirs(d)
        os.makedirs(fake)
        with open(os.path.join(fake, "sitecustomize.py"), "w") as f:
            f.write(FAKE)
        doc = fitz.open()
        for t in ("Neck tilt left and right", "Shoulder roll backwards", "Wrist stretch"):
            doc.new_page(width=960, height=540).insert_text((60, 90), t, fontsize=32)
        doc.save(os.path.join(d, "deck.pdf"))
        audio = os.path.join(d, "talk.m4a")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=20", audio],
                       check=True)
        log = os.path.join(td.name, "groq.log")
        env = {k: v for k, v in os.environ.items() if k != "LECTURE_LOCAL_ONLY"}
        env.update(PYTHONPATH=fake, FAKE_GROQ_LOG=log, GROQ_API_KEY="gsk_not_a_real_key",
                   CUDA_VISIBLE_DEVICES="", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")

        # the word lists are generated per machine and may be absent in a bare checkout
        words = os.path.join(td.name, "words.txt")
        with open(words, "w") as f:
            f.write("neck tilt left and right shoulder roll backwards wrist stretch")
        lists = ([] if os.path.isfile(os.path.join(HERE, "..", "data", "real_words.txt"))
                 else ["--wordlist", words, "--acronyms", words])

        plan = _plan(d)
        out = plan["out_dir"]
        for s in plan["steps"]:
            if s["argv"]:
                argv = [sys.executable] + [a.replace("<LANG>", "en") for a in s["argv"][1:]]
                if s["what"] == "flag ASR suspects":
                    argv += lists
                r = subprocess.run(argv, env=env, capture_output=True, encoding="utf-8",
                                   errors="replace", timeout=240)
                self.assertEqual(r.returncode, 0,
                                 f"step {s['n']} {s['what']}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
            elif s["what"].startswith("compare the slides"):
                argv = [sys.executable, os.path.join(HERE, "slide_check.py"), "skip", out, "--why", "declined"]
                r = subprocess.run(argv, env=env, capture_output=True, encoding="utf-8",
                                   errors="replace", timeout=240)
                self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
            elif s["what"].startswith("segment plan"):
                with open(os.path.join(out, "seg_plan.json"), "w", encoding="utf-8") as f:
                    json.dump([{"seg": 1, "start": "00:00", "end": "00:20", "slug": "all",
                                "title_zh": "全部"}], f)
            elif s["what"].startswith("captions and exact"):
                pass        # not for a slide talk in the reader's language
            elif s["what"].startswith("Stage F"):
                for name in ("L3_seg01_all.md", "L3_seg02_overview.md"):
                    with open(os.path.join(out, "L3", name), "w", encoding="utf-8") as f:
                        f.write("# 整理\n\n- 頸部左右側傾 `(V1 00:05)`\n")
            else:
                self.fail(f"a step with no command and no owner: {s['what']}")

        pages = glob.glob(os.path.join(out, "**", "*.html"), recursive=True)
        self.assertTrue(pages, "no HTML was produced")
        html = max((open(p, encoding="utf-8").read() for p in pages), key=len)
        self.assertIn("頸部左右側傾", html)
        self.assertIn("shoulder roll backwards", html)
        self.assertTrue(os.path.isfile(audio), "the original recording was moved")
        media = glob.glob(os.path.join(out, "*", "媒體", "**", "*.*"), recursive=True)
        self.assertTrue(media, "the viewer has nothing to play")
        with open(log) as f:
            self.assertEqual(f.read().split(), ["sent"])
        with open(os.path.join(out, "slides_grounded.json"), encoding="utf-8") as f:
            slides = json.load(f)
        self.assertEqual([(s["timestamp_start"], s["timestamp_end"]) for s in slides],
                         [(0, 5), (5, 10), (10, 20)])      # where each page's words are spoken
        # the last command again: nothing breaks, the original is still there
        r = subprocess.run([sys.executable] + plan["steps"][-1]["argv"][1:], env=env,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=240)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertTrue(os.path.isfile(audio))


if __name__ == "__main__":
    unittest.main()
