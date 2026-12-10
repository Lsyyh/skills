#!/usr/bin/env python3
"""Verify rendered page/line counts via Word COM and optionally render PDF/PNG previews."""

import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Verify CPCC .docx pagination via Word COM + PyMuPDF.")
    parser.add_argument("--docx", required=True, help="Path to target .docx file")
    parser.add_argument("--out-dir", default=None, help="Optional directory to export preview PDF and PNGs")
    parser.add_argument("--max-pages", type=int, default=60, help="Maximum allowed pages (default: 60)")
    parser.add_argument("--min-avg-lines", type=float, default=50.0, help="Minimum avg lines per page (default: 50.0)")
    parser.add_argument("--expected-font", default="TimesNewRoman", help="Expected embedded PDF font substring")
    args = parser.parse_args()

    try:
        import win32com.client
    except ImportError:
        print("ERROR: pywin32 (win32com.client) is required on Windows to inspect Word pagination.", file=sys.stderr)
        sys.exit(2)

    docx_path = Path(args.docx).resolve()
    if not docx_path.exists():
        print(f"ERROR: File not found: {docx_path}", file=sys.stderr)
        sys.exit(2)

    pdf_path = None
    if args.out_dir:
        out_dir = Path(args.out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = out_dir / (docx_path.stem + "_preview.pdf")

    word = None
    doc = None
    pages = 0
    lines = 0
    try:
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        doc = word.Documents.Open(str(docx_path), ReadOnly=True)
        doc.Repaginate()
        pages = int(doc.ComputeStatistics(2))   # wdStatisticPages
        lines = int(doc.ComputeStatistics(1))   # wdStatisticLines
        if pdf_path is not None:
            doc.ExportAsFixedFormat(str(pdf_path), 17)  # wdExportFormatPDF
    finally:
        if doc is not None:
            doc.Close(False)
        if word is not None:
            word.Quit()

    avg_lines = (lines / pages) if pages > 0 else 0.0
    print(f"Word COM stats: pages={pages}, rendered_lines={lines}, avg_lines_per_page={avg_lines:.2f}")

    failed = False
    if pages > args.max_pages:
        print(f"FAIL: pages ({pages}) exceeds max allowed ({args.max_pages})")
        failed = True
    if avg_lines < args.min_avg_lines:
        print(f"FAIL: avg_lines_per_page ({avg_lines:.2f}) below threshold ({args.min_avg_lines})")
        failed = True

    if pdf_path is not None and pdf_path.exists():
        try:
            import fitz
        except ImportError:
            print("WARN: PyMuPDF (fitz) not installed; skipping PDF/PNG visual render.")
        else:
            pdf_doc = fitz.open(str(pdf_path))
            for pno, tag in [(0, "page1"), (len(pdf_doc) - 1, "page_last")]:
                page = pdf_doc[pno]
                fonts = sorted({f[3] for f in page.get_fonts()})
                png_out = pdf_path.parent / f"{tag}.png"
                page.get_pixmap(dpi=150).save(str(png_out))
                print(f"Preview {tag} (p{pno + 1}): saved {png_out.name}, fonts={fonts}")
                if args.expected_font and not any(args.expected_font.lower() in f.lower() for f in fonts):
                    print(f"FAIL: expected font matching {args.expected_font!r} not found in {fonts}")
                    failed = True
            pdf_doc.close()

    if failed:
        sys.exit(1)
    print("PASS: Pagination and layout checks succeeded.")


if __name__ == "__main__":
    main()
