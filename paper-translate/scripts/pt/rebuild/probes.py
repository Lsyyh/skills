"""Probes of the rebuilt parts and of the dumped pages: labels, styles, parity.

Usage: python -I -X utf8 pt/rebuild/probes.py <tool> [args...]
Tools:
    label_probe       Forms of the citation, caption and heading labels of a dumped PDF.
    style_probe       Typographic conventions of a dumped PDF without printing its text.
    figure_placement  Where the figures of a built PDF stand against their first reference.
    part_stats        Structural counts of the part files of a paper (counts and keys only).
    zh_parity         Deterministic parity of one Chinese part against its English part (no text).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

import fitz

# parts.py sits next to this module; part_stats and zh_parity both load it the
# way their source scripts did (the scripts directory is not on sys.path).
SPEC = importlib.util.spec_from_file_location(
    "parts", Path(__file__).with_name("parts.py")
)
PARTS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PARTS)


# ---- label_probe (from pdf_rebuild/label_probe.py; LINE_RE is shared with
#      style_probe below: identical constant in both source scripts) ----
LINE_RE = re.compile(
    r"^  \(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+)\) \| h=[\d.]+ \| indent=\d+ \| ([^|]*) \| (.*)$"
)
BRACKET_RE = re.compile(r"\[([^\[\]]{1,60})\]")
PAREN_RE = re.compile(r"\(([A-Z][^()]{2,60})\)")
CAPTION_RE = re.compile(r"(?i)\b(fig(?:ure)?\.?|table)\s*(\d+[a-z]?)\s*[:.\-]")
HEADING_RE = re.compile(r"^(\d+(?:\.\d+){0,2})\.?\s+(\S.*)$")
YEAR_RE = re.compile(r"(?:19|20)\d{2}")
INITIALS_RE = re.compile(r"[A-Za-z]+")


def shape(content: str) -> str:
    if re.fullmatch(r"[\d,\s;\-–]+", content):
        return "numeric"
    if re.fullmatch(r"[\d,\s;\-–]*(?:19|20)\d{2}[a-z]?[\d,\s;\-–]*", content):
        return "year"
    if YEAR_RE.search(content) and re.search(r"[A-Za-z]{3,}", content):
        return "author-year"
    return "other"


def form(content: str) -> str:
    return INITIALS_RE.sub(lambda m: m.group(0)[0], content).strip()


def probe(pages_dir: Path) -> None:
    brackets: Counter[str] = Counter()
    forms: Counter[str] = Counter()
    captions: Counter[str] = Counter()
    headings: Counter[str] = Counter()
    parens_year = 0
    bold_short: Counter[str] = Counter()
    pages = sorted(pages_dir.glob("p*.layout.txt"))
    for path in pages:
        for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
            if not line.startswith("  ("):
                continue
            match = LINE_RE.match(line)
            if not match:
                continue
            fonts, text = match.group(5), match.group(6).strip()
            x0, _y0, x1, _y1 = (float(value) for value in match.groups()[:4])
            for content in BRACKET_RE.findall(text):
                brackets[shape(content)] += 1
                if shape(content) != "numeric":
                    forms[form(content)] += 1
            for label, number in CAPTION_RE.findall(text):
                captions[f"{label.lower()} {number}"] += 1
            heading = HEADING_RE.match(text)
            if heading and len(text.split()) <= 14:
                headings[heading.group(1)] += 1
            has_year = re.search(r"[A-Z][a-z]{2,}[^()\[]{0,40}\((?:19|20)\d{2}", text)
            if YEAR_RE.search(text) and has_year:
                parens_year += 1
            if len(text.split()) <= 12 and x1 - x0 < 330 and re.search(r"Bold", fonts):
                bold_short[form(text)] += 1
    print(f"== {pages_dir.parent.name}: pages={len(pages)}")
    print(f"  bracket contents by shape: {dict(brackets)}")
    print(f"  parens with author-year: {parens_year}")
    print(
        f"  non-numeric bracket forms ({len(forms)} distinct): {forms.most_common(45)}"
    )
    by_label = lambda kv: (
        kv[0].split()[0],
        int(re.match(r"\d+", kv[0].split()[1]).group(0)),
    )
    print(f"  caption labels: {sorted(captions.items(), key=by_label)}")
    ordered = sorted(
        headings, key=lambda value: [int(part) for part in value.split(".")]
    )
    more = " ..." if len(ordered) > 120 else ""
    print(f"  numbered headings ({len(ordered)}): {' '.join(ordered[:120])}{more}")
    print(
        f"  short bold lines ({len(bold_short)} distinct): {bold_short.most_common(60)}"
    )


def label_probe(argv: list[str]) -> int:
    """Probe citation, caption and heading label forms of a dumped PDF (labels only).

    Usage:
        label_probe <pages_dir> [<pages_dir> ...]

    Reads the pNN.layout.txt dumps written by dump_pages.py and prints, per page
    range of ten, the *forms* of the labels found with their counts: bracket
    contents by shape (numeric, year-bearing, author-year, other), figure and
    table labels (the label word and number), and numbered headings. A form is a
    label with its words replaced by their initial and its digits kept, so no
    running text is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for name in argv:
        probe(Path(name))
    return 0


