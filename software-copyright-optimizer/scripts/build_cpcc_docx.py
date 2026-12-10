#!/usr/bin/env python3
"""Build a CPCC-compliant A4 source code .docx document from selected files."""

import argparse
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt


def add_page_number_field(run):
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)


def set_run_font(run, ascii_font="Times New Roman", ea_font="宋体", size_pt=9.0):
    run.font.name = ascii_font
    run.font.size = Pt(size_pt)
    rpr = run._r.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = parse_xml(f'<w:rFonts {nsdecls("w")}/>')
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)
    rfonts.set(qn("w:cs"), ascii_font)
    rfonts.set(qn("w:eastAsia"), ea_font)


def configure_normal_style(doc, ascii_font, ea_font, size_pt, line_spacing_pt):
    normal = doc.styles["Normal"]
    normal.font.name = ascii_font
    normal.font.size = Pt(size_pt)
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = parse_xml(f'<w:rFonts {nsdecls("w")}/>')
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)
    rfonts.set(qn("w:cs"), ascii_font)
    rfonts.set(qn("w:eastAsia"), ea_font)

    pf = normal.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(line_spacing_pt)


def build_header_table(sec, title, ascii_font, ea_font, content_width_cm):
    hdr = sec.header
    first_p = hdr.paragraphs[0]

    total_dxa = round(content_width_cm * 1440 / 2.54)
    left_cm = round(content_width_cm * 0.75, 3)
    right_cm = round(content_width_cm - left_cm, 3)
    left_dxa = round(total_dxa * 0.75)
    right_dxa = total_dxa - left_dxa

    tbl = hdr.add_table(rows=1, cols=2, width=Cm(content_width_cm))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False

    # Move header table before default empty paragraph and shrink trailing paragraph to 1pt
    first_p._p.addprevious(tbl._tbl)
    first_p.paragraph_format.space_before = Pt(0)
    first_p.paragraph_format.space_after = Pt(0)
    first_p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    first_p.paragraph_format.line_spacing = Pt(1)
    first_p.add_run("").font.size = Pt(1)

    tbl_pr = tbl._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is not None:
        tbl_pr.remove(tbl_w)
    tbl_pr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{total_dxa}" w:type="dxa"/>'))
    tbl_pr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
    tbl_bdr = tbl_pr.find(qn("w:tblBorders"))
    if tbl_bdr is not None:
        tbl_pr.remove(tbl_bdr)
    tbl_pr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="999999"/>'
        '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '</w:tblBorders>'
    ))

    col_dxa = [left_dxa, right_dxa]
    col_cm = [Cm(left_cm), Cm(right_cm)]
    for gc, dxa in zip(tbl._tbl.tblGrid.findall(qn("w:gridCol")), col_dxa):
        gc.set(qn("w:w"), str(dxa))

    row = tbl.rows[0]
    for idx, (cell, dxa, cm_w) in enumerate(zip(row.cells, col_dxa, col_cm)):
        cell.width = cm_w
        tc_pr = cell._tc.get_or_add_tcPr()
        tc_w = tc_pr.find(qn("w:tcW"))
        if tc_w is not None:
            tc_pr.remove(tc_w)
        tc_pr.append(parse_xml(f'<w:tcW {nsdecls("w")} w:w="{dxa}" w:type="dxa"/>'))
        tc_mar = tc_pr.find(qn("w:tcMar"))
        if tc_mar is not None:
            tc_pr.remove(tc_mar)
        tc_pr.append(parse_xml(
            f'<w:tcMar {nsdecls("w")}>'
            '<w:top w:w="0" w:type="dxa"/><w:left w:w="0" w:type="dxa"/>'
            '<w:bottom w:w="40" w:type="dxa"/><w:right w:w="0" w:type="dxa"/>'
            '</w:tcMar>'
        ))
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT

    r_title = row.cells[0].paragraphs[0].add_run(title)
    set_run_font(r_title, ascii_font, ea_font, 9.0)

    p_right = row.cells[1].paragraphs[0]
    r_pre = p_right.add_run("第 ")
    set_run_font(r_pre, ascii_font, ea_font, 9.0)
    r_pg = p_right.add_run()
    set_run_font(r_pg, ascii_font, ea_font, 9.0)
    add_page_number_field(r_pg)
    r_suf = p_right.add_run(" 页")
    set_run_font(r_suf, ascii_font, ea_font, 9.0)


