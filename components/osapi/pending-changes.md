# Pending changes and the rescue path

A change that can cut a host off from osapi does not become managed at once. It
is pending. The host keeps a copy of what the change replaces, and a systemd
unit puts that copy back if the controller does not confirm the change in time.
netplan is the first behavior that uses this. A firewall or a NATS credential
change can use it too.

## Why a change can be pending

osapi sends a job over NATS and gets the result over NATS. A netplan change that
removes the route to the NATS server stops both. Before this design, three
things went wrong on the lab (osapi-io/osapi#1707):

- The controller waited for a result that could not arrive, and the CLI got a
  500 after the wait.
- The record of the file said osapi managed the new file, but nobody could
  confirm that the new file worked.
- At reconnect, NATS sent the job again, and the agent made the same bad change
  a second time.

`netplan try` was the first fix. It reverts the network, but it leaves the new
file in `/etc/netplan`. Thus the next `netplan apply`, or the next boot, makes
the bad change again. It also needs a terminal, and osapi gave it one through
standard input. osapi does not use `netplan try`.

## The rule

**osapi's record of a change becomes managed only after the controller confirms
the change.** Until then the record keeps the managed version that was there,
and it shows the pending version next to it. A rollback does not change the
managed version. Thus nothing deploys the rolled-back change again. A person
sends a new change to try again.

## Who does what

| Step | Who        | What                                                                                                                                                                                                                                                                                                  |
| ---- | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1    | Agent      | Starts the unit `osapi-netplan-check@<job>`. The unit runs as root: it builds a tree under `/run/osapi-rescue-check`, copies `/etc/netplan` into it, puts the new content on it, and runs `netplan generate --root-dir` on the tree. If netplan refuses the content, the start fails with the reason. |
| 2    | Agent      | Writes the snapshot: each file that the change touches, with its old content or "absent".                                                                                                                                                                                                             |
| 3    | Agent      | Starts the rescue unit `osapi-rescue@<job>`, an instance of the template `osapi-rescue@.service`. The unit runs `osapi agent rescue --wait --job <job>`. It tells systemd that it is ready after it loaded the job, so the start returns only for a rescue that waits.                                |
| 4    | Agent      | Acknowledges the job message, so NATS does not send it again.                                                                                                                                                                                                                                         |
| 5    | Agent      | Makes the change: writes the file, records it as pending, and runs `netplan apply`.                                                                                                                                                                                                                   |
| 6    | Agent      | Writes the result of the job with the status `pending` and the time of the rescue. The CLI shows it at once.                                                                                                                                                                                          |
| 7a   | Controller | Sees the `pending` result, and sends a confirm job to the host.                                                                                                                                                                                                                                       |
| 7b   | Agent      | Runs the confirm job: stops the unit, keeps the snapshot as a confirm that is not finished, makes the record managed, writes the final result, `ok`, and then removes the snapshot.                                                                                                                   |
| 8    | systemd    | No confirm before the rescue time: the unit rolls the change back. It copies the tried config, puts each file back, and runs `netplan apply --state` with the copy.                                                                                                                                   |
| 9    | Agent      | After the rescue, it reconnects and writes the final result, `failed`, with the error code `rolled_back`: `rolled back: the controller did not hear from <host> within <delay>`.                                                                                                                      |

The status of a job is the event of the highest rank, so the final result
outranks `pending`. The timeline shows both events, in order.
[Job system](job-system.md#what-a-caller-gets-back) has the ranks.

The controller decides. The host only carries out the decision. The `pending`
result in step 6 shows that the agent can write to NATS after the change. The
confirm job in step 7 shows that the controller can reach the agent. A change
that breaks either direction is rolled back.

There is no remote command to confirm or to roll back by hand. When NATS is
down, nobody can reach the agent. A person who has root on the host can run
`osapi agent rescue --job <job>` or `osapi agent rescue --all`, which rolls the
change back at once. Otherwise the person waits for the rescue unit.

## The snapshot

The snapshot is in `/var/lib/osapi/pending/<job>/`:

- `change.json`: the job, the host, the behavior, a summary of the change, the
  time it started, the time of the rescue, and each file with its mode and
  whether it existed.
- `old/<n>`: the old content of each file that existed.
- `result.json`: the result of the job, which the confirm writes as the final
  result.
- `state/`: a copy of the config that the change tried, which the rescue makes
  before it puts the files back.
  [An interface that a change adds](#an-interface-that-a-change-adds) tells why.
- `announced`: an empty marker. It shows that the controller has the `pending`
  result of the job. The agent writes the `pending` result again until it
  exists.
- `handled`: an empty marker. It shows that the job of the change tried to write
  its `pending` result. Until then the job runs, and the agent writes nothing in
  its place.
- `rolled-back.json`: written by the rescue. The agent reads it, writes the
  final result, and removes the directory.

The directory of a job has four names, and the name shows the stage. `<job>` is
a pending change. `<job>.confirm` is a confirm that is not finished.
`<job>.rescue` is a rescue that started and did not finish: the rescue renames
`<job>` to it before it changes a file. `<job>.rolled-back` is a rescue that the
agent did not report yet. A file, `<job>.reported`, is the marker that the agent
wrote for a rescue that it reported. A directory `<job>.check` holds the request
of a check of a new config. Only a lowercase UUID is a job ID: the ID is a
directory name and the instance of a unit that root starts, so it has no `.`,
`/` or `@`.

## A confirm that does not finish

A confirm does not remove the snapshot first. The agent renames `<job>` to
`<job>.confirm`, stops the unit, settles the records, writes the final result,
and only then removes `<job>.confirm`. A step that fails leaves it. A confirm
job that comes again finds `<job>.confirm` and finishes from it: it settles the
records again and writes the result. The agent also finishes each
`<job>.confirm` at its start and at each pass of its reporter, so an agent that
restarted between the steps finishes without a second confirm.
`osapi agent rescue --all` at boot leaves a `<job>.confirm`: the change is
confirmed, and it is not rolled back. A confirm job whose change is already
finished answers with success and writes nothing. The same holds for a change
that the rescue rolled back: when the agent loses NATS, the confirm that the
controller sent reaches it after the rescue. The job that made the change has
the failure, `rolled_back`, so the confirm has nothing to add and does not fail.
Thus the latest failed job is the job of the change, and not a confirm.

## A rescue that the agent cannot remove

The rescue runs as root, and the agent can run as the `osapi` user. Root writes
nothing in a path that the agent owns, because the agent could plant a link
there. The rescue writes its outcome, `rolled-back.json`, and its copy of the
tried config in `/var/lib/osapi-rescue/<job>`, a directory of root (mode 0755,
files 0644). Root writes each file with `atomicfile`: it opens a temporary file
with `O_CREATE|O_WRONLY|O_TRUNC` and renames it over the name. Thus the
directory, which only root can write, is what protects the files: the agent
cannot plant a link in it. The agent can read it and cannot write it. The agent
reads the outcome and writes the final result one time: it makes the file
`<job>.reported` in `/var/lib/osapi/pending`, which it owns, after it wrote the
result. A pass of the reporter that finds the marker does not write a second
result. Root removes the directories of a job that the agent reported when a
rescue finishes, and only then: the cleanup runs at the end of the rescue of a
change. Thus the boot unit removes them only when a change was pending at boot,
and a host that boots with no pending change keeps them until the next rescue.

The rescue reads only this directory and the host. It does not need NATS or a
running agent.

## An interface that a change adds

osapi never runs `ip link`. A plain `netplan apply` does not delete a virtual
interface that the config no longer defines. A lab test showed it: after a
rescue removed a file with a dummy interface, the route through the interface
went away and NATS came back, but the interface stayed. Thus the rescue first
copies the config that the change tried, `/etc/netplan`, to `state/etc/netplan`
in its own directory. Then it puts the files back and runs
`netplan apply --state <rescue directory>/state`. netplan reads the tried config
from that directory and deletes each virtual interface that it defines and the
restored config does not. The revert of `netplan try` does the same. On
ubuntu-1, with netplan 1.1.2, the dummy interface went away and NATS answered
within 2 s.

## A reboot during the trial

The unit of a job does not survive a reboot: the template has no `[Install]`
section, so nothing starts an instance at boot. `osapi agent service install`
installs one more unit, `osapi-rescue-boot.service`. At boot it runs
`osapi agent rescue --all`, which rolls back each change that has a snapshot,
and finishes each rescue that a reboot or a kill stopped half way. After a
reboot the controller can no longer confirm a change from before it, so each one
is rolled back.

## A path that has a pending change

While a job's change is pending on a path, the netplan behavior does not change
the path for another job. The same change again, with the same content or the
same removal, follows the first change: nothing runs and no record changes. The
job writes the status `pending` with `changed: false` and the rescue time of the
first job, and its job ID is kept in the `followers` directory of the snapshot
of the first job, with its result. When the controller confirms the first
change, the agent writes the final result of the repeat as `completed` with
`changed: false`. When the rescue rolls the first change back, the agent fails
the repeat with the error code `rolled_back`, in the same pass that fails the
first job. The agent writes the pending result of the repeat and records it in
the snapshot under one lock, the same lock that the confirm and the report of a
rollback hold. Thus a confirm or a rollback sees a repeat only after its pending
result is written, and a pending result never replaces a final one. If the first
change ended and was reported before the repeat was recorded, the repeat fails
and the caller sends it again. A different change fails with the path, the job
that holds it and the time of its rescue, and writes nothing. The caller sends
it again after the confirm or the rescue. Without this rule, the snapshot of the
second change would hold the file that the first one wrote, and the rescue of
the second would put that file back after the rescue of the first removed it.

## The rescue unit and its sudo rule

`osapi agent service install` writes the template
`/etc/systemd/system/osapi-rescue@.service`: a service of type `notify` whose
command is `osapi -f <config> agent rescue --wait --job %i`. A pending change
starts the instance `osapi-rescue@<job>.service` with
`systemctl start osapi-rescue@<job>.service`, and a confirm stops it with
`systemctl stop`. The template is owned by root, and the unit names the command
that root runs. The capability set of the agent, such as `CAP_DAC_OVERRIDE`, is
handled in https://github.com/osapi-io/osapi/issues/1907. For the rescue and the
check, an agent that is not root needs three sudo rules:

```sudoers
osapi ALL=(root) NOPASSWD: /usr/bin/systemctl start osapi-rescue@[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f].service
osapi ALL=(root) NOPASSWD: /usr/bin/systemctl stop osapi-rescue@[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f].service
osapi ALL=(root) NOPASSWD: /usr/bin/systemctl start osapi-netplan-check@[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f].service
```

The rules have no `*` or `?`. sudoers matches the arguments as one string, and
those characters match a space, so a rule with one would also allow
`systemctl stop` of another unit: an extra unit name after a short ID fits such
a rule. A bracket class does not match a space. The agent passes exactly this
form: the lowercase UUID of the job and `.service`, and a job ID of any other
form is refused. Two tests hold the rules. One builds the pattern in Go and
holds it to the unit that the store starts. The other reads the rule lines from
the page of agent hardening and runs them, with the attack strings, through a
matcher that has the semantics of sudo, where `*` and `?` match a space: the
rules refuse each attack string and accept a real job ID.

The template has `Restart=on-failure`, so a rescue that ends with an error runs
again, and the run finds the job and finishes it. A rescue is a series of steps
that each run again without harm: the rescue renames `<job>` to `<job>.rescue`,
copies the tried config, puts each file back, runs `netplan apply --state`, and
writes its outcome. `osapi agent rescue --wait`, `--all` and the boot unit find
a `<job>.rescue` directory and go on from the last step that finished, so a kill
at any step ends with the same result. A pending change in `<job>.confirm` or
`<job>.rescue` is held: another change of its path is refused, and the same
change follows it. The unit is `Type=notify` and sends `READY=1` only after it
loaded and checked the job. A unit that fails to start, for a wrong config path
or a job that is gone, fails `systemctl start`, so the change does not run and
the agent removes the snapshot. A confirm stops the unit with SIGTERM, and the
unit ends with exit code 0, so it does not end as `failed`.

The rescue runs as root and reads a snapshot that the agent owns, so it does not
trust the snapshot. It takes the command and the config directory from the
behavior, not from the snapshot. For each file it writes or removes a path only
when the path is clean, with no `..`, directly in the config directory of the
behavior (`/etc/netplan` for netplan), and a regular file or absent. It does not
follow a link: it looks at the config directory, at the path and at the old
content with `Lstat`, and refuses a link. A path in another directory, such as
`/etc/sudoers.d/x`, a behavior that has no rescue, and an old content that is a
link are errors of the rescue, which it records in the outcome and does not
write. It opens the pending root and the directory of the job with `O_DIRECTORY`
and `O_NOFOLLOW`, then opens each component below it with `openat` relative to
the descriptor before it and `O_NOFOLLOW`. Thus a link that the agent swaps in
between two steps does not send root elsewhere. Each directory has root or the
agent as its owner. It opens the last component with `O_NONBLOCK`, so a FIFO
that the agent plants does not make root wait for a writer. It checks with
`Fstat` on the open file that it is a regular file of at most 1 MiB, and clamps
the mode to 0600. It writes into `/etc/netplan` through a temporary file that it
makes in the same directory, and renames the file over the target. The copy of
the tried config also skips each entry that is not a regular file. A test plants
a link at each of these paths.

The check of a new config runs as root, too, because an agent that is not root
cannot read all of `/etc/netplan` and cannot make a directory under `/run`. The
unit `osapi-netplan-check@.service` (`Type=oneshot`, command
`osapi agent rescue --check --job %i`) reads the request that the agent wrote in
`<job>.check` through a no-follow open. It confines the path as the rescue does,
builds the tree under `/run/osapi-rescue-check`, copies `/etc/netplan`, puts the
new content on the copy, and runs `netplan generate --root-dir` on it. A link
among the config files fails the check, because a check that skips a link
validates another config than the one that netplan reads. When the command
fails, the unit writes its output, cut to 64 KiB, in
`/run/osapi-rescue-check/<job>.output`, a file in a directory of root. The agent
can read it and cannot write it, and it puts the output in the error of the job.
Root removes the output at a later check, after the agent removed its request.
`systemctl start` returns the exit status of the check.
`osapi agent service install` writes both templates.

The netplan behavior also runs `netplan generate` and `netplan apply` as root,
with no other argument. Its sudo lines name exactly those arguments and have no
wildcard: `/usr/sbin/netplan generate` and `/usr/sbin/netplan apply`.

A rule for `systemd-run` would let the agent run any program as root, because
sudoers cannot limit the command that follows its options. The netplan behavior
declares `systemctl` with `behavior.Sudo`, so the preflight check lists it, and
the hardening page of osapi names the three lines. A confirm stops a unit that
still waits. A rescue that runs from the unit does not stop it, because the unit
is the process that runs the rescue. An abort, which the agent does when the
apply fails, writes the file `abort` in the snapshot. The unit sees it and rolls
back at once, and the agent waits for the result of that rollback. A host that
has no template fails a netplan change at the start of the unit, before the
change.

## Audit and spans

No request makes the confirm, the rescue or the rollback report. Each one has
its audit entry and its span, as the constitution requires for a change that
does not go through the API:

| Change                            | Audit entry                                                                                                       | Span                                              |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| The controller sends the confirm  | `pending.confirm`, actor `system`, user `controller`, target the job, code 200 or 500                             | `pending.send_confirm`                            |
| An agent reports a rollback       | `pending.rollback`, actor `agent`, user the machine ID, target the job, summary the failure text of the job       | `pending.audit_rollback`                          |
| `osapi agent rescue` runs on host | `pending.rescue`, actor `local`, user the operating-system user, target the job or `all`, summary the jobs undone | `pending.rescue_command`                          |
| The agent reports its changes     | none: the entry of the rollback is the controller's                                                               | `pending.report`                                  |
| The store of the snapshot         | none: it is part of the changes above                                                                             | `pending.begin`, `.extend`, `.confirm`, `.rescue` |

An agent host keeps no audit log, so `osapi agent rescue` writes its entry only
where the controller keeps a log. The controller records the rollback that the
agent reports, and the design writes exactly one entry for each rollback. Each
controller watches the responses of the jobs bucket, which replays each stored
response when the controller starts. For each response with the code
`rolled_back`, the controller creates the key `audited.<job>.<host>` in the same
bucket. A create fails when the key exists, and only the controller whose create
succeeds writes the entry. Thus a replay at a restart, and a second controller,
write none. A rollback that came while no controller ran gets its entry at the
next start. An entry that cannot be written gives the key back, so the next
replay writes it. A span carries the attribute `osapi.job.id`, and never a
secret.

## See what is pending

`osapi client node pending list` gives each pending change of the targeted
hosts: the job, the behavior, the summary, the time of the rescue and the time
that is left. `osapi client node pending get --job <job>` also gives what the
rescue will do: each file it puts back and the command it runs. The data comes
from the snapshot on the host, not from the controller. The API, the SDK and the
dashboard give the same data. A confirmed or a rolled-back change leaves the
list. Its job keeps the final result.

## Timing

The rescue delay is 90 s by default. `agent.pending.rescue_after` changes it for
an agent. `--rescue-after` on an interface, route or DNS write changes it for
one change, from 15 s to 10 min: less leaves the controller no time to confirm,
and more outlives the 15 minutes of a job. The controller confirms within a few
seconds of the `pending` result, so 90 s leaves room for a slow reconnect. A lab
test showed the route and NATS back within 2 s of `netplan apply` on the
restored files.

## A file that waits is not drifted

During the wait, the file on the host holds the pending version, and the managed
version in the record is the old one. Thus `osapi client node file get` gives
the state `pending` for the file, not `drifted`.

## What this page does not cover

- A behavior other than netplan. Each one that uses the rescue path declares
  what it snapshots and the command that applies the restored state.
- The other sudo rules of an agent that is not root.
  [Least privilege](least-privilege.md) has them. This page has the three rules
  of the rescue and check units.
