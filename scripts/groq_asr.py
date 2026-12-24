"""Groq Whisper transcription helper.

Self-contained: hand it a media file and a key and it transcribes. The one setting
it reads from the pipeline's config is the local-only switch (privacy.local_only /
LECTURE_LOCAL_ONLY), which makes it refuse before anything is uploaded.

Why this exists
---------------
Offload audio transcription to Groq's hosted `whisper-large-v3-turbo` to free the
local GPU (GPU contention is the real pain point). Output format is byte-for-byte
compatible with the local faster-whisper path: a list of ``{start, end, text}`` dicts.

Hard limits & caveats
---------------------
- **Groq has NO anti-collapse knobs** (no ``condition_on_previous_text``, no VAD params).
  Hosted API accepts only language / prompt / temperature / response_format. So on
  code-switched (CN<->EN) audio it can token-collapse more than the locally-tuned
  bilingual mode. Callers MUST run collapse detection on the result. A suspected
  collapse is FLAGGED and the result kept (transcribe_video.py writes
  transcript.collapses.json); it is never a reason to throw the whole upload away
  and redo it locally.
- **25 MB per-request cap** (free tier). We compress to 16 kHz mono 64 kbps mp3 first
  (~29 MB/hour), then time-split into ~20-min chunks only if still over the cap
  (recordings over ~50 min). Each finished chunk is saved to ``transcript.groq_parts.json``
  next to the output, so a re-run after a failure sends only the missing chunks; the
  file is removed once the whole transcript is back. A 429 waits as long as the server
  asks (up to 15 min per wait), then retries that chunk.
- **PHI red line**: Groq's DPA is opaque, no HIPAA BAA. Caller is responsible for the
  PHI gate — this module just transcribes whatever it's handed.

Key handling
------------
``GROQ_API_KEY`` is read from the process environment and nowhere else. When it
is unset, :func:`transcribe_groq` raises an actionable RuntimeError telling you
where to get a key. The value is used internally and NEVER printed or echoed.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3-turbo"
SIZE_CAP_BYTES = 24 * 1024 * 1024  # stay under Groq's 25 MB with headroom
CHUNK_SECONDS = 20 * 60            # 20 min @ 64 kbps mono = 9.6 MB
from _common import say  # noqa: E402

PARTS_NAME = "transcript.groq_parts.json"   # finished chunks of an unfinished upload
MAX_429_RETRIES = 5
MAX_WAIT_S = 15 * 60               # a longer Retry-After stops the run instead of hanging it


class GroqKeyMissing(RuntimeError):
    """No usable GROQ_API_KEY. Never worth a local fallback: the user asked for
    the cloud engine and has not set it up, so say so and stop."""


KEY_MISSING_MESSAGE = say(
    "錯誤：用 Groq 轉錄需要金鑰，現在沒有設定。\n"
    "  1. 到 https://console.groq.com/keys 免費申請（gsk_ 開頭）。\n"
    "  2. 在這個視窗設定，再跑一次同樣的指令：\n"
    "       Windows：$env:GROQ_API_KEY = 'gsk_...'\n"
    "       Mac：    export GROQ_API_KEY=gsk_...\n"
    "  不想上傳錄音：拿掉 --engine groq，改加 --device cpu --model small，就在這台電腦轉錄。\n"
    "  目前什麼都還沒有上傳。",
    "ERROR: --engine groq needs a Groq API key and none is set.\n"
    "  1. Get a free key at https://console.groq.com/keys (it starts with gsk_).\n"
    "  2. Set it for this terminal, then run the same command again:\n"
    "       PowerShell:  $env:GROQ_API_KEY = 'gsk_...'\n"
    "       macOS/Linux: export GROQ_API_KEY=gsk_...\n"
    "Nothing was uploaded and nothing was transcribed locally. (To transcribe on "
    "this computer instead, drop --engine groq; on a machine without an NVIDIA "
    "card add --device cpu --model small.)"
)


def has_groq_key() -> bool:
    """True when ``get_groq_key()`` yields something that looks like a Groq key."""
    return get_groq_key().startswith("gsk_")


def get_groq_key() -> str:
    """Resolve the Groq API key from the ``GROQ_API_KEY`` environment variable.

    Returns '' when the variable is unset or blank; transcribe_groq turns that
    into an actionable RuntimeError.
    """
    return (os.environ.get("GROQ_API_KEY") or "").strip()


def _lang_for_groq(language: str | None) -> str | None:
    """Map the local pipeline's --lang vocabulary to a Groq ISO code (or None=auto)."""
    if language in (None, "auto"):
        return None
    if language == "bilingual":
        # TW conferences are predominantly Mandarin with inline English terms.
        # Whisper's zh model handles that better than the reverse.
        return "zh"
    return language  # zh / en / ja / ...