# ---- style_probe (from pdf_rebuild/style_probe.py; its probe() is renamed
#      style_probe_dir because label_probe above defines its own probe) ----
NUMERIC_CITE_RE = re.compile(r"(?<![\w.])\[\d{1,3}(?:\s*[,;-]\s*\d{1,3})*\]")
AUTHOR_YEAR_CITE_RE = re.compile(
    r"\[[A-Z][A-Za-z'\-]+(?: et al\.?| and [A-Z][A-Za-z'\-]+)?,? ?(?:19|20)?\d{2}[a-z]?\]"
)
CAPTION_RES = {
    "Figure": re.compile(r"^(?:Figure|Fig\.) (\d+)[.:]"),
    "Table": re.compile(r"^Table (\d+)[.:]"),
}
SECTION_RE = re.compile(r"^(\d+)\.?\s+[A-Z][a-z]")
SUBSECTION_RE = re.compile(r"^(\d+\.\d+)\.?\s+[A-Z]")
EQUATION_RE = re.compile(r"\((\d+(?:\.\d+)*)\)\s*$")
PAGE_RE = re.compile(r"^PAGE size=\((\d+),(\d+)\)")


def style_probe_dir(pages_dir: Path) -> None:
    counts: Counter[str] = Counter()
    found: dict[str, set[str]] = {
        "Figure": set(),
        "Table": set(),
        "section": set(),
        "subsection": set(),
        "equation": set(),
    }
    fonts: Counter[str] = Counter()
    full_width = narrow = 0
    pages = sorted(pages_dir.glob("p*.layout.txt"))
    widths: Counter[str] = Counter()
    for path in pages:
        page_width = 612.0
        for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
            page = PAGE_RE.match(line)
            if page:
                page_width = int(page.group(1))
                widths[line] += 1
                continue
            if not line.startswith("  ("):
                continue
            match = LINE_RE.match(line)
            if not match:
                continue
            x0, _y0, x1, _y1 = (float(value) for value in match.groups()[:4])
            text = match.group(6)
            for font in match.group(5).split(","):
                fonts[font.split("+")[0]] += 1
            if x1 - x0 > 0.6 * page_width:
                full_width += 1
            else:
                narrow += 1
            counts["numeric_cite"] += len(NUMERIC_CITE_RE.findall(text))
            counts["author_year_cite"] += len(AUTHOR_YEAR_CITE_RE.findall(text))
            stripped = text.strip()
            for name, pattern in CAPTION_RES.items():
                caption = pattern.match(stripped)
                if caption:
                    counts["caption_" + name] += 1
                    found[name].add(caption.group(1))
            section = SECTION_RE.match(stripped)
            if section and len(stripped) < 90:
                counts["section"] += 1
                found["section"].add(section.group(1))
            subsection = SUBSECTION_RE.match(stripped)
            if subsection and len(stripped) < 90:
                counts["subsection"] += 1
                found["subsection"].add(subsection.group(1))
            equation = EQUATION_RE.search(stripped)
            if equation and len(stripped) <= len(equation.group(0)) + 2:
                counts["equation_number"] += 1
                found["equation"].add(equation.group(1))
    print(f"== {pages_dir.parent.name}: pages={len(pages)} sizes={dict(widths)}")
    for key in sorted(counts):
        print(f"  {key:<18} {counts[key]}")
    print(f"  full-width lines={full_width} narrow lines={narrow}")
    for name, values in found.items():
        ordered = sorted(
            values, key=lambda value: [int(part) for part in value.split(".")]
        )
        print(
            f"  {name:<9} ({len(ordered)}): "
            f"{' '.join(ordered[:60])}{' ...' if len(ordered) > 60 else ''}"
        )
    joined = ", ".join(f"{font}={count}" for font, count in fonts.most_common(40))
    print(f"  fonts: {joined}")


