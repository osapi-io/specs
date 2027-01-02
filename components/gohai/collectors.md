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

Each collector has `Key.NewWith(src)`, from the `collector.New` of its package.
The collect function of the collector gets `src`, as the function of an
extension does. It selects the variant from the family of `src`. `Wire` in
`pkg/gohai/internal/wire` gives the variant the `FS`, `Exec`, `Now`, `Resolver`,
`HTTP` and `Family` of `src`. A variant field with one of those names and a
different type gets its zero value. The contract of these fields is internal to
gohai. A test in `pkg/gohai` runs each built-in collector, and examines each
variant that `Wire` gets. Each field of a source type is exported, and has the
source that the caller gave. Without this check, a collector can read the real
host under a fake host, and nothing tells the caller. A zero field of `src` is
the real host, so `Key.NewWith(source.Sources{})` reads the real host.
`gohai.New(gohai.WithSources(src))` gives the same sources to each collector.

`Key.NewWith` returns `collector.Collector`, not a type of the package, as
`sha256.New` returns `hash.Hash`. The variant is unexported, and the family of
`src` selects it each time the collector runs. A program reads the fact of one
collector typed with `Key.Collect(ctx, src, prior)`, with no type assertion. A
read that the collector does not give is a function of the package that takes
the sources. An example is `process.Read(ctx, src, pid)`, which reads one
process.

A variant always has each source, because `Key.NewWith` sets a zero source to
the one of the real host. Thus a variant does not check a source for nil.

Each cloud collector except linode reads the metadata service of its provider,
such as `http://169.254.169.254`, through the `HTTP` of `src`. A fake host gives
a transport that answers the metadata URLs, so a test reads no network. The
tests of gohai use `pkg/gohai/sourcetest.HTTP`. A zero `HTTP` is one transport
that all the cloud collectors share. It uses no proxy, because the metadata
addresses are link-local.

Some cloud collectors also read the host. The azure collector reads the waagent
binary and the dhclient leases. The linode collector reads the apt sources and
runs `ip -o -4 addr show`. The openstack collector reads `/etc/passwd`, and the
scaleway collector reads `/proc/cmdline`. They read through `FS` and `Exec`.
linode has no metadata service, so it reads only the host.

osapi gives the sources of `host.Host`. Thus a behavior of osapi calls a
collector, and the example of the behavior runs on the fake host.

## What gohai reads

