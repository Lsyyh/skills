# LaTeX Templates: XeLaTeX Patches & Layout Fixes

After running `pt/scaffold.py wire_zh_plain` and before translating, apply template-specific patches. Inspect the preamble safely with `pt/slices.py outline <P>/en/main.tex` first. **Rule**: put patches in the `zh/` preamble (right after the relevant package) and avoid editing original `.sty`/`.cls` files (except bundled local copies). Write `\typeout{ZHPATCHFAILED-<name>}` in every `\patchcmd` failure branch and confirm log count is 0.

`<S>` = skill `scripts/` directory.

## Quick Reference

| Template (fingerprint) | Script | Required Patches | Common Layout Issues |
| --- | --- | --- | --- |
| ACL / EMNLP (`acl.sty`, `\usepackage[preprint]{acl}`, 11pt 2-col A4) | `pt/scaffold.py fix_zh_acl` + `fix_zh_pdfmeta` | titlebox reset, bibliography heading, footnote spacing, title linespread, PDF metadata | stretched empty shell (ignore); dead text / `acl_lualatex.tex` |
| ICML (`icml*.sty`, 1-col) | manual | `\fnum@figure`/`\fnum@table`, Abstract heading | do **not** add `\defaultfontfeatures` |
| CVPR (`cvpr.sty`, 10pt 2-col, multi-file) | `pt/scaffold.py fix_preamble_xelatex` + manual | `times` in sty, `fontenc` in `preamble.tex`, Abstract, Supplementary heading, subsection weight | non-bold headings (silent defect) |
| MIDL / JMLR (`midl.cls` → `jmlr`) | `pt/scaffold.py fix_preamble_xelatex` + 4× `\patchcmd` | Abstract, Keywords, Acknowledgements, Appendix prefix | `structureEqual=false` / `overPages=[1]` on shell are inherent |
| LNCS (`llncs.cls`) | manual | renew `\abstractname`/`\keywordname` | `\raggedbottom`; caption uses period (`表N.`) |
| AAAI (`aaai*.sty`) | manual | `\RequirePDFTeX` guard, `\pdfinfo` stub | — |
| Google / DeepMind (`googlecloud.cls`) | manual | reset `Extension=.otf`, second `inputenc`/`fontenc`, `flushend`/`balance`, `\hl` | inflated page count signals font fallback |
| TMLR / tight `fancyhdr` footers | — | — | `overPages` false positive on all pages; copy manually |
| Self-built baseline (`article`: ACM, Nature, IEEEtran) | see `pdf-rebuild.md` | caption names, `\refname`, section numbering | do not use `acmart` |

## ACL (`acl.sty`)

Run `python -I -X utf8 <S>/pt/scaffold.py fix_zh_acl <P>`, then `fix_zh_pdfmeta <P>` (both idempotent):

1. Comments out `times`, `inconsolata`, `[T1]{fontenc}`, `[utf8]{inputenc}` (missing U+2019/U+2013 or errors under XeLaTeX).
2. Inserts the patch block **after** `\usepackage[...]{acl}` so all lines from `\title` onward share a fixed offset: 11 (ctex) + 9 (patch) + 1 (metadata) = **offset 21**.
3. `\begingroup\linespread{1}\selectfont\global\titlebox=11\baselineskip\endgroup`: `acl.sty` evaluates `\titlebox` after `ctex` raises linespread to 1.3 (inflating the title box by ~45pt). `\global` is mandatory because `\setlength` inside a group is local.
4. `\patchcmd{\thebibliography}{References\@mkboth{References}{References}}{参考文献\@mkboth{参考文献}{参考文献}}`: match the full string including `\@mkboth` or the patch silently fails.
5. `\renewcommand{\@makefntext}[1]{\parindent 1em\noindent\hbox to 1.8em{\hss\@makefnmark}\nolinebreak\hspace{0.4em}#1}`: adds readability gap after the footnote number.
6. `\zhmaketitle` = `\begingroup\linespread{0.84}\selectfont\maketitle\endgroup`: prevents the title block from colliding with the abstract heading.
7. `\hypersetup{pdftitle={…},pdfauthor={…}}`: restores PDF metadata dropped when ACL redefines `\maketitle` in `\AtBeginDocument`.
8. Defines `\usepackage{needspace}\newcommand{\zhkeep}{\needspace{4\baselineskip}}` to hide digits from line-level numeric parity checks when preventing orphaned bold labels.