def style_probe(argv: list[str]) -> int:
    """Probe the typographic conventions of a dumped PDF without printing its text.

    Usage:
        style_probe <pages_dir> [<pages_dir> ...]

    Reads the pNN.layout.txt dumps written by dump_pages.py and prints counts:
    numeric against author-year bracket citations, figure and table captions (the
    numbers found), numbered section and subsection headings (the numbers found),
    numbered display equations, the share of full-width text lines (one- against
    two-column setting), and the font names with their line counts. Only numbers
    and font names are printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for name in argv:
        style_probe_dir(Path(name))
    return 0


# ---- figure_placement (from pdf_rebuild/figure_placement.py) ----
NEWLABEL = re.compile(r"\\newlabel\{(fig:[^}]*)\}\{\{([^}]*)\}\{([^}]*)\}")
MENTION = {"en": r"(?:Figure|Fig\.)\s*(\d+)(?!\d)", "zh": "\u56fe\\s*(\\d+)(?!\\d)"}
CAPTION = {
    "en": re.compile(r"^(?:Figure|Fig\.)\s*\d+[.:]"),
    "zh": re.compile("^\u56fe\\s*\\d+[\uff1a:.]"),
}
LEADING_NUMBER = re.compile(r"\d+")


def figure_placement(argv: list[str]) -> int:
    """Where the figures of a built PDF stand against their first reference.

    Usage:
        figure_placement <paper_dir> [--en]

    Reads the `.aux` of the build (`en/main.aux`, or `zh/main.aux`) for the page
    of every `\\label{fig:N}`, and the text layer of the PDF for the first page
    that mentions the figure in running text ("Figure 3", "Fig. 3" or the Chinese
    figure label followed by a number;
    caption lines and list-of-figures lines do not count). A figure is in place
    when it stands at most three pages before the page of its first mention (the
    print may show a figure before the text names it) or at most two pages after
    it. Stdout carries page numbers only.
    Exit code 1 when a figure is out of place - the symptom of floats that piled
    up at the end of the document because an earlier float could not be placed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=figure_placement.__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--en", action="store_true")
    options = parser.parse_args(argv)
    side = "en" if options.en else "zh"
    root = options.paper_dir.resolve() / side
    figures: dict[int, tuple[str, int]] = {}
    for label, number, page in NEWLABEL.findall(
        (root / "main.aux").read_text(encoding="utf-8", errors="replace")
    ):
        leading = LEADING_NUMBER.match(number)
        if leading:
            figures[int(leading.group(0))] = (label, int(page))
    first_mention: dict[int, int] = {}
    with fitz.open(root / "main.pdf") as doc:
        total = doc.page_count
        for number, page in enumerate(doc, start=1):
            for line in page.get_text("text").split("\n"):
                stripped = line.strip()
                if (
                    CAPTION[side].match(stripped)
                    or "...." in stripped
                    or "\u00b7" in stripped
                ):
                    continue
                for match in re.finditer(MENTION[side], stripped):
                    found = int(match.group(1))
                    first_mention.setdefault(found, number)
    missing = sorted(set(figures) - set(first_mention))
    out_of_place = []
    for number in sorted(figures):
        _label, figure_page = figures[number]
        mention_page = first_mention.get(number)
        ok = (
            mention_page is not None
            and mention_page - 3 <= figure_page <= mention_page + 2
        )
        if not ok:
            out_of_place.append(
                f"fig{number}(mention={mention_page},figure=p{figure_page})"
            )
        print(
            f"fig{number:<2} mention=p{mention_page} figure=p{figure_page} "
            f"{'ok' if ok else 'OUT OF PLACE'}"
        )
    print(
        f"side={side} pages={total} figures={len(figures)} out_of_place={len(out_of_place)} "
        f"unreferenced={len(missing)}"
    )
    if out_of_place:
        print(" ".join(out_of_place))
    return 1 if out_of_place else 0


