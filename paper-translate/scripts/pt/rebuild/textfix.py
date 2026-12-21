"""Text fixes of the rebuilt parts and their dumps: hyphens, punctuation, gaps.

Usage: python -I -X utf8 pt/rebuild/textfix.py <tool> [args...]
Tools:
    hyphen_joins       Line-end hyphens inside paragraphs: words that would print with a space.
    hyphen_space       Hyphen-space-word patterns in a PDF text layer (classification only).
    unbreakable        Unbreakable tokens and cross-part hyphen splits of the English parts.
    punct_after_marker Chinese punctuation that starts a source line after a comment line.
    punct_lines        Punctuation structure of a line range: letters become "w", commands "CMD".
    line_gaps          Lines of the source pages whose words are missing from a build (counts only).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from itertools import pairwise
from pathlib import Path

import fitz

# ---- hyphen_joins (from pdf_rebuild/hyphen_joins.py) ----
COMMENT = re.compile(r"^%")
MARKER = re.compile(r"^%%\s*(pagebreak|continues|continuation)")
LOWER_START = re.compile(r"^[a-z]")
SKIP_ENV = re.compile(r"\\begin\{(verbatim|lstlisting|tabular|math|equation|align)")


def sites(lines: list[str]) -> list[tuple[int, int, int, int]]:
    """(line of the hyphen, line of the fragment, length before, length after)."""
    found = []
    depth_skip = False
    for index, line in enumerate(lines):
        stripped = line.strip()
        if SKIP_ENV.search(stripped):
            depth_skip = True
        if depth_skip:
            if re.search(
                r"\\end\{(verbatim|lstlisting|tabular|math|equation|align)", stripped
            ):
                depth_skip = False
            continue
        if (
            not stripped.endswith("-")
            or stripped.endswith("--")
            or stripped.startswith("%")
        ):
            continue
        if len(stripped) < 2 or not stripped[-2].isalpha():
            continue
        follow = index + 1
        while follow < len(lines) and MARKER.match(lines[follow].strip()):
            follow += 1
        if follow >= len(lines) or not lines[follow].strip():
            continue
        if not LOWER_START.match(lines[follow].strip()):
            continue
        before = re.search(r"([A-Za-z]+)-$", stripped)
        after = re.match(r"([a-z]+)", lines[follow].strip())
        found.append(
            (
                index + 1,
                follow + 1,
                len(before.group(1)) if before else 0,
                len(after.group(1)) if after else 0,
            )
        )
    return found


def hyphen_joins(argv: list[str]) -> int:
    """Line-end hyphens inside paragraphs: words that would print with a space.

    Usage: hyphen_joins <paper_dir> [--write EN|ZH]

    A LaTeX line that ends with a single hyphen and is followed - after optional
    comment lines such as pagebreak markers, and without a blank line - by a line
    that starts with a lower-case letter prints as "frag- ment" (the end of line is
    a space). The word has to be written as one token: joined without the hyphen
    when the source broke a word at its line end, with the hyphen when it is a
    compound broken at its own hyphen. The tool lists such places (file, line
    numbers, lengths of the two fragments) and nothing is written unless --write
    is given with a decision file `_work/hyphen_joins.json` mapping
    "<file>:<line>" to "" (join without hyphen) or "-" (join with hyphen).
    Stdout carries counts and positions only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=hyphen_joins.__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--write", default="")
    options = parser.parse_args(argv)
    prefix = "zh_part" if options.write == "ZH" else "part"
    decisions: dict[str, str] = {}
    if options.write:
        path = options.paper_dir / "_work" / "hyphen_joins.json"
        decisions = (
            json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        )
        if not decisions:
            print("no decision file _work/hyphen_joins.json")
            return 1
    total = applied = 0
    for path in sorted((options.paper_dir / "_work").glob(prefix + "[0-9].tex")):
        lines = path.read_text(encoding="utf-8").split("\n")
        # From the bottom up: a join deletes a line and shifts the sites below it.
        for hyphen_line, fragment_line, before, after in reversed(sites(lines)):
            total += 1
            key = f"{path.name}:{hyphen_line}"
            suffix = "" if key in decisions or not options.write else " (no decision)"
            print(
                f"{path.name} {hyphen_line}->{fragment_line} len {before}+{after}{suffix}"
            )
            if options.write and key in decisions and decisions[key] != "keep":
                head = lines[hyphen_line - 1].rstrip()
                tail = lines[fragment_line - 1].lstrip()
                joiner = decisions[key]
                if joiner == "-":
                    lines[hyphen_line - 1] = head + tail
                else:
                    lines[hyphen_line - 1] = head[:-1] + tail
                # The emptied line goes: a blank line there would end the paragraph.
                del lines[fragment_line - 1]
                applied += 1
        if options.write:
            path.write_text("\n".join(lines), encoding="utf-8")
    print(f"sites={total} applied={applied}")
    return 0


