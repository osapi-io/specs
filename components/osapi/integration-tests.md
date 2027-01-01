# Integration tests

The integration suite of osapi, `test/integration`, runs the binary against a
real controller and real agents. It runs in two places: the Go Integration
workflow of CI, `.github/workflows/go-int.yml`, and `just int` of
[osapi-lab](../osapi-lab/README.md). Both run it through one file of runs,
`test/integration/runs.txt`. A unit test with no build tag holds each kind of
coverage to a gate.

## Full coverage

Full coverage is a case for each thing that a user can call, on each platform
where it runs. Each flow of more than one command also has a scenario. A case is
a test that a run of CI runs. Else it is a skip with its reason, and with the
check that runs it in place of the suite.

| Kind                                       | A case                                                                                                                                                                                                                                                                               | The gate                                                                      |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------- |
| Each command                               | An example or a refusal of its definition, which `CommandSmokeSuite` runs. A skip in `cliPolicies` has a reason and an open issue, or the checks that run it in place of the suite. A command of the tree of `cmd` that no definition has is an entry of `treeCases` with its checks | `CLICasesTestSuite`, `clicases_test.go`                                       |
| Each operation of the SDK                  | The typed method of the SDK, which the run with `OSAPI_INTEGRATION_CLIENT=sdk` calls for each request of the CLI                                                                                                                                                                     | `SDKCallsTestSuite`, `sdkcalls_test.go`                                       |
| Each route                                 | The route of a command, or of a method of a behavior. Else an entry of `routeCases` with the test that sends it, or a skip with its reason                                                                                                                                           | `TestEachRouteHasACase`, `coverage_test.go`                                   |
| Each method of a behavior on each platform | For each provider that serves the method, a run of the method by verify on a VM of the `vm` job that gets that provider. Else an entry of `methodCases` for the method and the platform of the provider, with the test that runs it, or a skip with its reason                       | `TestEachMethodRunsOnEachPlatform`, `coverage_test.go`                        |
| Each scenario                              | A run of CI whose host and switches let the scenario run, and whose `-run` selects it. Then a pass of the scenario in the log of at least one job of the run of CI, or an entry of `scenarioWaits` with its open issue                                                               | `TestEachScenarioRuns` and `TestEachScenarioPassesInALog`, `coverage_test.go` |
| Each check that a case names               | A Go test of its package, a scenario, a run of `runs.txt` or a recipe of the justfile that is there                                                                                                                                                                                  | `TestEachCheckExists`, `coverage_test.go`                                     |
| Each switch                                | A run that sets it, or the caller of a run, which gives where the suite runs                                                                                                                                                                                                         | `TestEachSwitchIsRead` and `TestTheWorkflowRunsEachRun`                       |

Full coverage names four kinds of scenario. `scenarioKinds` names the scenario
of each kind. The gate fails when the scenario is not there, or when no run of
CI runs it.

| Kind    | The scenario                                                                                                                                                                                                                                                                         | The run                           |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------- |
| install | `install and uninstall the agent's service`. In the run `server`, `TestMain` also installs NATS, the controller and the agent with `osapi install` before the other tests. At its end, `osapi uninstall --purge` fails the run when it fails or leaves a unit, a config or the state | `services`, `server`              |
| join    | `join with a token, then each refusal and each admission change`                                                                                                                                                                                                                     | `server`, `cluster`, `deployment` |
| upgrade | `upgrade from the newest release to this build`, and `upgrade the agent of the target from the newest release to its build`                                                                                                                                                          | `services`, `deployment`          |
| drain   | `a job's life: a job that ended not_found, its retry and delete, and a drained agent`                                                                                                                                                                                                | `server`, `deployment`            |

