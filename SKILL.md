---
name: lecture-to-notes
description: "Turn a lecture/conference recording (video or audio: MOV/MP4/M4A/MP3/WAV) into structured vault notes via local GPU transcription + slide extraction — 演講影片, 演講音檔, 上課錄影, '整理演講', '影片轉筆記', '音檔轉筆記', or a dropped media file. Handles batch runs."
allowed-tools: Read Write Edit Bash Glob Grep Agent
---

# Lecture-to-Notes

Turn a lecture recording (video or audio-only) into structured notes. Every heavy
stage runs locally at 0 Claude tokens; Claude only does the final synthesis. This
page is the map; detail lives in `reference/`, one topic per file.

| File | What is in it |
|---|---|
| `reference/pipeline.md` | Per-stage flags, thresholds, JSON schemas, timeouts, observability |
| `reference/note-spec.md` | Note quality spec, tier scoring, width table, synthesis prompt requirements |
| `reference/segmented-mode.md` | Multi-talk workshop folders → per-segment L2/L3 + Hub + web viewer |
| `reference/multi-camera.md` | One long recording + many phone clips/photos → one timeline |
| `reference/decisions.md` | Post-mortems, benchmarks, wrong turns, VRAM measurements |

## HARD RULES

1. ==ASK the user what language the speaker(s) used== (English / Mandarin /
   bilingual code-switching) before transcribing. There is no default and
   `transcribe_video.py` exits without `--lang`. A wrong guess makes Whisper
   hallucinate Chinese from accented English and the transcript is unusable.
2. ==Never skip Stage D (VLM) or Stage E (grounding)== for speed or for a
   deadline. ==The user has not set a deadline; do not invent one.== If a stage
   really is too slow (>2 h ETA), report the ETA and ask. The one sanctioned way
   past Stage D is `--vlm-engine none` on a machine without
   ollama: explicit, announced, recorded (`skip_reason=vlm_not_run`), OCR/PDF text
   only — never chosen silently.
3. ==Never auto-correct the transcript.== Flag suspects, let synthesis resolve
   them. Both auto-correction passes ever built were measured and retired — see
   `reference/decisions.md#asr-auto-correction`. Do not add an auto-apply mode.
4. ==Do not bypass the collapse auto-retry.== `transcribe_video.py` auto-runs
   `retranscribe_segment.py --auto` on detected token-collapse. If collapses
   survive that, escalate (wider beam + `--no-repeat-ngram-size` + a glossary),
   never skip.
5. ==The VLM does not do OCR.== Stage D asks only for semantic signals. Text
   comes from Stage B `quick_text`, Stage B2 `clean_text`, or `pdf_text.json`.
   `ocr.vlm_text` is an always-empty compatibility field. The slide check (Step 8b) is a
   separate, asked-for step: it may replace the text of single wrong slides.
6. ==Serialize all GPU work.== Whisper and the VLM may not run concurrently on an
   8 GB card, and frame extraction must not run alongside transcription.
7. ==On an 8 GB card, never exceed `--batch-size 4` with `--beam-size 10`==, and
   never combine `--beam-size 15` with sequential mode — that crashes
   (`0xC0000005`). These are memory ceilings for the anti-collapse retry, ==not a
   recommended first pass== — first pass is the bare defaults (Step 4).
8. ==Director batch dispatch==: for a multi-lecture batch, dispatch Steps 1–9 as
   one subagent and Step 10 synthesis as a separate fresh subagent, spawned only
   after `slides_grounded.json` exists. A single subagent bounces during the long
   GPU waits and burns 30+ min of wall time per lecture.
9. ==Order material by REAL CAPTURE TIME — never by filename, never by the
   printed agenda.== Filenames are labels, not clocks: a camcorder counter
   restarts across days (a two-day shoot has two `00000`), a recorder's
   `240526_1119.mp3` sorts into the middle of the video files, and on-site
   `-1-`/`-2-` labels get stuck on the wrong file. Run
   `scripts/batch/course_timeline.py` BEFORE segmenting any multi-source course;
   `manifest.json` clip order and `L1_coarse.md` section order must both be
   built from it. An agenda is not a clock either — the 2024-05 Conference-Y
   conference ran ~25 min early on day 1 and ~35 min late on day 2, while its
   break gaps matched to the minute.
