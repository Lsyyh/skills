---
name: paper-overview-figure
description: Design or refine an academic method Overview figure through a text layout, optional image-generated composition drafts, an editable SVG, and review of human edits. Use for conceptual framework figures, not quantitative plots or standalone illustrations.
---

# Paper Overview Figure

Create a figure that a reader can follow with its caption without the method section. Optimize for the paper's actual contribution and the visual reading order, not a complete inventory of implementation details. Treat the user's latest marked-up figure and comments as design authority while checking methodological claims against the current manuscript or code.

## Establish the brief

Read the relevant method description and inspect any supplied figure before proposing a composition. Identify the deployed input-to-output path, training-only supervision, stage boundaries, the two or three ideas the figure must teach, and details better left to the text. Record what each arrow, shape, color, and loss represents. A sequence of method stages is not automatically a sequence of separate networks.

Ask the user **one early, bundled set of concise questions** about consequential unknowns. Cover both method semantics and visual preferences, for example: which modules or comparisons are essential, what is training-only or frozen, whether arrows mean tensor flow or conceptual progression, target venue/column width, desired density, palette or reference figures, and required editable format. Ask only what the supplied paper, files, or prior answers do not settle. Offer clear options when useful. Continue inspecting sources or sketching unaffected parts while awaiting answers. Do not turn routine design choices into repeated permission requests; preserve the user's answers through later iterations.

## 1. Fix the composition in text

Draft a compact left-to-right schematic before generating an image. Show one main path, stage markers, auxiliary supervision, and any small insets or legend. Specify what is deliberately omitted. Use a simple text box or Mermaid when it helps the user correct topology cheaply. Resolve the reading order and the role of each component before polishing it. If a process is easier to explain in an inset or short equation, remove its internal detail from the main spine.

Separate **method progression** from **strict tensor flow**. An Overview arrow can connect stages conceptually, but the drawing and caption must not imply a wrong classifier input, label leak, mask at inference, trainable frozen reference, or loss feeding forward into the model. When the user prefers a compact conceptual arrangement, favor a small label or caption clarification over a sprawling auxiliary branch.

## 2. Explore concrete visual arrangements

After the text structure is settled, use image generation to explore a small number of concrete arrangements unless the user requests a text sketch or direct vector work. State the canvas aspect ratio, primary flow, stage treatment, relative sizes, inset positions, visual grammar, and exclusions. Use generated images to judge placement and density, not as authority for formulas, labels, arrows, or scientific facts. Inspect each draft against the text schematic and the user's comments. Revise the prompt for a specific structural problem rather than generating near-identical variations.

## 3. Build and inspect the editable figure

Translate the agreed composition into native SVG elements or another editable vector source. Group meaningful components. Keep labels as text where practical, embed only genuinely raster assets, and retain a reproducible source when formulas become vector outlines. Typeset equations with a math renderer rather than approximating subscripts by eye. Give shapes, colors, fill, outlines, and line styles distinct jobs; a legend should decode non-obvious symbols without repeating obvious labels from the diagram.

Plan visual depth at both component and pipeline scale. Use restrained background washes to group stages or connect an inset to its output, and reserve shadows or slight extrusion for larger structural components such as encoders, heads, and inset panels. Keep repeated small feature symbols flat so the diagram does not become noisy. If using shadows, keep their direction, offset, hue, and strength consistent. Curved, tapered, or gradient-filled links can show how an inset expands into a main-path output; place these links behind every component, formula, and label they touch. A link's own shadow is optional and usually unnecessary when its gradient and outline already establish the relationship. Preserve semantic hierarchy: depth cues should clarify grouping and flow, not suggest an extra model operation or turn a training-only branch into the inference path.

Render a preview at the intended paper size. Inspect the whole page and crowded crops for text overlap, inconsistent spacing, excessive empty regions, contrast, arrow direction, ambiguous icon meaning, depth hierarchy, and whether the figure remains legible after reduction. Check that connector curves do not visually run through labels even when layered behind them. Compare every depicted supervision signal and data path with the method of record. Adjust component placement before adding decoration. Verify the SVG parses and the preview renders after the final edit.

## 4. Review human revisions and finish

When the user returns an edited figure, review **that version** first. Separate required semantic corrections from optional stylistic changes. Do not repeatedly reopen settled layout or style choices without a concrete error. If a label, symbol, or arrow can be inferred naturally, avoid adding redundant explanation. If the user asks for wording, give one preferred concise replacement and explain only the ambiguity it resolves.

Write a short caption that makes the figure self-contained: name the stages, their core contribution, the role of auxiliary insets, the training-only/inference boundary, and any essential distinction the picture cannot safely show. Do not repeat all labels or thresholds already in the paper. Keep the final editable source and preview easy to locate. Remove intermediate versions only after checking references and any mirrored asset package, and rebuild a package only when the task includes one.
