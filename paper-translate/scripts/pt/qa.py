"""QA gates and batch bookkeeping for the paper translation pipeline.

Usage: python -I -X utf8 pt/qa.py <tool> [args...]
Tools:
    wf_paper_qa     Deterministic QA gate: recompile zh, compare with en, render pages.
    qa_summary      Summarise the wf_paper_qa JSON line as counts; keep the full line in a file.
    qa_keys         Print the keys of a QA JSON line; text-carrying values appear as lengths only.
    board_update    Maintain the temporary markdown task board for a translation batch.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import fitz

# ---- wf_paper_qa (from wf_paper_qa.py) ----
BAD_PUNCT = "），。、；：！？」』%]"
CITE_RE = re.compile(r"cite[pt]?(?:\[[^\]]*\])?\{([^}]*)\}")
INPUT_RE = re.compile(r"\\(?:input|include)\{([^}]*)\}")
COMMENT_RE = re.compile(r"(?<!\\)%.*")
# Files with this basename prefix are zh-only attachments (e.g. a compiled-in
# review form), not part of the paper proper: excluded from en/zh parity.
APPENDIX_PREFIX = "review_appendix"
LOG_PAGES_RE = re.compile(r"Output written on \S+ \((\d+) pages?")
STRUCT_KEYS = (
    "\\section{",
    "\\section*{",
    "\\subsection{",
    "\\subsubsection{",
    "\\begin{figure}",
    "\\begin{table}",
    "\\begin{equation",
    "\\bibitem",
)


def read_text(path):
    return open(path, encoding="utf-8", errors="replace").read()


def strip_comments(text):
    return COMMENT_RE.sub("", text)


def find_entry(root):
    main = os.path.join(root, "main.tex")
    if os.path.exists(main):
        return main
    for dirpath, _dirs, files in os.walk(root):
        for name in sorted(files):
            if not name.endswith(".tex"):
                continue
            path = os.path.join(dirpath, name)
            head = read_text(path)[:8000]
            if "\\documentclass" in head and "\\begin{document}" in head:
                return path
    return None


def collect_sources(entry_path):
    """Entry text plus every input/include target, recursively, plus the bbl."""
    seen = set()
    texts = []
    primary = os.path.dirname(os.path.abspath(entry_path))
    search_dirs = [primary, os.path.dirname(primary)]

    def walk(path):
        real = os.path.realpath(path)
        if real in seen:
            return
        seen.add(real)
        text = read_text(path)
        texts.append(text)
        for target in INPUT_RE.findall(strip_comments(text)):
            base = target if target.endswith(".tex") else target + ".tex"
            if os.path.splitext(os.path.basename(target))[0].startswith(
                APPENDIX_PREFIX
            ):
                continue
            found = None
            for directory in search_dirs:
                for cand in (
                    os.path.join(directory, base),
                    os.path.join(directory, target),
                ):
                    if os.path.exists(cand):
                        found = cand
                        break
                if found:
                    break
            if found:
                walk(found)

    walk(entry_path)
    bbl = entry_path[:-4] + ".bbl"
    if os.path.exists(bbl):
        texts.append(read_text(bbl))
    return "\n".join(texts)


def cite_keys(text):
    keys = []
    for match in CITE_RE.finditer(text):
        for key in match.group(1).split(","):
            key = key.strip()
            if key:
                keys.append(key)
    return keys


def structure_counts(text):
    return {key: text.count(key) for key in STRUCT_KEYS}


def compile_entry(entry_path):
    log_path = entry_path[:-4] + ".log"
    if os.path.exists(log_path):
        os.remove(log_path)
    try:
        subprocess.run(
            [
                "latexmk",
                "-xelatex",
                "-interaction=nonstopmode",
                "-g",
                "-cd",
                entry_path,
            ],
            capture_output=True,
            timeout=1200,
            check=False,
        )
    except FileNotFoundError:
        return "latexmk not found on PATH"
    except subprocess.TimeoutExpired:
        return "latexmk timed out"
    if not os.path.exists(log_path):
        return "compile produced no log"
    return ""


def parse_log(log_path):
    text = read_text(log_path)
    pages_match = LOG_PAGES_RE.search(text)
    return {
        "pages": int(pages_match.group(1)) if pages_match else 0,
        "errors": sum(1 for line in text.splitlines() if line.startswith("!")),
        "missing": text.count("Missing character"),
    }


def punct_scan(pdf_path):
    hits = []
    doc = fitz.open(pdf_path)
    for pno, page in enumerate(doc):
        for block in page.get_text("dict").get("blocks", []):
            for line in block.get("lines", []):
                text = "".join(span.get("text", "") for span in line.get("spans", []))
                stripped = text.lstrip()
                if stripped and stripped[0] in BAD_PUNCT:
                    hits.append(
                        {
                            "page": pno + 1,
                            "x": round(line["bbox"][0], 1),
                            "y": round(line["bbox"][1], 1),
                            "char": stripped[0],
                        }
                    )
    doc.close()
    return hits


def extent_scan(pdf_path):
    over = []
    doc = fitz.open(pdf_path)
    for pno, page in enumerate(doc):
        limit = page.rect.height - 69.0
        folio_zone = page.rect.height - 92.0
        worst = 0.0
        for block in page.get_text("blocks"):
            x0, y0, x1, y1 = block[0], block[1], block[2], block[3]
            if (x1 - x0) < 40 and (y1 - y0) < 15 and y0 > folio_zone:
                continue
            worst = max(worst, y1)
        if worst > limit:
            over.append(pno + 1)
    doc.close()
    return over


def is_bold(span):
    name = (span.get("font") or "").split("+")[-1].lower()
    return "bold" in name or name.startswith("simhei")


def orphan_scan(pdf_path):
    """Pages whose last body line is a short bold line: a stranded heading.

    A heading (bold Latin, or SimHei for bold Chinese under ctex) that ends a
    page has lost its text to the next page. Lines of a table row share a
    baseline, so all lines at the bottom edge must be bold to count.
    """
    over = []
    doc = fitz.open(pdf_path)
    for pno, page in enumerate(doc):
        lines = []
        for block in page.get_text("dict").get("blocks", []):
            for line in block.get("lines", []):
                if line["bbox"][1] <= page.rect.height - 92:
                    lines.append(line)
        if not lines:
            continue
        lowest = max(lines, key=lambda ln: ln["bbox"][3])
        # Every line sharing the lowest line's band: a CJK cell of a table row
        # has a taller box than its Latin neighbour on the same baseline.
        last = [ln for ln in lines if ln["bbox"][3] > lowest["bbox"][1]]
        spans = [sp for ln in last for sp in ln["spans"] if sp.get("text", "").strip()]
        text = "".join(sp["text"] for sp in spans).strip()
        if text and len(text) <= 60 and all(is_bold(sp) for sp in spans):
            over.append(pno + 1)
    doc.close()
    return over


def render_and_diff(pdf_path, zh_root):
    fresh = os.path.join(zh_root, "render_new")
    current = os.path.join(zh_root, "render")
    previous = os.path.join(zh_root, "render_prev")
    shutil.rmtree(fresh, ignore_errors=True)
    os.makedirs(fresh)
    doc = fitz.open(pdf_path)
    count = len(doc)
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=150)
        pix.save(os.path.join(fresh, f"p{i + 1:02d}.png"))
    doc.close()

    def digest(path):
        with open(path, "rb") as handle:
            return hashlib.md5(handle.read()).hexdigest()

    changed_all = not os.path.isdir(previous)
    changed = []
    if not changed_all:
        for i in range(1, count + 1):
            name = f"p{i:02d}.png"
            new_path = os.path.join(fresh, name)
            old_path = os.path.join(previous, name)
            if not os.path.exists(old_path) or digest(new_path) != digest(old_path):
                changed.append(i)
    shutil.rmtree(previous, ignore_errors=True)
    if os.path.isdir(current):
        os.rename(current, previous)
    os.rename(fresh, current)
    return {
        "rendered": count,
        "changedAll": changed_all,
        "changedPages": None if changed_all else changed,
    }


def md5_of(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def run(paper_dir, mode):
    result = {"mode": mode, "paper": os.path.basename(paper_dir), "ok": False}
    en_root = os.path.join(paper_dir, "en")
    zh_root = os.path.join(paper_dir, "zh")
    if not os.path.isdir(en_root) or not os.path.isdir(zh_root):
        result["error"] = "missing en/ or zh/ under " + paper_dir
        return result
    entry_en = find_entry(en_root)
    entry_zh = find_entry(zh_root)
    if not entry_en or not entry_zh:
        result["error"] = "entry tex not found"
        return result
    result["entry"] = os.path.basename(entry_zh)

    compile_error = compile_entry(entry_zh)
    if compile_error:
        result["error"] = compile_error
        return result
    log_stats = parse_log(entry_zh[:-4] + ".log")
    result.update(log_stats)

    en_text = collect_sources(entry_en)
    zh_text = collect_sources(entry_zh)
    en_keys = cite_keys(en_text)
    zh_keys = cite_keys(zh_text)
    result["cite"] = {
        "en": len(en_keys),
        "zh": len(zh_keys),
        "identical": en_keys == zh_keys,
    }
    en_struct = structure_counts(en_text)
    zh_struct = structure_counts(zh_text)
    result["structure"] = {key: [en_struct[key], zh_struct[key]] for key in STRUCT_KEYS}
    result["structureEqual"] = en_struct == zh_struct

    pdf_path = entry_zh[:-4] + ".pdf"
    if not os.path.exists(pdf_path):
        result["error"] = "zh pdf missing after compile"
        return result
    result["punctHits"] = punct_scan(pdf_path)
    result["overPages"] = extent_scan(pdf_path)
    result["orphanPages"] = orphan_scan(pdf_path)
    result.update(render_and_diff(pdf_path, zh_root))

    gates = (
        log_stats["errors"] == 0
        and log_stats["missing"] == 0
        and result["cite"]["identical"]
        and result["structureEqual"]
        and not result["punctHits"]
        and not result["overPages"]
        and not result["orphanPages"]
    )
    result["ok"] = gates

    if mode == "deliver":
        if not gates:
            return result
        paper_id = result["paper"]
        dst = os.path.join(os.path.dirname(paper_dir), paper_id + "_zh.pdf")
        shutil.copyfile(pdf_path, dst)
        result["delivered"] = True
        result["path"] = os.path.relpath(dst, os.getcwd()).replace(os.sep, "/")
        result["md5"] = md5_of(dst)
        result["md5Match"] = md5_of(pdf_path) == result["md5"]
        result["ok"] = bool(result["md5Match"])
    return result


def wf_paper_qa(argv: list[str]) -> int:
    """Deterministic QA gate for the arXiv paper translation pipeline.

    Usage: wf_paper_qa <paper_dir> check | deliver

    <paper_dir> is a workspace-relative directory (e.g. translations/2501.00001)
    containing en/ (English baseline) and zh/ (Chinese translation).

    check    recompiles the zh entry with latexmk -xelatex, parses the compile log,
             compares cite-key sequences and structure counts against the en side
             (inputs whose basename starts with "review_appendix" are skipped, so a
             zh-only attachment does not count as a structural difference),
             scans the rendered PDF for line-start closing punctuation, for text
             beyond the text area and for a page that ends on a short bold line (a
             stranded heading), renders every page to PNG at 150 dpi and reports
             which pages changed since the previous render.
    deliver  runs the same gates; when they all pass, copies the zh PDF to
             translations/<id>_zh.pdf (next to <paper_dir>) and reports md5.

    Prints exactly one JSON object (UTF-8) on stdout. Exit code 0 iff all gates
    pass (and, in deliver mode, the copy succeeded).
    """
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except OSError as exc:
            print(f"utf-8 stdout reconfigure skipped: {exc}", file=sys.stderr)
    if len(argv) != 2 or argv[1] not in ("check", "deliver"):
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "usage: wf_paper_qa.py <paper_dir> check|deliver",
                }
            )
        )
        return 1
    paper_dir = os.path.abspath(argv[0])
    if not os.path.isdir(paper_dir):
        print(json.dumps({"ok": False, "error": "paper dir not found: " + paper_dir}))
        return 1
    payload = run(paper_dir, argv[1])
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok") else 1


# ---- qa_summary (from pdf_rebuild/qa_summary.py) ----
def qa_summary(argv: list[str]) -> int:
    """Summarise the JSON line of wf_paper_qa on stdout as counts; keep the full line in a file.

    Usage: qa_summary <paper_dir> [--tag NAME]

    Prints: ok, entry, pages, errors, missing, citation counts, structureEqual, the
    number of punctuation hits, the overfull / orphan page numbers, rendered. The
    complete JSON goes to <paper_dir>/_work/qa/<tag>.json (default tag: last).
    """
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=qa_summary.__doc__)
    parser.add_argument("paper_dir", type=Path)
    parser.add_argument("--tag", default="last")
    options = parser.parse_args(argv)
    raw = sys.stdin.read().strip().split("\n")[-1]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(f"qa output is not JSON ({len(raw)} chars)")
        return 2
    target = options.paper_dir / "_work" / "qa" / (options.tag + ".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    cite = data.get("cite", {})
    summary = {
        "ok": data.get("ok"),
        "pages": data.get("pages"),
        "errors": data.get("errors"),
        "missing": data.get("missing"),
        "cite": [cite.get("en"), cite.get("zh"), cite.get("identical")],
        "structureEqual": data.get("structureEqual"),
        "punctHits": len(data.get("punctHits", [])),
        "overPages": data.get("overPages"),
        "orphanPages": data.get("orphanPages"),
        "rendered": data.get("rendered"),
        "changedPages": (
            None
            if data.get("changedPages") is None
            else len(data.get("changedPages", []))
        ),
        "keys": sorted(
            key
            for key in data
            if key
            not in {
                "ok",
                "entry",
                "pages",
                "errors",
                "missing",
                "cite",
                "structure",
                "structureEqual",
                "punctHits",
                "overPages",
                "orphanPages",
                "rendered",
                "mode",
                "paper",
                "changedAll",
                "changedPages",
            }
        ),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


# ---- qa_keys (from qa/qa_keys.py) ----
def show(value: object) -> str:
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        if all(isinstance(item, (int, float)) or item is None for item in value):
            return repr(value)
        return f"list of {len(value)} items (text, not shown)"
    if isinstance(value, dict):
        return (
            "{" + ", ".join(f"{key}: {show(item)}" for key, item in value.items()) + "}"
        )
    return f"str of {len(value)} chars (not shown)"


def qa_keys(argv: list[str]) -> int:
    """Print the keys of a QA JSON line with their values when they carry no text.

    Usage: qa_keys <qa.json>

    Scalars, booleans and lists of numbers are printed as they are; a string or a
    list of strings is printed as its length only, so that nothing of the paper
    text reaches the orchestrator.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    raw = Path(argv[0]).read_text(encoding="utf-8").strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(
            f"not JSON: {len(raw)} chars; first char code {ord(raw[0]) if raw else None}"
        )
        return 1
    for key, value in data.items():
        print(f"{key}: {show(value)}")
    return 0


