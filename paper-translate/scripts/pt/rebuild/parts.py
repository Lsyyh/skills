"""Part-based rebuild of a LaTeX baseline from the pages of a PDF.

Usage:
    pt/rebuild/parts.py test <paper_dir> <part> [--no-render]
    pt/rebuild/parts.py cat <paper_dir> <part>
    pt/rebuild/parts.py assemble <paper_dir>
    pt/rebuild/parts.py completeness <paper_dir> [--tex <file>] [--pages A-B]
    pt/rebuild/parts.py zh-split <paper_dir>
    pt/rebuild/parts.py zh-splice <paper_dir>
    pt/rebuild/parts.py zh-check <paper_dir> <zh_part>
    pt/rebuild/parts.py test-zh <paper_dir> <zh_part> [--no-render]
    pt/rebuild/parts.py clean <paper_dir>

Layout of <paper_dir>:
    en/preamble.tex      everything before \\begin{document}, documentclass first
    _work/part<N>.tex    body-only LaTeX for a page range: the first line is
                         "%% pagebreak: src pA" and every further source page
                         begins with the same kind of marker line
    _work/pages/pNN.txt  text layer of source page N
    _work/page_order.json  optional, for a scan bound out of order: the source
                         pages in reading order; the pagebreak markers of the
                         parts must then follow this list instead of increasing

test          write en/test_<part>.tex (the preamble plus \\input of the part),
              compile it with latexmk -pdf in en/, and render the pages of the
              result to _work/test/<part>/pN.png at 100 dpi.
cat           join the chunks _work/<part>.<NN>.tex (in NN order) into
              _work/<part>.tex.
assemble      join the parts in order into en/main.tex, drop the test entries,
              compile, and print the log counts.
completeness  per source page: words of the text layer against words of the
              LaTeX between its pagebreak markers (counts and ratios only).
zh-split      cut the body of zh/main.tex at its "%% ---- part N" separator
              lines into _work/zh_part<N>.tex; head and tail are kept in
              _work/zh_head.tex and _work/zh_tail.tex.
zh-splice     rebuild zh/main.tex from the translated parts, joining parts the
              way the English ones were joined, and compare each one with its
              en part (cite keys, labels, refs, environments, includegraphics
              arguments, brace balance, math delimiters).
zh-check      the same comparison for one _work/zh_part<N>.tex, nothing written.
test-zh       compile _work/zh_part<N>.tex alone with XeLaTeX, under the head
              of the zh entry, and render to _work/test_zh/<part>/.
clean         remove the test entries and their build files from en/ and zh/.
A part that ends in the middle of a paragraph ends with the line
"%% continues in next part", and the next part then carries the line
"%% continuation from previous part" right after its pagebreak marker; the
two are joined without a paragraph break. Nothing but counts, page numbers and
file names is printed.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import fitz

MARK_RE = re.compile(r"^%%\s*pagebreak:\s*src p(\d+)\s*$")
SEP_RE = re.compile(
    r"^%% ---- part (\d+): src pages (\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*) ----$"
)
CONT_END = "%% continues in next part"
CONT_START = "%% continuation from previous part"
BEGIN_DOCUMENT = r"\begin{document}"
END_DOCUMENT = r"\end{document}"
INPUT_PART_FMT = r"\input{{../_work/{part}.tex}}"
LOG_PAGES_RE = re.compile(r"Output written on \S+ \((\d+) pages?")
OVERFULL_RE = re.compile(r"Overfull \\[hv]box \((\d+(?:\.\d+)?)pt")
UNDEFINED_RE = re.compile(r"(?:Citation|Reference) `[^']*' on page \d+ undefined")
COMMENT_RE = re.compile(r"(?<!\\)%.*$")
CITE_RE = re.compile(r"cite[pt]?(?:\[[^\]]*\])?\{([^}]*)\}")
DROP_CMD_RE = re.compile(
    r"\\(?:includegraphics|label|bibitem|nocite|index|vspace|hspace|setlength"
    r"|addtolength)(?:\[[^\]]*\])?(?:\{[^{}]*\})?"
)
BIB_ENV_RE = re.compile(r"\\begin\{thebibliography\}(?:\{[^{}]*\})?")
CMD_BRACE_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?\{([^{}]*)\}")
CMD_RE = re.compile(r"\\[a-zA-Z]+\*?")
STRUCT_PATTERNS = {
    "label": r"\\label\{([^}]*)\}",
    "ref": r"\\(?:ref|eqref|pageref|autoref|cref|Cref)\{([^}]*)\}",
    "env": r"\\(?:begin|end)\{([^}]*)\}",
    "graphics": r"\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}",
}
BUILD_SUFFIXES = (
    ".aux",
    ".log",
    ".out",
    ".pdf",
    ".fls",
    ".fdb_latexmk",
    ".xdv",
    ".bbl",
    ".blg",
)
LOW_RATIO, HIGH_RATIO = 0.85, 1.25
TEST_DPI = 100


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def read_lines(path: Path) -> list[str]:
    return read_text(path).split("\n")


def write_lf(path: Path, text: str) -> None:
    """Write UTF-8 with LF line endings, whatever the platform default is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def part_files(paper: Path, prefix: str) -> list[tuple[int, Path]]:
    """(number, path) of _work/<prefix><N>.tex in numeric order."""
    found = []
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)\.tex$")
    for path in (paper / "_work").glob(prefix + "*.tex"):
        match = pattern.match(path.name)
        if match:
            found.append((int(match.group(1)), path))
    return sorted(found)


