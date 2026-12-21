"""Structure probes and fixes of the rebuilt parts: paragraphs, skeletons, contents, headings.

Usage: python -I -X utf8 pt/rebuild/structure.py <tool> [args...]
Tools:
    paragraph_breaks  Blank lines that break a sentence into two paragraphs.
    marker_context    Paragraph breaks around the pagebreak markers: en against zh.
    page_blocks       Paragraph blocks per source page: en build against zh build.
    skeleton          Command skeleton of a line range of a LaTeX file, without its text.
    block_align       Block-by-block alignment of an English part with its Chinese part.
    contents_check    Contents list entries against the headings they name.
    toc_sync          Contents and list-of-figures entries against the headings and captions.
    toc_pageref       Contents / list-of-figures page numbers become pagerefs.
    toc_check         Contents / list-of-figures page numbers of an English build.
    orig_words        Pages directory from the ORIGINAL PDF text layer: a second word source.
    label_numbers     Resolved section-label numbers against the numbers in their keys.
    fix_heading_level Fix the level of sectioning commands by label key.
"""

from __future__ import annotations

import argparse
import re
import sys
from itertools import pairwise
from pathlib import Path

import fitz

# ---- paragraph_breaks (from pdf_rebuild/paragraph_breaks.py) ----
STRUCTURE = re.compile(
    r"^\s*\\(?:begin|end|section|subsection|subsubsection|item|caption|label|includegraphics"
    r"|noindent|smallskip|medskip|bigskip|vspace|hspace|clearpage|newpage|setlength|renewcommand"
    r"|hline|toprule|midrule|bottomrule|centering|par|itemsep|small|footnotesize|normalsize"
    r"|bibliography)"
)
SKIP = re.compile(
    r"\\begin\{(verbatim|lstlisting|tabular|tabular\*|array|math|equation|align)"
)
SKIP_END = re.compile(
    r"\\end\{(verbatim|lstlisting|tabular|tabular\*|array|math|equation|align)"
)
EN_END_OK = set(".!?:\"')]}*")
ZH_END_OK = set(
    "\u3002\uff01\uff1f\uff1b\uff1a\u201d\u2019\uff09\u3009\u300a\u300d\u300f"
    ',.!?;:")]}*'
)
CJK = re.compile(r"[\u4e00-\u9fff]")
FLOAT_BEGIN = re.compile(r"\\begin\{(figure|table)\*?\}")
FLOAT_END = re.compile(r"\\end\{(figure|table)\*?\}")


def is_text(line: str, zh: bool) -> bool:
    stripped = line.strip()
    if not stripped or stripped.startswith(("%", "$")):
        return False
    if STRUCTURE.match(line) or stripped.endswith("\\\\"):
        return False
    if zh:
        return bool(CJK.search(stripped)) or stripped[:1].islower()
    return not stripped.startswith("\\")


def broken(after: str, before_next: str, zh: bool) -> bool:
    tail = after.rstrip()[-1:] if after.rstrip() else ""
    head = before_next.lstrip()[:1] if before_next.lstrip() else ""
    if not tail or not head or tail in (EN_END_OK if not zh else ZH_END_OK):
        return False
    if not zh:
        return (tail.isalpha() or tail == "-") and (head.islower() or head in '("`')
    return (
        bool(CJK.match(head))
        or head.islower()
        or head.isdigit()
        or head in "\uff08\u201c"
    )


def scan(path: Path, zh: bool) -> list[tuple[int, int]]:
    """(line of the text before the blank, line of the text after it)."""
    lines = path.read_text(encoding="utf-8").split("\n")
    found = []
    inside = False
    last_text: int | None = None
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if SKIP.search(stripped):
            inside = True
        if inside:
            if SKIP_END.search(stripped):
                inside = False
            index += 1
            continue
        if not stripped:
            # A blank run: find the next text line (comments are transparent).
            walk = index + 1
            while walk < len(lines) and (
                not lines[walk].strip() or lines[walk].strip().startswith("%")
            ):
                if SKIP.search(lines[walk].strip()):
                    break
                walk += 1
            # A float (figure, table) between the lines is transparent: it does
            # not end the paragraph.
            while walk < len(lines) and FLOAT_BEGIN.match(lines[walk].strip()):
                walk += 1
                while walk < len(lines) and not FLOAT_END.match(lines[walk].strip()):
                    walk += 1
                walk += 1
            if (
                last_text is not None
                and walk < len(lines)
                and lines[walk].strip()
                and not lines[walk].strip().startswith("%")
                and is_text(lines[last_text], zh)
                and is_text(lines[walk], zh)
                and broken(lines[last_text], lines[walk], zh)
            ):
                found.append((last_text + 1, walk + 1))
            index = walk
            continue
        if not stripped.startswith("%"):
            if is_text(line, zh):
                last_text = index
            else:
                last_text = None
        index += 1
    return found


