"""Line-range slices and tex-source scans of an en/zh paper pair (counts and masked text only).

Usage: python -I -X utf8 pt/slices.py <tool> [args...]
Tools:
    slice_file        Copy line ranges between en/ and the zh/ twin for parallel translation.
    line_check        Compare a translated tex file with its English source line by line.
    outline           Print a masked outline of a tex file (code tokens verbatim, prose masked).
    structure         Print the structural skeleton of tex files (commands and env names only).
    line_profile      Byte sizes and structural profile of en/main.tex line ranges.
    masked_lines      Masked structure of the PDF text lines at given page:y positions.
    leftover_en_scan  Scan zh/*.tex for lines that were left untranslated.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import fitz

# ---- slice_file (from qa/slice_file.py) ----
SLICE_FILE_DOC = """Line-range slices of one tex file for parallel translation (prints counts only).

Usage:
    python -I -X utf8 slice_file.py <paper_dir> extract|merge <relpath> <name> <first> <last> [<offset>]

extract copies lines <first>..<last> (1-based, inclusive) of <paper_dir>/<relpath>
to <paper_dir>/_work/en_<name>.tex (source) and lines <first+offset>..<last+offset>
of the zh/ twin of <relpath> to _work/zh_<name>.tex (the copy to translate; the
offset is the number of lines the zh preamble has in addition, default 0).
merge replaces exactly those zh lines with the lines of _work/zh_<name>.tex (the
line count must be unchanged and en_<name>.tex must still equal the current
source range). Line endings are preserved.
"""


def load(path: Path) -> tuple[list[str], str]:
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    return raw.decode("utf-8").split(newline), newline


def slice_file(argv: list[str]) -> int:
    """Line-range slices of one tex file for parallel translation (prints counts only).

    Usage: slice_file <paper_dir> extract|merge <relpath> <name> <first> <last> [<offset>]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) not in {6, 7} or argv[1] not in {"extract", "merge"}:
        raise SystemExit(SLICE_FILE_DOC)
    paper = Path(argv[0])
    mode, rel, name = argv[1], argv[2], argv[3]
    first, last = int(argv[4]), int(argv[5])
    offset = int(argv[6]) if len(argv) > 6 else 0
    work = paper / "_work"
    en_slice, zh_slice = work / f"en_{name}.tex", work / f"zh_{name}.tex"
    en_path = paper / "en" / rel
    zh_path = paper / "zh" / rel
    count = last - first + 1
    if mode == "extract":
        en_lines, en_nl = load(en_path)
        zh_lines, zh_nl = load(zh_path)
        en_slice.write_bytes(en_nl.join(en_lines[first - 1 : last]).encode("utf-8"))
        zh_slice.write_bytes(
            zh_nl.join(zh_lines[first - 1 + offset : last + offset]).encode("utf-8")
        )
        same = sum(
            1
            for a, b in zip(
                en_lines[first - 1 : last], zh_lines[first - 1 + offset : last + offset]
            )
            if a == b
        )
        print(
            f"extracted {name}: lines {first}-{last} of {rel} (zh lines {first + offset}-{last + offset}, "
            f"{count} lines, en {en_slice.stat().st_size} bytes, zh {zh_slice.stat().st_size} bytes); "
            f"identical en/zh lines {same}/{count}"
        )
        return 0
    en_lines, en_nl = load(en_path)
    zh_lines, zh_nl = load(zh_path)
    zh_new, _ = load(zh_slice)
    en_old, _ = load(en_slice)
    if en_nl != zh_nl:
        print(f"line ending differs: en {ord(en_nl[-1])}, zh {ord(zh_nl[-1])}")
    if len(zh_new) != count:
        raise SystemExit(f"slice has {len(zh_new)} lines, expected {count}")
    if en_lines[first - 1 : last] != en_old:
        raise SystemExit("the source range changed since extract; refusing to merge")
    if len(zh_lines) < last + offset:
        raise SystemExit(
            f"zh file has only {len(zh_lines)} lines, needs {last + offset}"
        )
    zh_lines[first - 1 + offset : last + offset] = zh_new
    zh_path.write_bytes(zh_nl.join(zh_lines).encode("utf-8"))
    print(
        f"merged {name}: {count} lines into zh side of {rel} (lines {first + offset}-{last + offset})"
    )
    return 0


