"""Gates comparing an English source with its translation (counts and keys only).

Usage: python -I -X utf8 pt/gates.py <tool> [args...]
Tools:
    caption_compare       Compare caption texts between a source PDF and a rebuild.
    doc_numbers_compare   Compare the numeric content of two PDFs as one multiset.
    number_multiset       Compare numeric tokens of two PDFs as multisets (whole text layer).
    math_runs_compare     Compare the math of a rebuild with the math of its source PDF.
    table_cells_compare   Compare the cells of a ruled table in two PDFs by row and column.
    paragraph_parity      Paragraph-level parity between an English source and its translation.
    protected_compare     Source-level check that a translation left protected parts untouched.
    protected_compare_all Run protected_compare on the entry file and every input'ed chapter.
    cite_keys             Citation keys of a part-built paper: cited against defined.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import re
import sys
from collections import Counter
from itertools import pairwise
from pathlib import Path

import fitz

# ---- caption_compare (from caption_compare.py) ----
LABEL_RE = re.compile(r"^\s*(Fig\.|Figure|Table)\s*(\d+)[.:]", re.IGNORECASE)
CAPTION_COMPARE_FOLD = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00ad": "",
    }
)
GLYPH_RE = re.compile(r"[\s$\\{}]+|\\(?:,|;|!|quad|qquad)")


def caption_compare_norm(text):
    return GLYPH_RE.sub("", text.translate(CAPTION_COMPARE_FOLD).lower()).replace(
        "\\,", ""
    )


def key_of(label, number):
    kind = "table" if label.lower().startswith("tab") else "fig"
    return f"{kind}{number}"


def captions(path):
    doc = fitz.open(path)
    found = {}
    for page in doc:
        blocks = sorted(
            (b for b in page.get_text("blocks") if b[6] == 0),
            key=lambda b: (round(b[1]), b[0]),
        )
        for i, block in enumerate(blocks):
            match = LABEL_RE.match(block[4])
            if not match:
                continue
            # Compare the caption text proper: the label differs by design
            # ("Fig. 1." in the source, "Figure 1." in an article-class rebuild).
            text = block[4][match.end() :]
            last = block
            for nxt in blocks[i + 1 :]:
                if 0 <= nxt[1] - last[3] < 4 and min(nxt[2], last[2]) - max(
                    nxt[0], last[0]
                ) > 0.5 * (nxt[2] - nxt[0]):
                    text += " " + nxt[4]
                    last = nxt
                else:
                    break
            found[key_of(match.group(1), match.group(2))] = caption_compare_norm(text)
    doc.close()
    return found


def caption_compare(argv: list[str]) -> int:
    """Compare caption texts between a source PDF and a rebuild, caption by caption.

    Usage: caption_compare <pdf_source> <pdf_other> [<pdf_more> ...]

    A caption is the text that starts at a "Fig. N." / "Figure N." / "Table N."
    label and runs to the end of that paragraph (consecutive blocks with no
    vertical gap). Captions are matched by their label and compared as token
    sequences after normalization, so a caption whose words are all present but
    split or shuffled is still caught. Prints per-caption character counts and
    equality only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) < 2:
        raise SystemExit(caption_compare.__doc__)
    base = captions(argv[0])
    print("source captions:", sorted(base))
    bad = 0
    for other in argv[1:]:
        mine = captions(other)
        shown = other.replace("\\", "/")
        print(f"== {shown}: {sorted(mine)}")
        for key in sorted(set(base) | set(mine)):
            a, b = base.get(key), mine.get(key)
            if a is None or b is None:
                status = f"MISSING on {'source' if a is None else 'rebuild'} side"
                bad += 1
            elif a == b:
                status = "identical"
            else:
                status = "DIFFERENT"
                bad += 1
            print(
                f"  {key:<8} chars {len(a) if a else '-':>4} / "
                f"{len(b) if b else '-':>4}  {status}"
            )
    print("captions not identical:", bad)
    return 1 if bad else 0


# ---- doc_numbers_compare (from doc_numbers_compare.py) ----
MIN_TOKEN_LENGTH = 2
TOKEN_RE = re.compile(r"[^\s]+")
DOC_NUMBERS_COMPARE_FOLD = str.maketrans({"\u2013": "-", "\u2212": "-", "\u00ad": ""})


def is_numeric(token: str) -> bool:
    return len(token) >= MIN_TOKEN_LENGTH and any(ch.isdigit() for ch in token)


def numeric_tokens(pdf_path: Path) -> Counter[str]:
    counter: Counter[str] = Counter()
    doc = fitz.open(pdf_path)
    for page in doc:
        for word in page.get_text("words"):
            token = word[4].translate(DOC_NUMBERS_COMPARE_FOLD).strip(".,;:()[]{}$")
            if token and is_numeric(token):
                counter[token] += 1
    doc.close()
    return counter


