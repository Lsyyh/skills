"""Layout probes of built PDFs (counts and coordinates only).

Usage: python -I -X utf8 pt/layout.py <tool> [args...]
Tools:
    ref_glue        Locate cross-reference macros that need the CJK-Latin glue in zh sources.
    punct_scan      Find half-width punctuation next to Chinese characters in a tex file.
    class_gaps      Histogram of horizontal gaps at character-class boundaries in a PDF.
    bracket_gaps    Gap between a closing bracket and the next character in a PDF.
    geo_probe       Per-page geometry and punctuation statistics of a PDF.
    heading_weights Weight check of heading lines in a PDF (font names, sizes, counts).
    shell_probe     Structural signals of a PDF text layer, counts only.
    caption_pages   Where captions, headings and boxes land in a PDF (labels and counts).
    pdf_en_lines    PDF-level scan for untranslated English text lines.
    pdf_meta        PDF metadata summary (title, author length, page count).
    cjk_pages       Per-page CJK character counts of a PDF.
    showoutput_diag Vertical list dump (\\showoutput) of a build, first page, dimensions only.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import fitz

# ---- ref_glue (from qa/ref_glue.py) ----
REF_GLUE_BS = chr(92)
MACRO = (
    re.escape(REF_GLUE_BS)
    + r"(?:(?:ref|autoref|cref|Cref|pageref|eqref)\*?\{[^{}]*\}"
    + r"|cite[a-z]*\*?(?:\[[^\]]*\])*\{[^{}]*\})"
)
AFTER = re.compile("(" + MACRO + r")(?=[\u4e00-\u9fff])")
BEFORE = re.compile(r"([\u4e00-\u9fff])(" + MACRO + r")")
PROTECT = re.compile(
    re.escape(REF_GLUE_BS + "texttt") + r"\{[^{}]*\}"
    r"|(?<!\\)\$+[^$]*\$+"
    r"|" + re.escape(REF_GLUE_BS + "url") + r"\{[^}]*\}"
)
REF_GLUE_CJK = re.compile(r"[\u4e00-\u9fff]")
GLUE = "~"
DEFAULT_GLOBS = ("zh/**/*.tex", "_work/*.tex")


def ref_glue(argv: list[str]) -> int:
    """Insert the CJK-Latin glue after bare cross-reference macros that touch a Chinese character.

    Usage: ref_glue <paper_dir> [--write] [--files <glob> ...]

    xeCJK puts a small space between Chinese text and Latin letters or digits, but a
    number produced by a hyperref-linked \\ref / \\autoref / \\cref / \\Cref /
    \\pageref, or the text of a natbib citation (\\cite, \\citep, \\citet ...), is
    followed by a link node, so no glue is inserted and a reference number prints
    tight against the next Chinese character while an ordinary digit prints with a
    space. The script finds every such macro that is directly followed by a CJK
    ideograph on the same source line (comments, \\texttt{}, \\url{} and math
    excluded; full-width punctuation after the macro is left alone because it must
    stay tight) and with --write appends a non-breaking space to the macro: the
    same glue xeCJK uses by default for this boundary (its \\CJKecglue macro is not
    defined unless the option is set). A CJK ideograph directly before such a macro
    gets the space too. Line count and line endings are preserved; a second run
    finds nothing left to do.

    Default file set (globs relative to the paper directory): every *.tex under
    zh/ plus the top-level *.tex of _work/ (translation slices before they are
    merged, the zh_part*.tex of the PDF-rebuild route). Files without a CJK
    ideograph are skipped, so untranslated template files are never touched. Pass
    --files to override the set. Prints file / line counts only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("paper_dir")
    parser.add_argument("--write", action="store_true")
    parser.add_argument(
        "--files",
        nargs="+",
        metavar="GLOB",
        help="globs relative to the paper directory",
    )
    args = parser.parse_args(argv)
    paper = Path(args.paper_dir)
    globs = tuple(args.files) if args.files else DEFAULT_GLOBS
    files: set[Path] = set()
    for pattern in globs:
        files.update(path for path in paper.glob(pattern) if path.is_file())
    total = 0
    plain = 0
    for path in sorted(files):
        raw = path.read_bytes()
        newline = "\r\n" if b"\r\n" in raw else "\n"
        lines = raw.decode("utf-8").split(newline)
        rows: list[tuple[int, list[int]]] = []
        chinese_lines = 0
        for number, line in enumerate(lines, 1):
            if not REF_GLUE_CJK.search(line):
                continue
            chinese_lines += 1
            masked = PROTECT.sub(lambda m: " " * len(m.group(0)), line)
            masked = re.sub(r"(?<!\\)%.*$", "", masked)
            positions = sorted(
                [m.end(1) for m in AFTER.finditer(masked)]
                + [m.start(2) for m in BEFORE.finditer(masked)],
                reverse=True,
            )
            if positions:
                rows.append((number, positions))
        if not chinese_lines:
            plain += 1
            continue
        rel = path.relative_to(paper).as_posix()
        print(
            f"{rel}: {sum(len(r[1]) for r in rows)} place(s) on lines {[r[0] for r in rows]}"
        )
        total += sum(len(r[1]) for r in rows)
        if args.write:
            for number, positions in rows:
                chars = list(lines[number - 1])
                for position in positions:
                    chars.insert(position, GLUE)
                lines[number - 1] = "".join(chars)
            if rows:
                path.write_bytes(newline.join(lines).encode("utf-8"))
    print(
        f"files {len(files)} ({plain} without CJK skipped); total {total}"
        + (" (glue inserted)" if args.write else "")
    )
    return 0