# ---- line_check (from qa/line_check.py) ----
CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
LINE_CHECK_PATTERNS = {
    "math": re.compile(r"(?<!\\)\$\$.+?(?<!\\)\$\$|(?<!\\)\$.+?(?<!\\)\$", re.DOTALL),
    "cite": re.compile(r"\\cite[pt]?\*?(?:\[[^\]]*\])*\{([^}]*)\}"),
    "label": re.compile(r"\\label\{([^}]*)\}"),
    "ref": re.compile(r"\\(?:ref|autoref|cref|Cref|pageref)\{([^}]*)\}"),
    "graphics": re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{[^}]*\}"),
    "env": re.compile(r"\\(?:begin|end)\{[^}]*\}"),
    "digit": re.compile(r"\d+(?:[.,]\d+)*"),
    "url": re.compile(r"\\(?:url|href)\{[^}]*\}"),
    "texttt": re.compile(r"\\texttt\{[^{}]*\}"),
}


def strip_comments(line: str) -> str:
    return re.sub(r"(?<!\\)%.*$", "", line)


def line_check(argv: list[str]) -> int:
    """Compare a translated tex file with its English source line by line (counts, line numbers).

    Usage: line_check <en_tex> <zh_tex> <offset> <first_en_line> [<tail_extra>]

    zh line k+offset corresponds to en line k (preamble of zh is longer). Only lines
    from first_en_line on are compared (tail_extra = lines the zh file has in addition at its
    very end, e.g. a patch block). Checks per line: digits (as a multiset and
    in order), inline/display math tokens, cite keys, labels, refs, environment
    names, includegraphics arguments, brace balance; plus lines that still look
    like English prose and lines that have no Chinese or full-width character.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    en = Path(argv[0]).read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    zh = Path(argv[1]).read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    offset = int(argv[2])
    first = int(argv[3])
    tail_extra = int(argv[4]) if len(argv) > 4 else 0
    while en and en[-1] == "":
        en.pop()
    while zh and zh[-1] == "":
        zh.pop()
    print(
        f"lines en={len(en)} zh={len(zh)} (offset {offset}, compared from en line {first})"
    )
    expected = len(en) + offset + tail_extra
    if len(zh) != expected:
        print(f"LINE COUNT MISMATCH: expected zh length {expected}")
    report = {
        name: []
        for name in (
            "digit_multiset",
            "digit_order",
            "math",
            "cite",
            "label",
            "ref",
            "graphics",
            "env",
            "url",
            "texttt",
            "brace",
            "english_prose",
            "no_cjk",
        )
    }
    for index in range(first, min(len(en), len(zh) - offset) + 1):
        x = strip_comments(en[index - 1])
        y = strip_comments(zh[index - 1 + offset])
        raw_y = zh[index - 1 + offset]
        if not x.strip() or not raw_y.strip() or raw_y.lstrip().startswith("%"):
            continue
        for name, pattern in LINE_CHECK_PATTERNS.items():
            a = pattern.findall(x)
            b = pattern.findall(y)
            if name == "cite":
                a = [k.strip() for g in a for k in g.split(",")]
                b = [k.strip() for g in b for k in g.split(",")]
            if name == "digit":
                if Counter(a) != Counter(b):
                    report["digit_multiset"].append(index)
                elif a != b:
                    report["digit_order"].append(index)
                continue
            if a != b:
                report[name].append(index)
        if x.count("{") - x.count("}") != y.count("{") - y.count("}"):
            report["brace"].append(index)
        words = re.findall(
            r"[A-Za-z]{2,}",
            re.sub(r"\\[A-Za-z]+", " ", LINE_CHECK_PATTERNS["math"].sub(" ", y)),
        )
        if len(words) >= 6 and not CJK.search(y):
            report["english_prose"].append(index)
        if len(words) >= 3 and not CJK.search(y):
            report["no_cjk"].append(index)
    for name, lines in report.items():
        print(f"{name:<14} {len(lines)} {lines[:80]}")
    cjk = sum(1 for y in zh if CJK.search(y))
    print("zh lines with Chinese or full-width characters", cjk)
    hard = sum(
        len(report[k])
        for k in (
            "digit_multiset",
            "math",
            "cite",
            "label",
            "ref",
            "graphics",
            "env",
            "brace",
        )
    )
    print("hard mismatches", hard)
    return 1 if hard or len(zh) != expected else 0


# ---- outline (from qa/outline.py) ----
OUTLINE_KEEP_ARG = {
    "begin",
    "end",
    "usepackage",
    "RequirePackage",
    "documentclass",
    "input",
    "include",
    "bibliography",
    "bibliographystyle",
    "setmainfont",
    "setsansfont",
    "setmonofont",
    "label",
    "captionsetup",
    "floatname",
    "geometry",
    "newcolumntype",
}
TOKEN = re.compile(r"\\([A-Za-z]+)(\[[^\]]*\])?(\{[^{}]*\})?")


def outline_mask(segment: str) -> str:
    """Replace every letter run that is not a command name, and Chinese text, with placeholders."""
    segment = re.sub(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+", "\u4e2d", segment)
    return re.sub(r"(?<!\\)(?:[A-Za-z]+[ ]?)+", "w", segment)


def outline_line(line: str) -> str:
    parts = []
    pos = 0
    for match in TOKEN.finditer(line):
        parts.append(outline_mask(line[pos : match.start()]))
        name = match.group(1)
        if name in OUTLINE_KEEP_ARG and match.group(3) is not None:
            parts.append(match.group(0))
        else:
            parts.append("\\" + name + (match.group(2) or ""))
            if match.group(3) is not None:
                parts.append(outline_mask(match.group(3)))
        pos = match.end()
    parts.append(outline_mask(line[pos:]))
    return "".join(parts)


def outline(argv: list[str]) -> int:
    """Print a masked outline of a tex file: code tokens verbatim, prose masked (no body text).

    Usage: outline <tex> [<first> <last>]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    path = Path(argv[0])
    lines = path.read_text(encoding="utf-8").split("\n")
    first = int(argv[1]) if len(argv) > 1 else 1
    last = int(argv[2]) if len(argv) > 2 else len(lines)
    print("total lines", len(lines))
    for number, line in enumerate(lines, 1):
        if first <= number <= last:
            print(f"{number}\t{len(line)}\t{outline_line(line)}")
    return 0