10. ==🚫 PHI red line==: if the recording contains patient-identifiable content
   (case discussion, ward rounds, named patients), transcribe LOCAL ONLY — drop
   `--engine groq`. When unsure, ask; default to local. ==Never add `--asr groq`,
   `--engine groq` or `--allow-remote-ollama` on your own==, whatever key is set: first tell
   the user what is sent, to whom and how big it is, and get a yes. `LECTURE_LOCAL_ONLY=1`
   (or config `privacy.local_only: true`) makes every route that would send audio or
   slide images out — Groq, Gemini, an ollama on another host, ollama's hosted
   `-cloud` models, handing slides to a model in Step 8b — exit 2 before uploading anything. Stage D's default engine is
   ollama on this machine, so slide images stay here unless you change that. ==Stage F
   is different==: the agent writing the note reads the transcript, the slide text and
   any slide image it opens, so all of that goes to whichever LLM runs the agent, and
   this switch does not stop it.

## Input types and routing

First time on a computer: run `scripts/check_setup.py`; it names every missing piece and
the command that installs it. Run every script with the Python of the `.venv` folder in
this directory when there is one.

==Start here. `route_inputs.py` is the front door== — it classifies a folder and
prints the ordered commands plus the questions a human must answer. It is
plan-only: it never runs anything and never writes a file.

```bash
python <skill-dir>/scripts/route_inputs.py <material_dir> [--recursive] [--out-dir DIR] [--no-gpu] [--asr groq|cpu] [--json]
```
`--no-gpu` = a computer without an NVIDIA card: transcription on the processor and
`--vlm-engine none`. `--asr groq` = the user agreed to upload the audio to Groq (needs
`GROQ_API_KEY`); a key without this flag uploads nothing. The printed commands run in order down to
the HTML viewer; the only blanks are the language and the two steps Claude writes itself.


| What is in the folder | Slide source | Route |
|---|---|---|
| Video, no deck | frames from the video | Path A — Steps 5–7 |
| Audio/video **+ PDF deck** (==preferred==) | PDF text + page renders | Path B — `render_pdf.py` → `build_slides_from_pdf.py` |
| Audio/video **+ loose slide images** (≥3) | the images themselves | Path B-images — `build_slides_from_images.py` |
| Audio only, no deck | none | Path C — transcript-only note |
| N-up handout PDF | cropped tiles | Path B-multi — `crop_multiup_pdf.py` first |
| **Multi-talk workshop folder** | per segment | `reference/segmented-mode.md` |
| One long recording + many phone clips/photos | per source | `reference/multi-camera.md` |
| `.pptx` / `.docx` / `.key` | — | convert to PDF yourself first; there is no conversion step here |

==Multi-source contract==: when two or more independent sources are present,
establish the timeline BEFORE anything else — `course_timeline.py <course_dir>`
for a course folder with a manifest (it writes `_seg/real_timeline.json`, maps
photos onto the recordings, and with `--reorder-manifest` fixes clip order at
the root), or `media_capture_index.py --emit-alignment alignment.json` for a
loose material folder.
==Capture timestamps are HYPOTHESES; transcript cross-correlation
(`xcorr_media_offsets.py`) is EVIDENCE.== A source whose `reliable` flag is false
got its start from mtime or has none — it must not be aligned on. Nothing is ever
auto-corrected: a claimed-vs-measured disagreement >5 s is flagged
`"conflict": true` for a human to judge. Details in `reference/multi-camera.md`.

## Pipeline

One command plus its purpose per step; flags, thresholds and outputs are in
`reference/pipeline.md`.

### Step 1 — Ask the language (mandatory, no command)

English / Mandarin / bilingual? Accented speakers? Code-switching mid-sentence?
Use AskUserQuestion if the user has not said. HARD RULE 1.

### Step 2 — Set up the lecture directory

One directory per lecture holds every intermediate; name it
`{date}_{speaker}_{topic}`, the shape `finalize_to_vault.py` parses.

