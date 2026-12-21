"""Fetch an arXiv paper's source (e-print) and rendered PDF into a paper directory.

Usage: python -I -X utf8 pt/fetch.py <tool> [args...]
Tools:
    fetch_eprint    Download and unpack an arXiv e-print into <paper>/en plus the rendered PDF.
    fetch_pdf       Download a paper PDF from the first candidate URL that works.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

UA = "Mozilla/5.0 (translation-pipeline)"
BUILD_SUFFIXES = {".aux", ".log", ".out", ".blg", ".fls", ".synctex.gz", ".xdv", ".toc"}
EPRINT_URLS = [
    "https://arxiv.org/e-print/{id}",
    "https://export.arxiv.org/e-print/{id}",
]
PDF_URLS = ["https://arxiv.org/pdf/{id}", "https://export.arxiv.org/pdf/{id}"]
MAIN_NAMES = {"main.tex", "paper.tex", "ms.tex", "article.tex"}

FETCH_EPRINT_DOC = """Fetch an arXiv paper's LaTeX source (e-print) and its rendered PDF.

Usage:
    python -I fetch_eprint.py --id <arxiv_id> --dir <paper_dir> [--force]

Downloads https://arxiv.org/e-print/<id> (export.arxiv.org fallback),
unpacks it into <paper_dir>/en/ (single top-level subdir flattened),
renames the main .tex to en/main.tex, and downloads the rendered PDF
to <paper_dir>/src/paper.pdf for the downstream gates.

Exit codes: 0 success; 2 the e-print is a PDF-only submission (the
caller should fall back to the PDF pipeline); 1 any other failure.
Output: one JSON line on stdout (metadata only: paths, counts, title).
"""

FETCH_PDF_DOC = """Download a paper PDF from the first candidate URL that works.

Usage:
    python -I fetch_pdf.py --out <paper.pdf> --url <url> [--url <more>...]
                           [--min-bytes N] [--force]

Each candidate is fetched with curl (browser UA); the result must start
with %PDF, meet --min-bytes, and open in PyMuPDF with at least one page.
An existing valid --out file is reused unless --force is given.

