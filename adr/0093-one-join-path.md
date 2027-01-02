# 0093. An agent joins only with a bootstrap token over NATS

- Date: 2027-01-01
- Status: accepted

## Context

osapi has 5 join paths for an agent. Each path has its own checks, its own tests
and its own failure modes. A dead host needs a manual delete of its admission, a
gap of use case 2. The design of osapi-io/osapi#2526 runs NATS in operator mode
only ([ADR 0092](0092-nats-in-operator-mode-only.md)).

## Decision

An agent joins with a bootstrap token, over NATS. This is the one join path. An
admin admit is a bootstrap token for one machine ID that works one time.

The join gives the agent its NATS credentials and its shared renew user. It also
pins the recovery key ([ADR 0094](0094-a-root-key-signs-members-and-policy.md)).

## Rejected alternatives

- Keep the 5 paths. Each one must then work on each NATS setup, and a fix in one
  path does not fix the others.
- A join over HTTPS to the controller. The agent then needs to reach the
  controller, and the agent needs to reach only NATS.

## Consequences

- The integration test of each use case runs the token join. CI runs it on
  operator mode.
- `osapi apply` makes the token of each host that it installs. A person makes a
  token only to admit one machine by hand.
- The pages of the join and the admission change with the phase that builds the
  join.

## Sources

- osapi-io/osapi#2526, section 11 (Identity and security) and principle 6.
