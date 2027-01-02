# Built-in behaviors

Each operation on a node of osapi is a [behavior](behaviors.md). This page has
the decisions in the behaviors that osapi ships. It tells why each one reads or
writes as it does, and what a test on a real host found. The definition of a
behavior, and the docs page that osapi generates from it, tell what the behavior
does. This page tells why.

Each behavior replaced a hand-written domain. sysctl was the first
(osapi-io/osapi#731), and command was the last (osapi-io/osapi#1113). Where a
behavior answers differently from the domain that it replaced, this page says
so.

## The reads of a node

uptime, os, memory, load and disk moved together. Each one reads through
`host.Host`, not gopsutil, so that the fake host can run their examples.
hostname moved with them. Its `update` runs `hostnamectl` on each Linux family.

`status` is the summary of a node, at `GET /api/node/{hostname}/status`
(osapi-io/osapi#945). It requires the hostname, uptime, os, load, memory and
disk behaviors, and calls the `get` of each through `behavior.Call`. A read that
fails is in `errors`, and the other reads still answer.

gohai reads the timezone on each platform, and `timedatectl` sets it on each
Linux family (osapi-io/osapi#964).

## sysctl

`list` reads each parameter under `/proc/sys`, and its `match` reads the key,
such as `net.ipv4.*`. `get` reads any key. Each entry tells if osapi manages it.
`update` sets a parameter and manages it, also when osapi did not manage it
before.

Thus sysctl reads the host as it is, as Ansible, Salt and Puppet do, and not
only the parameters that osapi wrote.

A `delete` puts back the value that the kernel held before osapi set the key
(osapi-io/osapi#1968). A removal of the conf file alone does not do this. When
no other file sets the key, the kernel keeps the value of osapi until a reboot.
Thus a new conf file keeps the earlier value on a `# Before:` line above the
`key = value` line. To sysctl, that line is a comment. A later `create` or
`update` keeps the line. The write step allows one `# Before:` line, with a
value that the apply step allows.

The delete sets the earlier value first. Then it removes the file and reloads.
Thus a restore that fails leaves the file, and the next delete tries again. The
delete puts back a value only for a file that osapi records as deployed. It puts
back nothing for a file with no record, or with an undeployed record. It also
puts back nothing when a different file that `sysctl --system` reads sets the
key, with the same value or not. The reload sets the value of that file. A file
with no `# Before:` line puts back nothing too, and the parameter keeps its
value until the next reboot.

A `create` or an `update` of a conf file that has the content and no record
records the file and applies it (osapi-io/osapi#1808).

Some keys under `net.` can cut the host off from osapi. A `create` or an
`update` of such a key is a pending change. The controller confirms it, or the
rescue on the host puts back the conf file and the value of the kernel. Such a
key sets the addresses of an interface, its routes, the hop limit of its packets
or how other hosts reach it. Examples are `net.ipv6.conf.all.accept_ra` and
`net.ipv4.ip_default_ttl`. The tuning keys, such as `net.core.*` and
`net.ipv4.tcp_*`, are a normal write. While a pending change of one job holds a
conf file, another job that writes a different value to the file, or deletes it,
fails.
[A network parameter of the kernel](pending-changes.md#a-network-parameter-of-the-kernel)
has the keys, the reason and the steps.

## Packages

Packages are two behaviors (osapi-io/osapi#964). `package` reads through gohai
on each platform with rpm or dpkg. It installs and removes with `apt-get` on the
Debian family, with `zypper` on SUSE, and with `dnf` on Fedora and the RHEL
family (osapi-io/osapi#2001). Each manager has its own root shape. dnf5 refuses
`--` after its command, so the dnf shape has no `--`. A package name cannot
start with `-`, so dnf cannot read the name as an option. A version is
`name=version` for apt-get and zypper, and `name-version` for dnf, in the form
`[epoch:]version-release` that the list gives. A version lower than the
installed version installs: apt-get gets `--allow-downgrades`, and zypper gets
`--oldpackage`. dnf needs no option (osapi-io/osapi#1820).

apt-get waits 300 seconds for a lock that a different process holds. zypper and
dnf do not wait. When zypper exits 7, or dnf cannot get the lock of the rpm
transaction, the install, the remove and the refresh fail at once. The error is
`<tool> is busy`. There is no retry (osapi-io/osapi#2006).

zypper gets `--name`, so it installs the package with that name, and not a
package that provides the name as a capability. After each install, the provider
reads the packages again. If no package has the name that the caller gave, the
install fails, and the error names both packages. The check ignores an
architecture suffix, so `libc6:i386` checks as `libc6`, and `bc.x86_64` checks
as `bc` (osapi-io/osapi#2007). The Go package is `packages`, because `package`
is a Go keyword.

A remove of `netplan.io` leaves a host with no config of its network, and osapi
cannot reach it again. Thus the rule `removable_package` on the name of `delete`
refuses `netplan.io`, `NetworkManager`, `network-manager` and `systemd`, also
with an architecture, such as `NetworkManager.x86_64`. The description of the
field in the spec has the list. An install and a read of these packages operate.

When apt-get cannot find the package or the version, or cannot download a file
that its index names, the index is old. The error then says to refresh the index
with `osapi client node package updates update`, then to try again. The output
of apt-get stays at the end of the error.

A `create` and a `delete` give `packages`: each package that the write changed.
A package that the write installed has a `new_version` and no `old_version`. A
package that it removed has an `old_version` and no `new_version`. A package
that it moved to a different version has the two. The list includes each
dependency that the package manager installed, upgraded or removed with the
package. The provider reads the packages through gohai before and after the
write, and compares the two lists by name, architecture and version. It does not
read the output of apt-get, zypper or dnf, because that output changes with each
version of each manager. A second version of a package next to the first, such
as a kernel, is a new version of its own. The CLI table gives the names, and
`--json` and the UI give the versions.

`updates` lists and refreshes the package index:

- with apt on the Debian family
- with zypper on SUSE
- with dnf5 on Fedora and the RHEL family

The list of dnf has no installed version, so the provider joins
`dnf repoquery --upgrades` and `--installed` by name and architecture. The list
of zypper is its `--xmlout list-updates`. Each list reads the cache that the
last refresh wrote, and does not get the index. It is under the collection of
`package`, with `behavior.Under`:
`osapi client node package updates list|update`, at
`/api/node/{hostname}/package/updates`. Its permissions are `package:read` and
`package:write`, the parent's. The refresh stays a write, so `package:write`
stays with `automation`. An `install` action would give it `package:execute`,
which the operator role gets (osapi-io/osapi#1258). Until osapi-io/osapi#1258 it
was the behavior `updatepackages`, with the permissions `updatepackages:read`
and `updatepackages:write`. The index is what the repositories have, not a fact
about the host, so gohai does not read it. A refresh runs `apt-get update`,
`zypper --non-interactive refresh` or `dnf makecache --refresh`. It reports
`changed: true` only when a file of the index changed: a Release file under
`/var/lib/apt/lists`, or a `repomd.xml` under `/var/cache/zypp/raw` or
`/var/cache/libdnf5`. Each manager prints the same lines when nothing changed.
The apt module of Ansible reports a change on each update that runs, from the
time stamp, and has `cache_valid_time` to skip one. That breaks the rule that a
second identical call changes nothing. The `Get:` lines of `apt-get` do not tell
either, because the CI runner prints them on each run. No method of osapi
upgrades each package of the host. A refresh changes no package, so its result
has no list of packages.

## The limits of a workload

A workload is what a behavior deploys and leaves on the host to run: a service,
a schedule or a container. It runs outside `osapi.slice`, with its own limits.
The caps of osapi come from measurements of osapi, and osapi cannot know what a
workload needs ([ADR 0089](../../adr/0089-a-unit-carries-what-systemd-does.md)).
A unit with no `Slice=` runs in `system.slice`, and docker puts a container in a
cgroup of its own. A call of the broker, such as a command of `command exec`, is
not a workload. It ends with its job, and runs in `osapi-work.slice` with the
caps of osapi.

The limits of a schedule and of a container are the field `limits` of the input,
the struct `types.Limits` of the SDK. It names no runtime, and each provider
maps it. Thus a new runtime, such as podman or launchd, adds a mapping and no
new input:

| Field                | Rule                         | systemd      | docker create                            |
| -------------------- | ---------------------------- | ------------ | ---------------------------------------- |
| `memory`             | `limit_size`, such as `512M` | `MemoryMax=` | `--memory`                               |
| `memory_reservation` | `limit_size`, at most memory | `MemoryLow=` | `--memory-reservation`                   |
| `cpus`               | `limit_cpus`, such as `1.5`  | `CPUQuota=`  | `--cpus`                                 |
| `cpu_weight`         | 1 to 10000                   | `CPUWeight=` | `--cpu-shares`, weight × 1024 / 100      |
| `tasks`              | 1 or more                    | `TasksMax=`  | `--pids-limit`                           |
| `io_weight`          | 1 to 10000                   | `IOWeight=`  | `--blkio-weight`, weight × 5, 10 to 1000 |

- `limit_size` takes a count of bytes with K, M, G or T, and no percent of the
  memory, because docker takes no percent. The size is under 2^63 bytes, because
  systemd ignores a `MemoryMax=` that it cannot parse.
- `limit_cpus` takes at most two decimals, so `CPUQuota=` is a whole percent:
  `1.5` is `150%`.
- docker takes the weights of cgroup v1. Thus a weight converts as systemd
  converts it on cgroup v1: a weight of 100 is 1024 CPU shares and a blkio
  weight of 500.
- An empty field sets no limit.

`Limits.Systemd()` gives the lines of the directives, and `SystemdLimits()`
reads them back from a unit file. A behavior of an extension takes the same
struct from the SDK, and its provider maps it, with `Systemd()` for a unit. Thus
the workloads of an extension have the same limits.

The CLI has a flag for each field, such as `--limits-memory 512M`. The generator
of the CLI makes a flag for each field of a struct whose fields are flags. The
API, the SDK and the form of the UI take `limits` as an object. The read of each
workload shows its limits from the API, so the CLI and the UI show the same
values. A cell of a table names each limit, such as `memory=512M tasks=64`. A
schedule reads them from its record, a service from its unit file, and a
container from `docker inspect`, through gohai. The read of a container has
`oom_killed: true` when docker recorded an OOM kill in the container since its
last start. In an OOM kill, the kernel stops a process of the container because
the container used more memory than it can have. When the kernel stops the main
process, the container stops at once, and docker does not always record the
kill. `oom_killed` is then false.

A limit is input of its behavior. Thus its write has the audit entry of that
behavior. The span of the method has each field that the input gives, such as
`osapi.behavior.input.limits.memory`. A limit is not a secret.

An OOM kill that docker or systemd recorded for a workload is an `oom_killed`
event in the timeline of its host ([The timeline](timeline.md)). At each facts
report, the agent reads the units of systemd through gohai. The agent is in no
group that reaches the socket of docker. Thus it reads the containers as root,
through the read step `containers` of the docker behavior, as `docker list`
does. A container with `oom_killed: true` is an event when the read before did
not have it. So is a unit whose last run ended with `Result=oom-kill`, such as
the unit of a service or a schedule. The message names the workload, such as
`container web` or `unit osapi-app.service`. The first read after a start is
where the comparison starts. The agent compares each runtime on its own. A read
that failed, or that gave a part of the workloads, is no comparison for its
runtime, so a kill is one event. A failed read of docker does not stop the
events of the units. A workload that starts again before the next facts report
has no event, because docker and systemd clear the kill when it starts. A kill
that docker did not record has no event. The read of a schedule or a service
does not show an OOM kill.

An `update` of a schedule with no `limits` keeps the limits that the schedule
has. Thus only a `delete` and a `create` remove all of its limits. The reads do
not show a limit that has no effect on a host, such as `MemoryLow=` on cgroup
v1.

## Services

gohai reads the services of each Linux host with `systemctl`
(osapi-io/osapi#991). On each Linux family, `create` and `update` deploy an
uploaded object, or the `content` of the input, as
`/etc/systemd/system/osapi-<name>.service`, through the `object` and
`managedfile` behaviors. A deploy of `content` reads no object
([A host with no cluster](behaviors.md#a-host-with-no-cluster)).

A service that osapi deploys is a workload. It has the limits that its own unit
file gives ([The limits of a workload](#the-limits-of-a-workload)). `list` and
`get` show them in `limits`, from the unit file of each unit that osapi
deployed. These are its resource directives: `MemoryMax=`, `MemoryLow=`,
`CPUQuota=`, `CPUWeight=`, `TasksMax=` and `IOWeight=`. A unit file that the
agent cannot read shows no limits, and the read does not fail.

The rule `no_osapi_slice` is on the `content` of `create` and `update`. It
refuses a unit file whose `Slice=` is `osapi.slice` or a slice whose name starts
with `osapi-`. It also refuses a `Slice=` with a specifier, such as `%p.slice`,
because systemd expands it. The unit of service `app` is `osapi-app.service`, so
`%p.slice` is `osapi-app.slice`, a child of `osapi.slice`. The rule reads the
lines as systemd reads them (systemd.syntax(7)). A line that ends in a backslash
goes on at the next line, and a comment line is left out. Thus `Slice=\` with
`osapi.slice` on the next line is refused too. The error names the rule. The
content of an object is not in the request. Thus the agent refuses such an
object when it reads it, and the error names the rule. Only a step of `install`
writes such a `Slice=`, in a unit of osapi, through the same `create` and
`update`. Thus the rule passes a call in the process, as `not_osapi_path` does.
An install does not change the unit of a behavior, also when its name starts
with `osapi-`
([The resource limits of the units](install.md#the-resource-limits-of-the-units)).

A name that ends in `@`, such as `app@`, is a template unit,
`osapi-app@.service`. systemd starts a template only as an instance. Thus osapi
only deploys it.

A name that ends in `.socket`, such as `app.socket`, is a socket unit,
`osapi-app.socket`. systemd starts its service when a client connects to the
socket.

A name that ends in `.timer`, such as `app.timer`, is a timer unit,
`osapi-app.timer`. systemd starts its service at the times of its calendar. The
`schedule` behavior deploys timers ([Schedules](#schedules)). `delete`, `start`,
`stop`, `restart`, `enable` and `disable` are actions on a unit that osapi
deployed.

`delete` disables and stops a unit before it removes the file of the unit. For a
unit that is not a template, it runs `systemctl disable --now`. It runs it only
when the unit has a link that `systemctl enable` makes, or systemd shows the
unit as active. These are the links:

- a link with the name of the unit in a `.wants`, `.requires` or `.upholds`
  directory
- the link of an enabled instance of a template unit in such a directory, which
  points to the file of the template
- an `Alias=` link next to the file of the unit

A template, such as `osapi-app@.service`, runs only as its instances. On systemd
253 and older, `systemctl disable --now` of a template fails on the stop, and
stops no instance. Thus for a template, `delete` runs `systemctl disable` with
no `--now`, only when the template has a link. Then it runs `systemctl stop` for
each instance that runs, with a link or not. When the read of the instances
fails and gives no list, the delete gives that error.

The stop of an instance is a root call of its own, `stop-instance`, which is
`RootEquivalent()`. It runs `systemctl stop` with one argument of this shape:

```text
osapi-[a-zA-Z0-9_.-]{1,239}@[a-zA-Z0-9_.:-]{1,239}.service
```

The class of the instance also takes `:`. systemd names the instance of an
`Accept=yes` TCP socket after its connection, such as
`osapi-app@3-192.0.2.1:8080-192.0.2.2:5555.service`. The class of `action`,
`[a-zA-Z0-9_@.-]`, has no `:`, so the root broker refuses that stop under
`action`. `stop-instance` takes only a `.service` unit. The name of its template
has no `@`, and the instance is not empty.

A unit with no link that does not run has nothing to disable or stop, so no
disable runs. Thus `delete` removes a unit that systemd cannot load, such as a
unit file with no line breaks (osapi-io/osapi#1995). `systemctl disable` fails
on such a unit, and `systemctl enable` fails on it too, so it was never enabled.
When a disable or a stop fails, a unit with a link or a unit that runs keeps its
file. The delete gives the error. A directory or a link that the agent cannot
read counts as a link. A read of the state that fails counts as a unit that
runs.

On an agent with no file state, `service` reads the services and refuses each
write, as in a container. On an agent with no object store, it refuses a deploy
of an object. A deploy of `content` operates (osapi-io/osapi#1802).

gohai reads the service units, the socket units and the timer units, with
`systemctl --type=service,socket,timer`. Each entry of `list` and `get` has a
`kind`, `service`, `socket` or `timer`, and a name with no suffix. Thus
`osapi-app.service` and `osapi-app.socket` are two entries with the name `app`.
`get` of `app.socket` gives the socket.

The key `behavior` of the metadata of a unit's record is the behavior that
deployed the unit. It is `service`, or a behavior that deploys units through
`service`, such as `schedule`. A record with no key is `service`. `Record.Owner`
is a different field: the user that owns the file. Another behavior gets a
provider of `service` for its own name and metadata from `service.For`, as
`managedfile.Through` does for the steps. A write or an action of `service`
refuses a unit of a different behavior with `ErrNotManaged`, a 409. Each entry
of `list` and `get` has the field `behavior`. `managed` is true only for a unit
of `service`. Thus `service get` of a unit of a schedule shows
`behavior: schedule` and `managed: false`.

The state of a timer is `waiting` between its times, and the state of a oneshot
service that ended is `dead`. `list` has each timer of the host, such as
`fstrim.timer`, as it has each service. The `kind` of the API and of the UI
takes `timer`. `split` in `reader.go` takes the suffix `.timer`, and `unitPaths`
and `unitArg` of `service` take `osapi-*.timer`.

An action reports `changed: true` only when systemd says that the service moved.
An `enable` of a unit with no `[Install]` section, which systemd calls static,
runs and changes nothing.

`systemctl start` returns when systemd starts the process of a `Type=simple`
service, also when the process stops at once. Thus a `start` or a `restart` of a
service watches the service for `behaviors.service.settle`, which is
`--service-settle` on `agent start` and 2s by default. It reads the state of the
unit each 250 ms. When systemd shows the service as `failed`, or as
`auto-restart` after its process stopped, the action fails. The error has the
state and the newest lines of the journal of the unit, from
`journalctl --unit=<unit> --output=cat -n <lines>`.
`behaviors.service.journal_lines` sets the number of lines, 10 by default. The
agent reads the journal as a member of `systemd-journal`. A socket and a timer
have no process of their own, so the action does not watch them. A service whose
process stopped with success, such as a `oneshot` service, is `dead`, and
passes. A failure after the settle time does not fail the action. `0s` turns off
the watch. `install` starts and restarts the components of osapi through
`service`, so a component that stops at once fails the install too.

The behavior does not have the main process of a service, because gohai does not
read it on Linux. The unit files come from `systemctl list-unit-files`, so a
service that is stopped and disabled is in the list, with the state `dead`
(osapi-io/gohai#321). The description of such a unit comes from `systemctl show`
(osapi-io/gohai#840, osapi-io/osapi#1994). When that read fails, gohai returns
the error with the list, and the reader returns both.

## Files

File deploy is the `file` behavior (osapi-io/osapi#1109). Deploy is `update`
(`PUT`), undeploy is `delete` (`DELETE`), and `status` is a read, all at
`/api/node/{hostname}/file`, with the path in the body or the query. Deploy and
undeploy are writes, not actions, so that their permission is `file:write`. A
deploy writes each path as root. Thus `file:write` goes to `automation`, not to
`operator` (osapi-io/osapi#999).

`file` and `directory` write only the paths of their write allowlist
([ADR 0066](../../adr/0066-each-root-call-and-step-is-confined.md)). The
allowlist is the setting `behaviors.file.writes` or
`behaviors.directory.writes`. Its default is the default of the flag
`--file-writes` or `--directory-writes`
([ADR 0048](../../adr/0048-defaults-in-flags.md)):

```text
/etc/** /opt/** /srv/** /usr/local/etc/** /usr/local/share/** /var/lib/** /var/www/**
```

A pattern that ends in `/**` is a directory and each path below it. The steps of
the two behaviors declare the default as their `Writes`. Thus the guard of each
step, the sandbox of its unit and its AppArmor profile hold it. The generator
writes the policy from it ([A broad unit](security-policy.md#a-broad-unit)). The
controller and the agent refuse a request with a path outside the list of the
config, with the rule `file_writes` or `directory_writes`. A config can make the
list shorter, but the steps hold the default. Each rule is a `RequestValidator`:
it holds only a request, and a call in the same process passes. The install
writes the paths of osapi, such as `/etc/osapi` and `/run/osapi`, through the
same behaviors in its own process. A path of the allowlist can still be a path
of osapi, and `not_osapi_path` refuses it.

On each Linux host, a deploy streams the object through `get` of the `object`
behavior, with `stream`, through `ObjectGet` of nats-client. `ObjectGet` pulls
the chunks of the object and checks the digest at the end, and its span is
`objectstore.get`. A deploy can give the `content` of the file in the input in
place of an object. Then it reads no object, and its record has no object
([A host with no cluster](behaviors.md#a-host-with-no-cluster)). It renders a
template of at most 1 MiB with the facts of the agent, `.Vars` and `.Hostname`,
and writes the file through `managedfile`. Thus `managedfile` runs on each Linux
host, not only on the Debian family. Its record keeps the object and the content
type, and the stale list of the controller reads the object from that record.

The content goes to a `Spool` of `managedfile`. The spool keeps 48 KiB or less
in memory, for the `write` step. A larger file goes to a staged file and the
`copy` step
([ADR 0067](../../adr/0067-a-large-file-goes-through-a-staged-copy.md),
[Steps that write a file](privileges.md#steps-that-write-a-file)). The settings
of the staged copy are under `behaviors.managedfile`: `staging`, `max_size`,
`free_disk`, `max_staged` and `stale_after`. Each is the default of an agent
flag. The broker reads no config. Thus the agent gives `free_disk` to the `copy`
step in its input. `staging` is a clean directory in `/var/lib/osapi/agent`,
which the unit of the agent lets it write, so an admin can mount a larger disk
there. The install writes `staging` into the unit of the broker, and the broker
names it to the `copy` step ([The root broker](root-broker.md)). The unit of the
`copy` step runs for at most `agent.broker.runtime`. A stage and a copy each
keep `free_disk` free on their disk. The agent removes its staged file when the
write ends. When it starts and before a stage, it removes each staged file that
is older than `stale_after`. It removes only a regular file whose name is 32 hex
characters, because the directory can hold other files.

The record has the machine ID of the host in its key. For each stale deploy,
`file stale list` shows the hostname that the agent registry has for that
machine ID. It shows the machine ID when no agent in the registry has it
(osapi-io/osapi#2173).

- An `update` that writes the same file again reports `changed: false`.
- An undeploy removes the file through `managedfile`, which keeps the record and
  marks it undeployed.
- `status` compares the file with the record: the checksum, and the mode, the
  owner and the group that osapi gave the file (osapi-io/osapi#1822). A change
  of one of them is drift. A record with no mode or owner compares only the
  checksum. It reports `in-sync`, `drifted`, `missing` or `unmanaged`. `missing`
  is a path with no file: a deployed file that is gone, or a path with no record
  and nothing at it. `unmanaged` is a file that is there, which osapi did not
  deploy or undeployed (osapi-io/osapi#1963). It refuses a directory with a 400
  (osapi-io/osapi#1174). It reads the state through the `status` read of
  `managedfile`.
- A deploy with no content type uses the content type of the object.
- A deploy with no mode keeps the mode of a file that is there, and gives a new
  file 0644.
- The owner and the group are names, not numeric IDs.

The rules of the input refuse these values at the controller, with a 400 on the
field, and the agent checks them again:

- `clean_path` refuses a path that is not absolute and clean, such as
  `/etc/../example.conf`.
- `not_osapi_path` refuses a path of osapi in `update` and `delete`, and each
  path below one. The paths of osapi are the binary, a config, the state, the
  AppArmor profile of the agent and a unit of osapi. The list is in
  `internal/validation`, and a test of `install` holds it to the paths that the
  install makes.
- `plain_mode` refuses a mode with a setuid, a setgid or a sticky bit, such as
  `4755`.

`file` declines a host where `managedfile` has no provider, such as an agent
with no file state. Its methods report `skipped` there. On an agent with no
object store, a deploy of an object is refused, and a deploy of `content`
operates (osapi-io/osapi#1802). Such an agent has a config that names no bucket.
The agent does not ask NATS for its buckets at its start. Thus an operation that
runs while NATS is away fails with the error of NATS, and the next one runs.

The upload, list, get and delete of objects stay with the file endpoints of the
controller ([endpoints](endpoints.md)).

## Directories

The `directory` behavior makes a directory with its owner, its group and its
mode, reads one, and removes one, at `/api/node/{hostname}/directory`
(osapi-io/osapi#1946). `osapi install` uses it for the state directories of the
components. Each method is a step of root, through the root broker:

- `update` makes the directory and the parents that are not there, or keeps the
  directory that is there. Then it sets the owner, the group and the mode. The
  mode can have the setgid bit, such as `2770`. Then each new file in the
  directory gets the group of the directory. The step refuses a setuid bit and a
  sticky bit. A directory that has the mode and the owner already reports
  `changed: false`.
- `get` reads whether the directory is there, its mode in octal, and its owner
  and its group by name. It shows an account that the host does not have by its
  ID.
- `delete` removes an empty directory. With `recursive`, it removes each entry
  first, by its own path. Thus it removes a link in the tree, not the file that
  the link names.
- A path that is there and is not a directory is refused. The guard of the step
  refuses a link at each component of the path.

The rules of the path refuse these directories at the controller, with a 400 on
the field. The step of root keeps its check of each path.

| Rule              | Method             | Refuses                                                                                                     |
| ----------------- | ------------------ | ----------------------------------------------------------------------------------------------------------- |
| `clean_path`      | each               | a path that is not absolute and clean                                                                       |
| `not_osapi_path`  | `update`, `delete` | a path of osapi, with the list of `file`, and each path below one                                           |
| `not_system_dir`  | `update`, `delete` | each directory of `System`, such as `/etc` or `/run`, and each directory above a path of osapi, such as `/` |
| `not_system_tree` | `delete`           | each directory of `SystemTrees`, such as `/usr` or `/etc/netplan`, and each directory below one             |

A mode on `/run` or on `/usr/local/bin` stops each service that reads its files,
osapi too. A directory below one of them, such as `/etc/app` or
`/usr/local/share/app`, is valid. `System` also has the real directories of a
merged `/usr`, such as `/usr/bin`, which `/bin` links to. `SystemTrees` also has
`/etc/systemd`, `/etc/netplan` and `/etc/NetworkManager`, the configs of systemd
and of the network. Thus the step refuses them too.

`osapi install` and `osapi uninstall` use `behavior.Call` for the directories of
osapi. `Call` passes `not_osapi_path`
([A check of a request is a rule of its field](behaviors.md#a-check-of-a-request-is-a-rule-of-its-field)).
They change no directory of the system, so the other rules hold for their calls
too.

`update` and `delete` are admin only, because a directory at each path is root.

## Schedules

`schedule` runs a command at the times of a calendar, with a systemd timer
(osapi-io/osapi#2004, [ADR 0012](../../adr/0012-systemd-timers.md)). It operates
on each Linux family, because each family has systemd.

A schedule `backup` is two units, which `create` deploys through the `service`
behavior:

```ini
# /etc/systemd/system/osapi-backup.service
[Unit]
Description=osapi schedule backup

[Service]
Type=oneshot
User=root
ExecStart=/usr/local/bin/backup

# /etc/systemd/system/osapi-backup.timer
[Unit]
Description=osapi schedule backup

[Timer]
OnCalendar=*-*-* 02:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

- `schedule` is a calendar in the format of systemd `OnCalendar`, such as
  `*-*-* 02:00:00`, `Mon..Fri 08:00` or `daily`. The validator `calendar` checks
  it. It refuses a line break, a character that a calendar does not have, and a
  first character `-`. Then the agent runs
  `systemd-analyze calendar -- <calendar>` before it writes a unit, and refuses
  a calendar that systemd refuses. `schedule` declares
  `Runs("systemd-analyze")`, so the security policies permit it.
- The object is one command line, the `ExecStart=` of the service unit. The
  first word is an absolute path. Thus a prefix of systemd, such as `-` or `+`,
  is refused. systemd does not run the command through a shell. A command that
  needs a shell starts with `/bin/sh -c`. A script is a file that a person
  deploys with `file`, and the schedule runs it. The rule `schedule_command` on
  the object of `create` and `update` reads the object in the controller. It
  refuses an object that is not there, and checks a raw object with
  `CheckCommand`, as the host does. It refuses a raw object over 1 MiB, the
  longest line that systemd reads, and does not read it. A template renders with
  the facts of the host, so the host checks it.
- `ExecStart=` has its own syntax. `schedule` writes each `%` as `%%` and each
  `$` as `$$`. Thus systemd runs the characters of the command, not a specifier
  or a variable. It refuses a word that is only `;`, which starts a second
  command, and a `\`. Quotes group words, as in a shell. A quote with no end is
  refused, because systemd does not load such a unit, and the timer then starts
  nothing. The escape gives the same unit for the same command, so a second
  `create` reports `changed: false`.
- `user` is the `User=` of the service unit, `root` when none is given.
- An object of the content type `template` is rendered with the facts of the
  agent and `--vars key=value`. A var with a line break is refused, because it
  can add a line to the unit.
- `Persistent=true` runs a missed time when the host starts again.
- `limits` are the limits of the command
  ([The limits of a workload](#the-limits-of-a-workload)). `schedule` writes
  their directives at the end of the `[Service]` section of the service unit,
  such as `MemoryMax=512M` and `CPUQuota=150%`, not in the timer. The record of
  each unit keeps them as JSON in the key `limits` of its metadata, and the
  result, `list` and `get` show them. An `update` with `limits` replaces all of
  the limits of the schedule. An `update` with no `limits` keeps them.

`create` writes the service unit, then the timer unit, and `service` reloads
systemd after each unit that changed. Then `create` enables and starts the
timer. A `create` that stops after the first write continues at the next
`create`, because the first unit has the content and does not change. `update`
writes the units again, reloads systemd, and restarts the timer when a unit
changed, so the timer uses the new calendar. `delete` stops and disables the
timer and removes its unit. Then it stops the service, which can run a job now,
removes its unit, and reloads systemd. A unit file that has the content does not
change, so a second `create` reports `changed: false`.

The two units are units of the `service` behavior, with the kind `timer` for the
timer ([Services](#services)). Their records have `behavior: schedule` in their
metadata, with the object, the calendar and the user. The writes and the actions
of `service` refuse them, and the writes of `schedule` refuse a unit that
`service` deployed, with `ErrNotManaged`, a 409. This is a check in the agent,
not a boundary. The broker permits a step on the paths `osapi-*.service` and
`osapi-*.timer`, not on a behavior. Thus an agent that a person takes over, with
`schedule` enabled, can write each `osapi-` unit. The writes are `AdminOnly()`
for this reason.

`schedule` calls the provider of `service`. Thus it names the steps and the
calls of `service` that it uses, with `UsesSteps` and `UsesCalls`
([Enabled behaviors](privileges.md#enabled-behaviors)). These are the `write`
and `remove` steps of the units, `daemon-reload`, `disable --now` and the
actions. It has no steps of its own. The broker accepts a request only from a
behavior of the enabled list. Thus an admin enables `schedule`, and an enabled
`service` does not give it.

`list` and `get` read the records of `managedfile` that have
`behavior: schedule`: the name, the object, the calendar and the user. Thus they
show only the schedules that osapi deployed. The state of the timer, such as its
next time, is a read of `service`.

`schedule` declines an agent in a container, and an agent with no object store
or no file state. Its methods report `skipped` there (osapi-io/osapi#1802). The
writes are `AdminOnly()`, so only `admin` has `schedule:write`
([permissions](permissions.md#the-built-in-roles)), because a schedule runs a
command as each user that it names, root too.

## Certificate authorities

`certificate` manages the CA trust store (osapi-io/osapi#1108). The
`ca_certificates` collector of gohai reads the trust store in the directories of
the family. Each CA has its subject, its SHA-256 fingerprint and its expiry.

`create` and `update` deploy an uploaded object as `osapi-<name>.crt` through
the `object` and `managedfile` behaviors, and rebuild the trust store. This
includes SUSE, which has its own provider: it writes to `/etc/pki/trust/anchors`
and runs `update-ca-certificates` (osapi-io/osapi#1122). osapi does not support
Alpine. There the writes also report `skipped`. The hand-written domain wrote
only on the Debian family, and listed only the names of the files.

The routes do not have the `/ca` segment of the hand-written domain:
`/api/node/{hostname}/certificate` and
`/api/node/{hostname}/certificate/{name}`. A `get` takes a name that one path
segment can hold. The router does not decode `%2F`. Thus a name with a slash,
such as the Debian system CA `mozilla/ISRG_Root_X1`, is in `list` only. The rule
`ca_name` refuses a slash and a `%`.

## Network

The networking area has dns, interface, route and connectivity. Each is directly
under `node`, and route is under interface. Until osapi-io/osapi#1258 they were
under a `network` group, such as `/network/dns`. The rule `interface_name` is in
the shared registry, because dns, interface and route each use it.

The files of an interface are `osapi-<name>.yaml`, `osapi-dns-<name>.yaml` and
`osapi-<name>-routes.yaml`. Thus `interface_name` refuses a name that starts
with `dns-` or ends with `-routes`. Such a name would make the file of one
behavior the file of a different behavior. The interface file of `eth0-routes`
would be the routes file of `eth0` (osapi#1804). No hand-written code reads or
writes netplan. [The network config of a host](network-config.md) is the design
of the writes of dns, interface and route on each family.

**dns** (osapi-io/osapi#988). gohai reads it on each platform. It writes through
`netconfig`, an internal behavior
([The network config of a host](network-config.md)). On the other families, its
NetworkManager provider writes a keyfile of osapi
([The NetworkManager provider](network-config.md#the-networkmanager-provider),
osapi-io/osapi#2234). On the Debian family, its netplan provider writes a file
under `/etc/netplan`, validates it with `netplan generate`, and applies it
(osapi-io/osapi#987, osapi-io/osapi#2229). When `netplan generate` refuses the
file, the file gets back its old content, or the provider removes a new file. An
`update` takes servers or search domains, or both. The rule `required_without`
refuses an update with neither at the API (osapi-io/osapi#2273).

A DNS write goes under the netplan ID of the definition that matches the
interface. An example is the `all` of cloud-init for `en*`. netplan ignores a
second definition of the same interface. Thus on the Ubuntu image of the lab, a
file under the name of the interface changed nothing. `netplan status` lists
only the interfaces that netplan manages. Thus gohai, not netplan, tells if a
host has an interface. On the lab, a dummy interface that netplan did not manage
was not in the list of `netplan status`.

**interface** (osapi-io/osapi#989). Its Go package is `iface`, because
`interface` is a Go keyword. gohai reads each interface on each platform. A
write on the Debian family goes only under the own definition of the interface.
The behavior refuses an interface that a match defines, such as the `all` of
cloud-init. A static address under `all` changes each interface that the match
takes, now and later.

`create` and `update` take `--type`: `ethernet`, the default, or `dummy`. An
`ethernet` is an interface that the host has, and its config goes in the netplan
section that `netplan status` gives for it. `netplan status` does not list an
interface that netplan does not manage, and an older netplan has no `status`.
For such an interface, the section comes from the kind that gohai reads from
sysfs:

- a bridge goes in `bridges`
- a bond goes in `bonds`
- a Wi-Fi card goes in `wifis`
- a VLAN goes in `vlans`
- a VXLAN or a WireGuard link goes in `tunnels`

An interface of a different kind goes in `ethernets`. Thus netplan does not make
a second definition of a bridge, a bond or a Wi-Fi card under `ethernets`
(osapi-io/osapi#1647). An interface that the host does not have is "not found".

A static address or a MAC address in `create` or `update` is for one host. The
rule `one_host` refuses it for a target of more than one host, with a 400 that
gives the number of hosts. `_any` is one host, and DHCP is valid for many hosts
([A check of a request is a rule of its field](behaviors.md#a-check-of-a-request-is-a-rule-of-its-field)).

A `dummy` goes under `dummy-devices` in the file of osapi, such as
`/etc/netplan/osapi-osapi0.yaml`, and `netplan apply` makes the link. Thus a
`dummy` does not have to be on the host. A `create` of a dummy that osapi
configures gives `changed: false`. `netplan status` gives the type
`dummy-device` for a dummy, and the netplan provider puts it in `dummy-devices`.
Thus dns and route write on a dummy under the same section. If they wrote it
under `ethernets`, `netplan generate` would refuse the file with "changes device
type".

`delete` of a dummy removes the file, runs `netplan apply`, and then removes the
link with `ip link delete`. On the lab, with netplan 1.1.2, `netplan apply` left
the link after its file went. netplan 0.107 added `dummy-devices`, and Debian 12
has netplan 0.106. On an older netplan, `netplan generate` refuses the key. The
netplan provider puts the output of `netplan generate` in its error. The
interface behavior adds that the netplan of the host does not have
`dummy-devices`. Each VM of the lab has netplan 1.1.2.

The write examples run on `osapi0`, a dummy, and set no gateway. A default route
through `osapi0` would take the traffic of the host. The suite makes `osapi0`
again after each interface example, because that example deletes it.

The integration suite prepares its own target through osapi, the same on the CI
runner and on a lab VM. With `OSAPI_INTEGRATION_WRITE_BEHAVIORS=1`, `TestMain`
does these steps after the agent is up and before the tests:

- `osapi client node sysctl update` sets `net.ipv4.ping_group_range` to
  `0 2147483647`, for the ping examples.
- `osapi client node package create --name chrony`, for the ntp examples.
- `osapi client node interface create --name osapi0 --type dummy --addresses 198.51.100.5/24,2001:db8::5/64`,
  for the dns, interface and route examples.

Each step changes nothing when the target has it. Then the suite waits for a
heartbeat of the agent after the steps. The agent finds its missing programs
again on each heartbeat (osapi-io/osapi#1290), so `TestPrograms` sees chrony. At
the end, the suite puts back what it changed: the old value of the parameter,
and no `osapi0`. It does not remove chrony.

The CI job has only the steps of the toolchain and `just int-run`, which runs a
run of `test/integration/runs.txt` ([The runs](integration-tests.md#the-runs)).
The job wait of the suite is 2m (osapi-io/osapi#1272). It is longer than the
copy of the large `/etc/skel` of the runner for a new home.

**route** (osapi-io/osapi#990, osapi-io/osapi#998) is under the interface, with
`behavior.Of`. Its command is `osapi client node interface route`, at
`/api/node/{hostname}/interface/{name}/route`. gohai reads the routes of an
interface on each platform. A write on the Debian family goes only under the own
definition of the interface, as for interfaces. It refuses a default route,
because the interface behavior sets the gateway. The rule `not_default_route` on
the destination of `create` and `update` refuses it at the API, and the provider
checks it again (osapi-io/osapi#2273).

Each call is one route, as `ip route add` and `ip route del` are. It has a flag
for each value:

- `--destination`, in CIDR notation
- `--via`, of the same family
- an optional `--metric`

Each flag has its own `validate` rule. The provider checks the family of the
gateway against the destination. Before it writes, it also refuses a gateway
that the interface cannot reach, as an invalid input. Both networkd and
NetworkManager write such a config and add no route. The error names the
gateway, the interface and its networks. These are the networks of the addresses
of the interface and of its routes with no gateway. They also include the
addresses that osapi gave the interface, because an interface with no link does
not have them yet. An IPv6 link-local gateway is on the link of each interface,
as in networkd. The controller cannot check this, because the facts of the agent
have an address with no prefix.

The first version took a route as a string, as `ip route` writes it. A call took
a list of them that replaced all the routes of the interface. That needed a rule
of its own to parse the string. The destination is in the body of an `update` or
a `delete`, not in the path. The router cannot match an encoded slash in a path
segment, so `10.0.0.0%2F8` has no route. The routes of the whole host are in the
facts of the agent, and the behavior has no list of them.

**connectivity** has the `ping` action (osapi-io/osapi#1110):
`osapi client node connectivity ping --address <ip>`, at
`POST /api/node/{hostname}/connectivity/ping`. A behavior named `ping` with an
action `ping` gives the command `ping ping`. Thus the behavior has the name of
what it reports. One provider serves each Linux host. It sends three ICMP echo
requests itself, on the ICMP datagram socket that `h.ListenICMP` opens, with no
root and no `ping` program. The group of the agent must be in
`net.ipv4.ping_group_range`, which `osapi install` widens to hold it with a
`sysctl` step ([Install osapi on a host](install.md)). Each request waits for
its reply for two seconds. The fake host gives a socket where a loopback address
answers at once and each other address answers none, and its clock does not
move. Thus the examples show round trips of 0.00ms. A host that does not answer
is 100% loss, not an error. [Capabilities](privileges.md#capabilities) tells why
the ping does not use the broker.

## Users, groups and SSH keys

`group` moved alone (osapi-io/osapi#992). It reads the groups through gohai on
each Linux family from `/etc/group`. Thus Fedora answers `list` and `get`. It
changes groups on each Linux family. Its permissions are `group:read` and
`group:write`, the name of the behavior, not `user:read` and `user:write`. A
custom role that named `user:write` for groups must name `group:write`.

The rule `not_root_group` refuses a
[group that gives root](privileges.md#groups-that-give-root), such as `sudo`, at
the controller. It is on the name of group `create`, `update` and `delete`, and
on the groups of user `create` and `update`. The steps keep their checks. Only
the steps refuse a user or a group with the ID 0, or with the ID of such a
group. Only the host knows which name has an ID.

`user` moved after the group (osapi-io/osapi#992). Its `create` hashes the
password on the controller, so the job has only the hash
([a step on the controller](behaviors.md#a-step-on-the-controller)). The
behavior reads through the users collector of gohai on each platform, and
changes users on each Linux family. Its writes are `AdminOnly()`, because an
account gets to root.

`useradd` differs by family. Its default shell is `/bin/sh` on the Debian family
and `/bin/bash` on Fedora and SUSE. Fedora and SUSE also make a mail spool. The
examples of `create` show each family.

`password` is under `user`, with `behavior.Of` (osapi-io/osapi#1258):
`osapi client node user password update`, at
`PUT /api/node/{hostname}/user/{name}/password`. It requires `user`, to find the
user, and sets the password with `chpasswd -e`, from the hash that its
controller step makes. Its permission is `user:write`, the parent's, and it is
`AdminOnly()`, as each write of `user` is. It was the action `user passwd`, at
`POST /user/{name}/passwd`, with the permission `user:execute`, which went with
it.

An `update` must change nothing when it runs a second time with the same input.
A password cannot do that. Each call gets a new salt, so the hash is new. The
host cannot compare a password with its hash. Thus `behavior validate` permits
`.Always()` on an `update`, as on an action, and the tests run it once.

`sshkey` is under `user`, with `behavior.Of` (osapi-io/osapi#993):
`osapi client node user sshkey`. It reads through the ssh collector of gohai,
and writes `~/.ssh/authorized_keys` on each Linux family. Its writes are
`AdminOnly()` too. The two behaviors declare `user:read` and `user:write`, which
are not built-in permissions now.

## Containers

Containers are two behaviors (osapi-io/osapi#994): `docker`, at
`/api/node/{hostname}/docker`, and `image`, at `/api/node/{hostname}/image`.
Until osapi-io/osapi#1258 they were under the `container` group, at
`/container/docker` and `/container/image`. Their reads go through the docker
collector of gohai, which is an exception to the rule of gohai for the state of
a daemon ([collectors](../gohai/collectors.md#what-gohai-reads)). Their writes
run the docker CLI as root through the broker, not the Docker Engine API,
because a provider runs each command through `h.Exec`.

- `create` sends the environment on the standard input of docker, with
  `--env-file /dev/stdin`. Thus no value is in the arguments, which each user of
  the host can read.
- A container or an image that the host has is not made or pulled again, and
  reports `changed: false`. A pull compares the image ID before and after it.
- `exec` is an action with `.Always()`. It needs the opt-in of command exec
  ([Docker exec](#docker-exec)). `RunPrivilegedCmdFull` in the `exec` step gives
  `exec` the standard output, the standard error and the exit code. An exit code
  that is not 0 is a result, not a failure.
- `create` takes `limits`
  ([The limits of a workload](#the-limits-of-a-workload)). `docker` gives them
  to `docker create` as `--memory`, `--memory-reservation`, `--cpus`,
  `--cpu-shares`, `--pids-limit` and `--blkio-weight`. The step `create` takes
  the value of each flag as an argument of its own, with a pattern. An argument
  of a step never starts with `-`. The result shows the limits that it set.
  `list` and `get` show `limits` from the `HostConfig` of `docker inspect`, and
  `oom_killed` from its `State`, through gohai.
- `exec` has `.PermitAs(types.VerbExec)`, so its permission is `docker:exec`,
  which only the admin role gets. `start` and `stop` keep `docker:execute`, and
  the `pull` of image has `image:execute`. The operator role gets both
  (osapi-io/osapi#1136, osapi-io/osapi#1115).

The write examples run on the container `osapitest`, from `alpine:3.20`.

## Logs

The log domain became two behaviors (osapi-io/osapi#1105): `log`, at
`/api/node/{hostname}/log`, and `source`, under the collection of the log with
`behavior.Under`, at `/api/node/{hostname}/log/source`. Until
osapi-io/osapi#1258 the entries were the behavior `entry`, under a `log` group,
at `/log/entry`. A query of the journal and a query of one unit are one `list`
with a `unit` filter. journald gives the journal. Thus both behaviors read with
`journalctl`, and say so with `.NotAFact`. They run on each Linux host, and skip
in a container. The hand-written domain ran on the Debian family only.

Each filter goes to `journalctl` in one argument with its option, such as
`--unit=nginx.service`. The generated probe found that a value that starts with
`-` got to `journalctl` as an option. The permission is `log:read`, for the
entries and the sources. It was `entry:read` and `source:read` until
osapi-io/osapi#1258 (osapi-io/osapi#1115).

## NTP

`ntp` reads with `chronyc tracking` and `chronyc -c sources`, with `.NotAFact`
(osapi-io/osapi#1104). The sync status is the live state of chrony, not a fact
of the host, so it does not go through gohai. The `-c` goes before `sources`.
`chronyc sources -c` prints the table, not CSV, and the parse then finds no
server.

The writes go through `managedfile`, so the file-state bucket records the file.
The file and the command that applies it depend on the family:

| Family             | File                                      | Applies it with                                                    |
| ------------------ | ----------------------------------------- | ------------------------------------------------------------------ |
| Debian             | `/etc/chrony/sources.d/osapi-ntp.sources` | `chronyc reload sources`                                           |
| SUSE, Fedora, RHEL | `/etc/chrony.d/osapi-ntp.conf`            | `systemctl reset-failed chronyd`, then `systemctl restart chronyd` |

Only the stock config of the Debian family has a `sourcedir` line, and
`chronyc reload sources` reads only such a directory. The stock config of
openSUSE has `confdir /etc/chrony.d`, but chrony reads a `confdir` only when it
starts. Thus a change on SUSE and the RHEL family restarts chronyd. Before the
restart, `systemctl reset-failed chronyd` clears the start limit of chronyd, 5
starts in 10 seconds by default. Without it, a few changes in a row reach the
limit, and chronyd stays stopped. A failure of the reload, the reset or the
restart is a warning: the file is written, and chrony reads it at its next
start.

The stock `/etc/chrony.conf` of Fedora and RHEL reads no directory. Thus, on
SUSE and the RHEL family, a `create` or an `update` first finds the config that
chrony uses. It is `/etc/chrony.conf`, or `/usr/etc/chrony.conf` when the first
is not there. If that config does not have a `confdir` line for `/etc/chrony.d`:

- In `/etc/chrony.conf`, the privileged step `confdir` adds the line
  `confdir /etc/chrony.d` one time. The step writes a new config and replaces
  the old one with `atomicfile.Replace`. `atomicfile.Replace` keeps the owner,
  the mode and the SELinux label of the old config.
- In `/usr/etc/chrony.conf`, the write fails. osapi does not change a file under
  `/usr`, because a package update replaces it. The stock config of openSUSE has
  the line, so this occurs only when a person changed it.

The step also makes `/etc/chrony.d` when the host does not have it, as on a
stock Fedora host. The write of the drop-in cannot make it. The unit of that
write opens only `/etc/chrony.d` with `ReadWritePaths=-`, and systemd skips a
directory that is not there. The step writes `/etc/chrony.conf`, so its unit
opens `/etc`. The agent runs the step when the line or the directory is not
there.

A host with neither file fails as not installed. `delete` removes only the
drop-in file and leaves the `confdir` line. The config has no record in the
file-state bucket, so osapi does not own it. `get` does not read the config.

The rule `ntp_server` checks each server: a hostname or an IP address. The
hand-written domain checked only that the list was not empty, so a server with a
line break could add a directive to the file. In a container, which uses the
clock of its host, each method reports `skipped`.

## Processes

`process` moved after the `execute` verb (osapi-io/osapi#1112,
osapi-io/osapi#999). `list` and `get` read through the process collector of
gohai, from `/proc`. `get` reads one process, not the list. `signal` is an
action, so it needs `process:execute`. The `operator` role has it, and the
`automation` role does not. It sends the signal in a privileged step that the
broker runs as root. It keeps the six signals of the hand-written domain. The
rule of the input refuses a PID below 1 or above 4194304, the largest `pid_max`
of Linux. Thus the spec, the CLI and the agent refuse a larger PID as invalid,
and a read does not look for it. The provider also refuses a PID above
2147483647, the largest `pid_t`, with `ErrInvalid`. The provider converts the
PID to an `int32`, and a larger value wraps to a different process: 4294967297
was PID 1 (osapi-io/osapi#1806). The signal step refuses a PID below 2 or above
the largest `pid_t`. A PID that the host does not have is not found, because
`signal` reads the process first. Each row of a list is one process of one host.

No method of `process` starts a process for the signal to stop. Thus the example
of `signal` has `NotLive`, and the lab tests it by hand
([tests](behaviors.md#tests-a-behavior-gets-from-its-definition)).

## Power

`reboot` and `shutdown` are actions (osapi-io/osapi#1111), so their permission
is `power:execute`, and the `operator` role has it. On each Linux family each
one runs `shutdown -r -- +N` or `shutdown -h -- +N` as root, in the privileged
step `shutdown`. The `--` stops a message that starts with `-` from becoming an
option. A container reports `skipped`. Each method has `.Disrupts`, so the
integration test does not run it on a live host.

## Command

`exec` and `shell` are actions of the `command` behavior, at the routes of the
hand-written domain (osapi-io/osapi#1113). `exec` is `AdminOnly()`, so its
permission is `command:execute`, for the admin role only. `shell` has
`.Shell()`, which gives the verb `shell`. Thus its permission is
`command:shell`, and only the admin role gets it. `AreaCommand` keeps the blocks
under Command in the UI.

**Off by default.** The agent refuses each command exec and command shell job
unless the enabled list of the broker names `command`.
[Docker exec](#docker-exec) has the same opt-in. The agent makes the check, so a
forged NATS message is refused too, not only an API call. When the list names
it, a command runs as root, and each operation is a root shell for a job sender.

Docker exec is the `exec` action of the `docker` behavior (osapi-io/osapi#994),
with the permission that [Containers](#containers) tells. It runs `docker exec`
through a privileged step that builds the arguments from its typed input, marked
`RootEquivalent()`.

A missing typed operation becomes its own behavior. It is validated and safe to
run twice, so it is a better answer than command exec.

### Command exec through the broker

A command that a caller names runs as root, in the privileged step `run` of the
`command` behavior. It runs only on a host where the admin enabled `command`.
The enabled list is the one opt-in. The config has no key for it.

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

`Exits` gives the exit code of a command on the fake host. `/bin/sh -c` reads a
command that starts with `-` as an option. Thus the command field of each method
has `startsnotwith=-`.

#### The step

| Field     | Check                                                 | The record has             |
| --------- | ----------------------------------------------------- | -------------------------- |
| `program` | `Arg`: a name or a path, with no space, not `-` first | the value                  |
| `args`    | `Data`, which checks each argument                    | the length and the SHA-256 |
| `cwd`     | `Arg`: an absolute path, or empty                     | the value                  |
| `timeout` | `Arg`: 0 to 300 seconds                               | the value                  |

`args` is data, as the command of docker exec is. An argument can be any text,
also a secret, and the API request of command exec has no standard input. Thus
these records have only the length and the SHA-256 of the arguments
([ADR 0021](../../adr/0021-command-arguments-hashed.md)):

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
entry, and make a root span
([Enabled behaviors](privileges.md#enabled-behaviors)). The host has no
connection to the audit log of the controller (osapi-io/osapi#1552), so the
journal entry is the record that the host keeps. The span has the behaviors that
the command adds or removes, and no secret. Each command starts the tracer
through a `Tracer` in its `Deps`, as `agent start` does with
`agentcmd.Deps.Tracer`. A tracer that does not start is a warning.

The spans are those of each step: `behavior.command.exec` or
`behavior.command.shell`, then `privileged.step`, `privileged.serve` and
`privileged.unit`
([The spans of the broker](root-broker.md#the-spans-of-the-broker)). No span has
an argument.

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

## What this page does not cover

How a behavior is defined, served and tested is in [behaviors](behaviors.md).
The roles and the permissions are in [permissions](permissions.md). The
operations that the controller answers itself are in [endpoints](endpoints.md).
