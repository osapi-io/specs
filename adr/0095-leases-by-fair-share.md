# 0095. The controllers share the leases by fair share, with no assigner

- Date: 2027-01-01
- Status: accepted

## Context

[ADR 0072](0072-an-assigner-gives-the-slices.md) splits the keys of a keyed
reconciler into slices. One reconciler, `assigner`, with one lease, gives each
slice to one controller in a slice map. The assigner is code of its own, and its
failover is a second failover.

The controller-manager of Kubernetes takes one lease for the whole process. Its
other instances wait.

## Decision

Each controller takes leases up to its fair share. There is no assigner.

- A loop that is keyed by host has S slices. A key goes to slice
  `hash(key) mod S`. The hash never changes, and S is part of the lease key.
  Each other loop has S = 1.
- The fair share is `ceil(total leases / eligible members)`, over each lease of
  each loop and slice. Thus the loops spread also with S = 1.
- An eligible member advertises the loop and does not drain.
- Each member takes a lease that was free for more than one expiry, also above
  its share.
- A member gives back at most one lease in each expiry. It gives back only a
  lease that a different eligible member under its share can take.
- A new member counts after it was live for 2 expiries.
- A change of S takes new leases only when no lease of the old S is live.

A lease keeps the clock model of today: the monotonic clock of the watcher, not
a NATS TTL. A holder renews every 5 seconds, fences itself at 15 seconds and its
lease expires at 20 seconds. That is longer than a Raft election of 4 to 9
seconds.

## Rejected alternatives

- The assigner (ADR 0072). It needs its own code, its own lease and its own
  failover, and a map that each controller reads.
- One lease for each process. The other controllers then only wait.
- A NATS TTL on the lease. NATS sets a TTL only when it makes the key, and each
  server expires on its own clock.

## Consequences

- A rebalance moves at most one lease for each member in each expiry. A fourth
  controller that joins three, with about 165 leases, gets its share in about 4
  to 5 minutes.
- A change of S stops that loop for one lease expiry.
- The test of 10,000 hosts sets the default S.

## Sources

- osapi-io/osapi#2526, Decision 2 and section 9 (Layer 2: controllers).