# ---- punct_scan (from qa/punct_scan.py) ----
PATTERN = re.compile(
    r"[\u4e00-\u9fff][,;:!?()]|[,;:!?()][\u4e00-\u9fff]|[\u4e00-\u9fff]\"|\"[\u4e00-\u9fff]"
)


def mask(text: str) -> str:
    text = re.sub(r"[A-Za-z]+", "a", text)
    return re.sub(r"[\u4e00-\u9fff]", "C", text)


def punct_scan(argv: list[str]) -> int:
    """Find half-width punctuation next to Chinese characters in a tex file (masked context, no text).

    Usage: punct_scan <tex> [<tex> ...]

    Prints file, line, column, the punctuation mark and a masked context
    (Chinese characters -> C, Latin letters -> a, everything else unchanged).
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in argv:
        path = Path(arg)
        total = 0
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            code = re.sub(r"(?<!\\)%.*$", "", line)
            for match in PATTERN.finditer(code):
                total += 1
                start = max(0, match.start() - 12)
                context = mask(code[start : match.end() + 12])
                print(
                    f"{path.name}:{number}:{match.start() + 1} {match.group(0)[1]!r}  {context}"
                )
        print(f"== {path.name} hits {total}")
    return 0


# ---- class_gaps (from qa/class_gaps.py) ----
def class_gaps_cls(ch: str) -> str:
    if "\u4e00" <= ch <= "\u9fff":
        return "C"
    if "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
        return "F"
    if ch.isalpha():
        return "a"
    if ch.isdigit():
        return "d"
    if ch.isspace():
        return "_"
    return ch


def class_gaps(argv: list[str]) -> int:
    """Histogram of horizontal gaps at character-class boundaries in a PDF (numbers only).

    Usage: class_gaps <pdf> [--pages 3,9,13] [--zero]

    Character classes: C = CJK ideograph, F = full-width punctuation, a = Latin
    letter, d = digit, _ = space, other ASCII characters stand for themselves. For
    every pair of adjacent characters in a text line the gap (x0 of the second minus
    x1 of the first) is rounded to 0.5 pt and counted per class pair, for pairs
    that involve C on one side. With --zero only the pairs with a gap below 0.75 pt
    are listed with page, y, x and the class context (six characters before and
    after, as classes).
    """
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in argv if not a.startswith("--")]
    pages: set[int] = set()
    if "--pages" in argv:
        pages = {int(p) for p in argv[argv.index("--pages") + 1].split(",")}
        args = [a for a in args if a != argv[argv.index("--pages") + 1]]
    only_zero = "--zero" in argv
    doc = fitz.open(Path(args[0]))
    hist: dict[str, dict[float, int]] = {}
    for pno, page in enumerate(doc, 1):
        if pages and pno not in pages:
            continue
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                chars = [
                    c for span in line["spans"] for c in span["chars"] if c["c"].strip()
                ]
                classes = "".join(class_gaps_cls(c["c"]) for c in chars)
                for index in range(len(chars) - 1):
                    left, right = classes[index], classes[index + 1]
                    if "C" not in (left, right) or left == right:
                        continue
                    gap = (
                        round(
                            (chars[index + 1]["bbox"][0] - chars[index]["bbox"][2]) * 2
                        )
                        / 2
                    )
                    pair = f"{left}>{right}"
                    hist.setdefault(pair, {}).setdefault(gap, 0)
                    hist[pair][gap] += 1
                    if (
                        only_zero
                        and gap < 0.75
                        and left not in "F_"
                        and right not in "F_"
                    ):
                        ctx = (
                            classes[max(0, index - 6) : index]
                            + "|"
                            + left
                            + right
                            + "|"
                            + classes[index + 2 : index + 8]
                        )
                        print(
                            f"p{pno} y={chars[index]['bbox'][1]:.1f} "
                            f"x={chars[index]['bbox'][2]:.1f} {pair} gap={gap} ctx={ctx}"
                        )
    if not only_zero:
        for pair, gaps in sorted(hist.items()):
            total = sum(gaps.values())
            print(f"{pair:<5} n={total:<4} {dict(sorted(gaps.items()))}")
    return 0


# ---- bracket_gaps (from qa/bracket_gaps.py) ----
def bracket_gaps_cls(ch: str) -> str:
    if "\u4e00" <= ch <= "\u9fff":
        return "C"
    if "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
        return "F"
    if ch.isalpha():
        return "a"
    if ch.isdigit():
        return "d"
    if ch.isspace():
        return "_"
    return ch


def line_chars(line: dict) -> list[dict]:
    chars = []
    for span in line["spans"]:
        for char in span["chars"]:
            if char["c"].strip():
                chars.append(char)
    return chars


def bracket_gaps(argv: list[str]) -> int:
    """Gap between a closing bracket and the next character in a PDF (numbers only, no text).

    Usage: bracket_gaps <pdf> [<bbl>]

    Walks every text line of the PDF as a character sequence and measures the
    horizontal gap between
      - a closing square bracket (citation / label bracket) and the next character
      - a Chinese character and the next opening square bracket
    grouped by the class of the neighbour (C = CJK ideograph, F = full-width
    punctuation, a = Latin letter, d = digit, p = other ASCII punctuation).
    Prints a histogram of rounded gaps per pair class and, per occurrence, the page,
    the y coordinate, the bracket content when it is made of digits, commas and
    spaces only (i.e. a citation number list) and the gap; with a .bbl file given,
    the bracket numbers are mapped to bibitem keys so the source line can be found.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    doc = fitz.open(Path(argv[0]))
    keys: list[str] = []
    if len(argv) > 1:
        text = Path(argv[1]).read_text(encoding="utf-8", errors="replace")
        keys = re.findall(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}", text)
    hist: dict[str, list[int]] = {}
    rows: list[str] = []
    for pno, page in enumerate(doc, 1):
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                chars = line_chars(line)
                for index in range(len(chars) - 1):
                    cur, nxt = chars[index], chars[index + 1]
                    gap = round(nxt["bbox"][0] - cur["bbox"][2], 1)
                    if cur["c"] == "]":
                        pair = "]>" + bracket_gaps_cls(nxt["c"])
                        content = "".join(
                            c["c"]
                            for c in chars[:index]
                            if c["bbox"][2] > cur["bbox"][0] - 80
                        )
                        nums = re.findall(r"[\d,\s]+$", content)
                        label = nums[-1].strip() if nums else "?"
                        mapped = ""
                        if keys:
                            for number in re.findall(r"\d+", label):
                                number = int(number)
                                mapped += (
                                    keys[number - 1] + " "
                                    if 0 < number <= len(keys)
                                    else "? "
                                )
                        rows.append(
                            f"p{pno} y={cur['bbox'][1]:.1f} x={cur['bbox'][2]:.1f} "
                            f"[{label}] {pair} gap={gap} {mapped}"
                        )
                    elif cur["c"] in "\uff08" and False:
                        pass
                    elif bracket_gaps_cls(cur["c"]) == "C" and nxt["c"] == "[":
                        pair = "C>["
                        hist.setdefault(pair, []).append(gap)
                    elif cur["c"] in ")" and False:
                        pass
                    if cur["c"] == "]":
                        hist.setdefault("]>" + bracket_gaps_cls(nxt["c"]), []).append(
                            gap
                        )
    for pair, gaps in sorted(hist.items()):
        counts: dict[int, int] = {}
        for gap in gaps:
            counts[gap] = counts.get(gap, 0) + 1
        print(pair, "n=", len(gaps), "gaps:", dict(sorted(counts.items())))
    for row in rows:
        print(row)
    return 0


