# Requirements in full

Long version of the README's Requirements section: GPU and CPU paths, hosted-ASR offload, and Apple Silicon notes.

Honest version:

- **Used on Windows 11** with an NVIDIA RTX 3070 Ti (8 GB), and tested there without a
  card. For Windows, macOS (Apple and Intel) and Linux there is also an automated install
  and practice run; its [latest result](https://github.com/drpwchen/lecture-to-notes/actions/workflows/tests.yml)
  says which of them pass at the moment. macOS and Linux have had no other testing.
- **Python 3.12** — not 3.13 or later: `rapidocr-onnxruntime` 1.4.4 declares `<3.13`.
- **An NVIDIA GPU (8 GB+) is the fast path, not a requirement.** On Windows it also needs
  `pip install -r requirements-nvidia.txt` (CUDA maths library, about 600 MB); without it the
  processor is used and the script says so. Without a card:
  - **CPU fallback is built in** — transcription drops to int8 on CPU
    automatically and prints its progress (with the small model a 60-minute
    lecture takes roughly 30 to 90 minutes). The OCR triage stage is CPU-friendly already.
  - **A small GPU (2–4 GB) counts as no GPU.** `large-v3`-class models need
    ~4.5 GB; the pre-flight reports `GPU_TOO_SMALL` and lets the CPU path run.
    Make it bearable with a smaller model —
    `transcribe_video.py ... --device cpu --model small` (or `medium`) — or
    offload with `--engine groq` below. Skip Stage D (`minicpm-v:8b`) and
    Surya OCR on such a machine; RapidOCR is CPU-only anyway.
  - **Offload transcription to a hosted Whisper** — `scripts/groq_asr.py`
    sends compressed audio to Groq's `whisper-large-v3-turbo` (free tier
    works; the 25 MB request cap is handled by chunking) and returns the same
    segment format as the local path. Read its docstring first: hosted Whisper
    has no anti-collapse knobs for heavily code-switched audio, and anything
    you send leaves your machine — don't route confidential recordings there.
    How `--engine groq` behaves, so nothing happens behind your back:
    - **No `GROQ_API_KEY` → it stops** (exit 2) before uploading or decoding
      anything, and says where to get a key. It never transcribes locally instead.
    - **A Groq failure** (network, rate limit, bad request) stops too, with the
      reason. `--groq-fallback local` opts in to falling back to faster-whisper on
      this machine — slow without a GPU.
    - **The result is saved first, then checked.** If the repeat detector suspects
      a collapse, the transcript is kept as returned and the suspect time ranges
      are written to `transcript.collapses.json` (and printed) for you to check by
      ear; nothing is thrown away or re-run locally.
  - **A machine with no NVIDIA card and no ollama** (a student laptop) is a supported
    setup, not a failure mode. `route_inputs.py` plans for it by itself; a free Groq key
    makes transcription faster and better (Mandarin above all) but is optional:

    ```bash
    pip install -r requirements.txt        # av is capped below 19 on purpose
    export GROQ_API_KEY=gsk_...            # PowerShell: $env:GROQ_API_KEY = 'gsk_...'
    python scripts/route_inputs.py my_lecture --asr groq    # folder with talk.m4a and deck.pdf
    ```

    The key alone uploads nothing; `--asr groq` is what agrees to it. Leave the flag (and the
    key) out to transcribe on the processor.

    That prints every command in order, down to the HTML viewer (which needs `pandoc`);
    it runs nothing itself. You fill in the language, and an LLM writes the segment plan
    and the notes.

    `--vlm-engine none` runs no slide-vision model: every slide is recorded as
    not analysed (`skip_reason: vlm_not_run`) and the notes use each slide's OCR
    or PDF text, so diagrams and charts contribute no description. `route_inputs.py`
    puts it in the plan where there is no card or no ollama; Stage D itself never
    chooses it, and stops with the options instead. If the recording covers only part of
    the deck, build the slides with `build_slides_from_pdf.py <out_dir> --audio FILE
    --slides-covered 1-6` so the other pages are not given invented timestamps.
  - **Offload transcription to Gemini** — `scripts/asr_gemini_primary.py`
    makes Gemini the transcript and keeps a local breeze25 pass as the clock
    and as a second source to check names and numbers against (Gemini is an
    LLM: it swaps names and occasionally contradicts a slide). On 15 course
    clips Gemini hit 97–100 % of reference terms vs 64–85 % for the best local
    model per category; on far-field hall audio 82 % vs 54–60 %. Those figures
    were measured with Gemini 3.8 Flash. Two routes, set by
    `gemini_asr.py --via`:
    - `api` (default) — REST API with `GEMINI_API_KEY`; usage is billed to
      that key.
    - `agy` — the Antigravity CLI in headless mode (Windows + WSL Ubuntu only),
      on the quota of the Google account it is signed into. `agy` no longer offers
      3.8 Flash; this route now uses Gemini Neon (Medium), whose accuracy has not
      been measured. **Read the terms-of-service note in
      `gemini_asr.py` first.** As relayed on the Google AI Developers Forum
      (2026-10-16), Google's FAQ says headless `agy` inside third-party coding
      agents is not supported on consumer plans (including Pro), even when
      the official binary is called as a local subprocess, and can lead to
      account suspension; direct scripts and CI are described as allowed.
      Whether a script that an AI agent launches counts as "direct" is not
      settled. Check the current FAQ; if in doubt, use `api`.
    Audio leaves your machine on both routes — non-confidential recordings
    only. `LECTURE_LOCAL_ONLY=1` (or `privacy.local_only: true` in
    `config.yaml`) makes the Groq and Gemini routes exit before anything is
    uploaded; no stage ever falls back from local to cloud on its own.
  - **Bring a transcript from elsewhere** — MLX Whisper, a hosted STT service,
    creator captions, a human transcript: `scripts/import_transcript.py`
    converts SRT, WebVTT or whisper-style JSON into the pipeline's
    `transcript.json` ([contract](docs/transcript-contract.md)) and Stage 0 is
    skipped.
  - **Apple Silicon** should work in CPU mode (faster-whisper on CPU, ollama
    is native on macOS), or with MLX Whisper's output imported as above —
    plausible but untested; there is no Apple Silicon resource profile in the
    GPU pre-flight yet. Reports welcome.
- **`ffmpeg` and `ffprobe` on PATH** — not optional.
- Optional: [ollama](https://ollama.com) with `minicpm-v:8b` for Stage D slide
  semantics; a separate venv with [Surya](https://github.com/VikParuchuri/surya)
  for high-quality OCR.
- `pandoc` — required for the HTML viewer and the PDF export, not before.

On an 8 GB card, GPU stages must be serialized — Whisper and the VLM cannot run
concurrently, and frame extraction must not run during transcription. Run
transcription with its bare defaults (`--lang` only): an n=15 sweep found
`--beam-size 10` lost recall at 1.7× the time. Larger beams/batches are for the
anti-collapse retry only, and `--beam-size 15` with sequential mode crashes.