def doc_numbers_compare(argv: list[str]) -> int:
    """Compare the numeric content of two PDFs as one multiset over the document.

    Usage: doc_numbers_compare <pdf_source> <pdf_build> [<pdf_more> ...]

    Tables carry nearly all the numbers of a paper, so a multiset of every numeric
    token is a check of every cell at once that does not depend on page breaks,
    rule geometry or column widths. A token counts when it has at least two
    characters and contains a digit: table values ("0.9147"), model names
    ("Qwen2.5-7B"), years and section numbers; single digits are left out because
    subscripts and exponents of mathematics extract as lone characters.

    Prints the token counts and, for a differing multiset, the tokens that occur
    on one side only (values and identifiers, never prose). Exit code 1 when any
    build differs from the source.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) < 2:
        raise SystemExit(doc_numbers_compare.__doc__)
    base = numeric_tokens(Path(argv[0]))
    print(f"source numeric tokens: {sum(base.values())} ({len(base)} distinct)")
    failed = 0
    for path in argv[1:]:
        mine = numeric_tokens(Path(path))
        same = mine == base
        if not same:
            failed += 1
        label = "equal" if same else "DIFFERENT"
        print(f"== {path}: {sum(mine.values())} tokens ({len(mine)} distinct), {label}")
        if not same:
            only_base = sorted((base - mine).elements())
            only_mine = sorted((mine - base).elements())
            print(f"  only in source ({len(only_base)}): {' '.join(only_base[:80])}")
            print(f"  only in build  ({len(only_mine)}): {' '.join(only_mine[:80])}")
    print(f"builds differing from source: {failed}")
    return 1 if failed else 0


# ---- number_multiset (from qa/number_multiset.py) ----
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def tokens(name: str) -> Counter:
    doc = fitz.open(name)
    counter = Counter()
    for page in doc:
        height = page.rect.height
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                y0 = line["bbox"][1]
                if y0 < 62 or y0 > height - 54:
                    continue  # running header / footer with page number
                text = "".join(span["text"] for span in line["spans"])
                if text.strip().isdigit():
                    continue  # page number printed inside the band
                counter.update(NUMBER.findall(text))
    return counter


def number_multiset(argv: list[str]) -> int:
    """Compare the numeric tokens of two PDFs as multisets (regex over the whole text layer).

    Usage: number_multiset <pdf_a> <pdf_b> [<page_range_a>] [<page_range_b>]

    Chinese typesetting leaves no space between a CJK character and a following
    number in the text layer, so whitespace-split tokens are useless here; this
    scan takes every numeric run instead. Page numbers and running headers are
    removed before counting (lines made of digits only, or of the header/footer
    bands). Prints the differing tokens (numbers only).
    """
    sys.stdout.reconfigure(encoding="utf-8")
    a = tokens(argv[0])
    b = tokens(argv[1])
    print(
        f"tokens a={sum(a.values())} distinct={len(a)} | b={sum(b.values())} distinct={len(b)}"
    )
    only_a = a - b
    only_b = b - a
    print(f"only in a: {sum(only_a.values())}")
    print(f"only in b: {sum(only_b.values())}")
    print("a-only", sorted(only_a.elements()))
    print("b-only", sorted(only_b.elements()))
    return 0


# ---- math_runs_compare (from math_runs_compare.py) ----
MATH_FONTS = ("CMMI", "CMSY", "CMEX", "CMR", "CMBSY", "CMMIB", "CMMIBX")
MERGE_GAP = 7.0
SCRIPT_RATIO = 0.85
MATH_RUNS_COMPARE_FOLD = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u00a0": " ",
        "\u2009": "",
        "\u2005": "",
        "\u2006": "",
    }
)


def is_math_font(font):
    name = font.split("+")[-1]
    return name.startswith(MATH_FONTS)


def math_runs_compare_norm(text):
    # Variation selectors (radical size variants of CMSY) carry no content.
    return "".join(
        ch
        for ch in text.translate(MATH_RUNS_COMPARE_FOLD)
        if not 0xFE00 <= ord(ch) <= 0xFE4F
    ).replace(" ", "")


def math_runs(path):
    doc = fitz.open(path)
    runs = []
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                spans = sorted(
                    (s for s in line["spans"] if s["text"]), key=lambda s: s["bbox"][0]
                )
                body = max((s["size"] for s in spans), default=0)
                current = None
                prev_end = None
                prev_math = False
                for span in spans:
                    math = is_math_font(span["font"])
                    # A text-font span set in script size and glued to a math
                    # span belongs to the formula (e.g. \text{...} in a subscript).
                    if not math and prev_math and span["size"] < SCRIPT_RATIO * body:
                        math = span["bbox"][0] - prev_end < 1.5
                    if math:
                        if (
                            current is not None
                            and span["bbox"][0] - prev_end < MERGE_GAP
                        ):
                            current += span["text"]
                        else:
                            if current:
                                runs.append(current)
                            current = span["text"]
                    else:
                        if current:
                            runs.append(current)
                        current = None
                    prev_math = math
                    prev_end = span["bbox"][2]
                if current:
                    runs.append(current)
    doc.close()
    return Counter(math_runs_compare_norm(r) for r in runs if math_runs_compare_norm(r))


def math_runs_compare(argv: list[str]) -> int:
    """Compare the math of a rebuild with the math of its source PDF.

    Usage: math_runs_compare <pdf_source> <pdf_other> [<pdf_more> ...]

    Math is told apart by font: in both PDFs the body text is set in a Times or
    Latin Modern text font while math is set in Computer Modern math fonts
    (CMMI, CMSY, CMEX, CMR, ...). Consecutive math spans of one line are merged
    into a "run" (one formula or formula fragment), and the multisets of run
    strings are compared. A wrong symbol, a missing minus, a changed subscript or
    an upright/italic switch therefore shows up, while the different page and
    column flow of the rebuild does not matter.

    Prints counts and the differing run strings only (formula fragments). This
    is a diagnostic, not a gate: expect a few explainable differences — a formula
    the source breaks at a line end (one run there, one here), a relation and its
    number set as two formulas, or a variable moved from text italics to math.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) < 2:
        raise SystemExit(math_runs_compare.__doc__)
    base = math_runs(argv[0])
    print(f"source: {sum(base.values())} math runs, {len(base)} distinct")
    bad_total = 0
    for other in argv[1:]:
        mine = math_runs(other)
        missing = base - mine
        extra = mine - base
        shown = other.replace("\\", "/")
        print(f"== {shown}: {sum(mine.values())} math runs, {len(mine)} distinct")
        print(f"   runs missing from rebuild: {sum(missing.values())}")
        for text, n in list(missing.items())[:40]:
            print(f"     - x{n} {text!r}")
        print(f"   extra runs in rebuild: {sum(extra.values())}")
        for text, n in list(extra.items())[:40]:
            print(f"     + x{n} {text!r}")
        bad_total += sum(missing.values()) + sum(extra.values())
    print("math runs not matched:", bad_total)
    return 1 if bad_total else 0