Output: one JSON line {ok, url, bytes, pages, title, tried} (metadata
only). Exit 0 on success, 1 when every candidate failed.
"""


# ---- fetch_eprint (from fetch_eprint.py) ----
def fetch_eprint_curl_to(path: Path, urls: list[str]) -> str | None:
    """Download the first URL curl accepts; return that URL or None."""
    for url in urls:
        result = subprocess.run(
            [
                "curl",
                "-L",
                "--fail",
                "--silent",
                "--show-error",
                "--retry",
                "2",
                "--max-time",
                "240",
                "-A",
                UA,
                "-o",
                str(path),
                url,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and path.exists() and path.stat().st_size > 0:
            return url
    return None


def strip_markup(title: str) -> str:
    """Reduce a LaTeX title to displayable text for the task board."""
    text = re.sub(r"\\[a-zA-Z]+\*?", " ", title)
    text = re.sub(r"[{}]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()[:100]


def extract_title(main_tex: Path) -> str:
    r"""Read \title{...} (first matching brace) from the entry file."""
    try:
        head = main_tex.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    match = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*", head)
    if match is None:
        return ""
    start = head.find("{", match.end())
    if start < 0:
        return ""
    depth = 0
    for index in range(start, len(head)):
        if head[index] == "{":
            depth += 1
        elif head[index] == "}":
            depth -= 1
            if depth == 0:
                return strip_markup(head[start + 1 : index])
    return ""


def pick_engine(paper_dir: Path, main_tex: Path) -> str:
    """Compiler from 00README.json or a %!TEX program line, else pdflatex."""
    readme = paper_dir / "00README.json"
    if readme.exists():
        try:
            data = json.loads(readme.read_text(encoding="utf-8", errors="replace"))
            engine = str(data.get("compiler", "")).lower()
            if engine in {"pdflatex", "xelatex", "lualatex"}:
                return engine
        except (json.JSONDecodeError, OSError):
            pass
    try:
        head = main_tex.read_text(encoding="utf-8", errors="replace")[:2000]
    except OSError:
        head = ""
    magic = re.search(
        r"%!\s*TEX\s+program\s*=\s*(pdf|xe|lua)?latex", head, re.IGNORECASE
    )
    if magic is not None:
        return {"": "pdflatex", "pdf": "pdflatex", "xe": "xelatex", "lua": "lualatex"}[
            (magic.group(1) or "").lower()
        ]
    return "pdflatex"


def clean_build_junk(root: Path) -> None:
    for path in root.rglob("*"):
        if path.is_file() and path.suffix in BUILD_SUFFIXES:
            path.unlink()


def find_main_tex(root: Path) -> Path | None:
    r"""The .tex carrying \documentclass; an explicitly named one wins."""
    candidates: list[Path] = []
    for path in root.rglob("*.tex"):
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            continue
        if "\\documentclass" in head:
            candidates.append(path)
    if not candidates:
        return None
    for path in candidates:
        if path.name.lower() in MAIN_NAMES:
            return path
    return max(candidates, key=lambda path: path.stat().st_size)


def unpack(archive: Path, target: Path) -> str:
    """Unpack an e-print into target; return tar/single/pdf/unknown."""
    raw = archive.read_bytes()
    if raw[:4] == b"%PDF":
        return "pdf"
    for mode in ("r:gz", "r:bz2", "r:xz", "r:"):
        try:
            with tarfile.open(archive, mode) as tar:
                try:
                    tar.extractall(target, filter="data")
                except TypeError:
                    # Older Python without the filter argument: manual guard.
                    for member in tar.getmembers():
                        if (
                            member.name.startswith("/")
                            or ".." in Path(member.name).parts
                        ):
                            continue
                        tar.extract(member, target)
            return "tar"
        except (tarfile.TarError, EOFError, OSError):
            continue
    try:
        text = gzip.decompress(raw).decode("utf-8", errors="replace")
    except OSError:
        return "unknown"
    if "\\documentclass" not in text:
        return "unknown"
    target.mkdir(parents=True, exist_ok=True)
    (target / "main.tex").write_text(text, encoding="utf-8")
    return "single"


def flatten_one_level(root: Path) -> None:
    """Move a lone top-level subdir's contents up one level."""
    entries = list(root.iterdir())
    dirs = [p for p in entries if p.is_dir()]
    files = [p for p in entries if p.is_file()]
    if len(dirs) == 1 and not files:
        only = dirs[0]
        for child in list(only.iterdir()):
            shutil.move(str(child), str(root / child.name))
        only.rmdir()


def probe_pdf(pdf_path: Path) -> tuple[bool, int]:
    try:
        import fitz

        with fitz.open(pdf_path) as doc:
            return len(doc) > 0, len(doc)
    except Exception:  # noqa: BLE001 - any probe failure is non-fatal
        return False, 0


def pdf_meta_title(pdf_path: Path) -> str:
    try:
        import fitz

        with fitz.open(pdf_path) as doc:
            return strip_markup(str((doc.metadata or {}).get("title") or ""))
    except Exception:  # noqa: BLE001
        return ""


