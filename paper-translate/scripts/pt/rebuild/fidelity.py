"""Fidelity reports of a rebuilt PDF against its source (counts and reports).

Usage: python -I -X utf8 pt/rebuild/fidelity.py <tool> [args...]
Tools:
    word_fidelity    Word multiset fidelity of a build PDF against the text-layer dump.
    ngram_fidelity   Letter n-gram fidelity of a build PDF against the source text layer.
    number_fidelity  Digit-run fidelity of a build PDF against the restored text dump.
    pdf_fidelity     Word-level check of a build PDF against the source PDF (JSON report).
"""

from __future__ import annotations

import argparse
import collections
import difflib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import fitz

# ---- word_fidelity (from pdf_rebuild/word_fidelity.py) ----
WORD_FIDELITY_LINE_RE = re.compile(
    r"^  \(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+)\) \| h=[\d.]+ "
    r"\| indent=(\d+) \| ([^|]*) \| (.*)$"
)
SCRIPT_RE = re.compile(r"[_^]\{[^}]*\}")
MATH_MARK_RE = re.compile(r"[{}\\$=&]")
LETTERS_RE = re.compile(r"[^A-Za-z]")
WORD_FIDELITY_FOLIO_ZONE = 60.0
MATH_FONT_PREFIXES = (
    "CMMI",
    "CMSY",
    "CMEX",
    "CMMIB",
    "CMBSY",
    "MSBM",
    "LMMath",
    "ESINT",
)
MIN_LENGTH = 2


def norm(token: str) -> str | None:
    """Letters only, lower case; None for tokens that carry math markup."""
    cleaned = SCRIPT_RE.sub("", token)
    if MATH_MARK_RE.search(cleaned):
        return None
    letters = LETTERS_RE.sub("", cleaned).lower()
    if len(letters) < MIN_LENGTH:
        return None
    return letters


def join_hyphen(rows: list[str], is_continuation) -> list[str]:
    """Merge a row that ends in a hyphen with the row that continues it."""
    out: list[str] = []
    index = 0
    while index < len(rows):
        text = rows[index].rstrip()
        while (
            text.endswith("-")
            and index + 1 < len(rows)
            and is_continuation(rows[index + 1])
            and re.match(r"[a-z]", rows[index + 1].strip())
        ):
            index += 1
            text = text[:-1] + rows[index].strip()
        out.append(text)
        index += 1
    return out


def source_rows(path: Path, body_y: tuple[float, float]) -> list[str]:
    """Text rows inside the body band; a paragraph first line gets a margin."""
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        match = WORD_FIDELITY_LINE_RE.match(line)
        if not match:
            continue
        y0, y1 = float(match.group(2)), float(match.group(4))
        if body_y[0] <= y0 and y1 <= body_y[1]:
            margin = "    " if int(match.group(5)) >= 6 else ""
            rows.append(margin + match.group(7).strip())
    return rows


def source_words(
    pages_dir: Path, first: int, last: int, body_y: tuple[float, float]
) -> dict:
    """Per source page: the Counter of normalised words."""
    per_page: dict[int, Counter[str]] = {}
    for number in range(first, last + 1):
        path = pages_dir / f"p{number:02d}.layout.txt"
        if not path.exists():
            continue
        rows = source_rows(path, body_y)
        counter: Counter[str] = Counter()
        for text in join_hyphen(rows, lambda nxt: not nxt.startswith("    ")):
            for token in text.split():
                word = norm(token)
                if word:
                    counter[word] += 1
        per_page[number] = counter
    return per_page


def build_words(pdf: Path) -> Counter[str]:
    """Normalised words of the build, math fonts and page numbers excluded."""
    counter: Counter[str] = Counter()
    with fitz.open(pdf) as doc:
        for page in doc:
            lines: list[str] = []
            for block in page.get_text("dict")["blocks"]:
                if block["type"] != 0:
                    continue
                for line in block["lines"]:
                    if line["bbox"][1] > page.rect.height - WORD_FIDELITY_FOLIO_ZONE:
                        continue
                    parts = [
                        span["text"]
                        for span in line["spans"]
                        if not span["font"].startswith(MATH_FONT_PREFIXES)
                    ]
                    lines.append("".join(parts).strip())
            joined = join_hyphen(lines, lambda _row: True)
            for text in joined:
                for token in text.split():
                    word = norm(token)
                    if word:
                        counter[word] += 1
    return counter


