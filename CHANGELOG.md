# Changelog

All notable changes to this project are documented here. This project follows
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.16.1] — 2027-01-02 — `--via agy` works again

### Fixed

- **Gemini transcription through the Antigravity CLI (`--via agy`).** The model it asked for, Gemini 3.8
  Flash (Medium), is no longer offered by `agy`, so every 10-minute chunk failed three times and then went to
  the paid API (or stopped, without an API key). It now asks for Gemini Neon (Medium). A model name `agy`
  does not know is tried once, and one line names it and the command that lists the current ones, before the
  API fallback; every other `agy` error still gets three tries.
  **The accuracy of the new model has not been measured.** The figures in the README and
  `reference/decisions.md` were measured with Gemini 3.8 Flash. On one 2-minute talk clip it returned a
  transcript; that shows it runs, not how accurate it is. The API route (the default) is unchanged.
- **`--via agy` with a single quote in the folder path** (for example `Dr. O'Brien's talk`). The path went
  into a shell script between single quotes, so the quote ended the string: the script broke, and the rest of
  the path was read as shell commands inside WSL. The path is now escaped, and the block that carries the
  prompt into the script ends with a word made up for each run, so no line of a prompt can end it early.

### Changed

- Sync tool: `scripts/slide_check.py` and `scripts/patient_check.py` are named in the manifest, so a source
  tree that lacks them stops the sync. No change to the published program.

## [0.16.0] — 2026-12-28 — Slide text checked against the slides

### Added

