"""Record the ~40 s vertical short that shows how the showcase works.

Drives the public showcase in a fresh, headless Edge profile (nothing is signed
in, so no account or notification can appear), records the real page with the
CDP screencast, and composes 1080x1920 with captions in a band above the screen
so they never cover it. Needs Playwright, Pillow, Microsoft Edge and ffmpeg.

    python tools/record_short.py --out short.mp4 --frames-dir shots
"""
from __future__ import annotations

import argparse
import base64
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

for stream in (sys.stdout, sys.stderr):  # piped on Windows: cp1252/cp950 cannot print Chinese
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

SITE = "https://lecture.drpwchen.com/"
TALK = SITE + "shoulder-quick/"
CLIP = ("https://pmc-oa-opendata.s3.amazonaws.com/PMC8553233.1/"
        "cureus-0013-00000018354-i01.mp4")

WIDTH, HEIGHT, BAND = 1080, 1920, 360
SCREEN = (WIDTH, HEIGHT - BAND)
SCALE = 2.5
VIEWPORT = {"width": int(SCREEN[0] / SCALE), "height": int(SCREEN[1] / SCALE)}
FPS = 30
MIN_SECONDS, MAX_SECONDS = 30.0, 60.0
MAX_BYTES = 15 * 1000 * 1000

CAPTIONS = {
    "search": ("想回頭看影片裡的某一段？", "只能一直拖進度條慢慢找"),
    "notes": ("影片整理成分段中文筆記", "附時間碼和截圖，方便回頭找"),
    "jump": ("點一條筆記", "影片就跳到那一秒"),
    "again": ("想看哪一段，就點哪一條", "筆記由 AI 整理，當討論用"),
}

# Attribution as the showcase page states it (CC BY). Only this clip is shown.
CREDIT = ("A Stepwise Guide to Performing Shoulder Ultrasound, Video 1<br>"
          "Selame 等，Cureus 2021;13(9):e18354 · CC BY<br>"
          "畫面經縮放，中文字幕與筆記為本工具加上<br>"
          "講者與原機構未參與製作，也未背書")


BASE_CSS = ("*{box-sizing:border-box}html,body{margin:0;padding:0}"
            "body{font-family:'Microsoft JhengHei','Noto Sans TC',sans-serif;"
            "display:flex;flex-direction:column;justify-content:center;"
            "align-items:center;text-align:center;overflow:hidden}")


def caption_html(line1: str, line2: str) -> str:
    return (f"<meta charset=utf-8><style>{BASE_CSS}body{{width:{WIDTH}px;height:{BAND}px;"
            "background:#1F3864;color:#fff}p{margin:10px 0;line-height:1.3;"
            "font-weight:700;white-space:nowrap}.a{font-size:72px}"
            ".b{font-size:60px;color:#BFD7FF}</style>"
            f"<p class=a>{line1}</p><p class=b>{line2}</p>")


def end_html() -> str:
    return (f"<meta charset=utf-8><style>{BASE_CSS}body{{width:{WIDTH}px;height:{HEIGHT}px;"
            "background:#1F3864;color:#fff;padding:0 70px}h1{font-size:76px;line-height:1.4;"
            "margin:0 0 60px}.u{font-size:70px;font-weight:700;background:#fff;color:#1F3864;"
            "padding:30px 40px;margin:0}.s{font-size:46px;color:#BFD7FF;margin:60px 0 190px}"
            ".c{font-size:30px;line-height:1.6;margin:18px 0;color:#D6E0F5}</style>"
            "<h1>影片變成<br>查得到的中文筆記</h1><p class=u>lecture.drpwchen.com</p>"
            "<p class=s>網站上可以直接點點看<br>筆記由 AI 整理，當討論用</p>"
            f"<p class=c>示範影片與授權</p><p class=c>{CREDIT}</p>")


