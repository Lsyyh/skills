"""Scaffold and preamble fixes for the zh/ translation build (paths and counts only).

Usage: python -I -X utf8 pt/scaffold.py <tool> [args...]
Tools:
    wire_zh_plain           Create the zh/ scaffold of a paper.
    fix_preamble_xelatex    Comment out preamble lines that pdflatex needs but XeLaTeX cannot use.
    fix_zh_acl              Adapt the zh scaffold of an ACL-template paper to XeLaTeX.
    fix_zh_pdfmeta          Set PDF title/author metadata from the zh title/author block.
    relax_floats            Relax LaTeX float parameters so floats share pages with text.
    relax_clearpage         Comment out a forced page break that strands an almost-empty page.
    arabic_section_numbers  Switch IEEEtran section numbering to the Arabic style.
    fig_ink_bbox            Report the ink bounding box of figure PDFs; optionally crop to it.
    set_fig_width           Set the width option of the includegraphics lines for named figures.
    fit_fig_width           Search a display width for one figure by recompiling.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import sys
from pathlib import Path

import fitz

# ---- wire_zh_plain (from wire_zh_plain.py) ----
BUILD_EXT = {".aux", ".log", ".out", ".xdv", ".fls", ".blg", ".synctex.gz"}
BUILD_NAMES = {"main.pdf", "main.fdb_latexmk"}


def skip_build(_dir, names):
    skip = []
    for name in names:
        root, ext = os.path.splitext(name)
        if name in BUILD_NAMES or (root == "main" and ext in BUILD_EXT):
            skip.append(name)
    return skip


def wire_zh_plain(argv: list[str]) -> int:
    """Create the zh/ scaffold of a paper.

    Usage: wire_zh_plain <paper_dir>
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 1:
        raise SystemExit("usage: wire_zh_plain.py <paper_dir>")
    paper_dir = os.path.abspath(argv[0])
    en_dir = os.path.join(paper_dir, "en")
    zh_dir = os.path.join(paper_dir, "zh")
    block_path = str(Path(__file__).resolve().parent.parent / "ctex_block.txt")
    if os.path.exists(zh_dir):
        raise SystemExit("zh/ already exists, refusing to overwrite: " + zh_dir)
    entry_en = os.path.join(en_dir, "main.tex")
    for path in (entry_en, block_path):
        if not os.path.exists(path):
            raise SystemExit("missing: " + path)

    shutil.copytree(en_dir, zh_dir, ignore=skip_build)
    entry_zh = os.path.join(zh_dir, "main.tex")

    with open(block_path, encoding="utf-8") as handle:
        block = handle.read().rstrip("\n")
    with open(entry_zh, encoding="utf-8", newline="") as handle:
        text = handle.read()
    if "Chinese (XeLaTeX) support" in text:
        raise SystemExit("zh entry already carries the Chinese support block")
    lines = text.split("\n")
    idx = next(
        (i for i, ln in enumerate(lines) if ln.startswith("\\documentclass")), None
    )
    if idx is None:
        raise SystemExit("documentclass not found in " + entry_zh)
    lines[idx + 1 : idx + 1] = block.split("\n")
    text = "\n".join(lines)
    with open(entry_zh, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)

    print("wired:", os.path.relpath(zh_dir, os.getcwd()).replace(os.sep, "/"))
    return 0


# ---- fix_preamble_xelatex (from fix_preamble_xelatex.py) ----
BEGIN = chr(92) + "begin{document}"
COMMENT = "%" + " "
PATTERNS = {
    "pdftex primitive": re.compile(r"^\s*\\pdf(infoomitdate|trailerid)\b"),
    "inputenc/fontenc": re.compile(
        r"^\s*\\usepackage(\[[^\]]*\])?\{(inputenc|fontenc)\}"
    ),
}


def fix_preamble_xelatex(argv: list[str]) -> int:
    """Comment out preamble lines that pdflatex needs but XeLaTeX cannot use.

    Usage: fix_preamble_xelatex <zh/main.tex>
    """
    path = Path(argv[0])
    raw = path.read_bytes()
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    lines = raw.decode("utf-8").split(newline.decode())
    end = next(i for i, line in enumerate(lines) if BEGIN in line)
    changed = 0
    for index, line in enumerate(lines[:end]):
        if line.lstrip().startswith("%"):
            continue
        for category, pattern in PATTERNS.items():
            if pattern.match(line):
                lines[index] = COMMENT + line
                changed += 1
                print(f"line {index + 1} commented out ({category})")
                break
    if changed:
        path.write_bytes(newline.decode().join(lines).encode("utf-8"))
    print(f"commented {changed} line(s)")
    return 0