### Step 3 — GPU pre-flight

```bash
python <skill-dir>/scripts/gpu_check.py --out-dir "$OUT_DIR" --min-free-mb 6000
```
Gate before transcription and again before Stage D. Exit `0` proceed, `1` warn
and proceed, `2` blocked — surface it, ==do not retry in a loop==. A card whose
*total* VRAM is under the threshold (2–4 GB laptops) is `GPU_TOO_SMALL`, exit
`0`: not contention, nothing will free up — proceed with the CPU path
(`transcribe_video.py --device cpu --model small`, or `--engine groq`).
→ `reference/pipeline.md#gpu-check`

### Step 4 — Transcribe

```bash
python <skill-dir>/scripts/transcribe_video.py "<media>" \
    --output-dir "$OUT_DIR" --lang <zh|en|bilingual|auto>
```
==Bare defaults ARE the production config== (asr-benchmark 2026-07-12 n=15,
`breeze25 / novad_nocond`: breeze25, beam 5, VAD off, conditioning off) — ==for
English too==: breeze25 ties large-v3 on English audio, so do not switch models.
Do not add `--beam-size 10` (loses recall, 1.7× time), `--initial-prompt` (invents
near-miss words) or `--model large-v3` on a first pass, and ==do not copy flags
from an older batch's run script==; the script prints a WARNING when you do.
Those flags belong only in the anti-collapse retry recipe.
Local faster-whisper by default; `--engine groq` is an optional offload (HARD
RULE 10) that needs `GROQ_API_KEY` — with no key the run STOPS (it never quietly
transcribes locally), and a Groq failure stops too unless `--groq-fallback local`.
A long recording goes up in ~20-min
chunks and finished ones are saved: after a failure, run the same command again and only
the missing chunks are sent. A suspected collapse in Groq's result is kept and listed in
`transcript.collapses.json`; it is not redone locally. The default model is `breeze25` where a local model dir is
configured; otherwise the script picks `large-v3` (card with 5.5 GB or more) or `small`
(processor) and downloads it. `small` is weak on Mandarin: say so to the user, and offer
`--model medium` or Groq.
Recordings over ~30 min go through the chunked runner instead.
→ `reference/pipeline.md#transcription`

**Transcript already exists elsewhere** (MLX Whisper, a hosted STT, captions, a human
transcript): import it instead of transcribing —
`python <skill-dir>/scripts/import_transcript.py <file.srt|.vtt|.json> --out-dir "$OUT_DIR"
[--engine NAME] [--model NAME]`. It writes the same `transcript.json`/`.txt`, never
touches the source, refuses to overwrite without `--force`; the next step is Step 5.

**Gemini as the primary transcript** (measured 2026-10-24: Gemini 97–100 % vs best local 64–85 %
on 15 course clips in 3 categories, 82 % vs 54–60 % on far-field hall audio). Allowed only where the
recording is non-PHI (HARD RULE 10) and ==the user has said yes to sending it out== — a project may
record a standing yes in its own AGENTS.md; everywhere else ask per recording, and without a yes run
the bare default above.
```bash
python <skill-dir>/scripts/asr_gemini_primary.py "<media>" -o "$OUT_DIR" --lang <zh|en|bilingual> \
    [--start <ISO wall clock>] [--extra <args for the breeze25 fallback>]
```
1. `--model breeze25` (bare default, ~10× realtime) → `transcript_anchor.{txt,json}` — the clock ==and the
   cross-check==: Gemini swaps names／terms and contradicts slides now and then, so a writer checks names
   and numbers against this file. `--anchor-model turbo` (beam 1, ~56×) clocks as well but its words
   are too poor to check against — use it only when speed matters more.
2. `scripts/gemini_asr.py` sends 10-min chunks to Gemini (`--via api` = REST API key; `--via agy` =
   the Antigravity CLI in headless mode, model `AGY_MODEL` = Gemini Neon (Medium); the accuracy figures
   in `reference/decisions.md` were measured with 3.8 Flash — ==read the terms-of-service note in its docstring first==)
   and re-anchors every line to the local clock (`ts_anchor.py`; a chunk < 50 % anchored is linearly
   rescaled instead). It also catches Gemini's silent failures: a chunk cut short (gap check against
   the local clock) and a repetition loop (resend, then drop the looping lines).
