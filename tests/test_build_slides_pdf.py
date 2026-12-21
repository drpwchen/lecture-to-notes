"""build_slides_from_pdf.py --slides-covered: a recording that covers only part of
the deck must not spread the whole deck over its length."""
import json
import sys

import pytest

import build_slides_from_pdf as b


def test_whole_deck_spreads_evenly_as_before():
    assert b.slide_timing(4, 400) == [(0, 100, True), (100, 200, True),
                                      (200, 300, True), (300, 400, True)]


def test_no_audio_is_all_zero():
    assert b.slide_timing(3, None) == [(0, 0, False)] * 3


def test_first_n_slides_share_the_audio_rest_have_none():
    t = b.slide_timing(64, 600, (1, 6))
    assert t[0] == (0, 100, True) and t[5] == (500, 600, True)
    assert all(x == (0, 0, False) for x in t[6:])


def test_middle_range():
    t = b.slide_timing(10, 100, (3, 4))
    assert t[2] == (0, 50, True) and t[3] == (50, 100, True)
    assert t[0] == (0, 0, False) and t[9] == (0, 0, False)


@pytest.mark.parametrize("spec,expect", [("6", (1, 6)), ("3-9", (3, 9)), (" 2 - 5 ", (2, 5))])
def test_parse_ok(spec, expect):
    assert b.parse_slides_covered(spec, 64) == expect


@pytest.mark.parametrize("spec", ["0", "9-3", "65", "a", "1-", ""])
def test_parse_rejects(spec):
    with pytest.raises(ValueError):
        b.parse_slides_covered(spec, 64)


def _deck(tmp_path, n=8):
    d = tmp_path / "lec"
    (d / "slides").mkdir(parents=True)
    pages = []
    for i in range(1, n + 1):
        (d / "slides" / f"page_{i:02d}.jpg").write_bytes(b"\xff\xd8\xff\xd9")
        pages.append({"page": i, "text": f"slide {i}"})
    (d / "pdf_text.json").write_text(json.dumps(pages), encoding="utf-8")
    return d


def _main(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["build_slides_from_pdf.py", *argv])
    monkeypatch.setattr(b, "laplacian_variance", lambda p: 0.0, raising=False)
    b.main()


def test_cli_marks_uncovered_slides_no_audio(monkeypatch, tmp_path):
    d = _deck(tmp_path)
    _main(monkeypatch, [str(d), "--audio-duration-sec", "300", "--slides-covered", "1-3",
                        "--density-mode", "none"])
    out = json.loads((d / "slides_dedup.json").read_text(encoding="utf-8"))
    assert [s["no_audio"] for s in out] == [False] * 3 + [True] * 5
    assert out[2]["timestamp_end"] == 300 and out[3]["timestamp_start"] == 0
    assert out[3]["time_str"] == ""


def test_cli_slides_covered_needs_audio_duration(monkeypatch, tmp_path):
    d = _deck(tmp_path)
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, [str(d), "--slides-covered", "3", "--density-mode", "none"])
    assert e.value.code == 2


def test_cli_range_past_the_deck_is_rejected(monkeypatch, tmp_path):
    d = _deck(tmp_path, n=8)
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, [str(d), "--audio-duration-sec", "300", "--slides-covered", "9",
                            "--density-mode", "none"])
    assert e.value.code == 2


def test_cli_default_is_unchanged(monkeypatch, tmp_path):
    d = _deck(tmp_path)
    _main(monkeypatch, [str(d), "--audio-duration-sec", "800", "--density-mode", "none"])
    out = json.loads((d / "slides_dedup.json").read_text(encoding="utf-8"))
    assert all(not s["no_audio"] for s in out)
    assert out[7]["timestamp_end"] == 800