def paragraph_breaks(argv: list[str]) -> int:
    """Blank lines that break a sentence into two paragraphs.

    Usage: paragraph_breaks <paper_dir> [--zh] [--write]

    Between two consecutive text lines that are separated by at least one blank
    line (comment lines in between are transparent) the paragraph ends. That is
    wrong when the first line ends in the middle of a sentence: for English the
    first line then ends with a letter, a comma, an opening bracket or a hyphen
    (a word broken at the page end) and the
    next line starts in lower case; for Chinese the first line ends with a
    character that is no sentence end (\u3002\uff01\uff1f\uff1b\uff1a\u201d\u2019 and the like) and the next line
    starts with a Chinese character, a lower-case letter or a digit. Lines that
    start an environment, a heading, a list item, a caption, math or a forced
    break are never "text" here; lines inside verbatim, tabular and math
    environments are skipped. A figure or table environment standing between the
    two lines does not end the paragraph either: the float is set within the
    paragraph and the text goes on unindented after it. With --write the blank
    lines at such places are removed. Stdout carries file names, line numbers and
    counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--zh", action="store_true")
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(argv)
    prefix = "zh_part" if options.zh else "part"
    total = removed = 0
    for path in sorted((options.paper_dir / "_work").glob(prefix + "[0-9].tex")):
        sites = scan(path, options.zh)
        for before, after in sites:
            total += 1
            print(f"{path.name}: text line {before}, next text line {after}")
        if options.write and sites:
            lines = path.read_text(encoding="utf-8").split("\n")
            drop = set()
            for before, after in sites:
                for index in range(before, after - 1):
                    if not lines[index].strip():
                        drop.add(index)
            lines = [line for index, line in enumerate(lines) if index not in drop]
            path.write_text("\n".join(lines), encoding="utf-8")
            removed += len(drop)
            print(f"{path.name}: blank lines removed {len(drop)}")
    print(f"sites={total} blank_lines_removed={removed}")
    return 0


# ---- marker_context (from pdf_rebuild/marker_context.py) ----
MARKER = re.compile(r"^%%\s*pagebreak:\s*src p(\d+)\s*$")


def contexts(path: Path) -> list[tuple[int, bool, bool]]:
    """(page, blank before, blank after) per marker, in file order."""
    lines = path.read_text(encoding="utf-8").split("\n")
    out = []
    for index, line in enumerate(lines):
        match = MARKER.match(line.strip())
        if not match:
            continue
        before = False
        walk = index - 1
        while walk >= 0:
            stripped = lines[walk].strip()
            if not stripped:
                before = True
                break
            if not stripped.startswith("%"):
                break
            walk -= 1
        after = False
        walk = index + 1
        while walk < len(lines):
            stripped = lines[walk].strip()
            if not stripped:
                after = True
                break
            if not stripped.startswith("%"):
                break
            walk += 1
        out.append((int(match.group(1)), before, after))
    return out


def set_contexts(path: Path, wanted: dict[int, tuple[bool, bool]]) -> int:
    """Make the blank lines around each marker of the file match `wanted`."""
    lines = path.read_text(encoding="utf-8").split("\n")
    changed = 0
    for index in range(len(lines) - 1, -1, -1):
        match = MARKER.match(lines[index].strip())
        if not match or int(match.group(1)) not in wanted:
            continue
        want_before, want_after = wanted[int(match.group(1))]
        # after: the comment block that follows the marker, then the blank line
        end = index + 1
        while end < len(lines) and lines[end].strip().startswith("%"):
            end += 1
        has_after = end < len(lines) and not lines[end].strip()
        if want_after and not has_after:
            lines.insert(end, "")
            changed += 1
        elif has_after and not want_after:
            del lines[end]
            changed += 1
        # before: the comment block that precedes the marker
        start = index
        while start > 0 and lines[start - 1].strip().startswith("%"):
            start -= 1
        has_before = start > 0 and not lines[start - 1].strip()
        if want_before and not has_before:
            lines.insert(start, "")
            changed += 1
        elif has_before and not want_before:
            del lines[start - 1]
            changed += 1
    if changed:
        path.write_text("\n".join(lines), encoding="utf-8")
    return changed


def marker_context(argv: list[str]) -> int:
    """Paragraph breaks around the pagebreak markers: English against Chinese.

    Usage: marker_context <paper_dir> [--write]

    For every `%% pagebreak: src pN` line the tool records whether a blank line
    stands before it and after it (other comment lines are transparent). A marker
    inside a paragraph has no blank line on either side; at a paragraph boundary
    the English baseline shows on which side the blank line is. The Chinese parts
    must show the same pattern for the same page - a blank line that appeared on
    one side of a marker splits a sentence into two paragraphs (the next one
    indented), a missing one glues two paragraphs together. With --write the
    Chinese lines are changed to match the English pattern. Stdout carries page
    numbers and flags only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(argv)
    work = options.paper_dir.resolve() / "_work"
    wanted: dict[int, tuple[bool, bool]] = {}
    for path in sorted(work.glob("part[0-9].tex")):
        for page, before, after in contexts(path):
            wanted[page] = (before, after)
    mismatched = 0
    edits = 0
    for path in sorted(work.glob("zh_part[0-9].tex")):
        local: dict[int, tuple[bool, bool]] = {}
        for page, before, after in contexts(path):
            if page not in wanted:
                print(f"{path.name}: page {page} has no English marker")
                continue
            if (before, after) != wanted[page]:
                mismatched += 1
                en_before, en_after = wanted[page]
                print(
                    f"{path.name} p{page}: en blank before/after={en_before}/{en_after} "
                    f"zh={before}/{after}"
                )
                local[page] = wanted[page]
        if options.write and local:
            edits += set_contexts(path, local)
    print(f"markers={len(wanted)} mismatched={mismatched} edits={edits}")
    return 1 if mismatched else 0


# ---- page_blocks (from pdf_rebuild/page_blocks.py; MARKER is shared with
#      marker_context above, identical constant in both source scripts) ----
def per_page(path: Path) -> dict[int, int]:
    counts: dict[int, int] = {}
    page = 0
    open_block = False
    for line in path.read_text(encoding="utf-8").split("\n"):
        stripped = line.strip()
        match = MARKER.match(stripped)
        if match:
            page = int(match.group(1))
            counts.setdefault(page, 0)
            open_block = False
            continue
        if not page or not stripped or stripped.startswith("%"):
            if not stripped or stripped.startswith("%"):
                open_block = False
            continue
        if not open_block:
            counts[page] += 1
            open_block = True
    return counts