def _compress(media_path: str, out_path: str) -> None:
    """ffmpeg -> 16 kHz mono 64 kbps mp3 (Whisper only needs 16 kHz)."""
    cmd = [
        "ffmpeg", "-y", "-i", media_path,
        "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k",
        out_path,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True,
                       encoding="utf-8", errors="replace")
    except subprocess.CalledProcessError:
        # Windows CJK-path corner case: retry without text-mode decoding of stderr.
        subprocess.run(cmd, check=True, capture_output=True)


def _split(audio_path: str, out_dir: str) -> list[tuple[str, float]]:
    """Time-split into CHUNK_SECONDS pieces. Returns [(chunk_path, offset_seconds)]."""
    for f in os.listdir(out_dir):   # leftovers of a killed run would be sent as extra audio
        if f.startswith("groq_chunk_") and f.endswith(".mp3"):
            os.remove(os.path.join(out_dir, f))
    pattern = os.path.join(out_dir, "groq_chunk_%03d.mp3")
    subprocess.run([
        "ffmpeg", "-y", "-i", audio_path,
        "-f", "segment", "-segment_time", str(CHUNK_SECONDS),
        "-c", "copy", pattern,
    ], check=True, capture_output=True)
    chunks = sorted(f for f in os.listdir(out_dir)
                    if f.startswith("groq_chunk_") and f.endswith(".mp3"))
    return [(os.path.join(out_dir, f), i * CHUNK_SECONDS)
            for i, f in enumerate(chunks)]


def _post_chunk(chunk_path: str, key: str, language: str | None,
                prompt: str | None) -> list[dict]:
    """Send one chunk to Groq; return its segments (timestamps relative to chunk)."""
    import requests

    data = {
        "model": GROQ_MODEL,
        "response_format": "verbose_json",
        "temperature": "0",
    }
    if language:
        data["language"] = language
    if prompt:
        data["prompt"] = prompt[:1000]  # Groq prompt is a short biasing hint

    with open(chunk_path, "rb") as fh:
        resp = requests.post(
            GROQ_ENDPOINT,
            headers={"Authorization": f"Bearer {key}"},
            data=data,
            files={"file": (os.path.basename(chunk_path), fh,
                            "application/octet-stream")},
            timeout=600,
        )
    resp.raise_for_status()
    body = resp.json()
    segs = body.get("segments") or []
    out = []
    for s in segs:
        out.append({
            "start": round(float(s.get("start", 0.0)), 2),
            "end": round(float(s.get("end", 0.0)), 2),
            "text": s.get("text", ""),
        })
    # Fallback: no segment array (some response shapes) -> single text blob.
    if not out and body.get("text"):
        out.append({"start": 0.0, "end": 0.0, "text": body["text"]})
    return out


def _local_only() -> bool:
    """Env LECTURE_LOCAL_ONLY or config privacy.local_only; env alone without _common."""
    try:
        from _common import local_only
    except ImportError:
        v = (os.environ.get("LECTURE_LOCAL_ONLY") or "").strip().lower()
        return v not in ("", "0", "false", "no", "off")
    return local_only()


def _retry_after_seconds(resp, attempt: int) -> float:
    """Seconds the server asked for (Retry-After, plus 1); 30 s, 60 s, ... if it did not say."""
    raw = ((getattr(resp, "headers", None) or {}).get("retry-after") or "").strip()
    try:
        return max(0.0, float(raw)) + 1
    except ValueError:
        return 30.0 * (attempt + 1)


def _send_chunk(part_path: str, key: str, language: str | None,
                prompt: str | None) -> list[dict]:
    """_post_chunk, waiting out rate limits. Every other error goes straight up."""
    for attempt in range(MAX_429_RETRIES + 1):
        try:
            return _post_chunk(part_path, key, language, prompt)
        except Exception as e:  # noqa: BLE001 — re-raised unless it is a 429 worth waiting for
            resp = getattr(e, "response", None)
            if getattr(resp, "status_code", None) != 429 or attempt == MAX_429_RETRIES:
                raise
            wait = _retry_after_seconds(resp, attempt)
            if wait > MAX_WAIT_S:
                print(f"[groq] rate limit: the server asks to wait {wait / 60:.0f} min — "
                      "stopping instead; run the same command again after that",
                      file=sys.stderr)
                raise
            print(f"[groq] rate limit (429): waiting {wait:.0f} s, as the server asks",
                  file=sys.stderr)
            time.sleep(wait)
    raise AssertionError("unreachable")


def _part_key(part_path: str, language: str | None, prompt: str | None) -> str:
    """Identity of one finished chunk: the audio bytes plus everything sent with them, so
    another recording, language or prompt never picks up a saved chunk."""
    h = hashlib.sha256(json.dumps([GROQ_MODEL, language, prompt]).encode("utf-8"))
    with open(part_path, "rb") as fh:
        h.update(fh.read())
    return h.hexdigest()