# ---- fix_zh_acl (from fix_zh_acl.py) ----
BS = chr(92)
BEGIN_DOC = BS + "begin{document}"
COMMENT_OUT = {
    BS + "usepackage{times}",
    BS + "usepackage{inconsolata}",
    BS + "usepackage[T1]{fontenc}",
    BS + "usepackage[utf8]{inputenc}",
}
ACL_MARKER = BS + "zhmaketitle"
BIB_EN = "References" + BS + "@mkboth{References}{References}"
BIB_ZH = (
    "\u53c2\u8003\u6587\u732e"
    + BS
    + "@mkboth{\u53c2\u8003\u6587\u732e}{\u53c2\u8003\u6587\u732e}"
)
PATCH_LINES = [
    "% --- Chinese template patch (translation pipeline) ---",
    BS + "usepackage{etoolbox}",
    BS
    + "usepackage{needspace}"
    + BS
    + "newcommand{"
    + BS
    + "zhkeep}{"
    + BS
    + "needspace{4"
    + BS
    + "baselineskip}}",
    BS + "makeatletter",
    BS
    + "renewcommand{"
    + BS
    + "@makefntext}[1]{"
    + BS
    + "parindent 1em"
    + BS
    + "noindent"
    + BS
    + "hbox to 1.8em{"
    + BS
    + "hss"
    + BS
    + "@makefnmark}"
    + BS
    + "nolinebreak"
    + BS
    + "hspace{0.4em}#1}",
    BS
    + "begingroup"
    + BS
    + "linespread{1}"
    + BS
    + "selectfont"
    + BS
    + "global"
    + BS
    + "titlebox=11"
    + BS
    + "baselineskip"
    + BS
    + "endgroup",
    BS
    + "patchcmd{"
    + BS
    + "thebibliography}{"
    + BIB_EN
    + "}{"
    + BIB_ZH
    + "}{}{"
    + BS
    + "typeout{ZHPATCHFAILED-bib}}",
    BS
    + "newcommand{"
    + BS
    + "zhmaketitle}{"
    + BS
    + "begingroup"
    + BS
    + "linespread{0.84}"
    + BS
    + "selectfont"
    + BS
    + "maketitle"
    + BS
    + "endgroup}",
    BS + "makeatother",
]


def fix_zh_acl(argv: list[str]) -> int:
    """Adapt the zh scaffold of an ACL-template paper to XeLaTeX (prints counts only).

    Usage: fix_zh_acl <paper_dir>
    """
    sys.stdout.reconfigure(encoding="utf-8")
    paper = Path(argv[0])
    path = paper / "zh" / "main.tex"
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    lines = raw.decode("utf-8").split(newline)
    end = next(i for i, line in enumerate(lines) if line.strip() == BEGIN_DOC)

    status: list[str] = []
    for index in range(end):
        line = lines[index]
        if line.strip() in COMMENT_OUT:
            lines[index] = "% " + line
            status.append("commented")
        elif line.lstrip().startswith("%") and line.lstrip()[1:].strip() in COMMENT_OUT:
            status.append("already commented")
    print(
        f"preamble packages: {len(status)} line(s) ({', '.join(sorted(set(status)))})"
    )

    acl = next(
        (
            i
            for i, line in enumerate(lines[:end])
            if line.strip().startswith(BS + "usepackage[")
            and line.strip().endswith("]{acl}")
        ),
        None,
    )
    if acl is None:
        raise SystemExit("acl package line not found")
    if any(ACL_MARKER in line for line in lines):
        print("patch block: already present")
    else:
        lines[acl + 1 : acl + 1] = PATCH_LINES
        print(f"patch block: {len(PATCH_LINES)} line(s) inserted after line {acl + 1}")

    hits = [i for i, line in enumerate(lines) if line.strip() == BS + "maketitle"]
    if len(hits) == 1:
        lines[hits[0]] = BS + "zhmaketitle"
        print(f"maketitle: replaced at line {hits[0] + 1}")
    else:
        print(f"maketitle: {len(hits)} occurrence(s), left alone")

    path.write_bytes(newline.join(lines).encode("utf-8"))
    en_lines = len(
        (paper / "en" / "main.tex").read_bytes().decode("utf-8").split(newline)
    )
    print(f"lines: en {en_lines}, zh {len(lines)}, offset {len(lines) - en_lines}")
    return 0


