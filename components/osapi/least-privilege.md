# Least privilege

A design, partly built. The agent runs as root today. This page records how it
runs as an `osapi` user that can do only what its enabled behaviors allow. The
parts that osapi-io/osapi#1907 builds are marked **Build now**: the declared
sudo calls, the rule for them, the checks, the preflight, no capabilities for
the agent, a user for each component, one docs page for the privileges of the
agent, and a lab that runs each component that way.

**The agent never runs as root.** Root comes only from a sudoers file that an
admin installs for one behavior. The agent never writes its own grants. Each
part moves into the subject page it belongs to when it is built, and this page
goes when the last part is built.

## Who the design protects against

Two attackers, and the design makes a different promise to each.

**A job sender** holds an API token or NATS credentials. The sender can only
queue jobs. The agent validates each job before it acts, so the sender can do
what the enabled behaviors allow and nothing more. Today the sender gets more:
command exec and docker exec run what the job says, as root.

**A taken-over agent** is code that runs as the `osapi` user, for example
through a bug in the agent. It skips the agent's validation and uses the agent's
grants directly. A grant is safe only when it is still safe without the agent's
checks. A process that command exec starts runs as the `osapi` user too. Thus it
can use the same grants, and the same promise applies to it.

The second attacker is why a narrow sudoers line is not enough on its own. A
rule can name one program and one directory, and still let the `osapi` user
choose what root does. The user writes a file into that directory, and root
applies it. Every grant on this page is checked against that attacker. A
behavior whose grants are root whatever we do, such as package install or user
management, says so.

## Order of preference

For each operation that needs privilege, use the first that works:

1. **The agent's own files.** No sudo and no capability.
2. **A declared call.** One exact sudo rule for one program and its arguments.
3. **A privileged step.** One exact sudo rule for a step of osapi, which checks
   its input as root.
4. **`RootEquivalent()`.** The step is root whatever the checks, and the docs
   page of the behavior says so.

osapi uses no D-Bus request and no polkit rule. A caller that is not root gets
an answer from hostnamed, timedated or systemd only through a polkit rule, and
polkit is not on each distribution, with two rule formats. An exact sudo rule
works the same way on each host, and the checks below test it.

## Declared calls

**Build now.** A behavior declares each call that it runs with sudo: one
program, and the exact shape of its arguments. The declaration is the one
source. osapi renders the sudoers file from it. The agent-hardening page of the
docs, the agent preflight and `osapi dsl behavior privileges get` print the same
data. Nobody writes a sudoers rule by hand.

Today `behavior.Sudo` and `behavior.SudoOnPlatform` name a program and nothing
else, and the hardening page has sudoers lines that a person wrote.
`osapi dsl behavior get --json` prints the programs of each behavior. Each moves
to a declared call or to a privileged step.

```go
behavior.Sudo("netplan", "apply"),
behavior.SudoOnPlatform(behavior.PlatformDebian, "update-ca-certificates",
	behavior.NoArgs).
	Reads("/usr/local/share/ca-certificates", "/etc/ca-certificates/update.d"),
behavior.Sudo("systemctl", "start", behavior.Arg(
	behavior.Lit("osapi-rescue@"), behavior.Class("[0-9a-f]", 8),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 4),
	behavior.Lit("-"), behavior.Class("[0-9a-f]", 12),
	behavior.Lit(".service"))),
```

The unit instance is a whole UUID, in the 8-4-4-4-12 form, thus the rule matches
only that form.

A declaration names the program, not its path. A table in osapi gives the
absolute path of each program on each platform, such as `/usr/bin/systemctl` on
Debian and `/bin/kill` or `/usr/bin/kill`. Each platform renders its own rule
with its own path. The agent runs the same path string that the rule has, never
a name from its `PATH`. sudo matches a command by its path, thus a rule with the
path of a different platform matches nothing.

A string is a literal argument. An argument can also be a sequence of segments:

| Part                         | Renders as                                                                  |
| ---------------------------- | --------------------------------------------------------------------------- |
| `"apply"`, `behavior.Lit(s)` | the literal text                                                            |
| `behavior.OneOf(a, b, ...)`  | one rule for each value                                                     |
| `behavior.Class(set, n)`     | the class, repeated `n` times                                               |
| `behavior.Class(set, n, m)`  | one rule for each length from `n` to `m`, the class repeated to that length |
| `behavior.Arg(seg, ...)`     | one argument, made of literal and class segments in sequence                |
| `behavior.NoArgs`            | `""`, which lets the program run with no argument and with nothing else     |
| `behavior.Regex(re)`         | an anchored `^...$` rule. Only with `NeedsSudo("1.9.10")` on the same call  |

The segment form expresses a unit instance, a file name with a fixed prefix and
suffix, and each argument with fixed separators. `Regex` is the last choice,
because it needs sudo 1.9.10, and Ubuntu 22.04 has sudo 1.9.9.

