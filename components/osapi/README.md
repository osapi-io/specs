# osapi

osapi is a control plane for a Linux fleet. A cluster file names each host, its
roles, its labels and its config, and [reconcilers](reconcilers.md) keep each
host at that state. Each change that a request makes to a host is a typed
operation over a message bus. `osapi cluster apply` installs and updates osapi
over SSH. You do not log in and edit files. Almost each constraint below comes
from the need to do this on a fleet, not on one machine.

osapi ships two parts together: a **controller** with a REST API, and an
**agent** on each managed host. `cmd/` has the two entry points, and `main.go`
selects between them.

The agent and its root broker run on Linux only. osapi installs a service only
with systemd. The release also builds the binary for macOS, because the CLI
client manages no host. The controller and the NATS server of that build also
start on macOS, as a plain process. osapi installs no service for them there.
`osapi install` installs each component on a Linux host
([Install osapi on a host](install.md)). The agent refuses to start on a host
that is not Linux, because each provider reads and writes a Linux host. It also
refuses a Linux family
[that osapi does not support](behaviors.md#how-a-behavior-is-served).

**osapi queues work for a host. It does not call the host.** The controller runs
nothing itself. A request becomes a job. An agent takes the job, and a provider
does the work on the machine. These properties come from that decision:

- at-least-once delivery
- the idempotency that each provider must have
- two independent timeouts
- a result for each host

```
CLI → SDK → REST API → job client → NATS → agent → provider
```

There are three kinds of consumer:

- an operator, through the CLI
- a program, through the Go SDK at `pkg/sdk/client`
- [osapi-orchestrator](../osapi-orchestrator/README.md), through the same SDK

## The six layers

Each layer does one thing. The boundaries keep the code of a domain in its
layers.

| Layer           | Does                                         | Lives in                   |
| --------------- | -------------------------------------------- | -------------------------- |
| CLI             | parses flags, prints results                 | `cmd/`                     |
| REST API        | validates input, delegates to the job client | `internal/controller/api/` |
| Job system      | carries work to a host and answers back      | `internal/job/`            |
| Provider        | does the work, on the agent                  | `internal/provider/`       |
| Agent lifecycle | registers providers, dispatches to them      | `internal/agent/`          |
| Configuration   | resolved once, at startup                    | `internal/config/`         |

A handler validates and gives the work to the job client. It never touches the
operating system.

## Read about it

| Subject                                                | What it answers                                                                                                                                                                                                                        |
| ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [The principles of osapi](principles.md)               | What osapi is, systemd as its runtime, the fleet and the attackers, the use cases that a design serves, and the rules that each design keeps                                                                                           |
| [The message bus](transport.md)                        | What NATS carries, its namespaces, the three things that osapi cannot control, the server that each process is on, and a cluster that an admin runs                                                                                    |
| [The job system](job-system.md)                        | How work gets to a host, what is guaranteed, the three limits, the five statuses, and one request from start to end                                                                                                                    |
| [Providers](providers.md)                              | How the work occurs on the machine, the idempotency rule, the four patterns                                                                                                                                                            |
| [Behaviors](behaviors.md)                              | A typed definition that the routes, permissions, CLI commands and schemas come from, and the rules that `behavior validate` checks                                                                                                     |
| [Built-in behaviors](built-in-behaviors.md)            | Why each behavior that osapi ships reads and writes as it does, and what tests on real hosts found                                                                                                                                     |
| [Pending changes](pending-changes.md)                  | Why a change that can cut a host off is pending, who confirms it, and how the rescue on the host rolls it back                                                                                                                         |
| [The network config of a host](network-config.md)      | A design: one internal behavior that writes the config of an interface with netplan on the Debian family and NetworkManager on the others, and its rollback on each                                                                    |
| [Agent skills](agent-skills.md)                        | The skill in the binary, what it tells an agent, how `osapi skill install` installs and updates it, and what measures its cost and its triggers                                                                                        |
| [The MCP server](mcp.md)                               | Each method of a served behavior as an MCP tool on the controller, the resources, and the audit entry and the spans of a call                                                                                                          |
| [Admission](admission.md)                              | Which machines can join, the four states, and why admit needs the fingerprint from the machine                                                                                                                                         |
| [Agent identity](agent-identity.md)                    | Enrollment, signatures, rotation, and why targeting needs verification                                                                                                                                                                 |
| [Agent join](agent-join.md)                            | A plan: an agent joins over HTTPS with a token, and gets its config and its own NATS credentials from the controller                                                                                                                   |
| [The embedded UI](ui.md)                               | The dashboard in the binary, its design system, and what it does not verify                                                                                                                                                            |
| [The timeline](timeline.md)                            | What happened on the fleet, or to one thing, from which records, and who sees each kind                                                                                                                                                |
| [The Go SDK](sdk.md)                                   | How the typed services are generated from the spec, where each name comes from, and what is still written by hand                                                                                                                      |
| [The API conventions](api.md)                          | Status codes, the error body, the shape of a list, names, and the test that holds each operation to them                                                                                                                               |
| [The docs site](docs-site.md)                          | What the sections of the docs site hold, and which pages are generated from the binary: each reference page is the output of a command                                                                                                 |
| [The CLI](cli.md)                                      | A thin shell over the SDK: one command per endpoint, two inherited flags, command and flag names, shared renderers, and the output style                                                                                               |
| [Running commands](exec.md)                            | The five ways to run a command, why ten minutes is a maximum, and where a secret goes                                                                                                                                                  |
| [Permissions](permissions.md)                          | The permissions, the six built-in roles, and why a direct permission replaces them                                                                                                                                                     |
| [The audit trail](audit.md)                            | What osapi records, why redaction is a denylist, and what a read does not record                                                                                                                                                       |
| [Configuration](configuration.md)                      | Where a value comes from, and how secrets stay out of the log                                                                                                                                                                          |
| [The crypto of each process](crypto.md)                | What each process reports about its crypto, where each fact comes from, and the test that keeps `only_mode` true                                                                                                                       |
| [Observability](observability.md)                      | Tracing across the queue, metrics on their own port, conditions                                                                                                                                                                        |
| [Endpoints](endpoints.md)                              | The controller's own operations defined in Go, the full spec and CLI generated from them, and the tests that hold them to the hand-written spec; the first step is built                                                               |
| [Commands](commands.md)                                | Each command of the binary from a definition, in the layer that endpoints and behaviors embed, with its own spec and validate                                                                                                          |
| [Integration tests](integration-tests.md)              | What full integration coverage is, the gate of each kind, and the runs of CI and the lab                                                                                                                                               |
| [The parts of a DSL](dsls.md)                          | What each DSL shares: spec, checks, typed values, tag keys, permissions, generation, docs and skill, and the tests that hold them                                                                                                      |
| [The extension kit](extension-kit.md)                  | What `pkg/sdk/extension` has, how it forwards to the internal DSLs, the test kit, a name with a dot, and the catalog of `osapi sdk`                                                                                                    |
| [Extensions](extensions.md)                            | A design: an extension module with behaviors, endpoint groups or gohai collectors, the public packages, the checks of a fleet, and the order of the work                                                                               |
| [The builds of the fleet](build-signatures.md)         | The build key of each controller, the signature of a build, and the checks of an agent upgrade, `osapi install` and `osapi cluster apply`                                                                                              |
| [osapi xbuild](xbuild.md)                              | How a custom binary compiles extensions in: the builder of gohai, the flags of a release, the UI of the release, the version, and the hosts                                                                                            |
| [Secrets](secrets.md)                                  | A plan: one `secret://` reference in each DSL, the `secret` endpoint group, vaults that an extension can add, and values sealed to the agent that uses them                                                                            |
| [Vaults](vaults.md)                                    | The store of secrets on the controller: the interface, the registry of types, the `nats` type, its key and its rotation                                                                                                                |
| [Install osapi on a host](install.md)                  | `osapi install` and `osapi uninstall`: the chain of behaviors that installs each component as a service, what it puts on a host, the user of each component, what a second run changes, the check of a release, and the install script |
| [Privileges](privileges.md)                            | What the agent can do as root: the attackers, the enabled list, the declared calls and the privileged steps, the capabilities, and the rule and the checks for them                                                                    |
| [The signer](signer.md)                                | The process that holds the controller key, the build key and the vault keys: its unit, its socket, its refusals, the move at an upgrade                                                                                                |
| [The root broker](root-broker.md)                      | The root process that runs each call and step for the agent: its socket, its checks, its record and spans, and the sandbox of each unit                                                                                                |
| [The security policy of the agent](security-policy.md) | The SELinux module and the AppArmor profile that osapi loads, one model for both, and how a person finds a declaration that is not there                                                                                               |
| [D-Bus and polkit](dbus-and-polkit.md)                 | Why the broker talks to systemd over D-Bus, and which root operations a system D-Bus service with polkit can do instead of the broker                                                                                                  |
| [Reconcilers](reconcilers.md)                          | The loops of the controller that make the observed state equal the desired state: the framework, the reconciler DSL, Cluster, and how `osapi install` runs it                                                                          |
| [High availability](high-availability.md)              | A design: each controller serves the API and does reconcile work at the same time, on one NATS server or a NATS cluster, the two layers of high availability, and the order of the build                                               |
| [Workflows](workflows.md)                              | A proposal: named, ordered behavior calls in a file, checked against the registry, and run again with the same result                                                                                                                  |

## Where it sits

It imports [nats-client](../nats-client/README.md) for the client side of the
bus, and [nats-server](../nats-server/README.md) for the embedded server.
[osapi-orchestrator](../osapi-orchestrator/README.md) imports osapi.

A change to either NATS repository can break the transport of osapi. A change to
the SDK API of osapi breaks the orchestrator. But the orchestrator pins a
released tag, so it does not break until somebody updates the pin. Merge a
rename and its pin update together.

Its build gets [osapi-justfiles](../osapi-justfiles/README.md) through a
justfile recipe, from `main`. No `go.mod` shows that connection.

[The architecture of the system](../../ARCHITECTURE.md) shows the full
organization.

## How big it is

There are 24 API domains in 6 provider categories, and 1,814 Go files that are
not tests.

## Known limitations

**`sdk/guidelines.md` still has some contributor knowledge on a site for
operators.** This page states its rules, and that page shows them with examples.
That is correct. But it also has the package structure and the response pattern.
This page has no copy of them, and no feature is open for them.

**The orchestrator pins a tag of osapi.** A rename here passes, and breaks the
orchestrator at the next pin update.

**The `osapi-justfiles` fetch has no pin.** Each `just fetch` gets the latest
commit of `main`, and writes it to `.just/remote/VERSION`. Thus a build records
the version that it used, but you cannot select a version.
[Known limitations](../osapi-justfiles/README.md#known-limitations) of
osapi-justfiles has the details.

## Not covered here

How one provider or domain works. There are 24 domains and 6 provider
categories. The subject documents above have the contract that they share.

The full command set of the CLI. osapi generates one reference page for each
command under `usage/cli`, from the commands, where an operator reads them.

The test conventions of osapi. They are in its own `CONTRIBUTING.md`.

______________________________________________________________________

Written from the osapi repository.
