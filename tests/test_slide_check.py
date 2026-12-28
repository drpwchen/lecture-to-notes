"""The slide check: nothing is handed to a model before the patient search and the user's yes,
local-only mode wins, folders follow the pages, only wrong slides are typed again, and the notes
say so when nobody compared. No model, no network: the answers are written by the test."""
import io
import json
import os
import shutil
import subprocess
import sys

import pytest

from conftest import SCRIPTS

pytest.importorskip("PIL")
pytest.importorskip("numpy")
from PIL import Image, ImageDraw  # noqa: E402

import patient_check  # noqa: E402
import slide_check as sc  # noqa: E402

TEXT = "Shoulder flexion range of motion is 0 to 180 degrees"
CHART = "病歷號：1234567 王小明 left knee pain for two weeks"


def _lecture(root, texts, bars=40, size=(1280, 720)):
    """A lecture folder whose slides are images with `bars` px high lines of "print"."""
    d = root / "lecture"
    (d / "slides").mkdir(parents=True)
    slides = []
    for i, text in enumerate(texts, 1):
        im = Image.new("RGB", size, "white")
        draw = ImageDraw.Draw(im)
        for row in range(14):
            y = 20 + row * bars * 2
            if y + bars < size[1]:
                draw.rectangle((40, y, size[0] - 40 - i, y + bars), fill="black")
        im.save(d / "slides" / f"page_{i:02d}.jpg")
        slides.append({"slide_id": i, "filename": f"page_{i:02d}.jpg", "dedup": {"is_canonical": True},
                       "ocr": {"quick_text": text}, "entropy": {}})
    (d / "slides_dedup.json").write_text(json.dumps(slides, ensure_ascii=False), encoding="utf-8")
    return d


def _run(*args, **env):
    e = {**os.environ, "LECTURE_LOCAL_ONLY": "0", "PYTHONIOENCODING": "utf-8", **env}
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, args[0]), *map(str, args[1:])], env=e,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return r.returncode, r.stdout + r.stderr


def _handed_out(d):
    return sorted(str(p.relative_to(d)) for p in d.glob("_slide_check/*/*"))


def _answer(d, wrong=()):
    for f in d.glob("_slide_check/look_*/page_*.txt"):
        n = int(f.stem[5:])
        errors = [{"text_says": "180", "page_shows": "150"}] if n in wrong else []
        (f.parent / f"answer_{n:04d}.json").write_text(
            json.dumps({"errors": errors, "verdict": "redo" if errors else "ok"}), encoding="utf-8")


# ---- nothing leaves before the yes ------------------------------------------------------
def test_without_a_yes_nothing_is_handed_out(tmp_path):
    d = _lecture(tmp_path, [TEXT, TEXT])
    code, out = _run("slide_check.py", "look", d)
    assert code == 3 and "nothing was handed out" in out and "--user-agreed" in out
    assert "US$" in out and "measured on book pages" in out and "1.5 times" in out and "Not the recording" in out
    assert _handed_out(d) == []
    code, out = _run("slide_check.py", "retype", d)
    assert code == 3 and _handed_out(d) == []


def test_patient_data_stops_even_with_a_yes_and_no_text_is_printed(tmp_path):
    d = _lecture(tmp_path, [TEXT, CHART])
    code, out = _run("slide_check.py", "look", d, "--user-agreed")
    assert code == 3 and "page 2: looks like chart number" in out
    assert "1234567" not in out and "王小明" not in out
    assert _handed_out(d) == []
    assert (d / "_patient_check" / "look_yourself.html").is_file()


def test_a_held_slide_is_not_sent(tmp_path):
    d = _lecture(tmp_path, [TEXT, CHART])
    code, out = _run("slide_check.py", "look", d, "--hold", "2", "--user-agreed")
    assert code == 1
    assert not [f for f in _handed_out(d) if "0002" in f] and [f for f in _handed_out(d) if "0001" in f]
    _answer(d)
    code, out = _run("slide_check.py", "look", d)
    assert code == 0 and "1 slide(s) not sent" in out
    assert "投影片第 2 張" in sc.note_line(str(d))[0]


def test_cleared_pages_go_out_after_the_user_looked(tmp_path):
    d = _lecture(tmp_path, [CHART])
    code, _ = _run("slide_check.py", "look", d, "--user-agreed", "--no-patient-data")
    assert code == 1 and _handed_out(d)


def test_every_kind_of_file_is_searched(tmp_path):
    """No exception for a published book: ISBN and imprint do not switch the search off."""
    fitz = pytest.importorskip("fitz")
    pdf = tmp_path / "book.pdf"
    doc = fitz.open()
    for n in range(120):
        page = doc.new_page()
        page.insert_text((72, 72), "ISBN 978-3-16-148410-0 (c) 2020 all rights reserved" if n == 0
                         else f"MRN 55{n} a long enough line of text on this page")
    doc.save(pdf)
    code, out = _run("patient_check.py", pdf)
    assert code == 1 and "page 2: looks like chart number" in out and "nothing was sent" in out
    assert "published book" not in out and "55" + "1 a long" not in out


