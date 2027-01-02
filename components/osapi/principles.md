# The principles of osapi

This page is the frame of each design of osapi. It tells what osapi is, the use
cases that a design serves, the rules that each design keeps, and the target of
the refactor. Read it before you design or change a part of osapi.
[Design](../../CONSTITUTION.md#design) in the constitution has the rules that
apply to each repository.

## What osapi is

osapi is a system controller for a Linux fleet. It is not a container
orchestrator. Its control plane holds three things: the desired state of each
host, the workloads of the hosts and the one-time operations on them.

osapi takes a mechanism from Kubernetes, Nomad or swamp when the mechanism fits
a system controller. It does not copy a mechanism only because one of these
tools has it.

## systemd is the runtime

systemd is the core runtime of each host. When osapi gives a workload a limit, a
sandbox, a timer or a credential, it sets a property of the unit. Then systemd
applies it: the CPU sets and the CPU weights, the memory, the IO, the QoS and
the sandbox. The code of osapi does not write cgroups or namespaces.

Each workload runs outside `osapi.slice`. The limits of a workload are the
properties of its Unit
([ADR 0089](../../adr/0089-a-unit-carries-what-systemd-does.md)).

A container runs only as a systemd unit. The `docker` behavior is the one
exception today. It runs a container through the Docker CLI, with no unit.

## The fleet and the attackers

A design works on a fleet of up to 10,000 hosts.

osapi manages only Linux hosts. The agent refuses to start on a host that is not
Linux ([osapi](README.md)). A design adds no provider for a different operating
system.

A design tells what each of these four attackers can do to it, and what stops
each one:

- a hacked agent: code that runs as the user of the agent on one host
- a network attacker, who can read and change the traffic between the hosts
- a bad job or a bad behavior, which does harm to a host by error or by intent
- a hacked controller

Today each agent trusts the controller. Thus a design that limits a hacked
controller adds a new control.
[Who the design protects against](privileges.md#who-the-design-protects-against)
tells what the agent and the root broker promise to a job sender and to a hacked
agent.

## The use cases

A design names the use cases that it serves from this list, and its integration
tests cover them ([Integration tests](integration-tests.md)).

01. Install a fleet from one cluster file: one host or many, with or without
    high availability.
02. Add, remove and replace a host. Drain a host.
03. Declare the config of the hosts that have a label, and see the drift.
04. Run a system service with limits on CPU, memory and IO, with its secrets and
    with a health check.
05. Apply a change in batches, with a canary first, and roll it back.
06. Run an operation on a set of hosts, and see the result of each host.
07. Schedule work that occurs again, at a calendar time or at an interval.
08. Upgrade osapi on the fleet with no outage.
09. Continue after the loss of a controller or of a NATS server. Restore the
    fleet after a total loss.
10. Rotate the keys and the certificates.
11. Add the kind, the controller, the workflow or the API of a team, through an
    extension.
12. Tell who changed what, and when. Tell why a host is in its state.
13. An AI agent does each of these through the same API, CLI and skills as a
    person.

## The rules that stay

Each design keeps these rules. Each rule has its page or its ADR.

- Each release is compatible with the last minor release. A form that a change
  removes or renames continues to work, with a warning, for one minor release. A
  controller works with the agents of the last minor release. Stored state moves
  only through a migration
  ([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).
- The apply of the cluster file is the contract: `osapi cluster apply` today,
  and `osapi apply -f` in the target. Each option that osapi supports works
  through it. It refuses only a change that no reconciler and no SSH step can
  do, and then it gives the steps for a person
  ([ADR 0098](../../adr/0098-one-verb-set-over-one-manifest-format.md)).
- Each default is the default of a cobra flag, and the flag binds to its key in
  viper. The code has no other default
  ([ADR 0048](../../adr/0048-defaults-in-flags.md)).
- The CLI and the UI show the same data. The API computes each value that a
  person reads ([The CLI](cli.md#output-comes-from-the-output-type)).
- The list of what happened is the timeline, in the UI, the CLI, the API and the
  docs. An entry of the timeline is an event ([The timeline](timeline.md)).
- Each action of the agent is confined. Each root call, each privileged step and
  each chain runs under an SELinux domain and an AppArmor profile of osapi
  ([ADR 0066](../../adr/0066-each-root-call-and-step-is-confined.md)).
- The audit entry and the spans are part of each design
  ([Audit and telemetry](../../CONSTITUTION.md#audit-and-telemetry-are-part-of-the-design)).
- gohai and osapi keep the same rules for the command line, the disclosure, the
  extensions and the skills
  ([The command line of gohai and osapi](../../ARCHITECTURE.md#the-command-line-of-gohai-and-osapi)).
- New work goes into the refactor of
  [osapi-io/osapi#2526](https://github.com/osapi-io/osapi/issues/2526). No
  feature starts outside it.

## The target of the refactor

osapi-io/osapi#2526 is the one refactor of osapi, released as v0.5.0
([ADR 0099](../../adr/0099-one-release-v0-5-0.md)). This section is its target.
The pages of the built parts describe osapi today, and they change with the
phase that builds each part.

### The principles of the target

01. One object model. Each stored thing has the same metadata, spec and status.
    A subsystem adds fields, not a shape
    ([ADR 0083](../../adr/0083-each-stored-thing-is-an-object.md)).
02. Declare, then converge. A person or `osapi apply` writes a spec. A
    reconciler compares it with the status, and acts. Only the bootstrap is
    imperative.
03. The agent plans, and the controller decides. The agent computes what changes
    on its host.
04. No value holds a fleet. No record, message or audit entry grows with the
    fleet. Each read of the fleet comes from one index that a watch feeds.
05. systemd is the runtime ([systemd is the runtime](#systemd-is-the-runtime)).
06. One way for each thing. osapi has one join path, one timeline shape, one
    verb set and one expression language, CEL. It also has one manifest format,
    one rollout, one retry policy and one state set.
07. One catalog. It generates the API, the CLI, the SDK and the UI. It also
    generates the MCP tools, the skills, the docs and the MAC policy
    ([ADR 0085](../../adr/0085-one-kind-definition.md)).
08. The root side checks, not the agent. A check that protects root runs on the
    root side.
09. Nothing is trusted that does not need the trust. The agent is not root, and
    each call is confined. The key of a person limits the controller
    ([ADR 0094](../../adr/0094-a-root-key-signs-members-and-policy.md)).
10. A release is compatible with the last minor release
    ([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).

[GLOSSARY.md](../../GLOSSARY.md) has the one word for each concept of the
target.

### What a person does

osapi is simple to install and to operate. A person meets one binary, one
cluster file, one keys directory, and SSH to the hosts for the first install.
The leases, the slices, the epochs and the member list are inside, with
defaults. A person never sets them.

```yaml
# prod.yaml: the whole cluster
kind: Cluster
metadata: {name: prod}
spec:
  version: v0.5.0
  controllers: [ctl-1, ctl-2, ctl-3]   # one or more
  nats: {servers: [ctl-1, ctl-2, ctl-3]}   # or {external: nats://...}
  hosts:
    - {address: "web-[1:20].example.com", labels: {tier: front}}
    - {address: "db-[1:3].example.com", labels: {tier: db}}
```

| To                                                       | A person runs                                                                                                                                                    |
| -------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| install the cluster                                      | `osapi apply -f prod.yaml`. It installs over SSH, makes `prod.keys/` with the root, recovery and operator keys, and prints the URL of the UI and a sign-in token |
| add or remove hosts, add controllers, change the version | edit `prod.yaml`, then `osapi apply -f prod.yaml`                                                                                                                |
| declare the state of hosts                               | `osapi apply -f motd.yaml`, a File with a selector, and the same for packages, users and units                                                                   |
| see the fleet                                            | `osapi get hosts`, `osapi describe host web-1`, `osapi timeline`                                                                                                 |
| run something one time                                   | `osapi run reboot --selector tier=front`, in batches under the disruption budget                                                                                 |
| see what an apply changes                                | `osapi plan -f prod.yaml`                                                                                                                                        |
| recover from a total loss                                | `osapi snapshot restore`                                                                                                                                         |

Two things are new for a person. The keys directory must stay safe, and a
dangerous operation needs an approval. Each other thing needs fewer commands:
285 commands become about 55, and 7 forms of desired state become one file
format ([ADR 0098](../../adr/0098-one-verb-set-over-one-manifest-format.md)).

This table is the test of each design of the target. A design that makes the
table longer is wrong.

### What each system taught

osapi takes a mechanism only where it fits a system controller.

Kubernetes:

- Reconcilers that compare the spec and the status, with `observedGeneration`
  and conditions. They are the object model and the state reconciler
  ([ADR 0087](../../adr/0087-declared-state-has-a-selector.md)).
- A DaemonSet holds state, and a Job runs a procedure. Thus declared state is
  apart from Workflows.
- The heartbeats of the nodes moved from the Node status into Lease objects, so
  that status writes stay low at 5,000 nodes. An agent keeps its heartbeat in
  its own key in `control`.
- Owner references and a garbage collector replace four cleanups.
- A PodDisruptionBudget is the disruption budget that rollouts, reboots and
  Workflows obey ([ADR 0090](../../adr/0090-one-rollout-with-a-budget.md)).
- The bootstrap token of kubeadm is the one join path
  ([ADR 0093](../../adr/0093-one-join-path.md)). Its upgrade of one control node
  at a time is how `osapi apply` rolls the control hosts.
- The verbs of kubectl, `api-resources`, and a list and a watch from a version
  are the CLI and the API.
- ValidatingAdmissionPolicy is the signed policy. In osapi the agent enforces
  it, so a hacked controller cannot get past it.
- The controller-manager takes one lease for the whole process. osapi spreads
  the leases over each controller
  ([ADR 0095](../../adr/0095-leases-by-fair-share.md)).
- Not taken: field managers, CRDs with free schemas, etcd, pods and placement.
  Field managers cost more than they give here. A compiled, typed kind is safer
  than a free schema. NATS does the job of etcd. The host is the target.

Nomad:

- Fingerprints are the facts of gohai in their own store, and a selector can be
  a CEL expression on facts.
- An allocation is one record for each workload on each host: the Allocation.
- The job types map to osapi. A system job is the state reconciler, and a batch
  job is a Workflow run. A periodic job is a schedule, and a parameterized job
  is dispatch.
- The update stanza is the one rollout.
- `nomad job plan` and its check index are `osapi plan -f` and the
  compare-and-swap on the revision.
- `nomad operator snapshot save|restore` is `osapi snapshot save|restore`.
- The heartbeat timers start again after a leader election. The heartbeat grace
  of osapi starts again when the NATS quorum returns.
- A server upgrades one at a time, with a gate on its health. `osapi apply`
  rolls the control hosts with a gate on NATS `Healthz`.
- The exec driver builds its own cgroups and namespaces. osapi lets systemd do
  it, and writes no driver
  ([ADR 0089](../../adr/0089-a-unit-carries-what-systemd-does.md)).
- Not taken: drivers other than systemd, placement by bin-packing, and Consul.

swamp:

- A behavior is a typed definition with methods. The kinds of osapi are the
  same.
- Each run of a method writes versioned data with a lifetime, and `data.latest`
  reads it. The outputs of a Workflow run are versioned data, and CEL reads the
  last run.
- A workflow is a graph, with `dependsOn` succeeded, failed or completed. Thus
  the error handling and the cleanup are declared, not coded.
- `forEach`, and approval gates that suspend a run. An AI agent also asks a
  person for a dangerous operation through an Approval.
- CEL in workflows, grants and webhooks. CEL is the one expression language.
- A vault reference resolves when the step runs, and the output shows `***`. A
  step names a secret, never a value.
- An assertion has a severity and `--fail-on`. An assertion reports drift with
  no failure.
- A registry trusts the first-party collective, and each other source needs an
  explicit trust. It is not part of this refactor.
- Skills teach an AI agent, and their token cost is measured. The skills of
  osapi come from the binary, and a test holds their budget.
- Not taken: a local repository as the store, and workflows with no desired
  state.

CoreOS fleet ran systemd units across a cluster, and it was retired in 2018. It
had no resource model, no health and no declared host state. osapi adds the
three.

## What this page does not cover

The phases and the order of the refactor. osapi-io/osapi#2526 has them.

How each part operates. The pages that [osapi](README.md) links tell that.
