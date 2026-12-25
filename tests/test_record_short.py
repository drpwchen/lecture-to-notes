"""tools/record_short.py: limits, captions and credit of the vertical short.

Standard library only: recording itself needs a browser, ffmpeg and the public site.
"""
import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

import record_short as short  # noqa: E402

TEXT = " ".join(line for pair in short.CAPTIONS.values() for line in pair) + short.end_html()


def test_limits_accept_a_short_that_fits_a_mail_attachment():
    short.check_limits(40.0, 4_000_000)


@pytest.mark.parametrize("seconds,size", [(29.0, 1), (61.0, 1), (40.0, short.MAX_BYTES + 1)])
def test_limits_reject_wrong_length_or_size(seconds, size):
    with pytest.raises(RuntimeError):
        short.check_limits(seconds, size)


def test_frame_is_a_phone_screen_with_captions_above_the_recording():
    assert (short.WIDTH, short.HEIGHT) == (1080, 1920)
    assert short.SCREEN == (short.WIDTH, short.HEIGHT - short.BAND)


def test_text_says_ai_made_the_notes_and_does_not_overclaim():
    assert "AI" in TEXT and "討論" in TEXT
    for claim in ("自動正確", "取代", "保證", "零錯誤"):
        assert claim not in TEXT


def test_end_card_gives_the_address_and_the_licence_of_the_clip():
    card = short.end_html()
    with open(os.path.join(REPO, "showcase", "showcase.json"), encoding="utf-8") as fh:
        site = json.load(fh)["site_url"]
    assert short.SITE == site
    assert site.split("//")[1].rstrip("/") in card
    for part in ("Video 1", "Selame", "Cureus 2021;13(9):e18354", "CC BY"):
        assert part in card


def test_a_tap_must_visibly_move_the_player():
    short.check_jump(before=115.0, after=83.0, second=82)


@pytest.mark.parametrize("before,after", [
    (116.8, 122.0),  # playback was about to reach the note anyway: the tap shows nothing
    (84.0, 85.0),    # already inside the note
    (115.0, 116.0),  # the tap did nothing
])
def test_a_tap_that_shows_no_jump_is_refused(before, after):
    second = 117 if before == 116.8 else 82
    with pytest.raises(RuntimeError):
        short.check_jump(before=before, after=after, second=second)