# ---- part_stats (from pdf_rebuild/part_stats.py) ----
def stats(path: Path) -> dict[str, object]:
    text = PARTS.read_text(path)
    body = PARTS.without_comments(text)
    structure = PARTS.structure(text)
    lines = PARTS.strip_blank(text.split("\n"))
    return {
        "part": int(re.search(r"\d+", path.stem).group(0)),
        "lines": text.count("\n"),
        "markers": [
            int(m.group(1))
            for m in map(PARTS.MARK_RE.match, map(str.strip, lines))
            if m
        ],
        "braceDepth": structure["braceDepth"],
        "cite": len(structure["cite"]),
        "citeKeysWithSpaces": [key for key in structure["cite"] if " " in key],
        "label": len(structure["label"]),
        "ref": len(structure["ref"]),
        "bibitem": len(re.findall(r"\\bibitem", body)),
        "footnote": len(re.findall(r"\\footnote", body)),
        "figure": structure["env"].count("figure"),
        "table": structure["env"].count("table"),
        "equation": structure["env"].count("equation"),
        "mathOdd": structure["mathDelims"] % 2,
        "cr": text.count("\r"),
        "startsContinuation": len(lines) > 1 and lines[1].strip() == PARTS.CONT_START,
        "endsContinuation": bool(lines) and lines[-1].strip() == PARTS.CONT_END,
    }


