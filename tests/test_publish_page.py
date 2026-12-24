"""`export_web.py --publish`: a page for the web that carries no recording, plays the online
copy, and credits it — plus the caption and frame helpers that feed it.

The browser tests (skipped without a local Chromium-family browser, required in CI) replace
the YouTube frame by a stand-in that speaks the same postMessage protocol, so they need no
network and test this page rather than YouTube.
"""
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading

import pytest

from conftest import FIXTURES, SCRIPTS
from test_viewer_hostile import _missing, _png, browser  # noqa: F401 - browser is a fixture

if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import captions  # noqa: E402
import grab_frames  # noqa: E402
import online_media  # noqa: E402

YT = "https://www.youtube.com/watch?v=1Eu3AciqStw"
SOURCE = {"url": YT, "title": "A workshop", "author": "Dr <b>Example</b>", "license": "CC BY",
          "license_url": "https://creativecommons.org/licenses/by/3.0/", "changes": "notes added",
          "notice": "Checked <i>twice</i>"}
PLAN = [{"seg": 1, "start": "00:00", "end": "01:00", "slug": "first", "title_zh": "第一段"},
        {"seg": 2, "start": "01:00", "end": "02:00", "slug": "second", "title_zh": "第二段"}]


def _run(script, *args, ok=True):
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if ok:
        assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return r


def _course(root, source=SOURCE):
    d = root / "talk"
    (d / "L3").mkdir(parents=True)
    (d / "figures").mkdir()
    w = lambda n, o: (d / n).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")  # noqa: E731
    w("transcript.json", [{"start": 0, "end": 8, "text": "Hello."}, {"start": 65, "end": 119, "text": "Bye."}])
    w("captions.json", [{"id": 1, "start": 0.2, "end": 8, "text": "Hello <script>x</script>.", "tr": "你好"},
                        {"id": 2, "start": 65.4, "end": 119, "text": "Bye.", "tr": "再見"}])
    w("plan.json", PLAN)
    if source:
        w("source.json", source)
    (d / "talk.mp4").write_bytes(b"not really a video")
    (d / "figures" / "probe.png").write_bytes(_png())
    w("figures/figures.json", {"probe.png": 70})
    for name, text in {"L3_seg01_first": "# 第一段\n\n- **一**：甲 `(V1 00:05)`\n",
                       "L3_seg02_second": "# 第二段\n\n![[probe.png]]\n> 圖說\n\n- **二**：乙 `(V1 01:05)`\n",
                       "L3_seg03_overview": "# 總整理\n\n- **重點**：丙 `(V1 01:05)`\n"}.items():
        (d / "L3" / f"{name}.md").write_text(text, encoding="utf-8")
    _run("build_single_talk_web.py", d, "--plan", d / "plan.json", "--video", d / "talk.mp4", "--name", "示範")
    return d


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    if _missing:
        pytest.skip("export_web needs pandoc on PATH")
    root = tmp_path_factory.mktemp("publish")
    d, out = _course(root), root / "site"
    _run("export_web.py", d, "--name", "示範", "--publish", out, "--site-url", "https://example.org/x/",
         "--og-image", d / "figures" / "probe.png", "--description", "一行說明", "--parent-link", "../", "清單")
    return {"dir": out, "page": (out / "index.html").read_text(encoding="utf-8"), "course": d}


# ---- the published folder ----
def test_only_the_page_and_its_figures_are_published(site):
    files = sorted(p.relative_to(site["dir"]).as_posix() for p in site["dir"].rglob("*") if p.is_file())
    assert files == ["index.html", "media/icon.svg", "media/og.png", "media/s03-01.png"]


def test_no_local_path_in_the_page(site):
    assert str(site["course"]) not in site["page"]
    assert not re.search(r"[A-Za-z]:\\\\|/Users/|/home/", site["page"])


def test_csp_allows_the_player_and_nothing_more(site):
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', site["page"]).group(1)
    csp = html.unescape(csp)
    assert "frame-src https://www.youtube-nocookie.com" in csp
    assert "youtube.com" not in csp.split("script-src")[1].split(";")[0]
    assert "connect-src 'none'" in csp or "default-src 'none'" in csp


def test_credit_is_shown_and_escaped(site):
    assert "Dr &lt;b&gt;Example&lt;/b&gt;" in site["page"]
    assert "creativecommons.org/licenses/by/3.0/" in site["page"] and "notes added" in site["page"]
    assert '<p class="home-notice">Checked &lt;i&gt;twice&lt;/i&gt;</p>' in site["page"]