def strip_blank(lines: list[str]) -> list[str]:
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return lines[start:end]


def marker_pages(lines: list[str]) -> list[int]:
    pages = []
    for line in lines:
        match = MARK_RE.match(line.strip())
        if match:
            pages.append(int(match.group(1)))
    return pages


def run_latexmk(entry: Path, engine: str) -> dict[str, object]:
    log = entry.with_suffix(".log")
    if log.exists():
        log.unlink()
    command = [
        "latexmk",
        "-" + engine,
        "-interaction=nonstopmode",
        "-g",
        "-cd",
        str(entry),
    ]
    try:
        subprocess.run(command, capture_output=True, timeout=1800, check=False)
    except FileNotFoundError:
        return {"error": "latexmk not found"}
    except subprocess.TimeoutExpired:
        return {"error": "latexmk timed out"}
    if not log.exists():
        return {"error": "compile produced no log"}
    text = log.read_text(encoding="utf-8", errors="replace")
    pages = LOG_PAGES_RE.search(text)
    overfull = [float(value) for value in OVERFULL_RE.findall(text)]
    return {
        "pages": int(pages.group(1)) if pages else 0,
        "errors": sum(1 for line in text.splitlines() if line.startswith("!")),
        "missing": text.count("Missing character"),
        "undefined": len(UNDEFINED_RE.findall(text)),
        "overfull": len(overfull),
        "overfull5": sum(1 for value in overfull if value > 5),
        "maxOverfull": max(overfull) if overfull else 0.0,
    }


def render_pages(pdf: Path, out_dir: Path, dpi: int) -> int:
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    with fitz.open(pdf) as doc:
        for index, page in enumerate(doc):
            page.get_pixmap(dpi=dpi).save(str(out_dir / f"p{index + 1:02d}.png"))
        return doc.page_count


def clean_tests(paper: Path) -> int:
    """Remove test_*.tex entries and their build files; returns the file count."""
    removed = 0
    for side in ("en", "zh"):
        for entry in (paper / side).glob("test_*.tex"):
            for suffix in BUILD_SUFFIXES:
                build = entry.with_suffix(suffix)
                if build.exists():
                    build.unlink()
                    removed += 1
            entry.unlink()
            removed += 1
    return removed


def entry_head(paper: Path, side: str) -> str:
    """Everything up to and including \\begin{document} of the side's entry."""
    if side == "en":
        preamble = read_text(paper / "en" / "preamble.tex").rstrip("\n")
        return preamble + "\n\n" + BEGIN_DOCUMENT + "\n"
    lines = read_lines(paper / "zh" / "main.tex")
    end = next(i for i, line in enumerate(lines) if line.strip() == BEGIN_DOCUMENT)
    return "\n".join(lines[: end + 1]) + "\n"


def test_part(paper: Path, side: str, part: str, render: bool) -> dict[str, object]:
    root = paper / side
    if not (paper / "_work" / (part + ".tex")).is_file():
        return {"error": f"part file not found: _work/{part}.tex"}
    head = entry_head(paper, side)
    if side == "zh" and "Chinese (XeLaTeX) support" not in head:
        return {"error": "zh entry has no Chinese support block"}
    entry = root / f"test_{part}.tex"
    write_lf(
        entry,
        head + "\n" + INPUT_PART_FMT.format(part=part) + "\n" + END_DOCUMENT + "\n",
    )
    engine = "pdf" if side == "en" else "xelatex"
    result: dict[str, object] = run_latexmk(entry, engine)
    if render and "error" not in result:
        render_dir = paper / "_work" / ("test" if side == "en" else "test_zh") / part
        result["rendered"] = render_pages(
            entry.with_suffix(".pdf"), render_dir, TEST_DPI
        )
    return result