# ---- geo_probe (from qa/geo_probe.py) ----
NO_LINE_START = set(
    "\uff0c\u3002\u3001\uff1b\uff1a\uff1f\uff01\uff09\u300b\u3009\u300d\u300f\u3011%\u2026,.:;?!)]}"
)
NO_LINE_END = set("\uff08\u300a\u3008\u300c\u300e\u3010([{")
HALF_WIDTH = re.compile(r"[\u4e00-\u9fff][,;:!?()]")
GEO_PROBE_CJK = re.compile(r"[\u4e00-\u9fff]")
HEADER_BAND = 62.0
FOOTER_BAND = 54.0


def lines_of(page) -> list:
    rows = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"])
            if text.strip():
                rows.append((fitz.Rect(line["bbox"]), text))
    return rows


def fmt_point(**values: float) -> str:
    return " ".join(f"{key}={value:.1f}" for key, value in values.items())


def margins(doc) -> tuple:
    lefts, rights = [], []
    for page in doc:
        rows = [
            r
            for r, _ in lines_of(page)
            if HEADER_BAND < r.y0 < page.rect.height - FOOTER_BAND
        ]
        if rows:
            lefts.append(min(r.x0 for r in rows))
            rights.append(max(r.x1 for r in rows))
    return (round(min(lefts), 1), round(max(rights), 1)) if lefts else (0.0, 0.0)


