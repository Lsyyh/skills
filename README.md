# skills

A collection of personal [Claude Code](https://code.claude.com/docs/en/skills) / [Codex](https://developers.openai.com/codex) skills for academic research workflows. Each subdirectory is a self-contained skill — see its README for details.

## Available skills

| Skill | Description |
|-------|-------------|
| [gfb-tem-annotation](gfb-tem-annotation/) | Pre-annotate glomerular TEM images, repair mask seams, clean scattered labels in context, and check batch exports. |
| [paper-overview-figure](paper-overview-figure/) | Design or refine an academic method Overview figure: text layout → image-generation drafts → editable SVG → caption and human-edit review. |
| [paper-translate](paper-translate/) | Translate academic papers (arXiv/LaTeX source or sourceless/scanned PDFs) into verified Chinese PDFs with staged CLI scripts, subagent guides, and deterministic QA gates. |
| [software-copyright-optimizer](software-copyright-optimizer/) | Optimize Chinese software copyright (CPCC) filings: diagnose AI/template boilerplate, refactor source code cleanly with AST/equivalence checks, draft evidence-backed manuals/forms, and verify Times New Roman A4 Word layout. |

## Installation

```bash
git clone https://github.com/Lsyyh/skills.git
mkdir -p ~/.claude/skills   # or ~/.codex/skills

# symlink (stays in sync with the repo checkout)
ln -s "$PWD/skills/paper-overview-figure" ~/.claude/skills/paper-overview-figure

# or copy a snapshot
cp -r skills/paper-overview-figure ~/.claude/skills/
```

## License

MIT — see [LICENSE](LICENSE).