The route gate gets each operation from the full spec,
`internal/controller/api/gen/api.yaml`. Most routes are the route of a command,
which `CLICasesTestSuite` covers, or of a method of a behavior, which the
behavior gate covers. Three routes have no command: the join of an agent, the
audit entry of a local command, and the signature of a build. A join scenario
sends the first. `TestAuditLocal` and `TestBuildSignature` send the other two
over raw HTTP. `TestBuildSignature` then reads the signature with
`client build signature get`, and makes a build key after a revocation.
`TestExtensionDecisions` signs builds with the modules of extensions, so the
sign route writes real requests of the approval list. The approval commands
decide on them, and the disable and the enable of an extension change the deny
list that a sign obeys. Each of the two tests runs on a fixture of its own.

The behavior gate reads the `vm` matrix of `go-int.yml`, and gives each VM its
family in `vmFamilies`. A provider of `debian` or `suse` needs a VM of that
family. A provider of `linux` needs a VM whose family has no provider of its
own, such as Fedora. Thus a behavior that adds a provider of a family with no VM
fails the gate until the `vm` job has a VM of it.

`BehaviorSmokeSuite` runs a method only through verify. `verifyRuns` tells what
the run `deployment` runs. It runs each read of `verify.Reads`. It also runs
each example of `verify.KeyedReads` and `verify.Writes` that runs on the VM and
has no `NotLive`. A method that verify does not run has an entry in
`methodCases`:

- The methods of the internal behaviors `managedfile`, `netconfig` and `object`.
  They have no command. Each behavior that requires one calls its provider in
  its own jobs.
- The disruptive writes of `install` and `power`. `osapi install` and
  `osapi uninstall` run the provider of `install` in the runs `server`,
  `services` and `extensions`. A scenario of the run `deployment` reboots the
  target.
- The methods whose examples each have `NotLive`. A scenario runs each of them.
  The good netplan change pauses the reconciler `pending-confirm`. Then
  `pending get` reads the change. A refresh of the package index checks the
  status of `updates update`, not `changed`.

The key of an entry is the behavior, the method and the platform of the
provider, such as `updates update suse`. Thus a new provider of a method needs
an entry of its own. An entry for a method that the run runs on that platform
fails the gate.

## The runs

`test/integration/runs.txt` has one line for each run: its name, its host, where
it runs, and its switches and the flags of `go test`. A line looks like this:

```text
services        root        ci      OSAPI_INTEGRATION_SERVICES=1 -run=TestScenarioSuite/TestScenarios
```

`just int-run <run>` exports the switches of the run, adds its flags to
`GOFLAGS`, and runs the suite. The caller gives only where the suite runs:
`OSAPI_INTEGRATION_OSAPIFILE`, `OSAPI_INTEGRATION_TARGET` and
`OSAPI_INTEGRATION_HOST_SHELL`, the client in `OSAPI_INTEGRATION_CLIENT`, and a
`-timeout` in `GOFLAGS`. A host of `root` is the CI runner as root, with the
suite's own server. A host of `deployment` is the deployment that
`OSAPI_INTEGRATION_OSAPIFILE` names. A host of `script` is a run of a script,
not of the suite. A job of `go-int.yml` runs the script that the line names, and
`just int-run` refuses it. The gate fails a run of a script that no step of the
workflow runs.

| Run              | What it runs                                                                                                                                                                                       | Why it is a run of its own                                                                             |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| `server`         | Each test and each write, against the suite's own server, which the suite installs with `osapi install`. The CLI and the SDK client each run it                                                    | It is the full suite                                                                                   |
| `cluster`        | The reads and the join scenarios, against a cluster of three NATS servers                                                                                                                          | The writes of the host already ran in `server`. A join of an agent to a cluster is what this run tests |
| `privileged`     | `TestPrivileged`: it disables and enables behaviors in the enabled list of the root broker                                                                                                         | Each other test needs the list that the install set                                                    |
| `services`       | Only the scenarios that install the services of osapi: the agent's service and the upgrade of each component                                                                                       | The suite's own server runs as processes, so the units of the host are the scenario's                  |
| `extensions`     | `ExtensionSuite`, against the suite's own server with a build of `osapi xbuild` and the sample of each kind of extension: it approves the build, then calls each part of the sample and its writes | Its binary is not the binary of the other runs                                                         |
| `deployment`     | Each test and each write, against a deployment: a VM of each system that the lab has in the `vm` job of CI, and each VM of the lab in `just int`. It upgrades the agent of the target              | It is the full suite on a host that `osapi install` made, with SELinux or AppArmor on                  |
| `cluster-hosts`  | The script of the job `cluster (two hosts)`: `osapi cluster apply` from the runner to two hosts of containers, a second apply, an upgrade apply and a reset                                        | It needs two hosts with systemd and sshd, which no run of the suite has                                |
| `install-script` | The script of the job `install-script`: `install.sh` in a container of each supported OS                                                                                                           | A container has no systemd, so the job checks what the script gives to `osapi install`                 |

