# Admission

Admission decides which machines can join osapi. PKI is always on: a new agent
asks to join, and it gets no work until an operator admits it. The operator can
also reject the request, or revoke a machine that was admitted before.
[Agent identity](agent-identity.md) tells what the stored key proves after
admission. This page tells how a machine gets that key, and who decides.

## The four states

Each machine has one admission record. The **machine ID** is the key of the
record, not the hostname, because a hostname can change. A hostname is for one
admitted machine.
[A name is for one machine](agent-identity.md#a-name-is-for-one-machine) has
what a join, an admit and automatic admission answer when a different machine
holds the name.

| State      | Means                                                 | Next                   |
| ---------- | ----------------------------------------------------- | ---------------------- |
| `pending`  | The machine asked to join. Nobody decided.            | `admit` or `reject`    |
| `admitted` | The controller stores the key, and the machine works. | `revoke`               |
| `rejected` | An operator refused the request, with a reason.       | The machine asks again |
| `revoked`  | An operator removed the key of an admitted machine.   | The machine asks again |

The store is the enrollment bucket in NATS KV. Each state has a key prefix:
`enrollment.` for pending, `accepted.` for admitted, `rejected.` and `revoked.`
for the decisions. The prefixes of pending and admitted are older than the word
admission. They stay, because a new name would orphan the keys that a running
controller has. `internal/controller/admission/store.go` reads the four.

An agent sends its request to `<namespace>.enroll.request`. Each controller
subscribes to that subject in the queue group `osapi-controllers` (`ServeEnroll`
in `internal/controller/admission/watcher.go`). Thus with more than one
controller, one controller stores each request, and admits it when automatic
admission is on. For a new request, that controller also writes the audit entry
and the event. A new request is the first request of a machine, or a request
with a new key.

The type of the four states is `types.AdmissionState`, in `pkg/sdk/types`. The
states cross the API: the `state` filter of the list and the state of each
record use the type. Thus the spec has one `AdmissionState` schema, and the SDK
and the UI use it.

One machine can have more than one record at a time. A revoked machine that asks
again has a `revoked.` record and an `enrollment.` record. The store returns one
record for each machine, in this order: pending, admitted, rejected, revoked.
When the first is pending and there is a second, the record shows the second as
`previous`, with its fingerprint as `previous_fingerprint`. Thus an operator
sees that a request comes from a machine that was rejected or revoked before,
and sees when its key changed. Admission deletes the `rejected.` and `revoked.`
records of the machine. It deletes the `revoked.` record before it writes the
admitted record, and fails when it cannot.

## The API

The admission group is an [endpoint group](endpoints.md), in
`internal/controller/endpoints/admission`. The CLI commands, the spec and the
CLI pages are generated from it.

| Route                                     | CLI                             | Permission        |
| ----------------------------------------- | ------------------------------- | ----------------- |
| `GET /api/admission[?state=]`             | `osapi client admission list`   | `admission:read`  |
| `GET /api/admission/{machine_id}`         | `osapi client admission get`    | `admission:read`  |
| `POST /api/admission/{machine_id}/admit`  | `osapi client admission admit`  | `admission:write` |
| `POST /api/admission/{machine_id}/reject` | `osapi client admission reject` | `admission:write` |
| `POST /api/admission/{machine_id}/revoke` | `osapi client admission revoke` | `admission:write` |
| `DELETE /api/admission/{machine_id}`      | `osapi client admission delete` | `admission:write` |

`GET /api/admission` answers `total_items`, `state_counts` and `items`.
`state_counts` is the count of the records in each state, of all states: the
`state` filter does not change it. `osapi client admission list` prints the
counts. The chips of the Admission page in the UI show `state_counts` too. The
Pending admission count of the dashboard and of the side bar is its `pending`
([The dashboard](ui.md#the-dashboard)).

The three decisions and the delete answer 204. A machine ID with no record, or
with no record in the state that the decision needs, answers 404. The controller
always runs admission, and does not start when the enrollment bucket does not
open. Thus no route answers that admission is off.

`admin` has the two permissions. `operator`, `automation` and `read` have only
`admission:read`. `auditor` and `observer` have neither. Admission decides which
machines can run jobs. Thus it is a separate permission, not part of
`agent:write`, and a token that can drain agents cannot admit one.
[Permissions](permissions.md) has the roles.

## Admit needs the fingerprint from the machine

`admit` takes a fingerprint, and the controller compares it with the fingerprint
of the keys in the request. The fingerprint covers the signing key and the
encryption key of the agent
([Agent identity](agent-identity.md#the-encryption-key)). A different
fingerprint answers 409, and the machine stays pending. The controller reads the
request one time, and records the keys that it compared. Thus a new request that
arrives in between does not change what the operator admits.

The fingerprint that `admission list` shows comes from the request, and so does
the key. A copy of that value proves nothing. The operator reads the fingerprint
on the machine:

```bash
osapi pki key get --name agent  # on the machine: the keys, the fingerprint, the admit command
osapi client admission admit --machine-id <id> --fingerprint SHA256:...
```

`osapi pki key get --name agent` reads the keys in `agent.pki.key_dir`. It shows
the fingerprint that covers the two keys, with the command that admits the
machine. Its `--json` gives `machine_id` too, which `osapi cluster apply` reads
for the Cluster spec (osapi-io/osapi#2267). It makes no key: the agent makes its
keys at its first start, and `osapi pki key create --name agent` makes them
before then. `osapi pki key get --name agent-encryption` shows the public
encryption key, in the nkeys form that starts with `X`.

When the two fingerprints are the same, the request came from the machine that
the operator looked at. It did not come from a different publisher on the bus.
The controller calculates the fingerprint of the request from its two public
keys. It does not use the fingerprint that the request states. Each record of
the API has the public encryption key as `encryption_key`.

A pending agent writes the same instruction to its log, with its machine ID and
fingerprint, when it starts.

## Reject, revoke and delete

`reject` takes an optional reason, up to 1024 characters. The controller sends
the rejection to the agent, deletes the request, and keeps a `rejected.` record
with the reason and the time.

`revoke` removes the stored key at once. After that, nothing that the machine
signs verifies, and it gets no work. The controller keeps a `revoked.` record.
It does not tell the agent. [Agent identity](agent-identity.md) tells how to
make the machine ask again.

`delete` removes the stored key and each record of the machine, in each state,
and keeps none. A machine that asks again after a delete is new: its request
shows no `previous`.

Revoke and delete both stop the machine at once. They differ in what remains.
Revoke is for a machine that is not trusted: the record stays, so the machine is
flagged if it asks again. Delete is for a machine that goes away on purpose,
such as a VM that is rebuilt or removed. Nothing about it was wrong, so nothing
about it remains. Automation that rebuilds a machine deletes it first.

### A removal that stops in the middle

A removal changes more than one record, and other requests of the machine can
come while it runs. Thus its first write is the `revoked.` record, for a delete
and a reject of an admitted machine too. A rotation, a rename and a renewal read
that record from the bucket, and refuse the machine, also when its admitted
record is still there. Then the controller revokes the NATS user of the machine
and removes its key. A delete removes the `revoked.` record last.

- When the revocation of the NATS user fails, the machine stays refused, and the
  removal can run again. An admission of the machine ends that removal first.
- The removal deletes the admitted record only at the revision that it read.
  When a join changed the record in between, the removal starts again, and also
  revokes the NATS user of that join.
- A renewal and a join over NATS read the two records again after they make the
  JWT. They give it only when the machine is still admitted.

## Machines that stop reporting

A machine that goes away without a delete keeps its key, and a stored key is
trust that nobody uses. `controller.pki.delete_after` deletes an admitted
machine that has not reported for that long, such as `720h`. It is empty by
default, and empty is never.

The `stale-machine` [reconciler](reconcilers.md) does the work, in the leader
only, so one controller deletes a machine and audits it one time. It watches the
record of each admitted machine, `accepted.<machine ID>`, and runs a machine
again at its deadline. The deadline is the last report of the machine, or its
admission when it never reported, plus `delete_after`. `DeleteStale` in
`internal/controller/admission/delete.go` reads one machine and deletes it when
it is not in the registry and its deadline is past. Only admitted machines are
deleted. A pending, rejected or revoked record stays.

When `delete_after` is not above zero, the reconciler deletes no machine. It
still frees the record of each name that no admitted machine has
([A name is for one machine](agent-identity.md#a-name-is-for-one-machine)).

When the registry or the last reports do not read, the controller deletes no
machine. A machine that the controller cannot see is not a machine that is gone,
and an outage of the bus must not delete the fleet. A machine that was offline
for less than `delete_after` keeps its key. The reason is that its last report
stays in the state bucket while the registry entry expires.

## Online and last seen

Each record shows whether the agent reports now, and when it reported last.
`online` comes from the agent registry: an agent with a live heartbeat is
online, and its last report is the time of that heartbeat. The registry entry
expires with its TTL. Thus each agent also writes `seen.<machine_id>` to the
state bucket, once a minute (`seenInterval` in `internal/agent/heartbeat.go`).
That key keeps the last report of an agent that stopped. A machine that never
reported has no last seen.

## A join token admits

A join token is an operator's decision made ahead of time. An agent that joins
with one ([Agent join](agent-join.md)) is admitted at once, with no pending
record, and its admitted record names the token as `join_token`. A join clears
an earlier pending, rejected or revoked record of the machine, as an admit does.
In operator mode, each join over NATS has
[its own NATS user](agent-join.md#one-nats-user-for-each-machine), which
replaces the one of the record.

A join does not replace the key of an admitted machine. A join for a machine ID
that is admitted with different keys is refused with a 409
(`admission.ErrMachineAdmitted`), before the token loses a use. When two joins
for one machine ID come at once with different keys, one passes. The other gets
this error, and its token gets its use back. A join with the same keys and a new
token admits the machine again. To join a machine with new keys, an operator
deletes its admission first. An agent that changes its own keys uses a rotation,
which its old key signs
([Agent identity](agent-identity.md#rotation-without-an-outage)).

## Automatic admission

`controller.pki.auto_admit: true` admits each request when it arrives, with no
check of the fingerprint. It is for development and tests, such as a lab that
makes new VMs at each push. The setting was `auto_accept` before 18 November
2026\. The old name does nothing now.

Automatic admission does not admit a request whose keys are not the keys of an
admitted machine with the same ID. That request stays pending, so that an
operator compares its fingerprint with the host. A request carries no proof that
it comes from the machine, so an automatic admission of it would replace the
admitted key.

## Traces

Each store operation is a span: `admission.list`, `admission.get`,
`admission.admit`, `admission.reject`, `admission.revoke` and
`admission.delete`, with the attribute `osapi.agent.machine_id`.
`admission.list` has `osapi.admission.count`. The trace table of the CLI and the
UI show the machine ID as `machine=<id>`. [Observability](observability.md) has
the others.

## The UI

The Admission page, at `/admission`, lists the records in one table, in the
order of the states above. A chip for each state has its count. The count of
Admitted comes from `GET /api/health/status`, as on the dashboard
([The health status](observability.md#a-sub-component-has-an-address-and-a-url)
has the count). A row has the status, the hostname, the age of the last report
and the start of the fingerprint. The list has no action.
`/admission?status=pending` shows only the pending records. The Pending
admission count of the dashboard opens it. The count on the Admission link of
the side bar opens `/admission`.

A row opens `/admission/<machine ID>`, the page of the machine. Its Overview has
the card of the record: the hostname, the fingerprint, the public encryption
key, and Admit and Reject for a pending record. Admit opens a field for the
fingerprint, and the button stays off until it has a value. The menu of the page
has Revoke for an admitted record, and Delete. Reject, Revoke and Delete are
red, and each asks in a modal that names the host
([A question before a change](ui.md#a-question-before-a-change)). A Delete goes
back to the list. A token without `admission:write` sees the page without the
buttons. The Timeline tab has the admission events of the agent and each action
of a person on the record ([The timeline](ui.md#the-timeline)). Raw has the JSON
of the record.

## What this page does not cover

- The key handshake, job signatures and key rotation:
  [agent identity](agent-identity.md).
- Why a pending agent gets no work, and the drain states:
  [the job system](job-system.md).
