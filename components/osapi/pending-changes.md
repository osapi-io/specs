# Pending changes and the rescue path

A change that can cut a host off from osapi does not become managed at once. It
is pending. A sysctl write with `allow_disruptive` is the one exception
([A network parameter of the kernel](#a-network-parameter-of-the-kernel)). The
host keeps a copy of what the change replaces. A systemd unit puts that copy
back if the controller does not confirm the change in time. netplan is the first
behavior that uses this. A firewall or a NATS credential change can use it too.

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
the change**. Until then the record keeps the managed version that was there,
and it shows the pending version next to it. A rollback does not change the
managed version. Thus nothing deploys the rolled-back change again. A person
sends a new change to try again.

## Who does what

| Step | Who        | What                                                                                                                                                                                                                                                                                                                                                                                             |
| ---- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1    | Agent      | Starts the unit `osapi-netplan-check@<job>`. The unit runs as root: it builds a tree under `/run/osapi/rescue-check`, copies `/etc/netplan` into it, puts the new content on it, and runs `netplan generate --root-dir` on the tree. If netplan refuses the content, the start fails with the reason.                                                                                            |
| 2    | Agent      | Writes the snapshot: the names of the files that the change touches.                                                                                                                                                                                                                                                                                                                             |
| 3    | Agent      | Starts the rescue unit `osapi-rescue@<job>`, an instance of the template `osapi-rescue@.service`. The unit runs `osapi agent rescue --wait --job <job>`. It tells systemd that it is ready after it loaded the job, so the start returns only for a rescue that waits. Before it is ready, root copies each `/etc/netplan/osapi-*.yaml` file to `/var/lib/osapi/privileged/rescue/<job>/before`. |
| 4    | Agent      | Acknowledges the job message, so NATS does not send it again.                                                                                                                                                                                                                                                                                                                                    |
| 5    | Agent      | Makes the change: writes the file, records it as pending, and runs `netplan apply`.                                                                                                                                                                                                                                                                                                              |
| 6    | Agent      | Writes the result of the job with the status `pending` and the time of the rescue. Then writes the marker `pending.<job>.<host>` in the jobs bucket. The CLI shows the result at once.                                                                                                                                                                                                           |
| 7a   | Controller | The `pending-confirm` reconciler of the leader sees the marker and reads the results. For a `pending` result, it sends a confirm job to the host.                                                                                                                                                                                                                                                |
| 7b   | Agent      | Runs the confirm job: stops the unit, keeps the snapshot as a confirm that is not finished, makes the record managed, writes the final result, `ok`, and then removes the snapshot. The chain of the final result keeps the calls of the change and ends with `pending confirm (changed)` (osapi#1964).                                                                                          |
| 8    | systemd    | No confirm before the rescue time: the unit rolls the change back. It copies the tried config, puts each file back, and runs `netplan apply --state` with the copy.                                                                                                                                                                                                                              |
| 9    | Agent      | After the rescue, it reconnects and writes the final result, `failed`, with the error code `rolled_back`: `rolled back: the controller did not hear from <host> within <delay>`. Its chain ends with `pending rollback (failed)` (osapi#1964).                                                                                                                                                   |

The status of a job is the event of the highest rank, so the final result
outranks `pending`. The timeline shows both events, in order.
[Job system](job-system.md#what-a-caller-gets-back) has the ranks.

The controller decides. The host only carries out the decision. The `pending`
result in step 6 shows that the agent can write to NATS after the change. The
confirm job in step 7 shows that the controller can reach the agent. A change
that breaks either direction is rolled back.

There is no remote command to confirm or to roll back by hand. When NATS is
down, nobody can reach the agent. A person who has root on the host can run
`osapi agent rescue --job <job>` or `osapi agent rescue --all`. Each command
rolls the change back at once. Otherwise the person waits for the rescue unit.

## The snapshot

The snapshot is in `/var/lib/osapi/agent/pending/<job>/`:

- `change.json`, with these fields:
  - the job
  - the host
  - the behavior and the requester
  - a summary of the change
  - the time it started
  - the time of the rescue
  - the name of each file that the change touches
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

The snapshot has no old content, because the agent writes it. Root keeps the old
content. When the rescue unit starts, before it tells systemd that it is ready,
it copies each `/etc/netplan/osapi-*.yaml` file to
`/var/lib/osapi/privileged/rescue/<job>/before`. Root owns that directory with
mode 0700.

The rescue puts each file back from that copy, with mode 0600, or removes a file
that the copy does not have. It accepts only the names that match
`osapi-*.yaml`, the files that the `netconfig` behavior declares. It refuses a
link and a file that is not a regular file.

The directory of a job has four names, and the name shows the stage. `<job>` is
a pending change. `<job>.confirm` is a confirm that is not finished.
`<job>.rescue` is a rescue that started and did not finish: the rescue renames
`<job>` to it before it changes a file. `<job>.rolled-back` is a rescue that the
agent did not report yet.

A file, `<job>.reported`, is the marker that the agent wrote for a rescue that
it reported. A directory `<job>.check` holds the request of a check of a new
config. Only a lowercase UUID is a job ID. The ID is a directory name and the
instance of a unit that root starts. Thus it has no `.`, `/` or `@`.

## A confirm that does not finish

A confirm does not remove the snapshot first. The agent renames `<job>` to
`<job>.confirm`, stops the unit, settles the records, writes the final result,
and only then removes `<job>.confirm`. A step that fails leaves it. A confirm
job that comes again finds `<job>.confirm` and finishes from it: it settles the
records again and writes the result.

The agent also finishes each `<job>.confirm` at its start and at each pass of
its reporter. Thus an agent that restarted between the steps finishes without a
second confirm. `osapi agent rescue --all` at boot leaves a `<job>.confirm`: the
change is confirmed, and it is not rolled back.

A confirm job whose change is already finished answers with success and writes
nothing. The same holds for a change that the rescue rolled back. When the agent
loses NATS, the confirm that the controller sent reaches it after the rescue.
The job that made the change has the failure, `rolled_back`, so the confirm has
nothing to add and does not fail. Thus the latest failed job is the job of the
change, and not a confirm.

## A rescue that the agent cannot remove

The rescue runs as root, and the agent can run as the `osapi` user. Root writes
nothing in a path that the agent owns, because the agent could plant a link
there. The rescue writes its outcome, `rolled-back.json`, and its copy of the
tried config in `/var/lib/osapi/privileged/rescue/<job>`, a directory of root
(mode 0755, files 0644). Root owns each directory above it:
`/var/lib/osapi/privileged` with mode 0711, and `/var/lib/osapi` with mode 0755.
Before it writes, the rescue refuses a path that has a directory with one of
these properties:

- the directory is a link
- root does not own the directory
- a group or other users can write the directory

Thus the agent cannot rename a directory on the path. Root writes each file with
`atomicfile`: it opens a temporary file with `O_CREATE|O_WRONLY|O_TRUNC` and
renames it over the name. Thus the directory, which only root can write, is what
protects the files: the agent cannot plant a link in it. The agent can read it
and cannot write it.

The agent reads the outcome and writes the final result one time. After the
agent writes the result, it makes the file `<job>.reported` in
`/var/lib/osapi/agent/pending`, which it owns. A pass of the reporter that finds
the marker does not write a second result.

Root removes the directories of a job that the agent reported when a rescue
finishes, and only then. The cleanup runs at the end of the rescue of a change.
Thus the boot unit removes them only when a change was pending at boot. A host
that boots with no pending change keeps them until the next rescue.

The rescue reads only this directory and the host. It does not need NATS or a
running agent.

## An interface that a change adds

osapi never runs `ip link`. A plain `netplan apply` does not delete a virtual
interface that the config no longer defines. A lab test showed it. After a
rescue removed a file with a dummy interface, the route through the interface
went away and NATS came back. The interface stayed.

Thus the rescue first copies the config that the change tried, `/etc/netplan`,
to `state/etc/netplan` in its own directory. Then it puts the files back and
runs `netplan apply --state <rescue directory>/state`. netplan reads the tried
config from that directory. It deletes each virtual interface that it defines
and the restored config does not. The revert of `netplan try` does the same. On
ubuntu-1, with netplan 1.1.2, the dummy interface went away and NATS answered
within 2 s.

## A reboot during the trial

The unit of a job does not survive a reboot: the template has no `[Install]`
section, so nothing starts an instance at boot. `osapi install` installs one
more unit, `osapi-rescue-boot.service`. At boot it runs
`osapi agent rescue --all`. This command rolls back each change that has a
snapshot. It also finishes each rescue that a reboot or a kill stopped half way.
After a reboot the controller can no longer confirm a change from before it, so
each one is rolled back.

## A path that has a pending change

While a job's change is pending on a path, the `netconfig` behavior does not
change the path for another job. The same change again, with the same content or
the same removal, follows the first change: nothing runs and no record changes.
The job writes the status `pending` with `changed: false` and the rescue time of
the first job. The `followers` directory of the snapshot of the first job has
the job ID of the repeat, with its result.

When the controller confirms the first change, the agent writes the final result
of the repeat as `completed` with `changed: false`. When the rescue rolls the
first change back, the agent fails the repeat with the error code `rolled_back`.
It does this in the same pass that fails the first job. The agent writes the
pending result of the repeat and records it in the snapshot under one lock. The
confirm and the report of a rollback hold the same lock. Thus a confirm or a
rollback sees a repeat only after its pending result is written, and a pending
result never replaces a final one.

If the first change ended and was reported before the repeat was recorded, the
repeat fails and the caller sends it again. A different change fails with the
path, the job that holds it and the time of its rescue, and writes nothing. The
caller sends it again after the confirm or the rescue. Without this rule, the
snapshot of the second change would hold the file that the first one wrote. Then
the rescue of the second would put that file back after the rescue of the first
removed it.

## The rescue unit and its broker calls

`osapi install` writes the template `/etc/systemd/system/osapi-rescue@.service`:
a service of type `notify` whose command is
`osapi -f <config> agent rescue --wait --job %i`. A pending change starts the
instance `osapi-rescue@<job>.service` with
`systemctl start osapi-rescue@<job>.service`, and a confirm stops it with
`systemctl stop`. The template is owned by root, and the unit names the command
that root runs. The agent is not root ([Least privilege](least-privilege.md)),
so the `netconfig` behavior declares the three `systemctl` lines as calls, and
the root broker runs them:

- `systemctl start osapi-rescue@<job>.service`, named `rescue-start`
- `systemctl stop osapi-rescue@<job>.service`, named `rescue-stop`
- `systemctl start osapi-netplan-check@<job>.service`, named `check`

dns, route and interface name the three calls with `UsesCalls`, so the broker
runs them for each of the three. The agent stores the behavior that made the
change with it. A confirm is a job of the agent, not a method of a behavior. It
names that behavior to the broker when it stops the unit.

The shape of `<job>` is the lowercase UUID of the job. It is made of bracket
classes with fixed lengths: 8, 4, 4, 4 and 12 characters of `[0-9a-f]`. A
literal `-` is between them. The literal `.service` follows.

A class never holds a space, so no extra unit name fits the shape. The broker
matches each argument by itself, and never joins them with a space. The agent
passes exactly this form, and a job ID of any other form is refused. The probes
of the matcher in `behavior validate` try each call with an extra argument, an
option and each literal changed. Each probe must be refused.

The template has `Restart=on-failure`, so a rescue that ends with an error runs
again, and the run finds the job and finishes it. A rescue is a series of steps
that each run again without harm. The rescue renames `<job>` to `<job>.rescue`,
copies the tried config, puts each file back, runs `netplan apply --state`, and
writes its outcome. `osapi agent rescue --wait`, `--all` and the boot unit find
a `<job>.rescue` directory and go on from the last step that finished. Thus a
kill at any step ends with the same result.

A pending change in `<job>.confirm` or `<job>.rescue` is held: another change of
its path is refused, and the same change follows it. The unit is `Type=notify`
and sends `READY=1` only after it loaded and checked the job. A unit that fails
to start, for a wrong config path or a job that is gone, fails
`systemctl start`. Thus the change does not run, and the agent removes the
snapshot. A confirm stops the unit with SIGTERM, and the unit ends with exit
code 0, so it does not end as `failed`.

The rescue runs as root and reads a snapshot that the agent owns, so it does not
trust the snapshot. It takes the command and the config directory from the
behavior, not from the snapshot. For each file it writes or removes a path only
when the path is clean:

- it has no `..`
- it is directly in the config directory of the behavior (`/etc/netplan` for
  netplan)
- it is a regular file or absent

It does not follow a link. It looks at the config directory, at the path and at
the old content with `Lstat`, and refuses a link. Each of these is an error of
the rescue:

- a path in another directory, such as `/etc/sudoers.d/x`
- a behavior that has no rescue
- an old content that is a link

The rescue records the error in the outcome and does not write.

It opens the pending root and the directory of the job with `O_DIRECTORY` and
`O_NOFOLLOW`. Then it opens each component below it with `openat` relative to
the descriptor before it and `O_NOFOLLOW`. Thus a link that the agent swaps in
between two steps does not send root elsewhere. Each directory has root or the
agent as its owner.

It opens the last component with `O_NONBLOCK`, so a FIFO that the agent plants
does not make root wait for a writer. It checks with `Fstat` on the open file
that it is a regular file of at most 1 MiB, and clamps the mode to 0600. It
writes into `/etc/netplan` through a temporary file that it makes in the same
directory, and renames the file over the target. The copy of the tried config
also skips each entry that is not a regular file. A test plants a link at each
of these paths.

The check of a new config runs as root, too, because an agent that is not root
cannot read all of `/etc/netplan`. Such an agent also cannot make a directory
under `/run`. The unit `osapi-netplan-check@.service` (`Type=oneshot`, command
`osapi agent rescue --check --job %i`) reads the request that the agent wrote in
`<job>.check` through a no-follow open. It does these steps:

- It confines the path as the rescue does.
- It builds the tree under `/run/osapi/rescue-check`.
- It copies `/etc/netplan`.
- It puts the new content on the copy.
- It runs `netplan generate --root-dir` on the tree.

A link among the config files fails the check, because a check that skips a link
validates another config than the one that netplan reads. When the command
fails, the unit writes its output, cut to 64 KiB, in
`/run/osapi/rescue-check/<job>.output`, a file in a directory of root. The agent
can read it and cannot write it, and it puts the output in the error of the job.
Root removes the output at a later check, after the agent removed its request.
`systemctl start` returns the exit status of the check. `osapi install` writes
both templates.

On the Debian family, `netconfig` also runs `netplan generate` and
`netplan apply` as root, with no other argument. Its declared calls name exactly
those arguments.

The agent never asks for a unit with a command of its own. Only the broker
starts one, with the program and the properties of the declaration. The
hardening page of osapi and `osapi dsl behavior privileges get --name netplan`
print the three calls. A confirm stops a unit that still waits. A rescue that
runs from the unit does not stop it, because the unit is the process that runs
the rescue. An abort, which the agent does when the apply fails, writes the file
`abort` in the snapshot. The unit sees it and rolls back at once, and the agent
waits for the result of that rollback. A host that has no template fails a
netplan change at the start of the unit, before the change.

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
where the controller keeps a log. The `pending-confirm` reconciler of the leader
sends the confirm and records the rollback that the agent reports. Its spans
`pending.send_confirm` and `pending.audit_rollback` are children of
`reconciler.reconcile`. A span carries the attribute `osapi.job.id`, and never a
secret.

The agent writes the marker `pending.<job>.<host>` in the jobs bucket after each
`pending` result, also when it writes the result again after NATS comes back. A
marker that does not write fails the result, so the agent writes the two again.
The request path writes nothing and does not confirm the change. The reconciler
watches only the markers.

A reconcile reads the results of the change, and acts only on a result that
verifies against the admitted key of its machine. A read that fails is an error,
and the reconcile runs again after a backoff. Thus an outage does not look like
a missing result.

The reconcile of a marker does one of three things:

- A final result: the leader deletes the marker. For the code `rolled_back`, it
  first creates the key `audited.<job>.<host>` in the jobs bucket and writes
  `pending.rollback`. A create fails when the key exists, because two holders of
  the lease can overlap. Only the holder whose create succeeds writes the entry.
  An entry that cannot be written keeps the marker, so the next reconcile writes
  it.
- A `pending` result: the leader sends the confirm, with its `pending.confirm`
  entry of 200 or 500. The marker records the result that it tried, so a new
  leader does not send it again. The marker stays, because the agent answers a
  confirm that comes after its rescue with success and reports the rollback a
  few seconds later.
- No result yet: the marker is read again after 15 seconds.

A host that the change cut off has one entry of 500, not one for each retry. A
`pending` result that the agent writes again gets a confirm of its own. A
confirm to a cut-off host waits up to the job timeout, 30 seconds by default.
Thus the reconciler runs 32 workers, and one such host does not hold the confirm
of the other hosts toward their rescue. A rollback with no marker gets no entry.

## See what is pending

`osapi client node pending list` gives each pending change of the targeted
hosts. For each change it gives the job, the behavior, the summary, the time of
the rescue and the time that is left.
`osapi client node pending get --job <job>` also gives what the rescue will do:
each file it puts back and the command it runs.

The data comes from the snapshot on the host, not from the controller. The API,
the SDK and the dashboard give the same data. A confirmed or a rolled-back
change leaves the list. Its job keeps the final result.

The agent counts its pending changes in each heartbeat, as `pending list` reads
them. `agent list` and `agent get` answer the count as `pending_changes`, and
the CLI prints it in the column `PENDING`. An agent that cannot read its changes
sends no count, not 0, and the CLI prints `unknown`. Thus the count of each host
needs no job to each agent. The UI shows the count as a badge, and reads the
list of a host only when a person opens the badge
([Agents](ui.md#agents-and-the-page-of-an-agent)).

## Timing

The rescue delay is 90 s by default. `agent.pending.rescue_after` changes it for
an agent. `--rescue-after` on an interface, route or DNS write changes it for
one change. The value is from 15 s to 10 min. Less than 15 s leaves the
controller no time to confirm. More than 10 min outlives the 15 minutes of a
job.

The controller confirms within a few seconds of the `pending` result, so 90 s
leaves room for a slow reconnect. A lab test showed the route and NATS back
within 2 s of `netplan apply` on the restored files.

## A file that waits is not drifted

During the wait, the file on the host holds the pending version, and the managed
version in the record is the old one. Thus `osapi client node file get` gives
the state `pending` for the file, not `drifted`.

## A network parameter of the kernel

A sysctl write of a key under `net.` can also cut a host off from osapi. For
example, `net.ipv6.conf.all.forwarding = 1` makes the kernel ignore router
advertisements. Then the IPv6 default route that the host learned from them
expires. sysctl does not make such a write pending.

`create` and `update` set a key that can cut the host off only when the request
has `allow_disruptive`, which is `--allow-disruptive` in the CLI. An admin can
set each key through osapi, as with other tools of configuration management. The
flag shows that the admin knows the risk. The table gives the keys under
`net.ipv4.conf.<interface>.` and `net.ipv6.conf.<interface>.`. The interface can
also be `all` or `default`. `net.ipv4.ip_default_ttl` is the one key outside
those paths. It sets the hop limit of IPv4 packets, as `hop_limit` does for
IPv6. A value of `1` stops each packet at the first router.

| The key changes                | Keys                                                                              |
| ------------------------------ | --------------------------------------------------------------------------------- |
| the addresses of the interface | `disable_ipv6`, `autoconf`, `addr_gen_mode`                                       |
| its routes                     | each `accept_ra*` key, `forwarding`, the redirect keys such as `accept_redirects` |
| the hop limit of its packets   | `hop_limit`                                                                       |
| how other hosts reach it       | `rp_filter`, each `arp_*` key                                                     |

`create` and `update` allow each other key under `net.` with no flag, such as
the tuning keys under `net.core.` and `net.ipv4.tcp_`. A tuning key changes no
address and no route of the host. The rule `sysctl_network` on the `key` field
makes the check. It lets a key of the table through when the request has
`allow_disruptive`. Without the flag, the API refuses the request with a 400 and
queues no job. The message of the rule tells the user why, and what to do:

```text
is a network parameter that can cut the host off from osapi: set allow_disruptive (--allow-disruptive) to write it
```

The list `network` in `internal/behaviors/sysctl/behavior.go` of osapi is the
list of record. The docs page of sysctl names the same keys, and shows the
refusal and the flag. A refused write changes nothing. Its request has an audit
entry with the code 400 and no job, and the span of the request is its only
span. A reboot has nothing to undo. A write with the flag has its job and its
spans, as each write has. The `request_summary` of its audit entry has
`allow_disruptive: true`. Thus the audit log shows who set a key that can cut
the host off.

`delete` needs no flag for such a key. It sets no new value: its `apply` step
puts back the value that the host had before osapi set the key. The privileged
steps do not make the check, because it keeps osapi in contact with the host and
does not limit root.

The rescue path does not fit sysctl. It puts the files back and loads them
again. But a removal of the conf file of a new key does not set the value of the
kernel back ([sysctl](built-in-behaviors.md#sysctl)). A pending write needs a
rescue step that sets the value of the `# Before:` line. It also needs the hold
of a pending path and the rescue calls, which netconfig has and sysctl does not.
An automatic undo of such a write, as netplan has, is a later step, after the
scope freeze.

Until then, osapi does not put the old value back when the host stops answering.
To set such a key with a timed undo, use root and a different way into the host,
such as a console. Keep the old value, and start a timer that puts it back:

```sh
key=net.ipv6.conf.all.forwarding
old=$(sysctl -n "$key")
systemd-run --on-active=5m --unit=undo-sysctl sysctl -w "$key=$old"
sysctl -w "$key=1"
```

When osapi still reaches the host, stop the timer. Then keep the value in a file
of your own. osapi reads the key and does not manage it. Until the file exists,
a reboot also puts the old value back.

```sh
systemctl stop undo-sysctl.timer
echo "$key = 1" > /etc/sysctl.d/90-local.conf
```

## What this page does not cover

- A behavior other than netplan. Each one that uses the rescue path declares
  what it snapshots and the command that applies the restored state.
  [The network config of a host](network-config.md) has the design of the rescue
  with NetworkManager.
- The other declared calls of an agent that is not root.
  [Least privilege](least-privilege.md) has them. This page has the three calls
  of the rescue and check units.
