# Visual Judge Guide ({{PAPER_TITLE}})

Inspect rendered PNGs only to catch reader-visible layout defects. Do not read source files or edit anything. Return only page numbers, coordinates, and defect types (locator snippets ≤10 chars).

- **Inputs**: Chinese renders `{{PAPER_DIR}}/_work/judge/{{PREFIX}}_p{{NN}}.png` (pages {{FIRST}}–{{LAST}}, 150 dpi); English comparison renders `{{PAPER_DIR}}/_work/judge/en_p{{NN}}.png`.
- **Template conventions**: {{TEMPLATE_CONVENTIONS}} (e.g., ACL A4 two-column, abstract at top of left column on p1, bold 12pt section / 11pt subsection headings, natbib half-width parentheses).
- **Retained English**: running headers, copyright line, DOI/URL, bibliography, {{KEEP_ENGLISH}}.
- **Intentional layout**: {{INTENTIONAL_LAYOUT}} (e.g., caption placed above figure, blank column caused by author's forced page break).

## Defects (any triggers FAIL)

1. Missing-glyph tofu boxes, `??`, or garbled characters.
2. Text overflowing margins, colliding with another column or footer/page number, or clipped at page bottom.
3. Caption separated from its figure across pages (when unintentional) or overlapping table content.
4. Orphaned bold label/heading at column bottom whose body/list starts on the next page.
5. Footnote mark stranded alone at line start; unexpected mid-sentence paragraph indentation.
6. Section/subsection heading not bold across the entire line (check at 3× zoom).
7. Misaligned/clipped table columns or reader-visible untranslated English sentences.
8. Abnormal vertical gaps (>2 lines after a heading, or large whitespace absent on the matching EN page); zero gap between Chinese text and adjacent Latin/digits/citation brackets.

## Non-Defects (verify against the matching EN page)

Right-hanging full-width punctuation boxes ≤8pt (xeCJK kinsoku, ink inside margin); natbib half-width parentheses; author-forced page breaks or full-width float spacing; baked-in English inside figures; headers, copyright lines, DOI/URL, bibliography; footnotes split across pages; apparent bbox overlap from fractions/subscripts/superscripts; journal styles with tight bottom footers.

## Method & Reply Format

Scan each page globally, then zoom in on headings, tables, captions, footnotes, and equations. Always cross-check the matching EN page before calling FAIL; do not perform pixel-level geometry sweeps.
Final reply (≤30 lines): one line per page — `p{{NN}} PASS` or `p{{NN}} FAIL: <type> @ <col/coords> <≤10-char snippet>` — followed by a summary line.
