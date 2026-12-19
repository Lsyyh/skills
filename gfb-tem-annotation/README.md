# Glomerular TEM pre-annotation

Use this skill to prepare or revise glomerular transmission electron microscopy masks in batches. The [B5 label guide](SKILL.md) covers local crops and stitched panoramas, including two pooled foot-process groups and context-aware cleanup.

![Synthetic masks illustrating seam repair and context-aware cleanup](assets/workflow.svg)

## Example

> 使用 $gfb-tem-annotation 批量预标注指定目录中的肾小球电镜图。保留原始文件，修补实际 Mask 的接缝，按上下文清理碎片，输出逐图质检表和待复核区域。

## Check exported masks

Run from this directory with Python 3, NumPy and Pillow installed.

```bash
python scripts/check_masks.py ./final --min-coverage 90 > qc.csv
```

For optional spatial checks, install SciPy and add `--context regions.csv` with a new output path. Review the zero-based bounding boxes for possible foot-process contact conflicts and endothelium surrounded by lumen. The checker leaves masks unchanged.

The checker scans `*_labels.png` recursively. It flags incompatible formats, residual seam labels, invalid IDs and low coverage. Check image alignment and anatomical boundaries separately. Coverage measures the fraction of labeled pixels. A high value does not establish anatomical accuracy.

This skill provides annotation instructions and an export checker. It includes no trained model or patient images.
