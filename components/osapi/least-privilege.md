# Least privilege

A design, partly built. The agent runs as root today. This page records how it
runs as an `osapi` user that can do only what its enabled behaviors allow. The
parts that osapi-io/osapi#1907 builds are marked **Build now**: the declared
sudo calls, the rule for them, the checks, the preflight warnings, the no
capabilities for the agent, a user for each component, and a lab that runs each
component that way.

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
checks.

The second attacker is why a narrow sudoers line is not enough on its own. A
rule can name one program and one directory, and still let the `osapi` user
choose what root does. The user writes a file into that directory, and root
applies it. Every grant on this page is checked against that attacker. A
behavior whose grants are root whatever we do, such as package install or user
management, says so.

## Order of preference

For each operation that needs privilege, use the first that works:

1. **The agent's own files.** No sudo and no capability.
2. **A request to a systemd daemon over D-Bus.** hostnamed, timedated, logind
   and systemd itself run as root outside the agent's sandbox. Hostname,
   timezone, reboot and service actions go this way.
3. **sudo, for one declared call of one behavior.** Only the calls below.

polkit can authorize step 2 without sudo. But polkitd is not on each
distribution, and it has two rule formats. Thus it is not the baseline.

## Declared calls

**Build now.** A behavior declares each call that it runs with sudo: one
program, and the exact shape of its arguments. The declaration is the one
source. osapi renders the sudoers file from it. The agent-hardening page of the
docs, the agent preflight and `osapi dsl behavior get` print the same data.
Nobody writes a sudoers rule by hand.

Today `behavior.Sudo` and `behavior.SudoOnPlatform` name a program and nothing
else, and the hardening page has sudoers lines that a person wrote.
`osapi dsl behavior get --json` prints the programs of each behavior. Each moves
to a declared call or to a privileged step.

```go
behavior.Sudo("/usr/bin/systemctl", "start",
	behavior.OneOf("chrony.service", "ssh.service")),
behavior.Sudo("/usr/sbin/netplan", "apply"),
behavior.SudoOnPlatform(behavior.PlatformDebian,
		"/usr/sbin/update-ca-certificates", behavior.NoArgs),
```

A string is a literal argument. The variable parts are bounded:

| Part                        | Renders as                                                                  |
| --------------------------- | --------------------------------------------------------------------------- |
| `"apply"`                   | the literal word, with sudoers escapes for `,`, `:`, `=` and `\`            |
| `behavior.OneOf(a, b, ...)` | one rule for each value                                                     |
| `behavior.Class(set, n, m)` | one rule for each length from `n` to `m`, the class repeated to that length |
| `behavior.NoArgs`           | `""`, which lets the program run with no argument and with nothing else     |
| `behavior.Regex(re)`        | an anchored `^...$` rule. Only with `NeedsSudo("1.9.10")` on the same call  |

The agent runs the absolute path of the declaration, not a name from its `PATH`.
A method with a call of its own declares it with `.Sudo(...)` in the same shape.
`osapi dsl behavior validate` refuses a call that renders more than 32 rules. A
person reads each rule in `sudo -l` and on the hardening page, and preflight
names a rule by its line. 32 lines of one call fit on one screen. A call that
needs more is a privileged step. That costs one more process, and its check runs
in Go as root, not in sudo.

A class that holds each digit is not a safe bound. A rule that lets root signal
each PID up to seven digits signals PID 1 and the processes of each other
component. Thus no rule signals a PID as root. The process behavior sends a
signal through a privileged step, which refuses PID 1, the PIDs of osapi itself
and the system services that its `Refuses` list names. The step makes that check
as root.

### The rule

The text of the rule has one place: the description of the DSL itself.
`osapi dsl behavior spec get` prints it with the `Sudo` field. Thus an agent
learns the rule through the command. osapi's CONTRIBUTING.md, the
build-a-behavior skill and this page link to that command, and copy no text.
Until the build, the list below is the design of that text. The build moves it
into the command, and the list goes from this page. `behavior validate` checks
each part of it.

- Name one absolute program and its exact arguments.
- Never put `*` or `?` in an argument. In a sudoers argument, each of them
  matches a space too. Thus each matches an extra argument.
- Write a call with no argument as `""`. A program with no arguments in a
  sudoers rule permits each argument.
- Write a variable argument as a bracket class, repeated to a fixed length. The
  class never holds a space, `,`, `:`, `=` or `\`, and its first character is
  never `-`. This form works on sudo 1.9.9, the sudo of Ubuntu 22.04.
- Use a `^...$` regular expression only where the page of the behavior says that
  it needs sudo 1.9.10 or later.
- Never permit a shell, an interpreter, an editor or a pager, a container
  runtime, a package manager with free options, a file tool (`chown`, `chmod`,
  `cp`, `mv`, `tee`, `install`, `dd`), a user or group tool, or a program that
  starts a different program, such as `env`, `xargs` or `find`.
- A step that needs one of those programs runs through a privileged step, or is
  marked `RootEquivalent()`, and the docs page of the behavior says so.
- Each rule is safe when the agent's own checks are skipped.

The program list is a denylist in osapi. `behavior validate` fails on a listed
program unless the call is in a privileged step or marked `RootEquivalent()`,
and names each behavior that declares one. The build decides for each one, and
the page of the behavior records the decision.

## Privileged steps

A behavior declares work that no argument shape can make safe as a privileged
step. A privileged step is a typed function that runs as root, and that checks
its own input there.

```go
behavior.Privileged("apply", Apply).
	Describe("Write osapi-<key>.conf and set the value in the kernel").
	Arg("key", `[a-z0-9_.-]{1,128}`).
	Arg("value", `[A-Za-z0-9_. -]{1,64}`).
	Refuses("kernel.core_pattern", "kernel.modprobe", "kernel.usermodehelper.*").
	Writes("/etc/sysctl.d/osapi-*.conf").
	Runs("/usr/sbin/sysctl"),
