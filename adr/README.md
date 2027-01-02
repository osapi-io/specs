# Architecture decision records

An architecture decision record (ADR) records one decision about the design of
osapi-io. It tells what was decided, why, which options were rejected, and what
follows from it. An accepted ADR is settled.

A page under `components/` tells what the system is and how it operates, in the
present tense. An ADR tells why the system is that way, and that the question is
closed. Thus a reviewer who reads the page also knows which designs not to
question again.

```sh
ls adr/                        # the records, by number
rg -m1 '^# ' adr/0*.md         # the title of each record
rg -l -i 'extension' adr/      # the records of an area
```

## When to write an ADR

Write an ADR for a decision that has all three of these properties:

1. It is hard to reverse. Code, stored data, a protocol or the habits of users
   depend on it.
2. It surprises a reader who does not know the context. Without the record, a
   reviewer asks to change it.
3. It is the result of a real trade-off. A different option had a real
   advantage, and the decision went against it.

A rule of the process is not an ADR. The order of merges, the review labels and
how agents operate go in [CONTRIBUTING.md](../CONTRIBUTING.md) and
[AGENTS.md](../AGENTS.md). A choice that a page can state with its reason in one
sentence, and that nobody questions, is not an ADR.

One decision is one ADR. When two sources record the same decision, write one
ADR that links the two.

Write the ADR in the same change as the page that the decision changes. When the
owner decides something during a different change, write the ADR in that change.

## The template

[template.md](template.md) has the shape. It is a short form of the template of
Michael Nygard, from
[architecture-decision-record](https://github.com/architecture-decision-record/architecture-decision-record).
It adds the date, the rejected alternatives and the sources:

```markdown
# 0008. A root broker runs each root operation

- Date: 2026-12-05
- Status: accepted

## Context

## Decision

## Rejected alternatives

## Consequences

## Sources
```

- The file is `adr/NNNN-slug.md`. The number has four digits. The slug is the
  title in short lowercase words with hyphens.
- A new ADR gets the next free number: one more than the highest number that
  `adr/` ever had. Nobody uses a number again, also the number of an ADR that
  moved out of `adr/`. This command gives the highest number:
  `git log --name-only --format= -- adr/ | rg -o '^adr/([0-9]{4})' -r '$1' | sort -u | tail -1`.
- The title is the decision as a statement, not a question.
- The date is the date of the decision, not the date of the file.
- Rejected alternatives is optional. Remove it when no other option was real.
- Sources links the issue comment, the pull request or the page of the decision.
  An ADR does not copy a private note, a name or an email address.
- An ADR is usually one screen long.

## Status and supersede

An ADR is `accepted` when it merges. After that, its decision does not change.
[Change an accepted ADR](#change-an-accepted-adr) tells what you can change in
the record.

To change a decision, write a new ADR. Its context names the old ADR, and its
rejected alternatives give the old decision and the reason that it no longer
holds. In the same change, set the status of the old ADR to
`superseded by [NNNN](NNNN-slug.md)`, with the number of the new ADR. Thus the
history of a decision is in `adr/`, and a page keeps no history.

## Change an accepted ADR

You can make only these changes to an accepted ADR. None of them changes a
decision.

- Correct a fact or a link.
- Move the design detail of the ADR to the page of its subject. Merge it with
  the text that is there. The ADR keeps its decision, the context of that
  decision, its rejected alternatives, its consequences and its sources.
- Split an ADR that has two decisions into two ADRs. The first ADR keeps its
  number, the first decision, and the parts of each section that are about the
  first decision. The second ADR is `accepted`. It gets the next free number,
  and the date and the sources of the second decision. It also gets the parts of
  each section that are about the second decision. The title of each ADR is its
  own decision. A superseded ADR that names the first ADR continues to name it.
- When an ADR does not meet the bar of
  [When to write an ADR](#when-to-write-an-adr), move it out of `adr/`. Its
  decision or its rule goes to the location where it belongs: the page of its
  subject, a `CONTRIBUTING.md` or `AGENTS.md`. If that location already states
  it, do not write it again. An ADR that supersedes a different ADR, or that a
  different ADR supersedes, stays in `adr/`.

After a move out of `adr/`, change each link and each `ADR NNNN` citation of the
ADR. Point it to the location of the decision or the rule. `just test` fails on
each one in specs that you do not change. After a split, change each link and
each citation of the second decision to the second ADR. The first ADR still
exists, so no check finds such a citation. Read each line that the command below
gives for the number of the first ADR.

Do this in specs and in each other repository. This command finds a link and a
citation in each repository:

```sh
cd ~/git/osapi-io
for r in $(gh repo list osapi-io --no-archived --visibility public --json name -q '.[].name'); do
  git -C "$r" fetch -q origin main &&
    git -C "$r" grep -nE 'ADR NNNN([^0-9]|$)|adr/NNNN-' origin/main -- . | sed "s|^origin/main|$r|"
done
```

The pull request of the change tells what moved, and where it went.

## How a page links an ADR

A page gives the reason of a decision in one sentence, at the first location
where the decision shows. The link to the ADR goes next to that sentence:

```markdown
The broker runs each root operation, because a sudo rule cannot check the
arguments of a call ([ADR 0008](../../adr/0008-root-broker.md)).
```

A page does not tell who decided, or when. The ADR has the date and the source.

## How a reviewer uses ADRs

Before a review, read the ADRs of the area of the change. An accepted ADR is
settled. Do not ask the author to undo it, and do not block a change that obeys
it.

A reviewer who disagrees with an ADR writes a note that does not block the
merge. The note gives the evidence, and proposes a new ADR that supersedes the
old one. The owner decides.

## The check

`just test` runs `scripts/check_docs.py`. The check fails when:

- the name of a file is not `NNNN-slug.md`, or two files have one number
- the title is not `# NNNN.` with the number of the file, then the decision
- the date or the status is missing, or does not have the shape of the template
- the sections are not the sections of the template, in its order
- a superseded ADR names a successor that does not exist
- a page names `ADR NNNN`, and no ADR has that number

A link to an ADR file that does not exist fails as each other broken link does.