def _load_parts(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_parts(path: str, parts: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(parts, fh, ensure_ascii=False)
    os.replace(tmp, path)


def transcribe_groq(media_path: str, language: str | None = "zh",
                    prompt: str | None = None,
                    work_dir: str | None = None) -> list[dict]:
    """Transcribe via Groq. Returns [{start, end, text}, ...].

    Raises GroqKeyMissing (a RuntimeError) if the key is missing/invalid; lets requests exceptions
    (network/429/5xx) propagate; transcribe_video.py stops on them unless the user passed
    --groq-fallback local.
    Also raises RuntimeError, before anything is uploaded, while local-only
    mode is on (env ``LECTURE_LOCAL_ONLY`` / config ``privacy.local_only``).
    A failure part-way keeps the finished chunks in ``work_dir`` (PARTS_NAME);
    calling again with the same arguments sends only the rest.
    """
    if _local_only():
        raise RuntimeError("local-only mode is on (LECTURE_LOCAL_ONLY / config privacy.local_only) "
                           "— refusing to upload audio to Groq")
    key = get_groq_key()
    if not key.startswith("gsk_"):
        raise GroqKeyMissing(KEY_MISSING_MESSAGE)

    work_dir = work_dir or os.path.dirname(os.path.abspath(media_path))
    os.makedirs(work_dir, exist_ok=True)
    compressed = os.path.join(work_dir, "groq_audio.mp3")
    glang = _lang_for_groq(language)

    print(f"[groq] compressing -> 16k mono 64k mp3", file=sys.stderr)
    _compress(media_path, compressed)
    size = os.path.getsize(compressed)
    print(f"[groq] compressed size: {size/1024/1024:.1f} MB", file=sys.stderr)

    results: list[dict] = []
    chunk_files: list[str] = []
    try:
        if size <= SIZE_CAP_BYTES:
            parts = [(compressed, 0.0)]
        else:
            print(f"[groq] over {SIZE_CAP_BYTES/1024/1024:.0f}MB -> splitting into "
                  f"{CHUNK_SECONDS//60}-min chunks", file=sys.stderr)
            parts = _split(compressed, work_dir)
            chunk_files = [p for p, _ in parts]

        parts_path = os.path.join(work_dir, PARTS_NAME)
        saved = _load_parts(parts_path)
        for idx, (part_path, offset) in enumerate(parts):
            pkey = _part_key(part_path, glang, prompt)
            segs = saved.get(pkey)
            if segs is not None:
                print(f"[groq] chunk {idx+1}/{len(parts)} already transcribed — not sent again",
                      file=sys.stderr)
            else:
                print(f"[groq] chunk {idx+1}/{len(parts)} (offset {offset/60:.0f}m) -> {GROQ_MODEL}",
                      file=sys.stderr)
                try:
                    segs = _send_chunk(part_path, key, glang, prompt)
                except Exception:
                    if idx:
                        print(f"[groq] stopped: {idx} of {len(parts)} chunks are done and saved in "
                              f"{parts_path}. Run the same command again to send only the rest.",
                              file=sys.stderr)
                    raise
                if len(parts) > 1:
                    saved[pkey] = segs
                    _save_parts(parts_path, saved)
            for s in segs:
                results.append({
                    "start": round(s["start"] + offset, 2),
                    "end": round(s["end"] + offset, 2),
                    "text": s["text"],
                })
    finally:
        # Regenerable scratch audio this function created in work_dir.
        for f in [compressed, *chunk_files]:
            try:
                os.remove(f)
            except OSError:
                pass
    try:
        os.remove(parts_path)   # complete: the caller now holds every segment
    except OSError:
        pass

    print(f"[groq] done: {len(results)} segments", file=sys.stderr)
    return results


def write_outputs(results: list[dict], json_path: str, txt_path: str,
                  timestamped_txt: bool = False) -> None:
    """Write transcript.json + transcript.txt in the local-pipeline format."""
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    with open(txt_path, "w", encoding="utf-8") as f:
        for r in results:
            if timestamped_txt:
                mins, secs = divmod(int(r["start"]), 60)
                f.write(f"[{mins:02d}:{secs:02d}] {r['text']}\n")
            else:
                f.write(r["text"] + "\n")


def main() -> int:
    # Minimal CLI for ad-hoc testing: python groq_asr.py <audio> [lang]
    import argparse
    ap = argparse.ArgumentParser(description="Groq Whisper transcription (standalone)")
    ap.add_argument("media")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--prompt", default=None)
    args = ap.parse_args()
    try:
        res = transcribe_groq(args.media, language=args.lang, prompt=args.prompt)
    except RuntimeError as e:   # local-only mode, or no key
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    base = os.path.splitext(os.path.abspath(args.media))[0]
    write_outputs(res, base + "_transcript.json", base + "_transcript.txt")
    print(f"Saved: {base}_transcript.txt ({len(res)} segments)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
