"""Audit exported B5 masks and write one CSV row per file to stdout."""

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--min-coverage", type=float, default=90)
    args = parser.parse_args()
    if not 0 <= args.min_coverage <= 100:
        parser.error("Coverage must be in [0, 100]")
    files = sorted(args.root.rglob("*_labels.png"))
    if not files:
        parser.error("No *_labels.png files found")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        ["file", "width", "height", "coverage_pct", "void", "seam", "illegal", "status"]
    )
    failed = False
    for path in files:
        rel = path.relative_to(args.root)
        try:
            with Image.open(path) as image:
                if image.mode != "L" or image.format != "PNG":
                    raise ValueError("Expected grayscale uint8 PNG")
                pixels = np.asarray(image)
            counts = np.bincount(pixels.ravel(), minlength=15)
            illegal = int(counts[15:].sum())
            coverage = 100 * (counts[1:13].sum() + counts[14]) / pixels.size
            status = "ok"
            if illegal or counts[13]:
                status = "invalid_ids"
            elif coverage < args.min_coverage:
                status = "review"
            writer.writerow(
                [
                    rel,
                    image.width,
                    image.height,
                    f"{coverage:.4f}",
                    counts[0],
                    counts[13],
                    illegal,
                    status,
                ]
            )
            failed |= status != "ok"
        except (ValueError, OSError, Image.DecompressionBombError) as exc:
            failed = True
            writer.writerow([rel, "", "", "", "", "", "", f"error: {exc}"])
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
