# Agent identity

The controller must know two things. An answer came from the machine that it
addressed. A machine that claims a hostname holds that hostname: no other
admitted machine has it. The two facts come from one stored signing key for each
agent. The identity is the machine ID and the key. The hostname can change.

The NATS user is not the identity.
[The identity on each NATS auth type](#the-identity-on-each-nats-auth-type) has
the auth types of today and of the target.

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
process. The controller's fingerprint is the SHA-256 hash of its public signing
key only, with its suite ID (`pki.FingerprintOf`). Its signing key signs its
public encryption key, in the join reply and in the record `pki.controller`.

The job client seals each secret value of a job to this key of each target agent
([A secret in the definition is sealed](job-system.md#a-secret-in-the-definition-is-sealed)).

### An agent that was admitted with an older key

v0.3.0, or a build before it, admitted an agent with `agent.key` and
`agent.ekey` or `agent.xkey`. The compatibility rule starts at v0.4.0, so it
does not cover such an agent
([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).
When the upgraded agent starts, it makes `agent.skey` and `agent.kkey`, and
removes the old files. Its two keys and its fingerprint change. Its
`enrolled-controller.pub` has the old key of the controller. The agent cannot
parse that file. Thus it stops with the error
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

The agent writes these records. Today it signs the registration and each job
response with its admitted key. It also signs the join, renewal and rotation
requests. The job client verifies each response. The target adds no signature on
the other records.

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
([The identity on each NATS auth type](#the-identity-on-each-nats-auth-type)).
The consumer names of the agent, `drain.<M>`, `agent-config.<M>` and
`enroll.response.<M>` use `<M>` too.

On Linux, the machine ID is lower-case hexadecimal, so only the keys that named
the hostname change. On a host whose machine ID has upper case or `-`, such as
macOS, each key of the machine changes. The agent does not read its old keys
again ([Make a change](../../AGENTS.md#make-a-change)). The controller deletes
them with the other agent records that have no signature. The agent writes each
record at its new key at its next heartbeat, interval of facts or job. A managed
file gets its state at the new key at the next job that writes the file, as on a
new host.

The signature covers the domain prefix `osapi-record-v1`, the bucket, the key,
the machine ID, a sequence number, the time and the value. Thus a value that
somebody copies to a different key, or to a different machine, does not verify.
The sequence number goes up by one at each write of the agent. At its start, the
agent reads its own records. It starts above the highest sequence in them, and
above the time of its start in nanoseconds. Thus a clock that goes back, or a
restored VM, does not give a lower sequence.

The sequence guards each key that the agent writes again. These are the
registration, the facts, the time last seen, a pending change and the state of a
file. A reader keeps the highest sequence of each such key, and ignores a record
with a lower or the same sequence. A reader also ignores a registration, facts
and a time last seen that are older than their interval of writes. Thus a reader
that restarts does not take an old copy either. A key that the agent writes one
time, such as a status event, has the time in its name, and the signature covers
the name.

Each reader ignores a record that neither the admitted key of its machine nor a
controller key signed. The controller reads each of these records, and the agent
reads its own file state. A registration of a machine that is not admitted shows
as not verified, and gets no work. The controller counts each record that it
ignores, by machine and kind. `osapi client health` shows such a machine as a
problem, with the kind of the record and the reason.

A record from before the signature has no signature. The TTL of 1 hour of
`job-queue` removes the old status events and answers. The next heartbeat writes
the registration and the time last seen again. The state bucket has no TTL. Thus
at each start, the controller deletes each agent record with no signature,
whatever its machine part. These are the keys `timeline.` and `seen.` of the
state bucket, and each key of the file-state bucket. This also removes the old
keys of a host whose machine ID has upper case, which the NATS user of its agent
cannot touch. A file then gets its state at the next job that writes it, as on a
new host. The delete does not touch the other keys of the state bucket, such as
the timeline of each component, `component.<component>.<host>.<event>.<time>`. A
record with a signature of its own form, such as `pki.controller` and
`pki.cert.nats`, is not a record with no signature.

The controller also writes records under the key of a machine, and signs each
with a controller key:

- the events of the timeline of a machine from admission, `drain`, `undrain`,
  `refused` and `hostname_changed`
- the status events `submitted`, `retried`, `refused` and `resent`
- the job, the config of the agent, `pki.controller`, `pki.cert.nats` and the
  drain flag

A reader takes a controller key for these records, and the agent obeys only a
record that a controller key signed. The drain flag `drain.<M>` is in the
reconcile bucket, which an agent can only read on each type with users. Thus a
different agent cannot start or end a drain, also on a shared NATS user. On
`none`, a different client can delete the flag, and a missing flag reads as no
drain.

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

osapi connects to NATS with one of five auth types today. They are `none`,
`user_pass`, `nkey`, `creds` and the auth callout. osapi's own NATS uses
operator mode, as `creds` does.

In the target of osapi-io/osapi#2526, NATS runs in operator mode only
([ADR 0092](../../adr/0092-nats-in-operator-mode-only.md)). Each agent has a
scope of its own subjects and keys, by machine ID. The JWTs of an agent are
short, and the agent renews them. Thus a removal is a renewal that stops. The
signatures of today stay: the registration, the job responses, and the join,
renewal and rotation requests. The target adds no signature on the other
records, and no seal of the whole job. Only the values of secrets are sealed. An
agent joins only with a bootstrap token over NATS
([ADR 0093](../../adr/0093-one-join-path.md)).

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