def concatenate(paper: Path, part: str) -> dict[str, object]:
    """Join _work/<part>.<NN>.tex in NN order into _work/<part>.tex."""
    pattern = re.compile(rf"^{re.escape(part)}\.(\d+)\.tex$")
    chunks = []
    for path in (paper / "_work").glob(part + ".*.tex"):
        match = pattern.match(path.name)
        if match:
            chunks.append((int(match.group(1)), path))
    chunks.sort()
    if not chunks:
        return {"error": f"no chunks _work/{part}.<NN>.tex"}
    texts = [read_text(path).rstrip("\n") + "\n" for _number, path in chunks]
    target = paper / "_work" / (part + ".tex")
    write_lf(target, "\n".join(texts))
    return {
        "chunks": len(chunks),
        "lines": len(read_lines(target)),
        "bytes": target.stat().st_size,
    }


def boundary(lines: list[str]) -> tuple[list[str], bool, bool]:
    """The lines without their continuation markers; (lines, starts, ends)."""
    starts = len(lines) > 1 and lines[1].strip() == CONT_START
    if starts:
        lines = [lines[0]] + lines[2:]
    ends = bool(lines) and lines[-1].strip() == CONT_END
    if ends:
        lines = lines[:-1]
    return lines, starts, ends


def join_pieces(pieces: list[tuple[str, str, bool]]) -> str:
    """Join (separator, chunk, is-continuation) pieces of a body."""
    body = ""
    for head, chunk, starts in pieces:
        body = (
            body.rstrip("\n")
            + ("\n" if starts else "\n\n")
            + head
            + "\n"
            + chunk
            + "\n"
        )
    return body.lstrip("\n")


def reading_order(paper: Path) -> list[int] | None:
    """Source pages in reading order, as declared in _work/page_order.json.

    A scan whose sheets were bound out of order is transcribed in printed
    order: the file then lists the source pages as they are to be read, and the
    pagebreak markers of the parts must follow that list exactly. Without the
    file the markers must be strictly increasing."""
    path = paper / "_work" / "page_order.json"
    if not path.is_file():
        return None
    order = json.loads(read_text(path)).get("reading_order")
    if (
        not isinstance(order, list)
        or not order
        or not all(isinstance(page, int) for page in order)
        or len(set(order)) != len(order)
    ):
        raise ValueError(
            "_work/page_order.json: reading_order must be a list of distinct pages"
        )
    return order


def build_body(paper: Path) -> tuple[str, list[str], list[int], list[int]]:
    """Join the en parts; returns (body, problems, marker pages, shuffled parts)."""
    problems: list[str] = []
    shuffled: list[int] = []
    declared = reading_order(paper)
    pieces: list[tuple[str, str, bool]] = []
    previous_ends = False
    last_page = 0
    all_pages: list[int] = []
    for number, path in part_files(paper, "part"):
        lines = strip_blank(read_lines(path))
        if not lines or not MARK_RE.match(lines[0].strip()):
            problems.append(f"part {number}: first line is not a pagebreak marker")
            continue
        pages = marker_pages(lines)
        consecutive = pages == list(range(pages[0], pages[-1] + 1))
        if len(set(pages)) != len(pages):
            problems.append(f"part {number}: duplicate page markers")
        elif not consecutive and declared is None:
            problems.append(f"part {number}: page markers not strictly increasing")
        if pages[0] <= last_page and declared is None:
            problems.append(f"part {number}: page markers not strictly increasing")
        if not consecutive:
            shuffled.append(number)
        last_page = pages[-1]
        all_pages.extend(pages)
        lines, starts, ends = boundary(lines)
        if starts != previous_ends:
            problems.append(
                f"part {number}: continuation markers do not pair "
                f"(start={starts}, previous end={previous_ends})"
            )
        label = (
            f"{pages[0]}-{pages[-1]}"
            if consecutive
            else ",".join(str(page) for page in pages)
        )
        head = f"%% ---- part {number}: src pages {label} ----"
        pieces.append((head, "\n".join(lines).strip("\n"), starts))
        previous_ends = ends
    if declared is not None and all_pages != declared[: len(all_pages)]:
        problems.append("page markers do not follow _work/page_order.json")
    return join_pieces(pieces), problems, all_pages, shuffled


