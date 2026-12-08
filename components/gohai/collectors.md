# How a collector gathers facts

A collector reads files and commands of a host, as Ohai reads them, and changes
the result into a typed struct. It reads only through the sources that the
caller gives it: a filesystem, a command runner, a clock and the platform
family. Thus a caller can give it a fake host, and the collector reads the fake
host as it reads a real one.

The collectors share one contract, which [the entry point](README.md) states.
They also share the content of this page:

- how to select the source
- what the collector can add to it
- the names of the fields that result

## The sources

`pkg/gohai/source` has the type `Sources`:

| Field      | Type                       | A zero value is                               |
| ---------- | -------------------------- | --------------------------------------------- |
| `FS`       | `avfs.VFS`                 | the filesystem of the host                    |
| `Exec`     | `source.Runner`            | the commands of the host                      |
| `Now`      | `func() time.Time`         | `time.Now`                                    |
| `Family`   | string, `pkg/gohai/family` | the family of `FS`, or of the host            |
| `Resolver` | `source.Resolver`          | `net.DefaultResolver`: `/etc/hosts`, then DNS |
| `HTTP`     | `http.RoundTripper`        | one transport that uses no proxy              |

A zero `Family` with a given `FS` is `family.FromFS` of that `FS`. It is not the
family of the real host. Thus a fake filesystem and the variant that reads it
agree. A filesystem with `/etc/os-release` gives the family that its ID names. A
filesystem with `/System/Library/CoreServices/SystemVersion.plist` and no
`/etc/os-release` gives `darwin`, because each macOS host has that file and no
`/etc/os-release`. A filesystem with neither gives an empty family. With no
`FS`, a zero `Family` is `family.Detect()` of the host. `gohai.New` finds the
family one time and gives it to each collector.

Each collector has `NewWith(src)`. `NewWith` selects the variant from the family
of `src`. `Wire` in `pkg/gohai/internal/wire` gives the variant the `FS`,
`Exec`, `Now`, `Resolver`, `HTTP` and `Family` of `src`. `Wire` does not set a
variant field with one of those names and a different type. `CheckSources` finds
that field, and the registry refuses the collector, so `gohai.New` returns an
error. The contract of these fields is internal to gohai. An extension gets its
sources as an argument of its function. Without this check, the collector reads
the real host under a fake host, and nothing tells the caller. A test in
`pkg/gohai` checks that each field of each built-in collector that has a source
type gets the source that the caller gave. `New()` is
`NewWith(source.Sources{})`, the real host. `gohai.New(gohai.WithSources(src))`
gives the same sources to each collector.

`New` and `NewWith` return `collector.Collector`, not a type of the package, as
`sha256.New` returns `hash.Hash`. The variant is unexported, and the family of
`src` selects it when the collector is made. A concrete type for each package
would only forward the methods of the variant. A read that the collector does
not give is a function of the package that takes the sources, such as
`process.Read(ctx, src, pid)`, which reads one process.

A variant always has each source, because `NewWith` sets a zero source to the
one of the real host. Thus a variant does not check a source for nil.

Each cloud collector except linode reads the metadata service of its provider,
such as `http://169.254.169.254`, through the `HTTP` of `src`. A fake host gives
a transport that answers the metadata URLs, so a test reads no network. The
tests of gohai use `pkg/gohai/sourcetest.HTTP`. A zero `HTTP` is one transport
that all the cloud collectors share. It uses no proxy, because the metadata
addresses are link-local. Some cloud collectors also read the host: azure reads
the waagent binary and the dhclient leases, linode reads the apt sources and
runs `ip -o -4 addr show`, openstack reads `/etc/passwd`, and scaleway reads
`/proc/cmdline`. They read through `FS` and `Exec`. linode has no metadata
service, so it reads only the host.

osapi gives the sources of `host.Host`. Thus a behavior of osapi calls a
collector, and the example of the behavior runs on the fake host.

## What gohai reads

