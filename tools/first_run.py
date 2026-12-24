"""Walk the README's first run without an AI: practice clip -> web page.

Runs the commands `route_inputs.py --json` prints, in order, with the interpreter it was
started with. The two steps an AI agent writes (segment plan, notes) are filled with
minimal stand-ins built from the slides and the transcript. Used by CI on every system
the README names, and by hand:

    python tools/first_run.py [WORK_DIR] [--model tiny] [--material DIR --lang en]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

if hasattr(sys.stdout, "reconfigure"):      # piped on Windows: cp1252/cp950 cannot print Chinese paths
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def write_notes(out, plan):
    """Stand-in for Stage F: one line per slide with its time, and the slide itself."""
    slides = json.load(open(os.path.join(out, "slides_grounded.json"), encoding="utf-8"))
    slides = [s for s in slides if s["dedup"]["is_canonical"]]
    names = sorted(os.listdir(os.path.join(out, "L2")))
    for n, row in enumerate(plan, 1):
        name = next(x for x in names if x.startswith(f"L2_seg{n:02d}_")).replace("L2_", "L3_", 1)
        mine = [s for s in slides if row["start"] <= s["timestamp_start"] < row["end"]]
        lines = [f"# {row['title_zh']}", ""]
        for s in mine:
            shutil.copy2(os.path.join(out, "slides", s["filename"]), os.path.join(out, "figures", s["filename"]))
            t = s["timestamp_start"]
            lines += [f"- slide {s['slide_id']} `(V1 {t // 60:02d}:{t % 60:02d})`", "", f"![[{s['filename']}]]", ""]
        with open(os.path.join(out, "L3", name), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
    with open(os.path.join(out, "L3", f"L3_seg{len(plan) + 1:02d}_overview.md"), "w", encoding="utf-8") as fh:
        fh.write("# 全場總整理\n\n- practice run `(V1 00:00)`\n")
    return len(slides)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("work", nargs="?", default=None, help="empty folder to work in (default: a temporary one)")
    ap.add_argument("--material", default=os.path.join(REPO, "examples", "first-run"))
    ap.add_argument("--lang", default="en")
    ap.add_argument("--model", default=None, help="replace the planned speech model (CI uses tiny)")
    a = ap.parse_args()

    # a space and Chinese in the path on purpose: that is what a course folder looks like
    base = os.path.join(a.work or tempfile.mkdtemp(prefix="first_run_"), "我的 課程")
    shutil.copytree(a.material, base, ignore=shutil.ignore_patterns("_lecture"))
    route = subprocess.run([sys.executable, os.path.join(REPO, "scripts", "route_inputs.py"), base, "--json",
                            "--asr", "cpu"],     # never upload, whatever key this computer has
                           capture_output=True, encoding="utf-8")
    if route.returncode:
        sys.exit(route.stderr)
    out = os.path.join(base, "_lecture")
    plan = []
    for s in json.loads(route.stdout)["steps"]:
        argv = s["argv"]
        if not argv:
            if s["what"].startswith("segment plan"):
                end = int(max(x["end"] for x in json.load(open(os.path.join(out, "transcript.json"), encoding="utf-8")))) + 1
                plan = [{"seg": 1, "start": 0, "end": end // 2, "slug": "part-one", "title_zh": "第一段"},
                        {"seg": 2, "start": end // 2, "end": end, "slug": "part-two", "title_zh": "第二段"}]
                with open(os.path.join(out, "seg_plan.json"), "w", encoding="utf-8") as fh:
                    json.dump(plan, fh, ensure_ascii=False)
            elif s["what"].startswith("Stage F"):
                n_slides = write_notes(out, plan)
            continue
        argv = [sys.executable] + [a.lang if x == "<LANG>" else x for x in argv[1:]]
        if a.model and "--model" in argv:
            argv[argv.index("--model") + 1] = a.model
        t0 = time.time()
        rc = subprocess.run(argv, cwd=REPO).returncode
        print(f"== {s['what']}: exit {rc}, {time.time() - t0:.0f} s", flush=True)
        if rc:
            sys.exit(f"FAILED at step {s['n']}: {s['what']}")

    page = os.path.join(out, "影片筆記整合.html")
    html = open(page, encoding="utf-8").read()
    media = os.path.join(out, "影片筆記整合", "媒體")
    pictures = [f for _r, _d, fs in os.walk(media) for f in fs if f.lower().endswith((".jpg", ".png", ".webp"))]
    clips = [f for _r, _d, fs in os.walk(media) for f in fs if f.lower().endswith((".mp4", ".m4a", ".mov"))]
    problems = []
    if n_slides < 2:
        problems.append(f"only {n_slides} slide(s) found")
    if len(pictures) < n_slides:
        problems.append(f"{n_slides} slides but {len(pictures)} pictures in the page folder")
    if not clips:
        problems.append("the recording is not in the page folder")
    if len(re.findall(r"第一段|第二段", html)) < 2:
        problems.append("a segment is missing from the page")
    if not [f for f in os.listdir(base) if f.lower().endswith((".mp4", ".m4a", ".mov"))]:
        problems.append("the original recording left the material folder")
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print(f"OK: {page}\n    {n_slides} slides, {len(pictures)} pictures, {clips[0]}")


if __name__ == "__main__":
    main()