def part_stats(argv: list[str]) -> int:
    """Structural counts of the part files of a paper (counts and keys only).

    Usage:
        part_stats <paper_dir> [--zh]

    Prints one JSON line per part file (_work/part<N>.tex, or _work/zh_part<N>.tex
    with --zh): lines, pagebreak markers, brace balance, cite / label / ref counts,
    keys that contain a space, footnotes, figures, tables, equations, whether the
    math delimiters are balanced, CR characters, and the continuation markers at the
    part boundaries. No paper text is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=part_stats.__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--zh", action="store_true")
    options = parser.parse_args(argv)
    prefix = "zh_part" if options.zh else "part"
    for _number, path in PARTS.part_files(options.paper_dir.resolve(), prefix):
        print(json.dumps(stats(path), ensure_ascii=False))
    return 0


# ---- zh_parity (from pdf_rebuild/zh_parity.py) ----
DISPLAY_RES = [
    re.compile(r"\\\[.*?\\\]", re.DOTALL),
    re.compile(
        r"\\begin\{(equation|align|gather|multline)\*?}.*?\\end\{\1\*?\}", re.DOTALL
    ),
]
INLINE_RE = re.compile(r"(?<!\\)\$(.+?)(?<!\\)\$", re.DOTALL)
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
EN_SENTENCE_RE = re.compile(r"[.!?](?=\s|$|[)}\]])")
ZH_SENTENCE_RE = re.compile(r"[\u3002\uff01\uff1f]")
EN_WORD_RE = re.compile(r"[A-Za-z]{3,}")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
VERBATIM_RE = re.compile(
    r"\\begin\{(verbatim\*?|lstlisting|minted)\}.*?\\end\{\1\}", re.DOTALL
)
BIB_RE = re.compile(r"\\begin\{thebibliography\}.*?\\end\{thebibliography\}", re.DOTALL)
MARKER_RE = re.compile(r"^%%.*$", re.MULTILINE)


def math_segments(body: str) -> tuple[list[str], list[str]]:
    """Display and inline math segments, whitespace-normalised, in order."""
    display, inline = [], []
    for pattern in DISPLAY_RES:
        display.extend(
            re.sub(r"\s+", " ", m.group(0)).strip() for m in pattern.finditer(body)
        )
        body = pattern.sub(" MATHDSP ", body)
    inline = [re.sub(r"\s+", " ", m.group(1)).strip() for m in INLINE_RE.finditer(body)]
    return display, inline


def diff_counts(en: list[str], zh: list[str]) -> list[int]:
    """[en count, zh count, segments of en missing from zh, segments of zh new]."""
    return [
        len(en),
        len(zh),
        sum((Counter(en) - Counter(zh)).values()),
        sum((Counter(zh) - Counter(en)).values()),
    ]


def blocks_of(text: str) -> list[str]:
    body = "\n".join(
        line
        for line in PARTS.without_comments(text).split("\n")
        if not MARKER_RE.match(line)
    )
    return [block for block in re.split(r"\n\s*\n", body) if block.strip()]


def untranslated_lines(text: str) -> list[int]:
    numbers = []
    body = VERBATIM_RE.sub(" ", BIB_RE.sub(" ", text))
    for number, line in enumerate(body.split("\n"), start=1):
        stripped = line.strip()
        if stripped.startswith("%"):
            continue
        if len(EN_WORD_RE.findall(stripped)) >= 4 and not CJK_RE.search(stripped):
            numbers.append(number)
    return numbers


def check(paper: Path, number: int) -> dict[str, object]:
    en = (paper / "_work" / f"part{number}.tex").read_text(encoding="utf-8")
    zh = (paper / "_work" / f"zh_part{number}.tex").read_text(encoding="utf-8")
    result: dict[str, object] = {
        "part": number,
        "structure": PARTS.compare_structure(en, zh),
    }
    en_display, en_inline = math_segments(PARTS.without_comments(en))
    zh_display, zh_inline = math_segments(PARTS.without_comments(zh))
    result["math"] = {
        "display": diff_counts(en_display, zh_display),
        "inline": diff_counts(en_inline, zh_inline),
    }
    en_blocks, zh_blocks = blocks_of(en), blocks_of(zh)
    number_diff, cite_diff, sentence_diff = [], [], []
    if len(en_blocks) == len(zh_blocks):
        for index, (en_block, zh_block) in enumerate(
            zip(en_blocks, zh_blocks), start=1
        ):
            if sorted(NUMBER_RE.findall(en_block)) != sorted(
                NUMBER_RE.findall(zh_block)
            ):
                number_diff.append(index)
            if PARTS.CITE_RE.findall(en_block) != PARTS.CITE_RE.findall(zh_block):
                cite_diff.append(index)
            en_sentences = len(EN_SENTENCE_RE.findall(en_block))
            zh_sentences = len(ZH_SENTENCE_RE.findall(zh_block))
            if abs(en_sentences - zh_sentences) >= 2:
                sentence_diff.append([index, en_sentences, zh_sentences])
    result["blocks"] = {
        "en": len(en_blocks),
        "zh": len(zh_blocks),
        "numberDiff": number_diff,
        "citeDiff": cite_diff,
        "sentenceDiff": sentence_diff,
    }
    result["untranslatedLines"] = untranslated_lines(zh)
    return result


def zh_parity(argv: list[str]) -> int:
    """Deterministic parity of one Chinese part against its English part (no text).

    Usage:
        zh_parity <paper_dir> <N> [<N> ...]

    Compares _work/part<N>.tex with _work/zh_part<N>.tex and prints one JSON line
    per part with what differs, by position only:
      structure   cite keys, labels, refs, environments, includegraphics arguments,
                  brace balance and math delimiters (as in parts.py zh-check)
      math        inline and display math segments as whitespace-normalised
                  multisets: counts on both sides and how many segments differ
      blocks      blank-line separated blocks: counts on both sides; blocks whose
                  multiset of numeric tokens differs; blocks whose multiset of
                  citation keys differs; blocks whose number of sentence ends
                  differs by two or more (English . ! ? against Chinese
                  \u3002\uff01\uff1f)
      untranslated   line numbers of zh lines that hold at least four English words
                  of three or more letters and no CJK character, outside comments,
                  the bibliography and verbatim
    No text is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) < 2:
        raise SystemExit(zh_parity.__doc__)
    paper = Path(argv[0]).resolve()
    failed_any = False
    for number in (int(value) for value in argv[1:]):
        result = check(paper, number)
        print(json.dumps(result, ensure_ascii=False))
        math = result["math"]
        failed_any |= bool(
            result["structure"]
            or math["display"][2]
            or math["display"][3]
            or math["inline"][2]
            or math["inline"][3]
            or result["blocks"]["en"] != result["blocks"]["zh"]
        )
    return 1 if failed_any else 0


TOOLS = {
    "label_probe": label_probe,
    "style_probe": style_probe,
    "figure_placement": figure_placement,
    "part_stats": part_stats,
    "zh_parity": zh_parity,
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
