#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild showcase/site/ — the example pages — with the tool in this repository.

    python tools/build_showcase.py --work DIR --videos DIR [--only shoulder] [--og]

DIR/<talk>/ (--work) holds what the first stages wrote for a talk: transcript.json and
cues.json (captions.py prepare). --videos holds the downloaded recordings; they are read
for still frames and never copied into the site. Everything a person or an LLM wrote is in
showcase/src/<talk>/: plan.json, L3/, cues_zh.json, cue_fixes.json, frames.json, source.json.
The front page is showcase/landing.html filled from showcase.json and the talks' own notes and
captions, so nothing on it can drift from the pages it links to. Files are overwritten, never
deleted: the run lists whatever in site/ no page refers to any more, for a person to remove. --og redraws the link-preview
pictures (needs playwright); without it the committed ones in showcase/og/ are used.
"""
from __future__ import annotations

import argparse
import filecmp
import html
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

if hasattr(sys.stdout, "reconfigure"):      # piped on Windows: cp1252/cp950 cannot print Chinese paths
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
SHOW = os.path.join(ROOT, "showcase")
SITE = os.path.join(SHOW, "site")


def run(script, *args):
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if p.returncode:
        raise SystemExit(f"{script} failed ({p.returncode})\n{p.stdout[-3000:]}\n{p.stderr[-3000:]}")
    return p.stdout


def build_talk(t, a, conf):
    src, work = os.path.join(SHOW, "src", t["dir"]), os.path.join(a.work, t["dir"])
    video = os.path.join(a.videos, t["video"])
    for need in (os.path.join(work, "transcript.json"), os.path.join(work, "cues.json"), video):
        if not os.path.isfile(need):
            raise SystemExit(f"missing: {need}")
    done = os.path.join(work, "figures", "figures.json")
    same = os.path.isfile(done) and filecmp.cmp(os.path.join(src, "frames.json"),
                                                os.path.join(work, "frames.json"), shallow=False)
    for f in ("cues_zh.json", "cue_fixes.json", "frames.json", "source.json"):
        shutil.copyfile(os.path.join(src, f), os.path.join(work, f))
    run("captions.py", "merge", work)
    if not same or a.fresh:      # the frames only change when their list does
        run("grab_frames.py", work, "--video", video)
    run("build_single_talk_web.py", work, "--plan", os.path.join(src, "plan.json"),
        "--video", video, "--name", t["name"], "--force")
    for f in os.listdir(os.path.join(src, "L3")):
        shutil.copyfile(os.path.join(src, "L3", f), os.path.join(work, "L3", f))
    out = run("export_web.py", work, "--name", t["name"], "--publish", os.path.join(SITE, t["dir"]),
              "--site-url", conf["site_url"] + t["dir"] + "/", "--description", t["description"],
              "--og-image", os.path.join(SHOW, "og", t["dir"] + ".jpg"),
              "--parent-link", "../", "成果展示")
    return f"{t['dir']}: {out.strip().splitlines()[-1]}"


def esc(s):
    return html.escape(str(s), quote=True)


def secs(mmss):
    m, s = mmss.split(":")
    return int(m) * 60 + int(s)


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


NOTE = re.compile(r"^(?:[-*]|\d+\.|\|)\s*(.+?)\s*`\(V1 (\d\d:\d\d)[^`]*\)`\s*\|?\s*$")


def notes_of(t):
    """[(second, text, html)] for every line of a talk's notes (the overview repeats them). A
    correction, citation or caption without a time takes the last one above it."""
    out, at = [], 0
    frames = {f["name"]: int(f["t"]) for f in load(os.path.join(SHOW, "src", t["dir"], "frames.json"))}
    folder = os.path.join(SHOW, "src", t["dir"], "L3")
    for f in sorted(os.listdir(folder)):
        if f.endswith("_overview.md"):
            continue
        with open(os.path.join(folder, f), encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                m, pic = NOTE.match(line), re.match(r"!\[\[(.+)\.jpg\]\]", line)
                at = secs(m.group(2)) if m else frames[pic.group(1)] if pic else at
                if line.startswith("> "):
                    own = re.search(r"`\(V1 (\d\d:\d\d)", line)
                    raw = re.sub(r"\s*`\(V1[^`]*`", "", line[2:])
                    out.append((secs(own.group(1)) if own else at, re.sub(r"\*\*|==", "", raw), esc(raw)))
                if m:
                    raw = m.group(1).replace(" | ", "：")
                    out.append((secs(m.group(2)), re.sub(r"\*\*|==", "", raw),
                                re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(raw))))
    return out


def shrink(src, dst, width=640):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        im.save(dst, quality=80, optimize=True, progressive=True)
        return im.size


def draw_og(conf, a):
    """1200x630 link-preview pictures: the talk's own frame, its title, nothing else."""
    from playwright.sync_api import sync_playwright
    jobs = [("index", conf["talks"][0], "超音波影片，變成查得到的中文筆記", "點一條筆記，影片跳到那一秒")]
    jobs += [(t["dir"], t, t["name"], "中文筆記＋同步影片＋雙語字幕") for t in conf["talks"]]
    os.makedirs(os.path.join(SHOW, "og"), exist_ok=True)
    with sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": 1200, "height": 630})
        for name, t, title, line in jobs:
            frame = os.path.abspath(os.path.join(a.work, t["dir"], "figures", t["og"] + ".jpg"))
            tmp = os.path.join(a.work, "og.html")
            write(tmp, "<!doctype html><meta charset=utf-8><style>*{margin:0;box-sizing:border-box}"
                  "body{width:1200px;height:630px;background:#1f3864;color:#fff;display:grid;"
                  "grid-template-rows:430px 200px;font-family:'Noto Sans TC','Microsoft JhengHei',sans-serif}"
                  "div.pic{background:#000;overflow:hidden}img{width:1200px;height:430px;object-fit:cover;display:block}"
                  "div.txt{padding:24px 48px}h1{font-size:58px;line-height:1.3;white-space:nowrap}"
                  "p{font-size:33px;line-height:1.5;color:#dbe7fa}</style>"
                  f'<div class=pic><img src="file:///{frame.replace(os.sep, "/")}"></div>'
                  f"<div class=txt><h1>{esc(title)}</h1><p>{esc(line)}</p></div>")
            page.goto("file:///" + os.path.abspath(tmp).replace(os.sep, "/"))
            page.screenshot(path=os.path.join(SHOW, "og", name + ".jpg"), type="jpeg", quality=84)