A literal holds only letters, digits and `@ % + . / _ -`. The sudoers parser
reads each other character as syntax: `#` starts a comment, a space ends the
argument, and `"`, `!`, `,`, `:`, `=`, `\`, `(` and `)` have meanings of their
own. Thus a literal needs no escape, and `behavior validate` refuses a literal
with a different character.

A method with a call of its own declares it with `.Sudo(...)` in the same shape.
The rules of one call are the product of its `OneOf` values and of the lengths
of each `Class`. `osapi dsl behavior validate` refuses a call that renders more
than 32 rules. A person reads each rule in `sudo -l` and on the hardening page,
and 32 lines of one call fit on one screen. A call that needs more is a
privileged step. That costs one more process, and its check runs in Go as root,
not in sudo.

`Reads(...)` names each path that the root program reads as input, such as the
hooks and the certificates of `update-ca-certificates`. A path that the `osapi`
user can write lets that user choose what root does. Thus `behavior validate`
refuses a declared read path that the agent writes, and the lab fails a run when
the `osapi` user can write a declared read path on a VM.

Thus the agent does not write the input of such a call. The certificate behavior
adds a CA in two parts. A privileged step, `install`, gets the PEM as JSON on
standard input, checks that it is one CA certificate, and writes it as root to
`/usr/local/share/ca-certificates/osapi-<name>.crt`, which it declares in
`Writes`. Then the method runs the declared call `update-ca-certificates`, which
reads that directory. The `osapi` user cannot write the directory, so it cannot
change the file between the two parts.

### The rule

The text of the rule has one place: the description of the DSL itself.
`osapi dsl behavior spec get` prints it with the `Sudo` field. Thus an agent
learns the rule through the command. osapi's CONTRIBUTING.md, the
build-a-behavior skill and this page link to that command, and copy no text.
Until the build, the list below is the design of that text. The build moves it
into the command, and the list goes from this page. `behavior validate` checks
each part of it.

- Name one program and its exact arguments. The table of osapi gives its
  absolute path on each platform.
- Never put `*` or `?` in an argument. In a sudoers argument, each of them
  matches a space too. Thus each matches an extra argument.
- Write a call with no argument as `""`. A program with no arguments in a
  sudoers rule permits each argument.
- Write a variable part as a bracket class, repeated to a fixed length. osapi
  expands the class in the C locale and checks the expanded set. The set never
  holds a space, `*` or `?`, and never holds a character that a literal cannot
  hold. A class is never negated: its first character is never `!` or `^`. It
  never holds `]` or `\`. A range such as `[+--]` holds each character between
  its ends, thus the check uses the expanded set, not the text.
- A variable argument never starts with `-`. Thus its first segment is a literal
  that does not start with `-`, or a class that does not hold `-`.
- A rule has the tag `NOPASSWD` and no other tag. `SETENV` lets the caller set
  the environment of the root program, `LD_PRELOAD` included, and that makes
  each narrow rule root.
- Use a `^...$` regular expression only where the page of the behavior says that
  it needs sudo 1.9.10 or later.
- Never permit a shell, an interpreter, an editor or a pager, a container
  runtime, a package manager with free options, a file tool (`chown`, `chmod`,
  `cp`, `mv`, `tee`, `install`, `dd`), a user or group tool, or a program that
  starts a different program, such as `env`, `xargs` or `find`.
- A step that needs one of those programs runs through a privileged step, or is
  marked `RootEquivalent()`, and the docs page of the behavior says so.
- Each path that the root program reads as input is in `Reads`, and the `osapi`
  user cannot write it.
- A read never runs a program through sudo. Only a write, an action or a
  privileged step does. The `Sudo` field of `osapi dsl behavior spec get` says
  so.
- Each rule is safe when the agent's own checks are skipped.

The program list is a denylist in osapi. `behavior validate` fails on a listed
program unless the call is in a privileged step or marked `RootEquivalent()`,
and names each behavior that declares one.

sudo matches a range such as `[a-z]` in the locale of `sudoers_locale`, which is
`C` by default. An admin who changes it changes what each class matches. The
preflight below tests the real sudo of the host, thus it finds that change.

## Privileged steps

A behavior declares work that no argument shape can make safe as a privileged
step. A privileged step is a typed function that runs as root, and that checks
its own input there.

```go
behavior.Privileged("apply", Apply).
	Describe("Write osapi-<key>.conf and set the value in the kernel").
	Arg("key", `[a-z0-9_][a-z0-9_.]{0,127}`).
	Arg("value", `[A-Za-z0-9_][A-Za-z0-9_. ]{0,63}`).
	Refuses("kernel.core_pattern", "kernel.modprobe", "kernel.usermodehelper.*",
		"kernel.yama.ptrace_scope", "kernel.randomize_va_space", "vm.mmap_min_addr").
	Writes("/etc/sysctl.d/osapi-*.conf").
	Runs("sysctl").
	RootEquivalent(),
