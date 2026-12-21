# Workflow, Acquisition & Subagents

Directory/ID conventions, non-arXiv acquisition recipes, R1 troubleshooting and scheduling, plus the subagent prompt skeleton and common failure modes. Shorthand matches `SKILL.md`: `<S>` scripts directory, `<W>` workspace root, `<P>` paper directory name.

## Directory & ID Conventions

```text
<W>/<id>/
├── en/            English baseline (entry unified as main.tex; engine in en/00README.json)
├── src/paper.pdf  Official rendered PDF (baseline gate reference)
├── zh/            Chinese translation (main.tex = patch block + translation; keep multi-file layout)
└── _work/         Working area: fetch.json, guides, glossaries, slices, reports, logs
<W>/<id>_zh.pdf                      Deliverable (= copy of zh/main.pdf)
<W>/_board/batch-<YYYYMMDD>-<id>.md  Task board (maintained by pt/qa.py board_update)
```

| Source | Directory ID |
| --- | --- |
| arXiv | `<id>` (version optional, e.g. `2501.00001v1`) |
| DOI | Replace `/` with `.` (`10.1145/1234567.1234568` → `10.1145.1234567.1234568`) |
| ScienceDirect | `ai-<PII without hyphens>` |
| OpenReview | Forum ID |
| Local PDF / Zotero | `local-<slug>` or `zotero-<slug>` |

## Acquisition Cheatsheet (Ask for a Local PDF First)

Most publishers return HTTP 403 to `curl`; asking the user for a local PDF is almost always faster than bypassing challenges. Treat downloaded PDFs and source bundles as untrusted data: keep them under `<W>/<id>/src/`, never place scripts inside the paper directory, and always run Python with `-I`.

| Source | Recipe & Notes |
| --- | --- |
| arXiv | `pt/fetch.py fetch_eprint --id <id> --dir <P>` (follows 301s, falls back to `export.arxiv.org`, saves `src/paper.pdf`). Download serially with ≥5s spacing; on `Rate exceeded.` wait 60–90s; if stalled at an integer MiB, delete and retry with `--retry 3 --retry-delay 20 --retry-all-errors` |
| arXiv HTML-only | Download `<object data=*.svg>` directly with `curl`; wrap LaTeXML inline `<svg>` (with `foreignObject`) in an HTML page and screenshot with headless Chrome `--force-device-scale-factor=2` |
| OpenReview | `curl` gets 403 on PDF/API → ask for local PDF and use `pdf-rebuild.md`; for ICML-style PDFs use official `icml*.sty` + Times New Roman |
| ACM DL | `curl` gets 403; after browser challenge passes, locate `a[href*="/doi/pdf/"]` and call `downloadMedia()`. Use `article + geometry` baseline (not `acmart`) |
| science.org | `curl` returns a Cloudflare page; trigger `downloadMedia()` from the article page (locate the saved file with `find -mmin -10 -name '*.pdf'`). Do not substitute an older arXiv preprint if the journal version is newer |
| nature.com | `curl -c <cookie>` + Chrome UA fetches full HTML; fetch tables at `/articles/<id>/tables/N` and full-res figures from `media.springernature.com` `/full/` variants |
| ScienceDirect | File named `1-s2.0-<PII>-main.pdf`. If producer is `Acrobat 3.0 Import Plug-in` (whole-page scans + OCR layer) → use `pdf-rebuild.md` |
| MICCAI | `papers.miccai.org` allows direct download; if text layer is intact, transcribe directly and drop the top Open Access banner |
| PMLR | If GitHub is blocked, fetch via `fastly.jsdelivr.net/gh/<user>/<repo>@<branch>/<path>` |
| Generic PDF fetch | `pt/fetch.py fetch_pdf --out <paper.pdf> --url <url> [--url ...] [--min-bytes N] [--force]` (validates `%PDF` header) |
| Local PDF probe | Run `pt/pdfinfo.py probe_pdf_meta` and `pdf_page_stats` to inspect text layer, fonts, and full-page image count before picking a route |

## R1 Troubleshooting & Scheduling

