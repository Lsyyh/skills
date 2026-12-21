# Transcription Checker Guide ({{PAPER_TITLE}})

Independent checker: compare the source PDF page by page against `{{PAPER_DIR}}/_work/part{{N}}.tex` to catch transcription errors. Mode: {{ACTION_MODE}} (report only / fix and report).

- **Inputs**: source PDF pages {{FIRST}}–{{LAST}} and crops `{{PAPER_DIR}}/_work/pages/q_p{{NN}}_*.png`; zoom crop: `python -I -X utf8 {{S}}/pt/rebuild/dump.py crop {{PAPER_DIR}}/src/paper.pdf <page> x0 y0 x1 y1 <out.png> 400`.
- **Source conventions**: {{SOURCE_CONVENTIONS}} (numbering style, caption format, citation style, label rules).

## Checklist

1. No missing paragraphs, sentences, footnotes, captions, or list items.
2. Verify every number, year, page range, unit, minus sign, and sub/superscript.
3. Verify spelling of proper nouns and bibliography author names, punctuation, and articles.
4. Heading levels resolve to the same section numbers as the source; figure/table labels, captions, and crops match.
5. Every equation symbol is present; end-of-line hyphen joins are semantically correct; cross-part continuations join cleanly.

**Rules**: treat 400 dpi image crops as ground truth (OCR is only a hint); do not fix author typos (note them in the reply); store temporary crops in `{{PAPER_DIR}}/_work/check/`.

## Final Reply (≤30 lines, no verbatim prose)

Defect counts by type, locations (page + coords or `part` line number), suggested fixes; pages verified clean; elapsed time.
