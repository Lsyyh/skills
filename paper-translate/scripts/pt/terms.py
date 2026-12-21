"""Terminology audits and pattern counts over a translation's parts and slices.

Usage: python -I -X utf8 pt/terms.py <tool> [args...]
Tools:
    term_audit      Audit the zh slices against the term tables of a glossary (terms and counts only).
    term_drift      Terminology drift between the Chinese parts: English counts against candidate forms.
    pattern_counts  Per-part occurrence counts of regex patterns in the English and Chinese parts.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# ---- term_audit (from qa/term_audit.py) ----
CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
COMMAND = chr(92)
MACROS = (
    "texttt",
    "url",
    "cite",
    "citep",
    "citet",
    "citealp",
    "label",
    "ref",
    "pageref",
)


def clean(line: str) -> str:
    text = re.sub(r"(?<!\\)%.*$", "", line)
    text = re.sub(r"(?<!\\)\$+[^$]*\$+", " ", text)
    for name in MACROS:
        text = re.sub(
            re.escape(COMMAND + name) + r"\*?(?:\[[^\]]*\])*\{[^{}]*\}", " ", text
        )
    text = re.sub(
        re.escape(COMMAND + "includegraphics") + r"(?:\[[^\]]*\])?\{[^}]*\}", " ", text
    )
    text = re.sub(re.escape(COMMAND + "href") + r"\{[^}]*\}", " ", text)
    return text


def strip_parens(text: str) -> str:
    for _ in range(3):
        text = re.sub(r"[\uff08(][^\uff09)]*[\uff09)]", " ", text)
    return text


def load_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")


def section_id(heading: str) -> str:
    match = re.match(r"(\d+(?:\.\d+)*)", heading)
    return match.group(1) if match else ""


def glossary_terms(path: Path, sections: set[str]) -> list[tuple[str, str]]:
    terms: list[tuple[str, str]] = []
    current = ""
    for line in load_lines(path):
        if line.startswith("#"):
            current = section_id(line.lstrip("#").strip())
            continue
        if current not in sections or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] == "English" or set(cells[0]) <= set("-: "):
            continue
        en_alts = [strip_parens(c).strip(" *`") for c in cells[0].split(" / ")]
        zh_alts = [strip_parens(c).strip(" *`") for c in cells[1].split(" / ")]
        en_alts = [c for c in en_alts if re.search(r"[A-Za-z]", c)]
        zh_alts = [c for c in zh_alts if CJK.search(c)]
        # position-wise pairing when both sides list the same number of alternatives
        pairs = (
            list(zip(en_alts, zh_alts))
            if len(en_alts) == len(zh_alts)
            else [(en, zh) for en in en_alts for zh in zh_alts]
        )
        terms.extend(pairs)
    return terms


def term_pattern(en: str) -> re.Pattern[str]:
    tail = r"(?:e?s)?(?![A-Za-z])" if " " not in en else r"(?![A-Za-z])"
    return re.compile(r"(?<![A-Za-z])" + re.escape(en) + tail, re.IGNORECASE)


def term_audit(argv: list[str]) -> int:
    """Audit the zh slices against the term tables of a glossary (terms and counts only).

    Usage: term_audit <paper_dir> [--sections 2,8] [--min-en N] [--detail <report.md>]

    Terms are read from the glossary sections given by --sections (default 1.1,1.3;
    a section is a "#" heading whose text starts with that number; rows have the
    form `| English | Chinese | note |`; " / " separates alternatives, parenthesised
    parts are dropped). The glossary is _work/glossary_core.md when it exists, else
    _work/glossary.md. The slices are the line-aligned pairs _work/en_t<N>.tex and
    _work/zh_t<N>.tex. For every term the script counts, with comments, math,
    \\texttt, \\url, citations, labels, references and includegraphics removed:
      en       occurrences of the English term in the English slices
      zh_term  occurrences of the Chinese term in the translated zh lines
      zh_en    occurrences of the English term in translated zh lines outside
                parentheses (i.e. not a first-occurrence annotation)
    A term is flagged when en >= min-en and zh_term == 0 (candidate never used:
    possible drift) or when zh_en > 0 (English left in running text). Only terms
    and counts are printed, never sentences.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    min_en = int(argv[argv.index("--min-en") + 1]) if "--min-en" in argv else 2
    detail = argv[argv.index("--detail") + 1] if "--detail" in argv else ""
    sections_arg = (
        argv[argv.index("--sections") + 1] if "--sections" in argv else "1.1,1.3"
    )
    sections = {s.strip() for s in sections_arg.split(",")}
    options = {"--min-en", "--detail", "--sections"}
    positional = [
        arg
        for index, arg in enumerate(argv)
        if not arg.startswith("--") and (index == 0 or argv[index - 1] not in options)
    ]
    paper = Path(positional[0])
    work = paper / "_work"
    core = work / "glossary_core.md"
    glossary = core if core.exists() else work / "glossary.md"
    terms = glossary_terms(glossary, sections)
    slices = sorted(path.name[3:-4] for path in work.glob("en_t*.tex"))
    en_lines = {code: load_lines(work / f"en_{code}.tex") for code in slices}
    zh_lines = {code: load_lines(work / f"zh_{code}.tex") for code in slices}
    translated = sum(
        1
        for code in slices
        for a, b in zip(en_lines[code], zh_lines[code])
        if a != b and CJK.search(b)
    )
    print(
        f"glossary {glossary.name} sections {sorted(sections)}: terms {len(terms)}; "
        f"translated zh lines {translated} in slices {slices}"
    )
    report: list[str] = []
    n_missing = n_left = 0
    for en, zh in terms:
        pattern = term_pattern(en)
        per = {
            code: sum(len(pattern.findall(clean(a))) for a in en_lines[code])
            for code in slices
        }
        n_en = sum(per.values())
        n_zh_term = 0
        n_zh_en = 0
        zh_files: list[str] = []
        for code in slices:
            for a, b in zip(en_lines[code], zh_lines[code]):
                if a == b or not CJK.search(b):
                    continue
                text = clean(b)
                n_zh_term += text.count(zh)
                left = len(pattern.findall(strip_parens(text)))
                n_zh_en += left
                if left:
                    zh_files.append(code)
        files = sorted(set(zh_files))
        if n_en >= min_en and n_zh_term == 0:
            n_missing += 1
            report.append(
                f"MISSING | {en} | {zh} | en={n_en} {per} | zh_en={n_zh_en} {files}"
            )
        elif n_zh_en:
            n_left += 1
            report.append(
                f"ENGLISH-LEFT | {en} | {zh} | en={n_en} | zh_term={n_zh_term} | zh_en={n_zh_en} {files}"
            )
    print(
        f"flagged: candidate never used {n_missing}, English left in zh text {n_left}"
    )
    for line in report:
        print(line)
    if detail:
        Path(detail).write_text("\n".join(report) + "\n", encoding="utf-8")
        print(f"detail written: {len(report)} rows to {Path(detail).name}")
    return 0