```

A write method calls `Escalate(ctx, "apply", input)`. When the agent is root,
`Escalate` calls `Apply`. When it is not, `Escalate` runs
`sudo /usr/bin/osapi agent privileged sysctl apply`, and writes the input as
JSON on standard input. The sudoers rule has no variable part. It is the program
and the three words, which renders as one exact rule on each sudo version. The
command is hidden from `--help`, and only sudo runs it. It decodes the input,
checks the patterns and the `Refuses` list again, and calls `Apply`. The same Go
code runs on the two sides of sudo. Thus root still makes the checks that a
taken-over agent skips, and the agent cannot skip them there.

The cost of the input on standard input: the log of sudo shows only the fixed
command, not what root did. Thus the step writes the record itself. As root, it
writes one entry to the journal of the host, through the socket of the journal,
not through the output of the agent. The entry has the behavior, the step, the
decoded input and the result. A taken-over agent cannot remove that entry,
because the agent does not write it.

`RootEquivalent()` marks a call or a step that no shape and no check can make
safe. The docs page of the behavior says so, and the operator turns it on
knowingly.

managedfile becomes a library that `Apply` calls, because the agent no longer
writes `/etc/sysctl.d` itself. Thus its `chown` runs as root inside the step,
and no rule grants `chown`.

## What each behavior puts on a host

Two files per behavior that has a declared call or a privileged step, both
rendered from the declaration:

| File                                                              | Contents                                                                                                                                                          |
| ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/etc/sudoers.d/osapi-<behavior>`                                 | The rules of each call and step, such as `osapi ALL=(root) NOPASSWD: /usr/bin/osapi agent privileged sysctl apply`                                                |
| `/etc/systemd/system/osapi-agent.service.d/osapi-<behavior>.conf` | The step's `Writes` as `ReadWritePaths=`, and any sandbox setting the step must relax. sysctl turns off `ProtectKernelTunables`, because `/proc/sys` is under it. |

A program that sudo runs stays in the agent's sandbox. Root does not escape
`ProtectSystem=strict`, so the unit must open each path a step writes. Opening
it in the sandbox does not let the `osapi` user write there: the directory is
still root-owned, and the agent does not hold `CAP_DAC_OVERRIDE`. Only the step,
as root, writes.

