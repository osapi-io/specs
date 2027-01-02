# 0099. The refactor ships as one release, v0.5.0, with one migration from v0.4.1

- Date: 2027-01-01
- Status: accepted

## Context

The refactor of osapi-io/osapi#2526 has 7 phases, R0 to R6.
[ADR 0082](0082-each-release-is-compatible-with-the-last-minor.md) keeps each
released form for one minor release, serves the agents of the last minor, and
moves stored state only through a migration. Each release of a phase adds a
window of compatibility.

[ADR 0068](0068-install-runs-the-migrations-of-a-release.md) makes
`osapi install` run the migrations of a release, as root on the host, before the
services start.

## Decision

The phases run on one refactor branch, and osapi releases the result one time,
as v0.5.0. A build between two phases runs only in the lab. It needs no
migration, because it converges as a new install does.

ADR 0082 stays as it is, from v0.4.1 to v0.5.0:

- Each changed form works for one minor release as a deprecated alias. The
  aliases come from the golden files of v0.4.1 and one table of renames.
- The v0.5.0 controller serves the v0.4.1 agents on their old subjects, keys and
  JWTs, until each Host reports v0.5.0. The status of the Host shows each agent
  on the old form. The next release removes that path.
- A feature that needs the new agent waits on each host until the host reports
  v0.5.0.
- Stored state migrates one time, from v0.4.1.

There is one exception, for security. The permission resource that names two
kinds (SURFACE-2), and the NATS permissions of the agent role (JOBS-4, JOBS-5),
change at v0.5.0 with no alias.

There is one migration mechanism: a registered list, with one ledger.
`osapi install` runs the steps on a host, as ADR 0068 decided. A loop with a
lease runs the steps on the stores. It converts the v0.4.1 forms when each
member is on v0.5.0.

## Rejected alternatives

- A release for each phase. Each release adds a window of old forms, agents one
  release behind and a data conversion.
- Keep the old forms of the two security gaps for the v0.4 agents. The gaps then
  stay open for one more minor release.
- Each migration in `osapi install` (ADR 0068). A step on the stores then runs
  on each host, before each member runs the new release.

## Consequences

- An install of v0.5.0 refuses to start on stores older than v0.4.1, and says
  so.
- The compatibility gate closes its gaps in R1. Each DSL and generator gets the
  removal mark and `Deprecated`. A check finds a new required field or flag, and
  a tighter check.
- One pull request at the end closes osapi-io/osapi#2526.

## Sources

- osapi-io/osapi#2526, Decisions 3, 4, 7 and 14, and section 13 (The order).
