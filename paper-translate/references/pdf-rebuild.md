# PDF / Scan Rebuild & Part-Based Translation (R3 / R4)

Use when no LaTeX source is available (sourceless DOI/publisher PDF, OpenReview, local PDF, or scanned documents). Produces the same `<W>/<id>/` directory layout, adding an English LaTeX reconstruction step first. Typical timing: ~70–85m for a 27-page vector PDF; scanned docs split into 7-page parts take ~12–35m per part to build. Tools live under `<S>/pt/rebuild/` (prefix commands with `python -I -X utf8 <S>/pt/rebuild/`). Run `python -I -X utf8 <S>/pt.py guides <P> --title "<Title>" --route rebuild` to generate all 6 guides (including `BUILDER_GUIDE.md` and `CHECKER_GUIDE.md`).

## Pre-Flight Classification

Run `pt/pdfinfo.py probe_pdf_meta` and `pdf_page_stats` first:

| Input | Approach |
| --- | --- |
| Vector PDF with intact text layer | Subagents transcribe equations/tables/algorithms from renders (400 dpi crops for scripts/weights); crop figures at 300 dpi; `\bibitem` per reference |
| Scan (full-page image, no text or OCR draft) | `dump.py dump_pages --quadrants --quad-box …` → builder transcribes → independent checker verifies page by page |
| Legacy Type3 bitmap-font PDF | Run `dump.py glyph_sheet` to build `_work/glyph_map.json`, then dump with `--glyph-map` |

- **Verify scan page order first**: compute OCR word-set overlap against a clean reprint if available (best match 0.92–0.97 vs runner-up 0.4–0.5). Write reading order into `_work/page_order.json` (`reading_order`); `parts.py assemble` validates markers and flags `shuffledParts`. **Never trust OCR-read printed page numbers.**
- Pick template from `templates.md` ("Self-Built Baselines"); inspect conventions in the main session with `probes.py style_probe` and `label_probe`.
- Give builders an explicit timebox and note that validation is performed by the main session's scripts.

## Part-Based Pipeline (`pt/rebuild/parts.py`)

1. Put preamble only in `en/preamble.tex`.
2. Run `dump.py dump_pages` to export text layer, layout, full renders, and quadrant crops into `_work/pages/`.
3. Builders write `_work/partN.tex` (≤7 pages/part): start each source page with `%% pagebreak: src pN`; pair split sentences with `%% continues in next part` / `%% continuation from previous part`; attach `\label{sec:N}` / `\label{fig:N}`; encode numeric citations as `\cite{refN}` + `\bibitem{refN}`.
4. Independent checker audits every page (`CHECKER_GUIDE.md`).
5. Run `parts.py assemble` to build `en/main.tex` and compile with **pdflatex** (do not compile `en/` manually with XeLaTeX).
6. Run `scaffold.py wire_zh_plain <P>` → `fix_preamble_xelatex <P>/zh/main.tex` → `parts.py zh-split` → translators write `_work/zh_partN.tex` → independent verification → `probes.py zh_parity` / `parts.py zh-check` / `test-zh` → harmonize terminology → `structure.py toc_sync` → `parts.py zh-splice`.
7. Run fidelity gates below → `pt.py check` → visual inspection → deliver. If `en/` changes, delete `zh/` and re-wire.

If `part1.tex` redefines `\renewcommand{\abstractname}{ABSTRACT}` in the body (overriding `ctex`), remove or adjust it after `zh-split`.

## Fidelity Gates & Repairs

| Tool (`<S>/pt/rebuild/`) | Criterion / Purpose |
| --- | --- |
| `fidelity.py word_fidelity` | Source text-layer vs rebuilt PDF word multiset (typeset sources only, not OCR) |
| `fidelity.py ngram_fidelity` | Character 5-gram overlap: ≥0.985 on text pages (preferred for scans/reprints) |
| `fidelity.py number_fidelity [--pages]` / `pdf_fidelity` | Numeric fidelity and word-level JSON report |
| `structure.py orig_words <P>` + `word_fidelity` | Second independent word source for Type3 PDFs (0 non-fragment missing words) |
| `structure.py label_numbers <en.aux> <zh.aux>` | Verify `\newlabel{sec:N}` matches resolved number; fix with `fix_heading_level <P> <key> <level>…` |
| `structure.py paragraph_breaks <P> [--zh]` / `marker_context` / `page_blocks` | Catch blank lines around pagebreak markers that split sentences (expect 0 / mismatched=0 / equal block counts) |
| `structure.py toc_pageref <P> [--write]` / `toc_check` / `contents_check` | Convert TOC/LOF page numbers to `\pageref{…}` and verify against `.aux` |
| `structure.py block_align` / `skeleton` | Block alignment and command-skeleton inspection |
| `textfix.py unbreakable` / `hyphen_joins` / `hyphen_space` / `punct_after_marker` / `punct_lines` / `line_gaps` | End-of-line hyphen joins (apply bottom-up; delegate semantics to subagent), punctuation after markers, missing-word lines |
| `probes.py figure_placement <P>` / `part_stats <P>` | Float-placement gate and per-part structural counts |
| `pt/gates.py cite_keys <P> [--zh]` | `undefined` must be 0; numeric convention requires k-th key = `ref<k>` |

## Scan & Post-Splice Gotchas

- **Type3 bitmap fonts**: when digits/quotes lack Unicode mappings, render contact sheets with **one wide sample per glyph at ≥24× zoom** (avoid misreading `fl` as `ffl`). Cross-check via English word frequency, transcribed output, and total unmapped count (sanity checks: `0x0N` → `N-1`, balanced brackets, abundant years on reference pages).
- **Acrobat Capture scans**: single 2040×3090 image per page + noisy OCR (`rn`/`m`, `l`/`I`/`1`); treat images as ground truth and gate with `ngram_fidelity`.
- **Figure crops**: `dump.py fig_crop` always emits a 1-page PDF; for scans, use `dump.py crop <pdf> <p> x0 y0 x1 y1 <out.png> 300`.
- **Cross-part terminology drift**: diagnose with `pt/terms.py term_drift` and `pattern_counts --file`, then standardize in strict order: **verifier fixes body → unify terminology → `structure.py toc_sync --write` → `zh-splice`**.
- **Sentence-count heuristic**: `probes.py zh_parity` flags periods touching `\footnote` or closing quotes; report only, never merge sentences.
- **Journal-style key citations** (`[Key]`, unnumbered bibliography): `\usepackage{etoolbox}` + `\patchcmd{\@lbibitem}{\item[\@biblabel{#1}\hfill]}{\item[\hfill]}{}{}` + `\renewcommand{\@openbib@code}{\leftmargin 0pt\labelwidth 0pt\labelsep 0pt}`, using `\bibitem[Key]{Key}`.
- **Misc**: the first scanned page may be a binding divider (keep pagebreak marker only); leave legacy `verbatim` code listings untranslated.