def geo_probe_probe(name: str, bounds: tuple, detail) -> dict:
    doc = fitz.open(name)
    summary = Counter()
    per_page = []
    for number, page in enumerate(doc, 1):
        height = page.rect.height
        rows = lines_of(page)
        body = [(r, t) for r, t in rows if HEADER_BAND < r.y0 < height - FOOTER_BAND]
        counts = Counter()
        for rect, text in body:
            marked = text.strip()
            if rect.x0 < bounds[0] - 2 or rect.x1 > bounds[1] + 2:
                counts["out_of_margin"] += 1
                point = fmt_point(x0=rect.x0, x1=rect.x1, y0=rect.y0)
                detail.write(f"p{number} OUT-OF-MARGIN {point}\n")
            if marked and marked[0] in NO_LINE_START:
                counts["line_start_punct"] += 1
                point = fmt_point(x0=rect.x0, y0=rect.y0)
                detail.write(f"p{number} LINE-START-PUNCT {point}\n")
            if marked and marked[-1] in NO_LINE_END:
                counts["line_end_open"] += 1
                point = fmt_point(x1=rect.x1, y0=rect.y0)
                detail.write(f"p{number} LINE-END-OPEN {point}\n")
            counts["half_width_punct"] += len(HALF_WIDTH.findall(text))
            if (
                rect.x0 < 0
                or rect.y0 < 0
                or rect.x1 > page.rect.width
                or rect.y1 > height
            ):
                counts["outside_page"] += 1
        overlaps = 0
        rects = [r for r, _ in body]
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                inter = rects[i] & rects[j]
                if not inter.is_empty and inter.width > 2 and inter.height > 2:
                    overlaps += 1
        counts["overlaps"] = overlaps
        xs0 = [r.x0 for r, _ in body]
        xs1 = [r.x1 for r, _ in body]
        ys0 = [r.y0 for r, _ in body]
        ys1 = [r.y1 for r, _ in body]
        cjk = sum(len(GEO_PROBE_CJK.findall(t)) for _, t in body)
        per_page.append(
            (
                number,
                len(body),
                round(min(xs0), 1) if xs0 else 0,
                round(max(xs1), 1) if xs1 else 0,
                round(min(ys0), 1) if ys0 else 0,
                round(max(ys1), 1) if ys1 else 0,
                cjk,
                dict(counts),
            )
        )
        summary.update(counts)
    size = f"{doc[0].rect.width:.0f}x{doc[0].rect.height:.0f}"
    print(f"{Path(name).name} pages={len(doc)} size={size} margins={bounds}")
    print("  summary", dict(summary))
    for number, count, x0, x1, y0, y1, cjk, counts in per_page:
        print(
            f"  p{number:02d} lines={count:3d} x[{x0:6.1f},{x1:6.1f}]"
            f" y[{y0:6.1f},{y1:6.1f}] cjk={cjk:4d} {counts if counts else ''}"
        )
    return dict(summary)