# ---- fix_zh_pdfmeta (from fix_zh_pdfmeta.py) ----
PDFMETA_MARKER = BS + "hypersetup{pdftitle={"
ANCHOR = BS + "usepackage{needspace}"


def fix_zh_pdfmeta(argv: list[str]) -> int:
    """Set the PDF title and author metadata of the zh build from its title/author block.

    Usage: fix_zh_pdfmeta <paper_dir>
    """
    sys.stdout.reconfigure(encoding="utf-8")
    paper = Path(argv[0])
    path = paper / "zh" / "main.tex"
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    lines = raw.decode("utf-8").split(newline)
    present = [i for i, line in enumerate(lines) if PDFMETA_MARKER in line]

    title_line = next(line for line in lines if line.lstrip().startswith(BS + "title{"))
    title = title_line.strip()[len(BS + "title{") : -1]
    title = re.sub(r"\s*" + re.escape(BS + BS) + r"\s*", "", title)  # manual line break
    title = re.sub(BS + r"[A-Za-z]+\*?(?:\[[^\]]*\])?", "", title)
    title = re.sub(r"[{}]", "", title)
    title = re.sub(r"\s+", " ", title).strip()

    start = next(i for i, line in enumerate(lines) if line.strip() == BS + "author{")
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "}")
    block = newline.join(lines[start + 1 : end])
    block = re.sub(re.escape(BS) + r"textsuperscript\{[^{}]*\}", "", block)
    names = [
        cell.strip()
        for cell in re.findall(re.escape(BS + "textbf{") + r"([^{}]*)\}", block)
    ]
    names = [name for name in names if name]

    meta = (
        BS + "hypersetup{pdftitle={" + title + "},pdfauthor={" + ", ".join(names) + "}}"
    )
    if present:
        index = present[0] - 1
        lines[present[0]] = meta
    else:
        index = next(
            i for i, line in enumerate(lines) if line.strip().startswith(ANCHOR)
        )
        lines.insert(index + 1, meta)
    path.write_bytes(newline.join(lines).encode("utf-8"))
    print(
        f"pdf metadata: {'updated' if present else 'inserted'} after line {index + 1}; "
        f"title {len(title)} chars; authors {len(names)}; zh lines {len(lines)}"
    )
    return 0


# ---- relax_floats (from relax_floats.py) ----
RELAX_FLOATS_MARKER = (
    "% --- Float placement: let large floats share a page with text ---"
)
RELAX_FLOATS_BLOCK = [
    RELAX_FLOATS_MARKER,
    r"\renewcommand{\topfraction}{0.9}",
    r"\renewcommand{\textfraction}{0.07}",
    r"\renewcommand{\floatpagefraction}{0.8}",
]


def relax_floats(argv: list[str]) -> int:
    """Relax LaTeX float parameters in a zh/ entry so floats share pages with text.

    Usage: relax_floats <path-to-main.tex>
    """
    sys.stdout.reconfigure(encoding="utf-8")
    path = argv[0]
    with open(path, encoding="utf-8", newline="") as handle:
        text = handle.read()
    if RELAX_FLOATS_MARKER in text:
        print("already relaxed:", path)
        return 0
    lines = text.split("\n")
    start = next(
        (i for i, ln in enumerate(lines) if "Chinese (XeLaTeX) support" in ln), None
    )
    if start is None:
        raise SystemExit("Chinese support block not found in " + path)
    end = next(
        (
            i
            for i in range(start, len(lines))
            if lines[i].startswith(r"\setlength{\emergencystretch}")
        ),
        None,
    )
    if end is None:
        raise SystemExit("end of the Chinese support block not found in " + path)
    lines[end + 1 : end + 1] = RELAX_FLOATS_BLOCK
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write("\n".join(lines))
    print(f"relaxed floats in {path} (inserted after line {end + 1})")
    return 0


