"""CJK literal check for Python sources (the code-must-be-English rule).

Usage: python -I -X utf8 cjk_check.py <dir> [<dir> ...]
Prints, per directory, the number of *.py files scanned and every file that
contains a CJK ideograph with the number of occurrences (never the text).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")


def main() -> None:
    total = 0
    hits = 0
    for raw in sys.argv[1:]:
        for path in sorted(Path(raw).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            count = sum(
                1
                for char in path.read_text(encoding="utf-8", errors="replace")
                if "\u4e00" <= char <= "\u9fff"
            )
            total += 1
            if count:
                hits += 1
                print(f"CJK {count:4d} {path}")
    print(f"scanned {total} .py files; files with CJK literals: {hits}")


if __name__ == "__main__":
    main()