def test_slides_without_text_are_named_as_not_checked(tmp_path):
    d = _lecture(tmp_path, ["", TEXT])
    code, out = _run("patient_check.py", d)
    assert code == 1 and "not checked, no text on them: 1" in out and "always misses" in out


def test_simplified_characters_from_ocr_are_found():
    assert patient_check.kinds_in("病历号: 123") == ["chart number"]


@pytest.mark.parametrize("cmd", ["look", "retype"])
def test_local_only_beats_the_yes(tmp_path, cmd):
    d = _lecture(tmp_path, [TEXT])
    assert _run("slide_check.py", "look", d, "--user-agreed")[0] == 1 and _handed_out(d)
    code, out = _run("slide_check.py", cmd, d, *(["--user-agreed"] if cmd == "look" else []),
                     LECTURE_LOCAL_ONLY="1")
    assert code == 2 and "Nothing was sent" in out and _handed_out(d) == []


def test_the_yes_does_not_cover_other_slides(tmp_path):
    d = _lecture(tmp_path, [TEXT])
    assert _run("slide_check.py", "look", d, "--user-agreed")[0] == 1
    shutil.rmtree(d / "_slide_check")
    Image.new("RGB", (640, 360), "gray").save(d / "slides" / "page_01.jpg")    # the frames were taken again
    code, _ = _run("slide_check.py", "look", d)
    assert code == 3 and _handed_out(d) == []


# ---- folders follow the pages -----------------------------------------------------------
def test_folder_limits_are_the_measured_ones():
    assert (sc.LOOK_LOAD, sc.LOOK_PAGES, sc.TYPE_LOAD, sc.TYPE_PAGES) == (5500, 7, 11000, 10)
    pages = list(range(1, 31))
    assert sc.next_batch(pages, lambda p: (100, 0), "look") == list(range(1, 8))       # little text: 7 at most
    assert sc.next_batch(pages, lambda p: (1800, 0), "look") == [1, 2, 3]              # much text: fewer
    assert sc.next_batch(pages, lambda p: (100, 0), "type") == list(range(1, 11))
    assert sc.next_batch(pages, lambda p: (100, 4 if p == 1 else 0), "look") == [1]    # a cut slide is alone
    assert sc.next_batch(pages, lambda p: (100, 4 if p == 3 else 0), "look") == [1, 2]


def test_one_answer_file_per_slide_and_small_print_is_cut(tmp_path):
    d = _lecture(tmp_path, [TEXT] * 9)
    _run("slide_check.py", "look", d, "--user-agreed")
    first = d / "_slide_check" / "look_001"
    assert len(list(first.glob("page_*.jpg"))) == 7 and not list(first.glob("part_*"))
    assert "answer_NNNN.json" in (first / "PROMPT.md").read_text(encoding="utf-8")
    small = _lecture(tmp_path / "small", [TEXT, TEXT], bars=6, size=(2400, 1700))
    _run("slide_check.py", "look", small, "--user-agreed")
    for folder in small.glob("_slide_check/look_*"):
        assert len(list(folder.glob("page_*.jpg"))) == 1 and 2 <= len(list(folder.glob("part_*.jpg"))) <= 9


# ---- only the wrong ones again ----------------------------------------------------------
def test_only_wrong_slides_are_typed_and_the_text_reaches_the_later_stages(tmp_path):
    d = _lecture(tmp_path, [TEXT, TEXT, TEXT])
    _run("slide_check.py", "look", d, "--user-agreed")
    _answer(d, wrong=(2,))
    code, out = _run("slide_check.py", "look", d)
    assert code == 1 and "to redo: 2" in out
    code, out = _run("slide_check.py", "retype", d)
    typed = d / "_slide_check" / "type_001"
    assert code == 1 and [f.name for f in typed.glob("page_*.jpg")] == ["page_0002.jpg"]
    new = "Shoulder flexion range of motion is 0 to 150 degrees"
    (typed / "new.md").write_text(f"<!-- page 2 -->\n{new}\n<!-- page 3 -->\nnot asked for\n", encoding="utf-8")
    code, out = _run("slide_check.py", "retype", d)
    assert code == 0 and "replaced: 2" in out
    slides = json.loads((d / "slides_dedup.json").read_text(encoding="utf-8"))
    assert [s["ocr"].get("clean_text") for s in slides] == [None, new, None]
    assert slides[1]["ocr"]["quick_text"] == new and slides[1]["ocr"]["before_check"]["quick_text"] == TEXT
    assert "投影片第 2 張" in sc.note_line(str(d))[0]          # typed again but not yet looked at
    assert _run("slide_check.py", "look", d)[0] == 1
    _answer(d)
    code, out = _run("slide_check.py", "look", d)
    assert code == 0 and out.startswith("checked") and sc.note_line(str(d)) is None
    assert not (d / "_slide_check").exists()