# ---- relax_clearpage (from qa/relax_clearpage.py) ----
def relax_clearpage(argv: list[str]) -> int:
    """Comment out the author's forced page break before the acknowledgments in zh/main.tex.

    Usage: relax_clearpage <zh/main.tex> <line_number>
    """
    sys.stdout.reconfigure(encoding="utf-8")
    path = Path(argv[0])
    number = int(argv[1])
    lines = path.read_text(encoding="utf-8").split("\n")
    target = lines[number - 1]
    if target.lstrip().startswith("%"):
        print("already commented")
        return 0
    if not target.startswith("\\clearpage"):
        print(f"line {number} is not a clearpage line")
        return 1
    lines[number - 1] = (
        "% " + target + " % zh: forced break removed (near-empty page in zh layout)"
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    print(
        "clearpage commented at line",
        number,
        "; clearpage left in file:",
        sum(1 for line in lines if line.startswith("\\clearpage")),
    )
    return 0


# ---- arabic_section_numbers (from arabic_section_numbers.py) ----
ARABIC_SECTIONS_MARKER = "% --- Section numbering: Arabic, as in the source PDF ---"
ARABIC_SECTIONS_BLOCK = [
    ARABIC_SECTIONS_MARKER,
    r"\renewcommand{\thesection}{\arabic{section}}",
    r"\renewcommand{\thesubsection}{\arabic{section}.\arabic{subsection}}",
    r"\renewcommand{\thesubsubsection}{\thesubsection.\arabic{subsubsection}}",
    r"\renewcommand{\thesubsectiondis}{\thesubsection.}",
    r"\renewcommand{\thesubsubsectiondis}{\thesubsection.\arabic{subsubsection}.}",
]
BEGIN_DOCUMENT = "\\begin{document}"
MARKER_HEAD = "% --- Section numbering"
RENEW_HEAD = "\\renewcommand{\\the"

ARABIC_SECTION_NUMBERS_DOC = """Switch IEEEtran section numbering to the Arabic style of a source paper.

Usage: python -I arabic_section_numbers.py <path-to-main.tex>

IEEEtran numbers sections with Roman numerals and subsections as "A." in the
heading and "II-A" in a cross reference; a conference submission whose PDF
shows "2.", "2.1.", "3.3.1." must keep that style in the rebuild. The class
defines the numbering commands at \\begin{document}, so plain renewals in the
preamble have no effect: the block is inserted right after \\begin{document}.
In conference mode the heading prints the "display" macros (\\thesectiondis,
\\thesubsectiondis, \\thesubsubsectiondis) while \\ref prints \\thesection and
friends, so both sets are renewed. Idempotent: an earlier block inserted by
this script is replaced.
Prints the file path only, never its content.
"""


def strip_old_block(lines: list[str]) -> list[str]:
    kept: list[str] = []
    skipping = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(MARKER_HEAD):
            skipping = True
        elif not stripped.startswith(RENEW_HEAD):
            skipping = False
        if not skipping:
            kept.append(line)
    return kept


def arabic_section_numbers(argv: list[str]) -> int:
    """Switch IEEEtran section numbering to the Arabic style of a source paper.

    Usage: arabic_section_numbers <path-to-main.tex>
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 1:
        raise SystemExit(ARABIC_SECTION_NUMBERS_DOC)
    path = argv[0]
    with open(path, encoding="utf-8", newline="") as handle:
        text = handle.read()
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = strip_old_block(text.split(newline))
    index = next(
        (i for i, line in enumerate(lines) if line.strip() == BEGIN_DOCUMENT), None
    )
    if index is None:
        raise SystemExit("begin{document} not found in " + path)
    lines[index + 1 : index + 1] = ARABIC_SECTIONS_BLOCK
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(newline.join(lines))
    print(f"Arabic section numbering set: {path}")
    return 0


# ---- fig_ink_bbox (from fig_ink_bbox.py) ----
PAD_DEFAULT = 2.0

FIG_INK_BBOX_DOC = """Report the ink bounding box of figure PDFs and, optionally, crop to it.

Usage:
    python -I fig_ink_bbox.py <fig.pdf> [<fig.pdf> ...]            (report only)
    python -I fig_ink_bbox.py --crop [--pad 2] <fig.pdf> [...]     (rewrite in place)

The ink box is the union of all text spans, vector drawings and images on
the first page. With --crop each file is replaced by a one-page PDF that
shows exactly that box plus `pad` points on every side (vector content is
kept vector). Prints page size, ink box and margins in points; no content.
"""


def ink_rect(page):
    rect = None
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") == 0:
            box = fitz.Rect(block["bbox"])
        else:
            box = fitz.Rect(block["bbox"])
        rect = box if rect is None else rect | box
    for drawing in page.get_drawings():
        box = fitz.Rect(drawing["rect"])
        if box.is_infinite or (box.width < 0.2 and box.height < 0.2):
            continue
        rect = box if rect is None else rect | box
    for info in page.get_image_info():
        box = fitz.Rect(info["bbox"])
        rect = box if rect is None else rect | box
    if rect is None:
        rect = fitz.Rect(0, 0, 0, 0)
    rect &= page.rect
    return rect


def process(path, crop, pad):
    doc = fitz.open(path)
    page = doc[0]
    box = ink_rect(page)
    size = page.rect
    margins = (box.x0 - size.x0, box.y0 - size.y0, size.x1 - box.x1, size.y1 - box.y1)
    name = Path(path).name
    print(
        f"{name:<12} page {size.width:.0f}x{size.height:.0f}  "
        f"ink {box.width:.0f}x{box.height:.0f} at ({box.x0:.0f},{box.y0:.0f})  "
        f"margins L{margins[0]:.0f} T{margins[1]:.0f} R{margins[2]:.0f} B{margins[3]:.0f}  "
        f"ink width {100 * box.width / size.width:.0f}% of page"
    )
    if not crop:
        doc.close()
        return
    clip = (box + (-pad, -pad, pad, pad)) & size
    out = fitz.open()
    new_page = out.new_page(width=clip.width, height=clip.height)
    new_page.show_pdf_page(new_page.rect, doc, 0, clip=clip)
    tmp = Path(path).with_name(Path(path).stem + ".cropped.pdf")
    out.save(str(tmp), garbage=4, deflate=True, use_objstms=0)
    out.close()
    doc.close()
    tmp.replace(path)


def fig_ink_bbox(argv: list[str]) -> int:
    """Report the ink bounding box of figure PDFs and, optionally, crop to it.

    Usage: fig_ink_bbox [--crop] [--pad N] <fig.pdf> [<fig.pdf> ...]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    args = argv
    crop = "--crop" in args
    pad = PAD_DEFAULT
    rest = []
    i = 0
    while i < len(args):
        if args[i] == "--pad":
            pad = float(args[i + 1])
            i += 2
            continue
        if args[i] != "--crop":
            rest.append(args[i])
        i += 1
    if not rest:
        raise SystemExit(FIG_INK_BBOX_DOC)
    for path in rest:
        process(path, crop, pad)
    return 0


# ---- set_fig_width (from set_fig_width.py) ----
LINE_RE = re.compile(r"\\includegraphics\[([^\]]*)\]\{([^}]*)\}")
WIDTH_RE = re.compile(r"width\s*=\s*[^,\]]+")

SET_FIG_WIDTH_DOC = """Set the width option of \\includegraphics for named figure files.

Usage: python -I set_fig_width.py <main.tex> <figN>=<width> [<figN>=<width> ...]

<width> is written without the backslash: `textwidth` means \textwidth,
`0.6textwidth` means 0.6\textwidth, `8cm` stays 8cm. Only the lines whose
\\includegraphics names the given file are touched; a file that is not used
exactly once is reported and left alone.
"""


def tex_width(width):
    return re.sub(
        r"(\d*\.?\d*)textwidth\b", lambda m: m.group(1) + "\\textwidth", width
    )


def set_fig_width(argv: list[str]) -> int:
    """Set the width option of \\includegraphics for named figure files.

    Usage: set_fig_width <main.tex> <figN>=<width> [<figN>=<width> ...]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) < 2:
        raise SystemExit(SET_FIG_WIDTH_DOC)
    path = argv[0]
    wanted = {}
    for spec in argv[1:]:
        name, _, width = spec.partition("=")
        wanted[name.strip()] = tex_width(width.strip())
    with open(path, encoding="utf-8", newline="") as handle:
        lines = handle.read().split("\n")
    hits = {name: 0 for name in wanted}
    for i, line in enumerate(lines):
        for match in LINE_RE.finditer(line):
            target = match.group(2).strip()
            stem = target.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            if stem not in wanted:
                continue
            hits[stem] += 1
            # A function replacement keeps the backslash of \textwidth intact:
            # a string replacement would read its \t as a tab escape.
            options = WIDTH_RE.sub(
                lambda _m, w=wanted[stem]: "width=" + w, match.group(1), count=1
            )
            lines[i] = (
                line[: match.start()]
                + f"\\includegraphics[{options}]{{{target}}}"
                + line[match.end() :]
            )
    changed = [name for name, n in hits.items() if n == 1]
    skipped = [name for name, n in hits.items() if n != 1]
    if skipped:
        raise SystemExit(f"not used exactly once, nothing written: {skipped}")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write("\n".join(lines))
    shown = path.replace("\\", "/")
    pairs = ", ".join(f"{n}={wanted[n]}" for n in changed)
    print(f"widths set in {shown}: {pairs}")
    return 0


# ---- fit_fig_width (from fit_fig_width.py) ----
PT_DIR = Path(__file__).resolve().parent

FIT_FIG_WIDTH_DOC = """Search a display width for one figure so nothing falls below the text block.

Usage: python -I fit_fig_width.py <paper_dir> <figN> <width> [<width> ...]

Each candidate is a fraction of \textwidth (e.g. 0.95). For every candidate
the script sets width=<fraction>\textwidth for that figure in zh/main.tex,
recompiles and runs the extent scan of wf_paper_qa.py (no page may carry text
below the text block). The first clean width is kept; when the current build
is already clean nothing changes, and when no candidate works the original
width is restored. Prints the width tried and the offending pages only.
"""


def _load(name):
    spec = importlib.util.spec_from_file_location(name, PT_DIR / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def current_width(entry, fig):
    text = Path(entry).read_text(encoding="utf-8")
    for match in LINE_RE.finditer(text):
        if match.group(2).strip().rsplit("/", 1)[-1].rsplit(".", 1)[0] == fig:
            width = WIDTH_RE.search(match.group(1))
            if not width:
                return ""
            # Normalized to the backslash-free form tex_width expects, e.g. "0.92textwidth".
            return (
                width.group(0).replace(" ", "").replace("width=", "").replace("\\", "")
            )
    return ""


def apply(entry, fig, width):
    wanted = tex_width(width)
    text = Path(entry).read_text(encoding="utf-8")
    lines = text.split("\n")
    done = False
    for i, line in enumerate(lines):
        for match in LINE_RE.finditer(line):
            if match.group(2).strip().rsplit("/", 1)[-1].rsplit(".", 1)[0] != fig:
                continue
            options = WIDTH_RE.sub(
                lambda _m: "width=" + wanted, match.group(1), count=1
            )
            lines[i] = (
                line[: match.start()]
                + f"\\includegraphics[{options}]{{{match.group(2)}}}"
                + line[match.end() :]
            )
            done = True
    if not done:
        raise SystemExit(f"figure {fig} not found in {entry}")
    Path(entry).write_text("\n".join(lines), encoding="utf-8", newline="")


def fit_fig_width(argv: list[str]) -> int:
    """Search a display width for one figure so nothing falls below the text block.

    Usage: fit_fig_width <paper_dir> <figN> <width> [<width> ...]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) < 3:
        raise SystemExit(FIT_FIG_WIDTH_DOC)
    qa = _load("qa")
    paper_dir, fig = Path(argv[0]).resolve(), argv[1]
    entry = qa.find_entry(str(paper_dir / "zh"))
    if entry is None:
        raise SystemExit("zh entry not found under " + str(paper_dir))
    original = current_width(entry, fig)
    print(f"current width: {original}")
    pdf = entry[:-4] + ".pdf"
    qa.compile_entry(entry)
    over = qa.extent_scan(pdf)
    print(f"current build: pages below the text block: {over}")
    if not over:
        return 0
    for width in argv[2:]:
        apply(entry, fig, width + "textwidth")
        qa.compile_entry(entry)
        stats = qa.parse_log(entry[:-4] + ".log")
        over = qa.extent_scan(pdf)
        print(
            f"width {width}: errors={stats['errors']}, pages below the text block: {over}"
        )
        if not over and stats["errors"] == 0:
            return 0
    apply(entry, fig, original)
    qa.compile_entry(entry)
    raise SystemExit(f"no candidate worked; restored width {original}")


TOOLS = {
    "wire_zh_plain": wire_zh_plain,
    "fix_preamble_xelatex": fix_preamble_xelatex,
    "fix_zh_acl": fix_zh_acl,
    "fix_zh_pdfmeta": fix_zh_pdfmeta,
    "relax_floats": relax_floats,
    "relax_clearpage": relax_clearpage,
    "arabic_section_numbers": arabic_section_numbers,
    "fig_ink_bbox": fig_ink_bbox,
    "set_fig_width": set_fig_width,
    "fit_fig_width": fit_fig_width,
}


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print(__doc__)
        return 0 if len(sys.argv) > 1 else 2
    tool = TOOLS.get(sys.argv[1])
    if tool is None:
        print(f"unknown tool {sys.argv[1]!r}; available: {', '.join(TOOLS)}")
        return 2
    return tool(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
