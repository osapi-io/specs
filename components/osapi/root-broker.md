# The root broker

The root broker runs each declared call and each privileged step of a behavior
as root, for the agent. [Privileges](privileges.md) has the rules for what a
behavior declares, and for the behaviors that the admin enables.

Nothing gets root outside the broker
([ADR 0008](../../adr/0008-root-broker.md)). The broker is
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
ExecStart=/usr/local/bin/osapi agent privileged serve --runtime 5m --managedfile-staging /var/lib/osapi/agent/staging
StandardInput=socket
StandardOutput=socket
StandardError=journal
RuntimeDirectory=osapi/privileged/%i
RuntimeDirectoryMode=0700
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
  Its unit gives it two settings, which the install writes from the config of
  the agent: `--runtime`, which is `agent.broker.runtime`, and
  `--managedfile-staging`, which is `behaviors.managedfile.staging`. The second
  flag is the flag of the agent for the same key, bound to viper
  ([ADR 0048](../../adr/0048-defaults-in-flags.md)). The broker refuses a
  runtime that is not a duration above zero, and a staging directory that the
  setting refuses.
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
  [Enabled behaviors](privileges.md#enabled-behaviors) has the list.
- It finds the call or the step only among what the requester grants. These are
  its own calls and steps, and those that it gets from the behaviors that it
  requires. It refuses each other call and step.
- It matches the argument vector of a call against the declared shape, argument
  by argument and segment by segment. It never joins the arguments with a space
  and never expands a glob. For a step, it decodes the input into the typed
  input of the step, and checks the patterns and the refusals of the step again.
- It runs the call or the step in a transient unit of its own. The sandbox of
  that unit has only what the call or the step declares.
  [The sandbox of a call](#the-sandbox-of-a-call) has the properties. The unit
  of a declared call also runs in an SELinux domain and an AppArmor profile of
  its own.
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

## The record of the broker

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

## The spans of the broker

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

## Who can reach the broker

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

## The sandbox of a call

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

The broker needs systemd 239 or later, the systemd of RHEL 8
([ADR 0018](../../adr/0018-systemd-239.md)). Thus each property of the unit has
a form that 239 takes. Version 248 of systemd added `truncate:`. Thus the broker
empties the output files, and `file:` writes from the start of each file.
systemd added `ProtectClock=` in version 245. In its place, the unit of a call
or a step has no `CAP_SYS_TIME` and no `CAP_WAKE_ALARM`. A filter fails each
system call that sets a clock, with `EPERM`.

`/run` is memory. While the unit runs, the broker checks the size of its two
output files every 100 ms. When they hold more than 1 MiB together, it stops the
unit, and the output is truncated, as a step reports it.

When the stop fails, the broker kills each process of the unit with SIGKILL. A
unit that systemd does not have ended already, and the stop and the kill take it
as stopped. Thus a tick just after the end of a unit does not fail a good run.
The unit has no `LimitFSIZE=`, because that limit applies to each file that the
program writes, such as a package that apt downloads.

The unit gets these properties:

| Property                                                  | Value                                                                                                                                                                                                                                                 |
| --------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `RuntimeMaxSec=`                                          | the runtime of the call or the step: `.MaxRuntime(d)`, or `--runtime`                                                                                                                                                                                 |
| `ProtectSystem=`                                          | `strict`, or `no` when the behavior has `Relaxes(ProtectSystem)`                                                                                                                                                                                      |
| `ReadWritePaths=-<dir>`                                   | the directory of each path in the `Writes` of the call or the step                                                                                                                                                                                    |
| `CapabilityBoundingSet=`                                  | only the capabilities in the `Needs` of the call or the step, else empty. Never `CAP_SYS_TIME` or `CAP_WAKE_ALARM`, unless the behavior, the call or the step relaxes `ProtectClock`                                                                  |
| `NoNewPrivileges=yes`                                     | unless a `RootEquivalent()` declaration relaxes it with `Relaxes(NoNewPrivileges)`                                                                                                                                                                    |
| `ProtectHome=`, `ProtectKernel*`                          | `yes`, unless the behavior relaxes it with `Relaxes(...)`                                                                                                                                                                                             |
| `PrivateTmp=yes`                                          | always                                                                                                                                                                                                                                                |
| `PrivateDevices=yes`                                      | unless the behavior relaxes it                                                                                                                                                                                                                        |
| `ProtectControlGroups=yes`                                | always                                                                                                                                                                                                                                                |
| `RestrictAddressFamilies=`                                | `AF_UNIX AF_NETLINK AF_INET AF_INET6`                                                                                                                                                                                                                 |
| `SystemCallFilter=~@clock`, `SystemCallErrorNumber=EPERM` | unless the behavior, the call or the step relaxes `ProtectClock`. A system call that sets a clock then fails with `EPERM`, and the process continues                                                                                                  |
| `Environment=`                                            | only `HOME=/tmp`: the unit starts with the environment of systemd, not of the agent. The home of root is closed, so a program such as `docker` reads its config in the private `/tmp`                                                                 |
| `TemporaryFileSystem=/etc:ro`                             | for a call that is not `RootEquivalent()` and does not open `/etc`: an empty, read-only `/etc`                                                                                                                                                        |
| `BindReadOnlyPaths=`                                      | for the same call: the files of `/etc` that each program reads, the config of its program, and each path under `/etc` that its `Reads` names                                                                                                          |
| `BindPaths=`                                              | for the same call: the directory of each path under `/etc` that its `Writes` names                                                                                                                                                                    |
| `InaccessiblePaths=`                                      | for a call that is not `RootEquivalent()`: `/root`, unless its `Writes` or `Reads` names it                                                                                                                                                           |
| `SELinuxContext=`, `AppArmorProfile=`                     | for each call and each step: its domain, and `-` and its profile. A call of a program with an SELinux domain of its own, such as `dnf`, gets no context ([The policy of a call and of a step](security-policy.md#the-policy-of-a-call-and-of-a-step)) |

The unit of a call runs as uid 0 with a small bounding set. A process with uid 0
still reads each file that root owns and that has the read bit of its owner. It
needs no capability. Thus the unit of a call that is not `RootEquivalent()` gets
an allowlist of `/etc`, not a list of the secrets
([ADR 0013](../../adr/0013-call-unit-allowlist.md)). `/etc` is an empty tmpfs,
and the unit binds into it only these paths:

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

A call runs its program, at the absolute path of the table of osapi, with the
matched arguments. A step runs
`osapi agent privileged run <behavior> <step> --managedfile-staging <dir>` with
the input on standard input. Thus the broker names the staging directory to the
step, and the request does not
([ADR 0067](../../adr/0067-a-large-file-goes-through-a-staged-copy.md)). That
command checks the input a third time, because it is a new process, and runs the
step.

A sandbox setting applies to one call or one step, for its run only. The cost of
a relaxed setting thus falls on one program that the behavior declares. It does
not fall on each process of the agent while the behavior is enabled. The costs:

| What a unit adds or relaxes                                                                                                                                                                                                                                                                                                                                                                                                                                         | The behaviors whose calls or steps have it                                                                                                                                                                                                                                                                                        | What that call or step can then do                                                  |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `ReadWritePaths=-<dir>`                                                                                                                                                                                                                                                                                                                                                                                                                                             | each behavior with a call or a step with `Writes`                                                                                                                                                                                                                                                                                 | write `<dir>`, which `ProtectSystem=strict` keeps read-only                         |
| `ProtectSystem=no`                                                                                                                                                                                                                                                                                                                                                                                                                                                  | command; directory; file; install `install`, `uninstall`; package                                                                                                                                                                                                                                                                 | write each file of the host                                                         |
| `ProtectKernelTunables=no`                                                                                                                                                                                                                                                                                                                                                                                                                                          | command; install `install`, `uninstall`; netconfig; sysctl                                                                                                                                                                                                                                                                        | write each file under `/proc/sys` and `/sys`                                        |
| `ProtectHome=no`                                                                                                                                                                                                                                                                                                                                                                                                                                                    | command; sshkey; user                                                                                                                                                                                                                                                                                                             | read and write the home of each user                                                |
| `ProtectKernelModules=no`                                                                                                                                                                                                                                                                                                                                                                                                                                           | command                                                                                                                                                                                                                                                                                                                           | load and remove a kernel module, which is root in the kernel                        |
| `PrivateDevices=no`                                                                                                                                                                                                                                                                                                                                                                                                                                                 | command; sysctl `reload`                                                                                                                                                                                                                                                                                                          | read and write each device node, each disk included                                 |
| `NoNewPrivileges=no`                                                                                                                                                                                                                                                                                                                                                                                                                                                | command; docker; install `install`, `uninstall`; package `dnf -y`, `zypper --non-interactive` on linux and suse; updates `dnf makecache`, `zypper --non-interactive` on linux and suse                                                                                                                                            | run a set-user-ID program, or change to a different SELinux domain, such as `rpm_t` |
| `ProtectClock` relaxed: no `@clock` filter, and `CAP_SYS_TIME` and `CAP_WAKE_ALARM`                                                                                                                                                                                                                                                                                                                                                                                 | command. ntp does not need it: chronyd sets the clock from its own unit                                                                                                                                                                                                                                                           | set the clock of the host, which breaks certificates and logs                       |
| `CAP_CHOWN`                                                                                                                                                                                                                                                                                                                                                                                                                                                         | certificate `write`; command; directory `make`; file `write`; group; install; managedfile `write`; netconfig `netplan apply`, `netplan generate`, `write`; ntp `confdir`, `write`; package; service `write`; sshkey `add`, `remove`; sysctl `write`; updates; user `add`, `change`, `password`, `remove`                          | change the owner of each file that it can write                                     |
| `CAP_FOWNER`                                                                                                                                                                                                                                                                                                                                                                                                                                                        | certificate `write`; command; directory `make`, `remove`; file `write`; group; install; managedfile `write`; netconfig `write`; ntp `write`; package; service `write`; sshkey `add`, `remove`; sysctl `write`; updates; user `add`, `change`, `password`, `remove`                                                                | change the mode of each file that it can write                                      |
| `CAP_DAC_OVERRIDE`                                                                                                                                                                                                                                                                                                                                                                                                                                                  | certificate `remove`, `write`; command; directory `make`, `remove`; file `remove`, `write`; group; install; managedfile; netconfig `remove`, `write`; ntp `confdir`, `remove`, `write`; package; service `remove`, `write`; sshkey `add`, `remove`; sysctl `remove`, `write`; updates; user `add`, `change`, `password`, `remove` | write a file that its mode does not let root write                                  |
| `CAP_DAC_READ_SEARCH`                                                                                                                                                                                                                                                                                                                                                                                                                                               | command; directory `stat`; file `sum`; install; netconfig `read`; sshkey `keys`; user `locked`                                                                                                                                                                                                                                    | read each file and list each directory that it can see                              |
| `CAP_AUDIT_WRITE`                                                                                                                                                                                                                                                                                                                                                                                                                                                   | command; install; user `add`, `change`, `password`, `remove`                                                                                                                                                                                                                                                                      | write a record to the audit log of the kernel                                       |
| `CAP_KILL`                                                                                                                                                                                                                                                                                                                                                                                                                                                          | command; package; process                                                                                                                                                                                                                                                                                                         | signal each process of the host                                                     |
| `CAP_NET_ADMIN`                                                                                                                                                                                                                                                                                                                                                                                                                                                     | command; install; netconfig `ip link`, `netplan apply` on debian; sysctl `apply`, `reload`                                                                                                                                                                                                                                        | change each interface, route and firewall rule                                      |
| `CAP_SYS_ADMIN`                                                                                                                                                                                                                                                                                                                                                                                                                                                     | command; install; sysctl `apply`, `reload`                                                                                                                                                                                                                                                                                        | most of root: mount, namespaces and many ioctls                                     |
| `CAP_SYS_PTRACE`                                                                                                                                                                                                                                                                                                                                                                                                                                                    | command; install; sysctl `reload`                                                                                                                                                                                                                                                                                                 | trace each process and read its memory                                              |
| `CAP_SYS_RAWIO`                                                                                                                                                                                                                                                                                                                                                                                                                                                     | command; install; sysctl `reload`                                                                                                                                                                                                                                                                                                 | read and write memory and devices directly                                          |
| `CAP_MAC_ADMIN`                                                                                                                                                                                                                                                                                                                                                                                                                                                     | command; install; sysctl `apply`, `reload`                                                                                                                                                                                                                                                                                        | change the SELinux or AppArmor policy of the host                                   |
| `CAP_SETUID`                                                                                                                                                                                                                                                                                                                                                                                                                                                        | command; package; updates `apt-get update` on debian                                                                                                                                                                                                                                                                              | change to each user of the host                                                     |
| `CAP_SETGID`                                                                                                                                                                                                                                                                                                                                                                                                                                                        | command; package; updates `apt-get update` on debian                                                                                                                                                                                                                                                                              | change to each group of the host                                                    |
| `CAP_FSETID`                                                                                                                                                                                                                                                                                                                                                                                                                                                        | command; directory `make`; install; package                                                                                                                                                                                                                                                                                       | keep a set-user-ID or set-group-ID bit on a file that it changes                    |
| `CAP_SETFCAP`                                                                                                                                                                                                                                                                                                                                                                                                                                                       | command; package                                                                                                                                                                                                                                                                                                                  | give a file capabilities                                                            |
| each other capability: `CAP_AUDIT_CONTROL`, `CAP_AUDIT_READ`, `CAP_BLOCK_SUSPEND`, `CAP_BPF`, `CAP_CHECKPOINT_RESTORE`, `CAP_IPC_LOCK`, `CAP_IPC_OWNER`, `CAP_LEASE`, `CAP_LINUX_IMMUTABLE`, `CAP_MAC_OVERRIDE`, `CAP_MKNOD`, `CAP_NET_BIND_SERVICE`, `CAP_NET_BROADCAST`, `CAP_NET_RAW`, `CAP_PERFMON`, `CAP_SETPCAP`, `CAP_SYSLOG`, `CAP_SYS_BOOT`, `CAP_SYS_CHROOT`, `CAP_SYS_MODULE`, `CAP_SYS_NICE`, `CAP_SYS_PACCT`, `CAP_SYS_RESOURCE`, `CAP_SYS_TTY_CONFIG` | command                                                                                                                                                                                                                                                                                                                           | each other power of root                                                            |

The second column names the behavior that declares the call or the step. A
behavior that uses another behavior, such as dns through netconfig, gets the
units of that behavior too. A name with steps or calls after it has the setting
only in those units. command is in each row
([The step](built-in-behaviors.md#the-step)).

No behavior can widen `RestrictAddressFamilies=`, relax `PrivateTmp=yes` or
relax `ProtectControlGroups=yes`.

A declared call names the files that its program writes itself, and the
capabilities that it needs, with `.Writes(...)` and `.Needs(...)`. An example is
`/run/systemd/network/*` and `CAP_CHOWN` for `netplan generate`. A program that
asks a daemon to write, as `systemctl` and `hostnamectl` do, writes nothing
itself, and its call declares `.WritesNothing()`. Each call declares
`.Writes(...)`, `.WritesNothing()` or `Relaxes(ProtectSystem)`, and
`behavior validate` refuses a call with none of them. The reason is that the
domain and the profile of the call let it write only what it declares. A write
step declares the same. A call of `Method.Root` has only its shape, so it writes
nothing. `ReadWritePaths=` takes a directory, not a glob. A step enforces the
glob of its `Writes` itself. The `-` before the path makes systemd skip a
directory that the host does not have, such as `/etc/chrony/sources.d` on a host
without chrony.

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

file and directory write the path that their caller names, in their write
allowlist ([Files](built-in-behaviors.md#files)). Their steps declare the
default of the allowlist as their `Writes`, such as `/etc/**`. Thus the unit
opens each tree of it with `ReadWritePaths=`, and keeps each other path
read-only. A file at a path of the allowlist, such as a unit of systemd, can be
root. Thus the steps are equal to root by design, and run in a broad domain
([A broad unit](security-policy.md#a-broad-unit)). Their limits are the enabled
list, `AdminOnly` on each of their writes, the allowlist and the deny list of
the broad domain.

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
`ProtectSystem`, and only a `RootEquivalent()` call may write each file with
`Writes("*")`. `behavior validate` refuses each other case. A unit cannot run as
a different user to keep `NoNewPrivileges` off, such as with `DynamicUser=yes`.
For the unit of a user that is not root, systemd sets `NoNewPrivileges=yes` when
the unit has a sandbox setting, such as `ProtectSystem=`.

`behavior validate` refuses a setting of `Relaxes(...)` that is not in the
table, and `Relaxes(ProtectSystem)` on a behavior with no `RootEquivalent()`
call or step. The page of each behavior names what its units relax.

### The unit over D-Bus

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
hold a call of the agent. When systemd does not answer a read of the state in 10
seconds, the broker reads the state again on the next tick. It does this until
the run ends. A systemd under a `daemon-reload` on a host with no free memory is
slow, and the unit still runs. When the broker cannot read the state of a unit
for another reason, the run fails and the broker releases the unit. Without the
release, the unit stays until the host restarts. A release of a unit that still
runs stops it in the middle.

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

The journal entry of the broker
([The record of the broker](#the-record-of-the-broker)) stays. It is the record
on the host, and the chain is the record in the controller.

## Where this connects

[Privileges](privileges.md) has the declarations that the broker matches, and
the enabled list. [D-Bus and polkit](dbus-and-polkit.md) tells why the broker
talks to systemd over D-Bus.
[The security policy of the agent](security-policy.md) has the SELinux module
that lets systemd make the mounts of a unit. It also has the domain and the
profile of each call and each step. [The audit trail](audit.md) and
[Observability](observability.md) have the records of the controller that the
journal entry and the spans join.

______________________________________________________________________

Written from `internal/privileged/` and `internal/initsys/initsys.go`, and the
output of `osapi dsl behavior privileges get` for each behavior on each
platform, at osapi 8d36835ac5.
