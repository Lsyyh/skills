"""Unit checks for protected_compare's display-math delimiters (no paper data)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "pt" / "gates.py"

spec = importlib.util.spec_from_file_location("protected_compare", TOOL)
module = importlib.util.module_from_spec(spec)
sys.modules["protected_compare"] = module
spec.loader.exec_module(module)

BS = chr(92)
LINEBREAK_WITH_GAP = BS + BS + "[0.45em]"
REAL_DISPLAY = BS + "[ x = 1 " + BS + "]"


def check(name, text, want_display, want_inline):
    display, inline = module.math_segments(text)
    got = (len(display), len(inline))
    status = "ok" if got == (want_display, want_inline) else "FAIL"
    expected = (want_display, want_inline)
    print(f"{name:<34} display={got[0]} inline={got[1]} expected={expected} {status}")
    return status == "ok"


def main() -> int:
    ok = True
    ok &= check(
        "spacing linebreak only",
        "a" + LINEBREAK_WITH_GAP + "b" + LINEBREAK_WITH_GAP + "c",
        0,
        0,
    )
    ok &= check(
        "spacing linebreak then real display",
        "a" + LINEBREAK_WITH_GAP + "b" + REAL_DISPLAY + "c",
        1,
        0,
    )
    ok &= check("real display", "a" + REAL_DISPLAY + "c", 1, 0)
    ok &= check(
        "spacing linebreak inside verbatim-like text",
        "begin"
        + LINEBREAK_WITH_GAP
        + "end "
        + REAL_DISPLAY
        + "tail "
        + LINEBREAK_WITH_GAP,
        1,
        0,
    )
    ok &= check("inline dollar", "a $x_1$ b", 0, 1)
    ok &= check("inline paren", "a " + BS + "(y" + BS + ") b", 0, 1)
    ok &= check(
        "linebreak without optional arg",
        "a" + BS + BS + "b " + REAL_DISPLAY,
        1,
        0,
    )
    print("ALL OK" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
