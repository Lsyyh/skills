"""Stage entry point of the paper-translate skill: one command per pipeline stage.

Usage:
    python -I -X utf8 pt.py fetch <arxiv_id> [--dir <paper_dir>] [--force]
    python -I -X utf8 pt.py baseline <paper_dir> [--lualatex]
    python -I -X utf8 pt.py scaffold <paper_dir> [--template acl]
    python -I -X utf8 pt.py guides <paper_dir> [--title TITLE] [--route source|rebuild] [--force]
    python -I -X utf8 pt.py check <paper_dir> [--tag NAME]
    python -I -X utf8 pt.py render <paper_dir> [prefix] [dpi] [--no-en]
    python -I -X utf8 pt.py deliver <paper_dir>
    python -I -X utf8 pt.py board <arguments of board_update>
    python -I -X utf8 pt.py doctor

Run from the translations root; <paper_dir> is the paper directory (relative
or absolute). A stage runs the second-layer tools (pt/<family>.py <tool>) in
order and prints one line per check: PASS / FAIL / info, the label, the exit
code and the last line of the tool's output. Only unambiguous checks gate;
probes that need a judgement print their counts as info. The stage exits with
0 iff every gated check passed and ends with a RESULT line.

fetch      download the e-print and the rendered PDF; the tool's output is
           saved to <paper_dir>/_work/fetch.json
baseline   compile en/ with latexmk and run the English baseline gates
scaffold   wire zh/, apply the XeLaTeX fixes of the template, compile the shell
guides     copy guide templates from assets/ into <paper_dir>/_work/ and fill common placeholders
check      recompile zh/ and run the deterministic gates on the translation
render     render zh/main.pdf (and en/main.pdf once, unless --no-en) to PNG and list md5
deliver    run the gates again and copy zh/main.pdf to <id>_zh.pdf
board      pass its arguments to pt/qa.py board_update
doctor     smoke test, unit test, CJK-literal check, and non-gating environment info
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
SCRIPTS = Path(__file__).resolve().parent
ASSETS = SCRIPTS.parent / "assets"
PT = SCRIPTS / "pt"
TESTS = SCRIPTS / "tests"
PYTHON = [sys.executable, "-I", "-X", "utf8"]
Check = Callable[[int, str], bool]
LABEL_WIDTH = 40
PLACEHOLDER_DIR = "{{PAPER_DIR}}"
PLACEHOLDER_TITLE = "{{PAPER_TITLE}}"
PLACEHOLDER_SCRIPTS = "{{S}}"
SOURCE_GUIDES = (
    "GLOSSARY_GUIDE.md",
    "TRANSLATOR_GUIDE.md",
    "VERIFIER_GUIDE.md",
    "JUDGE_GUIDE.md",
)
REBUILD_GUIDES = ("BUILDER_GUIDE.md", "CHECKER_GUIDE.md")


def tool(family: str, name: str, *args: str) -> list[str]:
    return [*PYTHON, str(PT / f"{family}.py"), name, *args]


def run(
    cmd: list[str], cwd: Path, stdin: str = "", timeout: int = 3600
) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT"
    except FileNotFoundError as exc:
        return 127, f"missing executable: {exc}"
    return proc.returncode, proc.stdout + proc.stderr


def last_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1][:140] if lines else ""


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def resolve(raw: str) -> tuple[Path, Path]:
    """Return (paper directory, its parent); tools run from the parent."""
    paper = Path(raw).resolve()
    return paper, paper.parent


def all_zero(pattern: str) -> Check:
    """Pass when every number the pattern captures in the last line is 0."""
    regex = re.compile(pattern)

    def check(rc: int, out: str) -> bool:
        numbers = regex.findall(last_line(out))
        return rc == 0 and bool(numbers) and all(int(number) == 0 for number in numbers)

    return check


def all_punct_zero(rc: int, out: str) -> bool:
    counts = re.findall(r"== .* hits (\d+)", out)
    return rc == 0 and bool(counts) and all(int(c) == 0 for c in counts)


def log_no_errors(rc: int, out: str) -> bool:
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    return rc == 0 and bool(lines) and lines[0].endswith("{}")


def log_clean(rc: int, out: str) -> bool:
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    counts = re.findall(r"=(\d+)", lines[-1]) if lines else []
    return log_no_errors(rc, out) and bool(counts) and all(int(c) == 0 for c in counts)


def numbers_equal(rc: int, out: str) -> bool:
    return rc == 0 and "a-only []" in out and "b-only []" in out


def qa_ok(rc: int, out: str) -> bool:
    return rc == 0 and '"ok": true' in out


def total_of(pattern: str, out: str) -> int:
    return sum(int(number) for number in re.findall(pattern, out))


class Report:
    """One line per check; counts the gated failures."""

    def __init__(self) -> None:
        self.gated = 0
        self.failed = 0

    def add(self, label: str, ok: bool, rc: int, text: str, gate: bool = True) -> None:
        if gate:
            self.gated += 1
            self.failed += 0 if ok else 1
        status = ("PASS" if ok else "FAIL") if gate else "info"
        print(f"[{status}] {label:<{LABEL_WIDTH}} rc={rc:<4} {text}", flush=True)

    def step(
        self,
        label: str,
        cmd: list[str],
        cwd: Path,
        check: Check | None = None,
        gate: bool = True,
        stdin: str = "",
    ) -> str:
        rc, out = run(cmd, cwd, stdin)
        ok = check(rc, out) if check else rc == 0
        self.add(label, ok, rc, last_line(out), gate)
        return out

    def pipeline(
        self, label: str, first: list[str], second: list[str], cwd: Path, check: Check
    ) -> str:
        rc_first, out_first = run(first, cwd)
        rc_second, out_second = run(second, cwd, stdin=out_first)
        self.add(
            label,
            rc_first == 0 and check(rc_second, out_second),
            rc_first or rc_second,
            last_line(out_second),
        )
        return out_second

    def count(self, label: str, value: int) -> None:
        self.add(label, value == 0, 0, str(value))

    def info(self, label: str, text: str) -> None:
        self.add(label, True, 0, text, gate=False)

    def finish(self, stage: str) -> int:
        verdict = "PASS" if self.failed == 0 else "FAIL"
        print(
            f"RESULT {stage}: {verdict} (gated {self.gated}, failed {self.failed})",
            flush=True,
        )
        return 0 if self.failed == 0 else 1


def stage_fetch(args: argparse.Namespace) -> int:
    report = Report()
    target = args.dir or args.arxiv_id
    cmd = tool("fetch", "fetch_eprint", "--id", args.arxiv_id, "--dir", target)
    if args.force:
        cmd.append("--force")
    rc, out = run(cmd, Path.cwd())
    record = Path(target) / "_work" / "fetch.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(out, encoding="utf-8")
    report.add(
        "fetch.fetch_eprint", rc == 0, rc, f"output saved to {record.as_posix()}"
    )
    return report.finish("fetch")


def stage_baseline(args: argparse.Namespace) -> int:
    paper, root = resolve(args.paper_dir)
    name = paper.name
    report = Report()
    engine = "-lualatex" if args.lualatex else "-pdf"
    report.step(
        f"latexmk en ({engine[1:]})",
        [
            "latexmk",
            engine,
            "-interaction=nonstopmode",
            "-cd",
            str(paper / "en" / "main.tex"),
        ],
        root,
    )
    log_path = paper / "en" / "main.log"
    if log_path.exists():
        log = log_path.read_text(encoding="utf-8", errors="replace")
        report.count("en citations undefined", log.count("Citation undefined"))
    report.step(
        "logs.log_scan en",
        tool("logs", "log_scan", f"{name}/en/main.log"),
        root,
        log_no_errors,
    )
    if (paper / "src" / "paper.pdf").exists():
        pair = [f"{name}/src/paper.pdf", f"{name}/en/main.pdf"]
        report.step(
            "gates.caption_compare", tool("gates", "caption_compare", *pair), root
        )
        report.step(
            "gates.doc_numbers_compare",
            tool("gates", "doc_numbers_compare", *pair),
            root,
            gate=False,
        )
    report.step(
        "layout.pdf_meta en",
        tool("layout", "pdf_meta", f"{name}/en/main.pdf"),
        root,
        gate=False,
    )
    return report.finish("baseline")


def stage_scaffold(args: argparse.Namespace) -> int:
    paper, root = resolve(args.paper_dir)
    name = paper.name
    report = Report()
    report.step("scaffold.wire_zh_plain", tool("scaffold", "wire_zh_plain", name), root)
    if report.failed:
        return report.finish("scaffold")
    report.step(
        "scaffold.fix_preamble_xelatex",
        tool("scaffold", "fix_preamble_xelatex", f"{name}/zh/main.tex"),
        root,
    )
    if args.template == "acl":
        report.step("scaffold.fix_zh_acl", tool("scaffold", "fix_zh_acl", name), root)
        report.step(
            "scaffold.fix_zh_pdfmeta", tool("scaffold", "fix_zh_pdfmeta", name), root
        )
    report.step(
        "latexmk zh (xelatex)",
        [
            "latexmk",
            "-xelatex",
            "-interaction=nonstopmode",
            "-cd",
            str(paper / "zh" / "main.tex"),
        ],
        root,
    )
    log_path = paper / "zh" / "main.log"
    if log_path.exists():
        log = log_path.read_text(encoding="utf-8", errors="replace")
        report.count("zh failed patches (ZHPATCHFAILED)", log.count("ZHPATCHFAILED"))
    report.step(
        "logs.log_scan zh",
        tool("logs", "log_scan", f"{name}/zh/main.log"),
        root,
        log_clean,
    )
    report.step(
        "layout.pdf_meta zh",
        tool("layout", "pdf_meta", f"{name}/zh/main.pdf"),
        root,
        gate=False,
    )
    return report.finish("scaffold")


def stage_guides(args: argparse.Namespace) -> int:
    paper, _root = resolve(args.paper_dir)
    work = paper / "_work"
    work.mkdir(parents=True, exist_ok=True)
    names = SOURCE_GUIDES + (REBUILD_GUIDES if args.route == "rebuild" else ())
    report = Report()
    for fname in names:
        src = ASSETS / fname
        dst = work / fname
        if not src.exists():
            report.add(f"guides.{fname}", False, 1, f"missing template {src.as_posix()}")
            continue
        if dst.exists() and not args.force:
            report.info(
                f"guides.{fname}", "exists; skipped (use --force to overwrite)"
            )
            continue
        text = src.read_text(encoding="utf-8")
        text = text.replace(PLACEHOLDER_SCRIPTS, SCRIPTS.as_posix())
        text = text.replace(PLACEHOLDER_DIR, paper.as_posix())
        if args.title:
            text = text.replace(PLACEHOLDER_TITLE, args.title)
        dst.write_text(text, encoding="utf-8", newline="\n")
        remaining = re.findall(r"\{\{[^}]+\}\}", text)
        report.add(
            f"guides.{fname}",
            True,
            0,
            f"written; {len(remaining)} placeholder(s) left",
        )
    return report.finish("guides")


def stage_check(args: argparse.Namespace) -> int:
    paper, root = resolve(args.paper_dir)
    name = paper.name
    report = Report()
    report.pipeline(
        "qa.wf_paper_qa check",
        tool("qa", "wf_paper_qa", name, "check"),
        tool("qa", "qa_summary", name, "--tag", args.tag),
        root,
        qa_ok,
    )
    report.step(
        "gates.protected_compare_all",
        tool("gates", "protected_compare_all", name),
        root,
    )
    report.step(
        "gates.number_multiset",
        tool("gates", "number_multiset", f"{name}/en/main.pdf", f"{name}/zh/main.pdf"),
        root,
        numbers_equal,
    )
    zh_tex = sorted(
        p.relative_to(root).as_posix() for p in (paper / "zh").rglob("*.tex")
    )
    if not zh_tex:
        zh_tex = [f"{name}/zh/main.tex"]
    report.step(
        f"layout.punct_scan ({len(zh_tex)} tex)",
        tool("layout", "punct_scan", *zh_tex),
        root,
        all_punct_zero,
    )
    report.step(
        "layout.ref_glue (count)",
        tool("layout", "ref_glue", name),
        root,
        all_zero(r"total (\d+)"),
    )
    report.step(
        "logs.log_scan zh",
        tool("logs", "log_scan", f"{name}/zh/main.log"),
        root,
        log_clean,
    )
    out = report.step(
        "layout.class_gaps --zero",
        tool("layout", "class_gaps", f"{name}/zh/main.pdf", "--zero"),
        root,
        gate=False,
    )
    report.info(
        "  zero-gap lines (em-dash / quotes / hyphen are normal)",
        str(out.count("gap=0.0")),
    )
    out = report.step(
        "layout.heading_weights",
        tool("layout", "heading_weights", f"{name}/zh/main.pdf"),
        root,
        gate=False,
    )
    report.info(
        "  heading lines of mixed weight", str(total_of(r"mixed weight (\d+)", out))
    )
    out = report.step(
        "layout.pdf_en_lines",
        tool("layout", "pdf_en_lines", f"{name}/zh/main.pdf"),
        root,
        gate=False,
    )
    report.info(
        "  English-only lines (compare with en)", str(total_of(r"suspects (\d+)", out))
    )
    out = report.step(
        "slices.leftover_en_scan",
        tool(
            "slices",
            "leftover_en_scan",
            name,
            "--detail",
            f"{name}/_work/leftover_detail.txt",
        ),
        root,
        gate=False,
    )
    report.info(
        "  lines identical to en (filter dead text)",
        str(total_of(r"suspectLines\D*(\d+)", out)),
    )
    out = report.step(
        "layout.pdf_meta en / zh",
        tool("layout", "pdf_meta", f"{name}/en/main.pdf", f"{name}/zh/main.pdf"),
        root,
        gate=False,
    )
    report.info(
        "  page counts (en, zh)", ", ".join(re.findall(r"pages (\d+)", out)) or "?"
    )
    return report.finish("check")


def stage_render(args: argparse.Namespace) -> int:
    paper, root = resolve(args.paper_dir)
    name = paper.name
    prefix = args.prefix or "b1"
    dpi = args.dpi or "150"
    report = Report()
    report.step(
        f"render.render_pages {prefix} {dpi}dpi",
        tool("render", "render_pages", f"{name}/zh/main.pdf", prefix, dpi),
        root,
    )
    judge = paper / "_work" / "judge"
    pages = sorted(judge.glob(f"{prefix}_p*.png"))
    if pages:
        listing = judge / f"{prefix}_png_md5.txt"
        listing.write_text(
            "".join(f"{md5(page)}  {page.name}\n" for page in pages), encoding="utf-8"
        )
        report.info("rendered pages", f"{len(pages)}; md5 list {listing.as_posix()}")
    en_pdf = paper / "en" / "main.pdf"
    if not args.no_en and en_pdf.exists():
        if (judge / "en_p01.png").exists():
            report.info("render.render_pages en", "already exists (skipped)")
        else:
            report.step(
                f"render.render_pages en {dpi}dpi",
                tool("render", "render_pages", f"{name}/en/main.pdf", "en", dpi),
                root,
            )
    return report.finish("render")


def stage_deliver(args: argparse.Namespace) -> int:
    paper, root = resolve(args.paper_dir)
    name = paper.name
    report = Report()
    report.pipeline(
        "qa.wf_paper_qa deliver",
        tool("qa", "wf_paper_qa", name, "deliver"),
        tool("qa", "qa_summary", name, "--tag", "deliver"),
        root,
        qa_ok,
    )
    zh_pdf, out_pdf = paper / "zh" / "main.pdf", root / f"{name}_zh.pdf"
    if zh_pdf.exists() and out_pdf.exists():
        same = md5(zh_pdf) == md5(out_pdf)
        report.add(
            "delivered pdf == zh/main.pdf", same, 0, f"{md5(out_pdf)}  {out_pdf.name}"
        )
    return report.finish("deliver")


def stage_board(rest: list[str]) -> int:
    rc, out = run(tool("qa", "board_update", *rest), Path.cwd())
    print(last_line(out))
    return rc


def stage_doctor(args: argparse.Namespace) -> int:
    report = Report()
    report.step("tests.smoke_all", [*PYTHON, str(TESTS / "smoke_all.py")], Path.cwd())
    report.step(
        "tests.test_protected_compare",
        [*PYTHON, str(TESTS / "test_protected_compare.py")],
        Path.cwd(),
    )
    report.step(
        "tests.cjk_check",
        [*PYTHON, str(TESTS / "cjk_check.py"), str(SCRIPTS)],
        Path.cwd(),
        lambda rc, out: rc == 0 and "CJK literals: 0" in out,
    )
    for label, mod in (
        ("env.pkg fitz (required)", "fitz"),
        ("env.pkg PIL (optional)", "PIL"),
        ("env.pkg setproctitle (optional)", "setproctitle"),
    ):
        found = importlib.util.find_spec(mod) is not None
        report.info(label, "installed" if found else "missing")
    for cmd in ("latexmk", "xelatex", "pdflatex", "curl", "ruff"):
        path = shutil.which(cmd)
        report.info(f"env.cli {cmd}", path if path else "not found on PATH")
    return report.finish("doctor")


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] == "board":  # pass-through: the options belong to board_update
        return stage_board(argv[1:])
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    stages = parser.add_subparsers(dest="stage", required=True)
    sub = stages.add_parser("fetch")
    sub.add_argument("arxiv_id")
    sub.add_argument("--dir")
    sub.add_argument("--force", action="store_true")
    sub.set_defaults(run=stage_fetch)
    sub = stages.add_parser("baseline")
    sub.add_argument("paper_dir")
    sub.add_argument("--lualatex", action="store_true")
    sub.set_defaults(run=stage_baseline)
    sub = stages.add_parser("scaffold")
    sub.add_argument("paper_dir")
    sub.add_argument("--template", choices=["none", "acl"], default="none")
    sub.set_defaults(run=stage_scaffold)
    sub = stages.add_parser("guides")
    sub.add_argument("paper_dir")
    sub.add_argument("--title", default="")
    sub.add_argument("--route", choices=["source", "rebuild"], default="source")
    sub.add_argument("--force", action="store_true")
    sub.set_defaults(run=stage_guides)
    sub = stages.add_parser("check")
    sub.add_argument("paper_dir")
    sub.add_argument("--tag", default="check")
    sub.set_defaults(run=stage_check)
    sub = stages.add_parser("render")
    sub.add_argument("paper_dir")
    sub.add_argument("prefix", nargs="?")
    sub.add_argument("dpi", nargs="?")
    sub.add_argument("--no-en", action="store_true")
    sub.set_defaults(run=stage_render)
    sub = stages.add_parser("deliver")
    sub.add_argument("paper_dir")
    sub.set_defaults(run=stage_deliver)
    sub = stages.add_parser("doctor")
    sub.set_defaults(run=stage_doctor)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