- **Slide check: every slide next to the text read from it.** `scripts/slide_check.py` hands folders of
  slides to a cheap model, then has only the wrong ones typed out again (one more look; still wrong means
  "in doubt"). It first searches the slides for patient data on this computer (`scripts/patient_check.py`,
  for every kind of material; page numbers and kinds only, and it always misses some), prints the estimated
  cost and hands nothing out before `--user-agreed`. That yes is not a yes to uploading the recording, and
  local-only mode stops it. Until every slide was compared, the note (`render_embeds.py`) and the web page
  (`export_web.py`) say that nobody compared them. `route_inputs.py` lists the step. The batching limits come
  from textbook-to-note 1.2.0 and were measured on book pages.
  **Tested once on 30 lecture slides:** a redo was asked for on 45 of 48 slides with errors (15 of 18 real
  reading errors, 30 of 30 planted ones); all three misses were text in the wrong
  place (reading order, or a neighbouring screen's word inside a sentence). 4 of 30 sound texts were
  also called wrong. After retyping, failures on a 345-question answer key fell from 35 to 16 (11 of them
  text that retyping leaves out on purpose). Real cost was about 1.4 times the printed estimate. Small
  sample, one run, answer key made by an AI.

- `tools/render_short.py` renders a vertical 1080×1920 short about the AI course: recordings pile
  up, become searchable notes on the real showcase page, then the course details from
  `showcase/showcase.json` (time, place, teacher, what to bring). Every frame is drawn for its
  exact time, so a busy computer or a slow network cannot make it stutter, and it reports repeated
  frames per scene. It needs Playwright, Microsoft Edge and ffmpeg; the voice and the music are
  your own files.

### Fixed

- The sentence `route_inputs.py` offers for pasting into an AI agent says the recording may go to Groq
  only when the transcription step itself uses the internet. Slide reading that uses the internet no
  longer counts as a yes to uploading the recording.
- Example site front page: the course block now says 09:30–17:00 and 「AI 褓姆班」, as the
  registration page does.

## [0.15.0] — 2026-12-24 — A first run that works on the computer you have

Walked through as someone who has never written code, on a clean install without a graphics
card, and with four openly licensed lectures checked slide by slide against the video.

### Changed: nothing is uploaded because a key happens to be set

- **`route_inputs.py` no longer chooses Groq by itself.** On a computer without an NVIDIA card, a
  `GROQ_API_KEY` in the environment used to be enough for the plan to upload the whole recording.
  Transcription now stays on the computer unless you give `--asr groq`. Run at a terminal, the
  script says where the audio would go and how big it is, and asks; Enter means no. With `--json`,
  a pipe or an AI agent it never waits, and one line says how to choose Groq.
  ==If you relied on the old behaviour, add `--asr groq`==; without it transcription is slower,
  and weaker on Mandarin.
- **`vlm_signals.py` stops before it sends slide images to another computer**: `OLLAMA_URL` on
  another host, or one of ollama's hosted `-cloud` models, now also needs `--allow-remote-ollama`.
- The text to paste into Claude Code says that the recording stays on the computer, or that it may
  go to Groq. `check_setup.py`, both READMEs and `SKILL.md` say the same; an AI agent is told to ask
  before it adds either flag. `tools/first_run.py` always transcribes locally.

### Fixed: runs that stopped or misled

- **Transcription works without naming a model.** The default was the author's own local
  model, which nobody else has, so the first run ended in an error. The script now picks one
  the computer can download and run: `large-v3` on a card with 5.5 GB or more, `small` on the processor.
- **An NVIDIA card without its CUDA maths library no longer ends in "0 segments, wrong
  `--lang`?".** It is detected first, the processor is used, and the fix is printed
  (`pip install -r requirements-nvidia.txt`, new).
- **Figures of video lectures were about 7 seconds off.** Each picture came from half a
  sampling interval after its time code.
- **Different slides of one template were merged and lost**, 7 of 24 in one lecture. Two
  slides whose texts disagree are now never merged, merges are listed, and the kept picture is the
  finished build rather than a half-revealed one.
- **Slides shown for less than 15 seconds were missed.** The video is now looked at every 5
  seconds; continuous motion is thinned back to one picture per 15 seconds, but only in
  recordings that would give more than 120 pictures.
- **PDF pages are placed by the words spoken** instead of evenly over the recording
  (`page_times.py`). On three lectures the right page is up 61 to 76 % of the time, before
  16 to 44 %. It is an estimate and is marked as one (`time_basis`).
- **Exporting a copied lecture folder changed the original** folder's page and recording.
- **Words that appear only on a slide can be searched** in the page of a single talk.
- The first transcript line of a segment no longer starts before the segment.
- `route_inputs.py` lists bilingual captions and exact pictures as a step; they were defaults that
  the printed plan left out.
- Without a card the plan asks for word times, so captions are cut into shorter sentences.
- A transcript that stops early is reported; a decoder failure is no longer blamed on the
  language; the page is titled after the material folder, not `_lecture`; the line above the
  transcript names the engine that was really used; captured output is UTF-8 on Windows.
- **Installing on a Mac with an Intel chip no longer tries to compile PyMuPDF.** Version 2
  has no ready-made package for them, so `pip` built it from source, one version after another; an
  automated install was still at it after 30 minutes. PyMuPDF and
  onnxruntime now stop there at the last version that has one, and `requirements.txt` prefers
  ready-made packages on every system (`--prefer-binary`); macOS 14 and older need that for OpenCV.
- **Scripts no longer stop at a Chinese file name when their output goes to a file or another
  program on Windows.** 18 scripts, `tools/first_run.py` and `gpu_check.py` among them, still used
  the Windows code page there. What the stages read back from ffmpeg and from each other is UTF-8 too;
  a Chinese file name could stop `process_slide_deck.py`.
  The output is set up before any package is imported, so this also holds while one is missing;
  `crop_multiup_pdf.py` then names the packages it needs.

### Added

- **`scripts/check_setup.py`** says whether this computer is ready and prints the install
  command for each missing piece.
- **`route_inputs.py` plans for the computer it runs on**: no usable card means the processor
  and no slide-vision model, without any flag. It is written for a
  person now, in Chinese or English after the system language: how long it takes, what leaves the
  computer, and the text to paste into Claude Code. `--why` shows the old reasons;
  `--gpu`, `--asr groq|cpu` override.
- **A practice clip** in `examples/first-run/` (91 s, CC BY) and `tools/first_run.py`, which
  walks it to a finished page. A CI job tries this on Windows, macOS (Apple and Intel) and Linux
  after every push; its [latest result](https://github.com/drpwchen/lecture-to-notes/actions/workflows/tests.yml)
  says which of them pass.
- **Update notice**: one line when GitHub has a newer release. At most one anonymous request
  a day, `LTN_UPDATE_CHECK=0` turns it off.
- `build_single_talk_web.py --export --no-compress` keeps the video as it is; the plan uses it
  on computers without a card, where re-encoding took as long as the lecture.
- Error messages for a missing key, package, program or model say what to do next.
- `source.json` takes an optional `notice`: one line for the reader at the top of a page.

### Changed

- Both READMEs start with a step-by-step first run for Windows and Mac: download sizes,
  waiting times, cost, and what leaves the computer. Intel Macs use MacPorts, because Homebrew stopped
  shipping ready-made Intel packages in September 2026.
- **The READMEs open with "which one are you?"**: a paid Claude plan and a computer lead to the install steps; a
  phone, free accounts or a computer you cannot install on lead to a no-install way with Gemini
  Notebook or Gemini, with the texts to paste and the errors seen when trying it.
- **Claude Code is part of step 1**, with the lines that let the computer find it. Its Windows installer does not do
  that itself, so on a new computer `claude` was not found. The steps also say how to get back to
  the tool folder and how to copy a folder's full location.
- **The text to paste no longer says "the recording has no patient information".** For your own lecture it
  is a blank only you can fill in, after checking.
- The READMEs state the limits of Groq (a key typed in lasts for one window, one saved as an environment variable is used by itself; audio per hour and per day) and that Windows on
  ARM does not work yet.
- `extract_slides.py --interval` defaults to 5 (was 15).
- The example gallery moves to <https://lecture.drpwchen.com/>. It links to the course page, and says on
  every page that these notes were checked and their captions corrected, which a first run is not.

中文摘要：沒寫過程式的人照 README 就能從安裝走到成品。修掉會讓第一次執行直接失敗的預設模型、影片截圖慢 7 秒、
同版型投影片被誤刪、PDF 頁面時間平均分配、Intel Mac 安裝時卡在編譯、Windows 上輸出中文檔名會中斷等問題；新增環境檢查、練習影片、依電腦自動選路線的計畫與更新提示。

## [0.14.0] — 2026-12-24 — Publish a page: online player, bilingual captions, a gallery of real output

Made while turning three openly licensed ultrasound videos into the example pages in
`showcase/`. Everything the pages needed and the tool could not do was added to the tool.

### Added

- **Example gallery** (`showcase/`): three pages built from CC BY videos, a front page with
  search across all three, the inputs that made them, and a GitHub Pages workflow.
  `tools/build_showcase.py` rebuilds it.
- **`export_web.py --publish DIR`** writes a page meant for the web: `index.html` + `media/`
  with figures only. The recording, markdown copies and debug files stay home. The player
  uses the online copy named in `<lecture_dir>/source.json` (YouTube, or an https media
  file), and the author, licence and changes are printed on the page. `--site-url`,
  `--og-image`, `--description` fill the link-preview tags; `--parent-link` adds a way back.
- **Online playback in the viewer.** YouTube is driven through its embed by postMessage: no
  YouTube script is loaded into the page, nothing is requested from YouTube before play is
  pressed, and the Content-Security-Policy names that one frame origin only.
- **Bilingual captions** (`captions.py prepare` / `merge`): the transcript is cut into
  sentence-sized cues, Stage F translates them, and the viewer shows the current sentence
  under the video, translation over original. The transcript panel becomes line by line in
  both languages. Mis-heard words are corrected through a reviewed list with a reason each;
  `transcript.json` is never changed, and a missing or unknown line stops the merge. A line
  the recogniser made up over silence or music can be dropped, also with a reason.
- **`grab_frames.py`** takes the exact seconds a note needs from the recording (with crop and
  mask), for hands-on demos where one frame every N seconds misses the moment.
- **Figures are links**: a figure with a known time shows it, and pressing it plays that second.
- Dark mode (follows the system, with a switch), keyboard control (`/` search, space, arrows,
  `n`/`p` for the next or previous note), and `#t=SECONDS` links.

### Changed

- **The gallery is the default output.** How its notes are written is now part of the Stage F
  contract, and bilingual captions (foreign-language talks) and exact frames (hands-on demos)
  are defaults instead of options.
- **The viewer was redrawn so that it needs no explaining.** The first screen has one main
  button (start from segment 1, or continue where you stopped). Video on the left, notes on
  the right; the transcript is a tab, the segment list opens from the title, and everything
  used rarely moved into a "更多" menu with words instead of icons. The whole note is
  clickable, each segment ends with a button to the next, and a figures-only view is there
  for revising. On a phone one play button stays under the thumb.
- A plain export and a `--publish` page share the same CSS, JS and markup; a test compares them.
- Search also finds what has no time code of its own: corrections, citations, figure captions.
- Scrolling away from the playing note no longer snaps back; a button returns to it.
- The course page shows a picture per segment and puts the whole-talk overview first. The
  overview has no transcript of its own, so its notes now take the full height.

### Fixed

- **A segment's length ran into the next segment** (2:12 shown as 2:55), because it was added
  up from the notes' start times. A one-recording lecture now uses the plan's own range, and a
  time link opens the segment that contains that second.
- **Pressing a second time code while the recording was still loading went back to the first.**
- **`ocr_surya.py` stopped with "config file not found" on a fresh clone.** Without a
  `config.yaml` it now uses the defaults, like the other stages; a file named with `--config`
  must still exist.
- **A recording without a sound track failed to convert.** Silent ultrasound clips now export.

### Removed

- The old viewer screenshots in the README, which came from a workshop recording. The new ones
  come from the openly licensed examples.
## [0.13.1] — 2026-12-24 — Screenshot fix

### Fixed

- viewer-sync.png：遮掉機器畫面上的識別列

## [0.13.0] — 2026-12-22 — A laptop with no GPU gets from audio + PDF to a page that reads on a phone

Found by running the repo on a clean Windows install with the GPU hidden and a free Groq
key, and by opening an exported lecture on a 390 × 844 phone screen, where the page laid
out 766 px wide. 0.12.0 was never released; its changes are here.

### Added

- **`route_inputs.py --no-gpu`** prints the plan for a computer without an NVIDIA card:
  Groq transcription, no slide-vision model, and every command down to the HTML viewer.
- **`render_pdf.py`** turns a PDF deck into `pdf_text.json` + page images. The plan used to
  say "extract the PDF" without a command.
- **`vlm_signals.py --vlm-engine local|none`** (default `local`, i.e. ollama as before).
  `none` runs no model: every canonical slide is recorded as not analysed (`vlm_skip`,
  `skip_reason: vlm_not_run`, `vlm_signals: null`, provenance engine `none`) and Stage E
  and the notes run on OCR/PDF text. Explicit only. A later `--vlm-engine local --resume`
  analyses those slides.
- **`build_slides_from_pdf.py --audio FILE`** measures the recording, and
  **`--slides-covered N|A-B`** is for a recording that covers only part of a deck: only
  those slides share the audio, the rest get `no_audio: true` instead of invented times.
- **Audio-only recordings get the HTML viewer too**: `build_single_talk_web.py --video`
  accepts an audio file, and a recording outside the lecture directory.
- README: a table of what leaves your computer, when, and where it goes.

### Fixed

- **`--device cpu` no longer aborts on a machine without NVIDIA pip packages.**
  `_common.setup_nvidia_path()` called `importlib.util.find_spec("nvidia.cublas")`,
  which imports the parent package and raised `ModuleNotFoundError: nvidia` on every
  no-GPU install; it now treats a missing package as "nothing to add". The same
  function guards the collapse-retry child.
- **A fresh install can decode audio again.** `pip install -r requirements.txt` picked
  `av` 19.0.2, whose `av.open()` no longer accepts the `metadata_errors` argument
  faster-whisper 1.2.1 still passes, so every file failed. `requirements.txt` and
  `pyproject.toml` now cap `av<19` (17/18 work); `tests/test_packaging.py` pins it.
- **`--engine groq` never quietly falls back to this machine any more.** With no
  `GROQ_API_KEY` it stops (exit 2) before uploading or decoding, with the steps to get
  a key. A Groq failure (network, 429, 5xx) stops with the reason; the old fallback is
  opt-in: `--groq-fallback local`. A local-model alias in `config.yaml` that does not
  exist on the machine no longer aborts a Groq run.
- **A Groq result is no longer thrown away when the repeat detector fires.** The
  transcript is written to `transcript.json` first, then checked; suspected ranges are
  kept and listed in `transcript.collapses.json` (and on stderr), the run exits 0, and
  the parent does not start a local re-transcription (previously the whole 10-minute
  upload was redone on CPU and then crashed). Zero segments from Groq is a failure
  (exit 3), as on the local path.
- **A long Groq upload no longer starts over after a failure.** Each finished chunk is
  saved, so running the command again sends only the missing ones; a 429 waits as long as
  the server asks.
- **Slides the recording never reached get no transcript.** Stage E used to match them to
  the opening words; the draft now lists them after the recording and the viewer's slide
  search leaves them out.
- **Stage D stops before the slide loop** when ollama is unreachable or the model is not
  pulled, and names the options, instead of failing slide by slide.
- **A long course title no longer widens the page.** The header title is one
  `nowrap` line, and the body's implicit grid column grew to fit it. The body now has
  a single `minmax(0,1fr)` column. This also hit tablets and desktops with long
  titles: at 1024 px the Segments column was cut off on the right.

### Changed

- **Local-only mode covers slide images as well as audio.** `LECTURE_LOCAL_ONLY=1` /
  `privacy.local_only` now also refuses an `OLLAMA_URL` on another host and ollama's hosted
  `-cloud` models, is honoured when `groq_asr.py` is run directly, and still counts when
  `config.yaml` cannot be parsed.
- **Phone layout (≤ 768 px, was ≤ 720 px) is one reading column.**
  - Header: title and buttons on one row, search on a full-width row below it; the
    search box is 16 px so iOS does not zoom in on focus.
  - The video sits on top of the notes (16:9, at most 30 % of the screen height)
    instead of floating over them, with a **收合影片／展開影片** button that collapses it
    to a one-line bar. Tapping a timestamp re-opens it and jumps there. `<video>` now
    has `playsinline`, so iOS plays in the page instead of going fullscreen.
  - One pane at a time: 總整理 by default, 逐字稿 one tap away (同顯's two
    half-height panes are hidden on phones; a search hit opens the pane that holds
    it). A wider screen gets 同顯 back.
  - Segments is a slide-in menu under the header with a dimmed backdrop; tapping
    the backdrop or choosing a segment closes it.
  - Body text 16 px; tables scroll sideways inside the column instead of widening
    the page; images, `pre` and long words stay inside the column.
- Desktop (> 1180 px) and the floating-video middle tier (769–1180 px) are
  unchanged apart from the overflow fix above.
- The no-GPU part of `docs/requirements.md` and both READMEs describe that route; `pandoc`
  is listed as required for the viewer.

### Tests

- New: the phone layout measured in a headless browser, both Stage D engines, local-only
  mode, Groq resume, unrecorded slides, and the audio + PDF route run command by command
  with a fake Groq. CI runs them, and the unit job passes with only pytest installed.
- `tools/scan_release.py` scans files, commit messages and added lines before a release.

## [0.11.1] — 2026-11-14 — Docs: README quality pass

### Docs

- README (EN and zh-TW): Requirements (with a cost line) and Quickstart now come right after "Why this exists",
  followed by a support line and a related-tools line; new Limitations section.
- README shortened to under 400 lines: the full Requirements detail moved to `docs/requirements.md`, the
  design notes to `docs/design-notes.md`.
- README（英文與繁中）：環境需求（含費用）與快速開始移到「為什麼做這個」之後，接支持連結與相關工具；新增「限制」段落。
- 英文 README 縮短：完整環境需求移到 `docs/requirements.md`、設計備忘移到 `docs/design-notes.md`。

## [0.11.0] — 2026-11-14 — searchable corpus export (optional)

vault-search is now ask-your-library ([drpwchen/ask-your-library](https://github.com/drpwchen/ask-your-library));
the docs use the new name. `LTN_VAULT_SEARCH_DIR` is unchanged.

### Added

- **Searchable corpus export, optional and off by default** (`scripts/export_corpus.py`,
  SKILL.md "Last step — Searchable corpus", README "Make your lectures searchable"). One course's finished notes
  become a `t2n-corpus/1` lecture folder that
  [ask-your-library](https://github.com/drpwchen/ask-your-library/blob/main/docs/corpus-format.md)
  indexes with `server/corpus.py add <root>`: `corpus.json`, one `<course>/` folder with a
  `_meta.md` (speakers, recordings `c01…`, note → entry map, abbreviation table, what was
  left out) and one entry per topic, each opening with an H1 and a
  `Source: <date> <speaker>《<title>》· <course> · c01` line. Rule-based — no model, no
  network, byte-identical re-runs: each `# 總整理` `##` section is an entry (under 600
  characters merged with the next, over 3000 split at `###`); slide notes are packed after
  them minus every line whose text 總整理 already carries (8-character shingles, ≥ 80 %);
  `(V1 MM:SS)` / `` `MM:SS` `` / `[H:MM:SS]` become `[cNN …]`, and an untimed line stays
  untimed. Clinical Pearls, `# Resource`, embeds, placeholders, comments and frontmatter
  are dropped; callouts become plain text; `[[link|alias]]` becomes its alias. Turned on by
  `--corpus-root`, `LECTURE_CORPUS_ROOT` or `rag.corpus_root`; with none of them it writes
  nothing and exits 0. Refuses (exit 2) an existing course folder without `--replace`, a
  `corpus.json` of another kind, and a course name that is a path. 28 tests on a synthetic
  fixture (`tests/test_export_corpus.py`); with `LTN_VAULT_SEARCH_DIR` set they also run
  ask-your-library's own `Source:` parser and `corpus.py check --strict` over the output. Measured on 4 real courses against
  a hand-curated (LLM-written) corpus of the same notes: 100 % of `Source:` lines parse
  with date and title (speaker: 3 of 4 courses; the 4th course's notes carry no speaker
  field — pass `--speaker`), entries 11–14 per course (curated: 7–14), median 1.7–3.5 KB
  (curated 2.0–2.9 KB), 87–97 % of the notes' text lines found in the export (curated
  34–64 % by the same measure — it rewrites rather than copies). `corpus.py check --strict` on
  the 4 exported courses: 49 entries, 0 errors, 0 warnings. It does not regroup into
  new topics, expand abbreviations in the text, or convert Simplified-Chinese ASR leftovers.

### Changed

- `export_corpus.py` names ask-your-library (formerly vault-search) in its module help and in the
  "Next" lines it prints: the format link is now
  `https://github.com/drpwchen/ask-your-library/blob/main/docs/corpus-format.md` and the commands
  `<ask-your-library>/server/corpus.py check|add`. `LTN_VAULT_SEARCH_DIR` is unchanged. A test pins the
  printed text.
- Entry file names: every character other than a letter, digit (CJK included), `-` or `.` —
  `；` `—` `／` `（` `&`, spaces — becomes `_`, runs collapsed; a name over 60 characters is cut
  at the last `_` when that keeps at least 30, so no word is cut in half (CJK runs, which have
  no word breaks, are cut at 60). Before: `01_Biceps_groove_landmark；Supraspinatus_long_axis；講者其他分享.md`,
  `02_…_Title_sli.md`. The default course folder name uses the same rule.

## [0.10.0] — 2026-11-03 — path containment, provenance manifest, transcript importer

Follow-up to [issue #1](https://github.com/drpwchen/lecture-to-notes/issues/1):
points 5 (workspace containment), 8 (provenance / local-only), 1 (generic
transcript importer) and the provider-neutral Stage F contract. Point 2 (Apple
Silicon / MLX profile) still needs someone with a Mac — see below.

### Added

- **`scripts/import_transcript.py`** — an external transcript (MLX Whisper, a hosted
  STT service, creator captions, a human transcript) becomes the pipeline's
  `transcript.json` + `transcript.txt` (`docs/transcript-contract.md`), so Stage 0 is
  skipped. Reads SubRip, WebVTT (NOTE/STYLE blocks, cue settings, `<v>` voices kept as
  `speaker`) and whisper-style JSON (`{"segments": [...]}` or a bare list, with word
  timings when every word has them); other JSON shapes via `--list-key` /
  `--start-key` / `--end-key` / `--text-key` / `--time-unit ms`; `--offset` for a later
  chunk. Follows the contract's six rules: the source is only read (importing a file onto
  itself is refused), an existing transcript needs `--force` (`--backup` keeps it), times
  become float seconds, segments are sorted, and a segment with `end < start` is an error
  with nothing written — never a silent fix. Caption styling is stripped; the words are
  not touched. Records `engine` / `whisper_model` in `metadata.json` and `runs.jsonl` like
  the local engine, plus `provenance.json`.
- **`provenance.json` in every lecture dir** (`scripts/provenance.py`). Each stage that
  writes an artifact records, per artifact: stage, tool, pipeline version, run id,
  `provider` (`local` / `groq` / `gemini` / …), `engine`, `model`, `network`
  (`none` / `loopback` / `internet`), its parameters, the artifact's own sha256 and the
  sha256 of every input (media files over 256 MB by size + first/last MiB; a directory
  such as `slides/` by one hash over its files). `python scripts/provenance.py verify
  <dir>` reports an artifact as `modified` (not what its stage wrote) or `stale` (an input
  changed after it was built — e.g. grounding that predates a re-transcription); exit 1
  on either. Paths outside the lecture dir are stored as `external:<basename>`, never
  absolute. `export_web.py` writes its own into the support folder. Stage F has no
  script, so `provenance.py record` lets the agent record which model wrote the note.
  Recording never fails a stage.
- **Local-only mode**: `LECTURE_LOCAL_ONLY=1` or `config.yaml` `privacy.local_only: true`
  makes `transcribe_video.py --engine groq`, `groq_asr.py`, `gemini_asr.py` and
  `asr_gemini_primary.py` exit before anything is uploaded (fail closed). No stage ever
  fell back from local to cloud; this closes the "mistyped flag" case.
- **`docs/stage-f-contract.md`** — Stage F without any provider in it: inputs, the
  output files and their keys (`slides_final.json`, `note_draft.md`, `L3/` files), the
  rules no script can check, and which script fails on what afterwards. `SKILL.md`
  is one adapter of it (Claude Code).

### Security

- **Names from data files can no longer leave the directory you gave.** New
  `_common.contained_path` / `safe_basename` / `is_within`: a plan slug, Stage F's
  `attachment_name`, an embed target in an L3 note, a `filename` in a slides JSON, a
  manifest clip that would be moved — none may be absolute, carry a drive, `..`, `:`
  or a control character, or resolve (symlinks and junctions followed) outside the
  approved root. A valid name passes through **unchanged** (outputs stay
  byte-identical); an invalid one stops the stage with exit 2 instead of being rewritten
  into some other name. Before this release, `finalize_to_vault.py` copied a slide to
  `attach_dir / attachment_name` as written by the LLM, so `../../x.jpg` landed outside the
  vault's attachment folder; `export_web.py` resolved `![[../../x.jpg]]` relative to the
  figure folder and copied whatever it found into the shareable support folder.
- `export_web.py` moves or recycles only clips inside the course root.

### Changed

- Every stage that writes an artifact goes through the helper for its output paths and
  for the data-derived input names it opens (Stages A, B, B2, C, D, E, the PDF / image
  bridges, ASR suspects, transcription and collapse repair, the Gemini route,
  `render_embeds`, `finalize_to_vault`, `build_single_talk_web`, `export_web`,
  `batch/build_L1`).
- `docs/transcript-contract.md`: the importer, `provenance.json`, refreshed file:line
  references; an Apple Silicon / MLX section that says plainly it is untested.
- `_log.__version__` (the build identity outside a git checkout) now follows the release.

### Verified

No regression on real data, compared byte for byte against 0.9.0:
- `export_web.py` on all 84 course work dirs of this machine's archive (cloned:
  text copied, binaries hard-linked, manifest root pointed away from the delivered
  folders), `--no-remux`: 84/84 identical — 4,567 files including the page, timeline,
  media map, markdown, images, `分享說明.txt` and the exporter's own stdout/stderr;
  32,839 note blocks and 35,077 slide blocks. 83/83 new provenance files verify `ok`.
- Per-lecture stages on 24 real lecture dirs (copies), each stage hashed after it ran: 160 stage runs —
  grounding 24, ASR suspects 24, `render_embeds` 16, `finalize_to_vault` 16 (into a scratch vault),
  `build_single_talk_web` 23, the PDF bridge 8, quick OCR 9 and dedup 9 (decks up to 300 frames),
  Stage D and B2 with `--resume` where no model call was needed (15 and 16). Same exit codes and
  same files in all 160 (5,864 files in the final trees; the only difference is the absolute course
  path `build_single_talk_web` writes into `_raw/manifest.json`, which is the copy's own location);
  console output identical once timings are masked. `provenance.py verify` on the results flagged
  exactly the artifacts the test run had made stale by re-running dedup after Stage D.
- `transcribe_video.py` (breeze25, GPU) and `extract_slides.py` on a 90-second real
  clip: transcript (51 segments) and frames identical.
- The importer on 23 real transcripts (10,206 segments) as JSON, as generated SRT and
  as generated WebVTT: 23/23 identical each way; `transcript.txt` equals the canonical
  writer's output.
- 72 new hermetic tests (`tests/test_path_containment.py`, `test_provenance.py`,
  `test_import_transcript.py`); the symlink cases skip on Windows without the privilege
  and use an NTFS junction instead where possible.

### Not done here

- **Point 2, Apple Silicon / MLX** — no Mac to verify on. The importer is the adapter
  interface (`--format json --engine mlx-whisper`, by mlx-whisper's documented output
  format), but it has not been run on real MLX output, and `gpu_check.py` has no
  unified-memory / Metal profile. Left for a contributor with the hardware.
- **Lockfile (point 7)**: still none, for the reason given in 0.8.0 — CI exercises none
  of the heavy dependencies, so a lock frozen on one machine would claim a tested
  combination nobody tested.

## [0.9.0] — 2026-11-02

### Added

- **Gemini transcription** (`scripts/gemini_asr.py`, `scripts/asr_gemini_primary.py`,
  `scripts/ts_anchor.py`). Gemini as the primary transcript, with a local breeze25
  pass kept as the clock and as a second source for checking names and numbers;
  or Gemini as an extra source next to an existing local transcript (far-field hall
  recordings). Measured: 97–100 % of reference terms on 15 course clips vs 64–85 %
  for the best local model per category; 82 % vs 54–60 % on far-field hall audio
  (`reference/decisions.md#far-field-hall`, `#gemini-primary`).
  - Two routes: `--via api` (`GEMINI_API_KEY` from the environment) and `--via agy`
    (Antigravity CLI headless; Windows + WSL Ubuntu only). Default `api`; override with
    `--via`, env `LECTURE_GEMINI_VIA` or `gemini.via` in `config.yaml`
    (`asr_gemini_primary.py` passes `--via` through). **Read the terms-of-service note in the
    module docstring before using `agy` on a consumer plan** — Google's FAQ, as
    relayed on its developer forum, says headless `agy` inside third-party coding
    agents is not supported on consumer plans and can lead to suspension.
  - Every chunk is re-anchored to the local clock (the CLI route's raw timestamps
    stretch: p90 44 s → 11 s after anchoring).
  - Gemini's silent failures are caught instead of shipped: whole chunk on one
    line (split at inline stamps); chunk cut short (gap check against the local
    clock → re-ask, then local fill); filter-blocked chunk (local fill for that
    range only); **repetition loop** (a 30-line window with < 30 % distinct lines →
    resend the chunk once, then drop the looping lines). The loop threshold rests on
    one course (loop 0.13, 43 clean chunks ≥ 0.63) — reports of false positives welcome.
    A gap that can be neither re-asked nor filled locally (no `--fill-blocked`) now makes
    the run exit 2, like a blocked chunk, instead of leaving a silent hole.
- `export_web.py --media-in-place` / `--keep-remux-source`: by default the export now
  moves every referenced clip into `媒體/影片/` (a rename on the same volume, never a copy).
  With `--no-compress` it also retires a remuxed original once its copy checks out: the
  video stream must be packet-identical; audio that was stream-copied must be identical
  too. A clip whose audio had to be transcoded to AAC (LPCM / AC-3 sources) can only be
  checked by duration, so its original is kept unless `config.yaml`
  `export.retire_transcoded_audio` is true (then ±0.1 s). Retirement goes to the Recycle Bin / Trash — a helper script
  named by `LECTURE_RECYCLE` or `config.yaml` `export.recycle_helper`, else the
  `Send2Trash` package; with neither, the original is kept and the export says so. Never
  on a network drive (Windows: fixed local disks only; macOS: not under /Volumes).
- `crop_multiup_pdf.py --row-bands / --col-bands` to override band detection.

### Security / privacy

- **The sync tool now leak-scans every published file** (`tools/sync_from_skill.py`): absolute
  user paths, WSL/NAS paths, machine-local secret helpers abort the sync before anything is written;
  name-shaped patterns come from a denylist kept next to the private source, so the tool never
  spells them out. Byte-identical copies were only as clean as their source.
- `data/real_words.txt` (shipped since 0.1.0) contained one token taken from a download watermark in
  the reference corpus (nothing that was not already public). The wordlists are now filtered through
  the same denylist.

### Changed

- **`export_web.py` now moves source clips.** Every clip the page references is renamed into
  `媒體/影片/` next to the page (same volume only — never a copy; across volumes or mount points it
  is left in place with a warning) and `manifest.json` is rewritten to point there (backup kept as
  `manifest.json.bak-movemedia-<date>`). Opt out with `--media-in-place`; `--no-remux` also
  leaves clips in place. A byte-identical leftover from an interrupted run goes to the Recycle Bin
  / Trash (fixed local disks only), never `os.remove`.
- `export_web.py` playback fixes: the `--no-compress` copy path tags HEVC `hvc1` (Safari / QuickTime
  refused `hev1`); `-map 0:v:0?` so an audio-only source (.m4a) no longer ends up `exists:false`;
  a blank line after `![[img]]` before a `> caption` so the caption stays a blockquote;
  `media_abspath()` falls back to `媒體/影片/<stem>.mp4` once an original was retired.
- `retranscribe_segment.py`: from the second segment on, the GPU lease no longer demands 4 GB free
  (the script's own loaded model held that VRAM, so it waited on itself).
- `reference/`: new `decisions.md#vlm-ultrasound` (Stage D measured worthless on ultrasound footage)
  and the 2026-10 CTranslate2 exit-path / OOM-relaunch notes; `pipeline.md` now states conditioning is
  OFF by default (the code already was).
- **Transcription runs on bare defaults** (`--lang` only). An n=15 sweep found
  `--beam-size 10` lost recall (604 vs 649 real terms) at 1.7× the time and
  `--initial-prompt` invents near-miss words; `transcribe_video.py` now warns on
  first-pass deviations, and `route_inputs.py` no longer prints the old flags. README
  updated to match.
- `transcribe_video.py` / `retranscribe_segment.py`: a CTranslate2 model is never
  destroyed in-process (the destructor aborted with 0xC0000409 after the transcript
  was written); OOM fallback relaunches a fresh decode process instead.
- `_html_safety.py` allows `<label>`: newer pandoc wraps task-list items in it, which
  the sanitizer printed as literal text.

## [0.8.0] — 2026-10-13

Follow-up to [issue #1](https://github.com/drpwchen/lecture-to-notes/issues/1)
(point 6, "synced HTML viewer untrusted-content boundary", plus the roadmap items
that need neither a Mac nor a change in how the pipeline is used).

### Security

- **The viewer treats every note as data.** Transcripts are ASR of whatever was
  said, slide text is OCR of whatever was on screen, and the Stage F synthesis is
  an LLM paraphrase of both — none of it is markup we wrote. Before this release
  `export_web.py` passed raw HTML in a note straight into the page, and embedded
  the timeline as plain `json.dumps` inside `<script>`. A hostile fixture course
  showed three real failures on 0.7.1: an `<img onerror>` / `<script>` in a note
  became live markup; slide OCR text containing `</script>` ended the viewer's own
  script, so **the page stopped working** (`Invalid or unexpected token`); and a
  lecture that merely *mentions* an unclosed `<script>` tag silently swallowed
  every later transcript bullet of that segment (3 of 7 synced, the rest gone).
  Now, four independent layers (new module `scripts/_html_safety.py`, stdlib only):
  - **Allowlist re-serialisation** of pandoc's output. Tags not on the list are
    **shown as text, not dropped** — a talk on web security keeps every word.
    Event handlers, `javascript:`/`data:`/remote URLs, `style` beyond a few layout
    properties, ids the viewer itself uses, and unbalanced/stray tags (which could
    close the viewer's own `<section>`/`<main>`) are removed. The exporter prints a
    `[sanitize]` line naming what it escaped.
  - **Script-safe JSON**: `<`, `>`, `&`, U+2028/9 in the embedded timeline are
    `\uXXXX`-escaped; the parsed value is unchanged.
  - **Content-Security-Policy** (`<meta>`, first thing in `<head>`):
    `default-src 'none'`, the one inline script pinned by its SHA-256, images and
    media only from the page's own folder, `base-uri`/`form-action 'none'`. An
    offline viewer needs nothing else, so even markup that slipped past the
    sanitizer can neither run nor fetch a tracking pixel.
  - **Media/image URL allowlist**: figure `src` and `media_src` must be relative
    paths (no scheme, host, absolute path, backslash, or `c|/` drive form —
    which a `file://` page resolves to a local drive; figures also no `..`),
    checked in the exporter and again in `viewer.js`.
- Figure `src` is percent-encoded: a segment title containing `#` or `%` used to
  produce an image URL the browser cut at the `#`.
- Viewer search highlighting matched terms against the already-escaped snippet,
  so searching `amp` produced `&<mark>amp</mark>;`. It now matches the raw text
  and escapes each piece.

### Verified

- Regression over 82 real delivered courses (31,544 synced note blocks, 73,036
  timecode pills, 3,628 figures): block timing, block text and section text are
  **identical** before and after; the only attribute the sanitizer removed across
  the corpus was pandoc's `data-cites`, which is now allowlisted. Five of the
  pages loaded in headless Chrome with zero CSP violations and zero script errors.
- `tests/test_viewer_hostile.py` exports `tests/fixtures/hostile_course` (every
  string an attack: course title, segment title, transcript, synthesis, slide
  OCR, U+2028/9, RTL override) and checks the page statically and in a real
  browser over `file://` — including injecting live markup *after* the sanitizer
  to prove the CSP alone blocks it. All 9 of those tests fail on 0.7.1.

### Added

- **`route_inputs.py --json` is now a shell-free execution plan** (issue #1,
  point 4). Every step keeps its copy-paste `cmd` string and additionally
  carries `argv` (the same command as a list — run it without a shell, so a
  folder named `Lecture (2026) day 1` needs no quoting), `program`/`script`/
  `args`, `network` (`none`, or `loopback` for Stage D's local ollama server),
  `gpu` (loads a model into VRAM), `reads`/`writes` (paths; a directory means
  anything under it), `placeholders` (`<LANG>`, `<SECONDS>`, `<REC_NAME>` —
  values only a human can supply) and `runnable` (an argv with no placeholder
  left). Steps that are not a command — Stage F, the PDF render note, choosing
  the timeline transcript — have `argv: null`. The plan gains
  `"plan_schema": 2`; nothing was renamed or removed, and the human-readable
  output is byte-identical (checked against 0.7.1 on 14 material combinations,
  with and without spaces in the path).
- **`pyproject.toml`** (issue #1, point 7): metadata, `requires-python >=3.12`,
  and the dependency lists — kept identical to `requirements*.txt` by
  `tests/test_packaging.py`, which also checks the version against this
  changelog. Nothing about running the pipeline changes: the scripts are still
  run as files, `pip install -r requirements.txt` is still the documented
  install, and `pip install .` installs the same dependencies and no code.
- **Test CI** (`.github/workflows/tests.yml`): `compileall` + `pytest` on
  Ubuntu, Windows and macOS (Python 3.12), plus an Ubuntu job that installs
  pandoc, ffmpeg and a headless Chromium to run the hostile-viewer tests for
  real. That job sets `LTN_REQUIRE_VIEWER_E2E=1`, so a missing tool fails it
  instead of quietly skipping the security tests. The unit tests also pass
  locally on Python 3.13 and 3.14, whose `html.parser` changed.

### Documentation

- **`docs/transcript-contract.md`**: what `transcript.json` must contain so an
  external ASR or an existing transcript can feed Stages A–E without re-running
  Stage 0 — the contract a transcript importer (issue #1, point 1) should
  produce. Written from the code: which keys each reader requires, which shape
  every reader accepts (the bare list), where provenance is recorded.
- **`SECURITY.md`**: report vulnerabilities through GitHub Private
  Vulnerability Reporting.

### Not done (and why)

- **Lockfile / constraints file** (point 7): a lock is only honest when CI
  installs and exercises it. The heavy dependencies (faster-whisper/CTranslate2,
  RapidOCR/onnxruntime, PyMuPDF) are not exercised by any CI test yet, so a lock
  frozen from one development machine would claim a tested combination that
  nobody tested.
- **Shared path-containment helper** (point 5) and **per-stage provenance
  manifest / `--local-only`** (point 8): both touch the I/O of most stage
  scripts, which needs a real-data verification pass upstream first. Note for
  point 8: no stage falls back from local to cloud today — Groq is used only
  with an explicit `--engine groq`, and its fallback goes cloud → local.
- **Transcript importer and Apple Silicon profile** (points 1–2): left for the
  contributor's PR — they need a Mac to verify.

### Changed

- `VIEWER_VERSION` → `layout2/2026.10.13`. Schema unchanged (still v3); old
  pages keep working, re-export to get the hardening.
- Stage D's default ollama endpoint is `http://127.0.0.1:11434/api/generate`
  instead of `localhost` (committed 2026-10-07, first released here): on Windows
  `localhost` tries IPv6 first and costs about 2 s per request before falling
  back. `OLLAMA_URL` still overrides it.

## [0.7.1] — 2026-09-01

### Fixed

- **A GPU that is too small no longer reads as "GPU busy".** A user with a 2 GB
  laptop card reported the pipeline "stuck": `gpu_check.py` compared *free* VRAM
  against `--min-free-mb 6000`, said `blocked — wait for other tasks`, and the
  skill instructions say not to retry. Nothing was going to free up — the card
  cannot hold a `large-v3`-class model at all. The pre-flight now checks *total*
  VRAM first and, when the card can never pass, prints `GPU_TOO_SMALL` with the
  three real options (CPU path, `--model small`, `--engine groq`) and exits `0`,
  the same verdict as "no NVIDIA card". `--require-gpu` keeps the hard block for
  batch hosts that must not silently run on CPU.
- **Load-time CUDA OOM falls back to CPU explicitly.** The fallback used to fire
  only because the OOM text happened to contain the word `cuda`; it is now a
  recognised case with its own message ("the card is too small for this model")
  and log reason, in both `transcribe_video.py` and the collapse-retry child.
- **The collapse-retry child no longer re-attempts CUDA after the parent already
  fell back.** `transcribe_video.py` exports `LECTURE_ASR_DEVICE=cpu` once it is
  on CPU; `retranscribe_segment.py` honours it instead of OOM-ing a second time.

### Added

- `transcribe_video.py --device {auto,cuda,cpu}`. `auto` (default) is the
  existing behaviour; `cpu` skips the CUDA attempt and prints the ETA up front
  (pair with `--model small`/`medium` on 2–4 GB machines); `cuda` never falls
  back and fails loudly.
- README (both languages): a small GPU (2–4 GB) counts as no GPU — which flags to
  use and which optional stages to skip.

### Changed (synced from upstream, no user-facing behaviour on other machines)

- GPU stages take a machine-wide FIFO lease when the author's `gpu_lease.py` is
  present next to the skill; on any other machine `gpu_lease_ctx()` is a
  no-op. Replaces the older best-effort pause-flag wait in `transcribe_video.py`,
  `vlm_signals.py`, `retranscribe_segment.py`, `ocr_surya.py`.
- `batch/build_L1.py`: a deck-only (unrecorded) slide keeps up to 24 text lines
  in L1 instead of the 6 a video frame gets — the deck text is the only content
  there.

## [0.7.0] — 2026-08-07

### Changed

- **Timecode citations are now parsed, not pattern-matched.** `export_web.py` used a
  single "one label + one time" regex, so every other way a writer naturally cites a
  moment fell through as **dead plain text — with no error anywhere**, because a
  non-match is indistinguishable from prose. Worse, the bullet's `data-time-source`
  silently degraded to `inherited`, meaning it reused the *previous* bullet's
  timestamp for scroll-sync. An audit of 79 delivered courses found 51 affected,
  8,086 citations, and **7,118 of 27,177 timed bullets (26%) mis-positioned**.
  The parser now accepts:
  - ranges — `(V1 04:22–04:31)` → one pill showing the range, jumping to its start
  - lists — `(V1 05:02, 06:13)` → one jumpable pill per time
  - cross-clip spans — `(clipA 29:50–clipB 01:25)` → each end keeps its own pill
  - three-digit minutes `(V1 100:43)` and second-only range ends `(V2 28:30-42)`
  - a leading note — `(practice V1 00:09)`, `(c00 14:17)` — kept verbatim
  - labels declared by the note's own `## 影片代號` table, so an audio-only source
    cited as `(A1 06:59)` resolves; this table now outranks the positional V-map,
    which was wrong for notes that continue numbering across segments
  - an unlabelled `(08:27–12:33)` **only** when the segment has exactly one media
    file. With more than one candidate it stays plain text: a pill pointing at the
    wrong video is worse than no pill.
  Seconds are validated as `00–59` so prose like `(120:80)` cannot match.

### Fixed

- **A citation naming a file the course does not have no longer becomes a link.**
  One `MEDIA_REL` check now gates every route that produces a filename (V-map,
  declared table, literal citation, single-clip fallback), so a parsing slip
  downgrades to plain text instead of minting a button that silently does nothing.
- **Filenames containing a comma resolve.** A real clip may be named
  `20221029_143246-ACL, PCL, menisc, TFCC.mp4`; the grammar would have read those
  commas as a list of times. A fast path matches the whole parenthesised run against
  the manifest before the general grammar runs.
- Placeholder names in two docstrings replaced with `<speaker>`/`<topic>`.

## [0.6.7] — 2026-08-05

### Fixed

Two silent failures found while repairing a reordered course. Both share a shape
this project keeps meeting: **a check that reports success about something it
never actually examined.**

- **`export_web.py` shipped 124 wrong-but-plausible figures under a green
  check.** The fast path for embedded images only ever looked in `<course>/figures/`,
  while `build_L1.py` writes to `<course>/_L1/figures/` — so on every course built
  by the batch pipeline it could not hit, and each embed fell through to a
  recursive walk that indexes the whole work dir **by basename**. After a manifest
  reorder there are two generations of `cNN_frame_XXXX.jpg` on disk (old numbering
  left in `_L1/_stale_figures/`, new in `_L1/figures/`), so one basename means two
  different pictures. The resolver picked one — silently when segment context
  happened to scope it — and `embed-check: all N image embeds mapped + copied ✓`
  reported success. Captions were right; 124 of 896 images were not.
  Now: figure roots are an ordered list (`figures/`, then `_L1/figures/`);
  candidates are collapsed by content hash, so identical bytes under several paths
  are not an ambiguity; a genuinely ambiguous basename is an **error that fails the
  export**, and one resolved by segment context prints a warning instead of
  resolving silently. Stage the intended generation in `<course>/figures/` to pin it.
- **`audit_segmentation.py` judged delivered courses by a superseded artifact.**
  It read only `proposal.md` — a planning note — and never `segments.json`, which
  is what actually ships. Every reordered course therefore returned `REGENERATE`,
  including one whose 20 segments each still mapped to a contiguous block of the
  corrected order and needed nothing but a `display_order` fix; acting on that
  verdict would have rewritten 41 L2/L3 notes for no reason. It now checks the
  delivered segmentation first — contiguity (is the grouping intact?), coverage
  (does any clip belong to no segment?), and whether playback order follows real
  time — and downgrades proposal staleness to INFO when that segmentation holds up.
  Overlapping source pairs already sitting in one segment are reported as intended,
  not as a defect to fix.

## [0.6.6] — 2026-08-05

### Documentation

The same-talk trap section shipped in 0.6.5 said what to look for but not what
should trip the alarm first — and its author then fell into the trap the same
day. Two additions to `multi-camera.md`:

- **Check the spread before the vote count.** Offsets recovered from two devices
  at one event agree within seconds; tens of seconds means different sittings of
  the same recurring course. The failure mode is comparing that spread against
  the offset being proposed — 45 seconds against a 4.5-year clock error reads as
  tight, and a wrong conclusion gets accepted. Compare it against seconds, not
  against the number you are trying to prove.
- **Settle "are these the same files?" with categorical evidence** — durations
  equal to the second, byte sizes equal — not similarity scores. The score
  ranges for "one file, two ASR runs" and "one script, two years" overlap
  completely (measured: 0.71–0.86 for both). Also noted: `difflib.quick_ratio()`
  compares character multisets and is an upper bound, not a comparison.

## [0.6.5] — 2026-08-05

### Documentation

The reasoning behind 0.6.1–0.6.4 now lives in the reference docs, not just in
the commits that fixed the code.

- `multi-camera.md` gains three sections on placing material whose clock lies:
  **serial-number bracketing** (a clip with no capture time at all can still be
  placed, because stills and video share one counter on the same card — and a
  below-threshold cross-correlation becomes usable once an independent line of
  evidence agrees with it); **the same-talk trap** (cross-correlation votes on
  shared N-grams, so a lecturer repeating a course scores as high as a second
  camera at one event — what separates them is speech that happens only once);
  and **phantom years** (a folder named from material timestamps inherits the
  camera's wrong clock, inventing a plausible year that every derived artifact
  then carries).
- `pipeline.md` states the label rule plainly: the viewer parses `Vn` and bare
  filenames only, so an `A1` invented for an audio source yields a note that
  reads perfectly and whose every timecode is dead.
- `decisions.md` gains three entries on the shape of silent failure — an empty
  scan reads like a clean one, an unmatched pattern reads like prose, and an
  empty comparison must never fall through to the success path.

## [0.6.4] — 2026-08-05

### Fixed

- Timecodes pointing into an audio file are now clickable in the exported
  viewer. The citation pattern listed only video extensions, so an audio-only
  session — a recorder file with photographed slides, which this pipeline
  supports as a first-class source — rendered every `(recording.mp3 03:23)` as
  dead plain text. Nothing errored, because a non-match looks exactly like
  prose. On a two-day conference with four audio-only afternoon talks, 312 of
  536 timecodes were dead this way.

## [0.6.3] — 2026-08-05

### Fixed

- `audit_note.py` exempts the overview segment from the transcript-coverage
  gate. That segment's transcript is every other segment's concatenated, so a
  one-page catalog scores about 0.01 against a 0.1 floor and can never pass —
  a WARN on every course with an overview, which is how readers learn to skim
  past WARNs. Per-segment L3s are still gated.

## [0.6.2] — 2026-08-05

### Fixed

- `audit_segmentation.py` compared timeline basenames against manifest `src`
  values that may carry a subdirectory prefix. For those courses the two lists
  never intersected, the order check found nothing, and the run fell through to
  an INFO line saying the clip order "was corrected by real time" — about a
  course it had not checked. Both sides are now compared as basenames. On a real
  course this turned a clean-looking INFO into a REGENERATE naming four
  genuinely out-of-order clips.

## [0.6.1] — 2026-08-05

### Fixed

- `course_timeline.py --reorder-manifest` crashed with a `KeyError` on any
  course whose manifest references clips inside a subdirectory, e.g.
  `Demo-Prac\00008.MTS`: the sort keyed on the clip's `src` against a dict
  built from bare filenames. The quieter half of the same bug was worse — two
  clips in different subdirectories that share a basename (what you get when a
  second camera card restarts its numbering) would both have resolved to one
  capture time, with no error. The sort now keys on the manifest index, which
  is unique by construction.

### Documentation

- README (both languages) now links back to the beginner series and to the post
  explaining this pipeline. No runtime change.

## [0.6.0] — 2026-08-05

Real capture time becomes the ordering authority. Segmentation used to be
ordered by the manifest's clip array — which is the filename sort — and on a
two-day, three-device conference that put the afternoon before the morning.

### Added

- **`scripts/batch/course_timeline.py`** — one real-time timeline per course
  across every capture device, with `--reorder-manifest` to fix clip order at
  the root, and photos mapped onto the recordings they were shot during. It
  refuses to reorder when any clip has no trustworthy time, rather than
  inventing a position for it.
- **`scripts/_mdpm.py`** — reads the recording clock out of AVCHD `.MTS`
  streams. **An AVCHD camcorder writes no container timestamp at all**, so
  `ffprobe` reports nothing and every `.MTS` used to read as "no capture time":
  the whole alignment layer was silently inert on conference footage, which is
  overwhelmingly AVCHD. Reads progressively (256 KB first), because originals
  often live on slow network storage.
- **`scripts/batch/audit_segmentation.py`** — after the order is fixed, decides
  mechanically whether an existing segmentation proposal is still usable:
  `OK` / `REVIEW` / `REGENERATE`, from staleness, source coverage, split
  recordings vs real breaks, parallel tracks, and photo availability.
- **`media_capture_index.py --clock-offset SELECTOR=SECONDS`** — apply a
  *measured* per-device clock correction; the device's own claim is preserved
  in `capture_raw_start`. Recorder filenames (`…240526_1119.mp3`) now count as
  a capture-time source, and `mtime` may refine their seconds only when it
  falls inside the minute the device itself named.
- **`build_slides_from_images.py --capture-clock` / `--between`** — place each
  photo at its own EXIF time minus the recording start instead of spreading
  images evenly across the audio, and split one day-long photo folder across
  sessions without copying it once per session.

### Changed

- `build_L1.py` prints each clip's absolute capture clock in its section
  heading, and no longer asserts in a comment that array position equals
  chronological order.
- `reference/multi-camera.md` gains a device-clock-calibration section: every
  device has its own clock and any of them can be wrong. Offsets must be
  *measured* — transcript cross-correlation for anything with audio, OCR
  slide-text matching for photos — and validated against sources that took no
  part in the calibration.
- `reference/segmented-mode.md` gains Step 0a: build the timeline before L1.
  It also records that a printed agenda is not a clock (one conference ran
  ~25 min early on day one and ~35 min late on day two, while its break gaps
  matched to the minute).
- Documented that **AVCHD `mtime` is the recording END**, not the start —
  treating it as a start is wrong by the clip's entire duration.

## [0.5.2] — 2026-08-04

### Fixed

- **Media existence is now verified, not assumed.** `export_web.py` wrote
  `exists: true` into every `media_parts` entry without ever checking the
  disk. Web-native files (mp3 / already-web-playable mp4) are served in
  place — no copy is made into the support folder — so if their source files
  are later moved or deleted, the delivered page keeps referencing them and
  the player just fails silently, with no warning at export time either.
  (Real case: a course's 錄音 recorder-backup mp3s were cleaned up along
  with the raw camera files after delivery; the page carried 11 dead audio
  references for a month with zero alarm.) The exporter now resolves every
  part against the disk, marks missing ones `exists: false`, and prints a
  loud per-file warning; the viewer shows a "來源檔已遺失，無法播放" notice
  instead of a dead player, and sequential autoplay skips missing parts.
- **Previous delivered artifacts are kept as `.bak` before overwrite.** A
  re-export now saves the existing `影片筆記整合.html`, `_timeline.json`
  and `_media_map.json` as one-generation `.bak` copies first — a buggy
  re-export once clobbered a course's only good timeline/media map in
  place, leaving nothing to diagnose or roll back to.

## [0.5.1] — 2026-08-04

### Fixed

- **Overview segment no longer hijacks friendly video-filename ownership.**
  `export_web.py` names each remuxed clip after whichever segment first
  references it; since the 全場總整理 overview sorts first (`display_order`
  0) and its `files[]` is the union of every clip in the course, it was
  claiming ownership of EVERY video, renaming all of them to
  `NN_全場總整理.mp4`. On a re-export where the raw source no longer exists
  to re-encode under the new name (common for older courses whose staging
  directory was cleaned up after original delivery), this broke the
  resumable-cache match, the re-encode failed, and the exported page's video
  links went dead — orphaning correctly-named `.mp4` files still sitting on
  disk. Content segments now claim naming ownership first; the overview only
  claims a file none of them reference. Found and fixed 2026-08-04 while
  retrofitting the overview segment onto already-delivered courses — 3 of a
  5-course pilot batch broke this way and were re-exported clean after the fix.

## [0.5.0] — 2026-08-03

### Added

- **Whole-talk overview segment (全場總整理)**, auto-appended by
  `build_single_talk_web.py`: however many segments a talk is split into, the
  viewer still needs one place listing everything — and the `_HUB` note never
  renders in the viewer (markdown export only), so the overview is its own
  **L3-only segment**: `display_order` 0 (sorts first in the drawer), time
  range = the whole talk, no L2 file (the segment card falls back to the L3
  section when L2 is absent). `--no-overview` opts out; `--export` counts the
  overview note as a required L3.
- **Overview content spec, typed by one question — "is this a single body of
  knowledge?"** (`reference/pipeline.md#web-export`): single talk → 5–8
  whole-talk pearls with clickable timecodes + one line per segment;
  same-lecturer series with a thematic arc → thematic reorganization
  (assessment→intervention tables, workflows) with per-claim source tags and
  an "editor's ordering" disclaimer; multi-speaker multi-topic workshop →
  **catalog only, never forced cross-talk synthesis**.

### Changed

- SKILL.md Step 15: the segment plan is authored by the synthesis stage itself
  (derived from transcript + slide topics) — single-talk HTML export is fully
  automatic, no human segmentation step.

## [0.4.0] — 2026-08-03

### Added

- **`build_single_talk_web.py` — the synced web viewer for a single talk**
  (`export_web.py` was written for multi-talk workshops, but a single talk
  exports fine: every segment's `files[]` points at the same video with
  absolute timestamps, and `media_parts` dedups by filename — the video is
  processed once, never split). Feed it the lecture dir plus a segment plan
  (JSON list: seg/start/end/slug/title_zh) and it assembles the manifest,
  `segments.json`, per-segment L2 transcript slices (30-second bullet buckets,
  `` `(V1 MM:SS)` `` timecodes) and a HUB skeleton; synthesis writes the L3
  notes; `--export` then runs `export_web.py` (and refuses while L3 files are
  missing). Guards: overlapping segments / duplicate slugs are refused, and a
  plan that stops >60 s before the transcript ends warns about the dropped
  tail. SKILL.md gains Step 15 — with a video present, the web viewer is now a
  default pipeline output, and `route_inputs.py` prints the step.

### Changed

- **`export_web.py` compresses by default, and the codec is now H.265** (x265
  CRF 24 `-preset medium -tag:v hvc1`). On 2170×1220 screen-recording samples
  H.265 CRF 24 matched x264 CRF 20 on static segments and came out 43–51%
  smaller on motion segments (measured 2026-08-03). Note HEVC playback needs
  decode support on the viewing machine (Windows: HEVC Video Extensions +
  hardware decode) — the right default for keeping your own archives small;
  when sharing to machines you can't verify, `--codec h264` keeps the old
  universal x264 CRF 18 output, and `--no-compress` restores the pre-0.4
  copy-stream behavior. The `--compress` flag is accepted as a no-op for
  backward compatibility.

## [0.3.0] — 2026-08-03

### Added

- **Degenerate-repetition tripwire in `audit_note.py`** (all modes): WARN when a
  normalized content line repeats ≥4× (table rows, callout headers and citation
  lines are excluded first — those repeat legitimately) or when char-8-gram
  diversity drops below 0.70. Catches looping/filler output, which would also
  defeat the 0.2.0 coverage floor by padding. Calibrated on 560 accepted notes
  (1 line-dup hit, 0 diversity hits; a genuinely looping paragraph lands at
  diversity 0.03). *Failure mode reported from batch runs by
  [jieyu166/rad-workflow](https://github.com/jieyu166/rad-workflow)'s author
  (「重複無意義的文字」) — thanks again!*

## [0.2.0] — 2026-08-03

### Added

- **Slide-layer search in the web viewer** (TIMELINE schema v3, additive). The
  search box now indexes `slide_blocks` — per-canonical-slide OCR text and VLM
  summaries pulled from `clips/*/slides_grounded.json` at export time — so a term
  that appears only ON a slide and was never spoken is still findable. A slide
  hit jumps the player to that slide's own display window; no image is copied.
  Calibrated filters keep hands-on-demo noise out (OCR must read like language,
  not a device-UI overlay; VLM summaries only for information graphics). Courses
  without grounding files export exactly as before. *Idea borrowed from
  [jieyu166/rad-workflow](https://github.com/jieyu166/rad-workflow)'s course-hub
  cross-lecture search — thanks!*
- **Deep links + copy-link button in the viewer**: `<course>.html?f=<media>&t=<sec>`
  opens straight at that spot (works from `file://` too), and a 🔗 header button
  copies the current playing position as such a link.
- **Transcript-coverage gate in `audit_note.py`** (`--min-coverage`, default
  0.10): note payload chars ÷ transcript chars below the floor → WARN, catching
  the "90-min transcript, one-screen note" over-compression collapse. Calibrated
  on 410 real segments (median 0.36, p10 0.17 — the default floor trips only the
  bottom ~2%). Runs in `--mode lecture` (via `--grounding`) and per-segment on
  `--mode lecture-seg` L3 notes. *Adapted from rad-workflow's Stage-1 coverage
  ratio, recalibrated for synthesis notes.*
- CI: gitleaks secret-scan workflow over full history (`.github/workflows/secret-scan.yml`) + README badges.
- README: real viewer screenshots (synced view / course hub / summary view), a "Bring whatever you captured" section, and an honest no-GPU ladder: built-in CPU fallback → hosted Groq Whisper (`scripts/groq_asr.py`) → untested Apple Silicon.

## [0.1.0] — 2026-08-02

Initial public release.

### Added

- **Local-first lecture pipeline**: faster-whisper transcription, frame
  extraction with perceptual dedup, two-tier OCR (RapidOCR triage → Surya
  high-quality), local VLM slide semantics via ollama, and transcript↔slide
  grounding. Stages 0–E run entirely on your machine at zero LLM cost.
- **`route_inputs.py` as a single front door** — classifies a material folder
  (video, audio, PDF deck, loose slide images, multi-talk workshop) and prints
  the ordered commands for the right path. Plan-only: never executes, never
  writes.
- **Multi-source alignment** treating capture timestamps as hypotheses and
  transcript cross-correlation as evidence, with conflicts flagged for a human
  rather than auto-reconciled.
- **Segmented mode** for multi-talk workshop folders: per-segment notes, a hub
  note, and a static web viewer export.
- **`ocr_bench/`** — an OCR engine A/B/C harness with a shared output schema,
  so engine choice is decided on your own slide distribution instead of on
  published benchmarks. Fixtures are bring-your-own.
- MIT license, `requirements.txt` / `requirements-optional.txt`, and
  `config.example.yaml` with every machine-specific value blank and
  environment-overridable.

### Notes on this being a 0.1.0 and not a 1.0

The code is a year old and has processed a lot of real lectures, but this is the
first release outside a single machine. It has been hardened for that by a full
pre-release audit — four independent reviewers over ~6,800 lines, ~130 findings,
with every release blocker and every silent-wrong-output defect fixed before this
repo existed. The audit story, including two findings the audit itself got wrong,
is in [docs/AUDIT_SUMMARY.md](docs/AUDIT_SUMMARY.md).

What is not proven yet is portability: only Windows 11 + an 8 GB NVIDIA card has
been exercised. Bug reports from other platforms are the most useful thing you
can send.

---

## [Unreleased]

### 新增

- CI：gitleaks 全 history 密鑰掃描 workflow ＋ README 徽章。
- README：實際檢視頁截圖（同步視圖／課程首頁／總整理頁）、「手上有什麼就帶什麼來」一節、無 GPU 退階說明（內建 CPU fallback → Groq 雲端 Whisper → Apple Silicon 未實測）；中文版換中文 banner。

## [0.1.0] — 2026-08-02（繁體中文）

首次公開發佈。

### 新增

- **本機優先的演講管線**：faster-whisper 轉錄、抽幀＋感知雜湊去重、兩層 OCR
  （RapidOCR 快篩 → Surya 精修）、ollama 本地視覺模型判讀投影片語意、逐字稿與
  投影片對位。Stage 0–E 全在本機跑，零 LLM 成本。
- **`route_inputs.py` 統一入口**：判斷素材資料夾型態（影片／音檔／PDF 講義／
  散圖／多場工作坊），印出對應路線的完整指令。==只規劃、不執行、不寫檔==。
- **多來源時間軸對齊**：拍攝時間只當「宣稱」，逐字稿交叉相關才是「證據」，兩者
  衝突時標記給人判斷而非自動修正。
- **分段模式**：多場次工作坊資料夾 → 每場一篇筆記＋總覽 Hub＋靜態網頁檢視器。
- **`ocr_bench/`**：OCR 引擎 A/B/C 比較框架，共用同一份輸出 schema，讓引擎選擇
  建立在自己的投影片分布上而不是論文數字上。測試圖自備。
- MIT 授權、`requirements.txt` / `requirements-optional.txt`、
  `config.example.yaml`（所有機器相關值預設留空，可用環境變數覆蓋）。

### 為什麼是 0.1.0 而不是 1.0

程式碼跑了一年、處理過大量真實課程，但這是第一次離開單一機器。發佈前做了完整
體檢：四位獨立審查者、約 6,800 行、約 130 項發現，所有「跑不起來」和「靜默產出
錯誤」等級的缺陷都在這個 repo 存在之前就修完了。體檢過程（包含審查本身出錯的
兩個案例）記在 [docs/AUDIT_SUMMARY.md](docs/AUDIT_SUMMARY.md)。

還沒被驗證的是可攜性：目前只在 Windows 11 + 8GB NVIDIA 顯卡上實際跑過。其他平台
的 bug 回報是最有價值的貢獻。