def assemble(paper: Path) -> dict[str, object]:
    body, problems, pages, shuffled = build_body(paper)
    main = paper / "en" / "main.tex"
    last_page = pages[-1] if pages else 0
    result: dict[str, object] = {
        "parts": len(part_files(paper, "part")),
        "markerPages": len(pages),
        "firstMarker": pages[0] if pages else 0,
        "lastMarker": last_page,
        "missingMarkers": sorted(set(range(1, last_page + 1)) - set(pages)),
        "shuffledParts": shuffled,
        "problems": problems,
    }
    if problems:
        return result
    head = read_text(paper / "en" / "preamble.tex").rstrip("\n")
    write_lf(main, head + "\n\n" + BEGIN_DOCUMENT + "\n\n" + body + END_DOCUMENT + "\n")
    result["mainLines"] = len(read_lines(main))
    result["removedTestFiles"] = clean_tests(paper)
    result.update(run_latexmk(main, "pdf"))
    return result


def detex(text: str) -> str:
    text = "\n".join(COMMENT_RE.sub("", line) for line in text.split("\n"))
    text = DROP_CMD_RE.sub(" ", text)
    text = CITE_RE.sub(lambda m: " ".join("K" for _ in m.group(1).split(",")), text)
    text = BIB_ENV_RE.sub(" ", text)
    for _ in range(5):
        replaced = CMD_BRACE_RE.sub(r"\1", text)
        if replaced == text:
            break
        text = replaced
    text = CMD_RE.sub(" ", text)
    for token in ("{", "}", "~", "``", "''"):
        text = text.replace(token, " ")
    return text


def words(text: str) -> list[str]:
    return [token for token in text.split() if re.search(r"[A-Za-z0-9]", token)]


def completeness(
    paper: Path, tex_path: Path, first: int, last: int
) -> dict[str, object]:
    bags: dict[int, list[str]] = defaultdict(list)
    current = 0
    for line in read_lines(tex_path):
        match = MARK_RE.match(line.strip())
        if match:
            current = int(match.group(1))
        if current:
            bags[current].append(line)
    rows = []
    for page in sorted(bags):
        if page < first or (last and page > last):
            continue
        source = paper / "_work" / "pages" / f"p{page:02d}.txt"
        n_source = len(words(read_text(source))) if source.exists() else 0
        n_tex = len(words(detex("\n".join(bags[page]))))
        ratio = n_tex / n_source if n_source else 0.0
        rows.append(
            {
                "page": page,
                "src": n_source,
                "tex": n_tex,
                "ratio": round(ratio, 2),
                "flag": bool(n_source) and not LOW_RATIO <= ratio <= HIGH_RATIO,
            }
        )
    for row in rows:
        print(
            f"p{row['page']:02d} src={row['src']:5d} tex={row['tex']:5d} "
            f"ratio={row['ratio']:5.2f}{'  <-- CHECK' if row['flag'] else ''}"
        )
    total_source = sum(row["src"] for row in rows)
    total_tex = sum(row["tex"] for row in rows)
    flagged = [row["page"] for row in rows if row["flag"]]
    total_ratio = round(total_tex / total_source, 3) if total_source else "-"
    print(
        f"pages={len(rows)} src_words={total_source} tex_words={total_tex} "
        f"ratio={total_ratio} flagged={flagged}"
    )
    return {"flagged": flagged}


def without_comments(text: str) -> str:
    return "\n".join(COMMENT_RE.sub("", line) for line in text.split("\n"))


def structure(text: str) -> dict[str, object]:
    """What a translation must keep, as ordered sequences and two balances."""
    body = without_comments(text)
    groups = CITE_RE.findall(body)
    cites = [key.strip() for group in groups for key in group.split(",") if key.strip()]
    result: dict[str, object] = {"cite": cites}
    for name, pattern in STRUCT_PATTERNS.items():
        result[name] = re.findall(pattern, body)
    result["braceDepth"] = body.count("{") - body.count("}")
    result["mathDelims"] = len(re.findall(r"(?<!\\)\$", body))
    return result


def compare_structure(en_text: str, zh_text: str) -> list[str]:
    """Names of the structure items in which zh differs from en, with sizes."""
    en_structure = structure(en_text)
    zh_structure = structure(zh_text)
    failed = []
    for key, value in en_structure.items():
        other = zh_structure[key]
        if isinstance(value, list):
            if value != other:
                failed.append(f"{key}({len(value)}/{len(other)})")
        elif value != other:
            failed.append(f"{key}({value}/{other})")
    return failed


def zh_check(paper: Path, part: str) -> dict[str, object]:
    """Compare _work/zh_part<N>.tex with the en part of the same number."""
    number = int(re.search(r"\d+", part).group(0))
    en_parts = dict(part_files(paper, "part"))
    zh_path = paper / "_work" / (part + ".tex")
    if number not in en_parts or not zh_path.is_file():
        return {"error": f"part not found: {part}"}
    failed = compare_structure(read_text(en_parts[number]), read_text(zh_path))
    return {"part": number, "failed": failed}


