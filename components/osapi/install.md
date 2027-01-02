# Install osapi on a host

`osapi install` installs osapi on a Linux host with systemd, as services, with
one command. On a host that runs each component, the only input is `--url`, the
URL where a person reaches the controller. `osapi uninstall` removes it. Both
run the `install` behavior in the process of the command. The behavior is a
chain of the behaviors that osapi has: `group`, `user`, `directory`, `file`,
`service` and `sysctl`. [The install script](#the-install-script) puts the
binary on the host first.

```bash
sudo osapi install --url <url>                       # NATS, the controller and the agent
sudo osapi install --agent --join - < join.txt       # only an agent, which joins a controller
sudo osapi install --url <url> --dry-run             # what the install changes, and no change
sudo osapi install --url <url> --restart             # also restart each component
sudo osapi uninstall                                 # stop and remove each component
sudo osapi uninstall --purge                         # also remove the configs and the state
```

Without `--agent` or `--nats`, the install requires `--url`, such as
`https://ops.example.com`. With no `--url` it refuses, and names the flag. The
new config of the controller gets the URL as `controller.api.url` and
`controller.ui.url`. The scheme of the URL sets `controller.api.tls.enabled`:
`true` for `https`, and `false` for `http`. The default of the controller is
TLS, so an `http` URL turns it off. With `https`, the controller makes a
self-signed certificate that names the host of the URL, beside its hostname and
`localhost`.

The host of the URL, on port 4222, is also where an agent reaches NATS with TLS.
With `--nats` or `--controller`, `--nats-url` gives that address. The install
writes it as `controller.join.urls: [<url>]`, which each join string carries,
and as `nats.server.url`. Thus the self-signed certificate of NATS names that
host too, and an agent on a different host accepts it by name. Health shows the
URLs, and the install prints the URL of the UI at the end, with the command that
makes the first admin token. `--url` with `--agent` refuses: an agent has no UI.

## The chain

The install makes each component in this order. Each step is a call of a
behavior through `behavior.Call`. Thus the chain record has each step, and each
step has the checks and the tests of its behavior.

01. `group create`: `osapi`, `osapi-admin`, `osapi-nats`, `osapi-controller` and
    `osapi-signer`.
02. `user create`: `osapi`, `osapi-nats`, `osapi-controller` and `osapi-signer`,
    each a system user with no home and no login shell.
03. `directory update`: the state directories of
    [The files of each component](#the-files-of-each-component), with their
    owner, their group and their mode, such as 2750 for
    `/var/lib/osapi/controller/pki`.
04. `file update`: the config file of each component, only when it is not there,
    and the enabled list of the broker.
05. `service create`: the unit of NATS, then `service start`. The install then
    waits up to a minute for the files that NATS makes at its first start. These
    are the certificate of its TLS, and in operator mode the credentials of the
    controller in `nats-auth`. It reads `/etc/osapi/nats.yaml` to know which: a
    config with static users or a certificate of its own makes fewer. When the
    unit, the config or the binary of NATS changed and this run did not start
    it, `service restart` follows. NATS signs its credentials again at its start
    on a new build, so this restart comes before the copy of step 6. The unit is
    `Type=notify`, and NATS reports that it is ready after it signed them. The
    other restarts are at the end.
06. `file update`: the copy of the NATS files that the controller uses
    ([What the controller takes from NATS](transport.md#what-the-controller-takes-from-nats)).
07. `service create`: the signer and the controller. Then `service start` on the
    controller, which wants the signer, so systemd starts the signer first
    ([The signer of the controller](signer.md)).
08. The join string of the agent. The command makes a join token with 1 use that
    expires in 10 minutes, with the code of `osapi controller join token create`
    and `/etc/osapi/controller.yaml`. It tries again for up to a minute, until
    the controller made the bucket of the tokens. It puts the join string in the
    config of the agent. Thus a host that runs each component needs no input. A
    host that has the config of the agent gets no token.
09. `sysctl create`: the range of ping, when the range does not hold the group
    of `osapi` ([Capabilities](privileges.md#capabilities)).
10. `service create`: the socket and the service of the root broker, the units
    of the rescue, and the unit of the agent. Then `service enable` and
    `service start` on `osapi-privileged.socket`, so that it listens before the
    agent starts and after each boot. Then `service start` on the agent.

Before step 01, the install runs each pending migration of the build
([The migrations of a release](#the-migrations-of-a-release)).

With `--agent`, the chain does only the steps of the agent:

- the groups `osapi` and `osapi-admin`
- the user `osapi`
- its directories
- its config with the join string of `--join`
- the range of ping
- the units

With `--nats`, it does only the steps of NATS. With `--controller`, it does
those of the controller and of the agent. Step 6 then writes the files that
`--nats-auth -` reads from standard input: the files of NATS that the controller
uses, as one JSON object. The install refuses them in the flag, as it refuses a
join string there. When a file changed, the command writes the local audit entry
`natsauth.copy`, with the fingerprint of each file. `osapi cluster apply` runs
the two, for
[NATS and the controller on two hosts](reconcilers.md#nats-and-the-controller-on-two-hosts).

`--privileged` names the behaviors of the enabled list, and `--labels` gives the
labels of the host.

`--tls-credentials` names the servers, `api` and `nats`, whose certificate and
key the unit of each component loads with `LoadCredential=`. A drop-in that the
host has loads them as `<server>.crt` and `<server>.key`. The install sets the
TLS keys of the configs of NATS and the controller to the copies in
`/run/credentials/<unit>/`. These replace a self-signed certificate. With `nats`
on the host of the controller, the controller connects to NATS at the host of
`--url`, which the certificate names. The install refuses a server other than
`api` and `nats`, and `api` with an `http` URL, which turns off the TLS of the
API. No privileged step takes the servers. Thus with the flag, the install runs
its chain in its own process, as root, as it does with `--nats-url`. Thus a
config that the host has gets the TLS keys too, and the install reports the
change. `osapi cluster apply` writes the drop-ins and gives the flag
([The certificates of the API and NATS](reconcilers.md#the-certificates-of-the-api-and-nats)).

`--json` prints the result of the install, with `changed`. `osapi cluster apply`
reads it to tell whether the install changed a host.

`osapi uninstall` calls the `delete` method of the behavior for each component,
the agent first. Before it stops a unit, it writes the audit entry
`osapi.uninstall`. When the removal fails, it writes a second entry with the
code 500 ([An install and a removal](audit.md#an-install-and-a-removal)). A unit
that the host does not have is not an error. It stops each unit and removes it,
and removes the range of ping. With `--purge` it also removes the config files,
the enabled list and the state directories of each component,
`/var/lib/osapi/privileged` and `/etc/osapi/privileged` too. A purge of each
component then removes all of `/var/lib/osapi`, the local state included. Thus
the host is new to osapi. The install sets the owner of each config, also of a
config that the host had before it, so the purge removes that config too. It
does not remove the users and the groups. A file that a user owns can stay on
the host, and a new user with the same ID would get it.

## What the install puts on a host

| File                                            | Owner and mode     | What it is                                                                                       |
| ----------------------------------------------- | ------------------ | ------------------------------------------------------------------------------------------------ |
| `/etc/systemd/system/osapi-agent.service`       | `root:root` 0644   | the agent, as `osapi`, in [its unit](#the-agents-unit)                                           |
| `/etc/systemd/system/osapi-privileged.socket`   | `root:root` 0644   | the socket of the broker                                                                         |
| `/etc/systemd/system/osapi-privileged@.service` | `root:root` 0644   | the broker, one instance for each connection                                                     |
| `/etc/osapi/privileged`                         | `root:root` 0755   | the directory of the enabled list                                                                |
| `/etc/osapi/privileged/enabled`                 | `root:root` 0644   | the [enabled behaviors](privileges.md#enabled-behaviors)                                         |
| `/etc/osapi/osapi.yaml`                         | `osapi:osapi` 0600 | the config of the agent                                                                          |
| `/var/lib/osapi`                                | `root:root` 0755   | the state of osapi                                                                               |
| `/var/lib/osapi/agent`                          | `osapi:osapi` 0711 | the state of the agent                                                                           |
| `/var/lib/osapi/privileged`                     | `root:root` 0711   | the state of root: the rescue                                                                    |
| `/var/lib/osapi/privileged/osapi.cil`           | `root:root` 0644   | the [SELinux module](security-policy.md#the-selinux-module), when SELinux is enabled             |
| `/etc/apparmor.d/osapi-agent`                   | `root:root` 0644   | the [profile of the agent](security-policy.md#the-policy-of-the-agent), when AppArmor is enabled |

The steps of [the chain](#the-chain) write each of them.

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
TimeoutStopSec=2160
```

The unit is the same for each host. It does not change when the admin enables a
behavior, because the agent never runs a program as root. `SELinuxContext=` and
`AppArmorProfile=` put the agent in
[its policy](security-policy.md#the-policy-of-the-agent). `NoNewPrivileges=yes`
stops each set-user-ID program, sudo too. The empty bounding set stops each
capability. Thus a taken-over agent has one path to root: a request that the
broker accepts. `Wants=` and `After=` start the socket of the broker before the
agent, so the first request of the agent finds it.

`TimeoutStopSec=` is one minute more than `agent.shutdown_timeout` of the config
of the agent, 35 minutes by default. The stop of the agent waits that long for
the jobs that it runs. Thus systemd does not kill the agent before the agent
cuts its jobs. The default of systemd, 90 seconds, is shorter than a step.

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
refuses a [group that gives root](privileges.md#groups-that-give-root). A read
that needs such a group is a read step.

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

## A user for each component

Each component of osapi runs as its own system user. The agent gets root only
through the broker. The NATS server and the controller need no root: each
listens on a port above 1024, and writes only its own files. When one of them
runs as root, or as the user of a person, a bug in it can read the keys of the
others. [ADR 0009](../../adr/0009-component-users.md) has the reason.

| Component   | User               | Its secret files                                                                                   |
| ----------- | ------------------ | -------------------------------------------------------------------------------------------------- |
| NATS server | `osapi-nats`       | `/etc/osapi/nats.yaml`, the JetStream store, the operator files in `nats-auth`, its TLS key        |
| Controller  | `osapi-controller` | `/etc/osapi/controller.yaml`, its token signing key, its copy of the NATS credentials that it uses |
| Signer      | `osapi-signer`     | the controller key, the build key and each vault key, in `/var/lib/osapi/signer`                   |
| Agent       | `osapi`            | `/etc/osapi/osapi.yaml`, and `/var/lib/osapi/agent` with its key in `/var/lib/osapi/agent/pki`     |

The names have the prefix `osapi-` because a distribution's package of the NATS
server can make a user named `nats`. Two programs with one user can read the
files of each other.

A host with the three components runs four services under four users: the
controller has its signer.

### The units of NATS and the controller

Each of them uses one sandbox function of `internal/initsys`, with these lines
for each component:

| Line                   | NATS                                       | Controller                                             | Signer                                                    |
| ---------------------- | ------------------------------------------ | ------------------------------------------------------ | --------------------------------------------------------- |
| `Type=`                | `notify`                                   | none                                                   | `notify`                                                  |
| `User=`, `Group=`      | `osapi-nats`                               | `osapi-controller`                                     | `osapi-signer`                                            |
| `StateDirectory=`      | `osapi/nats`, mode 0711                    | none                                                   | none                                                      |
| `SupplementaryGroups=` | none                                       | `osapi-signer`                                         | none                                                      |
| `ReadWritePaths=`      | none                                       | `/var/lib/osapi/controller`                            | `/var/lib/osapi/signer`                                   |
| `ExecStart=`           | `osapi -f /etc/osapi/nats.yaml nats start` | `osapi -f /etc/osapi/controller.yaml controller start` | `osapi -f /etc/osapi/signer.yaml controller signer start` |

Each other line is the same as in the agent's unit: `NoNewPrivileges=yes`, an
empty `CapabilityBoundingSet=`, `ProtectSystem=strict`,
`ConfigurationDirectory=osapi` and `UMask=0077`. `initsys.ControllerSandbox`
takes no directory of NATS and no directory of the signer: the group
`osapi-signer` lets it reach only the socket. The unit of the signer also has
`RuntimeDirectory=osapi-signer`, `PrivateNetwork=yes` and `PartOf=` the
controller ([The unit](signer.md#the-unit)). The install writes no
`signer.yaml`: with none, the signer runs on the defaults.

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

### The resource limits of the units

systemd limits the resources of each component through cgroups. The settings of
NATS do not cap its Go heap. In the lab, NATS with no limit held 850 MB on a VM
with 2 GB, and the kernel stopped it (OOM). Under `just int` on five VMs, NATS
held 1.97 GB at its peak
([ADR 0050](../../adr/0050-component-resource-limits.md)).

| Unit                                                       | Slice              | Its map                          |
| ---------------------------------------------------------- | ------------------ | -------------------------------- |
| `osapi-agent.service`                                      | `osapi.slice`      | `agent.resources.systemd`        |
| `osapi-controller.service`                                 | `osapi.slice`      | `controller.resources.systemd`   |
| `osapi-nats.service`                                       | `osapi.slice`      | `nats.resources.systemd`         |
| `osapi-signer.service`, the units of the rescue            | `osapi.slice`      | none                             |
| `osapi-privileged@.service`, the transient units of broker | `osapi-work.slice` | `agent.broker.resources.systemd` |

The broker reads no config. Thus its map is a key of the agent, and the install
writes it on `osapi-work.slice`. The broker puts each call and step in that
slice with `Slice=`, so the map caps the broker and its calls together. Because
of the dash in its name, systemd makes `osapi-work.slice` a child of
`osapi.slice`. `osapi.slice` has no limit of its own.

- Each entry of a map is a resource directive of systemd and its value.
  `initsys.Directives` has the allowlist, with the kind of each value:

  | Directives                                                           | Kind                                                                  |
  | -------------------------------------------------------------------- | --------------------------------------------------------------------- |
  | `MemoryMin`, `MemoryLow`, `MemoryHigh`, `MemoryMax`, `MemorySwapMax` | bytes, with `K`, `M`, `G` or `T`, a percent of the memory, `infinity` |
  | `CPUWeight`, `StartupCPUWeight`, `IOWeight`, `StartupIOWeight`       | a weight from 1 to 10000                                              |
  | `TasksMax`                                                           | a count, or `infinity`                                                |
  | `LogRateLimitBurst`                                                  | a count                                                               |
  | `LogRateLimitIntervalSec`                                            | seconds, or a number with `us`, `ms`, `s`, `min` or `h`               |

  The rule `no_problem` refuses each other directive, such as `ExecStart` or
  `User`. It also refuses a value that is not of its kind, and a value with a
  line break. Each check of a config shows the refusal with the key of the map.
  The checks are a start, `osapi config validate`, the install and
  `osapi cluster validate`. The config library viper reads a key in lower case,
  so the install writes the name that systemd gives the directive.

- Each map is empty by default and caps nothing. The lab measures `memory.peak`
  and `io.stat` of each component, and then sets the defaults of the flags. The
  cluster file changes a map for the cluster and for a host
  ([ADR 0049](../../adr/0049-cluster-file-takes-each-key.md)).

- When a map of a component sets `MemoryHigh`, the install sets `GOMEMLIMIT` of
  the service to a percent of it. The percent is
  `<component>.resources.gomemlimit_percent`, 90 by default. Thus the garbage
  collector of Go frees memory before the kernel slows the process. A
  `MemoryHigh` in percent is a percent of the physical memory, as in systemd.
  The install gets the bytes from `memory.total` of gohai. With `infinity`, or a
  percent of 0, the install sets no `GOMEMLIMIT`.

- Before it writes the units of a component, the install runs
  `systemd-analyze verify` on each of them and on the slices. The guard of a
  step makes no temporary directory, so the copies are in `/var/lib/osapi` until
  the check ends. systemd does not read that directory. A unit that systemd
  refuses stops the install, and the host keeps the units that it has. The check
  includes each template, because systemd refuses a socket when the template of
  its service is not there. The golden units of the tests hold each unit of the
  install.

- A slice that changed is loaded again with `systemctl daemon-reload`. Its
  limits then apply to the units in it with no restart.

- After the restart, the install reads each directive back with
  `systemctl show`. A directive differs when systemd reads another value back.
  It also differs when the systemd of the host does not have it, or the host has
  no cgroup controller for it. The controllers are `cgroup.controllers` of
  gohai. A percent agrees within 0.1 percent of the memory, because systemd
  rounds it.

- An uninstall of the agent removes `osapi-work.slice`. An uninstall also
  removes `osapi.slice` when no component stays on the host.

The install changes only the units of osapi: the units of the components and the
two slices. A unit that a behavior deployed keeps its own limits, also when its
name starts with `osapi-`
([ADR 0062](../../adr/0062-workload-limits-name-no-runtime.md)). A workload
takes its limits as input of its behavior
([The limits of a workload](built-in-behaviors.md#the-limits-of-a-workload)).

#### What a person sees

The readback is in `limits` of the output of the install, each limit with
`unit`, `directive`, `set`, `read` and `differs`. The install writes the
readback of each component in its state, as `limits.json` in
`/var/lib/osapi/agent`, `/var/lib/osapi/nats` and `/var/lib/osapi/controller`.
The heartbeat of each component reads it at each write:

- The registration of the component has its limits, also the limits of
  `osapi-work.slice` for the agent.
- A limit that differs is the condition `LimitsDiffer` of the host, with each
  such directive and why in its reason. A `limits.json` that does not read or
  does not parse is in the reason too. Health and the agent page show the
  condition, and its start is an event of the timeline.
- Each limit that is a number is a point of the gauge `osapi_resource_limit`,
  with the labels `unit` and `directive`, on the metrics of the component.

#### The limits of a host

`GET /api/agent/{hostname}` has `limits`: each directive of each component on
the host, the use of `osapi.slice`, and the pressure of the host.
`osapi client agent get` prints it, and the page of the agent has it in its
Limits section. The API computes each value, so the CLI and the UI show the same
data
([Output comes from the output type](cli.md#output-comes-from-the-output-type)):

```json
"limits": {
  "applies": true,
  "cgroup_version": "v2",
  "systemd_version": 255,
  "directives": [
    {
      "component": "nats",
      "unit": "osapi-nats.service",
      "directive": "MemoryHigh",
      "set": "1G",
      "read": "1073741824"
    },
    {
      "component": "agent",
      "unit": "osapi-agent.service",
      "directive": "IOWeight",
      "set": "200",
      "read": "200",
      "no_effect": "vda has the scheduler mq-deadline: IOWeight needs BFQ or io.cost"
    }
  ],
  "slice": {
    "name": "osapi.slice",
    "memory_current": 734003200,
    "memory_peak": 1073741824,
    "tasks": 37,
    "cpu_seconds": 5120.5,
    "io_read_bytes": 10485760,
    "io_write_bytes": 524288000
  },
  "pressure": [
    { "resource": "memory", "some_avg10": 0.5, "some_avg60": 0.2, "full_avg60": 0.1 }
  ]
}
```

- `directives` come from the registration of each component on the host. The
  agent gives its unit, and `osapi-work.slice` as the component `broker`. Each
  controller and NATS server with the machine ID of the host gives its unit. The
  read of their registrations is the span `component.list`. A read that fails is
  an error of the request, not a short list of the directives of the agent.

- `differs` is the readback of the install. `no_effect` is why a directive has
  no effect on the host: systemd takes it, and the kernel does nothing with it.
  The API gets it from the cgroup facts of the host:

  | Directives                                              | No effect when                                              |
  | ------------------------------------------------------- | ----------------------------------------------------------- |
  | `MemoryMin`, `MemoryLow`, `MemoryHigh`, `MemorySwapMax` | the host has cgroup v1 or hybrid: they need cgroup v2       |
  | `IOWeight`, `StartupIOWeight`                           | a disk has no `bfq` and no `io.cost`: the reason names each |

  On cgroup v1, systemd applies `MemoryMax`, `CPUWeight` and `IOWeight` as
  `MemoryLimit`, `CPUShares` and `BlockIOWeight`. Thus they have an effect
  there. A directive that differs has no `no_effect`, because `differs` tells
  why already. A loop device, a RAM disk and a device mapper have no scheduler
  of their own. Thus the rule of the IO examines only the other disks. A disk
  has `io.cost` when `/sys/fs/cgroup/io.cost.qos` has `enable=1` for its
  `major:minor`. The `cgroup` facts of gohai give these devices, and the
  `block_device` facts give the `major:minor` of each disk.

- `slice` is the use of `osapi.slice`, from the `cgroup` facts of gohai. It has
  the memory now and at its peak, its tasks from `pids.current`, and the CPU
  time. It also has the bytes that it read and wrote on all disks. gohai reads
  only the slices under the root of the cgroups. Thus the use counts each
  component and `osapi-work.slice` together.

- `pressure` is the pressure stall information (PSI) of the host, for the CPU,
  the memory and the IO. It is the percent of the time that a task stalled in
  the last 10 and 60 seconds. A kernel with no PSI has none.

- A host with no cgroups, such as macOS, has `"applies": false` and `reason`,
  such as `the host has no cgroups: its service manager is launchd`. The CLI and
  the page of the agent show the reason, not an empty table.

- A systemd host whose agent reports no cgroup facts has `"applies": true`, its
  directives and `reason`. The directives apply, because systemd applies them.
  Thus the CLI and the page of the agent show them. The reason tells why
  `no_effect`, `slice` and `pressure` are absent: `agent.facts.disabled` has
  `cgroup`, or the read failed.

The agent collects the `cgroup` and `block_device` collectors of gohai with its
other facts, each `agent.facts.interval`, 60s by default. Thus the use and the
pressure can be up to that old. Its registration has these facts, and its facts
have the keys `cgroup.version` and `systemd.version`
([The keys of the facts](providers.md#the-keys-of-the-facts)). A read of the
limits changes nothing, so it writes no audit entry.

A component near a cap is the condition `LimitsNear`
([Conditions are a yes or no, not a number](observability.md#conditions-are-a-yes-or-no-not-a-number)).
The agent records the use of each slice and the pressure as metrics of the host
([Metrics run on their own port](observability.md#metrics-run-on-their-own-port)).
Each host of `GET /api/agent` and of `GET /api/agent/{hostname}` has
`limit_conditions`. It has each `LimitsDiffer` and `LimitsNear` that holds on
the host, with the component that has it: the agent, a controller or a NATS
server. The conditions of a controller and of a NATS server are on their
registrations, not on the agent. Thus the API joins them by the machine ID of
the host. The Agents page of the UI lists the hosts that have one
([Agents and the page of an agent](ui.md#agents-and-the-page-of-an-agent)).

A gohai collector extension adds a fact of its own. The page of the agent shows
it under Facts, next to the limits. Each field of it is a fact key
([The facts of gohai extensions](providers.md#the-facts-of-gohai-extensions)).
The rules of `no_effect` are in osapi, so they read no fact of an extension.

#### Other init systems

Each map is a key of one init system: `resources.systemd`. A different init
system gets a map of its own, such as `resources.launchd`. The launchd of macOS
has no cgroups, so osapi has no map for it yet. On a host with no systemd, a map
that sets a directive sets no limit, and `LimitsDiffer` names its key.

#### Audit and spans

Each write is a step of `install`, with the spans of the install. The span
`install.verify` has the units that it checks, and `install.readback` the count
of the limits and of the limits that differ. `osapi install` writes the audit
entry `install.limits`, with each unit as the target and each directive with its
value as set and as read. A limit holds no secret.

#### The journal

On systemd 245 or later, the agent, the controller, the signer and NATS log into
a namespace of the journal. Their units have `LogNamespace=osapi`. The journald
service keeps the logs of the namespace apart, with caps of their own. Thus the
logs of osapi do not take the place of the other logs of the host. The install
reads the version of systemd from gohai. On systemd 239, as RHEL 8 has it, each
unit logs into the default journal. The rescue and the broker log into the
default journal on each host. On systemd 245 or later, osapi reads the namespace
and the default journal together for these reads:

- the entries of a unit of osapi
- the sources of the journal
- the newest lines of a component that does not stay up after its start

The version of systemd comes from gohai. On the host,
`journalctl --namespace osapi -u <unit>` reads the namespace.

`LogRateLimitIntervalSec` and `LogRateLimitBurst` of a map cap the rate of the
logs of a component. `max_file_store` of JetStream and the caps of the namespace
limit the disk space. osapi uses no project quotas.
[The caps of the embedded server](transport.md#the-caps-of-the-embedded-server)
has the keys of NATS.

### The files of each component

| Path                                  | Owner and group                     | Mode | What it is                                                             |
| ------------------------------------- | ----------------------------------- | ---- | ---------------------------------------------------------------------- |
| `/etc/osapi/nats.yaml`                | `osapi-nats:osapi-nats`             | 0600 | the config of NATS                                                     |
| `/etc/osapi/controller.yaml`          | `osapi-controller:osapi-controller` | 0600 | the config of the controller                                           |
| `/var/lib/osapi/nats`                 | `osapi-nats:osapi-nats`             | 0711 | `nats.server.store_dir`; the store is in `jetstream`                   |
| `/var/lib/osapi/nats/pki`             | `osapi-nats:osapi-nats`             | 0711 | `nats.server.key_dir`                                                  |
| `/var/lib/osapi/nats/pki/nats-auth`   | `osapi-nats:osapi-nats`             | 0700 | the operator, the account and the credentials                          |
| `/var/lib/osapi/nats/pki/tls`         | `osapi-nats:osapi-nats`             | 0711 | the certificate of NATS, which NATS rotates                            |
| `/var/lib/osapi/nats/pki/jetstream`   | `osapi-nats:osapi-admin`            | 2750 | the key of the JetStream store, which NATS makes                       |
| `/var/lib/osapi/controller`           | `osapi-controller:osapi-admin`      | 2711 | the state of the controller; the admin passes through it               |
| `/var/lib/osapi/controller/pki`       | `osapi-controller:osapi-admin`      | 2750 | `controller.pki.key_dir`                                               |
| `/var/lib/osapi/signer`               | `osapi-signer:osapi-admin`          | 2750 | `signer.key_dir`: the controller key, the build key and each vault key |
| `/var/lib/osapi/controller/nats-auth` | `osapi-controller:osapi-admin`      | 2750 | the copy of the NATS files that the controller uses                    |

These are the defaults of the config, not only the values of the install. Thus a
command of the admin on the host, as root, finds each file with no config.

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
  group. The signer writes the controller key, also on a rotation, the build key
  and each vault key with mode 0640. The controller writes its token signing key
  with mode 0640. The controller is not in `osapi-admin`, so it reads no key of
  the signer. Thus `osapi pki key get`, `osapi controller token generate` and
  `osapi controller join token create` run as the admin, without `sudo -u`
  (osapi-io/osapi#1985). A session that started before the admin joined the
  group does not have the group. The admin logs in again.
  `sg osapi-admin -c "<command>"` also works.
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

## In the process, with no broker

Each command refuses a user that is not root. At install time no NATS,
controller or broker runs. Thus `privileged.LocalHost` builds a `host.Host` with
no `Root`, so each root call runs in the process of the command. It reads the
machine ID of the host one time, for the keys of the file records. The command
fails when it cannot read it (osapi-io/osapi#2173).

Its `Escalator` is `privileged.Local`. It runs each privileged step in that
process as the broker runs it in its own:

- the input goes through JSON
- the step makes its checks
- its filesystem writes only the paths that the step declares

A host with no `Escalator` refuses each privileged step, such as `group create`.
A person ran the command with sudo, so the process is root. The state of each
managed file goes in the local state of `internal/provider/localstate`, under
`/var/lib/osapi/state`, in place of the bucket in NATS. The content of each file
and unit goes in the request, in place of an object of the object store. After
the install, the agent sends each root operation through the broker.

`osapi install` runs the same privileged steps as the served behavior, in its
own process ([Through the controller](#through-the-controller)).

## A second run

A second run of the install changes only what drifted. Each step is idempotent,
and reports `changed`. The install restarts a component only when its unit, its
config or its binary changed. A new credential or certificate of NATS also
restarts the controller. `--restart` restarts each component. Thus to upgrade a
host, replace the binary and run the install again.

The install keeps the SHA-256 of the binary of each component in
`/var/lib/osapi/osapi.sha256`, one line for each component. A run whose binary
is not the binary of a component of that file is an upgrade. The binary of an
upgrade must be a release whose attestation verifies. Or it must have the
signature of the fleet beside it as `<binary>.sig`, which a controller key of
the host endorsed. `--allow-unsigned` installs a development build. A host with
no install takes the binary, because the first install trusts the binary that
the person gives it
([The builds of the fleet](build-signatures.md#osapi-install)). The command
installs NATS and the controller in one call and the agent in a second. Thus
each call compares and writes only the sums of its own components. A call writes
them last, after the last restart. A run that fails before its end does not
write them, so the next run still sees a new binary and restarts each component.

The install writes the content of the config file of a component only when the
file is not there. After that, the content is the admin's, and a second run does
not replace an edit, with three exceptions:

- In a config of the agent that the host has, the install sets `agent.labels`
  and `telemetry.tracing` from the input. It removes a key when the input has
  none. Each other key stays, and a config whose labels agree stays byte for
  byte. Thus `osapi cluster apply` gives a host with an agent the tracing of the
  cluster file. It gives no `--labels`, so the file of a host of the spec has no
  labels
  ([The labels in the signed config](reconcilers.md#the-labels-in-the-signed-config)).
  `osapi agent privileged enable` and `disable` also run the install, only for
  the units. That run keeps the config of the agent as it is.
- In a config of NATS or of the controller that the host has, the install sets
  only the TLS keys of `--tls-credentials`. With NATS on the host of the
  controller, it also sets `controller.nats.urls`. A config that has each value
  stays byte for byte.
- `install update` with `managed`, which the Cluster reconciler sends, writes
  the config of each component from the spec again
  ([The config from the cluster](configuration.md#the-config-from-the-cluster),
  osapi-io/osapi#2271).

Each run sets the owner and the mode of each config, also of a config that the
host had before the install. A service cannot read a config that root owns with
mode 0600, and restarts each 5 seconds.

`--join` on a host that has the config of the agent refuses, and names the file.
`--join` is a secret flag: `--join -` reads the join string from standard input
(osapi-io/osapi#1947). The install refuses a join string in the flag, because
the process list shows it to each user. It also refuses a vault reference,
because the host has no vault before the install. To join again, remove the
config, or run `osapi uninstall --purge` first.

The install also refuses a config of the agent that makes the agent use a file
of the NATS server. The install reads the config over the default of each key,
as the agent does. `config.TrustLocal` gives these files to an agent whose NATS
host is `localhost` or a loopback address. This happens when `agent.join` is not
a NATS join string, `nats://` or `tls://` (osapi-io/osapi#2184). An agent with
an [`osapi://` join string](agent-join.md#the-join-over-https) gets the files
too:

- `nats-auth/agent.creds`, when the agent has no auth of its own, and
  `nats.server.auth` is operator mode with no `resolver_file`
- `tls/nats.crt` as its `ca_file`, when the TLS of the agent is on with no
  `ca_file` and no `fingerprint`, and `nats.server.tls.cert_file` is empty

The agent runs as `osapi`, and it cannot read `nats-auth` or `tls`
([The files of each component](#the-files-of-each-component)). Thus such an
agent cannot connect. The refusal, `ErrConfigNoJoin`, tells the admin to do one
of two things:

- set `agent.join` to a NATS join string of `osapi controller join token create`
- give the agent an auth of its own that it can read, and a `fingerprint` or a
  `ca_file` that it can read

The install never writes such a config. For an agent with no config, `--join` is
a NATS join string. The install refuses a different join string, such as the
`osapi://` string that `osapi controller join token create --transport https`
prints, with `ErrJoinNotNATS` (osapi-io/osapi#2199).

`--dry-run` calls the `get` method of the behavior. It reads each step that
`update` takes, in the same order (osapi-io/osapi#2044):

- the enabled list of the broker
- the copies of the NATS credentials, also of those that a restart of NATS will
  sign again
- the rescue units
- the socket of the broker
- each unit
- the restarts
- the owner and the mode of each file

It prints each step that the install would change. It changes nothing.

## The migrations of a release

A release can move a state of a host, such as a file of a component, to a new
place. A migration of the release does the move
([ADR 0068](../../adr/0068-install-runs-the-migrations-of-a-release.md)). It is
Go code, as in the migration tools of Go databases, such as goose. The kit is
the package `pkg/sdk/extension/migration` of the SDK, so osapi and each
extension write a migration in the same way:

```go
var plan, apply = migration.Move(migration.File{
	From: "/var/lib/osapi/audit.log", To: "/var/lib/osapi/audit/audit.log",
	Owner: "osapi-controller", Group: "osapi-controller", Mode: 0o600,
})

var Migration = migration.Register(migration.Define(
	5, "move-audit-log", "v0.7.0",
	"Move the audit log of the controller to its own directory",
	plan, apply,
	migration.Stops("osapi-controller"),
	migration.Reads("/var/lib/osapi/audit.log"),
	migration.Writes("/var/lib/osapi/audit/*"),
))
```

- The migrations of osapi are in `internal/behaviors/install/migrations/`, one
  file for each, named by its number, such as `0005_move_audit_log.go`, with its
  test beside it. `just migration-new <name>` writes the file of the next number
  and its test, and `just migration-scaffold-check` builds and tests such a
  file. A change writes a migration for each state that a release with
  `osapi install` has, and that the change moves
  ([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).
  The list is empty: no release with `osapi install` has a state that moved.
- The name of a migration of osapi has no dot. The name of a migration of an
  extension is `<vendor>.<name>`. The number gives the order in the Go module of
  the migration. `migration.Retire` keeps the number and the name of a migration
  that a change deleted, so no new migration uses them again.
- `plan` tells what the migration changes on the host, and changes nothing.
  `apply` makes the change. `migration.Move` copies a file to a temporary file
  in the new directory, syncs it and renames it into place. Then it sets the
  owner and the group, and removes the old file. When the two files have the
  same content, it sets the owner and removes the old file. When they differ, it
  fails and changes neither.
- `migrationtest.Run` runs `plan`, `apply` and `apply` again, and fails when the
  second `apply` changes something. `migrationtest.Check` fails on each rule of
  `osapi dsl migration validate`, and on a migration file with no test.

The ledger of a host is `/var/lib/osapi/migrations.json`, a file of root with
the mode 0644. Each row has the name, the number, the module, the time, the
build and the result. A migration is pending when the ledger has no row of it
with the result `ok`. The agent reads the ledger at each registration and sends
its rows, as it sends its limits. Thus the CLI and the UI read the same rows.
`osapi client agent get --json` has them in `migrations`. When the agent cannot
read the ledger, the registration has no rows. The controller gives each agent
`build_migrations` from the rows. It has the state of each migration of the
build of the controller on the host. It has each migration that did not run, and
each one that this build ran. A migration that an earlier build ran is not in
it.

Before step 01 of [the chain](#the-chain), the install runs each pending
migration one time, as root. The migrations of osapi run first. Then the
migrations of each extension run, by the name of the module. The migrations of a
module run by number.

1. It stops each active unit that the migration names in `Stops`.
2. It runs `apply`. A migration of osapi runs in the process of the install. A
   migration of an extension runs in a transient unit of `systemd-run`, as
   `osapi agent privileged migrate <name>` of the new binary. The unit has the
   SELinux domain `osapi_call_<vendor>_<name>_migrate_t` and the AppArmor
   profile `osapi-call-<vendor>.<name>-migrate`. It has `ProtectSystem=strict`
   and a `ReadWritePaths=` for the directory of each path of `Reads` and
   `Writes`. Each path is absolute or `*`, which opens `/`, and the rule `paths`
   of `osapi extension validate` refuses a different path. A unit that writes
   `*` is broad
   ([The policy of a call and of a step](security-policy.md#the-policy-of-a-call-and-of-a-step)).
   A move removes the old file that it reads. Thus the domain, the profile and
   the approval of the extension name each path of `Reads` as a write too, from
   one list. Before the unit starts, the install makes each directory of
   `Writes`, because systemd skips a `ReadWritePaths=` that does not exist. The
   step `install` gets these directories from the migrations of the build when
   it runs. Thus its guard lets it make them, and no file below them. The
   capabilities of the unit are only `CAP_CHOWN`, `CAP_DAC_OVERRIDE` and
   `CAP_FOWNER`. Before the first migration of an extension, the install loads
   the policy of the new build, which has these domains. This also holds under
   `sudo osapi install`.
3. It writes the row of the run to the ledger.

When a migration fails, the install stops with the error, and its row has the
error. Each unit that a pending migration names stays stopped. Each other unit
that a migration stopped starts again. The next run continues from the failed
migration. The install does not go back to the old build.

A unit does not start while a migration of its build that names it is pending.
The command of each unit reads the ledger first. A pending migration makes it
exit with an error that names the migration. These commands are
`osapi nats start`, `osapi controller start`, `osapi controller signer start`,
`osapi agent start` and `osapi agent privileged serve`. Thus no unit runs on a
state that its build did not move yet, also when the binary is in place before
the install runs.

A migration goes forward only. It has no step that undoes it. A host goes back
only to a release with the same migrations.

| What a user asks                                                      | Command                                                    |
| --------------------------------------------------------------------- | ---------------------------------------------------------- |
| The migrations of this build                                          | `osapi dsl migration list`, `get --name`, `validate`       |
| The state of each migration on this host, and what a pending one does | `osapi install --dry-run`                                  |
| What each migration did                                               | `osapi install`                                            |
| The state of each migration on each host                              | `osapi client cluster migration list`                      |
| What one migration changes on each host where it did not run          | `osapi client cluster migration get --name move-audit-log` |
| What the upgrade of the cluster changes                               | `osapi cluster apply --dry-run`                            |

Each command has `--json`. A migration has the state `ran`, `pending` or
`failed`. Its `why` is the error of its last run, the error of its plan, or the
migration that failed before it.

The two `client cluster migration` commands read the API. They need no cluster
file and no SSH. The Migrations tab of the rollout page of the UI shows the same
data ([The rollout page](ui.md#the-rollout-page)):

- `GET /api/cluster/migration` gives each migration of the build of the
  controller, with its state on each host. The state comes from the ledger that
  the agent of the host sends with its registration. The list has each host that
  stays in the Cluster spec, in its order, then each other agent of the
  registry, by hostname. A host with no agent has `agent: false` and no state.
  An agent that sends no row has a `note`: the host ran no migration, or the
  agent cannot read the ledger. The read sends no job.
- `GET /api/cluster/migration/{name}` sends `install get` to the agent of each
  host where the migration did not run, by its machine ID. Thus two agents that
  claim one hostname each get their own read. It gives what the migration
  changes on each host, in `changes`. An agent that `valid_target` refuses, such
  as a pending agent, gets no job. Its `note` says why.

`GET /api/cluster/migration` needs `cluster:read`.
`GET /api/cluster/migration/{name}` needs `install:read`, the permission of
`install get`. It also needs `cluster:read`, because it names the hosts of the
spec. A token with no `cluster:read` gets a 403. The two reads show an agent
that the spec does not name only to a token with `agent:read`. A token with a
scope sees only the agents of its scope, and no host with no agent, as in the
list of the agents.

The read of each host has the span `cluster.migration.plan`, with
`osapi.install.migration`. The middleware writes the audit entry of each
request, `ListClusterMigrations` and `GetClusterMigration`
([A read is recorded and not summarised](audit.md#a-read-is-recorded-and-not-summarised)).

`GET /api/cluster/migration/{name}` gives a plan only for a migration of the
build of the controller. A different name is a 404. The plan of `install get`
comes from the build of the agent. A host whose agent runs a build without the
migration has a `note` that says so. This occurs in a rollout, after the control
plane runs the new build and before the upgrade of the host.

The preview of a build that the fleet does not run yet stays with
`osapi cluster apply --dry-run`. It checks the build of each host, as the apply
does. Then, over SSH, it writes this build to `/run/osapi-plan/osapi` on the
host, a path that only root can write. It runs its `install --dry-run`, and
removes it. A read job cannot do this: a read runs as root only through a read
step, and a read step writes nothing.

This is what each attacker of
[The fleet and the attackers](principles.md#the-fleet-and-the-attackers) can do
to the two reads, and what stops it:

- A hacked agent can change ledger rows. The rows are not in the signed part of
  a registration, as the load is not. Thus the list can show a wrong state, and
  the list is a report. A plan is the answer of a job, and the controller checks
  each answer with the stored key of its machine. Thus a hacked agent cannot
  change the answer of a different host.
- A network attacker meets the TLS of the API. The rows go over NATS in the
  registration with no signature. Only the TLS of NATS stops a network attacker
  from changing them ([The bus can use TLS](transport.md#the-bus-can-use-tls)).
  Without it, the list can show a wrong state of each host. The controller
  checks the answer of each job, so the attacker cannot change a plan. A read
  gives no secret.
- A bad job or a bad behavior gets no write: `install get` runs as root only
  through read steps.
- A hacked controller gets nothing new: it can send `install get` to each agent
  already.

One request of a plan reads each host where the migration did not run, at most
16 at a time, for at most 5 minutes. No call of the API runs for longer, so the
CLI gets the answer before `controller.client.timeout`, 10 minutes by default. A
host that the request did not read in time has a `note`.

Each read waits at most `controller.api.job_timeout`, 30 seconds by default.
Thus one request reads at least 160 hosts, and 4,800 hosts at 1 second a read. A
token with a scope reads fewer hosts.

v0.4.1 has `osapi cluster migration status` and `osapi cluster migration get`.
Thus they keep working, with a warning, for one minor release, and v0.6.0
removes them
([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).

Each deprecated form reads the same route as its new command, with its own span,
`cluster.migration.status` or `cluster.migration.get`. It prints the answer in
the shape of v0.4.1, with `host` and `note` after its fields. Each ignores
`--file`, and `get` also ignores `--allow-unsigned`.

Each form lists an agent that the spec does not name with its hostname as the
address. It gives a host of the spec with no agent the note
`no agent of the host is in the registry`. `get` lists only the hosts where the
migration did not run.

Each migration has the span `install.migrate`, with `osapi.install.migration`,
`osapi.install.migration_number` and `osapi.install.migration_changes`. Its
audit entry is `install.migrate`, with its name as the target. Under
`osapi install` and `osapi cluster apply`, the actor is `local`. The summary has
the number, the module, the build and the count of the changes. A migration has
one entry, or only a line of the log:

- On a host with the config of the controller, the install writes the entry. A
  failed migration has the code 500 and the error. The audit log does not take
  the entry when NATS is not up. Then the install keeps it in
  `/var/lib/osapi/install.audit`, and the next install sends it.
- A host with no config of the controller, such as the host of an agent or of
  NATS, keeps no audit log. Its install writes no entry and keeps none. It logs
  the action. Its next install removes an earlier `install.audit` of the host.
- For a host with no config of the controller, `osapi cluster apply` keeps the
  entry of each migration beside the cluster file. It gives each entry to
  `POST /api/audit/local`. It keeps no entry for the host of the controller,
  because the install of that host writes it.

A failed install prints no result. Thus, on a host with no config of the
controller, `osapi cluster apply` counts the rows of the ledger of the host
before the install. After an install that failed, it reads the ledger again.
Each row that the install added is a migration that ran or that failed in that
run, and `apply` keeps its entry. The ledger has no changes of a migration, so
the count of the changes in such an entry is 0. A first install of the
controller that fails before it writes the config of the controller keeps no
entry. Its migrations are only a line of the log.

Through the controller, the job client writes the entry of each migration in the
answer of `install update`. Its summary also has the host. The entry has the
actor of the job: the subject of the token of the request, or the reconciler
`reconciler:cluster` for a rollout. The answer of a failed install has no
result, and its error names the migration that failed. Thus the entry of a
failed migration has the code 500, and its summary has the host, the number and
the error. The migrations that ran before it in the same run have no entry. The
controller writes only from an answer that it collects. A request with
`no_wait`, and an answer that comes after the timeout, have no entry.

No span and no entry has the content of a file.

A migration of an extension is a part of the kind `migration`. The request for
the approval of the extension names each migration, the units that it stops and
the files that it reads and writes. It also names its capabilities, its domain
and its profile. A release of the extension is a new version of its module. Thus
a release that adds a migration waits for a new approval
([The approval of an extension](extensions.md#the-approval-of-an-extension)).

## Through the controller

osapi-io/osapi#2264 and osapi-io/osapi#2265 built this, for osapi-io/osapi#1954.
The controller runs the install as a job, on a host that has an agent
([ADR 0017](../../adr/0017-roles-through-reconciler.md)).

- `install` is a served behavior, in the area software. It has `PUT`, `GET` and
  `DELETE` at `/api/node/{hostname}/install`, and the commands
  `osapi client node install update`, `get` and `delete` with `--target`. Each
  write is `.AdminOnly()`.
- Each method runs the chain of the install as root, in one privileged step of
  the broker. `update` runs the step `install`, `get` runs `plan`, and `delete`
  runs `uninstall`. Before `plan`, `get` runs the step `compare`, which gives
  the state of each file of the trust that the plan needs
  ([The plan of install](security-policy.md#the-plan-of-install)). `plan` and
  `compare` are read steps, because a read method runs only read steps. Each
  step of the chain writes a file that root starts, so smaller steps add no
  limit ([The trust](#the-trust)).
- The steps `install`, `plan` and `uninstall` run each program, and have the
  capabilities of each step and root call of the behaviors of the chain.
  `compare` runs no program, and has only `CAP_DAC_READ_SEARCH`. `install` and
  `uninstall` write only the paths of the install that they declare
  ([The trust domain](security-policy.md#the-trust-domain)). They relax
  `ProtectSystem`, `ProtectKernelTunables` and `NoNewPrivileges`, and are
  `RootEquivalent()`. `plan` is `Read()`. It writes no path, relaxes no setting
  and is not root-equivalent.
- In the step, the chain runs the steps of `group`, `user`, `directory`, `file`,
  `service` and `sysctl` in its own process, with no second guard. A guard
  inside a guard refuses the sync of a directory that `atomicfile` makes.
  `semodule` and `apparmor_parser` run in the step. The host of the broker keeps
  no state, so the chain takes the local state of `osapi install`.
- A `delete` that names `agent` removes the units of the broker, and the broker
  runs the step. The stop of its service would stop the step. Thus the step
  starts a timer of systemd, and gives its result. Five seconds later the timer
  runs the uninstall of the same components in the unit `osapi-uninstall`. The
  log of that unit has each step, and the policies of the agent do not limit it.
  When the timer does not start, the `delete` fails and removes nothing. A
  `delete` that does not name `agent` runs at once, and so does
  `osapi uninstall` on the host.
- A `delete` of `nats` or `controller` would stop the NATS server or the
  controller that its own job needs. The caller would then get no answer. Thus
  the rule `idle_components` reads the registry, and refuses the request when
  one of them runs on a host of the target. The error names the host, where a
  person runs `sudo osapi uninstall`. A delete of only the agent is valid, and
  `osapi uninstall` has no such check. The rule compares the machine ID of the
  registration, because a controller registers with the machine ID of its host,
  as NATS does. Its hostname is that of its start, so a rename of the host makes
  it stale. A registration with no machine ID compares the hostname.
- `privileged` of `update` names the enabled list of the broker. The rule
  `has_install` refuses a list that is not empty and does not have `install`,
  because the broker would then refuse each later update. An empty list keeps
  the list of the host. `osapi install` can leave out `install`: it runs the
  method through `behavior.Call`, which passes the rule.
- It adds a role, `nats` or `controller`, to a host that runs an agent, and it
  upgrades the components of a host. It cannot put the first agent on a host,
  because a host with no agent has no path for a job. That agent comes from
  `sudo osapi install --agent`, or from
  [`osapi cluster apply`](reconcilers.md#osapi-cluster-apply) over SSH.
- `osapi cluster apply` gives the credentials of NATS to `osapi install` on the
  host, not to a request
  ([NATS and the controller on two hosts](reconcilers.md#nats-and-the-controller-on-two-hosts)).
  A request can give them in `nats_auth`, a secret. The rule `nats_auth_files`
  makes the check of the host in the controller. The value must be a JSON object
  of the files of `nats-auth`, with the credentials of the controller. The error
  shows the value as `[redacted]`. A reference passes, and the route checks the
  value that it resolves to. The step of root keeps its own check.

`update` and `delete` are `Disrupts`, so their examples never run on the host of
the integration test. `get` takes `components` as a list in its query, one
parameter for each item, such as `?components=nats&components=agent`
([The API](api.md)).

The Cluster spec is the topology, and the first `osapi cluster apply` puts NATS
and the controller on their hosts.

### The binary of an upgrade

An `update` of the install runs the binary at `binary`. `install get` takes no
`binary`: it plans the binary that runs. Through the controller, the binary
comes from the object store. `osapi client file upload` stores it, and `update`
names the object in `object` and its SHA-256 in `sha256`. The rule
`required_with` makes `sha256` required with `object`. The agent reads the
object over NATS, because an agent reaches NATS and nothing else
([Agent join](agent-join.md#why-nats-is-the-transport)).

The SHA-256 alone passes osapi for a different CPU, or a file that is not osapi.
The services of the host then do not start again. Thus the rule `install_object`
reads the build info of the object in the controller. Its main package is osapi,
and its system and its CPU fit each host of the target. The main package of a
build of [osapi xbuild](xbuild.md) is `osapi.invalid/xbuild`. The rule accepts
it when the build info has the module `github.com/osapi-io/osapi`. It passes
over a darwin host, which the install skips. The controller keeps the build of
each object by its digest, because the Cluster reconciler checks each host at
each run. The step makes the same check on the bytes that it copies, because a
job can come with no check of the controller.

The agent compares the SHA-256 of the binary on its host first, and gets the
object only when it differs. Then it checks the signature of the fleet before it
writes the object. A build key that is not revoked must have signed the SHA-256
and the extensions. `allow_unsigned` installs a development build with no
signature ([An agent upgrade](build-signatures.md#an-agent-upgrade)). It
[pulls the object](../nats-client/README.md#the-read-of-an-object) 1 MiB at a
time, so an upgrade of many hosts does not fill the memory of NATS.

The agent writes the object at `/var/lib/osapi/agent/osapi.upgrade`. Then the
step `install` reads that file one time through the guard, and checks the
SHA-256 of the bytes as root. Thus the agent cannot change the file between the
check and the copy. The binary does not go in the input of the step: the content
field of a step of managedfile holds at most 48 KiB. The agent removes the file
after the step.

The broker of the old build then plans the new build. It writes the same bytes
to `/run/osapi-plan/osapi`, which only root can write, and runs
`install --dry-run --json --agent` of that copy. A pending migration of the new
build can stop the agent, the broker or NATS. These carry the step: the agent
waits for it, the broker runs it and NATS carries the result. Thus the broker
refuses such an upgrade with `ErrUpgradeStops`, keeps the old binary, and keeps
running. Run `sudo osapi install` with the new binary on the host. Else it
writes the same bytes to `binary`, and the step stops there with `replaced`. The
agent asks for the step again. For that connection, the socket of the broker
starts a broker of the new binary. It runs the chain with the migrations of the
new build.

An upgrade of the agent restarts the agent that runs the job. Thus the step does
not restart the agent at once when the agent runs the install. It starts a timer
of systemd that restarts `osapi-agent` five seconds later, so that the agent
writes the result of the job first. `osapi install` restarts the agent at once.
The next `install get`, or the next reconcile of the host, reads the version
that the new agent reports. Before the update, the Cluster reconciler cordons
the host. Thus the agent runs no job of a person in the restart
([A reconcile of a host](reconcilers.md#a-reconcile-of-a-host)).

A stop of the agent, such as this restart, does these steps:

1. The agent writes the timeline event `stopped`, and stops its consumers. Thus
   it takes no new job.
2. It waits for the jobs that run, up to `agent.shutdown_timeout`, a flag of
   `agent start`. The default, 35 minutes, is longer than the longest step of a
   behavior, the 30 minutes of a write of `package`. A test of the defaults
   fails when a step gets longer. A job that ends in the wait sends its answer.
3. A job that still runs at the end is cut. The agent writes the marker
   `cut.<job>.<machine id>` in the jobs bucket, in the root span `job.cut`. The
   `job-cut` reconciler of the controller writes the audit entry `job.cut`, with
   the actor `agent` and the machine ID as the user. It counts the job in
   `osapi_jobs_cut_total`. An agent host keeps no audit log. NATS gives the
   message of the job to the next start of the agent. That agent counts it in
   `osapi_jobs_redelivered_total`, and runs it when it has no answer.
4. The agent stops its loops, and deletes its registration.

### A job that is older than the last one

The jobs of a host do not always run in the order that the controller made them.
NATS delivers a job again when the agent could not read it, up to 5 minutes
later. The job of an older Cluster spec would then put an older binary on the
host. Thus the agent keeps the time of the newest install with `managed` that it
ran, in `/var/lib/osapi/agent/cluster-job`. The time is the one in the signed
job. The agent refuses an older install with `managed` and an older delete, with
`ErrOlderJob`, before it gets the binary. A time in the file that is not past
comes from a controller with a wrong clock, and refuses nothing.

### The trust

Each step of the install writes a unit, a config or a binary of a service that
root starts. Thus the behavior is `RootEquivalent()`, and its docs page says so.
A host takes part in the install through the controller only when it enables the
behavior, with `sudo osapi agent privileged enable --name install`. The broker
then runs the four steps of `install`
([Enabled behaviors](privileges.md#enabled-behaviors)). A taken-over agent on
such a host has root. A host that does not enable it keeps the limits of its
enabled list.

### Audit and spans

The route writes the audit entry of each request. The join string is a
`secret.Value` input, so the entry has it replaced. The job has its chain, with
each root step of the broker
([Root steps in the chain record](root-broker.md#root-steps-in-the-chain-record)).
The spans are those of a job, of each call of a behavior, and of each request to
the broker ([The spans of the broker](root-broker.md#the-spans-of-the-broker)).
Each migration adds the span `install.migrate`, and the step `install migrate`
with its name in the chain of the job
([The migrations of a release](#the-migrations-of-a-release)).

### What a user learns without the source

`osapi client node install get`, `update` and `delete` come from the definition,
as the commands of each served behavior do. Their CLI pages and their API pages
come from the same definition ([Behaviors](behaviors.md)). The `osapi` skill
names the commands in `references/behaviors.md`, with their `--json` use and a
link to the docs page of the behavior. That page says that the behavior is
`RootEquivalent()`, and that a host enables it with
`osapi agent privileged enable --name install`. The MCP server of osapi has a
tool for each of the three commands.

## The files of a release

A release has the binary of each platform, the UI, `checksums.txt`, `install.sh`
and `attestations.jsonl`. `checksums.txt` finds a damaged download. An
attestation proves who built a file: it has the SHA-256 of the file, and the
workflow, the tag and the commit of the build. The release workflow signs it
with a short-lived certificate of Sigstore that names the workflow, so osapi
keeps no signing key ([ADR 0026](../../adr/0026-release-attestations.md)).

`.github/workflows/release.yml` makes one attestation for all the files that
`checksums.txt` lists, `install.sh` too, and one for `checksums.txt`. Its last
steps attach both as `attestations.jsonl`, one on each line. The release is a
draft until then. v0.3.0 and the releases before it have no attestations.

The UI is `osapi_<version>_ui.tar.gz`, a `meta` archive of `.goreleaser.yaml`
with each file of `ui/dist/`. The module of osapi does not have `ui/dist/`,
because it is not in git. [osapi xbuild](xbuild.md#the-ui) downloads the UI of
its release and embeds it in a custom build. It verifies `checksums.txt` of the
release with the check of `apply` first. While the release is a draft, a step of
the workflow stops a release whose UI has no `ui/dist/index.html`, or is not in
`checksums.txt`. Releases before the first release of `osapi xbuild` have no UI.

[The check of osapi cluster apply](#the-check-of-osapi-cluster-apply) and
[the install script](#the-install-script) read that file. The API of GitHub
gives the attestations too, but it takes 60 requests in an hour from one IP
address with no token. `gh attestation verify` needs an account for the API, and
none for a file that `--bundle` names.

### The check of osapi cluster apply

[`osapi cluster apply`](reconcilers.md#osapi-cluster-apply) downloads the
release of its own version for a platform that has no binary on this computer.
It verifies `checksums.txt` and each binary with the Go library `sigstore-go`,
before it copies the binary to a host. An attestation passes when these are
true:

- It has the SHA-256 of the file, and it is in the transparency log of Sigstore.
- Its certificate has the issuer `https://token.actions.githubusercontent.com`
  and the name
  `https://github.com/osapi-io/osapi/.github/workflows/release.yml@refs/tags/v<version>`.
  Thus a build of a fork, of a branch or of a different release does not pass.

The binary must also have the SHA-256 that `checksums.txt` gives for its name.
The attestation alone also passes for the binary of a different CPU.

The run stops when a file has no attestation that passes, or when `apply` cannot
read the trusted root. The error has the file and the reason, and says to give
the binary in `binaries` of the cluster file. No flag turns the check off. A
host that the run did before the error keeps its install.

The trusted root is the public keys of Sigstore. A run that downloads a file
needs GitHub and `https://tuf-repo-cdn.sigstore.dev`, where `sigstore-go` reads
the root. `apply` keeps no copy. The library starts from a root in the osapi
binary, and takes each later root that the root before it signed. Thus an old
osapi still verifies after its own root expired. A fixed copy needs no network,
but it keeps a key that Sigstore removed.

`apply` does not verify a path of `binaries`, which the person chose. It also
does not verify the binary that runs it, because a changed binary would pass its
own check. The result has a row for each platform, with the source of the binary
and `verified`. For these two, the text says `not a verified release`. `apply`
asks the controller to sign each binary, a release with its version, and the row
has `key`, the build key that signed it. `install update` checks no attestation,
because an agent reaches NATS and nothing else. It checks the signature of the
fleet ([The binary of an upgrade](#the-binary-of-an-upgrade)).

The read of the root is a span `cluster.trusted_root`, with its URL. Each check
is a span `cluster.verify`, with the file, the release and the error of a
refusal. A refusal writes no audit entry, because the file gets to no host.
`verify-a-release.md` of the osapi docs and `references/components.md` of the
`osapi-operations` skill tell the check and the two hosts that it needs.

### The install script

`install.sh` gets osapi onto a Linux or macOS machine, on `amd64` or `arm64`:

```bash
curl -fsSLO https://github.com/osapi-io/osapi/releases/latest/download/install.sh
sudo sh install.sh                        # the latest release
sudo sh install.sh --version v0.4.0       # the release that you name
sudo sh install.sh --join join.txt        # also the agent, which joins a controller
sudo sh install.sh --join - < join.txt    # the same, from standard input
```

1. It refuses a different OS or CPU, and names what `uname` gave. With `--join`
   it also refuses macOS, as `osapi install` does.
2. It takes the latest version from the redirect of `releases/latest`, which
   needs no API and no token.
3. It compares the SHA-256 of the binary with `checksums.txt`. When the machine
   has `gh attestation verify`, the script also verifies the binary, with the
   workflow and the tag that `apply` requires. A check that fails stops it.
4. It renames the binary into place at `/usr/local/bin/osapi`.
5. It prints the version and its check: `the GitHub attestation`, or
   `only the checksum, which does not prove who built the file`.
6. With `--join`, it gives the join string to `osapi install --agent --join -`
   on standard input.

The script refuses a join string as the value of `--join`, because the process
list shows it. In `curl ... | sh`, standard input is the script, so `--join -`
does not work there. To check the script, run `gh attestation verify` on the
file first. The script writes no audit entry and no span. The controller records
[the join](agent-join.md#the-join-over-nats).

The job `install-script` of `go-int.yml` runs the script in a container of
Debian, Ubuntu, Fedora, openSUSE and AlmaLinux. A build of the checkout takes
the place of a release. A container has no systemd. Thus the job checks what the
script gives to `osapi install`, and not the install.

## Platforms

The install runs on each Linux family with systemd: the Debian family, Fedora,
RHEL and SUSE. On macOS it refuses, and names the platform. On macOS, the
controller and the NATS server start as a plain process, and osapi installs no
service there. The hub of [the lab](../osapi-lab/README.md) is a Mac, so the lab
runs them in a Linux VM on it.

## What this page does not cover

- The sandbox of each call and step that the broker runs:
  [The root broker](root-broker.md).
- The join of an agent: [Agent join](agent-join.md), also
  [with no SSH](agent-join.md#join-a-machine-with-no-ssh).
- A deb or an rpm package. osapi has none.
- The exchange between NATS and a controller on two hosts:
  [NATS and the controller on two hosts](reconcilers.md#nats-and-the-controller-on-two-hosts).