gohai has facts about the host: what is installed, what the hardware is, and how
the host is configured. The resolver configuration, the accounts and their
authorized keys, the installed packages, and the certificate authorities that
the host trusts (\`ca_certificates\`) are facts. So are the services: each unit,
its description, and whether it starts at boot. "Enabled" is the state of the
unit file, not whether the unit runs now. The list has each installed unit, also
one that systemd has not loaded, such as a stopped and disabled unit. Such a
unit comes from `systemctl list-unit-files`, with the state `dead`, and its
`unit_file_state` says why it does not start: `disabled`, `static` or `masked`.
The list has the socket units and the timer units too. A socket, such as
`ssh.socket`, starts its service when a connection comes, and osapi manages the
socket of its broker. A timer, such as `fstrim.timer`, starts its service at the
times of its calendar, and the `schedule` behavior of osapi deploys timers. Thus
each item has a `kind`, `service`, `socket` or `timer`, and a service, its
socket and its timer have the same name. On macOS, the services are the launchd
daemons of the system domain, from `launchctl print system`. Each user can read
that domain, so the agent reads it without sudo. There, "enabled" is the
override that launchd keeps for the label. A daemon that launchd has not loaded,
and that has an override, is in the list with the state `dead`.

The live state of a service that osapi manages is not a fact. Examples are the
sync status of chrony, and the package updates that the repository index has.
That state stays in the osapi domain that manages the service, next to the
writes that change it. It still runs on each family, because the family selects
only writes. Ohai is the test when it is not clear: a read that Ohai has no
plugin for, and that a daemon or a remote index answers, is not gohai's.

Thus a read belongs in gohai when all of these are true:

- It is a fact about the host: how the host is configured, or what it has.
- A collector gets it with no argument from the caller.
- The host answers it from its files or its commands. A daemon that osapi
  manages, or a remote index, does not answer it.

A read stays in osapi when one of these is true:

- The caller gives it a query or a filter, or it is a stream. The log entries of
  `journalctl` are an example, and so is a file at a path that the caller
  selects.
- It reads osapi itself: the process of the agent, such as `/proc/self/status`,
  or a file that osapi wrote, such as the `stat` of a managed file.
- It is part of a write: the command that changes the host.

A check before a write, and a read after it, are reads. When gohai has the fact,
they read it through gohai, not with a second command. Thus each fact has one
parser. The timezone and the hostname are examples: `timedatectl set-timezone`
and `hostnamectl set-hostname` are writes in osapi, and the value that they
compare with comes from gohai.

A fact that gohai does not have yet goes in gohai first: the kind of a network
interface (ethernet, bridge, wifi, vlan or bond), or whether launchd has a
daemon loaded. osapi uses it after a release of gohai.

The `docker` collector is an exception to this rule. The Docker daemon answers
it, and Ohai has no plugin for it, but the owner of osapi decided that osapi
reads containers through gohai (osapi-io/osapi#994). The reason is that a
container on a host is a fact for each caller of gohai, as a package is, not
only state that osapi manages. One collector also gives one shape and one fake
host for the tests, and the docker and image behaviors of osapi read it. The
collector runs `docker version`, `docker ps -a --no-trunc`, one `docker inspect`
for all the containers, and `docker images`. It returns the names of the
environment variables of a container, never their values, because the values
often hold secrets (osapi-io/gohai#327). A host without the `docker` command has
no docker facts, with the status `absent`. A host where the daemon is stopped,
or where `docker version` fails for a different reason, has no docker facts,
with the status `failed`. When `docker version` works and `docker ps` or
`docker images` fails, the collector keeps the version and the other list, with
the status `partial`.

## What each collector is, from the binary

`catalog.Specs()` in the `internal/catalog` package of the CLI describes each
built-in collector, and `gohai collector` prints the same data. It is not in the
SDK. The commands have the shape of the DSL commands of osapi:

| Command                          | Shows                                                                |
| -------------------------------- | -------------------------------------------------------------------- |
| `gohai collector list`           | each collector, its category, its default and its dependencies       |
| `gohai collector get --name <c>` | its package, its constructor, the fields of its facts, and its reads |
| `gohai collector spec get`       | each part of a collector, what it does and when to use it            |
| `gohai collector validate`       | the problems of each collector against the rules, each with its fix  |

osapi mounts the same command as `osapi agent collector`, through
`cmd.NewCollectorCommand(path)` (gohai v1.13.0). `path` is the command path that
the examples and the hints name. Thus the two binaries print the same collectors
from the same code. A change to the output goes in gohai first.

The constructor is `<package>.NewWith(src)` for each collector. The fields come
from the field of `gohai.Facts` whose JSON name is the name of the collector.

The reads are not written by hand. `catalog.Specs()` runs each collector on an
empty host of debian, rhel and darwin, through `internal/readlog`, which logs
each file that the collector opens or looks at and each command that it runs.
Thus the list agrees with the code, and it cannot be stale. The empty host is
the limit: a collector reads under these paths when they have content, such as
each device under `/sys/class/net`, and the list does not show those reads. A
cloud collector also runs, with an `HTTP` that does not connect, and `readlog`
does not log HTTP. Thus the list has its reads of the host, and its `network`
entry names the metadata service.

**Build now** (osapi-io/gohai#817). Each collector also says what it reads that
only root can read, and what a run that is not root gives: the facts that it
lacks, and its status. The status is `ok` when the collector leaves those fields
empty, or `partial`, `failed` or `absent`. A collector returns
`collector.NeedsPrivilege(needs, without, status)` or `collector.NoPrivilege()`
from `Privilege()`. An extension gives `collector.Privileged(...)` or
`collector.Unprivileged()`. `gohai collector get` and `gohai extension get`
print it. osapi runs its agent as a user that is not root
([Least privilege](../osapi/least-privilege.md)). It reads this to tell an
operator which facts that agent cannot have, and does not guess.

`validate` checks four rules: a name of lowercase letters, digits and
underscores, with no two the same; a category of the roster; a field of
`gohai.Facts` for the facts; and dependencies that are other registered
collectors. With osapi-io/gohai#817, it also fails a collector that does not say
what it needs privilege for, and `gohai extension validate` fails such an
extension. A program that needs the list mounts the command, as osapi does.

## Choosing what to read

There are four positions, in order. A collector uses the first position that
covers what it needs.

1. **A file**, through `FS`: `/proc`, `/sys` and `/etc` on Linux.
2. **A command**, through `Exec`, such as `sysctl`, `ioreg`, `system_profiler`,
   `ps` and `df` on macOS, and `ip`, `lscpu` and `ethtool` on Linux. On macOS
   the users and the ssh collectors read the accounts and their homes from the
   directory service with `dscl`, because `/etc/passwd` has only the system
   accounts (gohai v1.12.1).
3. **A library**, only when it reads through the sources, or reads nothing from
   the host. Official provider SDKs, or plain `net/http`, are for the cloud
   collectors.
4. **Ohai's plugins, as a reference for the method. Never import them.** They
   tell which files and commands to read, and which special cases exist.

A library that reads the host itself cannot read a fake host. For this reason,
gohai stopped using gopsutil (osapi-io/gohai#292), then ghw, pcidb and
go-sysconf (osapi-io/gohai#295). These changes kept the value of each fact that
the library gave, for example `cached` with `SReclaimable` in it, and
`"unknown"` for a DMI string that cannot be read. The cost is that gohai keeps
these parsers, including one for `pci.ids`, and gets no bug fixes from a
library.

Every host collector now reads through its sources. A user lookup reads
`/etc/passwd`, the current user is `id -u`, and a program on the `PATH` is
`sh -c 'command -v <name>'`. The FQDN of the hostname collector comes from the
`Resolver`, as Ohai and Ansible get it from the system resolver: the canonical
name of the host, then a reverse lookup. Only the FQDN needs it. The hostname is
the output of `hostname`, with no lookup (osapi-io/gohai#316).

**A `Collect` method never uses `os.ReadFile`, `exec.Command` or `time.Now`.**
It uses `FS`, `Exec` and `Now`. A test gives the files and the command output
through `pkg/gohai/sourcetest`, and does not touch the host.
`sourcetest.Commands` holds the output of each command line, and its `Runner` is
the `source.Runner` that answers them. A caller tests its own use of gohai with
the same fake host, and nobody writes a runner by hand (osapi-io/gohai#314). The
gomock doubles of gohai's own tests are in `pkg/gohai/internal/mocks`. A new
collector breaks this rule most often. A reviewer must look for it first.

Two facts changed on purpose, to follow Ohai. On Linux, `machine_id` reads
`/etc/machine-id` first, then `/var/lib/dbus/machine-id`, then DMI
`product_uuid`. gopsutil read `product_uuid` first, so on a VM the ID is now the
machine ID, not the DMI UUID. The `opts` of a mount have each option of
`/proc/mounts`, as Ohai's `mount` reports them, not only the options of the
mount point. The other Linux facts are the same as v1.2.0 on an Ubuntu host
(osapi-io/gohai#300).

On Linux, `shard` seeds from the machine name and the machine ID of
`machine_id`, not from the DMI serial and UUID. Only root can read the DMI
serial and UUID, so a run as a different user got a different seed for the same
host (osapi-io/gohai#824). Each user can read `/etc/machine-id`, so a host gets
one seed. `shard` takes the ID only from `/etc/machine-id` or
`/var/lib/dbus/machine-id`, never from the DMI fallback of `machine_id`. A host
with neither file gets no seed, and `shard` has the status `failed`. Ohai also
gives no seed when it cannot read its inputs, and never seeds from fewer inputs
(osapi-io/gohai#827). Ohai's default inputs are the machine name, the serial and
the UUID, and it can take `machine_id` as an input. Thus the seed of a host
differs from Ohai's, as it already did, because gohai hashes with SHA-256 and
Ohai uses MD5 when FIPS is off. macOS keeps its inputs, which a user that is not
root can read.

## Compiling everywhere

Collector code compiles on each target platform, and no file has a `//go:build`
tag. Thus `go test ./...` on any machine compiles and runs the tests of each
collector. Coverage shows for all platforms together, not for each runner.

osapi uses the same pattern, and [its providers](../osapi/providers.md) tell why
it is worth the cost. On a platform that a collector does not support, a stub
returns the unsupported result. Thus an unsupported platform is a compile-time
fact, not a runtime nil.

The shape that follows:

```
pkg/gohai/collectors/<name>/
  <name>.go                 Info, New(), NewWith(src)
  linux.go / darwin.go      per-OS structs, with FS, Exec and Now fields
  debian.go / rhel.go       only where a distro diverges
  <name>_public_test.go     one table-driven TestCollect keyed by variant
```

Each collector has one `TestCollect`. It uses a table with a variant column. A
row builds the collector with `NewWith`, with the family of its OS and a fake
for each source, as a caller does. A test does not reach a variant through an
alias. There is not one test file for each platform. That makes the file count
larger by the number of platforms, and tests the dispatch one time in each file,
not one time in total.

## What a field is called

There are three tiers, in order of precedence. A field gets its name from the
first tier that has a name for it.

| Tier | Authority                                   | Fields | Share |
| ---: | ------------------------------------------- | -----: | ----: |
|    1 | OCSF                                        |    108 |   11% |
|    2 | OpenTelemetry resource semantic conventions |     92 |   10% |
|    3 | gohai convention                            |    765 |   79% |

**Four fifths of the fields obey neither standard.** Know this number before you
read the rules. The third tier is the usual case, and the first two are the
exception. Thus a contributor who names a new field usually uses the convention
of gohai, and does not look in OCSF.

Tier three starts from the name of the source in `snake_case`. For data from
`/proc` or `/sys`, it uses the name of the kernel. It adds a unit suffix where
the unit is not clear. Use only the universal abbreviations: `ip`, `mac`, `pid`,
`uid`, `gid`, `mtu`, `fqdn`, `uuid`, `cidr`, `arn`, `id`.

### The redundant-prefix rule

The output nests by collector. Thus `{"cpu": {"cpu_count": 4}}` gives the
collector name two times. A JSON key uses the leaf name of the schema. If a
parent prefix is the same as the name of the collector, remove that prefix.

| Schema path          | Collector  | Key         |
| -------------------- | ---------- | ----------- |
| `device.cpu_count`   | `cpu`      | `count`     |
| `device.memory_size` | `memory`   | `size`      |
| `device.hostname`    | `hostname` | `name`      |
| `process.cmd_line`   | `process`  | `cmd_line`  |
| `host.cpu.vendor.id` | `cpu`      | `vendor_id` |

Read the last two rows. `cmd_line` keeps its name, because `process` is not a
prefix of it. `vendor_id` keeps `vendor`, because the parent object is not the
collector.

The Go field is the PascalCase form of the last key. The exception is where the
Go convention for initialisms is different. The `cpu_id` of OCSF becomes
`CPUID`, not `CpuId`, and the JSON tag still obeys the rule above. A name
without a schema-mapping claim is invented. The citations for each field in
`schemas/field-mapping.md` make that visible.

## What Ohai is for, and what it is not

Read Ohai for the **collection method**: which file or command to read, which
distribution has special cases, and where a fallback chain is necessary. If Ohai
reads `/proc/X` and uses a command as a fallback on SUSE, gohai must do the
same.

Do not read Ohai for the **output shape**. Its JSON comes from Ruby. If you make
the structs of gohai match it exactly, you get nothing. The same is true of
node_exporter. It is a reference for difficult `/proc` parsing, not for names.

Where a specific choice needs attribution, the page of the collector gives it in
the text. The Data Sources pages describe how gohai operates. They are not a
diff against Ohai.

## The platform and its family

`pkg/gohai/family` names a host as Ohai does. `family.Platform` is Ohai's
`platform_id_remap`: the ID of `/etc/os-release`, with a few IDs changed, such
as `rhel` to `redhat` and `amzn` to `amazon`. `family.Of` is Ohai's
`platform_family_from_platform`: the first family whose match is part of the
platform name. `rhel` is strict: only rebuilds that track the versions of RHEL.
Fedora, and other RPM distributions, are `fedora`. Amazon Linux is `amazon`.

`family.Detect` is the family of the host. A collector selects its variant with
the family of its sources, and with `family.Detect` when the sources have none.
The platform collector reports it. osapi names the platforms of its behaviors
with the same values.

One difference from Ohai is on purpose. On macOS the platform and the family are
`darwin`, the name of Go and of the kernel, not Ohai's `mac_os_x`.

Before this, gohai had two lists that did not agree. Its `Detect` put Fedora and
Amazon in `rhel`, and did not know most of the Debian family. The table of the
platform collector put Amazon in `rhel`, and on macOS the family was the value
of `gopsutil`, not a family.

## When a read fails

A collector must tell "nothing is there" from "gohai cannot read it". A caller
does different things for the two: it shows no fact for the first, and it
reports a problem for the second.

- **The source is absent.** The file does not exist (`fs.ErrNotExist`), or the
  command is not on the host. The collector gives an empty result: an empty list
  or map, or no fact at all when the whole subsystem is absent, as docker with
  no `docker` command and grub2 with no `grubenv`. This is not an error.
- **The source is there, but the read failed.** For example, permission is
  denied, the command exits with an error, or its output does not parse. A
  stopped Docker daemon is an example: `docker version` exits with an error. The
  collector returns an error. The registry records it for that collector, and
  the other collectors still run.
- **Some reads worked, and one failed.** The collector returns the fact of the
  reads that worked, and the error. The registry keeps the fact, records the
  error, and gives the collector the status `partial`. Thus one bad read, such
  as one runtime of languages, does not remove the other facts.
- **The platform has nothing to read.** The variant returns
  `collector.ErrUnsupported`, such as the macOS variant of mdadm. The collector
  gives no fact, with the status `unsupported`. This is not an error.

The status of each collector is in `_status` of the output: `ok`, `absent`,
`unsupported`, `failed` or `partial` ([the contract](README.md)).

A collector never puts JSON `null` where the schema requires a list or an
object. An empty result is `[]` or `{}`, or no fact (osapi-io/gohai#396).

Before November 2026, many collectors made each failure an empty result with no
error, so a caller could not tell the two cases apart (osapi-io/gohai#424).

## What will surprise you

**A link on the host can be relative.** On Ubuntu, `/etc/localtime` links to
`../usr/share/zoneinfo/Etc/UTC`, not to an absolute path. A collector that reads
a link resolves a relative target from the directory of the link before it
compares it with a prefix. The fake host of a test gives an absolute link, so
only a live host showed this (osapi-io/osapi#970).

## Where this connects

[The entry point](README.md) has the collector contract, the registry, and what
occurs to a collector that is not registered. The pages for each collector under
`docs/collectors/` in the repository tell what each one returns.
`schemas/field-mapping.md` has the citations for each field, which the tier
table of this page counts.

______________________________________________________________________

Written from `pkg/gohai/collectors/` and `schemas/field-mapping.md`.