def test_link_preview_tags_are_absolute(site):
    assert '<meta property="og:image" content="https://example.org/x/media/og.png">' in site["page"]
    assert '<meta property="og:title" content="示範">' in site["page"]


def test_publish_without_an_online_copy_is_refused(tmp_path):
    if _missing:
        pytest.skip("export_web needs pandoc on PATH")
    r = _run("export_web.py", _course(tmp_path, source=None), "--publish", tmp_path / "s", ok=False)
    assert r.returncode == 2 and "source.json" in r.stderr
    assert not (tmp_path / "s" / "index.html").exists()


def test_bilingual_transcript_shows_translation_then_original(site):
    l2 = (site["course"] / "L2" / "L2_seg01_first.md").read_text(encoding="utf-8")
    assert '你好 <span class="orig" lang="en">Hello &lt;script&gt;x&lt;/script&gt;.</span>' in l2


def test_segment_length_is_its_own_range(site):
    tl = json.loads(re.search(r"const TIMELINE\s*=\s*(\{.*?\});?\n", site["page"], re.S).group(1))
    assert [(s["range_start"], s["range_end"]) for s in tl["segments"] if not s["is_overview"]] == [(0, 60), (60, 120)]
    assert [s["has_transcript"] for s in tl["segments"]] == [False, True, True]


# ---- the published page in a browser ----
FAKE_PLAYER = """<!doctype html><script>
const start=Number(new URLSearchParams(location.search).get('start')); window.log=[];
const say=(t,s)=>parent.postMessage(JSON.stringify({event:'infoDelivery',info:{currentTime:t,playerState:s}}),'*');
addEventListener('message',e=>{const m=JSON.parse(e.data);
  if(m.event==='listening') say(start,1);
  if(m.func==='seekTo') say(m.args[0],1);
  if(m.func==='pauseVideo') say(start,2);});
</script>"""


@pytest.fixture()
def page(site, browser):  # noqa: F811
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(site["dir"]), **k)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    ctx.route("https://www.youtube-nocookie.com/**",
              lambda r: r.fulfill(body=FAKE_PLAYER, content_type="text/html"))
    pg = ctx.new_page()
    pg.base = f"http://127.0.0.1:{srv.server_address[1]}/"
    yield pg
    ctx.close()
    srv.shutdown()


def test_nothing_is_requested_from_youtube_before_play(page):
    seen = []
    page.on("request", lambda r: seen.append(r.url))
    page.goto(page.base + "#t=70")
    page.wait_for_timeout(300)
    assert not [u for u in seen if "youtube" in u]
    assert page.evaluate("document.querySelectorAll('iframe').length") == 0


def test_time_link_lands_on_its_segment_and_play_starts_there(page):
    page.goto(page.base + "#t=65")
    assert "第二段" in page.inner_text("#segment-title")
    page.evaluate("document.querySelector('.note-panel.active a.shot').click()")
    page.wait_for_timeout(900)
    assert page.evaluate("[Math.round(player.time)>=70, player.paused]") == [True, False]
    assert "再見" in page.inner_text("#caption")
    page.evaluate("[...document.querySelectorAll('a.ts')].find(a=>a.dataset.t==='5').click()")
    page.wait_for_timeout(500)
    assert 5 <= page.evaluate("player.time") < 8
    assert "你好" in page.inner_text("#caption")


def test_time_code_pressed_while_the_file_is_loading_wins(page):
    page.goto(page.base)
    page.evaluate("""online[segments[0].media_file]={kind:'file',url:'https://example.org/never.mp4'};
        const press=t=>[...document.querySelectorAll('a.ts')].find(a=>a.dataset.t===t).click(); press('5'); press('65');
        q('#player').dispatchEvent(new Event('loadedmetadata'))""")
    assert page.evaluate("[q('#player').currentTime, player.time]") == [65, 65]


def test_phone_top_bars_stay_under_a_fifth_and_buttons_are_large(page):
    page.goto(page.base + "#t=65")
    page.wait_for_timeout(200)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert page.evaluate("document.querySelector('#summary-pane').getBoundingClientRect().top") <= 844 / 5
    small = page.evaluate("""[...document.querySelectorAll('button,.control-button,.ph-btn')]
        .filter(e=>e.offsetParent && e.getBoundingClientRect().width)
        .map(e=>[e.id||e.className, e.getBoundingClientRect().height]).filter(x=>x[1]<40)""")
    assert small == []


