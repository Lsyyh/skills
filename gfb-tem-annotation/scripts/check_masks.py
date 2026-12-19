"""Audit exported B5 masks and write one CSV row per file to stdout."""

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def check_context(pixels, rel, writer):
    """Flag candidate regions for visual review without changing the source."""
    from scipy import ndimage

    adjacent = np.ones((3, 3), dtype=bool)
    boundary = ndimage.binary_dilation(pixels == 3, structure=adjacent)
    flagged = 0
    for category, reason in (
        (4, "on_barrier_no_gbm_contact"),
        (14, "off_barrier_touches_gbm"),
        (2, "endothelium_enclosed_by_lumen"),
    ):
        labels, count = ndimage.label(pixels == category, structure=adjacent)
        touching = np.bincount(labels[boundary], minlength=count + 1)
        for number, (ys, xs) in enumerate(ndimage.find_objects(labels), 1):
            if category == 4 and touching[number]:
                continue
            if category == 14 and not touching[number]:
                continue
            at_edge = (
                ys.start == 0
                or xs.start == 0
                or ys.stop == pixels.shape[0]
                or xs.stop == pixels.shape[1]
            )
            if category == 2:
                if at_edge:
                    continue
                box = (
                    slice(ys.start - 1, ys.stop + 1),
                    slice(xs.start - 1, xs.stop + 1),
                )
                part = labels[box] == number
                ring = ndimage.binary_dilation(part, structure=adjacent) & ~part
                if not np.all(pixels[box][ring] == 1):
                    continue
            area = np.count_nonzero(labels[ys, xs] == number)
            writer.writerow(
                [
                    rel,
                    category,
                    reason,
                    xs.start,
                    ys.start,
                    xs.stop - xs.start,
                    ys.stop - ys.start,
                    area,
                    int(at_edge),
                ]
            )
            flagged += 1
    return flagged


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--min-coverage", type=float, default=90)
    parser.add_argument(
        "--context",
        type=Path,
        metavar="CSV",
        help="Write spatial review boxes to a new CSV file (requires SciPy)",
    )
    args = parser.parse_args()
    if not 0 <= args.min_coverage <= 100:
        parser.error("Coverage must be in [0, 100]")
    files = sorted(args.root.rglob("*_labels.png"))
    if not files:
        parser.error("No *_labels.png files found")
    context = None
    if args.context:
        from importlib.util import find_spec

        if find_spec("scipy") is None:
            parser.error("--context requires SciPy")
        if args.context.suffix.lower() != ".csv":
            parser.error("--context must be a new CSV file")
        try:
            report = args.context.open("x", encoding="utf-8-sig", newline="")
        except OSError as exc:
            parser.error(str(exc))
        context = csv.writer(report)
        context.writerow(
            [
                "file",
                "category",
                "reason",
                "x",
                "y",
                "width",
                "height",
                "pixels",
                "at_edge",
            ]
        )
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
            if (
                context
                and status != "invalid_ids"
                and check_context(pixels, rel, context)
            ):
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
    if context:
        report.close()
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