```

An `Arg` pattern follows the rule of a class: it never starts with `-`, and the
step refuses a value with `..`. Thus a key never becomes an option of `sysctl`.

A write method calls `Escalate(ctx, "apply", input)`. When the agent is root,
`Escalate` calls `Apply`. When it is not, `Escalate` runs
`sudo <binary> agent privileged sysctl apply`, and writes the input as JSON on
standard input. `<binary>` is the install path in the config of the agent, which
`get --binary` renders into the rule too. It is not `os.Executable()`: after a
new build replaces the file, `/proc/self/exe` names the old file as deleted, and
that path matches no rule until the restart. The sudoers rule has no variable
part. It is the program and the four words, which renders as one exact rule on
each sudo version.

`osapi agent privileged` is hidden from `--help`, and only sudo runs it. It
starts as root, thus it trusts nothing that the `osapi` user can change:

- It is in `skipConfigCmds`. It reads no config file and no `OSAPI_*` variable,
  because the agent owns `/etc/osapi/osapi.yaml`.
- It reads at most 64 KiB from standard input, decodes one JSON value with
  `DisallowUnknownFields`, and refuses a second value.
- It checks the patterns and the `Refuses` list again, and calls `Apply`.
- It writes only the paths of `Writes`.

The same Go code runs on the two sides of sudo. Thus root still makes the checks
that a taken-over agent skips, and the agent cannot skip them there. A test runs
the command with a config file and an environment that the agent changed, and
fails when the step reads either.

The cost of the input on standard input: the log of sudo shows only the fixed
command, not what root did. Thus the step writes the record itself. As root, it
writes one entry to the journal of the host, through the socket of the journal,
not through the output of the agent. The entry has the behavior, the step, the
decoded input and the result. A taken-over agent cannot remove that entry,
because the agent does not write it.

An input field can hold a secret, such as a password hash or a private key. The
step marks it with `.Secret()`, as in `.Arg("hash", pattern).Secret()`. The
journal entry then has the name and the length of that field, never its value.

`RootEquivalent()` marks a call or a step that no shape and no check can make
safe. The docs page of the behavior says so, and the operator turns it on
knowingly. These are root equivalent, and their pages say so:

- **sysctl.** To set a kernel parameter is the feature, and many parameters
  weaken the host. The `Refuses` list stops the known ways to run a program as
  root, as a second defense. It does not make the step safe.
- **user, group and password.** A user tool can make a user with UID 0, or add a
  user to the group of the admins.
- **packages and updatepackages.** A package runs its scripts as root.
- **docker and image.** A container runtime gives root on the host.
- **service, for a unit that a job names.** To start a unit runs its `ExecStart`
  as root, and the deploy writes unit files.

The process behavior sends a signal through a privileged step. As root, on each
platform, the step refuses each PID below 2: 0, which `kill(2)` reads as the
process group of the caller, each negative PID, which it reads as a process
group or as each process, and 1. It also refuses the processes of osapi itself
and kernel threads. The API checks the PID too, but a taken-over agent skips
that check, so the step checks again. To signal each other process of the host
is the power of the operation. The page of the behavior says so, and does not
call it safe.

A PID can go to a new process between the check and the signal. Thus the step
does not use `kill`. It opens the process with `pidfd_open`, makes the checks
through that descriptor, and signals with `pidfd_send_signal`. When the process
ended and its PID went to a new process, the descriptor still names the old one,
and the signal fails. The step finds a kernel thread by the `PF_KTHREAD` flag in
the flags field of `/proc/<pid>/stat`, not by its name, because a process can
choose its own name.

`pidfd` and `/proc` are Linux only. The process behavior also signals on macOS,
and the step keeps that. On macOS it reads the target with `proc_pidinfo` and
makes the same refusals there: each PID below 2, `launchd` as PID 1, and the
processes of osapi. It keeps the start time from `proc_pidinfo`, reads the start
time again from the `KERN_PROC_PID` sysctl just before `kill(2)`, and refuses
when the two differ. The cost: macOS has no `pidfd`, so a short window stays
between the second read and `kill(2)`. When the process ends and its PID goes to
a new process in that window, the step signals the new process. The page of the
behavior says so.

managedfile becomes a library that `Apply` calls, because the agent no longer
writes `/etc/sysctl.d` itself. Thus its `chown` runs as root inside the step,
and no rule grants `chown`.

## What each behavior puts on a host

Two files per behavior that has a declared call or a privileged step, both
rendered from the declaration:

| File                                                              | Contents                                                                                                                                                                                                                                                 |
| ----------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/etc/sudoers.d/osapi-<behavior>`                                 | `Defaults:osapi env_reset, !setenv`, then the rules of each call and step, such as `osapi ALL=(root) NOPASSWD: /usr/local/bin/osapi agent privileged sysctl apply`                                                                                       |
| `/etc/systemd/system/osapi-agent.service.d/osapi-<behavior>.conf` | The directories of the `Writes` of each step and call as `ReadWritePaths=-<dir>`, the capabilities that they need as root in `CapabilityBoundingSet=`, the groups of `Groups(...)` in `SupplementaryGroups=`, and each sandbox setting of `Relaxes(...)` |

The two files of a behavior also hold the rules, the directories, the
capabilities, the groups and the settings of each behavior that it uses. Thus
the files of `dns` hold the rules of `netplan`, and the admin installs the files
of the behaviors that the hosts need, and no others. A behavior that declares a
step of the same name as a step of a behavior that it uses replaces that step.
Thus a behavior that writes through managedfile, with its own `write` and
`remove` steps held to its own paths, does not grant the `write` of managedfile,
which takes each path.

Each sudoers file has the `Defaults` line, so the rules do not depend on the
defaults of the distribution or on a different file. `env_reset` gives the
program the environment of sudo, not the environment of the agent. `!setenv`
stops `sudo VAR=value`. The agent thus cannot give root a `LD_PRELOAD` or a
`PATH`.

A behavior that reads through a group, and not through sudo, declares the group
with `Groups(...)`, such as `Groups("systemd-journal")` for the logs or
`Groups("docker")`. The drop-in renders it as `SupplementaryGroups=`. A group is
a grant that sudo does not see. Thus `behavior privileges get` prints it.

