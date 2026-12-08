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
sudo osapi install --nats --url <host>               # only NATS, and print a NATS join string
sudo osapi install --controller --url <url> --nats-join - < nats.txt  # only the controller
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
beside its hostname and `localhost`. The host of the URL, on port 4222, is also
where an agent reaches NATS with TLS: the install writes it as
`controller.join.url`, which each join string carries, and as `nats.server.url`.
Health shows the URLs, and the install prints the URL of the UI at the end, with
the command that makes the first admin token. `--url` with `--agent` refuses: an
agent has no UI.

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
    waits up to a minute for the files that NATS makes at its first start: the
    certificate of its TLS, and in operator mode the credentials of the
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

With `--agent`, the chain does only the steps of the agent: the groups `osapi`
and `osapi-admin`, the user `osapi`, its directories, its config with the join
string of `--join`, the range of ping and the units. `--privileged` names the
behaviors of the enabled list, and `--labels` gives the labels of the host.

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

## NATS and the controller on different hosts

`--nats` installs only NATS, and `--controller` only the controller. The two
hosts then do not share the files that NATS makes. Thus NATS gives the
controller its files over NATS, one time.

`sudo osapi install --nats --url <host>` does steps 01 to 05 for NATS. `--url`
is the host where the controller and the agents reach NATS, such as
`nats.example.com`. It is the host of the NATS certificate, and the URL of NATS
in the join string. Then the command makes a handoff and prints a NATS join
string:

```text
osapi-nats://nats.example.com:4222?fp=SHA256:<hex>&creds=<base64>&token=<token>
```

- `fp` is the SHA-256 fingerprint of the certificate of NATS, as in the join
  string of an agent. The controller pins it for the handoff.
- `creds` is a bootstrap user, signed with the account key. Its JWT expires in
  10 minutes. It can publish only the handoff request,
  `<namespace>.install.handoff`, and subscribe only to its own inbox.
- `token` is 32 random bytes. NATS keeps only its SHA-256 and the time it
  expires, in `nats-auth/handoff`, which only `osapi-nats` reads.

The NATS process answers the handoff request. It compares the SHA-256 of the
token with `nats-auth/handoff`, and before the reply it removes the file. Thus a
second request, and a request after 10 minutes, gets a refusal. The reply has
the files of
[What the controller takes from NATS](least-privilege.md#what-the-controller-takes-from-nats),
and the certificate of NATS. The reply is sealed with AES-256-GCM and a key that
HKDF makes from the token. NATS sends a reply to an inbox, so a client that can
read other inboxes sees only the sealed reply. A host that runs NATS with static
users, or with a `resolver_file` of its own, has no handoff: the install of NATS
refuses `--nats` there, and the admin gives the controller its auth in its
config.

`sudo osapi install --controller --url <url> --nats-join -` reads the NATS join
string from standard input, as `--join` does. It connects to NATS with the
bootstrap user, pins the certificate, sends the token and opens the reply. It
writes the files into `/var/lib/osapi/controller/nats-auth`, with the owner, the
group and the mode of the copy on one host, and the certificate of NATS as
`nats.crt` beside them. The new config of the controller gets the host of NATS
as `controller.nats.host`, TLS with that certificate as
`controller.nats.tls.ca_file`, and the URL of NATS as `controller.join.url`.
Then it does steps 07 and 08, and prints the join string of the agent. An agent
host then runs `osapi install --agent --join -`. A controller host with the
files of the controller refuses `--nats-join`, and names the directory. To join
again, run `osapi uninstall --purge` first.

The controller rotates the certificate of NATS by a write in the directory of
NATS on the same host. On a different host it cannot. Thus a controller with no
NATS on its host refuses `osapi client pki nats rotate`, and says why. Rotation
over NATS is osapi-io/osapi#2105.

## In the process, with no broker

Each command refuses a user that is not root. At install time no NATS,
controller or broker runs. Thus the command builds a `host.Host` with no `Root`,
so each root call runs in the process of the command. Its `Escalator` is
`privileged.Local`, which runs each privileged step in that process as the
broker runs it in its own: the input goes through JSON, the step makes its
checks, and its filesystem writes only the paths that the step declares. A host
with no `Escalator` refuses each privileged step, such as `group create`. A
person ran the command with sudo, so the process is root. The state of each
managed file goes in the local state of `internal/provider/localstate`, under
`/var/lib/osapi/state`, in place of the bucket in NATS. The content of each file
and unit goes in the request, in place of an object of the object store. After
the install, the agent sends each root operation through the broker.

`behavior.Local()` marks the `install` behavior. The `internal` rule then
accepts a behavior that no other behavior requires: a local command runs it. The
API does not serve it. A later change can serve it, to install and upgrade the
agents of a fleet (osapi-io/osapi#1954).

## A second run

A second run of the install changes only what drifted. Each step is idempotent,
and reports `changed`. The install restarts a component only when its unit, its
config or its binary changed. `--restart` restarts each component. Thus to
upgrade a host, replace the binary and run the install again. The install keeps
the SHA-256 of the binary of each component in `/var/lib/osapi/osapi.sha256`,
one line for each component. The command installs NATS and the controller in one
call and the agent in a second, so each call compares and writes only the sums
of its own components. A call writes them last, after the last restart. A run
that fails before its end does not write them, so the next run still sees a new
binary and restarts each component.

The install writes the content of the config file of a component only when the
file is not there. After that, the content is the admin's, and a second run does
not replace an edit. Each run sets the owner and the mode of each config, also
of a config that the host had before the install: a service cannot read a config
that root owns with mode 0600, and restarts each 5 seconds. `--join` on a host
that has the config of the agent refuses, and names the file. `--join` is a
secret flag: `--join -` reads the join string from standard input
(osapi-io/osapi#1947). The install refuses a join string in the flag, because
the process list shows it to each user. It also refuses a vault reference,
because the host has no vault before the install. To join again, remove the
config, or run `osapi uninstall --purge` first.

`--dry-run` calls the `get` method of the behavior. It reads each step that
`update` takes, in the same order: the enabled list of the broker, the copies of
the NATS credentials, the rescue units, the socket of the broker, each unit, the
restarts, and the owner and the mode of each file (osapi-io/osapi#2044). It
prints each step that the install would change. It changes nothing.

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
- NATS on a host that osapi did not install: the admin gives the controller its
  auth in its config.
