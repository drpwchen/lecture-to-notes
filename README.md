# lecture-to-notes

[![CI](https://github.com/drpwchen/lecture-to-notes/actions/workflows/secret-scan.yml/badge.svg)](https://github.com/drpwchen/lecture-to-notes/actions/workflows/secret-scan.yml)

**English** · **[繁體中文說明，含沒寫過程式也能照做的步驟 →](README.zh-TW.md#第一次使用沒寫過程式也可以)**

Turns lecture videos, recordings and handouts into notes that jump back to the video. **Which one are you?**

| You have | Go to |
|---|---|
| A Windows or Mac computer and a paid Claude plan (Pro or higher) | [The install steps](#first-time-here-no-programming-needed), about 30 minutes, no programming needed |
| Only a phone or tablet, only free AI accounts, or a computer you cannot install on | [The no-install way](#no-install-gemini-notebook-or-gemini). This tool does not run on phones or tablets |
| A ChatGPT or Gemini subscription, but no paid Claude | [The no-install way](#no-install-gemini-notebook-or-gemini) first. The install steps have only been walked through with Claude Code. ChatGPT's Codex was tried once and failed to start; Google's Antigravity is untested |
| Patient information in the recording or slides | Neither: both send content to an outside AI company |

![lecture-to-notes — turn any mix of video, audio, slides and photos into structured, grounded notes](docs/assets/hero.png)

Turn a lecture or conference recording into structured, slide-illustrated notes —
and into a **synced HTML viewer** where the video, the timestamped transcript,
and the curated summary sit on one page: the video highlights the matching note
as it plays, and clicking any note timestamp seeks the video.

By default every expensive stage runs **locally**: Whisper ASR on your GPU, frame
extraction, OCR, and a local vision model for slide semantics. An LLM is used
only at the end, to write prose from evidence the pipeline already assembled.
[What leaves your computer](#what-leaves-your-computer) lists every exception.

The design goal is not "summarize a video". It is **traceability**: every claim
in the finished note should be attachable to a moment in the transcript and to
the slide that was on screen at that moment. Most of the machinery here exists
to make that link trustworthy rather than plausible.

## Showcase 成果展示

**<https://lecture.drpwchen.com/>**: three openly licensed ultrasound teaching
videos turned into Traditional Chinese notes with this tool. Press a note or a picture and the
video jumps to that second; the English talks carry Chinese captions, and search works in both
languages.

[![Showcase: shoulder ultrasound, median nerve, five-step shoulder scan](docs/assets/showcase.jpg)](https://lecture.drpwchen.com/)

How they were made, how long each stage took and every corrected word: [`showcase/`](showcase/README.md).

## First time here (no programming needed)

About 30 minutes, most of it waiting for downloads. Cannot install anything? See [the no-install way](#no-install-gemini-notebook-or-gemini).

| Before you start | |
|---|---|
| Computer | Windows 10/11 or a Mac. **Windows on ARM (most Snapdragon laptops) does not work yet**: a required package has no ARM build. To check: Settings → System → About, "System type" says ARM |
| Downloads | Programs and packages about 1 GB, plus a speech model: 0.5 GB (3.1 GB with an NVIDIA card). Once only. Keep 5 GB of disk free |
| Cost | The tool is free. An AI writes the notes; these steps use [Claude Code](https://claude.com/claude-code), which needs a paid Claude plan (Pro or higher). A free Claude account or a ChatGPT subscription will not do for these steps |
| Time per hour of lecture | With an NVIDIA card: minutes. Without one (most laptops, every Mac): about 30 to 90 minutes. Groq is much faster but [has limits](#mandarin-without-an-nvidia-card). Writing the notes comes on top |
| What leaves your computer | The recording stays, unless you choose Groq yourself ([see here](#mandarin-without-an-nvidia-card)). Writing the notes sends **the transcript and slides to Claude**, so do not use recordings with patient information |

### Step 1. Install five programs

Python, Git, FFmpeg, Pandoc and Claude Code. Skip a line if you already have that program, but Python must be 3.12.
The Mac steps follow each program's official instructions and have only been through an automated test, not a person's Mac.

**Windows.** Press Start, type `PowerShell`, open it. Paste one line at a time, press Enter, and wait for it to finish. If it
asks about terms, type `Y` and press Enter; if a window asks to allow changes, press Yes.

```powershell
winget install Python.Python.3.12
winget install Git.Git
winget install Gyan.FFmpeg
winget install JohnMacFarlane.Pandoc
irm https://claude.ai/install.ps1 | iex
```

The last line is Claude Code; the screen stays still while it downloads. It ends with a note that its folder `is not in your
PATH`: the computer does not know yet where to find `claude`. Paste these two lines together and press Enter. No message
means it worked:

```powershell
$currentPath = [Environment]::GetEnvironmentVariable('PATH', 'User')
[Environment]::SetEnvironmentVariable('PATH', ("$currentPath;$env:USERPROFILE\.local\bin" -replace ';+', ';').TrimStart(';'), 'User')
```

**Mac with an Apple chip (M1 or later) and macOS 15 or later** (Apple menu → About This Mac shows both). Press Command-Space, type
`Terminal`, open it. Paste one line at a time and wait for each to finish. Type `brew --version` first; if it prints no version number, you do
not have Homebrew, so paste this. It asks for your password (nothing shows while you type), then press Return:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

Scroll up to `Next steps` and run the lines under it that start with `echo` or `eval`. Then, one at a time (the second installs Claude Code, the third lets
the computer find it):

```bash
brew install python@3.12 git ffmpeg pandoc
curl -fsSL https://claude.ai/install.sh | bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
```

**Mac with an Intel chip, or macOS 14 and older.** Homebrew stopped shipping ready-made Intel packages in September 2026 and
would compile for hours. Use MacPorts: run `xcode-select --install` in Terminal, press Install and wait for it to finish (this includes Git), install the
[MacPorts package](https://www.macports.org/install.php) for your macOS version, open a new Terminal, then run these one at a
time (it asks for your password; nothing shows while you type. Claude Code needs macOS 13 or later):

```bash
sudo port install python312 ffmpeg pandoc
curl -fsSL https://claude.ai/install.sh | bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
```

**Everyone:** now **close the window and open a new one**, or it will not find the new programs. Type `claude --version`;
if it prints a version number, go on.

### Step 2. Get the tool

In that new window, one line at a time:

```powershell
# Windows
cd ~
git clone https://github.com/drpwchen/lecture-to-notes
cd lecture-to-notes
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-optional.txt
.venv\Scripts\python scripts/check_setup.py
```

```bash
# Mac / Linux
cd ~
git clone https://github.com/drpwchen/lecture-to-notes
cd lecture-to-notes
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-optional.txt
.venv/bin/python scripts/check_setup.py
```

Installing the packages takes a few minutes; ignore a notice about a new release of `pip`. The last line checks your computer;
follow any `[!!]` line it prints, until it says "Ready".

Your user folder now contains `lecture-to-notes`, the tool folder. **Every time you open a new window, first type
`cd ~/lecture-to-notes` to get back to it.**

### Step 3. Practise with the clip that comes with it

It is 91 seconds long. In the same window, type these two lines to open Claude Code:

```text
cd ~/lecture-to-notes
claude
```

The first time, a browser opens: log in with your paid Claude account. Back in the window it asks whether you trust this
folder; choose Yes. When you see the box you can type in, paste all of this and press Enter:

```text
Read SKILL.md and turn the lecture in examples/first-run into the notes page. The speaker uses English; this is the public teaching clip that comes with the tool. Write the notes in English. Run scripts/check_setup.py and scripts/route_inputs.py first and follow the printed order. No vault note is needed. Check the notes against the slides, then tell me where the page is.
```

When it asks before running a command, read it and choose Yes. The first run downloads a 0.5 GB speech model. The result is `影片筆記整合.html`. Open its folder, double-click
it, click a note, and the video jumps to that second:

- **Windows**: open File Explorer, paste `%USERPROFILE%\lecture-to-notes\examples\first-run\_lecture` into the address bar, press Enter.
- **Mac**: in Finder press Shift-Command-G, paste `~/lecture-to-notes/examples/first-run/_lecture`, press Return.

### Step 4. Your own lecture

Mandarin lecture and no NVIDIA card? Read [the next part](#mandarin-without-an-nvidia-card) first.

1. Make a new folder on the desktop and put everything from one talk into it: video, audio, PDF handout, slide photos. Save PowerPoint as PDF first.
2. Copy the folder's full location. Windows 11: right-click the folder → "Copy as path" (Windows 10: hold Shift while right-clicking). Mac: right-click it, hold Option, choose "Copy … as Pathname".
3. Paste this into Notepad (TextEdit on a Mac) and replace the three brackets, including the [ ] marks:

```text
Read SKILL.md and turn the lecture in this folder into the notes page: [paste the folder's full location]. The speaker uses [English, Mandarin or both]. Patient information: [only after checking yourself, write "I have checked, there is none"]. Transcribe on this computer; do not upload the recording. Write the notes in English. Run scripts/check_setup.py and scripts/route_inputs.py first and follow the printed order. No vault note is needed. Check the notes against the slides, then tell me where the page is.
```

4. Open PowerShell or Terminal, type `cd ~/lecture-to-notes`, then `claude`, and paste the filled-in text. With Groq, enter the key before typing `claude`. If Claude Code is still open, just paste it.

- **With the wrong language the transcript is useless.**
- **Only you can fill in the patient information part.** Check the audio, the picture and the slides for names, record numbers, faces, or a case someone could recognise. If there is any, or you are not sure, do not use this tool.

Optional: to see the plan first, or run the steps yourself, type `.venv\Scripts\python scripts/route_inputs.py "your folder"` in the
tool folder (Mac: `.venv/bin/python`). It prints the commands and runs nothing;
the two note-writing steps still need an AI.

### Mandarin without an NVIDIA card

To check on Windows: Task Manager → Performance; a GPU there has NVIDIA in its name. No Mac has one. Without one, a small speech
model is used: fine for English, **many mistakes on Mandarin**. Two ways out:

- **You have checked that there is no patient information**: use Groq (free, fast, more accurate). The audio is uploaded to Groq.
  1. Get a key at <https://console.groq.com/keys> (it starts with `gsk_`).
  2. If Claude Code is open, leave it with `/exit`.
  3. Type `$env:GROQ_API_KEY = "your key"` (Mac: `export GROQ_API_KEY="your key"`), then `claude` in the same window. Never paste the key into the AI chat.
  4. In the step 4 text, replace "Transcribe on this computer; do not upload the recording" with "The recording may be uploaded to Groq for transcription: give route_inputs.py --asr groq". To see whether the key works, run `check_setup.py` (last row of [the table below](#if-you-get-stuck)): it says "a Groq key is set".
  - The key lasts only for that window: **type it again each time you open a new one**. A key kept in another program, a file or a password store is not found by this tool.
  - **A key alone uploads nothing.** It takes `--asr groq`. If you run `route_inputs.py` yourself in a window, it says where the audio would go and how big it is, then asks; Enter means no. The same holds on a computer where `GROQ_API_KEY` was once saved as an environment variable (with `setx`, or in `~/.zshrc` on a Mac).
  - The basic limit Groq lists is [30 minutes of audio per hour and 2 hours per day](https://console.groq.com/docs/rate-limits) (checked 2026-12-25); [your limits page](https://console.groq.com/settings/limits) shows yours. Past it the tool waits, and stops if the wait is too long; ask Claude to continue later.
- **The recording must stay on your computer**: add this to the end of the step 4 text: "Transcribe with --model medium". 1.5 GB more to download, about three times slower, more accurate than the small model; still check it yourself.

### If you get stuck

| If you see | Do this |
|---|---|
| `winget`, `git`, `py`, `ffmpeg`, `brew` or `port` not found (`not recognized`, `command not found`) | Close the window and open a new one; if that fails, repeat that line of step 1 |
| `claude` not found | Repeat the lines with `PATH` in step 1 (two on Windows, one on a Mac), open a new window, `cd ~/lecture-to-notes`, then `claude`. Still not found: repeat the line that installs Claude Code |
| `SKILL.md`, `scripts/…` or `.venv` not found | You are not in the tool folder: type `cd ~/lecture-to-notes` |
| `No matching distribution found for rapidocr-onnxruntime` | Not Python 3.12. Delete the `.venv` folder and redo step 2 from the line with `venv`, starting it with `py -3.12` (Mac: `python3.12`) |
| `Failed building wheel for pyclipper`, `Microsoft Visual C++ 14.0 or greater is required` | Usually Windows on ARM, which does not work yet: use [the no-install way](#no-install-gemini-notebook-or-gemini) |
| `video=0/1 clips`, `moved in` | Normal messages; your original video was not touched |
| `No module named …`, `packages not installed` | Start the command with `.venv\Scripts\python` (Mac: `.venv/bin/python`) |
| It seems stuck | Transcription prints progress about every 20 seconds. Without a card, an hour of lecture takes about an hour |
| The model download fails | Hospital networks often block it. Try a phone hotspot; it resumes |
| Anything else | In the tool folder, run `.venv\Scripts\python scripts/check_setup.py` (Mac: `.venv/bin/python scripts/check_setup.py`) and paste its output to Claude |

### No install: Gemini Notebook or Gemini

This uses Google's web pages instead of this tool. You get notes, not the page that jumps back to the video. Files are uploaded to
Google, so **not with patient information**. Use a personal Google account; a school or hospital may have switched these off.
We only tried this on a computer with a paid Google account; **phones and free accounts are untested**, though Google's pages say free accounts work.

| You have | Use | Note |
|---|---|---|
| A public YouTube video or a PDF handout | [Gemini Notebook](https://notebook.google.com) (formerly NotebookLM): new notebook, paste the link or upload the file, then paste text 1 | It reads the YouTube captions, not the picture |
| Your own recording, up to 10 minutes | [Gemini](https://gemini.google.com): upload the recording (we tried an MP3), then paste text 2 | Free accounts: 10 minutes of audio at a time; paid: 3 hours |
| A longer recording | Gemini Notebook: new notebook, upload it (MP3, M4A or WAV, up to 200 MB per file), then paste text 1 | The notes have no times; a citation shows the words it heard |

A recording in iPhone Voice Memos: tap it → More (⋯) → Share → "Save to Files", then pick it from Files when uploading (from [Apple's guide](https://support.apple.com/guide/iphone/export-a-recording-to-files-iph831c37815/ios); we have not tried this step).

Text 1, for Gemini Notebook, in the notebook's chat box:

```text
Using only the sources I added, write notes on [topic]: the main point in one sentence first, then sections, with a citation for every line. If the sources do not cover something, write "not mentioned". End with three questions to test me, without the answers.
```

Text 2, for Gemini:

```text
This is a [length] recording in [language] about [topic]. Turn it into step-by-step notes in order. For each step give the start time (min:sec), what is done, and the speaker's own words. If you cannot hear something clearly, write "not sure"; do not guess. End with the three places I should check against the recording.
```

**Always check the numbers yourself.** We tried similar texts in Chinese, once each, and both had an error:

- For a YouTube video it wrote 3.4 where the video says 3.5 to 4. That video's automatic captions are garbled, and it read those. Click a citation number to see what it read.
- For a 91-second recording all 10 steps were right, but it called a stretch silent in which someone is speaking.

Limits are from Google's pages for
[Gemini](https://support.google.com/gemini/answer/14903178?hl=en) and [Gemini Notebook](https://support.google.com/notebooklm/answer/16215270?hl=en), 2026-12-25.

## What leaves your computer

| What | When | Where it goes | Default |
|---|---|---|---|
| Audio, plus the text of `--initial-prompt` / `--initial-prompt-file` if you give one | You chose Groq: `route_inputs.py --asr groq` (or a yes when it asks), `transcribe_video.py --engine groq`, `groq_asr.py` | Groq | off, even with a key set |
| Audio | `gemini_asr.py` / `asr_gemini_primary.py` | Google | off |
| Slide images | Stage D with `--allow-remote-ollama`, and `OLLAMA_URL` set to another host or one of ollama's hosted `-cloud` models | that server / ollama | off: without that flag it stops; ollama on this machine, or no model with `--vlm-engine none` |
| Slide images and the text read from them | The slide check, only after your yes: the agent hands them to a model | the LLM your agent runs on | off: it searches for patient data here, prints the cost and stops |
| Transcript, slide text, any slide image it opens | Stage F, writing the note | the LLM your agent runs on | **yes**, unless that LLM is local |

`LECTURE_LOCAL_ONLY=1` (or `privacy.local_only: true` in `config.yaml`) makes the first four stop before
anything is sent. It cannot stop Stage F, which is your agent, not a script here. No stage falls back from local
to cloud by itself. Installing packages and downloading models uses the network but sends none of your material.

## Slides compared with their text

The text on a slide is read by a program (OCR, or the PDF's text layer), and it can be wrong. The slide check
puts every slide next to its text: a cheap model looks at each one, and only the wrong ones are typed out again.
Your AI agent runs it for you.

- **First, on your computer:** it searches the slide text for patient data (slides, handouts and your own scans
  alike) and shows page numbers and the kind of thing found, never the text. **It always misses some**
  (handwriting, faces, names without a label, anything the OCR did not read); it is not a guarantee.
- **Then it asks you once**, with the estimated cost. Nothing is handed to a model before your yes, and the yes
  is only for the slide images, not for the recording.
- Say no, or have no network: everything else runs as before, and the notes and the page say that nobody compared
  the slides.
- **How good it is:** tested once, on 30 lecture slides (December 2026; Claude Haiku looks, Claude Sonnet
  retypes). It asked for a redo on **45 of 48 slides with errors (94%)**: 15 of the 18 slides where the
  reading program had really got something wrong, and 30 of 30 where one error (number, negation, direction,
  missing line, table cell) was planted in correct text. **All three it missed had every word nearly right but in the wrong
  place** (columns read across each other, or a word from a neighbouring screen inside a sentence), so do not
  count on it for that. It also asked for a redo on 4 of 30 sound texts.
- **After retyping:** failures on a 345-question answer key fell from 35 to 16. 5 of the 16 were on the three
  missed slides; the other 11 were labels inside figures, footers and banners, which retyping leaves out on
  purpose. Two slides stayed "in doubt", which the notes say.
- **Limits of that test:** a small sample (one slide is about 2 points), one run, and the answer key was made
  by an AI reading the slides, not by a person. The retyping and looking cost US$0.44 for those 30 slides at
  API list prices, about 1.4 times what the program estimates.

## Why this exists

Rehabilitation-medicine courses are notoriously hard to take notes on. Manual
therapy, ultrasound scanning — the knowledge is in the *motion*, so at every
course you see a forest of tripods: everyone records everything, planning to
rewatch over dinner. Nobody actually rewatches hours of video.

With AI the first instinct was to teach it precise screenshotting, to squeeze
the video back into a traditional text-plus-figures note. The turn was realizing
a note doesn't have to be that shape at all: build a webpage that ties the video
to the transcript, and you can jump straight to the moment you care about. What
you actually want to know is *how the maneuver is performed* — and that only
lives in motion. So the summary is for studying, the transcript is for
verifying, and the video is one click away from both.

## If you live in a terminal

Want to see the slide-grounded notes on a short non-confidential recording before setting up Python, `ffmpeg`, and a local GPU? You can [run Lecture to Notes online on an uploaded recording or slide deck](https://socialistic.ai/en/skill/lecture-to-notes-a85f6a?utm_source=github&utm_medium=readme&utm_campaign=20261209-audio-transcription&utm_content=hyperlink) (for confidential/PHI recordings or full multi-hour courses, run the local pipeline below).

```bash
python scripts/route_inputs.py /path/to/material_folder     # plan only; --why adds the reason for each step
```

`route_inputs.py` is the front door. It classifies the folder, looks at this computer and prints the ordered commands:
without a usable NVIDIA card it plans the processor and no slide-vision model. A `GROQ_API_KEY` alone uploads nothing: with a person at the
keyboard it asks first, otherwise the plan stays local and one line says how to choose Groq.
`--gpu`, `--no-gpu` and `--asr groq|cpu` override that. **It never runs anything and never writes a file.** For agents
and workflow engines, `--json` gives each step as an argv list (no shell parsing) with `network`, `gpu`,
`reads`/`writes` and the `<LANG>`-style `placeholders` a human must fill before the step is `runnable`.

A `config.yaml` is optional: copy `config.example.yaml` when you want to change a default. With a card you can add
[ollama](https://ollama.com) and `ollama pull minicpm-v:8b` for local slide semantics.

There is no default language on purpose: guessing wrong makes Whisper hallucinate fluent Chinese out of accented
English, and the transcript is unusable in a way that is not obvious until you read it.

> 🧋 Saved you some time? [Buy me a drink](https://drpwchen.com/en/support/).

**Related tools:** [textbook-to-note](https://github.com/drpwchen/textbook-to-note) (the same idea for textbooks) ·
[ask-your-library](https://github.com/drpwchen/ask-your-library) (search the finished notes) ·
[note-supplement](https://github.com/drpwchen/note-supplement) (merge new material into existing notes)

## Bring whatever you captured

Real courses never produce one tidy recording. Some talks you filmed, some you
only audio-recorded, for some you photographed the slides with your phone, and
sometimes the organizer hands out a PDF deck afterwards. This pipeline takes
the folder **as-is**: `route_inputs.py` figures out what role each file plays,
and the alignment stage stitches every source onto **one shared timeline** —
so the finished note cites the right slide at the right moment even when that
slide never appeared inside the video.

---

## What it does

```mermaid
flowchart TD
    IN["material folder<br/>(video / audio / PDF deck / slide images)"]
    IN --> R["route_inputs.py<br/><i>classifies the folder, prints the plan</i>"]
    R --> T["transcribe_video.py<br/>faster-whisper, local GPU"]
    R --> S{"slide source"}

    S -->|video only| A["extract_slides.py<br/>frames + perceptual dedup"]
    S -->|PDF deck| P["build_slides_from_pdf.py<br/>page render + embedded text"]
    S -->|loose images| I["build_slides_from_images.py"]

    A --> B["quick_ocr.py<br/>Stage B — cheap OCR triage"]
    B --> C["dedup_semantic.py<br/>Stage C — canonical slides"]
    C --> B2["ocr_surya.py<br/>Stage B2 — high-quality OCR"]
    P --> D
    I --> D
    B2 --> D["vlm_signals.py<br/>Stage D — slide semantics (local VLM)"]
    D --> E["ground_slides.py<br/>Stage E — tie slides to spoken words"]
    T --> E
    E --> F["Stage F — synthesis (LLM)<br/>tier pass, then write pass"]
    F --> O["render_embeds.py → finalize_to_vault.py → audit_note.py"]
    F --> W["export_web.py<br/><b>synced HTML viewer</b> — video + transcript + summary on one page"]
```

Stages A–E are plain Python and cost zero LLM tokens. They produce
`slides_grounded.json`: for each canonical slide, its OCR text, its semantic
signals, and the transcript segments spoken while it was on screen. That file is
the input to synthesis, and it is also readable on its own — if you never run
Stage F you still have a transcript, a deduplicated slide set, and the mapping
between them.

## The HTML viewer: video, transcript and summary on one page

The signature output. `export_web.py` builds a **single self-contained HTML
page** per course where the video, the timestamped transcript, and the curated
summary notes are presented **together and kept in sync both ways**
(it also moves each referenced clip into the page's `媒體/影片/` folder — a rename
on the same volume — and rewrites `manifest.json` to match, keeping a `.bak`; pass
`--media-in-place` to leave clips where they are):

- **Video → notes**: as the video plays, the matching note bullet
  auto-highlights and scrolls into view.
- **Notes → video**: every bullet carries a `(Vn MM:SS)` timestamp — click it
  and the video seeks to that moment.
- **Notes and transcript as two tabs** ("更多" can show both at once) —
  the summary layer (curated, workflow-ordered) and the transcript layer
  (verbatim, time-ordered) are separate chapters of the same timeline, so you
  can study top-down and verify bottom-up without leaving the page.
- **Opens on what to do first**: one button starts segment 1, and next time continues
  where you stopped. Each segment ends with a button to the next, the title opens the
  segment list, and a figures-only view is there for revising.
- **Offline and shareable**: one `.html` plus one support folder (browser-ready
  clips, friendly-named slides, markdown copies). No server, no build
  step for the reader — send the folder, they double-click the page.
  `--compress` produces a smaller H.264 set for handing around.
- **Notes are data, not markup**: transcript, slide OCR and synthesis text is
  re-serialised through an HTML allowlist (a transcript that says `<script>`
  shows those characters), the embedded timeline JSON cannot end its `<script>`,
  and a Content-Security-Policy pins the page's one inline script by hash and
  allows no network fetches. Tested against a hostile fixture course in a real
  browser (`tests/test_viewer_hostile.py`).

Real output: the shoulder workshop from the [showcase](#showcase-成果展示) (video by
Dr Ankit Shah / Indian Radiologist, CC BY 4.0):

![Synced view — video with bilingual captions on the left, notes and figures on the right; the highlighted note follows the video](docs/assets/viewer-sync.jpg)

| Course page — one start button, a picture and a one-line hook per segment | Phone — notes full width, the play button under the thumb |
|---|---|
| ![Course page](docs/assets/viewer-home.jpg) | ![Phone view](docs/assets/viewer-phone.jpg) |

- **Captions in your language**: `captions.py` cuts the transcript into sentences; once
  translated they run under the video, and the transcript panel shows both languages.
- **Ready for the web**: `export_web.py --publish` writes a page with notes and figures only.
  The video plays from its original host (YouTube or a public media file), and the page
  prints its author and licence.
- **Keyboard and dark mode**: `/` searches, space plays, `n` / `p` step through the notes.

The viewer UI lives in `scripts/layout2/` (`viewer.css`, `viewer.js`);
`export_web.py` only generates the per-course timeline manifest and the synced
note HTML, so a UI tweak is an asset edit, not a generator change.

## Markdown notes for your vault

The HTML viewer is the reading surface; **plain markdown is the storage
format**, so everything also lands in your note vault:

- `finalize_to_vault.py` ships the finished note plus its cited slide images
  into an Obsidian-style vault (attachment folder and inbox are configurable
  flags — any folder of markdown works).
- The viewer's support folder contains a `markdown/` copy of every transcript
  and summary, wikilink-rewritten so the folder itself **opens directly as an
  Obsidian vault** — same content as the webpage, readable and searchable in
  your normal note workflow.

So you get two durable forms of the same lecture: the synced webpage for
studying, markdown for your knowledge base.

## Make your lectures searchable (optional)

Off by default. If you never want search, skip this section — nothing in the
pipeline changes.

A note written for reading is the wrong shape for a retrieval index (one long
file, frontmatter, callouts, embedded slides). `scripts/export_corpus.py` turns
one course's finished notes into a **lecture corpus folder** — one plain
Markdown file per topic, each starting with an H1 and a `Source:` line — by
rules alone: no model, no API key, same notes in → same bytes out.

```bash
python scripts/export_corpus.py "<vault>/00Inbox/20250301_Example_Shoulder US basics.md" \
    --corpus-root ~/lecture-corpus --course-dir 20250301_example_shoulder-US
```

```
~/lecture-corpus/
├── corpus.json        {"format": "t2n-corpus/1", "kind": "lecture"}
└── 20250301_example_shoulder-US/
    ├── _meta.md       speakers, recordings (c01, c02…), note → entry map, abbreviations
    ├── 01_Biceps_groove_landmark.md
    └── 02_….md
```

```markdown
# Biceps groove landmark

Source: 2025-03-01 Dr. Example《Shoulder ultrasound basics》· 20250301_example_shoulder-US · c01

- Start in short axis over the bicipital groove [c01 03:21]
```

- Each `##` section of `# 總整理` becomes an entry (short ones merged, long ones
  split at `###`); slide notes follow, minus every line 總整理 already has.
  `--summary-only` exports 總整理 alone.
- Timecodes become `[cNN MM:SS]`, `cNN` being a recording listed in `_meta.md`.
  A line without a timecode stays without one — nothing is invented.
- Several notes of one course (day 1, day 2, several speakers) go in one call;
  each keeps its own date and speaker in its `Source:` line.
- Re-running for the same course needs `--replace`. `--dry-run` prints the plan.

To make it the last step of every run, set `rag.corpus_root` in `config.yaml`
(or `LECTURE_CORPUS_ROOT`); without either the script prints "RAG export is off"
and writes nothing.

**Indexing is not part of this repo.** The folder follows the
[`t2n-corpus/1` format](https://github.com/drpwchen/ask-your-library/blob/main/docs/corpus-format.md);
[ask-your-library](https://github.com/drpwchen/ask-your-library) (formerly *vault-search*) indexes it in one command:

```bash
python <ask-your-library>/server/corpus.py check ~/lecture-corpus
python <ask-your-library>/server/corpus.py add   ~/lecture-corpus
```

What a rule-based export cannot do: regroup content into new topics, spell
out abbreviations in the text (they are listed in `_meta.md`), convert
Simplified Chinese ASR leftovers, or add a timecode the note never had.
Speaker and title come from the note's frontmatter and title line; for notes
that lack them, pass `--speaker` / `--title` / `--date`.

## Alignment: capture time is a hypothesis, cross-correlation is evidence

The part worth stealing, if you take nothing else.

When a talk is captured by more than one device — a room recording plus phone
clips plus photos — you need a shared timeline. The obvious approach is to trust
each file's capture timestamp. That approach is wrong often enough to matter:
phone clocks drift, some files only have an mtime, and a recording that was
stopped and restarted lies about its own start.

So this pipeline separates the two:

- **`media_capture_index.py`** reads capture times and emits them as *claims*,
  each with a `reliable` flag. A source whose start came from mtime, or has no
  start at all, is marked unreliable and must not be aligned on.
- **`xcorr_media_offsets.py`** measures the actual offset by cross-correlating
  transcripts of the overlapping audio. That is evidence.
- When claim and measurement disagree by more than 5 seconds, the pipeline sets
  `"conflict": true` and **stops**. It never auto-corrects.

The failure this prevents is a 44-minute misalignment that looks completely
normal in the output, because every downstream stage faithfully processes the
wrong pairing. A pipeline that silently reconciles conflicting evidence produces
confident garbage; one that flags the conflict produces a question.

## Is this a Claude Code skill or a set of scripts?

Both, and the distinction matters for what you get.

The repo is laid out as a [Claude Code](https://claude.com/claude-code) skill:
`SKILL.md` is the agent-facing map, and `reference/` holds the detailed specs the
agent reads on demand. Drop the tree into `~/.claude/skills/lecture-to-notes/`
and an agent can drive the whole thing.

**As plain CLI scripts, Stages 0–E work standalone** and give you the transcript,
the canonical slide set, the OCR text, the VLM signals, and the grounding map.
That is most of the value and all of the local compute.

**Stage F — synthesis — is prompt-driven.** It is a specification (in
`reference/note-spec.md`) for what a competent writer should do with
`slides_grounded.json`, not a script that calls an API. There is no
`synthesize.py` you can run. If you are not using an agent driver, treat
`slides_grounded.json` as the handoff point and write your own Stage F against
whatever model you prefer — the spec tells you what the output has to satisfy,
and `audit_note.py` mechanically checks it. [`docs/stage-f-contract.md`](docs/stage-f-contract.md)
is that contract without any provider in it: inputs, the output files and their
keys, and which script checks what afterwards.

## Requirements

- **Used on Windows 11** with an NVIDIA RTX 3070 Ti (8 GB), and tested there without a card. For Windows, macOS (Apple
  and Intel) and Linux there is also an automated install and practice run; its [latest result](https://github.com/drpwchen/lecture-to-notes/actions/workflows/tests.yml)
  says which of them pass at the moment. macOS and Linux have had no other testing.
- **Python 3.12** (not 3.13+: the OCR package `rapidocr-onnxruntime` does not support it) and **`ffmpeg` / `ffprobe` on PATH** (not optional).
- **An NVIDIA GPU (8 GB+) is the fast path, not a requirement.** On Windows it also needs
  `pip install -r requirements-nvidia.txt` (CUDA maths library, about 600 MB). Without a usable card, transcription runs on
  the processor with a small model and shows its progress; a 60-minute lecture takes roughly 30 to 90 minutes. With a free
  Groq key, `--engine groq` transcribes in the cloud instead, and `--vlm-engine none` skips the slide-vision
  model when you have no ollama. `python scripts/route_inputs.py <folder>` prints the whole command
  list for such a machine ([details](docs/requirements.md)).
- **Optional:** [ollama](https://ollama.com) with `minicpm-v:8b` (Stage D slide semantics), a separate venv with
  [Surya](https://github.com/VikParuchuri/surya) for OCR.
- **`pandoc`** is needed for the HTML viewer and PDF export; the stages before that run without it.
- **Cost:** with the defaults, Stages 0–E run locally and cost nothing beyond electricity. The final note-writing
  step (Stage F) uses an LLM through your own agent or API. Hosted ASR (Groq, Gemini) is opt-in and billed to your key.

Small GPUs, hosted-ASR offload, importing an external transcript and Apple Silicon: see
[docs/requirements.md](docs/requirements.md).

## Updating

When a newer release is on GitHub, `route_inputs.py` and `transcribe_video.py` end with one line saying so. They ask
GitHub for the version number at most once a day and send nothing of yours; `LTN_UPDATE_CHECK=0` turns it off.

To update, tell your AI agent **"update lecture-to-notes"**. It should run `git pull` in this folder, reinstall
`requirements.txt` and `requirements-optional.txt` with the Python in `.venv`, and tell you from
[`CHANGELOG.md`](CHANGELOG.md) what changed.

## Limitations

- Used day to day on Windows 11 only; macOS and Linux have no users yet, only an automated test ([latest result](https://github.com/drpwchen/lecture-to-notes/actions/workflows/tests.yml)).
- Without a GPU the small speech model makes many mistakes on Mandarin (see [First time here](#first-time-here-no-programming-needed)).
- With audio plus a PDF and no video, page times are estimated from the words spoken. A speaker who jumps around, or never
  says what is on the page, makes them wrong; add the video if you have it.
- On an 8 GB card, GPU stages must run one at a time (Whisper and the VLM cannot overlap).
- The transcript is never auto-corrected; suspect tokens are only flagged, so names and numbers still need a human check.
- Hosted ASR (Groq, Gemini) is for non-confidential recordings only: the audio
  [leaves your computer](#what-leaves-your-computer).
- Defaults still show their origin (Mandarin Zoom UI dedup list, Traditional Chinese note headings, medical word lists).
  They are config, not code.

## Repo layout

| Path | What is in it |
|---|---|
| `SKILL.md` | The map: hard rules, the numbered pipeline, edge cases |
| `reference/pipeline.md` | Per-stage flags, thresholds, JSON schemas, timeouts |
| `reference/note-spec.md` | Output note spec, slide tier scoring, synthesis prompt requirements |
| `reference/segmented-mode.md` | Multi-talk workshop folders → per-segment notes + hub |
| `reference/multi-camera.md` | One recording + many clips/photos → one timeline |
| `reference/decisions.md` | Post-mortems, benchmarks, wrong turns, VRAM measurements |
| `scripts/` | The pipeline (see `SKILL.md` for what each stage does) |
| `scripts/batch/` | Generic batch layer: segment splitting, language detection, caching |
| `scripts/layout2/` | Web viewer assets for `export_web.py` |
| `tests/` | Dependency-light tests (`pytest`), incl. a hostile-content viewer fixture |
| `pyproject.toml` | Metadata + test config; dependency lists mirror `requirements*.txt` |
| `ocr_bench/` | OCR engine A/B/C harness — bring your own fixtures |
| `data/` | Word/acronym frequency lists used to flag suspect ASR tokens |
| `docs/AUDIT_SUMMARY.md` | What the pre-release audit found, and two things it got wrong |
| `docs/transcript-contract.md` | What `transcript.json` must contain; `import_transcript.py` for an external ASR |
| `docs/stage-f-contract.md` | Stage F (synthesis) inputs, outputs and gates, for any LLM |
| `scripts/export_corpus.py` | Optional: finished notes → a searchable lecture corpus folder (`t2n-corpus/1`) |
| `SECURITY.md` | How to report a vulnerability privately |
| `tools/sync_from_skill.py` | Maintenance: re-export from the upstream skill tree |

## Design notes

The invariants to know before changing anything (transcript never auto-corrected, VLM does no OCR, optional dependencies degrade loudly, provenance on every artifact, no data-derived paths) are in [docs/design-notes.md](docs/design-notes.md).

## Provenance and defaults

This was extracted from a personal note-taking pipeline built for physical
medicine and rehabilitation lectures, and some defaults still show it: the
example config's dedup token list targets Mandarin-language Zoom UI chrome,
the note templates use Traditional Chinese section headings, and the shipped
word lists lean medical. All of it is config, not code — see
`config.example.yaml` and `reference/note-spec.md`.

The two files in `data/` are frequency lists of ordinary dictionary words and
acronyms compiled from a local reference corpus, used only to decide whether an
ASR token looks like a real word. Regenerate them from your own corpus with
`scripts/build_real_words.py` if you want lists tuned to your domain.

## 🌱 Start here if you're new to AI agents

This pipeline is one piece of my personal AI workflow. If you want to learn how
to use AI agents like Claude Code from zero (no programming background needed),
I wrote a beginner series (in Traditional Chinese):

1. [從零開始：安裝、看懂 GitHub、跑起你的第一個工具](https://drpwchen.com/posts/getting-started/)
2. [怎麼跟 AI agent 講話：心法、元技能與規則檔](https://drpwchen.com/posts/talking-to-agents/)
3. [自動化流程不是設計出來的，是長出來的](https://drpwchen.com/posts/growing-your-workflow/)

The story behind this particular tool →
[演講影片變成筆記：本機 GPU 轉錄 + 投影片對位](https://drpwchen.com/posts/lecture-to-notes/)

Full map of my tools and posts → [drpwchen.com/map](https://drpwchen.com/map/)

## License

MIT — see [LICENSE](LICENSE).

## Support 支持

覺得這個工具有幫助嗎？歡迎[請我喝飲料](https://drpwchen.com/support/) 🧋
If this tool helped you, you can [buy me a drink](https://drpwchen.com/en/support/).
