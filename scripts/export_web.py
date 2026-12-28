# -*- coding: utf-8 -*-
"""Export a finished course (D: work dir, deliverable-first layout) into an I:
deliverable VIEW. ONE webpage at the course root + a same-named support folder:

  <course root>/
    影片筆記整合.html          layout2 two-way-sync viewer (the ONLY webpage, outermost).
                              Video playing -> matching note block auto-highlights & scrolls;
                              click (Vn MM:SS) -> seek; 3 read modes; resizable panes.
    影片筆記整合/               support folder (open as an Obsidian vault):
      媒體/圖片/  friendly-named slides  (NN_<中文主題>_<seq>.jpg)
      媒體/影片/  friendly-named browser-playable clips (NN_<中文主題>.mp4)
      markdown/  友善命名 + 連結改寫 (00 目錄 / NN <中文> 逐字稿/整理稿)
      pdf/       同名 pdf
      _media_map.json  the rename map (debug / re-run stability)
      _timeline.json   embedded TIMELINE, dumped for debugging (viewer reads inline copy)

Design: the D: COURSE dir is the SOURCE OF TRUTH and keeps STABLE machine names
(cNN_frame_XXXX.jpg, L2_segNN_slug.md, 00004.MTS). Friendly Chinese names live ONLY
in this I: view, produced by ONE deterministic rename map (build_media_map) and applied
consistently to: copied slide images, copied+rewritten markdown (filenames + internal
![[...]] image embeds + [[...]] note wikilinks), pdf names, and the HTML <img src> +
TIMELINE media_src. No 筆記成果 wrapper, no .figures, no portable package.

The layout2 viewer CSS/JS live verbatim as assets in scripts/layout2/{viewer.css,viewer.js};
this generator only builds the per-course TIMELINE manifest + the synced note HTML, so a UI
tweak = edit the asset, not the generator.

TIMELINE manifest (embedded in the HTML as `const TIMELINE = {...}`):
  media_parts  - one per source video referenced
  segments     - one per confirmed segment (summary_section_id + replay_section_id)
  chapters     - one per note section (s{seg}-l2 / s{seg}-l3)
  note_blocks  - one per <li> bullet; each carries media_file + start_sec/end_sec +
                 section_kind (transcript_index=L2 / summary_note=L3) + segment_id.
                 start_sec parsed from the bullet's `(Vn MM:SS)`; bullets without a
                 timestamp inherit the previous block's time (time_source=inherited).

Per-segment display fields from _intermediate/seg/segments.json:
  title_zh (中文短標題, fallback slug), region (側欄分組), display_order (側欄排序).
Course name/date: --name / --date, else read from _HUB frontmatter.

Video conversion (auto-selective): web-native clips (mp4+AAC) are used as-is (referenced at
the course root); only non-playable containers or non-AAC audio (==AVCHD .MTS = AC-3 → silent
in browser==) get an FFmpeg pass into 媒體/影片/<friendly>.mp4 (recorded in TIMELINE media_src).
Default re-encodes video to ==H.265 x265 CRF== (screen recordings: 43–51% smaller than H.264
on motion segments, measured 2026-08-03) + audio→AAC. Playback needs HEVC decode support on
the viewing machine (Windows: HEVC Video Extensions + hardware decode) — fine for the
default self-use case; pass `--codec h264` when sharing to machines you can't verify.
`--no-compress` skips re-encoding entirely (copy video, fast, full size). Originals never
modified.

Usage:
  python export_web.py <course_dir> [--out DIR] [--name NAME] [--date DATE]
                       [--author NAME] [--no-compress] [--codec hevc|h264] [--crf N]
                       [--remux] [--no-remux]
  # --out      : override the support-folder path (HTML is written beside it as <name>.html).
  # --author   : name in the page footer. Default = config.yaml `export.author`;
  #              empty (the shipped default) omits the footer entirely.
  # --no-compress : ship video streams as-is (old default). Compression is ON by default.
  # --codec    : hevc (default, smallest) or h264 (universal playback, for sharing).
  # --crf      : quality. Default 24 for hevc, 18 for h264 (≈ visually lossless each).
  # --publish DIR : a page for the web instead: DIR/index.html + DIR/media/ (figures only).
  #              No recording, markdown, PDF or debug file is copied; the player uses the
  #              online copy named in <course>/source.json (YouTube or an https .mp4, see
  #              online_media.py), whose credit and licence are printed on the page.
  # --site-url / --og-image / --description : link-preview tags for a published page.
  # --remux    : force ALL clips through ffmpeg.   --no-remux : ship originals untouched.

Requires pandoc + ffmpeg/ffprobe on PATH (checked up front, before any work).
"""
import json, os, re, sys, subprocess, shutil, html, hashlib, tempfile, argparse, time
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = os.path.join(HERE, "layout2")

sys.path.insert(0, HERE)
from _common import (UnsafePathError, atomic_write_json, contained_path, die_on_unsafe_path,
                     is_within, load_config, require_binaries, safe_basename)
# Untrusted-content boundary (0.8.0): note/transcript/OCR text is data, never markup.
from online_media import SourceError, csp_sources, load_source
from _html_safety import csp_meta, is_safe_link, is_safe_relative_url, json_for_script, sanitize_fragment
from slide_check import note_line as slide_note_line  # noqa: E402

# Versioning — manifest schema is ADDITIVE ONLY (never remove/rename a field) so any
# future viewer reads any past manifest, and any deployed HTML keeps working forever.
# Upgrade path = regenerate from the (standardized) COURSE dir, NOT in-place migration.
SCHEMA_VERSION = 4          # 4: media_online, captions, credit · 2: media_src + version stamps · 3: slide_blocks (slide-layer search)
VIEWER_VERSION = "layout2/2026.12.24"   # .12.24: online player, captions, dark mode, clickable figures · .10.13: untrusted-content boundary (CSP, sanitizer)

# Obsidian callout types, in the page's language (an unknown type keeps its own name)
CALLOUT = {"info": "說明", "note": "備註", "tip": "提示", "warning": "注意", "caution": "注意",
           "danger": "警告", "important": "重點", "abstract": "摘要", "summary": "摘要",
           "question": "問題", "example": "例子", "quote": "引用", "todo": "待辦"}
CALLOUT_ALERT = {"注意", "警告"}     # these, and a plain `> **標題**：…` box (the note's own correction), stand out
CODEC_LABEL = {"hevc": "H.265", "h264": "H.264"}
CRF_DEFAULT = {"hevc": 24, "h264": 18}   # measured ≈-equivalents, 2026-08-03

# Video compatibility — only formats the browser can't play get -c copy remuxed.
WEB_PLAYABLE_EXT = {".mp4", ".m4v", ".mov", ".webm", ".ogv", ".ogg"}
REMUX_EXT = {".mts", ".m2ts", ".ts", ".avi", ".wmv", ".mkv", ".flv", ".mpg", ".mpeg", ".3gp"}


def needs_remux(fn):
    return os.path.splitext(fn)[1].lower() in REMUX_EXT

def build_argparser():
    ap = argparse.ArgumentParser()
    ap.add_argument("course")
    ap.add_argument("--out", default=None, help="override support-folder path (HTML written beside it as <name>.html)")
    ap.add_argument("--name", default=None)
    ap.add_argument("--date", default=None)
    ap.add_argument("--author", default=None,
                    help="name for the page footer (default: config.yaml export.author; "
                         "empty = no footer)")
    ap.add_argument("--remux", action="store_true", help="force-process ALL clips to mp4 (default: auto — only non-web-playable formats)")
    ap.add_argument("--no-remux", action="store_true", help="never process (even .MTS); deploy original filenames as-is")
    ap.add_argument("--keep-remux-source", action="store_true",
                    help="keep a remuxed clip's original file even when its 媒體/影片 copy is verified "
                         "stream-identical (default with --no-compress: retire it to the Recycle Bin; a clip whose audio had to be transcoded is kept unless config export.retire_transcoded_audio is true)")
    ap.add_argument("--media-in-place", action="store_true",
                    help="do NOT move web-native clips into 媒體/影片 (default since 2026-09-16: every clip the "
                         "page references is renamed into the support folder — same volume, no copy — and "
                         "manifest clips[].src is rewritten; a --out share export, --no-remux, or a clip on another volume / mount "
                         "point never moves)")
    ap.add_argument("--compress", action="store_true",
                    help="(default since 2026-08-03; kept for backward compatibility)")
    ap.add_argument("--no-compress", action="store_true",
                    help="ship video streams as-is (copy, fast, full size) — the pre-2026-08 behavior")
    ap.add_argument("--codec", choices=["hevc", "h264"], default="hevc",
                    help="compression codec. hevc (x265, default): 43-51%% smaller on motion "
                         "segments but playback needs HEVC decode on the viewing machine. "
                         "h264 (x264): universal playback — use when sharing to machines "
                         "you can't verify.")
    ap.add_argument("--crf", type=int, default=None,
                    help="quality for compression. Default 24 for hevc, 18 for h264 "
                         "(≈ visually lossless each; measured equivalents 2026-08-03).")
    ap.add_argument("--publish", default=None, metavar="DIR",
                    help="write a page for the web: DIR/index.html + DIR/media/ (figures only). The "
                         "recording is not copied; it plays from the online copy in <course>/source.json")
    ap.add_argument("--site-url", default="", help="with --publish: the https address DIR will have, ending in / "
                                                   "(link previews need absolute addresses)")
    ap.add_argument("--og-image", default=None, help="with --publish: link-preview picture (1200x630 JPEG/PNG)")
    ap.add_argument("--description", default="", help="with --publish: one line for search results and link previews")
    ap.add_argument("--parent-link", nargs=2, metavar=("HREF", "LABEL"), default=None,
                    help="with --publish: a link back to the page that lists this one, e.g. ../ 成果展示")
    return ap


FFPROBE = "ffprobe"
WEB_AUDIO = {"aac", "mp3", "opus", "vorbis"}
PANDOC, FFMPEG = "pandoc", "ffmpeg"


class ProbeError(RuntimeError):
    """ffprobe could not be run, or failed on this file."""


def audio_codec(path):
    """Audio codec name, "" when the file genuinely has NO audio stream.

    A probe FAILURE raises instead of returning "": the two were indistinguishable
    before, so a broken/absent ffprobe read as "not a web audio codec" for every
    file and quietly re-encoded the entire course.
    """
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a:0",
                            "-show_entries", "stream=codec_name", "-of", "csv=p=0", path],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        raise ProbeError(f"cannot run {FFPROBE}: {e}") from e
    if r.returncode != 0:
        raise ProbeError(f"ffprobe failed on {os.path.basename(path)}: "
                         f"{(r.stderr or '').strip()[:200]}")
    return r.stdout.strip().lower()


def video_codec(path):
    """Codec name of the first video stream ("" when audio-only). Probe failures
    return "" too — the only consumer decides whether to add `-tag:v hvc1`, and
    a missing tag is exactly the pre-2026-09-15 behaviour, never worse."""
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=codec_name", "-of", "csv=p=0", path],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return r.stdout.strip().lower() if r.returncode == 0 else ""


def audio_codec_or_unknown(path, problems):
    """audio_codec() that records probe failures instead of raising.

    Returns None on failure — callers treat unknown as "not known-playable" (the
    conservative choice) but the run reports every file it could not read.
    """
    try:
        return audio_codec(path)
    except ProbeError as e:
        problems.append(str(e))
        return None


MEDIA_REL = {}


def media_abspath(fn):
    """Absolute path of a source clip, honouring the manifest's subfolder layout.

    `segments.json` records `files` as bare basenames, but a manifest `src` may be
    a path *relative to the course root* (`Video\\MVI_8929.MP4`, `Lec-錄音\\x.mp3`).
    Joining the basename flatly then misses every clip and the export silently
    ships with `video=0/N` (hit on US-neck-dysyonia 2026-08-02, whose source dir
    keeps videos in `Video/` and audio in `Lec-錄音/`). MEDIA_REL is built from
    the manifest in main(); an unknown name falls back to the flat join, so
    flat-layout courses behave exactly as before.
    """
    p = os.path.join(COURSE_ROOT, MEDIA_REL.get(fn, fn))
    if not os.path.exists(p):
        # A clip relocated into the support folder (2026-09-16 rule) while the manifest
        # still names its old root/subfolder path — resolve it where it lives now.
        try:
            alt = os.path.join(MEDIA_VID, os.path.basename(fn))
            if os.path.exists(alt):
                return alt
            # A remuxed clip whose original was retired (retire_remux_sources): the served
            # copy lives on as <stem>.mp4 while segments/manifest/catalog keep the original
            # name (IMG_6317.MOV), so every downstream key and sort order stays put.
            alt = os.path.join(MEDIA_VID, os.path.splitext(os.path.basename(fn))[0] + ".mp4")
            if os.path.exists(alt):
                return alt
        except (NameError, TypeError):
            pass
    return p


