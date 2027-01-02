# Agent identity

The controller must know two things. An answer came from the machine that it
addressed. A machine that claims a hostname holds that hostname: no other
admitted machine has it. The two facts come from one stored signing key for each
agent. The identity is the machine ID and the key. The hostname can change.

The identity is the same on each NATS auth type, because the NATS user is not
the identity
([ADR 0077](../../adr/0077-each-job-is-sealed-to-each-recipient.md)).
[The identity on each NATS auth type](#the-identity-on-each-nats-auth-type) has
the design.

## Two things write a key

osapi keeps the public key of an accepted agent after the enrollment handshake.
It keeps the key for the **machine ID** of the agent, not for its hostname. It
records the fingerprint at the time of acceptance.

**Only the acceptance of an enrollment makes that key, and only an acceptance or
a rotation that the key signed replaces it.**

A message with a different key cannot do it. A new registration cannot do it. A
restart cannot do it. Thus an attacker who can publish to the bus cannot change
a key by a publish, unless the attacker holds the admitted private key. The
trust anchor stays where an operator put it.
[The rotation of an agent's keys](#the-rotation-of-an-agents-keys) has the
second case.

The agent obeys the same rule for its own keys. It makes the signing keypair
only when neither file exists. A key file that it cannot read stops the agent
with an error. Examples are a file that root still owns after the user of the
agent changed, or one half of a pair. A replacement key gives no signal. The new
key is not the accepted key. Thus the host stops getting jobs, and nothing at
the agent tells why.

Only two events destroy a key:

- an operator rejects a pending request
- an operator revokes an admitted machine

The two take effect immediately. There is no time when the signature of a
removed agent still verifies. From that time, osapi seals no job to the machine,
and each reader ignores each record that it writes.
[A removal in osapi](#a-removal-in-osapi) has the jobs that it took.

The revocation is `POST /api/admission/{machine_id}/revoke`, or
`osapi client admission revoke`. It deletes the admitted record and removes the
cached key. With more than one controller, each other controller drops its
cached key when its `keycache` reconciler sees the delete
([Reconcilers](reconcilers.md#which-loops-move)). The machine ID selects the
machine, because a hostname is not an identity. [Admission](admission.md) has
the decisions and who can make them.

osapi does not tell the removed agent. The agent keeps the key of the controller
from its acceptance. Thus it thinks that it is enrolled, and does not ask again.
To enroll it again, do a step on the host: delete `enrolled-controller.pub` and
restart the agent.

The agent saves the controller's key as `enrolled-controller.pub`, not
`controller.pub`, which is the name of the controller's own key pair. The two
share one directory when an operator sets one directory for both. Before
osapi-io/osapi#1398 an agent on the controller's host read the controller's own
file, thought that it was enrolled, and never asked, so no job ran. The agent
reads only `enrolled-controller.pub`.

## A rename through osapi

The stored record holds the hostname of the machine. A registration with a
different hostname is not verified until the record follows it. The record does
not take a name that a different admitted machine holds (GHSA-j73r). The job
client verifies an answer by the machine ID and its key, not by its hostname.

`node hostname update` changes the hostname of the record. The operator needs
`hostname:write`. The answer of the update has the old hostname, and the agent
signs it, so it verifies. When that answer is `completed`, the job client writes
the new hostname in the record of its machine ID (`RenameAgentKey`). When the
update completes, the agent reads its new hostname and registers with it at
once, not at its next heartbeat. Then its registrations and its answers have the
new hostname, and they verify.

The request of the update is valid only when no different machine holds the name
([A name is for one machine](#a-name-is-for-one-machine)). The record also
follows a rename that osapi did not do, such as `hostnamectl` on the host
([The hostname follows the machine](#the-hostname-follows-the-machine)).

## The encryption key

Each agent has two keys in `agent.pki.key_dir`:

| File         | Key                   | Use                                      |
| ------------ | --------------------- | ---------------------------------------- |
| `agent.skey` | Ed25519 and ML-DSA-65 | signs each record that the agent writes  |
| `agent.pub`  | Ed25519 and ML-DSA-65 | the public half of the signing key       |
| `agent.kkey` | MLKEM768-P256         | opens a value that the controller sealed |
| `agent.epub` | MLKEM768-P256         | the public half of the encryption key    |

One key does not do both jobs. The signing key signs, and the encryption key
opens. Each key starts with the ID of its suite.
[Post-quantum keys](crypto.md#post-quantum-keys) has the algorithms, the content
of each file and the sizes. The agent writes `agent.epub` from `agent.kkey` at
each start.

The agent makes the encryption key when it loads the signing key. It makes the
key only when `agent.kkey` does not exist. A file that it cannot read stops the
agent with an error. A file that is not a key of a suite in the suite table
([The suite](crypto.md#the-suite)) also stops it. The same happens for the
signing key. When it makes the key, it removes `agent.ekey` and `agent.xkey`,
the encryption keys of an older agent.

The enrollment request and the join request send the two public keys. The text
form of the encryption key is base64url, with no padding, of the suite ID and
the MLKEM768-P256 public key (`pki.EncryptionKeyEncoding`). The fingerprint
covers the two keys (`pki.FingerprintOfKeys`). It is the SHA-256 hash of the
public signing key, then the public encryption key, each with its suite ID. It
has the form `SHA256:<hex>`.

The controller calculates it from the two keys in the request. Thus the operator
who admits the fingerprint admits the two keys. The admitted record in the
enrollment KV keeps the two public keys. `GET /agent` and the signed
registration show the same fingerprint.

The agent takes an enrollment response only while it is pending. A response to
an agent that is admitted, cordoned or draining does not change its controller
key or its state. The agent also ignores a response whose controller key is not
a public signing key of a suite in the suite table (`pki.CheckPublicKey`). The
agent also ignores a response that the key of its pin did not sign. The pin is
`ck` of its join string ([The join string](agent-join.md#the-join-string)). An
agent with no join string takes the pin from `agent.pki.controller_pin`.
`osapi cluster apply` writes that key in the config of each agent
([ADR 0070](../../adr/0070-cluster-apply-is-the-contract.md)). The Cluster
reconciler writes the current pin again after each rotation of the controller
key. Thus an enrollment with no join string is pinned too. An agent with no pin
logs a warning at its start, and health shows the machine as not pinned. It
waits for a response with a key it can use.

The agent signs its enrollment request, as it signs its join request. The
controller keeps a request only when the keys in it signed it.

The controller does not keep an enrollment request without a valid encryption
key: a public encryption key of a suite in the suite table. It writes a warning
to its log. It refuses a join request of this type with
`admission.ErrJoinEncryptionKey`, a 400, before the join token loses a use.

Each controller also has an encryption key, in its signer, in the suite of the
process. An agent seals each answer to it
([A whole job is sealed](#a-whole-job-is-sealed)). The controller's fingerprint
is the SHA-256 hash of its public signing key only, with its suite ID
(`pki.FingerprintOf`). Its signing key signs its public encryption key, in the
join reply and in the record `pki.controller`.

The job client seals the job key of each job to this key of each target agent.
The agent opens it ([A whole job is sealed](#a-whole-job-is-sealed)).

### An agent that was admitted with an older key

osapi has no compatibility for an agent that an older release admitted, with
`agent.key` and `agent.ekey` or `agent.xkey`. When the upgraded agent starts, it
makes `agent.skey` and `agent.kkey`, and removes the old files. Its two keys and
its fingerprint change. Its `enrolled-controller.pub` has the old key of the
controller. The agent cannot parse that file. Thus it stops with the error
`failed to parse controller public key`. Admit it again:

1. On the host, delete `enrolled-controller.pub` in `agent.pki.key_dir`, and
   restart the agent. The agent sends a new enrollment request with the two
   keys. An agent that joined with a join string does this too. The reason is
   that after its first join it reads its NATS user from `agent.pki.key_dir`,
   not the join string.
2. On the host, run `osapi pki key get --name agent`.
3. Admit the machine with that fingerprint. The pending record shows the old
   fingerprint as `previous_fingerprint`.

## What gets verified

The agent signs each record that it writes, and each reader verifies it. Two of
the records answer a question of their own: a job response and a registration.

### Each record that the agent writes

The agent signs these records with its key. A reader verifies each against the
admitted key of the machine. The enrollment request and the join request come
before the admission, so the key in the request signs each of them:

| Record                                 | Key                                                         | Bucket     |
| -------------------------------------- | ----------------------------------------------------------- | ---------- |
| a status event                         | `status.<job>.<event>.<M>.<time>`                           | jobs       |
| a job response                         | `responses.<job>.<M>.<time>`                                | jobs       |
| a pending change                       | `pending.<job>.<M>`                                         | jobs       |
| a cut                                  | `cut.<job>.<M>`                                             | jobs       |
| the registration                       | `agents.<M>`                                                | registry   |
| the facts                              | `facts.<M>`                                                 | facts      |
| an event of a timeline                 | `timeline.<M>.<event>.<time>`                               | state      |
| the time last seen                     | `seen.<M>`                                                  | state      |
| the state of a file                    | `<M>.<hash of the path>`                                    | file state |
| the enrollment request                 | the subject `enroll.request`                                | none       |
| the join, the renewal and the rotation | the subjects `join.request`, `join.renew` and `join.rotate` | none       |

`<M>` is the machine ID in lower case, with each character that is not a letter,
a digit or `_` as `_`. A key names the machine ID, not the hostname, because a
NATS permission can name the machine ID
([The NATS user of each agent](#the-nats-user-of-each-agent)). The consumer
names of the agent, `drain.<M>`, `agent-config.<M>` and `enroll.response.<M>`
use `<M>` too. The agent reports its machine ID as gohai reads it. A reader
takes the machine ID from the signed record, and checks that the key names `<M>`
of that ID.

The agent runs only on Linux. There the machine ID of `/etc/machine-id` is
lower-case hexadecimal, so `<M>` is the machine ID, and only the keys that named
the hostname change. An ID from the DMI product UUID has `-`, so its keys
`seen.`, `drain.` and the file state change. An agent of the previous release
keeps its old keys
([The upgrade from the previous release](#the-upgrade-from-the-previous-release)).

The signature covers the domain prefix `osapi-record-v1`, the bucket, the key,
the machine ID, a sequence number, the time and the value. The bucket is its
name in the config. Thus a value that somebody copies to a different key, or to
a different machine, does not verify. The sequence number goes up by one at each
write of the agent. At its start, the agent reads these records of its own:
`agents.<M>`, `facts.<M>`, `seen.<M>`, the state of its files and its pending
changes. It starts above the highest sequence of each of them that its own key
signed, and above the time of its start in nanoseconds. A record that does not
verify does not set the start. Thus a clock that goes back, or a restored VM,
does not give a lower sequence.

The sequence guards each key that the agent writes again. These are the
registration, the facts, the time last seen, a pending change and the state of a
file. A reader keeps the highest sequence of each such key in memory, and
ignores a record with a lower or the same sequence. A reader also ignores a
registration or facts that are older than the TTL of their bucket, with the skew
of a renewal. It also ignores a record whose time is more than that skew ahead
of its clock. Thus a reader that restarts does not take an old copy of them
either. The time last seen has no such limit, because it can be days old. A
reader that restarts can take an old copy of it. The copy only makes the machine
look older, and the stale-machine reconciler does not delete a machine that has
a verified registration. When a machine has no time last seen that verifies,
that reconciler takes the later of its admission and the start of the
controller. A key that the agent writes one time, such as a status event, has
the time in its name, and the signature covers the name.

Each reader ignores a record that neither the admitted key of its machine nor a
controller key signed. The controller reads each of these records. The agent
reads its own registration, facts and file state. A registration of a machine
that is not admitted shows as not verified, and gets no work. Each controller
counts each record that it ignores, by machine, kind and reason, in memory.
`osapi client health` shows an admitted machine with such records as a problem,
with the kind of the record, the reason and the count. A record of a machine
that is not admitted counts only in a metric. The metric has the kind and the
reason, and no label of the machine. The admission list already shows a pending
machine, and a machine ID that nobody admitted must not fill health or a metric.

The controller also writes records under the key of a machine, and signs each
with a controller key:

- the events of the timeline of a machine from admission, `drain`, `undrain`,
  `refused` and `hostname_changed`
- the status events `refused` and `resent`, and `submitted` and `retried`, which
  are under `_api` in place of a machine
- the job, the config of the agent, `pki.controller`, `pki.cert.nats` and the
  drain flag

A reader takes a controller key for these records, and the agent obeys only a
record that a controller key signed. The drain flag `drain.<M>` is in the
reconcile bucket, which an agent can only read on each type with users. Thus a
different agent cannot start or end a drain, also on a shared NATS user. On
`none`, a different client can delete the flag, and a missing flag reads as no
drain.

### The upgrade from the previous release

A controller of the new build works with the agents of the previous minor
release, so a fleet upgrades one host at a time. This window is one minor
release. The release after the next one removes the old paths. A machine that is
still on the old form then gets no work.

Each admitted machine has a form, `old` or `signed`, in its admitted record.
Only the controller writes the admitted records, and each write of the record
keeps the form. An agent of the new build puts `form: signed` in its signed
enrollment request and its join request, so the controller admits it as
`signed`. A machine that the previous release admitted is `old` until the
controller verifies a registration in the new form that its admitted key signed.
Then the controller moves the machine, in this order:

1. It signs again each event of the machine in `timeline.` that no controller
   key signed, with its controller key. Each such event gets the field
   `unsigned: true`, so a reader shows it as an event from before the signature.
   It gets no more trust than it had.
2. It copies the drain flag `drain.<machine ID>` of the state bucket to the
   signed flag `drain.<M>`.
3. It writes `form: signed` at the revision of the admitted record that it read.

A controller that stops before step 3 does the move again at the next
registration. It skips each event that a controller key already signed. Thus two
controllers can do the move, and one of them writes the form. The form does not
go back, so a replay of an old registration does not move a machine back.

For a machine in the `old` form, the controller does what the previous release
does:

- Each reader takes its status events, facts, time last seen, timeline, pending
  changes, cuts and file state with no signature. It keeps the checks of the
  previous release for an answer and a registration. An answer verifies against
  the admitted key and the job ID. A registration has the old signature of some
  fields, which covers the hostname, so a target of a hostname stays
  trustworthy.
- Its records keep their old keys. The status events, the answers and the
  pending changes name its hostname. The drain flag is `drain.<machine ID>` in
  the state bucket. The controller writes each drain flag of the machine in the
  old form and in the signed form. A record at an old key counts only when the
  key names a machine in the `old` form.
- The job client sends it each job in the form that it reads. The record of the
  job has the sealed keys of its secret values, and the rest of the job is not
  sealed. A job with a machine in the `old` form among its recipients has this
  form for each recipient. It has the size limit of the previous release
  (`ErrTooLarge`). Thus each agent can read such a job until the last machine
  moves.
- The controller deletes none of its records.
- `osapi client health` shows the machine as a problem, with its `agent_version`
  and the reason `old form`.

An answer in the old form still verifies for a job that the controller sent
before the move. The install update of a rollout is such a job, because the
agent of the previous release answers it before it restarts. Each other record
of a `signed` machine needs a signature, as
[Each record that the agent writes](#each-record-that-the-agent-writes) tells.
The registration, the facts and the time last seen do not move. The agent writes
each of them again within a minute. The status events and the pending changes in
the old form go with the TTL of 1 hour of `job-queue`.

In the window, NATS keeps no agent to its own keys while a machine is `old`, as
on a shared user. An agent of the previous release has the NATS permissions of
that release, on each key of the buckets of the agents. It can delete a record
of a different machine, but it cannot write one that verifies. A `signed`
machine gets the scoped permissions at its first renewal after the move
([The NATS user of each agent](#the-nats-user-of-each-agent)). Its JWT of the
previous release then ends as a revoked JWT ends
([What each auth type gives](#what-each-auth-type-gives)).

An ID from the DMI product UUID has `-`. For such a machine, the keys `seen.`,
`drain.` and the file state change to `<M>`. The keys `agents.`, `facts.` and
`timeline.` already name `<M>`.

The state of a file tells which files osapi deployed, so a delete would lose it.
Thus each agent of the new build signs its own file state again one time, at its
first start. It does this before it starts its consumers and its loops. The
agent runs this migration, not the install, because only the running agent has
NATS and its NATS user
([ADR 0081](../../adr/0081-the-agent-signs-its-old-file-state-again.md)). It
runs with the NATS user that the agent has at that start, which has the
permissions of the previous release:

1. It reads each record of the file-state bucket with no signature, under its
   machine ID as the previous release named it and under `<M>`.
2. It reads each file at the path of a record as root, with the step `sum` of
   the file behavior, through the broker. It gives the hash of the record as
   `match`, so a path that only root can read, such as `/etc/sudoers.d`, gives a
   result too.
3. It compares the file with the record: with `sha256`, or with no file when the
   record has `undeployed_at`. A record with a pending change also matches with
   `pending.sha256`, or with no file for a removal. The rescue unit can roll the
   change back while the agent is stopped. Thus a match with `sha256` keeps the
   record with no `pending`, as a settle with no confirm does.
4. When they match, it writes the record at `<M>.<hash of the path>` with its
   signature. It deletes the old key when the key changes.
5. When they do not match, it signs nothing and deletes the record. It writes
   the event `file_state_dropped` to its timeline, with the path and the reason.
   The reason is `changed` or `missing`. It is `present` for a file that must
   not be there, and `unreadable` for a read that the step refuses. It is
   `invalid` for a record that does not parse.
6. It writes the row `sign-file-state` in the ledger of the agent,
   `/var/lib/osapi/agent/migrations.json`. That ledger has the form of the
   ledger of the host. It writes the event `migrated` to its timeline, with the
   counts. An error of the broker or of NATS writes a row with the error. A row
   with no `ok` is pending, so the next start runs the migration again. A start
   after a row with `ok` does nothing.

The step `sum` checks the default allowlist of the file behavior, not
`behaviors.file.writes`. Thus a file that the config added to the allowlist
drops as `unreadable`, and the next job that writes it makes its state again.

The check of the disk proves that the file is still what its record tells. It
does not tell who wrote the record. A record that a different client wrote
before the upgrade passes the check when it has the hash of the file on the
disk. It passed each read of the previous release too. A record of a file that
changed gets no trust. The next job that writes the file makes its state again,
as on a new host. A record with no signature that somebody writes after the
migration does not verify, and health shows it. The registration has the rows of
the ledger of the agent, with the rows of the ledger of the host.

### A job response and a registration

**A job response.** The controller verifies it against the key that it recorded
at acceptance. This makes a result trustworthy: the controller knows which
machine made it. The agent signs the job ID in the response too. The controller
uses a response only for the job that it names. For a job to one host, it uses
only the response that the machine of that host signed. It skips each other
response, and continues to wait. The confirm of a pending change takes its
result by the same rule. The controller shows a response under the hostname that
it recorded for the machine that signed it.

A controller does not use a response that names no job. Thus upgrade the
controller and the agents together.

**A registration.** The agent signs it, and the controller verifies it. This
makes *targeting* trustworthy. This half is less clear.

A registration has the hostname, labels, machine ID and status, and targeting
reads it. Targeting takes the labels from the controller, not from the
registration ([The labels that count](agent-join.md#the-labels-that-count)).
Without verification, a second machine can publish the same hostname and get the
jobs for the first machine. **A target of a hostname needs a verified
registration.** The admitted key signed such a registration, and its hostname is
the hostname of the record. A target of a machine ID needs only the signature of
the admitted key. Thus a host that a person renamed by hand still gets work by
its machine ID ([A name is for one machine](#a-name-is-for-one-machine)).

The effect on a result depends on the target of the job:

- A job for a hostname that has no verified registration cannot find a target.
- A broadcast is different. `ExpectedAgentHostnames` makes the expected set from
  verified registrations. Thus an unverified agent is **not in the set and makes
  no row**. It does not show as `timeout`, because nothing expected it.

This difference is important when an enrollment has a problem. The symptom is a
broadcast that returns nineteen rows for a fleet of twenty machines. The missing
row gives no error. Look at `GET /agent`, which reports `key_stored` and
`verified`.

## The hostname follows the machine

An operator knows a host by its hostname, and targets it by its hostname. A
hostname can change: a rename through osapi, a rename by hand, or a rebuild that
keeps the machine ID. The record of the machine keeps its machine ID and its
key, and takes the new hostname.

The controller watches the registry, from its start. The watch replays each
registration first, so it also finds a rename that occurred while the controller
was down. When the key of a machine signed a registration with a hostname that
is not the hostname of the record, the controller does these steps:

1. It looks for a different admitted machine that holds the name.
2. If there is one, the record keeps its hostname, and the controller logs
   "registration claims the hostname of another admitted machine". Thus an
   admitted agent cannot take the name of a different host (GHSA-j73r).
3. If there is none, it moves the record to the new hostname. It logs "an
   agent's hostname changed". It writes a `hostname_changed` event to the
   timeline of the machine.

A read of the agents, such as `osapi client agent list`, does not change a
record. Until the record moves, the registration with the new hostname is not
verified (osapi#1799). A completed `hostname update` of osapi also moves the
record, so that the later answers of the agent verify. It moves the record only
when the registration of the agent, `agents.<machine ID>`, has the new hostname.
An agent that follows the hostname of its host registers the new hostname before
it answers, so its record moves at once. An agent whose config pins
`agent.hostname` keeps its hostname, and thus its record. A registration that
the controller cannot read moves nothing, and the watch of the registry follows
the next registration.

An answer shows under the hostname of the record. A request to the new hostname
right after a rename finds the host. An agent that renames its host registers
with the new hostname before it answers the rename. The target check reads the
registry again when its cached list does not have the name.

A config that sets `agent.hostname` pins the hostname. A rename of the host then
does not change the hostname that the agent reports.

## A name is for one machine

A job and its sealed secrets go to a name, and a target can be a hostname or a
machine ID. Thus a name that is the hostname or the machine ID of an admitted
machine is not for a different machine. The machine holds its name online and
offline ([ADR 0015](../../adr/0015-held-hostname.md)). The check reads the
admitted records, not the registry (`refuseHeldName` in
`internal/controller/admission/keystore.go`). The error is
`job.HostnameHeldError`, and it names the machine that holds the name. The check
logs a record that does not decode, and leaves it out.

Each name of an admitted machine, its hostname and its machine ID, has a record
in the enrollment bucket. The key is `name.<the name in base64>`, and the value
is the machine ID (`claimName` in `internal/controller/admission/keystore.go`).
The key has the name in base64, because a hostname can have a character that a
KV key cannot have. A join, an admit and a rename make the record with a KV
create, before they write the admitted record. Only one create of a key can
succeed. Thus when hosts that start from one image join with one name at the
same time, one of them gets the name. This is also true when the joins go to
different controllers. The others get `job.HostnameHeldError`.

A join, an admit or a rename with a new hostname frees the record of the old
hostname. A removal frees the records of the two names. Each free is a delete,
at the revision that it read, of a record of the same machine. Thus a free does
not delete the name of a different machine. The free comes before the write or
the delete of the admitted record. Thus a removal that fails keeps the admitted
record, and it can run again. Until the write or the delete, the check of the
admitted records keeps the name for the machine.

A join, an admit, a rename and a rotation write the admitted record at the
revision that they read (`changeAgentKey`). When the record changed in between,
they read it and check the request again, up to five times. Thus a rename does
not write back a record that a rotation changed or a removal deleted.

An admitted record can have a name with no record of the name. An example is the
old hostname after a rename that failed at its write. The check of the admitted
records (`refuseHeldName`) finds that name too. The next join or admit of the
machine makes the records of its two names. A rename makes the record of the new
hostname.

A change that fails after its create frees the record, also when the request
ends. Two failures do not free it. One is a controller that stops between the
create and the write of the admitted record. The other is a free that NATS
refuses, which the controller logs. The record then gives the name to a machine
that does not have the name in its admitted record.

The `stale-machine` [reconciler](reconcilers.md) frees such a record, in the
leader only (`FreeStaleName` in `internal/controller/admission/delete.go`). It
watches each `name.` record. It frees a record when the admitted record of its
machine does not have the name, or when the machine has no admitted record. The
free is a delete at the revision that it read. Thus a claim that changes the
record after the read keeps the name. A record that is younger than
`controller.pki.name_grace_period`, 5 minutes by default, stays, and the
reconciler runs it again when that time ends. The reason is that a join, an
admit or a rename writes its admitted record after its create. A claim of a name
that the machine holds already writes the record again, at the revision that it
read. Thus that record is young again, and a free that read it before fails.
When the record of the name or the admitted record does not read, the reconciler
frees nothing, and runs the key again after a backoff. Each free writes one
audit entry, `agent.name.free`, in an `admission.name_cleanup` span
([Changes with no request](audit.md#changes-with-no-request)).

Each controller keeps its list of agents for 5 seconds (`cacheTTL` in
`internal/validation/target.go`). The `agent-cache` reconciler of each
controller watches the registrations, `agents.>` in the registry. It reads the
registration of the key that changed. It drops the list when the registration
has a hostname that the list does not have for its machine. It also drops the
list when the list has a machine whose registration went. A read of the registry
that started before the drop fills no list. Thus after a name moves, a job to
the name can go to the machine that had the name until the reconciler reads the
registration. That time is the delivery of the watch and the queue of the
reconciler. Its secrets are sealed to that machine in that time too. When a
person pauses `agent-cache`, the limit is the 5 seconds of the cache again. A
registration that only reports again, with the same hostname, drops nothing.

A drop writes the audit entry `agent.list.forget`, of the actor `reconciler`.
Its user is `reconciler:agent-cache`, and its target is the machine ID. It is in
a span `agent_cache.forget`, under the span of the reconcile, with
`osapi.agent_cache.dropped`. A list that no request read, or that a drop or the
TTL ended, has nothing to drop, and the reconcile writes no entry.

The new machine of a name verifies when the `hostname` reconciler moves its
admitted record. The list shows that at its next read, at most 5 seconds later.
Until then, a job to the name finds no agent. A target of the machine ID does
not have this limit.

| Event                          | Where the check is               | When a different machine holds the name              |
| ------------------------------ | -------------------------------- | ---------------------------------------------------- |
| `node hostname update`         | `free_hostname` on `name`        | 400 on `name`, and no job                            |
| A retry of that job            | `retry_job` on `target_hostname` | 400 on `target_hostname`, and no job                 |
| A join with a token            | `join`, before the consume       | 409, and the token keeps its use                     |
| An admit by an operator        | `recordAgentKey`                 | 409, and the request stays pending                   |
| `auto_admit`                   | `recordAgentKey`                 | The request stays pending, and the log has the error |
| A registration with a new name | `RenameAgentKey`                 | The record keeps its hostname                        |

The check of an update is a rule of its `name` field
([A check of a request is a rule of its field](behaviors.md#a-check-of-a-request-is-a-rule-of-its-field)).
The API, the CLI, the SDK, the UI and `/mcp` send the same request. Thus they
get the same answer, and the UI shows it at the field. A retry has no field for
the name. Its rule `retry_job` is on the target of the retry
(`internal/controller/lookups.go`). It runs the rules of the method on the
stored input of the job, with that target. A join, an admit, `auto_admit` and a
registration have no form, so the store of the admitted records checks them.

The machine that holds the name passes. Thus a host can set the name that it
has, and a rebuilt host with the same machine ID keeps its name. A join checks
the token before the name, so only a join with a token that admits gets the
error that names a machine. An admission also checks that the machine ID of the
new machine is not the hostname of a different one.

One name is not for more than one host. An update whose target is `_all` or a
label, and that two or more hosts match, is a 400 on `name`. A drained host is
one of these hosts: its consumers stay, so it gets the job after its undrain. A
target of `_any` can be each host that takes jobs, so the name must be free for
each of them.

A person can rename a host by hand to a name that a different machine holds. The
two machines then report one hostname. These rules apply:

- A target of the hostname goes only to the machine that holds it, with the
  limit of 5 seconds above. When that machine is not in the registry, the
  controller refuses the target, and the error names the two machines.
- `agent get`, `agent drain`, `agent undrain` and `agent config` select the
  agent of a hostname in the same way (`getAgent` in
  `internal/job/client/agent.go`). When the machine that holds the name is not
  in the registry, they answer 404.
- A target of the machine ID goes to the renamed host, because the admitted key
  of the host signed its registration. Thus osapi can rename it again.
- A registration that the admitted key did not sign gets no work by its hostname
  or its machine ID.
- A job to `_all`, `_any` or a label can still reach the renamed host, and an
  agent whose registration the admitted key did not sign. Each agent reads the
  jobs of those targets itself (`jobConsumers` in `internal/agent/consumer.go`).
  The job client seals the job key only to an agent whose registration the
  admitted key signed. Thus the renamed host opens the job, and the other agent
  does not.
- A token scope that names the hostname does not cover the renamed host.

When more than one registration claims a target, a verified registration comes
first. Then a machine ID comes before a hostname, then an agent that is not
pending, then the lowest machine ID (`claimant` in
`internal/validation/target.go`). The integration scenario "a name of an offline
machine is refused to each other machine" shows the first three rules of the
list. It uses `agent drain` for the second rule.

## Rotation without an outage

After a key changes, osapi accepts the old key for a grace period. Thus an agent
that changes its key has no time when osapi refuses its messages.

`ControllerPKI.RotationGracePeriod` sets the period. After it ends, messages
with the old key do not verify.

### The rotation of an agent's keys

`osapi pki key rotate --name agent` runs on the agent's host. It replaces the
agent's two keys with no new admission:

1. It makes the new keys beside the old keys, as `agent.next.skey`,
   `agent.next.pub`, `agent.next.kkey` and `agent.next.epub`.
2. It sends a rotation request to the controller over NATS, on `join.rotate`, as
   the agent connects. The request has the machine ID, the new public keys and
   the time. The old signing key signs it, and the new signing key signs it too,
   which shows that the agent holds the new key.
3. The controller checks the time with the skew of a renewal, that the machine
   is admitted, and the old signature against the admission. Then it writes the
   new keys and their fingerprint into the admission, and keeps the old signing
   key for the grace period. It audits the request as `agent.key.rotate`, also a
   refusal.
4. The command moves the new keys in place: the encryption key first and the
   public key last. A running agent reads the keys again each 10 seconds and
   before it opens a sealed job. It takes a set only when the private key is the
   pair of the public key. Thus it does not take a set that is halfway through
   the moves. It keeps the old encryption key, to open a job that the controller
   sealed before the rotation.

A refusal removes the new keys, and the agent keeps its keys. When no reply
arrives, the new keys stay, and a second run sends the same keys. The controller
answers a request for keys that the admission already holds as a success, with
the new key's signature as the proof. Thus a rotation whose reply was lost
completes. A replay of an old request cannot move the admission back, because
the old key no longer matches the admission. A revoked machine has no admission,
so it cannot rotate.

The rotation runs in the command, not in the agent process. Thus it works when
the agent is stopped too. The command connects to NATS with the agent's own
user: the one that its join saved, or the one in its config.

### The rotation of the controller's key

The controller's key signs each job. It rotates with no restart and no new
admission of the agents. The state bucket holds a record of the rotation at
`pki.controller`, and the `agent-follow` loop of each agent reads it each 10
seconds:

1. `osapi client pki key rotate` asks the controller, which asks its signer for
   the next key as `controller.next.skey` and `controller.next.pub` in
   `signer.key_dir`. It writes a record with the current key and the next key,
   which the signer signs with the current key. The signer holds the key, so
   `osapi pki key rotate --name controller` on the host refuses it
   ([The signer of the controller](signer.md#the-admin-on-the-host)).

2. An agent takes a record only when a controller key that it has signed it.
   With the next key in the record, the agent keeps it as
   `enrolled-controller.next.pub`, and accepts a job that it signs. The agent's
   signed registration reports the next key, as `controller_key_next`.

3. The controller switches when each admitted agent that reported within the
   grace period has the next key, or when the period ends. Its `controller-key`
   [reconciler](reconcilers.md) examines the rotation each 10 seconds, in each
   controller, because the key files are on the host of each. The controller
   moves the next key in place and signs with it. It writes a record that the
   new key signs, with the old key as the previous key. It then writes the audit
   entry `key.rotate`, with the fingerprints of the two keys
   ([Changes with no request](audit.md#changes-with-no-request)).

   Before it moves the next key, the controller keeps its public key as
   `controller.replaced.pub`. It removes the file when the record of the switch
   is written. A controller that stopped in between writes that record at its
   next start or step. It does this only when the current key of the record in
   the bucket is the key in the file. A record with a different current key
   changes nothing.

   The record also keeps each key that an earlier switch replaced, as a retired
   key. The controller verifies a job that it stored with its current key, its
   previous key or a retired key. Thus a job from before each rotation still
   shows in `job list` and `job get`. A retired key verifies no message from an
   agent. A job that no key verifies is listed with its status and the reason,
   so it can be deleted.

4. Each agent takes that record with its next key, makes the new key its
   controller key, and keeps the old key as the previous key. The previous key
   verifies the jobs that the old key signed before the switch. The controller
   also
   [signs the stored configs of the agents](configuration.md#the-config-from-the-cluster)
   with the new key.

A next key becomes current only after a rotation record that the current key
signs names it. Such a record leaves the fingerprint of the key in a file beside
the next key: `enrolled-controller.next.pub.endorsed` on an agent, and
`controller.next.pub.endorsed` on NATS. The switch needs that file. A missing
file, or the file of a different key, gives no switch. A host that has a next
key, but saw only the record of the switch, does not switch. It logs that the
controller signs with a key that it does not have.

NATS follows the same records.

`osapi client pki key get` shows the next key and each agent that the switch
waits for. An agent that is away for the whole grace period does not trust the
record of the switch, and needs a new admission.

The record goes in the state bucket, which each agent already reads, so the
rotation needs no new NATS subject or permission. An agent with its own NATS
user cannot write the record. An agent on a shared user can. Thus the controller
takes a record only when its own key signed it. An agent cannot start a rotation
or cause a switch. On a shared user it can remove the record. Only the
controller whose signer has the key files rotates the key.

## The identity on each NATS auth type

osapi connects to NATS with one of five auth types. They are `none`,
`user_pass`, `nkey`, `creds` and the auth callout. osapi's own NATS uses
operator mode, as `creds` does. The design of this section holds on each type
([ADR 0077](../../adr/0077-each-job-is-sealed-to-each-recipient.md)).
osapi-io/osapi#2298 builds it.

- The agent signs each record that it writes
  ([Each record that the agent writes](#each-record-that-the-agent-writes)).
- The controller seals the whole job to each recipient, and each agent seals
  each answer to the controllers.
- NATS keeps each agent to its own keys, where the agent has its own NATS user.
- The join with a token operates over NATS on each type
  ([The join over NATS](agent-join.md#the-join-over-nats)).
- A removal operates in osapi on each type, and cuts the NATS user where the
  type lets it.

### A whole job is sealed

The job client seals each job to each recipient before it stores the job
([ADR 0077](../../adr/0077-each-job-is-sealed-to-each-recipient.md)):

1. It makes a new random job key. It encrypts the operation and the data of the
   job with the key, with AES-256-GCM. The signed envelope of the controller
   covers the result.
2. It seals the job key to each recipient. The seal is HPKE in the suite of each
   key
   ([A secret in the definition is sealed](job-system.md#a-secret-in-the-definition-is-sealed)).
   The recipients are the agents that `job.Recipients` gives, and each
   controller. A controller opens a stored job for `job get`, a retry and a new
   send.
3. It writes the sealed keys of each recipient as one entry, `keys.<job>.<id>`,
   in the jobs bucket, before it sends the job. `<id>` is `<M>` of an agent or
   the ID of a controller. The agent reads only its own entry. A delete of the
   job, and the purge of a full bucket, also remove `keys.<job>.>`.

The ID, the target, the time and the recipients of the job stay readable. NATS
routes the job by them, and the controller indexes the job by them. The GCM tag
binds the job key to the signed ciphertext, so a different key does not open the
job. Thus an entry needs no signature.

The secret values of the data keep a key of their own, and the job client seals
that key to the agents only. The entry `keys.<job>.<M>` of an agent then holds
its sealed job key and its sealed key of the secret values. Thus a controller
that opens a stored job still sees no secret value. The controller cannot seal
that key to a different agent, and the additional data of each value names the
job ID. Thus a retry refuses a job with secret values (`job.ErrSealedJob`). A
new send of such a job goes only to the recipients of its secret key that are
still admitted.

A sealed key in the job record would limit a job to about 450 agents, under the
1 MiB maximum payload of NATS. Thus the sealed keys of each recipient are an
entry of their own.

The agent seals the data and the error of each answer with a new key. It also
seals the data of a status event in this way. It seals that key to the
encryption key of each controller. With several controllers, these are the
members of [the keyring](high-availability.md#the-keyring). With one controller,
it is the key of that controller. The controllers are few, so these sealed keys
go in the answer. The signature of the agent covers the sealed answer.

This benchmark measures the costs. Put it in `internal/secret/seal/` of osapi as
`cost_test.go`:

```go
package seal_test

import (
	"testing"

	"github.com/osapi-io/osapi/internal/pki"
	"github.com/osapi-io/osapi/internal/secret/seal"
)

func BenchmarkKeyFor(b *testing.B) {
	k, _ := pki.GenerateEncryptionKey()
	pub, _ := k.Public()
	s, _ := seal.New("0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b")
	var sk string
	for b.Loop() {
		sk, _ = s.KeyFor(pub)
	}
	b.ReportMetric(float64(len(sk)), "chars")
}

func BenchmarkSign(b *testing.B) {
	_, priv, _ := pki.GenerateKey()
	d := make([]byte, 2048)
	var sig []byte
	for b.Loop() {
		sig = pki.Sign(priv, d)
	}
	b.ReportMetric(float64(len(sig)), "bytes")
}

func BenchmarkVerify(b *testing.B) {
	pub, priv, _ := pki.GenerateKey()
	d := make([]byte, 2048)
	sig := pki.Sign(priv, d)
	for b.Loop() {
		_ = pki.Verify(pub, d, sig)
	}
}
```

Then run it:

```sh
go test ./internal/secret/seal/ -run '^$' -bench 'KeyFor|Sign|Verify'
```

At `cc519d7ac3`, on an Apple M1 Pro, it gave these costs. The time to sign was
0.3 ms to 1.2 ms in different runs.

| Item           | Size                                       | Time                              |
| -------------- | ------------------------------------------ | --------------------------------- |
| one sealed key | 1,214 bytes, or 1,619 characters base64url | 0.11 ms to seal                   |
| one signature  | 3,374 bytes                                | 0.4 ms to sign, 0.16 ms to verify |

The envelope stores the payload and the signature as base64, in JSON
(`job.SignedEnvelope`). Thus a stored signature is about 4,500 characters. For a
broadcast to 1,000 agents with one controller, the jobs bucket gets:

| Part                                                      | Count | Size         |
| --------------------------------------------------------- | ----- | ------------ |
| the entries `keys.<job>.<M>`                              | 1,000 | 1.6 MB       |
| the signatures of about four records of each agent        | 4,000 | 18 MB        |
| the sealed keys to the controller in answers and statuses | 4,000 | up to 8.6 MB |

The answer seal adds 8.6 MB more for each other controller. The envelope encodes
a sealed key in an answer as base64 again, as about 2,160 characters. The seals
of the job take about 0.11 s. The controller verifies 4,000 signatures in about
0.6 s.

A broadcast to 10,000 agents is thus about 280 MB. The seals of the job are 16
MB of it, and take about 1.1 s. A job with secret values has two seals for each
agent, so its seals are about 32 MB and take about 2.2 s. About 270 MB of it is
the answers: the signatures and the seals of the status events and of the
answers. The signatures and the seals use the hybrid suite
([The suite](crypto.md#the-suite)).

The default bucket of the jobs, `job-queue`, is 512 MiB with a TTL of 1 hour
(`internal/cli/commands/natsserver/defaults.go`). The build of this design,
osapi-io/osapi#2298, measures the size of the answers of each job type. It sets
the size of the bucket of the jobs, and the TTL of the answers of a broadcast,
from that measurement. `osapi client health` shows the use of the bucket of the
jobs.

### The NATS user of each agent

NATS keeps an agent to its own keys, consumers and job subjects where the agent
has its own NATS user. These are the types:

- osapi's NATS and `creds`, in operator mode, with the JWT that the join gives
  each agent. With a scoped signing key, the controller puts the tag
  `machine:<M>` in the user JWT, at the join and at each renewal. The template
  of the signing key of the agents has `{{tag(machine)}}` in each subject of one
  machine. With a signing key that is not scoped, the JWT has the subjects of
  the machine itself.
- The auth callout. The answer of the callout has the subjects of the machine of
  the agent's nkey.
- `user_pass` and `nkey` with a user for each agent. The server entry that
  `osapi cluster apply` prints has the subjects of the machine
  ([What each NATS setup needs](agent-join.md#what-each-nats-setup-needs)).

The server puts the value of the tag in each subject of the template. It drops
each allowed subject whose tag the JWT does not have, and keeps the others. Thus
an agent whose JWT has no tag still connects. It has only the subjects with no
tag, such as its inbox and the pulls of `_any`. It cannot write its records. At
its start, such an agent asks for a renewal on `join.renew`, and the controller
gives it a JWT with the tag. The agent starts no consumer of jobs until its JWT
has the tag. Until then, health shows that the machine waits for its NATS user.

The controller adds the tag with `jwt.TagList.Add`, which makes it lower case,
and the server matches the tag as it is. Thus `<M>` is the machine ID in lower
case. `osapi nats permissions get --role agent` prints the template. With
`--machine-id`, it prints the subjects of one machine.

In operator mode, `agent.creds` is one user for each agent that connects with
it, as a static user is. Thus health shows such an agent as `shared`.
`osapi cluster apply` gives each agent a join string, so each agent of `apply`
has a JWT of its own.

| Key or subject                                                             | The agent can                  | NATS keeps it to the machine                                       |
| -------------------------------------------------------------------------- | ------------------------------ | ------------------------------------------------------------------ |
| each key of [its records](#each-record-that-the-agent-writes)              | write and read                 | yes                                                                |
| `keys.<job>.<M>` in the jobs bucket                                        | read                           | yes                                                                |
| `jobs.<job>` in the jobs bucket                                            | read                           | no: a job ID does not name a machine, and the job is sealed        |
| `drain.<M>` and `agent-config.<M>`                                         | read                           | yes                                                                |
| `pki.controller`, `pki.cert.nats`, the build keys, the extension approvals | read                           | no: each agent reads the same record, which a controller key signs |
| its consumers `<name>_query_<M>` and `<name>_modify_<M>`                   | make, change, pull, ack        | yes                                                                |
| the consumers `<name>_query_any` and `<name>_modify_any`                   | pull, ack                      | no: each agent shares them                                         |
| the job subjects                                                           | read, through its own consumer | no: see below                                                      |
| the file objects                                                           | read                           | no: see below                                                      |
| `enroll.response.<M>` and its own inbox                                    | subscribe                      | yes                                                                |
| `enroll.request`, `join.request`, `join.renew`, `join.rotate`              | send                           | no: the controller verifies the signature of the machine           |

`<name>` is `agent.consumer.name`, which is the same on each host of a fleet. A
read of a key names the key in the subject of NATS. A direct get has it, and so
does the create of a consumer with one filter,
`$JS.API.CONSUMER.CREATE.<stream>.<name>.<filter>`. The server refuses a
consumer whose filter is not the one of the subject. Thus NATS keeps each such
read to the keys of the machine. The agent's set has no
`$JS.API.CONSUMER.*.<stream>` and no
`$JS.API.CONSUMER.DURABLE.CREATE.<stream>.>`, because those forms take any name
and any filter from the body. Thus each read of a bucket by an agent has one
filter, and a read with more than one filter fails.

The key names of a bucket stay readable. The bind of a bucket reads
`$JS.API.STREAM.INFO.<stream>`, which can list each subject. Thus each agent can
list each key name, with the job IDs and the machine IDs in the names. It cannot
read the values of a different machine.

A consumer with more than one filter, such as the consumer of an agent, is made
on `$JS.API.CONSUMER.CREATE.<stream>.<name>`. That subject names the consumer,
not its filters. Thus a permission cannot keep its filters to `host.<M>`, and an
agent can read each job subject through its own consumer. It gets only
ciphertext, because the job is sealed. It cannot pull from the consumer of a
different agent, so it cannot take the job of that agent.

A job to a label goes on a subject of the label. An agent can read the subject
of a label that it does not have. It cannot open the job, because the job client
seals the job key only to the agents with the label
([The labels that count](agent-join.md#the-labels-that-count)).

The controller makes the two consumers of `_any`. It takes their settings from
the values of `agent.consumer.*` of the cluster in the Cluster spec. A value of
a host for these keys applies only to the consumer of that agent. The Cluster
spec refuses a value of a host for `agent.consumer.name`, because each agent
finds `_any` by the name of the cluster. An agent can only pull from them and
ack, so it cannot delete or change them. Each agent can take each job of `_any`
([ADR 0052](../../adr/0052-shared-any-consumer.md)).

A job names a file object by its name and its SHA-256, inside the sealed job.
Each agent can read each file object, because a job that names a file can go to
each host. A value that must stay secret goes in a secret of the definition, not
in a file object.

### What each auth type gives

| Auth type                                    | NATS keeps the agent to its own keys | The cut from NATS at a removal                                                            |
| -------------------------------------------- | ------------------------------------ | ----------------------------------------------------------------------------------------- |
| osapi's NATS, in operator mode               | yes                                  | at once                                                                                   |
| `creds`, another server in operator mode     | yes                                  | at once with an operator signing key, else at the expiry of the JWT, with `agent_ttl` set |
| the auth callout                             | yes                                  | at the next connection, and with `agent_ttl` set, at most that time later                 |
| `user_pass` or `nkey`, a user for each agent | yes                                  | when the administrator removes the entry that `apply` prints                              |
| `user_pass` or `nkey`, a shared user         | no: health shows `shared`            | no                                                                                        |
| `none`                                       | no                                   | no                                                                                        |

A JWT or a callout decision with an empty `controller.join.agent_ttl` does not
expire. Thus on `creds` with no operator signing key, and on the callout, the
cut at expiry needs `agent_ttl`.

On each type, each record verifies and each job is sealed. Where NATS does not
keep an agent to its own keys, one agent can still delete the records of a
different agent. It can also pull from its consumer. It cannot read what it
takes, and it cannot write a record that verifies. A job of one host that it
takes ends with no valid answer, as `timeout`.
[What each NATS setup needs](agent-join.md#what-each-nats-setup-needs) has the
users of each type.

### A removal in osapi

A removal of a machine operates in osapi on each type. It is a revoke, a delete,
or a reject of an admitted machine ([Admission](admission.md)). A host with
`remove: true` in the cluster file ends in the same delete
([A host that leaves the cluster](reconcilers.md#a-host-that-leaves-the-cluster)).
From the first write of the removal:

- The job client seals no job to the machine.
- Each reader ignores each record that the machine signs.
- The controller sends again each job of `_any` that the machine took, and that
  has no valid answer. A status event under the key of the machine,
  `status.<job>.<event>.<M>.<time>`, shows that it took the job. The removal
  deleted the key of the machine, so the event does not verify. The controller
  still uses it, because a false event can only cause one more send. The
  controller seals the job again to the agents that are admitted, so the removed
  machine cannot open it. It writes the status event `resent`.
- An agent that cannot open a job of `_any` gives the job back (Nak). NATS then
  gives it to a different agent. Thus a removed agent that still pulls from the
  consumer of `_any` does not keep its jobs. Each Nak counts against
  `agent.consumer.max_deliver`, 5 by default. Thus a removed agent that pulls
  again and again can use up the deliveries of a job. The cut of its NATS user
  stops it, where the type cuts it.

The machine can have run the job before the removal. Thus a job of `_any` can
run two times when an operator removes a machine during the job. The controller
also cuts the NATS user where the type lets it
([Revocation](agent-join.md#revocation)).

### The audit and the spans of the identity

- A new send of a job of `_any` writes the audit entry `job.resend`, with the
  actor `system`, the job ID and the machine ID. It has the span `job.resend`.
- The audit entry `agent.join` names the NATS user of the machine. It never has
  a password or a seed.
- The span of each read has `osapi.record.verified` and the reason of a refusal.
  A read of many keys, such as a list of the agents, has two counts on its own
  span. They are the records that verified and the records that it ignored. It
  never has a signature, a key or a sealed value.
- The move of a machine to the `signed` form writes the audit entry
  `agent.signed`. It has the actor `system`, the machine ID and the count of the
  timeline events that it signed again. It has the span `agent.signed`.
- The agent has no audit log. Thus the controller writes the audit entry
  `agent.migrate` from the event `migrated` of the timeline of the machine, as
  it does for a cut. The entry has the actor `agent`, the name
  `sign-file-state`, and the counts of the records that the agent signed and
  dropped. The migration in the agent has the span `agent.migrate`.
- The seal of a job is in the span `job.publish`, and the open of a job is in
  the span of the job.
- `agent.pki.controller_pin` is a key of the config that `apply` writes. Thus
  the audit entry and the span of that write cover it.
- A job key, an entry `keys.<job>.<id>` and a sealed value are never an
  attribute of a span or a field of an audit entry. A test checks it.

## Failure is never silent

**Verification does not fail open.** When the key store is not available, osapi
does not treat a message as verified. It does not believe a message that it
cannot check.

Each rejection has a named cause, not a general failure. Thus an operator can
tell these causes apart:

- an agent that did not enroll
- an incorrect signature
- a key store that osapi cannot reach

## Always on

PKI is always on (osapi-io/osapi#1307). `controller.pki.enabled` and
`agent.pki.enabled` do not exist, and the config check refuses them as unknown
keys. The controller always runs admission and signs each job. The agent always
enrolls at its first start and verifies each job. An agent takes no job until
the controller admits it. `controller.pki.auto_admit` stays, `false` by default,
for a test fleet such as the lab and the integration suite.

The default key directories differ: `/var/lib/osapi/signer` for the key of the
controller, which its signer holds, and `/var/lib/osapi/agent/pki` for the
agent. The agent runs as `osapi` and writes its key there at run time
([A user for each component](install.md#a-user-for-each-component)). The agent
keeps the public key of the controller as `enrolled-controller.pub` in its
directory. The signer keeps the public key of the controller as `controller.pub`
in its directory. Thus one directory for the two does not make the agent read
the key of the controller as its own enrollment.

`GET /agent` reports `key_stored` and `verified` for each agent. An agent with
no `enrolled-controller.pub` is not enrolled. At its start it joins with its
join string, or it waits in `Pending` for an admission over NATS. An agent with
the keys of an older release needs a new admission
([An agent that was admitted with an older key](#an-agent-that-was-admitted-with-an-older-key)).

## What this is not

**Transport credentials are not identity.** NATS credentials control who can
connect, and where each agent has its own user, which keys it can touch. This
mechanism controls which messages osapi believes after the connection. A holder
of valid NATS credentials still cannot make a false record, or open a job that
is not sealed to it.

A hostname is not an identity, but it is for one machine
([A name is for one machine](#a-name-is-for-one-machine)). When two machines
report one hostname, targeting uses the admitted records, not the order of
arrival.

A machine ID that a second machine uses again does not get trust. The usual
cause is a restored VM image. Only an accepted enrollment replaces the stored
key.

## Where this connects

[The job system](job-system.md) tells what a signed response answers, and where
the signature is in the life of a job.

______________________________________________________________________

Written from `internal/agent/`, `internal/pki/`, `internal/job/registration.go`
and `internal/job/client/agent.go`.
