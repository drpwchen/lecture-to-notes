"""tools/render_short.py: limits, course facts, credit and the smoothness measure of the short.

Standard library only: drawing the frames needs a browser, ffmpeg and a copy of the clip.
"""
import json
import os
import re
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

import render_short as short  # noqa: E402

with open(os.path.join(REPO, "showcase", "showcase.json"), encoding="utf-8") as fh:
    CONF = json.load(fh)
STAGE = short.STAGE.read_text(encoding="utf-8")


def beats(length=3.5, text="點一條筆記，"):
    return [{"c": [text], "s": i * length, "a": i * length + .1, "z": (i + 1) * length - .3,
             "e": (i + 1) * length} for i in range(short.BEATS)]


def cue_file(tmp_path, rows, teacher="Dr. Example"):
    path = tmp_path / "cues.json"
    path.write_text(json.dumps({"total": rows[-1]["e"], "teacher": teacher, "beats": rows}), encoding="utf-8")
    return path


def test_limits_accept_a_short_that_can_be_read(tmp_path):
    cues = short.load_cues(cue_file(tmp_path, beats()))
    short.check_limits(cues["total"], 14_000_000, cues["beats"])


@pytest.mark.parametrize("seconds,size", [(29.0, 1), (51.0, 1), (45.0, short.MAX_BYTES + 1)])
def test_limits_reject_wrong_length_or_size(seconds, size):
    with pytest.raises(RuntimeError):
        short.check_limits(seconds, size, [])


def test_a_caption_that_is_gone_before_it_is_read_is_refused():
    fast = {"lines": ["整理成查得到的", "中文筆記"], "s": 0.0, "e": 1.5}
    with pytest.raises(RuntimeError, match="characters a second"):
        short.check_limits(40.0, 1, [fast])


def test_punctuation_does_not_count_as_reading():
    assert short.reading_speed({"lines": ["影片、錄音、", "講義。"], "s": 0, "e": 1}) == 6


def test_captions_may_not_leave_a_gap(tmp_path):
    rows = beats()
    rows[4]["e"] -= 0.5
    with pytest.raises(ValueError, match="gap"):
        short.load_cues(cue_file(tmp_path, rows))


def test_the_narration_must_fit_the_scenes(tmp_path):
    with pytest.raises(ValueError, match="scenes"):
        short.load_cues(cue_file(tmp_path, beats()[:-1]))


def test_scenes_cover_the_whole_film(tmp_path):
    cues = short.load_cues(cue_file(tmp_path, beats()))
    spans = list(short.scenes_of(cues).values())
    assert spans[0][0] == 0 and spans[-1][1] == cues["total"]
    assert all(one[1] == two[0] for one, two in zip(spans, spans[1:]))


def test_longest_still_counts_frames_in_a_row():
    assert short.longest_still([True, False, False, True, False]) == 2
    assert short.longest_still([True, True]) == 0


def test_course_card_says_what_showcase_json_says():
    facts, course = short.course_facts(CONF, "Dr. Example"), CONF["course"]
    assert facts["name"] in course["title"]
    assert facts["address"] in course["where"] and facts["host"] in course["where"]
    assert facts["hours"] in course["when"]
    assert re.findall(r"\d+", facts["date"]) == re.findall(r"\d+", course["when"])[:3]
    assert course["url"].endswith(facts["url"])
    assert facts["teacher"] == "Dr. Example"


def test_a_film_without_the_teacher_is_refused(tmp_path):
    with pytest.raises(ValueError, match="teacher"):
        short.load_cues(cue_file(tmp_path, beats(), teacher=""))


def test_course_card_has_time_place_teacher_and_what_to_bring_from_the_start():
    card = STAGE[STAGE.index("$('#course').innerHTML"):STAGE.index("rows=[...")]
    assert re.findall(r"\['(..)',", card) == ["時間", "地點", "講師", "帶來"]
    assert "esc(c.teacher)" in card and "病人資料" in card
    delay, step = map(float, re.search(r"at=S\.course\+([\d.]+)\+i\*([\d.]+)", STAGE).groups())
    assert delay + 3 * step < 0.5


def test_no_price_or_seat_count_in_the_film():
    text = STAGE + json.dumps(short.course_facts(CONF, "Dr. Example"), ensure_ascii=False) + short.CREDIT + short.FOOT
    for word in ("NT$", "早鳥", "名額", "優惠", "剩"):
        assert word not in text


def test_question_card_uses_the_clip_that_is_credited():
    ask = next(a for a in CONF["asks"] if a["talk"] == short.ASK_TALK)
    assert ask["q"] and ask["a"] and ask["t"]
    assert short.SITE_DIR.name == short.ASK_TALK
    for part in ("Video 1", "Selame", "Cureus 2021;13(9):e18354", "CC BY"):
        assert part in short.CREDIT


def test_text_says_ai_made_the_notes_and_does_not_overclaim():
    assert "AI 整理" in short.FOOT and "AI 整理" in short.CREDIT and "示意" in short.CREDIT
    for claim in ("自動正確", "取代", "保證", "零錯誤"):
        assert claim not in STAGE + short.CREDIT + short.FOOT


def test_the_page_shown_is_the_built_showcase_with_a_local_clip():
    built = (short.SITE_DIR / "index.html").read_text(encoding="utf-8")
    shown = short.talk_html()
    assert short.CLIP_URL not in shown and "/clip.mp4" in shown
    body = built[built.index("<body"):].replace(short.CLIP_URL, "/clip.mp4")
    assert shown.endswith(body)


def test_the_times_tapped_exist_in_the_notes():
    built = (short.SITE_DIR / "index.html").read_text(encoding="utf-8")
    for name, label in (("JUMP1", "01:48"), ("JUMP2", "04:02")):
        second = re.search(name + r"=(\d+)", STAGE)[1]
        assert int(second) == int(label[:2]) * 60 + int(label[3:])
        assert f'data-t="{second}"' in built and f"'{label}'" in STAGE
