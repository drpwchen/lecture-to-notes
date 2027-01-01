# Sync ledger

## The standing rule

**The upstream skill tree is the source of truth. This repo is a published
projection of it.**

- To change shipped code or `reference/` docs: **edit upstream, then re-run the
  sync**, review the diff, and commit.
- Editing a synced file directly in this repo is a bug — the next sync silently
  reverts it. `python tools/sync_from_skill.py --check` exits 1 when that has
  happened.
- Repo-only files may be edited here freely: `README.md`, `LICENSE`,
  `CHANGELOG.md`, `SYNC-LEDGER.md`, `.gitignore`, `requirements*.txt`, `docs/`,
  `tools/` (including `tools/templates/`), `tests/`, `pyproject.toml`,
  `.github/`, `examples/`, `scripts/_update_check.py` (in `NEVER`; its two entry-script
  hooks are sync transforms).

## Source

| | |
|---|---|
| Source tree | the private `lecture-to-notes` Claude Code skill directory (default `~/.claude/skills/lecture-to-notes/`) |
| Sync tool | `tools/sync_from_skill.py` (manifest-driven, one-way, rerunnable) |
| Direction | source → repo, never the reverse. The tool never writes to the source. |

```bash
python tools/sync_from_skill.py            # sync
python tools/sync_from_skill.py --check    # dry run; exit 1 if out of date
```

The manifest is an explicit **include list**, not "copy everything minus
excludes". A new file upstream is not published until someone adds it to
`FILES`/`GLOBS` in the sync tool. That is the point: an exclude-list export
publishes the next private file somebody drops into the tree.

## Not published

| Path | Why |
|---|---|
| `config.yaml` | author name + machine-specific absolute paths |
| `ocr_bench/fixtures/`, `fixtures_manifest.json` | real lecture slides — third-party content, not ours to distribute |
| `ocr_bench/results/`, `ocr_bench/report.md` | benchmark numbers from one machine; also embed fixture text |
| `scripts/.gitignore` | merged into the root `.gitignore` instead |
| `publish-denylist.txt` | name patterns for the leak scan — publishing them would publish the names |
| `reference/decisions-private.md` | run-by-run evidence behind `decisions.md#far-field-hall` / `#gemini-primary`: recording names and local paths. The public `decisions.md` carries the neutral summary. |
| `scripts/test_vlm_engine.py`, `scripts/test_local_only.py` | they test the hosted Stage D engine the public edition does not have; the public counterparts are `tests/test_vlm_none_engine.py` and `tests/test_local_only.py` |
| `__pycache__/`, `*.pyc` | build artifacts |

## Transforms applied at export

Each transform asserts its anchor matched. If an upstream edit moves an anchor,
the sync **aborts** rather than silently shipping the untransformed text — the
private version must never reach this repo by accident.

| File | Transform | Why |
|---|---|---|
| `scripts/groq_asr.py` | Local encrypted secret-store fallback removed; `GROQ_API_KEY` read from the environment only. The actionable `RuntimeError` is kept. Module header reworded. | The fallback shells out to a helper that exists on exactly one machine. Env-only is the portable contract. |
| `scripts/gemini_asr.py` | `api_key()` reads `GEMINI_API_KEY` from the environment only (upstream falls back to a machine-local secret store). Everything else, including the `agy` route and its terms-of-service note, ships unchanged; the transform aborts if that note is missing upstream. | Same portability contract as `groq_asr.py`. |
| `data/real_words.txt`, `data/real_acronyms.txt` | Entries matching the private denylist are dropped. | The lists are built from a local corpus; a page watermark once became a "word". |
| `scripts/vlm_signals.py`, `scripts/route_inputs.py`, `scripts/_common.py`, `scripts/batch/vlm_cache.py`, `SKILL.md`, `config.example.yaml`, `reference/pipeline.md`, `reference/decisions.md` | The hosted slide-vision engine is removed; Stage D has `local` (default) and `none`. The edits are in `tools/public_edits.py`; after them, any remaining trace of the engine aborts the sync. | It needs a helper that is not shipped, so it could never run here, and the documents said slide images leave the computer while the README said they do not. |
| `SKILL.md`, `config.example.yaml` | Step 16 (retrieval handoff) removed. | A procedure for one machine; the public equivalent is "Last step — Searchable corpus". |
| `scripts/_common.py`, `scripts/_paths.py`, `scripts/export_web.py` | Machine-local path mentions and one real clip name replaced. | Same reason as the leak scan. |
| *(every file)* | Leak scan after transforms: absolute user paths, WSL/NAS paths, `_platform`, `.claude/hooks`, `secret("…")`, plus the denylist (`publish-denylist.txt` in the skill dir, itself never published). A hit aborts the sync with nothing written. The shapes are in `tools/leak_patterns.py`; since 0.13.0 they also cover private key-entry names, ticket numbers, undecided-status notes and "year + meeting name". `tools/scan_release.py` applies the same list to the files a sync never touches (CHANGELOG, READMEs, tests) and to commit messages. ==Run it on the branch before every push.== | Byte-identical copies are only as clean as upstream; this is the backstop. |
| `data/.gitignore` | Replaced. Upstream ignores the generated wordlists; this repo **tracks** them. | Deliberate call: they are dictionary-word frequency lists compiled from a local reference corpus, and `flag_asr_suspects.py` is unusable without them. |
| `ocr_bench/README.md` | Fully replaced by `tools/templates/ocr_bench_README.md`. | The upstream README documents the private fixture set and machine-specific venv paths. The replacement documents the fixture format so users can bring their own. |

