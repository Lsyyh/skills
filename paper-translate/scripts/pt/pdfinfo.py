"""PDF metadata and per-page statistics probes (counts, geometry, no body text).

Usage: python -I -X utf8 pt/pdfinfo.py <tool> [args...]
Tools:
    probe_pdf_meta   Identifier-like metadata of a PDF (no body text).
    pdf_page_stats   Per-page counts of a PDF to choose a rebuild route (no body text).
    page_outline     Per-page density outline of a PDF: lines, characters and vertical extent.
    pdf_diff_pages   Compare two PDFs page by page (text layer and ink): counts only.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

import fitz

# ---- probe_pdf_meta (from probe_pdf_meta.py) ----
ARXIV_RE = re.compile(r"arXiv:\s?(\d{4}\.\d{4,5})(v\d+)?")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;)\]]")
SCRIPT_HINT_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def probe(path: Path) -> dict[str, object]:
    doc = fitz.open(path)
    first = doc[0].get_text()
    sample = "".join(doc[i].get_text() for i in range(min(3, doc.page_count)))
    info = doc.metadata or {}
    fonts = {f[3] for i in range(doc.page_count) for f in doc[i].get_fonts()}
    return {
        "file": path.name,
        "pages": doc.page_count,
        "bytes": path.stat().st_size,
        "title_chars": len(info.get("title") or ""),
        "producer": (info.get("producer") or "")[:60],
        "creator": (info.get("creator") or "")[:60],
        "creationDate": info.get("creationDate"),
        "arxiv_ids": sorted({m.group(0) for m in ARXIV_RE.finditer(sample)}),
        "dois": sorted({m.group(0)[:60] for m in DOI_RE.finditer(sample)})[:5],
        "cjk_chars_first3": len(SCRIPT_HINT_RE.findall(sample)),
        "font_count": len(fonts),
        "cid_fonts": sum(1 for f in fonts if "+" in f),
        "page1_chars": len(first),
        "images_total": sum(len(doc[i].get_images()) for i in range(doc.page_count)),
        "page_size": [round(doc[0].rect.width), round(doc[0].rect.height)],
    }


def probe_pdf_meta(argv: list[str]) -> int:
    """Identifier-like metadata of a PDF (no body text).

    Usage: probe_pdf_meta <pdf> [<pdf> ...]

    For each file: page count, PDF-info fields, embedded-file hints (whether the
    first page carries a LaTeX-produced producer or an arXiv stamp), any arXiv /
    DOI identifiers found by regex, and the dominant text direction hints.
    """
    for name in argv:
        path = Path(name)
        try:
            print(json.dumps(probe(path), ensure_ascii=True))
        except Exception as error:  # noqa: BLE001 - report and continue
            print(json.dumps({"file": path.name, "error": str(error)[:200]}))
    return 0


# ---- pdf_page_stats (from pdf_page_stats.py) ----
SCAN_TEXT_LIMIT = 200


def page_rows(path: Path) -> list[dict[str, object]]:
    rows = []
    with fitz.open(path) as doc:
        for index in range(doc.page_count):
            page = doc[index]
            text = page.get_text()
            images = page.get_images(full=True)
            rows.append(
                {
                    "page": index + 1,
                    "chars": len(text.strip()),
                    "words": len(page.get_text("words")),
                    "images": len(images),
                    "image_px": (images[0][2], images[0][3]) if images else None,
                    "drawings": len(page.get_drawings()),
                    "size": (round(page.rect.width), round(page.rect.height)),
                }
            )
    return rows


def pdf_page_stats(argv: list[str]) -> int:
    """Per-page counts of a PDF to choose a rebuild route (no body text).

    Usage: pdf_page_stats <pdf> [--summary]

    For every page: text-layer characters, words, image count with the pixel size
    of the first image, vector drawing count, and page size. Pages that carry an
    image but little text are scans that need visual transcription. With
    --summary the per-page table is skipped and only the totals and the scan-page
    count are printed. Nothing but counts and page geometry is printed.
    """
    parser = argparse.ArgumentParser(description=pdf_page_stats.__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--summary", action="store_true")
    options = parser.parse_args(argv)
    if not options.pdf.is_file():
        raise SystemExit(f"not a file: {options.pdf}")
    rows = page_rows(options.pdf)
    if not options.summary:
        for row in rows:
            print(
                f"p{row['page']:3d} chars={row['chars']:6d} words={row['words']:5d} "
                f"images={row['images']} px={row['image_px']} drawings={row['drawings']:4d} "
                f"size={row['size']}"
            )
    scans = [row["page"] for row in rows if row["chars"] < SCAN_TEXT_LIMIT]
    thin = [row["page"] for row in rows if row["words"] and row["words"] < 60]
    sizes = sorted({row["size"] for row in rows})
    print(
        f"pages={len(rows)} total_chars={sum(row['chars'] for row in rows)} "
        f"total_words={sum(row['words'] for row in rows)} "
        f"total_images={sum(row['images'] for row in rows)} "
        f"scan_pages(chars<{SCAN_TEXT_LIMIT})={len(scans)} "
        f"thin_pages(words<60)={len(thin)} page_sizes={sizes}"
    )
    print(f"scan page numbers: {scans}")
    print(f"thin page numbers: {thin}")
    return 0


# ---- page_outline (from page_outline.py) ----
def outline(path):
    doc = fitz.open(path)
    print(
        f"== {path} ({len(doc)} pages, {doc[0].rect.width:.0f} x {doc[0].rect.height:.0f} pt)"
    )
    print("  page  lines  chars  y_first  y_last  imgs  rules")
    for pno, page in enumerate(doc):
        lines = []
        for block in page.get_text("dict").get("blocks", []):
            if block.get("type") == 0:
                lines.extend(block.get("lines", []))
        body = [ln for ln in lines if ln["bbox"][1] < page.rect.height - 92]
        chars = sum(len(span["text"]) for ln in body for span in ln["spans"])
        y_first = min((ln["bbox"][1] for ln in body), default=0)
        y_last = max((ln["bbox"][3] for ln in body), default=0)
        rules = sum(
            1
            for d in page.get_drawings()
            if d["rect"].width > 100 and d["rect"].height < 2
        )
        flag = "  <-- sparse" if len(body) < 8 and not page.get_images() else ""
        print(
            f"  {pno + 1:4d}  {len(body):5d}  {chars:5d}  {y_first:7.1f}  {y_last:6.1f}"
            f"  {len(page.get_image_info()):4d}  {rules:5d}{flag}"
        )
    doc.close()


def page_outline(argv: list[str]) -> int:
    """Per-page density outline of a PDF: lines, characters and vertical extent.

    Usage: page_outline <file.pdf> [<file.pdf> ...]

    Metadata only (counts and coordinates); no page text is printed. A page with
    few lines and no image or table rules is a near-empty page worth a look.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for path in argv:
        outline(path)
    return 0