# ---- board_update (from board_update.py) ----
STAGES = [
    "fetch",
    "baseline",
    "gate",
    "scaffold",
    "translate",
    "qa",
    "visual",
    "deliver",
]
LABELS = {
    "fetch": "\u4e0b\u8f7d",
    "baseline": "\u57fa\u7ebf",
    "gate": "\u95e8\u7981",
    "scaffold": "\u811a\u624b\u67b6",
    "translate": "\u7ffb\u8bd1",
    "qa": "\u673a\u68c0",
    "visual": "\u76ee\u68c0",
    "deliver": "\u4ea4\u4ed8",
}
GLYPHS = {"pending": "⬜", "active": "🔄", "done": "✅", "fail": "❌", "skip": "➖"}


def clean(text: str) -> str:
    """Keep cell/log text on one line without markdown table breaks."""
    return text.replace("|", "/").replace("\r", " ").replace("\n", " ").strip()


def header_lines() -> list[str]:
    columns = ["#", "\u4efb\u52a1"] + [LABELS[s] for s in STAGES]
    bar = " | ".join(["---"] * len(columns))
    return [
        "| " + " | ".join(columns) + " |",
        "| " + bar + " |",
    ]


def find_row(lines: list[str], task: str) -> int:
    """Index of the row whose task cell is exactly `task` (or its title form)."""
    for index, line in enumerate(lines):
        if not line.startswith("|"):
            continue
        cells = line.split("|")
        if len(cells) < 4:
            continue
        cell = cells[2].strip()
        if cell == task or cell.startswith(task + "<br>"):
            return index
    return -1