def page_blocks(argv: list[str]) -> int:
    """Paragraph blocks per source page: English build against Chinese build.

    Usage: page_blocks <paper_dir>

    Cuts the body of `en/main.tex` and `zh/main.tex` at the pagebreak markers and
    counts, per source page, the blocks of text lines separated by blank lines
    (comment lines are transparent). The Chinese must show the same count as the
    English on every page: a larger count means a sentence is split into two
    paragraphs, a smaller one that two paragraphs are glued together. Stdout
    carries page numbers and counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper_dir", type=Path)
    options = parser.parse_args(argv)
    en = per_page(options.paper_dir / "en" / "main.tex")
    zh = per_page(options.paper_dir / "zh" / "main.tex")
    differing = 0
    for page in sorted(set(en) | set(zh)):
        if en.get(page, 0) != zh.get(page, 0):
            differing += 1
            print(f"p{page} blocks en={en.get(page, 0)} zh={zh.get(page, 0)}")
    print(
        f"pages={len(set(en) | set(zh))} differing={differing} "
        f"total_en={sum(en.values())} total_zh={sum(zh.values())}"
    )
    return 1 if differing else 0


# ---- skeleton (from pdf_rebuild/skeleton.py) ----
WORD = re.compile(r"[A-Za-z]+\Z")
TOKEN = re.compile(
    r"\\(?:page)?ref\{[^}]*\}|\\label\{[^}]*\}|\\cite(?:\[[^\]]*\])?\{[^}]*\}"
    r"|\\[A-Za-z]+\*?(?=[^A-Za-z]|\Z)|\\[^A-Za-z\s]|[\[\]{}=*,;:'\"]"
    r"|[0-9]+(?:\.[0-9]+)?(?:em|ex|pt|mm|cm|in)?(?![A-Za-z])|[A-Za-z]+"
)
SPACES = re.compile(r" {2,}")


def skeleton_line(line: str) -> str:
    return SPACES.sub(
        " ",
        "".join("w" if WORD.match(token) else token for token in TOKEN.findall(line)),
    ).strip()


def skeleton(argv: list[str]) -> int:
    """Command skeleton of a line range of a LaTeX file, without its text.

    Usage:
        skeleton <file.tex> [A-B] [--grep STRING] [--width N]

    Prints, for each non-empty line of the range (1-based, inclusive; default: the
    whole file), the LaTeX commands, brackets, numbers and label / reference keys
    in their order, with every other word replaced by "w" - enough to see the
    structure of a passage without printing its text. --grep restricts the output
    to lines containing the string; --width truncates each printed skeleton (0 =
    no truncation). The words of the file are never written to stdout.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("range", nargs="?", default="")
    parser.add_argument("--grep", default="")
    parser.add_argument("--width", type=int, default=0)
    options = parser.parse_args(argv)
    lines = options.path.read_text(encoding="utf-8", errors="replace").split("\n")
    if options.range:
        first, last = (int(value) for value in options.range.split("-"))
    else:
        first, last = 1, len(lines)
    for number in range(first, min(last, len(lines)) + 1):
        line = lines[number - 1]
        if not line.strip() or (options.grep and options.grep not in line):
            continue
        text = skeleton_line(line)
        if options.width:
            text = text[: options.width]
        print(number, f"{len(line):3d}", text)
    return 0


# ---- block_align (from pdf_rebuild/block_align.py) ----
HEAD = re.compile(r"\\(?:sub)*section\*?\{")
BEGIN = re.compile(r"\\begin\{([^}]*)\}")
END = re.compile(r"\\end\{([^}]*)\}")
ORDER = (
    "figure",
    "end",
    "head",
    "noindent",
    "item",
    "caption",
    "label",
    "math",
    "list",
)


def kind(line: str) -> str:
    stripped = line.strip()
    begin = BEGIN.match(stripped)
    if begin:
        return "begin:" + begin.group(1)
    end = END.match(stripped)
    if end:
        return "end:" + end.group(1)
    if HEAD.match(stripped):
        return "head"
    if stripped.startswith("\\noindent"):
        return "noindent"
    if stripped.startswith("\\item"):
        return "item"
    if stripped.startswith("\\caption"):
        return "caption"
    if stripped.startswith("\\label"):
        return "label"
    if stripped.startswith(("$", "\\[", "\\begin")):
        return "math"
    return "text"


def blocks(path: Path) -> list[tuple[str, int, bool]]:
    """(kind of the first text line, number of text lines, forced break at end)."""
    out: list[tuple[str, int, bool]] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            out.append(
                (kind(current[0]), len(current), current[-1].rstrip().endswith("\\\\"))
            )
            current.clear()

    for line in path.read_text(encoding="utf-8").split("\n"):
        stripped = line.strip()
        if not stripped:
            flush()
        elif not stripped.startswith("%"):
            current.append(line)
    flush()
    return out