# ---- table_cells_compare (from table_cells_compare.py) ----
ROW_GAP_MIN = 5.0
TABLE_CELLS_COMPARE_FOLD = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
    }
)


def table_cells_compare_norm(text):
    return "".join(text.split()).translate(TABLE_CELLS_COMPARE_FOLD).replace("$", "")


def rules(page):
    out = []
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if rect.height < 2.5 and rect.width > 100:
            out.append(rect)
    return out


def read_table(page, y_range=None, header_rows=None):
    found = rules(page)
    if len(found) < 2:
        raise SystemExit("page has fewer than 2 long horizontal rules")
    region = fitz.Rect(
        min(r.x0 for r in found),
        min(r.y0 for r in found),
        max(r.x1 for r in found),
        max(r.y1 for r in found),
    )
    if y_range is not None:
        region.y0, region.y1 = y_range
    rule_ys = sorted(r.y0 for r in found)
    words = [
        w
        for w in page.get_text("words")
        if region.x0 - 3 <= (w[0] + w[2]) / 2 <= region.x1 + 3
        and region.y0 - 4 <= (w[1] + w[3]) / 2 <= region.y1 + 4
    ]
    words.sort(key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows = []
    for w in words:
        yc = (w[1] + w[3]) / 2
        if rows and abs(yc - rows[-1]["yc"]) < ROW_GAP_MIN:
            rows[-1]["words"].append(w)
            rows[-1]["yc"] = (rows[-1]["yc"] * (len(rows[-1]["words"]) - 1) + yc) / len(
                rows[-1]["words"]
            )
        else:
            rows.append({"yc": yc, "words": [w]})
    if header_rows is not None:
        # Stacked-panel table: the first `header_rows` rows (panel title,
        # column header) are the header, whatever the rules look like.
        header = [w for row in rows[:header_rows] for w in row["words"]]
        column_header = rows[header_rows - 1]["words"] if header_rows else []
        body = rows[header_rows:]
    else:
        header_end = rule_ys[1]
        header = [w for row in rows if row["yc"] < header_end for w in row["words"]]
        column_header = header
        body = [row for row in rows if row["yc"] >= header_end]
    ordered = sorted(column_header, key=lambda w: w[0])
    gaps = [b[0] - a[2] for a, b in pairwise(ordered)]
    # The word space of a multi-word header cell repeats the same narrow gap;
    # column gaps are clearly wider. The split threshold sits at the largest
    # jump of the sorted gaps; no clear jump means a single-column header.
    cells = []
    threshold = None
    if gaps:
        s = sorted(max(g, 0.0) for g in gaps)
        best_ratio, best_i = 1.0, None
        for i in range(len(s) - 1):
            ratio = (s[i + 1] + 1.0) / (s[i] + 1.0)
            if ratio > best_ratio:
                best_ratio, best_i = ratio, i
        threshold = (
            (s[best_i] + s[best_i + 1]) / 2
            if best_i is not None and best_ratio >= 1.8
            else float("inf")
        )
    for w in ordered:
        if cells and w[0] - cells[-1][1] < threshold:
            cells[-1][1] = max(cells[-1][1], w[2])
            cells[-1][2].append(w[4])
        else:
            cells.append([w[0], w[2], [w[4]]])
    header_gaps = [round(g, 1) for g in gaps]
    bounds = (
        [region.x0 - 6]
        + [(cells[i][1] + cells[i + 1][0]) / 2 for i in range(len(cells) - 1)]
        + [region.x1 + 6]
    )
    table = []
    for row in body:
        line = [[] for _ in cells]
        for w in sorted(row["words"], key=lambda w: w[0]):
            xc = (w[0] + w[2]) / 2
            col = max(i for i in range(len(bounds) - 1) if bounds[i] <= xc)
            line[col].append(w[4])
        table.append([table_cells_compare_norm("".join(part)) for part in line])
    head = [table_cells_compare_norm("".join(c[2])) for c in cells]
    title = (
        [
            table_cells_compare_norm(
                " ".join(w[4] for w in sorted(row["words"], key=lambda w: w[0]))
            )
            for row in rows[: header_rows - 1]
        ]
        if header_rows
        else []
    )
    return head, table, header_gaps, title


def opt_value(argv, name, conv=float):
    """Value of `--name v` in argv, or None; every `--name` token is consumed."""
    out = None
    rest = []
    i = 0
    while i < len(argv):
        if argv[i] == name:
            out = [conv(v) for v in argv[i + 1].split(",")]
            i += 2
            continue
        rest.append(argv[i])
        i += 1
    return out, rest


def table_cells_compare(argv: list[str]) -> int:
    """Compare the cells of a ruled table in two PDFs by row and column position.

    Usage: table_cells_compare <pdf_a> <page_a> <pdf_b> <page_b> [--show]
        [--ya y0,y1] [--yb y0,y1] [--header N]

    Pages are 1-based. On each page the table is the region between the topmost
    and the bottommost long horizontal rule; --ya / --yb narrow it to the rules
    bounding one panel of a stacked table, and --header N then says that the
    first N rows of the panel (panel title, column header) are its header. Rows
    come from y-clustering of the words inside that region; columns from the
    header row (header words closer than a word space belong to one column, and
    the band boundaries sit midway between neighbouring header cells). Cells are
    compared as (row, column) strings with whitespace removed, so a value typed
    into the wrong column or row is caught even when the reading order is
    unchanged.

    Prints counts only (rows, columns, mismatching cells by row/column) unless
    --show is given, which also prints the two strings of each mismatching cell.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    y_a, argv = opt_value(argv, "--ya")
    y_b, argv = opt_value(argv, "--yb")
    header_n, argv = opt_value(argv, "--header", int)
    args = [a for a in argv if not a.startswith("--")]
    show = "--show" in argv
    if len(args) != 4:
        raise SystemExit(table_cells_compare.__doc__)
    doc_a, doc_b = fitz.open(args[0]), fitz.open(args[2])
    head_a, table_a, gaps_a, title_a = read_table(
        doc_a[int(args[1]) - 1], y_a, header_n[0] if header_n else None
    )
    head_b, table_b, gaps_b, title_b = read_table(
        doc_b[int(args[3]) - 1], y_b, header_n[0] if header_n else None
    )
    print(
        f"A: {len(head_a)} columns, header + {len(table_a)} rows; header word gaps {gaps_a}"
    )
    print(
        f"B: {len(head_b)} columns, header + {len(table_b)} rows; header word gaps {gaps_b}"
    )
    bad = [(0, 0, a, b) for a, b in zip(title_a, title_b) if a != b]
    if len(title_a) != len(title_b):
        bad.append(
            (0, 0, f"<{len(title_a)} title rows>", f"<{len(title_b)} title rows>")
        )
    ambiguous = 0
    if len(head_a) == len(head_b):
        ncols = len(head_a)
        for r in range(max(len(table_a), len(table_b))):
            ra = table_a[r] if r < len(table_a) else ["<no row>"] * ncols
            rb = table_b[r] if r < len(table_b) else ["<no row>"] * ncols
            c = 0
            while c < ncols:
                if ra[c] == rb[c]:
                    c += 1
                    continue
                # A cell centred under its header can reach into the band of
                # the next column; equal content of merged neighbours is a
                # band ambiguity, not a wrong cell.
                merged = False
                for span in (2, 3):
                    if c + span <= ncols and "".join(ra[c : c + span]) == "".join(
                        rb[c : c + span]
                    ):
                        ambiguous += 1
                        c += span
                        merged = True
                        break
                if merged:
                    continue
                bad.append((r + 1, c + 1, ra[c], rb[c]))
                c += 1
        for c in range(len(head_a)):
            if head_a[c] != head_b[c]:
                bad.append((0, c + 1, head_a[c], head_b[c]))
    else:
        print("column counts differ; cells not compared")
    print(f"cells compared: {len(head_a) * max(len(table_a), len(table_b))}")
    print(f"band-ambiguous groups (equal once adjacent cells are merged): {ambiguous}")
    print("mismatching cells:", len(bad))
    if show:
        for r, c, a, b in bad:
            print(f"  row {r} col {c}: A={a!r} B={b!r}")
    else:
        for r, c, _a, _b in bad:
            print(f"  row {r} col {c}")
    return 1 if bad or len(head_a) != len(head_b) else 0


# ---- paragraph_parity (from paragraph_parity.py) ----
MIN_WORDS = 25
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PROTECTED_RE = re.compile(
    r"\\(?:cite[pt]?|ref|eqref|pageref|autoref|label)(?:\[[^\]]*\])?\{[^}]*\}"
)
COMMAND_RE = re.compile(r"\\([a-zA-Z]+\*?)")


def blocks_of(text):
    return [b for b in re.split(r"\n[ \t]*\n", text) if b.strip()]


PARAGRAPH_PARITY_FOLD = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2212": "-"})


def profile(block):
    # Dashes fold to "-" so an en dash written as "--" or as a character compares equal.
    block = (
        block.replace("---", "-").replace("--", "-").translate(PARAGRAPH_PARITY_FOLD)
    )
    return (
        sorted(NUMBER_RE.findall(block)),
        [k.strip() for group in CITE_RE.findall(block) for k in group.split(",")],
        len(re.findall(r"\\label\{", block)),
    )


def number_order(block):
    return NUMBER_RE.findall(
        block.replace("---", "-").replace("--", "-").translate(PARAGRAPH_PARITY_FOLD)
    )


def looks_untranslated(block):
    stripped = PROTECTED_RE.sub(" ", block)
    if CJK_RE.search(stripped) or "\\bibitem" in stripped:
        return False
    words = re.findall(r"[A-Za-z]{3,}", COMMAND_RE.sub(" ", stripped))
    return len(words) >= MIN_WORDS


def first_command(block):
    match = COMMAND_RE.search(block)
    return match.group(1) if match else "(text)"


def paragraph_parity(argv: list[str]) -> int:
    """Paragraph-level parity between an English source and its translation.

    Usage: paragraph_parity <en/main.tex> <zh/main.tex>

    Splits the body (after \\begin{document}, comments stripped) into blank-line
    separated blocks on both sides and compares them block by block, in order:
    the multiset of numeric tokens, the sequence of cite keys and the number of
    labels inside each block must be identical, and the block counts must match.
    A paragraph that was dropped, merged, split or moved, or that lost or gained
    a number or a citation, therefore shows up although the words are translated.
    Chinese word order may reorder the numbers inside a sentence; those blocks
    are listed separately as information.

    On the translation side each block is also screened for untranslated prose:
    no CJK character, no bibliography entry, and at least MIN_WORDS English words
    once the protected commands (cite, ref, label) are removed. Prints block
    counts, differing block indices and the first command of each block that
    looks untranslated; no text is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 2:
        raise SystemExit(paragraph_parity.__doc__)
    en = blocks_of(body_of(argv[0]))
    zh = blocks_of(body_of(argv[1]))
    same_count = len(en) == len(zh)
    print(
        f"blocks: en={len(en)} zh={len(zh)} "
        f"{'same count' if same_count else 'COUNT DIFFERS'}"
    )
    bad = []
    for i, (a, b) in enumerate(zip(en, zh)):
        pa, pb = profile(a), profile(b)
        if pa != pb:
            bad.append(i)
            print(
                f"  block {i + 1} ({first_command(b)}) differs: numbers en={len(pa[0])} "
                f"zh={len(pb[0])} | cite keys en={len(pa[1])} zh={len(pb[1])} "
                f"| labels en={pa[2]} zh={pb[2]}"
            )
    reordered = [
        i + 1
        for i, (a, b) in enumerate(zip(en, zh))
        if number_order(a) != number_order(b)
    ]
    print(
        "blocks where the order of the numbers changed (translation word order; information only):",
        reordered,
    )
    english = [
        (i + 1, first_command(b)) for i, b in enumerate(zh) if looks_untranslated(b)
    ]
    print("blocks with differing numbers / cite keys / labels:", len(bad))
    print("blocks that look like untranslated prose:", len(english), english)
    return 1 if bad or not same_count else 0


# ---- protected_compare (from protected_compare.py) ----
COMMENT_RE = re.compile(r"(?<!\\)%.*")
DISPLAY_ENV_RE = re.compile(
    r"\\begin\{(equation\*?|align\*?|alignat\*?|gather\*?|multline\*?"
    r"|eqnarray\*?|flalign\*?)\}(.*?)\\end\{\1\}",
    re.DOTALL,
)
# The lookbehind rejects the optional-argument form of the line-break
# command (\\[0.45em]): its second backslash plus "[" would otherwise open a
# bogus display segment that swallows the prose up to the next real \].
DISPLAY_BRACKET_BODY_RE = re.compile(r"(?<!\\)\\\[(.*?)\\\]", re.DOTALL)
INLINE_PAREN_RE = re.compile(r"\\\((.*?)\\\)", re.DOTALL)
INLINE_DOLLAR_RE = re.compile(r"(?<!\\)\$(?!\$)(.+?)(?<!\\)\$", re.DOTALL)
TABLE_RE = re.compile(r"\\begin\{(tabular\*?|array)\}(.*?)\\end\{\1\}", re.DOTALL)
DISPLAY_DOLLAR_RE = re.compile(r"(?<!\\)\$\$(.+?)\$\$", re.DOTALL)
BIB_RE = re.compile(r"\\begin\{thebibliography\}.*?\\end\{thebibliography\}", re.DOTALL)
BIBITEM_RE = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}")
CITE_RE = re.compile(r"\\cite[pt]?(?:\[[^\]]*\])?\{([^}]*)\}")
ARG_RE = {
    "label": re.compile(r"\\label\{([^}]*)\}"),
    "ref": re.compile(r"\\(?:ref|eqref|pageref|autoref)\{([^}]*)\}"),
    "graphics": re.compile(r"\\includegraphics(?:\[([^\]]*)\])?\{([^}]*)\}"),
}
NUMBER_RE = re.compile(r"[+\-\u2212\u2013\u2014]?\d+(?:\.\d+)?")


