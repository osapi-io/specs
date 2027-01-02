# High availability

This page is the design of high availability in the target of
[osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526). Nobody
built it yet. The phase R3 of the refactor builds it, and the phase R2 builds
the parts of the agent. When a part is built, its text moves to the page of its
subject, and this page loses it.

osapi runs as one or more controllers on one NATS server, or on a JetStream
cluster of three or five servers. Each controller serves the API and runs a fair
share of the loops. No controller is a standby. The decisions are in
[ADR 0092](../../adr/0092-nats-in-operator-mode-only.md),
[ADR 0094](../../adr/0094-a-root-key-signs-members-and-policy.md),
[ADR 0095](../../adr/0095-leases-by-fair-share.md),
[ADR 0096](../../adr/0096-generation-fence-and-epoch.md),
[ADR 0090](../../adr/0090-one-rollout-with-a-budget.md) and
[ADR 0100](../../adr/0100-nats-server-and-nats-client-stay-repositories.md).

## The goal

- osapi has no single point of failure, and each controller is active, for up to
  about 10,000 hosts.
- NATS and the controllers are two layers. The admin selects each one apart.
- NATS JetStream is the only store of record. A controller keeps only caches
  that it makes again from NATS.
- A person installs and changes each shape with `osapi apply -f`. The leases,
  the slices, the epochs and the member list have defaults, and a person never
  sets them ([What a person does](principles.md#what-a-person-does)).

These parts of osapi already run on each controller, and the design keeps them:

- The API verifies the JWT of each request and keeps no session. MCP is
  stateless. A wait for a job is a watch of a KV key, and the timeline reads
  NATS. Thus each controller can answer each request.
- The controllers answer the joins, the renewals and the rotations in the queue
  group `osapi-controllers`.
- A write at the revision that it read protects each shared record.
- An agent has a list of NATS URLs, `agent.nats.urls`. When a server stops, the
  agent connects to a different one.

## Layer 1: NATS

- NATS is one server, or a JetStream cluster of 3 or 5 servers that
  `osapi apply` installs. JetStream uses Raft, so osapi writes no consensus
  code.
- The replicas of each store come from the count of the servers that `apply`
  installs: R1, R3 or R5. A free setting is only for a NATS that osapi does not
  own.
- The consumer of an agent has 1 replica, because 20,000 consumers with 3
  replicas take about 38 minutes to make (BUGS-7).
- osapi uses the server only through `nats-server`
  ([ADR 0100](../../adr/0100-nats-server-and-nats-client-stay-repositories.md)).

A consumer with 1 replica lives on one server. Thus the agent keeps the last
`JOBS` sequence that it acked, in its key in `control`. When its consumer is
gone for one expiry, the agent deletes it. Then it makes it again, from that
sequence plus 1. The agent also keeps a done set of job IDs in that key. Thus an
operation such as a reboot never runs twice when its consumer is made again
([ADR 0091](../../adr/0091-one-job-for-each-host-subject.md)). The fence covers
the object steps.

### A NATS that osapi does not own

NATS runs in operator mode only
([ADR 0092](../../adr/0092-nats-in-operator-mode-only.md)). A NATS that osapi
does not own trusts the operator of osapi as a second trusted operator. Or its
admin adds the signing keys of osapi to an account. `apply` prints the steps for
the admin. `apply` refuses a NATS that is not in operator mode.

### From one server to three

`apply` moves one server to three through a snapshot:

1. `apply` saves a snapshot of the stores.
2. It installs the cluster of three servers, with empty data.
3. It restores the snapshot into the cluster.

A move in place would delete the streams. Writes stop during the move, and the
hosts keep running.

### Replace a dead NATS server

1. `apply` removes the dead peer first, with `$JS.API.SERVER.REMOVE`. A user of
   the system account sends it, and the meta leader answers it.
2. `apply` installs the new server under a new name.
3. `apply` waits until the stream info of each stream shows R peers.
4. Then `apply` waits until `Healthz` reports each peer as current.

Never use the old name again on an empty disk. That server forgets its Raft
vote.

### The routes and the trust

The routes use TLS, and osapi has no CA. Each server keeps its self-signed
certificate. The trust is the bundle of the certificates of the servers. Go
accepts a certificate that is in its pool of roots as a chain of one certificate
(`crypto/x509`, `verify.go`).

nats-server always verifies the two sides of a route, and it uses one pool for
the two (`opts.go` of nats-server v2.15.4). A Go server accepts a client
certificate only with the client use. Thus the certificate of each server has
the server use and the client use. It also names the address that the routes
dial.

The join `ca` and the `ca_file` of the routes carry the bundle
([an agent trusts the servers](transport.md#an-agent-trusts-the-servers-as-the-controller-trusts-them)).
The `nats-cert` reconciler adds the next certificate of a server to the bundle
before that server uses it, as for one server today
([the rotation](agent-join.md#a-rotation-of-the-nats-servers-certificate)).

## Layer 2: the controllers

osapi runs one or more controllers, and each one is the same. Each controller
serves the API, which holds no state. A client reaches the controllers through
DNS or a list of URLs ([The clients](#the-clients)). The agents talk only to
NATS.

### Leases

A lease is a key in `control`. It lets one member run one slice of one loop. A
lease keeps the clock model of `lease.go` today: the monotonic clock of the
watcher, not a NATS TTL. NATS sets a TTL only when it makes a key, and each
server expires a key on its own clock.

- A holder renews at the revision of its own last write.
- A holder fences itself when it has no good renewal by the expiry minus one
  renewal. It measures from the send time of its last good renewal.
- Each step of a lease has a deadline of one renewal interval.

A holder renews every 5 seconds, fences itself at 15 seconds, and its lease
expires at 20 seconds. That is longer than a Raft election of 4 to 9 seconds.

### Slices and fair share

There is no assigner ([ADR 0095](../../adr/0095-leases-by-fair-share.md)). A
loop that is keyed by host has S slices. A key goes to slice `hash(key) mod S`.
The hash never changes, and S is part of the lease key. Each other loop has S =
1\.

Each controller takes free leases up to its fair share,
`ceil(total leases / eligible members)`. The count is over each lease of each
loop and slice, so the loops spread also with S = 1.

- An eligible member advertises the loop and does not drain.
- Each member takes a lease that was free for more than one expiry, also above
  its share.
- A member gives back at most one lease in each expiry. It gives back only a
  lease that a different eligible member under its share can take.
- A new member counts after it was live for 2 expiries.
- A change of S takes new leases only when no lease of the old S is live. The
  loop stops for one lease expiry.

A fourth controller that joins three, with about 165 leases, gets its share in
about 4 to 5 minutes. The test of 10,000 hosts sets the default S. The test runs
again in R4 and R6. The controller-manager of Kubernetes takes one lease for the
whole process. osapi spreads the leases over each controller.

### The fence and the epoch

The agent is the fence
([ADR 0096](../../adr/0096-generation-fence-and-epoch.md)).

- The agent keeps the highest generation that it applied for each object `uid`
  and step. It refuses a lower generation.
- The epoch comes before the generation. The epoch is the version of the member
  list that the root key signs. An agent never takes a lower version.
- An agent refuses each job that a member signed under a lower epoch than its
  member list.
- `apply` keeps the last version that it signed next to the cluster file. A
  restore ends with a new member list at a higher version. Thus a restore voids
  each restored job, the operations too.

The start marker of a job stays, for an agent that stops during a run. An object
write stays a compare-and-swap.

## The keys

A root key, which a person keeps offline, signs the member list and the policy
in the spec ([ADR 0094](../../adr/0094-a-root-key-signs-members-and-policy.md)).
It does not sign each write of a spec.

- A recovery key, which the agent pins at its join, can only sign a new root
  key.
- The member list has a version, and an agent refuses a lower one.
- Each member has an identity key on the list. The identity key signs the
  working keys of the member, for signatures and for encryption. These keys
  rotate with no person.
- The scoped NATS signing keys of the account are in the account JWT, which only
  the operator key signs. They change only through `apply`, with the operator
  key next to the cluster file. Thus a build can also change only the account
  JWT (INSTALL-5).
- The JWTs of an agent are short, and the agent renews them. Thus a removal is a
  renewal that stops (BUGS-4).
- The vault key is wrapped only to the members on the current list. A removal
  makes a new vault key and encrypts each value again. `apply` then tells the
  admin to rotate the secrets.
- A v0.4 agent pinned no root key. The controller key that it trusts signs one
  hand-off of the root key, so no host joins again.

### Remove a member

A planned removal has three steps:

1. The member stops issuing JWTs to agents.
2. It waits for one lifetime of a JWT.
3. Then its key leaves the account JWT.

A forced removal is for a member that an attacker holds. The server closes each
connection that the key of the member signed.

At its join, each agent keeps one shared renew user. `apply` issues it from a
key that it keeps with the operator key, not from the key of a member. The renew
user can only publish the renew subject. The agent key signs each renew request,
and the answer is a JWT bound to the nkey of the agent. Thus the agent gets new
credentials, and no host joins again.

## Changes to control hosts

The person with the root key runs `apply` for each change of version, because
`apply` signs the digests of the build. Thus `apply` updates the control hosts
over SSH, one at a time
([ADR 0090](../../adr/0090-one-rollout-with-a-budget.md)). The next host starts
when two gates pass:

- the member is live again
- NATS `Healthz` reports each stream as current

kubeadm and the servers of Nomad upgrade in the same way. The host reconciler
rolls only the agent hosts. SSH is only for this and for the bootstrap, in
parallel with a bound (INSTALL-4).

## Failure

| Failure              | Effect with 3 servers                                                                                                                                             | Effect with 5 servers |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------- |
| 1 NATS server        | writes pause 4 to 9 s on the streams that it led; the agents whose consumer was on it get jobs again in about one expiry                                          | the same              |
| 2 NATS servers       | writes and jobs stop; API writes answer 503; the hosts keep running, because systemd keeps the units up; the heartbeat grace starts again when the quorum returns | as for 1 server       |
| 3 NATS servers       | as for 2 of 3                                                                                                                                                     | writes and jobs stop  |
| the quorum, for ever | restore the last snapshot into a new cluster                                                                                                                      | the same              |
| a controller         | its leases move in one expiry; the other controllers answer the API                                                                                               | the same              |
| a partition          | the minority side cannot write or renew, so its loops stop; its reads can be stale                                                                                | the same              |

## Snapshots

`osapi snapshot save` copies each store but `control`. After a restore, the
leases and the markers of `control` are stale. A restore makes `status` again
from the agents and the loops.

- A snapshot records its release. A restore runs the migrations from that
  release.
- The snapshots run on a schedule, and they are kept off the NATS hosts.
- A restore ends with a new member list at a higher version
  ([The fence and the epoch](#the-fence-and-the-epoch)).

## The clients

The CLI and the SDK use a list of controller URLs. `controller.client.url`
becomes `controller.client.urls`, as `agent.nats.urls` is a list.
`controller.client.tls.fingerprint` becomes the set of the API fingerprints of
the members. The CLI has no NATS connection, so `apply` writes that set from the
member list. `client.New` of the SDK has a list of base URLs.

A client tries the next URL only when it sent no byte of the request. That is a
dial error, a TLS handshake error, or an error before the `WroteHeaders` hook of
`httptrace`. Then the controller did not read the request, so a retry does not
do a write two times. Each other error returns to the caller.

A controller that stops closes its listener first, so a new connection to it
gets a dial error. An SDK client can also use an idle connection that the
controller closed. Go does not retry a POST on it, because it cannot replay the
body of a POST (`shouldRetryRequest` in `net/http/transport.go`). The
`WroteHeaders` hook shows that the client sent no header, so it tries the next
URL.

A load balancer or a DNS name for the controllers also works. The UI uses its
own origin already. The certificate of the API is then the certificate of the
admin, as `tls.api` of the cluster file. Each controller serves MCP.

## What the UI and the CLI show

The API gives each value, and the UI and the CLI only show it. The values come
through the generic API of the objects of R1, so they do not ship in an old
shape.

- the members and their health
- the leases and their holders
- the NATS servers, and the replicas of each store
- the controller that answered

Each answer of the API has the header `Osapi-Controller`, with the ID and the
host of the controller that answered. The SDK returns it, and `--json` shows it.
The UI shows the controller that serves the page.

Each new command and endpoint is in the `osapi` skill, with its `--json` use.

## Audit and spans

Each take of a lease, give-back, fence and expiry writes an audit entry and
makes a span. A renewal writes no audit entry, and its span is `lease.step`.
Each change of a member, each snapshot and each restore also writes an entry and
makes a span.

| Audit entry           | When                                                                                |
| --------------------- | ----------------------------------------------------------------------------------- |
| `lease.take`          | a member takes a lease, also an event of the timeline                               |
| `lease.give_back`     | a member gives back a lease to a member under its share                             |
| `lease.fence`         | a holder fences itself, because it has no good renewal                              |
| `lease.expire`        | a lease expires, and a different member can take it                                 |
| `member.add`          | `apply` signs a member list with a new member, a local entry                        |
| `member.remove`       | `apply` signs a member list without a member, planned or forced, a local entry      |
| `snapshot.save`       | `osapi snapshot save` writes a snapshot                                             |
| `snapshot.restore`    | `osapi snapshot restore` puts a snapshot back                                       |
| `secret.rewrap`       | a removal makes a new vault key, and each value is encrypted again                  |
| `nats.account.update` | `apply` signs the account JWT of osapi again                                        |
| `natsauth.copy`       | the install on a NATS host writes an operator JWT, `resolver.conf` or a system user |

| Span                  | Around                                                        |
| --------------------- | ------------------------------------------------------------- |
| `lease.step`          | each renewal of a lease, and each write that takes one        |
| `lease.fence`         | each fence of a holder                                        |
| `lease.give_back`     | each give-back of a lease                                     |
| `lease.expire`        | each expiry of a lease that a member sees                     |
| `member.add`          | each signature of a member list with a new member, in `apply` |
| `member.remove`       | each signature of a member list without a member, in `apply`  |
| `members.verify`      | each check of a member list by an agent or a controller       |
| `job.start_marker`    | each KVCreate of the start marker of a job on an agent        |
| `snapshot.save`       | each save of a snapshot                                       |
| `snapshot.restore`    | each restore of a snapshot                                    |
| `secret.rewrap`       | each wrap or new encryption of a value                        |
| `nats.account.sign`   | each new signature of an account JWT                          |
| `nats.operator.write` | each write over SSH of an operator JWT or `resolver.conf`     |

No key, data key or token is an attribute of a span or a field of an audit
entry, and a test checks it.

## How the tests show it

The lab has two clusters, as osapi-io/osapi-lab#213 gives them: an all-in-one
cluster, and an HA cluster with three control VMs. A test of 10,000 simulated
agents also runs. The mode of the simulated agents is in osapi, behind a build
tag, and osapi-lab runs it.

The integration scenarios of the use cases run on the default path: operator
mode and the token join, in CI and in the lab. These scenarios gate R3:

- use case 1: apply a cluster file with three controllers and three NATS servers
- use case 2: replace a control host, and remove a member, planned and forced
- use case 8: upgrade with a broadcast that runs, and agents one minor release
  behind
- use case 9: stop a controller, and stop a NATS server. Its agents get jobs
  again. Replace a dead NATS server. Lose the quorum, and restore a snapshot
- use case 10: rotate each key and certificate, the root key with the recovery
  key

The lab of R3 also confirms that a move in place of one server to three deletes
the streams.

## What this page does not cover

The order of the build. osapi-io/osapi#2526 has the phases.

How an agent joins. The join is one bootstrap token over NATS
([ADR 0093](../../adr/0093-one-join-path.md)), and [agent join](agent-join.md)
has the join of today.