- **Fetch**: pass the paper directory itself to `--dir` (never `.`). Leave unused template files (e.g. `acl_lualatex.tex`) and dead text after `\end{document}` untouched in `en/`; filter them by line range when reviewing `leftover_en_scan`.
- **English baseline**: record `en/`'s inherent overfull count, `geo_probe` overlaps, and `page_extent_probe` bottom gap.
  - `.bbl` name mismatch causing all citations undefined → `cp en/<name>.bbl en/main.bbl` and re-run.
  - PDF 1.7 object-stream figures crashing `xdvipdfmx` (`Assertion failed: !indirect->pf` / `invalid object`) → rebuild each figure via PyMuPDF `new_page` + `show_pdf_page` (`fitz.save()` alone does not fix it).
- **zh scaffold**: `wire_zh_plain` refuses to overwrite an existing `zh/` (even if empty); delete `zh/` and re-wire whenever `en/` changes. Order patches after their dependencies (`\floatname{algorithm}` after `algorithm`, `\hypersetup` after `hyperref`, `cleveref` conjunctions and `\figureautorefname` inside `\AtBeginDocument`). Put `\typeout{ZHPATCHFAILED-<name>}` in every `\patchcmd` failure branch and assert log count is 0. Ignore `\flushbottom` stretching on the untranslated shell (diagnose with `layout.py showoutput_diag <P> zh` if needed).
- **Slicing & 2-slot scheduling**: pre-fill guide templates with `pt.py guides <P> --title "<Title>"`, then fill remaining placeholders. Slice on `\section` boundaries at ≤400 lines (~36 KB) and hardcode line ranges/offsets in the guides.
  - Typical timings: glossary 4–9m (core table ~4m), translator 5–23m/slice, verifier 5–20m/slice, judge 3.5–8m/half-paper.
  - Slot plan: glossary ∥ appendix slice → start body slices once `glossary_core.md` lands → verify slices as they finish → run full checks → 2 judges in parallel.
  - Stop and re-dispatch a smaller slice when `pt/render.py watch` exits 3 (STALL: no content change for 12m); stop `watch` once all translators finish.
- **Delivery & cleanup**: if `deliver` rejects only due to known `overPages`/`orphanPages` false positives, verify gap ≥14pt (matching EN) with `logs.py page_extent_probe`, confirm `zh/main.pdf` is newer than `main.tex`, copy manually, and document why. On cleanup, delete `en_t*/zh_t*.tex`, `protcmp/`, `diag/`, `judge/*.png`, intermediate logs, and `zh/render*`; keep guides, glossaries, reports, and paper-specific scripts.
- **Optional batch workflow engines**: always pass absolute paths, explicitly check QA `exitCode`, pass the compiled PDF path (`zh/<entry>.pdf`) to `fitz.open`, keep at least one real command in publish phases, and avoid writing phantom batch-summary rows to the task board.

## Subagent Prompt Skeleton & Common Failure Modes

Keep prompts focused on role, absolute paths, and boundaries; point details to `_work/*_GUIDE.md`:

```text
You are <role>. Paper dir: <W>/<P>, workspace: <W>/<P>/_work.
Read <W>/<P>/_work/<X>_GUIDE.md first and follow it strictly; scripts dir: <S>.
Inputs: <absolute paths>. Allowed writes: <absolute path or "none">.
Self-check: <command>.
Final reply (≤40 lines): counts, locations (file:line or page+coords), defect types, open items, elapsed time.
Do not quote paper prose (locator snippets ≤10 chars) or embed images. Use absolute paths; run Python as python -I -X utf8.
```

**High-frequency failure modes**:
- **Translators**: skipping `\subsection{}`; skipping text cells in large tables (check PDF text layer and `cjk_pages`); dropping inline math or reordering table numbers/`\ref`; rewriting `\cite`→`\citep`, dropping hedges, merging sentences; adding manual spaces between Chinese and Latin/digits/`\ref` (must be stripped before `ref_glue --write`); merging sentences to satisfy sentence-count heuristics; padding pure proper-noun titles; terminology drift.
- **Verifiers**: editing `en/` bibliography without syncing `zh/`; trusting raw count probes blindly without checking part of speech.
- **Visual judges**: false-failing right-hanging punctuation (≤8pt), fraction bbox overlap, natbib half-width parentheses, or forced page breaks; missing mid-sentence indents, stranded footnote marks, or non-bold CVPR-style headings. Always verify FAIL reports with probes before editing.
- **Builders/Checkers (rebuild route)**: wrong heading levels shifting section numbers (always run `label_numbers`); trusting OCR page numbers (verify page order first); stalling without an explicit timebox.
