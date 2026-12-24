#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pull the exact frames a note needs out of the recording.

    python grab_frames.py <lecture_dir> --video FILE [--list frames.json] [--max-width 1280]

Stage A samples one frame every N seconds, which suits slides. In a hands-on demo the
useful picture is one particular second: the probe has just turned, the arrow is on the
tendon. The note's author lists those seconds in frames.json:

    [{"t": "03:21", "name": "supraspinatus-long", "crop": [0, 0, 1280, 640],
      "mask": [[1100, 0, 180, 40]]}, …]

`t` takes seconds (201.5), MM:SS or H:MM:SS. `crop` and each `mask` are x, y, w, h in
source pixels: crop keeps that rectangle, mask paints one solid (a name, a hospital, an
exam date). Writes figures/<name>.jpg and records each frame's second in
figures/figures.json, which is how the viewer makes a figure clickable.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from _common import (atomic_write_json, contained_path, die_on_unsafe_path,  # noqa: E402
                     require_binaries, safe_basename)

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")


def seconds(v) -> float:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,3}):([0-5]\d(?:\.\d+)?)", str(v).strip())
    if not m:
        raise ValueError(f"unparsable time {v!r} (use seconds, MM:SS or H:MM:SS)")
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def _box(v, what):
    if not (isinstance(v, list) and len(v) == 4
            and all(isinstance(n, int) and n >= 0 for n in v) and v[2] and v[3]):
        raise ValueError(f"{what} must be [x, y, width, height] in pixels, got {v!r}")
    return v


def frame_filter(row, max_width) -> str:
    """The ffmpeg filter for one row: masks first (source pixels), then crop, then scale."""
    f = [f"drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill"
         for x, y, w, h in (_box(m, "mask") for m in row.get("mask") or [])]
    if row.get("crop"):
        x, y, w, h = _box(row["crop"], "crop")
        f.append(f"crop={w}:{h}:{x}:{y}")
    f.append(f"scale='min({int(max_width)},iw)':-2")
    return ",".join(f)


def check_rows(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("the frame list must be a non-empty JSON list")
    seen = set()
    for r in rows:
        n = str(r.get("name", ""))
        if not NAME.match(n):
            raise ValueError(f"name {n!r}: letters, digits, - and _ only")
        if n in seen:
            raise ValueError(f"name {n!r} is used twice")
        seen.add(n)
        seconds(r.get("t"))
        frame_filter(r, 1280)
    return rows


@die_on_unsafe_path
def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract the exact frames listed in frames.json.")
    ap.add_argument("lecture_dir")
    ap.add_argument("--video", required=True)
    ap.add_argument("--list", default=None, help="default: <lecture_dir>/frames.json")
    ap.add_argument("--max-width", type=int, default=1280)
    A = ap.parse_args(argv)
    require_binaries("ffmpeg")
    if not os.path.isfile(A.video):
        raise SystemExit(f"ERROR: video not found: {A.video}")
    out = contained_path(os.path.abspath(A.lecture_dir), "figures")
    try:
        with open(A.list or os.path.join(A.lecture_dir, "frames.json"), encoding="utf-8") as fh:
            rows = check_rows(json.load(fh))
    except (OSError, ValueError) as e:
        raise SystemExit(f"ERROR: {e}") from None
    os.makedirs(out, exist_ok=True)

    def grab(r):
        dst = contained_path(out, safe_basename(r["name"] + ".jpg"))
        p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{seconds(r['t']):.3f}", "-i", A.video,
                            "-frames:v", "1", "-vf", frame_filter(r, A.max_width), "-q:v", "2", dst],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = p.returncode == 0 and os.path.isfile(dst) and os.path.getsize(dst) > 0
        return r, ok, (p.stderr or "").strip()[-200:]

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(grab, rows))
    bad = [(r["name"], err or "no frame at that second") for r, ok, err in res if not ok]
    index_path, index = os.path.join(out, "figures.json"), {}
    if os.path.isfile(index_path):
        with open(index_path, encoding="utf-8") as fh:
            index = json.load(fh)
    index.update({r["name"] + ".jpg": round(seconds(r["t"]), 2) for r, ok, _ in res if ok})
    atomic_write_json(index_path, index, indent=1)
    print(f"{len(res) - len(bad)} of {len(res)} frames -> {out}")
    for n, err in bad:
        print(f"  FAILED {n}: {err}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
