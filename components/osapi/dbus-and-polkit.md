# D-Bus and polkit

A design, not built. It answers osapi-io/osapi#1972 in two parts. First, the
root broker talks to systemd over D-Bus, not with `systemd-run` and `systemctl`.
Second, it tells which root operations of osapi a system D-Bus service with
polkit can do for the agent. Then no root process of osapi runs for them. The
second part is research. Its result is that the broker stays for each operation.
[The decision](#the-decision) tells why.

[Least privilege](least-privilege.md) describes the broker, the declared calls
and the privileged steps. This page changes only how the broker starts a unit,
and adds the findings about D-Bus and polkit.

## The broker talks to systemd over D-Bus

Today the broker starts each call and each step with
`systemd-run --wait --collect --quiet`, and stops it with `systemctl stop`. It
reads exit codes and text, and finds the end of a unit from the end of a
process. The races of osapi-io/osapi#1962 and osapi-io/osapi#1971 come from
this.

The broker uses `github.com/coreos/go-systemd/v22/dbus` instead, as root, on the
system bus:

| Today                   | Over D-Bus                                                        |
| ----------------------- | ----------------------------------------------------------------- |
| `systemd-run` with `-p` | `StartTransientUnitContext`, with the same properties             |
| `systemctl stop`        | `StopUnitContext`                                                 |
| the kill with SIGKILL   | `KillUnitWithTarget`, all processes, `SIGKILL`                    |
| exit 5, "not loaded"    | the typed D-Bus error `org.freedesktop.systemd1.NoSuchUnit`       |
| the end of the process  | the job result, then `ActiveState`, `Result` and `ExecMainStatus` |

The broker is root, so systemd does not ask polkit. The broker knows when the
unit exists, from the job result, and when it ended, from its properties. Thus
the two races cannot occur.

These stay as they are:

- The protocol between the agent and the broker, the declarations, the enabled
  list and the security model.
- The properties of each unit. The `TestCallUnit` rows still check them.
- The files for the input and the output, in the runtime directory of the
  broker. A pipe failed under systemd 257 on openSUSE and under SELinux on
  Fedora, and D-Bus gives no simpler path.
- launchd on macOS.

## The research

The owner set this condition on 6 December 2026. If most root operations of
osapi have a D-Bus service that polkit guards, osapi uses that service for them.
polkit must also be on minimal installs. The broker keeps the other operations.

The lab checked the facts on 8 December 2026, on the images of the lab. Each
check was a read: `busctl list`, `busctl introspect`, `pkaction --verbose` and
the package manager. No polkit rule was added, because a rule is a change to the
security of the lab. The lab images are the Cirrus Labs images of Ubuntu, Debian
and Fedora. The openSUSE image is the Leap 16 Minimal VM cloud image.

### polkit on each family

| Family   | Version   | systemd | polkit                                  |
| -------- | --------- | ------- | --------------------------------------- |
| Ubuntu   | 24.04     | 255     | `polkitd` 124, priority `optional`      |
| Debian   | 13        | 257     | `polkitd` 126, priority `optional`      |
| Fedora   | 42        | 257     | `polkit` 126                            |
| openSUSE | Leap 16.0 | 257     | not installed; `polkit` 123 in the repo |

polkit is not on each minimal install. The Minimal VM image of openSUSE does not
have it. On Debian and Ubuntu its priority is `optional`, so a minimal
`debootstrap` does not install it. The Cirrus images have it. On Fedora only
`pcsc-lite` requires it. Each installed version reads rules in JavaScript, in
`/etc/polkit-1/rules.d`. By default, none reads the old `.pkla` files. On
Ubuntu, the optional package `polkitd-pkla` adds them.

When polkit is not there, each systemd service accepts a change only from root.
Thus on openSUSE today, no D-Bus path is open to a process that is not root.

### Each operation

A polkit rule can grant an action to the `osapi` user. Some services also give
the rule details, such as the unit name. A rule that cannot check the input
grants the whole action. The table compares each rule with the call or the step
that the broker runs today.

| Operation                                             | Today, in the broker                 | D-Bus service and polkit action                                                                                      | Can a rule be as narrow?                     |
| ----------------------------------------------------- | ------------------------------------ | -------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| a call or a step                                      | `systemd-run`, a transient unit      | systemd1 `StartTransientUnit`, `manage-units`                                                                        | no                                           |
| `service` start, stop, restart                        | `systemctl <verb> osapi-*`           | systemd1 `StartUnit` and others, `manage-units`                                                                      | yes, from the details `unit` and `verb`      |
| `service` enable, disable                             | `systemctl enable osapi-*`           | systemd1 `EnableUnitFiles`, `manage-unit-files`                                                                      | no                                           |
| `service` daemon-reload                               | `systemctl daemon-reload`            | systemd1 `Reload`, `reload-daemon`                                                                                   | yes, the action has no input                 |
| `power`                                               | step `shutdown`                      | login1 `ScheduleShutdown`, `reboot`, `power-off`, and the `-multiple-sessions` and `-ignore-inhibit` actions of each | yes, with all six actions and no message     |
| `timezone`                                            | `timedatectl set-timezone`           | timedate1 `SetTimezone`, `set-timezone`                                                                              | yes, timedated checks the zone               |
| `hostname`                                            | step `set`, with `hostnamectl`       | hostname1 `SetHostname` and `SetStaticHostname`, `set-hostname` and `set-static-hostname`                            | no, the rule cannot check the name           |
| `ntp`                                                 | chrony files and `systemctl restart` | timedate1 `SetNTP`, `set-ntp`                                                                                        | no, it only turns NTP on or off              |
| `dns`                                                 | netplan files and `netplan apply`    | resolve1 `SetLinkDNS`, `set-dns-servers`                                                                             | no, the change does not stay after a restart |
| network, Debian family                                | netplan files and `netplan apply`    | netplan `io.netplan.Netplan`, no polkit action                                                                       | no, root only                                |
| network, Fedora and openSUSE                          | not built (osapi-io/osapi#2002)      | NetworkManager, `checkpoint-rollback`, `settings.modify.system`                                                      | Fedora only                                  |
| `package`, `updates`                                  | `apt-get`, `dnf`, `zypper`           | PackageKit, `package-install`, `package-remove`                                                                      | no, and the operation is root anyway         |
| `user`, `group`, `password`                           | steps with `useradd` and others      | none on a server                                                                                                     | no                                           |
| files, `directory`, `sysctl`, `certificate`, `sshkey` | write, remove and stat steps         | none                                                                                                                 | no                                           |
| `process`                                             | step `signal`                        | none; systemd1 kills only units                                                                                      | no                                           |
| `docker`, `image`                                     | steps with `docker`                  | none; the Docker socket is root                                                                                      | no                                           |

The reasons for each **no**:

- **A transient unit.** systemd 255 gives polkit no details for
  `StartTransientUnit`. systemd 257 gives the name of the unit and the verb
  `start`. Neither gives the properties. A rule that allows the start of a
  transient unit allows `User=root` and each `ExecStart=`. That is root. Thus
  the broker keeps the transient units, and only the broker talks to systemd for
  them.
- **enable and disable.** systemd gives no details to `manage-unit-files`. A
  rule for it allows the agent to enable, disable or mask each unit, such as
  `sshd`. Today the call allows only `osapi-*` units.
- **hostname.** `hostnamectl set-hostname` calls both methods. hostnamed gives
  no details to polkit for either. A rule allows each name. The step checks the
  name as root today.
- **power.** login1 also asks for `<action>-multiple-sessions` when a different
  user has a session, and `<action>-ignore-inhibit` when an inhibitor blocks. A
  rule that covers only `reboot` and `power-off` fails on such a host.
- **ntp.** `SetNTP` turns the NTP service on or off. It does not set the
  servers. The chrony files stay steps of the broker.
- **dns.** `SetLinkDNS` changes the state of systemd-resolved at run time. A
  restart of networkd or a reboot removes it. openSUSE has no systemd-resolved
  on its image.
- **netplan.** `netplan-dbus` has no polkit check. sd-bus refuses each method to
  a caller that is not privileged. The user `nobody` got "Access denied" on
  `Info`, a method that only reads, on Ubuntu 24.04.
- **NetworkManager.** Fedora has the actions. openSUSE has no polkit, so
  NetworkManager accepts only root there.
- **PackageKit.** Only the Ubuntu image has it. A package runs its scripts as
  root, so a rule gives the agent root. `RootEquivalent()` already says so.
- **Users, files, keys, processes and docker.** No system D-Bus service does
  them on a server. AccountsService is a service of the desktop. systemd1 sends
  a signal only to the processes of a unit.

The details of each action come from the source of systemd 255 and 257
(`src/core/dbus-unit.c`, `src/core/dbus-manager.c`, `src/core/dbus.c`,
`src/hostname/hostnamed.c`, `src/login/logind-dbus.c`). The lab did not run a
rule to show them, because that needs a rule on a VM.

### The result

The condition of the owner is not met:

- Four operations of about twenty have a rule as narrow as the broker. These are
  the start, stop and restart of `osapi-*` units, the daemon-reload, `power` and
  `timezone`.
- polkit is not on the minimal image of openSUSE, and it is `optional` on Debian
  and Ubuntu.

Thus the broker stays for each operation. The broker talks to systemd over
D-Bus, as the first part says.

## The decision

The broker does each operation. The condition of osapi-io/osapi#1972 is not met
for most operations, and a second path that authorizes the agent adds no
protection.

polkit for the four operations that fit was the other option. `osapi install`
would install polkit where it is missing and write one rule. A taken-over agent
could do the same things with either option.

## A broker on D-Bus, not on a socket

The owner asked to compare the broker as a D-Bus service with the socket, for a
time when osapi runs only on Linux.

A broker on D-Bus needs a bus policy file, a polkit action file, and a rule. The
system bus starts it on demand, as the socket does now. It gets the identity of
the caller from the bus, not from `SO_PEERCRED`. dbus-daemon or dbus-broker
reads each message before the broker does.

The socket stays. It has no bus policy and no polkit, so one file of osapi
decides who connects. It works on macOS. The broker checks the UID of the peer
itself, with the same check that its tests run.

## What this page does not cover

- The code of the D-Bus change. It is osapi-io/osapi#1972, after this page.
- The network behavior with rollback on each family: osapi-io/osapi#2002. It can
  use the checkpoints of NetworkManager from the broker, as root.