def move_media_into_support(refs, remuxed):
    """2026-09-16 user ruling: ==every clip the page references lives in 媒體/影片; the
    course root keeps no media; never two copies==. Web-native clips that convert_videos()
    left in place are renamed (os.replace, same volume) into MEDIA_VID under their
    ORIGINAL basename, and manifest clips[].src is rewritten so the next export resolves
    them there and moves nothing back. Returns {original filename: url relative to the HTML}.
    Skipped entirely for --media-in-place, for a --out export whose support folder is not
    inside the course root (share copies), and for a clip on another volume (would be a copy)."""
    moved, n_phys = {}, 0
    if A.media_in_place or A.no_remux:
        return moved
    try:
        inside = os.path.commonpath([os.path.abspath(SUPPORT), os.path.abspath(COURSE_ROOT)]) == \
            os.path.abspath(COURSE_ROOT)
    except ValueError:
        inside = False
    if not inside:
        return moved
    for fn in refs:
        if fn in remuxed:
            continue
        src = media_abspath(fn)
        if not os.path.isfile(src):
            continue
        src_abs = os.path.abspath(src)
        if not (is_within(COURSE_ROOT, src_abs) or is_within(MEDIA_VID, src_abs)):
            print(f"  ⚠️ {fn}: outside the course root — left in place (only files inside it are moved)",
                  file=sys.stderr)
            continue
        dst = contained_path(MEDIA_VID, os.path.basename(src), what="clip name")
        url = VID_URL_PREFIX + os.path.basename(src)
        if os.path.abspath(os.path.dirname(src_abs)) == os.path.abspath(MEDIA_VID):
            moved[fn] = url          # already home; just make sure the URL says so
            continue
        if not _same_volume(src_abs, MEDIA_VID):
            print(f"  ⚠️ {fn}: on another volume than the support folder — left in place (a move would be a copy)",
                  file=sys.stderr)
            continue
        if os.path.exists(dst):
            if (os.path.getsize(dst) == os.path.getsize(src_abs) and _same_bytes(dst, src_abs)
                    and _on_local_fixed_disk(src_abs)):   # a network drive has no Recycle Bin
                # byte-identical twin from an interrupted run: keep the one in 媒體/影片, recycle the other
                recycle = _recycler()
                gone, why = recycle(src_abs) if recycle else (False, "no Recycle Bin helper")
                if not gone:
                    print(f"  ⚠️ {fn}: identical copy already in 媒體/影片 but the original could not be "
                          f"recycled ({why[:80]}) — left in place", file=sys.stderr)
                    continue
            else:
                print(f"  ⚠️ {fn}: 媒體/影片 already holds a different file of that name — left in place",
                      file=sys.stderr)
                continue
        else:
            os.makedirs(MEDIA_VID, exist_ok=True)
            try:
                os.replace(src_abs, dst)
            except OSError as e:   # EXDEV across mount points, file in use, permissions
                print(f"  ⚠️ {fn}: could not move into 媒體/影片 ({e}) — left in place", file=sys.stderr)
                continue
            n_phys += 1
        moved[fn] = url
    if not moved:
        return moved
    # manifest clips[].src → new path relative to COURSE_ROOT (backslashes, like the rest of the file)
    changed = 0
    for c in MANIFEST.get("clips") or []:
        bn = os.path.basename(c.get("src") or "")
        if bn in moved and not os.path.exists(os.path.join(MEDIA_VID, bn)):
            continue  # served under another name (retired remux source → <stem>.mp4): keep the original key
        if bn in moved:
            new_rel = os.path.relpath(os.path.join(MEDIA_VID, bn), COURSE_ROOT)
            if c.get("src") != new_rel:
                c["src"] = new_rel
                MEDIA_REL[bn] = new_rel
                changed += 1
    if changed:
        mp = MANIFEST_PATH
        bakp = mp + ".bak-movemedia-" + time.strftime("%Y%m%d")
        if not os.path.exists(bakp):
            shutil.copy2(mp, bakp)
        atomic_write_json(mp, MANIFEST, indent=2)
        # the staged _raw/manifest.json is a copy of <course>/manifest.json (split_L1_by_segment);
        # keep the original in step too, or the next staging would resurrect the old paths.
        sib = os.path.join(COURSE, "manifest.json")
        if os.path.abspath(sib) != os.path.abspath(mp) and os.path.isfile(sib):
            try:
                with open(sib, encoding="utf-8") as fh:
                    sm = json.load(fh)
                sc = 0
                for c in sm.get("clips") or []:
                    bn = os.path.basename(c.get("src") or "")
                    if bn in moved and c.get("src") != MEDIA_REL.get(bn):
                        c["src"] = MEDIA_REL[bn]; sc += 1
                if sc:
                    atomic_write_json(sib, sm, indent=2)
            except (OSError, ValueError) as e:  # noqa: BLE001
                print(f"  ⚠️ could not sync {sib}: {e}", file=sys.stderr)
    print(f"  媒體/影片: {n_phys} clip(s) moved in, {len(moved) - n_phys} already there "
          f"(manifest src rewritten: {changed})")
    return moved


def resolve_course_root(manifest, manifest_path, course):
    """Pick the directory that actually holds the source videos.

    The manifest records an absolute path from the machine that built it (a D:/I:
    drive here). Trusting it blindly on another machine either crashes or, worse,
    writes the deliverable into whatever happens to exist at that path. Try the
    recorded path, then the manifest's own parent, then the course dir, and prefer
    a candidate that really contains the referenced clips.
    """
    recorded = manifest.get("path", "") or ""
    wanted = [c.get("src") for c in (manifest.get("clips") or []) if c.get("src")]
    here = os.path.abspath(course)
    # A copied or moved lecture folder that brought its recording along: the recorded path
    # still names the ORIGINAL folder, and using it moved the recording out of there and
    # overwrote its page.
    if recorded and os.path.abspath(recorded) != here and any(
            os.path.isfile(os.path.join(here, fn)) for fn in wanted if not os.path.isabs(fn)):
        print(f"[course-root] this folder holds the recording itself; using {here}, "
              f"not the recorded {recorded!r}")
        return here
    candidates = [(recorded, "manifest path")]
    for path, why in ((os.path.dirname(os.path.abspath(manifest_path)), "manifest's own directory"),
                      (os.path.abspath(course), "course directory")):
        if path not in [c for c, _ in candidates]:
            candidates.append((path, why))

    dirs = [(p, why) for p, why in candidates if p and os.path.isdir(p)]
    for p, why in dirs:
        if not wanted or any(os.path.exists(os.path.join(p, fn)) for fn in wanted):
            if why != "manifest path":
                print(f"[course-root] manifest path {recorded!r} unusable; "
                      f"using the {why}: {p}")
            return p
    if dirs:
        p, why = dirs[0]
        print(f"WARNING: no candidate directory contains the manifest's clips; "
              f"falling back to the {why}: {p}", file=sys.stderr)
        return p
    print(f"ERROR: cannot locate the course's source-video directory.\n"
          f"  manifest 'path' = {recorded!r} (not a directory here)\n"
          f"  Tried: {', '.join(p for p, _ in candidates if p)}\n"
          "  Fix the 'path' field in _raw/manifest.json, or move the course dir "
          "next to its videos.", file=sys.stderr)
    sys.exit(2)


def pick_hub(course):
    """The single _HUB_ note. 0 -> exit 2; >1 -> first by name, with a warning."""
    hubs = sorted(f for f in os.listdir(course) if f.startswith("_HUB_"))
    if not hubs:
        print(f"ERROR: no _HUB_*.md found in {course} — this is the course index "
              "note the export is built around. Generate it first (see "
              "reference/segmented-mode.md), or point at the right course dir.",
              file=sys.stderr)
        sys.exit(2)
    if len(hubs) > 1:
        print(f"WARNING: {len(hubs)} _HUB_ files in {course} ({', '.join(hubs)}); "
              f"using {hubs[0]}", file=sys.stderr)
    return hubs[0]


# WP3: course-type badge on the home view. course_type is stamped into the manifest
# by the batch control plane's course-type tooling (5-type taxonomy) — keep this
# badge map in sync with it. Missing course_type -> no badge (older manifests).
_TYPE_BADGE = {"didactic": "投影片教學", "us-demo": "超音波示範", "workshop-paired": "工作坊",
               "case-discussion": "案例討論", "conference": "研討會"}


def type_badge_html():
    ct = MANIFEST.get("course_type")
    if not ct:
        return ""
    label = _TYPE_BADGE.get(ct, ct)
    cl = COURSE_NAME.lower()
    if ct == "didactic":
        if "mri" in cl:
            label = "MRI 判讀"
        elif re.search(r"x-?ray|x光", cl):
            label = "X 光判讀"
    return f'<span class="type-badge">{esc(label)}</span>'


def normalize_segments(segs, course, manifest, hub_text):
    """Input-contract adapter: backfill MISSING fields so old/variant courses (e.g. the
    2016 schema with only clips/no files/no slug/no display fields) feed the generator
    unchanged. Only fills absent keys — never overwrites hand-tuned values. Returns
    (segs, changed)."""
    idx2src = {c["idx"]: c.get("src", "") for c in manifest.get("clips", [])}
    l2dir = os.path.join(course, "L2")
    slug_by_seg = {}
    if os.path.isdir(l2dir):
        for f in os.listdir(l2dir):
            m = re.match(r'L2_seg(\d+)_(.+)\.md$', f)
            if m:
                slug_by_seg[int(m.group(1))] = m.group(2)
    # best-effort 主題 from the _HUB segmentation table:  | NN | … | 講者 | 主題 | 類型 |
    topic_by_seg = {}
    for m in re.finditer(r'^\|\s*0?(\d+)\s*\|[^\n]*?\|([^|\n]+)\|[^|\n]*\|\s*$', hub_text, flags=re.M):
        try:
            topic_by_seg[int(m.group(1))] = m.group(2).strip()
        except ValueError:
            pass
    changed = False
    for s in segs:
        n = s["seg"]
        if not s.get("files") and s.get("clips") is not None:
            s["files"] = [idx2src[c] for c in s["clips"] if c in idx2src]; changed = True
        if not s.get("slug"):
            s["slug"] = slug_by_seg.get(n, f"seg{n:02d}"); changed = True
        if "make_l3" not in s:
            s["make_l3"] = os.path.exists(os.path.join(course, "L3", f"L3_seg{n:02d}_{s['slug']}.md")); changed = True
        if not s.get("title_zh"):
            s["title_zh"] = (topic_by_seg.get(n) or s.get("topic") or s["slug"])[:40]; changed = True
        if "region" not in s:
            s["region"] = ""; changed = True
        if "display_order" not in s:
            s["display_order"] = n; changed = True
    return segs, changed


esc = lambda s: html.escape(s)
escq = lambda s: html.escape(s, quote=True)


def disp(s):  return s.get('title_zh') or s.get('slug')


def safe_fname(s):
    """Filesystem-safe filename: map path-illegal chars to fullwidth/dash (keep CJK readable)."""
    for a, b in (("/", "／"), ("\\", "＼"), (":", "："), ("*", "＊"), ("?", "？"),
                 ('"', "＂"), ("<", "＜"), (">", "＞"), ("|", "｜")):
        s = s.replace(a, b)
    return s.strip()
def order(s): return s.get('display_order', s['seg'])
def region(s): return s.get('region', '')


# ORDER is built in main(): the segments in play order. The DISPLAYED number (seg_number) is the
# position in that order, NOT the raw `seg` id, since segments can carry non-monotonic ids after
# re-segmentation (2026-07-09; e.g. 20181028: seg ids …11,16,12,13,14,17,15), which made the
# numbers jump around. `segid(seg)` (= s{seg}) stays the raw id as the stable nav key.


def zh_slug(s):
    """Compact, filesystem-safe slug from a 中文 title for media filenames: drop spaces,
    middots, arrows, dashes and path-illegal chars; keep CJK. Capped for sane filenames."""
    s = safe_fname(s or "")
    s = re.sub(r'[\s　·・.,，。、:：;；/／＼\\|｜→←↔—–\-_(){}\[\]【】（）「」『』]+', '', s)
    return (s[:16] or "seg")


# WP1-1 (2026-07-09): match ANY embedded raster image, not just cNN_frame_XXXX.jpg.
# Previously only video-frame embeds were mapped/copied/rewritten; PDF-page embeds
# (pdf_caseN_pX.jpg), deck pages (page_NN.jpg), etc. fell through as literal ![[...]]
# text and rendered as broken images with `images=0`. Group 1 = the embedded
# filename (with extension); the optional `|123` is Obsidian's display-width spec.
EMBED_RE = re.compile(r'!\[\[([^\]|]+?\.(?:jpg|jpeg|png|webp))(?:\|\d+)?\]\]', re.I)


def figure_times(course):
    """{image basename: second it was on screen} — figures/figures.json (grab_frames.py)
    over slides_grounded.json (Stage E). Lets the viewer make a figure clickable."""
    out = {}
    try:
        with open(os.path.join(course, "slides_grounded.json"), encoding="utf-8") as fh:
            for g in json.load(fh):
                if g.get("filename") and not g.get("no_audio") and g.get("timestamp_start") is not None:
                    out[g["filename"]] = float(g["timestamp_start"])
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    try:
        with open(os.path.join(course, "figures", "figures.json"), encoding="utf-8") as fh:
            out.update({str(k): float(v) for k, v in json.load(fh).items()})
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return out


def load_captions(course):
    """captions.json (captions.py merge) as compact rows [start, end, original, translation]."""
    try:
        with open(os.path.join(course, "captions.json"), encoding="utf-8") as fh:
            return [[round(float(c["start"]), 2), round(float(c["end"]), 2), str(c["text"]), str(c.get("tr", ""))]
                    for c in json.load(fh)]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"WARNING: captions.json unusable ({e}) — page has no captions", file=sys.stderr)
        return []


def build_media_map(course, order, by):
    """ONE deterministic rename map: D: machine names -> I: friendly 中文 names.
      images : {<embed filename> -> "NN_<zh_slug(title)>_<seq><ext>"}  (owned by first
               embedding segment; boundary frames keep the earlier segment's name)
      videos : {<original filename> -> "NN_<zh_slug(first-using seg title)>.mp4"}  (NN = play
               order across the unique referenced files)
      notes  : {L2_segNN_slug -> "NN <title> 逐字稿", L3_... -> "NN <title> 整理稿",
                _HUB_<course> -> "00 目錄"}
      owners : {<embed filename> -> seg}  which segment's note embedded it first;
               used to disambiguate identical basenames across segments.
    """
    rank = {seg: i + 1 for i, seg in enumerate(order)}
    images, videos, notes, owners = {}, {}, {}, {}
    for seg in order:
        s = by[seg]; nn = rank[seg]; title = disp(s); seq = 0
        for kind in (['l2', 'l3'] if s.get('make_l3', True) else ['l2']):
            K = 'L2' if kind == 'l2' else 'L3'
            base = f"{K}_seg{seg:02d}_{s['slug']}"
            srcf = contained_path(course, K, base + ".md", what="segment note")
            if not os.path.exists(srcf):
                continue
            kindzh = "逐字稿" if kind == 'l2' else "整理稿"
            notes[base] = safe_fname(f"{nn:02d} {title} {kindzh}")
            with open(srcf, encoding="utf-8") as fh:
                md = fh.read()
            for m in EMBED_RE.finditer(md):
                fr = m.group(1)
                if fr in images:
                    continue  # already owned by an earlier segment (boundary clip)
                seq += 1
                ext = os.path.splitext(fr)[1].lower() or ".jpg"
                images[fr] = (f"s{nn:02d}-{seq:02d}{ext}" if A.publish     # plain ASCII addresses
                              else f"{nn:02d}_{zh_slug(title)}_{seq:02d}{ext}")
                owners[fr] = seg
    notes[os.path.splitext(HUB)[0]] = "00 目錄"
    # Friendly video names are titled after whichever segment "owns" (first
    # references) each file. The 全場總整理 overview segment sorts first
    # (display_order 0) but its files[] is the union of every clip in the
    # course — if it claimed ownership here, EVERY video in the course would
    # get renamed "NN_全場總整理.mp4", breaking the resumable-cache match
    # (output_ok looks for the OLD name) on any re-export where the raw
    # source no longer exists to re-encode under the new name (hit
    # 2026-08-04 on 3 already-delivered courses: media_src came back empty,
    # orphaning the correctly-named mp4s still sitting on disk). Content
    # segments claim ownership first; the overview only claims a file none
    # of them reference (shouldn't normally happen).
    firstseg, seen = {}, []
    content_order = [seg for seg in order if by[seg].get('slug') != 'overview']
    overview_order = [seg for seg in order if by[seg].get('slug') == 'overview']
    for seg in content_order + overview_order:
        for fn in by[seg].get('files', []):
            if fn not in firstseg:
                firstseg[fn] = seg; seen.append(fn)
    for i, fn in enumerate(seen, 1):
        videos[fn] = f"{i:02d}_{zh_slug(disp(by[firstseg[fn]]))}.mp4"
    return images, videos, notes, owners


def build_note_by_kindseg(note_map):
    """seg-number index (one L2 + one L3 per seg) so cross-links survive a wrong slug
    suffix in the source note (e.g. `[[L3_seg11_elbow-medial-ulnar-n]]` when the file
    is `...-nerve`)."""
    out = {}
    for b, fr in note_map.items():
        m = re.match(r'(L[23])_seg(\d+)_', b)
        if m:
            out[(m.group(1), int(m.group(2)))] = fr
    return out


