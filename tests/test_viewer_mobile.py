"""The exported viewer must be readable on a phone (390 x 844) without changing the
desktop layout.

Regression: a long course title in the header (white-space:nowrap) widened the body's
implicit grid column, so on a phone the whole page laid out 766px wide inside a 390px
screen — text cut off on the right, ☰ pushed off-screen, the video floating over the
notes. The static tests pin the pieces the phone tier depends on; the browser tests
(skipped without a local Chromium-family browser, required in CI) measure the page.
"""
import os
import re
import shutil
import subprocess
import sys

import pytest

from conftest import FIXTURES, SCRIPTS
from test_viewer_hostile import _missing, _png

REQUIRED = os.environ.get("LTN_REQUIRE_VIEWER_E2E") == "1"
LAYOUT = os.path.join(SCRIPTS, "layout2")
LONG_NAME = ("Clinical Workshop: A Very Long Course Title That Will Not Fit "
             "On One Phone Line（一個在手機上一行放不下的很長課名）")


def _read(name):
    with open(os.path.join(LAYOUT, name), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    if _missing:            # with LTN_REQUIRE_VIEWER_E2E=1 the import above already failed
        pytest.skip("export_web needs pandoc + ffmpeg/ffprobe on PATH")
    course = tmp_path_factory.mktemp("mobile") / "course"
    shutil.copytree(os.path.join(FIXTURES, "hostile_course"), course)
    (course / "figures").mkdir()
    (course / "figures" / "c01_frame_0001.png").write_bytes(_png())
    (course / "talk.mp4").write_bytes(b"")          # in-place clip; never decoded
    r = subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "export_web.py"), str(course),
         "--no-remux", "--author", "", "--name", LONG_NAME],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    html_path = course / "影片筆記整合.html"
    return {"html_path": html_path, "page": html_path.read_text(encoding="utf-8")}


# --------------------------------------------------------------------------
# static: the markup and assets the phone tier relies on
# --------------------------------------------------------------------------
def test_page_has_viewport_meta(exported):
    assert re.search(r'<meta name="viewport" content="width=device-width,initial-scale=1">',
                     exported["page"])


def test_css_has_phone_media_query_and_viewer_js_matches_it():
    css, js = _read("viewer.css"), _read("viewer.js")
    m = re.search(r"@media\(max-width:(\d+)px\)\{", css)
    assert m and int(m.group(1)) >= 768, "phone tier must cover a 768px-wide tablet/phone"
    width = m.group(1)
    assert f"matchMedia('(max-width:{width}px)')" in js, \
        "viewer.js mqlNarrow must use the same breakpoint as viewer.css"
    # the tier that stacks everything into one column: same query text in both files
    phone = re.search(r"const NARROW = '([^']+)'", js).group(1)
    assert phone.startswith("(max-width:768px)") and f"@media{phone}{{" in css
    # the body's single column must be allowed to shrink below the header's min-content
    assert "grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr) auto" in css


def test_page_ships_the_phone_controls(exported):
    page = exported["page"]
    assert re.search(r'<video id="player"[^>]*\bplaysinline\b', page), \
        "without playsinline iOS opens every timestamp jump in fullscreen"
    assert 'id="video-collapse"' in page and "narrow-only" in page
    assert "@media(max-width:768px)" in page


# --------------------------------------------------------------------------
# browser: measure the page at phone and desktop sizes
# --------------------------------------------------------------------------
def _launch(p):
    for kw in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
        try:
            return p.chromium.launch(headless=True, **kw)
        except Exception:  # noqa: BLE001 - try the next local browser
            continue
    return None


@pytest.fixture(scope="module")
def browser():
    if REQUIRED:
        import playwright.sync_api as sync_api     # ImportError fails the job
    else:
        sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        b = _launch(p)
        if b is None:
            if REQUIRED:
                pytest.fail("LTN_REQUIRE_VIEWER_E2E=1 but no browser Playwright can launch")
            pytest.skip("no local Chromium-family browser for Playwright")
        yield b
        b.close()


def _open(browser, path, width, height, mobile):
    kw = {"viewport": {"width": width, "height": height}}
    if mobile:
        kw.update(is_mobile=True, has_touch=True, device_scale_factor=2)
    ctx = browser.new_context(**kw)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(path.as_uri())
    page.wait_for_timeout(300)
    return ctx, page, errors