def word_fidelity(argv: list[str]) -> int:
    """Word-level fidelity of a rebuilt PDF against the text-layer dump (counts only).

    Usage:
        word_fidelity <pages_dir> <build.pdf> <report.txt>
            [--pages A-B] [--body-y y0,y1]

    Compares the words of the source (the pNN.layout.txt dumps written by
    dump_pages.py) with the words of a rebuilt PDF, as multisets, after a common
    normalisation: script marks (^{..}, _{..}) removed, everything but letters
    dropped, lower case; tokens that still carry math markup are skipped on the
    source side, glyphs set in a math font on the build side. Line-end hyphen
    breaks are joined on both sides. Rows outside --body-y (running heads, page
    numbers) are ignored; --pages restricts the source pages (to compare one
    part against its test build).

    The report lists, per source page, the source words that the build lacks and
    the build words the source lacks (the latter once for the whole document).
    Stdout carries the counts only. The comparison is only as good as the text
    layer: trust it for a typeset source, not for an OCR layer.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=word_fidelity.__doc__)
    parser.add_argument("pages_dir", type=Path)
    parser.add_argument("build_pdf", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pages", default="")
    parser.add_argument("--body-y", default="0,10000")
    options = parser.parse_args(argv)
    first, last = 1, 0
    if options.pages:
        bounds = options.pages.split("-")
        first, last = int(bounds[0]), int(bounds[-1])
    if not last:
        last = max(
            int(path.stem.split(".")[0][1:])
            for path in options.pages_dir.glob("p[0-9][0-9].txt")
        )
    body_y = tuple(float(value) for value in options.body_y.split(","))
    per_page = source_words(options.pages_dir, first, last, body_y)
    build = build_words(options.build_pdf)
    source_total: Counter[str] = Counter()
    missing_total: Counter[str] = Counter()
    lines = [
        f"source pages {first}-{last}, build {options.build_pdf.name}",
        "per page: source words not found in the build (multiset difference)",
    ]
    for number in sorted(per_page):
        missing = per_page[number] - build
        source_total += per_page[number]
        missing_total += missing
        words = " ".join(sorted(missing.elements()))
        lines.append(
            f"p{number:02d} src={sum(per_page[number].values())}"
            f" missing={sum(missing.values())}: {words}"
        )
    extra = build - source_total
    lines.append(f"build words not found in the source: {sum(extra.values())}")
    lines.append(" ".join(sorted(extra.elements())))
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    n_source, n_missing, n_extra = (
        sum(source_total.values()),
        sum(missing_total.values()),
        sum(extra.values()),
    )
    coverage = (n_source - n_missing) / n_source if n_source else 0.0
    print(
        f"source_words={n_source} missing={n_missing} extra={n_extra}"
        f" coverage={coverage:.4f} pages={len(per_page)} report={options.report.name}"
    )
    return 0


# ---- ngram_fidelity (from pdf_rebuild/ngram_fidelity.py) ----
NOT_LETTERS = re.compile(r"[^a-z]")
HYPHEN_END = re.compile(r"-\n(?=[a-z])")
SCRIPT_MARK = re.compile(r"[_^]\{[^}]*\}")


def letters(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return NOT_LETTERS.sub("", SCRIPT_MARK.sub("", text))


def ngrams(text: str, n: int) -> Counter[str]:
    return Counter(text[index : index + n] for index in range(len(text) - n + 1))


def ngram_fidelity_source_pages(pages_dir: Path, n: int) -> dict[int, Counter[str]]:
    result: dict[int, Counter[str]] = {}
    for path in sorted(pages_dir.glob("p[0-9][0-9].txt")):
        text = HYPHEN_END.sub("", path.read_text(encoding="utf-8", errors="replace"))
        result[int(path.name[1:3])] = ngrams(letters(text), n)
    return result


def build_ngrams(pdf: Path, n: int) -> Counter[str]:
    counter: Counter[str] = Counter()
    with fitz.open(pdf) as doc:
        for page in doc:
            counter.update(ngrams(letters(page.get_text("text")), n))
    return counter


def ngram_fidelity(argv: list[str]) -> int:
    """Letter n-gram fidelity of a rebuilt PDF against the text layer of its source.

    Usage:
        ngram_fidelity <pages_dir> <build.pdf> <report.txt>
            [--pages A-B] [--n 5]

    A word-level comparison is fragile when the two text layers segment words
    differently (spurious spaces inside justified words, glued words, small caps).
    Here both sides are reduced to their letters (case-folded, ligatures folded,
    everything else dropped), so word boundaries do not matter: the source, page
    by page (`pNN.txt` of the dump format; a hyphen at a line end is joined), and
    the build (text layer of the PDF). The report lists, per source page, how many
    of its n-grams the build lacks in its whole text, and at the end the n-grams
    the build has in excess. Text inside graphics exists only on the source side,
    so pages carrying figures start with a floor of missing n-grams. Stdout
    carries the counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=ngram_fidelity.__doc__)
    parser.add_argument("pages_dir", type=Path)
    parser.add_argument("build_pdf", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pages", default="")
    parser.add_argument("--n", type=int, default=5)
    options = parser.parse_args(argv)
    per_page = ngram_fidelity_source_pages(options.pages_dir, options.n)
    if options.pages:
        first, last = (int(value) for value in options.pages.split("-"))
        per_page = {
            number: counter
            for number, counter in per_page.items()
            if first <= number <= last
        }
    build = build_ngrams(options.build_pdf, options.n)
    total = missing_total = 0
    lines = [
        f"build {options.build_pdf.name} (n={options.n})",
        "per source page: n-grams the build lacks",
    ]
    for number in sorted(per_page):
        missing = per_page[number] - build
        count = sum(per_page[number].values())
        total += count
        missing_total += sum(missing.values())
        page_missing = sum(missing.values())
        coverage = 1 - page_missing / count if count else 0.0
        lines.append(
            f"p{number:02d} src={count} missing={page_missing} coverage={coverage:.4f}"
        )
    source_total: Counter[str] = Counter()
    for counter in per_page.values():
        source_total += counter
    extra = build - source_total
    lines.append(f"n-grams the build has in excess: {sum(extra.values())}")
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    coverage = (total - missing_total) / total if total else 0.0
    print(
        f"source_ngrams={total} missing={missing_total} extra={sum(extra.values())}"
        f" coverage={coverage:.4f} pages={len(per_page)} report={options.report.name}"
    )
    return 0


# ---- number_fidelity (from pdf_rebuild/number_fidelity.py) ----
NUMBER_FIDELITY_LINE_RE = re.compile(
    r"^  \(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+)\) \| h=[\d.]+ \| indent=\d+ \| ([^|]*) \| (.*)$"
)
DIGIT_RE = re.compile(r"\d+")
NUMBER_FIDELITY_FOLIO_ZONE = 60.0


def runs(text: str) -> Counter[str]:
    return Counter(DIGIT_RE.findall(text))


def number_fidelity_source_pages(
    pages_dir: Path, body_y: tuple[float, float]
) -> dict[int, Counter[str]]:
    per_page: dict[int, Counter[str]] = {}
    for path in sorted(pages_dir.glob("p[0-9][0-9].layout.txt")):
        counter: Counter[str] = Counter()
        for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
            match = NUMBER_FIDELITY_LINE_RE.match(line)
            if (
                match
                and body_y[0] <= float(match.group(2))
                and float(match.group(4)) <= body_y[1]
            ):
                counter.update(runs(match.group(6)))
        per_page[int(path.name[1:3])] = counter
    return per_page


def build_runs(pdf: Path) -> Counter[str]:
    counter: Counter[str] = Counter()
    with fitz.open(pdf) as doc:
        for page in doc:
            for block in page.get_text("blocks"):
                if block[1] > page.rect.height - NUMBER_FIDELITY_FOLIO_ZONE:
                    continue
                counter.update(runs(block[4]))
    return counter


def number_fidelity(argv: list[str]) -> int:
    """Numeric fidelity of a rebuilt PDF against the restored text dump (counts).

    Usage:
        number_fidelity <pages_dir> <build.pdf> <report.txt>
            [--body-y y0,y1] [--pages A-B]

    The numbers of the document as one multiset of digit runs, the source side
    being the restored text layer (_work/pages, written by dump_pages.py) - for a
    PDF whose own text layer carries no digits. Digit runs are used because the
    text extractors of source and build glue and break tokens differently around
    footnote marks, citation brackets and line ends: "16The" in the build and
    "^{16}The" in the dump both give 16; "191-" + "198" and "191-198" both give
    191 and 198. The letters of a token are covered by word_fidelity.py.

    Rows outside --body-y (running heads, page numbers) are ignored on the source
    side, the page-number zone on the build side. The report lists, per source
    page, the digit runs the build lacks, and at the end the runs the build has in
    excess. Stdout carries the counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=number_fidelity.__doc__)
    parser.add_argument("pages_dir", type=Path)
    parser.add_argument("build_pdf", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--body-y", default="0,10000")
    parser.add_argument(
        "--pages", default="", help="source page range A-B (default: all)"
    )
    options = parser.parse_args(argv)
    body_y = tuple(float(value) for value in options.body_y.split(","))
    per_page = number_fidelity_source_pages(options.pages_dir, body_y)
    if options.pages:
        first, last = (int(value) for value in options.pages.split("-"))
        per_page = {
            number: counter
            for number, counter in per_page.items()
            if first <= number <= last
        }
    build = build_runs(options.build_pdf)
    source_total: Counter[str] = Counter()
    missing_total: Counter[str] = Counter()
    lines = [
        f"build {options.build_pdf.name}",
        "per source page: digit runs the build lacks",
    ]
    for number in sorted(per_page):
        missing = per_page[number] - build
        source_total += per_page[number]
        missing_total += missing
        words = " ".join(sorted(missing.elements()))
        lines.append(
            f"p{number:02d} src={sum(per_page[number].values())}"
            f" missing={sum(missing.values())}: {words}"
        )
    extra = build - source_total
    lines.append(f"digit runs the build has in excess: {sum(extra.values())}")
    lines.append(" ".join(sorted(extra.elements())))
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    n_source, n_missing, n_extra = (
        sum(source_total.values()),
        sum(missing_total.values()),
        sum(extra.values()),
    )
    coverage = (n_source - n_missing) / n_source if n_source else 0.0
    print(
        f"source_digit_runs={n_source} missing={n_missing} extra={n_extra}"
        f" coverage={coverage:.4f} pages={len(per_page)} report={options.report.name}"
    )
    return 0


# ---- helpers of pdf_fidelity (from pdf_fidelity/pdfwords.py) ----
# Shared text-layer extraction and normalization helpers. Span classes:
#   source : R / I / B / BI = body text (Times clone), M = math (CM fonts),
#            X = other (line-number gutter, running header, figure internals)
#   build  : T = body text (Latin Modern), M = math (CM fonts), X = other
#            (figure internals)
LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
}
ITALIC_FONTS = {"NimbusRomNo9L-ReguItal", "NimbusRomNo9L-MediItal"}
BOLD_FONTS = {"NimbusRomNo9L-Medi", "NimbusRomNo9L-MediItal"}
TEXT_FAMS = frozenset({"R", "I", "B", "BI"})
BUILD_TEXT_PREFIX = "LMRoman"
# Source blocks that are display math or the table body (handled by hand).
HAND_BLOCKS = {(1, 14), (1, 15), (1, 16), (1, 17), (1, 18), (3, 2), (3, 3)}
# Source blocks that are float captions / the table itself.
SOURCE_FLOAT_BLOCKS = {(2, 34), (2, 57), (3, 1), (3, 2), (3, 3), (4, 39)}
SOURCE_CAPTION_BLOCKS = [(2, 34), (2, 57), (4, 39), (3, 1)]
HEADER_Y_MAX = 40  # source: running header / page number above this
GUTTER_X_MAX = 40  # source: line numbers left of this
BUILD_MARGIN_Y = 60  # build: header above / footer below (page height - 60)


def base_font(name: str) -> str:
    return name.split("+", 1)[1] if "+" in name else name


def family(font: str) -> str:
    """R / I / B / BI for source body text, M for math fonts, X for anything else."""
    base = base_font(font)
    if base.startswith("CM"):
        return "M"
    if base in ITALIC_FONTS and base in BOLD_FONTS:
        return "BI"
    if base in ITALIC_FONTS:
        return "I"
    if base in BOLD_FONTS:
        return "B"
    if base == "NimbusRomNo9L-Regu":
        return "R"
    return "X"


def build_family(font: str) -> str:
    """T for the text font of the build (Latin Modern), M for math, X for other."""
    base = base_font(font)
    if base.startswith(BUILD_TEXT_PREFIX):
        return "T"
    if base.startswith("CM"):
        return "M"
    return "X"


def source_span_keep(sp: dict, with_math: bool = False) -> bool:
    """Body span of the source: below the running header, right of the gutter."""
    if sp["bbox"][1] < HEADER_Y_MAX or sp["bbox"][2] < GUTTER_X_MAX:
        return False
    fam = family(sp["font"])
    return fam in TEXT_FAMS or (with_math and fam == "M")


def build_span_keep(sp: dict, with_math: bool = False) -> bool:
    """Text span of the build: text font (plus math optionally), without the
    running header, the page number and the figure-internal text."""
    _x0, y0, _x1, y1 = sp["bbox"]
    if y1 < BUILD_MARGIN_Y or y0 > 792 - BUILD_MARGIN_Y:
        return False
    fam = build_family(sp["font"])
    return fam == "T" or (with_math and fam == "M")


def page_lines(page: fitz.Page, span_keep) -> list[dict]:
    """Group spans into lines. Every span of a line is returned with a boolean
    ``keep`` (span_keep result); a line is returned if it has >= 1 kept span."""
    flags = (
        fitz.TEXT_PRESERVE_WHITESPACE
        | fitz.TEXT_PRESERVE_LIGATURES
        | fitz.TEXT_MEDIABOX_CLIP
    )
    td = page.get_text("dict", flags=flags)
    lines = []
    for bno, b in enumerate(td["blocks"]):
        if b["type"] != 0:
            continue
        for lno, ln in enumerate(b["lines"]):
            spans = [dict(sp, keep=bool(span_keep(sp))) for sp in ln["spans"]]
            if not any(sp["keep"] for sp in spans):
                continue
            xs = [sp["bbox"] for sp in spans if sp["keep"]]
            lines.append(
                {
                    "page": page.number + 1,
                    "block": bno,
                    "line": lno,
                    "spans": spans,
                    "bbox": (
                        min(b[0] for b in xs),
                        min(b[1] for b in xs),
                        max(b[2] for b in xs),
                        max(b[3] for b in xs),
                    ),
                    "text": join_spans(spans, lambda sp: sp["keep"]),
                }
            )
    return lines


def join_spans(spans: list[dict], pred) -> str:
    """Text of the spans accepted by pred. A space is inserted where a rejected
    span (typically math) sits between two accepted spans, so that words on
    both sides of an inline formula never merge into one token."""
    out = []
    gap = False
    for sp in spans:
        if pred(sp):
            if out and gap:
                out.append(" ")
            out.append(sp["text"])
            gap = False
        elif out:
            gap = True
    return "".join(out)


def select(lines: list[dict], pred) -> list[dict]:
    """Restrict the spans of each line to those accepted by pred (drops lines
    that become empty) and rebuild the line text with join_spans."""
    out = []
    for ln in lines:
        spans = [sp for sp in ln["spans"] if sp["keep"] and pred(sp)]
        if not spans:
            continue
        out.append(
            {
                "page": ln["page"],
                "block": ln["block"],
                "line": ln["line"],
                "spans": spans,
                "text": join_spans(ln["spans"], lambda sp: sp["keep"] and pred(sp)),
                "bbox": (
                    min(s["bbox"][0] for s in spans),
                    min(s["bbox"][1] for s in spans),
                    max(s["bbox"][2] for s in spans),
                    max(s["bbox"][3] for s in spans),
                ),
            }
        )
    return out


def sort_rows(lines: list[dict], tol: float = 2.5) -> list[dict]:
    """Sort lines by vertical position; fragments on the same row go by x."""
    rows: list[list[dict]] = []
    for ln in sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0])):
        if rows and ln["bbox"][1] - rows[-1][-1]["bbox"][1] < tol:
            rows[-1].append(ln)
        else:
            rows.append([ln])
    out = []
    for row in rows:
        out.extend(sorted(row, key=lambda l: l["bbox"][0]))
    return out


def source_flow(src_pdf: str, with_math: bool = False) -> list[list[dict]]:
    """Reading-order flow of source lines: per page [wide, left column, right].

    A line counts as wide when it spans both columns or when it shares its
    row with a wide line (e.g. the two author names beside each other)."""
    doc = fitz.open(src_pdf)
    flow = []
    for page in doc:
        lines = page_lines(page, lambda sp: source_span_keep(sp, with_math))
        wide = [ln for ln in lines if ln["bbox"][0] < 300 and ln["bbox"][2] > 306]
        wide_y = [(ln["bbox"][1] + ln["bbox"][3]) / 2 for ln in wide]
        head, left, right = [], [], []
        for ln in lines:
            x0, _, x1, _ = ln["bbox"]
            cy = (ln["bbox"][1] + ln["bbox"][3]) / 2
            if ln in wide or any(abs(cy - y) < 3 for y in wide_y):
                head.append(ln)
            elif (x0 + x1) / 2 < 306:
                left.append(ln)
            else:
                right.append(ln)
        flow.append(sort_rows(head) + sort_rows(left) + sort_rows(right))
    return flow


def build_flow(build_pdf: str, with_math: bool = False) -> list[list[dict]]:
    """Lines of the build per page, sorted by position (rows by x)."""
    doc = fitz.open(build_pdf)
    return [
        sort_rows(page_lines(page, lambda sp: build_span_keep(sp, with_math)))
        for page in doc
    ]


def join_hyphenated(lines: list[dict], is_text) -> list[dict]:
    """Merge a line that ends with a hyphen/dash into the following line."""
    out = []
    for ln in lines:
        if out:
            prev = out[-1]
            last = prev["spans"][-1]
            txt = prev["text"].rstrip()
            first_char = ln["text"].lstrip()[:1]
            if (
                txt
                and txt[-1] in "-\u2013"
                and is_text(last["font"])
                and is_text(ln["spans"][0]["font"])
                and txt[-2:-1].isalnum()
                and first_char.isalnum()
                and len(re.findall(r"[A-Za-z]", txt)) >= 3
            ):
                prev = dict(prev)
                prev["text"] = txt + ln["text"]
                prev["spans"] = prev["spans"] + ln["spans"]
                prev["bbox"] = (
                    prev["bbox"][0],
                    prev["bbox"][1],
                    ln["bbox"][2],
                    ln["bbox"][3],
                )
                out[-1] = prev
                continue
        out.append(ln)
    return out


def norm_token(tok: str) -> list[str]:
    """Normalize one whitespace-delimited chunk into word tokens: expand
    ligatures, strip accents, lowercase, then split on every non-alphanumeric
    character (so punctuation, dashes and math operators are separators and
    spacing differences inside formulas cannot merge or split words)."""
    tok = "".join(LIGATURES.get(ch, ch) for ch in tok)
    tok = unicodedata.normalize("NFKD", tok)
    tok = "".join(ch for ch in tok if not unicodedata.combining(ch))
    tok = unicodedata.normalize("NFKC", tok).lower()
    # punctuation, dashes and math signs are dropped (not separators), so that a
    # word joined across a line-end hyphen and an unbroken word give one token
    return (
        ["".join(ch for ch in tok if ch.isalnum())]
        if any(ch.isalnum() for ch in tok)
        else []
    )


def tokens(lines: list[dict], famfn, fams, join: bool = True) -> list[str]:
    """Normalized word tokens of the spans with the given font families."""
    toks: list[str] = []
    for text in lines_text(lines, famfn, fams, join):
        for chunk in re.findall(r"\S+", text):
            toks.extend(norm_token(chunk))
    return toks


def lines_text(lines: list[dict], famfn, fams, join: bool = True) -> list[str]:
    """Raw (un-normalized) text of the lines restricted to the given families."""
    lines = select(lines, lambda sp: famfn(sp["font"]) in fams)
    if join:
        lines = join_hyphenated(lines, lambda font: famfn(font) in fams)
    return [ln["text"] for ln in lines]


# ---- pdf_fidelity (from pdf_fidelity/fidelity.py) ----
SRC_TEXT = TEXT_FAMS
SRC_ALL = TEXT_FAMS | {"M"}
BLD_TEXT = {"T"}
BLD_ALL = {"T", "M"}
EQ_NUMBER = re.compile(r"\(\d+\)")
REF_LABEL = re.compile(r"(Fig\.|Table|Eq\.)\s*(\d+)")


def eq_number_line(ln: dict) -> bool:
    """Display-equation number: a line that consists of a lone '(N)' at the
    right margin (text font on both sides; excluded from the word check)."""
    return bool(EQ_NUMBER.fullmatch(ln["text"].strip()) and ln["bbox"][0] > 500)


def context(lines: list[dict], famfn, fams, token: str) -> str:
    for ln in select(lines, lambda sp: famfn(sp["font"]) in fams):
        for t in re.findall(r"\S+", ln["text"]):
            if token in norm_token(t):
                return f"p{ln.get('page')} {ln['text'].strip()[:90]}"
    return "?"


def classify(tok: str) -> str:
    if tok.isdigit():
        return "number"
    if len(tok) == 1:
        return "single-letter variable"
    if any("\u0370" <= ch <= "\u03ff" for ch in tok):
        return "greek / mixed math fragment"
    if tok in {"sin", "cos", "arcsin", "img"}:
        return "math operator / roman subscript"
    letters = [ch for ch in tok if ch.isalpha()]
    if letters and len(letters) <= 2 and any(ch.isdigit() for ch in tok):
        return "variable with index"
    return "word"


def multiset_diff(
    src: list[str], bld: list[str]
) -> tuple[collections.Counter, collections.Counter]:
    cs, cb = collections.Counter(src), collections.Counter(bld)
    return cs - cb, cb - cs


def drop_ref_numbers(toks: list[str]) -> list[str]:
    """Drop the number right after 'fig' / 'table' (math font in the source,
    text font in the build); these numbers are checked separately in D."""
    out = []
    i = 0
    while i < len(toks):
        out.append(toks[i])
        if toks[i] in ("fig", "table") and i + 1 < len(toks) and toks[i + 1].isdigit():
            i += 2
            continue
        i += 1
    return out


def sequence_diff(a: list[str], b: list[str], label: str) -> int:
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    n = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        n += 1
        print(
            f"    [{label}] {tag}: source[{i1}:{i2}]={a[i1:i2][:14]} "
            f"build[{j1}:{j2}]={b[j1:j2][:14]}"
        )
    if n == 0:
        print(f"    [{label}] sequences identical ({len(a)} tokens)")
    return n


def is_caption_start(ln: dict) -> bool:
    """First line of a float caption in the build: bold 'Fig. N.' / 'Table N.'."""
    sp = ln["spans"][0]
    return (
        "Bold" in base_font(sp["font"])
        and re.match(r"(Fig\.|Table)\s*\d+\.", ln["text"].lstrip()) is not None
    )


def sort_by_pos(lines: list[dict]) -> list[dict]:
    return sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0]))


def pdf_fidelity(argv: list[str]) -> int:
    """Word-level fidelity check: compiled build PDF against the source PDF.

    Usage: pdf_fidelity <src/paper.pdf> <en/main.pdf> <out_report.json>

    Checks
      B   text-font words only (source Times spans vs build Latin Modern text
          spans): multiset difference (missing / extra words)
      B2  order-sensitive sequence diff of the same words (body flow, captions)
      D   cross-reference numbers ("Fig. N", "Table N") on both sides
      A   all words incl. math fragments: multiset difference, residue grouped
          by category
    Source side excludes the line-number gutter, the running header / page
    number and the figure-internal text; build side excludes the running header,
    the page number, the figure-internal text and the equation numbers (typeset
    in math fonts in the source). Tokens are normalized: case, ligatures,
    accents, dashes/minus, punctuation; line-end hyphen breaks are joined.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    src, build, out_json = argv[0], argv[1], argv[2]
    report = {}
    s_lines = [ln for page in source_flow(src) for ln in page]
    s_lines_all = [ln for page in source_flow(src, with_math=True) for ln in page]

    doc = fitz.open(build)
    b_pages, b_pages_all = [], []
    for page in doc:
        b_pages.append(
            sort_rows(
                [
                    ln
                    for ln in page_lines(page, lambda sp: build_span_keep(sp))
                    if not eq_number_line(ln)
                ]
            )
        )
        b_pages_all.append(
            sort_rows(page_lines(page, lambda sp: build_span_keep(sp, with_math=True)))
        )
    b_lines = [ln for page in b_pages for ln in page]
    b_lines_all = [ln for page in b_pages_all for ln in page]
    # source: same exclusion of the display-equation numbers
    s_lines = [ln for ln in s_lines if not eq_number_line(ln)]
    report["build_pages"] = doc.page_count

    # ---------------- B: text-font words only ----------------
    s_tok = drop_ref_numbers(tokens(s_lines, family, SRC_TEXT))
    b_tok = drop_ref_numbers(tokens(b_lines, build_family, BLD_TEXT))
    missing, extra = multiset_diff(s_tok, b_tok)
    print("== B. text-font words only ==")
    print(
        f"source words: {len(s_tok)} (unique {len(set(s_tok))}); "
        f"build words: {len(b_tok)} (unique {len(set(b_tok))})"
    )
    print(f"source words missing from build: {sum(missing.values())}")
    for tok, n in missing.most_common():
        print(
            f"    MISSING x{n}: {tok!r}  <- {context(s_lines, family, SRC_TEXT, tok)}"
        )
    print(f"extra words in build: {sum(extra.values())}")
    for tok, n in extra.most_common():
        print(
            f"    EXTRA   x{n}: {tok!r}  <- {context(b_lines, build_family, BLD_TEXT, tok)}"
        )
    report["B"] = {
        "source_words": len(s_tok),
        "build_words": len(b_tok),
        "missing": sum(missing.values()),
        "extra": sum(extra.values()),
        "missing_tokens": dict(missing),
        "extra_tokens": dict(extra),
    }

    # ---------------- B2: order-sensitive sequence check ----------------
    print("== B2. order-sensitive sequence check (text-font words) ==")
    s_body = [
        ln for ln in s_lines if (ln["page"], ln["block"]) not in SOURCE_FLOAT_BLOCKS
    ]
    cap_blocks = {(ln["page"], ln["block"]) for ln in b_lines if is_caption_start(ln)}
    # table lines: on the page of the table header, lines between the header and
    # the first body-size line (font size >= 10.5 pt)
    table_blocks = set()
    for pno, page in enumerate(b_pages, start=1):
        hdr = [ln for ln in page if ln["text"].lstrip().startswith("Model, objective")]
        if not hdr:
            continue
        y_hdr = min(ln["bbox"][1] for ln in hdr)
        for ln in page:
            y0 = ln["bbox"][1]
            if y0 >= y_hdr - 1 and max(sp["size"] for sp in ln["spans"]) <= 10.5:
                table_blocks.add((pno, ln["block"]))
    print(
        f"    build float blocks: captions={sorted(cap_blocks)} table={sorted(table_blocks)}"
    )
    b_body = [
        ln
        for ln in b_lines
        if (ln["page"], ln["block"]) not in cap_blocks | table_blocks
    ]
    n_body = sequence_diff(
        drop_ref_numbers(tokens(s_body, family, SRC_TEXT)),
        drop_ref_numbers(tokens(b_body, build_family, BLD_TEXT)),
        "body",
    )
    n_cap = 0
    for key in SOURCE_CAPTION_BLOCKS:
        cap = [ln for ln in s_lines if (ln["page"], ln["block"]) == key]
        label = " ".join(tokens(cap, family, SRC_TEXT)[0:2])
        src_cap = sort_by_pos(cap)
        cands = []
        for bk in sorted(cap_blocks):
            blines = sort_by_pos([l for l in b_lines if (l["page"], l["block"]) == bk])
            if " ".join(tokens(blines, build_family, BLD_TEXT)[:2]) == label:
                cands.append(blines)
        print(
            f"    caption {label!r}: source lines={len(src_cap)} build candidates={len(cands)}"
        )
        if cands:
            n_cap += sequence_diff(
                tokens(src_cap, family, SRC_TEXT),
                tokens(cands[0], build_family, BLD_TEXT),
                f"caption {label}",
            )
        else:
            n_cap += 1
    report["B2"] = {"body_sequence_diffs": n_body, "caption_sequence_diffs": n_cap}

    # ---------------- D: cross-reference numbers ----------------
    print("== D. cross-reference numbers (Fig. N / Table N / Eq. N) ==")
    refs_src = collections.Counter()
    for t in lines_text(s_lines_all, family, SRC_ALL):
        refs_src.update(m.group(1) + m.group(2) for m in REF_LABEL.finditer(t))
    refs_bld = collections.Counter()
    for t in lines_text(b_lines_all, build_family, BLD_ALL):
        refs_bld.update(m.group(1) + m.group(2) for m in REF_LABEL.finditer(t))
    print(f"    source: {dict(sorted(refs_src.items()))}")
    print(f"    build:  {dict(sorted(refs_bld.items()))}")
    same_refs = refs_src == refs_bld
    print(f"    identical: {same_refs}")
    report["D"] = {
        "source": dict(refs_src),
        "build": dict(refs_bld),
        "identical": same_refs,
    }

    # ---------------- A: all words incl. math fragments ----------------
    print("== A. all words including math fragments ==")
    s_all = tokens(s_lines_all, family, SRC_ALL)
    b_all = tokens(b_lines_all, build_family, BLD_ALL)
    miss_a, extra_a = multiset_diff(s_all, b_all)
    print(f"source tokens: {len(s_all)}; build tokens: {len(b_all)}")
    print(f"source tokens missing from build: {sum(miss_a.values())}")
    cat_missing = collections.Counter()
    for tok, n in miss_a.most_common():
        cat_missing[classify(tok)] += n
        print(f"    MISSING x{n}: {tok!r} [{classify(tok)}]")
    print(f"extra tokens in build: {sum(extra_a.values())}")
    cat_extra = collections.Counter()
    for tok, n in extra_a.most_common():
        cat_extra[classify(tok)] += n
        print(f"    EXTRA   x{n}: {tok!r} [{classify(tok)}]")
    print(f"    residue categories (missing): {dict(cat_missing)}")
    print(f"    residue categories (extra):   {dict(cat_extra)}")
    report["A"] = {
        "source_tokens": len(s_all),
        "build_tokens": len(b_all),
        "missing": sum(miss_a.values()),
        "extra": sum(extra_a.values()),
        "missing_by_category": dict(cat_missing),
        "extra_by_category": dict(cat_extra),
        "missing_tokens": dict(miss_a),
        "extra_tokens": dict(extra_a),
    }

    Path(out_json).write_text(
        json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("report:", out_json)
    return 0


TOOLS = {
    "word_fidelity": word_fidelity,
    "ngram_fidelity": ngram_fidelity,
    "number_fidelity": number_fidelity,
    "pdf_fidelity": pdf_fidelity,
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
