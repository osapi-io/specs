# High availability

This page is a design. osapi-io/osapi#2298 tracks it. When a part is built, its
text moves to the page of its subject, and this page loses it.

osapi runs as a set of controllers on one NATS server, or on a cluster of NATS
servers. Each controller serves the API and does reconcile work at the same
time. No controller is a standby. The decisions are in
[ADR 0071](../../adr/0071-controllers-trust-a-keyring.md),
[ADR 0072](../../adr/0072-an-assigner-gives-the-slices.md),
[ADR 0073](../../adr/0073-nats-and-the-controllers-are-two-layers.md) and
[ADR 0074](../../adr/0074-a-holder-fences-itself-and-effects-have-keys.md).

## The goal

- Each controller answers each request of the API, and does a share of the
  reconcile work.
- With two or more controllers on a NATS cluster of three, the work continues
  after the loss of one controller or one NATS server. No person does a step.
- NATS JetStream is the only store of record, with a replica on each server of a
  NATS cluster. A controller keeps only caches that it makes again from NATS.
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
([ADR 0071](../../adr/0071-controllers-trust-a-keyring.md)).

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
      "controller": { "current": "<ed25519 + ml-dsa-65>", "next": "…", "previous": "…" },
      "token": "<ed25519>",
      "build": "<ed25519 + ml-dsa-65>",
      "vault": "<mlkem768-p256>",
      "nats": { "agent": "<nkey>", "join": "<nkey>", "controller_key": "<nkey>", "controller_user": "<nkey>" },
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