# ── timecode citation grammar (see ts_block) ─────────────────────────────────
# Media extensions belong in one list: an audio-only session (recorder file plus
# photographed slides) cites `(錄音-240526_1119.mp3 03:23)`, and while mp3 was missing
# from this list those citations stayed dead plain text — with no error anywhere, since
# a non-match is indistinguishable from prose.
_MEDIA_EXT = (r'MTS|mts|mp4|MP4|mov|MOV|m2ts|M2TS|avi|AVI'
              r'|mp3|MP3|m4a|M4A|wav|WAV|aac|AAC')
# A parenthesised run containing a clock — a citation *candidate*; ts_block decides.
TS_BLOCK = re.compile(r'`?\(([^()`]*\d{1,2}:\d{2}[^()`]*)\)`?')
# One `[label] [approx] time` item. The filename may contain spaces and hyphens
# ("15 knee lat aspect 1_x264.mp4", "<speaker>-3-QA-00004.MTS") but never a separator —
# and ==never a colon==: without that exclusion the filename pattern happily swallows
# the preceding separator AND the preceding clock ("–06:31；00001.MTS" became one
# "filename"), producing pills pointing at videos that do not exist. Every separator
# TS_SEP accepts must therefore be excluded here, full-width punctuation included.
# The label may be any letter+digit code the note declares (V1 for video, A1 for an
# audio-only source) — an unknown one simply finds no file and the citation is left
# alone, which is what keeps medical prose like `(T2 05:30)` from becoming a link.
# Minutes run to three digits (a 100-minute clip is cited as `(V1 100:43)`); seconds
# must be a real 00–59 so that prose such as `(收縮壓 120:80)` cannot match.
TS_TOKEN = re.compile(r'(?:([A-Za-z]\d+)|([^,;/、；，→~–—:\n()]+?\.(?:' + _MEDIA_EXT + r')))?'
                      r'\s*(?:(⚠️?\s*approx|approx)\s*)?'
                      r'(\d{1,3}):([0-5]\d)(?::([0-5]\d))?')
# What may legally sit between two items (anything else means it is prose, not a citation)
TS_SEP = re.compile(r'^[\s,;/、；，→和及~\-–—]*$')
TS_RANGE = re.compile(r'[~\-–—]')      # this separator means "range", not "next item"
# A leading note before the first time — `(練習段 V1 00:09)`, `(seg06 V1 01:10)`,
# `(c00 14:17)`. It is kept verbatim in front of the pills; it must not itself contain
# a clock, so a trailing-prose case like `(見 V1 07:30 的說明)` still stays plain text.
TS_NOTE = re.compile(r'^[^:()]*$')
# `(V2 28:30-42)` — the range end abbreviated to seconds only, sharing the minute.
TS_TAIL_SECS = re.compile(r'^[~\-–—]([0-5]?\d)$')


def vmap_for(seg): return {f"V{i+1}": fn for i, fn in enumerate(by[seg]['files'])}
def secs(m, s): return int(m) * 60 + int(s)
def fmt_clock(t): return f"{int(t)//60:02d}:{int(t)%60:02d}"
def sectionid(kind, seg): return f"s{seg}-{'l2' if kind == 'l2' else 'l3'}"
def segid(seg): return f"s{seg}"


def resolve_link(t):
    t = t.strip()
    if t.startswith("_HUB"):
        return None  # hub not a panel in layout2
    m = re.match(r'L([23])_seg(\d+)_', t)
    return f"s{int(m.group(2))}-l{m.group(1)}" if m else None


DECLARED_ROW = re.compile(r'^\|\s*([A-Za-z]\d+)\s*\|\s*([^|]+?)\s*\|', re.M)
# The "原始檔案" cell is prose as often as not: "00001.MTS（04:39 起）",
# "`52 hydrodissection-De Q tunnel 1.mp4`", "<topic>-<speaker>-00009.MTS（檔名誤植…）".
# Take the filename and drop the commentary — feeding the whole cell in as data-file
# mints links to files that do not exist.
DECLARED_FILE = re.compile(r'^\s*`?\s*(.+?\.(?:' + _MEDIA_EXT + r'))\s*`?(?:\s|$|[（(])')


def declared_labels(md):
    """{label: filename} from the note's own `## 影片代號` table (V1/A1/…)."""
    m = re.search(r'##\s*影片代號.*?\n(.*?)(?=\n#|\Z)', md, re.S)
    if not m:
        return {}
    out = {}
    for lab, cell in DECLARED_ROW.findall(m.group(1)):
        fm = DECLARED_FILE.match(cell)
        if fm:
            out[lab] = fm.group(1)
    return out


def preprocess(md, seg):
    """Markdown -> HTML-ready markdown (frontmatter/callout/figure/highlight/wikilink/timestamp)."""
    md = re.sub(r'^---\n.*?\n---\n', '', md, count=1, flags=re.S)
    # drop production-only L2/L3 tier prefix from displayed headings ("# L3 總整理 …" -> "# 總整理 …")
    md = re.sub(r'^(#{1,3})\s*L[23]\s+', r'\1 ', md, flags=re.M)
    # strip the trailing "## 課程 Hub\n[[_HUB…]]" backlink section — not useful inside the HTML viewer
    md = re.sub(r'(?:\n-{3,}\s*)?\n#{1,3}\s*課程 Hub\b.*$', '\n', md, flags=re.S)
    vm = vmap_for(seg) if seg else {}
    # ==A note's own `## 影片代號` table outranks the positional V-map.== Positional
    # numbering assumes V1 is the segment's first file, but notes carry other label
    # schemes — an audio-only source is cited as `(A1 06:59)`, and some notes continue
    # the numbering across segments. Reading the table the note itself declares covers
    # both, and matches what add_overview_segment.py already treats as authoritative.
    vm.update(declared_labels(md))
    # A citation with no label at all can only be resolved when the segment leaves no
    # choice — exactly one media file. That covers a real batch case (a 137-citation
    # segment with a single clip) without ever guessing between candidates.
    seg_files = (by[seg]['files'] if seg and by.get(seg) else []) or []
    only_file = seg_files[0] if len(seg_files) == 1 else None
    # callout header -> bold line; append a blank quote line so a following "> - bullet" list is
    # NOT lazily absorbed into the title paragraph (pandoc would otherwise render bullets as inline text)
    md = re.sub(r'^> \[!(\w+)\]\s*(.*)$',
                lambda m: f"> **【{CALLOUT.get(m.group(1).lower(), m.group(1).upper())}】{m.group(2) or ''}**\n>",
                md, flags=re.M)
    def figure(m):
        fr = m.group(1)
        img = (f'<img class="fig" src="{escq(quote(IMG_URL_PREFIX + IMG_MAP.get(fr, fr), safe="/"))}"'
               f'{IMG_SIZE.get(fr, "")} alt="" loading="lazy">')
        t = FIG_TIME.get(fr)
        if t is None or not only_file:      # several clips: the figure's clip is not known here
            return img
        return (f'<a class="shot" href="#t={int(t)}" data-file="{escq(only_file)}" data-t="{int(t)}"'
                f' aria-label="播放 {fmt_clock(t)} 的畫面">{img}'
                f'<span class="shot-time" aria-hidden="true">{fmt_clock(t)}</span></a>')

    md = EMBED_RE.sub(figure, md)
    # 2026-09-07: the note convention (spec Step 3/4 "two-line caption", every delivered
    # course) is `![[img|600]]` with the `> caption` blockquote on the VERY NEXT line, no
    # blank line. pandoc's markdown keeps `blank_before_blockquote` on, so once the embed
    # has become an inline <img> the `>` lines are lazy paragraph continuation and ship
    # as literal `&gt;` glued to the image (32 in 2026-04-18, 340 in 2019-05-25 …).
    # Insert the blank line here so the caption renders as a real <blockquote>; notes
    # stay untouched and a caption that already has a blank line is unaffected.
    md = re.sub(r'(<(?:img class="fig"|a class="shot")[^\n]*>)\n(?=>)', r'\1\n\n', md)
    # inline prose mentions of a frame-id (e.g. "見 `c04_frame_0003.jpg`") -> friendly name
    md = re.sub(r'c\d+_frame_\d+(?:\.jpg)?',
                lambda m: IMG_MAP.get(m.group(0) if m.group(0).endswith('.jpg') else m.group(0) + '.jpg', m.group(0)), md)
    md = re.sub(r'==([^=]+)==', r'<mark>\1</mark>', md)

    def one_ts(fn, label, approx, disp, t):
        """Render one pill. `disp` is what the reader sees after the label
        (a single clock, or a range like `04:22–04:31`); `t` is where it jumps."""
        # Approx timestamps used to NOT match the old regex (the `⚠️approx` token sat
        # between the code and mm:ss) so they rendered as dead plain text. Now they become
        # clickable too, but carry data-time-source="approx" (dashed pill via viewer.css)
        # and a `~` prefix so the reader knows the time is only approximate.
        extra = ' data-time-source="approx" title="時間為約略值（agent 推估）"' if approx else ''
        # one recording in the whole course: "V1" on every pill says nothing
        lab = "" if len(MEDIA_REL) == 1 else label + " "
        # the play triangle is drawn by viewer.css: a "▶" character turns into an emoji on iPhones
        return (f'<a class="ts" data-file="{escq(fn)}" data-t="{t}" href="#t={t}"{extra}'
                f' aria-label="播放 {escq(lab)}{"約 " if approx else ""}{disp}">'
                f'{lab}{"~" if approx else ""}{disp}</a>')

    def ts_block(m):
        """Parse a whole `(...)` citation into one or more pills.

        Until 2026-08-07 this was a single 'one label + one time' regex, so anything
        an agent wrote as a range `(V1 04:22–04:31)`, a list `(V1 05:02, 06:13)` or a
        cross-clip pair `(V1 16:47, V2 00:00)` fell through as ==dead plain text, with
        no error anywhere== — and the bullet's data-time-source silently degraded to
        `inherited` (reusing the previous bullet's time). Batch audit over the 79
        delivered courses: 51 of them affected, 8,086 citations, and 7,118 of 27,177
        timed bullets (26%) mis-positioned because of it. Writing the format rule into
        the dispatch prompt fixes new courses (the two courses that were told scored 0);
        this fixes the ones already shipped, without touching a single note.

          `,` `;` `/` `、` = a list  -> one pill per time, each jumpable
          `-` `–` `~`     = a range -> ONE pill showing `04:22–04:31`, jumps to the start
                                       (the end has no target in the viewer; keeping the
                                        range visible preserves what the agent meant)

        A time with no label reuses the previous label *inside the same parentheses*.
        If the FIRST one has no label, the file is taken from the segment ONLY when the
        segment has exactly one media file (no choice = no guess); otherwise the whole
        citation is left alone — dead text beats a pill pointing at the wrong video.

        A leading note is kept: `(練習段 V1 00:09-00:26)`, `(c00 14:17)` render as
        `(練習段 ▶ V1 00:09–00:26)`. Trailing prose is still disqualifying, so
        `(見 V1 07:30 的說明)` stays plain text.
        """
        inner = m.group(1)
        # Fast path: the whole run is `<a filename the manifest knows> <time>`. Needed
        # because a filename may itself contain a list separator —
        # `case 3 - knee, elbow, wrist.mp4` is one real clip,
        # and the general grammar would read those commas as a list of times.
        whole = re.match(r'^\s*(.+?)\s+(\d{1,3}):([0-5]\d)\s*$', inner)
        if whole and MEDIA_REL and os.path.basename(whole.group(1)) in MEDIA_REL:
            fn = whole.group(1)
            return one_ts(fn, os.path.splitext(fn)[0], False,
                          f"{whole.group(2)}:{whole.group(3)}",
                          secs(whole.group(2), whole.group(3)))
        items, pos, lead = [], 0, ""
        for tm in TS_TOKEN.finditer(inner):
            gap = inner[pos:tm.start()]
            if not TS_SEP.match(gap):
                # only before the FIRST time may a gap be a note rather than a separator
                if not items and TS_NOTE.match(gap):
                    lead, gap = gap, ""
                else:
                    return m.group(0)     # real prose between times -> not a citation
            items.append((gap, tm))
            pos = tm.end()
        tail = inner[pos:]
        tail_secs = TS_TAIL_SECS.match(tail)   # `(V2 28:30-42)` -> ends at 28:42
        if not items or not (TS_SEP.match(tail) or tail_secs):
            return m.group(0)

        out, label, fn = [], None, None
        for gap, tm in items:
            v, fn_raw, approx, h_or_m, mm_or_ss, ss_opt = tm.groups()
            if v:
                fn, label = vm.get(v), v
            elif fn_raw:
                fn = fn_raw.strip()     # the filename pattern may absorb leading space
                label = os.path.splitext(fn)[0]
            elif label is None:
                if not only_file:
                    return m.group(0)     # more than one candidate -> don't guess
                fn, label = only_file, os.path.splitext(os.path.basename(only_file))[0]
            if not fn:
                return m.group(0)         # V-label with no entry in the V-map
            # ==Never mint a pill for a clip this course does not have== — whichever
            # route produced the filename (V-map, the note's declared table, the raw
            # citation, the lone-clip fallback). Some notes cite a camera number the
            # course renamed away; while those stayed dead text nobody noticed, but a
            # link that silently does nothing is worse. One gate for every route, so a
            # parsing slip anywhere downgrades to plain text instead of a broken link.
            if MEDIA_REL and os.path.basename(fn) not in MEDIA_REL:
                return m.group(0)
            if ss_opt is None:            # MM:SS
                t, disp = secs(h_or_m, mm_or_ss), f"{h_or_m}:{mm_or_ss}"
            else:                         # H:MM:SS
                t = int(h_or_m) * 3600 + secs(mm_or_ss, ss_opt)
                disp = f"{h_or_m}:{mm_or_ss}:{ss_opt}"
            # A range separator folds this time into the previous pill's label — but
            # ONLY within one file. `(00006.MTS 29:50–00007.MTS 01:25)` is a stretch
            # spanning two clips: folding it would show `29:50–01:25` and silently drop
            # the second filename, so each end keeps its own pill.
            if out and TS_RANGE.search(gap) and not (v or fn_raw):
                prev_fn, prev_label, prev_approx, prev_disp, prev_t = out[-1]
                out[-1] = (prev_fn, prev_label, prev_approx,
                           f"{prev_disp}–{disp}", prev_t)
                continue
            out.append((fn, label, bool(approx), disp, t))
        if tail_secs:                 # `28:30-42` -> show `28:30–28:42`
            fn_, lb, ap, disp_, t_ = out[-1]
            minute = disp_.rsplit("–", 1)[-1].split(":")[0]
            out[-1] = (fn_, lb, ap, f"{disp_}–{minute}:{int(tail_secs.group(1)):02d}", t_)
        return lead + " ".join(one_ts(*o) for o in out)

    # Candidate = any parenthesised run holding a clock. Whether it really IS a citation
    # is decided by ts_block (the whole run must parse as times + separators), so prose
    # like "(收縮壓 120:80)" is returned untouched.
    md = TS_BLOCK.sub(ts_block, md)

    def wl(m):
        sid = resolve_link(m.group(1)); a = m.group(2) or m.group(1)
        return f'<a class="nav" data-nav="{sid}">{esc(a)}</a>' if sid else esc(a)

    md = re.sub(r'\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|([^\]]+))?\]\]', wl, md)
    return md


