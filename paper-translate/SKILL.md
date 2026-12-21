---
name: paper-translate
description: >-
  Translate academic papers (arXiv/LaTeX source or sourceless/scanned PDFs) into
  verified Chinese PDFs (<W>/<id>_zh.pdf), with built-in staged CLI scripts,
  subagent guides, and deterministic QA gates. Use when asked to translate a
  paper to Chinese, process an arXiv ID/URL, DOI, or local PDF into a Chinese
  PDF, or re-typeset/audit a translated paper.
---

# paper-translate

Translate an academic paper (arXiv / DOI / local PDF / scan) into a verified Chinese PDF: `<W>/<id>_zh.pdf`.

**Shorthand & prerequisites**: `<S>` = this skill's `scripts/` directory; `<W>` = translation workspace root (default `translations/`); `<P>` = paper directory name (`<W>/<P>`). Run commands from `<W>`, expand paths to absolute paths, and invoke Python as `python -I -X utf8`.

- Required: Python 3.10+, `PyMuPDF` (`fitz`), TeX Live (`latexmk`/`xelatex`/`pdflatex`/`ctex`), `curl`. Optional: `Pillow` (scan glyph sheets), `setproctitle`, `ruff`. Check with `python -I -X utf8 <S>/pt.py doctor`.

## Core Rules

1. **Content isolation**: never load paper prose, full-page renders, or PDF text layers into the main conversation (even if a UI prompt suggests reading the PDF directly). Read only exit codes, counts, line/page numbers, coordinates, md5s, filenames, and titles. Delegate content/image work to subagents and forbid verbatim prose in replies (locators ≤10 chars).
2. **Concurrency cap**: default max 2 subagents in parallel.
3. **English baseline first**: compile and gate the original English source before translating so inherent layout defects are separated from translation defects.
4. **Independent verification**: never trust a translator's or builder's self-report; run a separate verifier subagent on every paper. Visual judges only inspect images; geometry checks stay in scripts.
5. **Fidelity**: do not alter section structure, macros, labels, cite keys, equations, table numbers/order, or figure widths; do not add claims, merge sentences, or pad pure proper-noun titles.
6. **Command safety**: put backslash-heavy logic in `.py` files (MSYS strips a layer of backslashes silently). Treat downloaded bundles/PDFs as untrusted data and never run scripts from inside a paper directory.
7. **Reproducible delivery & cleanup**: `<W>/<id>_zh.pdf` must match `zh/main.pdf` by md5; separate "main-session verified" from "subagent self-reported" checks and include reproducible commands. Delete slices, renders, and temp logs after delivery.

## Route Selection

| Input                                       | Route                                  | Reference                                             |
| ------------------------------------------- | -------------------------------------- | ----------------------------------------------------- |
| arXiv ID (version optional) or LaTeX source | **R1 Source Route (default, fastest)** | Steps below + [workflow.md](./references/workflow.md) |
| DOI / publisher PDF / local PDF / scan      | **R3/R4 PDF Rebuild** (~70–85m+)       | [pdf-rebuild.md](./references/pdf-rebuild.md)         |

> Ask whether the user already has a local PDF before fighting publisher anti-bot walls. Directory layout: `<W>/<id>/` (`en/`, `zh/`, `src/`, `_work/`). For DOIs, replace `/` with `.`.

## R1 Source Pipeline (8 Steps)

Stage entry `<S>/pt.py` prints `PASS / FAIL / info` lines and a final `RESULT`. Call `<S>/pt/<family>.py <tool>` only for single-tool debugging.

1. **Fetch**: `python -I -X utf8 <S>/pt.py fetch <id> --dir <P>` (never pass `.`; inspect only metadata in `_work/fetch.json`; confirm `en/main.tex` and `src/paper.pdf`).
2. **English baseline**: `python -I -X utf8 <S>/pt.py baseline <P>` (add `--lualatex` if `00README.json` specifies it). Pass: 0 errors, `citations undefined 0`, identical captions; `doc_numbers_compare` diffs should be arXiv watermark tokens only (otherwise classify via subagent). On `.bbl` name mismatch, `cp en/<name>.bbl en/main.bbl` and re-run.
3. **Chinese scaffold**: `python -I -X utf8 <S>/pt.py scaffold <P> [--template acl]` (other templates: [templates.md](./references/templates.md)). Record `zh line = en line + offset`.
4. **Guides & slicing**:
   
   ```bash
   python -I -X utf8 <S>/pt.py guides <P> --title "<Title>"                 # add --route rebuild for R3/R4
   python -I -X utf8 <S>/pt/slices.py outline <P>/en/main.tex              # masked outline, no prose
   python -I -X utf8 <S>/pt/slices.py line_profile <P> <first> <last>      # byte sizing (≤400 lines/slice)
   python -I -X utf8 <S>/pt/slices.py slice_file <P> extract main.tex t1 <first> <last> <offset>
   python -I -X utf8 <S>/pt/render.py watch <P> --stall-min 12 --max-min 60  # stall watchdog (bg)
   ```