The run `extensions` builds the binary of the suite with `osapi xbuild` and a
sample of each kind of extension. The sample is the module of
`internal/cli/commands/extensioncmd/testdata/acme` and the collector that
`osapi extension create` writes. An approval covers a module only at a version
with its `go.sum` hash. Thus `TestMain` puts each module in a module proxy at a
version of the run. `TestKinds` signs the build, approves each request, and
signs the build again. Then it calls each part and its writes: the collector,
the behavior, the endpoint, the reconciler, the sink and the vault. The install
of the suite runs the migration of the sample before it starts the services.
Thus `TestKinds` reads the row of the migration in the ledger of the host, and
the file that the migration moved. It fails a kind of extension that no row
calls.

A scenario with a `writeOp` runs with `OSAPI_INTEGRATION_WRITES=1`. The join
scenarios have the `writeOp` `JOIN`, and they also run in the cluster mode.
`skipIn`, in `scenario_test.go`, decides if a scenario runs in a place. The
runner calls it with its environment, and the gate calls it with a line of
`runs.txt`.

### What CI and the lab do differently

The lab runs only `deployment`. Its suite runs on the hub, a Mac. Each run of
`root` needs root on a Linux host with systemd and the suite's own server.

A VM of CI runs only the CLI client. The SDK sends the same requests to the host
as the CLI. The lab gives each VM one client in turn, and one VM runs both.

A VM of CI skips `client telemetry trace get`. It reads a trace from a tracing
backend, which the hub of the lab has and a VM of CI does not. The skip is the
only flag besides `-timeout` that the workflow gives. `ciFlags` has its reason,
and the gate fails a different flag.

The upgrade of each component runs only in the run `services` of CI, because it
installs each service of osapi on the suite's own host. The run `deployment`
upgrades the agent of the target. Thus the upgrade runs in CI and in `just int`.

### The upgrade

An upgrade converges in the same order as a fresh install
([ADR 0068](../../adr/0068-install-runs-the-migrations-of-a-release.md)). Two
scenarios test it.