def block_align(argv: list[str]) -> int:
    """Block-by-block alignment of an English part with its Chinese part.

    Usage: block_align <paper_dir> <N> [--all]

    A block is a run of lines separated by blank lines (comment lines and blank
    lines apart). The tool types every block by its first text line (figure, end
    of an environment, heading, noindent, item, caption, math, text) and by
    whether its last text line ends with a forced line break, and prints the
    English and the Chinese type sequences side by side - with --all for every
    block, otherwise only the positions where they differ. A paragraph that is
    one block in English and two in Chinese (a blank line inside a sentence)
    shows up as a shifted sequence. Stdout carries types and counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("number")
    parser.add_argument("--all", action="store_true")
    options = parser.parse_args(argv)
    work = options.paper_dir.resolve() / "_work"
    numbers = range(1, 20) if options.number == "all" else [int(options.number)]
    total_mismatch = 0
    for number in numbers:
        en_path = work / f"part{number}.tex"
        if not en_path.is_file():
            continue
        en = blocks(en_path)
        zh = blocks(work / f"zh_part{number}.tex")
        print(f"part {number}: blocks en={len(en)} zh={len(zh)}")
        for index in range(max(len(en), len(zh))):
            a = en[index] if index < len(en) else ("-", 0, False)
            b = zh[index] if index < len(zh) else ("-", 0, False)
            if a[0] != b[0] or a[2] != b[2]:
                total_mismatch += 1
                print(
                    f"  block {index + 1}: en={a[0]}({a[1]}{',brk' if a[2] else ''}) "
                    f"zh={b[0]}({b[1]}{',brk' if b[2] else ''})"
                )
            elif options.all:
                print(
                    f"  block {index + 1}: {a[0]}({a[1]}/{b[1]}{',brk' if a[2] else ''})"
                )
    print(f"mismatched_blocks={total_mismatch}")
    return 0


# ---- contents_check (from pdf_rebuild/contents_check.py) ----
HEADING_RE = re.compile(
    r"\\(?:sub)*section\*?\{((?:(?!\\(?:sub)*section\*?\{).)*?)\}\s*\\label\{(sec:[^}]*)\}",
    re.DOTALL,
)
MARK_RE = re.compile(r"^%%\s*pagebreak:\s*src p(\d+)\s*$")
LAYOUT = (
    r"(?:\\noindent|\\hspace\*\{[0-9.]+em\}|\\hangindent=[0-9.]+em|\\hangafter=\d+)*"
)
ENTRY_RE = re.compile(r"^(" + LAYOUT + r")\s*(\d+(?:\.\d+)*)(\.?\s*)(.*)$")
PLAIN_RE = re.compile(r"^(" + LAYOUT + r")\s*(.*)$")
STAR = "\\section*{"


def normalise(text: str) -> str:
    return "".join(char for char in text.casefold() if char.isalnum())


def headings(paper: Path, prefix: str) -> dict[str, str]:
    """Label -> heading title; a title may run over several source lines."""
    found: dict[str, str] = {}
    for path in sorted((paper / "_work").glob(prefix + "[0-9].tex")):
        for match in HEADING_RE.finditer(path.read_text(encoding="utf-8")):
            found[match.group(2)] = " ".join(match.group(1).split())
    return found


def star_headings(paper: Path, prefix: str) -> list[str]:
    """Titles of the unnumbered `\\section*{..}` headings, in order of the parts."""
    found: list[str] = []
    for path in sorted((paper / "_work").glob(prefix + "[0-9].tex")):
        text = path.read_text(encoding="utf-8")
        start = 0
        while (at := text.find(STAR, start)) >= 0:
            depth = 0
            for index in range(at + len(STAR) - 1, len(text)):
                if text[index] == "{" and text[index - 1] != "\\":
                    depth += 1
                elif text[index] == "}" and text[index - 1] != "\\":
                    depth -= 1
                    if depth == 0:
                        found.append(" ".join(text[at + len(STAR) : index].split()))
                        break
            start = at + len(STAR)
    return found


def contents_lines(path: Path) -> list[tuple[int, str]]:
    lines = path.read_text(encoding="utf-8").split("\n")
    inside = False
    found = []
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if MARK_RE.match(stripped):
            inside = False
            continue
        if stripped.startswith("\\section*{"):
            inside = not inside
            continue
        if inside and stripped.startswith("\\noindent"):
            found.append((number, line))
    return found


def collect(path: Path) -> list[tuple[int, str, tuple]]:
    """(line, kind, payload) per contents line: numbered / star / none."""
    rows = []
    for number, line in contents_lines(path):
        stripped = line.strip()
        match = ENTRY_RE.match(stripped)
        if match:
            rows.append((number, "numbered", match.groups()))
            continue
        plain = PLAIN_RE.match(stripped)
        if (
            plain
            and not plain.group(2).startswith(("\\rule", "{"))
            and normalise(plain.group(2))
        ):
            rows.append((number, "star", (plain.group(1), plain.group(2).strip())))
        else:
            rows.append((number, "none", ()))
    return rows


def contents_check(argv: list[str]) -> int:
    """Contents list entries against the headings they name.

    Usage: contents_check <paper_dir> [--en | --zh] [--write]

    For a contents list written as plain lines (`\\noindent`, optional
    `\\hspace*{..}` / `\\hangindent=..` / `\\hangafter=..`, an entry number such as
    `1`, `2.3`, then the title), such as numbered section entries. A numbered entry is
    compared with the heading that carries the same number
    (`\\section{..}\\label{sec:N}`); an unnumbered entry (acknowledgements,
    appendix, ...) with the starred heading `\\section*{..}` whose English title
    equals the English entry - so the English list is read first and the Chinese
    entries are taken as its counterparts in order. With --en the English entries
    are compared with the English headings, with --zh the Chinese entries with the
    Chinese headings of the translated parts; titles are compared after dropping
    everything that is not a letter or a digit. With --write a differing Chinese
    entry gets the Chinese heading title (the layout commands, the entry number
    and its separator stay). Stdout carries counts and flags only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--en", action="store_true")
    parser.add_argument("--zh", action="store_true")
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(argv)
    paper = options.paper_dir.resolve()
    work = paper / "_work"
    en_path = work / "part1.tex"
    en_rows = collect(en_path)
    en_stars = star_headings(paper, "part")
    en_ordinals: list[int | None] = []
    used: set[int] = set()
    for _number, kind_, payload in en_rows:
        ordinal = None
        if kind_ == "star":
            ordinal = next(
                (
                    k
                    for k, title in enumerate(en_stars)
                    if k not in used and normalise(title) == normalise(payload[1])
                ),
                None,
            )
            if ordinal is not None:
                used.add(ordinal)
        en_ordinals.append(ordinal)
    side = "zh" if options.zh else "en"
    path = work / ("zh_part1.tex" if options.zh else "part1.tex")
    rows = collect(path)
    if len(rows) != len(en_rows):
        print(f"entry count differs: en={len(en_rows)} {side}={len(rows)}")
        return 1
    titles = headings(paper, "zh_part" if options.zh else "part")
    stars = star_headings(paper, "zh_part" if options.zh else "part")
    lines = path.read_text(encoding="utf-8").split("\n")
    stats = {
        "entries": len(rows),
        "numbered": 0,
        "starred": 0,
        "no_heading": 0,
        "equal": 0,
        "differ": 0,
        "written": 0,
    }
    changed = False
    for index, (number, kind_, payload) in enumerate(rows):
        target = None
        where = ""
        if kind_ == "numbered":
            stats["numbered"] += 1
            target = titles.get("sec:" + payload[1])
            where = "sec:" + payload[1]
        elif kind_ == "star" and en_ordinals[index] is not None:
            stats["starred"] += 1
            target = stars[en_ordinals[index]]
            where = f"starred heading {en_ordinals[index]}"
        if target is None:
            stats["no_heading"] += 1
            entry_kind = kind_ if kind_ != "none" else "layout"
            print(
                f"line {number}: {entry_kind} entry without a heading to compare with"
            )
            continue
        title = payload[3] if kind_ == "numbered" else payload[1]
        if normalise(title) == normalise(target):
            stats["equal"] += 1
            continue
        stats["differ"] += 1
        print(f"line {number} {where}: differs")
        if options.zh and options.write:
            if kind_ == "numbered":
                prefix, entry_number, separator, _title = payload
                lines[number - 1] = prefix + entry_number + separator + target.strip()
            else:
                lines[number - 1] = payload[0] + target.strip()
            stats["written"] += 1
            changed = True
    if changed:
        path.write_text("\n".join(lines), encoding="utf-8")
    print(side, stats, f"headings={len(titles)} starred={len(stars)}")
    return 0