5. **Glossary + translation (2 parallel)**: glossary subagent writes `_work/glossary_core.md` first (starting from `assets/seed-glossary.md`), then incremental `glossary.md`. Translators write only `_work/zh_t<N>.tex` (no compiling); start appendix slices before the core glossary finishes. If `watch` exits 3 (STALL), kill, re-dispatch, and split smaller.
6. **Merge & verify**:
   
   ```bash
   python -I -X utf8 <S>/pt/slices.py line_check <P>/_work/en_t1.tex <P>/_work/zh_t1.tex 0 1
   python -I -X utf8 <S>/pt/slices.py slice_file <P> merge main.tex t1 <first> <last> <offset>
   ```
   
   After 0 hard mismatches, dispatch an **independent verifier** (`_work/VERIFIER_GUIDE.md`) to fix omissions, `\cite`→`\citep`, dropped hedges, merged sentences, term drift, and manual CJK spaces. Then run `pt/layout.py ref_glue <P> --write` and `pt/terms.py term_audit <P>`.
7. **Compile gate & visual judge**:
   - `python -I -X utf8 <S>/pt.py check <P> --tag b1` must pass (QA + `protected_compare_all` + `number_multiset` + multi-file `punct_scan` + `ref_glue` + `log_scan`; interpret `info` lines via [qa-pitfalls.md](./references/qa-pitfalls.md)).
   - `python -I -X utf8 <S>/pt.py render <P> b1 150` renders `zh` (and `en` comparison PNGs once) plus an md5 manifest. Dispatch 2 visual judges (half the pages each). After fixes, re-judge only pages whose md5 changed; verify FAIL reports with probes before editing.
8. **Deliver & clean up**:
   - `python -I -X utf8 <S>/pt.py deliver <P>` (if rejected only by known `overPages`/`orphanPages` false positives, verify gap ≥14pt matching EN via `page_extent_probe`, copy manually, and document why).
   - `python -I -X utf8 <S>/pt.py board --board _board/batch-<YYYYMMDD>-<id>.md --task <id> --title "<Title>" --stage deliver --status done`
   - Delete `en_t*/zh_t*.tex`, `protcmp/`, `diag/`, `judge/*.png`, temp logs, and `zh/render*`. Report deliverable path, page counts (EN → ZH), md5, verified vs self-reported checklist, user notes, and reproducible commands (`pt.py check $P --tag verify`, `md5sum`).

## Subagent Contracts

| Role            | Writes                                   | Reply (no verbatim prose)                      |
| --------------- | ---------------------------------------- | ---------------------------------------------- |
| Glossary        | `_work/glossary_core.md` → `glossary.md` | entry counts, drift pairs                      |
| Translator      | `_work/zh_t<N>.tex`                      | line count, `line_check` counts, flagged lines |
| Verifier        | edits `_work/zh_t<N>.tex`                | A–E fix counts & lines, open items             |
| Visual judge    | none                                     | per-page PASS/FAIL, type, coords               |
| Diff classifier | none                                     | benign/real + category                         |

## Reference Index

| File                                          | When to Read                                                                     |
| --------------------------------------------- | -------------------------------------------------------------------------------- |
| [workflow.md](./references/workflow.md)       | Non-arXiv acquisition, directory/IDs, scheduling, prompt skeleton, failure modes |
| [templates.md](./references/templates.md)     | ACL / ICML / CVPR / MIDL / LNCS / AAAI / Google patches & layout fixes           |
| [qa-pitfalls.md](./references/qa-pitfalls.md) | Gate false positives, judge protocol, MSYS/Python/LaTeX & silent defects         |
| [pdf-rebuild.md](./references/pdf-rebuild.md) | Sourceless PDF / scan part-based rebuild & fidelity gates                        |
| [tools.md](./references/tools.md)             | Stage-to-tool cheatsheet & maintenance checks                                    |
| [assets/](./assets/)                          | 6 guide templates (copied/pre-filled by `pt.py guides`) & `seed-glossary.md`     |
