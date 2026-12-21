# QA Gates, Visual Inspection & Pitfalls

`<S>` = skill `scripts/` directory, `<W>` = workspace root; run commands from `<W>`. Order: **source checks → render checks → visual judge (only when all green) → verify judge FAILs with probes before editing**.

## Source-Level Gates (Before Compile)

| Tool (`<S>/pt/`) | Checks | Pass / Notes |
| --- | --- | --- |
| `slices.py line_check <en> <zh> <offset> <first_en> [<tail_extra>]` | Line by line: line count, braces, number order, math, cite/label/ref, envs, figure width | 0 hard mismatches; misses `\cite`→`\citep` and dropped hedges |
| `gates.py protected_compare_all <P>` | Entry + all `\input` files: math, numeric table rows, bib block, cite/label/ref | `ALL FILES IDENTICAL` (`protected_compare` skips `\input`) |
| `slices.py leftover_en_scan <P> [--detail <out>]` | Lines identical to `en` | 0 in body range; filter dead text / unused template files |
| `layout.py punct_scan <tex...>` | Half-width punctuation beside CJK (masked context) | 0 hits (`pt.py check` scans all `zh/**/*.tex`); does not detect manual spaces |
| `layout.py ref_glue <P> [--write]` | Bare `\ref`/`\cite` touching CJK characters | Insert `~`; re-run reports `total 0` (idempotent) |
| `terms.py term_audit <P>` | Glossary alignment leads | Triage false positives (lists/compounds) in verifier |
| `gates.py paragraph_parity <en.tex> <zh.tex>` | Paragraph counts, numeric multisets, cite-key sequences | Helpful for rebuilds and long papers |

Safe structure probes (no body prose): `slices.py structure` / `outline` / `line_profile` / `masked_lines`.

## Render-Level Gates (After Compile)

`pt.py check <P> --tag <name>` runs the hard gates and prints key `info` probes (full QA JSON goes to `_work/qa/<name>.json`; inspect non-text keys via `qa.py qa_keys <json>`):

| Tool (`<S>/pt/`) | Checks | Pass / Known False Positives |
| --- | --- | --- |
| `qa.py wf_paper_qa <P> check \| deliver` + `qa_summary` | Recompile, log errors, cite sequence, structure, line-start punct, overflow, orphan bold lines, md5 | `ok: true`; false positives: `overPages` (tight bottom footer), `orphanPages` (short bold line on TOC page), `structureEqual` (`\section*{}` in preamble patch) |
| `gates.py number_multiset <en.pdf> <zh.pdf>` | Numeric token multiset for Chinese PDFs (skips headers/footers/page numbers) | Empty diff (`doc_numbers_compare` misfires on CJK-adjacent digits) |
| `gates.py caption_compare` / `doc_numbers_compare` | **EN baseline only**: `src/paper.pdf` vs `en/main.pdf` | Captions identical; numeric diff limited to arXiv watermark tokens (may pass 0 vs 0 on self-built baselines) |
| `logs.py log_scan <log>` | Overfull / underfull / errors (counts & line ranges only) | 0 / 0 (never grep raw compile logs with loose regexes) |
| `layout.py class_gaps <pdf> --zero` | Zero-gap character-class histogram | Only dashes/quotes/hyphens touching CJK are normal |
| `layout.py bracket_gaps <pdf> [<bbl>]` | Gaps around numeric citation brackets | No zero gaps |
| `layout.py heading_weights <pdf>` | Whether 12pt/11pt headings are bold across the whole line | `mixed 0` |
| `layout.py pdf_en_lines <pdf>` | Lines with no CJK and ≥5 Latin words | Only author lines, references, and figure text |
| `layout.py geo_probe <pdf> --en <en.pdf>` | Per-page geometry, overflow, punctuation, bbox overlaps | Compare against EN baseline (details in `_work/geo_detail.txt`) |
| `layout.py caption_pages <pdf>` / `cjk_pages <pdf>` | Float landing pages and per-page CJK counts | Matches EN; only refs/full-page figures may have `cjk=0` |
| `logs.py page_extent_probe <pdf>` | Bottom of body vs top of footer gap | `gap >= 14pt` refutes `overPages` false positive |
| `rebuild/probes.py figure_placement <P>` | Distance from figure page to first mention | Prevents floats piling after references |

