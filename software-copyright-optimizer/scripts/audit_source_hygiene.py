#!/usr/bin/env python3
"""Audit source files for AI/template tells, typing residue, and AST equivalence."""

import argparse
import ast
import io
import json
import re
import sys
import tokenize
from pathlib import Path

DEFAULT_BANNED_WORDS = [
    "经常", "偶尔", "可能", "大概", "差不多",
    "打挂", "撑爆", "拖垮", "刷爆", "浑水摸鱼",
    "外包同事", "院领导",
]

AI_SYMBOLS = ["pragma: no cover", "# noqa", "📋", "⚠", "🚫", "✅", "❌"]


def extract_python_comments(src: str):
    comments = []
    try:
        tokens = tokenize.generate_tokens(io.StringIO(src).readline)
        for tok_type, tok_str, start, _, _ in tokens:
            if tok_type == tokenize.COMMENT:
                comments.append((start[0], tok_str))
    except tokenize.TokenError:
        for i, line in enumerate(src.splitlines(), 1):
            idx = line.find("#")
            if idx >= 0:
                comments.append((i, line[idx:]))
    return comments


def audit_python_file(path: Path, orig_path: Path | None, banned_words: list[str]):
    errors = []
    warnings = []
    src = path.read_text(encoding="utf-8", errors="replace")

    try:
        tree = ast.parse(src, filename=str(path))
        compile(tree, str(path), "exec")
    except SyntaxError as exc:
        errors.append(f"SyntaxError at L{exc.lineno}: {exc.msg}")
        return errors, warnings, {"pangu": 0, "non_pangu": 0, "comments": 0}

    # Optional AST isomorphism check against original file
    if orig_path is not None:
        if not orig_path.exists():
            errors.append(f"Original baseline missing: {orig_path}")
        else:
            try:
                orig_src = orig_path.read_text(encoding="utf-8", errors="replace")
                orig_tree = ast.parse(orig_src, filename=str(orig_path))
                if ast.dump(orig_tree) != ast.dump(tree):
                    errors.append("AST mismatch vs --orig baseline (non-comment code changed)")
            except SyntaxError as exc:
                errors.append(f"Original file SyntaxError at L{exc.lineno}: {exc.msg}")

    # 1. Local AnnAssign outside ClassDef body
    class_ann_ids = set()
    dataclass_lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for dec in node.decorator_list:
                if (isinstance(dec, ast.Name) and dec.id == "dataclass") or (
                    isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "dataclass"
                ):
                    dataclass_lines.append(node.lineno)
            for child in node.body:
                if isinstance(child, ast.AnnAssign):
                    class_ann_ids.add(id(child))

    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and id(node) not in class_ann_ids:
            errors.append(f"Local AnnAssign at L{node.lineno} (strip partial local type hints)")

    if dataclass_lines:
        warnings.append(f"@dataclass found at lines {dataclass_lines} (consider plain class if boilerplate)")

    # 2. Unused typing imports
    typing_imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "typing":
            for alias in node.names:
                name = alias.asname or alias.name
                typing_imports.append((node.lineno, name))
    for ln, sym in typing_imports:
        if len(re.findall(r"\b" + re.escape(sym) + r"\b", src)) <= 1:
            errors.append(f"Unused typing import `{sym}` at L{ln}")

    # 3. Single-use private helpers
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_") and not (node.name.startswith("__") and node.name.endswith("__")):
                refs = len(re.findall(r"\b" + re.escape(node.name) + r"\b", src)) - 1
                length = (node.end_lineno or node.lineno) - node.lineno + 1
                if refs <= 1 and length <= 20:
                    warnings.append(f"Single-use helper `{node.name}` at L{node.lineno} ({length} lines)")

    # 4. Symbols & comment quality
    for sym in AI_SYMBOLS:
        if sym in src:
            errors.append(f"Disallowed AI/test marker `{sym}` present")

    comments = extract_python_comments(src)
    pangu = 0
    non_pangu = 0
    for ln, cmt in comments:
        if "→" in cmt:
            errors.append(f"Comment contains arrow `→` at L{ln}: {cmt.strip()}")
        for bw in banned_words:
            if bw and bw in cmt:
                errors.append(f"Speculative/imagined word `{bw}` in comment L{ln}: {cmt.strip()}")
        if re.search(r"[\u4e00-\u9fff] [A-Za-z0-9]|[A-Za-z0-9] [\u4e00-\u9fff]", cmt):
            pangu += 1
        if re.search(r"[\u4e00-\u9fff][A-Za-z0-9]|[A-Za-z0-9][\u4e00-\u9fff]", cmt):
            non_pangu += 1

    return errors, warnings, {"pangu": pangu, "non_pangu": non_pangu, "comments": len(comments)}