def geo_probe(argv: list[str]) -> int:
    """Per-page geometry and punctuation statistics of a PDF (counts and coordinates only).

    Usage: geo_probe <pdf> [--detail <report.txt>]

    Per page: text line count, x extent, body y extent (header and footer excluded
    by fixed bands), lines outside the margins, lines starting with a closing
    punctuation mark or ending with an opening one, half-width punctuation between
    CJK characters, overlapping text lines. The default margins are taken from the
    English baseline of the same paper when --en is given.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf")
    parser.add_argument("--en", help="English baseline pdf that defines the margins")
    parser.add_argument(
        "--detail",
        help="report file (default <paper>/_work/geo_detail.txt"
        " when the pdf sits in <paper>/zh or <paper>/en)",
    )
    args = parser.parse_args(argv)
    pdf = Path(args.pdf)
    paper = pdf.parent.parent if pdf.parent.name in {"zh", "en"} else pdf.parent
    detail_path = (
        Path(args.detail) if args.detail else paper / "_work" / "geo_detail.txt"
    )
    detail_path.parent.mkdir(parents=True, exist_ok=True)
    bounds = margins(fitz.open(args.en)) if args.en else (0.0, 1e9)
    detail_path.write_text("", encoding="utf-8")
    with open(detail_path, "a", encoding="utf-8") as detail:
        if args.en:
            print("== English baseline")
            geo_probe_probe(args.en, bounds, detail)
        print("== Build")
        geo_probe_probe(args.pdf, bounds, detail)
    print(f"detail written to {detail_path.name}")
    return 0


# ---- heading_weights (from qa/heading_weights.py) ----
BOLD = ("Bold", "SimHei", "Blod", "Heavy", "Semibold", "BoldMT", "PS-Bold", "PSBold")


def is_bold(font: str) -> bool:
    return any(tag in font for tag in BOLD)


def heading_weights(argv: list[str]) -> int:
    """Weight check of heading lines in a PDF (font names, sizes and counts only, no text).

    Usage: heading_weights <pdf> [<pdf> ...]

    A heading line is a text line whose largest span size is at least 11.9 pt
    (section headings of the ACL style are 12 pt bold). For every such line the
    fonts of its spans are classified as bold (font name contains Bold / SimHei /
    KaiTi bold) or regular; lines mixing both are reported with page, y and the
    font list. Also lists the 11 pt lines that start with a bold span (subsection
    headings and run-in paragraph headings) with the same classification. Numbers,
    positions and font names only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in argv:
        doc = fitz.open(Path(arg))
        n_big = n_mixed_big = 0
        n_sub = n_mixed_sub = 0
        rows: list[str] = []
        for pno, page in enumerate(doc, 1):
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 0:
                    continue
                for line in block["lines"]:
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    spans = [s for s in spans if s["size"] >= 9.0]
                    if not spans:
                        continue
                    size = max(s["size"] for s in spans)
                    flags = [is_bold(s["font"]) for s in spans]
                    if 11.9 <= size <= 12.1 and flags[0]:
                        n_big += 1
                        if not all(flags) or size != min(s["size"] for s in spans):
                            n_mixed_big += 1
                            fonts = sorted(
                                {f"{s['font']}@{s['size']:.1f}" for s in spans}
                            )
                            rows.append(
                                f"  p{pno} y={line['bbox'][1]:.0f} size={size:.1f} mixed: {fonts}"
                            )
                    elif flags[0] and 10.9 <= size <= 11.1 and len(line["bbox"]) == 4:
                        if line["bbox"][2] - line["bbox"][0] < 150:
                            n_sub += 1
                            if not all(flags):
                                n_mixed_sub += 1
                                fonts = sorted(
                                    {f"{s['font']}@{s['size']:.1f}" for s in spans}
                                )
                                rows.append(
                                    f"  p{pno} y={line['bbox'][1]:.0f} sub mixed: {fonts}"
                                )
        print(
            f"== {Path(arg).parent.name}: 12pt lines {n_big}, mixed weight {n_mixed_big}; "
            f"short bold 11pt lines {n_sub}, mixed weight {n_mixed_sub}"
        )
        for row in rows[:40]:
            print(row)
    return 0