def md2html(md, seg=None):
    # A unique temp file per fragment: the old fixed <tmp>/frag.md meant two
    # concurrent exports overwrote each other's input (and, on a shared temp dir,
    # anyone could pre-create that name).
    fd, tmp = tempfile.mkstemp(prefix="export_web_frag_", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(preprocess(md, seg))
        r = subprocess.run([PANDOC, "-f", "markdown+raw_html-yaml_metadata_block", "-t", "html",
                            "--wrap=none", tmp], capture_output=True, text=True, encoding="utf-8")
    finally:
        try:
            os.remove(tmp)  # our own scratch file, created two lines above
        except OSError:
            pass
    if r.returncode != 0:
        print(f"WARNING: pandoc failed on a fragment: "
              f"{(r.stderr or '').strip()[:300]}", file=sys.stderr)
    # pandoc runs with raw_html on (notes legitimately use <br>, <sup>, and the
    # pills/figures preprocess() emits), so its output is re-serialised through an
    # allowlist: a transcript that says "<script>" shows those characters as text.
    escaped = []
    frag = sanitize_fragment(r.stdout, escaped)
    if escaped:
        print(f"  [sanitize] seg{seg}: {len(escaped)} tag(s) not on the allowlist shown as "
              f"text: {', '.join(sorted(set(escaped))[:8])}", file=sys.stderr)
    return mark_callouts(frag)


def mark_callouts(frag):
    """A box that opens with a bold title gets a class: "info" for the note's explanations,
    "alert" for corrections and warnings. A plain quotation stays plain."""
    def f(m):
        kind = "info" if m.group(2) and m.group(2) not in CALLOUT_ALERT else "alert"
        return f'<blockquote class="{kind}">{m.group(1)}'
    return re.sub(r'<blockquote>(\s*<p><strong>(?:【([^】]{1,20})】)?)', f, frag)


def strip_tags(s):
    s = re.sub(r'<[^>]+>', '', s)
    s = html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


# ---------------------------------------------------------------------------
# Block-sync: wrap every <li> in a rendered section with sync metadata and emit
# the matching note_blocks. start_sec from the bullet's own a.ts; bullets without
# one inherit the previous block (time_source=inherited).
# ---------------------------------------------------------------------------

TS_LINK = re.compile(r'\s*<a class="ts".*?</a>', re.S)


def wrap_section(frag, seg, kind):
    """Inject data-sync-block attrs into each <li>; return (html, blocks). media_file is
    always the ORIGINAL source filename (stable key); remux indirection lives in media_src."""
    sid = sectionid(kind, seg)
    section_kind = "transcript_index" if kind == 'l2' else "summary_note"
    blocks = []
    state = {"n": 0, "file": None, "start": None, "from": None}

    def wrap(m):
        pos = m.end()
        nxt = re.search(r'<li[ >]|<ul|<ol|</li>', frag[pos:])
        window = frag[pos: pos + (nxt.start() if nxt else len(frag) - pos)]
        tsm = re.search(r'<a class="ts" data-file="([^"]+)" data-t="(\d+)"', window)
        if tsm:
            f0 = html.unescape(tsm.group(1)); st = int(tsm.group(2))
            src = "precise"; inh = None
            state["file"], state["start"], state["from"] = f0, st, None
        elif state["file"] is not None:
            f0, st = state["file"], state["start"]
            src = "inherited"; inh = state["from"]
        else:
            return m.group(0)  # bullet before any timestamp -> not synced
        state["n"] += 1
        bid = f"{sid}-b{state['n']:04d}"
        if src == "precise":
            state["from"] = bid
        blocks.append({
            "block_id": bid, "section_id": sid, "chapter_id": sid, "segment_id": segid(seg),
            "media_file": f0, "start_sec": float(st), "end_sec": None,
            "time_source": src, "inherited_from_block_id": inh,
            "text": strip_tags(TS_LINK.sub("", window)), "section_kind": section_kind, "source_order": state["n"],
        })
        a = (f' data-sync-block="{bid}" data-section-id="{sid}" data-chapter-id="{sid}"'
             f' data-segment-id="{segid(seg)}" data-file="{escq(f0)}" data-start="{st}"'
             f' data-end="" data-time-source="{src}"')
        return f'<li{a}>'

    return re.sub(r'<li>', wrap, frag), blocks


def move_ts_to_front(frag):
    """For L2 transcript bullets, move the first `<a class="ts">…</a>` to the START of each
    <li> content so the clickable timestamp sits at the sentence's left edge (easier to tap).
    Transcript lists are flat; skip any <li> that contains a nested list to stay safe. Only the
    DISPLAY order changes — sync blocks/text are untouched. The rest of the line is wrapped, so the
    page can keep the times in a column of their own."""
    def f(m):
        open_tag, body = m.group(1), m.group(2)
        if '<ul' in body or '<ol' in body:
            return m.group(0)
        tsm = re.search(r'\s*<a class="ts".*?</a>', body, flags=re.S)
        if not tsm:
            return m.group(0)
        ts = tsm.group(0).strip()
        rest = (body[:tsm.start()] + body[tsm.end():]).strip()
        return f'{open_tag}{ts} <div class="line">{rest}</div>'
    return re.sub(r'(<li[^>]*>)(.*?)(?=</li>)', f, frag, flags=re.S)


def compute_end(blocks):
    """end_sec = next block's start in the same media_file within the same section; last +45s cap."""
    by_key = {}
    for b in blocks:
        by_key.setdefault((b["section_id"], b["media_file"]), []).append(b)
    for grp in by_key.values():
        grp.sort(key=lambda b: b["start_sec"])
        for i, b in enumerate(grp):
            b["end_sec"] = grp[i + 1]["start_sec"] if i + 1 < len(grp) else b["start_sec"] + 45.0
    # write data-end back is optional; the JS reads end_sec from TIMELINE, not the DOM


# ---------------------------------------------------------------------------
# Render every section once (raw pandoc frag), cached; wrapping is mapper-specific.
# raw_frag / sec_meta / present are filled by render_sections() from main().
# ---------------------------------------------------------------------------
raw_frag = {}          # sid -> raw pandoc html
sec_meta = {}          # sid -> (seg, kind)
present = set()        # sids that exist


def render_sections():
    for seg in ORDER:
        s = by[seg]
        for kind in (['l2', 'l3'] if s.get('make_l3', True) else ['l2']):
            K = 'L2' if kind == 'l2' else 'L3'
            srcf = contained_path(COURSE, K, f"{K}_seg{seg:02d}_{s['slug']}.md", what="segment note")
            if not os.path.exists(srcf):
                continue
            sid = sectionid(kind, seg)
            with open(srcf, encoding="utf-8") as fh:
                raw_frag[sid] = md2html(fh.read(), seg)
            sec_meta[sid] = (seg, kind)
            present.add(sid)


# Slide-search filters (calibrated 2026-08-03 on 3 real courses: a hands-on
# workshop must yield ~nothing — its VLM summaries are per-scene "Instructor
# palpating…" noise and its OCR is ultrasound-machine UI overlay — while a
# didactic course must keep nearly every text slide):
#   OCR path    — needs ≥14 "wordy" chars (letter-words/CJK runs, so device
#                 overlays like "ML6-15 FR 9.0" don't qualify) AND a frame not
#                 typed as a live scene. Workshop 2598→82, didactic 241/328 kept.
#   VLM path    — one_line_summary only for deliberate information graphics
#                 (table/flowchart/diagram/…), never for scene descriptions.
_SLIDE_INFO_GFX = {"table", "flowchart", "diagram", "algorithm", "chart"}
_SLIDE_SCENE = {"ultrasound", "decorative"}


def _wordy_chars(t):
    """Chars in letter-words (≥3) and CJK runs (≥2) — the 'reads like language'
    signal that machine-UI OCR fragments lack."""
    n = sum(len(w) for w in re.findall(r"[A-Za-z]{3,}", t))
    n += sum(len(r) for r in re.findall(r"[㐀-鿿]{2,}", t))
    return n


def _slide_text(g):
    """Search corpus for one grounded slide, or '' when the frame is a live scene /
    carries no language: real OCR text (Stage B2 clean_text over Stage B
    quick_text) for text-bearing slides, VLM one-line summary for labeled
    information graphics."""
    ocr = g.get("ocr") or {}
    vlm = g.get("vlm_signals") or {}
    cts = set(vlm.get("content_type") or [])
    text = str(ocr.get("clean_text") or "").strip() or str(ocr.get("quick_text") or "").strip()
    if text and _wordy_chars(text) >= 14 and not (cts & _SLIDE_SCENE):
        pass
    elif cts & _SLIDE_INFO_GFX:
        text = str(vlm.get("one_line_summary") or "").strip()
    else:
        return ""
    return re.sub(r"\s+", " ", text).strip()[:240]


def build_slide_blocks():
    """Slide-layer search entries from clips/*/slides_grounded.json (Stage E output).

    The transcript layer only knows what was SAID; terms that appear solely ON a
    slide (a table header, a classification name) are invisible to note-block
    search. This walks every manifest clip's grounding file and emits one entry
    per canonical slide with any text signal. No image is copied: a search hit
    jumps the player to the slide's own display window, so the slide is on screen
    in the video itself. Courses without grounding files (pre-pipeline imports)
    yield [] and nothing changes.
    """
    out = []
    for c in (MANIFEST.get("clips") or []):
        src, name = c.get("src"), c.get("name")
        if not src or not name:
            continue
        gpath = os.path.join(COURSE, "clips", name, "slides_grounded.json")
        if not os.path.isfile(gpath) and len(MANIFEST["clips"]) == 1:
            gpath = os.path.join(COURSE, "slides_grounded.json")     # a single talk keeps it at the top
        if not os.path.isfile(gpath):
            continue
        try:
            with open(gpath, encoding="utf-8") as fh:
                grounded = json.load(fh)
        except (OSError, ValueError) as e:
            print(f"WARNING: unreadable {gpath}: {e} — slide search skips this clip",
                  file=sys.stderr)
            continue
        if isinstance(grounded, dict):
            grounded = next((v for v in grounded.values() if isinstance(v, list)), [])
        media_file = os.path.basename(src)
        idx = c.get("idx", 0)
        prev_text = None
        for g in grounded:
            if not isinstance(g, dict):
                continue
            if not (g.get("dedup") or {}).get("is_canonical", True):
                continue
            if g.get("no_audio"):      # never on screen in the recording: nowhere to jump to
                continue
            text = _slide_text(g)
            if not text or text == prev_text:   # scene-dedup survivors can still repeat text
                continue
            prev_text = text
            out.append({
                "media_file": media_file,
                "start_sec": float(g.get("timestamp_start") or 0),
                "end_sec": float(g.get("timestamp_end") or 0) or None,
                "frame": f"c{idx:02d}_{g.get('filename', '')}",
                "text": text,
            })
    out.sort(key=lambda s: (s["media_file"], s["start_sec"]))
    return out


def seg_number(seg):
    """What the page calls this segment: 1..N in play order. The whole-talk overview has no
    number, so "共 10 段" ends at 10."""
    talks = [x for x in ORDER if by[x].get("slug") != "overview"]
    return str(talks.index(seg) + 1) if seg in talks else ""


def build_timeline(src_resolver):
    """Return (sections_wrapped: {sid:html}, timeline_dict).
    src_resolver(filename) -> relative URL for that source video, or None to fall back to
    media_root. Used to point remuxed clips at 媒體/影片/<friendly>.mp4 while keeping
    media_file = the original filename."""
    sections_wrapped, all_blocks, chapters = {}, [], []
    for sid, (seg, kind) in sec_meta.items():
        h, blocks = wrap_section(raw_frag[sid], seg, kind)
        if kind == 'l2':
            h = move_ts_to_front(h)
        sections_wrapped[sid] = h
        all_blocks.extend(blocks)
    compute_end(all_blocks)
    # chapters: one per section
    for sid, (seg, kind) in sec_meta.items():
        bl = [b for b in all_blocks if b["section_id"] == sid]
        if not bl:
            continue
        st = min(b["start_sec"] for b in bl); en = max(b["end_sec"] for b in bl)
        chapters.append({
            "chapter_id": sid, "section_id": sid,
            "title": f"{'逐字稿索引' if kind == 'l2' else '總整理'} — seg{seg:02d} {disp(by[seg])}",
            "group": region(by[seg]), "section_kind": ("transcript_index" if kind == 'l2' else "summary_note"),
            "source_order": order(by[seg]), "media_file": bl[0]["media_file"],
            "start_sec": st, "end_sec": en,
            "first_block_id": bl[0]["block_id"], "block_count": len(bl),
        })
    # media_parts (original filenames) + media_src (per-file URL when resolver overrides)
    seen, media_parts, media_src = set(), [], {}
    for seg in ORDER:
        for fn in by[seg].get('files', []):
            if fn in seen:
                continue
            seen.add(fn)
            url = src_resolver(fn)
            if url and not is_safe_relative_url(url, allow_parent=True):
                # media must resolve beside the page; a scheme/absolute path from the
                # manifest would never play from a copied course and is refused by
                # the page's CSP anyway — say so instead of shipping a dead link.
                print(f"  ⚠️ media_src for {fn!r} is not a relative path ({url!r}) — "
                      "falling back to media_root", file=sys.stderr)
                url = None
            media_parts.append({"file": fn, "relative_path": url or fn, "exists": True, "duration_sec": None})
            if url:
                media_src[fn] = url
    # segments
    segments = []
    for seg in ORDER:
        s = by[seg]
        l2 = sectionid('l2', seg); l3 = sectionid('l3', seg)
        rep = l2 if l2 in present else (l3 if l3 in present else None)
        if not rep:
            continue
        summ = l3 if (s.get('make_l3', True) and l3 in present) else ""
        anchor = next((b for b in all_blocks if b["section_id"] == (summ or rep)), None)
        if anchor is None:
            anchor = next((b for b in all_blocks if b["section_id"] == rep), None)
        rep_ch = next((c for c in chapters if c["chapter_id"] == rep), None)
        sids = [x for x in (summ, rep) if x]
        # total duration = Σ over each media_file of (max end − min start) across this seg's blocks
        # (L2+L3 union per file) → correctly totals a seg spanning V1/V3/V4. NOTE: derived from
        # timestamped bullets only, so a clip with no speech/no timestamp is NOT counted (we accept
        # this minor under-count; using whole-file ffprobe would OVER-count files shared by 2 segs).
        seg_blocks = [b for b in all_blocks if b["segment_id"] == segid(seg)]
        _bf = {}
        for b in seg_blocks:
            _bf.setdefault(b["media_file"], []).append(b)
        duration_sec = sum(max(x["end_sec"] for x in g) - min(x["start_sec"] for x in g)
                           for g in _bf.values()) if _bf else 0.0
        span = segment_span(s)
        segments.append({
            "range_start": span[0] if span else None, "range_end": span[1] if span else None,
            "has_transcript": l2 in present, "is_overview": s.get("slug") == "overview",
            "segment_id": segid(seg), "segment_number": seg_number(seg), "title": disp(s),
            "group": region(s), "group_label": region(s).upper(), "source_order": order(s),
            "media_file": anchor["media_file"] if anchor else (rep_ch["media_file"] if rep_ch else ""),
            "start_sec": anchor["start_sec"] if anchor else (rep_ch["start_sec"] if rep_ch else 0.0),
            "end_sec": rep_ch["end_sec"] if rep_ch else 0.0,
            "duration_sec": round(span[1] - span[0] if span else duration_sec, 1),
            "media_files": list(by[seg].get('files', [])),
            "summary_section_id": summ, "replay_section_id": rep,
            "summary_first_block_id": next((b["block_id"] for b in all_blocks if b["section_id"] == summ), None) if summ else None,
            "replay_first_block_id": next((b["block_id"] for b in all_blocks if b["section_id"] == rep), None),
            "section_ids": sids,
        })
    timeline = {
        "schema_version": SCHEMA_VERSION, "viewer_version": VIEWER_VERSION,
        "profile": "interactive_html", "layout": "segment-drawer-right",
        "course": COURSE_NAME, "date": COURSE_DATE,
        "media_root": ".", "media_root_relative_to_html": ".", "media_src": media_src,
        "media_parts": media_parts, "chapters": chapters, "segments": segments,
        "note_blocks": all_blocks, "slide_blocks": build_slide_blocks(),
        "jump_links": [], "package_profile": "interactive_html",
        "media_online": MEDIA_ONLINE, "captions": CAPTIONS,
    }
    return sections_wrapped, timeline


# ---------------------------------------------------------------------------
# Page assembly
# ---------------------------------------------------------------------------
def read_asset(name):
    path = os.path.join(ASSET_DIR, name)
    if not os.path.isfile(path):
        print(f"ERROR: viewer asset missing: {path}\n"
              "  The layout2 viewer assets ship next to this script "
              "(scripts/layout2/); the export cannot build a page without them.",
              file=sys.stderr)
        sys.exit(2)
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def render_panels(sections_wrapped, kind):
    cls = "summary-section" if kind == 'l3' else "replay-section"
    skind = "summary_note" if kind == 'l3' else "transcript_index"
    out = []
    for seg in ORDER:
        sid = sectionid(kind, seg)
        if sid not in sections_wrapped:
            continue
        out.append(f'<section id="{sid}" class="note-panel {cls}" data-section-kind="{skind}" '
                   f'data-segment-id="{segid(seg)}">{sections_wrapped[sid]}</section>')
    return "\n".join(out)


def segment_span(s):
    """(start, end) in seconds from a one-file segment's own `time` ("02:12–04:48"), or None.
    Timestamped bullets only tell where a note begins, so a length summed from them runs on
    into the next segment."""
    m = re.fullmatch(r"\s*(?:(\d+):)?(\d{1,3}):([0-5]\d)\s*[–—~-]\s*(?:(\d+):)?(\d{1,3}):([0-5]\d)\s*",
                     str(s.get("time") or ""))
    if not m or len(s.get("files") or []) != 1:
        return None
    n = [int(x or 0) for x in m.groups()]
    a, b = n[0] * 3600 + n[1] * 60 + n[2], n[3] * 3600 + n[4] * 60 + n[5]
    return (a, b) if b > a else None


def play_from(s):
    """Where opening a segment starts the recording: its own start, not its first timed note."""
    return s["range_start"] if s["range_start"] is not None and not s["is_overview"] else s["start_sec"]


def render_drawer(timeline):
    seg_by_id = {s["segment_id"]: s for s in timeline["segments"]}
    cards, cur = [], None
    for seg in ORDER:
        s = seg_by_id.get(segid(seg))
        if not s:
            continue
        grp = s["group_label"] or ""
        if grp != cur:
            cur = grp
            if cur and not s["is_overview"]:
                cards.append(f'<div class="segment-group">{esc(cur)}</div>')
        dur = 0 if s["is_overview"] else s.get("duration_sec") or 0
        cards.append(
            f'<button class="segment-card" type="button" data-segment-id="{s["segment_id"]}" '
            f'data-file="{escq(s["media_file"])}" data-t="{play_from(s)}">'
            f'<span class="segment-number">{esc(s["segment_number"]) or icon("star")}</span>'
            f'<span class="segment-title">{esc(s["title"])}</span>'
            f'<span class="segment-meta">{fmt_clock(dur) if dur else ""}<span class="seen-mark" hidden>看過</span></span></button>')
    return "\n".join(cards) + render_credit("drawer")


def render_home(timeline):
    """The cover: what this is, one button to start, then the segments and (built by viewer.js from
    the notes themselves) every screenshot. Shown via body.home-view."""
    segs = timeline["segments"]
    first_summary, thumbs = {}, {}
    for sid, (seg, kind) in sec_meta.items():
        m = re.search(r'<img class="fig" src="([^"]+)"', raw_frag[sid])
        if m and (kind == "l3" or segid(seg) not in thumbs):
            thumbs[segid(seg)] = m.group(1)
    for b in timeline["note_blocks"]:
        if b["section_kind"] == "summary_note":
            first_summary.setdefault(b["segment_id"], b.get("text", ""))
    talks = [s for s in segs if not s["is_overview"]]
    rows, cur = [], None
    for s in talks:
        grp = s["group_label"] or ""
        if grp != cur:
            cur = grp
            if cur:
                rows.append(f'<h2 class="home-group">{esc(cur)}</h2>')
        gist = first_summary.get(s["segment_id"], "")
        if len(gist) > 90:
            gist = gist[:90] + "…"
        dur = s.get("duration_sec") or 0
        durtxt = f'<span class="home-dur">{fmt_clock(dur)}</span>' if dur else ""
        pic = (f'<img src="{thumbs[s["segment_id"]]}" alt="" loading="lazy">'
               if s["segment_id"] in thumbs else "")
        rows.append(
            f'<button class="home-card" type="button" data-segment-id="{s["segment_id"]}" '
            f'data-file="{escq(s["media_file"])}" data-t="{play_from(s)}">'
            + (f'<span class="home-thumb">{pic}{durtxt}</span>' if thumbs else "")
            + f'<span class="home-card-text"><span class="home-title"><span class="home-num">{esc(s["segment_number"])}</span>'
            f'{esc(s["title"])}</span><span class="home-gist">{esc(gist)}</span>'
            f'<span class="home-foot">{"" if thumbs else durtxt}<span class="seen-mark" hidden>{icon("check")}看過</span></span></span></button>')
    facts = [x for x in (esc(COURSE_DATE),
                         f"影片 {fmt_clock(max(s['range_end'] or 0 for s in segs))}"
                         if len(timeline["media_parts"]) == 1 and segs and all(s["range_end"] for s in segs) else "",
                         f"{len(talks)} 段") if x]
    over = next((s for s in segs if s["is_overview"]), None)
    cover = (over and thumbs.get(over["segment_id"])) or next((thumbs[s["segment_id"]] for s in talks
                                                              if s["segment_id"] in thumbs), None)
    overview = (f'<button class="btn ghost home-card is-overview" type="button" data-segment-id="{over["segment_id"]}" '
                f'data-file="{escq(over["media_file"])}" data-t="{over["start_sec"]}">先看{esc(over["title"])}</button>') if over else ""
    notice = f'<p class="home-notice">{esc(CREDIT["notice"])}</p>' if CREDIT.get("notice") else ""
    unchecked = slide_note_line(COURSE)       # slide text nobody compared with its slide
    if unchecked:
        notice += f'<p class="home-notice slide-check">{esc(unchecked[0])}</p>'
    return (f'<section id="home" class="note-panel home-panel"><div class="home-hero{"" if cover else " no-cover"}">'
            + (f'<button class="home-cover" type="button" data-watch tabindex="-1" aria-hidden="true">'
               f'<img src="{cover}" alt=""></button>' if cover else "")
            + f'<div class="home-intro"><h1 class="home-course">{esc(COURSE_NAME)}</h1>'
            f'<div class="home-sub">{type_badge_html()}{" · ".join(facts)}</div>'
            f'<p class="home-how">{how_line()}</p>'
            f'<div class="home-actions"><button class="btn" id="home-start" type="button" data-watch>{icon("play")}'
            f'<span id="home-start-label">從第 1 段開始看</span></button>{overview}</div>{notice}'
            f'<div class="home-progress" id="home-progress" hidden><span id="home-progress-text"></span>'
            f'<button class="text-btn" id="home-restart" type="button">從頭開始</button></div></div></div>'
            f'<div class="seg-ctl home-tabs" id="home-tabs" hidden><button type="button" data-home-tab="list" aria-pressed="true">分段看</button>'
            f'<button type="button" data-home-tab="figs" aria-pressed="false">只看截圖</button></div>'
            f'<div class="home-grid{"" if thumbs else " no-thumbs"}" id="home-list">{"".join(rows)}</div>'
            f'<div class="home-figs" id="home-figs" hidden></div>{render_credit()}</section>')


def how_line():
    return "點一條筆記或一張截圖，影片就跳到那一秒。" if IMG_MAP and FIG_TIME else "點一條筆記，影片就跳到那一秒。"


def render_credit(where="home"):
    """Who made the recording, under which licence, that this page changed it, and who made the notes."""
    made = f"<p>筆記製作：{esc(AUTHOR)}</p>" if AUTHOR else ""
    if not CREDIT:
        return f'<div class="credit"{"" if where == "drawer" else " id=" + chr(34) + "credit" + chr(34)}>{made}</div>' if made else ""
    ext = 'target="_blank" rel="noopener"'
    title, author = esc(CREDIT.get("title", "")), esc(CREDIT.get("author", ""))
    link = CREDIT.get("page_url", "")
    if link.startswith("https://"):
        title = f'<a href="{escq(link)}" {ext}>{title or "原影片"}</a>'
    lic = esc(CREDIT.get("license", ""))
    if lic and CREDIT.get("license_url"):
        lic = f'<a href="{escq(CREDIT["license_url"])}" {ext}>{lic}</a>'
    if where == "drawer":
        return (f'<div class="credit"><p>影片：{author or title}{"｜" + lic if lic else ""}</p>{made}</div>')
    parts = [f"原影片：{title}"] + ([author] if author else []) + ([f"授權 {lic}"] if lic else [])
    changes = f'<p>{esc(CREDIT["changes"])}</p>' if CREDIT.get("changes") else ""
    return f'<div class="credit" id="credit"><p>{"｜".join(parts)}</p>{changes}{made}</div>'


ICONS = {   # 24x24 line icons, drawn for this page
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
    "more": '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3.4"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "next": '<path d="M9 5l7 7-7 7"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "play": '<path d="M8 5l11 7-11 7z" fill="currentColor"/>',
    "pause": '<path d="M8 5v14M16 5v14" stroke-width="3.6"/>',
    "rewind": '<path d="M5 5v5h5"/><path d="M5.6 10a7.5 7.5 0 1 1-1 5"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "star": '<path d="M6 4h12v16l-6-4-6 4z"/>',
}


PAGE_ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><path fill="#1f3864" d="M0 0h32v32H0z"/>'
             '<path fill="#fff" d="M6 8l9 8-9 8zM18 9h9v3h-9zM18 15h9v3h-9zM18 21h6v3h-6z"/></svg>\n')