3. Chunks Gemini's filter refuses on every route ("blocked by Gemini's filters" — happens on medical
   talks) are transcribed by ==breeze25 for that chunk's range only== (`--fill-blocked breeze25`,
   cached in `*.part.fill`).
4. The result becomes `transcript.json`／`transcript.txt` (each JSON line has `source`: `gemini` |
   `breeze25`), so split_segments／build_L1／audit_note run unchanged; `transcript_source.json` records
   the path. Gemini failing outright (quota, network) → plain breeze25 for the whole file (old path).

HARD RULE 3 still holds: Gemini is a different ASR source, not a correction pass — never edit its
lines. Gemini is an LLM, so a number only it has (no slide, no second source) stays unconfirmed in
the note. `gemini_asr.py` alone (with `--anchor`, no fill) remains the way to add Gemini as a
==second== source next to an existing breeze25 transcript (e.g. old courses, far-field halls).
→ `reference/decisions.md#gemini-primary`, `#far-field-hall`.

**Far-field hall recordings** (audience seat, PA system, non-native speakers):
- Where sending audio out is allowed: add Gemini as a source (above) — 82 % vs 54–60 % term hits.
- Otherwise (offline): also run `--model large-v3` and Qwen3-ASR-1.7B, and give the writer
  all versions (65 % hits, mishearings 22 → 3).
- Either way, ==a number found in only one source is unconfirmed== until a slide or a second
  source agrees — the same model gave 58 % vs 150 % for one figure across two runs.
Audio pre-processing (band-pass, denoise, loudnorm, WPE) measured flat — don't.
→ `reference/decisions.md#far-field-hall`

### Step 5 — Stage A: frame extraction (Path A only)

```bash
python <skill-dir>/scripts/extract_slides.py "<video>" --output-dir "$OUT_DIR"
```
Writes `slides/frame_NNNN.jpg` + `slides/timestamps.json`, phash-deduping adjacent
near-identical frames. Path B/B-images skip this. → `reference/pipeline.md#stage-a`

### Step 6 — Stage B: quick OCR + entropy (Path A only)

```bash
python <skill-dir>/scripts/quick_ocr.py "$OUT_DIR"
```
RapidOCR on every frame → `slides_raw.json`. ==Required==: without it every slide
looks decorative to the Stage D gate. → `reference/pipeline.md#stage-b`

### Step 6-alt — Path B / B-images bridge

```bash
python <skill-dir>/scripts/render_pdf.py "<deck.pdf>" -o "$OUT_DIR"      # pdf_text.json + slides/page_NN.jpg
python <skill-dir>/scripts/build_slides_from_pdf.py    "$OUT_DIR"   [--audio <recording> [--slides-covered N|A-B]]
python <skill-dir>/scripts/build_slides_from_images.py "<img_dir>" -o "$OUT_DIR" [--audio-duration-sec N]
```
Page times from these bridges are placeholders; Stage E places the pages by the words
spoken and marks them `time_basis: speech` (an estimate) or `even` (do not cite).
Either bridge emits `slides_raw.json` + `slides_dedup.json` directly, replacing
Steps 5–7. → `reference/pipeline.md#path-b`

### Step 7 — Stage C: semantic dedup (Path A only)

```bash
python <skill-dir>/scripts/dedup_semantic.py "$OUT_DIR"
```
Merges adjacent frames by text-subset or layout similarity (never two frames whose
texts disagree), marks `dedup.is_canonical` and prints what it merged. Output `slides_dedup.json`.
→ `reference/pipeline.md#stage-c`

### Step 8 — Stage B2: high-quality OCR (Surya)

```bash
python <skill-dir>/scripts/ocr_surya.py "$OUT_DIR" [--resume]
```
Surya in its own venv on canonical text-bearing slides, RapidOCR as the shallow
fallback. Adds `ocr.clean_text` / `ocr_engine` / `ocr_confidence`. ==Updates
`slides_dedup.json` in place== (one-time backup `slides_dedup.pre_b2.json`) and
writes `slides_ocr.json`. Path B skips it — `pdf_text` is already clean. Without
a Surya venv it warns and routes everything to RapidOCR rather than failing.
→ `reference/pipeline.md#stage-b2`

