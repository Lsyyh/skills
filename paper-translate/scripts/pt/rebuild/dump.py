"""Dumps, glyph sheets and crops of a source PDF for a rebuild (counts only).

Usage: python -I -X utf8 pt/rebuild/dump.py <tool> [args...]
Tools:
    dump_pages   Text layer, layout lines and page renders of a source PDF.
    glyph_sheet  Contact sheets of the glyphs whose text mapping is broken.
    fig_crop     Cut a figure out of a source page into a standalone one-page PDF.
    crop         Render a zoomed crop of one source page to PNG for close reading.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont

# ---- dump_pages (from pdf_rebuild/dump_pages.py) ----
MAX_DRAWINGS = 150
MAX_FONTS_PER_LINE = 4
QUADRANTS = ("TL", "BL", "TR", "BR")
PRINTABLE_ASCII = range(0x20, 0x7F)
UNKNOWN = "\ufffd"
BASELINE_GAP = 1.6
SCRIPT_MERGE = 4.0
SCRIPT_OFFSET = 1.0
WORD_GAP = 1.1
SEGMENT_GAP = 16.0
INDENT_MIN, INDENT_MAX = 6.0, 40.0
INDENT_SPACES = "    "
COLUMN_GAP = 40.0
DEFAULT_HEIGHT = 10.5

Atom = tuple[float, float, float, str, str]  # x0, x1, baseline, text, font
Run = list  # [kind, text, x1] of one run of glyphs


def fmt_rect(rect: fitz.Rect | tuple[float, ...]) -> str:
    return "({},{},{},{})".format(*(round(value) for value in rect))


def base_font(name: str) -> str:
    return name.split("+", 1)[1] if "+" in name else name


def is_fragmented(page: fitz.Page) -> bool:
    """True when nearly every word sits on a line of its own."""
    lines = [
        line
        for block in page.get_text("dict")["blocks"]
        if block["type"] == 0
        for line in block["lines"]
    ]
    words = page.get_text("words")
    return bool(words) and len(lines) >= 0.8 * len(words)


def page_atoms(page: fitz.Page, glyph_map: dict[str, dict[str, str]]) -> list[Atom]:
    atoms: list[Atom] = []
    for span in page.get_texttrace():
        mapping = glyph_map.get(span["font"], {})
        for code, gid, origin, box in span["chars"]:
            if code == 0x20:
                continue
            text = (
                chr(code) if code in PRINTABLE_ASCII else mapping.get(str(gid), UNKNOWN)
            )
            atoms.append((box[0], box[2], origin[1], text, span["font"]))
    return atoms


def modal_baseline(atoms: list[Atom]) -> float:
    """The baseline that carries the most glyphs of a row."""
    counts: dict[int, int] = {}
    for atom in atoms:
        key = round(atom[2] / BASELINE_GAP)
        counts[key] = counts.get(key, 0) + 1
    best = max(counts, key=counts.get)
    return statistics.median(
        atom[2] for atom in atoms if round(atom[2] / BASELINE_GAP) == best
    )


def build_rows(atoms: list[Atom]) -> list[list[Atom]]:
    """Cluster glyphs by baseline, then join the scripts of a line to its baseline."""
    clusters: list[list[Atom]] = []
    for atom in sorted(atoms, key=lambda item: (item[2], item[0])):
        if not clusters or atom[2] - clusters[-1][0][2] > BASELINE_GAP:
            clusters.append([])
        clusters[-1].append(atom)
    rows: list[list[Atom]] = []
    for cluster in clusters:
        centre = statistics.median(atom[2] for atom in cluster)
        if rows and abs(centre - modal_baseline(rows[-1])) <= SCRIPT_MERGE:
            rows[-1].extend(cluster)
        else:
            rows.append(list(cluster))
    return rows


def split_segments(row: list[Atom]) -> list[list[Atom]]:
    ordered = sorted(row, key=lambda item: item[0])
    segments = [[ordered[0]]]
    for atom in ordered[1:]:
        if atom[0] - segments[-1][-1][1] > SEGMENT_GAP:
            segments.append([])
        segments[-1].append(atom)
    return segments


def script_kind(atom: Atom, baseline: float) -> str:
    if atom[2] < baseline - SCRIPT_OFFSET:
        return "sup"
    return "sub" if atom[2] > baseline + SCRIPT_OFFSET else "main"


def runs_of(atoms: list[Atom], baseline: float) -> list[Run]:
    """Group glyphs into runs of one kind; a main run breaks at every word gap."""
    runs: list[Run] = []
    for atom in atoms:
        kind = script_kind(atom, baseline)
        same = bool(runs) and kind == runs[-1][0]
        if same and kind == "main" and atom[0] - runs[-1][2] > WORD_GAP:
            same = False
        if same:
            runs[-1][1] += atom[3]
            runs[-1][2] = atom[1]
        else:
            runs.append([kind, atom[3], atom[1], atom[0]])
    return runs


def render_segment(atoms: list[Atom], baseline: float) -> str:
    """Join the runs: main words separated by spaces, scripts attached to the left."""
    out: list[str] = []
    previous: Run | None = None
    for run in runs_of(atoms, baseline):
        kind, text, _x1, x0 = run
        gap = x0 - previous[2] if previous else 0.0
        if kind != "main":
            out.append(("^{" if kind == "sup" else "_{") + text + "}")
            previous = run
            continue
        separated = previous and (previous[0] == "main" or gap > WORD_GAP)
        if separated:
            out.append(" ")
        out.append(text)
        previous = run
    return "".join(out).strip()


def column_lefts(edges: list[float]) -> list[float]:
    """Left edges of the text columns: clusters of edges seen three or more times."""
    counts: dict[int, int] = {}
    for edge in edges:
        counts[round(edge)] = counts.get(round(edge), 0) + 1
    frequent = sorted(edge for edge, count in counts.items() if count >= 3)
    columns: list[list[int]] = []
    for edge in frequent:
        if columns and edge - columns[-1][0] <= COLUMN_GAP:
            columns[-1].append(edge)
        else:
            columns.append([edge])
    return [float(min(group)) for group in columns]


def with_indent(rows: list[dict]) -> list[dict]:
    """Indent of every row: its left edge minus the left edge of its column."""
    columns = column_lefts([row["rect"].x0 for row in rows])
    for row in rows:
        starts = [left for left in columns if left <= row["rect"].x0 + 2]
        row["indent"] = max(0.0, row["rect"].x0 - starts[-1]) if starts else 0.0
    return rows


def atom_rows(page: fitz.Page, glyph_map: dict[str, dict[str, str]]) -> list[dict]:
    heights = [word[3] - word[1] for word in page.get_text("words")]
    height = statistics.median(heights) if heights else DEFAULT_HEIGHT
    out = []
    for row in build_rows(page_atoms(page, glyph_map)):
        baseline = modal_baseline(row)
        for segment in split_segments(row):
            x0, x1 = min(a[0] for a in segment), max(a[1] for a in segment)
            out.append(
                {
                    "rect": fitz.Rect(
                        x0, baseline - 0.72 * height, x1, baseline + 0.22 * height
                    ),
                    "height": round(height, 1),
                    "fonts": sorted({a[4] for a in segment}),
                    "text": render_segment(segment, baseline),
                }
            )
    return with_indent(out)


def traced_rows(page: fitz.Page) -> list[dict]:
    """Rows of a page with intact lines (a normal text layer or an OCR layer)."""
    rows = []
    for number, block in enumerate(page.get_text("dict")["blocks"]):
        if block["type"] != 0:
            continue
        fonts: list[str] = []
        for line in block["lines"]:
            for span in line["spans"]:
                name = base_font(span["font"])
                if name not in fonts:
                    fonts.append(name)
        for line in block["lines"]:
            rows.append(
                {
                    "block": number,
                    "rect": fitz.Rect(line["bbox"]),
                    "height": round(line["bbox"][3] - line["bbox"][1], 1),
                    "fonts": fonts,
                    "text": "".join(span["text"] for span in line["spans"]),
                }
            )
    return with_indent(rows)


def line_rows(
    page: fitz.Page, glyph_map: dict[str, dict[str, str]]
) -> tuple[list[dict], bool]:
    """Every printed row of the page with bbox, fonts, text and indent."""
    if is_fragmented(page):
        return atom_rows(page, glyph_map), True
    return traced_rows(page), False


def layout_lines(page: fitz.Page, glyph_map: dict[str, dict[str, str]]) -> list[str]:
    """Geometry header, then every text row with bbox, height and fonts."""
    lines = [
        f"PAGE size=({int(page.rect.width)},{int(page.rect.height)}) rotation={page.rotation}"
    ]
    drawings = page.get_drawings()
    if drawings:
        union = fitz.Rect(drawings[0]["rect"])
        for drawing in drawings[1:]:
            union |= drawing["rect"]
        lines.append(f"DRAWINGS n={len(drawings)} union={fmt_rect(union)}")
        for drawing in drawings[:MAX_DRAWINGS]:
            kinds = "".join(sorted({item[0] for item in drawing["items"]}))
            stroke = drawing.get("width") or 0.0
            lines.append(
                f"  DRAW rect={fmt_rect(drawing['rect'])} stroke={stroke:.1f} kinds={kinds}"
            )
        if len(drawings) > MAX_DRAWINGS:
            lines.append(f"  ... {len(drawings) - MAX_DRAWINGS} more")
    for info in page.get_image_info():
        lines.append(
            f"IMAGE bbox={fmt_rect(info['bbox'])} px=({info['width']},{info['height']})"
        )
    rows, _fragmented = line_rows(page, glyph_map)
    for row in rows:
        shown = ",".join(row["fonts"][:MAX_FONTS_PER_LINE])
        if len(row["fonts"]) > MAX_FONTS_PER_LINE:
            shown += f"+{len(row['fonts']) - MAX_FONTS_PER_LINE}"
        lines.append(
            f"  {fmt_rect(row['rect'])} | h={row['height']} | indent={round(row['indent'])}"
            f" | {shown} | {row['text']}"
        )
    return lines


def page_text(page: fitz.Page, glyph_map: dict[str, dict[str, str]]) -> str:
    """One line per printed row; a blank line between the blocks of an OCR layer."""
    out = []
    previous_block = None
    rows, fragmented = line_rows(page, glyph_map)
    for row in rows:
        block = row.get("block")
        if not fragmented and previous_block is not None and block != previous_block:
            out.append("")
        previous_block = block
        is_indent = INDENT_MIN <= row["indent"] <= INDENT_MAX
        out.append((INDENT_SPACES if is_indent else "") + row["text"])
    return "\n".join(out)


def quadrant_rects(box: fitz.Rect, overlap: float) -> dict[str, fitz.Rect]:
    middle_x, middle_y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    return {
        "TL": fitz.Rect(box.x0, box.y0, middle_x + overlap, middle_y + overlap),
        "BL": fitz.Rect(box.x0, middle_y - overlap, middle_x + overlap, box.y1),
        "TR": fitz.Rect(middle_x - overlap, box.y0, box.x1, middle_y + overlap),
        "BR": fitz.Rect(middle_x - overlap, middle_y - overlap, box.x1, box.y1),
    }


def parse_box(text: str, page: fitz.Page) -> fitz.Rect:
    if not text:
        return fitz.Rect(page.rect)
    x0, y0, x1, y1 = (float(value) for value in text.split(","))
    return fitz.Rect(x0, y0, x1, y1) & fitz.Rect(page.rect)


def dump_pages(argv: list[str]) -> int:
    """Dump the text layer and page renders of a source PDF for a rebuild.

    Usage:
        dump_pages <pdf> <out_dir> [--dpi 200] [--quadrants]
            [--quad-dpi 200] [--quad-overlap 8] [--quad-box x0,y0,x1,y1]
            [--glyph-map map.json] [--first N] [--last N]

    Writes, for every page (1-based, two digits):
        pNN.txt         text layer, one printed line per text line
        pNN.layout.txt  the placed images and vector drawings, then every text
                        line with its bbox, height, indent and fonts
        pNN.png         page render at --dpi
    and with --quadrants four quarter crops (TL, BL, TR, BR) of --quad-box (the
    content box of the page; default the whole page) at --quad-dpi, each grown by
    --quad-overlap points on its inner edges so that a word cut by the split is
    readable in both halves.

    Old Type 3 (bitmap) fonts place every glyph on a line of its own and often
    map no digit or quote to a code point. On such pages the rows are rebuilt
    from the glyph trace: glyphs are clustered by baseline into rows, a row that
    starts 6 to 40 points right of its column's left edge is shown with a
    paragraph indent, a glyph raised above the row baseline prints as ^{...} and
    one sunk below it as _{...}, and --glyph-map (font -> glyph id -> text, read
    off the sheets of glyph_sheet.py) replaces every glyph without a printable
    code point; one that the map does not list prints as U+FFFD.
    Prints only per-page counts.
    """
    parser = argparse.ArgumentParser(description=dump_pages.__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--quadrants", action="store_true")
    parser.add_argument("--quad-dpi", type=int, default=200)
    parser.add_argument("--quad-overlap", type=float, default=8.0)
    parser.add_argument("--quad-box", default="")
    parser.add_argument("--glyph-map", type=Path, default=None)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--last", type=int, default=0)
    options = parser.parse_args(argv)
    if not options.pdf.is_file():
        raise SystemExit(f"not a file: {options.pdf}")
    glyph_map: dict[str, dict[str, str]] = {}
    if options.glyph_map:
        glyph_map = json.loads(options.glyph_map.read_text(encoding="utf-8"))
    options.out_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {}
    with fitz.open(options.pdf) as doc:
        last = min(options.last or doc.page_count, doc.page_count)
        for number in range(options.first, last + 1):
            page = doc[number - 1]
            stem = f"p{number:02d}"
            text = page_text(page, glyph_map)
            (options.out_dir / (stem + ".txt")).write_text(
                text + "\n", encoding="utf-8"
            )
            layout = "\n".join(layout_lines(page, glyph_map)) + "\n"
            (options.out_dir / (stem + ".layout.txt")).write_text(
                layout, encoding="utf-8"
            )
            pix = page.get_pixmap(dpi=options.dpi)
            pix.save(str(options.out_dir / (stem + ".png")))
            quad_sizes = {}
            if options.quadrants:
                box = parse_box(options.quad_box, page)
                zoom = options.quad_dpi / 72.0
                for name, clip in quadrant_rects(box, options.quad_overlap).items():
                    quad = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip)
                    quad.save(str(options.out_dir / f"q_{stem}_{name}.png"))
                    quad_sizes[name] = (quad.width, quad.height)
            manifest[stem] = {
                "chars": len(text.strip()),
                "words": len(text.split()),
                "lines": text.count("\n"),
                "unknownGlyphs": text.count(UNKNOWN),
                "png": (pix.width, pix.height),
                "quadrants": quad_sizes,
            }
            quad_note = (
                f"quadrants={quad_sizes['TL'][0]}x{quad_sizes['TL'][1]}"
                if quad_sizes
                else ""
            )
            entry = manifest[stem]
            print(
                f"{stem} chars={entry['chars']} words={entry['words']} lines={entry['lines']}"
                f" unknown={entry['unknownGlyphs']} png={pix.width}x{pix.height} {quad_note}"
            )
    (options.out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


# ---- glyph_sheet (from pdf_rebuild/glyph_sheet.py) ----
GLYPH_SHEET_PRINTABLE_ASCII = range(0x20, 0x7F)
CELL_W, CELL_H = 150, 120
ROWS_PER_SHEET = 12
LABEL_H = 30
FONT_FILE = "arial.ttf"


def is_broken(code: int) -> bool:
    return code not in GLYPH_SHEET_PRINTABLE_ASCII


def family(font: str) -> str:
    return font.rstrip("0123456789")


def sort_key(key: tuple[str, int]) -> tuple:
    return (family(key[0]), int(key[0][len(family(key[0])) :] or 0), key[1])


def collect(doc: fitz.Document) -> tuple[dict, dict]:
    """Occurrences of every broken glyph and the body height per font."""
    places: dict[tuple[str, int], list[tuple[int, tuple[float, float], float]]] = (
        defaultdict(list)
    )
    heights: dict[str, list[float]] = defaultdict(list)
    for page_number, page in enumerate(doc):
        words = page.get_text("words")
        for span in page.get_texttrace():
            font = span["font"]
            for code, gid, origin, box in span["chars"]:
                origin_x, origin_y = origin
                for word in words:
                    x0, y0, x1, y1 = word[:4]
                    if x0 <= origin_x <= x1 and y0 - 1 <= origin_y <= y1 + 1:
                        heights[font].append(y1 - y0)
                        break
                if is_broken(code):
                    places[(font, gid)].append(
                        (page_number, (origin_x, origin_y), box[2] - box[0])
                    )
    body = {font: statistics.median(values) for font, values in heights.items()}
    return places, body


def glyph_sheet(argv: list[str]) -> int:
    """Render contact sheets of the glyphs whose text mapping is broken.

    Usage:
        glyph_sheet <pdf> <out_dir> [--columns 12] [--zoom 8]
            [--samples 3]

    A Type 3 (bitmap) font often carries no usable ToUnicode table: MuPDF then
    reports a glyph as U+FFFD, or as a control code (U+0000..U+001F). This script
    lists every (font, glyph id) whose code point is not a printable ASCII
    character and renders --samples occurrences of it (first, middle and last in
    the document) as tight, single-glyph pictures, laid out on sheets under the
    label "<font>.<gid>". Reading the sheets gives a glyph map for dump_pages.py.
    Prints the per-font counts and the sheet file names only.
    """
    parser = argparse.ArgumentParser(description=glyph_sheet.__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--columns", type=int, default=12)
    parser.add_argument("--zoom", type=float, default=8.0)
    parser.add_argument("--samples", type=int, default=3)
    options = parser.parse_args(argv)
    options.out_dir.mkdir(parents=True, exist_ok=True)
    with fitz.open(options.pdf) as doc:
        places, body = collect(doc)
    keys = sorted(places, key=sort_key)
    per_font: dict[str, int] = defaultdict(int)
    for font, _gid in keys:
        per_font[font] += 1
    for font in sorted(
        per_font, key=lambda name: (family(name), sort_key((name, 0))[1])
    ):
        print(f"{font:<8} broken glyphs: {per_font[font]}")
    heights = {f: round(h, 1) for f, h in sorted(body.items())}
    print(f"body height per font: {heights}")
    try:
        label_font = ImageFont.truetype(FONT_FILE, 20)
    except OSError:
        label_font = ImageFont.load_default()
    per_sheet = ROWS_PER_SHEET * options.columns
    written = []
    with fitz.open(options.pdf) as doc:
        for start in range(0, len(keys), per_sheet):
            chunk = keys[start : start + per_sheet]
            rows = (len(chunk) + options.columns - 1) // options.columns
            sheet = Image.new("RGB", (options.columns * CELL_W, rows * CELL_H), "white")
            draw = ImageDraw.Draw(sheet)
            for index, key in enumerate(chunk):
                occurrences = places[key]
                picks = sorted(
                    {
                        occurrences[round(step * (len(occurrences) - 1))][0]
                        for step in (
                            i / (options.samples - 1) for i in range(options.samples)
                        )
                    }
                    if options.samples > 1
                    else {occurrences[0][0]}
                )
                while len(picks) < options.samples:
                    picks.append(picks[-1])
                height = body.get(key[0], 10.5)
                left = (index % options.columns) * CELL_W
                top = (index // options.columns) * CELL_H
                for sample, page_number in enumerate(picks[: options.samples]):
                    origin, width = next(
                        (place[1], place[2])
                        for place in occurrences
                        if place[0] == page_number
                    )
                    clip = fitz.Rect(
                        origin[0] - 0.3,
                        origin[1] - 0.72 * height,
                        origin[0] + max(width, 1.5) + 0.3,
                        origin[1] + 0.22 * height,
                    )
                    pix = doc[page_number].get_pixmap(
                        matrix=fitz.Matrix(options.zoom, options.zoom),
                        clip=clip,
                        alpha=False,
                    )
                    glyph = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    sheet.paste(glyph, (left + 8 + sample * 46, top + LABEL_H))
                draw.text(
                    (left + 4, top + LABEL_H // 2),
                    f"{key[0]}.{key[1]}",
                    fill="black",
                    font=label_font,
                    anchor="lm",
                )
            for row in range(rows + 1):  # rules between the cell rows
                draw.line((0, row * CELL_H, sheet.width, row * CELL_H), fill="gray")
            name = options.out_dir / f"sheet{start // per_sheet + 1:02d}.png"
            sheet.save(str(name))
            written.append(name.name)
    print(f"sheets: {', '.join(written)} ({len(keys)} glyphs)")
    return 0


# ---- fig_crop (from pdf_rebuild/fig_crop.py) ----
def fig_crop(argv: list[str]) -> int:
    """Cut a figure out of a source page into a standalone one-page PDF.

    Usage:
        fig_crop <pdf> <page> <x0> <y0> <x1> <y1> <out.pdf>
            [--raster] [--dpi 300] [--pad 0] [--preview <dir>]

    <page> is 1-based; the clip is in PDF points with the origin at the top-left
    corner of the page. Vector mode (default) keeps the clipped content vector:
    the clip is shown on a new one-page PDF of the same size. --raster renders
    the clip at --dpi and embeds that bitmap, which is the right choice for a
    scanned page. --pad grows the clip by that many points on every side.
    --preview additionally writes <out stem>.png (rendered at --dpi) into the
    given directory for a visual check. Prints the output page size and the
    pixel size only.
    """
    parser = argparse.ArgumentParser(description=fig_crop.__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("page", type=int)
    parser.add_argument("x0", type=float)
    parser.add_argument("y0", type=float)
    parser.add_argument("x1", type=float)
    parser.add_argument("y1", type=float)
    parser.add_argument("out", type=Path)
    parser.add_argument("--raster", action="store_true")
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--pad", type=float, default=0.0)
    parser.add_argument("--preview", type=Path, default=None)
    options = parser.parse_args(argv)
    if not options.pdf.is_file():
        raise SystemExit(f"not a file: {options.pdf}")
    clip = fitz.Rect(options.x0, options.y0, options.x1, options.y1)
    if clip.is_empty or clip.width < 1 or clip.height < 1:
        raise SystemExit("empty clip")
    clip = fitz.Rect(
        clip.x0 - options.pad,
        clip.y0 - options.pad,
        clip.x1 + options.pad,
        clip.y1 + options.pad,
    ) & fitz.Rect(0, 0, 100000, 100000)
    zoom = options.dpi / 72.0
    options.out.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(options.pdf) as source:
        page = source[options.page - 1]
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip)
        out = fitz.open()
        new = out.new_page(width=clip.width, height=clip.height)
        if options.raster:
            new.insert_image(new.rect, pixmap=pix)
        else:
            new.show_pdf_page(new.rect, source, options.page - 1, clip=clip)
        out.save(str(options.out), garbage=3, deflate=True)
        out.close()
        if options.preview is not None:
            options.preview.mkdir(parents=True, exist_ok=True)
            pix.save(str(options.preview / (options.out.stem + ".png")))
    print(
        f"saved {options.out.name} page=({clip.width:.1f}x{clip.height:.1f})pt"
        f" raster={options.raster} px={pix.width}x{pix.height}"
    )
    return 0


# ---- crop (from pdf_rebuild/crop.py) ----
DEFAULT_DPI = 300.0


def crop(argv: list[str]) -> int:
    """Render a zoomed crop of one source page to PNG for close reading.

    Usage: crop <pdf> <page> <x0> <y0> <x1> <y1> <out.png> [dpi]

    <page> is 1-based; the clip is in PDF points with the origin at the top-left
    corner of the page, the same coordinates as the layout dump. dpi defaults to
    300. Prints the output pixel size only.
    """
    if len(argv) not in (7, 8):
        raise SystemExit(crop.__doc__)
    pdf = Path(argv[0])
    page_number = int(argv[1])
    x0, y0, x1, y1 = (float(value) for value in argv[2:6])
    out = Path(argv[6])
    dpi = float(argv[7]) if len(argv) == 8 else DEFAULT_DPI
    with fitz.open(pdf) as doc:
        page = doc[page_number - 1]
        matrix = fitz.Matrix(dpi / 72.0, dpi / 72.0)
        pix = page.get_pixmap(matrix=matrix, clip=fitz.Rect(x0, y0, x1, y1))
    out.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(out))
    print(f"saved {out.name} {pix.width}x{pix.height}")
    return 0


TOOLS = {
    "dump_pages": dump_pages,
    "glyph_sheet": glyph_sheet,
    "fig_crop": fig_crop,
    "crop": crop,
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