# ---- term_drift (from qa/term_drift.py) ----
COMMENT = re.compile(r"(?<!\\)%.*")
LIANG = "\u826f\u6784"  # the parallel well / ill family: two characters each
FEI = "\u975e\u826f\u6784"
TERMS = [
    (
        "well-structured",
        r"well[- ]structured",
        [
            LIANG,
            r"\u826f\u7ed3\u6784",
            r"\u7ed3\u6784\u826f\u597d",
        ],
    ),
    (
        "ill-structured",
        r"ill[- ]structured",
        [
            FEI,
            r"\u52a3\u6784",
            r"\u52a3\u7ed3\u6784",
            r"\u4e0d\u826f\u7ed3\u6784",
            r"\u7ed3\u6784\u4e0d\u826f",
        ],
    ),
    (
        "ill-defined",
        r"ill[- ]defined",
        [
            r"\u4e0d\u826f\u5b9a\u4e49",
            r"\u6b20\u5b9a\u4e49",
            r"\u75c5\u6001",
            r"\u975e\u826f\u5b9a\u4e49",
        ],
    ),
    ("problem space", r"problem spaces?", [r"\u95ee\u9898\u7a7a\u95f4"]),
    (
        "problem solving",
        r"problem solving",
        [
            r"\u95ee\u9898\u6c42\u89e3",
            r"\u95ee\u9898\u89e3\u51b3",
        ],
    ),
    (
        "heuristic",
        r"heuristic",
        [
            r"\u542f\u53d1\u5f0f",
            r"\u542f\u53d1\u6cd5",
            r"\u52a9\u63a2",
            r"\u8bd5\u63a2",
        ],
    ),
    (
        "chess",
        r"\bchess\b",
        [
            r"\u56fd\u9645\u8c61\u68cb",
            r"(?<!\u56fd\u9645)\u8c61\u68cb",
            r"\u4e0b\u68cb",
        ],
    ),
    ("production", r"\bproductions?\b", [r"\u4ea7\u751f\u5f0f", r"\u751f\u4ea7\u5f0f"]),
    ("architect", r"architects?", [r"\u5efa\u7b51\u5e08", r"\u8bbe\u8ba1\u5e08"]),
    ("enumerat", r"enumerat\w*", [r"\u679a\u4e3e", r"\u5217\u4e3e"]),
    (
        "evok",
        r"evok\w*",
        [r"\u5524\u8d77", r"\u5f15\u53d1", r"\u6fc0\u53d1", r"\u5524\u51fa"],
    ),
    (
        "notic",
        r"notic\w*",
        [
            r"\u6ce8\u610f",
            r"\u89c9\u5bdf",
            r"\u5bdf\u89c9",
            r"\u7559\u610f",
        ],
    ),
    ("adapt", r"adapt\w*", [r"\u9002\u5e94", r"\u81ea\u9002\u5e94"]),
    ("evaluat", r"evaluat\w*", [r"\u8bc4\u4f30", r"\u8bc4\u4ef7", r"\u6c42\u503c"]),
    ("generator", r"generators?", [r"\u751f\u6210\u5668", r"\u751f\u6210\u5f0f"]),
    ("constraint", r"constraints?", [r"\u7ea6\u675f", r"\u9650\u5236\u6761\u4ef6"]),
    (
        "criterion",
        r"criteri(?:on|a)",
        [r"\u5224\u636e", r"\u51c6\u5219", r"\u6807\u51c6"],
    ),
    (
        "memory",
        r"\bmemory\b",
        [r"\u8bb0\u5fc6", r"\u5b58\u50a8", r"\u8bb0\u5fc6\u5e93"],
    ),
    (
        "in the large",
        r"in the large",
        [
            r"\u5927\u5c3a\u5ea6",
            r"\u5b8f\u89c2",
            r"\u6574\u4f53\u4e0a",
            r"\u5927\u5c40",
        ],
    ),
    (
        "in the small",
        r"in the small",
        [
            r"\u5c0f\u5c3a\u5ea6",
            r"\u5fae\u89c2",
            r"\u5c40\u90e8",
            r"\u5c0f\u5c40",
        ],
    ),
]