# ---- shell_probe (from qa/shell_probe.py) ----
CJK_NUMERAL = re.compile(
    r"^[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341]+\s*[\u3001.\uff0e]"
)
ARABIC_HEAD = re.compile(r"^\d+(\.\d+)*\s+\S")
LINE_STARTS = [
    "Abstract",
    "\u6458\u8981",
    "Keywords",
    "\u5173\u952e\u8bcd",
    "Appendix",
    "\u9644\u5f55",
    "Acknowledgments",
    "\u81f4\u8c22",
    "Figure",
    "\u56fe",
    "Table",
    "\u8868",
    "References",
    "\u53c2\u8003\u6587\u732e",
    "A ",
    "B ",
    "C ",
    "D ",
    "E ",
    "F ",
]


def shell_probe_probe(name: str) -> None:
    doc = fitz.open(name)
    starts = Counter()
    cjk_numeral = 0
    arabic_head = 0
    fonts = Counter()
    for page in doc:
        for font in page.get_fonts():
            fonts[font[3]] += 1
        text = page.get_text()
        for line in text.split("\n"):
            line = line.strip()
            if CJK_NUMERAL.match(line):
                cjk_numeral += 1
            if ARABIC_HEAD.match(line):
                arabic_head += 1
            for token in LINE_STARTS:
                if line.startswith(token):
                    starts[token] += 1
    print(name, "pages", len(doc))
    print(
        "  cjk-numeral-headed lines", cjk_numeral, "| arabic-headed lines", arabic_head
    )
    print("  line starts", {k: v for k, v in starts.items() if v})
    print("  fonts", dict(fonts.most_common(12)))


def shell_probe(argv: list[str]) -> int:
    """Structural signals of a PDF text layer, counts only (no text printed).

    Usage: shell_probe <pdf> [<pdf> ...]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in argv:
        shell_probe_probe(arg)
    return 0


# ---- caption_pages (from qa/caption_pages.py) ----
LABEL = re.compile(r"^(?:Figure|\u56fe)\s*(\d+):|^(?:Table|\u8868)\s*(\d+):")
SECTION = re.compile(r"^(?:\d+(?:\.\d+)?|Appendix\s+[A-Z]|[\u9644\u5f55]?[A-Z])\s")


def caption_pages_probe(name: str) -> None:
    doc = fitz.open(name)
    print(name, "pages", len(doc))
    for number, page in enumerate(doc, 1):
        captions = []
        heads = 0
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                text = "".join(span["text"] for span in line["spans"]).strip()
                match = LABEL.match(text)
                if match:
                    kind = "fig" if match.group(1) else "tab"
                    captions.append(kind + (match.group(1) or match.group(2)))
                size = max((span["size"] for span in line["spans"]), default=0)
                bold = any(
                    "Bold" in span["font"] or "Hei" in span["font"]
                    for span in line["spans"]
                )
                if size >= 12 and bold and SECTION.match(text):
                    heads += 1
        images = len(page.get_images(full=True))
        drawings = len(page.get_drawings())
        labels = ",".join(captions) or "-"
        print(
            f"  p{number:02d} captions={labels} heads={heads} images={images} drawings={drawings}"
        )


def caption_pages(argv: list[str]) -> int:
    """Where captions, headings and boxes land in a PDF (labels and counts only, no text).

    Usage: caption_pages <pdf> [<pdf> ...]

    Per page: figure/table caption labels found at line starts (Figure N / Table N /
    \\u56fe N / \\u8868 N), section-heading candidates (bold lines of size >= 12), boxed
    drawing counts, image counts.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in argv:
        caption_pages_probe(arg)
    return 0