def renumber(lines: list[str]) -> None:
    number = 0
    for index, line in enumerate(lines):
        if not line.startswith("|"):
            continue
        cells = line.split("|")
        if len(cells) < 4:
            continue
        task_cell = cells[2].strip()
        if task_cell in {"\u4efb\u52a1", "---"} or task_cell == "":
            continue
        number += 1
        cells[1] = f" {number} "
        lines[index] = "|" + "|".join(cells[1:-1]) + "|"


def board_update(argv: list[str]) -> int:
    """Maintain the temporary markdown task board for a translation batch.

    Usage: board_update --board <board.md> --task <id> [--title <display title>]
        [--stage <stage>] [--status pending|active|done|fail|skip] [--note <text>]

    The board is a markdown table with one row per paper and one column per
    pipeline stage. Rows are created on first sight (all stages pending),
    stage cells are updated in place, and every call appends a timestamped
    line to the log section. Stdout: one JSON line {ok, task, stage,
    status}. Only metadata (ids, stage names, notes) is ever written.
    """
    parser = argparse.ArgumentParser(description=board_update.__doc__)
    parser.add_argument("--board", required=True, type=Path)
    parser.add_argument("--task", required=True)
    parser.add_argument("--title", default="")
    parser.add_argument("--stage", default="", choices=[""] + STAGES)
    parser.add_argument("--status", default="done", choices=list(GLYPHS))
    parser.add_argument("--note", default="")
    options = parser.parse_args(argv)

    board = options.board.resolve()
    board.parent.mkdir(parents=True, exist_ok=True)
    if board.exists():
        lines = board.read_text(encoding="utf-8").splitlines()
    else:
        lines = [
            "# \u7ffb\u8bd1\u6279\u6b21\u4efb\u52a1\u677f（\u4e34\u65f6）",
            "",
            (
                "> \u4e32\u884c\u5904\u7406，\u4e00\u7bc7\u5b8c\u6210\u540e\u624d"
                "\u5f00\u59cb\u4e0b\u4e00\u7bc7。\u72b6\u6001：⬜ \u5f85\u529e 🔄 \u8fdb\u884c\u4e2d "
                "✅ \u5b8c\u6210 ❌ \u5931\u8d25 ➖ \u8df3\u8fc7"
            ),
            "",
            *header_lines(),
            "",
            "## \u8fd0\u884c\u8bb0\u5f55",
        ]

    row = find_row(lines, options.task)
    task_cell = options.task + ("<br>" + clean(options.title) if options.title else "")
    if row < 0:
        lines_index = None
        for index, line in enumerate(lines):
            if line.startswith("## "):
                lines_index = index
                break
        row_cells = [task_cell] + [GLYPHS["pending"]] * len(STAGES)
        new_row = "| ? | " + " | ".join(row_cells) + " |"
        if lines_index is None:
            lines.append(new_row)
            row = len(lines) - 1
        else:
            lines.insert(lines_index, new_row)
            row = lines_index
    elif options.title:
        cells = lines[row].split("|")
        cells[2] = f" {task_cell} "
        lines[row] = "|" + "|".join(cells[1:-1]) + "|"

    if options.stage:
        cells = lines[row].split("|")
        column = 3 + STAGES.index(options.stage)
        while len(cells) < 3 + len(STAGES) + 1:
            cells.insert(len(cells) - 1, " ⬜ ")
        cells[column] = f" {GLYPHS[options.status]} "
        lines[row] = "|" + "|".join(cells[1:-1]) + "|"

    renumber(lines)

    stamp = _dt.datetime.now(_dt.timezone.utc).astimezone().strftime("%m-%d %H:%M")
    log_parts = [f"- {stamp}", options.task]
    if options.stage:
        log_parts.append(f"{LABELS[options.stage]}={options.status}")
    if options.note:
        log_parts.append(clean(options.note))
    lines.append(" ".join(log_parts))

    board.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": True,
                "task": options.task,
                "stage": options.stage,
                "status": options.status,
            }
        )
    )
    return 0


TOOLS = {
    "wf_paper_qa": wf_paper_qa,
    "qa_summary": qa_summary,
    "qa_keys": qa_keys,
    "board_update": board_update,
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
