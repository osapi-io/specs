# Install osapi on a host

`osapi install` installs osapi on a Linux host with systemd, as services, with
one command. On a host that runs each component, the only input is `--url`, the
URL where a person reaches the controller. `osapi uninstall` removes it. Both
run the `install` behavior in the process of the command. The behavior is a
chain of the behaviors that osapi has: `group`, `user`, `directory`, `file`,
`service` and `sysctl`. osapi has no installer script.

```bash
sudo osapi install --url <url>                       # NATS, the controller and the agent
sudo osapi install --agent --join - < join.txt       # only an agent, which joins a controller
sudo osapi install --url <url> --dry-run             # what the install changes, and no change
sudo osapi install --url <url> --restart             # also restart each component
sudo osapi uninstall                                 # stop and remove each component
sudo osapi uninstall --purge                         # also remove the configs and the state
```

Without `--agent`, the install requires `--url`, such as
`https://ops.example.com`. With no `--url` it refuses, and names the flag. The
new config of the controller gets the URL as `controller.api.url` and
`controller.ui.url`. An `https` URL also sets `controller.api.tls.enabled`. The
controller then makes a self-signed certificate that names the host of the URL,
beside its hostname and `localhost`.

The host of the URL, on port 4222, is also where an agent reaches NATS with TLS.
The install writes it as `controller.join.url`, which each join string carries,
and as `nats.server.url`. Health shows the URLs, and the install prints the URL
of the UI at the end, with the command that makes the first admin token. `--url`
with `--agent` refuses: an agent has no UI.

## The chain

The install makes each component in this order. Each step is a call of a
behavior through `behavior.Call`. Thus the chain record has each step, and each
step has the checks and the tests of its behavior.

01. `group create`: `osapi`, `osapi-admin`, `osapi-nats` and `osapi-controller`.
02. `user create`: `osapi`, `osapi-nats` and `osapi-controller`, each a system
    user with no home and no login shell.