def unreferenced():
    """Files under site/ that no page, script or stylesheet there names."""
    files, text = [], ""
    for folder, _, names in os.walk(SITE):
        for n in names:
            p = os.path.join(folder, n)
            files.append(os.path.relpath(p, SITE).replace(os.sep, "/"))
            if n.endswith((".html", ".js", ".css")):
                with open(p, encoding="utf-8") as fh:
                    text += fh.read()
    return [f for f in sorted(files) if os.path.basename(f) not in ("index.html", ".nojekyll")
            and "/".join(f.split("/")[-2:]) not in text]


def build_landing(conf, a):
    talks = {t["dir"]: t for t in conf["talks"]}
    assets = os.path.join(SITE, "assets")
    os.makedirs(assets, exist_ok=True)
    fig = lambda d, name: os.path.join(a.work, d, "figures", name + ".jpg")  # noqa: E731
    captions = {d: load(os.path.join(a.work, d, "captions.json")) for d in talks}
    notes = {d: notes_of(t) for d, t in talks.items()}

    def picture(d, name, alt=""):
        w, h = shrink(fig(d, name), os.path.join(assets, f"{d}-{name}.jpg"))
        return f'<img src="assets/{d}-{name}.jpg" width="{w}" height="{h}" alt="{esc(alt)}" loading="lazy">'

    # the demo plays seconds of the CC BY journal video, silent and small
    quick = talks["shoulder-quick"]
    video = os.path.join(a.videos, quick["video"])
    steps, rows = [], []
    for i, s in enumerate(conf["demo"], 1):
        clip, poster = f"assets/demo-{i}.mp4", f"assets/demo-{i}.jpg"
        start, end = s["clip"]
        made = os.path.join(a.work, "_demo", f"{start}-{end}-{s['poster']}")
        if a.fresh or not os.path.isfile(made + ".jpg"):
            os.makedirs(os.path.dirname(made), exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(start), "-t", str(end - start), "-i", video,
                            "-an", "-vf", "scale=960:-2", "-c:v", "libx264", "-preset", "slow", "-crf", "27",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-map_metadata", "-1",
                            made + ".mp4"], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(s["poster"]), "-i", video, "-frames:v", "1",
                            "-vf", "scale=960:-2", "-q:v", "5", made + ".jpg"], check=True)
        shutil.copyfile(made + ".mp4", os.path.join(SITE, clip))
        shutil.copyfile(made + ".jpg", os.path.join(SITE, poster))
        sec = secs(s["note_t"])
        line = next((h for n, _, h in notes["shoulder-quick"] if n == sec), None)
        cue = next(c for c in captions["shoulder-quick"] if c["id"] == s["cue"])
        if line is None:
            raise SystemExit(f"demo step {i}: no note at {s['note_t']}")
        steps.append({"t": sec, "clip": clip, "poster": poster, "tr": cue["tr"], "orig": cue["text"]})
        rows.append(f'<button class="demo-note" type="button" aria-pressed="{str(i == 1).lower()}">'
                    f'{esc(s["head"])}<br>{line} <time>{s["note_t"]}</time></button>')

    asks = []
    for q in conf["asks"]:
        if not any(c["start"] < secs(q["t"]) + 1 <= c["end"] + 1 for c in captions[q["talk"]]):
            raise SystemExit(f"ask {q['q']}: nothing is said at {q['t']}")
        asks.append(f'<a class="ask" href="{q["talk"]}/#t={secs(q["t"])}">{picture(q["talk"], q["frame"])}'
                    f'<span class="q">{esc(q["q"])}</span><span class="a">{esc(q["a"])}</span>'
                    f'<time>{q["t"]}</time></a>')

    checks = "".join(
        f'<div class="check"><h3>{esc(c["title"])}</h3><p class="was">{esc(c["was"])}</p><p>{esc(c["now"])}</p>'
        f'<p><a href="{c["talk"]}/#t={secs(c["t"])}">聽原句（{c["t"]}）</a></p></div>' for c in conf["checks"])

    cards, credits = [], []
    for d, t in talks.items():
        plan = load(os.path.join(SHOW, "src", d, "plan.json"))
        with open(os.path.join(SITE, d, "index.html"), encoding="utf-8") as fh:   # what the page shows, not what was grabbed
            frames = set(re.findall(r'src="media/([^"]+\.jpg)"', fh.read()))
        src = load(os.path.join(SHOW, "src", d, "source.json"))
        cards.append(f'<a class="card" href="{d}/">{picture(d, t["og"])}<div><h3>{esc(t["name"])}</h3>'
                     f'<p class="facts">{esc(t["length"])}的影片</p>'
                     f'<p>{len(plan)} 段筆記、{len(frames)} 張截圖、{len(captions[d])} 句雙語字幕</p>'
                     f'<span class="go">打開筆記</span></div></a>')
        credits.append(f'<p class="source"><a href="{esc(src.get("page_url") or src["url"])}">{esc(src["title"])}</a><br>'
                       f'{esc(src["author"])}。授權：<a href="{esc(src["license_url"])}">{esc(src["license"])}</a></p>')

    c = conf["course"]
    course = (f'<div class="course"><div><h3>{esc(c["title"])}</h3><p>{esc(c["when"])}<br>{esc(c["where"])}</p></div>'
              + (f'<a class="btn" href="{esc(c["url"])}">課程與報名</a>' if c["url"] else "") + "</div>")

    with open(os.path.join(SCRIPTS, "layout2", "viewer.css"), encoding="utf-8") as fh:
        viewer_css = fh.read()
    tokens = viewer_css[viewer_css.index(":root{"):viewer_css.index("*{box-sizing")]
    with open(os.path.join(SHOW, "landing.css"), encoding="utf-8") as fh:
        write(os.path.join(assets, "landing.css"), tokens + fh.read())
    for f in ("landing.js", "theme.js"):
        shutil.copyfile(os.path.join(SHOW, f), os.path.join(assets, f))
    shutil.copyfile(os.path.join(SITE, conf["talks"][0]["dir"], "media", "icon.svg"), os.path.join(assets, "icon.svg"))
    shutil.copyfile(os.path.join(SHOW, "og", "index.jpg"), os.path.join(assets, "og.jpg"))

    order = list(talks)
    rows_ix = [[order.index(d), n, 1, text, ""] for d in order for n, text, _ in notes[d]]
    rows_ix += [[order.index(d), int(x["start"]), 0, x["tr"], x["text"]] for d in order for x in captions[d]]
    write(os.path.join(assets, "search-index.js"), "window.L2N_INDEX=" + json.dumps(
        {"talks": [[d, talks[d]["name"]] for d in order], "rows": rows_ix},
        ensure_ascii=False, separators=(",", ":")) + ";\n")

    fill = {"site_url": conf["site_url"], "repo": conf["repo"], "demo_json": esc(json.dumps(steps, ensure_ascii=False)),
            "demo_first_poster": steps[0]["poster"], "demo_first_tr": esc(steps[0]["tr"]),
            "demo_first_orig": esc(steps[0]["orig"]), "demo_notes": "\n      ".join(rows), "asks": "\n".join(asks),
            "chips": "".join(f'<button type="button">{esc(x)}</button>' for x in conf["chips"]),
            "checks": checks, "cards": "\n".join(cards), "course": course, "credits": "\n  ".join(credits)}
    with open(os.path.join(SHOW, "landing.html"), encoding="utf-8") as fh:
        page = re.sub(r"\{\{(\w+)\}\}", lambda m: fill[m.group(1)], fh.read())
    write(os.path.join(SITE, "index.html"), page)
    write(os.path.join(SITE, ".nojekyll"), "")
    unused = unreferenced()
    if unused:
        print("not used by any page (left from an earlier build?): " + ", ".join(unused), file=sys.stderr)
    print(f"front page: {len(asks)} questions, {len(rows_ix)} searchable lines")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--work", required=True)
    ap.add_argument("--videos", required=True)
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--front", action="store_true", help="only the front page (the talks were built before)")
    ap.add_argument("--fresh", action="store_true", help="cut every frame and clip again")
    ap.add_argument("--og", action="store_true", help="redraw the link-preview pictures")
    a = ap.parse_args()
    with open(os.path.join(SHOW, "showcase.json"), encoding="utf-8") as fh:
        conf = json.load(fh)
    talks = [] if a.front else [t for t in conf["talks"] if not a.only or t["dir"] in a.only]
    with ThreadPoolExecutor(3) as ex:
        for line in ex.map(lambda t: build_talk(t, a, conf), talks):
            print(line)
    if a.og:
        draw_og(conf, a)
    build_landing(conf, a)


if __name__ == "__main__":
    main()