systemd adds up `ReadWritePaths` across drop-ins, so each behavior's file stands
alone. The base unit, `osapi-agent.service`, is static: `User=osapi`,
`ProtectSystem=strict`, the hardening settings, and the agent's own state in
`/var/lib/osapi` and `/etc/osapi/pki`.

The glob form of the rules works on sudo 1.9.9 and later. A `Regex` part needs
sudo 1.9.10. Ubuntu 22.04 has sudo 1.9.9, thus a rule that a behavior of osapi
ships uses only the glob form, unless its page names the newer sudo. `sudo -V`
prints the version of a host.

### Rendering them

`behavior get` renders both. They are part of what the behavior is, like its
methods. `--section` prints one part of `get`, so the default output stays a
short summary and never prints the files:

```sh
osapi dsl behavior get --name sysctl                       # the summary, with a short Privileges part
osapi dsl behavior get --name sysctl --section privileges  # the calls and steps, what they write, run and refuse
osapi dsl behavior get --name sysctl --section sudoers     # the sudoers file, styled to read
osapi dsl behavior get --name sysctl --section systemd     # the drop-in, styled to read
osapi dsl behavior get --name sysctl --section sudoers --json
# {"path": "/etc/sudoers.d/osapi-sysctl", "content": "..."}
```

The text output is styled for a person: headings, indents and color. It is not
the file. The file is the `content` field of the JSON, and installs use that.

The section names are the headings `get` prints today, `behavior`, `uses`,
`used-by`, `methods`, `types`, `settings` and `telemetry`, plus `privileges`,
`sudoers` and `systemd`. Without `--section`, `--json` gives every part, `sudo`,
`privileged`, `root_equivalent`, `sudoers` and `systemd` included.

The agent-hardening page of the docs is generated from the same JSON for each
behavior. Thus the page, the preflight and `get` cannot show different rules.

The rule names the agent user and the binary path. They default to `osapi` and
`/usr/bin/osapi`, and `--agent-user` and `--binary` change them. `get` reads no
config, so its output depends only on the binary and the flags. A call that a
behavior declares for one platform renders for the platform of the host that
runs `get`. `--platform` names a different one.

### Installing them

The admin installs them. The agent never writes its own grants.

```sh
osapi dsl behavior get --name sysctl --section sudoers --json | jq -r '.content' > /tmp/osapi-sysctl
sudo visudo -cf /tmp/osapi-sysctl
sudo install -m 0440 -o root -g root /tmp/osapi-sysctl /etc/sudoers.d/osapi-sysctl

sudo mkdir -p /etc/systemd/system/osapi-agent.service.d
osapi dsl behavior get --name sysctl --section systemd --json | jq -r '.content' \
  | sudo tee /etc/systemd/system/osapi-agent.service.d/osapi-sysctl.conf
sudo systemctl daemon-reload && sudo systemctl restart osapi-agent
```

`visudo -cf` comes first because a file in `sudoers.d` with a syntax error
breaks sudo for every user on the host. Ansible does the same with `copy` and
`validate: visudo -cf %s`. To turn a behavior off, remove its two files.

### macOS

launchd has no sandbox, so a behavior brings only its sudoers file, in
`/private/etc/sudoers.d`. The plist runs the agent with `UserName=osapi`, and it
is static. sysctl returns `ErrUnsupported` on macOS today, so its first
privileged step is Linux only.

## Capabilities

**Build now.** The agent has no capability. The unit has an empty
`CapabilityBoundingSet=` and no `AmbientCapabilities=`. Thus a process that
command exec starts has none too. Each capability is a grant that sudo does not
see and that no rule limits:

- `CAP_DAC_OVERRIDE`, `CAP_CHOWN` and `CAP_FOWNER` let the `osapi` user write or
  take each file of the host.