The upgrade of each component installs the newest release of osapi as services,
with the `osapi install` of that release. Then it puts this build in place of
the binary and runs `osapi install --allow-unsigned` again, as a person upgrades
a host ([A second run](install.md#a-second-run)). Then each unit of NATS, the
signer, the controller and the agent must be active and run this build. The
scenario compares the SHA-256 of `/proc/<pid>/exe` of each unit with that of the
build. The readiness probe of the controller must answer `ready`.

A release can add a unit that a running service waits on. The install must start
that unit before the wait, or this scenario fails.

The scenario downloads the binary of the release for the CPU of the host,
`osapi_<version>_linux_<cpu>`, from GitHub. It checks its SHA-256 against the
`checksums.txt` of the release. The step Services of `go-int.yml` fails a skip
of the scenario.

The upgrade of the target runs in the run `deployment`. Its steps with
`onTarget` run as root on the target, over `OSAPI_INTEGRATION_HOST_SHELL`. It
keeps the build that the target runs and the config of its agent, and puts the
release in place of the build. Then it runs `osapi install --agent` of the
release, puts the build back, and runs `osapi install --agent --allow-unsigned`.
The agent must run the build, be active and answer a job. The cleanup puts the
build and the config back, also when a step fails. It first waits, at most 60 s,
for an uninstall of the agent that a delete started. It installs the build
again, with `--restart`, only when the agent does not run it. A new copy of the
same build would leave the agent on a deleted file. The install sets the labels
and the tracing of the config, so the target gets its own config back. A target
that also runs the controller skips, such as the VMs of Fedora and openSUSE in
CI. A host with no systemd also skips. The step Upgrade of `go-int.yml` fails a
skip on the VMs of Ubuntu and Debian, which run only the agent.

A third scenario is "install update and install delete of the agent of the
target". It sends the two methods through the controller, so the agent runs each
job on its own host. `install update` with `restart` must start the agent again
in a new process, and the agent must be active and answer a job.
`install delete` starts the unit `osapi-uninstall`, which removes the agent and
then its root broker. When that unit is done, the scenario runs
`osapi install --agent --allow-unsigned` on the target. The delete does not
purge, so the agent keeps its config and its keys. The agent must be active and
answer a job, and the socket of the root broker must be active. The scenario
keeps and puts back the build and the config as the upgrade of the target does,
and skips on the same targets. The step Upgrade fails a skip of it too.

The agent keeps its config and its keys, because the controller knows the target
by them. Thus the release runs over the state of the build. That is correct only
while the release and the build have the same migrations.

## Where the gate stops

The gate reads the definitions and the files of the runs. It does not see a skip
that a run makes while it runs:

- A step whose host cannot run it, through `skipIf`, such as a host with no
  cgroups.
- A row of a write example that the host skips, such as docker on a host with no
  container runtime. The suite logs a tally of each behavior.
- A scenario of `root` on a host with no `systemctl`.
- The two scenarios of the target on a target that runs the controller, or that
  has no systemd.

The job `scenarios` of `go-int.yml` reads the log of each job of its run that
runs the suite. `TestEachScenarioPassesInALog` fails a scenario that passed in
none of them. Thus a scenario that skips on each host of CI fails. A scenario
that no host of CI can pass yet is in `scenarioWaits`, with the open issue that
makes it pass. The test fails a scenario of `scenarioWaits` that passed. The
steps Netplan, Services and Upgrade also fail on a skip of the scenarios that no
other run tests. The step Extensions fails when `TestKinds` of the run
`extensions` did not pass.

A case names its checks as values: `goTests`, `inScenario`, `inRun` and
`recipes`. The gate finds each test in the test files of its package, each
scenario, each run and each recipe, so a renamed test fails it. It does not run
them.

A read of `CommandSmokeSuite` checks that its `--json` output has each field
that the output of its method always has. A refusal checks its error document.
It is a usage error with exit 2, or the `invalid_request` of the API. A usage
error of its words, such as an unknown flag, fails.

CI cannot read the justfile of osapi-lab. `just int-switch-check` of osapi-lab
fails a switch in that justfile other than the four that tell where the suite
runs. `just test` and its Just Lint workflow run it.

## Measure it

```sh
cd ~/git/osapi-io/osapi
go test -run TestCoverageTestSuite ./test/integration/
go test -run TestCLICasesTestSuite ./test/integration/
SCENARIO_LOGS=<a directory of job logs> go test -run 'TestCoverageTestSuite/TestEachScenarioPassesInALog' ./test/integration/
rg -o 'OSAPI_INTEGRATION_[A-Z_]+' test/integration/*.go | sed 's/.*://' | sort -u
rg -c 'skip:\s*"' test/integration/clicases_test.go
```

## What this page does not cover

- How to write a case, a scenario or a fixture, and what each switch does. The
  `CONTRIBUTING.md` of osapi has these conventions.
- The lab, its VMs and its sessions: [osapi-lab](../osapi-lab/README.md).
- What a behavior example checks on a host: [Behaviors](behaviors.md).
