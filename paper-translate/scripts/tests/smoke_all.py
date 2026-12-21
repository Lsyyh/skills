"""Smoke test of the layered scripts: every module and every tool starts.

Usage: python -I -X utf8 smoke_all.py

Walks pt.py and every module under pt/:
  - a family module answers --help with its tool list (exit 0);
  - every tool of its TOOLS table runs without arguments and either succeeds
    or rejects the missing arguments with an ordinary usage error;
  - a standalone script that reads arguments answers --help the same way.
FAIL means an import, syntax or attribute problem, the kind a move or a merge
causes. Standalone scripts that take no arguments at all are skipped, because
they would run their default action. Only the status counts and, for FAIL, the
last traceback line are printed. Exit code 1 when anything FAILs.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
USAGE_ERRORS = (
    "FileNotFoundError",
    "FileDataError",
    "IsADirectoryError",
    "NotADirectoryError",
    "PermissionError",
    "IndexError",
    "KeyError",
    "UnboundLocalError",
    "ValueError",
    "ZeroDivisionError",
)


def tool_names(tree: ast.AST) -> list[str]:
    """Keys of the module's TOOLS table (its values are function names, not literals)."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "TOOLS" for t in node.targets)
            and isinstance(node.value, ast.Dict)
        ):
            names = []
            for key in node.value.keys:
                try:
                    names.append(ast.literal_eval(key))
                except ValueError:
                    return []
            return names
    return []


def classify(returncode: int, output: str) -> str:
    if returncode == 0:
        return "OK"
    last = next((line for line in reversed(output.splitlines()) if line.strip()), "")
    if "Traceback" not in output:
        return "usage" if returncode > 0 else "FAIL"
    # pymupdf raises its own FileNotFoundError / FileDataError subclasses
    kind = last.split(":")[0].strip().split(".")[-1]
    return "usage" if kind in USAGE_ERRORS or last.startswith("SystemExit") else "FAIL"


def execute(cmd: list[str], cwd: str) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        return proc.returncode, proc.stdout + proc.stderr
    except subprocess.TimeoutExpired:
        return -1, "Traceback: TimeoutExpired"


def main() -> int:
    counts = {"OK": 0, "usage": 0, "FAIL": 0, "skip": 0}
    failures: list[str] = []
    modules = [ROOT / "pt.py", *sorted((ROOT / "pt").rglob("*.py"))]
    with tempfile.TemporaryDirectory(prefix="paper_translate_smoke_") as tmp:
        base = [sys.executable, "-I", "-X", "utf8"]
        for module in modules:
            rel = module.relative_to(ROOT).as_posix()
            source = module.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source)
            tools = tool_names(tree)
            if not tools and "argparse" not in source and "sys.argv" not in source:
                counts["skip"] += 1
                continue
            returncode, output = execute([*base, str(module), "--help"], tmp)
            status = classify(returncode, output)
            if tools and "Tools:" not in output:
                status = "FAIL"
            counts[status] += 1
            if status == "FAIL":
                failures.append(
                    f"FAIL {rel} --help: rc={returncode} {output.strip().splitlines()[-1][:160] if output.strip() else ''}"
                )
            for tool in tools:
                returncode, output = execute([*base, str(module), tool], tmp)
                status = classify(returncode, output)
                counts[status] += 1
                if status == "FAIL":
                    last = next(
                        (
                            line
                            for line in reversed(output.splitlines())
                            if line.strip()
                        ),
                        "",
                    )
                    failures.append(f"FAIL {rel} {tool}: rc={returncode} {last[:160]}")
    for row in failures:
        print(row)
    total = sum(counts.values())
    print(
        f"modules and tools {total}: "
        + ", ".join(f"{name} {number}" for name, number in counts.items())
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
