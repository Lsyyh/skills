"""Render PDF pages to PNG and watch translation output for stalls.

Usage: python -I -X utf8 pt/render.py <tool> [args...]
Tools:
    render_pages    Render PDF pages to PNG for the visual judges (names and pixel sizes only).
    watch           Watch the files a translation subagent writes; exit 3 when they stall.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import fitz

try:
    import setproctitle
except ImportError:
    setproctitle = None


# ---- render_pages (from qa/render_pages.py) ----
def default_out(pdf: Path) -> Path:
    if pdf.parent.name in {"zh", "en"}:
        return pdf.parent.parent / "_work" / "judge"
    raise SystemExit("PDF is not under <paper>/zh or <paper>/en; pass --out <dir>")


def render_pages(argv: list[str]) -> int:
    """Render PDF pages to PNG for the visual judges (file names and pixel sizes only).

    Usage: render_pages <pdf> <prefix> <dpi> [--out <dir>] [<first> <last>]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="render_pages.py")
    parser.add_argument("pdf")
    parser.add_argument("prefix")
    parser.add_argument("dpi", type=float)
    parser.add_argument("first", nargs="?", type=int)
    parser.add_argument("last", nargs="?", type=int)
    parser.add_argument("--out", help="output directory (default <paper>/_work/judge)")
    args = parser.parse_args(argv)
    pdf = Path(args.pdf)
    out_dir = Path(args.out) if args.out else default_out(pdf)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf))
    first = args.first or 1
    last = args.last or len(doc)
    zoom = args.dpi / 72.0
    for number in range(first, last + 1):
        pix = doc[number - 1].get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        target = out_dir / f"{args.prefix}_p{number:02d}.png"
        pix.save(str(target))
        print(target.name, pix.width, pix.height)
    return 0


# ---- watch (from qa/watch.py) ----
DEFAULT_PATTERNS = (
    "zh/main.tex",
    "_work/zh_t*.tex",
    "_work/zh_part*.tex",
    "_work/part*.tex",
    "_work/glossary*.md",
)


def snapshot(paper: Path, patterns: tuple[str, ...]) -> dict:
    rows = {}
    for pattern in patterns:
        for path in sorted(paper.glob(pattern)):
            raw = path.read_bytes()
            rows[path.relative_to(paper).as_posix()] = (raw.count(b"\n"), len(raw))
    return rows


def round_up(moment: datetime) -> datetime:
    moment = moment.replace(second=0, microsecond=0)
    return moment + timedelta(minutes=-(moment.minute % 10) + 10)


def watch(argv: list[str]) -> int:
    """Watch the files a translation subagent writes; exit with 3 when they all stall.

    Usage: watch <paper_dir> [--patterns <glob>,...] [--stall-min N] [--max-min N]
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="watch.py")
    parser.add_argument("paper_dir")
    parser.add_argument(
        "--patterns", help="comma-separated globs relative to the paper directory"
    )
    parser.add_argument(
        "--stall-min", type=float, default=12.0, help="exit 3 after this pause"
    )
    parser.add_argument(
        "--max-min", type=float, default=120.0, help="exit 0 after this duration"
    )
    args = parser.parse_args(argv)
    patterns = (
        tuple(item.strip() for item in args.patterns.split(","))
        if args.patterns
        else DEFAULT_PATTERNS
    )
    paper = Path(args.paper_dir)
    limit = args.max_min * 60
    stall = args.stall_min * 60
    if setproctitle is not None:
        setproctitle.setproctitle(
            f"pt_watch_{round_up(datetime.now().astimezone() + timedelta(seconds=limit)):%Y%m%d_%H%M}"
        )
    began = time.time()
    last_change = began
    previous = snapshot(paper, patterns)
    if not previous:
        print(f"WATCH EMPTY: no file matches {patterns}", flush=True)
        return 2
    while time.time() - began < limit:
        time.sleep(60)
        rows = snapshot(paper, patterns)
        if rows != previous:
            previous = rows
            last_change = time.time()
        idle = int(time.time() - last_change)
        print(
            time.strftime("%H:%M:%S"),
            f"since_change_s={idle}",
            " ".join(
                f"{name}:{lines}L/{size}B" for name, (lines, size) in rows.items()
            ),
            flush=True,
        )
        if time.time() - last_change > stall:
            print(
                f"STALL: no watched file changed for {idle} s",
                flush=True,
            )
            return 3
    print("WATCH TIMEOUT", flush=True)
    return 0


TOOLS = {"render_pages": render_pages, "watch": watch}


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