### Step 8b — Compare the slides with their text (asks first)

All routes, when there are slides; before Stage D and E.
```bash
python <skill-dir>/scripts/slide_check.py look "$OUT_DIR"
```
The first run searches the slide text for patient data on this computer
(`patient_check.py`: page numbers and the kind of thing found, never the text; it
always misses some), prints the cost, and stops with exit 3. ==Ask the user, once,
about all of it, and wait==: any patient data in the talk? pages named by the check —
leave out or looked at? may the slide images be sent, at this cost? ==Until the yes,
do not hand any slide image or slide text of this check to a model, and do not open
`look_yourself.html`.== A yes here is not a yes to uploading the recording.

With the yes, run `look … --user-agreed` (plus `--hold LIST` / `--no-patient-data` as
the user answered). ==Those two answer that one question: give them on that run only==, not
in the loop below, so that new or re-extracted slides are asked about again. ==A slide held
because it holds patient data stays under HARD RULE 10 when the note is written==: do not
read, open or copy its text or image in Stage F. Then loop:
1. Give each waiting `_slide_check/look_NN/` folder to a cheap subagent (Haiku) with
   "do what `<folder>/PROMPT.md` says". One answer file per slide.
2. Run `look` again, until it prints `checked` or `to redo`.
3. `to redo`: run `retype`, give each `type_NN/` folder to a careful subagent (Sonnet),
   run `retype` again, then `look` again (each retyped slide is looked at once more; still
   wrong = in doubt).
4. Report `slide_check.py status "$OUT_DIR"` to the user; settle doubts you compared
   yourself with `settle --pages N --as good|doubt`.

Tested once on 30 slides: 45 of 48 slides with errors caught, every miss text in the
wrong place (reading order, stray words); the real cost was about 1.4 times the printed estimate. Say so if the user asks.

The user says no, or no model can be reached: `slide_check.py skip "$OUT_DIR" --why
declined|offline|local-only` and go on as before. ==A no because of patient data is also a
no for Stage F== (HARD RULE 10): stop and ask. Until every slide was compared,
`render_embeds.py` and `export_web.py` write into the note and the page that nobody
compared them. Corrected text is in `ocr.clean_text` of `slides_dedup.json` /
`slides_grounded.json`; `pdf_text.json` keeps the old text, so prefer the former.
→ `reference/pipeline.md#slide-check`

### Step 9 — Stage D: VLM signals

```bash
python <skill-dir>/scripts/vlm_signals.py "$OUT_DIR"                       # ollama minicpm-v:8b on this machine
python <skill-dir>/scripts/vlm_signals.py "$OUT_DIR" --vlm-engine none     # no ollama: OCR/PDF text only
```
Semantic signals per canonical slide, behind a 4-condition pre-skip gate for
decorative frames. Re-check the GPU first (Step 3). ollama down or the model not pulled → the run stops
and names the options. Output `slides_vlm.json`.
`scripts/ocr_slides.py` is a deprecated shim forwarding here, same argv and
outputs. → `reference/pipeline.md#stage-d`

### Step 10 — Stage E: transcript grounding

```bash
python <skill-dir>/scripts/ground_slides.py "$OUT_DIR"
```
Pure Python, 0 LLM calls. Ties each canonical slide to the words spoken over it.
Output `slides_grounded.json` — the input to synthesis.
→ `reference/pipeline.md#stage-e`

### Step 11 — Flag suspect ASR tokens

```bash
python <skill-dir>/scripts/flag_asr_suspects.py --dir "$OUT_DIR"
```
Runs HERE, after Stage E: the slide glossary it needs comes from
`slides_grounded.json`. Writes `asr_suspects.txt`; ==the transcript is left
byte-identical==. Treat each line as a question, never a substitution.
→ `reference/pipeline.md#asr-suspects`

### Step 12 — Chunked pre-summarization (long lectures only)

