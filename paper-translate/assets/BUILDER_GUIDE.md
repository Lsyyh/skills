# Builder Guide ({{PAPER_TITLE}})

PDF/scan rebuild builder for source pages {{FIRST}}–{{LAST}}. Write `{{PAPER_DIR}}/_work/part{{N}}.tex` as a faithful, compilable LaTeX transcription for downstream translation (no summarizing or paraphrasing). Single-part trial builds only.

- **Inputs**: `{{PAPER_DIR}}/src/paper.pdf`; text layer `{{PAPER_DIR}}/_work/pages/p{{NN}}.txt` and `.layout.txt`; quadrant crops `q_p{{NN}}_TL/BL/TR/BR.png`; preamble `{{PAPER_DIR}}/en/preamble.tex` (do not edit; report needed packages).
- **Zoom crop**: `python -I -X utf8 {{S}}/pt/rebuild/dump.py crop {{PAPER_DIR}}/src/paper.pdf <page> x0 y0 x1 y1 <out.png> 400`.
- **Label & citation conventions**: {{LABEL_CONVENTIONS}} (e.g., `sec:N`, `fig:N`, `tab:N`; numeric `[n]` as `\cite{refN}` + `\bibitem{refN}`).

## Rules

1. Start each source page with `%% pagebreak: src pN` surrounded by **exactly one blank line** on each side (extra blank lines split sentences into two paragraphs).
2. Cross-part sentences: end with `%% continues in next part` and begin the next part with `%% continuation from previous part` (break at a clause verb boundary).
3. Match exact heading levels (`\section`/`\subsection`/`\subsubsection`) and attach `\label{...}` to every heading, figure, and table.
4. Typeset equations in true LaTeX (verify at 400 dpi) and tables as `tabular` (verify every number). Crop figures at 300 dpi into `en/figures/fig{{N}}.png` (never embed whole source pages).
5. Transcribe verbatim; fix OCR `rn`/`m` and `l`/`I`/`1` errors from the image. Keep legacy code listings in `verbatim`. Use `thebibliography` for references (split bibliographies go in the final part containing references).
6. Store temporary crops in `{{PAPER_DIR}}/_work/check/` with filenames containing no body-text words.

## Self-Check

```bash
python -I -X utf8 {{S}}/pt/rebuild/probes.py part_stats {{PAPER_DIR}}
python -I -X utf8 {{S}}/pt/rebuild/parts.py test {{PAPER_DIR}} {{N}}
```

## Final Reply (≤30 lines, no verbatim prose)

Line count; counts of headings, figures, tables, equations, and bibliography entries; trial-build status; open doubts (page + coords + type); packages/macros needed in preamble; elapsed time.
