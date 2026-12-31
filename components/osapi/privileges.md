# Privileges

The agent runs as the `osapi` user. It never runs as root, and it never gets
root. It has no sudo rule, no capability and no set-user-ID program. A behavior
that needs root asks the [root broker](root-broker.md) to run one declared call
or one privileged step. The broker runs it only for a behavior that the admin
enabled on the host. It takes the declaration from its own binary, never from
the request. The NATS server and the controller run as users of their own, with
no root ([A user for each component](install.md#a-user-for-each-component)).

This page has the rules for what a behavior can do as root.
[The root broker](root-broker.md) runs the work in a sandbox.
[The security policy of the agent](security-policy.md) limits what the agent
itself reads and runs.

## Who the design protects against

Two attackers, and the design makes a different promise to each.

**A job sender** holds an API token or NATS credentials. The sender can only
queue jobs. The agent validates each job before it acts, so the sender can do
what the enabled behaviors allow and nothing more.

The sender can get more on a host where the admin enabled `command`. Command
exec then runs what the job says, as root, through a privileged step that is
`RootEquivalent()`. Docker exec runs `docker exec` as root in the same way. No
host enables `command` by default, as [Command](built-in-behaviors.md#command)
tells.

**A taken-over agent** is code that runs as the `osapi` user, for example
through a bug in the agent. It skips the agent's validation and sends its own
requests to the broker. A request is safe only when it is still safe without the
agent's checks.

The second attacker is why the broker checks each request again, and why a
narrow shape is not enough on its own. A shape can name one program and one
directory, and still let the `osapi` user choose what root does. The user writes
a file into that directory, and root applies it. Each declaration is checked
against that attacker. A behavior whose work is root whatever we do, such as
package install or user management, says so.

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

## Enabled behaviors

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

[osapi cluster apply](reconcilers.md#osapi-cluster-apply) tells what the list of
a host that a cluster manages holds.

## Declared calls

A behavior declares each call that the broker runs for it: one program, and the
exact shape of its arguments. The declaration is the one source. The broker
matches each request against it. The fake host of the tests checks each command
line against it. The Least privilege page of the docs and
`osapi dsl behavior privileges get` print it.

```go
behavior.RootOnPlatform(behavior.PlatformDebian, "netplan", "apply").Named("apply").
	Writes("/run/systemd/network/*", "/run/NetworkManager/*",
		"/run/udev/rules.d/*", "/run/netplan/*", "/run/udev/data/*",
		"/run/systemd/system/netplan-*",
		"/run/systemd/system/systemd-networkd.service.wants",
		"/run/systemd/system/systemd-networkd-wait-online.service.d").
	Needs("CAP_CHOWN", "CAP_NET_ADMIN"),
behavior.Root("systemctl", "start", behavior.Arg(
	behavior.Lit("osapi-rescue@"), behavior.Class("[0-9a-f]", 8),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 12),
	behavior.Lit(".service"))),
```

`Root` and `RootOnPlatform` declare a call. `.MaxRuntime(d)` sets the runtime of
a call. A call that does not set it gets `agent.broker.runtime`, 5 minutes by
default.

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

`Reads(...)` names each path that the root program reads as input. A path that
the `osapi` user can write lets that user choose what root does. Thus
`behavior validate` refuses a declared read path that the agent writes. The lab
fails a run when the `osapi` user can write a declared read path on a VM.

Thus the agent does not write the input of a root program. The certificate
behavior adds a CA in two steps. Its `write` step gets the PEM as data. It
writes the PEM as root to `osapi-<name>.crt` in the anchors directory of the
family, such as `/usr/local/share/ca-certificates` on Debian. Its `update` step
then runs `update-ca-certificates` or `update-ca-trust`, which reads that
directory. The `osapi` user cannot write the directory, so it cannot change the
file between the two steps.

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
- A program that changes its SELinux domain when it starts, such as `dnf`, needs
  its domain in `OwnDomain` of `internal/behavior`. It also needs its type in
  `programLabels` of `internal/securitypolicy`. Without them, SELinux refuses
  the change under `NoNewPrivileges`, or the program stays in the domain of the
  unit. A confined program also cannot use the files of the broker: SELinux
  denied `ping` its input and output files. Only a host with SELinux shows
  either fault.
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
behavior.Privileged("apply", applyStep).
	Describe("Set one kernel parameter with sysctl -w").
	Arg("key", `[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}`).
	Arg("value", `[A-Za-z0-9_][A-Za-z0-9_. \t]{0,63}`).
	Refuses("kernel.core_pattern", "kernel.modprobe", "kernel.usermodehelper.*",
		"kernel.poweroff_cmd", "kernel.hotplug", "fs.binfmt_misc.*",
		"kernel.yama.ptrace_scope", "kernel.randomize_va_space", "vm.mmap_min_addr",
		"fs.protected_*", "fs.suid_dumpable").
	Runs("sysctl").
	Needs("CAP_SYS_ADMIN", "CAP_NET_ADMIN", "CAP_MAC_ADMIN").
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
- **sshkey.** A key in the file of a user is a login as that user.
- **package and updates.** A package runs its scripts as root.
- **docker and image.** A container runtime gives root on the host. Each write
  of docker and image is `AdminOnly`, and `docker exec` needs `docker:exec`,
  which only `admin` has. Their limits are the enabled list and `AdminOnly`.
- **certificate.** Each program of the host trusts a CA in the trust store.
- **service, schedule and file.** A unit runs its `ExecStart` as root. A file at
  each path is root. schedule writes its units through the steps of service.
- **directory.** A directory at each path, with each owner and mode, is root.
- **install and command.**
  [Through the controller](install.md#through-the-controller) and
  [Command](built-in-behaviors.md#command) tell why.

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
steps are the lines that the broker runs for it. The behavior managedfile
declares its own `write` and `remove` steps, with `Writes` of `*`, and they are
`RootEquivalent()`. A behavior that declares its own steps replaces them
([Enabled behaviors](#enabled-behaviors)).

- The content of a file of 48 KiB or less is a data field of the input of the
  `write` step. The step writes it.
- A larger file goes through a staged copy
  ([ADR 0067](../../adr/0067-a-large-file-goes-through-a-staged-copy.md)). The
  agent writes the file in `behaviors.managedfile.staging`, with a name of 32
  hex characters. `managedfile.Copy(rootEquivalent, paths...)` declares the
  `copy` step, held to the same paths. Its input has the name, the size, the
  SHA-256 and the free disk to keep. It never has the content. The record of the
  broker has the same fields. The step reads the staging directory that the
  broker names with `--managedfile-staging`, not a directory of the input. It
  sets no runtime, so its unit runs for `agent.broker.runtime`. It opens the
  staged file with no link. It refuses a file that is not regular, and a file
  with more than one link. The owner of the staging directory must own the file.
  It copies exactly the size to a temporary file next to the target, then it
  requires the end of the file. It renames the copy only when the SHA-256
  agrees, and never renames the staged file. It does not write a target that
  already has the SHA-256. When systemd stops the unit, its SIGTERM cancels the
  context of the step. The copy then stops at its next read, the step removes
  the temporary file, and the target keeps the file that it had. A secret is
  never staged, because the record has the SHA-256.
- The record of the file stays in the file-state bucket, which the agent writes.
  Root writes only the file.
- The `write` steps of file and service, and the `copy` step of file, are
  `RootEquivalent()`. A file at a path of the write allowlist of file, and a
  unit that a job names, are root. Thus each step runs in a broad domain
  ([A broad unit](security-policy.md#a-broad-unit)).

The write of a step goes through a guard: a filesystem that refuses each path
outside the globs of `Writes`. A glob that ends in `/**` is a directory and each
path below it, as the write allowlist of file and directory has them. The guard
walks each path from `/`, one component at a time, with `openat` and
`O_NOFOLLOW|O_NONBLOCK`. It never follows a link, and it never opens a FIFO that
blocks. It sets the owner and the mode through the descriptor, with `fchown` and
`fchmod`, never through a path. It refuses a file with the set-user-ID,
set-group-ID or sticky bit, and a file with more than one link. Thus a link that
the `osapi` user made cannot send a write of root to a different file.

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

## Capabilities

The agent has no capability, and its bounding set is empty. Thus a process that
it starts has none either, and cannot get one.

The transient unit of a call or a step has only the capabilities in its `Needs`.
Thus `CAP_KILL` of the signal step is in the unit of that step alone, not in a
program that a different step runs. A root process with an empty bounding set
cannot read or write a file that its mode does not permit. Thus a step that
writes a file declares the capabilities that let root do so:

| Call or step                                                                                | `Needs`                                                                                                                                                                                                                                                                                      |
| ------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| managedfile `write` of each behavior                                                        | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                                                                                                                                                                                                                                |
| managedfile `remove` of each behavior                                                       | `CAP_DAC_OVERRIDE`                                                                                                                                                                                                                                                                           |
| directory `make`                                                                            | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`, `CAP_FSETID`                                                                                                                                                                                                                                  |
| directory `remove`                                                                          | `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                                                                                                                                                                                                                                             |
| the read steps directory `stat`, file `sum`, netconfig `read`, sshkey `keys`, user `locked` | `CAP_DAC_READ_SEARCH`                                                                                                                                                                                                                                                                        |
| sshkey `add`, `remove`                                                                      | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                                                                                                                                                                                                                                |
| user `add`, `change`, `remove`, `password`                                                  | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`, `CAP_AUDIT_WRITE`                                                                                                                                                                                                                             |
| group `add`, `members`, `remove`                                                            | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                                                                                                                                                                                                                                |
| ntp `confdir`                                                                               | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`                                                                                                                                                                                                                                                              |
| process `signal`                                                                            | `CAP_KILL`                                                                                                                                                                                                                                                                                   |
| sysctl `apply`                                                                              | `CAP_SYS_ADMIN`, `CAP_NET_ADMIN`, `CAP_MAC_ADMIN`                                                                                                                                                                                                                                            |
| sysctl `reload`                                                                             | `CAP_SYS_ADMIN`, `CAP_SYS_PTRACE`, `CAP_SYS_RAWIO`, `CAP_NET_ADMIN`, `CAP_MAC_ADMIN`                                                                                                                                                                                                         |
| netconfig `generate` (`netplan generate`)                                                   | `CAP_CHOWN`                                                                                                                                                                                                                                                                                  |
| netconfig `apply` (`netplan apply`)                                                         | `CAP_CHOWN`, `CAP_NET_ADMIN`                                                                                                                                                                                                                                                                 |
| netconfig `link-delete` (`ip link delete`)                                                  | `CAP_NET_ADMIN`                                                                                                                                                                                                                                                                              |
| hostname `set`                                                                              | none: `hostnamectl` asks `systemd-hostnamed` to write                                                                                                                                                                                                                                        |
| updates `apt-get update`                                                                    | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`, `CAP_SETUID`, `CAP_SETGID`                                                                                                                                                                                                                    |
| updates `dnf makecache`, `zypper refresh`                                                   | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`                                                                                                                                                                                                                                                |
| each call of package                                                                        | `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_FOWNER`, `CAP_FSETID`, `CAP_SETFCAP`, `CAP_KILL`, `CAP_SETUID`, `CAP_SETGID`                                                                                                                                                                           |
| install `install`, `uninstall`, `plan`                                                      | each capability of the steps and the calls of its chain, and `CAP_MAC_ADMIN` to load the policy: `CAP_AUDIT_WRITE`, `CAP_CHOWN`, `CAP_DAC_OVERRIDE`, `CAP_DAC_READ_SEARCH`, `CAP_FOWNER`, `CAP_FSETID`, `CAP_MAC_ADMIN`, `CAP_NET_ADMIN`, `CAP_SYS_ADMIN`, `CAP_SYS_PTRACE`, `CAP_SYS_RAWIO` |
| command `run`                                                                               | each capability                                                                                                                                                                                                                                                                              |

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

When this step fails, uninstall still removes the units, and returns the error
at the end. When the kernel refuses the socket, the ping fails with an error
that names the parameter. The ping has no root fallback. A call of `ping` as
root did not work. On Fedora and openSUSE, SELinux runs `ping` in the domain
`ping_t`, which may not read or write the files of the broker in
`/run/osapi/privileged`.

Each other call and step declares no capability, so its unit has an empty
bounding set. The write tests of `just int` run each of them in that unit.

The user tools write a record to the audit log of the kernel, so the user steps
need `CAP_AUDIT_WRITE`. The lab confirmed that `useradd` fails without it. The
group steps do not declare it, and their write tests pass in their units. The
lab also reads `CapBnd` in `/proc/<pid>/status` of a process in a transient
unit. This confirms that the unit has the declared set and no more.
`osapi dsl behavior privileges get` prints the `Needs` of each call and step.

A capability of the agent itself would be a grant that no declaration limits:

- `CAP_DAC_OVERRIDE`, `CAP_CHOWN` and `CAP_FOWNER` let the `osapi` user write or
  take each file of the host.
- `CAP_DAC_READ_SEARCH` lets it read each file, which includes the keys that
  [A user for each component](install.md#a-user-for-each-component) keeps from
  the other components.
- `CAP_KILL` lets it signal each process.
- `CAP_NET_ADMIN` lets it change each interface, route and firewall rule.

Thus an operation that needs one goes through a declared call or a privileged
step. The Least privilege page of the osapi docs lists the capabilities that
each call and step needs.

## Groups that give root

A member of these groups can get root, or each secret of the host, without the
broker. The groups are `docker`, `disk`, `shadow`, `root`, `lxd`, `libvirt`,
`sudo`, `wheel`, `admin`, `incus`, `incus-admin` and `microk8s`. Incus and
MicroK8s each run a container as root for a member of their groups.

The list is `rootGroups` in `internal/behavior/systemd.go`. Four checks use it.
`behavior validate` refuses such a group in `Groups(...)`. The rule
`not_root_group` refuses it in a request of user or group, and the user and
group steps refuse it. The preflight fails the start of an agent that is in one.

## The privileges of a behavior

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

The page `operate/secure/least-privilege.md` of the osapi docs tells the
privileges of the agent and how to install and enable them. The generated
reference page of each behavior comes from the same declaration. It lists the
programs that the behavior runs as root, its privileged steps, and whether it is
root equivalent. Thus the pages, the broker and `privileges get` cannot show
different rules.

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
integration tests. CI does not run them as root, and does not run the agent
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
  [the policy of the agent](security-policy.md#the-policy-of-the-agent) uses the
  same list, so the two cannot become different. A read inside a step runs as
  root and passes. The fix is a [read step](#read-steps).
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
- The broker answers a ping with a staging directory that is not
  `behaviors.managedfile.staging` of the agent. Each copy of a large file would
  fail. The error names the setting.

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
  its count, and fails on a denial that names the policy of osapi
  ([The policy of the agent](security-policy.md#the-policy-of-the-agent)). On
  Ubuntu and Debian, it also fails when a netplan scenario does not pass or
  skips, because no other system of CI runs them.
- `just int` in the lab, on each VM. AppArmor enforces on `ubuntu-1`, `debian-1`
  and `debian-lts`, and SELinux enforces on `fedora-1` and `opensuse-1`
  ([osapi-lab](../osapi-lab/README.md#checks-on-each-vm)).

The faults of osapi-io/osapi#1943 showed first in the lab. SELinux refused the
mounts over the shadow files, and it denied `ping` the files of the broker. On
openSUSE, systemd closed the connection when the broker gave it a pipe
([The sandbox of a call](root-broker.md#the-sandbox-of-a-call)). A run does not
give the author of one behavior a short answer. A failure is a test failure of
the whole suite, not the declaration that the behavior does not have.

Verify gives that short answer. `internal/behavior/verify` runs the reads and
the write examples of one behavior, and makes the report. It runs them with the
commands of the CLI, as a person runs them. Two callers run it, so they give the
same report:

- `osapi dsl behavior verify --name <name>` (osapi-io/osapi#2253), for the
  author of a behavior who has no checkout. It runs on the host of an agent.
- The integration suite (osapi-io/osapi#2251). Each subtest starts with the name
  of its behavior, such as `sysctl update`, so a `-run` with the name selects
  one behavior: `GOFLAGS=-run=TestBehaviorSmokeSuite/Test.*/sysctl_`. The suite
  also runs the refusals of the behavior. `BehaviorSmokeSuite` prints the report
  at the end, as `--json` of the command prints it.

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

| Rule           | Evidence                                                             | Where the run reads it                                                                                                                                                                      | The fix                                                                           |
| -------------- | -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `refused`      | A root step that the broker refused                                  | the chain of the job, with `osapi client job get`                                                                                                                                           | the call or the step that the reason names                                        |
| `not-declared` | A write of a path that the step does not declare                     | the error of the root step                                                                                                                                                                  | the path with `Writes`                                                            |
| `unit-failed`  | A call or a step whose unit failed, such as exit 226 (`NAMESPACE`)   | the error of the root step                                                                                                                                                                  | a path for `Reads` or `Writes`, a capability for `Needs`, or a label of `/etc`    |
| `recorded`     | A denial of the policy of the agent or of a call, during the example | `ausearch -m AVC,USER_AVC` for `osapi_agent_t` and each `osapi_call_*_t` on SELinux, and `journalctl -k` for the `osapi-agent` profile and each `osapi-call-*` profile on AppArmor, as root | a collector read, a program, a write of a call or a label that has no declaration |
| `failed`       | A failure whose error names no declaration                           | the output of the command, or the read back                                                                                                                                                 | none: the message tells what failed                                               |
| `interrupted`  | An interrupt, such as Ctrl-C or a SIGTERM, stopped the run           | the context of the command                                                                                                                                                                  | none: run verify again                                                            |

The SELinux VMs are in the job, not on a self-hosted runner, because the
repository is public. A self-hosted runner runs the code of a pull request on a
machine of the owner. A container cannot run them, because SELinux is in the
kernel of the host, and the runner is Ubuntu.

The two policies enforce
([The policy of the agent](security-policy.md#the-policy-of-the-agent)). Thus a
record of the policy is a denial, and the example fails.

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

The command verifies the behaviors that are in the binary. The verify of an
extension behavior is a later part ([Later parts](extensions.md#later-parts)).

## The skill that attacks a behavior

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

## Where this connects

[The root broker](root-broker.md) runs each call and each step, in a sandbox.
[The security policy of the agent](security-policy.md) limits what the agent
reads and runs. [Install osapi on a host](install.md) has the units, the users
and the files of each component. [Running commands](exec.md) tells what runs a
command. [Behaviors](behaviors.md) has the declarations that the calls and the
steps join. [Built-in behaviors](built-in-behaviors.md) has the decisions of
each behavior that osapi ships, the command behavior too.
[Permissions](permissions.md) tells who can call a write that reaches root.
[Agent identity](agent-identity.md) tells which messages the controller
believes. That is a different question from what the agent can do.
[osapi-lab](../osapi-lab/README.md) runs each component as its own user.

______________________________________________________________________

Written from these sources at osapi 1391c04203:

- `internal/agent/preflight.go` and `internal/privileged/`
- `internal/behavior/`: `root.go`, `checks.go`, `systemd.go` and `behaviortest/`
- the declarations under `internal/behaviors/`
- the output of `osapi dsl behavior privileges get` for each behavior on each
  platform
- `test/integration/behavior_test.go` and `.github/workflows/go-int.yml`