def squash(text):
    # \allowbreak is a zero-width line-breaking hint: it never changes content.
    return " ".join(text.replace("\\allowbreak", "").split())


def body_of(path):
    with open(path, encoding="utf-8") as handle:
        text = COMMENT_RE.sub("", handle.read())
    start = text.find("\\begin{document}")
    if start < 0:
        raise SystemExit("begin{document} not found in " + path)
    return text[start:]


def bbl_keys(tex_path):
    """Bibitem key sequence of the generated .bbl next to the entry, or None."""
    bbl = os.path.splitext(tex_path)[0] + ".bbl"
    if not os.path.exists(bbl):
        return None
    with open(bbl, encoding="utf-8", errors="replace") as handle:
        text = COMMENT_RE.sub("", handle.read())
    return BIBITEM_RE.findall(text)


def math_segments(text):
    display, inline = [], []
    for _env, inner in DISPLAY_ENV_RE.findall(text):
        display.append(squash(inner))
    text = DISPLAY_ENV_RE.sub(" ", text)
    # $$...$$ display math must go before the inline scan: otherwise the
    # closing $$ is matched as an inline opener and the prose between two
    # display formulas becomes a bogus inline token.
    for inner in DISPLAY_DOLLAR_RE.findall(text):
        display.append(squash(inner))
    text = DISPLAY_DOLLAR_RE.sub(" ", text)
    for inner in DISPLAY_BRACKET_BODY_RE.findall(text):
        display.append(squash(inner))
    text = DISPLAY_BRACKET_BODY_RE.sub(" ", text)
    for inner in INLINE_PAREN_RE.findall(text):
        inline.append(squash(inner))
    text = INLINE_PAREN_RE.sub(" ", text)
    for inner in INLINE_DOLLAR_RE.findall(text):
        inline.append(squash(inner))
    return display, inline


