"""Render the vertical short for the AI course: pile of recordings -> searchable notes -> the course.

Every frame is drawn for its exact time (tools/short/stage.html), so a busy computer or a slow
network cannot make the result stutter. The notes, search and jumps are the real showcase page,
built from this repo and driven in a signed-out headless Edge with a local copy of the clip.
The course facts come from showcase/showcase.json, the teacher's name from the timing file. The
voice track, its timing file and the music are inputs and are not part of this repo.

    python tools/render_short.py --clip clip.mp4 --cues cues.json --voice voice.wav \\
        --music bed.wav --out short.mp4
    python tools/render_short.py --measure short.mp4 --cues cues.json

cues.json: {"total": seconds, "teacher": name as the course page writes it, "beats": [{"c":
[caption lines], "s": shown from, "a": voice from, "z": voice to, "e": shown until}, ...thirteen
beats]}. Needs Playwright, numpy, Microsoft Edge and ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

for stream in (sys.stdout, sys.stderr):  # piped on Windows: cp1252/cp950 cannot print Chinese
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
STAGE = REPO / "tools" / "short" / "stage.html"
SITE_DIR = REPO / "showcase" / "site" / "shoulder-quick"
CLIP_URL = ("https://pmc-oa-opendata.s3.amazonaws.com/PMC8553233.1/"
            "cureus-0013-00000018354-i01.mp4")

WIDTH, HEIGHT, SCALE, FPS = 1080, 1920, 2.5, 30
MIN_SECONDS, MAX_SECONDS = 30.0, 50.0
MAX_BYTES = 15 * 1000 * 1000
MAX_CHARS_PER_SECOND = 5.5
MAX_STILL_SECONDS = 2.0
BEATS = 13
ASK_TALK = "shoulder-quick"  # its clip is the one this short shows and credits

FOOT = "開放授權教學影片示範 · 筆記由 AI 整理，要自己核對"
# Attribution as the showcase page states it (CC BY). Only this clip is shown.
CREDIT = ("示範影片：A Stepwise Guide to Performing Shoulder<br>Ultrasound, Video 1 · Selame 等 · CC BY<br>"
          "Cureus 2021;13(9):e18354<br>畫面經縮放，中文字幕與筆記為本工具加上<br>"
          "講者與原機構未參與製作，也未背書<br>筆記由 AI 整理，要自己核對 · 開頭的檔案為示意")


def course_facts(conf: dict, teacher: str) -> dict:
    """The course as showcase.json has it, split into the pieces the cards show."""
    c = conf["course"]
    m = re.fullmatch(r"(\d{4}) 年 (\d+) 月 (\d+) 日（(.)）(\d\d:\d\d–\d\d:\d\d)", c["when"])
    if not m:
        raise ValueError(f"course.when is not a date and hours: {c['when']}")
    year, month, day, weekday, hours = m.groups()
    address, host = c["where"].split("，")
    host = host.replace("主辦", "")
    return {"name": c["title"].split("：")[-1], "host": host,
            "teacher": teacher,
            "date": f"{year}/{month}/{day}（{weekday}）", "hours": hours,
            "place": host, "address": address,
            "short": f"{year}/{month}/{day}（{weekday}）{hours} 台北",
            "url": re.sub(r"^https?://(www\.)?", "", c["url"])}


def load_cues(path: Path) -> dict:
    cues = json.loads(path.read_text(encoding="utf-8"))
    beats = [{"lines": b["c"], **{k: float(b[k]) for k in "saze"}} for b in cues["beats"]]
    if len(beats) != BEATS:
        raise ValueError(f"{len(beats)} beats, the stage has scenes for {BEATS}")
    for one, two in zip(beats, beats[1:]):
        if two["s"] < one["s"] or abs(one["e"] - two["s"]) > 1 / FPS:
            raise ValueError(f"captions overlap or leave a gap at {two['s']:.2f}s")
    if not cues.get("teacher"):
        raise ValueError("the timing file does not name the teacher")
    return {"total": float(cues["total"]), "teacher": cues["teacher"], "beats": beats}


def reading_speed(beat: dict) -> float:
    """Characters a viewer must read per second (punctuation is not read)."""
    text = re.sub(r"[^\w]", "", "".join(beat["lines"]))
    return len(text) / (beat["e"] - beat["s"])


def check_limits(seconds: float, size: int, beats: list[dict]):
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise RuntimeError(f"length {seconds:.1f}s outside {MIN_SECONDS}-{MAX_SECONDS}s")
    if size > MAX_BYTES:
        raise RuntimeError(f"file is {size} bytes, limit {MAX_BYTES}")
    for beat in beats:
        if reading_speed(beat) > MAX_CHARS_PER_SECOND:
            raise RuntimeError(f"{reading_speed(beat):.1f} characters a second: {beat['lines']}")


def longest_still(changed: list[bool]) -> int:
    """Longest run of frames that look the same as the one before."""
    best = run = 0
    for moved in changed:
        run = 0 if moved else run + 1
        best = max(best, run)
    return best


# What counts as movement. The diagonal lines drifting behind the drawn cards must not: they would
# hide a card that stopped. On the real page only the page (or the playing clip) is looked at.
WHOLE, PAGE, CLIP = (0.0, 1.0), (0.24, 0.95), (0.24, 0.54)  # top and bottom, as shares of the height
LOOK = {"notes": (PAGE, 3), "jump": (CLIP, 3), "search": (PAGE, 3)}
CARDS = (WHOLE, 24)


def changed_frames(video: Path, area=WHOLE, level: int = 24) -> list[bool]:
    """For each frame after the first: does a visible part of the area differ from the last frame?"""
    import numpy as np

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-vf", "scale=270:480,format=gray",
         "-f", "rawvideo", "-"], check=True, stdout=subprocess.PIPE).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 480, 270).astype(np.int16)
    frames = frames[:, round(area[0] * 480):round(area[1] * 480)]
    return [bool((abs(b - a) > level).sum() >= 30) for a, b in zip(frames, frames[1:])]


def measure(video: Path, scenes: dict[str, tuple[float, float]]) -> float:
    """Print repeated frames and the longest still per scene; return the worst still in seconds."""
    seen = {look: changed_frames(video, *look) for look in {LOOK.get(n, CARDS) for n in scenes}}
    worst = 0.0
    for name, (start, stop) in scenes.items():
        part = seen[LOOK.get(name, CARDS)][max(0, round(start * FPS) - 1):round(stop * FPS) - 1]
        still = longest_still(part) / FPS
        worst = max(worst, still)
        print(f"{name:<10} {start:5.1f}-{stop:5.1f}s  new pictures {sum(part)}/{len(part)}"
              f"  repeated {100 * (1 - sum(part) / len(part)):4.1f}%  longest still {still:.2f}s")
    return worst


def scenes_of(cues: dict) -> dict[str, tuple[float, float]]:
    s = [b["s"] for b in cues["beats"]]
    return {"pile": (0, s[2]), "notes": (s[2], s[3]), "jump": (s[3], s[4]), "search": (s[4], s[5]),
            "library": (s[5], s[6]), "ask": (s[6], s[9]), "course": (s[9], s[11]),
            "sign-up": (s[11], s[12]), "demo site": (s[12], cues["total"])}


def talk_html() -> str:
    """The showcase page as built, except that the clip comes from this computer."""
    html = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    html, dropped = re.subn(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", html)
    if dropped != 1 or CLIP_URL not in html:
        raise RuntimeError("the showcase page changed: no policy line or no clip address")
    return html.replace(CLIP_URL, "/clip.mp4")


def serve(clip: Path) -> ThreadingHTTPServer:
    pages = {"/stage": STAGE.read_bytes(), "/talk": talk_html().encode("utf-8")}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/clip.mp4":
                return self.send_clip()
            media = SITE_DIR / "media" / Path(path).name
            if path in pages:
                body, kind = pages[path], "text/html; charset=utf-8"
            elif path.startswith("/media/") and media.is_file():
                body = media.read_bytes()
                kind = "image/svg+xml" if media.suffix == ".svg" else "image/jpeg"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_clip(self):
            size = clip.stat().st_size
            m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "bytes=0-"))
            first = int(m[1])
            last = min(int(m[2]) if m[2] else size - 1, first + 4_000_000, size - 1)
            self.send_response(206)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            self.send_header("Content-Length", str(last - first + 1))
            self.end_headers()
            with clip.open("rb") as fh:
                fh.seek(first)
                try:
                    self.wfile.write(fh.read(last - first + 1))
                except ConnectionError:
                    pass  # the browser gave up on this range after a seek

    class Server(ThreadingHTTPServer):
        request_queue_size = 128  # the default 5 turns browsers away when several start at once

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def open_stage(playwright, port: int, config: dict):
    page = playwright.chromium.launch(channel="msedge").new_context(
        viewport={"width": int(WIDTH / SCALE), "height": int(HEIGHT / SCALE)},
        device_scale_factor=SCALE, color_scheme="light", locale="zh-TW").new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.goto(f"http://127.0.0.1:{port}/stage")
    page.evaluate("cfg => setup(cfg)", config)
    return page, problems


def draw(page, t: float, tries: int = 3):
    """Draw one moment. A page that got stuck is loaded again; a wrong picture is never kept."""
    for left in reversed(range(tries)):
        stuck = page.evaluate(
            "t => Promise.race([seek(t).then(() => '', e => String(e)),"
            " new Promise(r => setTimeout(() => r('no answer in 12 s'), 12000))])", t)
        if not stuck:
            return
        print(f"frame at {t:.2f}s: {stuck}, {left} tries left", file=sys.stderr, flush=True)
        page.evaluate("warm()")
    raise RuntimeError(f"could not draw {t:.2f}s: {stuck}")


def shoot(port: int, config: dict, numbers: list[int], folder: str) -> int:
    """One worker: draw and photograph these frames."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        page, problems = open_stage(p, port, config)
        for n in numbers:
            draw(page, n / FPS)
            page.screenshot(path=f"{folder}/{n:05d}.jpg", type="jpeg", quality=95, timeout=90_000)
        # not browser.close(): Edge can take half a minute to tidy up, leaving does it for us
    if problems:
        raise RuntimeError(f"error on the page: {problems[0]}")
    return len(numbers)


