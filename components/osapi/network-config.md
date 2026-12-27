# The network config of a host

This page is the design of osapi-io/osapi#2002, and it is built:

- the behavior `netconfig` and its netplan provider (osapi-io/osapi#2229)
- the rescue with a checkpoint of NetworkManager (osapi-io/osapi#2233)
- the NetworkManager provider (osapi-io/osapi#2234)
- the read of the DNS of each link from NetworkManager, in gohai v1.27.0
  (osapi-io/gohai#846, osapi-io/osapi#2235)
- a bridge, a bond and a VLAN on NetworkManager (osapi-io/osapi#2236)

`netconfig` is an internal behavior. It writes the network config of an
interface and applies it, with one provider for each family of Linux. The
provider of the Debian family uses netplan. The provider of each other family
uses NetworkManager. The behaviors dns, interface and route give it their part
of the config, and do not know which program applies it. `netconfig` replaces
the internal behavior `netplan`, with no code for compatibility.

[Built-in behaviors](built-in-behaviors.md#network) tells how dns, interface and
route behave today. [Pending changes](pending-changes.md) tells how a change
that can cut a host off is confirmed or rolled back.

## Why one internal behavior

Each of dns, interface and route gives a typed part to `netconfig`, and the
provider of the host makes the files of its program. Thus each of the three has
one provider, which calls `netconfig`, for `debian` and `linux`. The route
behavior reads its routes with `netconfig get`, so it parses no netplan YAML.

`netconfig` has a provider for each family. The eight write methods of the three
behaviors have no `.On` and no `.Limited`, and each has an example for each
provider. Thus the rule `linux` of `behavior validate` holds, and the
integration suite runs the writes on each VM.

The owner decided on 6 December 2026 that the family selects the program. The
`family.Detect` of gohai already gives the family, so the selection needs no new
read.

The package of netconfig is `pkg/sdk/extension/behaviors/netconfig`, with the
other behaviors of the kit
([The behaviors of the kit](extension-kit.md#the-behaviors-of-the-kit)). The
directory `internal/behaviors/network/` groups dns, iface, route and
connectivity. A package named `network` in that directory would put packages
under a package, which the Go rules of the
[constitution](../../CONSTITUTION.md#a-go-package-is-one-thing) do not permit.

## The lab

An agent read the VMs of the lab on 11 December 2026, and changed nothing:

| VM           | Distribution     | Network           | Version | DNS              | polkit |
| ------------ | ---------------- | ----------------- | ------- | ---------------- | ------ |
| `ubuntu-1`   | Ubuntu 24.04     | netplan, networkd | 1.1.2   | systemd-resolved | yes    |
| `debian-1`   | Debian 13        | netplan, networkd | 1.1.2   | systemd-resolved | yes    |
| `debian-lts` | Debian 13        | netplan, networkd | 1.1.2   | systemd-resolved | yes    |
| `fedora-1`   | Fedora 42        | NetworkManager    | 1.52.0  | systemd-resolved | yes    |
| `opensuse-1` | openSUSE Leap 16 | NetworkManager    | 1.52.0  | NetworkManager   | no     |

On `fedora-1` and `opensuse-1`, the profile that is active on the primary
interface is `Wired connection 1`. NetworkManager made it in
`/run/NetworkManager/system-connections`, so it is in memory only. Its
`autoconnect-priority` is -999. The profile that cloud-init wrote in
`/etc/NetworkManager/system-connections` is not active on either VM. In the
`[user]` group of the file, cloud-init marks its profile with
`org.freedesktop.NetworkManager.origin=cloud-init`. NetworkManager has
`CheckpointCreate`, `CheckpointDestroy`, `CheckpointRollback` and
`CheckpointAdjustRollbackTimeout` on each of the two VMs.

```sh
cd ~/git/osapi-io/osapi-lab
ssh -F .lab/ssh/config fedora-1 \
  'nmcli -t -f NAME,UUID,TYPE,DEVICE,FILENAME connection show;
   busctl introspect org.freedesktop.NetworkManager /org/freedesktop/NetworkManager | grep Checkpoint'
```

## The API of netconfig

Each of the three behaviors owns one part of the config of an interface. The
interface behavior writes the config part. The dns behavior writes the dns part.
The route behavior writes the routes part.

```go
// UpdateInput sets one part. Exactly one of the three parts is set.
type UpdateInput struct {
	Name   string   // the interface
	Config *Config  // from interface
	DNS    *DNS     // from dns
	Routes []Route  // from route: each route of the interface that osapi keeps
	// Metadata is what the caller keeps in the record of the file of the part.
	Metadata map[string]string
}

// DeleteInput removes one part: config, dns or routes.
type DeleteInput struct {
	Name string
	Part string
}

// Entry is each part that osapi has for the interface. get reads osapi's own
// files, so it is NotAFact.
type Entry struct {
	Name   string
	Config *Config
	DNS    *DNS
	Routes []Route
}
```

`Config`, `DNS` and `Route` have the fields of the inputs of interface, dns and
route, with no `rescue_after`. The rule of `rescue_after` is a duration from 15
s to 10 min. The `netconfig` behavior declares it, and the three behaviors
require it. Thus the API refuses a bad value with 400, and sends no job
(osapi-io/osapi#2273). `rescue.ValidDelay` is the check, and `rescue.Delay` uses
it too. The route behavior reads the routes part with `get`, changes one route,
and writes the list with `update`. The interface behavior reads the config part
with `get` to tell `create` from `update`. The chain of a DNS write is
`dns → netconfig → managedfile` on each family.

The validate tags of `UpdateInput` hold the rule of one part. `Config` is
`required_without_all=DNS Routes` and `excluded_with=DNS Routes`, and `DNS` is
`excluded_with=Routes`. Thus validation refuses an input with no part or with
two parts, and the providers do not check it again. These tags count an empty
`Routes` as a part, so `Routes` is `omitnil,min=1`. When the route behavior
removes the last route, it deletes the routes part.

The rescue delay is not in the input. The provider reads the job from the
context, as the netplan provider does today.

## Each field on each family

| Field                  | netplan, the Debian family                                  | NetworkManager, the other families                                      |
| ---------------------- | ----------------------------------------------------------- | ----------------------------------------------------------------------- |
| `type` ethernet        | the section that `netplan status` gives                     | `connection.type=ethernet`                                              |
| `type` dummy           | `dummy-devices`                                             | `connection.type=dummy`                                                 |
| `dhcp4`                | `dhcp4`                                                     | `ipv4.method=auto`, else `manual` with an IPv4 address, else `disabled` |
| `dhcp6`                | `dhcp6`                                                     | `ipv6.method=auto`, else `manual` with an IPv6 address, else `ignore`   |
| `addresses`            | `addresses`                                                 | `ipv4.addresses` and `ipv6.addresses`, by family                        |
| `gateway4`, `gateway6` | a route `to: default`                                       | `ipv4.gateway`, `ipv6.gateway`                                          |
| `mtu`                  | `mtu`                                                       | `ethernet.mtu`                                                          |
| `mac_address`          | `macaddress`                                                | `ethernet.cloned-mac-address`                                           |
| `wakeonlan`            | `wakeonlan: true`                                           | `ethernet.wake-on-lan=magic`                                            |
| dns `servers`          | `nameservers.addresses`                                     | `ipv4.dns` and `ipv6.dns`, by family                                    |
| dns `search_domains`   | `nameservers.search`                                        | `ipv4.dns-search`, or `ipv6.dns-search` when IPv4 has no config         |
| dns `override_dhcp`    | `use-dns: false` in `dhcp4-overrides` and `dhcp6-overrides` | `ipv4.ignore-auto-dns` and `ipv6.ignore-auto-dns`                       |
| a route                | an item of `routes`: `to`, `via`, `metric`                  | an item of `ipv4.routes` or `ipv6.routes`                               |

`ipv6.method=ignore` lets the kernel accept router advertisements, as netplan
does when `dhcp6` is false.

NetworkManager refuses `ipv4.dns` and `ipv4.dns-search` when `ipv4.method` is
`disabled`. It refuses `ipv6.dns` when `ipv6.method` is `ignore`. Thus the
provider refuses a server of such a family. The error says to give the interface
an address or DHCP of that family first. It puts the search domains on IPv6 when
IPv4 has no config.

## The netplan provider

The provider for `debian` has the netplan YAML of dns, interface and route. It
writes three files for each interface, `osapi-<name>.yaml`,
`osapi-dns-<name>.yaml` and `osapi-<name>-routes.yaml`, under the netplan ID
that `netplan status` gives. It refuses an interface that a match defines, and
puts a dummy in `dummy-devices`. After the delete of a dummy, it runs
`ip link delete`. It validates with `netplan generate`, and applies with
`netplan apply`.

Its pending change uses the check unit and the rescue unit of
[pending changes](pending-changes.md). The root calls `generate`, `apply`,
`check` and `ip link delete` are `RootOnPlatform(behavior.PlatformDebian, ...)`,
because the provider for `linux` uses `nmcli`. The calls `rescue-start` and
`rescue-stop` serve each provider. The rescue keys its rescuer by the platform
of the provider, which it takes from the family of the host.

## The NetworkManager provider

### One profile for each interface

NetworkManager does not merge profiles. One profile is active on an interface at
a time. netplan merges each file of an ID. Thus the three parts of an interface
go in one profile of osapi, `osapi-<name>`, in the keyfile
`/etc/NetworkManager/system-connections/osapi-<name>.nmconnection`. The keyfile
is the file of the profile.

osapi writes the keyfile through `managedfile`, with mode 0600, as it writes a
netplan file. Thus the record, the drift and the pending state of the file are
the same on each family. NetworkManager loads a keyfile only when root owns it
and only root can read it.

The owner selected a profile of osapi on 11 December 2026. The other option was
a change of the active profile in place, as nmstate does. That change keeps each
setting of the base, such as 802.1X or a DHCP client ID. But it writes an
in-memory profile to disk and edits the file of cloud-init, which says "Changes
will be lost". Also, a delete cannot put back the old value of a field without a
second record, and `nmcli` cannot write user data.

The profile has `autoconnect-priority=999` and `interface-name=<name>`. Thus
NetworkManager selects it at boot before each other profile of the interface.
Its UUID comes from its name, so the same parts give the same keyfile, and a
second write reports `changed: false`.

### The base profile

The profile of osapi replaces the profile that was active on the interface. That
profile is the base profile. At the first write to an interface, the provider
reads the type and the IP config of the base profile, as the agent.
NetworkManager does not give secrets to that read. The read uses `nmcli -t -f`,
and takes each value by the name of its field. The read of the profile of a
device uses `-t -f` too.

A read of values by their place, with `nmcli -g`, gives wrong values. The nmcli
program prints no line for a field that the type cannot have, such as
`802-1x.eap` of a bridge. Thus each value after it moves up one place. On
`fedora-1`, that read refused each bridge, bond and VLAN as a profile with
802.1X.

The IP config of each family is the method, the addresses, the gateway, the DNS
servers, the search domains, `ignore-auto-dns` and the routes. It also has the
MTU and the MAC address.

The keyfile keeps the base in its `[user]` group, and the input of each part
next to it. NetworkManager keeps user data and does not use it. A round trip of
such a keyfile through `nmcli --offline` on `opensuse-1` kept each key:

```ini
[user]
org.freedesktop.NetworkManager.origin=osapi
osapi.base={"type":"ethernet","ipv4":{"method":"auto"},"ipv6":{"method":"auto"}}
osapi.dns={"servers":["9.9.9.9"]}
osapi.routes=[{"destination":"203.0.113.0/24","via":"192.0.2.1","metric":100}]
```

The provider makes the profile from the base, then from each part over it. A
part sets only its own fields. When a part goes, its fields come from the base
again. Thus a DNS write to an interface that DHCP configures keeps DHCP. The
provider does not read the base profile again after the first write. The base
profile can be in memory only, as on `fedora-1` and `opensuse-1`, and `/run` is
empty after a reboot.

The provider refuses a base profile with a setting that osapi does not copy.
These are:

- a type other than ethernet, dummy, bridge, bond or VLAN, such as Wi-Fi
- a port of a bond or a bridge
- 802.1X
- a route with an attribute

An interface with no active profile has no base. A dns or a routes part needs
the base, so the provider refuses it in each of these cases. The error tells the
operator to give the interface a config of osapi first, with `interface create`.

A config part sets each field of the IP config itself. Thus a config part goes
on without a base, but only when osapi does not copy the base, as in the cases
above. Other errors refuse a config part too. These are a port that names a
bridge or a bond by UUID, a VLAN parent with no name, and a read that fails. The
netplan provider refuses an interface that a match defines in the same way. A
dummy that osapi makes has no base profile.

Thus the provider writes an ethernet interface, a dummy, a bridge, a bond and a
VLAN (osapi-io/osapi#2236). The profile of osapi replaces the base on the
interface. Thus it keeps the settings of the kind with the IP config:

- a bridge: `bridge.stp`, and its priority, forward delay, hello time, maximum
  age and ageing time
- a bond: `bond.options`, where an option such as `arp_ip_target` keeps its list
- a VLAN: `vlan.parent` and `vlan.id`

The keyfile writes them in the group of the kind, `[bridge]`, `[bond]` or
`[vlan]`. The user data keeps them in the base. A config part of type ethernet
on a bridge keeps the bridge a bridge. A config part of type dummy on a bridge
writes no group of the bridge.

A VLAN whose base names its parent by the UUID of a profile gets the interface
name of the parent. Then a profile of osapi on the parent keeps the VLAN.

A port names its bridge or its bond by the interface, or by the UUID of a
profile. On `fedora-1`, with NetworkManager 1.52, a port added with
`master measbr0` keeps the name. It stays attached when a second profile takes
the bridge. A port whose `connection.master` is the UUID of the first profile
becomes disconnected. The provider changes only the profiles of osapi, so it
does not change a port. Thus it refuses a bridge or a bond that an active port
names by the UUID of its base. The error gives the fix:
`nmcli connection modify <port> connection.master <interface>`. The other option
was a change of the profiles of the ports. It was not taken, because they are
not the files of osapi, and a delete would have to put them back.

### Apply and delete

After the write, the provider runs two root calls:

1. `nmcli connection load /etc/NetworkManager/system-connections/osapi-<name>.nmconnection`
2. `nmcli connection up id osapi-<name>`

NetworkManager checks the profile when it loads it. `nmcli connection load`
exits 0 when NetworkManager refuses a keyfile, and prints "Could not load file
<path>" to its standard error. Thus the provider reads that text. When
NetworkManager refuses the profile, the provider puts back the old content of
the file, or removes a new file. The netplan provider does the same when
`netplan generate` refuses a netplan file. The file code of netconfig takes the
program of the family. Thus the pending flow, the put back and the records are
the same on each family. When the last part of an interface goes, the provider
removes the keyfile and loads its path again. NetworkManager then drops the
profile, removes a dummy that the profile made, and connects the interface with
its next profile. The mutex `applying` of the shared netconfig code holds one
change at a time on the host, for each provider.

The provider declares:

| Declaration                                                     | Name                 | Does                                          |
| --------------------------------------------------------------- | -------------------- | --------------------------------------------- |
| `RootOnPlatform(linux, "nmcli", "connection", "load", ...)`     | `load`               | loads one keyfile of osapi                    |
| `RootOnPlatform(linux, "nmcli", "connection", "up", "id", ...)` | `up`                 | activates one profile of osapi                |
| `managedfile.Steps` on `osapi-*.nmconnection`                   | write, remove        | writes and removes a keyfile of osapi         |
| `Privileged("read", ...)` on `osapi-*.nmconnection`             | `read`               | reads a keyfile of osapi, which is 0600       |
| `Privileged("checkpoint-destroy", ...)`, a job ID               | `checkpoint-destroy` | destroys the checkpoint of a confirmed change |
| `RunsOnPlatform(linux, "nmcli")`                                |                      | the agent and the integration test need it    |

The argument of `load` and `up` is a literal and the `interface_name` classes,
as the `ip link delete` call of interface has. `nmcli` is in
`internal/rootpath`, and in the program model of the policy of the agent, with
the system bus of NetworkManager. A call of `nmcli` needs no path of `/etc`: it
talks to NetworkManager on the system bus, and the unit of a call permits
`AF_UNIX`. The agent only reads from NetworkManager, with `nmcli` as its own
user. The broker does each change
([D-Bus and polkit](dbus-and-polkit.md#the-decision)), and `opensuse-1` has no
polkit.

## A change that can cut the host off

On NetworkManager, a pending change uses the rescue of
[pending changes](pending-changes.md), and a checkpoint of NetworkManager. The
checkpoint puts back the addresses, the routes and the DNS of the interface, and
its profile, at a time that NetworkManager keeps. It is the equivalent of
`netplan try`. NetworkManager keeps the checkpoint in memory only. Thus a reboot
or a restart of NetworkManager loses it, and the file copy of the rescue stays
the record that a reboot uses.

| Step                      | What changes on NetworkManager                                                                                                                                                                                                                                                                                                                                                            |
| ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The check of a new config | none: there is no check unit. NetworkManager checks the profile when it loads it.                                                                                                                                                                                                                                                                                                         |
| The rescue unit starts    | Root copies each `osapi-*.nmconnection` file to `before`. Then it calls `CheckpointCreate` for the device of the interface, with no flag and a rollback timeout of the rescue delay plus 30 s. It writes the path of the checkpoint in `/var/lib/osapi/privileged/rescue/<job>/checkpoint`. Then it tells systemd it is ready. A unit that starts again uses the checkpoint of that file. |
| The change                | The provider writes the keyfile, and runs `load` and `up`.                                                                                                                                                                                                                                                                                                                                |
| The confirm               | After it stops the unit, the agent runs the step `checkpoint-destroy` with the job ID. Root reads the path from the directory of the rescue, not from the agent. A checkpoint that NetworkManager does not have is done. A failure leaves `<job>.confirm`, so the next confirm finishes it.                                                                                               |
| The rescue                | Root calls `CheckpointRollback` when the checkpoint exists. Then it puts each file back from `before`, and runs `nmcli connection load` for each. When no checkpoint rolled back, it also runs `nmcli connection up` for each profile of osapi that it put back.                                                                                                                          |
| A reboot                  | `osapi-rescue-boot.service` runs after `network.target`. The checkpoint is gone, so the rescue puts each file back, loads it, and activates it.                                                                                                                                                                                                                                           |

The rescue rolls back at its time, and NetworkManager rolls back 30 s later only
when the rescue did not. Thus the checkpoint is a second rescue for a rescue
unit that does not run. The rescue still puts the files back after a rollback of
the checkpoint. Thus the keyfile on disk has the bytes that the record of osapi
has.

The checkpoint holds only the device of the interface. The owner selected this
on 11 December 2026. A checkpoint of each device also holds `docker0` and `lo`,
and a rollback acts on them too. NetworkManager shows them as connected
externally on `fedora-1` and `opensuse-1`. A checkpoint of each device also
permits only one pending change on the host, because NetworkManager refuses a
second checkpoint of a device without `ALLOW_OVERLAPPING`. With one device, a
pending change holds one interface, as on netplan it holds one file.

The checkpoint has no flag. The rescue removes a new profile of osapi with the
files, so it needs no flag that removes profiles. `DELETE_NEW_CONNECTIONS` can
also remove the profile of a change on a different interface, or of a different
tool. An interface that does not exist yet, such as a new dummy, has no device
for a checkpoint. Its rescue removes the keyfile, and NetworkManager removes the
dummy with the profile.

The rescue takes its commands from the provider of the host. It finds the
provider from `family.Detect`, as the agent does. It does not read the provider
from the snapshot. `internal/networkmanager` is the client of the checkpoints,
over D-Bus.

### A rescue unit that starts again

The template of the rescue unit has `Restart=on-failure`. Thus a rescue that
fails starts again. A second call of `CheckpointCreate` would fail, because
NetworkManager refuses a second checkpoint of the device. Then the start would
fail, and no rescue would run.

Thus the unit calls `CheckpointCreate` only when the directory of the rescue has
no file `checkpoint`, as `keepBefore` copies the config one time only. On a
second start, the unit reads the path from that file. NetworkManager keeps the
checkpoint until the rescue time plus 30 s, so the unit uses it. When
NetworkManager does not have it, because it restarted or rolled back by itself,
the rescue continues with no checkpoint. It then puts each file back, loads it,
and activates it.

The unit never calls `CheckpointCreate` after its first start. The change can
have run, and a new checkpoint would hold the changed state. The unit writes the
file at once after `CheckpointCreate`. If the unit stops between the two, it
stops before it is ready, so the change does not run. A later start fails on the
checkpoint of the device. At its timeout, NetworkManager rolls back to the state
that the host still has.

A rescue that starts again after `CheckpointRollback` finds no checkpoint. Thus
it also activates each profile that it put back. That activates the profile a
second time, and changes no setting.

## What is different on each family

- The three parts of an interface are one keyfile on NetworkManager. Thus a
  pending change of the DNS of `eth0` also holds the routes and the config of
  `eth0` until the confirm. On netplan, each part is a file, and only that part
  waits.
- The profile of osapi takes the base profile one time, at the first write. A
  later change to the base profile, by cloud-init or a person, does not get to
  the interface while osapi has a part of it. On netplan, the definition of
  cloud-init still merges with the files of osapi.
- NetworkManager has one setting for the DNS from DHCPv6 and from router
  advertisements. Thus on NetworkManager, `override_dhcp` also drops the servers
  of the router advertisements. On netplan they stay.
- A delete of the last part removes the profile of osapi. NetworkManager then
  connects the interface with its next profile. When there is none,
  NetworkManager makes its own default profile, with DHCP, as it did on
  `fedora-1` and `opensuse-1`.
- The NetworkManager provider writes an ethernet interface, a dummy, a bridge, a
  bond and a VLAN. It refuses Wi-Fi and a tunnel. The netplan provider writes
  each of them.
- NetworkManager gives systemd-resolved no server of a dummy. Thus on Fedora,
  `dns get` of a dummy shows no server after a write, and the integration
  example uses `NoReadBack`. On `fedora-1`, three dummies each had the server in
  NetworkManager and none in resolved. A real interface gives its servers to
  resolved.

## Reads

The interface, its kind, its addresses, its routes and its resolvers come from
gohai on each family, as today. The profile that is active on an interface, and
its IP config, are the config of NetworkManager. They are not facts of the host,
as the definition of netplan is not. Thus the provider reads them with `nmcli`,
and `get` is `NotAFact`.

On a host with no systemd-resolved, such as `opensuse-1`, `/etc/resolv.conf` has
no resolvers for each interface. NetworkManager gives them to each user:

```sh
nmcli -t -f GENERAL.DEVICE,IP4.DNS,IP6.DNS,IP4.DOMAIN,IP6.DOMAIN device show
```

The `dns` collector of gohai v1.27.0 reads that output when NetworkManager runs
and systemd-resolved does not (osapi-io/gohai#846). Thus
`dns get --interface-name eth0` on `opensuse-1` gives the servers of `eth0`
only, not those of `resolv.conf`. Also `override_dhcp` with an empty list keeps
the servers of that interface only. The collector declares the command. Thus the
policy of the agent lets the agent run `nmcli` and read the properties of
NetworkManager on the system bus.

## Audit and spans

netconfig adds no audit entry. Each write is a request of dns, interface or
route, with its audit entry and its chain. An example chain is
`dns update (changed) → netconfig update (changed) → managedfile update (changed)`.
The confirm, the rollback and the rescue write `pending.confirm`,
`pending.rollback` and `pending.rescue`, as on netplan. A rollback that
NetworkManager does at its timeout is the rollback of the job, and the rescue
reports it as the job's `rolled_back`.

| Operation                          | Span                                               |
| ---------------------------------- | -------------------------------------------------- |
| a method of netconfig              | `behavior.netconfig.<method>`                      |
| `nmcli` as the agent               | `exec nmcli`                                       |
| `load`, `up`                       | `privileged.call`, with `privileged.unit` under it |
| the write, the read, the destroy   | `privileged.step`                                  |
| the write of a keyfile             | `file.write`, with no content                      |
| `CheckpointCreate` in the rescue   | `pending.checkpoint_create`                        |
| `CheckpointRollback` in the rescue | `pending.checkpoint_rollback`                      |
| `CheckpointDestroy` in the step    | `pending.checkpoint_destroy`                       |

A checkpoint span has `osapi.job.id` and the path of the checkpoint. The keyfile
of osapi has no secret, because the provider copies no secret from the base
profile. A test writes a profile and checks that no span and no audit entry has
the content of the keyfile.

## What a user learns without the source

The commands, the API and the SDK of dns, interface and route do not change.
Their methods run on each family, so their reference pages lose the line that
says they run on the Debian family only.

- The `Explain` of each write tells what it writes on each family. It writes a
  netplan file on the Debian family, and the profile `osapi-<name>` of
  NetworkManager on the other families. The reference pages and the catalogs
  that the skills read come from it.
- `osapi dsl behavior get --name netconfig` and
  `osapi dsl behavior privileges get --name netconfig` give its providers, its
  calls and its steps. The reference page of `netconfig` replaces the page of
  `netplan`.
- The feature pages `features/networking/network-management.md` and
  `network-interface-management.md`, and the page of `osapi agent rescue`, tell
  the rescue on each family and the differences above.
- The `build-a-behavior` skill of osapi names `netplan` as an example of an
  internal behavior. It names `netconfig`.

## What the build measured on the lab

osapi-io/osapi#2234 measured these on `fedora-1`, with Fedora 42, NetworkManager
1.52 and SELinux enforcing. `opensuse-1`, with NetworkManager 1.52, gave the
same for the load of a refused keyfile:

- `nmcli connection load` of a refused keyfile exits 0, and prints "Could not
  load file <path>".
- `nmcli connection load` of a removed keyfile drops its profile and its dummy.
  The device goes back to its next profile in 5 s.
- `ethernet.mtu` sets the MTU of a dummy.
- In terse mode, `nmcli -g` and `nmcli -t`, nmcli writes each `:` of a value as
  `\:`. The provider removes the escape from each value.

osapi-io/osapi#2236 checked the kinds on `fedora-1`, with Fedora 42 and
NetworkManager 1.52, on profiles that nmcli made:

- `osapi client node dns update` on a bridge, with a port that names it by name,
  made `osapi-osbr0` active. It had `[bridge]` with `ageing-time=300`,
  `forward-delay=15`, `hello-time=2`, `max-age=20`, `priority=4096` and
  `stp=false`. The port stayed attached.
- On a bond of two dummies, `osapi-osbond0` had `[bond]` with `miimon=100` and
  `mode=active-backup`. The two ports stayed attached.
- On a VLAN with a dummy parent, `osapi-osvp0.7` had `[vlan]` with `id=7` and
  `parent=osvp0`, and came up with its address.
- On a bridge whose port names it by UUID, the write failed with the fix, and
  wrote no keyfile.
- `dns delete` put each interface back on its own profile, with its ports. The
  cleanup left no profile, link, keyfile or failed unit.

On `opensuse-1`, `nmcli connection add` showed the refusal of DNS on a family
that NetworkManager does not configure
([Each field on each family](#each-field-on-each-family)). After `just int`, the
audit log of `fedora-1` has no record of `nmcli`, of NetworkManager or of its
keyfiles.

osapi-io/osapi#2233 measured the checkpoint on a lab VM of Fedora 42, with
NetworkManager 1.52 and a dummy. `CheckpointRollback` put back the address of
the device, the profile and its keyfile, and returned 0 for the device. A second
rollback, and a destroy of the same checkpoint, fail with `InvalidArguments`
"does not exist". An interface with no device gives `UnknownDevice`.

## What this page does not cover

- A host of the other families with no NetworkManager, such as SLES 15 with
  wicked. Its write fails with the error of `nmcli`, and the agent warns at
  start that it has no `nmcli`.
- A host of the Debian family with no netplan, such as one with ifupdown. Its
  write fails as it does now.
- Wi-Fi, 802.1X and tunnels on NetworkManager.
- The D-Bus API of NetworkManager from the agent. The broker does each root
  operation.