def icon(name):
    return f'<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'


def head_meta():
    """The page icon, and the link-preview tags of a published page."""
    page_icon = f'<link rel="icon" href="{escq(quote(ICON_URL, safe="/"))}" type="image/svg+xml">'
    if not A.publish:
        return page_icon
    d, url = escq(A.description), escq(A.site_url)
    t = escq(COURSE_NAME)
    out = [page_icon,
           f'<meta name="description" content="{d}">' if d else "",
           f'<meta property="og:title" content="{t}">', '<meta property="og:type" content="article">',
           '<meta property="og:locale" content="zh_TW">',
           f'<meta property="og:description" content="{d}">' if d else ""]
    if url:
        out += [f'<link rel="canonical" href="{url}">', f'<meta property="og:url" content="{url}">']
        if A.og_image:
            out += [f'<meta property="og:image" content="{url}media/og{OG_EXT}">',
                    '<meta name="twitter:card" content="summary_large_image">']
    return "".join(out)


def make_page(sections_wrapped, timeline, media_root):
    timeline = dict(timeline)
    timeline["media_root"] = media_root
    timeline["media_root_relative_to_html"] = media_root
    summary_panels = render_panels(sections_wrapped, 'l3')
    replay_panels = render_panels(sections_wrapped, 'l2')
    drawer = render_drawer(timeline)
    home_panel = render_home(timeline)
    back = ""
    if A.parent_link and is_safe_link(A.parent_link[0]):
        back = (f'<a class="ph-btn ph-back" id="parent-link" href="{escq(A.parent_link[0])}">'
                f'{icon("back")}<span>{esc(A.parent_link[1])}</span></a>')
    csp = csp_sources(MEDIA_ONLINE.values())
    # json_for_script: a transcript line reading "</script>" must not end the element.
    script = f"const TIMELINE = {json_for_script(timeline)};\n{JS_LOGIC}"
    seg_end = (f'<nav class="seg-end" aria-label="上一段與下一段">'
               f'<button class="seg-next" type="button" data-seg-step="1"><span><small>下一段</small><b></b></span>{icon("next")}</button>'
               f'<button class="text-btn seg-prev" type="button" data-seg-step="-1">{icon("back")}<span>上一段</span></button></nav>')
    body = f"""<body class="mode-summary home-view drawer-closed">
<header class="page-head">
  {back}<button class="ph-btn ph-back" id="home-btn" data-go-home type="button">{icon("back")}<span>目錄</span></button>
  <button class="ph-where" id="drawer-toggle" data-toggle-drawer type="button" aria-expanded="false" aria-controls="segment-drawer">
    <span class="ph-title">{esc(COURSE_NAME)}</span>
    <span class="ph-seg"><span id="segment-title">段落</span>{icon("down")}</span>
  </button>
  <div class="ph-search" id="search-box">
    <label class="ph-field">{icon("search")}<input class="ph-search-input" id="search-input" type="search" placeholder="搜尋筆記和逐字稿" aria-label="搜尋筆記和逐字稿，中英文都可以" autocomplete="off" spellcheck="false" enterkeyhint="search"></label>
    <button class="ph-btn" id="search-cancel" type="button">取消</button>
    <div class="search-results" id="search-results"></div>
  </div>
  <button class="ph-btn" id="search-toggle" type="button" aria-label="搜尋">{icon("search")}</button>
  <button class="ph-btn" id="more-toggle" type="button" aria-expanded="false" aria-controls="more-menu">{icon("more")}<span>更多</span></button>
</header>
<div class="app-v3" data-layout="segment-drawer-right">
  <section class="video-pane" id="video-pane" aria-label="影片">
    <div class="float-bar" id="float-bar">
      <span class="drag-handle" id="drag-handle">按住這裡移動</span>
      <button class="control-button" id="video-min-toggle" data-toggle-min type="button">縮小</button>
      <button class="control-button" data-toggle-float type="button">放回原位</button>
    </div>
    <div class="player-box" id="player-box"><video id="player" controls playsinline preload="metadata"></video>
      <button class="player-poster" id="player-poster" type="button" hidden><span class="poster-play">{icon("play")}<span id="poster-label">播放</span></span></button>
      <p class="player-missing" id="player-missing" hidden></p></div>
    <div class="caption" id="caption" aria-live="off" hidden></div>
    <div class="controls" id="controls">
      <button id="play-main" class="btn" type="button">{icon("play")}<span id="play-main-label">播放影片</span></button>
      <button id="rewind" class="control-button" type="button">{icon("rewind")}<span>倒退 5 秒</span></button>
      <button id="play-toggle" class="control-button" type="button">{icon("play")}{icon("pause")}<span id="play-toggle-label">播放</span></button>
      <button id="caption-toggle" class="control-button" type="button" hidden><b id="caption-mode">中＋原文</b><span>字幕</span></button>
      <button id="video-collapse" class="control-button narrow-only" data-toggle-min type="button">{icon("up")}<span id="video-collapse-label">收起影片</span></button>
    </div>
    <div class="now" id="now" hidden></div>
    <nav class="seg-map" id="seg-map" aria-label="整支影片的進度" hidden><div class="seg-map-head"><span id="seg-map-text"></span></div>
      <div class="seg-map-row"><button class="control-button" type="button" data-seg-step="-1">{icon("back")}<span>上一段</span></button>
      <div class="seg-map-bars" id="seg-map-bars"></div>
      <button class="control-button" type="button" data-seg-step="1"><span>下一段</span>{icon("next")}</button></div></nav>
    <span class="rz nw" data-corner="nw"></span><span class="rz ne" data-corner="ne"></span>
    <span class="rz sw" data-corner="sw"></span><span class="rz se" data-corner="se"></span>
  </section>
  <div class="col-resizer" id="col-resizer" title="拖曳調整寬度"></div>
  <main class="note-workspace">
    <div class="note-toolbar">
      <div class="seg-ctl modebar">
        <button type="button" data-mode="summary" aria-pressed="true">筆記</button>
        <button type="button" data-mode="replay" aria-pressed="false">逐字稿</button>
      </div>
      <p class="hint" id="hint">{how_line()}</p>
    </div>
    <div class="split-notes">
      <section class="note-half summary-pane" id="summary-pane">
        <div class="pane-label">筆記</div>
        <div id="summary-empty" class="empty-panel">這一段沒有整理好的筆記，請看逐字稿。</div>
        {home_panel}
        {summary_panels}
        {seg_end}
      </section>
      <div class="split-resizer" id="split-resizer" title="拖曳調整高度"></div>
      <section class="note-half replay-pane" id="replay-pane">
        <div class="pane-label">逐字稿</div>
        <div id="replay-empty" class="empty-panel">這一段沒有逐字稿。</div>
        {replay_panels}
        {seg_end}
      </section>
    </div>
    <button class="follow-pill" id="follow-pill" type="button" hidden>回到正在講的地方</button>
  </main>
  <aside class="segment-drawer sheet" id="segment-drawer" aria-label="所有段落">
    <div class="sheet-head"><strong>所有段落</strong><button class="text-btn" type="button" data-close-sheet>關閉</button></div>
    {drawer}
  </aside>
</div>
<div class="scrim" id="scrim"></div>
<section class="more-menu sheet" id="more-menu" role="dialog" aria-label="更多">
  <div class="sheet-head"><strong>更多</strong><button class="text-btn" type="button" data-close-sheet>關閉</button></div>
  <button class="row lesson-only" id="copy-link" type="button">複製這一秒的連結</button>
  <a class="row lesson-only" id="open-source" target="_blank" rel="noopener" hidden>到 YouTube 看這一秒</a>
  <button class="row switch lesson-only" id="toggle-scroll" type="button" role="switch" aria-checked="true"><span>筆記跟著影片走</span><i></i></button>
  <button class="row switch lesson-only wide-only" id="split-toggle" type="button" role="switch" aria-checked="false"><span>筆記和逐字稿一起看</span><i></i></button>
  <button class="row switch lesson-only wide-only" id="video-float-toggle" data-toggle-float type="button" role="switch" aria-checked="false"><span>影片縮成小視窗</span><i></i></button>
  <div class="row"><span>字的大小</span><span class="stepper"><button id="font-dec" type="button">小一點</button><button id="font-inc" type="button">大一點</button></span></div>
  <div class="row"><span>畫面顏色</span><span class="seg-ctl" id="theme-toggle"><button type="button" data-theme-set="auto">自動</button><button type="button" data-theme-set="light">淺色</button><button type="button" data-theme-set="dark">深色</button></span></div>
  <p class="row keys lesson-only">鍵盤：空白鍵播放或暫停，左右鍵前後 5 秒，N 下一條，P 上一條，/ 搜尋</p>
</section>
<div class="toast" id="toast" role="status"></div>
<script>{script}</script>
</body>"""
    # CSP pins the one inline script by hash and allows no network fetches, so
    # markup that slips past sanitize_fragment still cannot run or phone home.
    return (f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
            f'{csp_meta(script, frame_src=csp["frame"], media_src=csp["media"])}'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(COURSE_NAME)} — 影片筆記整合</title>{head_meta()}<style>{CSS}</style></head>\n{body}\n</html>')