def config_for(cues: dict, port: int) -> dict:
    """Stage settings, with the places to tap measured on the page itself."""
    from playwright.sync_api import sync_playwright

    conf = json.loads((REPO / "showcase" / "showcase.json").read_text(encoding="utf-8"))
    config = {**cues, "course": course_facts(conf, cues["teacher"]), "foot": FOOT, "credit": CREDIT,
              "ask": next(a for a in conf["asks"] if a["talk"] == ASK_TALK),
              "site": conf["site_url"].split("//")[1].rstrip("/"), "tapPoints": {}}
    with sync_playwright() as p:
        page, _ = open_stage(p, port, config)
        for name, tap in (("jump", "tap1"), ("search", "tap2")):
            page.evaluate("async k => { await seek(state()[k] - 0.05); }", tap)
            config["tapPoints"][name] = page.evaluate("target")
            if not config["tapPoints"][name]:
                raise RuntimeError(f"nothing to tap in the {name} scene")
            page.evaluate("async k => { await seek(state()[k] + 0.3); }", tap)
            landed = page.evaluate("[CLIP, W.document.querySelector('#player').currentTime]")
            if abs(landed[0] - landed[1]) > 1 / FPS:
                raise RuntimeError(f"the clip is at {landed[1]:.2f}s, not {landed[0]:.2f}s")
    return config


