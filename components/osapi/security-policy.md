# The security policy of the agent

osapi loads a policy of the kernel: an SELinux module on Fedora, RHEL and
openSUSE, and an AppArmor profile on Debian and Ubuntu. The SELinux module lets
systemd make the mounts of a
[unit of the broker](root-broker.md#the-sandbox-of-a-call). The policy of the
agent limits what the agent reads and runs, under the sandbox of
[its unit](install.md#the-agents-unit). The policy of a call and of a step
limits the unit of each declared call and each privileged step of the broker. It
is under the sandbox of that unit. One generator writes both policies from the
declarations of the behaviors and the collectors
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
domain of each call and each step
([The policy of a call and of a step](#the-policy-of-a-call-and-of-a-step)). It
has the types of [the files of the trust](#the-files-of-the-trust) too.
`internal/securitypolicy` writes the module in CIL from the behaviors, and
`go generate` writes it to `internal/behaviors/all/gen/osapi.cil`. Thus
`behavior-gen-check` fails a behavior that changes it without the file. The
module has two more sets of rules. Each rule is in an `optional` block, so a
host whose policy does not have a type loads the rest:

- For each type of each path that a unit binds, and of each directory above one:
  `allow init_t <type>`. The rule lets `init_t` make the file or the directory
  and mount on it. `etcLabels` gives the types of each path in the targeted
  policy of each family, such as `ld_so_cache_t` on Fedora and `etc_t` on
  openSUSE for `/etc/ld.so.cache`. A path of the allowlist with no entry stops
  `go generate`.
- A program can have a domain of its own: `dnf`, `rpm` and `zypper` (`rpm_t`),
  `chpasswd` and `passwd` (`passwd_t`), and `docker` (`container_runtime_t`).
  `OwnDomain` in `internal/behavior/confine.go` has the list. For a declared
  call of such a program: `nnp_transition` and `nosuid_transition` from
  `init_t`. The domain of a step that runs one has its own transition
  ([Programs with a domain of their own](#programs-with-a-domain-of-their-own)).
  A program that the agent runs stays in `osapi_agent_t`, so it needs no
  transition.

The install of the agent, in `osapi install`, writes the module to
`/var/lib/osapi/privileged/osapi.cil`. It loads it with `semodule -i` on a host
where SELinux is enabled. It loads the module when that file differs from the
module of the binary, or when the store of the policy does not have it. It loads
a staged copy, and writes `osapi.cil` only after `semodule` loaded it: a load
that fails is tried again at the next install. After the load, it labels the
files of the trust with `restorecon`. `osapi uninstall` removes the module with
`semodule -r osapi`, as the last thing that it does.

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
run in the agent.
[The policy of a call and of a step](#the-policy-of-a-call-and-of-a-step) has a
model of its own for the unit of each call and each step.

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

## The policy of a call and of a step

Each declared call and each privileged step of the root broker runs in an
SELinux domain and an AppArmor profile of osapi
([ADR 0066](../../adr/0066-each-root-call-and-step-is-confined.md)). Thus the
kernel limits each one a second time, under the
[sandbox of its unit](root-broker.md#the-sandbox-of-a-call). A name has the
behavior, so a refusal names it. The name of a call has its program, and the
name of a step has the step:

| Unit                           | SELinux domain                   | AppArmor profile               |
| ------------------------------ | -------------------------------- | ------------------------------ |
| `systemctl restart chronyd`    | `osapi_call_ntp_systemctl_t`     | `osapi-call-ntp-systemctl`     |
| an `rsync` call of acme.backup | `osapi_call_acme_backup_rsync_t` | `osapi-call-acme.backup-rsync` |
| the step `write` of sysctl     | `osapi_step_sysctl_write_t`      | `osapi-step-sysctl-write`      |
| the step `install` of install  | `osapi_step_install_install_t`   | `osapi-step-install-install`   |

A domain has `_` in place of each character that is not a lowercase letter or a
digit. Two calls or steps of different behaviors can give one domain, such as
the `rsync` call of acme.backup and the `backup-rsync` call of acme. Such units
stop `go generate` and are a problem of `behavior validate`. The calls of one
behavior that run one program share a domain and a profile, which have what each
of the calls declares. Thus `systemctl restart chronyd` and
`systemctl reset-failed chronyd` of ntp have one domain. The unit of each call
still has its own bounding set and its own binds. `osapi agent policy get` gives
the domain and the profile of each call and step of the binary.

A unit is of one of three kinds. The kind decides what its domain and its
profile let it do:

| Kind   | Unit                                                                                                                                                     | Domain and profile                                                                                         |
| ------ | -------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| narrow | each other call, step and unit of a migration                                                                                                            | what it declares                                                                                           |
| broad  | a call or a step that is `RootEquivalent()`, that writes `*`, that relaxes `ProtectSystem` or that runs `*`, and the unit of a migration that writes `*` | each thing but a read of a secret of the trust, a write of a file of the trust, and a change of the policy |
| trust  | the steps `install` and `uninstall` of install                                                                                                           | each thing                                                                                                 |

The step `compare` of install is narrow, and also reads the files of the trust
([The plan of install](#the-plan-of-install)).

The broker starts each unit with `SELinuxContext=system_u:system_r:<domain>:s0`
and `AppArmorProfile=-<profile>`
([The sandbox of a call](root-broker.md#the-sandbox-of-a-call)). The `-` lets
the unit start on a host whose AppArmor did not load the profile. For a
transient unit, systemd takes the SELinux context as a string, with no `-`. A
host with no SELinux does not use the context, and the install loads the domain
on a host with SELinux. The domains are in `osapi.cil`, and the profiles are in
the file of the profile of the agent, `/etc/apparmor.d/osapi-agent`. Thus
`osapi install` loads them with the policy of the agent, and `osapi uninstall`
removes them with it. The span `privileged.call` and the span `privileged.step`
have `osapi.privileged.domain`, the domain of the unit.

### A narrow unit

`internal/securitypolicy` makes a model of each unit. It has the accesses of the
model of the agent, and two more. `capability` is a capability of Linux, and
`manage` is a start and a stop of a unit of systemd. Each declaration of the
call or the step gives rules of the model:

| Declaration                                          | Rules of the model                                                                                                                                      |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `.Writes(...)`                                       | `write` of each `path.Match` pattern, and of each path below it                                                                                         |
| `.WritesNothing()`                                   | no rule                                                                                                                                                 |
| `.Needs(...)`                                        | `capability` of each, as the bounding set of the unit has it: `CAP_SYS_TIME` and `CAP_WAKE_ALARM` only with `Relaxes(ProtectClock)`                     |
| The program of a call, or `.Runs(...)` of a step     | `run` of the program, with its `programNeeds` and its `rootNeeds`                                                                                       |
| `.Bus(...)` of a step                                | `bus` of each service of D-Bus that the code of the step calls                                                                                          |
| `Relaxes(...)` of the behavior, the call or the step | `write` of the trees that the setting opens: `/proc/sys` and `/sys` for `ProtectKernelTunables`, `/dev` for `PrivateDevices`, `/home` for `ProtectHome` |
| The unit itself                                      | `read` of each file, `write` of the private `/tmp` and of the streams in `/run/osapi/privileged`, and `network` of unix and netlink                     |

A step runs the `osapi` binary, so the model of a step also has `run` of
`osapi`. A step writes a path through `atomicfile`: it writes a temporary file
beside the path, `<path>.osapi-<pid>-<n>-<hex>`, and then renames the file over
the path. Thus the model of a step also has `write` of `<pattern>.osapi-*` for
each pattern of `Writes`, but not for a tree or for `*`. The exec of `osapi`
runs each program in its own process group. Thus the model of a step that runs a
program also has `process` of `setpgid`. The code of a step can call a service
of D-Bus that no program names. An example is the `checkpoint-destroy` step of
`netconfig`, which destroys a checkpoint of NetworkManager. Thus the step
declares `.Bus("org.freedesktop.NetworkManager")`.

`rootNeeds` is what a program does as root for a call or a step, past what it
does for the agent. `systemctl` connects to the private socket of systemd,
`/run/systemd/private`, and `docker` connects to the socket of dockerd,
`/run/docker.sock`. `manage` lets it start and stop each unit, because systemd
checks the `service` class on the type of the file of the unit. `ip` changes a
link through netlink, and `netplan apply` runs `ethtool`, `ip`, `systemctl` and
`udevadm`. `udevadm` asks udev on its control socket and on its Varlink socket,
and sets a link through an inet datagram socket. `shutdown` is a link to
`systemctl`, and it asks logind to shut the host down at a time. `CAP_KILL` is
also a signal of each process. SELinux checks a signal on the domain of the
process that gets it, and AppArmor on its profile. On SELinux, `CAP_KILL` is
also a read of the `/proc/<pid>` of each process. That directory has the domain
of the process, and the signal step reads the process that it signals.

The domain does not limit a read of a file that is not a secret of the trust. A
call declares only the files that its program reads as input, and the program
reads more, such as its libraries and its locale. The allowlist of `/etc` of the
unit of a call keeps the secrets of `/etc` out of the view of the program
([ADR 0013](../../adr/0013-call-unit-allowlist.md)).

The SELinux renderer writes the rules of a unit as it writes those of
`osapi_agent_t`, with the name of the unit in place of `osapi_agent`. The domain
has the attributes `domain` and `daemon`. The entry of a call is the type of the
file of its program, from `programLabels` or `bin_t`. systemd starts the program
in the domain. The entry of a step is `bin_t`, the type of the `osapi` binary.
`init_t` may change to the domain, also under `NoNewPrivileges`, and the domain
uses the descriptors of the streams that systemd opens for it. A read of each
file is a read of the attribute `osapi_readable_file`, which is each `file_type`
but a secret of the trust, and of `nsfs_t`. `nsfs_t` is the type of the
filesystem of the namespaces in `/proc/<pid>/ns`, which a program of systemd
compares with those of PID 1. A write is a write of a type, such as `etc_t` for
`/etc/netplan/*`. Thus the domain can write each file of that type that the unit
shows it. The unit keeps each other path read-only.

The AppArmor renderer writes a profile with `<abstractions/base>`,
`attach_disconnected` and the signal to its own label, as for the agent. A write
keeps its pattern, such as `/run/chrony/*{,/**} rwk`, and a read of each file is
`/{,**} r`. A `*` that follows a `/` matches one character or more, so `/**`
does not match `/`. The filesystem of a step walks to a path from `/`, one
directory at a time, so it opens `/` first. The program of a call asks a service
of D-Bus as root, such as `timedatectl set-timezone`. Thus the profile of a unit
lets each method of a service that its program calls. The profile of the agent
lets only the read methods of `busMethods`. Each profile but the trust profile
denies the files of the trust, with `deny <secret>{,/**} rwlk` and
`deny <config>{,/**} wl`. The profile of the step `compare` of install has
`deny <secret>{,/**} wl` in place of `rwlk`. Each profile but the trust profile
also denies `/sys/kernel/security/{,**} w`, where a program loads a profile.

### A broad unit

A call or a step that is equal to root by design gets a broad domain. No shape
of its arguments makes it safe, so a domain from its declarations would refuse
what it must do. The broad domain still denies the files of the trust of osapi.
A broad domain is in the attribute `osapi_broad_domain`, and the module has the
rules of the attribute one time:

- each permission of each class of a file on `osapi_broad_file`: each
  `file_type`, `filesystem_type`, `sysctl_type`, `proc_type` and `device_node`
  but the types of the trust
- a read of `osapi_broad_readable_file`, the same types but a secret, so it
  reads the config of the broker
- each capability, each socket, a signal and a read of each process, each
  service of systemd and each service of D-Bus
- only the queries of the class `security`, such as `compute_av`. Thus it cannot
  load a policy, change the mode of SELinux or set a boolean
- a read and a write of the files of selinuxfs, through which a program such as
  `useradd` asks a query
- the class `passwd` on itself, which `chpasswd` asks about in `passwd_t`
- the attribute `can_change_object_identity`, so `useradd` makes the home of a
  user with the SELinux user of that user, such as `unconfined_u`

A broad profile reads and runs each file, with `/{,**} mrlkix`, and has each
capability, each socket, `dbus`, `signal` and `ptrace (read)`. It writes the
directories that the sandbox of its unit opens: the `WriteDir` of each pattern
of `Writes`. A unit that writes `*` or relaxes `ProtectSystem` writes each path.
Thus a profile does not refuse a write that the sandbox lets. A connect to a
socket is a write of its path to AppArmor, and the sandbox does not refuse a
connect. Thus a broad profile also writes `/run/**`, where the host has its
sockets, such as the private socket of systemd for the plan of install. The
sandbox keeps `/run` read-only, except for the trees that it opens. The deny
list comes after the rules, and a deny of AppArmor wins over an allow.

`file` and `directory` are broad, and write only the paths of their write
allowlist ([Files](built-in-behaviors.md#files)). Their steps declare the
default of the allowlist as their writes. Thus the profile of each step writes
the trees of the allowlist, such as `/etc{,/**} w`. On SELinux, a type is the
unit of a write. Thus the broad domain of the step writes each type but the
types of the trust.

### The plan of install

The step `plan` of install runs each program, so its unit is broad. It reads no
file of the trust. The step `compare` of install reads the files of the trust
that the plan needs. It gives the state of each one: `same`, `differs` or
`absent`. The agent runs `compare`, and then `plan` with each state in the input
`trust`, as `<path>=<state>`. Thus the plan is exact, and the domain of the
plan, which runs each program, cannot read a key
([ADR 0069](../../adr/0069-a-narrow-compare-step-reads-the-trust.md)).

`compare` gives the state of these files:

- each directory of the trust of the components
- the TLS directory of NATS, because the units of the controller start after
  NATS when the host has it
- the copy of `controller.pub` of the signer for NATS, when the host has the key
  and the key directory of NATS
- the copies of the credentials of NATS in `nats-auth` of the controller, when
  NATS made them
- `account.jwt` of NATS, which is `same` when its signature has the permissions
  of the binary that runs, so NATS does not sign it again

`compare` runs no program, writes nothing, and has only the unix and netlink
sockets of each unit. It declares `.Needs("CAP_DAC_READ_SEARCH")` and `.Read()`.
Its domain `osapi_step_install_compare_t` is a narrow domain that also reads
`osapi_secret_file`. Its profile `osapi-step-install-compare` is a narrow
profile with `deny <secret>{,/**} wl`. `trustReaders` in
`internal/securitypolicy` names it, as `trustSteps` names the two steps of the
trust domain. Its output has the path and the state of each file, with no
content and no digest. The record of the broker has only its components.

`osapi install` makes its plan as root outside the broker. That plan reads the
files of the trust in its own process. `TestConfinedCalls` runs `install get` of
NATS and the controller on an enforcing host, which runs the two steps.

### The trust domain

The steps `install` and `uninstall` of install get the trust domain. It is the
only domain of a call or a step that writes the files of the trust. The install
puts them on the host and loads the policy, and the uninstall removes them. The
domain is in `osapi_broad_domain` and in `osapi_trust_domain`. With the second
attribute, the domain writes each file of the trust, and it has `load_policy` on
`security_t` and the attribute `can_load_policy`. Thus `semodule` in the domain
loads and removes the module. The domain has no `setenforce`, no `setbool` and
no `ptrace` of another process. The profile has the rules of a broad profile and
no deny list, so `apparmor_parser` in the profile loads and removes the
profiles. Neither one is unconfined. The kernel does not stop the two steps,
because the trust domain loads and removes the policy. Their limits are the
enabled list of the broker and `AdminOnly` on `update` and `delete` of install.
The two steps write and remove only the paths that they declare. These are the
files of the trust, the state and the configs of each component, and the binary
`/usr/local/bin/osapi`. They are also the units of osapi and the conf files of
osapi in `/etc/sysctl.d`. The guard of the step refuses each other path.

When the agent removes itself, the transient unit `osapi-uninstall` of
`systemd-run` runs the step `uninstall` later, outside the broker. The install
starts that unit with the context and the profile of the trust domain too. The
uninstall removes the SELinux module as the last thing that it does. A process
whose domain the policy no longer has is `unlabeled_t` to the kernel, and the
kernel refuses each access that it makes.

### The files of the trust

The module gives the files of the trust their own types, with a file context for
each path that the install gives in `install.AgentFiles`:

| Type                | Files                                                                                                                                       | Who writes it                                                                |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `osapi_agent_key_t` | `agent.pki.key_dir`                                                                                                                         | the agent, and the trust domain                                              |
| `osapi_secret_t`    | the keys of the signer and of the controller, the credentials of NATS of the controller in `nats-auth`, and the store of NATS with its keys | the trust domain, and the signer, the controller and NATS in their own units |
| `osapi_config_t`    | `/etc/osapi/privileged`, `osapi.cil` and `/etc/apparmor.d/osapi-agent`                                                                      | the trust domain                                                             |

The store of NATS holds the audit log of the controller. A type of the policy of
SELinux, such as `semanage_store_t`, `security_t` and `selinux_config_t`, is in
the attribute `osapi_trust_file` too. Of the domains of a unit, only the trust
domain and the domain of the step `compare` of install read a secret. A narrow
domain reads `osapi_readable_file`, and a broad domain
`osapi_broad_readable_file`. Each unit can read `osapi_config_t`. The agent
writes its keys in `osapi_agent_t`, when it joins over NATS and when it renews
them, and reads the enabled list. At each start of a unit, systemd binds each
directory of the trust that the unit writes into its namespace, such as
`/var/lib/osapi/nats` for NATS. Thus `init_t` mounts on `osapi_trust_file`.

The install runs `restorecon -R -F` on each file of the trust that the host has,
at each install on a host with the module. An install of the agent labels the
files after it loads the module. The agent is the last component of an install,
so it labels the directories that NATS and the controller made before it. An
install with no agent, such as of NATS and the controller on a host that has the
agent, labels the files at its end. A file that a component makes later in a
labeled directory takes the type of the directory.

### Programs with a domain of their own

A program that has its own SELinux domain runs in it, and the deny list of osapi
does not apply there. A call of such a program, such as `dnf` of `package`, has
no SELinux context in its unit. Thus systemd starts the program, and it changes
to its domain with the rule from `init_t`. The call still has its AppArmor
profile, and its span names the domain of the program, such as `rpm_t`. The
domain of a step that runs such a program has a `typetransition` to the domain
of the program. It also has the rules of the transition and of its streams. A
domain that runs each program has the transition to each one.

`rpm_t`, a scriptlet in `rpm_script_t`, or a container of `container_runtime_t`
with a bind mount of `/` can write the files of the trust. A broad unit can also
start a unit of systemd, which runs in the domain of its program. Thus the deny
list is not a limit of `package`, `container/docker` or `service`. On AppArmor,
`apt`, `dpkg` and `docker` have no profile of their own, so they stay in the
profile of the unit.

### The checks

Each renderer gives the list of the rules of the model that it wrote. A test
makes the model of each unit of `behavior.All()`, and fails when the list of a
renderer is not equal to it. Golden files in `internal/securitypolicy/testdata`
hold the policy of units with each declaration. `Unconfined` lists each call and
step that the module has no domain for, or the file of the profiles no profile
for. A test runs it over each registered behavior. `osapi dsl behavior validate`
gives a problem of the rule `policy` for each rule of a unit that a renderer
cannot write. It also gives one for each call or step that the policy does not
confine:

```text
call acme rsync: /mnt/backup/* has no SELinux label in securitypolicy: add it to pathLabels
```

An extension declares its calls and its steps in the same DSL. Thus a build of
[osapi xbuild](xbuild.md) confines them in the same way. Its powers name each
call and step with its domain and its profile, in `confined`
([The approval of an extension](extensions.md#the-approval-of-an-extension)).

The integration test runs the write examples of each behavior in enforcing mode.
It runs on Fedora and openSUSE with SELinux, and on Ubuntu and Debian with
AppArmor. `TestConfinedCalls` checks that the kernel has each profile and the
module each domain. It also checks that a broad domain cannot write a file of
the trust. The job of each VM fails on a denial of a domain or a profile of
osapi, but the denial of that test.

## What this page does not cover

A limit of what a call or a step reads, but a secret of the trust. The domain
and the profile of a unit let it read each other file that its unit shows it
([A narrow unit](#a-narrow-unit)).

______________________________________________________________________

Written from `internal/securitypolicy/`, `internal/behavior/confine.go`,
`internal/behaviors/install/` and `internal/initsys/initsys.go` at osapi
e07d564170.