# ---------------------------------------------------------------------------
# Image source resolution
# ---------------------------------------------------------------------------
_IMG_INDEX = None   # basename -> [full paths], lazily walked over the whole course work dir
_IMG_AMBIGUOUS = []  # basenames that resolved to several DIFFERENT images (fatal, reported by check_embeds)


def _file_digest(path):
    """Content hash — two candidates with the same bytes are not a real ambiguity."""
    h = hashlib.md5()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return path  # unreadable: treat as its own distinct content
    return h.hexdigest()


def _seg_context_tokens(seg):
    """Path fragments that mark a file as belonging to this segment."""
    s = by.get(seg) or {}
    toks = {f"seg{seg:02d}", f"seg{seg}"}
    if s.get("slug"):
        toks.add(str(s["slug"]))
    for fn in s.get("files", []) or []:
        toks.add(os.path.splitext(os.path.basename(fn))[0])
    return {t.lower() for t in toks if t}


def resolve_image_src(fr, seg=None):
    """Locate an embedded image on disk. Fast path: the FIGURE_ROOTS in order —
    `figures/` then `_L1/figures/` (build_L1 writes the latter; the former was the
    only root checked until 2026-08-05, so on every course built by the batch
    pipeline the fast path could never hit and every embed fell through to the walk).
    Fallback (WP1-1): a one-time recursive walk of the course work dir so non-frame
    embeds (PDF pages under _decks/, page images under _seg/clips/*/frames, etc.)
    resolve too.

    ==Basename collisions across figure generations are FATAL, not a coin flip.==
    Embeds are basename-only. A course whose manifest was reordered has two
    generations of `cNN_frame_XXXX.jpg` on disk (old numbering in `_L1/_stale_figures`,
    new in `_L1/figures`) and the SAME basename then means two DIFFERENT pictures.
    The old behaviour picked one — silently when segment context happened to scope it,
    with a warning otherwise — and shipped 124 wrong-but-plausible figures on
    US-nerve-track (2026-08-05) under a green `all embeds mapped + copied ✓`.
    Now: identical bytes → fine; different bytes → say so and refuse to guess
    (returns None, so check_embeds fails the export loudly).
    """
    global _IMG_INDEX
    for _root in FIGURE_ROOTS:
        try:
            p = contained_path(_root, fr, what="image embed")
        except UnsafePathError as e:
            print(f"ERROR: refusing embed ![[{fr}]] — {e}", file=sys.stderr)
            return None
        if os.path.exists(p):
            return p
    if _IMG_INDEX is None:
        idx = {}
        exts = (".jpg", ".jpeg", ".png", ".webp")
        for root, _dirs, files in os.walk(COURSE):
            for f in files:
                if f.lower().endswith(exts):
                    idx.setdefault(f, []).append(os.path.join(root, f))
        _IMG_INDEX = idx
    cands = sorted(_IMG_INDEX.get(fr) or [])
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]

    # Same bytes under several paths is not an ambiguity — collapse before judging.
    by_digest = {}
    for c in cands:
        by_digest.setdefault(_file_digest(c), []).append(c)
    if len(by_digest) == 1:
        return cands[0]

    toks = _seg_context_tokens(seg) if seg is not None else set()
    scoped = [c for c in cands if any(t in c.lower() for t in toks)] if toks else []
    if len(scoped) == 1:
        # Legitimate case: generic names (page_001.png) repeated per segment dir.
        # Still noisy on purpose — this used to resolve silently.
        print(f"WARNING: {fr} matches {len(cands)} DIFFERENT images; using the one "
              f"scoped to seg{seg:02d}: {scoped[0]}\n"
              + "".join(f"           candidate: {c}\n" for c in cands), file=sys.stderr)
        return scoped[0]

    _IMG_AMBIGUOUS.append(fr)
    print(f"ERROR: {fr} matches {len(by_digest)} DIFFERENT images in the course dir "
          f"and the segment context does not disambiguate — refusing to guess.\n"
          + "".join(f"           candidate: {c}\n" for c in cands)
          + "         Fix the source tree (e.g. stage the intended generation in "
            "<course>/figures/) and re-run; do NOT let the exporter pick.\n",
          file=sys.stderr)
    return None


def rewrite_links(md):
    """Rewrite a note's internal references to the friendly I: names so it indexes cleanly in
    Obsidian: every image embed ![[name.ext]] (ANY raster image, WP1-1) + every cNN_frame
    frame-id inline prose mention -> friendly image name; note wikilinks (L2/L3/HUB) ->
    friendly note name. Video filename mentions (e.g. 00004.MTS) are LEFT untouched — they
    name the real source recordings (still the sync key)."""
    # image embeds (any extension) -> friendly renamed embed; PRESERVE the optional
    # Obsidian display-width suffix (|600) so the markdown copy stays identical.
    md = re.sub(r'!\[\[([^\]|]+?\.(?:jpg|jpeg|png|webp))(\|\d+)?\]\]',
                lambda m: f'![[{IMG_MAP.get(m.group(1), m.group(1))}{m.group(2) or ""}]]',
                md, flags=re.I)
    # inline prose frame-id mentions (not embeds) -> friendly name
    md = re.sub(r'c\d+_frame_\d+(?:\.jpg)?',
                lambda m: IMG_MAP.get(m.group(0) if m.group(0).endswith('.jpg') else m.group(0) + '.jpg', m.group(0)), md)

    def wl(m):
        tgt, sec, alias = m.group(1).strip(), m.group(2) or '', m.group(3) or ''
        fr = NOTE_MAP.get(tgt)
        if not fr:  # fall back to the seg-number index (tolerate a wrong slug suffix)
            mm = re.match(r'(L[23])_seg(\d+)_', tgt)
            if mm:
                fr = NOTE_BY_KINDSEG.get((mm.group(1), int(mm.group(2))))
        if not fr:
            return m.group(0)
        return f'[[{fr}{sec}{("|" + alias) if alias else ""}]]'

    return re.sub(r'(?<!!)\[\[([^\]|#]+)(#[^\]|]+)?(?:\|([^\]]+))?\]\]', wl, md)


def copy_images():
    """1. media images — only the frames actually embedded (in IMG_MAP), renamed friendly."""
    for fr, friendly in IMG_MAP.items():
        sp = resolve_image_src(fr, IMG_OWNER.get(fr))
        if sp:
            # copy() not copy2(): a published figure carries no source timestamps
            shutil.copy(sp, contained_path(MEDIA_IMG, friendly, what="image name"))


def copy_notes():
    """2. notes (markdown) with link rewrite + matching pdf rename."""
    with open(contained_path(MD_OUT, "00 目錄.md"), "w", encoding="utf-8") as fh:
        fh.write(rewrite_links(hub_fm))
    hubpdf = contained_path(COURSE, "pdf", HUB.replace(".md", ".pdf"))
    if os.path.exists(hubpdf):
        shutil.copy(hubpdf, contained_path(PDF_OUT, "00 目錄.pdf"))
    for seg in ORDER:
        s = by[seg]
        for kind in (['l2', 'l3'] if s.get('make_l3', True) else ['l2']):
            K = 'L2' if kind == 'l2' else 'L3'
            base = f"{K}_seg{seg:02d}_{s['slug']}"
            srcf = contained_path(COURSE, K, base + ".md", what="segment note")
            if not os.path.exists(srcf):
                continue
            friendly = NOTE_MAP[base]
            with open(srcf, encoding="utf-8") as fh:
                src_md = fh.read()
            with open(contained_path(MD_OUT, friendly + ".md", what="note name"), "w",
                      encoding="utf-8") as fh:
                fh.write(rewrite_links(src_md))
            pdfsrc = contained_path(COURSE, "pdf", base + ".pdf", what="segment pdf")
            if os.path.exists(pdfsrc):
                shutil.copy(pdfsrc, contained_path(PDF_OUT, friendly + ".pdf", what="pdf name"))


def encode_one(src, out):
    aud = audio_codec_or_unknown(src, PROBE_PROBLEMS)
    acodec = ["-c:a", "copy"] if aud in WEB_AUDIO else ["-c:a", "aac", "-b:a", "192k"]
    # hevc gets `-tag:v hvc1` so QuickTime/Safari recognize the track — on the
    # copy path too: a pre-compressed nvenc/x265 source carries ffmpeg's default
    # `hev1`, and `-c:v copy` shipped it as-is (2026-09-15 share export: 29/29
    # clips silently unplayable on every Mac). Retagging is a box rename, no re-encode.
    if not A.compress:
        vcodec = ["-c:v", "copy"]
        if video_codec(src) == "hevc":
            vcodec += ["-tag:v", "hvc1"]
    elif A.codec == "hevc":
        vcodec = ["-c:v", "libx265", "-crf", str(A.crf), "-preset", "medium",
                  "-tag:v", "hvc1", "-pix_fmt", "yuv420p"]
    else:
        vcodec = ["-c:v", "libx264", "-crf", str(A.crf), "-preset", "slow", "-pix_fmt", "yuv420p"]
    # `0:v:0?` — optional: an audio-only source (e.g. a phone voice memo
    # .m4a) has no video stream and a hard `0:v:0` map made ffmpeg refuse the
    # whole file, leaving the recording unresolved (exists:false) in the export.
    # "" = known to be silent (ultrasound clips often are); a failed probe is None and still
    # demands the audio track, so sound is never dropped unnoticed.
    amap = [] if aud == "" else ["-map", "0:a:0"]
    cmd = [FFMPEG, "-y", "-i", src, "-map", "0:v:0?"] + amap + ["-sn"] + vcodec + (acodec if amap else []) + [out]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode == 0:
        return True
    # ffmpeg's stderr was discarded, so a failure was indistinguishable from a
    # skip — and the truncated output it leaves behind can still pass output_ok()
    # on the next run, shipping a half clip.
    tail = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-12:]
    print(f"  ffmpeg FAILED (exit {r.returncode}) on {os.path.basename(src)}:",
          file=sys.stderr)
    for line in tail:
        print(f"    {line}", file=sys.stderr)
    if os.path.exists(out) and os.path.dirname(os.path.abspath(out)) == os.path.abspath(MEDIA_VID):
        try:
            os.remove(out)  # our own partial output, inside the support folder
            print(f"    removed partial output {os.path.basename(out)}", file=sys.stderr)
        except OSError as e:
            print(f"    could not remove partial output {out}: {e}", file=sys.stderr)
    return False


