# Paper Overview Figure

A [Claude Code](https://code.claude.com/docs/en/skills) / [Codex](https://developers.openai.com/codex) skill for designing and refining the **Overview figure** of an academic paper — the conceptual method figure a reader can follow with its caption alone, without reading the method section.

## What it does

The skill drives a four-stage workflow:

1. **Fix the composition in text** — a compact left-to-right text/Mermaid schematic before any image is generated: one main path, stage markers, auxiliary supervision, deliberate omissions. Resolves reading order and the role of each component cheaply.
2. **Explore visual arrangements** — optional image-generation drafts to judge placement and density, treating them as layout references, never as authority for formulas, labels, or scientific facts.
3. **Build the editable figure** — native SVG (or other editable vector source) with grouped components, real text labels, math-rendered equations, a preview rendered at paper size, and a semantic check of every arrow against the method of record.
4. **Review human revisions** — the user's marked-up figure is design authority; required semantic corrections are separated from optional style churn, and the skill writes a self-contained caption.

It also separates **method progression** from **strict tensor flow**, so the figure never implies label leak, a mask at inference, or a loss feeding forward into the model.

## Installation

This skill lives in the [Lsyyh/skills](https://github.com/Lsyyh/skills) collection. Clone the repo and link the skill directory you want:

```bash
git clone https://github.com/Lsyyh/skills.git
mkdir -p ~/.claude/skills   # or ~/.codex/skills

# symlink (stays in sync with the repo checkout)
ln -s "$PWD/skills/paper-overview-figure" ~/.claude/skills/paper-overview-figure

# or copy a snapshot
cp -r skills/paper-overview-figure ~/.claude/skills/
```

The skill is a single `SKILL.md` prompt file — no dependencies, no build step.

## Usage

Ask Claude to create or refine an overview figure, e.g.:

> Use the paper-overview-figure skill to draft the Overview figure for my method section in `method.tex`.

The skill will ask one bundled set of questions (essential modules, training-only vs. inference components, arrow semantics, venue/column width, palette), then proceed through text schematic → drafts → editable SVG → caption.

## Files

```
SKILL.md          # the skill: trigger description + full workflow
agents/openai.yaml # Codex agent metadata (display name / short description)
```

## License

MIT