# A fingertip dot where the script is about to tap, so a viewer sees the cause.
TAP_DOT = """([x, y]) => {
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;left:' + (x - 24) + 'px;top:' + (y - 24) + 'px;width:48px;'
    + 'height:48px;border-radius:50%;background:rgba(255,140,0,.55);border:3px solid #ff7a00;'
    + 'z-index:2147483647;pointer-events:none';
  document.body.appendChild(d);
  setTimeout(() => d.remove(), 900);
}"""


# The same fingertip, held on the timeline while it is being dragged.
FINGER = """(at) => {
  let d = document.getElementById('finger');
  if (!at) { if (d) d.remove(); return; }
  if (!d) {
    d = document.body.appendChild(document.createElement('div'));
    d.id = 'finger';
    d.style.cssText = 'position:fixed;width:40px;height:40px;border-radius:50%;'
      + 'background:rgba(255,140,0,.55);border:3px solid #ff7a00;pointer-events:none';
  }
  d.style.left = (at[0] - 20) + 'px';
  d.style.top = (at[1] - 20) + 'px';
}"""


class Recorder:
    """Collects screencast frames for one scene, with their real timestamps."""

    def __init__(self, page, workdir: Path):
        self.page = page
        self.workdir = workdir
        self.cdp = page.context.new_cdp_session(page)
        self.cdp.on("Page.screencastFrame", self._frame)
        self.frames: list[tuple[float, bytes]] = []
        self.scenes: list[tuple[str, list[tuple[Path, float]]]] = []

    def _frame(self, event):
        self.frames.append((event["metadata"]["timestamp"],
                            base64.b64decode(event["data"])))
        self.cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    def start(self):
        self.frames = []
        self.cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": 92, "maxWidth": SCREEN[0],
            "maxHeight": SCREEN[1], "everyNthFrame": 1})

    def stop(self, name: str):
        # The screencast only sends a frame on change, so close the scene with
        # one more shot to keep a still ending as long as it really lasted.
        shot = self.cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 92})
        end = self.page.evaluate("Date.now() / 1000")
        self.cdp.send("Page.stopScreencast")
        frames = self.frames + [(end, base64.b64decode(shot["data"]))]
        timed = []
        for i, (stamp, data) in enumerate(frames):
            path = self.workdir / f"{name}-{i:05d}.jpg"
            path.write_bytes(data)
            after = frames[i + 1][0] if i + 1 < len(frames) else stamp + 1 / FPS
            timed.append((path, max(after - stamp, 0.001)))
        self.scenes.append((name, timed))

    def wait(self, seconds: float):
        self.page.wait_for_timeout(seconds * 1000)

    def tap(self, locator):
        box = locator.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        self.page.evaluate(TAP_DOT, [x, y])
        self.wait(0.6)
        locator.tap()


def centre_note(page, stamp: str):
    """Smooth-scroll the timestamp link into the middle of the notes."""
    link = page.locator("a.ts:visible", has_text=stamp).first
    link.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'smooth'})")
    page.wait_for_timeout(900)
    return link


def scene_search(rec: Recorder):
    """The problem: the bare clip in a plain player, dragging the timeline."""
    page = rec.page
    page.set_content(
        "<style>html,body{margin:0;background:#000;height:100%}body{display:flex;"
        "align-items:center}video{width:100%;aspect-ratio:16/9}</style>"
        f"<video controls muted autoplay playsinline src='{CLIP}'></video>")
    wait_until(page, "() => document.querySelector('video').readyState >= 3")
    video = page.locator("video")
    video.evaluate("v => { v.currentTime = 110; }")
    rec.wait(1.5)
    box = video.bounding_box()
    bar_y = box["y"] + box["height"] - 10  # Edge's native timeline
    at = 110 / video.evaluate("v => v.duration")
    rec.start()
    rec.wait(0.8)
    for target in (0.62, 0.15, 0.8):
        # A real drag on the player's own timeline, not a scripted seek.
        page.mouse.move(box["width"] * at, bar_y)
        page.mouse.down()
        page.evaluate(FINGER, [box["width"] * at, bar_y])
        for step in range(1, 9):
            x = box["width"] * (at + (target - at) * step / 8)
            page.mouse.move(x, bar_y)
            page.evaluate(FINGER, [x, bar_y])
            rec.wait(0.08)
        page.mouse.up()
        page.evaluate(FINGER, None)
        rec.wait(1.3)
        reached = video.evaluate("v => v.currentTime / v.duration")
        if abs(reached - target) > 0.08:
            raise RuntimeError(f"drag to {target} left the player at {reached:.2f}")
        at = reached
    rec.stop("search")


