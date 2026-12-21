# Tools Reference

Two-layer CLI (always run Python as `python -I -X utf8`):

1. **Stage entry point**: `<S>/pt.py <stage> [args]` (default for daily runs; `--help` lists flags).
2. **Family modules**: `<S>/pt/<family>.py <tool> [args]` (single-tool calls; `--help` lists every tool in the family and its flags).

All tools print counts, coordinates, line numbers, and filenames only — never paper prose.

## Tools by Stage

| Stage | Stage Entry | Underlying / Companion Tools (`pt/<family>.py <tool>`) |
| --- | --- | --- |
| Fetch | `pt.py fetch` | `fetch fetch_eprint` / `fetch_pdf`; pre-flight `pdfinfo probe_pdf_meta` / `pdf_page_stats` |
| EN baseline | `pt.py baseline` | `latexmk`, `logs log_scan`, `gates caption_compare` / `doc_numbers_compare`, `layout pdf_meta` |
| zh scaffold | `pt.py scaffold` | `scaffold wire_zh_plain` / `fix_preamble_xelatex` / `fix_zh_acl` / `fix_zh_pdfmeta` |
| Guides & slicing | `pt.py guides` | `slices outline` / `line_profile` / `slice_file` / `structure`; `render watch` |
| Translation checks | — | `slices line_check` / `masked_lines` / `leftover_en_scan`; `layout punct_scan`; `terms term_audit`; `gates paragraph_parity` |
| Layout fixes | — | `layout ref_glue`; `scaffold relax_floats` / `relax_clearpage` / `arabic_section_numbers` / `fig_ink_bbox` / `set_fig_width` / `fit_fig_width` |
| Compile & QA gates | `pt.py check` | `qa wf_paper_qa` + `qa_summary`; `gates protected_compare_all` / `number_multiset`; `layout punct_scan` / `ref_glue` / `class_gaps` / `heading_weights` / `pdf_en_lines`; `logs log_scan`; `slices leftover_en_scan` |
| Layout probes | — | `layout bracket_gaps` / `geo_probe` / `caption_pages` / `shell_probe` / `cjk_pages` / `showoutput_diag`; `logs page_extent_probe` / `build_status`; `pdfinfo page_outline` / `pdf_diff_pages`; `qa qa_keys` |
| Visual judge | `pt.py render` | `render render_pages` (also renders `en` comparison PNGs once and writes md5 manifest) |
| Delivery & board | `pt.py deliver` / `board` | `qa wf_paper_qa deliver` + `qa_summary`, `qa board_update` |
| PDF / scan rebuild | — | `pt/rebuild/parts.py`; `rebuild/dump.py`, `fidelity.py`, `structure.py`, `textfix.py`, `probes.py` (see `pdf-rebuild.md`); `gates cite_keys` / `math_runs_compare` / `table_cells_compare`; `terms term_drift` / `pattern_counts` |

## Maintenance & Self-Check

```bash
python -I -X utf8 <S>/pt.py doctor     # Smoke tests + unit tests + CJK literal check + env info
ruff check <S>                         # Lint (line length 100; English code, CJK via \uXXXX)
```

When adding or modifying a tool in `pt/<family>.py`: keep the `def <tool>(argv: list[str]) -> int` signature, register it in `TOOLS` and the module docstring `Tools:` section, then run `pt.py doctor` and `ruff check <S>`.
