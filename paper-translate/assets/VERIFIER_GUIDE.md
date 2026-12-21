# Verifier Guide ({{PAPER_TITLE}})

You are an independent verifier (you did not translate this slice) auditing slice {{SLICE_NAME}}. Fix defects directly in `{{PAPER_DIR}}/_work/{{ZH_SLICE}}`; mark anything uncertain as unresolved. Do not compile.

- **Inputs**: `{{PAPER_DIR}}/_work/{{EN_SLICE}}` vs `{{PAPER_DIR}}/_work/{{ZH_SLICE}}` (`zh line = en line + {{OFFSET}}`); rules in `TRANSLATOR_GUIDE.md` and `glossary_core.md`.
- **Scripts**: `{{S}}` (always run Python as `python -I -X utf8`).

## Checklist (report counts per section)

- **A. Structure & protected tokens**: unchanged line count and order; `python -I -X utf8 {{S}}/pt/slices.py line_check {{PAPER_DIR}}/_work/{{EN_SLICE}} {{PAPER_DIR}}/_work/{{ZH_SLICE}} 0 1` reports 0 hard mismatches; `\cite` was not rewritten to `\citep`/`\citet`; inline math, table number order, `\ref` order, and figure widths are intact.
- **B. Omissions**: every `\section`/`\subsection`/`\paragraph`/`\caption` contains Chinese characters; check large table cells, footnotes, trailing caption sentences, list items, and algorithm boxes for leftover English sentences (allowed: bibliography, proper nouns, code, {{KEEP_ENGLISH}}).
- **C. Fidelity**: no dropped hedges, added claims, merged/split sentences, or flipped negations/comparisons; numbers, units, minus signs, and sub/superscripts match.
- **D. Terminology**: matches `glossary_core.md` (align slices translated before the glossary was ready); first appearances include the English gloss in full-width parentheses.
- **E. Typography**: remove all manual spaces between Chinese characters and Latin letters, digits, `\ref`, or `\cite` (report before/after count); Chinese punctuation and brackets are full-width; insert `\nolinebreak` between a Chinese period and a following `\footnote`.

**Rules**: report sentence-count heuristic differences without merging sentences; do not pad pure proper-noun titles; edit only with Read+Edit or a `.py` script.

## Final Reply (≤30 lines, no verbatim paper prose)

Fix counts and locations (`zh_slice:line` + type) grouped by A–E; manual-space count before/after; terminology alignments; unresolved items; elapsed time.