def scene_notes(rec: Recorder):
    """The talk's home page, scrolled slowly past the sections."""
    page = rec.page
    page.goto(TALK)
    page.get_by_role("button", name="從第 1 段開始看").wait_for()
    rec.wait(1.5)
    rec.start()
    rec.wait(2.0)
    card = page.locator("button.home-card:visible:not(.is-overview)").first
    card.evaluate("e => e.scrollIntoView({block: 'start', behavior: 'smooth'})")
    rec.wait(3.0)
    last = page.locator("button.home-card:visible").nth(3)
    last.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'smooth'})")
    rec.wait(2.5)
    rec.stop("notes")


def scene_jump(rec: Recorder):
    """Tap timestamps in the real notes and let the video play from there."""
    page = rec.page
    page.goto(TALK)
    page.get_by_role("button", name="從第 1 段開始看").tap()
    wait_until(page, "() => document.querySelector('#player').currentTime > 0.5")
    page.locator("button.seg-next:visible").first.evaluate("e => e.click()")
    page.locator("a.ts:visible", has_text="01:48").first.wait_for()
    rec.wait(1.0)
    link = centre_note(page, "01:48")
    rec.wait(0.5)
    rec.start()
    rec.wait(1.5)
    tap_note(rec, link, 108, 6.5)
    rec.stop("jump")

    rec.start()
    rec.wait(0.3)
    link = centre_note(page, "01:22")  # back to the hands: an obvious change of picture
    rec.wait(0.7)
    tap_note(rec, link, 82, 5.5)
    rec.stop("again")


def wait_until(page, predicate: str, seconds: float = 30.0):
    """Poll a JS function; the site's CSP forbids wait_for_function's eval."""
    for _ in range(int(seconds * 10)):
        if page.evaluate(predicate):
            return
        page.wait_for_timeout(100)
    raise RuntimeError(f"timed out waiting for: {predicate}")


# A tap only reads as a jump when the player was well away from the note before it.
NEAR, FAR = 8, 15


def check_jump(before: float, after: float, second: int):
    if abs(before - second) < FAR:
        raise RuntimeError(f"player was already at {before:.0f}s, a tap on {second}s shows nothing")
    if not second <= after <= second + NEAR:
        raise RuntimeError(f"player did not jump to {second}s: at {after:.0f}s")


def tap_note(rec: "Recorder", link, second: int, watch: float):
    """Tap one timestamp, watch it play, and insist the jump could be seen."""
    now = "() => document.querySelector('#player').currentTime"
    before = rec.page.evaluate(now)
    rec.tap(link)
    rec.wait(1.0)
    check_jump(before, rec.page.evaluate(now), second)
    rec.wait(watch - 1.0)
    if rec.page.evaluate("() => document.querySelector('#player').paused"):
        raise RuntimeError(f"player is paused after the tap on {second}s")


def ffmpeg(*args: str):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


# Screencast frames are full-range JPEG; phones expect limited range.
LIMITED = "scale=out_range=tv,format=yuv420p"
ENCODE = ["-r", str(FPS), "-c:v", "libx264", "-preset", "slow", "-crf", "23",
          "-pix_fmt", "yuv420p", "-profile:v", "high", "-an"]