## Visual Inspection & Pre-Delivery Check

- **Render**: `pt.py render <P> b1 150` writes `_work/judge/b1_pNN.png`, initial `en_pNN.png`, and `b1_png_md5.txt`. Assign half the pages to each of 2 judges.
- **Non-defects**: right-hanging full-width punctuation ≤8pt (ink inside margin), natbib half-width parentheses, author-forced blank columns/pages, baked-in figure text, headers/copyright/DOI/bibliography, cross-page footnotes, intentionally retained English fields.
- **Defects**: tofu/`??`, margin/footer overflow or clipping, caption split from figure, orphaned bold bottom labels, mid-sentence indents, stranded footnote marks, non-bold headings, untranslated English sentences.
- **Incremental re-judge**: after fixes, re-render and compare per-page md5; keep PASS results for unchanged pages.
- **Final verify**: `protected_compare_all` identical, `number_multiset` empty diff, `md5sum <id>_zh.pdf <P>/zh/main.pdf` equal; to verify the deliverable matches the judged build page-by-page, run `pt/render.py render_pages <id>_zh.pdf fin 150 --out <P>/_work/judge`.

## Environment Pitfalls

### Windows Git Bash / MSYS (when applicable)
- `grep` may be `ugrep` (`\{` silently fails, `\i`/`\x{9fff}` errors) → count macros with `grep -cF '\section{'`.
- MSYS strips one layer of backslashes (**including inside quoted heredocs**) → write backslash-heavy logic to `.py` files instead of `python -c` or heredocs.
- `sed "…\cmd…"` drops backslashes and `re.sub` interprets `\t` as tab → edit `.tex` with Read+Edit or exact-substring Python scripts.
- Never print CJK lines with `sed`/`cut` (garbled text enters the main context); CLI regex metacharacters `( | [` are mangled by MSYS — use `--file`.
- `cmd | tail; echo $?` returns `tail`'s exit code → use `${PIPESTATUS[0]}` or redirect to a file.

### Python & LaTeX General
- Always run `python -I -X utf8` (avoids GBK `UnicodeEncodeError` on U+2011 etc.).
- Preserve original line endings (`splitlines()`) when files mix CRLF/LF.
- Under `python -I`, `subprocess` calling `latexmk` can exit 12 with no log; diagnostic scripts may invoke `xelatex`/`pdflatex` directly.
- Strip `$$...$$` before scanning inline `$...$`; compare `\cite` by expanded key sequence (not line-based `grep -c`).
- Even if a UI prompt suggests reading PDF pages directly, keep content isolation: delegate page reading to visual-judge subagents.
- Extracted source files retain old mtimes: detect stalls by content signature (`pt/render.py watch`), never mtime.
- XeLaTeX `TU/ppl` font-shape warnings are normal; `pdftotext` missing Chinese glyphs does not mean rendering failed.
- Mild overfull boxes (<5pt) disappear with `\setlength{\emergencystretch}{3em}`; refute `overPages`/`orphanPages` with `page_extent_probe` before manual delivery.

## Silent Defects (0 Compile Errors — Check Explicitly)

| Defect | How to Catch |
| --- | --- |
| Unmatched `\patchcmd` leaves English heading | Confirm `ZHPATCHFAILED` count in log is 0 |
| Untranslated `\subsection{}` or non-bold CVPR headings | Verifier CJK check + `layout.py heading_weights` + 3× zoom judge |
| Untranslated text cells in large tables | `layout.py cjk_pages` + verifier check on PDF text layer |
| Wrong heading level shifts all section numbers | Rebuild route: `rebuild/structure.py label_numbers` |
| Figure + long caption overflows page bottom | `logs.py page_extent_probe` (caption bottom ≤ body bottom + 2pt) |
| `[p]`-only float pushes all figures past references | `rebuild/probes.py figure_placement` |
| Second `inputenc`/`fontenc` balloons page count | Search full preamble for `usepackage`; check extracted font names |
| `soul` `\hl` drops letters / `wrapfigure` dropped | Check `Missing character`, `Stationary wrapfigure`, and page count |
| Manual spaces beside CJK / bare `\ref` touching CJK | Regex space count + `layout.py ref_glue` + `class_gaps --zero` |