def en_continuations(paper: Path) -> dict[int, bool]:
    """Part number -> whether the English part continues the previous one."""
    result = {}
    for number, path in part_files(paper, "part"):
        lines = strip_blank(read_lines(path))
        result[number] = len(lines) > 1 and lines[1].strip() == CONT_START
    return result


def zh_split(paper: Path) -> dict[str, object]:
    entry = paper / "zh" / "main.tex"
    lines = read_lines(entry)
    starts = [i for i, line in enumerate(lines) if SEP_RE.match(line.strip())]
    if not starts:
        return {"error": "no part separators in zh entry"}
    end = max(i for i, line in enumerate(lines) if line.strip() == END_DOCUMENT)
    work = paper / "_work"
    write_lf(work / "zh_head.tex", "\n".join(lines[: starts[0]]) + "\n")
    write_lf(work / "zh_tail.tex", "\n".join(lines[end:]) + "\n")
    bounds = starts + [end]
    written = []
    for index, start in enumerate(starts):
        segment = strip_blank(lines[start + 1 : bounds[index + 1]])
        target = work / f"zh_part{index + 1}.tex"
        write_lf(target, "\n".join(segment) + "\n")
        written.append(
            {"file": target.name, "lines": len(segment), "separator": lines[start]}
        )
    write_lf(work / "zh_parts.json", json.dumps(written, indent=1) + "\n")
    return {"parts": len(written), "lines": [item["lines"] for item in written]}


def zh_splice(paper: Path) -> dict[str, object]:
    work = paper / "_work"
    manifest = json.loads(read_text(work / "zh_parts.json"))
    head = read_text(work / "zh_head.tex")
    tail = read_text(work / "zh_tail.tex")
    en_parts = dict(part_files(paper, "part"))
    continuations = en_continuations(paper)
    pieces: list[tuple[str, str, bool]] = []
    failed_parts = []
    for item in manifest:
        number = int(re.search(r"\d+", item["file"]).group(0))
        chunk = "\n".join(strip_blank(read_lines(work / item["file"])))
        failed = []
        if number in en_parts:
            failed = compare_structure(read_text(en_parts[number]), chunk)
        if failed:
            failed_parts.append(number)
        status = "ok" if not failed else "DIFF " + " ".join(failed)
        print(f"zh_part{number} lines={chunk.count(chr(10)) + 1} {status}")
        pieces.append((item["separator"], chunk, continuations.get(number, False)))
    entry = paper / "zh" / "main.tex"
    body = join_pieces(pieces).rstrip("\n")
    spliced = head.rstrip("\n") + "\n" + body + "\n\n" + tail.lstrip("\n")
    write_lf(entry, spliced)
    return {
        "parts": len(manifest),
        "failedParts": failed_parts,
        "mainLines": len(read_lines(entry)),
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "command",
        choices=[
            "test",
            "cat",
            "assemble",
            "completeness",
            "zh-split",
            "zh-splice",
            "zh-check",
            "test-zh",
            "clean",
        ],
    )
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("part", nargs="?", default="")
    parser.add_argument("--no-render", action="store_true")
    parser.add_argument("--tex", type=Path, default=None)
    parser.add_argument("--pages", default="")
    options = parser.parse_args()
    paper = options.paper_dir.resolve()
    if options.command in ("test", "test-zh"):
        side = "en" if options.command == "test" else "zh"
        result = test_part(paper, side, options.part, not options.no_render)
    elif options.command == "cat":
        result = concatenate(paper, options.part)
    elif options.command == "assemble":
        result = assemble(paper)
    elif options.command == "completeness":
        first, last = 1, 0
        if options.pages:
            bounds = options.pages.split("-")
            first, last = int(bounds[0]), int(bounds[-1])
        tex = options.tex or paper / "en" / "main.tex"
        result = completeness(paper, tex.resolve(), first, last)
    elif options.command == "zh-split":
        result = zh_split(paper)
    elif options.command == "zh-splice":
        result = zh_splice(paper)
    elif options.command == "zh-check":
        result = zh_check(paper, options.part)
    else:
        result = {"removed": clean_tests(paper)}
    print(json.dumps(result, ensure_ascii=False))
    failed = bool(
        result.get("error")
        or result.get("problems")
        or result.get("failedParts")
        or result.get("failed")
        or result.get("errors")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