def parse_file_spec(spec: str):
    start_idx = 2 if (len(spec) > 2 and spec[1] == ":" and spec[0].isalpha()) else 0
    sep = spec.find(":", start_idx)
    if sep < 0:
        return spec, None
    return spec[:sep], spec[sep + 1:]


def read_module_lines(src_dir: Path, spec: str):
    rel_name, end_marker = parse_file_spec(spec.strip())
    fp = Path(rel_name) if Path(rel_name).is_absolute() else (src_dir / rel_name)
    lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
    if end_marker:
        cut = None
        for i, line in enumerate(lines):
            if line.startswith(end_marker):
                cut = i
                break
        if cut is None:
            raise ValueError(f"End marker {end_marker!r} not found in {fp}")
        lines = lines[:cut]
        while lines and lines[-1].strip() == "":
            lines.pop()
    return rel_name, lines


def main():
    parser = argparse.ArgumentParser(description="Build CPCC-compliant source code .docx.")
    parser.add_argument("--src-dir", default=".", help="Base directory containing source files")
    parser.add_argument("--files", required=True, help="Comma-separated file specs (supports file.py:END_MARKER)")
    parser.add_argument("--title", required=True, help="Software full name + version for header left")
    parser.add_argument("--output", required=True, help="Output .docx file path")
    parser.add_argument("--font", default="Times New Roman", help="ASCII font name (default: Times New Roman)")
    parser.add_argument("--ea-font", default="宋体", help="East Asian font name (default: 宋体)")
    parser.add_argument("--font-size", type=float, default=9.0, help="Body font size in pt (default: 9.0)")
    parser.add_argument("--line-spacing", type=float, default=13.2, help="Exact line spacing in pt (default: 13.2)")
    parser.add_argument("--margins", default="1.8,1.8,1.5,1.5", help="Margins top,bottom,left,right in cm")
    parser.add_argument("--no-file-markers", action="store_true", help="Do not insert `# filename` separator lines")
    args = parser.parse_args()

    top_m, bot_m, left_m, right_m = [float(x.strip()) for x in args.margins.split(",")]
    src_dir = Path(args.src_dir)
    specs = [s.strip() for s in args.files.split(",") if s.strip()]

    doc = Document()
    configure_normal_style(doc, args.font, args.ea_font, args.font_size, args.line_spacing)

    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(top_m)
    sec.bottom_margin = Cm(bot_m)
    sec.left_margin = Cm(left_m)
    sec.right_margin = Cm(right_m)
    sec.header_distance = Cm(0.95)
    sec.footer_distance = Cm(0.95)

    build_header_table(sec, args.title, args.font, args.ea_font, 21.0 - left_m - right_m)

    all_lines = []
    for idx, spec in enumerate(specs):
        rel_name, lines = read_module_lines(src_dir, spec)
        if not args.no_file_markers:
            if idx > 0:
                all_lines.append("")
            all_lines.append(f"# {Path(rel_name).name}")
        blank_run = 0
        for line in lines:
            if line.strip() == "":
                blank_run += 1
                if blank_run <= 1:
                    all_lines.append("")
            else:
                blank_run = 0
                all_lines.append(line.rstrip())

    while all_lines and all_lines[0] == "":
        all_lines.pop(0)
    while all_lines and all_lines[-1] == "":
        all_lines.pop()

    for line in all_lines:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(args.line_spacing)
        run = p.add_run(line)
        set_run_font(run, args.font, args.ea_font, args.font_size)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    non_empty = sum(1 for l in all_lines if l.strip())
    print(f"Saved {out_path} ({len(all_lines)} lines, {non_empty} non-empty, "
          f"font={args.font}/{args.font_size}pt, spacing={args.line_spacing}pt)")


if __name__ == "__main__":
    main()
