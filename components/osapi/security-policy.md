# The security policy of the agent

osapi loads a policy of the kernel: an SELinux module on Fedora, RHEL and
openSUSE, and an AppArmor profile on Debian and Ubuntu. The SELinux module lets
systemd make the mounts of a
[unit of the broker](root-broker.md#the-sandbox-of-a-call). The policy of the
agent limits what the agent reads and runs, under the sandbox of
[its unit](install.md#the-agents-unit). The policy of a call limits the unit of
each declared call of the broker, under the sandbox of that unit. One generator
writes both policies from the declarations of the behaviors and the collectors
([ADR 0014](../../adr/0014-own-security-policy.md)).

## The SELinux module

systemd makes a mount point in the empty `/etc` for each path that the unit
binds. The targeted policy of Fedora and openSUSE does not let `init_t` make a
file of some types. Examples are `net_conf_t` (`/etc/hosts`,
`/etc/resolv.conf`), `ld_so_cache_t`, `hostname_etc_t`, `machineid_t`, a
`cert_t` directory and the `selinux_config_t` directory. The policy does not
audit the refusal, so `ausearch` shows nothing. The unit fails with
226/NAMESPACE, and the journal has
`Failed to create destination mount point node`.

Thus osapi loads its own SELinux module. The default policy of the host stays
on. The agent runs in its own domain, `osapi_agent_t`, which the module also has
([The policy of the agent](#the-policy-of-the-agent)). The module also has the
domain of each confined call ([The policy of a call](#the-policy-of-a-call)).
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
  declared call and `unconfined_service_t` for a step of the broker. A program
  that the agent runs stays in `osapi_agent_t`, so it needs no transition.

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

## The policy of the agent

The agent gets its own SELinux domain, `osapi_agent_t`, and its own AppArmor
profile, `osapi-agent`. Thus the policy of the kernel also limits what the agent
reads, under the sandbox of [its unit](install.md#the-agents-unit). A host gets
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
| `ReadsFiles` of each behavior: what the code of its providers reads as the agent            | read                |
| The files of the agent in the install: its config and its state                             | read, write         |
| The socket of the broker, `/run/osapi/privileged.sock`                                      | connect             |
| The NATS server and the interfaces of the host: tcp, udp, netlink                           | network             |

The calls of the broker are not in the model of the agent, because they do not
run in the agent. [The policy of a call](#the-policy-of-a-call) has a model of
its own for the unit of each call.

Two renderers take the model. The SELinux renderer adds `osapi_agent_t` to the
CIL module, with an `allow` rule for each rule of the model. A path gets the
type of its longest entry in a table of labels, such as `var_t` for `/srv`. The
paths of `/etc` get theirs from `etcLabels` in the same way. A path with no
label stops `go generate`, and `osapi install` refuses it.

The AppArmor renderer writes the profile `osapi-agent`, with
`<abstractions/base>` and a rule for each rule of the model. A path of the
profile is clean and absolute, or a `~/` path for a read or a watch. It has no
white space, such as a tab or a newline, and none of the characters
`"{}[]*?^,!\`. A program is a name with no `/`. Each other target stops the
renderer, because one bad path stops `apparmor_parser` for the whole profile.
AppArmor checks the run of a program at the file that a link names. Thus the
`run` of a program that is a link also gets a rule for that file, from
`apparmorLinks`. On Ubuntu 26.04, `uname`, `id` and `df` of `/usr/bin` are links
to files of uutils or of GNU coreutils. `apparmorLinks` also has the files
outside the directories of programs that netplan runs by their path.
`netplan generate` and `netplan apply` run `/usr/libexec/netplan/generate`, and
`netplan apply` runs `/usr/libexec/netplan/configure`.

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
`internal/behavior`, which only root can read ([Checks](privileges.md#checks)).
`osapi agent policy get --kind selinux` prints the module, and `--kind apparmor`
prints the profile. `osapi agent policy status` also tells whether AppArmor is
enabled and whether the kernel has the profile. It reads both, and the modules
of SELinux, through the `apparmor` and `selinux` collectors of gohai.

CI and the lab find what the declarations do not have. After the suite, each
`vm` job of Go Integration prints the denials of its VM. It reads them with
`ausearch` on Fedora and openSUSE, and with `journalctl` of the kernel on Ubuntu
and Debian. The job fails on a denial that names a type of the module, such as
`osapi_agent_t` or `osapi_call_ntp_systemctl_t`. It also fails on a denial of a
profile of osapi: `osapi-agent` or `osapi-call-<behavior>-<program>`. It prints
a denial of a different program, and does not fail on it.
`.github/scripts/int-vm.sh selftest` checks that filter on a sample of each
kind. In the lab, after `just int` on each VM, `ausearch -m AVC,USER_AVC` shows
the denials of `osapi_agent_t` and of each `osapi_call_*_t` on fedora-1 and
opensuse-1. On ubuntu-1 and debian-1, `journalctl -k` shows the `apparmor=`
lines of `osapi-agent` and of each `osapi-call-*`. The report of
`osapi dsl behavior verify` reads the same records. Each record is a collector
read, a program, a write of a call or a label that has no declaration. The fix
goes in the declaration, so that the other policy gets it too. SELinux does not
record each refusal. Thus a run with no record does not show that the policies
let each access. A run of the suite that passes on each VM shows it.

The `Reads` of a collector come from the list of gohai (gohai v1.26.0,
osapi-io/osapi#2274). `collectors.List` adds each gohai extension of the binary,
from `get --json` of the extension command of gohai. Those reads are the reads
of the extension on an empty host of each platform. They also have the reads
that it declares for a host with content, with `collector.ContentReads` (gohai
v1.30.0, [Content](../gohai/collectors.md#the-reads-of-a-host-with-content)). A
read that starts with `~/` is a read in the home of each user that the host
lists. Its first directory is a key of `homePathLabels`, and the read names a
path below that directory. Both renderers refuse each other `~/` read. AppArmor
gets `/**/<path>{,/**} r`, because a home can be outside `/home`, and a read of
a directory is a read of each path below it. That rule matches at each depth, so
`~/shadow` would match `/etc/shadow`. A whole `~/.ssh` would have the private
keys of each user. SELinux gets `search` on the types of homes in a table. It
also gets the read of the type of the first directory: `ssh_home_t` for `.ssh`
and `config_home_t` for `.config`. On fedora-1 of the lab,
`matchpathcon /srv /home/u/.config` gives these types, and opensuse-1 has the
same. Such a type covers each file of that directory of each user. Thus
`ssh_home_t` covers the private keys in `~/.ssh`, and a read of `~/.config/acme`
gives each file of each `~/.config`. Only the modes of those files keep them
closed.

A program gets its type from `programLabels`, or `bin_t` when it has no entry.
The enforcing runs of `just int` in the lab check the `bin_t` of each built-in
program. Nothing checks the program of a gohai extension. Thus a program that an
extension runs needs an entry, `bin_t` too, and the renderer refuses it without
one. `mdadm` is `mdadm_exec_t` on fedora-1 and opensuse-1. The rule `policy`
cannot check that an entry is the type that the host gives.

`zypper list-updates` runs `gpg` on the keys of the rpm database, and `gpgsm`
for its version. Both are `gpg_exec_t`, and the needs of `zypper` run them. `df`
reads the attributes of each mount point. `ProtectKernelTunables=yes` of the
unit of the agent mounts the file `/proc/mtrr`, of the type `mtrr_device_t`. On
Fedora, systemd also mounts the `memory.pressure` of the cgroup of the unit, of
the type `cgroup_memory_pressure_t`. Thus the SELinux rules of `statfs` also let
the agent read the attributes of those types. `systemctl` and `timedatectl` read
the type of the filesystem of the cgroups, so their needs have `statfs` too.
Fedora labels `/proc/pressure` `proc_psi_t`.

On openSUSE, the image ships `/var/tmp/zypp.tmp` with no SELinux label. Each
file that zypper moves from there into `/var/cache/zypp` keeps the type
`unlabeled_t`. No rule may allow that type, so an enforced policy denies zypper
each read of the file. Thus the preflight of the agent reads the label of each
file of `/var/cache/zypp` (osapi-io/osapi#2272). A file with `unlabeled_t`, or a
label that SELinux keeps from the agent, gives the warning `zypp`. The fix is to
remove `/var/tmp/zypp.tmp`, then to run `zypper clean --all` and
`zypper refresh`, as root.

## The policy of a call

The unit of each declared call of the root broker gets its own SELinux domain
and AppArmor profile
([ADR 0066](../../adr/0066-each-root-call-and-step-is-confined.md)). Thus the
kernel limits the call a second time, under the
[sandbox of its unit](root-broker.md#the-sandbox-of-a-call). A name has the
behavior that declares the call and the program of the call:

| Declared call                  | SELinux domain                   | AppArmor profile               |
| ------------------------------ | -------------------------------- | ------------------------------ |
| `systemctl restart chronyd`    | `osapi_call_ntp_systemctl_t`     | `osapi-call-ntp-systemctl`     |
| an `rsync` call of acme.backup | `osapi_call_acme_backup_rsync_t` | `osapi-call-acme.backup-rsync` |

A domain has `_` in place of each character that is not a lowercase letter or a
digit. Two calls of different behaviors can give one domain, such as the `rsync`
call of acme.backup and the `backup-rsync` call of acme. Such calls stop
`go generate` and are a problem of `behavior validate`. The calls of one
behavior that run one program share a domain and a profile, which have what each
of the calls declares. Thus `systemctl restart chronyd` and
`systemctl reset-failed chronyd` of ntp have one domain. The unit of each call
still has its own bounding set and its own binds. `osapi agent policy get` gives
the domain and the profile of each call of the binary.

`internal/securitypolicy` makes a model of each unit. It has the accesses of the
model of the agent, and two more. `capability` is a capability of Linux, and
`manage` is a start and a stop of a unit of systemd. Each declaration of the
calls gives rules of the model:

| Declaration                                | Rules of the model                                                                                                                                      |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `.Writes(...)` of a call                   | `write` of each `path.Match` pattern, and of each path below it                                                                                         |
| `.WritesNothing()` of a call               | no rule                                                                                                                                                 |
| `.Needs(...)` of a call                    | `capability` of each, as the bounding set of the unit has it: `CAP_SYS_TIME` and `CAP_WAKE_ALARM` only with `Relaxes(ProtectClock)`                     |
| The program of a call                      | `run` of the program, with its `programNeeds` and its `rootNeeds`                                                                                       |
| `Relaxes(...)` of the behavior or the call | `write` of the trees that the setting opens: `/proc/sys` and `/sys` for `ProtectKernelTunables`, `/dev` for `PrivateDevices`, `/home` for `ProtectHome` |
| The unit itself                            | `read` of each file, `write` of the private `/tmp` and of the streams in `/run/osapi/privileged`, and `network` of unix and netlink                     |

`rootNeeds` is what a program does as root for a call, past what it does for the
agent. `systemctl` connects to the private socket of systemd,
`/run/systemd/private`. `manage` lets it start and stop each unit, because
systemd checks the `service` class on the type of the file of the unit. `ip`
changes a link through netlink, and `netplan apply` runs `ethtool`, `ip`,
`systemctl` and `udevadm`. `udevadm` asks udev on its control socket and on its
Varlink socket, and sets a link through an inet datagram socket.

The domain does not limit a read. A call declares only the files that its
program reads as input, and the program reads more, such as its libraries and
its locale. The allowlist of `/etc` of the unit keeps the secrets of `/etc` out
of the view of the program ([ADR 0013](../../adr/0013-call-unit-allowlist.md)).

The SELinux renderer writes the rules of a unit as it writes those of
`osapi_agent_t`, with the name of the unit in place of `osapi_agent`. The domain
has the attributes `domain` and `daemon`. Its entry is the type of the file of
its program, from `programLabels` or `bin_t`, because systemd starts the program
in the domain. `init_t` may change to the domain, also under `NoNewPrivileges`,
and the domain uses the descriptors of the streams that systemd opens for it. A
read of each file is a read of the attribute `file_type` and of `nsfs_t`.
`nsfs_t` is the type of the filesystem of the namespaces in `/proc/<pid>/ns`,
which a program of systemd compares with those of PID 1. A write is a write of a
type, such as `etc_t` for `/etc/netplan/*`. Thus the domain can write each file
of that type that the unit shows it. The unit keeps each other path read-only.

The AppArmor renderer writes a profile with `<abstractions/base>`,
`attach_disconnected` and the signal to its own label, as for the agent. A write
keeps its pattern, such as `/run/chrony/*{,/**} rwk`, and a read of each file is
`/** r`. The program of a call asks a service of D-Bus as root, such as
`timedatectl set-timezone`. Thus the profile of a unit lets each method of a
service that its program calls. The profile of the agent lets only the read
methods of `busMethods`.

The broker starts the unit of a confined call with
`SELinuxContext=system_u:system_r:<domain>:s0` and `AppArmorProfile=-<profile>`
([The sandbox of a call](root-broker.md#the-sandbox-of-a-call)). The `-` lets
the unit start on a host whose AppArmor did not load the profile. For a
transient unit, systemd takes the SELinux context as a string, with no `-`. A
host with no SELinux does not use the context, and the install loads the domain
on a host with SELinux. The domains are in `osapi.cil`, and the profiles are in
the file of the profile of the agent, `/etc/apparmor.d/osapi-agent`. Thus
`osapi install` loads them with the policy of the agent, and `osapi uninstall`
removes them with it. The span `privileged.call` has `osapi.privileged.domain`,
the domain of the call.

Each renderer gives the list of the rules of the model that it wrote. A test
makes the model of each unit of `behavior.All()`, and fails when the list of a
renderer is not equal to it. Golden files in `internal/securitypolicy/testdata`
hold the policy of units with each declaration. For each rule of a unit that a
renderer cannot write, `osapi dsl behavior validate` gives a problem of the rule
`policy`:

```text
call acme rsync: /mnt/backup/* has no SELinux label in securitypolicy: add it to pathLabels
```

An extension declares its calls in the same DSL. Thus a build of
[osapi xbuild](xbuild.md) confines its calls in the same way. Its powers name
each such call with its domain and its profile, in `confined`
([The approval of an extension](extensions.md#the-approval-of-an-extension)).

### The units with no domain

Some units get no domain and no profile:

- The unit of a call that is `RootEquivalent()`. No shape of its arguments makes
  it safe, so it can do what root does by design, and a domain gives it no new
  limit. `install` and `package` are root-equivalent by design. The calls of
  `package`, `docker`, `service` and `updates` are root-equivalent.
- The unit of a call that writes each file, such as a call of `package`. Such a
  call has `Writes("*")`, or `Relaxes(ProtectSystem)` on the call or its
  behavior.
- The unit of a privileged step, such as each step of `install`. A step runs the
  code of osapi, which can use a service of D-Bus or a socket that no
  declaration names. An example is the `checkpoint-destroy` step of `netconfig`,
  which destroys a checkpoint of NetworkManager over D-Bus.

These units stay as they are. On SELinux, the unit of a call runs in `init_t`,
and the unit of a step in `unconfined_service_t`. The transitions of `dnf`,
`zypper` and `docker` in the module stay. On AppArmor, they have no profile. The
sandbox of the unit and the checks of the broker limit them.
[ADR 0066](../../adr/0066-each-root-call-and-step-is-confined.md) gives each of
these units a domain and a profile, and the code does not do that yet.

## What this page does not cover

A limit of what a call reads. The domain and the profile of a call let it read
each file that its unit shows it
([The policy of a call](#the-policy-of-a-call)).

______________________________________________________________________

Written from `internal/securitypolicy/`, `internal/behavior/confine.go`,
`internal/behaviors/install/` and `internal/initsys/initsys.go` at osapi
8d36835ac5.