# ---- pdf_en_lines (from qa/pdf_en_lines.py) ----
PDF_EN_LINES_CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
WORD = re.compile(r"[A-Za-z]{2,}")
BIB_HEADINGS = {"\u53c2\u8003\u6587\u732e", "References"}


def pdf_en_lines(argv: list[str]) -> int:
    """PDF-level scan for untranslated English text lines (positions and counts only, no text).

    Usage: pdf_en_lines <pdf> [<pdf> ...]

    A text line is a suspect when it contains no CJK or full-width character and
    at least five Latin words of length >= 2. Excluded: the title block of page 1
    (y above the two-column area), everything from the bibliography heading line on
    (the reference list stays English), page numbers and running marks (digit-only
    lines). Output per page: suspect count and, for each, y0, x0 and the word
    count. No text is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in argv:
        doc = fitz.open(Path(arg))
        total = 0
        rows: list[str] = []
        in_bibliography = False
        for pno, page in enumerate(doc, 1):
            found: list[str] = []
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 0:
                    continue
                for line in block["lines"]:
                    text = "".join(span["text"] for span in line["spans"]).strip()
                    y0 = line["bbox"][1]
                    if not in_bibliography and text in BIB_HEADINGS:
                        in_bibliography = True
                    if in_bibliography or not text or PDF_EN_LINES_CJK.search(text):
                        continue
                    if pno == 1 and y0 < 215:
                        continue  # title, authors, affiliations
                    if text.isdigit():
                        continue
                    words = len(WORD.findall(text))
                    if words >= 5:
                        found.append(f"y={y0:.0f}/x={line['bbox'][0]:.0f}/w{words}")
            total += len(found)
            if found:
                rows.append(f"  p{pno:02d} suspects {len(found)}: " + " ".join(found))
        print(
            f"== {Path(arg).parent.name}/{Path(arg).name}: {doc.page_count} pages, "
            f"English-only text lines outside the bibliography: {total}"
        )
        for row in rows:
            print(row)
    return 0


# ---- pdf_meta (from qa/pdf_meta.py) ----
def pdf_meta(argv: list[str]) -> int:
    """PDF metadata summary (title is the only text printed; it is the paper title, not body text).

    Usage: pdf_meta <pdf> [<pdf> ...]

    Prints page count, title (and its length), author length and the number of
    comma-separated author names.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in argv:
        doc = fitz.open(Path(arg))
        title = doc.metadata.get("title") or ""
        author = doc.metadata.get("author") or ""
        print(
            f"{Path(arg).name}: pages {doc.page_count}; title {len(title)} chars: {title!r}; "
            f"author {len(author)} chars, {author.count(',') + 1 if author else 0} name(s)"
        )
    return 0


# ---- cjk_pages (from pdf_rebuild/cjk_pages.py) ----
CJK_PAGES_DOC = """Per-page CJK character counts of a PDF (counts only).

Usage: python -I cjk_pages.py <pdf> [--min N]

Prints, per page, the number of CJK characters and of Latin words of the text
layer, and lists the pages that carry fewer CJK characters than --min
(default 20) - candidates for untranslated pages, blank pages or lists of
names / references. No text is printed.
"""
CJK_PAGES_CJK = re.compile(r"[\u4e00-\u9fff]")
LATIN = re.compile(r"[A-Za-z]{2,}")