# Screenshots are full-range JPEG; phones expect limited range.
VIDEO = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264",
         "-preset", "medium", "-crf", "20", "-maxrate", "3000k", "-bufsize", "6000k",
         "-profile:v", "high", "-colorspace", "bt709",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def mix_filter(total: float) -> str:
    """Music under the voice: it dips while someone speaks and fades out at the end."""
    return (f"[1:a]aformat=channel_layouts=stereo,apad,atrim=0:{total:.3f},asplit[v][key];"
            f"[2:a]aloop=-1:2147483647,atrim=0:{total:.3f},volume=-9dB,"
            f"afade=t=out:st={total - 1.6:.3f}:d=1.6[m];"
            "[m][key]sidechaincompress=threshold=0.03:ratio=6:attack=25:release=350[d];"
            "[v][d]amix=inputs=2:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=9,aresample=48000[a]")


def render(args) -> None:
    cues = load_cues(args.cues)
    total = cues["total"]
    count = round(total * FPS)
    check_limits(total, 0, cues["beats"])
    server = serve(args.clip.resolve())
    port = server.server_address[1]
    workdir = Path(tempfile.mkdtemp(prefix="short-"))
    try:
        config = config_for(cues, port)
        if args.stills:
            args.stills.mkdir(parents=True, exist_ok=True)
            if args.at:
                wanted = [round(float(t) * FPS) for t in args.at.split(",")]
            else:
                wanted = list(range(0, count, max(1, count // 23)))
            chunks, folder = [wanted[i::3] for i in range(3)], args.stills
        else:
            size = -(-count // args.workers)
            chunks = [list(range(i, min(count, i + size))) for i in range(0, count, size)]
            folder = workdir
        with ProcessPoolExecutor(len(chunks)) as pool:
            jobs = [pool.submit(shoot, port, config, sorted(c), str(folder)) for c in chunks if c]
            print("frames", sum(j.result() for j in jobs))
        if args.stills:
            return
        args.out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(workdir / "%05d.jpg"),
             "-i", str(args.voice), "-i", str(args.music), "-filter_complex", mix_filter(total),
             "-map", "0:v", "-map", "[a]", *VIDEO, "-c:a", "aac", "-b:a", "160k",
             "-t", f"{total:.3f}", "-movflags", "+faststart", str(args.out)], check=True)
    finally:
        server.shutdown()
        shutil.rmtree(workdir, ignore_errors=True)
    check_limits(total, args.out.stat().st_size, cues["beats"])
    still = measure(args.out, scenes_of(cues))
    if still > MAX_STILL_SECONDS:
        raise RuntimeError(f"the picture stands still for {still:.1f}s")
    print(f"{args.out}  {total:.1f}s  {args.out.stat().st_size} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cues", type=Path, required=True)
    parser.add_argument("--measure", type=Path, metavar="VIDEO", help="only measure a finished file")
    parser.add_argument("--clip", type=Path, help="the clip, 30 frames a second, on this computer")
    parser.add_argument("--voice", type=Path)
    parser.add_argument("--music", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--stills", type=Path, help="save a few frames here instead of a video")
    parser.add_argument("--at", help="with --stills: the seconds to draw, separated by commas")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    if args.measure:
        measure(args.measure, scenes_of(load_cues(args.cues)))
        return
    needed = ["clip"] if args.stills else ["clip", "voice", "music", "out"]
    missing = [n for n in needed if not getattr(args, n)]
    if missing:
        parser.error("missing --" + ", --".join(missing))
    render(args)


if __name__ == "__main__":
    main()
