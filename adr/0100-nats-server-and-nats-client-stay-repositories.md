# 0100. nats-server and nats-client stay repositories, and osapi uses NATS only through them

- Date: 2027-01-01
- Status: accepted

## Context

osapi embeds a NATS server through `nats-server`. It connects to the server
through `nats-client`. osapi is the only consumer of each of the two
repositories ([The transport](../ARCHITECTURE.md#the-transport)). Each wraps one
end of the upstream library of NATS.

osapi does not use the server only through `nats-server`. `internal/bus` and
`internal/bus/storekey` import the upstream server directly, and
`internal/bus/server` wraps `nats-server` a second time:

```sh
cd ~/git/osapi-io/osapi
git grep -l 'nats-io/nats-server/v2' origin/main -- '*.go' ':!*_test.go'
```

The high availability of osapi-io/osapi#2526 adds NATS clusters, the move from
one server to three, and the replacement of a dead server. That work uses more
of the server. The review of the whole system asked if the two repositories must
go into osapi, because osapi is their only consumer.

## Decision

`nats-server` and `nats-client` stay repositories. osapi uses the server only
through `nats-server`. It connects to NATS only through `nats-client`, as it
does today.

In the phase of osapi-io/osapi#2526 that builds high availability, osapi removes
its second wrapper of `nats-server` and its direct imports of the upstream
server. `nats-server` releases its pending fix, and osapi uses that release. A
call to the server that `nats-server` does not have goes into `nats-server`
first, as a client call goes into `nats-client` first.

## Rejected alternatives

- Move the two wrappers into osapi. There is one repository less and no version
  to update. But the upstream API then goes into each package of osapi that
  needs it. Nothing then keeps one place that sets the spans, the metrics, the
  logging and the reconnection policy.
- Keep the second wrapper and the direct imports. Two wrappers of one server do
  the same job, and a fix in one does not fix the other.

## Consequences

- Each end of NATS has one place: the server in `nats-server`, and the
  connections in `nats-client`
  ([The transport](../ARCHITECTURE.md#the-transport)).
- A change that needs a new call to the server has a pull request in
  `nats-server`, and a release, before the pull request in osapi.
- The NATS work of the high availability adds methods to `nats-server`, not to
  `internal/bus`.

## Sources

- osapi-io/osapi#2526, Decision 9 and section 13 (The order).