def output_ok(out, src):
    """Resumable cache check: a prior good output exists?"""
    if not os.path.exists(out):
        return False
    aud = audio_codec_or_unknown(out, PROBE_PROBLEMS)
    if aud not in WEB_AUDIO and not (aud == "" and audio_codec_or_unknown(src, PROBE_PROBLEMS) == ""):
        return False      # old AC-3 'copy' output, or a copy that lost its sound → re-do
    if A.compress and os.path.getsize(out) > os.path.getsize(src) * 0.85:   # not actually compressed
        return False
    return True


def _served_from_support(fn):
    """The clip already resolves to a file inside 媒體/影片 (its original was retired, or it
    was moved there): converting it again would only mint a second copy."""
    try:
        return os.path.abspath(os.path.dirname(media_abspath(fn))) == os.path.abspath(MEDIA_VID)
    except (NameError, TypeError):
        return False


def _recycle_helper():
    """Helper script that sends one path to the Recycle Bin / Trash: env LECTURE_RECYCLE, else
    config.yaml `export.recycle_helper` (`~` expanded), else none."""
    v = os.environ.get("LECTURE_RECYCLE") or ""
    if not v:
        try:
            v = str(((load_config() or {}).get("export") or {}).get("recycle_helper") or "")
        except Exception:  # noqa: BLE001
            v = ""
    return os.path.expanduser(v) if v else ""


def _retire_transcoded_audio():
    """config.yaml `export.retire_transcoded_audio` (default false): retire a remux original whose
    audio had to be re-encoded, on a duration match alone. Video must still be packet-identical."""
    try:
        v = ((load_config() or {}).get("export") or {}).get("retire_transcoded_audio")
    except Exception:  # noqa: BLE001
        v = None
    return v is True or str(v).strip().lower() in ("true", "yes", "1")


def _same_volume(path, folder):
    """True when a rename from path into folder stays on one filesystem (folder may not exist yet:
    its nearest existing ancestor is used). st_dev works on POSIX mount points, not just drive letters."""
    f = os.path.abspath(folder)
    while not os.path.exists(f) and os.path.dirname(f) != f:
        f = os.path.dirname(f)
    try:
        return os.stat(path).st_dev == os.stat(f).st_dev
    except OSError:
        return False


def _same_bytes(a, b, block=1 << 22):
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x, y = fa.read(block), fb.read(block)
            if x != y:
                return False
            if not x:
                return True


def _recycler():
    """How retire_remux_sources sends a file to the Recycle Bin / Trash, or None (originals are then kept).
    1. a helper script taking one path (env LECTURE_RECYCLE, else config.yaml export.recycle_helper);
    2. the `send2trash` package (pip install send2trash)."""
    helper = _recycle_helper()
    if helper and os.path.isfile(helper):
        def via_helper(p):
            cmd = [sys.executable, helper, p] if helper.lower().endswith(".py") else [helper, p]
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            return r.returncode == 0 and not os.path.exists(p), (r.stderr or r.stdout).strip()
        return via_helper
    try:
        from send2trash import send2trash
    except ImportError:
        return None

    def via_send2trash(p):
        try:
            send2trash(p)
        except Exception as e:  # noqa: BLE001
            return False, str(e)
        return not os.path.exists(p), ""
    return via_send2trash


def _on_local_fixed_disk(path):
    """Only a fixed local disk has a Recycle Bin. On a UNC/NAS path or a mapped network
    drive a 'recycle' is a permanent delete (a library exported in place on a
    NAS would lose files), so retirement must never run there."""
    p = os.path.abspath(path)
    if p.startswith("\\\\") or p.startswith("//"):
        return False
    if os.name == "nt":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(p)[0] + "\\") == 3  # DRIVE_FIXED
        except Exception:  # noqa: BLE001
            return False
    return not p.startswith("/Volumes/")  # macOS network/external mounts: Trash may be absent


def _streamhash(path, spec):
    r = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-map", spec, "-c", "copy",
                        "-f", "streamhash", "-hash", "md5", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.strip() if r.returncode == 0 else None


