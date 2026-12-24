"""What a reader does with the page, and that everybody gets the same page.

1. A plain `export_web.py <course>` and `--publish` (the example site) must produce the same
   page: same stylesheet, same script, same markup. Only the recording's address, the link
   back to a parent page and the link-preview tags may differ.
2. Three ways of using it, each walked through in a browser: watch from the start segment by
   segment, look one thing up, revise from the screenshots.
"""
import json
import os
import re
import subprocess

import pytest

from conftest import SCRIPTS  # noqa: F401 - puts scripts/ on sys.path
from test_publish_page import _course, _run
from test_viewer_hostile import _missing, browser  # noqa: F401 - browser is a fixture


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    if _missing:
        pytest.skip("export_web needs pandoc + ffmpeg/ffprobe on PATH")
    root = tmp_path_factory.mktemp("flow")
    course = _course(root)
    # a real two-minute clip, so that pressing play plays (VP8: every Chromium has it)
    clip = course / "talk.webm"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=160x90:r=5:d=120",
                    "-c:v", "libvpx", "-b:v", "30k", "-g", "5", str(clip)], check=True)
    for f in (course / "_raw" / "manifest.json", course / "_intermediate" / "seg" / "segments.json"):
        f.write_text(f.read_text(encoding="utf-8").replace("talk.mp4", "talk.webm"), encoding="utf-8")
    for i in range(12):                                   # enough notes that the segment scrolls
        with open(course / "L3" / "L3_seg01_first.md", "a", encoding="utf-8") as fh:
            fh.write(f"- **點 {i}**：第 {i} 條筆記 `(V1 00:{10 + i * 4:02d})`\n")
    with open(course / "L3" / "L3_seg02_second.md", "a", encoding="utf-8") as fh:
        fh.write("\n> **影片口誤**：講者說錯了。`(V1 01:10)`\n\n> [!info] 說明文字\n\n> 一般引文\n")
    _run("export_web.py", course, "--name", "示範", "--publish", root / "site", "--site-url", "https://example.org/x/",
         "--parent-link", "../", "清單")
    _run("export_web.py", course, "--name", "示範", "--no-compress")
    return {"default": course / "影片筆記整合.html", "publish": root / "site" / "index.html"}


def _parts(path):
    page = path.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
    line, js = script.split(";\n", 1)
    return {"css": re.search(r"<style>(.*?)</style>", page, re.S).group(1), "js": js,
            "timeline": json.loads(line[len("const TIMELINE = "):]),
            "body": page.split("<body", 1)[1].split("<script>", 1)[0]}


def _plain(body):
    """The body with only the allowed differences taken out."""
    body = re.sub(r'<a class="ph-btn ph-back" id="parent-link".*?</a>', "", body, flags=re.S)
    return re.sub(r'src="[^"]*/(?:s\d\d-|\d\d_[^"/]*_)(\d\d\.\w+)"', r'src="\1"', body)      # figure file names


def test_a_plain_export_is_the_page_we_show(pages):
    a, b = _parts(pages["default"]), _parts(pages["publish"])
    assert a["css"] == b["css"] and len(a["css"]) > 5000
    assert a["js"] == b["js"] and len(a["js"]) > 5000
    assert _plain(a["body"]) == _plain(b["body"])
    assert 'id="parent-link"' in b["body"] and 'id="parent-link"' not in a["body"]
    for area in ("page-head", "video-pane", "note-toolbar", "home-hero", "home-grid", "seg-end", "more-menu", "credit"):
        assert f'class="{area}' in a["body"], area
    differs = {k for k in a["timeline"] if a["timeline"][k] != b["timeline"][k]}
    assert differs <= {"media_src", "media_online", "media_parts"}, differs


def test_the_icon_and_picture_sizes_are_in_a_plain_export(pages):
    page = pages["default"].read_text(encoding="utf-8")
    assert '<link rel="icon" href="' in page
    assert (pages["default"].parent / "影片筆記整合" / "媒體" / "icon.svg").is_file()
    pytest.importorskip("PIL")
    assert re.search(r'<img class="fig"[^>]* width="1" height="1"', page)


def test_boxes_say_what_they_are(pages):
    body = _parts(pages["default"])["body"]
    assert re.search(r'<blockquote class="alert">\s*<p><strong>影片口誤', body)
    assert re.search(r'<blockquote class="info">\s*<p><strong>【說明】', body)
    assert re.search(r'<blockquote>\s*<p>一般引文', body)