# ---- structure (from qa/structure.py) ----
COMMAND = re.compile(r"\\([A-Za-z@]+)")
STRUCTURAL = {
    "section",
    "subsection",
    "subsubsection",
    "paragraph",
    "subparagraph",
    "appendix",
    "clearpage",
    "newpage",
    "pagebreak",
    "input",
    "include",
    "begin",
    "end",
    "includegraphics",
    "bibliography",
    "bibliographystyle",
    "captionof",
    "vspace",
    "hspace",
    "setlength",
    "resizebox",
    "adjustbox",
    "scalebox",
    "maketitle",
    "footnotetext",
    "balance",
    "twocolumngrid",
    "onecolumngrid",
}
STRUCTURE_KEEP_ARG = {
    "input",
    "include",
    "bibliography",
    "bibliographystyle",
    "begin",
    "end",
}
ARG = re.compile(r"\\([A-Za-z@]+)(?:\[[^\]]*\])?\{([^{}]*)\}")
COUNTED = (
    "cite",
    "citep",
    "citet",
    "citealp",
    "ref",
    "eqref",
    "cref",
    "Cref",
    "autoref",
    "pageref",
    "label",
    "footnote",
    "url",
    "href",
    "texttt",
    "textbf",
    "emph",
    "textit",
    "underline",
    "item",
    "caption",
    "revadd",
    "revchg",
)