# BEGIN_BIB / END_BIB / COMMENT are shared with pattern_counts below
# (identical constants in both source scripts).
BEGIN_BIB = chr(92) + "begin{thebibliography}"
END_BIB = chr(92) + "end{thebibliography}"


def term_drift_body(text: str) -> str:
    start = text.find(BEGIN_BIB)
    if start >= 0:
        end = text.find(END_BIB, start)
        text = text[:start] + text[end + len(END_BIB) :]
    return "\n".join(COMMENT.sub("", line) for line in text.split("\n"))


def counts(text: str, pattern: str) -> int:
    return len(re.findall(pattern, text, flags=re.IGNORECASE))


def term_drift(argv: list[str]) -> int:
    """Terminology drift between the Chinese parts: English term counts against candidate forms.

    Usage: term_drift <paper_dir> [<paper_dir> ...]

    For every term of the built-in table the English pattern is counted in
    _work/part<N>.tex (comments stripped) and each Chinese candidate pattern in
    _work/zh_part<N>.tex; comments and the bibliography are skipped. One line per
    term: the counts per part. A Chinese candidate that is nowhere the glossary
    form but shows a non-zero count is a drift suspect. Output is term-level only.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    for paper in map(Path, argv):
        work = paper / "_work"
        en = [
            term_drift_body(p.read_text(encoding="utf-8"))
            for p in sorted(work.glob("part[0-9].tex"))
        ]
        zh = [
            term_drift_body(p.read_text(encoding="utf-8"))
            for p in sorted(work.glob("zh_part[0-9].tex"))
        ]
        print(f"== {paper.name}: parts en={len(en)} zh={len(zh)}")
        for label, english, candidates in TERMS:
            en_counts = [counts(text, english) for text in en]
            rows = []
            for candidate in candidates:
                hits = [counts(text, candidate) for text in zh]
                if sum(hits):
                    rows.append(f"{candidate}={hits}")
            print(f"{label:<16} en={en_counts} | " + "  ".join(rows))
    return 0


# ---- pattern_counts (from qa/pattern_counts.py) ----
def pattern_counts_body(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.find(BEGIN_BIB)
    if start >= 0:
        end = text.find(END_BIB, start)
        text = text[:start] + text[end + len(END_BIB) :]
    return "\n".join(COMMENT.sub("", line) for line in text.split("\n"))


def pattern_counts(argv: list[str]) -> int:
    """Per-part occurrence counts of regex patterns in the English and Chinese parts (counts only).

    Usage:
        pattern_counts <paper_dir> <label>=<regex> [<label>=<regex> ...]
        pattern_counts <paper_dir> --file <patterns.txt>

    The patterns are applied case-insensitively to _work/part<N>.tex (rows "enN")
    and _work/zh_part<N>.tex (rows "zhN") after comments and the bibliography are
    stripped. Patterns are ASCII only (CJK via \\uXXXX escapes); nothing but the
    counts is printed. The shell of this machine mangles brackets and parentheses
    in arguments, so patterns with metacharacters go through --file.
    """
    sys.stdout.reconfigure(encoding="utf-8")
    args = list(argv)
    pattern_file = None
    if "--file" in args:
        index = args.index("--file")
        pattern_file = Path(args[index + 1])
        del args[index : index + 2]
    paper = Path(args[0])
    specifications = args[1:]
    if pattern_file is not None:
        specifications += [
            line.strip()
            for line in pattern_file.read_text(encoding="utf-8").split("\n")
            if line.strip()
        ]
    terms = [
        (arg.split("=", 1)[0], re.compile(arg.split("=", 1)[1], flags=re.IGNORECASE))
        for arg in specifications
    ]

    width = max(9, max(len(label) for label, _ in terms))
    print("row".rjust(6), " ".join(label.rjust(width) for label, _ in terms))
    for prefix in ("part", "zh_part"):
        for path in sorted((paper / "_work").glob(f"{prefix}[0-9].tex")):
            text = pattern_counts_body(path)
            print(
                f"{prefix}{path.stem[-1]}".rjust(6),
                " ".join(
                    str(len(pattern.findall(text))).rjust(width) for _, pattern in terms
                ),
            )
    return 0


TOOLS = {
    "term_audit": term_audit,
    "term_drift": term_drift,
    "pattern_counts": pattern_counts,
}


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
