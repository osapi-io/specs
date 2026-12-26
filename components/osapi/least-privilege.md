# Least privilege

A design, partly built. The agent runs as an `osapi` user that can do only what
its enabled behaviors allow. The work in osapi-io/osapi#1943 builds the declared
calls and privileged steps, the rule for them, the root broker that runs them,
and the checks. The work in osapi-io/osapi#1945 builds a user for the NATS
server and the controller. The sections without a mark describe those builds. A
part that is not built yet is marked **Build now**, or **Later** when it waits
for other work ([Order of work](#order-of-work)).

**The agent never runs as root, and never gets root.** It has no sudo rule, no
capability and no set-user-ID program. It asks a root broker to run one declared
call or one privileged step of a behavior that the admin enabled on the host.
The broker takes the declaration from its own binary, never from the request.
Each part moves into the subject page it belongs to when it is built, and this
page goes when the last part is built.

## Who the design protects against

Two attackers, and the design makes a different promise to each.

**A job sender** holds an API token or NATS credentials. The sender can only
queue jobs. The agent validates each job before it acts, so the sender can do
what the enabled behaviors allow and nothing more.

The sender can get more on a host where the admin enabled `command`. Command
exec then runs what the job says, as root, through a privileged step that is
`RootEquivalent()`. Docker exec runs `docker exec` as root in the same way. No
host enables `command` by default, as
[Command exec and docker exec](#command-exec-and-docker-exec) tells.

**A taken-over agent** is code that runs as the `osapi` user, for example
through a bug in the agent. It skips the agent's validation and sends its own
requests to the broker. A request is safe only when it is still safe without the
agent's checks.

The second attacker is why the broker checks each request again, and why a
narrow shape is not enough on its own. A shape can name one program and one
directory, and still let the `osapi` user choose what root does. The user writes
a file into that directory, and root applies it. Every declaration on this page
is checked against that attacker. A behavior whose work is root whatever we do,
such as package install or user management, says so.

## Order of preference

For each operation that needs privilege, use the first that works:

1. **The agent's own files, or a read as `osapi`.** No request to the broker.
2. **A declared call.** One program, and the exact shape of its arguments.
3. **A privileged step.** A function of osapi that checks its input as root.
4. **`RootEquivalent()`.** The call or step is root whatever the checks, and the
   docs page of the behavior says so.

osapi uses no sudo rule, no D-Bus request of the agent and no polkit rule. A
sudo rule is text that a different file on the host can widen, and its globs
match a space. Not each minimal install has polkit, and most of its actions give
a rule no way to check the input. [D-Bus and polkit](dbus-and-polkit.md) has the
findings for each operation. The broker is one path, on each host, with one
matcher in Go that the tests also run.

## The root broker

Nothing gets root outside the broker. The broker is
`osapi agent privileged serve`, the same binary as the agent. systemd starts one
instance of it for each connection on a socket. The agent connects, sends one
request, and reads one response.

```ini
# /etc/systemd/system/osapi-privileged.socket
[Socket]
ListenStream=/run/osapi/privileged.sock
SocketUser=root
SocketGroup=osapi
SocketMode=0660
Accept=yes
MaxConnections=64
TriggerLimitIntervalSec=1s
TriggerLimitBurst=200

# /etc/systemd/system/osapi-privileged@.service
[Service]
ExecStart=/usr/local/bin/osapi agent privileged serve
StandardInput=socket
StandardOutput=socket
StandardError=journal
```

The connection is the standard input and the standard output of the broker. Its
standard error goes to the journal, so a log line of the broker never goes into
a response.

systemd starts at most 64 brokers at a time. It refuses a connection past that,
and the call of the agent fails with the error of the connection. The job of
that call fails, and the agent does not try again. Also, systemd stops a socket
that triggers more than its burst in its interval. The burst is high, 200 in one
second, so a burst of calls from many jobs does not stop the socket.

The broker trusts nothing that the `osapi` user can change:

- It reads `SO_PEERCRED` from the socket, and refuses a peer whose UID is not
  the UID of the `osapi` user. The mode of the socket lets only the group
  `osapi` connect, and the check of the UID refuses each other member.
- It reads no config file and no `OSAPI_*` variable. It is in `skipConfigCmds`.
- It reads one request in at most 5 seconds: one line of at most 80 KiB, with
  the newline. That is the 64 KiB of the input of a step, and 16 KiB for the
  rest of the request. It decodes the line as one JSON value with
  `DisallowUnknownFields`, and refuses a second value. A peer that sends less,
  or sends nothing, gets a refusal when the 5 seconds end.
- It looks up the behaviors and the declaration in the registry compiled into
  its own binary. The request names the requester, which is the behavior whose
  method runs. It also names the owner, which is the behavior that declares the
  call or the step. It holds the call or the step, and the arguments or the
  input. It never holds a program, a path or a sandbox setting.
- It refuses a requester that the enabled list does not name itself.
  [Enabled behaviors](#enabled-behaviors) has the list.
- It finds the call or the step only among what the requester grants. These are
  its own calls and steps, and those that it gets from the behaviors that it
  requires. It refuses each other call and step.
- It matches the argument vector of a call against the declared shape, argument
  by argument and segment by segment. It never joins the arguments with a space
  and never expands a glob. For a step, it decodes the input into the typed
  input of the step, and checks the patterns and the refusals of the step again.
- It runs the call or the step in a transient unit of its own. The sandbox of
  that unit has only what the call or the step declares.
  [The sandbox of a call](#the-sandbox-of-a-call) has the properties.
- It writes one entry for each request to the journal, as root, with the
  identifier `osapi-privileged`.
  [The record of the broker](#the-record-of-the-broker) has its fields.

The request carries the hash of the declarations of the agent's binary. The
broker starts from the binary on disk at each connection. Thus after an upgrade
it can have newer declarations than an agent that did not restart. The broker
refuses a request with a different hash, and the error tells the admin to
restart the agent.

The response holds the standard output, the standard error and the exit status
of a call, or the JSON output of a step. The broker keeps at most 1 MiB of the
standard output and the standard error together, and drops the rest. It then
sets `truncated` in the response, and the agent adds a line to the standard
error that says the broker dropped output. A step whose output the broker cut
fails, because its JSON is not complete.

Each call and each step has a runtime: `.MaxRuntime(d)` in its declaration, or 5
minutes. These declare 30 minutes, because a slow mirror or a large image can
take longer:

- the install and remove calls of packages
- the refresh calls of updatepackages
- the `pull` step of image
- the `create` step of docker, which pulls an image that the host does not have

The transient unit gets `RuntimeMaxSec=` of that runtime, so systemd stops it.
The broker waits the runtime and 10 seconds more. Then it stops the unit, as
[The unit over D-Bus](#the-unit-over-d-bus) tells, and gives the agent an error
that says why. The runtime is in the hash of the declarations.

The broker watches the connection while the call or the step runs. When the
agent closes the connection, for example because its job was cancelled, the
broker stops the transient unit at once. Thus a call does not run on after
nobody waits for it.

The unit of the broker has its own sandbox: `ProtectSystem=strict`,
`ProtectHome=yes`, `PrivateTmp=yes`, `PrivateDevices=yes`,
`NoNewPrivileges=yes`, `RestrictAddressFamilies=AF_UNIX`, `UMask=0077` and an
empty `CapabilityBoundingSet=`. The broker writes no file.

Each write happens in the transient unit. For a transient unit, systemd accepts
a request from the UID of root, not from a capability. It starts the unit with
its own bounding set. Thus the broker needs no capability. The lab confirms that
systemd starts the transient units from a broker with the empty set.

That sandbox is hygiene, not containment. The broker is root, and it can ask
systemd for a transient unit with each setting. A root process that can do that
can do what root can do. Thus the sandbox does not stop a broker that runs code
of an attacker. The protection is in the checks before the broker asks systemd:

- the check of the peer
- the declarations compiled into the binary
- the exact match of each argument and each input
- the enabled list

### The record of the broker

The broker writes one journal entry for each request, except a ping. The entry
joins a root action on the host to the job and the person that asked for it.
These fields come from what the broker knows itself:

| Field               | Value                                                                      |
| ------------------- | -------------------------------------------------------------------------- |
| `OSAPI_BEHAVIOR`    | the requester                                                              |
| `OSAPI_RUN`         | the program and its arguments, or the owner and the name of the step       |
| `OSAPI_INPUT`       | the decoded input of a step, or the length of the standard input of a call |
| `OSAPI_RESULT`      | `ok`, the exit status or the error                                         |
| `OSAPI_PEER_UID`    | the user ID of the peer, from `SO_PEERCRED`                                |
| `OSAPI_UNIT`        | the name of the transient unit, when the request ran one                   |
| `OSAPI_DURATION_MS` | the time from the read of the request to the response                      |

These fields come from the request. The agent states them, and the broker cannot
check them:

| Field                | Value                                                                                                                          |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `OSAPI_JOB_ID`       | the ID of the job whose method sent the request                                                                                |
| `OSAPI_REQUESTED_BY` | the subject of the token of the API request that made the job, such as `ops@example.com`, or empty for a job of the controller |
| `OSAPI_TRACE_ID`     | the trace ID of the `traceparent` of the request                                                                               |

The request carries `job_id`, `requested_by` and `traceparent`. The broker
refuses a request with a bad value in one of them. A `job_id` must be a UUID. A
`requested_by` has at most 256 bytes and no control character. A `traceparent`
must be W3C Trace Context. Each of the three can be empty: a ping or a step
outside a job has none. The controller puts `requested_by` in the job, from the
token of the request. The agent copies it from the job to each request to the
broker. The journal adds the time. A field marked `.Secret()` shows its name and
its length, never its value. The agent does not write the entry, so a taken-over
agent cannot remove it. A taken-over agent can state a false job, a false user
or a false trace. The peer user ID, the unit and the run are always true.

The audit log of the controller has the user, the job ID and the trace ID of
each request ([Audit](audit.md)). Thus one query joins the three records of a
change. These are the audit entry, the job with its chain, and the journal entry
on the host:

```sh
journalctl SYSLOG_IDENTIFIER=osapi-privileged OSAPI_JOB_ID=<job-id>
journalctl SYSLOG_IDENTIFIER=osapi-privileged OSAPI_TRACE_ID=<trace-id>
```

### The spans of the broker

The client of the broker in the agent opens a span for each request:
`privileged.ping`, `privileged.call` or `privileged.step`. The span has the
requester, the owner, the step or the index of the call, the program and the
exit code. It has no argument and no input. The client sends the context of the
span to the broker as `traceparent`.

The broker reads no config, so it has no exporter, and it sends no span. It
gives its times in the response instead. `received` is when it read the request.
`run_start` and `run_end` are the run of the transient unit, and `unit` is its
name. After the response, the client makes two spans from these times.
`respspan` does the same for the controller ([Observability](observability.md)):

- `privileged.serve`, a child of the client span, from `received` to the
  response. It has the unit and the peer user ID.
- `privileged.unit`, a child of `privileged.serve`, from `run_start` to
  `run_end`. It has the unit. A request that the broker refused has no unit and
  no `privileged.unit` span.

The agent and the broker run on the same host, so the times of the two use the
same clock.

### Who can reach the broker

Only the agent's user reaches the broker. Two checks hold it:

- The socket is owned by `root`, with the group `osapi` and mode 0660. Only root
  and the members of `osapi` can connect.
- The broker reads the UID of the peer from the kernel, with `SO_PEERCRED`. It
  refuses each UID that is not the UID of the agent's user.

The broker uses no token. The kernel gives the UID of the peer with each
connection, and the peer cannot change it. A token is a secret that the agent
keeps in a file, and each process that can read the file can send the token.
Each such process runs as the agent's user already, so a token adds no check to
the UID. It adds a file to protect and a secret to rotate.

A process that runs as the agent's user gets what the agent gets. It gets the
calls and the steps of the behaviors that the admin enabled, with their declared
shapes. The enabled list, the compiled-in declarations and the exact matching
limit that, not the identity of the process.

### The sandbox of a call

Each call and each step runs in a transient unit that the broker starts over the
D-Bus API of systemd, as root. [The unit over D-Bus](#the-unit-over-d-bus) tells
how. The name of the unit is `osapi-privileged-<behavior>-<pid>-<n>.service`:
the behavior, the process ID of the broker, and a count in that broker. Thus
`systemctl` and the journal show which behavior a unit runs, and two units never
have the same name. The name has no job ID, because the request does not carry
one.

The unit reads its standard input from a file, and writes its standard output
and error to files. These files are in the runtime directory of the broker,
`/run/osapi/privileged/<instance>`, with mode 0700. The broker unit sets
`RuntimeDirectory=osapi/privileged/%i`. The broker writes the input file and
makes the two output files empty. systemd opens each file itself, with `file:`.

The broker reads the output, at most 1 MiB, and removes the files. The broker
does not pass its own streams as descriptors. On openSUSE, systemd 257 closes
the connection when a service passes it a pipe.

On Fedora, SELinux keeps systemd from using a descriptor of the broker. On those
hosts, a descriptor of the broker makes the start of each call and each step
fail with "Connection reset by peer". The input is a file, not
`StandardInputData=`. The reason is that each user of the host can read the
properties of a unit, and the input can hold a secret.

The broker needs systemd 239 or later, the systemd of RHEL 8. Thus each property
of the unit has a form that 239 takes. Version 248 of systemd added `truncate:`.
Thus the broker empties the output files, and `file:` writes from the start of
each file. systemd added `ProtectClock=` in version 245. In its place, the unit
of a call or a step has no `CAP_SYS_TIME` and no `CAP_WAKE_ALARM`. A filter
fails each system call that sets a clock, with `EPERM`.

`/run` is memory. While the unit runs, the broker checks the size of its two
output files every 100 ms. When they hold more than 1 MiB together, it stops the
unit, and the output is truncated, as a step reports it.

When the stop fails, the broker kills each process of the unit with SIGKILL. A
unit that systemd does not have ended already, and the stop and the kill take it
as stopped. Thus a tick just after the end of a unit does not fail a good run.
The unit has no `LimitFSIZE=`, because that limit applies to each file that the
program writes, such as a package that apt downloads.

#### The unit over D-Bus

The broker connects to the private socket of systemd, `/run/systemd/private`, as
`systemctl` does for root. It does not use the system bus. The broker is root,
so systemd does not ask polkit. The code is in `internal/privileged/systemd.go`,
on `github.com/godbus/dbus/v5`.

| Step    | Method or property of systemd                                                                                                                   |
| ------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| start   | `StartTransientUnit`, mode `fail`, with `RemainAfterExit=yes`                                                                                   |
| wait    | one `GetAll` of the unit every 100 ms, until it has no `Job`, and its `ActiveState` is inactive, failed, or active with the `SubState` `exited` |
| exit    | one `GetAll` of the service: `ExecMainCode`, `ExecMainStatus` and `Result`                                                                      |
| release | `ResetFailedUnit`, then `StopUnit`, then systemd removes the unit                                                                               |
| stop    | `StopUnit`, mode `replace`, then a wait until the unit ended, for at most the grace of the stop, then the release                               |
| kill    | `KillUnit`, all processes, signal 9, then the stop, which waits for the end and releases the unit                                               |
| no unit | the D-Bus error `org.freedesktop.systemd1.NoSuchUnit`. The stop and the kill take it as done. The wait ends the run with exit 255 and no error  |

`RemainAfterExit=yes` keeps the unit after its process ended. Thus systemd
cannot remove a short unit before the broker reads its exit.
`systemd-run --wait` holds a reference with `AddRef` for this, on the system
bus. systemd refuses `AddRef` on the private socket. The exit is
`ExecMainStatus` when the process exited. Else it is 255, as `systemd-run`
gives, and the standard error names the `Result`, such as `signal`.

The wait reads the state of the unit in one `GetAll`. With two reads, a start
job can end between them, and then a unit that runs looks inactive with no job.

Each call to systemd takes the context of its caller, and ends after 10 seconds
at most, the grace of the stop. Thus a systemd that does not answer does not
hold a call of the agent. When the broker cannot read the state of a unit, the
run fails and the broker releases the unit. Without the release, the unit stays
until the host restarts.

The broker does not start a unit when the agent cancelled the call already. A
cancel does not stop the start call, so the stop after the cancel finds the
unit. A start call can fail when systemd does not answer in 10 seconds, and
systemd can start the unit after that. Thus the broker releases the unit when
the start fails. The release goes over the same connection after the start, so
systemd removes the unit. Thus a cancel or a slow systemd does not leave a unit
that runs until its `RuntimeMaxSec=` (osapi-io/osapi#1971).

The broker still builds each unit as a command line of `systemd-run`, with
`--unit=`, `--service-type=exec`, a `--property=` for each setting, and the
command. `UnitProperties` converts each setting to its D-Bus type, as
`systemd-run` does, and refuses a setting that it does not know. It writes each
`$` of the argv as `$$`, because systemd expands `$` in the argv of `ExecStart`.
Thus the process gets the argv that the broker approved. A test converts the
unit of each call and each step of each registered behavior. The integration
suite starts each of these units on a real systemd, as root. Thus a new setting
fails in the tests, not on a host.

The unit gets these properties:

| Property                                                  | Value                                                                                                                                                                                 |
| --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `RuntimeMaxSec=`                                          | the runtime of the call or the step: `.MaxRuntime(d)`, or 5 minutes                                                                                                                   |
| `ProtectSystem=`                                          | `strict`, or `no` when the behavior has `Relaxes(ProtectSystem)`                                                                                                                      |
| `ReadWritePaths=-<dir>`                                   | the directory of each path in the `Writes` of the call or the step                                                                                                                    |
| `CapabilityBoundingSet=`                                  | only the capabilities in the `Needs` of the call or the step, else empty. Never `CAP_SYS_TIME` or `CAP_WAKE_ALARM`, unless the behavior, the call or the step relaxes `ProtectClock`  |
| `NoNewPrivileges=yes`                                     | unless a `RootEquivalent()` declaration relaxes it with `Relaxes(NoNewPrivileges)`                                                                                                    |
| `ProtectHome=`, `ProtectKernel*`                          | `yes`, unless the behavior relaxes it with `Relaxes(...)`                                                                                                                             |
| `PrivateTmp=yes`                                          | always                                                                                                                                                                                |
| `PrivateDevices=yes`                                      | unless the behavior relaxes it                                                                                                                                                        |
| `ProtectControlGroups=yes`                                | always                                                                                                                                                                                |
| `RestrictAddressFamilies=`                                | `AF_UNIX AF_NETLINK AF_INET AF_INET6`                                                                                                                                                 |
| `SystemCallFilter=~@clock`, `SystemCallErrorNumber=EPERM` | unless the behavior, the call or the step relaxes `ProtectClock`. A system call that sets a clock then fails with `EPERM`, and the process continues                                  |
| `Environment=`                                            | only `HOME=/tmp`: the unit starts with the environment of systemd, not of the agent. The home of root is closed, so a program such as `docker` reads its config in the private `/tmp` |
| `TemporaryFileSystem=/etc:ro`                             | for a call that is not `RootEquivalent()` and does not open `/etc`: an empty, read-only `/etc`                                                                                        |
| `BindReadOnlyPaths=`                                      | for the same call: the files of `/etc` that each program reads, the config of its program, and each path under `/etc` that its `Reads` names                                          |
| `BindPaths=`                                              | for the same call: the directory of each path under `/etc` that its `Writes` names                                                                                                    |
| `InaccessiblePaths=`                                      | for a call that is not `RootEquivalent()`: `/root`, unless its `Writes` or `Reads` names it                                                                                           |

The unit of a call runs as uid 0 with a small bounding set. A process with uid 0
still reads each file that root owns and that has the read bit of its owner. It
needs no capability. Thus the unit of a call that is not `RootEquivalent()` gets
an allowlist of `/etc`, not a list of the secrets. `/etc` is an empty tmpfs, and
the unit binds into it only these paths:

- The files that each program reads, such as `/etc/passwd`, `/etc/hosts`,
  `/etc/ld.so.cache`, `/etc/nsswitch.conf` and the certificates of the CAs. None
  holds a secret.
- The config of the program of the call, such as `/etc/iproute2` for `ip`, and
  `/etc/netplan`, `/etc/systemd/network` and `/etc/udev` for `netplan`.
- Each path under `/etc` that the call names in `Reads`, and the directory of
  each path that it names in `Writes`, with write access. A glob binds the
  directory before its first glob character.

The `-` before each path makes systemd skip a path that the host does not have,
such as `/etc/pki/tls/certs` on openSUSE. Thus the password hashes, the host
keys of SSH, `/etc/ssl/private`, the keys of WireGuard and the connections of
NetworkManager are not in the unit. The exception is a call that names them.

A call that reads `/etc` or each path, or that writes a file directly in `/etc`,
sees each file of `/etc`. The account files of useradd are examples of a file
that a call writes directly in `/etc`. A program writes such a file with a
rename in `/etc`. `behavior.EtcBinds` gives the paths of a call.

A step does not get the allowlist. A step runs the code of osapi, and the read
steps of user and sshkey must read the shadow file and the host keys.

### The SELinux module

systemd makes a mount point in the empty `/etc` for each path that the unit
binds. The targeted policy of Fedora and openSUSE does not let `init_t` make a
file of some types. Examples are `net_conf_t` (`/etc/hosts`,
`/etc/resolv.conf`), `ld_so_cache_t`, `hostname_etc_t`, `machineid_t`, a
`cert_t` directory and the `selinux_config_t` directory. The policy does not
audit the refusal, so `ausearch` shows nothing. The unit fails with
226/NAMESPACE, and the journal has
`Failed to create destination mount point node`.

Thus osapi loads its own SELinux module. The default policy of the host stays
on, and the agent keeps its domain, `unconfined_service_t`.
`internal/securitypolicy` writes the module in CIL from the behaviors, and
`go generate` writes it to `internal/behaviors/all/gen/osapi.cil`. Thus
`behavior-gen-check` fails a behavior that changes it without the file. The
module has two sets of rules, each in an `optional` block, so a host whose
policy does not have a type loads the rest:

- For each type of each path that a unit binds, and of each directory above one:
  `allow init_t <type>`. The rule lets `init_t` make the file or the directory
  and mount on it. `etcLabels` gives the types of each path in the targeted
  policy of each family, such as `ld_so_cache_t` on Fedora and `etc_t` on
  openSUSE for `/etc/ld.so.cache`. A path of the allowlist with no entry stops
  `go generate`.
- A program can change its domain when it starts. Examples are `dnf` and
  `zypper` (`rpm_t`), `chronyc` (`chronyc_t`) and `docker`
  (`container_runtime_t`). For each such program: `nnp_transition` and
  `nosuid_transition` from the domain that runs it. That is `init_t` for a
  declared call and `unconfined_service_t` for a program that the agent runs.

The install of the agent, in `osapi install`, writes the module to
`/var/lib/osapi/privileged/osapi.cil`. It loads it with `semodule -i` on a host
where SELinux is enabled. It loads the module when that file differs from the
module of the binary, or when the store of the policy does not have it. It loads
a staged copy, and writes `osapi.cil` only after `semodule` loaded it: a load
that fails is tried again at the next install. `osapi uninstall` removes it with
`semodule -r osapi`.

The install reads the state of SELinux from files, not from a program.
`/sys/fs/selinux/enforce` tells that SELinux is enabled and whether it enforces.
`/var/lib/selinux/<type>/active/modules/400/osapi` tells that the module is
loaded, with the type from `/etc/selinux/config`. Thus its dry run runs no
program. The install runs `semodule` as root, in its own process or in the
privileged step of the install. A host with no SELinux has no `semodule`, and
the install runs none there.

`osapi agent policy get` prints the module, and `osapi agent policy status`
tells the mode of SELinux and whether the module is loaded. A new release
changes the module when a behavior changes the allowlist, and the next
`osapi install` loads it again. Debian and Ubuntu need no such rule: the default
AppArmor of these hosts does not confine systemd. The profile of the agent is in
[the policy of the agent](#the-policy-of-the-agent).

### The policy of the agent

[osapi-io/osapi#2045](https://github.com/osapi-io/osapi/issues/2045) builds
this. The agent gets its own SELinux domain, `osapi_agent_t`, and its own
AppArmor profile, `osapi-agent`. Thus the policy of the kernel also limits what
the agent reads, under the sandbox of [its unit](#the-agents-unit). A host gets
the policy of its family: SELinux on Fedora, RHEL and openSUSE, and AppArmor on
Debian and Ubuntu.

One generator writes both, so that each policy lets the agent do the same
things. `internal/securitypolicy` first makes a model with no syntax of SELinux
or AppArmor.

Each rule of the model has one access of `internal/securitypolicy/model.go`:

- `read`, `write` and `lock` of a path. `lock` is a read with a lock of a file.
- `run` of a program. A program also brings the rules that it needs, such as
  `lock` of its database for `rpm`.
- `connect` to a Unix socket, `network` for a socket of a family, and `listen`.
- `statfs` of the mounted filesystems, and `watch` of a directory.
- `process` for a change to the process of the agent, and `bus` for a call on
  the system bus.

Each rule names the declaration that it comes from. A policy takes the rules of
the platforms of its family. The model comes from these declarations:

| Declaration                                                                                 | Rules of the model  |
| ------------------------------------------------------------------------------------------- | ------------------- |
| `Reads` of each collector of gohai and each gohai extension, its `Files` and its `Commands` | read, run a program |
| `Method.Runs` of each behavior                                                              | run a program       |
| The files of the agent in the install: its config and its state                             | read, write         |
| The socket of the broker, `/run/osapi/privileged.sock`                                      | connect             |
| The NATS server and the interfaces of the host: tcp, udp, netlink                           | network             |

The calls of the broker are not in the model, because they do not run in the
agent. The [sandbox of a call](#the-sandbox-of-a-call) and the module above
limit them. A domain for each call is a different decision,
[osapi-io/osapi#2074](https://github.com/osapi-io/osapi/issues/2074).

Two renderers take the model. The SELinux renderer adds `osapi_agent_t` to the
CIL module, with an `allow` rule for each rule of the model. A path gets the
type of its longest entry in a table of labels, such as `var_t` for `/srv`. The
paths of `/etc` get theirs from `etcLabels` in the same way. A path with no
label stops `go generate`, and `osapi install` refuses it.

The AppArmor renderer writes the profile `osapi-agent`, with
`<abstractions/base>` and a rule for each rule of the model. A path of the
profile is clean and absolute, or a `~/` path for a read or a watch. It has no
white space, such as a tab or a newline, and none of the characters
`"{}[]*?^,!`. A program is a name with no `/`. Each other target stops the
renderer, because one bad path stops `apparmor_parser` for the whole profile.
AppArmor checks the run of a program at the file that a link names. Thus the
`run` of a program that is a link also gets a rule for that file, from
`apparmorLinks`. On Ubuntu 26.04, `uname`, `id` and `df` of `/usr/bin` are links
to files of uutils or of GNU coreutils.

After `<abstractions/base>`, the profile has
`signal (send) peer=osapi-agent//&unconfined`. That label is the profile stacked
on unconfined. On a host such as Ubuntu 26.04, the agent and each program that
it runs have it. `<abstractions/base>` lets a profile send a signal only to its
own label. Without the rule, AppArmor refuses the `SIGURG` of the Go runtime,
and the `SIGKILL` with which the agent stops a program.

Each renderer also gives the list of the rules of the model that it wrote. A
test makes the model from `behavior.All()` and the collectors. For each
platform, it fails when the list of a renderer is not equal to the model. Thus
the two policies cannot let the agent do different things. `go generate` writes
both to `internal/behaviors/all/gen/`.

`osapi dsl behavior validate` makes the model of the binary that runs it, with
its gohai extensions. It gives each rule to each renderer of its family. Each
rule that a renderer cannot write is a problem of the rule `policy`. Its message
names the declaration and the path:

```text
collector acme.raid: /mnt/raid has no SELinux label in securitypolicy: add it to pathLabels
```

Thus the author of an extension finds such a read in the build of
[osapi xbuild](xbuild.md), before `osapi install` refuses the policy on a host.
The fix is a read under a path that the tables label, or a new label in osapi.

The two policies enforce (osapi-io/osapi#2079). Thus the kernel refuses each
access that a declaration does not have. It records most refusals. SELinux does
not record some, such as a refused lock of the rpm database.

While the fix of a declaration waits, a person can let the agent run. On
SELinux, run `semanage permissive -a osapi_agent_t`. On AppArmor, run
`aa-complain osapi-agent`. The kernel then records each access that the policy
does not let, and does not stop it. A second run of `osapi install` puts the
AppArmor profile back. `aa-complain` changes the file of the profile, and the
install writes and loads a file that differs. The install does not remove the
SELinux exception, because `semanage` keeps it in a module of its own. Remove it
with `semanage permissive -d osapi_agent_t`. The unit of the agent names the
policy with `SELinuxContext=-` and `AppArmorProfile=-`. The `-` lets the agent
start on a host that did not load the policy. `osapi install` writes the profile
to `/etc/apparmor.d/osapi-agent` and loads it with `apparmor_parser -r`. It runs
`apparmor_parser` and `semodule` as root, in its own process or in the
privileged step of the install
([Through the controller](install.md#through-the-controller)).

`osapi uninstall` runs `apparmor_parser -R` and removes the file.
`osapi install` loads each policy that the host has enabled, not by the family
of the host. The model leaves out each path of `RootOnlyReads` in
`internal/behavior`, which only root can read ([Checks](#checks)).
`osapi agent policy get --kind selinux` prints the module, and `--kind apparmor`
prints the profile. `osapi agent policy status` also tells whether AppArmor is
enabled and whether the kernel has the profile. It reads both, and the modules
of SELinux, through the `apparmor` and `selinux` collectors of gohai.

The lab finds what the declarations do not have. After `just int` on each VM,
`ausearch -m AVC,USER_AVC` shows the denials of `osapi_agent_t` on fedora-1 and
opensuse-1. On ubuntu-1 and debian-1, `journalctl -k` shows the `apparmor=`
lines of `osapi-agent`. Each record is a collector read, a program or a label
that has no declaration. The fix goes in the declaration, not in a renderer, so
that the other policy gets it too. SELinux does not record each refusal. Thus a
run with no record does not show that the policies let each access. A run of
`just int` that passes on each VM shows it.

The `Reads` of a collector come from the list of gohai (gohai v1.26.0,
osapi-io/osapi#2274). `collectors.List` adds each gohai extension of the binary,
from `osapi agent extension get`. Those reads are the reads of the extension on
an empty host of each platform. They also have the reads that it declares for a
host with content, with `collector.ContentReads` (gohai v1.30.0,
[Content](../gohai/collectors.md#the-reads-of-a-host-with-content)). A read that
starts with `~/` is a read in the home of each user that the host lists. Its
first directory is a key of `homePathLabels`, and the read names a path below
that directory. Both renderers refuse each other `~/` read. AppArmor gets
`/**/<path>{,/**} r`, because a home can be outside `/home`, and a read of a
directory is a read of each path below it. That rule matches at each depth, so
`~/shadow` would match `/etc/shadow`. A whole `~/.ssh` would have the private
keys of each user. SELinux gets `search` on the types of homes in a table. It
also gets the read of the type of the first directory: `ssh_home_t` for `.ssh`
and `config_home_t` for `.config`. On fedora-1 of the lab,
`matchpathcon /srv /home/u/.config` gives these types, and opensuse-1 has the
same. Such a type is each file of that directory of each user. `ssh_home_t` also
covers the private keys in `~/.ssh`. A read of `~/.config/acme` lets the domain
read each file of each `~/.config`. Thus only the modes of those files keep them
closed.

A program gets its type from `programLabels`, or `bin_t` when it has no entry.
The enforcing runs of `just int` in the lab check the `bin_t` of each built-in
program. Nothing checks the program of a gohai extension. Thus a program that
only an extension runs needs an entry, `bin_t` too, and the renderer refuses it
without one. `mdadm` is `mdadm_exec_t` on fedora-1 and opensuse-1. The rule
`policy` cannot check that an entry is the type that the host gives.

On openSUSE, the image ships `/var/tmp/zypp.tmp` with no SELinux label. Each
file that zypper moves from there into `/var/cache/zypp` keeps the type
`unlabeled_t`. No rule may allow that type, so an enforced policy denies zypper
each read of the file. Thus the preflight of the agent reads the label of each
file of `/var/cache/zypp` (osapi-io/osapi#2272). A file with `unlabeled_t`, or a
label that SELinux keeps from the agent, gives the warning `zypp`. The fix is to
remove `/var/tmp/zypp.tmp`, then to run `zypper clean --all` and
`zypper refresh`, as root.

A call runs its program, at the absolute path of the table of osapi, with the
matched arguments. A step runs `osapi agent privileged run <behavior> <step>`
with the input on standard input. That command checks the input a third time,
because it is a new process, and runs the step.

A sandbox setting applies to one call or one step, for its run only. The cost of
a relaxed setting thus falls on one program that the behavior declares. It does
not fall on each process of the agent while the behavior is enabled. The costs:

| What a unit adds or relaxes                | A behavior that needs it                       | What that call or step can then do                                                |
| ------------------------------------------ | ---------------------------------------------- | --------------------------------------------------------------------------------- |
| `ReadWritePaths=-<dir>`                    | each call or step with `Writes`                | write `<dir>`, which `ProtectSystem=strict` keeps read-only                       |
| `ProtectSystem=no`                         | package, file                                  | write each file of the host. Only on a root-equivalent call                       |
| `ProtectKernelTunables=no`                 | sysctl, netconfig                              | write each file under `/proc/sys` and `/sys`                                      |
| `ProtectHome=no`                           | sshkey, user                                   | read and write the home of each user                                              |
| `ProtectKernelModules=no`                  | a step that loads a module                     | load and remove a kernel module, which is root in the kernel                      |
| `ProtectClock` relaxed: no `@clock` filter | none: chronyd sets the clock from its own unit | set the clock of the host with `CAP_SYS_TIME`, which breaks certificates and logs |
| `PrivateDevices=no`                        | sysctl reload, a block device                  | read and write each device node, each disk included                               |
| `RestrictAddressFamilies=` with more       | interface, route                               | open a socket of that family, such as `AF_PACKET`                                 |
| `CAP_CHOWN`, `CAP_FOWNER`                  | each step that writes a file                   | change the owner and the mode of each file that it can write                      |
| `CAP_DAC_OVERRIDE`                         | each step that writes a file                   | write a file that its mode does not let root write                                |
| `CAP_DAC_READ_SEARCH`                      | a read step of a private file                  | read each file and list each directory that it can see                            |
| `CAP_AUDIT_WRITE`                          | user                                           | write a record to the audit log of the kernel                                     |
| `CAP_KILL`                                 | process                                        | signal each process of the host                                                   |
| `CAP_NET_ADMIN`                            | interface, route, dns, netconfig               | change each interface, route and firewall rule                                    |
| `CAP_SYS_ADMIN`                            | a step that mounts                             | most of root: mount, namespaces and many ioctls                                   |

A declared call names the files that its program writes itself, and the
capabilities that it needs, with `.Writes(...)` and `.Needs(...)`. An example is
`/etc/passwd` and `CAP_CHOWN` for `useradd`. A program that asks a daemon to
write, as `systemctl` and `hostnamectl` do, writes nothing itself.
`ReadWritePaths=` takes a directory, not a glob. A step enforces the glob of its
`Writes` itself. The `-` before the path makes systemd skip a directory that the
host does not have, such as `/etc/chrony/sources.d` on a host without chrony.

A call can run as a user of the host, not as root, with `.As(user)`. Its unit
gets `User=` and no capability. `chronyc reload sources` runs as `_chrony`, with
`.Writes("/run/chrony/*")`. The chronyc program makes its client socket in
`/run/chrony`, which has mode 0700 and belongs to chrony. The chronyd program
takes commands on that socket from root and from its own user.

Without the socket, chronyc uses UDP, and chronyd refuses the command with "501
Not authorised". `CAP_DAC_OVERRIDE` also lets root make the socket, but it lets
the unit read each file of root that is in the unit. Thus a call that a daemon
trusts as the user of the daemon uses `.As`, not a capability.
`behavior validate` refuses `.As("root")`.

netconfig relaxes `ProtectKernelTunables`, because `netplan apply` runs
`udevadm`, which writes under `/sys`. The lab confirms that `netplan apply`
fails without it. If it does not fail, the build removes the setting.

file relaxes `ProtectSystem`. It writes the path that its caller names, so its
`Writes` is `*`, and no `ReadWritePaths=` can hold it to a directory. Thus file
is equal to root by design. Its limits are the enabled list and `AdminOnly` on
each of its writes.

A step can relax a setting for its own unit only, with `.Relaxes(...)` on the
step. The `reload` step of sysctl relaxes `PrivateDevices`. That setting removes
`CAP_SYS_RAWIO` from the bounding set of the unit, and `sysctl --system` needs
`CAP_SYS_RAWIO` to set `vm.mmap_min_addr`. The other steps of sysctl keep a
private `/dev`. A step that relaxes `ProtectSystem` or `NoNewPrivileges` must be
`RootEquivalent()`.

A call can relax a setting for its own unit too, with `.Relaxes(...)` on the
call. On Fedora and openSUSE, SELinux moves a program such as `docker` to its
own domain when it runs. `NoNewPrivileges=yes` stops that, and the program fails
with "permission denied", or does not start. The docker behavior relaxes
`NoNewPrivileges` for itself, and it is `RootEquivalent()`.

The `dnf` and `zypper` calls of `package` and `updates` relax it for their own
units. Each changes to the domain `rpm_t`. On fedora-1 and opensuse-1 of the
lab, systemd failed to run them with `NoNewPrivileges=yes`
(osapi-io/osapi#2001).

Only a `RootEquivalent()` call or step may relax `NoNewPrivileges` or
`ProtectSystem`. `behavior validate` refuses each other case. A unit cannot run
as a different user to keep `NoNewPrivileges` off, such as with
`DynamicUser=yes`. For the unit of a user that is not root, systemd sets
`NoNewPrivileges=yes` when the unit has a sandbox setting, such as
`ProtectSystem=`.

`behavior validate` refuses a setting of `Relaxes(...)` that is not in the
table, and `Relaxes(ProtectSystem)` on a behavior with no `RootEquivalent()`
call or step. The page of each behavior names what its units relax.

### Enabled behaviors

The admin enables each behavior whose calls and steps the broker may run on the
host:

```sh
sudo osapi agent privileged enable --name sysctl
sudo osapi agent privileged disable --name sysctl
osapi agent privileged list
```

The list is `/etc/osapi/privileged/enabled`, one behavior name on each line,
owned by root with mode 0644, in a directory owned by root with mode 0755. The
broker refuses the file when root does not own it, or when a group or other
users can write it. `osapi install --agent --privileged sysctl,dns` writes it
with the install. A behavior that the agent's binary does not have is an error
of `enable`. When the groups of the enabled behaviors change, `enable` and
`disable` run the install of the agent again in their process. The install
writes the unit of the broker with the new groups, and restarts the agent.

The three commands print an item for each behavior that the list names, and for
each behavior that an enabled behavior uses:

```json
{
  "items": [
    { "name": "managedfile", "enabled": false, "granted": true },
    { "name": "sysctl", "enabled": true, "granted": true }
  ]
}
```

`granted` tells if the broker runs the work of the behavior. A name of the list
that the binary has no behavior for is enabled and not granted. Two lists of
names cannot show that, so each behavior is one item (osapi-io/osapi#2348).

`enable` and `disable` write the list with `atomicfile.Write`: a temporary file
beside it, then a rename. Thus a command that stops before the rename leaves the
list that was there. When a command changes the list, it writes the audit entry
`agent.privileged.enable` or `agent.privileged.disable` with
`audit.RecordLocal`, as `agent rescue` does (osapi-io/osapi#2245). The entry has
the behaviors that it adds or removes, and the result.

The command also writes a journal entry with the identifier `osapi-privileged`,
as the broker does, through `privileged.Record`. Thus an agent host with no
connection to the audit log keeps the record. `OSAPI_RUN` is `enable` or
`disable`, `OSAPI_BEHAVIOR` has the behaviors, and `OSAPI_REQUESTED_BY` is the
`SUDO_USER`. A write of the list that fails writes the journal entry and no
audit entry. Each command makes the root span `agent.privileged.enable` or
`agent.privileged.disable`, with `osapi.privileged.behaviors`. The write of the
list has its `file.write` span under it.

A request names the requester, the behavior whose method runs, and the owner of
the call or the step. The broker accepts it only when the list names the
requester itself. A behavior that the requester requires is not enabled with it.
The broker runs only a call or a step that the requester declares, or one that
it gets from a behavior that it requires:

- each read step of that behavior.
- only the write steps that it names with `behavior.UsesSteps(b, steps...)`.
  Thus `password` names the `password` step of `user`, and `dns`, `route` and
  `interface` name the `write` and `remove` steps of `netconfig`.
- only the calls that it names with `behavior.UsesCalls(b, names...)`. A call
  has a name when its declaration has `.Named(name)`. Thus `netconfig` names its
  calls, such as `generate` and `apply`, and `dns`, `route` and `interface` name
  them.

`behavior validate` refuses a `UsesSteps` or a `UsesCalls` that names:

- a behavior that the behavior does not require
- a step that is not a write step of it
- a call that it does not name

The broker never runs a call or a step under the name of a behavior that the
requester uses. It never runs one that the requester does not get.

A behavior is root-equivalent when a call or a step that it declares or gets is
`RootEquivalent()`. Thus `password` is root-equivalent, because it gets the
`password` step of `user`. `osapi dsl behavior privileges get` and the `Relaxes`
rule count the calls and the steps that a behavior gets.

A behavior that declares a step of the same name as a step of a behavior that it
requires replaces that step. Thus a behavior that writes through managedfile,
with its own `write` and `remove` steps held to its own paths, never gets the
`write` of managedfile. That `write` takes each path.

The agent cannot change the list. The admin, as root, decides which behaviors
can reach root on the host, and the broker reads the decision at each request.

## Root steps in the chain record

Each call and each step that the broker runs for a job is a leaf step in the
chain of the behavior that asked. The job record shows it with the other steps
of the host:

```text
managedfile update → root: write /etc/netplan/60-osapi.yaml (changed)
```

A root step has these fields:

- the requester, the behavior whose method sent the request
- the call or the step, by its name
- the target: the path that a step writes, or the program and the arguments of a
  call. A field of a step that holds a secret shows as `(secret, N bytes)`. A
  field of data, such as the content of a file, is left out. The journal of the
  broker shows its length and SHA-256.
- changed, the error and the duration

A request that the broker refuses is a failed root step. Its error is the reason
of the refusal. The record holds each call and each step, read steps included,
because a record costs one append for each request.

The root steps show in these places:

- `osapi client job get`, as the `Chain` field and with `--json` in
  `responses[].steps`
- the `CHAIN` column of `osapi client job list`
- the job view of the UI
- the audit entry of the job

The journal entry of the broker ([The root broker](#the-root-broker)) stays. It
is the record on the host, and the chain is the record in the controller.

## Declared calls

A behavior declares each call that the broker runs for it: one program, and the
exact shape of its arguments. The declaration is the one source. The broker
matches each request against it. The fake host of the tests checks each command
line against it. The Least privilege page of the docs and
`osapi dsl behavior privileges get` print it.

```go
behavior.Root("netplan", "apply").
	Writes("/run/systemd/network/*", "/run/netplan/*").
	Needs("CAP_CHOWN", "CAP_NET_ADMIN"),
behavior.RootOnPlatform(behavior.PlatformDebian, "update-ca-certificates",
	behavior.NoArgs).
	Reads("/usr/local/share/ca-certificates", "/etc/ca-certificates/update.d"),
behavior.Root("systemctl", "start", behavior.Arg(
	behavior.Lit("osapi-rescue@"), behavior.Class("[0-9a-f]", 8),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 12),
	behavior.Lit(".service"))),
```

`Root` and `RootOnPlatform` declare a call. `.MaxRuntime(d)` sets the runtime of
a call, which is 5 minutes when the call does not set it.

A declaration names the program, not its path. A table in osapi gives the
absolute path of each program on each platform, such as `/usr/bin/systemctl` on
Debian. The broker runs that path, never a name from a `PATH`.

A string is a literal argument. An argument can also be a sequence of segments:

| Part                         | Matches                                         |
| ---------------------------- | ----------------------------------------------- |
| `"apply"`, `behavior.Lit(s)` | the literal text, byte for byte                 |
| `behavior.OneOf(a, b, ...)`  | one of the values                               |
| `behavior.Class(set, n)`     | `n` characters of the bracket class             |
| `behavior.Class(set, n, m)`  | from `n` to `m` characters of the bracket class |
| `behavior.Arg(seg, ...)`     | one argument, made of segments in sequence      |
| `behavior.NoArgs`            | no argument                                     |

There is no regular expression and no `AnyArgs`. A shape has only literals,
`OneOf` and bounded classes, so each probe of the matcher can reach each part of
it. `behavior validate` refuses a call without a shape, with no exception. Work
whose arguments no shape holds is a privileged step: the step builds the
argument vector from its typed input, as root. Examples are `docker create` with
the options of a container. Other examples are the pull, the removal and the
inspection of an image, whose reference no class holds exactly.

`Reads(...)` names each path that the root program reads as input, such as the
hooks and the certificates of `update-ca-certificates`. A path that the `osapi`
user can write lets that user choose what root does. Thus `behavior validate`
refuses a declared read path that the agent writes. The lab fails a run when the
`osapi` user can write a declared read path on a VM.

Thus the agent does not write the input of such a call. The certificate behavior
adds a CA in two parts. A privileged step gets the PEM as JSON, and checks that
it is one CA certificate. It writes the PEM as root to
`/usr/local/share/ca-certificates/osapi-<name>.crt`, which it declares in
`Writes`. Then the method runs the declared call `update-ca-certificates`, which
reads that directory. The `osapi` user cannot write the directory, so it cannot
change the file between the two parts.

### The rule

The text of the rule has one place: the description of the DSL itself.
`osapi dsl behavior spec get` prints it with the `Root` and `Privileged` fields.
Thus an agent learns the rule through the command. osapi's CONTRIBUTING.md, the
build-a-behavior skill and this page link to that command, and copy no text.
`behavior validate` checks each part of it.

- Name one program and its exact arguments. The table of osapi gives its
  absolute path on each platform.
- Give each argument a shape. A call without a shape is refused.
- Write a variable part as a bracket class with a length, or as `OneOf`. The
  class never holds a space, a control character or `$`, and is never negated.
  systemd expands `$` in a command line. The broker writes each `$` as `$$`, and
  a class with no `$` is a second guard.
- A variable argument never starts with `-`. Thus its first segment is a literal
  that does not start with `-`, or a class that does not hold `-`.
- Never declare one of these:
  - a shell
  - an interpreter
  - an editor or a pager
  - a container runtime
  - a package manager with free options
  - a file tool (`chown`, `chmod`, `cp`, `mv`, `tee`, `install`, `dd`)
  - a user or group tool
  - a program that starts a different program, such as `env`, `xargs` or `find`
- Work that needs one of those programs runs through a privileged step, or is
  marked `RootEquivalent()`, and the docs page of the behavior says so.
- Each path that the root program reads as input is in `Reads`, and the `osapi`
  user cannot write it.
- Each file that the root program writes itself is in `Writes`, and each
  capability that it needs is in `Needs`.
- A read never sends a call to the broker. Only a write, an action, or a
  [read step](#read-steps) does.
- Each call is safe when the agent's own checks are skipped.

The program list is a denylist in osapi. `behavior validate` fails on a listed
program unless the call is in a privileged step or marked `RootEquivalent()`,
and names each behavior that declares one.

Three parts of the text tell the author of a behavior, with no VM, what a VM
shows:

- The [order of preference](#order-of-preference). The `Root` and `Privileged`
  terms of `spec get` give it (osapi-io/osapi#2249). First, work in Go as the
  agent, such as the ICMP socket of connectivity in place of `ping`. Then use a
  call, then a step, then `RootEquivalent()`.
- A program that changes its SELinux domain when it starts, such as `dnf` or
  `chronyc`, needs its domain in `transitions` of `internal/securitypolicy`.
  Without it, SELinux refuses the change under `NoNewPrivileges`. A confined
  program also cannot use the files of the broker: SELinux denied `ping` its
  input and output files. Only a host with SELinux shows either fault.
- Each of the 15 refusals of the broker ends with its fix (osapi-io/osapi#2250).
  The fix is the declaration to add, such as `behavior.Root` and `UsesCalls`, or
  a path in `internal/rootpath`. Else it is the command that makes the request
  pass, such as an enable of the behavior or a restart of the agent. The fix
  names a declaration, a behavior or a command, and no value of the input.

The build-a-behavior skill gives the same order, and reads the rest from
`spec get`. It says that the agent of the integration job of CI runs as `osapi`
under its unit, with the broker. Thus a call that a behavior does not declare
fails in CI.

## Privileged steps

A behavior declares work that no argument shape can make safe as a privileged
step. A privileged step is a typed function that runs as root, and that checks
its own input there.

```go
behavior.Privileged("apply", Apply).
	Describe("Set one kernel parameter with sysctl -w").
	Arg("key", `[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}`).
	Arg("value", `[A-Za-z0-9_][A-Za-z0-9_. ]{0,63}`).
	Refuses("kernel.core_pattern", "kernel.modprobe", "kernel.usermodehelper.*",
		"kernel.poweroff_cmd", "kernel.hotplug", "fs.binfmt_misc.*",
		"kernel.yama.ptrace_scope", "kernel.randomize_va_space", "vm.mmap_min_addr",
		"fs.protected_*", "fs.suid_dumpable").
	Runs("sysctl").
	RootEquivalent(),
```

An `Arg` pattern follows the rule of a class: it never starts with `-`, and the
step refuses a value with `..`. Thus a key never becomes an option of `sysctl`.

A step declares the capabilities of its transient unit with `.Needs(...)`, and
its runtime with `.MaxRuntime(d)`, as a call does. [Capabilities](#capabilities)
lists what each step needs.

A write method calls `host.Escalate(ctx, h, "sysctl", "apply", input)`. In the
agent, `Escalate` always sends the request to the broker. Inside a step, and on
the fake host of the tests, `Escalate` runs the step in the same process. The
same Go code runs on the two sides of the socket. Thus root still makes the
checks that a taken-over agent skips.

An input field can hold a secret, such as a password hash or a private key. The
step marks it with `.Secret()`, as in `.Arg("hash", pattern).Secret()`. The
journal entry then has the name and the length of that field, never its value.

Each step refuses what gives root beyond its purpose, as root:

- **sysctl** refuses the parameters that run a program as root or weaken the
  protections of the kernel. It refuses `kernel.core_pattern`,
  `kernel.modprobe`, `kernel.usermodehelper.*`, `kernel.poweroff_cmd`,
  `kernel.hotplug`, `fs.binfmt_misc.*`, `kernel.yama.ptrace_scope`,
  `kernel.randomize_va_space`, `vm.mmap_min_addr`, `fs.protected_*` and
  `fs.suid_dumpable`. The `apply` step and the `write` step of the conf file
  make the same checks: the same refused keys, and a value with no `/`.
- **user and group** refuse UID 0 and GID 0, and each
  [group that gives root](#groups-that-give-root).
- **sshkey** refuses the keys of root, and each user with UID 0.
- **ntp** writes only server lines to the file of its sources. Its `write` step
  checks the file as root before it writes it, as the `write` step of sysctl
  checks its conf file. Each line is `server <name> iburst`, with the name in
  the class of `ntp_server`. The step refuses a file with each other line.
- **process** refuses each PID below 2, the processes of osapi and kernel
  threads. It can stop each other process that `osapi` does not own, such as
  sshd, journald or dbus. Its page and its description say so.

The refusals are a second defense. They do not make a root-equivalent step safe.

`RootEquivalent()` marks a call or a step that no shape and no check can make
safe. The docs page of the behavior says so, and the operator enables it
knowingly. These are root equivalent, and their pages say so:

- **sysctl.** To set a kernel parameter is the feature, and many parameters
  weaken the host.
- **user, group and password.** A user tool can change who can log in.
- **packages and updatepackages.** A package runs its scripts as root.
- **docker and image.** A container runtime gives root on the host. Each write
  of docker and image is `AdminOnly`, and `docker exec` needs `docker:exec`,
  which only `admin` has. Their limits are the enabled list and `AdminOnly`.
- **certificate.** Each program of the host trusts a CA in the trust store.
- **service and file.** A unit runs its `ExecStart` as root, and a file at each
  path is root.

The process behavior sends a signal through a privileged step. A PID can go to a
new process between the check and the signal. Thus the step does not use `kill`.
It opens the process with `pidfd_open`, makes the checks through that
descriptor, and signals with `pidfd_send_signal`. When the process ended and its
PID went to a new process, the descriptor still names the old one, and the
signal fails.

The step finds a kernel thread by the `PF_KTHREAD` flag in the flags field of
`/proc/<pid>/stat`, not by its name. The reason is that a process can choose its
own name.

### Steps that write a file

Each behavior that writes a file through managedfile has its own `write` and
`remove` steps, held to its own paths.
`managedfile.Steps(rootEquivalent, paths...)` declares them, and
`managedfile.Through` binds the managedfile of the behavior to them. Thus a
behavior that writes `/etc/sysctl.d/osapi-*.conf` can write only there, and its
steps are the lines that the broker runs for it. The behavior managedfile itself
declares no step.

- The content is a data field of the input, at most 48 KiB. The step writes it.
  It never copies a file that the agent names.
- The record of the file stays in the file-state bucket, which the agent writes.
  Root writes only the file.
- The `write` steps of file and service are `RootEquivalent()`. A file at each
  path, and a unit that a job names, are root.

The write of a step goes through a guard: a filesystem that refuses each path
outside the globs of `Writes`. The guard walks each path from `/`, one component
at a time, with `openat` and `O_NOFOLLOW|O_NONBLOCK`. It never follows a link,
and it never opens a FIFO that blocks. It sets the owner and the mode through
the descriptor, with `fchown` and `fchmod`, never through a path. It refuses a
file with the set-user-ID, set-group-ID or sticky bit, and a file with more than
one link. Thus a link that the `osapi` user made cannot send a write of root to
a different file.

A directory can have the set-group-ID bit. Then each new file in the directory
gets the group of the directory, as the state directories of the components need
(`2750` and `2770`). The guard sets the bit only on a directory: before
`fchmod`, it reads the type of the descriptor. It still refuses the set-user-ID
bit and the sticky bit on a directory, and each special bit on a file. The
`directory` behavior sets the bit with its `make` step.

A read through the guard opens only a regular file, with the same walk. It
refuses these kinds of path: a FIFO, a socket, a device, a directory and a link.
It also refuses a file with more than one link and a file with a special bit. It
reads at most 1 MiB. `Mkdir` and `MkdirAll` check each directory that they make:
it must match a glob of `Writes`, or be a parent directory of one.

The walk follows no link at all. It also moves a file with `renameat` and
removes one with `unlinkat`, through the descriptor of the directory. The guard
also refuses a temporary file or directory that it does not name, a new link,
and the removal of a directory tree. The `remove` step of `directory` removes a
tree one entry at a time, and the guard checks each removal.

### Read steps

A read runs as `osapi`. A file that only root can read gives no data to it. An
empty list that hides what the host has is a broken feature. Thus a read that
needs such a file declares a read step:

```go
behavior.Privileged("keys", ListKeys).
	Describe("Read the authorized_keys file of one user").
	Arg("user", `[a-z_][a-z0-9_-]{0,31}`).
	Read(),
```

A read step writes nothing and has no `Writes`. Its output type has only fixed
fields, which hold no secret. In the output of a read step, `behavior validate`
refuses a `secret.Value` field, and a field whose name is on the denylist of the
audit. The behavior sshkey returns the public key lines.

The users read returns `locked` as a bool, never the hash. The behaviors docker
and image read the containers and the images in a read step, because the agent
is not in the `docker` group. They return the fields that `list` and `get` show,
and the names of the environment variables, never their values.

A read step reads only the paths that its behavior writes, and opens no link.
The `sum` step of file and the `stat` step of directory refuse each path that is
not absolute and clean. The `sum` step reads a path only when it matches a
pattern of its `Writes`. It gives whether the path is there, whether it is a
directory, and the SHA-256 of a regular file. It does not give the content. It
streams the file, so a file larger than 1 MiB has a hash too.

The `sum` step also takes a SHA-256 to match, and gives `matches`: whether the
content has that SHA-256. A path of `RootOnlyReads`, such as `/etc/ssl/private`
or a path under `/root`, needs that SHA-256. For such a path, the step gives
only `matches`, the mode and the owner, never the SHA-256 of the content. It
refuses such a path with no SHA-256 (`ErrRootOnly`). The status of the `file`
behavior gives the step the SHA-256 of its record, and compares by `matches`.
Thus a file that the `file` behavior deployed to such a path is in sync or
drifted. A drifted one has no SHA-256 in the status.

The `stat` step of directory gives only the mode and the owner. Thus it reads
each clean path, also a path of `RootOnlyReads`.

The `Writes` of file is `*`. Thus `file get` calls the step only for a path that
file deployed, from its own record. An operator can call `file get`. For each
other path, such as `/etc/shadow`, it says `unmanaged` and root reads nothing.

A read that declares no read step stays unprivileged. Each row of its output
then has a `warnings` field, for two reasons:

- gohai declares what each collector lacks when it does not run as root
  (osapi-io/gohai#817). A read that runs such a collector as the agent, and that
  no read step covers, gives that text. An example is "the agent does not run as
  root, so locked is unset for each account on Linux".
- A collector can give a partial fact with an error. The read gives the fact,
  with one warning for each error, and fails only when it has no fact.

Thus a person sees why a list is short.

## What the install puts on a host

| File                                            | Owner and mode     | What it is                                                                     |
| ----------------------------------------------- | ------------------ | ------------------------------------------------------------------------------ |
| `/etc/systemd/system/osapi-agent.service`       | `root:root` 0644   | the agent, as `osapi`, in [its unit](#the-agents-unit)                         |
| `/etc/systemd/system/osapi-privileged.socket`   | `root:root` 0644   | the socket of the broker                                                       |
| `/etc/systemd/system/osapi-privileged@.service` | `root:root` 0644   | the broker, one instance for each connection                                   |
| `/etc/osapi/privileged`                         | `root:root` 0755   | the directory of the enabled list                                              |
| `/etc/osapi/privileged/enabled`                 | `root:root` 0644   | the [enabled behaviors](#enabled-behaviors)                                    |
| `/etc/osapi/osapi.yaml`                         | `osapi:osapi` 0600 | the config of the agent                                                        |
| `/var/lib/osapi`                                | `root:root` 0755   | the state of osapi                                                             |
| `/var/lib/osapi/agent`                          | `osapi:osapi` 0711 | the state of the agent                                                         |
| `/var/lib/osapi/privileged`                     | `root:root` 0711   | the state of root: the rescue                                                  |
| `/var/lib/osapi/privileged/osapi.cil`           | `root:root` 0644   | the [SELinux module](#the-selinux-module), when SELinux is enabled             |
| `/etc/apparmor.d/osapi-agent`                   | `root:root` 0644   | the [profile of the agent](#the-policy-of-the-agent), when AppArmor is enabled |

`osapi install` writes each of them, and makes the `osapi` user and the
`osapi-admin` group when they are not there
([Install osapi on a host](install.md)). It runs
`systemctl enable --now osapi-privileged.socket`, so the socket listens before
the agent starts and after each boot. A second run changes nothing.

### The agent's unit

```ini
[Unit]
Wants=osapi-privileged.socket
After=osapi-privileged.socket

[Service]
User=osapi
Group=osapi
NoNewPrivileges=yes
CapabilityBoundingSet=
AmbientCapabilities=
RestrictSUIDSGID=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
SystemCallFilter=~@clock syslog
SystemCallErrorNumber=EPERM
InaccessiblePaths=-/proc/kmsg -/dev/kmsg
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_NETLINK AF_INET AF_INET6
StateDirectory=osapi/agent
StateDirectoryMode=0711
ConfigurationDirectory=osapi
UMask=0077
Environment=HOME=/var/lib/osapi/agent
SELinuxContext=-system_u:system_r:osapi_agent_t:s0
AppArmorProfile=-osapi-agent
```

The unit is the same for each host. It does not change when the admin enables a
behavior, because the agent never runs a program as root. `SELinuxContext=` and
`AppArmorProfile=` put the agent in [its policy](#the-policy-of-the-agent).
`NoNewPrivileges=yes` stops each set-user-ID program, sudo too. The empty
bounding set stops each capability. Thus a taken-over agent has one path to
root: a request that the broker accepts. `Wants=` and `After=` start the socket
of the broker before the agent, so the first request of the agent finds it.

`SystemCallFilter=`, `SystemCallErrorNumber=` and `InaccessiblePaths=` do what
`ProtectClock=yes` and `ProtectKernelLogs=yes` do, in a form that systemd 239
takes. Those two settings need systemd 245 and 244, and 239 ignores them in a
unit file.

A system call that sets a clock or reads the kernel log fails with `EPERM`, and
the unit hides `/proc/kmsg` and `/dev/kmsg`. Without `SystemCallErrorNumber=`,
such a call kills the process with `SIGSYS`. The units of NATS and the
controller have the same lines. Version 242 of systemd added
`RestrictSUIDSGID=`, and the 239 of RHEL 8 has it too. A host with an older
systemd ignores it.

`Environment=HOME=` gives each program that the agent runs a home that it can
write, the state directory of the agent. The program dnf5 on Fedora writes its
state under `$HOME/.local/state`. The `osapi` user has no home, and
`ProtectHome=yes` hides `/home`.

A behavior that reads through a group, such as `Groups("systemd-journal")` for
the logs, adds the group to the unit. It adds the group as
`SupplementaryGroups=`, when the admin enables the behavior. `behavior validate`
refuses a [group that gives root](#groups-that-give-root). A read that needs
such a group is a read step.

#### Groups that give root

A member of these groups can get root, or each secret of the host, without the
broker. The groups are `docker`, `disk`, `shadow`, `root`, `lxd`, `libvirt`,
`sudo`, `wheel`, `admin`, `incus`, `incus-admin` and `microk8s`. Incus and
MicroK8s each run a container as root for a member of their groups.

The list is `rootGroups` in `internal/behavior/systemd.go`. Four checks use it.
`behavior validate` refuses such a group in `Groups(...)`. The rule
`not_root_group` refuses it in a request of user or group, and the user and
group steps refuse it. The preflight fails the start of an agent that is in one.

`ProtectSystem=strict` keeps `ConfigurationDirectory=` read-only for the
service. Thus each file that the agent writes while it runs is under
`StateDirectory=`. These are its key and certificate in
`/var/lib/osapi/agent/pki`, which it writes when it joins and when it rotates
the key. `osapi pki key list` and `osapi pki key get` read that directory as the
admin (`internal/cli/commands/pkikey/sources.go`). Thus the modes let the admin
read the public files and not the private ones:

| Path                                        | Owner and group     | Mode | Why                                                                       |
| ------------------------------------------- | ------------------- | ---- | ------------------------------------------------------------------------- |
| `/var/lib/osapi`                            | `root:root`         | 0755 | the parent of `StateDirectory=`: the agent cannot rename what is in it    |
| `/var/lib/osapi/agent`                      | `osapi:osapi`       | 0711 | `StateDirectoryMode=0711`: the admin can pass through it, but not list it |
| `/var/lib/osapi/agent/pki`                  | `osapi:osapi-admin` | 2750 | the admin lists it; the set-group-ID bit gives each new file the group    |
| `agent.skey`, `agent.kkey`                  | `osapi:osapi-admin` | 0600 | private keys: only the agent reads them                                   |
| `agent.pub`, `agent.epub`, each certificate | `osapi:osapi-admin` | 0640 | public files: the admin reads them through `osapi-admin`                  |

The install makes `/var/lib/osapi/agent/pki` with mode 2750 and the group
`osapi-admin`, `/var/lib/osapi/agent` with mode 0711, and `/var/lib/osapi` and
`/var/lib/osapi/privileged` as root. It makes each one through descriptors. It
opens the parent with `O_DIRECTORY|O_NOFOLLOW`, and makes the directory with
`mkdirat`. Then it opens the directory with `openat` and `O_NOFOLLOW`, and sets
the owner and the mode with `fchown` and `fchmod`. It refuses a link in the
place of the directory. The agent is not in `osapi-admin`, and it cannot give a
file that group itself.

The set-group-ID bit of the directory gives the group to each file that the
agent makes there. The agent sets the mode of each file.

systemd changes the owner of the whole tree of `StateDirectory=` again when the
owner of its top directory is not the user of the unit. Then `UMask=` can change
the modes. The top is `osapi:osapi`, so systemd keeps the group and the mode of
`pki`. The lab checks this on each platform, after a restart of the agent. `pki`
is still `osapi:osapi-admin` with mode 2750, and each file in it keeps its group
and its mode. If systemd changes one, the unit keeps
`StateDirectory=osapi/agent` for the top only, and the install makes `pki`.

`pki key list` and `pki key get` show a file that they cannot read as a row with
the state `no access`. They show no error, and they do not leave the row out.
Thus the admin sees that the private key is there (osapi#1986).

The fingerprint of the agent covers its signing key and the public part of its
encryption key, as its admission does. The agent writes `agent.epub`, the public
part alone, with mode 0640, at each start. The command reads the public parts
from `agent.pub` and `agent.epub`, not from `agent.kkey`, the private key
(`internal/cli/commands/pkikey/methods.go`, `readEKey`). The admin then sees the
same fingerprint as the admission, without the private files. When `agent.epub`
is not there, the row says that the agent writes it at its start.

The default key directory of the agent is `/var/lib/osapi/agent/pki`, as
[Agent identity](agent-identity.md) says. The agent only reads `/etc/osapi`.

### Rendering the privileges

`osapi dsl behavior privileges get --name sysctl` prints each call and each step
of the behavior and of each behavior that it uses. For each one it prints these
things:

- the shape or the arguments
- what it reads, writes, runs, needs and refuses
- the properties of its transient unit
- whether it is root equivalent

`behavior get` stays a short summary: it lists the names of the steps and
whether the behavior is root equivalent. The command reads no config. It renders
for the platform of the host that runs it, and `--platform` names a different
one.

**Build now** (osapi-io/osapi#1908). One page of the osapi docs tells the
privileges of the agent and how to install and enable them. The generated page
of each behavior lists its calls and steps, from the same declaration. Thus the
pages, the broker and `privileges get` cannot show different rules.

## Capabilities

The agent has no capability, and its bounding set is empty. Thus a process that
it starts has none either, and cannot get one.

The transient unit of a call or a step has only the capabilities in its `Needs`.
Thus `CAP_KILL` of the signal step is in the unit of that step alone, not in a
program that a different step runs. A root process with an empty bounding set
cannot read or write a file that its mode does not permit. Thus a step that
writes a file declares the capabilities that let root do so:

| Call or step                               | `Needs`                                                                                |
| ------------------------------------------ | -------------------------------------------------------------------------------------- |
| managedfile `write` of each behavior       | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                          |
| managedfile `remove` of each behavior      | `CAP_DAC_OVERRIDE`                                                                     |
| sshkey `add`, `remove`                     | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                          |
| sshkey `keys` (a read step)                | `CAP_DAC_READ_SEARCH`                                                                  |
| user `add`, `change`, `remove`, `password` | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`, `CAP_AUDIT_WRITE`                       |
| user `locked` (a read step)                | `CAP_DAC_READ_SEARCH`                                                                  |
| group `add`, `members`, `remove`           | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                          |
| process `signal`                           | `CAP_KILL`                                                                             |
| netplan `generate`                         | `CAP_CHOWN`                                                                            |
| netplan `apply`                            | `CAP_CHOWN`, `CAP_NET_ADMIN`                                                           |
| hostname `set`                             | none: `hostnamectl` asks `systemd-hostnamed` to write                                  |
| updatepackages                             | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                          |
| packages                                   | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`, `CAP_FSETID`, `CAP_SETFCAP`, `CAP_KILL` |

netplan writes the files of networkd in `/run/systemd/network` with the mode
0640 and the group `systemd-network`. The networkd service runs as the user
`systemd-network`, so it reads the files through that group. The change of the
group needs `CAP_CHOWN`. Without it, the files keep the group root. Then
networkd cannot read them, and each link that netplan configures becomes
`unmanaged`. On the GitHub runner of the integration tests, eth0 then lost its
address, and the runner lost its network
(https://github.com/osapi-io/osapi/issues/1976).

The ping of the connectivity behavior does not use the broker. The agent sends
the ICMP echo requests itself, on an ICMP datagram socket
(`golang.org/x/net/icmp`, `udp4` or `udp6`), with no capability. Linux gives
such a socket only to a group in `net.ipv4.ping_group_range`. The
`50-default.conf` of systemd sets it to `0 2147483647` on Debian, Fedora and
openSUSE. Ubuntu has no such file and keeps the kernel default, `1 0`, which is
no group: ubuntu-1 showed this on 5 December 2026. Thus `osapi install` reads
the range.

When the range does not hold the gid of `osapi`, it calls `sysctl create` with
the smallest range that holds the range and the gid. The sysctl behavior writes
`/etc/sysctl.d/osapi-<key>.conf`, here `osapi-net.ipv4.ping_group_range.conf`,
and applies it. The install never makes a range smaller. `osapi uninstall` calls
`sysctl delete`, which removes the file and runs `sysctl --system`. Thus the
range comes from the other files of the host again. A value that the host set
only at run time also goes back to the value of its file.

No code reads the earlier `60-osapi-ping.conf`. When this step fails, uninstall
still removes the units, and returns the error at the end. When the kernel
refuses the socket, the ping fails with an error that names the parameter. The
ping has no root fallback. A call of `ping` as root did not work. On Fedora and
openSUSE, SELinux runs `ping` in the domain `ping_t`, which may not read or
write the files of the broker in `/run/osapi/privileged`.

Each other call and step declares no capability, so its unit has an empty
bounding set. The write tests of `just int` run each of them in that unit.

The user tools write a record to the audit log of the kernel, so the user steps
need `CAP_AUDIT_WRITE`. The lab confirms that `useradd` fails without it, and
whether the group tools need it too. The lab also reads `CapBnd` in
`/proc/<pid>/status` of a process in a transient unit. This confirms that the
unit has the declared set and no more. `osapi dsl behavior privileges get`
prints the `Needs` of each call and step.

Each capability that the agent held is a grant that no declaration limits:

- `CAP_DAC_OVERRIDE`, `CAP_CHOWN` and `CAP_FOWNER` let the `osapi` user write or
  take each file of the host.
- `CAP_DAC_READ_SEARCH` lets it read each file, which includes the keys that
  [A user for each component](#a-user-for-each-component) keeps from the other
  components.
- `CAP_KILL` lets it signal each process.
- `CAP_NET_ADMIN` lets it change each interface, route and firewall rule.

An operation that needed one goes through a declared call or a privileged step.
The Least privilege page of the osapi docs lists the capabilities that each call
and step needs.

## A user for each component

Each component of osapi runs as its own system user. The agent gets root only
through the broker. The NATS server and the controller need no root: each
listens on a port above 1024, and writes only its own files. When one of them
runs as root, or as the user of a person, a bug in it can read the keys of the
others.

| Component   | User               | Its secret files                                                                                     |
| ----------- | ------------------ | ---------------------------------------------------------------------------------------------------- |
| NATS server | `osapi-nats`       | `/etc/osapi/nats.yaml`, the JetStream store, the operator files in `nats-auth`, its TLS key          |
| Controller  | `osapi-controller` | `/etc/osapi/controller.yaml`, its keys, the vault key, its copy of the NATS credentials that it uses |
| Agent       | `osapi`            | `/etc/osapi/osapi.yaml`, and `/var/lib/osapi/agent` with its key in `/var/lib/osapi/agent/pki`       |

The names have the prefix `osapi-` because a distribution's package of the NATS
server can make a user named `nats`. Two programs with one user can read the
files of each other.

A host with the three components runs three services under three users.
`osapi install` installs them ([Install osapi on a host](install.md)).

### The order of the install

The install of the controller reads two things that NATS made at its first
start: the credentials of the controller and the certificate of NATS. Thus
`osapi install` starts NATS first, on the same host, and waits for its files
([The chain](install.md#the-chain)). For NATS on a different host,
[`osapi cluster apply`](reconcilers.md#nats-and-the-controller-on-two-hosts)
carries the two. `osapi uninstall` stops each unit and removes it. With
`--purge` it also removes the config files and the state directories.

Each of the three uses one sandbox function of `internal/initsys`, with these
lines for each component:

| Line                   | NATS                                       | Controller                                             |
| ---------------------- | ------------------------------------------ | ------------------------------------------------------ |
| `Type=`                | `notify`                                   | none                                                   |
| `User=`, `Group=`      | `osapi-nats`                               | `osapi-controller`                                     |
| `StateDirectory=`      | `osapi/nats`, mode 0711                    | none                                                   |
| `SupplementaryGroups=` | none                                       | none                                                   |
| `ReadWritePaths=`      | none                                       | `/var/lib/osapi/controller`                            |
| `ExecStart=`           | `osapi -f /etc/osapi/nats.yaml nats start` | `osapi -f /etc/osapi/controller.yaml controller start` |

Each other line is the same as in the agent's unit: `NoNewPrivileges=yes`, an
empty `CapabilityBoundingSet=`, `ProtectSystem=strict`,
`ConfigurationDirectory=osapi` and `UMask=0077`. `initsys.ControllerSandbox`
takes no directory of NATS.

`osapi cluster apply` can add the drop-in `osapi-cluster.conf` to the unit of
NATS and of the controller. The drop-in has a `LoadCredential=` line for each
certificate and key of `tls` in the cluster file. At the start of the unit,
systemd gives the copies in `/run/credentials/<unit>/` to the user of the unit
only. Thus a file on the host that only root can read works. The user of the
unit gets no access to the file itself
([The certificates of the API and NATS](reconcilers.md#the-certificates-of-the-api-and-nats)).

The controller unit has no `StateDirectory=`. At each start, systemd gives a
state directory its `StateDirectoryMode=`. The owner or the group of the
directory can be different from the user or the group of the unit. Then systemd
also gives each file in it the user and the group of the unit.

The files of the controller have the group `osapi-admin`
([the files](#the-files-of-each-component)). Thus a `StateDirectory=` changes
them back at each start. The install makes `/var/lib/osapi/controller`, and
`ReadWritePaths=` lets the controller write it (osapi-io/osapi#2075). The agent
and NATS keep `StateDirectory=`, because the top of each of their state
directories has the user and the group of the unit.

`UMask=0077` removes the group bits from the mode that a write gives a new file.
Thus the controller sets the mode of a key that `osapi-admin` reads after it
writes the key.

### The files of each component

| Path                                    | Owner and group                     | Mode | What it is                                               |
| --------------------------------------- | ----------------------------------- | ---- | -------------------------------------------------------- |
| `/etc/osapi/nats.yaml`                  | `osapi-nats:osapi-nats`             | 0600 | the config of NATS                                       |
| `/etc/osapi/controller.yaml`            | `osapi-controller:osapi-controller` | 0600 | the config of the controller                             |
| `/var/lib/osapi/nats`                   | `osapi-nats:osapi-nats`             | 0711 | `nats.server.store_dir`; the store is in `jetstream`     |
| `/var/lib/osapi/nats/pki`               | `osapi-nats:osapi-nats`             | 0711 | `nats.server.key_dir`                                    |
| `/var/lib/osapi/nats/pki/nats-auth`     | `osapi-nats:osapi-nats`             | 0700 | the operator, the account and the credentials            |
| `/var/lib/osapi/nats/pki/tls`           | `osapi-nats:osapi-nats`             | 0711 | the certificate of NATS, which NATS rotates              |
| `/var/lib/osapi/nats/pki/jetstream`     | `osapi-nats:osapi-admin`            | 2750 | the key of the JetStream store, which NATS makes         |
| `/var/lib/osapi/controller`             | `osapi-controller:osapi-admin`      | 2711 | the state of the controller; the admin passes through it |
| `/var/lib/osapi/controller/pki`         | `osapi-controller:osapi-admin`      | 2750 | `controller.pki.key_dir`                                 |
| `/var/lib/osapi/controller/secrets.key` | `osapi-controller:osapi-admin`      | 0640 | the key of the `default` vault                           |
| `/var/lib/osapi/controller/nats-auth`   | `osapi-controller:osapi-admin`      | 2750 | the copy of the NATS files that the controller uses      |

These are the defaults of the config, not only the values of the install. Thus a
command of the admin on the host, as root, finds each file with no config.

### What the controller takes from NATS

One agreement crosses the two users, and the install makes it. Neither component
reads the private directory of the other.

The credentials. In operator mode, NATS makes the operator, the account and the
credentials of each role in `nats-auth` at its first start.

The controller cannot read that directory. Thus `osapi install`, as root, copies
the files that the controller uses into `/var/lib/osapi/controller/nats-auth`,
with the owner `osapi-controller`, the group `osapi-admin` and mode 0640. The
files are `controller.creds`, `system.creds`, `agent-signing.nk`,
`join-signing.nk`, `account.pub`, `operator-signing.nk` and `account.jwt`. Its
config names each copy, and the controller reads `account.pub` beside
`join-signing.nk`. `operator.nk`, `account.nk` and `setup.creds` stay with NATS.
When NATS has no `nats-auth`, such as with static users, the install copies
nothing, and the admin gives the controller its auth in its config.

The certificate. NATS makes, keeps and switches its own certificate
(osapi-io/osapi#2259). The controller only decides, and signs the record
([A rotation of the NATS server's certificate](agent-join.md#a-rotation-of-the-nats-servers-certificate)).
Thus the controller unit has no supplementary group of NATS, and
`ReadWritePaths=` has only `/var/lib/osapi/controller`. The `tls` directory in
`nats.server.key_dir` has mode 0711, and the key of NATS has mode 0600,
`config.NATSKeyMode`.

`nats.crt` has mode 0644, as the certificate of each server has.
`config.TrustLocal` gives it as the `ca_file` to a client on the same host that
has no `ca_file` and no `fingerprint`. These clients are the controller and an
agent with no NATS join string (`nats://` or `tls://`). An agent with an
[`osapi://` join](agent-join.md#the-join-over-https) also gets this `ca_file`
(osapi-io/osapi#2184). Mode 0711 lets a client pass through `tls` to `nats.crt`.
The install still refuses a config of the agent that gets this `ca_file`, or the
credentials of NATS ([A second run](install.md#a-second-run)).

### The rules for each component

- Each component has its own config file. One config with the secrets of two
  components gives each of them the secrets of the other.
- The user of the component owns its files. A secret file has mode 0600, and a
  directory has mode 0700.
- A certificate that other components must read has mode 0644: the CA
  certificate, and the certificate of a server. Each client checks the server
  with it, and it holds no secret. It is the one exception.
- A key that an admin command reads has mode 0640, with the group `osapi-admin`.
  The admin user of the host is a member, and no component user is. The
  set-group-ID bit of the directories of the controller gives each new file the
  group. The controller writes its private key, also on a rotation, its token
  signing key and each vault key with mode 0640. Thus `osapi pki key get`,
  `osapi controller token generate` and `osapi controller join token create` run
  as the admin, without `sudo -u` (osapi-io/osapi#1985). A session that started
  before the admin joined the group does not have the group. The admin logs in
  again. `sg osapi-admin -c "<command>"` also works.
- The keys of NATS in its `nats-auth`, such as `operator.nk` and `account.nk`,
  stay 0600 with `osapi-nats`, because no admin command reads them. NATS makes
  the JetStream key at its first start, with mode 0640, in `jetstream`. The
  set-group-ID bit of that directory gives the key the group `osapi-admin`, so
  `osapi pki key get --name jetstream` runs with no root (osapi-io/osapi#2068).
- The private key of the agent is the exception to the 0640 rule. It stays 0600,
  because no admin command needs its private part. Its public files are 0640
  with `osapi-admin`, so `osapi pki key list` and `get` read them.
  [The agent's unit](#the-agents-unit) has the modes.
- root owns the binary and the units, with mode 0755 and 0644. Thus a component
  cannot change its own program or how it starts.
- The identity key of the NATS operator stays with NATS, or with the admin who
  made it. The controller gets only the signing keys of the join and of the
  revocation.
- `ConfigurationDirectory=` stays read-only for the service. Thus each file that
  a component writes while it runs, such as a key that it makes or a store, is
  under `StateDirectory=`. For the controller, the file is in `ReadWritePaths=`.

The pages `operate/nats.md`, `operate/controller.md` and `operate/join.md` of
the osapi docs give the user, the files and the unit of each component. The lab
follows those pages, and does not make rules of its own.

## Checks

**The matcher decides, and the tests attack it.** The broker matches a request
with one matcher in Go. `behavior validate` and `just test` run probes against
that same matcher for each call. They run the real argument vector, which must
match, and these, which must not:

- an extra argument
- an option in a variable part
- `;`, `|` and a newline
- `../`
- a value that is longer than the bound
- each literal with one character changed

A probe that matches is a finding, and the run fails on it. `--json` names the
behavior, the call and the probe:

```json
{"behavior": "service", "call": "systemctl start", "rule": "probe-passed",
 "probe": "extra-argument",
 "message": "an extra argument matches the declared call"}
```

There is no copy of a matcher to differ from: the tests and the broker run the
same code.

**The write examples run as `osapi` in CI.** The integration job of CI runs
`osapi install --agent` with each behavior enabled. It starts the agent with
`systemctl` under the real `osapi-agent.service`, with the broker on its socket.
A GitHub runner has systemd, so the agent and each transient unit run in the
same sandbox as on a host. Then the job runs each write example of the
integration tests. CI no longer runs them as root, and no longer runs the agent
outside the unit. Thus a call that the broker refuses, or that the sandbox of
its unit stops, fails in CI, not first on a host.

The same run fails these cases:

- a call that breaks [the rule](#the-rule)
- a program on the denylist that is not in a privileged step or marked
  `RootEquivalent()`
- a declared read path that the agent writes

**The fake host checks each call.** A behavior test fails when a method runs, as
root, a command line that no declared call matches. It fails when a read makes a
privileged call that is not a read step. It also fails when a method writes a
path that only root can write, outside a privileged step. Likewise it fails when
a method runs a program that only root can run there. Thus the declaration and
the code cannot become different.

The tests also find a read that only root can do, and a program that does not go
through `h.Exec`:

- The fake host fails a read, as the agent, of a file that only root can read
  (osapi-io/osapi#2247). `RootOnlyReads` in `internal/behavior` names these
  files. It has `/etc/shadow` and `/etc/gshadow` and their backups,
  `/etc/sudoers` and `/etc/sudoers.d`, and the private host keys of SSH
  (`/etc/ssh/ssh_host_*_key`). It also has `/etc/ssl/private` and each path
  under `/root`. The model of
  [the policy of the agent](#the-policy-of-the-agent) uses the same list, so the
  two cannot become different. A read inside a step runs as root and passes. The
  fix is a [read step](#read-steps).
- A read of a gohai collector passes only when the collector declares it with
  `collector.NeedsPrivilege`, and reads it only when it can. The users collector
  declares `/etc/shadow`, and the ssh collector declares the `authorized_keys`
  of other users. `collectors.Spec` reads the declaration from the list of
  gohai.
- `TestEachProgramRunsThroughHExec`, in `internal/behaviors/all`, fails a
  behavior package that imports `os/exec` or `internal/exec`
  (osapi-io/osapi#2248). It also fails a package that calls `syscall.Exec`,
  `syscall.ForkExec`, `syscall.StartProcess`, `unix.Exec` or `os.StartProcess`.
  The fake host sees only the programs that go through `h.Exec`, so the `runs`
  check cannot find a program that goes around it. No provider does it:
  `git grep -l '"os/exec"' -- internal/behaviors ':!*_test.go'` finds no file.
  The test keeps it so.

The two checks are rules of `TestChecks`, `reads` and `exec`. Thus
`behavior validate --help` prints each with its fix. The fix is to do the work
in Go as the agent, such as the ICMP socket in place of `ping`. Else, declare a
call or a step with its `Needs`. `behavior validate` itself does not run them,
because it reads only the definitions in the binary, as the Extensions term of
`spec get` says. A read of a file and the run of a program are in the code of a
provider, and only the tests run that code.

**Preflight** checks, when the agent starts, that it has no other path to root
than the broker. These fail the start:

- The agent is in a [group that gives root](#groups-that-give-root).
- The agent has a capability, or its bounding set is not empty, or `NoNewPrivs`
  in `/proc/self/status` is 0.

Preflight does not run `sudo`. The unit has `NoNewPrivileges=yes`, so no sudo
rule can give the agent root, and `sudo -n -l` fails in the unit for each user.
The lab checks from a login shell of the `osapi` user that it has no sudo rule.

These give a warning, and the agent starts:

- The broker does not answer on its socket. Each operation that needs root fails
  until it does.
- The broker has different declarations from the agent. The agent must restart.
- The agent is in a group that no enabled behavior declares.

The checks fail the start only when the agent runs as the `osapi` user, as its
unit runs it. `osapi agent start` that a person runs as another user, for a
test, gets the same findings as warnings.

### Verify one behavior on a host

The checks above use a fake host. Only a real host shows the sandbox of the
agent's unit, the units of the broker and the security module. These runs put
each write example on a real host, as the agent runs it:

- The integration job of CI, on its Ubuntu runner, as the checks above tell. It
  runs on each push to main, and on a pull request only with the `integration`
  label.
- The job `vm` of the same workflow (osapi-io/osapi#2252). It starts a VM of
  Fedora, openSUSE, Ubuntu 24.04 and Debian 13 under KVM, from pinned cloud
  images. On Fedora and openSUSE, `osapi install` puts NATS, the controller and
  the agent on the VM. On Ubuntu and Debian, only the agent is on the VM. NATS
  and the controller are on the runner, as on the hub of the lab. A netplan
  change can cut an agent off only from a NATS on a different host. The CLI
  client runs the suite against each VM. The job fails when SELinux or AppArmor
  does not enforce, before the suite and after it. It prints each denial with
  its count. On Ubuntu and Debian, it also fails when a netplan scenario does
  not pass or skips, because no other system of CI runs them.
- `just int` in the lab, on each VM. AppArmor enforces on `ubuntu-1`, `debian-1`
  and `debian-lts`, and SELinux enforces on `fedora-1` and `opensuse-1`
  ([osapi-lab](../osapi-lab/README.md#checks-on-each-vm)).

The faults of osapi-io/osapi#1943 showed first in the lab. SELinux refused the
mounts over the shadow files, and it denied `ping` the files of the broker. On
openSUSE, systemd 257 closed the connection when the broker gave it a pipe. CI
had no SELinux host and no openSUSE host, so it could not find them. Also, a run
does not give the author of one behavior a short answer. A failure is a test
failure of the whole suite, not the declaration that the behavior does not have.

Verify gives that short answer. `internal/behavior/verify` runs the reads and
the write examples of one behavior, and makes the report. It runs them with the
commands of the CLI, as a person runs them. Two callers run it, so they give the
same report:

- `osapi dsl behavior verify --name <name>` (osapi-io/osapi#2253), for the
  author of a behavior who has no checkout. It runs on the host of an agent.
- The integration suite, with `OSAPI_INTEGRATION_BEHAVIOR=<name>`
  (osapi-io/osapi#2251). Each subtest starts with the name of its behavior, such
  as `sysctl update`. The suite also runs the refusals of the behavior, and a
  name of no behavior fails the suite. `BehaviorSmokeSuite` prints the report at
  the end, as `--json` of the command prints it.

The run has three parts:

1. Each read that names no item.
2. Each example of a read that names an item. A call of the example before it,
   with `After`, runs first, and only when the run has writes.
3. Each write example. The run deletes the item of the example first. Then it
   uploads the objects of `Stored` and runs the calls of `After`. The example
   must give the `changed` of its output, and a second run must give
   `changed: false`. Then each read back of the example must answer its want.
   After the example, the run deletes each item and object that the example
   made, also when the example failed or the run was interrupted. A behavior
   with no `delete` gets its item back through `get` and `update`. After an
   interrupt, the run starts no new read or example. The cleanup of the example
   ends, and the waits of the reads back and of a pending job stop.

An object and the name of a host get the prefix of the run. The runs of one
controller share its Object Store. Also, the controller gives no work to a host
that has the name of another host.

The report has the shape of a validation, with one problem for each piece of
evidence:

```json
{"behavior": "sysctl", "target": "web-01", "records": "on this host with sudo",
 "examples": 9, "valid": false,
 "problems": [{"example": "sysctl update A managed parameter", "rule": "recorded",
   "message": "audit: type=1400 : apparmor=\"DENIED\" operation=\"open\" ...",
   "fix": "Declare the collector read, the program or the label of the record."}],
 "fixes": {"recorded": "Declare the collector read, the program or the label of the record."}}
```

`target` is the hostname of the agent that has the machine ID of the target.
`examples` is the count of the reads and the examples that ran. `records` tells
where the run read the records of the policy, or why it could not. The rule of a
problem tells what the evidence points to:

| Rule           | Evidence                                                           | Where the run reads it                                                                                                            | The fix                                                                        |
| -------------- | ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `refused`      | A root step that the broker refused                                | the chain of the job, with `osapi client job get`                                                                                 | the call or the step that the reason names                                     |
| `not-declared` | A write of a path that the step does not declare                   | the error of the root step                                                                                                        | the path with `Writes`                                                         |
| `unit-failed`  | A call or a step whose unit failed, such as exit 226 (`NAMESPACE`) | the error of the root step                                                                                                        | a path for `Reads` or `Writes`, a capability for `Needs`, or a label of `/etc` |
| `recorded`     | A denial of the policy of the agent, during the example            | `ausearch -m AVC,USER_AVC` for `osapi_agent_t` on SELinux, and `journalctl -k` for the `osapi-agent` profile on AppArmor, as root | a collector read, a program or a label that has no declaration                 |
| `failed`       | A failure whose error names no declaration                         | the output of the command, or the read back                                                                                       | none: the message tells what failed                                            |
| `interrupted`  | An interrupt, such as Ctrl-C or a SIGTERM, stopped the run         | the context of the command                                                                                                        | none: run verify again                                                         |

The SELinux VMs are in the job, not on a self-hosted runner, because the
repository is public. A self-hosted runner runs the code of a pull request on a
machine of the owner. A container cannot run them, because SELinux is in the
kernel of the host, and the runner is Ubuntu.

The two policies enforce (osapi-io/osapi#2079). Thus a record of the policy is a
denial, and the example fails.

Verify adds no route and no change of state of its own. Each command of the run
is a request of the API. Thus the audit log has an entry for it, and the trace
has its spans, as for each other request. The command writes no audit entry of
its own (`NoAudit`), because each change that it makes has its entry. The read
of the records of the policy changes nothing.

The command runs on the host of an agent:

```sh
osapi dsl behavior verify --name sysctl --json
```

- `--name` is required. A missing name is a usage error, exit 2. `-j, --json`
  comes from the root.
- The command reads the machine ID of this host through gohai, and finds the
  agent that has it in `osapi client agent list`. The target of each command is
  that machine ID. Thus an example of `hostname`, which renames the host, does
  not lose its target.
- Each command is a command of the binary that runs, with the `-f` of the
  command. The command reads that config, also when the file is not there, as
  `osapi cluster apply` does. Each other command of `osapi dsl` reads no config.
- The command reads the records of the policy on this host as root, with
  `sudo -n` when the user is not root.
- It exits 0 when the report is valid, and 1 with the report when it has a
  problem. An interrupted run is not valid, also when each example that ran
  passed. Its report has the problem `the run was interrupted`, with the rule
  `interrupted`. Thus it exits 1.

The command has the root span `behavior.verify`, with `osapi.behavior`,
`osapi.verify.examples` and `osapi.verify.problems`. Each command that it runs
has the child span `behavior.verify.command`, with the words of the command
before its flags in `osapi.command`, and `osapi.exit_code`. The flags carry the
values of an input, so the span does not have them. A secret goes on the
standard input of the command, not in a flag. A command that does not start, or
that exits with a code that is not 0, marks its span failed. Each command is a
process with a trace of its own, as each client command has. The read of the
records of the policy has the child span `behavior.verify.records`, with
`osapi.records.from`, where the run read them, and `osapi.records.count`. A read
that fails marks the span failed.

The suite reads the records of the policy as root on the target. It reads them
on its own host for the server of the suite. Against a deployment, it reads them
through `OSAPI_INTEGRATION_HOST_SHELL`, such as the `ssh` of the lab.

The command verifies the behaviors that are in the binary. An extension behavior
gets the command as a built-in behavior does, when extensions come
(osapi-io/osapi#1064, [Later parts](extensions.md#later-parts)).

## Who may call a privileged write

A write that can reach root, or that makes a trust decision for the host, is
`.AdminOnly()`. Such a write is one of these:

- each write and action of a behavior with a declared call or a privileged step,
  also through a behavior that it uses
- each write of the trust store of the certificate behavior
- each write of docker and image

The unit of admin only is the permission, not the method. In osapi today,
`authtoken.AdminOnly(p)` is true when a method that needs `p` is marked.
`authtoken.Check` fails with "`<permission>` is AdminOnly on `<a>` but not on
`<b>`" when the methods of one permission do not agree. Thus each write method
of sysctl shares `sysctl:write`, and when one of them reaches root, the whole
permission is admin only.

Each action of a behavior shares `<behavior>:execute`. Thus one action that
reaches root makes each action of the behavior admin only. The exception is an
action that reaches root and has a verb of its own with `.PermitAs`.

`.AdminOnly()` means what it means in osapi today: no built-in role but `admin`
grants the permission. It does not stop an explicit grant.
`authtoken.RolePermissions` leaves an admin-only permission out of `operator`,
`automation` and `read`. `authtoken.ResolvePermissions` gives a custom role and
the direct permissions of a token each permission that they name, admin only or
not. The design keeps both paths, and makes the explicit grant visible:

- `osapi controller role get` and `role list` mark each admin-only permission of
  a custom role as a privileged grant. `behavior get` marks each admin-only
  method.
- The controller writes an audit entry when it loads a custom role that names an
  admin-only permission. It also writes one when it issues a token with an
  admin-only direct permission. The entry names the role or the token and the
  permission.
- `behavior validate` and the tests of `authtoken` cover both paths: a built-in
  role without the permission, and a custom role and a token with it.

A read step does not make a read admin only. It returns only fields that hold no
secret, so the read permission is enough.

After the build:

| Built-in role | What it loses                                                                                                                                                                         |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `automation`  | each `write` permission that needs root, such as `file:write`, `package:write`, `sysctl:write`, `service:write`, `certificate:write`, `ntp:write`, `interface:write` and `user:write` |
| `operator`    | each `execute` permission of an action that needs root, such as a reboot of `power` and a signal of `process`. It keeps each read, `job:write` and the actions that need no root      |
| `read`        | nothing                                                                                                                                                                               |

A deployment that wants a role other than `admin` to change hosts gives the
permission back in one of two ways:

- **A custom role** in `controller.api.security.roles` that names each
  permission. A custom role with the name of a built-in role replaces it, so a
  custom `automation` can name `package:write`. The audit log shows the grant.
- **`.NotAdminOnly("<reason>")`** on the permission, in the code of osapi. Each
  method that uses the permission carries the same mark and reason, and
  `authtoken.Check` keeps refusing a mix of marks. This gives the permission
  back to the built-in roles on each deployment. `behavior get` and the docs
  page of the behavior print the reason. `behavior validate` fails a write that
  reaches root and has neither `.AdminOnly()` nor a reason. Thus a person
  decides each exception, and the decision is in the declaration, not in a
  review.

The role table and the admin-only permissions are in
[Permissions](permissions.md).

## Command exec and docker exec

**Off by default.** The agent refuses each command exec, command shell and
docker exec job unless the enabled list of the broker names `command`. The agent
makes the check, so a forged NATS message is refused too, not only an API call.
When the list names it, a command runs as root, and each operation is a root
shell for a job sender.

Docker exec is the `exec` action of the `docker` behavior (osapi-io/osapi#994).
Its permission is `docker:exec`, from `.PermitAs(types.VerbExec)`, and only the
admin role gets it (osapi-io/osapi#1136). It runs `docker exec` through a
privileged step that builds the arguments from its typed input, marked
`RootEquivalent()`.

A missing typed operation becomes its own behavior. It is validated and safe to
run twice, so it is a better answer than command exec.

### Command exec through the broker

osapi-io/osapi#2244 built this, the design of osapi-io/osapi#1910. A command
that a caller names runs as root, in the privileged step `run` of the `command`
behavior. It runs only on a host where the admin enabled `command`. The enabled
list is the one opt-in. The config has no key for it.

A command never runs as `osapi`. The agent reads its key and its NATS
credentials as `osapi`, so a command as `osapi` can act as the agent. That needs
the same opt-in as root.

A command gets to a host in these steps:

1. The admin enables the behavior on the host, as root, with
   `sudo osapi agent privileged enable --name command`.
   `osapi install --agent --privileged command` does the same at the install.
2. A caller with `command:execute` runs `osapi client node command exec`. A
   caller with `command:shell` runs `osapi client node command shell`. The two
   permissions do not change, and only the `admin` role has them.
3. The agent reads the enabled list through `host.Host.CommandEnabled`. When the
   list does not name `command`, the agent refuses the job with
   `host.ErrCommandDisabled`, and the error names the command of step 1.
4. The method sends the step `run` to the broker with `host.Escalate`. `exec`
   sends the program and its arguments. `shell` sends `/bin/sh`, `-c` and the
   command line.
5. The broker checks the peer, the enabled list and the input again. Then it
   runs the step as root, in a transient unit. The step runs the program with
   `RunCmdFull`, in the directory and with the timeout of the input.

The answer has the standard output, the standard error, the exit code and the
duration. A program that exits with a code other than 0 is a result, not an
error. The broker refuses the step on a host where `command` is not enabled,
also when a taken-over agent sends it.

The agent reads the enabled list at each call, not at its start. `enable`
restarts the agent only when the groups change, and `command` adds no group.
Thus an enable has an effect at the next job.

#### The step

| Field     | Check                                                 | The record has             |
| --------- | ----------------------------------------------------- | -------------------------- |
| `program` | `Arg`: a name or a path, with no space, not `-` first | the value                  |
| `args`    | `Data`, which checks each argument                    | the length and the SHA-256 |
| `cwd`     | `Arg`: an absolute path, or empty                     | the value                  |
| `timeout` | `Arg`: 0 to 300 seconds                               | the value                  |

`args` is data, as the command of docker exec is. An argument can be any text,
also a secret, and the API request of command exec has no standard input. Thus
these records have only the length and the SHA-256 of the arguments:

- the journal entry of the broker
- the chain record
- the audit entry of the API request
- the answer of `job get` and `job list`

The command line of `shell` is data too. The program of `exec` is a name, and
each record has it. Thus no record keeps the whole command, only its hash. A
person who must prove which command ran compares its SHA-256 with the hash in a
record.

The fields `args` of `exec` and `command` of `shell` have the tag
`audit:"digest"`, which `command.KnownTags` has. The summary of an audit entry
finds the tagged fields by the method and the route of the request, from
`behavior.DigestFields()`. It replaces the value of each with its length and
SHA-256. It does not find them by the name, because `command` of `exec` is the
program, which the summary keeps.

The job endpoint does the same for the operation of a job in its answer, because
`job:read` is in the `read` role. It finds the fields by the operation of the
job. The job in NATS has the arguments, because the agent runs them. A tagged
field is never an attribute of a span: the tag rule refuses one. Thus the span
of the method has no command line of `shell`.

The input of a step has at most 64 KiB of JSON (`MaxStepInput`), and `Data`
checks each argument, not their sum. `json.Marshal` writes each `<`, `>` and `&`
as 6 bytes. Thus each field of the input has a limit on its JSON, as
`json.Marshal` writes it, with the rule `jsonmax=N`. The API refuses a larger
request with 400, before it reaches the broker:

| Field                                     | Its JSON at most |
| ----------------------------------------- | ---------------- |
| `args` of `exec`, `command` of `shell`    | 55 KiB           |
| `command` of `exec`, `cwd` of each method | 4 KiB            |

The sum stays under 64 KiB, with the names of the fields and the timeout. Thus a
script of 70 KiB that `shell` runs gets a 400.
`features/command/command-execution.md` and the description of each field give
the limits.

The step is `RootEquivalent()`, with `Runs(behavior.AnyProgram)`. Its unit has
these settings:

- each capability in its bounding set.
- `ProtectSystem`, `ProtectHome`, `ProtectKernelTunables`,
  `ProtectKernelModules`, `ProtectClock`, `PrivateDevices` and `NoNewPrivileges`
  relaxed. These are each setting that a behavior can relax.
- `PrivateTmp=yes`, `ProtectControlGroups=yes` and the four address families of
  `RestrictAddressFamilies=`, which no behavior can relax. The DSL gets no new
  `Relax` for them until a command needs one, with its reason.
- `RuntimeMaxSec=` of 310 seconds. The input permits 300 seconds, so the timeout
  of the command stops it first.

Thus a command sees its own `/tmp`, not the `/tmp` of the host. It cannot write
a cgroup, and it cannot open a packet socket, so `tcpdump` fails. Its directory
is `/` when `cwd` is empty. Its environment is `HOME=/tmp` and the `PATH` that
systemd gives a service, not the environment of the agent. When the command
exits, systemd stops its unit, and ends each process that the command started,
also a process in the background. To keep a process, start it in a unit of its
own, such as with `systemd-run`.

The broker keeps 1 MiB of the standard output of the unit, and the step writes
its result there as JSON. The JSON of 1 MiB of output is more than 1 MiB. Then
the broker stops the unit, and the step fails. Thus the step keeps each stream
short enough that its JSON fits. It adds the line
`[N more bytes of output not kept]`, as `internal/exec` does. The count has each
byte that the command wrote and the answer does not keep. The step of docker
exec uses the same `privileged.Fit` (osapi-io/osapi#2242). The JSON of the two
streams stays under `privileged.MaxOutput`, less 4 KiB for the other fields.
Each stream gets half, and the room that the other stream does not use.

#### Docker exec

The agent refuses docker exec, and a docker create with a command or a bind
mount, unless the enabled list names `command`. It reads the list as for command
exec. Thus one opt-in permits each command that a caller names. An admin who
enables `docker` to start and stop containers does not also permit a root shell.
The refusal is `host.ErrCommandDisabled`, as for command exec.

The command of docker exec and of docker create has the tag `audit:"digest"`
too. The audit entry of the request keeps only the length and the SHA-256 of its
JSON, as the journal of the broker does. The answers of `job get` and `job list`
do the same.

#### The records of a command

| Record                          | Where          | What it has                                                                                                                                                   |
| ------------------------------- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| the audit entry                 | the controller | the user, `PostNodeCommandExec` or `PostNodeCommandShell`, the target, the request with the length and the SHA-256 of the arguments, the job ID and the chain |
| the answer of `job get`         | the controller | the operation of the job, with the length and the SHA-256 of the arguments                                                                                    |
| the root step in the chain      | the job        | the step `run` of `command`, with the program and the directory, the result and the duration                                                                  |
| the journal entry of the broker | the host       | `OSAPI_BEHAVIOR=command`, the step, the input with the length and the SHA-256 of `args`, the result, the unit, the job ID, the user and the trace             |
| the journal entry of an enable  | the host       | the identifier `osapi-privileged`, the behaviors that `enable` or `disable` adds or removes, the result and `SUDO_USER`                                       |
| the audit entry of an enable    | the host       | `agent.privileged.enable` or `agent.privileged.disable`, from `audit.RecordLocal`, with the behaviors and the result                                          |

A job that the agent refuses has its audit entry and no root step. A request
that the broker refuses is a failed root step, with its journal entry.

The enable of `command` is the only opt-in of a root command. Thus
`osapi agent privileged enable` and `disable` write an audit entry and a journal
entry, and make a root span ([Enabled behaviors](#enabled-behaviors)). The host
has no connection to the audit log of the controller (osapi-io/osapi#1552), so
the journal entry is the record that the host keeps. The span has the behaviors
that the command adds or removes, and no secret. Each command starts the tracer
through a `Tracer` in its `Deps`, as `agent start` does with
`agentcmd.Deps.Tracer`. A tracer that does not start is a warning.

The spans are those of each step: `behavior.command.exec` or
`behavior.command.shell`, then `privileged step`, `privileged serve` and
`privileged unit` ([The spans of the broker](#the-spans-of-the-broker)). No span
has an argument.

Rows of the test of the audit middleware, in `internal/controller/api`, check
the records of the controller. They send `exec` and `shell` through their
routes, with a marker in the arguments, and fail when the audit entry has the
marker. A row of the test of `job list` keeps only the digest. The integration
test of command exec reads the journal entry of its job with
`journalctl OSAPI_JOB_ID=<job>`, and fails on the marker too. It also disables
`command`, and checks the refusal.

#### What a user learns without the source

- `osapi dsl behavior privileges get --name command` prints the step, its unit
  and `root_equivalent: true`. The reference page of the behavior says that it
  is root equivalent.

- The docs page `features/command/command-execution.md` tells the opt-in with
  `privileged enable`, in place of the config key. It also tells what a command
  cannot see in its unit.

- The config reference has no `agent.command.enabled`, because the binary writes
  it.

- The `osapi-operations` skill names `privileged enable --name command` in
  `references/join.md`, and the `osapi` skill names the refusal and its fix in
  `references/errors.md`.

- These four commands give the length and the SHA-256 in place of the arguments
  of `exec` and `shell`:

  - `osapi client job get` and `job list`
  - `osapi client audit get` and `audit list`

  `command-execution.md` tells it. The description of each of the four commands
  says it, so their reference pages, which the binary writes, say it too. The
  `osapi` skill says it in `references/endpoints.md`, where it names `job get`.

#### The tests

CI and the lab install the agent with each behavior enabled. Thus the write
tests run command exec and command shell as root in each run.
`osapi agent start` ignores a key that osapi does not know, such as an old
`agent.command.enabled`. `osapi config validate` refuses it
(osapi-io/osapi#2243).

A test of the runner refuses a job on a host whose list does not name `command`,
and the error names the enable command. A test of the step runs in `/` by
default. For 2 MiB of output, it gives a result with the line of the bytes not
kept. A test of the agent host reads the list at each call.

## Skills

The build-a-behavior skill asks first whether a write needs root. If it does,
the skill declares a call or a privileged step, never a root call in the code
alone. It reads [the rule](#the-rule) through the DSL commands, and runs
`behavior validate --json` until it reports nothing.

The dev skill `break-a-behavior` (osapi-io/osapi#1909) attacks the declarations
of one behavior, as a taken-over agent would. It has the shape of the other dev
skills. Its files are in
`internal/skills/resources/dev-skills/break-a-behavior/`, and
`osapi skill get --name break-a-behavior` serves it.
`.claude/skills/break-a-behavior/SKILL.md` in osapi points to that command.

The skill reads `osapi dsl behavior privileges get --name <name> --json` for
each platform. For each declared call, it looks for arguments that the matcher
accepts, but that make root do more than the call is for. It tries these:

- a value of a class that names a different file or unit
- a literal that the program reads as an option
- a path in `Reads` that the `osapi` user can change

For each privileged step, it looks for an input that passes the `Arg` patterns
and `Refuses`, and still gives root. An example is a kernel parameter that runs
a program. It attacks a `RootEquivalent()` declaration only through its
`Refuses`. The skill needs no host. The broker and the tests run one matcher,
and the fake host runs a step in the process, through the guard
([Privileged steps](#privileged-steps)).

Each way past becomes a check that fails first, then a fix of the declaration:

- A way that each call or each step can have becomes a new probe of
  `RootCall.Probes()`, or of the input probes of the fake host. Thus `validate`
  and the tests find it in each behavior.
- A way that only one behavior has becomes a `.Fails` refusal of its method.

A way past is a security finding. Thus the skill writes it in a private draft
advisory on osapi. The fix goes against the advisory, not in a public issue or a
pull request that names it ([Tracking](../../CONSTITUTION.md#tracking)).

Evals test the skill, as for build-a-behavior. Two evals plant a declaration
that the probes and the tests do not find. One puts `set-ntp` beside
`set-timezone` in the call of `timedatectl`. The other removes `libvirt` from
the groups that give root. An eval passes when the session adds a check that
fails on the plant. The build-a-behavior skill sends an agent to
`break-a-behavior` after `validate` passes for a behavior with a call or a step.
When the skill is built, it runs one time over each behavior that declares a
call or a step.

## Not planned yet

A confined SELinux domain and AppArmor profile for each call of the broker, not
only for the agent. It is a decision, osapi-io/osapi#2074.

## Order of work

01. Done: preflight ran one `sudo -n -l` and gave warnings, not a refusal (osapi
    #693, #694). Then osapi-io/osapi#1943 removes that check, because sudo
    cannot give root to a unit with `NoNewPrivileges=yes`. The preflight checks
    the groups, the capabilities and the broker instead.
02. Done: command exec and docker exec off by default. Since
    osapi-io/osapi#2244, the opt-in is the enabled list.
03. Done, in osapi-io/osapi#1943 (osapi-io/osapi#1907): the root broker, the
    declared calls, the privileged steps and the read steps, and the enabled
    list. The same work has the agent's unit, the install, the preflight and
    `privileges get`. It also has `.AdminOnly()` for each write that can reach
    root, and the integration write examples as `osapi` under the real units in
    CI. The sections of this page describe them.
04. Done: gohai says what each collector needs privilege for
    (osapi-io/gohai#817, released in gohai v1.22.0). The agent reads it to add
    the warnings of a read.
05. Done in osapi-io/osapi#1945: a user for the NATS server and the controller,
    and the install of NATS and the controller. The same work has the defaults
    under `/var/lib/osapi`, and the pages of each component in the osapi docs.
    Done in fix-round 1: the `no access` rows and `agent.epub` of `pki key list`
    and `pki key get` (osapi-io/osapi#1986). Done in osapi-io/osapi#2078: the
    admin reads of the keys of NATS and the controller (osapi-io/osapi#1985).
    Done in fix-round 8: a rotation of the certificate that NATS does itself
    (osapi-io/osapi#1984, osapi-io/osapi#2259).
06. Done in osapi-io/osapi#1943: `operate/secure/least-privilege.md`, the docs
    page for the privileges of the agent. Build now: move the privilege part of
    `architecture/security.md` into it (osapi-io/osapi#1908).
07. Done in osapi-lab: each agent of the lab runs as `osapi` with the broker
    (osapi-io/osapi-lab#115). NATS and the controller run as their own users on
    `controller-1` (osapi-io/osapi-lab#159), as
    [osapi-lab](../osapi-lab/README.md#each-component-as-its-own-user)
    describes.
08. Done in osapi-io/osapi#1909: the `break-a-behavior` skill, as
    [Skills](#skills) tells.
09. Done in osapi-io/osapi#2244: command exec through the broker, as
    [Command exec through the broker](#command-exec-through-the-broker) has it.
    Docker exec is one (osapi-io/osapi#994).
10. Done in osapi-io/osapi#2045 and osapi-io/osapi#2079:
    [the policy of the agent](#the-policy-of-the-agent), which enforces after a
    clean run in the lab.
11. Done for osapi-io/osapi#1959: the checks of a read and of a program in
    [Checks](#checks) (osapi-io/osapi#2247, osapi-io/osapi#2248), and the text
    of [the rule](#the-rule) (osapi-io/osapi#2249, osapi-io/osapi#2250).
12. Done in osapi-io/osapi#2251 and osapi-io/osapi#2253: verify one behavior in
    the integration suite, and with `osapi dsl behavior verify`.
    [Verify one behavior on a host](#verify-one-behavior-on-a-host) tells how.
    The SELinux VMs in CI are from osapi-io/osapi#2252.

Two problems found during this work are fixed. The agent no longer replaces a
key that it cannot read (osapi #695). `osapi client agent delete` removes the
key of an enrolled agent (osapi #696). It is now
`osapi client admission revoke`.

## Where this connects

[Running commands](exec.md) tells what runs a command. [Behaviors](behaviors.md)
has the declarations that the calls and steps join.
[Built-in behaviors](built-in-behaviors.md) has the decisions of each behavior
that osapi ships. [Agent identity](agent-identity.md) tells which messages the
controller believes. That is a different question from what the agent can do.
[osapi-lab](../osapi-lab/README.md) runs each component as its own user, as this
page says.

______________________________________________________________________

Written from `internal/agent/preflight.go`, `internal/exec/`,
`internal/privileged/` and `internal/initsys/` in osapi-io/osapi#1943 (not on
main yet). Also written from `internal/behaviors/sysctl/`, the declarations
under `internal/behaviors/`, `cmd/root.go` (`skipConfigCmds`),
`docs/docs/sidebar/operate/secure/least-privilege.md`,
`docs/docs/sidebar/operate/join.md` and a by-hand run on the lab's debian-1. The
section [A user for each component](#a-user-for-each-component) is written from
`internal/behaviors/install/`, `internal/cli/commands/installcmd/`,
`internal/initsys/` and `internal/config/selfsigned.go` in osapi-io/osapi#1946.
The checks of osapi-io/osapi#1959, osapi-io/osapi#2114 and osapi-io/osapi#1909
are written from `internal/behavior/behaviortest/`,
`internal/behavior/checks.go`, `internal/securitypolicy/`,
`internal/privileged/`, `test/integration/behavior_test.go` and
`.github/workflows/go-int.yml` at osapi 762741d524.
