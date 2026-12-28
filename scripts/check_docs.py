"""Check the pages of this repository against the documentation contract.

- Each relative link points to a file that exists, and each #anchor to a
  heading in that file.
- Each skill's SKILL.md starts with YAML frontmatter that has a name and a
  description. Without it, an agent does not find the skill.
- No page has an em dash, a requirement identifier (FR-001, SC-002, NFR-003),
  a user story, an acceptance scenario, or "MUST" outside quotes and code.
- No sentence of a page under components/ or adr/ has more than 25 words, the
  limit of Simplified Technical English. Code, headings, tables and HTML are
  not sentences, and the text of a link counts, not its target.
- Each ADR in adr/ has the shape of adr/template.md: its file name, its title,
  its date, its status and its sections. A superseded ADR names a successor
  that exists, and each "ADR NNNN" of a page names an ADR that exists.

templates/ holds files for other repositories, so their links are not checked.
"""

import datetime
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP = ("node_modules", ".just", ".git", ".specify")
CODE = re.compile(r"```.*?```", re.S)
INLINE = re.compile(r"`[^`\n]*`")
RULES = [
    (re.compile("—"), "em dash"),
    (re.compile(r"\b(?:FR|SC|NFR)-\d{3}\b"), "requirement identifier"),
    (re.compile(r"\bUser Stor(?:y|ies)\b"), "user story"),
    (re.compile(r"\bAcceptance Scenarios?\b"), "acceptance scenario"),
    (re.compile(r'(?<!")\bMUST\b(?!")'), "MUST"),
]
EXEMPT = {"CODE_OF_CONDUCT.md", "AI_POLICY.md", "LICENSE"}
WORDS = 25
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
ITEM = re.compile(r"([-*+]|\d+\.)\s+")
HEADING = re.compile(r"#{1,6}(\s|$)")
SPLIT = re.compile(r"(?<=[.?!])\s+(?=[A-Z`*\[(])")
ADR_NAME = re.compile(r"(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
ADR_STATUS = re.compile(r"superseded by \[(\d{4})\]\(((\d{4})-[a-z0-9-]+\.md)\)")
ADR_SECTIONS = ["Context", "Decision", "Rejected alternatives", "Consequences", "Sources"]
ADR_REF = re.compile(r"\bADR (\d{4})\b")


def pages():
    # The pages are what git has or would add: tracked files and new ones,
    # without what .gitignore leaves out. A walk of the tree also read the
    # pages of a local worktree in .worktrees/, on another branch.
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.md"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    for p in sorted(ROOT / f for f in listed):
        if not p.exists():
            continue
        rel = p.relative_to(ROOT)
        if any(part in SKIP for part in rel.parts) or rel.name in EXEMPT:
            continue
        if ".agents" in rel.parts:
            continue
        yield p


def slug(heading):
    h = INLINE.sub(lambda m: m.group(0)[1:-1], heading.strip().lower())
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")


def anchors(path, cache={}):
    if path not in cache:
        text = CODE.sub("", path.read_text())
        cache[path] = {slug(h) for h in re.findall(r"^#+ (.*)$", text, re.M)}
    return cache[path]


def prose(text):
    return INLINE.sub("", CODE.sub("", text))


def sentences(raw):
    # A paragraph or a list item is one block. A block splits into sentences
    # at an end mark that a capital, a code span, a link or a bracket follows.
    out, block, fence = [], [], False

    def flush():
        if block:
            out.extend(p for p in SPLIT.split(" ".join(block)) if p.strip())
            block.clear()

    for line in raw.splitlines():
        st = line.strip()
        if st.startswith("```"):
            flush()
            fence = not fence
            continue
        if fence:
            continue
        if not st or HEADING.match(st) or st.startswith(("|", "<", ">")):
            flush()
            continue
        if ITEM.match(st):
            flush()
            st = ITEM.sub("", st, count=1)
        block.append(st)
    flush()
    return out


def adrs(problems):
    # The numbers of the ADRs, after a check of each against adr/template.md.
    folder = ROOT / "adr"
    numbers = {}
    for p in sorted(folder.glob("*.md")):
        if p.name in ("README.md", "template.md"):
            continue
        rel = p.relative_to(ROOT)
        m = ADR_NAME.fullmatch(p.name)
        if not m:
            problems.append(f"{rel}: the name of an ADR is NNNN-slug.md")
            continue
        n = m.group(1)
        if n in numbers:
            problems.append(f"{rel}: ADR {n} is also {numbers[n]}")
        numbers[n] = p.name
        lines = CODE.sub("", p.read_text()).splitlines()
        if not lines or not re.fullmatch(rf"# {n}\. \S.*", lines[0]):
            problems.append(f"{rel}: the title is not '# {n}. <the decision>'")
        dates = [l[8:] for l in lines if l.startswith("- Date: ")]
        try:
            if len(dates) != 1 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dates[0]):
                raise ValueError
            datetime.date.fromisoformat(dates[0])
        except ValueError:
            problems.append(f"{rel}: no one '- Date: YYYY-MM-DD' line")
        status = [l[10:] for l in lines if l.startswith("- Status: ")]
        s = ADR_STATUS.fullmatch(status[0]) if len(status) == 1 else None
        if len(status) != 1 or (status[0] != "accepted" and not s):
            problems.append(f"{rel}: the status is not 'accepted' or 'superseded by [NNNN](NNNN-slug.md)'")
        elif s and (s.group(1) != s.group(3) or not (folder / s.group(2)).exists()):
            problems.append(f"{rel}: the successor does not exist: {status[0]}")
        heads = [l[3:] for l in lines if l.startswith("## ")]
        want = [h for h in ADR_SECTIONS if h in heads or h != "Rejected alternatives"]
        if heads != want:
            problems.append(f"{rel}: the sections are {heads}, not {want}")
    return numbers


def main():
    problems = []
    numbers = adrs(problems)
    for p in pages():
        rel = p.relative_to(ROOT)
        raw = p.read_text()
        text = prose(raw)
        lines = text.splitlines()
        for n, line in enumerate(lines, 1):
            for rx, what in RULES:
                if rx.search(line):
                    problems.append(f"{rel}: {what}: {line.strip()[:100]}")
            for ref in ADR_REF.findall(line):
                if ref not in numbers:
                    problems.append(f"{rel}: no ADR {ref}: {line.strip()[:100]}")
        if rel.parts[0] in ("components", "adr"):
            for sentence in sentences(raw):
                if len(LINK.sub(r"\1", sentence).split()) > WORDS:
                    problems.append(f"{rel}: over {WORDS} words: {sentence[:80]}")
        if rel.parts[0] == "templates":
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            file, _, anchor = target.partition("#")
            dest = (p.parent / file).resolve() if file else p
            if not dest.exists():
                problems.append(f"{rel}: missing link target: {target}")
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                problems.append(f"{rel}: missing anchor: {target}")
    for skill in sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md")):
        head = skill.read_text().split("\n---", 1)[0]
        rel = skill.relative_to(ROOT)
        if not head.startswith("---\n"):
            problems.append(f"{rel}: no YAML frontmatter")
        for key in ("name", "description"):
            if not re.search(rf"^{key}:", head, re.M):
                problems.append(f"{rel}: frontmatter has no {key}")
    for line in problems:
        print(line)
    print(f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