def table_rows(body):
    """Sorted numeric tokens of every row (rows end with \\\\) that has any."""
    return [
        sorted(NUMBER_RE.findall(row))
        for row in re.split(r"\\\\", body)
        if NUMBER_RE.search(row)
    ]


def report_diff(name, en, zh):
    a, b = Counter(en), Counter(zh)
    missing, extra = a - b, b - a
    same = not missing and not extra
    print(
        f"  {name:<9} en={sum(a.values()):<4} zh={sum(b.values()):<4} "
        f"{'identical' if same else 'DIFFERENT'}"
    )
    for text, n in list(missing.items())[:25]:
        print(f"      only in en x{n}: {text[:110]}")
    for text, n in list(extra.items())[:25]:
        print(f"      only in zh x{n}: {text[:110]}")
    return same


def protected_compare(argv: list[str]) -> int:
    """Source-level check that a translation left the protected parts untouched.

    Usage: protected_compare <en/main.tex> <zh/main.tex>

    Compares the English source with its translation, body only (after
    \\begin{document}, comments stripped):
      math      inline ($...$, \\(...\\)) and display ($$...$$, \\[...\\],
                equation/align/...) segments, as normalized multisets
      tables    the numeric tokens of every row of every tabular/tabular*/array
                body, row by row as multisets (translated headers, row labels and
                the word order inside a cell do not count; a changed number or a
                number moved to another row does)
      bib       the thebibliography block, whitespace-normalized (\allowbreak,
                a pure line-breaking hint, is ignored); when neither side has a
                block (\bibliography{...} + generated .bbl route), the bibitem
                key sequences of the .bbl next to each entry are compared
                instead; entries count as identical when both .bbl are absent
      keys      \\cite key sequence, \\label sequence, \\ref sequence
      graphics  \\includegraphics arguments
    Prints counts and equality per item, and the differing math segments. Exit
    code 1 when any of them differs.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 2:
        raise SystemExit(protected_compare.__doc__)
    en, zh = body_of(argv[0]), body_of(argv[1])
    ok = True
    print("== math")
    en_display, en_inline = math_segments(en)
    zh_display, zh_inline = math_segments(zh)
    ok &= report_diff("display", en_display, zh_display)
    ok &= report_diff("inline", en_inline, zh_inline)

    print("== tables (numeric tokens per table row)")
    en_tables = [squash(inner) for _env, inner in TABLE_RE.findall(en)]
    zh_tables = [squash(inner) for _env, inner in TABLE_RE.findall(zh)]
    if len(en_tables) != len(zh_tables):
        print(f"  table count differs: en={len(en_tables)} zh={len(zh_tables)}")
        ok = False
    for i, (a, b) in enumerate(zip(en_tables, zh_tables)):
        # Row by row as multisets: Chinese word order inside a cell may differ.
        na, nb = table_rows(a), table_rows(b)
        same = len(na) == len(nb) and all(x == y for x, y in zip(na, nb))
        ok &= same
        print(
            f"  table {i + 1}: rows with numbers en={len(na)} zh={len(nb)} "
            f"{'identical' if same else 'DIFFERENT'} | whole body identical: {a == b}"
        )
        if not same:
            for j, (x, y) in enumerate(zip(na, nb)):
                if x != y:
                    print(f"      first difference at row {j + 1}: en={x} zh={y}")
                    break

    print("== bibliography")
    en_bib, zh_bib = BIB_RE.findall(en), BIB_RE.findall(zh)
    bbl_note = ""
    if len(en_bib) != len(zh_bib):
        same = False
    elif len(en_bib) >= 1:
        same = all(squash(a) == squash(b) for a, b in zip(en_bib, zh_bib))
    else:
        # \bibliography{...} route: entries live in the generated .bbl next
        # to each entry, so compare those instead of the tex bodies.
        en_keys = bbl_keys(argv[0])
        zh_keys = bbl_keys(argv[1])
        if en_keys is None or zh_keys is None:
            same = en_keys is None and zh_keys is None
            if not same:
                bbl_note = (
                    ".bbl missing on " + ("en" if en_keys is None else "zh") + " side"
                )
            else:
                bbl_note = "no .bbl on either side"
        else:
            same = en_keys == zh_keys
            bbl_note = (
                f"compared .bbl bibitem keys (en={len(en_keys)} zh={len(zh_keys)})"
            )
    ok &= same
    print(
        f"  blocks en={len(en_bib)} zh={len(zh_bib)} "
        f"{'identical' if same else 'DIFFERENT'}{('; ' + bbl_note) if bbl_note else ''}"
    )

    print("== keys and arguments (sequences)")
    en_cite = [k.strip() for group in CITE_RE.findall(en) for k in group.split(",")]
    zh_cite = [k.strip() for group in CITE_RE.findall(zh) for k in group.split(",")]
    same = en_cite == zh_cite
    ok &= same
    print(
        f"  cite keys en={len(en_cite)} zh={len(zh_cite)} "
        f"{'identical' if same else 'DIFFERENT'}"
    )
    for name, rx in ARG_RE.items():
        same = rx.findall(en) == rx.findall(zh)
        ok &= same
        print(
            f"  {name:<8} en={len(rx.findall(en))} zh={len(rx.findall(zh))} "
            f"{'identical' if same else 'DIFFERENT'}"
        )
    print("PROTECTED PARTS:", "all identical" if ok else "DIFFERENCES FOUND")
    return 0 if ok else 1


# ---- protected_compare_all (from protected_compare_all.py) ----
INPUT_RE = re.compile(r"\\(?:input|include)\{([^}]*)\}")
SKIP_SUFFIXES = (".bbl", ".bib", ".sty", ".bst", ".cls")


def tex_files(text: str) -> list[str]:
    names = []
    for name in INPUT_RE.findall(text):
        if name.lower().endswith(SKIP_SUFFIXES):
            continue
        names.append(name if name.endswith(".tex") else name + ".tex")
    return names


def resolve(directory: Path, name: str) -> Path | None:
    for candidate in (directory / name, directory / Path(name).name):
        if candidate.is_file():
            return candidate
    return None


def wrap(source: Path, target: Path) -> int:
    """Copy a chapter inside a document skeleton; returns its line count."""
    with open(source, encoding="utf-8") as handle:
        text = handle.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "\\begin{document}\n" + text + "\n\\end{document}\n", encoding="utf-8"
    )
    return text.count("\n")


def run(en_path: Path, zh_path: Path) -> tuple[int, str]:
    """Run the merged protected_compare on one pair; returns (exit code, counts)."""
    sink = io.BytesIO()
    buffer = io.TextIOWrapper(sink, encoding="utf-8")
    code = 0
    try:
        with contextlib.redirect_stdout(buffer):
            code = protected_compare([str(en_path), str(zh_path)])
    except SystemExit as exc:
        code = exc.code if exc.code is None or isinstance(exc.code, int) else 1
    buffer.flush()
    output = sink.getvalue().decode("utf-8")
    counts = [line.strip() for line in output.splitlines() if line.startswith("  ")]
    return code, " | ".join(counts)


def protected_compare_all(argv: list[str]) -> int:
    """Run protected_compare on the entry file and on every \\input'ed chapter.

    Usage: protected_compare_all <paper_dir>

    protected_compare reads only the entry file given to it, so for a
    multi-file paper the chapter files are invisible to it. This wrapper lists
    the files the entry \\input}s, writes wrapped copies of each chapter pair
    (the tool requires \\begin{document}) under <paper_dir>/_work/protcmp/, and
    runs the tool on every pair. Prints one status line per file (exit code and
    the per-item counts); exit code 1 when any file differs or a chapter exists
    on only one side. Paper text is never printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 1:
        raise SystemExit(protected_compare_all.__doc__)
    paper = Path(argv[0]).resolve()
    en_dir, zh_dir = paper / "en", paper / "zh"
    scratch = paper / "_work" / "protcmp"
    scratch.mkdir(parents=True, exist_ok=True)
    ok = True
    with open(en_dir / "main.tex", encoding="utf-8") as handle:
        entry_text = handle.read()
    entry_names = ["main.tex"] + tex_files(entry_text)
    for name in entry_names:
        en_path, zh_path = resolve(en_dir, name), resolve(zh_dir, name)
        if en_path is None:
            print(f"{name:<28} skipped (not a file)")
            continue
        if zh_path is None:
            print(f"{name:<28} MISSING on zh side")
            ok = False
            continue
        if name != "main.tex":
            en_copy, zh_copy = scratch / ("en_" + name), scratch / ("zh_" + name)
            wrap(en_path, en_copy)
            wrap(zh_path, zh_copy)
            en_path, zh_path = en_copy, zh_copy
        code, counts = run(en_path, zh_path)
        ok &= code == 0
        print(f"{name:<28} exit={code} {counts}")
    print("ALL FILES IDENTICAL" if ok else "DIFFERENCES FOUND")
    return 0 if ok else 1