- `CAP_DAC_READ_SEARCH` lets it read each file, which includes the keys that
  [A user for each component](#a-user-for-each-component) keeps from the other
  components.
- `CAP_KILL` lets it signal each process.
- `CAP_NET_ADMIN` lets it change each interface, route and firewall rule.

An operation that needed one goes through a declared call or a privileged step.
The agent-hardening page of the osapi docs grants all six in its unit file
today. That page changes with this build, and it prints the unit that osapi
renders.

## A user for each component

**Build now.** Each component of osapi runs as its own system user. The agent
needs root for some writes, and gets it only through the rendered rules. The
NATS server and the controller need no root: each listens on a port above 1024,
and writes only its own files. When one of them runs as root, or as the user of
a person, a bug in it can read the keys of the others.

| Component   | Linux user         | macOS user          | Its files                                                                                                               |
| ----------- | ------------------ | ------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| NATS server | `osapi-nats`       | `_osapi-nats`       | its config, the JetStream store, the resolver files, its TLS key and `setup.creds`                                      |
| Controller  | `osapi-controller` | `_osapi-controller` | its config, its database, the vault key, `controller.creds`, `system.creds`, the signing keys that it uses, its TLS key |
| Agent       | `osapi`            | `_osapi`            | `/etc/osapi/osapi.yaml`, `/etc/osapi/pki` and `/var/lib/osapi`                                                          |

The names have the prefix `osapi-` because a distribution's package of the NATS
server can make a user named `nats`. Two programs with one user can read the
files of each other. macOS names an account for a daemon with a leading `_`,
such as `_www`. Thus osapi does the same there.

The rules for each component:

- Each component has its own config file. One config with the secrets of two
  components gives each of them the secrets of the other.
- The user of the component owns its files. A file has mode 0600 and a directory
  has mode 0700. Other users can read none of them.
- root owns the binary and the unit, with mode 0755 and 0644. Thus a component
  cannot change its own program or how it starts.
- The identity key of the NATS operator stays with the admin who made it. The
  controller gets only the signing keys of the join and of the revocation.
- On Linux, the unit has `User=`, `ProtectSystem=strict`, `NoNewPrivileges=yes`,
  and an empty `CapabilityBoundingSet=` for the NATS server and the controller.
  The agent keeps `NoNewPrivileges=no`, because sudo must raise its privileges.
- On macOS, the component is a launch daemon in `/Library/LaunchDaemons` with
  `UserName` and `GroupName`. The account is a hidden role account with no home
  and no login shell, which `dscl` creates.

The docs of osapi do not say this today. `operate/controller.md` and
`operate/nats.md` have no user and no file modes, and the unit of
`operate/join.md` runs the agent as root. The build adds the user, the files and
the unit or plist of each component to its page. The lab follows those pages,
and does not make rules of its own.

## Checks

**Build now.**

**`behavior validate` and `just test` match each rule.** They render the rules
of each call and step, and run probes through a matcher that has the glob rules
of sudo:

- `*` and `?` match `/` and a space
- `[...]` matches one character of the class
- `""` matches no argument
- a program with no arguments matches each argument

The real command line of each call must match. These probes must not match: an
extra argument, an option in a variable part, `;`, `|`, a newline, `../`, a
value that is longer than the bound, and a path that the call does not declare.
A probe that matches is a finding, and `just test` fails on it. `--json` names
the behavior, the call and the probe:

```json
{"behavior": "service", "call": "systemctl start", "rule": "probe-passed",
 "probe": "extra-argument",
 "message": "an extra argument matches the sudoers rule"}
```

The same run fails a rule that breaks [the rule](#the-rule), and a program on
the denylist that is not in a privileged step or marked `RootEquivalent()`.

**The fake host checks each call.** A behavior test fails when a method runs a
program with sudo, and the command line does not match a declared call. It also
fails when a method writes a path that only root can write, outside a privileged
step, or runs a program that only root can run there. Thus the declaration and
the code cannot become different.

**Preflight** fails the agent only when sudo cannot run without a password at
all. A program with no rule is a warning, because it fails only the operations
that need it. The agent has no capability, so preflight checks none. It lists
the rules once with `sudo -n -l`. It does not check each program with
`sudo -l <program>`, because that fails for a rule that limits the arguments.

Preflight also warns when the list gives more than the declarations ask for.
Only a `NOPASSWD` rule counts, because the agent cannot type a password. Thus
the default rule of openSUSE, which asks for a password, gives no warning. The
warnings are: a rule of `ALL`, a rule with `*` or `?` in its arguments, or a
rule with no arguments for a declared program. The warning names the line of
`sudo -n -l`. The agent still starts. The admin removes the wide rule and
installs the rendered file.

## Command exec and docker exec

**Now: off by default.** The agent refuses each command exec, command shell and
docker exec job unless `agent.command.enabled` is true. The agent makes the
check, so a forged NATS message is refused too, not only an API call. When it is
on, a command runs as the user of the agent. Under this design, that user is
`osapi`, which can do very little, and the command gets no capability.

Either operation is a root shell for a job sender when the agent is root. It is
a shell as `osapi` when the agent is not.

Docker exec is a behavior now: the `exec` action of the `docker` behavior
(osapi-io/osapi#994). Its permission is `docker:exec`, from
`.PermitAs(types.VerbExec)`, and only the admin role gets it
(osapi-io/osapi#1136). It reads `h.CommandEnabled` and refuses the call when
`agent.command.enabled` is false. It runs `docker exec` with sudo, as each write
of the behavior does. docker is a container runtime, thus its calls are marked
`RootEquivalent()`.

**Later: a behavior, like the others.** Command exec becomes a behavior. It
declares one privileged step, marked `RootEquivalent()`. To let commands run as
root, an admin installs the sudoers file that
`behavior get --name command --section sudoers` renders. That file is the
opt-in. Without it, no command runs as root, whatever a job asks.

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
`behavior get --section privileges --json` and tries to get past each rule. Each
way past that it finds becomes a probe in `behavior validate`.

## Hand-written providers

They stay as they are and need root. An audit of them under `User=osapi` and
`ProtectSystem=strict` found the reads work, and most writes do not:

| Works unprivileged                                                                                                        | Fails                                                                                  |
| ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| Reads: services, NTP, timezone, packages, DNS, routes, logs; ping where `net.ipv4.ping_group_range` has the agent's group | cron (`/etc/cron.d`), service unit files (`/etc/systemd/system`)                       |
| hostname, timezone, power and service actions, through sudo over D-Bus                                                    | NTP sources (`/etc/chrony/sources.d`)                                                  |
|                                                                                                                           | netplan (`/etc/netplan`, `/run`), packages, users and groups, SSH keys (`ProtectHome`) |

Process signal is not a hand-written provider. The process behavior runs `kill`
through sudo today (osapi-io/osapi#1112). It moves to a privileged step, as
[Declared calls](#declared-calls) says.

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
`Writes` and `Runs`. It can only remove permissions. Thus it limits a root
agent, but it does not replace sudo. SELinux, when somebody asks: its rules are
labels, not paths, and harder to render. polkit, as above.

## Order of work

1. Done: preflight runs one `sudo -n -l` and gives warnings, not a refusal
   (osapi #693, #694).
2. Done: command exec and docker exec off by default (`agent.command.enabled`).
3. Build now, in osapi-io/osapi#1907: the declared calls, the denylist, the
   matcher and its probes in `behavior validate` and `just test`, the check of
   the fake host, the preflight warnings, `--section` in `behavior get`, the
   generated hardening page, the unit with no capability, and the rule in the
   output of `osapi dsl behavior spec get`, which CONTRIBUTING.md and the
   build-a-behavior skill link to.
4. Build now: `Privileged`, `Escalate` and `osapi agent privileged`, with sysctl
   first, and a privileged step or `RootEquivalent()` for each behavior that
   declares a program on the denylist. The silent apply failure is fixed (osapi
   #692).
5. Build now: a user for each component, and its pages in the osapi docs.
6. Build now, in osapi-lab: `lab_least_privilege`, which runs each component of
   the lab as its own user, and each agent as `osapi` with the rendered files,
   as [osapi-lab](../osapi-lab/README.md#each-component-as-its-own-user)
   describes. `just int` runs on each VM, and each probe runs through the real
   sudo of the VM (osapi-io/osapi-lab#115).
7. One customer page that replaces `architecture/security.md`'s privilege part
   and `operate/secure/agent-hardening.md` (osapi-io/osapi#1908).
8. The `break-a-behavior` skill (osapi-io/osapi#1909).
9. Command exec as a behavior (osapi-io/osapi#1910). Docker exec is one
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
`internal/behaviors/`, `docs/docs/sidebar/operate/secure/agent-hardening.md` and
a by-hand run on the lab's debian-1.