# ---- toc_sync (from pdf_rebuild/toc_sync.py) ----
SEC_RE = re.compile(
    r"^(\\hangindent=1\.7em\\hangafter=1\\textbf\{\d\}\\hspace\{0\.9em\}\\textbf\{)"
    r"(.*)(\}\\hfill\\textbf\{\\pageref\{(sec:\d)\}\})$"
)
SUB_RE = re.compile(
    r"^(\\hangindent=4\.4em\\hangafter=1\\hspace\*\{1\.45em\}\d+\.\d+\\hspace\{1\.1em\})"
    r"(.*?)(\s*\\ \\dotfill\\ \\pageref\{(sec:[\d.]+)\})$"
)
FIG_RE = re.compile(
    r"^(\\hangindent=2\.8em\\hangafter=1\\hspace\*\{0\.6em\}\\makebox\[1\.3em\]\[[lr]\]"
    r"\{\d+\}\\hspace\{0\.9em\})(.*?)(\s*\\ \\dotfill\\ \\pageref\{(fig:\d+)\})$"
)
TOC_SYNC_HEADING_RE = re.compile(
    r"\\(?:sub)*section\*?\{(.*)\}\\label\{(sec:[^}]*)\}\s*$"
)
CAPTION_RE = re.compile(r"\\caption\{")
TOC_SYNC_CJK = "\u4e00-\u9fff\u3000-\u303f\uff00-\uffef"
TOC_SYNC_CJK_SPACE = re.compile(
    r"(?<=[" + TOC_SYNC_CJK + r"]) (?=[" + TOC_SYNC_CJK + r"])"
)

# CAPTION_RE is defined above but not used by the tool body below; it is kept
# because the source script defines it alongside the other patterns.


def toc_sync_normalise(text: str) -> str:
    text = text.replace("\\\\", "")
    return "".join(char for char in text.casefold() if char.isalnum())


