# 0081. The agent signs its old file state again, with a check of its disk

- Date: 2027-01-01
- Status: accepted

## Context

[ADR 0077](0077-each-job-is-sealed-to-each-recipient.md) makes the agent sign
each record that it writes. Each reader ignores a record with no signature. The
state of a file is such a record, in the file-state bucket, at
`<machine ID>.<hash of the path>`. It tells which files osapi deployed on the
host. The bucket has no TTL, so the records of a release stay after an upgrade.

A release with `osapi install` keeps its state at an upgrade
([ADR 0068](0068-install-runs-the-migrations-of-a-release.md)). v0.4.0 and
v0.4.1 are such releases. A delete of the file state with no signature loses it.
An undeploy of a file that v0.4.x deployed then does nothing, because
managedfile `Remove` leaves a file with no record in place. `file stale` drops
the file too.

The install of ADR 0068 runs each migration as root before the services start.
It does not need NATS, and NATS can be down at that step. A signed record goes
to NATS with the key of the agent, through the NATS user of the agent.

## Decision

Each agent signs its own file state again one time, at its first start on the
new build. It signs a record only when the file on its disk still has the hash
of the record. It deletes each other record, and writes a timeline event with
the reason. It keeps the row of the migration in a ledger of its own, in the
form of the ledger of the host.

The reason: only the running agent has NATS and its NATS user. Only the check of
its disk makes an old record safe to sign.

## Rejected alternatives

- A delete of each record with no signature, as for the timeline. It loses the
  state of each file that a release deployed.
- A migration in `osapi install`. The install must then reach NATS with the NATS
  user of the agent, before the services start.
- A signature on each old record with no check of the disk. An agent then signs
  a record that a different client wrote before the upgrade, and osapi manages a
  file that it did not deploy.

## Consequences

- A file that did not change since its deploy keeps its state. A file that
  changed, or that is not there, loses its state. The next job that writes it
  makes its state again, as on a new host.
- A migration that needs NATS and the key of the agent runs in the agent. It is
  a second place of migrations, beside the install.
- The ledger of the agent is `/var/lib/osapi/agent/migrations.json`. The agent
  can write it, and the ledger of the host is a file of root.
- The timeline and the time last seen from before the upgrade do not tell what
  is on a host. The controller deletes them at its start, so the timeline
  history from before the upgrade goes.

## Sources

- https://github.com/osapi-io/osapi/issues/2509
- [Agent identity](../components/osapi/agent-identity.md#each-record-that-the-agent-writes)