RECT = """s => { const e = document.querySelector(s); if (!e) return null;
  const r = e.getBoundingClientRect();
  return {x: r.x, y: r.y, w: r.width, h: r.height, right: r.right, bottom: r.bottom}; }"""


def test_phone_layout_is_one_readable_column(exported, browser):
    ctx, page, errors = _open(browser, exported["html_path"], 390, 844, mobile=True)
    try:
        assert not errors, errors
        # nothing laid out wider than the screen (was 766px)
        assert page.evaluate("document.body.getBoundingClientRect().width") <= 391
        assert page.evaluate(RECT, ".page-head")["w"] <= 391
        # the fixture has one segment, so it opens straight into it
        body = page.evaluate("document.body.className")
        assert "home-view" not in body
        # the page opens on the notes, with one play button under the thumb
        assert "video-floating" not in body and "video-min" in body
        assert page.evaluate(RECT, "#player-box")["h"] == 0
        play = page.evaluate(RECT, "#play-main")
        assert play["h"] >= 44 and play["w"] > 300 and 700 < play["bottom"] <= 844
        page.tap("#play-main")
        # video pinned in the column, not a floating window over the notes
        assert "video-min" not in page.evaluate("document.body.className")
        assert page.evaluate(RECT, "#player-box")["h"] > 200
        video = page.evaluate(RECT, ".video-pane")
        notes = page.evaluate(RECT, ".note-workspace")
        assert video["w"] <= 391 and notes["w"] <= 391
        assert video["bottom"] <= notes["y"] + 1, (video, notes)
        # one pane at a time: 總整理 shown, 逐字稿 one tap away
        assert "mode-summary" in body
        assert page.evaluate(RECT, ".replay-pane")["h"] == 0
        # ☰ reachable, opens the Segments menu, a tap on the backdrop closes it
        burger = page.evaluate(RECT, "#drawer-toggle")
        assert burger["right"] <= 391 and burger["w"] > 0
        page.tap("#drawer-toggle")
        assert "drawer-closed" not in page.evaluate("document.body.className")
        page.mouse.click(20, 600)
        assert "drawer-closed" in page.evaluate("document.body.className")
        # body text at least 16px
        size = page.evaluate("parseFloat(getComputedStyle(document.querySelector("
                             "'.note-panel.active p, .note-panel.active li')).fontSize)")
        assert size >= 16
        # collapse the video (the button that opened it is a bar of four now); a timestamp tap still drives the player and re-opens it
        page.tap("#video-collapse")
        assert "video-min" in page.evaluate("document.body.className")
        assert page.evaluate(RECT, "#player")["h"] == 0
        page.evaluate("document.querySelector('.summary-pane a.ts').click()")
        assert "video-min" not in page.evaluate("document.body.className")
        assert page.evaluate("[player.file, player.wanted]") == ["talk.mp4", 5]
    finally:
        ctx.close()


def test_desktop_two_columns_and_the_list_docks_as_a_third(exported, browser):
    ctx, page, errors = _open(browser, exported["html_path"], 1440, 900, mobile=False)
    try:
        assert not errors, errors
        body = page.evaluate("document.body.className")
        assert "video-floating" not in body
        # opens on two things only: the recording and the notes beside it
        assert "drawer-closed" in body and "mode-summary" in body
        video = page.evaluate(RECT, ".video-pane")
        notes = page.evaluate(RECT, ".note-workspace")
        assert video["w"] > 600 and video["right"] <= notes["x"] and 1430 < notes["right"] <= 1441
        # 更多 → notes and transcript together
        page.click("#more-toggle")
        page.click("#split-toggle")
        page.keyboard.press("Escape")
        assert "more-open" not in page.evaluate("document.body.className")
        assert page.evaluate(RECT, ".summary-pane")["h"] > 200
        assert page.evaluate(RECT, ".replay-pane")["h"] > 200
        # the segment list docks as the third column, and stays there on the next visit
        page.click("#drawer-toggle")
        page.reload()
        assert "drawer-closed" not in page.evaluate("document.body.className")
        video = page.evaluate(RECT, ".video-pane")
        notes = page.evaluate(RECT, ".note-workspace")
        drawer = page.evaluate(RECT, ".segment-drawer")
        assert video["right"] <= notes["x"] <= drawer["x"]
        assert drawer["right"] <= 1441
        assert page.evaluate(RECT, "#video-collapse")["w"] == 0          # phone-only control
    finally:
        ctx.close()