# ---- hyphen_space (from pdf_rebuild/hyphen_space.py) ----
PATTERN = re.compile(r"(?<=[a-z])- (?P<second>[a-z]+)")
COORDINATORS = {"and", "or"}


def hyphen_space(argv: list[str]) -> int:
    """Hyphen-space-word patterns in a PDF's text layer (classification only).

    Usage: hyphen_space <pdf>

    Finds "frag- ment" in the text layer of every page (a lower-case letter, a
    hyphen, a space, a lower-case word) and classifies each hit by what follows:
    a coordinator ("and" / "or") = the suspended hyphen of English typography,
    not a defect; anything else = a word that was split at a line end and prints
    with a space. Prints per page the counts and, for the non-coordinator hits,
    the lengths of the two fragments - no text.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    with fitz.open(argv[0]) as doc:
        for number, page in enumerate(doc, start=1):
            words = page.get_text("words")
            lines: dict[int, list] = {}
            for word in words:
                lines.setdefault(round(word[3]), []).append((word[0], word[4]))
            joined = "\n".join(
                " ".join(
                    text
                    for _x, text in sorted(lines[baseline], key=lambda item: item[0])
                )
                for baseline in sorted(lines)
            )
            split = []
            coordinators = 0
            for match in PATTERN.finditer(joined):
                if match.group("second") in COORDINATORS:
                    coordinators += 1
                    continue
                before = re.search(r"([A-Za-z]*)$", joined[: match.start()])
                split.append(
                    f"{len(before.group(1)) if before else 0}"
                    f"+{len(match.group('second'))}"
                )
            if coordinators or split:
                print(
                    f"p{number} coordinators={coordinators} split={len(split)} "
                    f"{' '.join(split)}"
                )
    return 0


# ---- unbreakable (from pdf_rebuild/unbreakable.py; COMMENT and SKIP_ENV are
#      renamed because hyphen_joins above defines its own, different ones) ----
UNBREAKABLE_COMMENT = re.compile(r"(?<!\\)%.*$")
UNBREAKABLE_SKIP_ENV = re.compile(r"\\begin\{(verbatim|lstlisting)")


def prose_lines(lines: list[str]) -> list[tuple[int, str]]:
    """(line number, text) of lines outside comments and verbatim."""
    out = []
    inside = False
    for number, line in enumerate(lines, start=1):
        if UNBREAKABLE_SKIP_ENV.search(line):
            inside = True
        if not inside:
            out.append((number, UNBREAKABLE_COMMENT.sub("", line)))
        if inside and re.search(r"\\end\{(verbatim|lstlisting)\}", line):
            inside = False
    return out


def unbreakable(argv: list[str]) -> int:
    """Unbreakable material and cross-part hyphen splits of the English parts.

    Usage: unbreakable <paper_dir> [--join]

    Reports, per part, tokens that TeX cannot break (a run of at least
    --min-token characters without a space, outside comments and outside
    verbatim / math), and the part boundaries where a part ends with a hyphen and
    the next part starts with a lower-case letter (the word then prints with a
    space after the hyphen). With --join, such a split word is written whole at the
    end of the earlier part: without the hyphen when it is a syllable break,
    with it for a compound - the choice comes from `_work/hyphen_joins.json`,
    key `<earlier part file>:<line>`, value "" or "-". Stdout carries counts,
    line numbers and lengths only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=unbreakable.__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--min-token", type=int, default=28)
    parser.add_argument("--join", action="store_true")
    options = parser.parse_args(argv)
    work = options.paper_dir.resolve() / "_work"
    decisions: dict[str, str] = {}
    if options.join:
        path = work / "hyphen_joins.json"
        decisions = (
            json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        )
    parts = sorted(work.glob("part[0-9].tex"))
    token_re = re.compile(rf"\S{{{options.min_token},}}")
    texts = {path: path.read_text(encoding="utf-8").split("\n") for path in parts}
    unbreakable_count = 0
    for path in parts:
        for number, text in prose_lines(texts[path]):
            for token in token_re.findall(text):
                unbreakable_count += 1
                print(
                    f"{path.name} line {number}: token length {len(token)}, "
                    f"plus signs {token.count('+')}"
                )
    print(f"unbreakable_tokens={unbreakable_count}")
    splits = 0
    for earlier, later in pairwise(parts):
        tail = [(n, t) for n, t in prose_lines(texts[earlier]) if t.strip()]
        head = [(n, t) for n, t in prose_lines(texts[later]) if t.strip()]
        if not tail or not head:
            continue
        last_number, last = tail[-1]
        next_number, first = head[0]
        last_stripped = last.rstrip()
        if not (
            last_stripped.endswith("-")
            and not last_stripped.endswith("--")
            and last_stripped[-2:-1].isalpha()
            and first.lstrip()[:1].isalpha()
        ):
            continue
        splits += 1
        key = f"{earlier.name}:{last_number}"
        before = re.search(r"([A-Za-z]+)-$", last_stripped).group(1)
        after = re.match(r"\s*([A-Za-z]+)", first).group(1)
        print(
            f"split word at {earlier.name} line {last_number} -> {later.name} "
            f"line {next_number}, fragment lengths {len(before)} + {len(after)}"
        )
        if options.join and key in decisions and decisions[key] != "keep":
            lines_a = texts[earlier]
            lines_b = texts[later]
            joiner = decisions[key]
            lines_a[last_number - 1] = (
                last_stripped[:-1] + ("" if joiner == "" else "-") + after
            )
            # The emptied line goes: a blank line there would end the paragraph.
            del lines_b[next_number - 1]
            print(f"joined with{'' if joiner == '' else ' a'} hyphen")
            texts[earlier] = lines_a
            texts[later] = lines_b
    if options.join:
        for path in parts:
            path.write_text("\n".join(texts[path]), encoding="utf-8")
    print(f"cross_part_splits={splits}")
    return 0