def _duration(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def retire_remux_sources(refs, remuxed):
    """Disk space (2026-09-27): identical copies are not kept twice. A copy-remux (--remux, LPCM/AC-3 audio,
    .MTS …) left the original beside its 媒體/影片/NN_*.mp4 twin — one course carried 29 MOVs
    twice (4.59 GB). After verifying the twin, rename it to the stable <stem>.mp4 (NN_ numbers
    shift whenever clips are added, which would orphan a retired source) and send the original
    to the Recycle Bin. Names in segments/manifest/catalog stay untouched; media_abspath() finds
    <stem>.mp4. Identity: video packets md5-equal; audio md5-equal when it was copied, or — when
    the source audio was not browser-playable and had to become AAC — equal duration (±0.1 s).
    Skipped for --compress (lossy output is not the same content), --keep-remux-source, share
    exports outside the course root, and anything not on a local fixed disk.
    Returns {fn: path of the served copy}."""
    retired = {}
    if A.compress or A.no_remux or getattr(A, "keep_remux_source", False) or not remuxed:
        return retired
    try:
        inside = os.path.commonpath([os.path.abspath(SUPPORT), os.path.abspath(COURSE_ROOT)]) == \
            os.path.abspath(COURSE_ROOT)
    except ValueError:
        inside = False
    recycle = _recycler() if inside else None
    if recycle is None:
        if inside:
            print("  retire: no Recycle Bin helper (set LECTURE_RECYCLE / export.recycle_helper, or pip install send2trash) — "
                  "remux originals kept", file=sys.stderr)
        return retired
    freed = 0
    for fn in sorted(remuxed):
        src, out = media_abspath(fn), os.path.join(MEDIA_VID, VID_MAP[fn])
        if not (os.path.isfile(src) and os.path.isfile(out)):
            continue
        if os.path.abspath(os.path.dirname(src)) == os.path.abspath(MEDIA_VID):
            continue
        if not is_within(COURSE_ROOT, src):
            print(f"  retire: {fn} is outside the course root — original kept", file=sys.stderr)
            continue
        if not _on_local_fixed_disk(src):
            print(f"  retire: {fn} not on a local fixed disk (no Recycle Bin) — original kept", file=sys.stderr)
            continue
        home = os.path.join(MEDIA_VID, os.path.splitext(os.path.basename(fn))[0] + ".mp4")
        if os.path.exists(home) and os.path.abspath(home) != os.path.abspath(out):
            print(f"  ⚠️ retire: {os.path.basename(home)} already exists — {fn} kept", file=sys.stderr)
            continue
        vs = _streamhash(src, "0:v:0?")
        if vs is None or vs != _streamhash(out, "0:v:0?"):
            print(f"  ⚠️ retire: {fn} video differs from its 媒體/影片 copy — kept", file=sys.stderr)
            continue
        aud = audio_codec_or_unknown(src, PROBE_PROBLEMS)
        if aud in WEB_AUDIO or aud == "":
            ok = _streamhash(src, "0:a:0?") == _streamhash(out, "0:a:0?")
        elif not _retire_transcoded_audio():
            print(f"  retire: {fn} audio was transcoded ({aud} → AAC), only its duration could be checked — "
                  "original kept (config export.retire_transcoded_audio: true to retire anyway)", file=sys.stderr)
            continue
        else:
            ds, do = _duration(src), _duration(out)
            ok = ds is not None and do is not None and abs(ds - do) <= 0.1
        if not ok:
            print(f"  ⚠️ retire: {fn} audio differs from its 媒體/影片 copy — kept", file=sys.stderr)
            continue
        size = os.path.getsize(src)
        os.replace(out, home)
        gone, why = recycle(src)
        if not gone:
            os.replace(home, out)  # could not recycle → undo, leave both as they were
            print(f"  ⚠️ retire: recycling {fn} failed — kept ({why[:120]})", file=sys.stderr)
            continue
        retired[fn] = home
        freed += size
    if retired:
        print(f"  retire: {len(retired)} remux original(s) → Recycle Bin, served as <stem>.mp4 "
              f"({freed / 1e9:.2f} GB freed)")
    return retired


def convert_videos(refs):
    """3. Browser-playable conversion (auto-selective). A clip gets an FFmpeg pass if its
    container isn't web-playable, OR its audio isn't browser-decodable (==AVCHD .MTS use
    AC-3, which no browser decodes — must transcode to AAC==), OR --compress / --remux.
      video: compressed by default (hevc x265 / --codec h264 x264); --no-compress → copy (fast, full size)
      audio: AC-3/DTS/… → AAC 192k; already AAC/MP3 → copy.  PGS/other subtitles dropped.
    Output → 媒體/影片/<friendly>.mp4. Web-native clips (mp4/AAC) are used untouched at the root.
    Returns the set of original filenames now served from the support folder."""
    remuxed = set()
    if A.no_remux:
        return remuxed
    needs = [fn for fn in refs
             if not _served_from_support(fn)
             and (A.remux or A.compress or needs_remux(fn)
                 or audio_codec_or_unknown(media_abspath(fn),
                                           PROBE_PROBLEMS) not in WEB_AUDIO | {""})]
    for i, fn in enumerate(needs, 1):
        src = media_abspath(fn)
        out = contained_path(MEDIA_VID, VID_MAP[fn], what="clip name")
        if output_ok(out, src):
            remuxed.add(fn); continue
        print(f"[encode {i}/{len(needs)}] {fn} -> {VID_MAP[fn]}{' (%s CRF%d)' % (CODEC_LABEL[A.codec], A.crf) if A.compress else ''} …", flush=True)
        if os.path.exists(src) and encode_one(src, out):
            remuxed.add(fn)
    return remuxed


# WP1-1 fail-loudly (2026-07-09): after export, confirm EVERY image embed in EVERY
# rendered note was mapped AND its friendly file actually landed in 媒體/圖片. An embed
# that is unmapped (regex miss) or unresolved (source file not found on disk) used to
# ship silently as a broken image; now it prints each offender and exits non-zero so the
# batch/dispatcher notices instead of the professor.
def _iter_note_srcs():
    yield "HUB", hub_fm
    for _seg in ORDER:
        _s = by[_seg]
        for _kind in (['l2', 'l3'] if _s.get('make_l3', True) else ['l2']):
            _K = 'L2' if _kind == 'l2' else 'L3'
            _srcf = contained_path(COURSE, _K, f"{_K}_seg{_seg:02d}_{_s['slug']}.md", what="segment note")
            if os.path.exists(_srcf):
                with open(_srcf, encoding="utf-8") as fh:
                    yield os.path.basename(_srcf), fh.read()


def check_embeds():
    """Returns 0, or 1 when some embed would render broken (caller exits with it)."""
    unmapped, unresolved, n_embeds = [], [], 0
    for label, text in _iter_note_srcs():
        for m in EMBED_RE.finditer(text):
            n_embeds += 1
            name = m.group(1)
            if name not in IMG_MAP:
                unmapped.append((label, name))
            elif not os.path.exists(os.path.join(MEDIA_IMG, IMG_MAP[name])):
                unresolved.append((label, name))
    if unmapped or unresolved:
        print(f"\n❌ export_web: {len(unmapped) + len(unresolved)} of {n_embeds} image "
              f"embeds did NOT make it into 媒體/圖片 (would render as broken images):")
        for label, name in unmapped:
            print(f"   [UNMAPPED  regex miss ] {label}: ![[{name}]]")
        for label, name in unresolved:
            print(f"   [UNRESOLVED src missing] {label}: ![[{name}]] -> {IMG_MAP[name]}")
        if _IMG_AMBIGUOUS:
            print(f"\n   ⚠️ {len(set(_IMG_AMBIGUOUS))} basename(s) were AMBIGUOUS, not missing: "
                  f"each matches several DIFFERENT images on disk (see the ERROR lines above). "
                  f"That is what a reordered manifest leaves behind — two generations of "
                  f"cNN_frame_XXXX.jpg sharing names. Stage the intended generation in "
                  f"<course>/figures/ and re-run.")
        return 1
    print(f"  embed-check: all {n_embeds} image embeds mapped + copied ✓")
    return 0


# WP2-6 (2026-07-09): a plain-text 分享說明.txt at the course root so the professor knows
# exactly what to copy when handing the course to someone else. The webpage needs THREE
# things travelling together: the .html, its same-named support folder, and the
# root-level source videos that are played in place (web-native clips referenced via
# media_root="." — the transcoded ones already live inside the support folder).
def _dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def _human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024


def write_share_readme(refs, remuxed):
    html_name = os.path.basename(HTML_OUT)
    sup_name = os.path.basename(SUPPORT.rstrip("/\\"))
    # root videos that must ship alongside the html (referenced in place, not in the support folder)
    root_vids = []
    for fn in refs:
        if fn in remuxed:
            continue
        p = media_abspath(fn)
        if os.path.exists(p):
            root_vids.append((fn, os.path.getsize(p)))

    html_sz = os.path.getsize(HTML_OUT)
    sup_sz = _dir_size(SUPPORT)
    vid_sz = sum(s for _, s in root_vids)
    total = html_sz + sup_sz + vid_sz

    lines = [
        f"《{COURSE_NAME}》影片筆記整合 — 分享說明",
        "=" * 40,
        "",
        "要把這份筆記交給別人時，請一併複製以下項目（三者缺一不可）：",
        "",
        f"  1. {html_name}                （網頁本體，用瀏覽器開啟）",
        f"  2. {sup_name}/                 （支援資料夾：圖片／影片／markdown／pdf，{_human(sup_sz)}）",
    ]
    if root_vids:
        lines.append("  3. 以下原始影片（放在與網頁同一層資料夾，播放時就地讀取）：")
        for fn, sz in root_vids:
            lines.append(f"       - {fn}  ({_human(sz)})")
    else:
        lines.append("  3.（本課所有影片皆已轉入支援資料夾，無需額外複製根目錄影片）")
    lines += [
        "",
        f"總大小約：{_human(total)}",
        "",
        "提醒：",
        "  • 三個項目要放在「同一層資料夾」內，網頁才能正確找到圖片與影片。",
        "  • 只複製 .html 而不帶支援資料夾／影片，會導致圖片破圖、影片無法播放。",
        f"  • 用瀏覽器（Chrome/Edge）直接雙擊開啟 {html_name} 即可，不需網路。",
    ]
    with open(os.path.join(COURSE_ROOT, "分享說明.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"  分享說明.txt written ({_human(total)} total: html {_human(html_sz)} + "
          f"support {_human(sup_sz)} + {len(root_vids)} root video(s) {_human(vid_sz)})")


# ---------------------------------------------------------------------------
# main — everything above is definitions only, so importing this module is free
# of side effects (it used to run the whole pipeline at import time).
# ---------------------------------------------------------------------------

@die_on_unsafe_path
def main(argv=None):
    global A, AUTHOR, COURSE, COURSE_ROOT, COURSE_NAME, COURSE_DATE, MANIFEST, MEDIA_REL, MANIFEST_PATH
    global HUB, hub_fm, segs, by, ORDER
    global SUPPORT, HTML_OUT, MEDIA_IMG, MEDIA_VID, MD_OUT, PDF_OUT
    global IMG_URL_PREFIX, VID_URL_PREFIX, FIGURE_ROOTS, ICON_URL
    global IMG_MAP, VID_MAP, NOTE_MAP, IMG_OWNER, NOTE_BY_KINDSEG
    global MEDIA_ONLINE, CREDIT, CAPTIONS, FIG_TIME, IMG_SIZE, OG_EXT
    global CSS, JS_LOGIC, PROBE_PROBLEMS

    A = build_argparser().parse_args(argv)
    # Compression is ON unless --no-compress; per-codec CRF default when --crf absent.
    A.compress = not A.no_compress
    if A.crf is None:
        A.crf = CRF_DEFAULT[A.codec]
    # Preflight before any work: a course half-exported because pandoc is missing
    # is worse than a clear refusal on line one.
    require_binaries(*((PANDOC,) if A.publish else (PANDOC, FFMPEG, FFPROBE)))
    PROBE_PROBLEMS = []

    COURSE = A.course
    if not os.path.isdir(COURSE):
        print(f"ERROR: course directory not found: {COURSE}", file=sys.stderr)
        sys.exit(2)

    seg_path = os.path.join(COURSE, "_intermediate", "seg", "segments.json")
    if not os.path.isfile(seg_path):
        print(f"ERROR: {seg_path} not found — this is the segment list the export "
              "is built from (see reference/segmented-mode.md).", file=sys.stderr)
        sys.exit(2)
    with open(seg_path, encoding="utf-8") as fh:
        segs = json.load(fh)

    HUB = pick_hub(COURSE)
    with open(os.path.join(COURSE, HUB), encoding="utf-8") as fh:
        hub_fm = fh.read()

    def fm(key, default=""):
        m = re.search(rf'^{key}:\s*(.+)$', hub_fm, flags=re.M)
        return m.group(1).strip() if m else default

    COURSE_NAME = A.name or fm("course") or os.path.basename(COURSE.rstrip("/\\"))
    COURSE_DATE = A.date or fm("date")

    manifest_path = os.path.join(COURSE, "_raw", "manifest.json")
    if not os.path.isfile(manifest_path):
        print(f"ERROR: {manifest_path} not found (records the source-video "
              "directory and clip list).", file=sys.stderr)
        sys.exit(2)
    with open(manifest_path, encoding="utf-8") as fh:
        MANIFEST = json.load(fh)
    MANIFEST_PATH = manifest_path
    COURSE_ROOT = resolve_course_root(MANIFEST, manifest_path, COURSE)
    # basename -> manifest-relative src, so subfoldered layouts resolve (see media_src)
    MEDIA_REL = {os.path.basename(c["src"]): c["src"]
                 for c in (MANIFEST.get("clips") or []) if c.get("src")}

    # Footer author: --author wins, else config.yaml export.author, else none.
    if A.author is not None:
        AUTHOR = A.author.strip()
    else:
        try:
            AUTHOR = str(((load_config() or {}).get("export") or {}).get("author")
                         or "").strip()
        except Exception as e:  # noqa: BLE001 — a bad config must not block an export
            print(f"WARNING: could not read export.author from config.yaml ({e}); "
                  "no footer", file=sys.stderr)
            AUTHOR = ""

    SUPPORT = A.out or os.path.join(COURSE_ROOT, "影片筆記整合")
    HTML_OUT = SUPPORT.rstrip("/\\") + ".html"
    MEDIA_IMG = os.path.join(SUPPORT, "媒體", "圖片")
    MEDIA_VID = os.path.join(SUPPORT, "媒體", "影片")
    MD_OUT = os.path.join(SUPPORT, "markdown")
    PDF_OUT = os.path.join(SUPPORT, "pdf")
    sup_base = os.path.basename(SUPPORT.rstrip("/\\"))
    IMG_URL_PREFIX = sup_base + "/媒體/圖片/"   # relative to the HTML at the course root
    VID_URL_PREFIX = sup_base + "/媒體/影片/"
    ICON_URL = sup_base + "/媒體/icon.svg"
    # Ordered figure roots. `figures/` is the staging root a repair run can
    # populate to pin one generation; `_L1/figures/` is where build_L1 writes.
    FIGURE_ROOTS = [os.path.join(COURSE, "figures"),
                    os.path.join(COURSE, "_L1", "figures")]

    MEDIA_ONLINE, CREDIT, OG_EXT = {}, {}, ""
    CAPTIONS, FIG_TIME, IMG_SIZE = load_captions(COURSE), figure_times(COURSE), {}
    try:
        source = load_source(COURSE)
    except SourceError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
    if source:
        CREDIT = source["credit"]
    if A.publish:
        prepare_publish(source)

    segs, changed = normalize_segments(segs, COURSE, MANIFEST, hub_fm)
    if changed:
        # The backfill is written to a SEPARATE file: rewriting the input tree made
        # this exporter a mutator of its own source of truth (with a .bak only on
        # the first run). segments.json stays exactly as the pipeline wrote it.
        norm_path = os.path.join(COURSE, "_intermediate", "segments.normalized.json")
        os.makedirs(os.path.dirname(norm_path), exist_ok=True)
        atomic_write_json(norm_path, segs, indent=1)
        print(f"[normalize] backfilled missing segment fields -> {norm_path} "
              "(input segments.json untouched)")
    for s in segs:   # slugs name files under L2/ L3/ pdf/ — one plain component each
        safe_basename(str(s.get('slug')), what=f"segments.json seg {s.get('seg')} slug")
    by = {s['seg']: s for s in segs}
    ORDER = [s['seg'] for s in sorted(segs, key=order)]

    IMG_MAP, VID_MAP, NOTE_MAP, IMG_OWNER = build_media_map(COURSE, ORDER, by)
    NOTE_BY_KINDSEG = build_note_by_kindseg(NOTE_MAP)

    os.makedirs(MEDIA_IMG, exist_ok=True)
    copy_images()
    IMG_SIZE = image_sizes()
    render_sections()
    CSS = read_asset("viewer.css")
    JS_LOGIC = read_asset("viewer.js")

    if A.publish:
        return write_published()

    for d in (MEDIA_VID, MD_OUT, PDF_OUT):
        os.makedirs(d, exist_ok=True)

    write_icon()
    copy_notes()

    refs = sorted({fn for s in segs for fn in s.get('files', [])})
    remuxed = convert_videos(refs)
    remuxed = set(remuxed) - set(retire_remux_sources(refs, remuxed))
    old_rel = dict(MEDIA_REL)            # data-file spellings before any move (subfolder forms)
    moved = move_media_into_support(refs, remuxed)

    def resolver_inplace(fn):
        # remuxed clips served from the support folder; web-native originals fall
        # back to media_root (".") — unless the manifest keeps them in a subfolder
        # (`Video\MVI_8929.MP4`), in which case media_root + basename is a dead
        # link and we must emit the real relative path. Hit on US-neck-dysyonia
        # 2026-08-02: Canon MP4/AAC needs no transcode, so every clip took the
        # fall-back branch and all 18 video links 404'd.
        if fn in remuxed:
            return VID_URL_PREFIX + VID_MAP[fn]
        if fn in moved:
            return moved[fn]
        rel = MEDIA_REL.get(fn, fn).replace("\\", "/")
        return rel if "/" in rel else None

    # 4. timeline + the single webpage (at the course root; media_root "." = course root)
    sw, tl = build_timeline(resolver_inplace)
    # viewer mediaUrl() looks up media_src[data-file]; a data-file may carry the manifest's
    # subfolder spelling (`Knee\\x.mp4`) while media_src is keyed by basename — key both.
    for _fn, _url in list((tl.get("media_src") or {}).items()):
        _rel = old_rel.get(_fn)
        if _rel and _rel != _fn:
            tl["media_src"][_rel] = _url
            tl["media_src"][_rel.replace("\\", "/")] = _url
    # media existence is VERIFIED, not assumed (2026-08-04): `exists` used to be
    # hard-coded True even when the resolved target was gone — US-nerve-track shipped
    # 11 dead in-place 錄音/*.mp3 references for a month with zero alarm after the
    # source folder was cleaned. Missing parts stay in the page (notes/timestamps are
    # still useful) but carry exists:false so the viewer shows a 來源已遺失 notice
    # instead of a silently broken player.
    html_dir = os.path.dirname(os.path.abspath(HTML_OUT))
    missing_media = []
    for _part in tl["media_parts"]:
        _target = os.path.normpath(os.path.join(html_dir, _part["relative_path"].replace("\\", "/")))
        _part["exists"] = os.path.exists(_target)
        if not _part["exists"]:
            missing_media.append(_part["file"])
    page = make_page(sw, tl, ".")
    # keep the previous delivered artifacts as .bak before overwriting (2026-08-04):
    # a buggy re-export once clobbered a course's only good _timeline/_media_map in
    # place, leaving nothing to diagnose or roll back to. One generation is enough.
    for _prev in (HTML_OUT,
                  os.path.join(SUPPORT, "_timeline.json"),
                  os.path.join(SUPPORT, "_media_map.json")):
        if os.path.exists(_prev):
            shutil.copy2(_prev, _prev + ".bak")
    with open(HTML_OUT, "w", encoding="utf-8") as fh:
        fh.write(page)

    # debug / re-run artifacts inside the support folder (viewer reads the inline TIMELINE)
    atomic_write_json(os.path.join(SUPPORT, "_timeline.json"), tl)
    atomic_write_json(os.path.join(SUPPORT, "_media_map.json"),
                      {"images": IMG_MAP, "videos": VID_MAP, "notes": NOTE_MAP,
                       "remuxed": sorted(remuxed)})

    nblk = len(tl["note_blocks"])
    vmode = f"compress {CODEC_LABEL[A.codec]} CRF{A.crf}" if A.compress else ("copy+AAC" if remuxed else "originals")
    print(f"OK 影片筆記整合 ({VIEWER_VERSION}, schema v{SCHEMA_VERSION}) -> {HTML_OUT}")
    print(f"  support={SUPPORT}")
    print(f"  sections={len(present)} segments={len(tl['segments'])} note_blocks={nblk} "
          f"slide_blocks={len(tl['slide_blocks'])} images={len(IMG_MAP)} "
          f"video={len(remuxed)}/{len(refs)} clips [{vmode}] moved={len(moved)}")

    if PROBE_PROBLEMS:
        print(f"  ⚠️ ffprobe could not read {len(PROBE_PROBLEMS)} file(s) — their "
              "audio codec was treated as unknown (so they were re-encoded):",
              file=sys.stderr)
        for p in dict.fromkeys(PROBE_PROBLEMS):
            print(f"     {p}", file=sys.stderr)

    if missing_media:
        print(f"  ⚠️ {len(missing_media)} media part(s) UNRESOLVED on disk — the page "
              "marks them 來源已遺失 (exists:false). If this is a fresh export, the "
              "source files are gone; recover them before deleting anything else:",
              file=sys.stderr)
        for fn in missing_media:
            print(f"     {fn}", file=sys.stderr)

    rc = check_embeds()
    if rc:
        return rc
    write_share_readme(refs, set(remuxed) | set(moved))
    _record_export_provenance(seg_path, manifest_path, refs, remuxed, moved)
    return 0


def prepare_publish(source):
    """--publish: check there is something online to play, and point the outputs at DIR."""
    global SUPPORT, HTML_OUT, MEDIA_IMG, IMG_URL_PREFIX, ICON_URL, OG_EXT
    clips = [c for c in MEDIA_REL]
    if not source or len(clips) != 1:
        print("ERROR: --publish needs <course>/source.json naming the online copy of the recording "
              f"(see online_media.py), and a course with exactly one recording; found {len(clips)}. "
              "The recording itself is never copied into a published page.", file=sys.stderr)
        sys.exit(2)
    if A.site_url and not re.match(r"^https://[^\s\"'<>]+/$", A.site_url):
        print("ERROR: --site-url must start with https:// and end with /", file=sys.stderr)
        sys.exit(2)
    if A.og_image:
        OG_EXT = os.path.splitext(A.og_image)[1].lower()
        if OG_EXT not in (".jpg", ".jpeg", ".png") or not os.path.isfile(A.og_image):
            print(f"ERROR: --og-image must be an existing .jpg or .png: {A.og_image}", file=sys.stderr)
            sys.exit(2)
    MEDIA_ONLINE[clips[0]] = source["online"]
    SUPPORT = os.path.abspath(A.publish)
    HTML_OUT = os.path.join(SUPPORT, "index.html")
    MEDIA_IMG = os.path.join(SUPPORT, "media")
    IMG_URL_PREFIX = "media/"
    ICON_URL = "media/icon.svg"


def write_icon():
    with open(contained_path(os.path.dirname(HTML_OUT), *ICON_URL.split("/")), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write(PAGE_ICON)


def image_sizes():
    """{embed name: ' width="W" height="H"'} so the page does not jump while figures load.
    Without Pillow the attributes are left out."""
    try:
        from PIL import Image
    except ImportError:
        return {}
    out = {}
    for fr, friendly in IMG_MAP.items():
        try:
            with Image.open(os.path.join(MEDIA_IMG, friendly)) as im:
                out[fr] = f' width="{im.width}" height="{im.height}"'
        except OSError:
            pass
    return out


def write_published():
    """DIR/index.html + DIR/media/: nothing else, and nothing that names this computer."""
    if A.og_image:
        shutil.copy(A.og_image, os.path.join(MEDIA_IMG, "og" + OG_EXT))
    sw, tl = build_timeline(lambda fn: None)
    page = make_page(sw, tl, ".")
    with open(HTML_OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    write_icon()
    keep = set(IMG_MAP.values()) | {"og" + OG_EXT, "icon.svg"}
    stale = sorted(set(os.listdir(MEDIA_IMG)) - keep)
    print(f"OK published page ({VIEWER_VERSION}) -> {HTML_OUT}")
    print(f"  segments={len(tl['segments'])} note_blocks={len(tl['note_blocks'])} captions={len(CAPTIONS)} "
          f"figures={len(IMG_MAP)} size={_human(_dir_size(SUPPORT))}")
    if stale:
        print(f"  ⚠️ {len(stale)} file(s) in media/ are not used by this page (left from an earlier "
              f"export?): {', '.join(stale[:8])}", file=sys.stderr)
    return check_embeds()


def _record_export_provenance(seg_path, manifest_path, refs, remuxed, moved):
    """<support>/provenance.json, keys relative to the HTML's folder. Recorded last, so
    the 分享說明 sizes above are unaffected; media/影片 is not hashed (gigabytes)."""
    try:
        from provenance import record
    except Exception as e:  # noqa: BLE001
        print(f"WARNING: provenance unavailable ({e})", file=sys.stderr)
        return
    ins = [seg_path, manifest_path, os.path.join(COURSE, HUB)]
    ins += [p for p in (os.path.join(COURSE, "L2"), os.path.join(COURSE, "L3")) if os.path.isdir(p)]
    record(os.path.dirname(os.path.abspath(HTML_OUT)), "export_web",
           [HTML_OUT, os.path.join(SUPPORT, "_timeline.json"), os.path.join(SUPPORT, "_media_map.json"),
            MD_OUT, MEDIA_IMG], ins, tool="export_web.py", engine="pandoc+ffmpeg",
           params={"viewer_version": VIEWER_VERSION, "schema_version": SCHEMA_VERSION,
                   "compress": A.compress, "codec": A.codec if A.compress else None,
                   "crf": A.crf if A.compress else None, "no_remux": A.no_remux,
                   "media_in_place": A.media_in_place, "n_clips": len(refs),
                   "n_remuxed": len(remuxed), "n_moved": len(moved)},
           manifest_dir=SUPPORT)


if __name__ == "__main__":
    sys.exit(main())