03. `directory update`: the state directories of
    [The files of each component](least-privilege.md#the-files-of-each-component),
    with their owner, their group and their mode, such as 2770 for
    `/var/lib/osapi/nats/pki/tls`.
04. `file update`: the config file of each component, only when it is not there,
    and the enabled list of the broker.
05. `service create`: the unit of NATS, then `service start`. The install then
    waits up to a minute for the files that NATS makes at its first start. These
    are the certificate of its TLS, and in operator mode the credentials of the
    controller in `nats-auth`. It reads `/etc/osapi/nats.yaml` to know which: a
    config with static users or a certificate of its own makes fewer.
06. `file update`: the copy of the NATS files that the controller uses
    ([What the controller takes from NATS](least-privilege.md#what-the-controller-takes-from-nats)).
07. `service create` and `service start`: the controller.
08. The join string of the agent. The command makes a join token with 1 use that
    expires in 10 minutes, with the code of `osapi controller join token create`
    and `/etc/osapi/controller.yaml`. It tries again for up to a minute, until
    the controller made the bucket of the tokens. It puts the join string in the
    config of the agent. Thus a host that runs each component needs no input. A
    host that has the config of the agent gets no token.
09. `sysctl create`: the range of ping, when the range does not hold the group
    of `osapi` ([Capabilities](least-privilege.md#capabilities)).
10. `service create`: the socket and the service of the root broker, the units
    of the rescue, and the unit of the agent. Then `service enable` and
    `service start` on `osapi-privileged.socket`, so that it listens before the
    agent starts and after each boot. Then `service start` on the agent.

With `--agent`, the chain does only the steps of the agent:

- the groups `osapi` and `osapi-admin`
- the user `osapi`
- its directories
- its config with the join string of `--join`
- the range of ping
- the units

`--privileged` names the behaviors of the enabled list, and `--labels` gives the
labels of the host.

`osapi uninstall` calls the `delete` method of the behavior for each component,
the agent first. A unit that the host does not have is not an error. It stops
each unit and removes it, and removes the range of ping. With `--purge` it also
removes the config files, the enabled list and the state directories of each
component, `/var/lib/osapi/privileged` and `/etc/osapi/privileged` too. A purge
of each component then removes all of `/var/lib/osapi`, the local state
included. Thus the host is new to osapi. The install sets the owner of each
config, also of a config that the host had before it, so the purge removes that
config too. It does not remove the users and the groups. A file that a user owns
can stay on the host, and a new user with the same ID would get it.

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

`behavior.Local()` marks the `install` behavior. The `internal` rule then
accepts a behavior that no other behavior requires: a local command runs it. The
API does not serve it yet. [Through the controller](#through-the-controller) is
the design that serves it.

## A second run

A second run of the install changes only what drifted. Each step is idempotent,
and reports `changed`. The install restarts a component only when its unit, its
config or its binary changed. `--restart` restarts each component. Thus to
upgrade a host, replace the binary and run the install again.

The install keeps the SHA-256 of the binary of each component in
`/var/lib/osapi/osapi.sha256`, one line for each component. The command installs
NATS and the controller in one call and the agent in a second. Thus each call
compares and writes only the sums of its own components. A call writes them
last, after the last restart. A run that fails before its end does not write
them, so the next run still sees a new binary and restarts each component.

The install writes the content of the config file of a component only when the
file is not there. After that, the content is the admin's, and a second run does
not replace an edit. Each run sets the owner and the mode of each config, also
of a config that the host had before the install. A service cannot read a config
that root owns with mode 0600, and restarts each 5 seconds.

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
  `ca_file`, and `nats.server.tls.cert_file` is empty

The agent runs as `osapi`, and it cannot read `nats-auth` or `tls`
([The files of each component](least-privilege.md#the-files-of-each-component)).
Thus such an agent cannot connect. The refusal, `ErrConfigNoJoin`, tells the
admin to do one of two things:

- set `agent.join` to a NATS join string of `osapi controller join token create`
- give the agent a `ca_file` and an auth of its own that it can read

The install never writes such a config. For an agent with no config, `--join` is
a NATS join string. The install refuses a different join string, such as the
`osapi://` string that `osapi controller join token create --transport https`
prints, with `ErrJoinNotNATS` (osapi-io/osapi#2199).

`--dry-run` calls the `get` method of the behavior. It reads each step that
`update` takes, in the same order (osapi-io/osapi#2044):

- the enabled list of the broker
- the copies of the NATS credentials
- the rescue units
- the socket of the broker
- each unit
- the restarts
- the owner and the mode of each file

It prints each step that the install would change. It changes nothing.

## Through the controller

osapi-io/osapi#1954 builds this. It is not built. The controller runs the
install as a job, on a host that has an agent. The owner decided on 8 December
2026 that it comes before the Cluster reconciler, as the base of the install on
two hosts (osapi-io/osapi#1991).

- `install` becomes a served behavior. It loses `behavior.Local`, and gets a
  route and the commands `osapi client node install get`, `update` and `delete`
  with `--target`. Each write stays `.AdminOnly()`.
- The agent runs it as it runs each behavior. Each root operation of the chain
  goes through the broker. It is a privileged step or a declared call of
  `group`, `user`, `directory`, `file`, `service` or `sysctl`. `semodule` and
  `apparmor_parser` run in the process of the command today, through
  `RunsIfPresent`. They become declared calls.
- It adds a role, `nats` or `controller`, to a host that runs an agent, and it
  upgrades the components of a host. It cannot put the first agent on a host,
  because a host with no agent has no path for a job. That agent comes from
  `sudo osapi install --agent`, or from
  [`osapi cluster apply`](reconcilers.md#osapi-cluster-apply) over SSH.
- A new controller host gets the NATS credentials and the keys that it needs in
  the request. The controller seals them to the key of the agent of the host, as
  it seals the secrets of a job ([Secrets](secrets.md)). The work of
  osapi-io/osapi#1991 builds that part.

A topology file that osapi-orchestrator runs is not part of the design. The
owner decided on 8 December 2026 that the Cluster reconciler places NATS and the
controller (osapi-io/osapi#1991), so the Cluster spec is the topology.

### The binary of an upgrade

The install runs the binary at `binary`, and today a person puts it there.
Through the controller, the binary comes from the object store.
`osapi client file upload` stores it, and the request names the object and its
SHA-256. The agent reads the object over NATS, because an agent reaches NATS and
nothing else ([Agent join](agent-join.md#why-nats-is-the-transport)).

The agent writes the binary under its own state directory. Then a privileged
step opens that file through the guard, checks its SHA-256 as root, and copies
it to `binary` from the same descriptor. Thus the agent cannot change the file
between the check and the copy. The binary does not go in the input of the step:
the content field of a step of managedfile holds at most 48 KiB.

An upgrade of the agent restarts the agent that runs the job. Thus the agent
writes the result of the job first, and then asks the broker to restart its own
unit. The next `install get`, or the next reconcile of the host, reads the
version that the new agent reports.

### The trust

Each step of the install writes a unit, a config or a binary of a service that
root starts. Thus the behavior is `RootEquivalent()`, and its docs page says so.
A host takes part in the install through the controller only when it enables the
behavior, with `sudo osapi agent privileged enable --name install`. The broker
then runs the steps that `install` declares or names with `UsesSteps`
([Enabled behaviors](least-privilege.md#enabled-behaviors)). A taken-over agent
on such a host has root. A host that does not enable it keeps the limits of its
enabled list.

### Audit and spans

The route writes the audit entry of each request. The join string and the sealed
credentials are `secret.Value` inputs, so the entry has them replaced. The job
has its chain, with each root step of the broker
([Root steps in the chain record](least-privilege.md#root-steps-in-the-chain-record)).
The spans are those of a job, of each call of a behavior, and of each request to
the broker
([The spans of the broker](least-privilege.md#the-spans-of-the-broker)). The
design adds no span of its own.

### What a user learns without the source

`osapi client node install get`, `update` and `delete` come from the definition,
as the commands of each served behavior do. Their CLI pages and their API pages
come from the same definition ([Behaviors](behaviors.md)). The `osapi` skill
names the commands in `references/behaviors.md`, with their `--json` use and a
link to the docs page of the behavior. That page says that the behavior is
`RootEquivalent()`, and that a host enables it with
`osapi agent privileged enable --name install`.

## Platforms

The install runs on each Linux family with systemd: the Debian family, Fedora,
RHEL and SUSE. On macOS it refuses, and names the platform. On macOS, the
controller and the NATS server start as a plain process, and osapi installs no
service there. The hub of [the lab](../osapi-lab/README.md) is a Mac, so it
keeps its launchd agents.

## What this page does not cover

- Each file, unit and sandbox that the install writes:
  [Least privilege](least-privilege.md).
- The join of an agent: [Agent join](agent-join.md).
- An install on a host that runs NATS on a different host. The install of the
  controller reads files that NATS makes on the same host.