def test_overview_has_no_number(pages):
    segs = _parts(pages["default"])["timeline"]["segments"]
    assert [(s["title"], s["segment_number"]) for s in segs][1:] == [("第一段", "1"), ("第二段", "2")]
    assert segs[0]["is_overview"] and segs[0]["segment_number"] == ""


def test_every_button_has_words_or_a_universal_sign(pages):
    body = _parts(pages["default"])["body"]
    for tag in re.findall(r"<button.*?</button>", body, re.S):
        words = re.sub(r"<[^>]+>|\s", "", tag)
        assert words or 'id="search-toggle"' in tag or 'class="home-cover"' in tag, tag[:200]


# ---- in a browser ----
@pytest.fixture(params=["phone", "desktop"])
def page(request, pages, browser):  # noqa: F811
    phone = request.param == "phone"
    ctx = browser.new_context(viewport={"width": 390, "height": 844} if phone else {"width": 1440, "height": 900},
                              is_mobile=phone, has_touch=phone)
    pg = ctx.new_page()
    pg.errors = []
    pg.phone = phone
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.goto(pages["default"].as_uri())
    yield pg
    assert not pg.errors, pg.errors
    ctx.close()


def _until(page, js, seconds=10):
    """wait_for_function builds its predicate with eval, which the page's CSP refuses."""
    for _ in range(seconds * 10):
        if page.evaluate(js):
            return
        page.wait_for_timeout(100)
    raise AssertionError(f"never true: {js}")


def _playing(page):
    _until(page, "!player.paused && player.time>0")


def test_watching_from_the_start(page):
    # the cover has one filled button, and it is on the first screen
    filled = page.evaluate("""[...document.querySelectorAll('.btn:not(.ghost)')].filter(e=>e.offsetParent).map(e=>e.id)""")
    assert filled == ["home-start"]
    assert page.evaluate("q('#home-start').getBoundingClientRect().bottom") <= page.viewport_size["height"]
    page.click("#home-start")
    _playing(page)
    assert page.is_visible("#player-box") and "1/2" in page.inner_text("#segment-title")
    # the segment ends with the next one, and going there marks this one as seen
    nxt = page.locator("#summary-pane .seg-next")
    assert "第二段" in nxt.inner_text()
    nxt.click()
    assert "2/2" in page.inner_text("#segment-title")
    _until(page, "player.time>=60")
    assert "回目錄" in nxt.inner_text()
    # the browser's own back goes to the cover, which offers to go on from here
    page.go_back()
    _until(page, "document.body.classList.contains('home-view')")
    assert "第 2 段" in page.inner_text("#home-start") and "看過 1 段" in page.inner_text("#home-progress")
    assert page.evaluate("player.paused")
    page.reload()
    assert "第 2 段" in page.inner_text("#home-start")


def test_looking_one_thing_up(page):
    page.click("#search-input")
    page.fill("#search-input", "第 7 條")
    page.wait_for_selector(".sr-item")
    assert "第 1 段" in page.inner_text(".sr-item")
    page.click(".sr-item")
    _playing(page)                                         # one press, and that second is on the screen
    assert 38 <= page.evaluate("player.time") < 45 and page.is_visible("#player-box")
    lit = page.locator("#summary-pane .is-active")
    assert "第 7 條" in lit.inner_text() and not page.is_visible("#search-results")
    _until(page, IN_VIEW % ".is-active")                   # the page moves once the player has opened


IN_VIEW = """(()=>{const a=q('#summary-pane %s').getBoundingClientRect(), b=q('#summary-pane').getBoundingClientRect();
  return a.height>0 && a.top>=b.top && a.bottom<=b.bottom})()"""


def test_corrections_and_captions_can_be_found(page):
    for words in ("講者說錯了", "圖說"):
        page.click("#search-input")
        page.fill("#search-input", words)
        page.wait_for_selector(".sr-item[data-aside]")
        hit = page.locator(".sr-item[data-aside]")
        assert hit.count() == 1 and "第 2 段" in hit.inner_text()
        hit.click()
        _playing(page)
        assert 70 <= page.evaluate("player.time") < 76
        assert "2/2" in page.inner_text("#segment-title")
        page.evaluate("showHome()")


