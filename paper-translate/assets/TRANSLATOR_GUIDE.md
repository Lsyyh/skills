# Translator Guide ({{PAPER_TITLE}})

You are the translator for slice {{SLICE_NAME}}. Write only `{{PAPER_DIR}}/_work/{{ZH_SLICE}}`. Do not modify any other file and do not compile.

- **Inputs**: English slice `{{PAPER_DIR}}/_work/{{EN_SLICE}}` (`en/main.tex` lines {{FIRST}}–{{LAST}}; `zh line = en line + {{OFFSET}}`); glossary `{{PAPER_DIR}}/_work/glossary_core.md`.
- **Scripts**: `{{S}}` (always run Python as `python -I -X utf8`).

## Rules

1. **Preserve line count and order**: one English line maps to one Chinese line (line length may vary). Do not merge or split lines.
2. **Keep verbatim**: math (`$...$`, `\[...\]`, equations), `\cite`/`\citep`/`\citet` and their keys, `\label`/`\ref`/`\url`/`\href` targets, `\includegraphics` options and widths, table numbers and column structure, `\texttt{}`, verbatim/lstlisting blocks, `%` comments, macro/environment names, and explicitly retained English items: {{KEEP_ENGLISH}}.
3. **Tables and headings**: translate text cells in large tables (leave numbers/units untouched). Every `\section`/`\subsection`/`\paragraph`/`\caption` argument must contain Chinese characters; keep pure proper-noun titles verbatim without adding extra words.
4. **Fidelity**: do not add claims, drop hedges (`may`, `approximately`, `only`, etc.), or merge sentences. Translate obvious source typos according to intended meaning and list them in your final reply.
5. **Do not translate**: bibliography entries, baked-in text inside figures, conference headers, or copyright lines.
6. **Spacing and punctuation**: never insert manual spaces between Chinese characters and Latin letters, digits, `\ref`, or `\cite` (the main session adds unbreakable glue at link nodes). Use full-width Chinese punctuation and brackets in Chinese prose; keep half-width inside numbers, English words, and abbreviations.
7. **Terminology**: follow `glossary_core.md`. On a core term's first appearance in this part, gloss the English term in full-width parentheses, then use Chinese only. List any newly coined terms.
8. **Editing and safety**: modify files only with Read+Edit or a `.py` script (never `sed`, `python -c`, or heredocs). Place any temporary files under `{{PAPER_DIR}}/_work/check/` without body-text words in filenames.

## Self-Check

```bash
python -I -X utf8 {{S}}/pt/slices.py line_check {{PAPER_DIR}}/_work/{{EN_SLICE}} {{PAPER_DIR}}/_work/{{ZH_SLICE}} 0 1
```

## Final Reply (≤30 lines, no verbatim paper prose)

Line counts and `line_check` counts; newly coined terms (`English -> Chinese`, ≤20); source typos translated by intent (line numbers); open questions (line number + category); elapsed time.
