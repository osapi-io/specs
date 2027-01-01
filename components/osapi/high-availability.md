# High availability

This page is a design. osapi-io/osapi#2298 tracks it. When a part is built, its
text moves to the page of its subject, and this page loses it.

osapi runs as a set of controllers on a cluster of NATS servers. Each controller
serves the API and does reconcile work at the same time. No controller is a
standby. The decisions are in
[ADR 0070](../../adr/0070-controllers-trust-a-keyring.md),
[ADR 0071](../../adr/0071-reconcilers-share-keys-by-partitions.md),
[ADR 0072](../../adr/0072-apply-installs-a-nats-cluster.md) and
[ADR 0073](../../adr/0073-a-holder-fences-itself-and-effects-have-keys.md).

## The goal

- Each controller answers each request of the API, and does a share of the
  reconcile work.
- The work continues after the loss of one controller, or of one NATS server of
  three. No person does a step.
- NATS JetStream, with three replicas, is the only store of record. A controller
  keeps only caches that it makes again from NATS.
- A new controller does a share of the work, and the other controllers do not
  restart.

These parts of osapi already run on each controller, and the design keeps them:

- The API verifies the JWT of each request and keeps no session. MCP is
  stateless. A wait for a job is a watch of a KV key, and the timeline reads
  NATS. Thus each controller can answer each request.
- The controllers answer the joins, the renewals and the rotations in the queue
  group `osapi-controllers`.
- The audit sinks read one durable consumer that the controllers share.
- A write at the revision that it read (CAS) protects the shared records. These
  are the admission records, the join tokens, the cluster spec, the rollout, the
  approvals, and the records of keys and certificates.
- An agent has a list of NATS URLs, `agent.nats.urls`. When a server stops, the
  agent connects to a different one.

## The keyring