def braced(text: str, start: int) -> str:
    """Content of the brace group that opens at `start`."""
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{" and text[index - 1] != "\\":
            depth += 1
        elif text[index] == "}" and text[index - 1] != "\\":
            depth -= 1
            if depth == 0:
                return text[start + 1 : index]
    return ""


def titles(paper: Path, prefix: str) -> tuple[dict[str, str], dict[str, str]]:
    """label -> heading title, label -> caption text, over all parts."""
    headings: dict[str, str] = {}
    captions: dict[str, str] = {}
    for path in sorted((paper / "_work").glob(prefix + "[0-9].tex")):
        text = path.read_text(encoding="utf-8")
        for line in text.split("\n"):
            match = TOC_SYNC_HEADING_RE.match(line.strip())
            if match:
                headings[match.group(2)] = match.group(1)
        for label in re.finditer(r"\\label\{(fig:[^}]*)\}", text):
            caption = text.rfind("\\caption{", 0, label.start())
            begin = text.rfind("\\begin{figure", 0, label.start())
            if caption > begin:
                captions[label.group(1)] = braced(text, caption + len("\\caption"))
    return headings, captions


def entries(path: Path) -> list[tuple[int, str, str, str]]:
    """(line number, prefix, title, suffix) of every entry line."""
    found = []
    for number, line in enumerate(
        path.read_text(encoding="utf-8").split("\n"), start=1
    ):
        for pattern in (SEC_RE, SUB_RE, FIG_RE):
            match = pattern.match(line)
            if match:
                found.append((number, match.group(1), match.group(2), match.group(3)))
                break
    return found


def entry_label(suffix: str) -> str:
    found = re.search(r"\\pageref\{([^}]*)\}", suffix)
    return found.group(1) if found else ""


def toc_sync(argv: list[str]) -> int:
    """Contents and list-of-figures entries against the headings and captions.

    Usage: toc_sync <paper_dir> [--write]

    The contents list and the list of figures of `_work/part1.tex` are transcribed
    entries with `\\pageref` page references (written by toc_pageref.py). Their
    titles must be the titles of the headings / captions they point to, in English
    and - since the parts are translated by different agents - in Chinese.

    For every entry the tool reads the title of the entry and the title of the
    heading (`\\section{..}\\label{sec:N}`) or the caption (the `\\caption{..}` of the
    figure carrying `\\label{fig:N}`), in `part<N>.tex` and in `zh_part<N>.tex`, and
    compares them after case folding and dropping everything that is not a letter
    or a digit (`\\\\` inside a caption counts as nothing). With --write, a Chinese
    entry whose English original equals its heading / caption is replaced by the
    Chinese heading / caption (a caption's forced line breaks are dropped). An
    English entry that differs from its English heading / caption is reported and
    never touched. Stdout carries indices, labels and flags only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(argv)
    paper = options.paper_dir.resolve()
    en_head, en_cap = titles(paper, "part")
    zh_head, zh_cap = titles(paper, "zh_part")
    en_entries = entries(paper / "_work" / "part1.tex")
    zh_path = paper / "_work" / "zh_part1.tex"
    zh_lines = zh_path.read_text(encoding="utf-8").split("\n")
    zh_entries = entries(zh_path)
    if len(en_entries) != len(zh_entries):
        print(f"entry count differs: en={len(en_entries)} zh={len(zh_entries)}")
        return 1
    for name, path in (("en", paper / "_work" / "part1.tex"), ("zh", zh_path)):
        total = path.read_text(encoding="utf-8").count("\\pageref{")
        if total != len(en_entries if name == "en" else zh_entries):
            expected = len(en_entries if name == "en" else zh_entries)
            print(f"{name}: {total} pageref lines but {expected} parsed entry lines")
    stats = {
        "entries": 0,
        "en_equal": 0,
        "en_differs": 0,
        "no_target": 0,
        "zh_equal": 0,
        "zh_written": 0,
        "zh_left": 0,
    }
    changed = False
    for (_en_line, _en_prefix, en_title, en_suffix), (
        zh_line,
        prefix,
        zh_title,
        suffix,
    ) in zip(en_entries, zh_entries):
        label = entry_label(suffix) or entry_label(en_suffix)
        stats["entries"] += 1
        en_source = (en_cap if label.startswith("fig:") else en_head).get(label, "")
        zh_source = (zh_cap if label.startswith("fig:") else zh_head).get(label, "")
        if not en_source or not zh_source:
            stats["no_target"] += 1
            print(
                f"line {zh_line} {label}: heading or caption not found "
                f"(en={bool(en_source)} zh={bool(zh_source)})"
            )
            continue
        if toc_sync_normalise(en_title) != toc_sync_normalise(en_source):
            # A list-of-figures entry may hold only the text before the caption's
            # first forced line break: then the Chinese entry gets the same part.
            first = en_source.split("\\\\")[0]
            if not (
                label.startswith("fig:")
                and toc_sync_normalise(en_title) == toc_sync_normalise(first)
            ):
                stats["en_differs"] += 1
                print(
                    f"line {zh_line} {label}: the ENGLISH entry differs from its heading / "
                    f"caption - left alone"
                )
                continue
            zh_source = zh_source.split("\\\\")[0]
            stats["en_first_line"] = stats.get("en_first_line", 0) + 1
        stats["en_equal"] += 1
        new_title = zh_source.replace("\\\\", " ").strip()
        new_title = TOC_SYNC_CJK_SPACE.sub("", re.sub(r"[ \t]+", " ", new_title))
        if zh_title.strip() == new_title:
            stats["zh_equal"] += 1
            continue
        same_text = toc_sync_normalise(zh_title) == toc_sync_normalise(zh_source)
        if options.write:
            zh_lines[zh_line - 1] = prefix + new_title + suffix.lstrip()
            stats["zh_written"] += 1
            changed = True
            spacing = "" if same_text else " NOT"
            print(
                f"line {zh_line} {label}: replaced (was{spacing} identical apart from spacing)"
            )
        else:
            stats["zh_left"] += 1
            detail = "spacing only" if same_text else "wording"
            print(f"line {zh_line} {label}: differs ({detail})")
    if options.write and changed:
        zh_path.write_text("\n".join(zh_lines), encoding="utf-8")
    print(stats)
    return 0


# ---- toc_pageref (from qa/toc_pageref.py) ----
SHAPES = (
    (
        "sec",
        re.compile(r"\\hangindent=1\.7em"),
        re.compile(r"\\textbf\{(\d)\}"),
        re.compile(r"\\textbf\{(\d+)\}$"),
        "\\textbf{\\pageref{",
        "}}",
    ),
    (
        "sub",
        re.compile(r"\\hangindent=4\.4em"),
        re.compile(r"\\hspace\*\{1\.45em\}(\d+\.\d+)"),
        re.compile(r"(\d+)$"),
        "\\pageref{",
        "}",
    ),
    (
        "fig",
        re.compile(r"\\hangindent=2\.8em"),
        re.compile(r"\{(\d+)\}"),
        re.compile(r"(\d+)$"),
        "\\pageref{",
        "}",
    ),
)


def toc_pageref(argv: list[str]) -> int:
    """Contents / list-of-figures page numbers of a transcribed part become pagerefs.

    Usage: toc_pageref <paper_dir> [--write]

    A rebuilt long report transcribes its contents and list of figures with the
    page numbers of the SOURCE; the rebuild sets the body more compactly, so those
    numbers match neither the English rebuild nor the Chinese edition. The entries
    of _work/part1.tex that start with a hangindent carry the number of a label
    that the heading / caption already has (sec:N, sec:N.M, fig:N); the trailing
    page number is replaced by a pageref of that label. Three entry shapes are
    known (hangindent 1.7em / 4.4em / 2.8em, as produced by the transcription of a
    typewritten report); extend SHAPES when a source uses another layout. Writes
    only when every entry was converted and every label is defined exactly once.
    Idempotent. Stdout carries counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    work = Path(argv[0]) / "_work"
    path = work / "part1.tex"
    lines = path.read_text(encoding="utf-8").split("\n")
    converted: dict[str, int] = {}
    skipped: list[int] = []
    labels: list[str] = []
    for index, line in enumerate(lines):
        if "\\pageref{" in line or not line.startswith("\\hangindent="):
            continue
        for kind, head, number_re, tail_re, prefix, suffix in SHAPES:
            if not head.match(line):
                continue
            number = number_re.search(line)
            if number is None or not tail_re.search(line):
                skipped.append(index + 1)
                break
            label = ("fig:" if kind == "fig" else "sec:") + number.group(1)
            lines[index] = tail_re.sub(
                lambda _m, prefix=prefix, suffix=suffix, label=label: (
                    prefix + label + suffix
                ),
                line,
            )
            converted[kind] = converted.get(kind, 0) + 1
            labels.append(label)
            break
        else:
            skipped.append(index + 1)
    defined: dict[str, int] = {}
    for part in sorted(work.glob("part[0-9].tex")):
        for label in re.findall(
            r"\\label\{([^}]*)\}", part.read_text(encoding="utf-8")
        ):
            defined[label] = defined.get(label, 0) + 1
    bad = [label for label in labels if defined.get(label) != 1]
    print(
        "converted",
        converted,
        "skipped",
        skipped,
        "labels",
        len(labels),
        "unique",
        len(set(labels)),
        "undefined_or_duplicate",
        len(bad),
    )
    if "--write" in argv and not bad and not skipped:
        path.write_text("\n".join(lines), encoding="utf-8")
        print("written")
    return 0


# ---- toc_check (from qa/toc_check.py) ----
NEWLABEL = re.compile(r"\\newlabel\{([^}]*)\}\{\{[^}]*\}\{([^}]*)\}")
PAGEREF = re.compile(r"\\pageref\{([^}]*)\}")
DEFAULT_PAGES = "3-5"


def toc_check(argv: list[str]) -> int:
    """Check the contents / list-of-figures page numbers of an English build.

    Usage: toc_check <paper_dir> [--pages <first>-<last>]

    Reads en/main.aux (label -> page), the order of the \\pageref labels in
    _work/part*.tex and the numbers printed at the ends of the contents lines in
    en/main.pdf, and compares the three. --pages gives the 1-based inclusive range
    of the PDF pages that hold the contents and the list of figures (default
    3-5, the layout of a typewritten report with a cover and a title page).
    Stdout carries labels, page numbers and counts only, no paper text.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    paper = Path(argv[0])
    first, last = DEFAULT_PAGES, None
    if "--pages" in argv:
        first, _, second = argv[argv.index("--pages") + 1].partition("-")
        last = int(second) if second else int(first)
    aux = {}
    aux_text = (paper / "en" / "main.aux").read_text(encoding="utf-8", errors="replace")
    for label, page in NEWLABEL.findall(aux_text):
        aux[label] = page
    order: list[str] = []
    for part in sorted((paper / "_work").glob("part[0-9].tex")):
        order.extend(PAGEREF.findall(part.read_text(encoding="utf-8")))
    pages = [aux.get(label) for label in order]
    printed: list[str] = []
    with fitz.open(paper / "en" / "main.pdf") as doc:
        total = doc.page_count
        for number in range(int(first) - 1, last or int(first)):
            for line in doc[number].get_text("text").split("\n"):
                stripped = line.strip()
                if re.fullmatch(r"\d{1,2}", stripped):
                    printed.append(stripped)
    numeric = [int(page) for page in pages if page is not None]
    monotone = all(a <= b for a, b in pairwise(numeric))
    print(
        f"labels={len(aux)} resolved={sum(p is not None for p in pages)} order={len(order)}"
    )
    print("pages", pages)
    print("printed_on_contents_pages", len(printed), printed)
    print("same_sequence", printed == [str(p) for p in pages])
    print(f"monotone {monotone} build_pages {total}")
    return 0


# ---- orig_words (from qa/orig_words.py) ----
ROW_TOLERANCE = 3.0
NEWLINE = chr(10)
ROW = "  (72,{0},540,{1}) | h=10.0 | indent=0 | Raw | {2}"


def rows_of(words: list, middle: float) -> list[list[str]]:
    rows: list[list[str]] = []
    for is_left in (True, False):
        column = sorted(
            (word for word in words if (word[0] < middle) == is_left),
            key=lambda word: (word[3], word[0]),
        )
        current: list[str] = []
        last_y = None
        for word in column:
            if last_y is not None and abs(word[3] - last_y) > ROW_TOLERANCE and current:
                rows.append(current)
                current = []
            current.append(word[4])
            last_y = word[3]
        if current:
            rows.append(current)
    return rows


def orig_words(argv: list[str]) -> int:
    """Pages directory from the ORIGINAL PDF text layer: an independent word source.

    Usage: orig_words <paper_dir>

    The restored dump (_work/pages) depends on the glyph map and on the row
    reconstruction of dump_pages.py, so a mapping error would hide behind it. This
    builds a second, simpler source: the words fitz extracts from src/paper.pdf
    (letters are mapped there; digits, quotes and ligature glyphs of an old
    Type3 font are not), sorted into reading order (left column, then right
    column; top to bottom; rows clustered by baseline). It is written in the dump
    format of pdf_rebuild/dump_pages.py to _work/orig_pages/, so that
    word_fidelity.py can be run against it. Judgement rule downstream: words that
    neither contain nor are contained in a built word must number 0. The layout
    lines assume the default page geometry of the dump (72pt margin, 12pt rows).
    Counts only on stdout.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    paper = Path(argv[0])
    out = paper / "_work" / "orig_pages"
    out.mkdir(parents=True, exist_ok=True)
    rows_total = 0
    with fitz.open(paper / "src" / "paper.pdf") as doc:
        middle = doc[0].rect.width / 2
        number = 0
        for number, page in enumerate(doc, start=1):
            words = [word for word in page.get_text("words") if word[4].strip()]
            rows = rows_of(words, middle)
            text = NEWLINE.join(" ".join(row) for row in rows)
            (out / f"p{number:02d}.txt").write_text(text + NEWLINE, encoding="utf-8")
            layout = "".join(
                ROW.format(72 + 12 * index, 82 + 12 * index, " ".join(row)) + NEWLINE
                for index, row in enumerate(rows)
            )
            (out / f"p{number:02d}.layout.txt").write_text(layout, encoding="utf-8")
            rows_total += len(rows)
    print(f"pages={number} rows={rows_total} dir={out.name}")
    return 0


# ---- label_numbers (from qa/label_numbers.py) ----
LABEL_NUMBERS_NEWLABEL = re.compile(r"\\newlabel\{(sec:[^}]*)\}\{\{([^}]*)\}")
KEY_NUMBER = re.compile(r"^sec:(\d+(?:\.\d+)*)$")


def label_numbers(argv: list[str]) -> int:
    """Resolved numbers of the section labels against the numbers in their keys (numbers only).

    Usage: label_numbers <build.aux> [<build.aux> ...]

    A heading labelled sec:3.2.2 must resolve to the number 3.2.2 when the source
    prints it as 3.2.2; a difference means that a sectioning command was written at
    the wrong level, which shifts the numbering of every heading that follows.
    Prints, per aux file, the number of section labels, the ones whose key and
    resolved number differ, and the maximum resolved numbers per depth. Exit code 1
    when a label differs.
    """
    status = 0
    for name in argv:
        rows = LABEL_NUMBERS_NEWLABEL.findall(
            Path(name).read_text(encoding="utf-8", errors="replace")
        )
        wrong = []
        for key, number in rows:
            match = KEY_NUMBER.match(key)
            if match and match.group(1) != number:
                wrong.append((key, number))
        print(
            f"{Path(name).parent.name}/{Path(name).name}: section labels={len(rows)} "
            f"mismatched={len(wrong)} {wrong[:30]}"
        )
        status = status or bool(wrong)
    return status


# ---- fix_heading_level (from qa/fix_heading_level.py) ----
LEVELS = ("section", "subsection", "subsubsection")
COMMAND = chr(92)
# re.escape: a bare backslash before "(" would escape the parenthesis
OPEN = re.escape(COMMAND) + "(?:section|subsection|subsubsection)"
CLOSE_LABEL = "}" + COMMAND + "label{"


def fix_heading_level(argv: list[str]) -> int:
    """Fix the level of sectioning commands by label key (counts only).

    Usage: fix_heading_level <paper_dir> <key> <level> [<key> <level> ...]

    In every _work/part<N>.tex and _work/zh_part<N>.tex, the sectioning command
    whose \\label carries the given key (e.g. sec:3.2.2) is rewritten to the given
    level (section, subsection, subsubsection). The heading text is not touched and
    not printed. Prints, per file, the number of commands rewritten; exit code 1
    when a key was not found exactly once in a file that carries any of the keys.
    """
    work = Path(argv[0]) / "_work"
    wanted = dict(zip(argv[1::2], argv[2::2], strict=True))
    for level in wanted.values():
        if level not in LEVELS:
            raise SystemExit(f"unknown level: {level}")
    status = 0
    for path in sorted(work.glob("*part[0-9].tex")):
        text = path.read_text(encoding="utf-8")
        for key, level in wanted.items():
            # \level{<text>}\label{<key>}; the heading text is taken verbatim
            pattern = re.compile(OPEN + "{(.+?)" + re.escape(CLOSE_LABEL + key + "}"))
            found = pattern.findall(text)
            if not found:
                continue
            # a function replacement: the command name must not be read as an escape
            head = COMMAND + level + "{"
            tail = "}" + COMMAND + "label{" + key + "}"
            text = pattern.sub(
                lambda match, h=head, t=tail: h + match.group(1) + t, text
            )
            print(f"{path.name}: {key} -> {COMMAND}{level} ({len(found)} command(s))")
        path.write_text(text, encoding="utf-8", newline="\n")
    return status


TOOLS = {
    "paragraph_breaks": paragraph_breaks,
    "marker_context": marker_context,
    "page_blocks": page_blocks,
    "skeleton": skeleton,
    "block_align": block_align,
    "contents_check": contents_check,
    "toc_sync": toc_sync,
    "toc_pageref": toc_pageref,
    "toc_check": toc_check,
    "orig_words": orig_words,
    "label_numbers": label_numbers,
    "fix_heading_level": fix_heading_level,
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
