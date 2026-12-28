# -*- coding: utf-8 -*-
"""Look at a folder of dropped lecture material and print the pipeline to run.

    python route_inputs.py <dir> [--recursive] [--json] [--why] [--out-dir DIR]
                           [--no-gpu | --gpu] [--asr groq|cpu]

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

The plan fits the computer it is printed on. Without a usable NVIDIA card (or with
`--no-gpu`) slide vision is switched off (`--vlm-engine none`) and transcription runs on
the processor with the small model; nothing is uploaded. ==A GROQ_API_KEY alone changes
nothing==: the audio goes to Groq only with `--asr groq`, or after a person at the keyboard
answers yes to a question that names the receiver and the size. With no one to ask (an AI
agent, a pipe, `--json`) the plan stays local and one warning says how to choose Groq. `--gpu` prints the graphics-card plan regardless. In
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
from _common import (SKILL_DIR, cpu_minutes, cuda_status, gpu_total_mb, local_only,  # noqa: E402
                     media_duration, ollama_ready, python_cmd, say)

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts", ".m2ts", ".webm", ".wmv", ".3gp")
AUDIO_EXT = (".m4a", ".mp3", ".wav", ".flac", ".aac", ".ogg", ".opus", ".wma", ".amr")
PDF_EXT = (".pdf",)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff")
# Formats with no extraction path of their own: converting them is a separate
# decision (and a separate tool), not something this router should invent.
CONVERT_FIRST_EXT = (".pptx", ".ppt", ".docx", ".doc", ".key", ".odp")

OUT_NAME = "_lecture"       # default output folder, inside the material folder

# Below this, loose images read as incidental photos rather than a slide deck.
DECK_MIN_IMAGES = 3


def classify(d, recursive=False):
    """-> {"video": [...], "audio": [...], "pdf": [...], "image": [...],
           "convert_first": [...], "other": [...]} with absolute paths."""
    buckets = {"video": [], "audio": [], "pdf": [], "image": [],
               "convert_first": [], "other": []}
    if recursive:
        walked = []
        for root, dirs, files in os.walk(d):
            dirs[:] = [x for x in dirs if x != OUT_NAME]    # an earlier run's own output
            walked += [os.path.join(root, f) for f in files]
        paths = sorted(walked)
    else:
        # scandir, not glob: a folder named "2026-07 [workshop]" is a character
        # class to glob and silently matches nothing.
        paths = sorted(os.path.join(d, e.name)
                       for e in os.scandir(d) if e.is_file())
    for p in paths:
        ext = os.path.splitext(p)[1].lower()
        if (os.path.basename(p) in ("audio.wav", "groq_audio.mp3")
                and os.path.isfile(os.path.join(os.path.dirname(p), "metadata.json"))):
            continue        # left behind by a transcription that was run in this folder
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
    return f'"{p}"' if re.search(r"[\s()&;,'\[\]{}]", p) else p


# `<LANG>`, `<SECONDS>`, `<REC_NAME>`: values only a human can supply.
_PLACEHOLDER = re.compile(r"<[^<>]+>")
PLAN_SCHEMA = 2     # 1: steps had cmd only · 2: + argv/network/gpu/reads/writes (additive)


def _py(script, *args):
    """argv for one pipeline script: ["python", <absolute script path>, *args]."""
    return ["python", os.path.join(HERE, script)] + [str(a) for a in args]


def _cmd(argv):
    """The copy-pastable string of an argv list."""
    return " ".join([argv[0]] + [_q(a) for a in argv[1:]])


def build_plan(buckets, in_dir, out_dir, no_gpu=False, asr=None, vlm=None):
    """-> {"inputs": {...}, "questions": [...], "steps": [...], "warnings": [...]}

    Each step is {"n", "what", "why", "cmd"|None} plus the structured fields
    described in the module docstring (argv, program, script, args, network,
    gpu, reads, writes, placeholders, runnable). `cmd` is a string with real
    paths already substituted and quoted; `argv` is the same command unquoted.
    ``asr="groq"`` uploads the audio of a computer without a card to Groq; anything
    else, None included, transcribes on that computer;
    ``vlm="none"`` switches slide vision off on one that has a card but no ollama.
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
                     else ["--word-timestamps", "--device", "cpu", "--model", "small"] if stay_local or asr != "groq"
                     else ["--engine", "groq"])
        use_groq = "groq" in asr_flags
        if use_groq:
            warnings.append(
                say("轉錄會把錄音上傳到 Groq，要先設定 GROQ_API_KEY（免費申請：https://console.groq.com/keys ）。"
                    "==錄音裡有病人資料就不能上傳==：加上 --asr cpu 重跑這個計畫，就會留在這台電腦。",
                    "transcription uploads the audio to Groq. Set GROQ_API_KEY "
                    "first (free key: https://console.groq.com/keys). ==Never do this with a "
                    "recording that contains patient information== — re-run this router with "
                    "--asr cpu (or LECTURE_LOCAL_ONLY=1) for a plan that stays on this computer."))
        if not no_gpu:
            add("GPU pre-flight",
                "Whisper needs ~5-6 GB free VRAM; running it against a loaded model "
                "OOMs mid-stage or fragments silently.",
                f'python {_q(os.path.join(scripts, "gpu_check.py"))} '
                f'--out-dir {_q(out_dir)} --min-free-mb 6000',
                argv=_py("gpu_check.py", "--out-dir", out_dir, "--min-free-mb", 6000),
                writes=[out_dir])
            warnings.append(say(
                "這是用 NVIDIA 顯示卡的計畫。顯示卡跑不動的話，加上 --no-gpu 重跑這個計畫。",
                "This plan uses the NVIDIA card. If it does not cope, re-run this router with --no-gpu."))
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
                say("沒有投影片，筆記裡不會有圖。手上有講義 PDF 或投影片照片的話，先放進同一個資料夾再重跑。",
                    "No slides of any kind — this becomes a transcript-only note. "
                    "If the user has a deck (PDF or photos), get it before "
                    "synthesising: a transcript-only note loses every figure."))

    if slide_route and not stay_local:
        # No argv: a model has to look, and nothing is handed to one before the user said yes.
        c_argv = _py("slide_check.py", "look", out_dir)
        add("compare the slides with the read text (asks first)",
            "every slide next to its text, by a cheap model that sees images; only wrong slides are typed out "
            "again. This command searches for patient data here, prints the cost and stops: ask the user, then "
            "run it again with --user-agreed and follow what it prints (SKILL.md, Step 8b). The yes covers slide "
            "images only, not the recording. No, or no network: `slide_check.py skip` and go on.",
            _cmd(c_argv), reads=[out_dir], writes=[out_dir], network=None)
        steps[-1]["person_argv"] = c_argv    # printed like the others, but not for a program to run blindly
    if slide_route:
        vlm = "none" if no_gpu or vlm == "none" else "local" if stay_local else None
        v_argv = _py("vlm_signals.py", out_dir, *(["--vlm-engine", vlm] if vlm else []))
        add("VLM signals (Stage D)",
            {"none": "no slide-vision model is run; the notes use the slides' "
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
            f'{"copy" if os.name == "nt" else "cp"} {_q(os.path.join(ground_dir, "transcript.json"))} '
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
    if speech_files:
        # After Stage E on purpose: the hints come from the words on the slides, and
        # before it the list said "glossary: NONE".
        f_argv = _py("flag_asr_suspects.py", "--dir", out_dir)
        add("flag ASR suspects",
            "flags garbled terms for synthesis to verify. ==Never auto-corrects== "
            "— a confident wrong term is worse than a visible garble.",
            _cmd(f_argv), argv=f_argv, reads=[out_dir], writes=[out_dir])

    # --- Synthesis + HTML viewer --------------------------------------
    plan_json = os.path.join(out_dir, "seg_plan.json")
    w_argv = _py("build_single_talk_web.py", out_dir, "--plan", plan_json, "--video",
                 speech_files[0] if len(speech_files) == 1 else "<TIMELINE_RECORDING>",
                 "--name", os.path.basename(in_dir.rstrip("/\\")) or "lecture",
                 ) if speech_files else None
    w_reads = [out_dir] + (speech_files if len(speech_files) == 1 else [])
    if speech_files:
        add("segment plan (Claude)",
            f"read transcript.json and the slides, then write {plan_json}: a JSON list, "
            'one row per topic — {"seg": 1, "start": "00:00", "end": "05:30", "slug": '
            '"opening", "title_zh": "開場"}. Rows must not overlap and the last one ends '
            "where the recording ends.", None,
            reads=[out_dir], writes=[plan_json], network=None)
        add("captions and exact pictures (Claude)",
            "both are defaults where they apply. Talk not in the reader's language: "
            "captions.py prepare, translate, captions.py merge, BEFORE the next step. "
            "Hands-on demo or live scan: list the seconds that show labels, measurements "
            "and positions, and take them with grab_frames.py. Neither applies to a slide "
            "talk in the reader's own language. -> reference/pipeline.md#web-export", None,
            reads=[out_dir], writes=[out_dir], network=None)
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
        # no card = usually a laptop: no hour-long re-encode, no H.265 it may not play
        e_flags = ["--export"] + (["--no-compress"] if no_gpu else [])
        add("web viewer export (default whenever there is a recording)",
            "single talks get the synced HTML viewer too, not just workshops; an "
            "audio-only recording works the same way. It refuses while an L3 file is "
            "missing. Needs pandoc."
            + (" Compression default is H.265 CRF 24 (self-use); --codec h264 when "
               "sharing to machines you can't verify." if video else ""),
            _cmd(w_argv + e_flags), argv=w_argv + e_flags,
            reads=w_reads, writes=[out_dir])

    # --- Things this router refuses to guess about ---------------------
    for p in buckets["convert_first"]:
        warnings.append(
            say(f"{os.path.basename(p)}：先用 PowerPoint／Word／Keynote 開啟，另存成 PDF 放回同一個資料夾，再重跑這個計畫。",
                f"{os.path.basename(p)}: convert to PDF first (export from "
                "PowerPoint/Word), then re-run this router — there is no conversion "
                "step in this pipeline and adding one silently would be a guess "
                "about fonts and layout."))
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


# What each step does, for a reader who has never seen the pipeline. Keyed by the start of
# the step's `what`; `why` stays the maintainer's reason (--why, --json).
PLAIN = [
    ("capture-time alignment", "讀出每個檔案的拍攝時間，排出先後", "read when each file was captured"),
    ("GPU pre-flight", "確認顯示卡有空", "check that the graphics card is free"),
    ("transcribe ", "把聲音變成逐字稿", "turn the speech into a transcript"),
    ("measure the real offsets", "用聲音比對各個錄音差幾秒", "measure how far apart the recordings are"),
    ("extract PDF", "取出 PDF 每一頁的文字和圖", "take the text and picture of every PDF page"),
    ("build slides from the PDF", "把 PDF 頁面排進錄音的時間", "place the PDF pages along the recording"),
    ("build slides from", "把投影片照片照拍攝順序排好", "put the slide photos in order"),
    ("extract frames", "從影片裡抓出每一張投影片或畫面", "take the slides or pictures out of the video"),
    ("quick OCR", "讀出畫面上的字", "read the text on them"),
    ("semantic dedup", "同一張投影片只留一張", "keep one picture per slide"),
    ("compare the slides", "對照每張投影片和讀出的字（先問你；同意了，投影片圖和字會送給 AI）",
     "compare each slide with its text (asks first; with a yes the slide images and text go to your AI)"),
    ("VLM signals", "記錄每張投影片的類型", "note what kind of slide each one is"),
    ("pick the timeline", "選一個錄音當時間軸", "choose the recording that sets the clock"),
    ("transcript grounding", "把投影片對到講它的那段話", "tie each slide to the words spoken over it"),
    ("flag ASR", "列出可能聽錯的字，不會自動改", "list words that may be misheard; nothing is changed"),
    ("segment plan", "把課分成幾段", "divide the talk into segments"),
    ("captions and exact", "外語課：做雙語字幕。示範動作或超音波的影片：補抓有標籤、有量測的畫面。都不是就跳過",
     "foreign-language talk: bilingual captions; demonstration or scan: the exact pictures; otherwise skip"),
    ("assemble the web viewer", "照分段切好逐字稿，列出要寫的筆記", "cut the transcript by segment and list the notes to write"),
    ("Stage F", "寫每一段的筆記和全場總整理", "write the notes and the overview"),
    ("web viewer export", "產生網頁", "make the web page"),
]


def plain(what):
    for start, zh, en in PLAIN:
        if what.startswith(start):
            tail = what[len(start):] if start == "transcribe " else ""
            return say(zh, en) + (say("：", ": ") + tail if tail else "")
    return what


def short_cmd(step):
    """The step's command as typed from the folder the user is in."""
    argv = step["argv"] or step.get("person_argv")
    if not argv:
        return step["cmd"]
    script = argv[1]
    if os.path.normcase(os.getcwd()) == os.path.normcase(SKILL_DIR):
        script = os.path.relpath(script)
    line = " ".join([python_cmd(), _q(script)] + [_q(a) for a in argv[2:]])
    # forward slashes work in PowerShell and in Git Bash, which AI agents use on Windows
    return line.replace("\\", "/") if os.name == "nt" else line


def agent_prompt(plan):
    """What to paste into Claude Code (opened in this folder) to have all of it done."""
    if not plan["questions"]:
        speech_zh = speech_en = ""
    else:
        # the transcription step only: slide vision may use the internet too, and that is no yes to Groq
        cloud = any(s["network"] == "internet" for s in plan["steps"] if s["what"].startswith("transcribe "))
        speech_zh = "講者說的是【中文／英文／中英夾雜，選一個】。錄音【有／沒有】病人資料。" + (
            "錄音可以上傳到 Groq 轉錄，route_inputs.py 加 --asr groq。" if cloud else "錄音留在這台電腦轉錄，不要上傳。")
        speech_en = "The speaker uses [English / Mandarin / both]. The recording [has / has no] patient information. " + (
            "The recording may be uploaded to Groq for transcription: give route_inputs.py --asr groq. " if cloud else
            "Transcribe on this computer; do not upload the recording. ")
    return say(f"請讀 SKILL.md，把「{plan['input_dir']}」裡的課程整理成筆記網頁。{speech_zh}"
               "筆記用繁體中文。先跑 scripts/check_setup.py 和 scripts/route_inputs.py，照印出來的順序做，"
               "不用寫進 vault。做完核對一遍筆記和投影片，再告訴我網頁檔在哪裡。",
               f"Read SKILL.md and turn the lecture in \"{plan['input_dir']}\" into the notes page. {speech_en}"
               "Run scripts/check_setup.py and scripts/route_inputs.py first and follow the printed order. "
               "No vault note is needed. Check the notes against the slides, then tell me where the page is.")


def print_plan(plan, why=False):
    kinds = {"video": ("影片", "video"), "audio": ("錄音", "audio"), "pdf": ("PDF", "PDF"),
             "image": ("圖片", "images"), "convert_first": ("要先轉成 PDF", "convert to PDF first"),
             "other": ("用不到的檔案", "not used")}
    print(say("素材：", "material: ") + plan["input_dir"])
    for k, v in plan["inputs"].items():
        shown = ", ".join(v[:6]) + (" …" if len(v) > 6 else "")
        print(f"  {say(*kinds[k])}  {len(v)}  {shown}")
    if not plan["slide_route"]:
        print(say("  沒有投影片：會做成只有文字的筆記", "  no slides: this becomes a transcript-only note"))
    for line in plan.get("computer") or []:
        print(line)

    if plan["questions"]:
        print("\n" + say("== 先決定一件事 ==", "== decide this first =="))
        print(say("  講者說哪種語言？把下面的 <LANG> 換成：zh（中文）、en（英文）、bilingual（中英夾雜）。\n"
                  "  選錯的話，逐字稿會整份不能用。",
                  "  Which language is spoken? Replace <LANG> below with en, zh (Mandarin) or bilingual "
                  "(both mixed).\n  A wrong choice makes the whole transcript unusable."))
        if why:
            for q in plan["questions"]:
                print(f"  ?? {q}")

    print("\n" + say("== 最省事：交給 AI 做 ==", "== easiest: let an AI agent do it =="))
    print(say("  在 lecture-to-notes 資料夾打開 Claude Code，貼上：", "  Open Claude Code in the lecture-to-notes folder and paste:"))
    print(f"\n  {agent_prompt(plan)}")

    print("\n" + say("== 或自己一步一步跑（標「AI 寫」的步驟仍要 AI）==",
                     "== or run it yourself, in this order (the AI steps still need one) =="))
    for s in plan["steps"]:
        print(f"\n  {s['n']}. {plain(s['what'])}")
        if why:
            print(f"     {s['what']}: {s['why']}")
        if s["cmd"]:
            print(f"     {short_cmd(s)}")
        else:
            print(say("     （AI 寫，沒有指令）", "     (no command: your AI agent writes this)"))

    if plan["warnings"]:
        print("\n" + say("== 注意 ==", "== warnings =="))
        for w in plan["warnings"]:
            print(f"  !! {w}")
    print("\n" + say("（以上只是計畫，還沒有執行任何東西）", "(plan only — nothing was run and nothing was written)"))


def describe_computer(plan, buckets, note):
    """Lines about time and privacy for THIS computer and THIS material."""
    out = [f"  {note}"] if note else []
    speech = buckets["video"] + buckets["audio"]
    if not speech:
        return out
    argv = next(s["argv"] for s in plan["steps"] if s["what"].startswith("transcribe "))
    total = sum(media_duration(p) or 0 for p in speech)
    if total:
        mins = max(1, round(total / 60))
        if "groq" in argv:
            out.append(say(f"  錄音共 {mins} 分鐘，上傳到 Groq 轉錄，通常幾分鐘內完成",
                           f"  {mins} min of recording, transcribed at Groq, usually within minutes"))
        elif "cpu" in argv:
            lo, hi = cpu_minutes("small", total)
            out.append(say(f"  錄音共 {mins} 分鐘，在這台電腦轉錄大約要 {lo} 到 {hi} 分鐘",
                           f"  {mins} min of recording; transcribing here takes roughly {lo} to {hi} min"))
    out.append(say("  錄音會上傳到 Groq。有病人資料就不要這樣做，改加 --asr cpu", "  The audio is uploaded to Groq. "
                   "Never do that with patient information: add --asr cpu instead") if "groq" in argv else
               say("  錄音留在這台電腦。寫筆記時，逐字稿和投影片會交給你用的 AI",
                   "  The recording stays on this computer. Writing the notes sends the transcript and slides to your AI"))
    return out


def upload_size(speech):
    """How much audio would be sent: what groq_asr makes of it (64 kbps mono)."""
    total = sum(media_duration(p) or 0 for p in speech)
    if not total:
        return say("長度讀不出來", "length unknown")
    mins, mb = max(1, round(total / 60)), max(0.1, total * 8000 / 1e6)
    return say(f"{mins} 分鐘，壓縮後約 {mb:.1f} MB", f"{mins} min, about {mb:.1f} MB once compressed")


def ask_upload(speech):
    """Ask the person at the keyboard. Anything but a clear yes keeps the audio here."""
    print(say("這台電腦設了 Groq 金鑰，可以把錄音交給 Groq 轉錄：快很多，中文也準很多。\n"
              f"  會上傳：{len(speech)} 個檔案的聲音（{upload_size(speech)}），傳到 Groq 公司的伺服器（api.groq.com）。\n"
              "  錄音裡有病人資料，或你沒有權利外傳，就不要上傳。",
              "A Groq key is set on this computer, so Groq could transcribe the recording: much faster, and "
              "far better on Mandarin.\n"
              f"  Uploaded: the sound of {len(speech)} file(s) ({upload_size(speech)}), to the servers of the "
              "company Groq (api.groq.com).\n"
              "  Do not upload patient information or a recording you may not share."))
    try:
        answer = input(say("要上傳嗎？要就輸入 y，直接按 Enter 是留在這台電腦 [y/N] ",
                           "Upload it? Type y for yes; Enter keeps it on this computer [y/N] "))
    except EOFError:        # nobody there after all
        print()
        return False
    return answer.strip().lower() in ("y", "yes")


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
    card = ap.add_mutually_exclusive_group()
    card.add_argument("--no-gpu", action="store_true",
                      help="plan for a computer without an NVIDIA card (chosen by itself when "
                           "this one has none)")
    card.add_argument("--gpu", action="store_true",
                      help="plan for an NVIDIA card even if none is found here")
    ap.add_argument("--asr", choices=["groq", "cpu"], default=None,
                    help="without a card: groq = upload the audio to Groq (needs GROQ_API_KEY), "
                         "cpu = stay on this computer (default). With a key set and a person at the "
                         "keyboard, the script asks first")
    ap.add_argument("--why", action="store_true",
                    help="also print the reason behind each step (for agents and maintainers)")
    ap.add_argument("--json", action="store_true",
                    help="emit the machine-readable plan instead of the "
                         "human-readable one")
    args = ap.parse_args()

    in_dir = os.path.abspath(args.dir)
    if not os.path.isdir(in_dir):
        is_file = os.path.isfile(in_dir)
        print(say(f"錯誤：{'這是一個檔案，請給它所在的資料夾' if is_file else '找不到這個資料夾'}：{in_dir}",
                  f"ERROR: not a directory{' (give the folder the file is in)' if is_file else ''}: {in_dir}"),
              file=sys.stderr)
        sys.exit(2)
    out_dir = os.path.abspath(args.out_dir) if args.out_dir else os.path.join(
        in_dir, OUT_NAME)

    buckets = classify(in_dir, args.recursive)
    if not any(buckets[k] for k in ("video", "audio", "pdf", "image",
                                    "convert_first")):
        print(say(f"錯誤：{in_dir} 裡沒有可以用的素材（影片、錄音、PDF 或投影片照片）。"
                  "檔案放在子資料夾的話，加上 --recursive。",
                  f"ERROR: no usable lecture material in {in_dir} "
                  f"(looked for video/audio/pdf/images; add --recursive for subfolders)"), file=sys.stderr)
        sys.exit(2)

    note, vlm = "", None
    no_gpu = args.no_gpu
    if not (args.no_gpu or args.gpu):
        usable, why = cuda_status()
        if not usable:
            no_gpu, note = True, why
    if not no_gpu and not args.gpu and (gpu_total_mb() < 5500 or not ollama_ready()[1]):
        vlm = "none"
    asr, unused_key = args.asr or "cpu", False
    speech = buckets["video"] + buckets["audio"]
    if (not args.asr and no_gpu and speech and not local_only()
            and (os.environ.get("GROQ_API_KEY") or "").strip().startswith("gsk_")):
        if not args.json and sys.stdin and sys.stdin.isatty() and sys.stdout.isatty():
            asr = "groq" if ask_upload(speech) else "cpu"
        else:
            unused_key = True
    plan = build_plan(buckets, in_dir, out_dir, no_gpu=no_gpu, asr=asr, vlm=vlm)
    if unused_key:
        plan["warnings"].append(say(
            f"有設 Groq 金鑰但沒有使用，錄音留在這台電腦。錄音的主人同意上傳到 Groq（{upload_size(speech)}）"
            "才加 --asr groq 重跑；AI 要先問過使用者，不要自己加。",
            f"A Groq key is set but not used: the recording stays on this computer. Re-run with --asr groq only if "
            f"its owner agrees to upload it to Groq ({upload_size(speech)}); an AI agent must ask the user first."))
    if args.json:
        if python_cmd() != "python":        # `python` on PATH is another interpreter
            for s in plan["steps"]:
                if s["argv"]:
                    s["argv"][0] = s["program"] = sys.executable
                    s["cmd"] = " ".join(_q(a) for a in s["argv"])
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        plan["computer"] = describe_computer(plan, buckets, note)
        print_plan(plan, why=args.why)


if __name__ == "__main__":
    import _update_check  # repo-only; prints one line when a newer release exists
    _update_check.register()
    main()