Each controller keeps its own keys in its own signer, and no key leaves its host
([ADR 0044](../../adr/0044-key-signer.md),
[the keys of the signer](signer.md#the-keys)). The fleet trusts a set of keys,
the keyring. A new controller joins the keyring as an agent joins the fleet. An
admin or `osapi cluster apply` admits it, then a member adds its entry
([ADR 0070](../../adr/0070-controllers-trust-a-keyring.md)).

The keyring is a chain of signed versions in the bucket `keyring`. It replaces
the record `pki.controller` of the state bucket. Each version has one entry for
each member controller:

```json
{
  "version": 7,
  "signed_by": "eccbc87e4b5ce2fe28308fd9f2a7baf3",
  "signature": "<signature of the current controller key of signed_by in version 6>",
  "members": [
    {
      "id": "eccbc87e4b5ce2fe28308fd9f2a7baf3",
      "host": "control-1",
      "controller": { "current": "<ed25519>", "next": "<ed25519>", "previous": "<ed25519>" },
      "token": "<ed25519>",
      "build": "<ed25519>",
      "vault": "<x25519>",
      "nats": { "agent": "<nkey>", "join": "<nkey>", "controller_key": "<nkey>" },
      "operator": "<nkey of an operator signing key>",
      "system": "<nkey of a user of the system account>",
      "api_fingerprint": "<sha256 of the API certificate>"
    }
  ]
}
```

The `id` of a member is the machine ID of its host. The registration of the
controller already has it. Thus a controller has the same ID after a restart.

### The chain of versions

Each version is its own key, `keyring.<version>`, and its KVCreate is its only
write. No controller deletes a version. The bucket keeps two entries of each
key, so a reader sees each second write. A reader refuses a version key with a
second entry, such as a delete or a new create.

nats.go makes the stream of a KV bucket with `AllowRollup` true, and a publish
with `Nats-Rollup` leaves one entry (`kv.go` of nats.go v1.56.0). Thus osapi
makes the stream of the `keyring` bucket with `allow_rollup_hdrs: false` and
`deny_purge: true`.

1. The first controller makes version 1 with its own entry, and signs it with
   its controller key.
2. The `current` controller key of a member of version N signs version N+1. A
   next, a previous or a retired key does not sign a version.
3. An agent or a controller accepts version N+1 only when that key signed it. An
   agent that missed a version reads each version after its own, in order.

Before the version that removes a member, a different member revokes the NATS
users of the removed member on each server.
[The members after the first apply](#the-members-after-the-first-apply) has the
order. Thus the removed member cannot write to the bucket. An agent accepts no
version that the removed member signs, also when the agent missed the removal. A
member that an attacker holds can add a key. A controller key already has that
trust, because it signs each job.

### What each key signs

| Use                         | The key of each member                               | Who verifies              |
| --------------------------- | ---------------------------------------------------- | ------------------------- |
| Jobs                        | `controller`, with its next and previous key         | each agent                |
| API tokens                  | `token`                                              | each controller           |
| Builds                      | `build`                                              | each agent and controller |
| Values of the `nats` vault  | `vault`, an X25519 key pair                          | the signer of each member |
| The users of osapi on NATS  | `nats`, three scoped signing keys of osapi's account | each NATS server          |
| The account JWT of osapi    | `operator`, an operator signing key                  | each NATS server          |
| The send of the account     | `system`, a user of the system account               | each NATS server          |
| The API certificate, on TLS | `api_fingerprint`                                    | the CLI                   |

A controller signs each job with its current key. An agent verifies a job
against the current, the next and the previous key of each member. The
`agent-follow` loop of each agent reads the keyring, as it reads
`pki.controller` each 10 seconds today
([the rotation of the controller's key](agent-identity.md#the-rotation-of-the-controllers-key)).
Each controller rotates its own key. It adds its next key to its own entry, and
signs that version with its current key.

An API token is an EdDSA JWT. The token key of the controller that issues it
signs it, and its `kid` is the `id` of that member. Each controller verifies a
token against the keyring, so a token from one controller works on each. Phase 1
removes the HS256 keys and `controller.api.security.signing_keys`, with no
period of compatibility
([ADR 0031](../../adr/0031-no-backward-compatibility.md)).
`osapi controller token generate` asks the signer on its host.

Each controller already has its own build key, in a list in NATS
([the builds of the fleet](build-signatures.md)). The keyring replaces that
list. Thus an agent trusts a build key only when a member signed a version that
has it.

### The secrets of the `nats` vault

Today the `nats` vault encrypts each value with one AES-256-GCM key, in the
signer of one host ([the vault key](vaults.md#the-vault-key)). In the design,
each value has its own data key, and AES-256-GCM encrypts the value with it. The
vault wraps the data key to the X25519 public key of each member, as `age` wraps
a file key for each recipient. The envelope records the keyring version that it
wraps to. The signer of each member keeps the private key, and unwraps a data
key on request.

A writer wraps to the newest keyring version that it verified. The
`secret-rewrap` reconciler watches the vault bucket and the keyring. It wraps
each value with a lower version again. Thus a value that a controller writes on
an old version also gets the wraps of the new version.

When a controller joins, `secret-rewrap` wraps each data key for it too. When a
member leaves, `secret-rewrap` encrypts each value again under a new data key,
for the members that stay. A new data key is necessary, because the removed host
can keep the data keys that it unwrapped.

A new data key does not protect a value that the removed host already read. It
also does not change an earlier version in the history of the bucket, which
keeps its old wraps. Thus the admin rotates each secret after a removal, and
`cluster apply` tells the admin to do this.

### The keys of NATS

In operator mode, a controller signs the JWT of each NATS user with a scoped
signing key of osapi's account
([what each NATS setup needs](agent-join.md#what-each-nats-setup-needs)). There
are three: for the agents, for the join, and for the credential of the
controller key (`scopeTemplates` in `internal/natsauth/natsauth.go`). An account
JWT holds a map of signing keys, `SigningKeys` of `nats-io/jwt` v2.9.1. Thus
osapi's account lists the three scoped keys of each member. Each server then
accepts a user JWT from each member.

The auth callout of nats-server v2.15.4 also accepts a response from each
unscoped signing key of the callout account (`auth_callout.go`). An admin's
server with the auth callout in config mode names one issuer key, in
`issuer_key_file`. Several controllers then need that one key on each host, and
ADR 0070 does not permit that. Thus that mode serves one controller.

A controller signs osapi's account JWT again at each
[revocation](agent-join.md#revocation), with an operator signing key,
`operator-signing.nk`. It sends the account with a user of the system account,
`system_creds_file`. Each member has its own operator signing key and its own
system user. The operator JWT lists the operator signing key of each member.

Today `Revoker.Send` starts each send from the local `account_jwt_file`, and the
`revocation` reconciler runs in mode `each`. With several members, the members
then send different account JWTs. Thus osapi's account JWT is one record in
NATS. A member changes it with a CAS, and each send starts from that record.

Each NATS server loads the operator JWT from its config. Thus a change of the
members puts a new operator JWT on each NATS host
([the members after the first apply](#the-members-after-the-first-apply)).

The NATS process answers `controller.key` for each controller key of the
keyring, in place of one `controller.pub`. The build of phase 1 measures how a
new account JWT reaches each server, and each server that starts again.

## The partitions and their owners

A reconciler with a key for each thing splits its keys into P partitions, by a
stable hash of the key
([ADR 0071](../../adr/0071-reconcilers-share-keys-by-partitions.md)). These
reconcilers are `cluster`, `hostname`, `pending-confirm`, `stale-machine` and
`job-cut`. P is the flag `controller.reconcilers.partitions`, with the default
32 ([ADR 0048](../../adr/0048-defaults-in-flags.md)).

A reconciler with P = 1 has one lease. These are `nats-cert`, `secret-rewrap`,
the eviction of a full job store, and `conditions`. `conditions` watches each
key of the registry, but it also reads each key in one sweep each 10 minutes.
Thus it keeps one partition.

The keys of the rollout record are the hosts of its open batches
(`Progress.Queue` in `internal/clusterspec/rollout.go`). Thus the hosts of one
rollout are in many partitions, and the controllers share the one record
`rollout`. Each write of that record is a CAS at the revision that it read, with
no fencing token ([the fence](#the-fence)).

Each partition has its own lease, `lease.<name>.<p>`, in the reconcile bucket.
It is the lease of today ([the framework](reconcilers.md#the-framework)). The
holder renews it each 5 seconds with a CAS, and another controller takes it
after 15 seconds with no change. The reconcilers in mode `each` do not change
([the loops of each process](reconcilers.md#the-loops-of-each-process)).

Each partition also has its own status and its own timeline ring. Today a
reconciler in mode `leader` has one writer of `status.<name>` and of
`timeline.<name>.<slot>`. With P holders, those keys would have P writers:

```text
cluster, P = 32     lease.cluster.0 ... lease.cluster.31
                    status.cluster.0 ... status.cluster.31
                    timeline.cluster.<p>.<slot>
nats-cert, P = 1    lease.nats-cert.0, status.nats-cert.0
```

With P = 32, the controllers hold 164 leases: 160 for the five reconcilers with
keys, and 4 for the reconcilers with P = 1. They renew them with 33 writes each
second, for all controllers together.

### The owner of a partition

The owner of a partition is its rendezvous owner among the live members that run
its reconciler. The registration of a controller lists the reconcilers that it
runs. Each controller computes `owner(p)`: the member with the highest
`hash(id, reconciler, p)`. This needs no coordinator. When a member leaves, only
its partitions move. When a member joins, only the partitions that it now owns
move, 1/N of them on average.

A member is live when its registration changed in the last 15 seconds, the lease
expiry. The reader measures the age from the revision that it saw change, with
its own monotonic clock. It does not compare the clocks of two hosts.

The `controller-heartbeat` reconciler writes the registration each 5 seconds,
with a deadline of 5 seconds. Thus one late write does not make a member not
live, and health does not change for it. Today it writes each 10 seconds, with a
deadline of 10 seconds.

A controller takes only the leases of the partitions that it owns. When it holds
a lease that it does not own, it cancels the handlers of that partition. It
releases the lease when they end, at most 5 seconds later, as a stop of the
manager waits today. The lease decides who runs a partition, not the owner. Thus
two controllers that see different live members do not both run one partition.

An owner can be live and still not take its lease, for example when its lease
step is stuck. Thus the registration also reports the count of the lease steps
that succeeded. A member whose count did not change in the last 15 seconds is
not in the rendezvous set, so the owners of its partitions change.

When a controller stops, it deletes its registration and releases each lease, so
the new owners take the leases of its partitions at once. After a crash, the new
owners take the leases after the expiry of 15 seconds. A new holder reconciles
each key of the partition one time, as a controller does at its start.

The `rebalance` reconciler, in mode `each`, computes the owners, and takes and
releases the leases ([ADR 0027](../../adr/0027-loops-are-reconcilers.md)).

Each controller uses the same P. With a different P, one key is in partition 3
on one controller and in partition 7 on a different one, with two leases.
`cluster apply` writes the same P to each controller, and the registration
reports it. A controller takes no partition lease while a live member reports a
different P, and health is then `degraded`.

## The fence and the effects that happen once

A holder can pause, for example after `SIGSTOP` or on a slow disk. Then two
controllers hold the lease for a short time. The holder fences itself, and each
effect happens one time
([ADR 0073](../../adr/0073-a-holder-fences-itself-and-effects-have-keys.md)).

### The fence

A renew that finds a CAS conflict, or a different holder, fences the holder at
once. The holder cancels the context of each handler of that partition, as a
lost lease does today.

A renew that gets no answer does not fence at once. The holder records the time
at which it sent each renew that succeeded, by its monotonic clock. When the
last such time is 10 seconds old, the holder fences. That is the lease expiry
minus one renew interval, or two renews with no answer. Another controller can
take the lease only 15 seconds after it saw the last change, so this fence comes
5 seconds before.

The monotonic clock of Go does not advance while a host sleeps. After the host
wakes, the first renew finds the new holder and fences at once. The idempotency
keys cover the work between the wake and that renew.

A handler does not get a fixed deadline, because a Go context cannot move its
deadline, and each good renew moves the fence. The lease step has its own
deadline of one renew interval, so a renew that hangs does not delay the next
one. A handler that does not read its context can still run after the fence. The
idempotency keys cover that case.

The value of the lease keeps the revision of the take, the fencing token. A
record that only one partition writes keeps the token of its writer, such as
`status.<name>.<p>`. A write to it is a CAS at the revision that it read, and it
does not replace a record with a higher token. Thus an old holder cannot replace
the work of a new holder. No write compares the tokens of two partitions. Thus a
record that many partitions write is a CAS with no token.

### The idempotency keys

A publish to a stream and an audit write cannot check a lease. Thus each effect
has an idempotency key, from the reconciler, the key and the generation of the
desired record. A retry that the reconciler intends adds its attempt count,
which the record of the reconciler keeps.

Each effect has a marker, `effect.<idempotency key>` in the reconcile bucket.
The marker keeps the token of its writer and a done state:

1. The holder makes the marker with KVCreate, with its token and `done: false`.
2. It does the effect.
3. It sets `done: true` with a CAS.

A holder that finds a marker with `done: false` and a lower or the same token
does the effect again, and sets `done: true`. A done marker prevents a second
effect, also after `DeleteJob` or the eviction of a full store deletes the job
record. The reconciler deletes each marker with the record of its generation.

| Effect                                 | A second try adds nothing, because                                                                                                                           |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| A job of `Fix`, such as an install job | the job ID is a version 5 UUID of the idempotency key. When KVCreate finds `jobs.<id>`, the holder sends the notification again with the same `Nats-Msg-Id`. |
| An audit entry of a reconciler         | the entry has a fixed ID from the idempotency key, and its publish has that ID as `Nats-Msg-Id`.                                                             |
| A confirm                              | the confirm is a CAS at the revision that the holder read, so a second confirm finds a conflict.                                                             |
| A notification                         | the notification has the idempotency key, so its receiver can drop a second one.                                                                             |

An agent skips a job that it answered (`HasJobResponse` in
`internal/agent/handler.go`). Thus a second notification of one job runs
nothing. The duplicate window of a stream is 2 minutes by default in the NATS
server. A new holder takes a lease 15 seconds after the last renew, so its
second publish is usually in that window. After the window, only a holder that
stopped between step 2 and step 3 can add a second audit entry.

## The NATS cluster that apply installs

`osapi cluster apply` installs 1, 3 or 5 NATS servers and one or more
controllers ([ADR 0072](../../adr/0072-apply-installs-a-nats-cluster.md)). The
count of servers is odd, for the RAFT quorum of JetStream. Each server is the
NATS server of osapi, `osapi-nats`, with routes to the others. The recommended
shape is three control hosts, each with `nats` and `controller`, as Kubernetes
puts etcd and the API server on its control hosts:

```yaml
hosts:
  - address: 192.0.2.10
    roles: [nats, controller, agent]
  - address: 192.0.2.11
    roles: [nats, controller, agent]
  - address: 192.0.2.12
    roles: [nats, controller, agent]
  - address: 192.0.2.20
    roles: [agent]
```

`apply` sets `nats.replicas` to 3 for three or five servers, and to 1 for one
server. The admin does not set it. It is the default of each stream and bucket
of osapi ([the replicas](transport.md#the-replicas-of-each-stream-and-bucket)),
and of the bucket `keyring`.

At the first apply, `apply` makes one operator and one system account. It puts
the operator JWT and the system account on each NATS host over SSH, as it
already passes credentials at the first apply. The operator's own key stays with
the admin, beside the cluster file, as `osapi nats auth operator create` keeps
it. Each server keeps its own JetStream key and its own TLS key.

### The routes and the trust

The routes use TLS, and osapi has no CA. Each server keeps its self-signed
certificate. The trust is the bundle of the certificates of the servers, as the
keyring is the set of the keys of the members. Go accepts a certificate that is
in its pool of roots as a chain of one certificate (`crypto/x509`, `verify.go`).

nats-server always verifies the two sides of a route, and it uses one pool for
the two (`opts.go` of nats-server v2.15.4). A Go server accepts a client
certificate only with the client use. Thus the certificate of each server has
the server use and the client use. It also names the address that the routes
dial.

The join `ca` and the `ca_file` of the routes carry the bundle
([an agent trusts the servers](transport.md#an-agent-trusts-the-servers-as-the-controller-trusts-them)).
The record `pki.cert.nats` lists the current and the next certificate of each
server, and a member signs it. The `nats-cert` reconciler adds the next
certificate of a server to the bundle before that server uses it, as for one
server today
([the rotation](agent-join.md#a-rotation-of-the-nats-servers-certificate)).

### The members after the first apply

In the first version, the NATS servers do not change after the first apply. A
later apply adds and removes controllers, over SSH:

- To add a controller, `apply` installs it and admits it to the keyring. It
  signs a new operator JWT that lists the operator signing key of the new
  member, and puts that JWT on each NATS host.
- To add a controller, `apply` also issues a system user to the new member.
- To remove a controller with `remove: true`, `apply` stops the controller,
  which then releases its leases. The steps after that are in this order:
  1. A member that stays signs the account JWT again with its own operator
     signing key. The new account JWT has no scoped key of the removed member,
     and revokes its NATS users and its system user.
  2. `apply` puts an operator JWT without the key of that member on each NATS
     host.
  3. A member writes the keyring version without it.

Step 1 comes before step 2 for this reason. If the key of the removed member
signed the current account JWT, an operator JWT without that key makes
nats-server expire the account. The server then closes each connection of the
account (`reload.go` of nats-server v2.15.4).

A host still leaves the cluster only with `remove: true`
([ADR 0072](../../adr/0072-apply-installs-a-nats-cluster.md)). A host whose line
is not in the cluster file keeps what it runs
([a host that leaves the cluster](reconcilers.md#a-host-that-leaves-the-cluster)).

A rollout changes the control hosts one at a time. Before the next host, it
waits for the registration of the controller and for `/healthz` of the NATS
server that started again. `/healthz` passes only when each stream and each
consumer of that server is current (`monitor.go` of nats-server v2.15.4). A
quorum is not sufficient. When the next server stops before the first is
current, an R3 stream has only one current replica.

An admin can still run a NATS cluster of their own
([a NATS cluster that an admin runs](transport.md#a-nats-cluster-that-an-admin-runs)).
[Install osapi on a host](install.md) tells how `apply` installs each component.

## The clients

The CLI and the SDK use a list of controller URLs. `controller.client.url`
becomes `controller.client.urls`, as `agent.nats.urls` is a list.
`controller.client.tls.fingerprint` becomes the set of the API fingerprints of
the members, from the keyring. `client.New` of the SDK has a list of base URLs.

A client tries the next URL only after a dial error or a TLS handshake error.
Then the controller did not read the request, so a retry does not do a write two
times. Each other error returns to the caller. A controller that stops closes
its listener first, so a new request to it gets a dial error. The transport of
Go has a similar rule for its own retries (`shouldRetryRequest` in
`net/http/transport.go`).

A load balancer or a DNS name for the controllers also works. The UI uses its
own origin already. The certificate of the API is then the admin's, as `tls.api`
of the cluster file. Each controller serves MCP.

## What each controller shows

`osapi client health status` shows each controller and each NATS server:

- For a controller: live or not, its entry in the keyring, the partitions that
  it holds, and the age of its registration.
- For a NATS server: its peer, its lag, and the RAFT leader of each stream.

Health is `degraded` when a member is not live, when NATS has no quorum, or when
two live members report a different P. The UI shows the same on the dashboard
and on the pages `/controller/<host>` and `/nats/<host>`.
`osapi client reconciler get` shows the owner and the holder of each partition.

| Audit entry         | When                                                                       |
| ------------------- | -------------------------------------------------------------------------- |
| `controller.admit`  | a controller joins the keyring                                             |
| `controller.remove` | a member leaves the keyring                                                |
| `keyring.update`    | a member writes a version of the keyring                                   |
| `lease.take`        | a controller takes the lease of a partition, also an event of the timeline |
| `lease.release`     | a controller releases a lease, also an event of the timeline               |
| `secret.rewrap`     | the `secret-rewrap` reconciler wraps or encrypts the values again          |

The spans are `lease.step`, `rebalance`, `keyring.verify` and `secret.rewrap`.
No key, data key or token is an attribute of a span or a field of an audit
entry, and a test checks it.

## How the tests show it

The CI job `cluster (three control hosts)` runs three containers, each with
`nats` and `controller`, and agents in other containers. It runs these
scenarios:

- Stop a controller during a rollout. The rollout ends, with one install job and
  one audit entry for each host.
- Stop a NATS server while jobs run.
- Pause a controller with `SIGSTOP` past the lease expiry. It fences itself, and
  no effect occurs two times.
- Use a token from controller A on controller B.
- Write a secret through A, and read it through B.
- Stop the controller of the first URL of the CLI. The CLI uses the next URL.
- Admit a controller, then remove it. The audit log has `controller.admit`,
  `keyring.update`, `lease.take`, `lease.release`, `secret.rewrap` and
  `controller.remove`. The trace has `rebalance`, `keyring.verify`, `lease.step`
  and `secret.rewrap`. No entry and no span has a key, a data key or a token.

The lab has one controller VM with 4 GB today. Three control VMs need more
capacity on the hub.

## What this page does not cover

- A change of the NATS servers after the first apply.
- NATS gateways or leaf nodes between sites.
- A CA of osapi.
- A load balancer that osapi installs.

## The build order

The phases are in this order. Each phase is safe on one controller:

0. The fixes that two controllers need. Each is a bug with two controllers
   today:
   - The name of a host is a record `name.<host>` that KVCreate makes. Phase 0
     removes the lock `recordMu` in memory.
   - `osapi.enroll.request`, the auth callout and `controller.key` answer in
     queue groups. Today each controller, or each NATS server, answers each
     message.
   - `refusedSeen` and the eviction of a full job store use KVCreate markers.
     The eviction is a reconciler with P = 1.
   - A watch of the registry drops the cache of the agent list, as `keycache`
     does. Today the cache keeps an entry for 5 seconds.
   - The write of the config of an agent is a CAS at the revision of its
     version. Today a late write of a lower version can replace a higher one,
     also with one controller.
   - `Fix` and the other effects get their
     [idempotency keys and markers](#the-idempotency-keys).
1. [The keyring](#the-keyring): the jobs, the tokens, the builds, the envelope
   of the vault, and the scoped and operator signing keys of NATS.
2. [The partitions](#the-partitions-and-their-owners), the rendezvous owners,
   the status and the timeline of each partition, and the registration each 5
   seconds. Then [the fence](#the-fence) and the idempotency keys. Each CAS
   write finds a conflict with `kvconflict.Is`, because a replicated bucket
   answers a conflict with the code 10164 in place of 10071.
3. [The NATS cluster](#the-nats-cluster-that-apply-installs), the install of
   several controllers, and the [clients](#the-clients) with a list of URLs.
4. The proof: the [CI job](#how-the-tests-show-it) and the three control VMs of
   the lab. Then the text of this page moves to the pages of its subjects, and a
   change deletes this page.

These commands show the code that phases 0 and 3 change:

```sh
cd ~/git/osapi-io/osapi
rg -n 'recordMu +sync|refusedSeen +sync|evictMu +sync' internal
rg -n '\.Subscribe\(ctx, (subject|Subject|bus\.ControllerKeySubject)' internal/controller internal/natscallout internal/bus/server
rg -n 'n != 1' internal/cli/commands/cluster/file.go internal/clusterspec/check.go
```

The pages that the phases change are [reconcilers](reconcilers.md),
[the message bus](transport.md), [agent identity](agent-identity.md),
[the signer](signer.md), [vaults](vaults.md) and [install](install.md). ADR 0053
does not change: each controller fills its own job index from the same watches
([ADR 0053](../../adr/0053-job-index-in-memory.md)).
