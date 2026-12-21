"""Log and build probes of LaTeX compilations (counts and metadata only).

Usage: python -I -X utf8 pt/logs.py <tool> [args...]
Tools:
    log_scan           Summarise a LaTeX log without echoing its text (counts and widths).
    build_status       Print compile-gate status of a LaTeX build from its log and source.
    page_extent_probe  Report lowest text extents per page (metadata only).
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

import fitz

# ---- log_scan (from qa/log_scan.py) ----
FILE = re.compile(r"\(\./([A-Za-z0-9_]+)\.tex")
BOX = re.compile(
    r"^(Overfull|Underfull) \\([hv])box \((?:badness \d+ )?([0-9.]+)pt too (?:wide|high)\)"
)
RANGE = re.compile(
    r"(?:in paragraph|in alignment|detected) at lines? (\d+)(?:--(\d+))?"
)
TWO = re.compile(r"on input line (\d+)")


def axes(selected: list) -> tuple[int, int]:
    return sum(1 for b in selected if b[1] == "h"), sum(
        1 for b in selected if b[1] == "v"
    )


def scan(name: str) -> None:
    with open(name, encoding="utf-8", errors="replace") as handle:
        lines = handle.read().split("\n")
    current = "preamble"
    boxes = []
    counts = Counter()
    missing_fonts = Counter()
    for line in lines:
        found = FILE.search(line)
        if found:
            current = found.group(1) + ".tex"
        if line.startswith("!"):
            counts["errors"] += 1
        if line.startswith("Missing character"):
            counts["missing_chars"] += 1
            missing_fonts[line.rsplit(" in font ", 1)[-1][:40]] += 1
        if (
            "Citation undefined" in line
            or "Reference `" in line
            and "undefined" in line
        ):
            counts["undefined_first_pass"] += 1
        if "ZHPATCHFAILED" in line:
            counts["patch_failed"] += 1
        match = BOX.match(line)
        if match:
            where = RANGE.search(line) or TWO.search(line)
            span = (
                (
                    where.group(1)
                    + ("-" + where.group(2) if where and where.group(2) else "")
                )
                if where
                else "?"
            )
            boxes.append(
                (match.group(1), match.group(2), float(match.group(3)), current, span)
            )
    print(f"== {name}: {dict(counts)}")
    over = [b for b in boxes if b[0] == "Overfull"]
    under = [b for b in boxes if b[0] == "Underfull"]
    (over_h, over_v), (under_h, under_v) = axes(over), axes(under)
    print(f"   overfull h={over_h} v={over_v} | underfull h={under_h} v={under_v}")
    for kind, axis, width, file_name, span in sorted(over, key=lambda b: -b[2]):
        if width >= 3:
            print(f"   OVER {axis} {width:.1f}pt {file_name} lines {span}")
    if missing_fonts:
        print("   missing glyph fonts", dict(missing_fonts))


def log_scan(argv: list[str]) -> int:
    """Summarise a LaTeX log without echoing its text (counts, widths and source lines only).

    Usage: log_scan <log> [<log> ...]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in argv:
        scan(arg)
    return 0


# ---- build_status (from build_status.py) ----
PAGES_RE = re.compile(r"Output written on \S+ \((\d+) pages")
OVERFULL_RE = re.compile(r"Overfull \\[hv]box \(([\d.]+)pt")


def status(entry):
    log_path = entry[:-4] + ".log"
    out = {"entry": entry.replace("\\", "/")}
    with open(entry, encoding="utf-8", errors="replace") as handle:
        if not handle.readable():
            return out
        tex = handle.read()
    out["citeCmds"] = len(re.findall(r"\\cite\{", tex))
    out["bibitems"] = tex.count("\\bibitem")
    out["sections"] = tex.count("\\section{")
    out["subsections"] = tex.count("\\subsection{")
    out["figures"] = tex.count("\\begin{figure}")
    out["tables"] = tex.count("\\begin{table}")
    out["equations"] = tex.count("\\begin{equation}")
    try:
        with open(log_path, encoding="utf-8", errors="replace") as handle:
            log = handle.read()
    except OSError:
        out["log"] = "missing"
        return out
    pages = PAGES_RE.findall(log)
    out["pages"] = pages[-1] if pages else None
    out["errors"] = sum(1 for line in log.splitlines() if line.startswith("!"))
    out["missingChars"] = log.count("Missing character")
    over = [float(x) for x in OVERFULL_RE.findall(log)]
    out["overfullTotal"] = len(over)
    out["overfullOver20pt"] = sum(1 for x in over if x > 20)
    out["undefinedRefs"] = len(re.findall(r"Reference .* undefined", log))
    out["undefinedCites"] = len(re.findall(r"Citation .* undefined", log))
    return out


def build_status(argv: list[str]) -> int:
    """Print compile-gate status of a LaTeX build from its log and source.

    Usage: build_status <entry.tex> [<entry.tex> ...]

    Metadata only: page count, error lines, missing characters, overfull boxes,
    cite commands and bibitems. Never prints document text.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for entry in argv:
        for key, val in status(entry).items():
            print(f"  {key:<18} {val}")
        print("-" * 40)
    return 0


# ---- page_extent_probe (from page_extent_probe.py) ----
GATE_MARGIN = 69.0


def probe(path: Path) -> list[str]:
    doc = fitz.open(path)
    rows: list[str] = []
    for index, page in enumerate(doc):
        height = page.rect.height
        blocks = [b for b in page.get_text("blocks") if b[4].strip()]
        low = [b for b in blocks if b[3] > height - GATE_MARGIN - 30]
        # The footer is the lowest block on the page; body is everything else.
        footer_bottom = max((b[3] for b in blocks), default=0.0)
        footer_top = min((b[1] for b in blocks if b[3] == footer_bottom), default=0.0)
        body_bottom = max(
            (b[3] for b in blocks if b[3] < footer_bottom - 1), default=0.0
        )
        rows.append(
            f"p{index + 1} h={height:.0f} gate={height - GATE_MARGIN:.0f} "
            f"body_bottom={body_bottom:.1f} footer_top={footer_top:.1f} "
            f"footer_bottom={footer_bottom:.1f} gap={footer_top - body_bottom:.1f} "
            f"low_blocks={len(low)}"
        )
    return rows


def page_extent_probe(argv: list[str]) -> int:
    """Report lowest text extents per page (metadata only).

    Usage: page_extent_probe <pdf> [<pdf> ...]

    For each page: the page height, the lowest text-block bottom in the body
    region, the bottom of the footer line (page number), and the gap between them.
    The tool gate treats text lower than (page height - 69pt) as overflow.
    """
    for name in argv:
        print(Path(name).parent.name + "/" + Path(name).name)
        print("\n".join(probe(Path(name))))
    return 0


TOOLS = {
    "log_scan": log_scan,
    "build_status": build_status,
    "page_extent_probe": page_extent_probe,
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