def structure(argv: list[str]) -> int:
    """Structural skeleton of tex files: commands and environment names only, no prose.

    Usage: structure [--all] <tex> [<tex> ...]

    Per file: total lines, per-command counts, then one line per line that carries
    a structural command (line number, command names, environment names, the
    arguments of \\input / \\include / \\includegraphics / \\bibliography). Every
    other argument is dropped, so no body text reaches the output. With --all
    every non-empty line is listed with its length and command names.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    show_all = "--all" in argv
    paths = [Path(a) for a in argv if a != "--all"]
    for path in paths:
        raw = path.read_bytes()
        newline = "\r\n" if b"\r\n" in raw else "\n"
        lines = raw.decode("utf-8").split(newline)
        counts: Counter[str] = Counter()
        print(
            f"== {path.name}: {len(lines)} lines, crlf={newline == chr(13) + chr(10)}"
        )
        for number, line in enumerate(lines, 1):
            body = line.split("%")[0] if not line.lstrip().startswith("%") else ""
            for name in COMMAND.findall(body):
                if name in COUNTED:
                    counts[name] += 1
            tokens = []
            for match in ARG.finditer(body):
                name, arg = match.group(1), match.group(2)
                if name in STRUCTURE_KEEP_ARG:
                    tokens.append(f"\\{name}{{{arg}}}")
                elif name in STRUCTURAL:
                    tokens.append(f"\\{name}")
            for name in COMMAND.findall(body):
                if name in STRUCTURAL and not any(
                    t.startswith(f"\\{name}") for t in tokens
                ):
                    tokens.append(f"\\{name}")
            if tokens:
                print(f"{number}\tlen={len(line)}\t" + " ".join(tokens))
            elif show_all and line.strip() and not body:
                print(f"{number}\tlen={len(line)}\t%comment")
            elif show_all and line.strip():
                print(f"{number}\tlen={len(line)}")
        print("counts:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


# ---- line_profile (from qa/line_profile.py) ----
BS = chr(92)
LINE_PROFILE_RANGES = (
    ("title+authors", 50, 67),
    ("abstract", 68, 73),
    ("75-95", 75, 95),
    ("96-131", 96, 131),
    ("132-157", 132, 157),
    ("158-207", 158, 207),
    ("208-248", 208, 248),
    ("249-285", 249, 285),
    ("286-392", 286, 392),
    ("dead tail", 395, 657),
)
LINE_PROFILE_PATTERNS = {
    "m": re.compile(r"(?<!\\)\$\$.+?(?<!\\)\$\$|(?<!\\)\$.+?(?<!\\)\$", re.DOTALL),
    "c": re.compile(BS + BS + r"cite[pt]?\*?(?:\[[^\]]*\])*\{([^}]*)\}"),
    "r": re.compile(BS + BS + r"(?:ref|autoref|cref|Cref|pageref|eqref)\{[^}]*\}"),
    "l": re.compile(BS + BS + r"label\{[^}]*\}"),
    "t": re.compile(BS + BS + r"texttt\{[^{}]*\}"),
    "v": re.compile(BS + BS + r"verb\*?."),
    "f": re.compile(BS + BS + r"footnote\{"),
    "q": re.compile(BS + BS + r"(?:begin|end)\{(?:quote|verbatim|alltt)\}"),
    "e": re.compile(BS + BS + r"(?:begin|end)\{[^}]*\}"),
}


def line_profile(argv: list[str]) -> int:
    """Byte sizes and structural profile of en/main.tex line ranges (no text).

    Usage: line_profile <paper_dir> [<first> <last>]

    Prints byte sizes of fixed line ranges (for slicing decisions) and, for the
    lines first..last (default 50..394), one row per non-empty, non-comment line:
    line number, bytes, and counters -- m: inline/display math tokens, c: cite
    keys, r: refs, l: labels, t: \\texttt, v: \\verb, f: footnotes, &: tabular
    cells, e: environment boundaries, q: quote/verbatim boundaries, b: brace
    balance. No text is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    paper = Path(argv[0])
    lines = (paper / "en" / "main.tex").read_text(encoding="utf-8").split("\n")
    first = int(argv[1]) if len(argv) > 1 else 50
    last = int(argv[2]) if len(argv) > 2 else 394
    print("== byte sizes of en line ranges")
    for name, a, b in LINE_PROFILE_RANGES:
        print(
            f"{name:<14} {a:>4}-{b:<4} "
            f"{sum(len(x.encode('utf-8')) + 1 for x in lines[a - 1 : b]):>7} bytes"
        )
    print(f"== per-line profile {first}-{last}")
    for number in range(first, last + 1):
        line = lines[number - 1]
        if not line.strip() or line.lstrip().startswith("%"):
            continue
        cells = []
        for key, pattern in LINE_PROFILE_PATTERNS.items():
            hits = pattern.findall(line)
            if key == "c":
                hits = [k for g in hits for k in g.split(",")]
            if hits:
                cells.append(f"{key}{len(hits)}")
        ampersands = line.count("&") - line.count(BS + "&")
        if ampersands:
            cells.append(f"&{ampersands}")
        balance = line.count("{") - line.count("}")
        if balance:
            cells.append(f"b{balance:+d}")
        print(f"{number:>4} {len(line.encode('utf-8')):>5} " + " ".join(cells))
    return 0