Visual-judge conventions: abstract sits at the **top of column 1 on page 1**; `\cite` behaves as `\citep` (half-width parentheses); section `\large\bfseries` (12pt), subsection `\normalsize\bfseries` (11pt); baked-in English inside vector figures; author-forced page breaks may leave blank columns/pages (verify against EN). Diagnose vertical boxes with `pt/layout.py showoutput_diag <P> en|zh`.

## ICML (`icml*.sty`)

- Single column; `.sty` hard-defines `\fnum@figure`/`\fnum@table` after `caption`, so `\figurename`/`\captionsetup` fail → `\makeatletter\def\fnum@figure{图~\thefigure}\def\fnum@table{表~\thetable}\makeatother`.
- Patch hardcoded Abstract heading: `\patchcmd{\abstract}{\large\bf Abstract}{\large\bf 摘要}{}`.
- `\pdfoutput` is guarded and `times` does not load `fontspec` — do **not** write `\defaultfontfeatures` (triggers undefined control sequence).

## CVPR (`cvpr.sty`)

- Comment out `\RequirePackage{times}` in the `zh/` copy of `cvpr.sty`.
- Comment out `[T1]{fontenc}` in `preamble.tex` separately (`fix_preamble_xelatex` only edits `main.tex`).
- Patch hardcoded `\abstract` (`\centerline{\large\bf Abstract}`) and `\maketitlesupplementary` (“Supplementary Material”) with `etoolbox` `\patchcmd` + `\typeout` on failure.
- **Subsection headings use raw TeX fonts** (`{\elvbf}`/`\tenbf`), leaving Chinese titles in regular weight (silent defect) → `\patchcmd{\cvprsubsection}{\elvbf}{\normalfont\fontsize{11}{12}\selectfont\bfseries}{}{…}`. Instruct visual judges to verify full-line bold headings at 3× zoom.
- Multi-file layouts (`main.tex` + `preamble.tex` + `sec/*.tex`): slice per file; compute line offsets per file and pass `<tail_extra>` to `line_check`.

## MIDL / JMLR (`midl.cls` → `jmlr.cls`)

- `fix_preamble_xelatex` inserts 11 ctex lines + 6 patch lines in `main.tex` (`zh = en + 17`).
- Patch four hardcoded strings with `\makeatletter\patchcmd`: `\large\bfseries Abstract\par`, `Keywords:`, `\acks` → `\section*{Acknowledgments}`, and `\presectionnum{Appendix~}` (patch `\appendix`, not `\artappendix`).
- Section numbers remain Arabic; captions use half-width colon (`图 N: …`); keep headers and p1 copyright in English.
- Shell QA inherently reports `structureEqual=false` (`\section*{` patch string) and `overPages=[1]` (copyright line).
- If an author-hardcoded `\clearpage` before acknowledgements/references creates a nearly empty page after Chinese reflow, comment it out in place (preserving line alignment). Keep `\clearpage` before appendices.

## LNCS (`llncs.cls`)

- Directly `\renewcommand` `\abstractname` and `\keywordname` (no `\patchcmd` needed).
- Uses bundled `main.bbl` if present, otherwise runs `bibtex`. Keep `hyperref` omitted if EN omits it.
- **`\flushbottom` stretch**: add `\raggedbottom` in the `zh/` preamble to eliminate huge gaps (~60pt) between headings and first paragraphs.
- Native caption format uses a period (`表N.` matching `Table 1.`); specify this in `JUDGE_GUIDE.md`.

## AAAI (`aaai*.sty`)

- Preload `\RequirePackage{iftex}` **before** `\let\RequirePDFTeX\relax` (otherwise the package reloads `iftex` and restores the guard).
- Stub out pdftex-only `\pdfinfo`: `\providecommand{\pdfinfo}[1]{}`.

## Google / DeepMind (`googlecloud.cls`)

1. Reset XCharter's global `Extension=.otf` with `\defaultfontfeatures{Ligatures=TeX}` **before** loading `ctex`.
2. **Hidden second `inputenc`/`fontenc`**: resets TU encoding to T1/Latin Modern and balloons page count (e.g. 144 vs 30 pages with 0 errors). Search the entire preamble with `grep -n usepackage`.
3. Remove pdftex primitives (`\pdfinfoomitdate`, `\pdftrailerid`) and comment out `\addto\captionsenglish` after dropping `babel`.
4. Comment out `flushend`/`balance` (can emit endless nearly blank trailing pages under XeLaTeX).
5. Replace `soul` `\hl{}` with `\textcolor{…}{…}` (`\hl` drops leading syllables silently under XeLaTeX).
6. Add `\clearpage` where needed if `Stationary wrapfigure forced to float` silently drops a figure.
7. Check whether the abstract lies before `\begin{document}` or conclusion is inlined in `main.tex`, and include them in translation scope.
8. Localize `\let\clearpage\relax` via `\begingroup…\endgroup` so the final page is emitted; `caption_compare` may pass vacuously (0 vs 0), so verify captions separately.

