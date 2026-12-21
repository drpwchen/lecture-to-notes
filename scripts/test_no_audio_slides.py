"""Slides the recording never reached (no_audio: true) get no words, no score and no
place on the recording's clock — in Stage E, the L1 draft and the viewer's slide search.

    python -B -m unittest scripts/test_no_audio_slides.py -v
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "batch"))

import build_L1  # noqa: E402
import export_web  # noqa: E402
import ground_slides  # noqa: E402


def _slides():
    """6 slides, 60 s of audio over slides 1-4; 5 and 6 were not recorded."""
    out = []
    for i in range(1, 7):
        rec = i <= 4
        out.append({"slide_id": i, "filename": f"page_{i:02d}.jpg",
                    "timestamp_start": (i - 1) * 15 if rec else 0,
                    "timestamp_end": i * 15 if rec else 0, "no_audio": not rec,
                    "dedup": {"is_canonical": True}, "vlm_signals": None,
                    "ocr": {"quick_text": f"Shoulder stretch routine page {i}"}})
    return out


SEGS = [{"start": t, "end": t + 5, "text": f"shoulder stretch routine, important {t}"}
        for t in range(0, 60, 5)]


class NoAudio(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.dir = self.td.name

    def write(self, rel, obj):
        p = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)

    def test_stage_e(self):
        self.write("slides_vlm.json", _slides())
        self.write("transcript.json", SEGS)
        with mock.patch.object(sys, "argv", ["g", self.dir]), \
                contextlib.redirect_stdout(io.StringIO()):
            ground_slides.main()
        with open(os.path.join(self.dir, "slides_grounded.json"), encoding="utf-8") as f:
            got = {s["slide_id"]: s for s in json.load(f)}
        for i in (1, 2, 3, 4):
            self.assertTrue(got[i]["transcript_signals"]["transcript_segment_ids"], i)
        for i in (5, 6):
            t = got[i]["transcript_signals"]
            self.assertEqual(t["transcript_segment_ids"], [], i)
            self.assertEqual({k: v for k, v in t.items() if v}, {"transcript_segment_ids": []}
                             if t["transcript_segment_ids"] else {}, i)
            self.assertEqual(got[i]["ocr"]["grounding_support"], 0.0)
            self.assertTrue(got[i]["retrieval"]["retrieval_keywords"])   # its own text still counts

    def test_l1_draft_puts_them_after_the_recording(self):
        self.write("manifest.json", {"name": "t", "clips": [{"idx": 1, "name": "c1", "src": "a.m4a"}]})
        self.write("clips/c1/slides_grounded.json", _slides())
        self.write("clips/c1/transcript.json", SEGS)
        md, _ = build_L1.build(self.dir, "coarse", os.path.join(self.dir, "fig"), "fig")
        self.assertGreater(md.index("page_05.jpg"), md.index("important 55"))
        self.assertLess(md.index("page_04.jpg"), md.index("important 55"))
        line = next(x for x in md.splitlines() if "🎞" in x and "page_05.jpg" in x)
        self.assertIn("未錄到", line)
        self.assertNotIn("00:00", line)
        self.assertIn("45", next(x for x in md.splitlines() if "🎞" in x and "page_04.jpg" in x))

    def test_viewer_search_does_not_jump_to_the_opening(self):
        self.write("clips/c1/slides_grounded.json", _slides())
        with mock.patch.object(export_web, "MANIFEST",
                               {"clips": [{"idx": 1, "name": "c1", "src": "a.m4a"}]}, create=True), \
                mock.patch.object(export_web, "COURSE", self.dir, create=True):
            frames = [b["frame"] for b in export_web.build_slide_blocks()]
        self.assertEqual(frames, [f"c01_page_{i:02d}.jpg" for i in (1, 2, 3, 4)])


if __name__ == "__main__":
    unittest.main()