# ---- masked_lines (from qa/masked_lines.py) ----
def masked_lines_mask(text: str) -> str:
    text = re.sub(r"[A-Za-z]", "a", text)
    return re.sub(r"[\u4e00-\u9fff]", "C", text)


def masked_lines(argv: list[str]) -> int:
    """Masked structure of the text lines at given positions (letters masked, no readable text).

    Usage: masked_lines <pdf> <page>:<y0> [<page>:<y0> ...]

    Prints for each requested position the text line whose bbox top is nearest to
    y0 on that page, with every Latin letter replaced by "a", every CJK ideograph
    by "C" and all other characters kept, so that only punctuation, digits, word
    lengths and the class pattern are visible. Coordinates and font names only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    doc = fitz.open(Path(argv[0]))
    for arg in argv[1:]:
        pno, y0 = (int(v) for v in arg.split(":"))
        best = None
        for block in doc[pno - 1].get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                if best is None or abs(line["bbox"][1] - y0) < abs(
                    best["bbox"][1] - y0
                ):
                    best = line
        text = "".join(span["text"] for span in best["spans"])
        fonts = sorted({span["font"][:14] for span in best["spans"]})
        print(f"p{pno} y={best['bbox'][1]:.1f} x0={best['bbox'][0]:.1f} fonts={fonts}")
        print("   " + masked_lines_mask(text))
    return 0


# ---- leftover_en_scan (from leftover_en_scan.py) ----
LEFTOVER_EN_SCAN_DOC = """Scan zh/*.tex for lines that were left untranslated.

Usage:
    python -I leftover_en_scan.py <paper_dir> [--detail <report.txt>]

A zh line is suspect when the byte-identical line (after stripping the
newline) also appears in the matching en/ file, the line looks like
English prose (two or more alphabetic words of length >= 3), it
contains no CJK or fullwidth character, and it is not a comment, a
key/path-only macro line, a bibliography entry, or a line inside
verbatim/listing/math/bibliography blocks.

Details go one per line to --detail ("zh/<file>.tex:<line>: preview",
preview capped at 80 chars); stdout prints counts only. Exit 1 when
suspects were found.
"""
WORD = r"[A-Za-z]{3,}"
CJK_OR_FULLWIDTH = r"[\u4e00-\u9fff\uff00-\uffef\u3000-\u303f]"
SKIP_ENVS = {
    "verbatim",
    "lstlisting",
    "minted",
    "alltt",
    "thebibliography",
    "filecontents",
    "filecontents*",
    "comment",
    "CJKverbatim",
}
MATH_ENVS = {
    "equation",
    "equation*",
    "align",
    "align*",
    "alignat",
    "alignat*",
    "gather",
    "gather*",
    "multline",
    "multline*",
    "eqnarray",
    "eqnarray*",
    "math",
    "displaymath",
    "flalign",
    "flalign*",
}
# Macro lines whose brace payload is a key/path/format, never prose.
KEY_MACROS = {
    "label",
    "ref",
    "eqref",
    "cref",
    "Cref",
    "autoref",
    "pageref",
    "cite",
    "citep",
    "citet",
    "citealp",
    "citeauthor",
    "citeyear",
    "includegraphics",
    "input",
    "include",
    "usepackage",
    "requirepackage",
    "documentclass",
    "bibliography",
    "bibliographystyle",
    "setlength",
    "addtolength",
    "newcommand",
    "renewcommand",
    "providecommand",
    "def",
    "let",
    "newenvironment",
    "renewenvironment",
    "newtheorem",
    "hspace",
    "vspace",
    "phantom",
    "hphantom",
    "vphantom",
    "rule",
    "color",
    "textcolor",
    "rowcolor",
    "columncolor",
    "arraystretch",
    "tabcolsep",
    "captionsetup",
    "setcounter",
    "addtocounter",
    "numberwithin",
    "graphicspath",
    "urlstyle",
    "titleformat",
}


def is_key_macro_only(stripped: str) -> bool:
    """True for lines that only carry keys, paths or spacing parameters."""
    if not stripped.startswith("\\"):
        return False
    name = stripped[1:].split("{", 1)[0].split("[", 1)[0].strip()
    name = name.rstrip("*")
    if name in KEY_MACROS:
        return True
    # Pure graphics/format lines such as \centering, \small, \hfill.
    return (
        name.isalpha()
        and len(name) <= 12
        and "{" not in stripped
        and "$" not in stripped
    )


def scan_file(zh_path: Path, en_path: Path | None) -> list[tuple[int, str]]:
    if en_path is None or not en_path.exists():
        return []
    en_lines = {
        line.rstrip("\r\n")
        for line in en_path.read_text(encoding="utf-8", errors="replace").splitlines()
    }
    suspects: list[tuple[int, str]] = []
    skip_depth = 0
    math_depth = 0
    in_body = False
    for number, raw in enumerate(
        zh_path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
    ):
        line = raw.rstrip("\r\n")
        if not in_body:
            if "\\begin{document}" in line:
                in_body = True
            else:
                continue  # preamble: package/format code, never prose
        stripped = line.strip()
        begin = stripped.startswith("\\begin{")
        end = stripped.startswith("\\end{")
        if skip_depth == 0 and math_depth == 0:
            if begin:
                env = stripped[7:].split("}", 1)[0].strip()
                if env in SKIP_ENVS:
                    skip_depth = 1
                    continue
                if env in MATH_ENVS:
                    math_depth = 1
                    continue
            elif end:
                # \end of an env we did not enter: ignore.
                continue
        else:
            if begin:
                env = stripped[7:].split("}", 1)[0].strip()
                if env in SKIP_ENVS:
                    skip_depth += 1
                elif env in MATH_ENVS:
                    math_depth += 1
                continue
            if end:
                env = stripped[5:].split("}", 1)[0].strip()
                if env in SKIP_ENVS:
                    skip_depth -= 1
                elif env in MATH_ENVS:
                    math_depth -= 1
                continue
        if skip_depth > 0 or math_depth > 0:
            continue
        if stripped.startswith("%"):
            continue
        if "http://" in line or "https://" in line or "\\url{" in line:
            continue
        if "\\bibitem" in line:
            continue
        words = re.findall(WORD, line)
        if len(words) < 2:
            continue
        if re.search(CJK_OR_FULLWIDTH, line):
            continue
        if is_key_macro_only(stripped):
            continue
        if line in en_lines:
            suspects.append((number, stripped[:80]))
    return suspects


def leftover_en_scan(argv: list[str]) -> int:
    """Scan zh/*.tex for lines that were left untranslated.

    Usage: leftover_en_scan <paper_dir> [--detail <report.txt>]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=LEFTOVER_EN_SCAN_DOC)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--detail", type=Path, default=None)
    options = parser.parse_args(argv)

    paper_dir = options.paper_dir.resolve()
    zh_root = paper_dir / "zh"
    en_root = paper_dir / "en"
    detail_path = (
        options.detail.resolve()
        if options.detail
        else paper_dir / "_work" / "leftover_detail.txt"
    )
    detail_path.parent.mkdir(parents=True, exist_ok=True)

    report_lines: list[str] = []
    files_scanned = 0
    for zh_path in sorted(zh_root.rglob("*.tex")):
        rel = zh_path.relative_to(zh_root)
        en_path = en_root / rel
        files_scanned += 1
        for number, preview in scan_file(zh_path, en_path):
            report_lines.append(f"zh/{rel.as_posix()}:{number}: {preview}")

    detail_path.write_text(
        "\n".join(report_lines) + ("\n" if report_lines else ""), encoding="utf-8"
    )
    result = {
        "ok": len(report_lines) == 0,
        "suspectLines": len(report_lines),
        "filesScanned": files_scanned,
        "detail": str(detail_path),
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if not report_lines else 1


TOOLS = {
    "slice_file": slice_file,
    "line_check": line_check,
    "outline": outline,
    "structure": structure,
    "line_profile": line_profile,
    "masked_lines": masked_lines,
    "leftover_en_scan": leftover_en_scan,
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
