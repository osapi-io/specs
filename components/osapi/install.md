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
`controller.ui.url`. An `https` URL also sets `controller.api.tls.enabled`. The
controller then makes a self-signed certificate that names the host of the URL,
beside its hostname and `localhost`.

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

01. `group create`: `osapi`, `osapi-admin`, `osapi-nats` and `osapi-controller`.
02. `user create`: `osapi`, `osapi-nats` and `osapi-controller`, each a system
    user with no home and no login shell.
03. `directory update`: the state directories of
    [The files of each component](least-privilege.md#the-files-of-each-component),
    with their owner, their group and their mode, such as 2750 for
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
`api` and `nats`. `osapi cluster apply` writes the drop-ins and gives the flag
([The certificates of the API and NATS](reconcilers.md#the-certificates-of-the-api-and-nats)).

`--json` prints the result of the install, with `changed`. `osapi cluster apply`
reads it to tell whether the install changed a host.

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

`osapi install` runs the same privileged steps as the served behavior, in its
own process ([Through the controller](#through-the-controller)).

## A second run

A second run of the install changes only what drifted. Each step is idempotent,
and reports `changed`. The install restarts a component only when its unit, its
config or its binary changed. A new credential or certificate of NATS also
restarts the controller. `--restart` restarts each component. Thus to upgrade a
host, replace the binary and run the install again.

The install keeps the SHA-256 of the binary of each component in
`/var/lib/osapi/osapi.sha256`, one line for each component. The command installs
NATS and the controller in one call and the agent in a second. Thus each call
compares and writes only the sums of its own components. A call writes them
last, after the last restart. A run that fails before its end does not write
them, so the next run still sees a new binary and restarts each component.

The install writes the content of the config file of a component only when the
file is not there. After that, the content is the admin's, and a second run does
not replace an edit, with three exceptions:

- In a config of the agent that the host has, the install sets `agent.labels`
  and `telemetry.tracing` from the input. It removes a key when the input has
  none. Each other key stays, and a config whose labels agree stays byte for
  byte. Thus `osapi cluster apply` gives a host with an agent the labels and the
  tracing of the cluster file. `osapi agent privileged enable` and `disable`
  also run the install, only for the units. That run keeps the config of the
  agent as it is.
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
([The files of each component](least-privilege.md#the-files-of-each-component)).
Thus such an agent cannot connect. The refusal, `ErrConfigNoJoin`, tells the
admin to do one of two things:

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

## Through the controller

osapi-io/osapi#2264 and osapi-io/osapi#2265 built this, for osapi-io/osapi#1954.
The controller runs the install as a job, on a host that has an agent. The owner
decided on 8 December 2026 that it comes before the Cluster reconciler.

- `install` is a served behavior, in the area software. It has `PUT`, `GET` and
  `DELETE` at `/api/node/{hostname}/install`, and the commands
  `osapi client node install update`, `get` and `delete` with `--target`. Each
  write is `.AdminOnly()`.
- Each method runs the chain of the install as root, in one privileged step of
  the broker. `update` runs the step `install`, `get` runs `plan`, and `delete`
  runs `uninstall`. `plan` is a read step, because a read method runs only read
  steps. The owner chose one root-equivalent step on 12 December 2026. Each step
  of the chain writes a file that root starts, so smaller steps add no limit
  ([The trust](#the-trust)).
- Each of the three steps runs each program, and has the capabilities of each
  step and root call of the behaviors of the chain. `install` and `uninstall`
  also write each path. They relax `ProtectSystem`, `ProtectKernelTunables` and
  `NoNewPrivileges`, and are `RootEquivalent()`. `plan` is `Read()`. It writes
  no path, relaxes no setting and is not root-equivalent.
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
object only when it differs. It
[pulls the object](../nats-client/README.md#the-read-of-an-object) 1 MiB at a
time, so an upgrade of many hosts does not fill the memory of NATS.

The agent writes the object at `/var/lib/osapi/agent/osapi.upgrade`. Then the
step `install` reads that file one time through the guard, and checks the
SHA-256 of the bytes as root. It writes the same bytes to `binary`. Thus the
agent cannot change the file between the check and the copy. The binary does not
go in the input of the step: the content field of a step of managedfile holds at
most 48 KiB. The agent removes the file after the step.

An upgrade of the agent restarts the agent that runs the job. Thus the step does
not restart the agent at once when the agent runs the install. It starts a timer
of systemd that restarts `osapi-agent` five seconds later, so that the agent
writes the result of the job first. `osapi install` restarts the agent at once.
The next `install get`, or the next reconcile of the host, reads the version
that the new agent reports.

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
then runs the three steps of `install`
([Enabled behaviors](least-privilege.md#enabled-behaviors)). A taken-over agent
on such a host has root. A host that does not enable it keeps the limits of its
enabled list.

### Audit and spans

The route writes the audit entry of each request. The join string is a
`secret.Value` input, so the entry has it replaced. The job has its chain, with
each root step of the broker
([Root steps in the chain record](least-privilege.md#root-steps-in-the-chain-record)).
The spans are those of a job, of each call of a behavior, and of each request to
the broker
([The spans of the broker](least-privilege.md#the-spans-of-the-broker)). The
install adds no span of its own.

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
keeps no signing key. The owner decided this on 19 December 2026.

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
and `verified`. For these two, the text says `not a verified release`.
`install update` checks no attestation. It takes the SHA-256 that the admin
gives ([The binary of an upgrade](#the-binary-of-an-upgrade)).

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

- Each file, unit and sandbox that the install writes:
  [Least privilege](least-privilege.md).
- The join of an agent: [Agent join](agent-join.md), also
  [with no SSH](agent-join.md#join-a-machine-with-no-ssh).
- A deb or an rpm package. osapi has none.
- The exchange between NATS and a controller on two hosts:
  [NATS and the controller on two hosts](reconcilers.md#nats-and-the-controller-on-two-hosts).