Over ~30 min / 25 k tokens of transcript, offload chunk summaries to a Sonnet
subagent instead of reading the whole transcript into main context. Coverage
guards (`[CHUNK_END]`, `[CONTINUE_NEEDED]`, expected-chunk count) are mandatory.
→ `reference/pipeline.md#chunked-summarization`

### Step 13 — Stage F: synthesis (Claude)

Two passes for batches and long lectures — ==Tier-pass then Write-pass==:

- **Tier-pass subagent** reads `slides_grounded.json` + `transcript.txt` +
  `pdf_text.json`, applies the tier scoring rules, writes **only**
  `slides_final.json` (integer `tier`, `attachment_name`, `embed_width`,
  `section_suggestion`). This file is the frozen tier authority.
- **Write-pass subagent** reads the frozen `slides_final.json` + transcript +
  slide text, writes `note_draft.md` with `[[EMBED sN]]` placeholders only — no
  paths, widths or callouts.

One pass is fine for one short lecture; splitting them stops the writer from
simplifying structure to make its own embed audit pass. → `reference/note-spec.md`
(mandatory: quality spec, tier rules, prompt requirements)

### Step 14 — Render, finalize, audit

```bash
python <skill-dir>/scripts/render_embeds.py    "$OUT_DIR" --note note_draft.md --in-place
python <skill-dir>/scripts/finalize_to_vault.py "$OUT_DIR" [--vault-root PATH]
python <skill-dir>/scripts/audit_note.py "<note path>" --mode lecture --grounding "$OUT_DIR"
```
`render_embeds.py` expands placeholders to col-0 callouts with path + width and
audits Tier-1/2 coverage; `finalize_to_vault.py` copies cited slides + the note
into the vault; the auditor is the gate. ==Always pass `--grounding`== — without
it the caption↔frame check only warns. → `reference/note-spec.md`
**Draft review exemption**: this output is machine-transcribed and synthesized —
write to the inbox without showing a draft; the user reviews in Obsidian.

No vault, or the user only asked for the page: skip Steps 13–14.

### Step 15 — Web viewer export (default whenever there is a recording)