# ---- pdf_diff_pages (from pdf_rebuild/pdf_diff_pages.py) ----
def pdf_diff_pages(argv: list[str]) -> int:
    """Compare two PDFs page by page (text layer and ink): counts only.

    Usage: pdf_diff_pages <old.pdf> <new.pdf> [--dpi 50]

    Prints the page counts, and for each page whether the text layer differs and
    whether the rendered ink differs (pixel difference at --dpi), with the number
    of differing characters between the two text layers. No text is printed.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=pdf_diff_pages.__doc__)
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--dpi", type=int, default=50)
    options = parser.parse_args(argv)
    changed_text = []
    changed_ink = []
    with fitz.open(options.old) as a, fitz.open(options.new) as b:
        print(f"pages old={a.page_count} new={b.page_count}")
        for index in range(min(a.page_count, b.page_count)):
            ta = a[index].get_text("text")
            tb = b[index].get_text("text")
            if ta != tb:
                edits = sum(
                    tag != "equal"
                    for tag, *_ in difflib.SequenceMatcher(None, ta, tb).get_opcodes()
                )
                changed_text.append(f"{index + 1}({edits})")
            pa = a[index].get_pixmap(dpi=options.dpi)
            pb = b[index].get_pixmap(dpi=options.dpi)
            if pa.samples != pb.samples or (pa.width, pa.height) != (
                pb.width,
                pb.height,
            ):
                changed_ink.append(index + 1)
    print(f"pages with text changes: {len(changed_text)} {' '.join(changed_text)}")
    print(
        f"pages with ink changes: {len(changed_ink)} {' '.join(map(str, changed_ink))}"
    )
    return 0


TOOLS = {
    "probe_pdf_meta": probe_pdf_meta,
    "pdf_page_stats": pdf_page_stats,
    "page_outline": page_outline,
    "pdf_diff_pages": pdf_diff_pages,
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