Before the version that removes a member, a member that stays removes the NATS
access of the removed member on each server.
[The controllers after the first apply](#the-controllers-after-the-first-apply)
has the order. Thus the removed member cannot write to the bucket. An agent
accepts no version that the removed member signs, also when the agent missed the
removal. A member that an attacker holds can add a key. A controller key already
has that trust, because it signs each job.

### What each key signs

| Use                           | The key of each member                              | Who verifies              |
| ----------------------------- | --------------------------------------------------- | ------------------------- |
| Jobs                          | `controller`, with its next and previous key        | each agent                |
| API tokens                    | `token`                                             | each controller           |
| Builds                        | `build`                                             | each agent and controller |
| Values of the `nats` vault    | `vault`, a key pair of HPKE MLKEM768-P256           | the signer of each member |
| The users of osapi on NATS    | `nats`, four scoped signing keys of osapi's account | each NATS server          |
| The account JWT of osapi      | `operator`, an operator signing key                 | each NATS server          |
| The update of the account JWT | `system`, a user of the system account              | each NATS server          |
| The API certificate, on TLS   | `api_fingerprint`                                   | the CLI                   |

A controller signs each job with its current key. An agent verifies a job
against the current, the next and the previous key of each member. The
`agent-follow` loop of each agent reads the keyring, as it reads
`pki.controller` each 10 seconds today
([the rotation of the controller's key](agent-identity.md#the-rotation-of-the-controllers-key)).
Each controller rotates its own key. It adds its next key to its own entry, and
signs that version with its current key.

An API token is an EdDSA JWT. The token key of the controller that issues it
signs it, and its `kid` is the `id` of that member. Each controller verifies a
token against the keyring, so a token from one controller works on each. Phase 3
removes the HS256 keys and `controller.api.security.signing_keys`, with no
period of compatibility ([Make a change](../../AGENTS.md#make-a-change)).
`osapi controller token generate` asks the signer on its host.

Each controller already has its own build key, in a list in NATS
([the builds of the fleet](build-signatures.md)). The keyring replaces that
list. Thus an agent trusts a build key only when a member signed a version that
has it.

### The secrets of the `nats` vault

Today the `nats` vault encrypts each value with one AES-256-GCM key, in the
signer of one host ([the vault key](vaults.md#the-vault-key)). In the design,
each value has its own data key, and AES-256-GCM encrypts the value with it. The
vault wraps the data key to the public key of each member, as `age` wraps a file
key for each recipient. The wrap is the seal of the suite `hybrid`: HPKE
MLKEM768-P256, then AES-256-GCM ([the algorithms](#the-algorithms)). The
envelope records the keyring version that it wraps to. The signer of each member
keeps the private key, and unwraps a data key on request.

A writer wraps to the newest keyring version that it verified. The
`secret-rewrap` reconciler watches the vault bucket and the keyring. It wraps
each value with a lower version again. Thus a value that a controller writes on
an old version also gets the wraps of the new version. A value with a version
lower than the last removal gets a new data key, not only new wraps. The wrap of
the removed member is already in the stored message, so a new wrap does not
remove it.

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
([what each NATS setup needs](agent-join.md#what-each-nats-setup-needs)). Today
there are three: for the agents, for the join, and for the credential of the
controller key (`scopeTemplates` in `internal/natsauth/natsauth.go`). An account
JWT holds a map of signing keys, `SigningKeys` of `nats-io/jwt` v2.9.1. Thus
osapi's account lists the scoped keys of each member. Each server then accepts a
user JWT from each member.

Today each controller connects with the one static `controller.creds`, which the
account's own key signs. Each controller also has the same name,
`osapi-controller`. A revocation of that user disconnects each controller. Thus
each member gets a fourth scoped key, `controller_user`, with the template of
the controller role. It signs the NATS user of that member only, and the name of
the connection is `osapi-controller <id>`.

The auth callout of nats-server v2.15.4 also accepts a response from each
unscoped signing key of the callout account (`auth_callout.go`). An admin's
server with the auth callout in config mode names one issuer key, in
`issuer_key_file`. Several controllers then need that one key on each host, and
ADR 0071 does not permit that. Thus that mode serves one controller.

A controller signs osapi's account JWT again at each
[revocation](agent-join.md#revocation), with an operator signing key,
`operator-signing.nk`. It sends the account with a user of the system account,
`system_creds_file`. Each member has its own operator signing key and its own
system user. The operator JWT lists the operator signing key of each member.

Today the system user can publish only `$SYS.REQ.ACCOUNT.<osapi>.CLAIMS.UPDATE`,
and subscribe only `_INBOX.>`. The system user of a member can also update the
JWT of the system account. It can read `$SYS.ACCOUNT.<account>.DISCONNECT` and
send `$SYS.REQ.ACCOUNT.<account>.CONNZ`, for the assigner.

Today `Revoker.Send` reads the local `account_jwt_file` for each update, and the
`revocation` reconciler runs in mode `each`. With several members, the members
then send different account JWTs. Thus osapi's account JWT and the JWT of the
system account are records in NATS. A member changes each with a CAS, and each
update starts from that record.

Each NATS server loads the operator JWT from its config. Its `MEMORY` resolver
also loads osapi's account JWT from `resolver.conf` at its start, and the
operator's own key signs that copy (`natsauth.go`). Thus a change of the members
writes a new operator JWT and a new `resolver.conf` on each NATS host
([the controllers after the first apply](#the-controllers-after-the-first-apply)).
Else a server that starts again trusts the keys of a removed member.

The NATS process answers `controller.key` for each controller key of the
keyring, in place of one `controller.pub`. The build of phase 3 measures how a
new account JWT reaches each server, and each server that starts again.

Each NATS process subscribes to `controller.key` with no queue group
(`serveControllerKey` in `internal/bus/server/loops.go`). It writes the key into
the files of its own host (`Follower.Take`), and it keeps its own file of the
used credentials. Thus each server of a cluster must get each request. A queue
group gives a message to one member only. Then a different server could take a
second use of a credential for one use, because its file does not have the
first.

### The algorithms

The binary is a FIPS build ([ADR 0028](../../adr/0028-one-fips-binary.md)). It
links the frozen Go Cryptographic Module v1.26.0, and each algorithm of the
design is in that module. The keys of a member are of the one suite `hybrid` of
today (`internal/pki/suite.go`):

| Use                                         | Algorithm                                                                    | In the module                                                      |
| ------------------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| The signatures of the keyring, jobs, builds | Ed25519 and ML-DSA-65, the two signatures of the suite                       | `fips140/ed25519`, `fips140/mldsa`                                 |
| API tokens                                  | EdDSA with Ed25519                                                           | `fips140/ed25519`                                                  |
| The wrap of a data key of the vault         | HPKE MLKEM768-P256 with HKDF-SHA256, then AES-256-GCM, the seal of the suite | `fips140/mlkem`, `fips140/ecdh`, `fips140/hkdf`, `fips140/aes/gcm` |
| The routes of NATS, and each client of NATS | TLS 1.2 or 1.3, the approved AES suites, the NIST curves or ML-KEM groups    | `crypto/tls/defaults_fips140.go`, with ECDSA P-256 certificates    |

The approved AES suites are the GCM suites, and two CBC suites of TLS 1.2. The
vault wraps a data key as the suite seals a secret to an agent today, so it uses
code that osapi has. X25519 is not an approved key exchange. In the mode
`fips140=only`, `crypto/ecdh` refuses it (`x25519.go`), and the design does not
use it. The mode `only` refuses Ed25519ctx, and a key that `ed25519.GenerateKey`
makes from a reader other than `crypto/rand` (`crypto/ed25519/ed25519.go`). The
design uses pure Ed25519, with keys from `crypto/rand`. It also refuses
`cipher.NewGCM` with a nonce of the caller, so the vault uses
`cipher.NewGCMWithRandomNonce`, as it does today.

The cluster file has the key `fips`, with the value `on`, `off` or `only`, and a
host can override it. `osapi install` has the flag `--fips`, with the default
`on` ([ADR 0048](../../adr/0048-defaults-in-flags.md)). The install writes
`GODEBUG=fips140=<mode>` into the unit of each component, and health reports the
mode of each process. The write is a step of `install`, with the spans of the
install. `osapi install` writes the audit entry `install.fips`, with each unit
as the target and the mode. Today a person sets the mode by hand in the unit.

The algorithms of the design do not change with the mode, because each one is
approved. One part of NATS changes. The NATS server selects its own GCM nonce
for its encrypted JetStream store (`filestore.go`). The mode `only` refuses that
nonce. Thus osapi already refuses `nats.server.jetstream.key_file` in that mode
(`internal/cryptoreport/uses.go`). Thus with `fips: only`, a host with the role
`nats` has a JetStream store with no encryption, and health shows it.

When FIPS mode is on, Go TLS allows only the settings of that table
(`crypto/tls/internal/fips140tls`). `osapi-nats` is the osapi binary, so its
routes use them. A NATS that osapi does not own must offer an approved suite, or
the handshake fails
([a NATS that osapi does not own](#a-nats-that-osapi-does-not-own)).

## The slices and the assigner

A reconciler with a key for each thing splits its keys into slices, by a stable
hash of the key. These reconcilers are `cluster`, `hostname`, `pending-confirm`,
`stale-machine` and `job-cut`. One reconciler, `assigner`, gives each slice to
one controller. It writes the result as the slice map, and each controller runs
only the slices that the map gives it
([ADR 0072](../../adr/0072-an-assigner-gives-the-slices.md)).

A reconciler with one slice has one lease. These are `nats-cert`,
`secret-rewrap`, the eviction of a full job store, and `conditions`.
`conditions` watches each key of the registry, but it also reads each key in one
sweep each 10 minutes. Thus it keeps one slice.

`assigner` has the lease `lease.assigner.0`, outside the map. Each controller
tries to take it, as for a reconciler in mode `leader` today.

The keys of the rollout record are the hosts of its open batches
(`Progress.Queue` in `internal/clusterspec/rollout.go`). Thus the hosts of one
rollout are in many slices, and the controllers share the one record `rollout`.
Each write of that record is a CAS at the revision that it read, with no fencing
token ([the fence](#the-fence)).

### The slice map

The slice map is one versioned record, `slices`, in the reconcile bucket. Only
the holder of the lease of `assigner` writes it, with a CAS:

```json
{
  "version": 41,
  "count": 32,
  "owners": {
    "cluster": ["eccbc87e…", "d530664e…", "eccbc87e…", "…"],
    "hostname": ["d530664e…", "…"],
    "nats-cert": ["eccbc87e…"]
  }
}
```

`count` is the number of slices of each reconciler with keys. It comes from
`controller.reconcilers.slices` in the cluster spec, with the default 32 of its
flag ([ADR 0048](../../adr/0048-defaults-in-flags.md)). The assigner changes the
count only when the spec changes it, and a new holder of `assigner` keeps the
count of the current map. Each controller reads the count from the map, so each
member uses the same count. A key is in slice `hash(key) mod count`. The spec
check refuses `controller.reconcilers.slices` in the config of one host
(`clusterspec/types.go`), because a host can override a key of the config.

A change of the count is two maps. The first map gives no owner to a slice. The
assigner writes the second map only when no member reports a slice lease. Thus
one key never has two leases, under two counts.

### How the assigner decides

The `assigner` reconciler reads the live members and the reconcilers that each
one runs. The registration of a controller lists its reconcilers. A member that
does not run a reconciler gets none of its slices. The assigner gives each
member an equal share of the slices of each reconciler. When a member joins or
leaves, it moves only the slices that it must move. A registration can also ask
for the hand-off of one slice, for the update of the host of that member.
[The rollout of the control hosts](#the-rollout-of-the-control-hosts) tells
when.

A member is live when its registration changed in the last 15 seconds, the lease
expiry. The assigner measures the age from the revision that it saw change, with
its own monotonic clock. It does not compare the clocks of two hosts. The
`controller-heartbeat` reconciler writes the registration each 5 seconds, with a
deadline of 5 seconds. Today it writes each 10 seconds, with a deadline of 10
seconds.

The assigner also reads the disconnect advisory of the system account,
`$SYS.ACCOUNT.<account>.DISCONNECT` (`events.go` of nats-server v2.15.4). The
advisory is only a hint. A server that stops closes each client, and each
controller on it connects again to a different server at once. A server that
crashes sends no advisory.

When an advisory names a member, the assigner waits at least the reconnect wait
of nats.go, 2 seconds. Then it sends a CONNZ request of the account,
`$SYS.REQ.ACCOUNT.<account>.CONNZ`, with `auth: true`. Only then does each
answer name the user of each connection. Each server answers for its own
connections, and a NATS request returns only the first answer. Thus the assigner
collects an answer from each server until its timeout. It removes the member
from the map only when each server answered, and no server has a connection of
it. A server with no answer does not count as a server with no connection. It
also removes a member whose registration did not change in the last 15 seconds.
The advisory and the CONNZ name a member by the key of its own NATS user
([the keys of NATS](#the-keys-of-nats)).

The registration also lists the slices whose lease the member holds. An owner
can fail to hold the lease of a slice 30 seconds after the map gave it. Then the
assigner gives the slice to a different member. Thus a member whose lease step
is stuck does not keep a slice.

### What each controller does with the map

Each controller watches the map. For each slice that the map gives it, it takes
the lease `lease.<name>.<slice>`. It is the lease of today
([the framework](reconcilers.md#the-framework)). The holder renews it each 5
seconds with a CAS, and another controller takes it after 15 seconds with no
change. The lease is the safety, not the map. Thus a new owner takes a lease
only after the old holder releases it, or after the expiry.

For each slice that the map removes from it, the controller cancels the handlers
of that slice. It releases the lease when they end, at most 5 seconds later, as
a stop of the manager waits today. When a controller stops, it deletes its
registration and releases each lease. The assigner then writes a new map, and
the new owners take the leases at once. After a crash, the new owners take the
leases after the expiry.

A new holder reconciles each key of the slice one time, as a controller does at
its start. The `slice-follow` reconciler, in mode `each`, watches the map and
takes and releases the leases
([ADR 0027](../../adr/0027-loops-are-reconcilers.md)). The reconcilers in mode
`each` have no slices
([the loops of each process](reconcilers.md#the-loops-of-each-process)).

When the holder of `assigner` stops, another controller takes `lease.assigner.0`
after the expiry. The new holder counts each member of the current map as live
for 15 seconds from the time that it took the lease. It removes a member only
when its watch of the registrations is current. A new owner measures the expiry
of a lease from the time that it first saw the lease. Thus the work of a crashed
member continues after about 30 seconds: 15 for the liveness, and 15 for the
lease. When the crashed member also held `assigner`, the work continues after
about 45 seconds. The map stays valid during that time, so each controller
continues its slices.

Each slice also has its own status and its own timeline ring. Today a reconciler
in mode `leader` has one writer of `status.<name>` and of
`timeline.<name>.<slot>`. With many holders, one such key has many writers. Thus
the keys of a slice are:

```text
cluster, 32 slices    lease.cluster.0 ... lease.cluster.31
                      status.cluster.0 ... status.cluster.31
                      timeline.cluster.<slice>.<slot>
nats-cert, 1 slice    lease.nats-cert.0, status.nats-cert.0
```

With a count of 32, the controllers hold 165 leases. The five reconcilers with
keys have 160, the reconcilers with one slice have 4, and `assigner` has 1. They
renew them with 33 writes each second, for all controllers together.

## The fence and the effects that happen one time

A holder can pause, for example after `SIGSTOP` or on a slow disk. Then two
controllers hold the lease for a short time. The holder fences itself, and each
effect happens one time
([ADR 0074](../../adr/0074-a-holder-fences-itself-and-effects-have-keys.md)).

### The fence

A renewal that finds a CAS conflict, or a different holder, fences the holder at
once. The holder cancels the context of each handler of that slice, as a lost
lease does today.

A holder renews at the revision that its own last write returned, and does not
read the lease first. The KV of nats.go has `AllowDirect`, so a follower answers
a read. The client has no read from the leader (`kv.go` and `stream.go` of
nats.go v1.56.0). A follower that lags can give an old revision. Thus only a
write of a different controller makes a conflict for the holder.

A renewal that gets no answer does not fence at once. The holder records the
time at which it sent each renewal that succeeded, by its monotonic clock. When
the last such time is 10 seconds old, the holder fences. That is the lease
expiry minus one renewal interval, or two renewals with no answer. Another
controller can take the lease only 15 seconds after it saw the last change, so
this fence comes 5 seconds before.

The monotonic clock of Go does not advance while a host sleeps. After the host
wakes, the first renewal finds the new holder and fences at once. The
idempotency keys cover the work from the time that the host wakes until that
renewal.

A handler does not get a fixed deadline, because a Go context cannot move its
deadline, and each good renewal moves the fence. The lease step has its own
deadline of one renewal interval, so a renewal that hangs does not delay the
next one. A handler that does not read its context can still run after the
fence. The idempotency keys cover that case.

The fencing token is the revision of the write that took the lease. The holder
gets it from the answer of that write, and a reader gets it from the entry of
the lease. A record that only one slice writes keeps the token of its writer,
such as `status.<name>.<slice>`. A write to it is a CAS at the revision that it
read, and it does not replace a record with a higher token. Thus an old holder
cannot replace the work of a new holder. No write compares the tokens of two
slices. Thus a record that many slices write is a CAS with no token.

### The idempotency keys

A publish to a stream and an audit write cannot check a lease. Thus each effect
has an idempotency key, from the reconciler, the key and the generation of the
desired record. A retry that the reconciler intends adds its attempt count,
which the record of the reconciler keeps.

Each effect has a marker, `effect.<idempotency key>` in the reconcile bucket.
The marker keeps the token of its writer and a done state:

1. The holder makes the marker with KVCreate, with its token and `done: false`.
2. It reads the current generation of the desired record. When its own
   generation is lower, it ends the handler and does no effect.
3. It does the effect.
4. It sets `done: true` with a CAS.

A holder that finds a marker with `done: false` and a lower or the same token
does the effect again, and sets `done: true`. A done marker prevents a second
effect, also after `DeleteJob` or the eviction of a full store deletes the job
record. The reconciler deletes each marker with the record of its generation. A
KVCreate succeeds again after that delete, but step 2 then finds a higher
generation. Thus an old holder does no effect of an old generation.

A holder can still pause between step 2 and step 3, and then do the effect of an
old generation. Each effect carries its generation for that case. An agent keeps
the highest generation that it ran for each idempotency source, and refuses a
job of a lower one. An audit entry names its generation, so a reader sees an
entry of an old generation.

| Effect                                 | A second try adds nothing, because                                                                                                                           |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| A job of `Fix`, such as an install job | the job ID is a version 5 UUID of the idempotency key. When KVCreate finds `jobs.<id>`, the holder sends the notification again with the same `Nats-Msg-Id`. |
| An audit entry of a reconciler         | the entry has a fixed ID from the idempotency key, and its publish has that ID as `Nats-Msg-Id`.                                                             |
| A confirmation                         | the confirmation is a CAS at the revision that the holder read, so a second confirmation finds a conflict.                                                   |
| A notification                         | the notification has the idempotency key, so its receiver can drop a second one.                                                                             |

Before an agent runs a job, it makes a start marker for that job and its host
with KVCreate. The marker names the process of the agent. The agent acknowledges
a message after the run, so NATS delivers it again after a crash
(`internal/agent/handler.go`):

- A start marker of this process means that the job runs now. The agent skips
  the message.
- A start marker of an earlier process, with no answer, means that the agent
  stopped during the run. The agent writes a failed answer, and terminates the
  message. Today an agent skips only a job that it answered (`HasJobResponse` in
  `internal/agent/handler.go`), and it runs at most 10 jobs at the same time.
  Thus today a second notification during the first run runs the job again.

The duplicate window of a stream is 2 minutes by default in the NATS server. A
new holder takes a lease 15 seconds after the last renewal, so its second
publish is usually in that window. After the window, two cases can add a second
audit entry:

- A holder stopped between step 3 and step 4, and the new holder did the effect
  again.
- A holder paused between step 1 and step 3. It did step 3 after the new holder
  did the effect.

The reader of the audit log drops a second entry with the same ID.

## The two layers

`osapi cluster apply` is the contract of each shape that osapi supports
([ADR 0070](../../adr/0070-cluster-apply-is-the-contract.md)). Each shape ends
with the agents joined, identified and removable, and `apply` refuses only a
shape that cannot work. High availability has two layers, and the admin selects
each one apart
([ADR 0073](../../adr/0073-nats-and-the-controllers-are-two-layers.md)):

- The NATS layer. `osapi cluster apply` installs one NATS server, or a cluster
  of 3 or 5 servers. It can also connect to a NATS that osapi does not own: a
  server that already runs, or a cluster that an admin runs.
- The osapi layer. `apply` installs one or more controllers, each with its own
  signer, on any of those NATS layers.

| NATS layer                     | Controllers | The work continues after the loss of                    | Single points that remain          |
| ------------------------------ | ----------- | ------------------------------------------------------- | ---------------------------------- |
| one server                     | one         | nothing                                                 | the NATS host, the controller host |
| one server                     | two or more | a controller host that does not run NATS                | the NATS host                      |
| a cluster of 3 or 5            | one         | one NATS server of 3, or two of 5                       | the controller host                |
| a cluster of 3 or 5            | two or more | one control host of 3, or two of 5                      | none                               |
| a NATS that osapi does not own | two or more | a controller host, and what the admin's cluster permits | as the admin's cluster             |

Several controllers on one NATS server survive the loss of a controller host,
and let a rollout upgrade the controllers one at a time. The NATS host is then
still a single point. Health names each single point that remains
([what the UI and the CLI show](#what-the-ui-and-the-cli-show)).

The RAFT group of each stream is its replicas, with a quorum of more than half
(`raft.go` of nats-server v2.15.4). Thus three servers use 3 replicas and
continue after the loss of one server. Five servers use 5 replicas and continue
after the loss of two
([ADR 0073](../../adr/0073-nats-and-the-controllers-are-two-layers.md)). Five
replicas put each stream on each server, so they use more disk. Three servers
with 3 replicas are the recommended shape.

The recommended shape is three control hosts, each with `nats` and `controller`,
as Kubernetes puts etcd and the API server on its control hosts. The role `nats`
is on one, three or five hosts, and the role `controller` is on one or more
hosts:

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

### The NATS layer

The count of servers is odd, for the RAFT quorum of JetStream. Each server is
the NATS server of osapi, `osapi-nats`, with routes to the others. `apply` sets
`nats.replicas` to the count of servers: 1, 3 or 5. On a NATS that osapi does
not own, `apply` sets it from the count of the servers
([a NATS that osapi does not own](#a-nats-that-osapi-does-not-own)). It is the
default of each stream and bucket of osapi
([the replicas](transport.md#the-replicas-of-each-stream-and-bucket)), and of
the bucket `keyring`.

At the first apply, `apply` makes one operator and one system account. It puts
the operator JWT and the system account on each NATS host over SSH, as it
already passes credentials at the first apply. The operator's own key stays with
the admin, beside the cluster file, as `osapi nats auth operator create` keeps
it. Each server keeps its own JetStream key and its own TLS key.

### A NATS that osapi does not own

The cluster file names a NATS that already runs in its `nats` block, one server
or a cluster. No host then has the role `nats`. A server that already runs and a
cluster that an admin runs use this one path:

```yaml
nats:
  urls:
    - tls://nats-1.example.com:4222
    - tls://nats-2.example.com:4222
    - tls://nats-3.example.com:4222
  auth:
    type: creds
    creds_file: ./nats/controller.creds
  setup_auth:
    type: creds
    creds_file: ./nats/setup.creds
  join:
    signing_key_file: ./nats/agent-signing.nk
    join_signing_key_file: ./nats/join-signing.nk
  tls:
    ca_file: ./nats/ca.pem
```

- `urls` are the servers. Their count gives `nats.replicas`: 1, 3 or 5. When one
  URL names several servers, such as a DNS name, set `nats.replicas` in
  `config`.
- `auth` is the user of the controller. It has the keys of
  `controller.nats.auth`: the type `none`, `user_pass`, `nkey` or `creds`, and
  the keys of that type (`NATSAuth` in `internal/config/types.go`).
- `setup_auth` is the user of `osapi nats setup`, with the same keys. It is a
  user of its own, because only the role `setup` makes and changes the streams
  and the buckets (`RoleSetup` in `internal/bus/permissions.go`).
- `join` has the keys of `controller.join` for the way that the NATS uses. These
  are the scoped signing keys of operator mode, the issuer key of an auth
  callout, or the users of static users.
  [What each NATS setup needs](agent-join.md#what-each-nats-setup-needs) has
  each way.
- `tls` has the keys of `controller.nats.tls`: `ca_file` or `fingerprint`. The
  join string carries the CA as `ca`.

`auth` and `join` serve the first controller. For each controller after the
first, its signer makes its own keys: the key of its NATS user and its scoped
signing keys. The admin holds the operator, so `apply` prints the steps of the
admin for that member.
[The controllers after the first apply](#the-controllers-after-the-first-apply)
has the steps of an addition.

`apply` does these steps:

1. It connects to each URL with the TLS settings of osapi. It prints the TLS
   version, the suite and the group that it negotiated. It checks that JetStream
   is on, and that `auth` and `setup_auth` connect. When a check fails, it
   prints the steps of the admin, and ends with no change.
2. It runs `osapi nats setup` with `setup_auth`, with `nats.replicas` from the
   count of `urls`, or from `config` when it sets the key.
3. It installs the first controller with `urls`, `auth`, `join` and `tls`, and
   then the agents.

A joined agent has no client certificate. Thus a NATS that asks each client for
a certificate (`verify: true`) refuses each agent. The check of step 1 finds
such a NATS, and `apply` refuses it with a message that says why.

With `user_pass` or `nkey`, the agents can share one NATS user. Then each agent
can read the jobs of another, and NATS cannot refuse that. `apply` offers two
ways:

- A user or an nkey for each agent. `apply` prints the exact entries of the
  server for the admin. This is the default, because it keeps each agent apart.
- The one shared user. Health then marks the NATS users as shared.

On such a NATS, the time at which NATS disconnects a removed agent depends on
its auth type:

| Auth type                                          | NATS disconnects a removed agent                                    |
| -------------------------------------------------- | ------------------------------------------------------------------- |
| `creds`, with an operator signing key of the admin | at once, with a revocation in the account JWT                       |
| `creds`, with no operator signing key              | when its JWT expires, after `controller.join.agent_ttl`             |
| an auth callout                                    | at its next connection. The current connection lasts to its expiry. |
| `user_pass` or `nkey`                              | never, because there is no JWT                                      |

By default, osapi gets no operator signing key, because such a key can sign each
account of the operator. The admin can give osapi one in `join`, as
`controller.join.revocation` has it today
([revocation](agent-join.md#revocation)). With `user_pass` or `nkey` and a user
for each agent, the admin removes the user of the agent, with the steps that
`apply` prints. With each type, osapi also removes the agent. It refuses its
answers, and seals no secret to it.

Health shows the FIPS state of such a NATS as `unknown`, because osapi does not
ship its binary.

Thus the four shapes of NATS are two paths. `apply` installs NATS on the hosts
with the role `nats`: one server, or a cluster of 3 or 5. Or it connects to a
NATS that it does not own: a server that already runs, or a cluster that an
admin runs.

Today `apply` needs one host with the role `nats`. Thus the lab returns to the
NATS of osapi before each apply. Then it points the controller at its cluster by
hand, and runs `osapi nats setup` with `setup.creds`
(`ansible/playbooks/lab.yml` and the role `nats_cluster` of osapi-lab). The
`nats` block makes that one apply.

#### What the admin of the NATS does

The section
[Your NATS](https://github.com/osapi-io/osapi/blob/main/docs/docs/sidebar/operate/nats.md#your-nats)
of the docs of osapi has the first three items. The admin of a NATS that osapi
does not own does these steps:

- Turn on JetStream for the account of osapi, with storage for its streams and
  its buckets.
- Make a user for each role, with the subjects that
  `osapi nats permissions get --role <role>` prints.
- Give the CA or the fingerprint of the servers. Do not ask the clients for a
  certificate.
- Offer an approved TLS suite ([the algorithms](#the-algorithms)).
- Run enough JetStream servers for `nats.replicas`.
- Do the steps that `apply` prints for what it cannot do, such as the addition
  or the removal of a controller.

#### What else a person does

- Make a DNS name or a load balancer for the API of the controllers.
- Give its certificate as `tls.api` of the cluster file.

The user docs of the build extend the section "Your NATS" and the page of
`osapi cluster apply` with these steps. They add no new page.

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

### The controllers after the first apply

After the first apply, no apply adds or removes a NATS server. A later apply
adds and removes controllers, over SSH:

- To add a controller, `apply` does these steps in this order:
  1. It installs the controller, and the signer of that controller makes its
     keys. The new controller has no NATS user yet, so `apply` reads its public
     keys over SSH.
  2. It signs a new operator JWT with the operator's own key. A server loads
     only an operator JWT that signs itself (`reload.go` of nats-server
     v2.15.4). The JWT lists the operator signing key of the new member. `apply`
     puts it on each NATS host, and issues a system user to the new member.
  3. A member that stays signs the account JWT of osapi again, with the four
     scoped keys of the new member.
  4. `apply` writes a new `resolver.conf` with that account JWT on each NATS
     host. Thus a server that starts again accepts the new controller.
  5. The new controller signs its own NATS user with `controller_user`, and
     connects. `apply` admits it, and a member writes the keyring version with
     its entry.
- To remove a controller with `remove: true`, `apply` stops the controller,
  which then releases its leases. The steps after that are in this order:
  1. A member that stays signs the two account JWTs again with its own operator
     signing key. The account JWT of osapi has no scoped key of the removed
     member, and revokes its NATS users. The JWT of the system account revokes
     its system user.
  2. `apply` puts an operator JWT without the key of that member, and a new
     `resolver.conf`, on each NATS host.
  3. A member writes the keyring version without it.

A revocation belongs to one account (`accounts.go` of nats-server v2.15.4). Thus
only the JWT of the system account can revoke a user of the system account. When
a scoped key leaves the account JWT, each server closes each connection that the
key signed (`accounts.go`). Thus step 1 disconnects the controller user of the
removed member at once.

Step 1 also disconnects each agent whose NATS user a key of the removed member
signed. Such an agent renews over NATS, so it cannot renew after step 1. Thus a
removal first moves those agents
([ADR 0073](../../adr/0073-nats-and-the-controllers-are-two-layers.md)):

- The registration of an agent names the member whose key signed its NATS user.
- `apply` stops the removed controller first, so only a member that stays
  answers a renewal. Each such agent renews through a member that stays.
- Today an agent renews when a third of the life of its JWT remains, and a JWT
  with no expiry never renews (`agentrenew.go`). How a removal makes an agent
  renew at once, and the rule for a JWT with no expiry, are not yet decided.
- The removal waits until no agent has a NATS user that the removed member
  signed. Then it does step 1.

A forced removal, for a controller that an attacker holds, does step 1 at once.
It disconnects each agent that the removed member signed, and each of those
agents joins again, with a new join token from a person.

Step 1 comes before step 2 for a second reason. If the key of the removed member
signed the current account JWT, an operator JWT without that key makes
nats-server expire the account. The server then closes each connection of the
account (`reload.go` of nats-server v2.15.4).

On a NATS that osapi does not own, the admin holds the operator. Thus `apply`
cannot do step 2 there, or issue an operator signing key. It refuses an addition
or a removal of a controller. It prints the exact changes of the accounts and
the keys for the admin
([ADR 0073](../../adr/0073-nats-and-the-controllers-are-two-layers.md)). It
continues when the servers serve the accounts with those changes.

A host still leaves the cluster only with `remove: true`
([ADR 0073](../../adr/0073-nats-and-the-controllers-are-two-layers.md)). A host
whose line is not in the cluster file keeps what it runs
([a host that leaves the cluster](reconcilers.md#a-host-that-leaves-the-cluster)).

### The rollout of the control hosts

With one controller or one NATS server, `apply` updates the control hosts first,
over SSH. A single control host that is broken cannot repair itself. With
several controllers and a NATS cluster, the control hosts that stay update each
control host through the Cluster reconciler. The autopilot of k0s does the same
([ADR 0075](../../adr/0075-control-hosts-that-stay-update-each-one.md)). When a
new build changes the NATS credentials, `apply` still writes them over SSH
first, because only `apply` has the operator's own key.

The Cluster reconciler does not update the host that it runs on. One slice can
hold the keys of several control hosts. Thus the holder of that slice updates
the other control hosts first, in the order of the plan. When its own host is
next, it asks for a hand-off in its registration, with the slice and its own
host. The assigner then writes a map that gives the slice to a member on a
different host. That member takes the lease, and updates the host of the first
holder.

A rollout changes the control hosts one at a time. Before the next host, it
waits for the registration of the controller. With a NATS cluster, it also waits
for the health of the NATS server that started again. That health passes only
when each stream and each consumer of that server is current (`Healthz` in
`monitor.go` of nats-server v2.15.4).

`osapi-nats` serves no monitor port, because `bus.ServerOptions` sets no
`HTTPPort`. Thus the `nats-heartbeat` reconciler calls `Healthz` of its server,
and reports the result in the registration of the NATS server. The rollout reads
it there.

A quorum is not sufficient. When the next server stops before the first is
current, an R3 stream has only one current replica. With one NATS server, the
work stops while that server restarts, and continues after it.
[Install osapi on a host](install.md) tells how `apply` installs each component.

## The clients

The CLI and the SDK use a list of controller URLs. `controller.client.url`
becomes `controller.client.urls`, as `agent.nats.urls` is a list.
`controller.client.tls.fingerprint` becomes the set of the API fingerprints of
the members. The CLI has no NATS connection, so `apply` writes that set from the
keyring. `client.New` of the SDK has a list of base URLs.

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
own origin already. The certificate of the API is then the admin's, as `tls.api`
of the cluster file. Each controller serves MCP.

## What the UI and the CLI show

The API gives each value below, and the UI and the CLI only show it. Today
`osapi client health status` reports the checks of the controller that answered,
and its NATS server. The dashboard has a card for the controller and for NATS.
`/controller/:host` and `/nats/:host` show one process each. The parts below are
new.

### Health

`osapi client health status` and the dashboard add these values:

- each controller: live or not, and the age of its registration;
- each NATS server: its peer, its lag, the RAFT leader of each stream, and
  whether each stream is current;
- the single points that remain, by host;
- the holder of `assigner`, the version of the slice map, and each slice that
  has no holder;
- the current version of the keyring.

Health is `degraded` when a member is not live, when NATS has no quorum, or when
a slice has no holder for one lease expiry. A single point alone does not make
health `degraded`, because the admin can select that shape.

### The controllers

A new endpoint group, `controller`, gives `osapi client controller list` and
`osapi client controller get`. The new UI page `/controllers` has a row for each
controller, and `/controller/:host` shows the same values:

- live or not, and its last registration;
- its build and its version;
- its key in the keyring, and the version of the keyring that it verified;
- the slices that it holds, for each reconciler;
- a removal in progress, with the count of agents that still have a NATS user
  that it signed.

### The reconcilers

`osapi client reconciler get` and the UI page of a reconciler show the owner and
the holder of each slice. The move of a slice from one controller to a different
one is two events in the timeline of the reconciler, `lease.release` and
`lease.take`.

### The keyring

`osapi client pki keyring list` and `osapi client pki keyring get` show each
version of the keyring. They show its members, and the member and the key that
signed it. The UI page `/crypto` gets the same values.

### Which controller answered

Each answer of the API has the header `Osapi-Controller`, with the ID and the
host of the controller that answered. Today the SDK reads only `traceresponse`
from an answer (`pkg/sdk/client/response.go`). The SDK also returns the new
header, and `--json` shows it. The UI shows the controller that serves the page.

### The live view of `cluster apply`

The live view of `osapi cluster apply`
([ADR 0064](../../adr/0064-a-long-command-shows-a-live-view.md)) shows the
control hosts one at a time. For each one, it shows the wait for the
registration of the controller and for the health of NATS. During a removal, it
shows each agent that moves, and the count that is still to move.

Each new command and endpoint is in the `osapi` skill, with its `--json` use.

### Audit and spans

| Audit entry            | When                                                                                                                        |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `controller.admit`     | a controller joins the keyring                                                                                              |
| `controller.remove`    | a member leaves the keyring                                                                                                 |
| `keyring.update`       | a member writes a version of the keyring                                                                                    |
| `slices.assign`        | the assigner writes a version of the slice map                                                                              |
| `lease.take`           | a controller takes the lease of a slice, also an event of the timeline                                                      |
| `lease.release`        | a controller releases a lease, also an event of the timeline                                                                |
| `secret.rewrap`        | the `secret-rewrap` reconciler wraps or encrypts the values again                                                           |
| `install.fips`         | the install writes the FIPS mode into the unit of a component                                                               |
| `nats.account.update`  | a member signs osapi's account JWT or the JWT of the system account again, and writes its record                            |
| `nats.operator.create` | `apply` makes the operator and the system account at the first apply, a local entry                                         |
| `nats.user.issue`      | `apply` issues a system user or an operator signing key to a new member, a local entry, or a member signs its own NATS user |
| `natsauth.copy`        | the install on a NATS host writes an operator JWT, `resolver.conf` or a system user                                         |

`natsauth.copy` is the local entry of the install of today, with the fingerprint
of each file ([install](install.md)). The entry of an effect, such as
`install.update`, covers the write of its marker.

| Span                  | Around                                                          |
| --------------------- | --------------------------------------------------------------- |
| `lease.step`          | each renewal of a lease, and each write that takes one          |
| `slices.assign`       | each computation and write of the slice map                     |
| `keyring.verify`      | each check of a version of the keyring                          |
| `keyring.write`       | each KVCreate of a version of the keyring                       |
| `effect.mark`         | each KVCreate and each CAS of a marker                          |
| `job.start_marker`    | each KVCreate of the start marker of a job on an agent          |
| `slices.connz`        | each CONNZ request of the assigner                              |
| `secret.rewrap`       | each wrap or new encryption of a value                          |
| `nats.account.sign`   | each new signature of an account JWT, and the CAS of its record |
| `nats.operator.write` | each write over SSH of an operator JWT or `resolver.conf`       |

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
- Run two controllers on one NATS server, and stop one controller. The work
  continues, and health names the NATS host as a single point.
- Apply a cluster file with three control hosts. The audit log has
  `nats.operator.create`, and `natsauth.copy` for each NATS host. With
  `fips: only`, it also has `install.fips` for each unit.
- Admit a controller, then remove it. The audit log has `controller.admit`,
  `nats.user.issue`, `natsauth.copy`, `keyring.update`, `slices.assign`,
  `lease.take`, `lease.release`, `nats.account.update`, `secret.rewrap` and
  `controller.remove`. The trace has each span of the table above. No entry and
  no span has a key, a data key or a token.

A second CI job runs two controllers on one NATS server, in containers. It tests
the shape with several controllers on one NATS.

The lab runs two clusters, with one cluster file each, and `osapi cluster apply`
manages the two:

- An all-in-one cluster with no high availability: `controller-1` and two
  agents.
- A cluster with full high availability. It has three new control VMs of 4 GB,
  each with `nats` and `controller`, and three of the agent VMs of today.

Today the lab has one control VM with 4 GB.

## What this page does not cover

- A change of the NATS servers after the first apply.
- NATS gateways or leaf nodes between sites.
- A CA of osapi.
- A load balancer that osapi installs.
- An OTel stack. `cluster apply` connects each component to a collector that
  exists, with `tracing.otlp_endpoint`, as it does today. A stack for traces and
  metrics is a new subsystem, and osapi adds no new subsystem now.

## The build order

The phases are in this order. Each phase is safe on one controller:

0. The fixes that two controllers need. Each is a bug with two controllers
   today:
   - The name of a host is a record `name.<host>` that KVCreate makes. Phase 0
     removes the lock `recordMu` in memory.
   - `refusedSeen` and the eviction of a full job store use KVCreate markers.
     The eviction is a reconciler with one slice.
   - A watch of the registry drops the cache of the agent list, as `keycache`
     does. Today the cache keeps an entry for 5 seconds.
   - The write of the config of an agent is a CAS at the revision of its
     version. Today a late write of a lower version can replace a higher one,
     also with one controller.
   - `Fix` and the other effects get their
     [idempotency keys and markers](#the-idempotency-keys).
1. Agent identity for each NATS auth type. With each type, osapi knows which
   agent wrote each record, joins the agent over NATS, and can remove it. Its
   own design is https://github.com/osapi-io/specs/pull/1075, beside
   [agent identity](agent-identity.md). The join of a NATS that osapi does not
   own and the phases of high availability come after it.
2. [A NATS that osapi does not own](#a-nats-that-osapi-does-not-own): the `nats`
   block of the cluster file, and the steps of `apply` for it. This phase also
   adds the keys for each NATS auth type, and the key `fips` of the cluster
   file. `apply` also stops its second install over SSH on a host with only the
   role `agent` outside a rollout plan. The Cluster reconciler updates that host
   ([ADR 0070](../../adr/0070-cluster-apply-is-the-contract.md)). A host with
   `remove: true` and no agent gets an uninstall over SSH from `apply`. The
   uninstall writes the entry `osapi.uninstall`, with its spans. Today `apply`
   opens no connection to it, and no reconciler reaches it, so osapi stays on
   it. This phase works with one controller, so it does not wait for the
   keyring. The account then needs the keys of that one controller only.
3. [The keyring](#the-keyring): the jobs, the tokens, the builds, the envelope
   of the vault, and the scoped and operator signing keys of NATS. This phase
   also gives `natsvault.Keyring`, the keys of the vault key file, a different
   name.
4. [The slices and the assigner](#the-slices-and-the-assigner), the slice map,
   the status and the timeline of each slice, and the registration each 5
   seconds. Then [the fence](#the-fence) and the idempotency keys. The agent
   gets its start marker for each job. Each CAS write finds a conflict with
   `kvconflict.Is`, because a replicated bucket answers a conflict with the code
   10164 in place of 10071.
5. [The two layers](#the-two-layers): the NATS cluster, the install of several
   controllers, and the [clients](#the-clients) with a list of URLs. This phase
   also updates the control hosts through the reconciler.
6. The proof: the [CI jobs](#how-the-tests-show-it), and the two clusters of the
   lab. The lab changes are a phase of osapi-lab of their own. Then the text of
   this page moves to the pages of its subjects, and a change deletes this page.

These commands show the code that phases 0 and 2 change:

```sh
cd ~/git/osapi-io/osapi
rg -n 'recordMu +sync|refusedSeen +sync|evictMu +sync' internal
rg -n 'n != 1' internal/cli/commands/cluster/file.go internal/clusterspec/check.go
```

The pages that the phases change are [reconcilers](reconcilers.md),
[the message bus](transport.md), [agent identity](agent-identity.md),
[the signer](signer.md), [vaults](vaults.md) and [install](install.md). ADR 0053
does not change: each controller fills its own job index from the same watches
([ADR 0053](../../adr/0053-job-index-in-memory.md)).