def cjk_pages(argv: list[str]) -> int:
    """Per-page CJK character counts of a PDF (counts only).

    Usage: cjk_pages <pdf> [--min N]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=CJK_PAGES_DOC)
    parser.add_argument("pdf")
    parser.add_argument("--min", type=int, default=20)
    options = parser.parse_args(argv)
    low = []
    total_cjk = 0
    with fitz.open(options.pdf) as doc:
        for number, page in enumerate(doc, start=1):
            text = page.get_text("text")
            cjk = len(CJK_PAGES_CJK.findall(text))
            total_cjk += cjk
            if cjk < options.min:
                low.append(f"p{number}(cjk={cjk},latin={len(LATIN.findall(text))})")
        print(f"pages={doc.page_count} cjk_chars={total_cjk} low_cjk_pages={len(low)}")
    print(" ".join(low))
    return 0


# ---- showoutput_diag (from qa/showoutput_diag.py) ----
SHOWOUTPUT_DIAG_BS = chr(92)
SKIP = {".aux", ".log", ".out", ".xdv", ".fls", ".blg", ".bbl", ".synctex.gz"}
HEADS = ("vbox", "glue", "kern", "hbox", "vrule", "mark", "vskip", "penalty", "vcent")


def showoutput_diag(argv: list[str]) -> int:
    """Diagnostic: vertical list dump (\\showoutput) of a build, first page, dimensions only.

    Usage: showoutput_diag <paper_dir> <side: en|zh>

    Copies <side>/ (sources only) to _work/diag/<side>/, inserts \\showoutput right
    after \\begin{document}, builds the copy (pdflatex for en, xelatex for zh) and
    writes every vertical-mode log line (boxes, glue, kerns, penalties; leading
    dots = nesting depth) truncated to the leading dimensions, so that no text is
    shown, to _work/showoutput_<side>.txt. The copy is removed afterwards.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    paper = Path(argv[0])
    side = argv[1]
    work = paper / "_work" / "diag"
    if work.exists():
        shutil.rmtree(work)
    dst = work / side
    shutil.copytree(
        paper / side,
        dst,
        ignore=lambda _d, names: [
            n
            for n in names
            if n == "main.pdf" or Path(n).suffix in SKIP or n.startswith("latexmk")
        ],
    )
    entry = dst / "main.tex"
    text = entry.read_text(encoding="utf-8")
    marker = SHOWOUTPUT_DIAG_BS + "begin{document}"
    entry.write_text(
        text.replace(marker, marker + "\n" + SHOWOUTPUT_DIAG_BS + "showoutput", 1),
        encoding="utf-8",
    )
    engine = "pdflatex" if side == "en" else "xelatex"
    run = subprocess.run(
        [engine, "-interaction=nonstopmode", "main.tex"],
        cwd=dst,
        capture_output=True,
        check=False,
        timeout=600,
    )
    log = (dst / "main.log").read_text(encoding="utf-8", errors="replace").splitlines()
    rows = []
    for line in log:
        stripped = line.lstrip(" .")  # TeX marks nesting depth with leading ".."
        indent = (len(line) - len(stripped)) // 2
        if stripped.startswith(SHOWOUTPUT_DIAG_BS) and stripped[1:].startswith(HEADS):
            rows.append((indent, stripped[:54]))
    print(f"{side}: {engine} exit {run.returncode}; vertical-mode lines {len(rows)}")
    out = paper / "_work" / f"showoutput_{side}.txt"
    out.write_text(
        "\n".join(
            f"{number} {indent} {row}" for number, (indent, row) in enumerate(rows, 1)
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"rows written to {out.name}")
    shutil.rmtree(work)
    return 0


TOOLS = {
    "ref_glue": ref_glue,
    "punct_scan": punct_scan,
    "class_gaps": class_gaps,
    "bracket_gaps": bracket_gaps,
    "geo_probe": geo_probe,
    "heading_weights": heading_weights,
    "shell_probe": shell_probe,
    "caption_pages": caption_pages,
    "pdf_en_lines": pdf_en_lines,
    "pdf_meta": pdf_meta,
    "cjk_pages": cjk_pages,
    "showoutput_diag": showoutput_diag,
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