def test_overview_hides_the_empty_transcript_pane(page):
    page.goto(page.base)
    page.tap(".home-card.is-overview")
    assert not page.is_visible("#replay-pane") and page.is_visible("#summary-pane")


# ---- helpers ----
@pytest.mark.parametrize("url,kind", [
    (YT, "youtube"), ("https://youtu.be/1Eu3AciqStw", "youtube"), ("https://example.org/a.mp4", "file")])
def test_online_sources(url, kind):
    assert online_media.parse_online(url)["kind"] == kind


@pytest.mark.parametrize("url", ["http://example.org/a.mp4", "javascript:alert(1)", "https://example.org/a.html",
                                 "https://user:pw@example.org/a.mp4", "https://youtube.com.evil.org/watch?v=1Eu3AciqStw"])
def test_online_sources_refused(url):
    with pytest.raises(online_media.SourceError):
        online_media.parse_online(url)


def test_cues_cut_at_sentences_and_keep_every_word():
    text = "First sentence here. Second one, which is a bit longer, ends here."
    words = [{"word": w + " ", "start": i * .5, "end": i * .5 + .4} for i, w in enumerate(text.split())]
    cues = captions.build_cues([{"start": 0, "end": 6, "text": text, "words": words}])
    assert " ".join(c["text"] for c in cues) == text
    assert cues[0]["text"].endswith("here.") and all(a["end"] <= b["start"] + .01 for a, b in zip(cues, cues[1:]))


def _cues(tmp_path, zh, fixes=None):
    (tmp_path / "cues.json").write_text(json.dumps([{"id": 1, "start": 0, "end": 1, "text": "super spinners"}]), encoding="utf-8")
    (tmp_path / "cues_zh.json").write_text(json.dumps(zh), encoding="utf-8")
    if fixes is not None:
        (tmp_path / "cue_fixes.json").write_text(json.dumps(fixes), encoding="utf-8")
    return _run("captions.py", "merge", tmp_path, ok=False)


def test_merge_applies_a_reviewed_fix(tmp_path):
    fix = [{"id": 1, "from": "super spinners", "to": "supraspinatus", "why": "context"}]
    assert _cues(tmp_path, {"1": "棘上肌"}, fix).returncode == 0
    assert json.loads((tmp_path / "captions.json").read_text(encoding="utf-8"))[0]["text"] == "supraspinatus"


@pytest.mark.parametrize("zh,fixes", [({}, None), ({"1": " "}, None), ({"1": "a", "2": "b"}, None),
                                      ({"1": "a"}, [{"id": 1, "from": "not there", "to": "x", "why": "y"}]),
                                      ({}, [{"id": 1, "drop": True}]), ({"1": "a"}, [{"id": 9, "drop": True, "why": "y"}])])
def test_merge_refuses_gaps_and_wrong_fixes(tmp_path, zh, fixes):
    assert _cues(tmp_path, zh, fixes).returncode == 2
    assert not (tmp_path / "captions.json").exists()


def test_merge_drops_a_line_nobody_said():
    cues = [{"id": 1, "start": 0, "end": 1, "text": "tendon"}, {"id": 2, "start": 9, "end": 10, "text": "We'll be right back."}]
    out, problems = captions.merge_cues(cues, {"1": "肌腱"}, [{"id": 2, "drop": True, "why": "closing music"}])
    assert problems == [] and [c["id"] for c in out] == [1]


def test_frame_filter_masks_before_it_crops():
    f = grab_frames.frame_filter({"mask": [[1, 2, 3, 4]], "crop": [0, 0, 100, 50]}, 1280)
    assert f.index("drawbox=x=1:y=2:w=3:h=4") < f.index("crop=100:50:0:0")
    assert grab_frames.seconds("01:02:03") == 3723


def test_ocr_stage_runs_without_a_config_file(tmp_path):
    # a fresh clone has no config.yaml; only a file the caller names must exist
    assert "slides_dedup.json" in _run("ocr_surya.py", tmp_path, ok=False).stderr
    assert "config file not found" in _run("ocr_surya.py", tmp_path, "--config", tmp_path / "no.yaml", ok=False).stderr