```bash
python <skill-dir>/scripts/build_single_talk_web.py "$OUT_DIR" --plan seg_plan.json --video "<recording>"
# … Stage F writes the L3/ files … then:
python <skill-dir>/scripts/build_single_talk_web.py "$OUT_DIR" --plan seg_plan.json --video "<recording>" --export
```
`--video` takes a video or an audio-only recording, anywhere on disk (it is hard-linked
into the lecture dir; the original stays put). Leave it out when the lecture dir holds
exactly one video.
A single talk gets the synced HTML viewer by default, not just workshops.
==Defaults, not extras==: a talk that is not in the reader's language → bilingual captions
(`captions.py`); a hands-on demo → exact frames (`grab_frames.py`); L3 written as in
`docs/stage-f-contract.md` ("How a segment is written"), then checked against the transcript and
pictures by an agent that did not write it. A page for the web from openly licensed material → `export_web.py
--publish`. Details: `reference/pipeline.md#web-export`.
==Stage F authors the segment plan itself== (JSON list:
seg/start/end/slug/title_zh, derived from the transcript + slide topics — no
human segmentation needed); ==content sections = more segments, not more
headings==, the viewer builds exactly two chapters per segment. The script assembles manifest + `segments.json` + L2 slices + HUB
skeleton from `transcript.json`, and ==auto-appends an L3-only 全場總整理
overview segment== (sorted first — many segments still need one place listing
everything; the HUB never renders in the viewer). Stage F then writes one
`L3_segNN_<slug>.md` per segment (==image embeds by basename only, timecodes
`` `(V1 MM:SS)` ``==) plus the overview note — content shape picked by ==one
question: is this a single body of knowledge?== (single talk → pearls +
per-segment one-liners; same-lecturer arc → thematic reorganization with
sources; multi-speaker workshop → ==catalog only, never forced synthesis== —
spec in `reference/pipeline.md#web-export`); `--export` refuses while any L3
is missing.
Compression default is ==H.265 CRF 24== (self-use; `--codec h264` when sharing
to machines you can't verify). Multi-talk workshops keep their own flow →
`reference/segmented-mode.md`. → `reference/pipeline.md#web-export`

### Last step — Searchable corpus (optional, off by default)

```bash
python <skill-dir>/scripts/export_corpus.py "<note path>" [more notes of the same course] \
    --course-dir "<course folder name>" [--replace]
```
Runs only when `rag.corpus_root` (config.yaml) or `LECTURE_CORPUS_ROOT` is set or
`--corpus-root` is given; otherwise it prints "RAG export is off" and writes nothing.
Rule-based (no model): each 總整理 `##` → one entry with an H1 + `Source:` line,
slide notes minus repeats, timecodes → `[cNN MM:SS]`, bookkeeping → `_meta.md`.
Pass every note of one course in one call; a re-run needs `--replace`. Indexing is
ask-your-library's job (`server/corpus.py add <root>`), not this skill's. → README
"Make your lectures searchable".

## Edge cases

- **Audio only, no deck** → transcript-only note using `# 逐段筆記` instead of
  `# 逐投影片筆記`.
- **N-up handout PDF** → render one mid page and ==look at it== before deciding
  the grid; heuristics are unreliable on slide-heavy PDFs. Then
  `crop_multiup_pdf.py <pdf> <out_dir> --expected-rows R --expected-cols C`.
  Pages that are genuinely 1-up (title pages) are handled per page, not forced
  into the consensus grid.
- **Very long lecture (>90 min)** → chunked runner for transcription, Step 12 for
  reading it. **Batch of recordings** → transcribe strictly sequentially; ~4.5 GB
  RAM per faster-whisper instance.
- **One talk split across several files** → one note, not several.
- **Slides English, speaker Mandarin** → keep both; the deck gives terms, the
  transcript gives the explanation.
- **Speaker asked not to be recorded** → exclude that content.
- **Dense text handout, not a slide deck** → primary source, but drop the
  slide-by-slide structure.
- **CJK path failures** (exit 127 / 3221226505) → extract audio with ffmpeg
  separately first; the script reuses a validated `audio.wav`.

## Optional infrastructure

Everything below is ==this machine's setup, not a requirement== — nothing in the
pipeline depends on any of it, and the generic alternative is inline.

| Used for | Generic alternative |
|---|---|
| `job_runner.py` wrapping long GPU jobs (tree-kills children on timeout) | plain `timeout <n> <cmd>`, or run in the foreground |
| `gpu_lease.py` / a pause-flag file between concurrent batches | run GPU stages one at a time; leave `paths.pause_flag` empty in config |
| `vault-search` / OpenEvidence / Zotero lookups during synthesis | skip; cite only what the lecture itself provided |
| `ntfy` completion pings | skip |
| external batch control plane (`run_queue`, `rerun_batch`, `clip_order`, dashboard) | course-specific, not shipped — see `reference/segmented-mode.md` |

Vault paths (`99Attachment/lecture_{slug}`, the inbox folder) are ==a private vault
convention== and configurable: `render_embeds.py --attach-root` / `--attach-dir`,
`finalize_to_vault.py --vault-root`.

## Dependencies

```bash
ollama pull minicpm-v:8b               # ~5.5 GB Q4_K_M, Stage D
pip install rapidfuzz rapidocr-onnxruntime scikit-image pyyaml json_repair pillow numpy
```
`ffmpeg` + `ffprobe` on PATH. Surya (Stage B2) lives in its own venv; point
`ocr_engine.surya_python` at it in `config.yaml`, or leave it blank to fall back
to RapidOCR. Copy `config.example.yaml` → `config.yaml` on a new machine; every
machine-specific value there is blank by default and env-overridable.
==Optional dependencies degrade loudly, not silently== — a missing scikit-image or
RapidOCR is reported and gated, because a silent degrade produced *wrong* output
rather than less output (`reference/decisions.md#optional-dependency-degradation`).

## File locations

```
<skill-dir>/
├── SKILL.md, config.yaml, config.example.yaml
├── reference/  pipeline.md · note-spec.md · segmented-mode.md · multi-camera.md · decisions.md
├── data/       real_words.txt, real_acronyms.txt   (regenerated, not committed)
├── ocr_bench/  engine benchmark harness (bring your own fixtures)
└── scripts/
    ├── check_setup.py            is this computer ready? what is missing, how to install it
    ├── route_inputs.py           front door — classifies material, prints the plan
    ├── page_times.py             PDF pages -> recording time, by the words spoken (used by Stage E)
    ├── transcribe_video.py  retranscribe_segment.py  gpu_check.py  groq_asr.py  gemini_asr.py
    ├── import_transcript.py      external SRT / VTT / JSON -> transcript.json
    ├── provenance.py             provenance.json record + `verify <dir>`
    ├── extract_slides.py  quick_ocr.py  dedup_semantic.py  ocr_surya.py
    ├── patient_check.py  slide_check.py   local patient search · slides against their text
    ├── vlm_signals.py            (ocr_slides.py = deprecated shim → here)
    ├── render_pdf.py  build_slides_from_pdf.py  build_slides_from_images.py  crop_multiup_pdf.py
    ├── ground_slides.py  flag_asr_suspects.py  make_glossary.py  build_real_words.py
    ├── render_embeds.py  finalize_to_vault.py  audit_note.py  export_web.py  online_media.py
    ├── captions.py  grab_frames.py   bilingual captions · exact frames for the viewer
    ├── export_corpus.py          optional: notes -> t2n-corpus/1 lecture corpus (last step, optional)
    ├── media_capture_index.py  xcorr_media_offsets.py  query_near_field.py
    ├── _mdpm.py                  AVCHD .MTS recording clock (no container tag)
    ├── adapters/    surya_adapter.py        (production OCR adapters)
    ├── batch/       course_timeline (real-time ordering authority) ·
    │                audit_segmentation (is the proposal still valid?) ·
    │                build_L1 · split_segments · split_L1_by_segment · add_dhash ·
    │                vlm_cache · detect_language · detect_language_audio ·
    │                phi_mask · process_slide_deck     (generic batch layer)
    ├── layout2/     viewer.css, viewer.js   (web viewer assets, edited verbatim)
    └── _common.py  _log.py  _paths.py
```

Per-lecture output directory:

```
{lecture}/
├── metadata.json          run_id + media fingerprint + per-stage status
├── provenance.json        per artifact: stage, tool, engine, model, params, network, input hashes
├── transcript.json/.txt   timestamped segments; .txt is [MM:SS] text, H:MM:SS past an hour
├── asr_suspects.txt       flagged tokens — flags only, never a rewrite
├── alignment.json         multi-source capture-start hypotheses (when applicable)
├── slides/                frame_NNNN.jpg | page_NN.jpg | original photo names
├── slides_raw.json        Stage B    quick text + density + entropy
├── slides_dedup.json      Stage C    canonical markers (Stage B2 updates in place)
├── slides_dedup.pre_b2.json          one-time pre-Stage-B2 snapshot
├── slides_ocr.json        Stage B2   Surya result, for inspection
├── slide_check.json       Step 8b    what was agreed, compared, typed again
├── slides_vlm.json        Stage D    VLM signals + vlm_skip + skip_metrics
├── slides_grounded.json   Stage E    transcript grounding + retrieval fields
├── slides_final.json      Stage F    tier + score + attachment_name + width
└── logs/progress_*.jsonl  per-stage event streams (not every stage emits one)
```

Each stage output is a superset of the previous, so you can re-run one stage
without redoing transcription or frame extraction. `python <skill-dir>/scripts/provenance.py
verify "$OUT_DIR"` lists artifacts that are `stale` (an input changed after they were
built — re-run that stage) or `modified` (edited after their stage wrote them). Stage F
records itself with `provenance.py record` (see the public repo's `docs/stage-f-contract.md`).
Names taken from data files (plan slugs, `attachment_name`, embed targets, slide
filenames) must stay inside the directory given on the command line — a stage exits 2
on one that does not; fix the data, never the check. `runs.jsonl` one level up
carries one summary line per stage run, joined by `run_id`. Keep the intermediates
— they are how tier decisions get debugged.