A group that gives root is `docker`, `disk`, `shadow`, `root`, `lxd`, `libvirt`,
`sudo` or `wheel`. `behavior validate` refuses such a group on a behavior that
is not marked `RootEquivalent()`. The docker behavior is marked, so
`Groups("docker")` is valid there. `behavior privileges get` and the page of the
behavior in the docs mark such a group as root equivalent. [Preflight](#checks)
does not warn on a group that an installed `RootEquivalent()` behavior declares:
the admin chose that behavior, and its page says what it gives.

sudo does not read a file in `sudoers.d` whose name has a `.` or ends with `~`,
and `visudo -cf` still accepts the file. Thus the file name is
`osapi-<behavior>` with each `/` of the name as `-`, and `behavior validate`
refuses a behavior name that would give a `.` or a `~`. The lab asks
`sudo -l -U osapi` for a rule of each file, which shows that sudo reads it.

A program that sudo runs stays in the agent's sandbox. Root does not escape
`ProtectSystem=strict`, so the unit must open each directory that a step or a
call writes. A declared call names the files that its program writes itself, and
the capabilities that it needs, with `.Writes(...)` and `.Needs(...)`, such as
`/etc/passwd` and `CAP_CHOWN` for `useradd`. A program that asks a daemon to
write, as `systemctl` and `hostnamectl` do, writes nothing itself.
`ReadWritePaths=` takes a directory, not a glob. The step enforces the glob of
`Writes` itself. The `-` before the path makes systemd skip a directory that the
host does not have, such as `/etc/chrony/sources.d` on a host without chrony.
Without it, the unit fails with status `226/NAMESPACE` and the agent does not
start. Opening a directory in the sandbox does not let the `osapi` user write
there: the directory is still root-owned, and the agent has no capability. Only
the step, as root, writes.

A setting that a drop-in relaxes applies to the whole unit, not to one step. It
weakens the sandbox of each process of the agent for as long as the behavior is
installed, also while no step of it runs. Most rows open something that only
root can use, so their cost falls on a program that sudo runs, not on the
`osapi` user. `ProtectHome=no` is the exception: the agent itself, as `osapi`,
can then read each file in the home of a user that other users can read. A
behavior declares each setting that its drop-in turns off with `Relaxes(...)`,
such as `Relaxes(ProtectKernelTunables)` for sysctl. `behavior validate` refuses
a setting that is not in the table. The page of each behavior names what its
drop-in relaxes. The costs:

| What a drop-in adds or relaxes       | A behavior that needs it         | What each root process of the unit can then do                                                                |
| ------------------------------------ | -------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `ReadWritePaths=-<dir>`              | each step or call with `Writes`  | write `<dir>`, which `ProtectSystem=strict` kept read-only                                                    |
| `ProtectSystem=no`                   | package                          | write each file of the host. `behavior validate` refuses it on a behavior that is not root equivalent         |
| `ProtectKernelTunables=no`           | sysctl                           | write each file under `/proc/sys` and `/sys`                                                                  |
| `ProtectHome=no`                     | sshkey, user                     | read and write the home of each user. The `osapi` user too can read each file there that other users can read |
| `ProtectKernelModules=no`            | a step that loads a module       | load and remove a kernel module, which is root in the kernel                                                  |
| `ProtectClock=no`                    | ntp, when it steps the clock     | set the clock of the host, which breaks certificates and logs                                                 |
| `PrivateDevices=no`                  | a step that reads a block device | read and write each device node, each disk included                                                           |
| `RestrictAddressFamilies=` with more | interface, route                 | open a socket of that family, such as `AF_PACKET`                                                             |
| `CAP_CHOWN`, `CAP_FOWNER` in the set | each step that calls managedfile | change the owner and the mode of each file that it can write                                                  |
| `CAP_KILL` in the set                | process                          | signal each process of the host                                                                               |
| `CAP_NET_ADMIN` in the set           | interface, route, dns            | change each interface, route and firewall rule                                                                |
| `CAP_SYS_ADMIN` in the set           | a step that mounts               | most of root: mount, namespaces and many ioctls                                                               |

systemd adds up `ReadWritePaths=`, `CapabilityBoundingSet=` and
`SupplementaryGroups=` across drop-ins, so each behavior's file stands alone.
The base unit, `osapi-agent.service`, is static:

- `User=osapi`, `ProtectSystem=strict` and no `AmbientCapabilities=`.
- `NoNewPrivileges=no`. sudo is a set-user-ID program, and `NoNewPrivileges=yes`
  stops each set-user-ID program.
- The bounding set that sudo needs. [Capabilities](#capabilities) has it.
- `ReadWritePaths=-/run/sudo` for the timestamps of sudo.
- The agent's own files in `StateDirectory=osapi`, which is `/var/lib/osapi`,
  and its config in `ConfigurationDirectory=osapi`, which is `/etc/osapi`.

`ProtectSystem=strict` keeps `ConfigurationDirectory=` read-only for the
service. Thus each file that the agent writes while it runs is under
`StateDirectory=`: its key and certificate in `/var/lib/osapi/pki`, which it
writes when it joins and when it rotates the key. `osapi pki key list` and
`osapi pki key get` read that directory as the admin
(`internal/cli/commands/pkikey/sources.go`), thus the modes let the admin read
the public files and not the private ones:

| Path                                        | Owner and group     | Mode | Why                                                                       |
| ------------------------------------------- | ------------------- | ---- | ------------------------------------------------------------------------- |
| `/var/lib/osapi`                            | `osapi:osapi`       | 0711 | `StateDirectoryMode=0711`: the admin can pass through it, but not list it |
| `/var/lib/osapi/pki`                        | `osapi:osapi-admin` | 2750 | the admin lists it; the set-group-ID bit gives each new file the group    |
| `agent.key`, `agent.ekey`                   | `osapi:osapi-admin` | 0600 | private keys: only the agent reads them                                   |
| `agent.pub`, `agent.epub`, each certificate | `osapi:osapi-admin` | 0640 | public files: the admin reads them through `osapi-admin`                  |

The install makes `/var/lib/osapi/pki` with
`install -d -m 2750 -o osapi -g osapi-admin`. The agent is not in `osapi-admin`,
and it cannot give a file that group itself. The set-group-ID bit of the
directory gives the group to each file that the agent makes there, and the agent
sets the mode of each file.

The build changes `pki key list` and `pki key get`: for a file that they cannot
read, they show the row with the state `no access`, not an error, and they do
not leave the row out. Thus the admin sees that the private key is there.

The fingerprint of the agent covers its signing key and the public part of its
encryption key, as its admission does. Today the command reads that public part
from `agent.ekey`, which holds the private key too
(`internal/cli/commands/pkikey/methods.go`, `readSigning`). Thus the agent also
writes `agent.epub`, the public part alone, with mode 0640, and the command
reads it. The admin then sees the same fingerprint as the admission, without the
private files. On a host with the controller and the agent, such as a VM of the
lab, the admin in `osapi-admin` reads each public file of the two.

The default key directory of the agent moves to `/var/lib/osapi/pki` from
`/etc/osapi/pki/agent`, which [Agent identity](agent-identity.md) has today. The
agent only reads `/etc/osapi`.

The base unit must not set these, because each one breaks sudo or a step:

- `PrivateUsers=yes`. Root in the unit is then not root on the host.
- `RestrictSUIDSGID=yes`. A step that writes a set-user-ID file, such as a
  package install, then fails.
- A `SystemCallFilter=` that stops `setuid`, `setgid`, `setresuid`, `setresgid`
  or `setgroups`. sudo changes to root with them.
- A `RestrictAddressFamilies=` without `AF_UNIX` and `AF_NETLINK`. sudo writes
  its audit record on a netlink socket, and the step writes the journal through
  a Unix socket.

`ProtectSystem=strict` makes `/run` read-only too. Thus a PAM module that writes
under `/run` warns or fails, and the lab runs each write test under this unit,
not only a run by hand.

The glob form of the rules works on sudo 1.9.9 and later. A `Regex` part needs
sudo 1.9.10. Ubuntu 22.04 has sudo 1.9.9, thus a rule that a behavior of osapi
ships uses only the glob form, unless its page names the newer sudo. `sudo -V`
prints the version of a host.

### Rendering them

Three commands of the `behavior` group render them, beside `method get` and
`openapi get`. They are part of what the behavior is, like its methods. Thus
`behavior get` stays a short summary: it lists the names of the steps and
whether the behavior is root equivalent, and never prints a file.

```sh
osapi dsl behavior get --name sysctl              # the summary, with Privileged and Root equivalent
osapi dsl behavior privileges get --name sysctl   # the calls and steps, what they read, write, run and refuse
osapi dsl behavior sudoers get --name sysctl      # the sudoers file
osapi dsl behavior systemd get --name sysctl      # the drop-in
osapi dsl behavior sudoers get --name sysctl --json
# {"path": "/etc/sudoers.d/osapi-sysctl", "content": "..."}
```

`sudoers get` and `systemd get` print the file as it is, as `openapi get` prints
its YAML. The JSON has the path and the `content`, and installs use that. A
behavior that runs nothing as root has no sudoers file, and one that adds
nothing to the unit has no drop-in. The command then fails and says so.

These are commands of their own, not a `--section` flag of `get`. A command of
osapi has one output type, and the output of a file is a different type from the
summary. The group already shows one method and the OpenAPI part of a behavior
with a command each.

**Build now** (osapi-io/osapi#1908). One page of the osapi docs tells the
privileges of the agent and how to install the files. The generated page of each
behavior lists its calls and steps, from the same declaration. Thus the pages,
the preflight and `privileges get` cannot show different rules.

The rule names the agent user and the binary path. The user defaults to `osapi`
on Linux and to `_osapi` on macOS. The path defaults to `/usr/local/bin/osapi`,
where `operate/join.md` installs the binary. `--agent-user` and `--binary`
change them, and the config of the agent must name the same binary. The commands
read no config, so their output depends only on the binary and the flags. They
render for the platform of the host that runs them. `--platform` names a
different one.

### Installing them

The admin installs them. The agent never writes its own grants.

```sh
osapi dsl behavior sudoers get --name sysctl --json | jq -r '.content' > /tmp/osapi-sysctl
sudo visudo -cf /tmp/osapi-sysctl
sudo install -m 0440 -o root -g root /tmp/osapi-sysctl /etc/sudoers.d/osapi-sysctl

sudo mkdir -p /etc/systemd/system/osapi-agent.service.d
osapi dsl behavior systemd get --name sysctl --json | jq -r '.content' \
  | sudo tee /etc/systemd/system/osapi-agent.service.d/osapi-sysctl.conf
sudo systemctl daemon-reload && sudo systemctl restart osapi-agent
```

`visudo -cf` comes first because a file in `sudoers.d` with a syntax error
breaks sudo for every user on the host. It checks one file. `visudo -c` checks
the whole config, and fails for a broken file that osapi did not install.
Ansible does the same with `copy` and `validate: visudo -cf %s`. To turn a
behavior off, remove its two files.

### macOS

launchd has no sandbox, so a behavior brings only its sudoers file, in
`/private/etc/sudoers.d`. The plist runs the agent with `UserName=_osapi`, and
it is static. sudo reads that directory only when `/etc/sudoers` has its
`#includedir` line, and an update of macOS can replace `/etc/sudoers`. Thus the
preflight on macOS checks that `sudo -l` shows the rules, not that the file is
there. sysctl returns `ErrUnsupported` on macOS today, so its first privileged
step is Linux only.

## Capabilities

**Build now.** The agent has no capability. The base unit has no
`AmbientCapabilities=`. Thus the agent, as the `osapi` user, has no capability,
and a process that it starts has none either. Nothing needs to clear an ambient
set, and no shim calls `prctl`.

The bounding set is a different limit. It limits what a root process in the unit
can have, and sudo and each program that sudo runs are such processes. An empty
bounding set breaks sudo: it cannot change to root, and each call fails with
`sudo: unable to change to root gid`. Thus the base unit keeps what sudo needs:

| Capability            | Platforms                  | Why                                                                                         |
| --------------------- | -------------------------- | ------------------------------------------------------------------------------------------- |
| `CAP_SETUID`          | each Linux                 | sudo changes its user to root                                                               |
| `CAP_SETGID`          | each Linux                 | sudo changes its group and its groups                                                       |
| `CAP_AUDIT_WRITE`     | each Linux                 | sudo and PAM write an audit record                                                          |
| `CAP_DAC_READ_SEARCH` | the RHEL family and Fedora | PAM reads `/etc/shadow` for the account check, and the file has mode 0000 on these families |

On Debian, Ubuntu and openSUSE, `/etc/shadow` has mode 0640 and the owner root,
so root reads it with no capability, and the base set has no
`CAP_DAC_READ_SEARCH`. The unit for each family comes from the same template in
osapi, and `osapi agent service install` writes the base set for the family of
the host. The drop-in of a behavior adds only its own capabilities.

The drop-in of a behavior adds the union of the capabilities that its steps
declare, such as `CAP_CHOWN` for a step that calls managedfile, or `CAP_KILL`
for the signal step. The bounding set of the unit is thus the base set and the
union of the drop-ins. The ambient set stays empty, so the agent itself, as the
`osapi` user, has no capability. Only a root process that sudo starts can have
one, and only one of the bounding set.

The cost: a different program that sudo runs as root also gets each capability
of the bounding set, not only the step that declared it. A rule of sudo already
limits which programs run, so this is no wider than the rules.

The lab and CI run, under the final unit, one declared call, one privileged
step, and one step that changes an owner. Thus a missing capability fails a
test, not first a host.

Each capability that the agent held is a grant that sudo does not see and that
no rule limits:

- `CAP_DAC_OVERRIDE`, `CAP_CHOWN` and `CAP_FOWNER` let the `osapi` user write or
  take each file of the host.
- `CAP_DAC_READ_SEARCH` lets it read each file, which includes the keys that
  [A user for each component](#a-user-for-each-component) keeps from the other
  components.
- `CAP_KILL` lets it signal each process.
- `CAP_NET_ADMIN` lets it change each interface, route and firewall rule.

An operation that needed one goes through a declared call or a privileged step.
The agent-hardening page of the osapi docs grants all six in its unit file
today. osapi-io/osapi#1908 replaces that page.

## A user for each component

**Build now.** Each component of osapi runs as its own system user. The agent
needs root for some writes, and gets it only through the rendered rules. The
NATS server and the controller need no root: each listens on a port above 1024,
and writes only its own files. When one of them runs as root, or as the user of
a person, a bug in it can read the keys of the others.

| Component   | Linux user         | macOS user          | Its secret files                                                                                                        |
| ----------- | ------------------ | ------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| NATS server | `osapi-nats`       | `_osapi-nats`       | its config, the JetStream store, the resolver files, its TLS key, `setup.creds`                                         |
| Controller  | `osapi-controller` | `_osapi-controller` | its config, its database, the vault key, `controller.creds`, `system.creds`, the signing keys that it uses, its TLS key |
| Agent       | `osapi`            | `_osapi`            | `/etc/osapi/osapi.yaml`, and `/var/lib/osapi` with its key in `/var/lib/osapi/pki`                                      |

The names have the prefix `osapi-` because a distribution's package of the NATS
server can make a user named `nats`. Two programs with one user can read the
files of each other. macOS names an account for a daemon with a leading `_`,
such as `_www`. Thus osapi does the same there, for each of the three.

The rules for each component:

- Each component has its own config file. One config with the secrets of two
  components gives each of them the secrets of the other.
- The user of the component owns its files. A secret file has mode 0600, and a
  directory has mode 0700.
- A certificate that other components must read has mode 0644: the CA
  certificate, and the certificate of a server. Each client checks the server
  with it, and it holds no secret. It is the one exception.
- A key that an admin command reads has mode 0640, with the group `osapi-admin`
  (`_osapi-admin` on macOS). The admin user of the host is a member, and no
  component user is. Thus `osapi controller token`, `osapi pki`, `osapi nats`
  and the vault commands run as the admin, without `sudo -u`. A session that
  started before the admin joined the group does not have the group. The admin
  logs in again. On Linux, `sg osapi-admin -c "<command>"` also works.
- The private key of the agent is the exception to the 0640 rule. It stays 0600,
  because no admin command needs its private part. Its public files are 0640
  with `osapi-admin`, so `osapi pki key list` and `get` read them.
  [What each behavior puts on a host](#what-each-behavior-puts-on-a-host) has
  the modes.
- root owns the binary and the unit, with mode 0755 and 0644. Thus a component
  cannot change its own program or how it starts.
- The identity key of the NATS operator stays with the admin who made it. The
  controller gets only the signing keys of the join and of the revocation.
- On Linux, systemd makes the directories: `StateDirectory=`,
  `ConfigurationDirectory=` and `LogsDirectory=` with `UMask=0077`. Thus
  `ProtectSystem=strict` needs no `ReadWritePaths=` that a person writes, and no
  `chown` in a recipe. `ConfigurationDirectory=` stays read-only for the
  service. Thus each file that a component writes while it runs, such as a key
  that it makes, a store or a database, is under `StateDirectory=`. The unit has
  `User=`, `NoNewPrivileges=yes` and an empty `CapabilityBoundingSet=` for the
  NATS server and the controller. The agent keeps `NoNewPrivileges=no`, because
  sudo must raise its privileges.
- On macOS, the component is a launch daemon in `/Library/LaunchDaemons` with
  `UserName` and `GroupName`. Its files are in
  `/Library/Application Support/osapi/<component>` and its log in
  `/var/log/osapi/<component>.log`, which its user owns, and `StandardOutPath`
  names that log. The files are not in the home of a person, which a role
  account cannot read, and not in a folder that TCC protects. `dscl` makes the
  account with a fixed UID from 200 to 400 that no other account has, a primary
  group that `GroupName` names, `IsHidden` 1, `UserShell` `/usr/bin/false` and
  `NFSHomeDirectory` `/var/empty`. `dscl` does not choose a UID.

The docs of osapi do not say this today. `operate/controller.md` and
`operate/nats.md` have no user and no file modes, and the unit of
`operate/join.md` runs the agent as root. The build adds the user, the files and
the unit or plist of each component to its page. The lab follows those pages,
and does not make rules of its own.

## Checks

**Build now.**

**The real sudo decides.** CI runs the probes of each rendered rule through the
real sudo of an Ubuntu 22.04 container (sudo 1.9.9) and a Debian 12 container.
As root, it runs `sudo -l -U osapi <program> <args>` and reads the exit status
and the printed path. The lab runs the same probes on each VM. The real command
line of each call must match. These probes must not match:

- an extra argument
- an option in a variable part
- `;`, `|` and a newline
- `../`
- a value that is longer than the bound
- a path that the call does not declare
- each literal, rendered, parsed by `visudo -cf` and matched, with one character
  changed

A probe that matches is a finding, and the run fails on it. `--json` names the
behavior, the call and the probe:

```json
{"behavior": "service", "call": "systemctl start", "rule": "probe-passed",
 "probe": "extra-argument",
 "message": "an extra argument matches the sudoers rule"}
```

**A matcher for the fast tests.** `behavior validate` and `just test` run the
same probes through a matcher in Go that has the glob rules of sudo:

- `*` and `?` match `/` and a space
- `[...]` matches one character of the class
- `""` matches no argument
- a program with no arguments matches each argument

The matcher is a copy of sudo, and a copy can differ on an edge. Thus it only
gives a fast answer. The containers and the lab give the answer that counts.

**The write examples run as `osapi` in CI.** The integration job of CI creates
the `osapi` user, installs the rendered sudoers files and drop-ins of each
behavior, and starts the agent with `systemctl` under the real
`osapi-agent.service` and its drop-ins. A GitHub runner has systemd, so the
agent runs in the same sandbox, with the same bounding set, as on a host. Then
the job runs each write example of the integration tests. CI no longer runs them
as root, and no longer runs the agent outside the unit. Thus a call that the
rules do not permit, or that the sandbox stops, fails in CI, not first on a
host.

The same run fails a rule that breaks [the rule](#the-rule), a program on the
denylist that is not in a privileged step or marked `RootEquivalent()`, and a
declared read path that the agent writes.

**The fake host checks each call.** A behavior test fails when a method runs a
program with sudo, and the command line does not match a declared call. It fails
when a read makes a privileged call, declared or not. It also fails when a
method writes a path that only root can write, outside a privileged step, or
runs a program that only root can run there. Thus the declaration and the code
cannot become different.

**Preflight** fails the agent only when sudo cannot run without a password at
all. Each other finding is a warning, because it fails only the operations that
need it, or it gives more than the declarations ask for. The agent has no
capability, so preflight checks none.

For each declared call, preflight runs `sudo -n -l <argv>` with the real command
line, which must succeed. Then it runs the same line with one extra argument,
which must fail. A success of the second is the warning "wider than declared".
This tests the real sudo of the host, at each version, and each file that grants
a rule. A `sudo -l <program>` with only the program fails for a rule that limits
the arguments, thus preflight always gives the whole line.

Preflight also reads `sudo -n -l` once and warns on what gives more than the
declarations ask for. Only a `NOPASSWD` rule counts, because the agent cannot
type a password. Thus the default rule of openSUSE, which asks for a password,
gives no warning. The warnings are:

- a rule of `ALL`, a rule with `*` or `?` in its arguments, and a rule with no
  arguments for a declared program
- a `SETENV` tag
- `!env_reset`, or an `env_keep` that names `LD_*`, `PATH` or `SYSTEMD_*`
- a rule that runs as `(ALL)` and not as root only
- the `osapi` user, or the unit through `SupplementaryGroups=`, in a group that
  no installed behavior declares
- the `osapi` user in `docker`, `disk`, `shadow`, `root`, `lxd`, `libvirt`,
  `sudo`, `wheel` or `admin` when no installed `RootEquivalent()` behavior
  declares that group. Each of them gives root, or each secret of the host,
  without sudo.

The warning names the line of `sudo -n -l`. The agent still starts. The admin
removes the wide rule and installs the rendered file. A text check misses a wide
class such as `[!-~]`, which has no `*` and no `?`. The probe with the extra
argument finds it.

## Who may call a privileged write

**Build now.** A write that can reach root, or that makes a trust decision for
the host, is `.AdminOnly()`. Such a write is each write and action of a behavior
with a declared call or a privileged step, also through a behavior that it uses,
each write of the trust store of the certificate behavior, and each write of
docker and image.

The unit of admin only is the permission, not the method. In osapi today,
`authtoken.AdminOnly(p)` is true when a method that needs `p` is marked, and
`authtoken.Check` fails with "`<permission>` is AdminOnly on `<a>` but not on
`<b>`" when the methods of one permission do not agree. Thus each write method
of sysctl shares `sysctl:write`, and when one of them reaches root, the whole
permission is admin only. Each action of a behavior shares `<behavior>:execute`,
so one action that reaches root makes each action of the behavior admin only,
unless the action that reaches root has a verb of its own with `.PermitAs`.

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
  admin-only permission, and when it issues a token with an admin-only direct
  permission. The entry names the role or the token and the permission.
- `behavior validate` and the tests of `authtoken` cover both paths: a built-in
  role without the permission, and a custom role and a token with it.

The tradeoff is a large one. Today the declared calls are in certificate,
docker, image, interface, ntp, service and sysctl, and file, dns, route and
schedule reach one through managedfile or netplan
(`osapi dsl behavior get --json`, the `sudo` and `uses` fields). Each other
behavior that runs a program with sudo moves to a declared call or a privileged
step in the same work. Thus after the build:

| Built-in role | What it loses                                                                                                                                                                         |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `automation`  | each `write` permission that needs root, such as `file:write`, `package:write`, `sysctl:write`, `service:write`, `certificate:write`, `ntp:write`, `interface:write` and `user:write` |
| `operator`    | each `execute` permission of an action that needs root, such as a reboot of `power` and a signal of `process`. It keeps each read, `job:write` and the actions that need no root      |
| `read`        | nothing. A read never makes a privileged call                                                                                                                                         |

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

**Now: off by default.** The agent refuses each command exec, command shell and
docker exec job unless `agent.command.enabled` is true. The agent makes the
check, so a forged NATS message is refused too, not only an API call. When it is
on, a command runs as the user of the agent. Under this design, that user is
`osapi`, which can do very little, and the command gets no capability. It can
use the rendered rules, as a taken-over agent can.

Either operation is a root shell for a job sender when the agent is root. It is
a shell as `osapi` when the agent is not.

Docker exec is a behavior now: the `exec` action of the `docker` behavior
(osapi-io/osapi#994). Its permission is `docker:exec`, from
`.PermitAs(types.VerbExec)`, and only the admin role gets it
(osapi-io/osapi#1136). It reads `h.CommandEnabled` and refuses the call when
`agent.command.enabled` is false. It runs `docker exec` with sudo, as each write
of the behavior does. docker is a container runtime, thus its calls are marked
`RootEquivalent()`.

**Later: a behavior, like the others** (osapi-io/osapi#1910). Command exec
becomes a behavior. It declares one privileged step, marked `RootEquivalent()`.
To let commands run as root, an admin installs the sudoers file that
`behavior sudoers get --name command` renders. That file is the opt-in. Without
it, no command runs as root, whatever a job asks.

The two platform changes that it waited for are built: action methods, because
`exec` is not create, update or delete, and the `execute` permission of an
action. Until command exec is a behavior, `agent.command.enabled` is the switch.

A missing typed operation becomes its own behavior. It is validated and safe to
run twice, so it is a better answer than command exec.

## Skills

**Build now.** The build-a-behavior skill asks first whether a write needs root.
If it does, the skill declares a call or a privileged step, never a sudo call in
the code alone. It reads [the rule](#the-rule) through the DSL commands, and
runs `behavior validate --json` until it reports nothing.

**Later** (osapi-io/osapi#1909). A new skill, `break-a-behavior`, reads
`behavior privileges get --json` and tries to get past each rule. Each way past
that it finds becomes a probe in `behavior validate`.

## Hand-written providers

They stay as they are and need root. An audit of them under `User=osapi` and
`ProtectSystem=strict` found the reads work, and most writes do not:

| Works unprivileged                                                                                                        | Fails                                                                                  |
| ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| Reads: services, NTP, timezone, packages, DNS, routes, logs; ping where `net.ipv4.ping_group_range` has the agent's group | cron (`/etc/cron.d`), service unit files (`/etc/systemd/system`)                       |
| hostname, timezone, power and service actions, through sudo                                                               | NTP sources (`/etc/chrony/sources.d`)                                                  |
|                                                                                                                           | netplan (`/etc/netplan`, `/run`), packages, users and groups, SSH keys (`ProtectHome`) |

Process signal is not a hand-written provider. The process behavior runs `kill`
through sudo today (osapi-io/osapi#1112). It moves to a privileged step, as
[Privileged steps](#privileged-steps) says.

A ping needs no sudo rule and no capability, but the group of the agent must be
in `net.ipv4.ping_group_range`. The agent sends it on an ICMP datagram socket,
also as root. The default of the kernel, `1 0`, permits no group. systemd's
`50-default.conf` permits each group on Debian, Ubuntu and Fedora, and the lab
sets it again in `90-osapi-ping.conf`. The agent warns at each start when no
group of the agent is in the range, also without privilege escalation.

Some sudo grants they use are root whatever the arguments: `chown` of any path,
`apt-get install`, `systemctl start` of any unit, `useradd -u` and `-G`,
`chpasswd -e`. A provider gets least privilege when it moves to a behavior,
which is one more reason to move it.

## Not planned yet

AppArmor (osapi-io/osapi#1911), as an optional profile rendered from the same
`Writes`, `Reads` and `Runs`. It can only remove permissions. Thus it limits a
root agent, but it does not replace sudo. SELinux, when somebody asks: its rules
are labels, not paths, and harder to render.

## Order of work

1. Done: preflight runs one `sudo -n -l` and gives warnings, not a refusal
   (osapi #693, #694).
2. Done: command exec and docker exec off by default (`agent.command.enabled`).
3. Build now, in osapi-io/osapi#1907: the declared calls with segments and the
   table of paths, the denylist, the probes through the real sudo in CI and the
   matcher in `behavior validate` and `just test`, the check of the fake host,
   the preflight probes and warnings, `privileges get`, `sudoers get` and
   `systemd get` in the `behavior` group, the unit with no ambient capability
   and the base bounding set of sudo, the `Defaults` line and `Groups(...)`, and
   the rule in the output of `osapi dsl behavior spec get`, which
   CONTRIBUTING.md and the build-a-behavior skill link to. Also: no privileged
   call in a read, `.AdminOnly()` for each write that can reach root with the
   privileged grant in `role get` and the audit log, and the integration write
   examples as `osapi` under the real unit in CI.
4. Build now: `Privileged`, `Escalate` and `osapi agent privileged`, with
   `.Secret()` fields, sysctl first, the signal step through `pidfd`, and a
   privileged step or `RootEquivalent()` for each behavior that declares a
   program on the denylist. The silent apply failure is fixed (osapi #692).
5. Build now: a user for each component, and its pages in the osapi docs. gohai
   first adds to the spec of each collector what it needs privilege for
   (osapi-io/gohai#817). The agent reads it to tell which facts it cannot have.
6. Build now: one docs page for the privileges of the agent, which replaces
   `architecture/security.md`'s privilege part and
   `operate/secure/agent-hardening.md` (osapi-io/osapi#1908).
7. Build now, in osapi-lab: `lab_least_privilege`, which runs each component of
   the lab as its own user, and each agent as `osapi` with the rendered files,
   as [osapi-lab](../osapi-lab/README.md#each-component-as-its-own-user)
   describes (osapi-io/osapi-lab#115).
8. Later: the `break-a-behavior` skill (osapi-io/osapi#1909).
9. Later: command exec as a behavior (osapi-io/osapi#1910). Docker exec is one
   (osapi-io/osapi#994).

Two problems found during this work are fixed. The agent no longer replaces a
key that it cannot read (osapi #695). `osapi client agent delete` removes the
key of an enrolled agent (osapi #696). It is now
`osapi client admission revoke`.

## Where this connects

[Running commands](exec.md) tells what runs a command and when sudo applies.
[Behaviors](behaviors.md) has the declarations that the calls and steps join.
[Built-in behaviors](built-in-behaviors.md) has the decisions of each behavior
that osapi ships. [Agent identity](agent-identity.md) tells which messages the
controller believes. That is a different question from what the agent can do.
[osapi-lab](../osapi-lab/README.md) runs each component as its own user, as this
page says.

______________________________________________________________________

Written from `internal/agent/preflight.go`, `internal/exec/`,
`internal/behaviors/sysctl/`, the `Sudo` declarations under
`internal/behaviors/`, `cmd/root.go` (`skipConfigCmds`),
`docs/docs/sidebar/operate/secure/agent-hardening.md`,
`docs/docs/sidebar/operate/join.md` and a by-hand run on the lab's debian-1.