# ---- cite_keys (from pdf_rebuild/cite_keys.py) ----
CITE = re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}")
BIBITEM = re.compile(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}")
COMMENT = re.compile(r"(?<!\\)%.*")


def keys(text: str, pattern: re.Pattern[str]) -> list[str]:
    text = "\n".join(COMMENT.sub("", line) for line in text.split("\n"))
    found: list[str] = []
    for group in pattern.findall(text):
        found.extend(key.strip() for key in group.split(",") if key.strip())
    return found


def cite_keys(argv: list[str]) -> int:
    """Citation keys of a part-built paper: cited against defined (counts and keys).

    Usage: cite_keys <paper_dir> [--zh]

    Reads `_work/part<N>.tex` (or `_work/zh_part<N>.tex` with --zh), collects the
    keys of every `\\cite[...] {a,b}` and every `\\bibitem[label] {key}`, and
    prints the counts, the keys cited but not defined, and the keys defined but
    never cited. Keys are identifiers, not text: they are the only thing printed.
    Exit code 1 when a cited key is not defined.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=cite_keys.__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--zh", action="store_true")
    options = parser.parse_args(argv)
    prefix = "zh_part" if options.zh else "part"
    cited: list[str] = []
    defined: list[str] = []
    for path in sorted(options.paper_dir.joinpath("_work").glob(prefix + "[0-9].tex")):
        text = path.read_text(encoding="utf-8", errors="replace")
        cited.extend(keys(text, CITE))
        defined.extend(keys(text, BIBITEM))
    undefined = sorted(set(cited) - set(defined))
    uncited = sorted(set(defined) - set(cited))
    duplicates = sorted({key for key in defined if defined.count(key) > 1})
    print(
        f"cite_instances={len(cited)} cited_keys={len(set(cited))} bibitems={len(defined)} "
        f"undefined={len(undefined)} uncited={len(uncited)} duplicates={len(duplicates)}"
    )
    if undefined:
        print("cited but not defined:", " ".join(undefined))
    if uncited:
        print("defined but never cited:", " ".join(uncited))
    if duplicates:
        print("defined twice:", " ".join(duplicates))
    return 1 if undefined or duplicates else 0


TOOLS = {
    "caption_compare": caption_compare,
    "doc_numbers_compare": doc_numbers_compare,
    "number_multiset": number_multiset,
    "math_runs_compare": math_runs_compare,
    "table_cells_compare": table_cells_compare,
    "paragraph_parity": paragraph_parity,
    "protected_compare": protected_compare,
    "protected_compare_all": protected_compare_all,
    "cite_keys": cite_keys,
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