Everything else is copied **byte-identical**. That is a deliberate constraint:
the smaller the delta between the private tree and the public one, the less
likely a fix lands in only one of them.

## Judgment calls worth revisiting

- `ocr_bench/adapters/*.py` (RapidOCR + PaddleOCR-VL) are published even though
  the harness spec listed only `schema.py` / `run_bench.py` / `report.py`. They
  contain no identifying content, and without them the harness cannot run any
  engine.
- `run_bench.py` reads `fixtures_manifest.json`, which is not shipped. With no
  fixtures and no manifest it exits with a `FileNotFoundError`. This is
  documented in `ocr_bench/README.md` rather than patched, to keep the file
  byte-identical with upstream.

## History

| Date | Event |
|---|---|
| 2026-08-02 | Initial export. 56 manifest entries; 6 transforms + 1 override. |
| 2026-08-05 | v0.6.0 real-timeline pass. 60 entries: 3 created (`_mdpm.py`, `batch/course_timeline.py`, `batch/audit_segmentation.py`), 7 updated. ==De-identification was done UPSTREAM this time==: the new docs and code comments originally named a real conference and four real speakers, and were rewritten in the skill itself to `Conference-Y` / `<speaker>` before syncing, so no new transform was needed. That is the direction this ledger recommends above — keep doing it that way. |
| 2026-09-01 | v0.7.1 small-GPU handling. 60 entries, 9 updated. Trigger: a user with a 2 GB card read `gpu_check` "blocked" as a broken machine. Edited upstream (`gpu_check.py`, `transcribe_video.py`, `retranscribe_segment.py`, `SKILL.md`, `reference/pipeline.md`) then synced; the sync also carried the 2026-08-10 `gpu_lease_ctx` refactor (no-op off this machine) and the 2026-08-25 `build_L1.py` deck-text change, both logged in the CHANGELOG. Name sweep of the full diff: clean. |
| 2026-10-13 | v0.8.0 viewer hardening (issue #1). ==Edited in this repo first, against the standing rule==, because the work was scoped to the public repo: `scripts/export_web.py`, `scripts/layout2/viewer.js`, the new `scripts/_html_safety.py`, and `scripts/route_inputs.py` (structured plan). Same situation for the 2026-10-07 `scripts/vlm_signals.py` change (ollama `localhost` → `127.0.0.1`), also made here only; the port patch covers it. The same change is prepared as a patch against the upstream skill; ==apply it upstream before the next sync==, or the sync silently reverts the hardening (`_html_safety.py` would survive — the glob never deletes — but `export_web.py`/`viewer.js` would not). Upstream had also drifted ahead on 11 synced files before this change; those are not part of 0.8.0. |
| 2026-11-02 | v0.9.0 Gemini transcription. 65 entries: 4 created (`gemini_asr.py`, `asr_gemini_primary.py`, `ts_anchor.py`, `test_ct2_teardown.py`), the rest updated. Private evidence split upstream into `reference/decisions-private.md` (NEVER); new `gemini_asr` transform (env-only key); the 0.8.0 port patch was applied upstream first. New: leak scan on every payload + private `publish-denylist.txt`; it caught a watermark token in `data/real_words.txt` shipped since 0.1.0 (now filtered). Reviewed by three independent model reviews before release. |
| 2026-08-07 | v0.7.0 timecode parser. 60 entries, 2 updated (`export_web.py`, `batch/split_L1_by_segment.py`). De-identification upstream again, and this time the sweep also caught a **pre-existing** leak that predates this change: a real speaker name sitting in `split_L1_by_segment.py`'s module docstring since 2026-07-24, already public. ==Grep the whole repo for real names on every sync, not just the files you touched== — the per-change check would never have found it. |
| 2026-11-13 | v0.11.0 (unreleased; v0.10.0 was already published 2026-11-03) gains the optional corpus export. ==Edited in this repo first, against the standing rule==, same situation as 0.8.0: new `scripts/export_corpus.py` (the `scripts/*.py` glob never deletes, so it survives a sync, but upstream has no copy yet), plus the "Last step — Searchable corpus" section in `SKILL.md`, the `rag.corpus_root` block in `config.example.yaml`, and the file-tree line in `SKILL.md`. Those two files were already out of date with upstream before this change (`--check` listed both). ==Port all three to the upstream skill before the next sync==, or the sync reverts that section and the config block. (Unnumbered on purpose: upstream already has its own private `Step 16 — Retrieval-corpus handoff`.) ==Ported upstream the same day== (see the next row). Repo-only additions: `tests/test_export_corpus.py`, `tests/fixtures/corpus_export/` (synthetic, no lecture content), README sections. Leak scan + private denylist run by hand over every new/changed file: clean. |
| 2026-11-13 | Corpus export ported upstream (no sync run): `scripts/export_corpus.py` copied byte-identical, the "Last step — Searchable corpus" section inserted after the private Step 16, the file-tree line and the `rag:` block added to `config.example.yaml`. Private `config.yaml` has no `rag` key, so the export stays off there. `--check` before: 67 entries, 2 differ (SKILL.md, config.example.yaml); after: 68 entries, the same 2 differ, and the remaining diff is exactly the pre-existing private drift — `Step 16 — Retrieval-corpus handoff` in `SKILL.md` and `paths.retrieval_handoff` in `config.example.yaml` — not resolved here (it describes a machine-local procedure; publishing it is a separate decision). |
| 2026-11-14 | v0.11.0: `scripts/export_corpus.py` renamed vault-search → ask-your-library in its help text and printed next-step lines (format URL + `<ask-your-library>/server/corpus.py`). Same edit applied upstream byte-identical (copied); `--check` after: 68 entries, 66 unchanged, only the pre-existing SKILL.md / config.example.yaml private drift differs. |
| 2026-11-14 | v0.11.0: `export_corpus.py` file-name slugs (separators → `_`, cut at a word boundary). Copied upstream byte-identical; `--check` after: 68 entries, 66 unchanged, only the pre-existing SKILL.md / config.example.yaml private drift differs. |
| 2026-11-14 | v0.11.0 (unreleased): vault-search renamed ask-your-library in the docs. One synced line changed — `SKILL.md` "Last step — Searchable corpus" (`vault-search's job` → `ask-your-library's job`) — ==edited upstream and here identically== (no sync run), so `--check` still lists only the pre-existing 2 differing files (SKILL.md, config.example.yaml; private Step 16 / `retrieval_handoff` drift). The `vault-search` row in SKILL.md's private-tools table is the author's MCP server name and was left as is. Repo-only: README.md, README.zh-TW.md, CHANGELOG.md. No new names or paths introduced. |
| 2026-11-14 | v0.11.1 (docs only): `__version__` in `scripts/_log.py` bumped to 0.11.1 here, as every release does. ==Apply the same one-line bump upstream before the next sync==, or the sync reverts it. README, `docs/requirements.md`, `docs/design-notes.md` are repo-only. |
| 2026-12-22 | v0.13.0 (0.12.0 was never released). Full sync: 72 entries, 45 unchanged, 23 updated, 4 created (`render_pdf.py`, `test_groq_resume.py`, `test_no_audio_slides.py`, `test_no_gpu_route.py`); `--check` afterwards: 72 unchanged. The phone layout was made in this repo first and is upstream too, byte-identical. New: `tools/public_edits.py`, `tools/leak_patterns.py`, `tools/scan_release.py`. |
| 2026-12-24 | v0.14.0. ==Edited in this repo first, against the standing rule==, because the work was scoped to the public repo: `scripts/export_web.py`, `scripts/_html_safety.py`, `scripts/build_single_talk_web.py`, `scripts/ocr_surya.py`, `scripts/_log.py`, `scripts/layout2/viewer.css`, `scripts/layout2/viewer.js`, `SKILL.md`, `reference/pipeline.md`, and three new files (`scripts/captions.py`, `scripts/grab_frames.py`, `scripts/online_media.py`). ==Port these upstream before the next sync, or the sync reverts them==; before this change the five scripts and the layout files were byte-identical upstream apart from the public edits. `showcase/`, `tools/build_showcase.py` and `.github/workflows/pages.yml` are repo-only. |
| 2026-12-24 | v0.15.0 first-run pass. ==Edited in this repo first, against the standing rule==, because the work was scoped to the public repo: `scripts/_common.py`, `_log.py`, `build_single_talk_web.py`, `build_slides_from_images.py`, `build_slides_from_pdf.py`, `dedup_semantic.py`, `export_web.py`, `extract_slides.py`, `ground_slides.py`, `groq_asr.py`, `render_embeds.py`, `retranscribe_segment.py`, `route_inputs.py`, `test_no_gpu_route.py`, `transcribe_video.py`, `vlm_signals.py`, `SKILL.md`, `reference/pipeline.md`, `reference/decisions.md`, and two new files (`scripts/check_setup.py`, `scripts/page_times.py`). ==Port these upstream together with the 0.14.0 list before the next sync, or the sync reverts them.== The 5-second sampling, the merge rule and the frame timing change results upstream as well. Repo-only: `scripts/_update_check.py` (hooks added by the transforms `t_update_route` / `t_update_transcribe`), `requirements-nvidia.txt`, `examples/`, `tools/first_run.py`. |
| 2026-12-24 | v0.15.0, one more edit made here first: the optional `notice` line of `source.json` (`scripts/export_web.py`, `scripts/online_media.py`, `scripts/layout2/viewer.css`, `reference/pipeline.md`). ==Port it with the 0.14.0 and 0.15.0 lists.== `tests/test_showcase.py` and `showcase/` are repo-only. |
| 2026-12-24 | v0.15.0, output encoding, made here first: `scripts/_paths.py`, `build_real_words.py`, `gpu_check.py`, `make_glossary.py`, `ts_anchor.py`, `scripts/batch/` (`add_dhash.py`, `detect_language.py`, `detect_language_audio.py`, `phi_mask.py`, `process_slide_deck.py`, `split_L1_by_segment.py`, `split_segments.py`, `vlm_cache.py`) and `ocr_bench/run_bench.py` each gained the lines that set stdout to UTF-8. Every `subprocess` call in `scripts/` that reads text now names UTF-8 (`_common.py`, `_log.py`, `build_slides_from_pdf.py`, `export_web.py`, `extract_slides.py`, `gemini_asr.py`, `grab_frames.py`, `import_transcript.py`, `transcribe_video.py` and three of the above). ==Port them with the lists above.== |
| 2026-12-24 | v0.15.0, output encoding once more, made here first: `scripts/crop_multiup_pdf.py`, `scripts/test_groq_resume.py` and `scripts/vlm_signals.py` set their output to UTF-8 before they import a package that may be missing. ==Port them with the lists above.== `tests/test_first_run.py` is repo-only. |
| 2026-12-25 | v0.15.0, no upload without a yes, made here first: `scripts/route_inputs.py`, `check_setup.py`, `vlm_signals.py`, `test_no_gpu_route.py`, `SKILL.md`, `reference/pipeline.md`. ==Port them with the lists above, or the next sync brings the automatic upload back.== `tests/test_upload_consent.py` is repo-only. |
| 2026-12-25 | The 0.14.0 and 0.15.0 lists above are ported upstream (three-way merge on v0.13.0; no sync run). Fixed in the sync tool: `scripts/route_inputs.py` got the update hook but no longer its public edits, so a sync would have published upstream's text about the hosted engine. `--check` afterwards: 77 entries, 76 unchanged; `scripts/gemini_asr.py` differs because upstream already quotes the path and the prompt marker in the `agy` shell script (a fix to publish with the next sync). |
| 2026-12-28 | Slide check, made here first: new `scripts/slide_check.py`, `patient_check.py` (not yet in the sync manifest); `scripts/route_inputs.py`, `render_embeds.py`, `export_web.py`, `test_no_gpu_route.py`, `SKILL.md`, `reference/pipeline.md` call or describe them. ==Port them with the lists above, or the next sync removes the calls.== `tests/test_slide_check.py` is repo-only. |
| 2026-12-29 | The 2026-12-28 slide check is ported upstream (three-way merge on 8446ca1; no sync run). `scripts/slide_check.py` and `patient_check.py` are now named in `FILES`, so a skill tree without them aborts the sync. Upstream keeps its hosted Stage D wording in `SKILL.md`. `--check` afterwards: 79 entries, 78 unchanged; `scripts/gemini_asr.py` still differs (upstream quotes the path and the prompt marker, to publish with the next sync). |
| 2027-01-02 | v0.16.1, the `agy` model name: `scripts/gemini_asr.py`, `SKILL.md`, `reference/decisions.md` and the new `scripts/test_agy_model.py` synced with `--skill-dir` pointing at a copy of the skill tree that lacked the quoting change in `gemini_asr.py`, so `--check` against the real tree still differs in that file (still to publish), and in `scripts/_log.py` until the bump below is applied. `__version__` in `scripts/_log.py` bumped here; ==apply the same one-line bump upstream before the next sync==. |
