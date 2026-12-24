# Security policy

## Reporting a vulnerability

Please report security issues **privately** through GitHub:
**Security → Report a vulnerability** on this repository
(Private Vulnerability Reporting). Do not open a public issue for them.

Useful in a report: the version or commit, the input that triggers it (a
minimal transcript, note, manifest or file name is ideal), and what happens.

Public discussion of a fix happens after it ships; the changelog entry says what
was fixed without reproducing the exploit.

## Scope notes

- The synced HTML viewer (`export_web.py` + `scripts/layout2/`) treats all note,
  transcript and OCR text as untrusted — see the 0.8.0 entry in `CHANGELOG.md`.
  A way to get script execution or a network request out of an exported page is
  in scope.
- By default Stages 0–E run locally on files you give it. Audio leaves the machine only
  through the opt-in hosted routes: `--engine groq` / `groq_asr.py` (Groq) and
  `gemini_asr.py` / `asr_gemini_primary.py` (Google). The Groq route also sends the
  `--initial-prompt` / `--initial-prompt-file` text if you give one. Slide images go to the ollama
  server at `OLLAMA_URL` (default `127.0.0.1`), so they leave only if you point it at
  another host or pick one of ollama's hosted `-cloud` models, and add `--allow-remote-ollama`.
  A key or address that is merely set on the computer must not cause an upload. `LECTURE_LOCAL_ONLY=1`
  (or `privacy.local_only: true`) must stop all of these before anything is sent; a way
  around it through normal use is in scope.
- Stage F synthesis is done by whichever LLM your agent uses. That model sees the
  transcript, the slide text and any slide image it opens; the switch above does not
  cover it.