def compose(scenes, stills: Path, workdir: Path, out: Path):
    parts = []
    for name, timed in scenes:
        listing = workdir / f"{name}.txt"
        lines = [f"file '{path.name}'\nduration {length:.4f}" for path, length in timed]
        lines.append(f"file '{timed[-1][0].name}'")
        listing.write_text("\n".join(lines), encoding="utf-8")
        total = sum(length for _, length in timed)
        part = workdir / f"{name}.mp4"
        ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing),
               "-i", str(stills / f"{name}.png"), "-filter_complex",
               f"[0:v]fps={FPS},scale={SCREEN[0]}:{SCREEN[1]},"
               f"pad={WIDTH}:{HEIGHT}:0:{BAND}[s];[s][1:v]overlay=0:0,{LIMITED}",
               "-t", f"{total:.3f}", *ENCODE, str(part))
        parts.append(part)
    end = workdir / "end.mp4"
    ffmpeg("-loop", "1", "-i", str(stills / "end.png"), "-t", "6", "-vf", LIMITED,
           *ENCODE, str(end))
    parts.append(end)
    listing = workdir / "all.txt"
    listing.write_text("\n".join(f"file '{p.name}'" for p in parts), encoding="utf-8")
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
           "-movflags", "+faststart", str(out))


def duration_of(path: Path) -> float:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], check=True, capture_output=True, encoding="utf-8")
    return float(done.stdout)


def check_limits(seconds: float, size: int):
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise RuntimeError(f"length {seconds:.1f}s outside {MIN_SECONDS}-{MAX_SECONDS}s")
    if size > MAX_BYTES:
        raise RuntimeError(f"file is {size} bytes, limit {MAX_BYTES}")


def spot_check(video: Path, folder: Path, every: float = 4.0):
    folder.mkdir(parents=True, exist_ok=True)
    seconds = duration_of(video)
    stamps = [i * every for i in range(int(seconds // every) + 1)] + [seconds - 0.2]
    for stamp in stamps:
        ffmpeg("-ss", f"{stamp:.2f}", "-i", str(video), "-frames:v", "1",
               str(folder / f"t{stamp:05.1f}.png"))


def record(out: Path, frames_dir: Path | None):
    from playwright.sync_api import sync_playwright

    workdir = Path(tempfile.mkdtemp(prefix="short-"))
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", args=[
                f"--force-device-scale-factor={SCALE}",
                "--autoplay-policy=no-user-gesture-required"])
            context = browser.new_context(
                viewport=VIEWPORT, device_scale_factor=SCALE, is_mobile=True,
                has_touch=True, color_scheme="light", locale="zh-TW")
            rec = Recorder(context.new_page(), workdir)
            scene_search(rec)
            scene_notes(rec)
            scene_jump(rec)

            still = browser.new_page()
            for name, lines in CAPTIONS.items():
                still.set_viewport_size({"width": WIDTH, "height": BAND})
                still.set_content(caption_html(*lines))
                assert_fits(still)
                still.screenshot(path=str(workdir / f"{name}.png"), scale="css")
            still.set_viewport_size({"width": WIDTH, "height": HEIGHT})
            still.set_content(end_html())
            assert_fits(still)
            still.screenshot(path=str(workdir / "end.png"), scale="css")
            browser.close()

        out.parent.mkdir(parents=True, exist_ok=True)
        compose(rec.scenes, workdir, workdir, out)
        seconds = duration_of(out)
        check_limits(seconds, out.stat().st_size)
        if frames_dir:
            spot_check(out, frames_dir)
        print(f"{out}  {seconds:.1f}s  {out.stat().st_size} bytes")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def assert_fits(page):
    """No caption or card may run past the frame."""
    over = page.evaluate(
        "([w, h]) => [...document.querySelectorAll('body *')].filter(e => {"
        " const r = e.getBoundingClientRect();"
        " return r.width && (r.left < 0 || r.top < 0 || r.right > w || r.bottom > h);"
        " }).map(e => e.textContent.slice(0, 30))",
        [page.viewport_size["width"], page.viewport_size["height"]])
    if over:
        raise RuntimeError(f"text outside the frame: {over}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--frames-dir", type=Path, help="also save a still every 4 s")
    args = parser.parse_args()
    record(args.out.resolve(), args.frames_dir)


if __name__ == "__main__":
    main()