def test_wrong_a_second_time_stays_in_doubt(tmp_path):
    d = _lecture(tmp_path, [TEXT])
    _run("slide_check.py", "look", d, "--user-agreed")
    _answer(d, wrong=(1,))
    _run("slide_check.py", "look", d)
    _run("slide_check.py", "retype", d)
    (d / "_slide_check" / "type_001" / "new.md").write_text(f"<!-- page 1 -->\n{TEXT}.\n", encoding="utf-8")
    _run("slide_check.py", "retype", d)
    _run("slide_check.py", "look", d)
    _answer(d, wrong=(1,))
    code, out = _run("slide_check.py", "look", d)
    assert code == 0 and "1 slide(s) in doubt" in out and "仍有疑問" in sc.note_line(str(d))[0]


def test_an_answer_for_an_older_text_does_not_count(tmp_path):
    d = _lecture(tmp_path, [TEXT])
    _run("slide_check.py", "look", d, "--user-agreed")
    _answer(d)
    slides = json.loads((d / "slides_dedup.json").read_text(encoding="utf-8"))
    slides[0]["ocr"]["quick_text"] = "another text read by a later run of the OCR"
    (d / "slides_dedup.json").write_text(json.dumps(slides), encoding="utf-8")
    code, out = _run("slide_check.py", "look", d)
    assert code == 1 and "to look at: 1 of 1" in out


# ---- no check: the notes say so ---------------------------------------------------------
@pytest.mark.parametrize("why", ["declined", "offline", "local-only"])
def test_skipping_leaves_the_text_alone_and_marks_the_notes(tmp_path, why):
    d = _lecture(tmp_path, [TEXT])
    before = (d / "slides_dedup.json").read_bytes()
    code, out = _run("slide_check.py", "skip", d, "--why", why, LECTURE_LOCAL_ONLY="1")
    assert code == 0 and ("沒有人對過原頁" in out or "nobody compared" in out) and _handed_out(d) == []
    assert (d / "slides_dedup.json").read_bytes() == before


def test_the_vault_note_says_it_once_and_drops_it_after_the_check(tmp_path):
    d = _lecture(tmp_path, [TEXT])
    (d / "slides_final.json").write_text(json.dumps([{"slide_id": 1, "tier": 3, "filename": "page_01.jpg"}]),
                                         encoding="utf-8")
    note = d / "note_draft.md"
    note.write_text("---\ntags: [lecture]\n---\n\n# Talk\n", encoding="utf-8")
    for _ in range(2):
        assert _run("render_embeds.py", d, "--in-place")[0] == 0
    text = note.read_text(encoding="utf-8")
    assert text.count(sc.NOTE_MARK) == 1 and text.startswith("---\ntags: [lecture]\n---\n\n" + sc.NOTE_MARK)
    _run("slide_check.py", "look", d, "--user-agreed")
    _answer(d)
    _run("slide_check.py", "look", d)
    _run("render_embeds.py", d, "--in-place")
    assert sc.NOTE_MARK not in note.read_text(encoding="utf-8")


def test_the_web_page_says_it(tmp_path):
    from test_publish_page import _course, _run as export
    from test_viewer_hostile import _missing
    if _missing:
        pytest.skip("export_web needs pandoc + ffmpeg/ffprobe on PATH")
    course = _course(tmp_path)
    lec = _lecture(tmp_path / "s", [TEXT])
    export("export_web.py", course, "--publish", tmp_path / "plain")
    assert "沒有人對過原頁" not in (tmp_path / "plain" / "index.html").read_text(encoding="utf-8")
    shutil.copytree(lec / "slides", course / "slides")
    shutil.copy(lec / "slides_dedup.json", course / "slides_dedup.json")
    export("export_web.py", course, "--publish", tmp_path / "marked")
    assert "沒有人對過原頁" in (tmp_path / "marked" / "index.html").read_text(encoding="utf-8")


# ---- the plan, and the consent for the recording -----------------------------------------
def test_the_plan_offers_the_check_and_it_is_no_yes_to_upload_the_recording(tmp_path, monkeypatch):
    import route_inputs as ri
    (tmp_path / "talk.wav").write_bytes(b"RIFF0000WAVE")
    (tmp_path / "deck.pdf").write_bytes(b"%PDF-1.4")
    monkeypatch.setenv("LECTURE_LOCAL_ONLY", "0")
    plan = ri.build_plan(ri.classify(str(tmp_path)), str(tmp_path), str(tmp_path / "_lecture"), no_gpu=True)
    whats = [s["what"] for s in plan["steps"]]
    step = plan["steps"][whats.index("compare the slides with the read text (asks first)")]
    assert step["argv"] is None and "--user-agreed" not in step["cmd"]
    assert whats.index("build slides from the PDF") < whats.index(step["what"]) < whats.index("VLM signals (Stage D)")
    assert "do not upload the recording" in ri.agent_prompt(plan)
    monkeypatch.setenv("LECTURE_LOCAL_ONLY", "1")
    plan = ri.build_plan(ri.classify(str(tmp_path)), str(tmp_path), str(tmp_path / "_lecture"), no_gpu=True)
    assert not [s for s in plan["steps"] if s["what"].startswith("compare the slides")]