def fetch_eprint(argv: list[str]) -> int:
    """Download and unpack an arXiv e-print plus its rendered PDF (one JSON line).

    Usage: fetch_eprint --id <arxiv_id> --dir <paper_dir> [--force]
    """
    parser = argparse.ArgumentParser(
        description=FETCH_EPRINT_DOC, prog="fetch_eprint.py"
    )
    parser.add_argument("--id", required=True, help="arXiv id, e.g. 2501.00001v1")
    parser.add_argument("--dir", required=True, type=Path, help="paper dir (created)")
    parser.add_argument(
        "--force", action="store_true", help="re-download even if valid"
    )
    options = parser.parse_args(argv)

    paper_dir = options.dir.resolve()
    paper_dir.mkdir(parents=True, exist_ok=True)
    en_dir = paper_dir / "en"
    src_dir = paper_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    entry = en_dir / "main.tex"
    pdf_path = src_dir / "paper.pdf"

    result: dict[str, object] = {"ok": False, "skipped": False, "id": options.id}

    def source_valid() -> bool:
        if not entry.exists():
            return False
        try:
            head = entry.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            return False
        return "\\documentclass" in head

    if source_valid() and pdf_path.exists() and not options.force:
        result["skipped"] = True
    else:
        archive = src_dir / "eprint.bin"
        url = fetch_eprint_curl_to(
            archive, [u.format(id=options.id) for u in EPRINT_URLS]
        )
        if url is None:
            result["reason"] = "e-print download failed"
            print(json.dumps(result, ensure_ascii=False))
            return 1
        fmt = unpack(archive, en_dir)
        archive.unlink(missing_ok=True)
        if fmt == "pdf":
            result["reason"] = "pdf-only submission"
            print(json.dumps(result, ensure_ascii=False))
            return 2
        if fmt == "unknown":
            result["reason"] = "e-print is neither a tarball nor a single tex file"
            print(json.dumps(result, ensure_ascii=False))
            return 1
        flatten_one_level(en_dir)
        clean_build_junk(en_dir)
        found = find_main_tex(en_dir)
        if found is None:
            result["reason"] = "no .tex with documentclass found"
            print(json.dumps(result, ensure_ascii=False))
            return 1
        if found.resolve() != entry.resolve():
            if entry.exists():
                entry.unlink()
            shutil.move(str(found), str(entry))

    result["ok"] = True
    result["main"] = "en/main.tex"
    result["engine"] = pick_engine(paper_dir, entry)
    result["texFiles"] = len(list(en_dir.rglob("*.tex")))
    result["title"] = extract_title(entry)

    pdf_ok, pdf_pages = probe_pdf(pdf_path)
    if not pdf_ok:
        url = fetch_eprint_curl_to(
            pdf_path, [u.format(id=options.id) for u in PDF_URLS]
        )
        if url is not None:
            pdf_ok, pdf_pages = probe_pdf(pdf_path)
    result["pdfOk"] = pdf_ok
    result["pdfPages"] = pdf_pages
    if not result["title"]:
        result["title"] = pdf_meta_title(pdf_path)

    print(json.dumps(result, ensure_ascii=False))
    return 0


# ---- fetch_pdf (from fetch_pdf.py) ----
def fetch_pdf_curl_to(path: Path, url: str, min_bytes: int) -> bool:
    result = subprocess.run(
        [
            "curl",
            "-L",
            "--fail",
            "--silent",
            "--show-error",
            "--retry",
            "2",
            "--max-time",
            "300",
            "-A",
            UA,
            "-o",
            str(path),
            url,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and path.exists() and path.stat().st_size >= min_bytes


def probe(path: Path) -> tuple[int, str]:
    import fitz

    with fitz.open(path) as doc:
        pages = len(doc)
        title = str((doc.metadata or {}).get("title") or "").strip()
    return pages, title


def fetch_pdf(argv: list[str]) -> int:
    """Download a paper PDF from the first candidate URL that works (one JSON line).

    Usage: fetch_pdf --out <paper.pdf> --url <url> [--url <more>...] [--min-bytes N] [--force]
    """
    parser = argparse.ArgumentParser(description=FETCH_PDF_DOC, prog="fetch_pdf.py")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--url", action="append", required=True)
    parser.add_argument("--min-bytes", type=int, default=50_000)
    parser.add_argument("--force", action="store_true")
    options = parser.parse_args(argv)

    out = options.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    result: dict[str, object] = {"ok": False, "tried": options.url}

    if out.exists() and not options.force:
        try:
            pages, title = probe(out)
            if pages > 0:
                result.update(
                    ok=True,
                    url="existing",
                    bytes=out.stat().st_size,
                    pages=pages,
                    title=title[:200],
                )
                print(json.dumps(result, ensure_ascii=False))
                return 0
        except Exception as exc:  # noqa: BLE001 - fall through to a fresh download
            print(f"existing file probe failed, re-downloading: {exc}", file=sys.stderr)

    tmp = out.with_suffix(".part")
    for url in options.url:
        tmp.unlink(missing_ok=True)
        if not fetch_pdf_curl_to(tmp, url, options.min_bytes):
            continue
        if not tmp.read_bytes()[:5].startswith(b"%PDF"):
            continue
        try:
            pages, title = probe(tmp)
        except Exception as exc:  # noqa: BLE001 - a broken download falls through to the next URL
            print(f"probe of the download failed: {exc}", file=sys.stderr)
            continue
        if pages <= 0:
            continue
        shutil.move(str(tmp), str(out))
        result.update(
            ok=True, url=url, bytes=out.stat().st_size, pages=pages, title=title[:200]
        )
        break
    tmp.unlink(missing_ok=True)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


TOOLS = {"fetch_eprint": fetch_eprint, "fetch_pdf": fetch_pdf}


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