def audit_generic_file(path: Path, banned_words: list[str]):
    errors = []
    warnings = []
    src = path.read_text(encoding="utf-8", errors="replace")
    for sym in AI_SYMBOLS:
        if sym in src:
            errors.append(f"Disallowed AI/test marker `{sym}` present")
    cmt_cnt = 0
    for i, line in enumerate(src.splitlines(), 1):
        s = line.strip()
        if s.startswith(("//", "#", "/*", "*")):
            cmt_cnt += 1
            if "→" in s:
                errors.append(f"Comment contains arrow `→` at L{i}")
            for bw in banned_words:
                if bw and bw in s:
                    errors.append(f"Speculative/imagined word `{bw}` in comment L{i}")
    return errors, warnings, {"pangu": 0, "non_pangu": 0, "comments": cmt_cnt}


def main():
    parser = argparse.ArgumentParser(description="Audit source files for CPCC soft-copyright hygiene.")
    parser.add_argument("--src", required=True, help="Target file or directory to audit")
    parser.add_argument("--orig", default=None, help="Optional baseline directory/file for AST isomorphism check")
    parser.add_argument("--ext", default=".py", help="Comma-separated extensions to scan (default: .py)")
    parser.add_argument("--extra-banned-words", default="", help="Comma-separated extra banned comment words")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON report")
    args = parser.parse_args()

    src_path = Path(args.src)
    orig_root = Path(args.orig) if args.orig else None
    exts = {e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower()
            for e in args.ext.split(",") if e.strip()}
    banned_words = list(DEFAULT_BANNED_WORDS) + [w.strip() for w in args.extra_banned_words.split(",") if w.strip()]

    if src_path.is_file():
        files = [src_path]
        src_root = src_path.parent
    else:
        files = sorted(p for p in src_path.rglob("*") if p.is_file() and p.suffix.lower() in exts)
        src_root = src_path

    report = {"files": {}, "total_errors": 0, "total_warnings": 0, "comments": 0, "pangu": 0, "non_pangu": 0}
    for fp in files:
        rel = fp.name if src_path.is_file() else fp.relative_to(src_root).as_posix()
        orig_fp = None
        if orig_root is not None:
            orig_fp = orig_root if orig_root.is_file() else (orig_root / rel)

        if fp.suffix.lower() == ".py":
            errs, warns, stats = audit_python_file(fp, orig_fp, banned_words)
        else:
            errs, warns, stats = audit_generic_file(fp, banned_words)

        report["files"][rel] = {"errors": errs, "warnings": warns, **stats}
        report["total_errors"] += len(errs)
        report["total_warnings"] += len(warns)
        report["comments"] += stats["comments"]
        report["pangu"] += stats["pangu"]
        report["non_pangu"] += stats["non_pangu"]

    global_warn = None
    if report["pangu"] >= 5 and report["non_pangu"] == 0:
        global_warn = f"All {report['pangu']} bilingual comments enforce strict CJK-ASCII spacing."
        report["total_warnings"] += 1

    if args.json:
        if global_warn:
            report["global_warning"] = global_warn
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Audited {len(files)} files under {src_path}")
        print(f"Summary: errors={report['total_errors']}, warnings={report['total_warnings']}, "
              f"comments={report['comments']} (pangu={report['pangu']}, non_pangu={report['non_pangu']})")
        if global_warn:
            print(f"  [WARN] {global_warn}")
        for rel, info in report["files"].items():
            for e in info["errors"]:
                print(f"  [ERROR] {rel}: {e}")
            for w in info["warnings"]:
                print(f"  [WARN]  {rel}: {w}")

    sys.exit(1 if report["total_errors"] > 0 else 0)


if __name__ == "__main__":
    main()