gohai has facts about the host: what is installed, what the hardware is, and how
the host is configured. The resolver configuration, the accounts and their
authorized keys, the installed packages, and the certificate authorities that
the host trusts (\`ca_certificates\`) are facts. So are the services: each unit,
its description, and whether it starts at boot. In this case, "Enabled" is the
state of the unit file, not whether the unit runs now.

The list has each installed unit, also one that systemd has not loaded, such as
a stopped and disabled unit. Such a unit comes from `systemctl list-unit-files`,
with the state `dead`, and its description comes from one `systemctl show`. When
that read fails, the collector returns the error with the list. Its
`unit_file_state` says why it does not start: `disabled`, `static` or `masked`.
A unit in the state `failed` has a `result`, from `Result=` of the same
`systemctl show`. The result `oom-kill` tells that the kernel stopped the unit
for memory. The agent of osapi writes an event in the timeline for it.

The list has the socket units and the timer units too. A socket, such as
`ssh.socket`, starts its service when a connection comes, and osapi manages the
socket of its broker. A timer, such as `fstrim.timer`, starts its service at the
times of its calendar, and the `schedule` behavior of osapi deploys timers. Thus
each item has a `kind`, `service`, `socket` or `timer`, and a service, its
socket and its timer have the same name.

On macOS, the services are the launchd daemons of the system domain, from
`launchctl print system`. Each user can read that domain, so the agent reads it
without sudo. There, "enabled" is the override that launchd keeps for the label.
A daemon that launchd has not loaded, and that has an override, is in the list
with the state `dead`.

The live state of a service that osapi manages is not a fact. Examples are the
sync status of chrony, and the package updates that the repository index has.
That state stays in the osapi domain that manages the service, next to the
writes that change it. It still runs on each family, because the family selects
only writes. Ohai is the test when it is not clear. A read that Ohai has no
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
- It reads osapi itself. This is the process of the agent, such as
  `/proc/self/status`, or a file that osapi wrote, such as the `stat` of a
  managed file.
- It is part of a write: the command that changes the host.

A check before a write, and a read after it, are reads. When gohai has the fact,
they read it through gohai, not with a second command. Thus each fact has one
parser. The timezone and the hostname are examples. `timedatectl set-timezone`
and `hostnamectl set-hostname` are writes in osapi. The value that they compare
with comes from gohai.

A fact that gohai does not have yet goes in gohai first. Examples are the kind
of a network interface (ethernet, bridge, wifi, vlan or bond), or whether
launchd has a daemon loaded. After a release of gohai, osapi uses it.

The cgroups of a host are facts, and the `cgroup` collector reads them. They are
the cgroup version, the controllers, the version of systemd and the pressure
stall information. They are also the use of each top-level systemd slice with
its tasks, and the devices with `io.cost` on. The resource limits of osapi read
them before they set a limit. The kernel answers each one from `/sys/fs/cgroup`,
`/proc/cgroups` and `/proc/pressure`. `/proc/cgroups` gives the controllers of a
v1 or hybrid host. `systemctl --version` gives the version of systemd. No daemon
that osapi manages answers them, and Ohai has no plugin for them. The use of a
slice changes from one read to the next, as the load and the memory of a host
do. The IO scheduler and the `major:minor` of each device are facts of
`block_device`.

The `docker` collector is an exception to this rule. The Docker daemon answers
it, and Ohai has no plugin for it, but osapi reads containers through gohai
([ADR 0001](../../adr/0001-containers-through-gohai.md)). The reason is that a
container on a host is a fact for each caller of gohai, as a package is. It is
not only state that osapi manages. One collector also gives one shape and one
fake host for the tests, and the docker and image behaviors of osapi read it.

The collector runs `docker version`, `docker ps -a --no-trunc`, one
`docker inspect` for all the containers, and `docker images`. It returns the
names of the environment variables of a container, never their values, because
the values often hold secrets (osapi-io/gohai#327). It also returns the resource
limits of each container, from its `HostConfig`. It returns `OOMKilled` from the
`State` of the container: whether docker recorded an OOM kill in the container
since its last start. When the kernel stops the main process of the container
for memory, docker does not always record the kill. The `docker` behavior of
osapi shows both with the container. A host without the `docker` command has no
docker facts, with the status `absent`. A host where the daemon is stopped, or
where `docker version` fails for a different reason, has no docker facts, with
the status `failed`. When `docker version` works and `docker ps` or
`docker images` fails, the collector keeps the version and the other list, with
the status `partial`.

The `process` collector does not report the environment of a process, for the
same reason: the environment often holds tokens and passwords.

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
the examples and the hints name. The command reads the persistent `--json` of
the root that mounts it, and `list --json` prints `{"items": [...]}`. Thus the
two binaries print the same collectors from the same code. A change to the
output goes in gohai first.

The constructor is `<package>.Key.NewWith(src)` for each collector. The fields
come from the field of `gohai.Facts` whose JSON name is the name of the
collector.

The reads are not written by hand. `catalog.Specs()` runs each collector on an
empty host of debian, rhel and darwin, through `internal/readlog`. This package
logs each file that the collector opens or looks at and each command that it
runs. Thus the list agrees with the code, and it cannot be stale.

Each field that the list gives has a doc, from the `doc` tag of the field, as a
field of an extension has. `gohai collector validate` refuses a field with no
doc. Thus osapi reads the description of each fact key from gohai, for a
built-in as for an extension. The table of fields of each page under
`docs/collectors` of gohai is not written by hand either. `just docs-generate`
writes it from the tags, between two markers, and `just docs-gen-check` fails
when it is stale. The fields inside a field, such as the fields of each process,
have a table of their own, which is written by hand. A doc is plain text: a
struct tag cannot hold a backtick, and the table holds no Markdown in a doc.

The empty host is the limit. A collector reads under these paths when they have
content, such as each device under `/sys/class/net`. The list does not show
those reads. A cloud collector also runs, with an `HTTP` that does not connect,
and `readlog` does not log HTTP. Thus the list has its reads of the host, and
its `network` entry names the metadata service. Each collector that
`collector.New` made has one type and the same sources. A run on an empty host
does not send a request that only content starts. Thus the `network` entry is
what the option `collector.Network(what)` says. For ec2 it is
`"the metadata service of ec2, over HTTP"`. For an extension, it can be
`"the API of the RAID controller, over HTTPS"`.

### The reads of a host with content

**Build now** (osapi-io/gohai#852: osapi-io/gohai#853, osapi-io/gohai#854,
osapi-io/osapi#2274). Some collectors read more on a host with content than on
the empty host, and the list does not show those reads. The osapi lab measured
two (osapi-io/osapi#2079):

- `cpu` runs `lscpu` and reads `/sys/devices/system/cpu`.
- `ssh` reads `~/.ssh/authorized_keys` and `~/.ssh/authorized_keys2` in the home
  of each user that the host lists. Thus it searches each home, also the home of
  a service user, such as `/var/spool/lpd` for `lp`.

osapi makes the SELinux domain and the AppArmor profile of its agent from the
list
([The policy of the agent](../osapi/security-policy.md#the-policy-of-the-agent)).
The policy enforces. Thus a read that the list does not show is refused, and the
policy records it. Also, osapi does not keep its own copy of a read of gohai.
Thus the list of gohai names these reads.

A collector that reads more on a host with content declares the reads of each
platform with the option `collector.ContentReads` of its `collector.New`. The
option is optional, because the fixture test below finds each collector that
needs it. `cpu`, `dns` and `ssh` are examples. This command lists each one:

```sh
cd ~/git/osapi-io/gohai
git grep -l 'collector.ContentReads(' HEAD -- pkg/gohai/collectors | cut -d/ -f4 | sort -u
```

```go
// Reads is what a collector reads on one platform: files and directories,
// and commands with their arguments.
type Reads struct {
	Files    []string
	Commands []string
}

// ContentReader is a collector that reads more on a host with content
// than on the empty host. Each collector that New made is one.
type ContentReader interface {
	ContentReads(platform string) Reads
}
```

```go
// contentReads are the reads of the variant for platform on a host with
// content, past what it reads on the empty host.
func contentReads(
	platform string,
) collector.Reads {
	if platform == family.Darwin {
		return darwinContentReads()
	}

	return linuxContentReads()
}
```

`catalog.Specs()` runs each collector on the empty host of each platform, as
before. Then it adds the declared reads of that platform to the logged reads,
sorted, each one time. `collector list --json` and `collector get` keep their
shape: a consumer gets one list of reads for each platform. The declared reads
have no field of their own, because osapi and its allowlist of commands read one
list.

A file that starts with `~/` is a path in the home of each user that the host
lists, wherever the home is. On Linux, `ssh` lists the users with
`getent passwd`, which also has the users of LDAP or SSSD. It reads
`/etc/passwd` only when `getent` fails or lists no user. On macOS, it lists them
with `dscl`. `~/.ssh/authorized_keys` is the read of `ssh`. No other form names
a home: a home of a service user is not under `/home`.

osapi takes `~/` into the model of the policy of the agent as a read of each
home:

| Policy   | `~/.ssh/authorized_keys` becomes                                                                                                    |
| -------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| AppArmor | `/**/.ssh/authorized_keys{,/**} r,`                                                                                                 |
| SELinux  | `search` on the type of each home, and the read of the type of the path in the home, by its first directory: `.ssh` is `ssh_home_t` |

The profile uses `/**/`, not `@{HOME}`, because `@{HOME}` is `/home/*/` and
`/root/`, which the unit of the agent hides.

The types of the homes are a table in `internal/securitypolicy` of osapi. It has
these types:

- `user_home_dir_t`, the home of a user under `/home`.
- The types of the homes of service users that the lab records: `print_spool_t`,
  `mail_spool_t`, `public_content_t`, `named_cache_t` and `sssd_var_run_t`.

osapi uses a table, not `search` on each type. A type that the table does not
have costs only the keys of one service user, and the lab records it.
`ssh_home_t` is also the type of the private keys in `~/.ssh`. Thus on SELinux
only the modes of the files keep a private key closed to the agent. An example
of a behavior in osapi does not give a `~/` file on its fake host, and the
allowlist of commands takes only `Commands`.

A test fails a read that the list does not name. The test runs each collector on
each of its host fixtures
([The fixtures of a collector](#the-fixtures-of-a-collector)) through
`internal/readlog`. A source reads the fixture and logs each read. The test
compares the log with the list of the family of the fixture. The message names
the collector, the fixture and the read, and the fix: add the read to
`ContentReads`.

A read is in the list by these rules:

- A file read is in the list when it is a path of the list or a path below one.
- `~/x` names `<home>/x` for each user that the fixture lists: its
  `getent passwd`, or its `/etc/passwd` when it has no `getent passwd`.
- A command is in the list when its program is.
- A Fedora or a SUSE fixture compares with `rhel`. The list has only `debian`,
  `rhel` and `darwin`, and osapi reads SUSE and Fedora as `rhel`.

`gohai collector spec get` teaches the method: its term
`ContentReads(platform) collector.Reads` is in
`internal/spec/collector_spec.go`, beside the term of `Privilege()`.

An extension gives the same reads with the option
`collector.ContentReads(func(platform string) collector.Reads)` of
`collector.New`. Its collector is then a `ContentReader`, and
`catalog.ExtensionSpecs` adds the reads to the reads of each platform, as
`catalog.Specs()` does for a built-in. `gohai extension get` prints them.

```go
collector.ContentReads(func(platform string) collector.Reads {
	if platform == family.Darwin {
		return collector.Reads{}
	}

	return collector.Reads{
		Files:    []string{"/sys/block"},
		Commands: []string{"mdadm --detail <device>"},
	}
}),
```

gohai has no fixtures of an extension, so no test finds a read that the author
did not declare. The `reads` rule of `extensiontest.Problems` and of
`gohai extension validate` checks the form of each declared read, for each
platform:

- A file is a clean absolute path below `/`, or a `~/` path. It has no white
  space, and none of the characters `"*?[]{}<>^,!\`. Thus it has no pattern such
  as `*` and no placeholder such as `<device>`. The policy of osapi allows the
  path and each path below it, and does not read it as a pattern. The AppArmor
  profile of osapi cannot have `"`, `^`, `,`, `!` or `\` in a path, and one such
  path stops the whole profile.
- The first word of a command is the name of a program, such as `mdadm`. It has
  no `/` and none of those characters. The policy of osapi runs a program by its
  name, from the directories of the programs of the host. Thus `*` would let the
  agent run each program, and a path or a placeholder matches no program. An
  argument can be a placeholder, such as `mdadm --detail <device>`.
- A function that panics is a problem of the rule, and an error of
  `gohai extension get`.
- A read that the empty host already shows can also be in the list.

`gohai extension spec get` teaches the two options, and the `gohai-extension`
skill has the example of `mdadm`.

The list is built in the process that prints it, from the code of the binary. It
changes no state and crosses no process or store. Thus it writes no audit entry
and makes no span.

The agent of osapi runs with `ProtectHome=yes`, which hides `/home` and `/root`.
Thus as the agent, `ssh` reads the authorized keys of the service users only.
`Privilege()` of `ssh` already says that a run that is not root gets only the
files that the user can read.

**Build now** (osapi-io/gohai#817). Each collector also says what it reads that
only root can read. It also says what a run that is not root gives: the facts
that it lacks, and its status. The status is `ok` when the collector leaves
those fields empty, or `partial`, `failed` or `absent`.

Each collector gives `collector.Privileged(needs, without, status)` or
`collector.Unprivileged()` to its `collector.New`, a built-in as an extension
does. `gohai collector get` and `gohai extension get` print it. osapi runs its
agent as a user that is not root
([Privileges](../osapi/privileges.md#read-steps)). It reads this to tell an
operator which facts that agent cannot have, and does not guess.

`validate` checks four rules:

- a name of lowercase letters, digits and underscores, with no two the same
- a category of the roster
- a field of `gohai.Facts` for the facts
- dependencies that are other registered collectors

With osapi-io/gohai#817, it also fails a collector that does not say what it
needs privilege for, and `gohai extension validate` fails such an extension. A
program that needs the list mounts the command, as osapi does.

## Choosing what to read

There are four positions, in order. A collector uses the first position that
covers what it needs.

1. **A file**, through `FS`: `/proc`, `/sys` and `/etc` on Linux.
2. **A command**, through `Exec`, such as `sysctl`, `ioreg`, `system_profiler`,
   `ps` and `df` on macOS, and `ip`, `lscpu` and `ethtool` on Linux. On macOS
   the users and the ssh collectors read the accounts and their homes from the
   directory service with `dscl`. The reason is that `/etc/passwd` has only the
   system accounts (gohai v1.12.1).
3. **A library**, only when it reads through the sources, or reads nothing from
   the host. Official provider SDKs, or plain `net/http`, are for the cloud
   collectors.
4. **Ohai's plugins, as a reference for the method. Never import them.** They
   tell which files and commands to read, and which special cases exist.

A library that reads the host itself cannot read a fake host. For this reason,
gohai stopped using gopsutil (osapi-io/gohai#292), then ghw, pcidb and
go-sysconf (osapi-io/gohai#295). These changes kept the value of each fact that
the library gave. Examples are `cached` with `SReclaimable` in it, and
`"unknown"` for a DMI string that cannot be read. The cost is that gohai keeps
these parsers, including one for `pci.ids`, and gets no bug fixes from a
library.

Every host collector now reads through its sources. A user lookup reads
`/etc/passwd`, the current user is `id -u`, and a program on the `PATH` is
`sh -c 'command -v <name>'`. The FQDN of the hostname collector comes from the
`Resolver`, as Ohai and Ansible get it from the system resolver. The steps are
the canonical name of the host, then a reverse lookup. Only the FQDN needs it.
The hostname is the output of `hostname`, with no lookup (osapi-io/gohai#316).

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
`product_uuid`. The gopsutil library read `product_uuid` first. Thus on a VM the
ID is now the machine ID, not the DMI UUID. The `opts` of a mount have each
option of `/proc/mounts`, as Ohai's `mount` reports them, not only the options
of the mount point. The other Linux facts are the same as v1.2.0 on an Ubuntu
host (osapi-io/gohai#300).

On Linux, `shard` seeds from the machine name and the machine ID of
`machine_id`, not from the DMI serial and UUID. Only root can read the DMI
serial and UUID, so a run as a different user got a different seed for the same
host (osapi-io/gohai#824). Each user can read `/etc/machine-id`, so a host gets
one seed. `shard` takes the ID only from `/etc/machine-id` or
`/var/lib/dbus/machine-id`, never from the DMI fallback of `machine_id`.

A host with neither file gets no seed, and `shard` has the status `failed`. Ohai
also gives no seed when it cannot read its inputs, and never seeds from fewer
inputs (osapi-io/gohai#827). Ohai's default inputs are the machine name, the
serial and the UUID, and it can take `machine_id` as an input. Thus the seed of
a host differs from Ohai's, as it already did. The reason is that gohai hashes
with SHA-256 and Ohai uses MD5 when FIPS is off. On macOS, gohai keeps its
inputs, which a user that is not root can read.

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
  <name>.go                 Info, Key = collector.New(...), collect
  linux.go / darwin.go      per-OS structs, with FS, Exec and Now fields
  debian.go / rhel.go       only where a distro diverges
  <name>_public_test.go     one table-driven TestCollect keyed by variant
```

Each collector has one `TestCollect`. It uses a table with a variant column. A
row builds the collector with `Key.NewWith`, with the family of its OS and a
fake for each source, as a caller does. A test does not reach a variant through
an alias. There is not one test file for each platform. That makes the file
count larger by the number of platforms, and tests the dispatch one time in each
file, not one time in total.

## What a field is called

There are three tiers, in order of precedence. A field gets its name from the
first tier that has a name for it.

| Tier | Authority                                   | Fields | Share |
| ---: | ------------------------------------------- | -----: | ----: |
|    1 | OCSF                                        |    112 |   10% |
|    2 | OpenTelemetry resource semantic conventions |     92 |    8% |
|    3 | gohai convention                            |    959 |   82% |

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
`schemas/field-mapping.md` make that visible. `TestFieldMappingRows` in
`pkg/gohai/ocsf` fails on a property of a collector's JSON schema with no row of
its own struct. It also fails on a row with no tier or no citation. It finds the
struct of a row by its path, such as `openstack.devices[]`.

### The type of a field

A field has the type of what its source gives. No field is `any` or
`map[string]any`, so a consumer reads each value with no type assertion. A set
of keys that is not closed is a typed map. The parameters of `ethtool -c` change
with the version of ethtool, so `coalesce_params` is a `map[string]int`. The
defined tags of OCI are a namespace, then a key, then a string, so
`defined_tags` is a `map[string]map[string]string`. A source whose fields are
known is a struct. An example is the `platform_config` of OCI: its fields are
the union of the platform types of the OCI API. A value with a type that is
different from the other values of its map gets a field of its own. The
`Adaptive RX: on  TX: off` line of `ethtool -c` is `adaptive_coalesce`.

A number or a flag for which 0 or false is a value can also be absent from the
source. Such a field is a pointer with `omitempty`, such as `*int`, `*int64` or
`*bool`. A field with no key in the source is `nil`, and a value of 0 or false
is a pointer, not `nil`. An `int` or a `bool` with `omitempty` drops a real 0 or
false. JSON leaves out a zero value and a key that is not there in the same way.
An example is the `lun` of an Azure disk. An OS disk has no `lun`, and a data
disk can be at LUN 0.

This command finds a field of type `map[string]any`, and gives nothing:

```sh
cd ~/git/osapi-io/gohai
git grep -nP '^\s+[A-Z]\w*\s+map\[string\]any' -- 'pkg/gohai/collectors/**/*.go' ':!*_test.go'
```

## The fixtures of a collector

A fixture is a copy of the source of a collector, in the `testdata/` directory
of the collector. A fixture that a person writes can have the same error as the
parser, because the two come from the same idea of the output. Thus a fixture
comes from a real host when the lab has one.

`scripts/fixtures/sources.txt` names the sources of each collector.
`just fixtures-capture <host>` reads them from a host of the lab, and writes
them to `testdata/<distro>-<version>/fs` and `exec`. The capture replaces each
private value with a placeholder, and writes nothing when one is left. The VMs
give Linux. The Mac hub of the lab, `lab-hub`, gives macOS. Of the 66 collector
packages, 53 have host fixtures. This command counts them:

```sh
cd ~/git/osapi-io/gohai
git ls-files 'pkg/gohai/collectors/*/testdata/*/fs/*' \
  'pkg/gohai/collectors/*/testdata/*/exec/*' | cut -d/ -f4 | sort -u | wc -l
```

The lab has no cloud, no hypervisor and no ZFS. For such a collector, the
fixture is in `testdata/documented/`. It has each key that the documentation of
the provider or of the tool lists for the response, with example values. The
test names the page. Such a fixture finds a key that the collector reads with a
different name than the documentation. It cannot find a key that the
documentation does not list.

### The keys of the source (`unmapped_public_test.go`)

A collector with a fixture of its whole response also has
`unmapped_public_test.go`. The test runs the collector on the fixture, and
compares the keys of the source with the JSON keys of the fact.
`pkg/gohai/internal/unmapped` gives the keys. A key of an object joins its
parent with `.`, and an item of an array adds `[]`. The test decides each key of
the source:

- `mapped` names the key of the fact that maps it.
- `dropped` gives the reason that the fact does not keep it. A reason is a
  secret, not a fact of the host, or the same value as a different key. A key
  that is a fact of the host is mapped, not dropped.

A map that a user sets has one rule. A map that the provider defines as labels
of the resource is a fact, and the fact keeps it. Examples are the tags of EC2,
Azure, OCI, Alibaba Cloud and DigitalOcean, and the labels of a Docker
container. Each reader of the resource sees such a map. A map that the provider
passes as data to software in the guest is dropped. Examples are user data and
vendor data, the attributes of GCE, the metadata of OCI and the meta of
OpenStack. The values of the environment of a container are dropped too.

```go
dropped = map[string]string{
	"SPPowerDataType[].AC Power.Wake On LAN": energySetting,
	"SPStorageDataType[].physical_drive.media_name": "the media of the APFS container, the same for each of its volumes",
}
```

`unmapped.Problems` names each of these problems, and the test fails on one:

- a key of the source that no list decides
- a decision for a key that the source does not have
- a mapped key that the fact does not have

Thus a new key of a source fails the test, and the fact drops a key only by a
decision that the test shows. The output of a tool such as `lsscsi` has no keys,
so the test names the fields of a line.

`go-test-name-check` wants a production file with the name of each test file. No
production file has this subject. Thus `go_test_name_skip` in the justfile names
each `unmapped_public_test.go`. This command counts them:

```sh
cd ~/git/osapi-io/gohai
git ls-files 'pkg/gohai/collectors/*/unmapped_public_test.go' | wc -l
```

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
  command is not on the host. The collector gives an empty result. It is an
  empty list or map, or no fact at all when the whole subsystem is absent.
  Examples are docker with no `docker` command and grub2 with no `grubenv`. This
  is not an error.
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
