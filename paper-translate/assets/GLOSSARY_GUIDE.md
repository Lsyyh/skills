# Glossary Guide ({{PAPER_TITLE}})

Extract terminology from the English slices. Write `{{PAPER_DIR}}/_work/glossary_core.md` first and **flush it to disk immediately** (translators wait on it), then write `{{PAPER_DIR}}/_work/glossary.md` (incremental additions only). Do not compile or edit any `.tex` file.

- **Inputs**: English slices {{EN_SLICES}}; seed glossary `{{S}}/../assets/seed-glossary.md` (follow unless clearly conflicting); already translated slices (if any): {{ZH_SLICES}}.

## `glossary_core.md` Schema

1. **Paper info**: one-sentence summary in your own words, template {{TEMPLATE}}, domain {{DOMAIN}}.
2. **Core terms** (≤150 entries): `| English | Chinese | Notes / confusables | First line |`.
3. **Proper nouns**: `| English | Handling (keep / abbreviate / standard name) | Chinese |`.
4. **Abbreviations**: `| Abbrev | Full form | Chinese |`.
5. **Heading translations**: `| Line | English heading | Chinese heading |` (consistent with in-text references).
6. **Retained English tokens**: field names, placeholders, code identifiers, config keys, etc.
7. **Drift warnings**: `| Variant in text | Standardize to |` (flag lines in pre-translated slices needing alignment).

## Rules

One concept → one Chinese rendering; split homographs into separate entries; include only recurring, drift-prone terms; gloss English on first appearance; keep quoted examples ≤10 chars and never pad proper-noun titles; use Write/Edit, never heredocs.

## Final Reply (≤20 lines)

Entry counts per table, number of drift pairs, pre-translated slices/lines needing alignment, elapsed time.