# ---- punct_after_marker (from pdf_rebuild/punct_after_marker.py) ----
CLOSERS = "\uff0c\u3002\uff1b\uff1a\u3001\uff09\uff01\uff1f\u300d\u300f\u201d"
LEAD = re.compile(
    r"^[\uff0c\u3002\uff1b\uff1a\u3001\uff09\uff01\uff1f\u300d\u300f\u201d]+"
)


def is_comment_or_blank(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("%")


def punct_after_marker(argv: list[str]) -> int:
    """Chinese punctuation that starts a source line after a comment line.

    Usage: punct_after_marker <paper_dir> [--write]

    A text line that begins with closing punctuation
    (\uff0c\u3002\uff1b\uff1a\u3001\uff09\uff01\uff1f\u300d\u300f) right
    after a comment line - typically a pagebreak marker - prints as
    "<text> <punctuation>": the end of the comment's line is a space, so TeX may
    break the line before the punctuation and the page shows a line that starts
    with a comma or a full stop. The punctuation belongs to the sentence before
    the marker: it is moved to the end of the previous text line (in this part or
    in the previous part), and the line is dropped when nothing else remains on
    it. Stdout carries counts and line numbers only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=punct_after_marker.__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument(
        "--skip", default="", help="part numbers whose lines are left alone, e.g. 3,4"
    )
    options = parser.parse_args(argv)
    skip = {f"zh_part{value}.tex" for value in options.skip.split(",") if value}
    paths = sorted((options.paper_dir / "_work").glob("zh_part[0-9].tex"))
    texts = {path: path.read_text(encoding="utf-8").split("\n") for path in paths}
    found = moved = 0
    for path in paths:
        if path.name in skip:
            continue
        lines = texts[path]
        for index, line in enumerate(lines):
            punctuation = LEAD.match(line.lstrip())
            if not punctuation or index == 0:
                continue
            found += 1
            previous = index - 1
            while previous >= 0 and is_comment_or_blank(lines[previous]):
                previous -= 1
            target_file, target_line = path, previous
            if previous < 0:
                position = paths.index(path) - 1
                while position >= 0:
                    earlier = texts[paths[position]]
                    candidate = len(earlier) - 1
                    while candidate >= 0 and is_comment_or_blank(earlier[candidate]):
                        candidate -= 1
                    if candidate >= 0:
                        target_file, target_line = paths[position], candidate
                        break
                    position -= 1
                else:
                    print(f"{path.name} line {index + 1}: no text line before it")
                    continue
            print(
                f"{path.name} line {index + 1}: punctuation moved to "
                f"{target_file.name} line {target_line + 1}"
            )
            if options.write:
                take = punctuation.group(0)
                remainder = line.lstrip()[len(take) :]
                target = texts[target_file]
                target[target_line] = target[target_line].rstrip() + take
                if remainder.strip():
                    indent = line[: len(line) - len(line.lstrip())]
                    texts[path][index] = indent + remainder
                else:
                    del texts[path][index]
                moved += 1
    if options.write:
        for path in paths:
            path.write_text("\n".join(texts[path]), encoding="utf-8")
    print(f"sites={found} moved={moved}")
    return 0


# ---- punct_lines (from pdf_rebuild/punct_lines.py) ----
CMD = re.compile(r"\\[A-Za-z]+\*?")
WORD = re.compile(r"[A-Za-z]+")


def punct_lines(argv: list[str]) -> int:
    """Punctuation structure of a line range: letters become "w", commands "CMD".

    Usage: punct_lines <file> A-B [--width N]

    Shows where brackets, plus signs, digits and commands stand in a passage
    without showing its words. Nothing but this structure is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=punct_lines.__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("span")
    parser.add_argument("--width", type=int, default=130)
    options = parser.parse_args(argv)
    first, last = (int(value) for value in options.span.split("-"))
    lines = options.path.read_text(encoding="utf-8", errors="replace").split("\n")
    for number in range(first, min(last, len(lines)) + 1):
        line = lines[number - 1]
        if line.strip():
            print(
                number,
                f"{len(line):3d}",
                WORD.sub("w", CMD.sub("CMD", line))[: options.width],
            )
    return 0


# ---- line_gaps (from pdf_rebuild/line_gaps.py) ----
LINE_RE = re.compile(
    r"^  \(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+)\) \| h=[\d.]+ \| indent=\d+ \| ([^|]*) \| (.*)$"
)
NOT_LETTERS = re.compile(r"[^a-z]")


def tokens(text: str) -> set[str]:
    found = set()
    for token in text.split():
        word = NOT_LETTERS.sub("", token.lower())
        if len(word) >= 2 and not re.search(r"\d", token):
            found.add(word)
    return found


def line_gaps(argv: list[str]) -> int:
    """Lines of the source pages whose words are missing from a build (counts only).

    Usage: line_gaps <pages_dir> <build.pdf> <report.txt> [--pages A-B]

    For every source page (dump format: `pNN.layout.txt`) prints, per text line,
    how many of its words do not occur anywhere in the build - a line with most of
    its words missing is a passage the build may have dropped (or text inside a
    graphic). Words are compared as lower-case letters-only tokens; tokens with
    digits, script marks and math are skipped. The report lists, per page, the
    line numbers (1-based, in reading order of the layout file) as
    `line:missing/total` for every line with at least half of its words missing.
    Stdout carries the counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=line_gaps.__doc__)
    parser.add_argument("pages_dir", type=Path)
    parser.add_argument("build_pdf", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pages", default="")
    options = parser.parse_args(argv)
    build: set[str] = set()
    with fitz.open(options.build_pdf) as doc:
        for page in doc:
            build |= tokens(page.get_text("text"))
    bounds = (
        [int(value) for value in options.pages.split("-")]
        if options.pages
        else [1, 10**6]
    )
    lines = ["lines with at least half of their words missing (line:missing/total)"]
    flagged_pages = 0
    for path in sorted(options.pages_dir.glob("p[0-9][0-9].layout.txt")):
        number = int(path.name[1:3])
        if not bounds[0] <= number <= bounds[-1]:
            continue
        gaps = []
        total_missing = 0
        for index, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").split("\n"), start=1
        ):
            match = LINE_RE.match(line)
            if not match:
                continue
            words = tokens(match.group(6))
            missing = words - build
            total_missing += len(missing)
            if words and 2 * len(missing) >= len(words):
                gaps.append(f"{index}:{len(missing)}/{len(words)}")
        if gaps:
            flagged_pages += 1
        lines.append(
            f"p{number:02d} missing_words={total_missing} gap_lines={len(gaps)} "
            f"{' '.join(gaps)}"
        )
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"pages_with_gap_lines={flagged_pages} report={options.report.name}")
    return 0


TOOLS = {
    "hyphen_joins": hyphen_joins,
    "hyphen_space": hyphen_space,
    "unbreakable": unbreakable,
    "punct_after_marker": punct_after_marker,
    "punct_lines": punct_lines,
    "line_gaps": line_gaps,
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
