# -*- coding: utf-8 -*-
"""Look at a folder of dropped lecture material and print the pipeline to run.

    python route_inputs.py <dir> [--recursive] [--json] [--out-dir DIR] [--no-gpu]

The skill has three entry paths (video / PDF deck / loose slide images) and the
combinations are where material gets dropped: an audio recording plus a folder
of phone photos is a perfectly good lecture, but only if the photos are ordered
by capture time and the audio is the timeline. This script classifies what is
actually in the folder and prints the ordered, copy-pastable commands for that
combination — including the questions the skill requires a human to answer.

==Plan only. This never executes anything and never writes a file.== It is a
router, so a wrong guess here should cost a re-read, not a 40-minute GPU run.

Two things are deliberately NOT defaulted:
  * ==the transcription language==, which is printed as a REQUIRED QUESTION.
    Guessing it wrong (--lang zh on English audio) makes Whisper hallucinate
    Chinese from accented English and the whole transcript is unusable.
  * ==the capture-time alignment==, whenever two or more independent sources
    are present. Step 0 then emits the hypotheses and the xcorr command that
    checks them, because filename order and mtime have both silently dropped
    and reordered material before.

`--no-gpu` prints the plan for a computer without an NVIDIA card: transcription goes
to Groq (audio leaves the machine; needs a free GROQ_API_KEY) and slide vision is
switched off (`--vlm-engine none`), so neither a model nor ollama is needed. In
local-only mode (LECTURE_LOCAL_ONLY / config privacy.local_only) no printed command
sends anything out: transcription stays on the CPU, slide vision stays on local ollama (or off, with
`--no-gpu`).

`--json` is the machine interface. Next to each copy-pastable `cmd` string, a
step carries the same command as an ==argv list== (run it without a shell — no
quoting, no parsing), plus what an agent or workflow engine needs to approve it
up front: `network` ("none" / "loopback" for the local ollama server /
"internet" for a cloud API, i.e. Groq),
`gpu` (loads a model into VRAM), `reads` / `writes` (paths; a directory means
anything under it), and `placeholders` — the `<LANG>`-style tokens a human must
fill in first. `runnable` is true only when there is an argv and no placeholder
is left. Steps that are not a command (the segment plan, Stage F, picking the
timeline transcript) have `argv: null`.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from _common import local_only  # noqa: E402

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts")
AUDIO_EXT = (".m4a", ".mp3", ".wav", ".flac", ".aac", ".ogg")
PDF_EXT = (".pdf",)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff")
# Formats with no extraction path of their own: converting them is a separate
# decision (and a separate tool), not something this router should invent.
CONVERT_FIRST_EXT = (".pptx", ".ppt", ".docx", ".doc", ".key", ".odp")

# Below this, loose images read as incidental photos rather than a slide deck.
DECK_MIN_IMAGES = 3


def classify(d, recursive=False):
    """-> {"video": [...], "audio": [...], "pdf": [...], "image": [...],
           "convert_first": [...], "other": [...]} with absolute paths."""
    buckets = {"video": [], "audio": [], "pdf": [], "image": [],
               "convert_first": [], "other": []}
    if recursive:
        walked = []
        for root, _dirs, files in os.walk(d):
            walked += [os.path.join(root, f) for f in files]
        paths = sorted(walked)
    else:
        # scandir, not glob: a folder named "2026-07 [workshop]" is a character
        # class to glob and silently matches nothing.
        paths = sorted(os.path.join(d, e.name)
                       for e in os.scandir(d) if e.is_file())
    for p in paths:
        ext = os.path.splitext(p)[1].lower()
        if ext in VIDEO_EXT:
            buckets["video"].append(p)
        elif ext in AUDIO_EXT:
            buckets["audio"].append(p)
        elif ext in PDF_EXT:
            buckets["pdf"].append(p)
        elif ext in IMAGE_EXT:
            buckets["image"].append(p)
        elif ext in CONVERT_FIRST_EXT:
            buckets["convert_first"].append(p)
        else:
            buckets["other"].append(p)
    return buckets


def _q(p):
    """Quote a path for a copy-pastable command."""
    return f'"{p}"' if (" " in p or "(" in p) else p


# `<LANG>`, `<SECONDS>`, `<REC_NAME>`: values only a human can supply.
_PLACEHOLDER = re.compile(r"<[^<>]+>")
PLAN_SCHEMA = 2     # 1: steps had cmd only · 2: + argv/network/gpu/reads/writes (additive)


def _py(script, *args):
    """argv for one pipeline script: ["python", <absolute script path>, *args]."""
    return ["python", os.path.join(HERE, script)] + [str(a) for a in args]


def _cmd(argv):
    """The copy-pastable string of an argv list."""
    return " ".join([argv[0]] + [_q(a) for a in argv[1:]])


def build_plan(buckets, in_dir, out_dir, no_gpu=False):
    """-> {"inputs": {...}, "questions": [...], "steps": [...], "warnings": [...]}

    Each step is {"n", "what", "why", "cmd"|None} plus the structured fields
    described in the module docstring (argv, program, script, args, network,
    gpu, reads, writes, placeholders, runnable). `cmd` is a string with real
    paths already substituted and quoted; `argv` is the same command unquoted.
    """
    video, audio = buckets["video"], buckets["audio"]
    pdf, images = buckets["pdf"], buckets["image"]
    deck_images = images if len(images) >= DECK_MIN_IMAGES else []

    steps, warnings = [], []
    questions = []
    # Where the transcript Stage E grounds against lives; moves into a per-source
    # ASR subdir as soon as there is more than one recording.
    ground_dir = out_dir

    stay_local = local_only()
    has_speech = bool(video or audio)
    if has_speech:
        questions.append(
            "REQUIRED QUESTION — what language did the speaker(s) use? "
            "(English / Mandarin / bilingual code-switching; any accented "
            "speakers?) There is no default: --lang guessed wrong makes Whisper "
            "hallucinate and the transcript is unusable. Ask the user, then "
            "substitute <LANG> below.")

    # How many independent capture devices/sources are in play.
    n_source_kinds = sum(bool(x) for x in (video, audio, deck_images))
    scripts = HERE

    def add(what, why, cmd=None, argv=None, reads=(), writes=(), network="none",
            gpu=False):
        holes = sorted({h for a in (argv or []) for h in _PLACEHOLDER.findall(a)})
        steps.append({
            "n": len(steps) + 1, "what": what, "why": why, "cmd": cmd,
            "argv": argv,
            "program": argv[0] if argv else None,
            "script": argv[1] if argv else None,
            "args": argv[2:] if argv else None,
            "network": network, "gpu": gpu,
            "reads": list(reads), "writes": list(writes),
            "placeholders": holes,
            "runnable": bool(argv) and not holes,
        })

    # --- Step 0: alignment backbone ----------------------------------
    if n_source_kinds >= 2 or len(video) + len(audio) >= 2:
        add("capture-time alignment index",
            "two or more independent sources: their capture starts are the only "
            "honest way to interleave them, and they are hypotheses that need "
            "the xcorr evidence check. Filename order and mtime have both "
            "silently reordered material before.",
            f'python {_q(os.path.join(scripts, "media_capture_index.py"))} '
            f'{_q(os.path.join(out_dir, "media_index.json"))} {_q(in_dir)} '
            f'--emit-alignment {_q(os.path.join(out_dir, "alignment.json"))}',
            argv=_py("media_capture_index.py", os.path.join(out_dir, "media_index.json"),
                     in_dir, "--emit-alignment", os.path.join(out_dir, "alignment.json")),
            reads=[in_dir],
            writes=[os.path.join(out_dir, "media_index.json"),
                    os.path.join(out_dir, "alignment.json")])
        warnings.append(
            "Read alignment.json before aligning anything: any source with "
            "reliable=false has no trustworthy capture start and must not be "
            "aligned on — ask the user for the real order instead.")

    # --- Transcription ------------------------------------------------
    speech_files = video + audio
    if speech_files:
        # Extra flags for a machine without an NVIDIA card.
        asr_flags = ([] if not no_gpu
                     else ["--device", "cpu", "--model", "small"] if stay_local
                     else ["--engine", "groq"])
        use_groq = "groq" in asr_flags
        if use_groq:
            warnings.append(
                "--no-gpu: transcription uploads the audio to Groq. Set GROQ_API_KEY "
                "first (free key: https://console.groq.com/keys). ==Never do this with a "
                "recording that contains patient information== — set LECTURE_LOCAL_ONLY=1 "
                "and re-run this router for a plan that stays on this computer.")
        if not no_gpu:
            add("GPU pre-flight",
                "Whisper needs ~5-6 GB free VRAM; running it against a loaded model "
                "OOMs mid-stage or fragments silently.",
                f'python {_q(os.path.join(scripts, "gpu_check.py"))} '
                f'--out-dir {_q(out_dir)} --min-free-mb 6000',
                argv=_py("gpu_check.py", "--out-dir", out_dir, "--min-free-mb", 6000),
                writes=[out_dir])
            warnings.append("No NVIDIA graphics card in this computer? Re-run this router "
                            "with --no-gpu; the commands above would stop or crawl.")
        multi = len(speech_files) > 1
        for f in speech_files:
            # One ASR dir per source when there are several: they all write
            # transcript.json, so a shared out-dir means each run silently
            # overwrites the last and only the final source survives.
            f_out = (os.path.join(out_dir, "asr",
                                  os.path.splitext(os.path.basename(f))[0])
                     if multi else out_dir)
            # Bare defaults = the adopted config (asr-benchmark 2026-07-12); the
            # old --batch-size 3 --beam-size 10 lost recall and got copied forward.
            t_argv = _py("transcribe_video.py", f, "--output-dir", f_out,
                         "--lang", "<LANG>", *asr_flags)
            add(f"transcribe {os.path.basename(f)}",
                ("hosted Whisper at Groq: the audio is uploaded, nothing runs on this "
                 "machine's graphics card. --lang is mandatory. If it stops half-way, "
                 "run the same command again: finished parts are not sent twice."
                 if use_groq else
                 "faster-whisper on the CPU (small model): nothing leaves this computer, "
                 "but expect it to take about as long as the recording or longer. "
                 "--lang is mandatory."
                 if no_gpu else
                 "local faster-whisper, 0 Claude tokens. --lang is mandatory; "
                 "add no tuning flags (bare defaults are the adopted config).")
                + (" Separate out-dir per source: they all write transcript.json."
                   if multi else ""),
                _cmd(t_argv), argv=t_argv, reads=[f], writes=[f_out],
                network="internet" if use_groq else "none", gpu=not no_gpu)
        first_speech = speech_files[0]
        asr_dir = (os.path.join(out_dir, "asr",
                                os.path.splitext(os.path.basename(first_speech))[0])
                   if multi else out_dir)
        ground_dir = asr_dir
        add("flag ASR suspects",
            "flags garbled terms for synthesis to verify. ==Never auto-corrects== "
            "— a confident wrong term is worse than a visible garble."
            + (" Run once per ASR dir." if multi else ""),
            f'python {_q(os.path.join(scripts, "flag_asr_suspects.py"))} '
            f'--dir {_q(asr_dir)}',
            argv=_py("flag_asr_suspects.py", "--dir", asr_dir),
            reads=[asr_dir], writes=[asr_dir])
        if multi:
            add("measure the real offsets between the sources",
                "the capture times from step 0 are hypotheses; this is the "
                "measurement that confirms them. Needs every source transcribed "
                "(step above), which is why it comes here.",
                f'python {_q(os.path.join(scripts, "xcorr_media_offsets.py"))} '
                f'{_q(os.path.join(out_dir, "xcorr.json"))} '
                f'--clip-asr {_q(os.path.join(out_dir, "asr"))} '
                f'--recording <REC_NAME>=<ASR dir of the full-room source> '
                f'--index {_q(os.path.join(out_dir, "media_index.json"))}',
                argv=_py("xcorr_media_offsets.py", os.path.join(out_dir, "xcorr.json"),
                         "--clip-asr", os.path.join(out_dir, "asr"),
                         "--recording", "<REC_NAME>=<ASR dir of the full-room source>",
                         "--index", os.path.join(out_dir, "media_index.json")),
                reads=[os.path.join(out_dir, "asr"),
                       os.path.join(out_dir, "media_index.json")],
                writes=[os.path.join(out_dir, "xcorr.json")])
            warnings.append(
                "Multiple audio sources: decide which ONE is the note's timeline "
                "before Stage E, and feed xcorr.json back through "
                "media_capture_index --xcorr-results to see whether the capture "
                "times agree with the measurement. ==Never force an alignment "
                "the measurement contradicts.==")

    # --- Slides -------------------------------------------------------
    slide_route = None
    if pdf:
        slide_route = "pdf"
        r_argv = _py("render_pdf.py", pdf[0], "-o", out_dir)
        add("extract PDF text + page renders",
            "PDF text is canonical: more accurate than OCR, faster, 0 tokens. "
            "Preferred over video frames whenever a deck exists.",
            _cmd(r_argv), argv=r_argv, reads=[pdf[0]],
            writes=[os.path.join(out_dir, "pdf_text.json"),
                    os.path.join(out_dir, "slides")])
        # One recording: its length is measured. Several: which one is the timeline is
        # a human decision, so the number stays a placeholder.
        length = ([] if not speech_files
                  else ["--audio", speech_files[0]] if len(speech_files) == 1
                  else ["--audio-duration-sec", "<SECONDS>"])
        b_argv = _py("build_slides_from_pdf.py", out_dir, *length)
        add("build slides from the PDF",
            "Path B bridge into Stage D/E."
            + (" The pages are spread evenly over the recording; if it covers only part "
               "of the deck, add e.g. `--slides-covered 1-6` (pages 1 to 6)."
               if speech_files else ""),
            _cmd(b_argv), argv=b_argv,
            reads=[out_dir] + (speech_files if len(speech_files) == 1 else []),
            writes=[out_dir])
        if len(pdf) > 1:
            warnings.append(f"{len(pdf)} PDFs present — the command above uses "
                            "one lecture dir; run one lecture at a time.")
    elif deck_images:
        slide_route = "images"
        add(f"build slides from {len(deck_images)} images",
            "Path B-images bridge: orders by EXIF capture time (mtime and "
            "filename are the fallbacks and get flagged), then emits the same "
            "schema Stage D/E expect.",
            f'python {_q(os.path.join(scripts, "build_slides_from_images.py"))} '
            f'{_q(in_dir)} -o {_q(out_dir)}'
            + (' --audio-duration-sec <SECONDS>' if speech_files else ''),
            argv=_py("build_slides_from_images.py", in_dir, "-o", out_dir,
                     *(["--audio-duration-sec", "<SECONDS>"] if speech_files else [])),
            reads=[in_dir], writes=[out_dir])
        warnings.append(
            "Check the ordering summary that command prints. If it warns that "
            "capture-time and filename order disagree, look at the slides "
            "before synthesising anything.")
    elif video:
        slide_route = "video-frames"
        add("extract frames (Stage A)",
            "no deck available, so the slides come from the video itself.",
            f'python {_q(os.path.join(scripts, "extract_slides.py"))} '
            f'{_q(video[0])} --output-dir {_q(out_dir)}',
            argv=_py("extract_slides.py", video[0], "--output-dir", out_dir),
            reads=[video[0]], writes=[out_dir])
        add("quick OCR (Stage B)",
            "RapidOCR text + entropy metrics; required — without it every slide "
            "looks decorative to the Stage D gate.",
            f'python {_q(os.path.join(scripts, "quick_ocr.py"))} {_q(out_dir)}',
            argv=_py("quick_ocr.py", out_dir), reads=[out_dir], writes=[out_dir])
        add("semantic dedup (Stage C)",
            "collapses near-identical frames into canonical slides.",
            f'python {_q(os.path.join(scripts, "dedup_semantic.py"))} '
            f'{_q(out_dir)}',
            argv=_py("dedup_semantic.py", out_dir), reads=[out_dir], writes=[out_dir])
    else:
        slide_route = None
        if speech_files:
            warnings.append(
                "No slides of any kind — this becomes a transcript-only note. "
                "If the user has a deck (PDF or photos), get it before "
                "synthesising: a transcript-only note loses every figure.")

    if slide_route:
        vlm = "none" if no_gpu else "local" if stay_local else None
        v_argv = _py("vlm_signals.py", out_dir, *(["--vlm-engine", vlm] if vlm else []))
        add("VLM signals (Stage D)",
            {"none": "--no-gpu: no slide-vision model is run; the notes use the slides' "
                     "own text (PDF / OCR). The step still has to run: the next ones read "
                     "its output.",
             "local": "semantic signals per canonical slide, by ollama on this machine "
                      "(local-only mode is on: slide images stay here). ==Never skip for "
                      "speed.=="}.get(
                vlm,
                "semantic signals per canonical slide (no OCR — Stage B/PDF text is "
                "the text source), by ollama on this machine. ==Never skip for "
                "speed.== No ollama -> `--vlm-engine none`."),
            _cmd(v_argv), argv=v_argv, reads=[out_dir], writes=[out_dir],
            network="none" if vlm == "none" else "loopback",
            gpu=vlm != "none")
    if speech_files and ground_dir != out_dir:
        # ground_slides.py (and the viewer) read transcript.json from the lecture dir
        # itself, so the chosen timeline's transcript has to sit there.
        add("pick the timeline transcript",
            "Stage E and the web viewer read transcript.json from the lecture dir "
            "itself. Decide which source is the note's timeline (the one whose clock "
            "the slides are aligned to) and put its transcript there.",
            f'copy {_q(os.path.join(ground_dir, "transcript.json"))} '
            f'{_q(os.path.join(out_dir, "transcript.json"))}'
            '   # <- swap in whichever ASR dir is the timeline',
            reads=[os.path.join(ground_dir, "transcript.json")],
            writes=[os.path.join(out_dir, "transcript.json")])
    if slide_route:
        if speech_files:
            add("transcript grounding (Stage E)",
                "ties each slide to the words spoken over it. ==Never skip.==",
                f'python {_q(os.path.join(scripts, "ground_slides.py"))} '
                f'{_q(out_dir)}',
                argv=_py("ground_slides.py", out_dir), reads=[out_dir], writes=[out_dir])

    # --- Synthesis + HTML viewer --------------------------------------
    plan_json = os.path.join(out_dir, "seg_plan.json")
    w_argv = _py("build_single_talk_web.py", out_dir, "--plan", plan_json, "--video",
                 speech_files[0] if len(speech_files) == 1 else "<TIMELINE_RECORDING>",
                 ) if speech_files else None
    w_reads = [out_dir] + (speech_files if len(speech_files) == 1 else [])
    if speech_files:
        add("segment plan (Claude)",
            f"read transcript.json and the slides, then write {plan_json}: a JSON list, "
            'one row per topic — {"seg": 1, "start": "00:00", "end": "05:30", "slug": '
            '"opening", "title_zh": "開場"}. Rows must not overlap and the last one ends '
            "where the recording ends.", None,
            reads=[out_dir], writes=[plan_json], network=None)
        add("assemble the web viewer folder",
            "cuts the transcript into the planned segments and lists the L3/*.md note "
            "files Stage F has to write next.",
            _cmd(w_argv), argv=w_argv, reads=w_reads, writes=[out_dir])
    if slide_route or speech_files:
        add("Stage F synthesis (Claude)",
            "the only step that costs tokens: read the stage outputs and write "
            "the vault note, then render embeds + finalize."
            + (" Also write the L3/*.md files the previous step listed."
               if speech_files else ""), None,
            reads=[out_dir], network=None)   # whichever LLM the agent uses
    if speech_files:
        add("web viewer export (default whenever there is a recording)",
            "single talks get the synced HTML viewer too, not just workshops; an "
            "audio-only recording works the same way. It refuses while an L3 file is "
            "missing. Needs pandoc."
            + (" Compression default is H.265 CRF 24 (self-use); --codec h264 when "
               "sharing to machines you can't verify." if video else ""),
            _cmd(w_argv + ["--export"]), argv=w_argv + ["--export"],
            reads=w_reads, writes=[out_dir])

    # --- Things this router refuses to guess about ---------------------
    for p in buckets["convert_first"]:
        warnings.append(
            f"{os.path.basename(p)}: convert to PDF first (export from "
            "PowerPoint/Word), then re-run this router — there is no conversion "
            "step in this pipeline and adding one silently would be a guess "
            "about fonts and layout.")
    if images and not deck_images:
        warnings.append(
            f"{len(images)} image(s) present but fewer than {DECK_MIN_IMAGES} — "
            "treated as incidental photos, not a deck. Pass the folder to "
            "build_slides_from_images.py explicitly if they really are slides.")
    if len(video) > 1:
        warnings.append(
            f"{len(video)} videos: if they are segments of ONE talk, the "
            "capture-time alignment in step 0 is what orders them — do NOT "
            "concatenate by filename.")

    return {
        "plan_schema": PLAN_SCHEMA,
        "input_dir": in_dir,
        "out_dir": out_dir,
        "inputs": {k: [os.path.basename(p) for p in v]
                   for k, v in buckets.items() if v},
        "slide_route": slide_route,
        "questions": questions,
        "steps": steps,
        "warnings": warnings,
    }


def print_plan(plan):
    print(f"material: {plan['input_dir']}")
    for k, v in plan["inputs"].items():
        shown = ", ".join(v[:6]) + (" …" if len(v) > 6 else "")
        print(f"  {k:<14} {len(v):>3}  {shown}")
    print(f"  slide route:   {plan['slide_route'] or 'NONE (transcript-only)'}")

    if plan["questions"]:
        print("\n== ask the user FIRST ==")
        for q in plan["questions"]:
            print(f"  ?? {q}")

    print("\n== plan ==")
    for s in plan["steps"]:
        print(f"\n  {s['n']}. {s['what']}")
        print(f"     why: {s['why']}")
        if s["cmd"]:
            print(f"     {s['cmd']}")
        else:
            print("     (no command — this step is Claude's)")

    if plan["warnings"]:
        print("\n== warnings ==")
        for w in plan["warnings"]:
            print(f"  !! {w}")
    print("\n(plan only — nothing was run and nothing was written)")


def main():
    ap = argparse.ArgumentParser(
        description="Classify dropped lecture material and print the pipeline "
                    "to run. Plan only — never executes anything.")
    ap.add_argument("dir", help="folder holding the dropped material")
    ap.add_argument("--recursive", action="store_true",
                    help="also scan subfolders (default: top level only)")
    ap.add_argument("--out-dir", default=None,
                    help="lecture output dir to put in the printed commands "
                         "(default: <dir>/_lecture)")
    ap.add_argument("--no-gpu", action="store_true",
                    help="plan for a computer without an NVIDIA card: Groq "
                         "transcription (audio is uploaded), no slide-vision model")
    ap.add_argument("--json", action="store_true",
                    help="emit the machine-readable plan instead of the "
                         "human-readable one")
    args = ap.parse_args()

    in_dir = os.path.abspath(args.dir)
    if not os.path.isdir(in_dir):
        print(f"ERROR: not a directory: {in_dir}", file=sys.stderr)
        sys.exit(2)
    out_dir = os.path.abspath(args.out_dir) if args.out_dir else os.path.join(
        in_dir, "_lecture")

    buckets = classify(in_dir, args.recursive)
    if not any(buckets[k] for k in ("video", "audio", "pdf", "image",
                                    "convert_first")):
        print(f"ERROR: no usable lecture material in {in_dir} "
              f"(looked for video/audio/pdf/images)", file=sys.stderr)
        sys.exit(2)

    plan = build_plan(buckets, in_dir, out_dir, no_gpu=args.no_gpu)
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print_plan(plan)


if __name__ == "__main__":
    main()