def test_revising_from_the_screenshots(page):
    page.click("[data-home-tab=figs]")
    assert not page.is_visible("#home-list")
    card = page.locator(".fig-card")
    assert card.count() == 1 and "圖說" in card.inner_text() and "01:10" in card.inner_text()
    card.click()
    _playing(page)
    assert 70 <= page.evaluate("player.time") < 76
    assert "第二段" in page.inner_text("#segment-title")


def test_the_whole_note_is_a_button(page):
    page.evaluate("openSegment(talks[0].segment_id)")
    assert page.is_visible("#hint")
    page.locator("#summary-pane .is-active, #summary-pane li", has_text="第 3 條").first.click(position={"x": 40, "y": 12})
    _playing(page)
    assert 22 <= page.evaluate("player.time") < 27
    assert not page.is_visible("#hint")                    # the one-line hint has done its work
    page.reload()
    assert page.evaluate("q('#hint').hidden")


def test_scrolling_away_lets_go_and_one_press_comes_back(page):
    page.evaluate("openSegment(talks[0].segment_id,true,10)")
    _playing(page)
    assert not page.is_visible("#follow-pill")
    page.evaluate("q('#summary-pane').dispatchEvent(new WheelEvent('wheel'))")
    assert page.is_visible("#follow-pill")
    page.evaluate("player.cue(player.file,65,true)")       # the recording moves on; the reader's page does not turn
    _until(page, "player.time>65.2")
    assert "第一段" in page.inner_text("#segment-title")
    page.click("#follow-pill")
    assert "第二段" in page.inner_text("#segment-title") and not page.is_visible("#follow-pill")


def test_playing_past_the_end_turns_the_page(page):
    page.evaluate("openSegment(talks[0].segment_id,true,58)")
    _until(page, "player.time>60.3")
    assert "第二段" in page.inner_text("#segment-title")
    assert page.evaluate("[...seen]") == [page.evaluate("talks[0].segment_id")]


def test_opening_the_transcript_starts_at_the_line_being_said(page):
    page.evaluate("openSegment(talks[1].segment_id,true,70)")
    _playing(page)
    page.click("[data-mode=replay]")
    line, pane = page.locator("#replay-pane .is-active"), page.locator("#replay-pane").bounding_box()
    box = line.bounding_box()
    assert "再見" in line.inner_text()
    assert pane["y"] <= box["y"] < pane["y"] + pane["height"] - 30


def test_captions_have_every_language_choice(page):
    page.evaluate("openSegment(talks[0].segment_id,true,1)")
    _playing(page)
    said = []
    for _ in range(4):
        said.append((page.inner_text("#caption-mode"), "你好" in page.inner_text("#caption"), "Hello" in page.inner_text("#caption")))
        page.click("#caption-toggle")
    assert said == [("中＋原文", True, True), ("中文", True, False), ("原文", False, True), ("關", False, False)]


def test_missing_recording_keeps_the_notes(pages, browser, tmp_path):  # noqa: F811
    text = pages["default"].read_text(encoding="utf-8")
    line = text.split("const TIMELINE = ", 1)[1].split(";\n", 1)[0]
    gone = line.replace('"exists": true', '"exists": false')
    assert gone != line
    out = tmp_path / "gone.html"                           # the CSP pins the script by hash: re-pin it
    from _html_safety import script_hash
    old = re.search(r"<script>(.*?)</script>", text, re.S).group(1)
    new = old.replace(line, gone)
    out.write_text(text.replace(script_hash(old).strip("'"), script_hash(new).strip("'")).replace(old, new), encoding="utf-8")
    pg = browser.new_page()
    pg.goto(out.as_uri())
    pg.click("#home-start")
    assert "找不到影片檔" in pg.inner_text("#player-missing")
    assert "第 0 條" in pg.inner_text("#summary-pane") and not pg.is_visible("#controls")
    pg.close()


def test_a_silent_recording_is_converted(tmp_path):
    # ultrasound clips often have no sound track; the converter used to demand one
    if _missing:
        pytest.skip("export_web needs pandoc + ffmpeg/ffprobe on PATH")
    course = _course(tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=160x90:r=5:d=3",
                    "-c:v", "mpeg4", str(course / "talk.mp4")], check=True)
    for _ in range(2):                                    # the second run reuses the first one's copy
        r = _run("export_web.py", course, "--name", "示範", "--remux", "--no-compress")
        assert "ffmpeg FAILED" not in r.stderr
        (clip,) = (course / "影片筆記整合" / "媒體" / "影片").glob("*.mp4")
        assert clip.stat().st_size > 0
    assert "[encode" not in r.stdout