## General Font & Encoding Rules

- Insert `\usepackage[UTF8]{ctex}` after `\documentclass`; remove/comment `[utf8]{inputenc}`, `[T1]{fontenc}`, and `\pdfoutput=1`.
- For `newtxtext` `.otf` pollution / missing FangSong lookup: `\usepackage[UTF8,fontset=none]{ctex}` and load `SimSun` etc. manually (`\setmonofont{Courier New}` for bold mono).
- Hardcoded English labels in custom `.sty`/local `.cls` copies can be edited directly on the `zh/` copy.

## Template-Independent Layout Fixes

| Symptom | Fix |
| --- | --- |
| Tall appendix `[t]` table deferred to end leaving blank page | Change specifier to `[!t]`; use `[tp]` for body floats (never `[p]` alone) |
| Small trailing 1-col table pushed to a float page | Use `[!htb]` + `\setcounter{dbltopnumber}{3}` + `\renewcommand{\dbltopfraction}{0.9}` |
| Over-tall large table colliding with page number | Add `\footnotesize` inside `tabular` (less invasive than `longtable`) |
| Figure + long caption exceeds `\textheight` | Scale proportionally: `new_w = old_w * (textheight - cap_h - 26pt) / img_h` (≤2 rounds; pass if `cap_y <= body_bottom + 2pt`) |
| `wrapfigure` clipped at page bottom | Move the block earlier/later in source to start near a page top |
| `\newline` right after Chinese character errors in xeCJK | Separate with `{}` |
| `lstinputlisting` inside `figure[!p]` overflows footer | Replace float with `\captionof{figure}` + `minipage` |
| Long `\texttt{…}` overflows column margin | Insert `\allowbreak` inside the token |
| Overfull boxes from long proper names + `~\cite` | `\setlength{\emergencystretch}{3em}` |
| `\href` target with placeholder spaces crashes `xdvipdfmx` | Fix or strip invalid target |
| `cleveref` conjunctions leave English `"and"` | `\AtBeginDocument{\renewcommand{\crefpairconjunction}{和}…}`; rewrite multi-range `\Cref` as `表~\ref{a}--\ref{c}` after checking `.aux` order |
| `hyperref` `\figureautorefname`/`\tableautorefname` ignored | Wrap in `\AtBeginDocument`; override hardcoded `\captionsetup{figurename=图,tablename=表}` in preamble |
| `amsthm` note parentheses stay half-width | Define a custom `theoremstyle` |
| Consecutive full-width punctuation in inline headings stretched | Wrap heading in `\mbox{}` |
| `\xspace` macro before `）` causes line-start punctuation | Wrap locally with `\mbox{\ourmodel）}` or configure `\xspaceaddexceptions` |
| Negative `\vspace{-1\baselineskip}` pulls caption onto table | Delete negative vspace in `zh/` and disclose in delivery report |
| Bare URL stretches justified paragraph | Load `\usepackage{xurl}` after `hyperref` (disable if DOI wraps awkwardly) |
| Oversized `tcolorbox` | Add `\tcbset{breakable}` in preamble |
| Wide table overflows under `ctex` metrics | Wrap in `\resizebox{\textwidth}{!}{…}` |
| `\textpm` + T1 fontenc throws `Cannot use XeTeXglyph` | Remove or replace with math `$\pm$` |
| `algorithm` + `algpseudocode` labels stay English | `\floatname{algorithm}{算法}` (after package) + `输入:/输出:` |

## Self-Built Baselines (No-Source Route)

- **ACM `sigconf`**: approximate with `\documentclass[11pt,twocolumn]{article}` + `geometry` (do not use `acmart`); transcribe copyright/CCS/Reference Format blocks verbatim.
- **Nature / Springer**: single-column `article` + `booktabs`; remove duplicate handwritten `\section*{References}` before `thebibliography`.
- **IEEEtran-style PDFs**: match source Arabic numbering via `pt/scaffold.py arabic_section_numbers`; format table captions above `tabular` as `表N …`.
- **ICML PDF-only**: use official `icml*.sty` (or `article + geometry`) with Times New Roman.
