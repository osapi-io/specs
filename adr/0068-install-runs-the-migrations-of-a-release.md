# 0068. The install runs the migrations of a release

- Date: 2026-12-30
- Status: accepted

## Context

[ADR 0031](0031-no-backward-compatibility.md) keeps no backward compatibility
while the initial version is built. When the owner says that it is complete, a
rule that keeps backward compatibility replaces it.

The first state that moved between builds is the keys of the controller. The
signer keeps them in `/var/lib/osapi/signer` ([ADR 0044](0044-key-signer.md)).
`osapi controller signer adopt` moves the keys that a build before the signer
kept in `/var/lib/osapi/controller/pki`. The code is `controllerSignerAdoptCmd`
in `cmd/signer.go`, and `Adopt` and `Moves` in `internal/signer/adopt.go`. The
install writes the command as the `ExecStartPre=+` of `osapi-signer.service`,
from `Prepare` in `internal/behaviors/install/layout.go`. Thus it runs at each
start of the signer.

On 30 December 2026, the upgrade of a lab controller from a build before the
signer failed in three ways:

- The rename of `adopt` failed with `invalid cross-device link`. The two
  directories are on one ext4 file system. In the unit,
  `ReadWritePaths=/var/lib/osapi/signer` makes the directory a mount of its own,
  and a rename cannot cross a mount.
- The entry `signer.adopt` is not in the audit log, because NATS was not up.
  `audit.Local` in `internal/audit/local.go` logged "the change is not in the
  audit log".
- The install did not start the new signer before it waited for the key of the
  controller, in `controllerKey` of `internal/behaviors/install/linux.go`. The
  start of an active controller does nothing, and the restart comes at the end
  of the run.

No release has the state that `adopt` moves. v0.3.0, the last release, has no
`osapi install` and no signer, and keeps the keys in `/etc/osapi/pki`:

```sh
cd ~/git/osapi-io/osapi
git ls-tree --name-only v0.3.0 cmd/ | rg install    # nothing
git show v0.3.0:internal/cli/commands/controllercmd/defaults.go | rg KeyDir
```

## Decision

`osapi install` runs the migrations of a release. The install is the one step of
an upgrade that runs as root on the host before the services start. Thus a
migration there runs outside the mounts of each unit, and before each service
that reads the state.

- A migration is a named step that does nothing when its work is done.
- Each run of the install runs each pending migration one time, in a fixed
  order, before it starts the services. It runs them as root on the host, not in
  the unit of a service.
- Each path runs the migrations of the new build. `sudo osapi install` and
  `osapi cluster apply` run the new binary. Through the controller, the old
  broker reads the bytes of the staged new binary one time, and checks them. It
  writes them to a copy that only root can write, and runs the
  `install --dry-run` of that copy. Thus the agent cannot change the binary
  after the check. If a pending migration names the agent, the broker or NATS,
  the old broker refuses the upgrade. It does not put the binary in place, and
  it keeps running. If not, it puts the same bytes in place and starts the
  broker of the new build. Then the broker of the new build runs the step
  `install` ([ADR 0008](0008-root-broker.md)).
- Through the controller, the migrations of osapi run in the step `install`, in
  the trust domain ([ADR 0066](0066-each-root-call-and-step-is-confined.md)).
  Only that domain can write the files of the trust, such as the keys of the
  signer. Under `sudo osapi install`, they run with the rights of the person.
- Each migration names the units whose state it moves. A unit of a build does
  not start while a migration of that build that names the unit is pending. The
  component checks the ledger when it starts, and exits with an error that names
  the migration. Thus no unit runs on a state that its build did not move yet.
  This also holds when the binary is in place before the migrations run, as
  `osapi cluster apply` puts it.
- Before a migration moves a state, it stops each active unit that uses that
  state. Thus a unit of the old build cannot write the old file after the move.
  The install starts the unit again in its order.
- When the agent of the host runs the install through the controller, a
  migration does not stop the agent, the broker or NATS. The agent waits for the
  result of the step, the broker runs the step, and NATS carries the result.
  Thus a migration of a state of one of these units runs only from
  `sudo osapi install` on the host. Through the controller, the old broker
  refuses such an upgrade before it changes a file, as the item above says.
- A migration moves a file in five steps. It copies the file to a temporary file
  in the new directory, syncs it, and renames it into place. Then it sets the
  owner and the group that the new state needs, and removes the old file.
  `atomicfile.Write` does the first three steps, and sets only the mode.
- When the old file and the new file have the same content, the migration sets
  the owner and the group of the new file. Then it removes the old file. Thus
  the next run completes a move that stopped.
- When the two files have different content, the migration stops the install
  with an error and changes neither file. Thus the install never removes the
  only copy of a key.
- Each migration has the span `install.migrate`, with its name and its number.
  It writes one audit entry `install.migrate`, of the actor `local`, with its
  name as the target. Through the controller, the entry has the actor of the
  job.
- When NATS is not up, the install keeps the entry in a local audit file. It
  sends the entry when the audit log takes it, as `osapi cluster apply` does
  ([ADR 0059](0059-a-write-waits-for-its-audit-entry.md)).
  `POST /api/audit/local` takes `install.migrate`, together with `cluster.apply`
  and `cluster.reset`.
- A migration stays in the code for two minor releases: the one that adds it,
  and the next. The upgrade scenario tests it in the first. The second lets a
  host that is one minor release behind upgrade in one step. Then a change
  deletes the migration with its test.
- The upgrade scenario of osapi-io/osapi#2405 tests each migration. It installs
  the previous release, then the current build with `osapi install`. Then it
  checks that each unit runs the current build and is healthy.
- An upgrade converges in the same order as a fresh install. The install starts
  each unit that a later step waits on before that wait, also a new unit.

A migration is Go code, as in the migration tools of Go databases, such as
goose. Its kit is the package `pkg/sdk/extension/migration` of the SDK. Thus
osapi and each extension write a migration in the same way:

```go
var Migration = migration.Register(migration.Define(
	5, "move-audit-log", "v0.7.0",
	"Move the audit log of the controller to its own directory",
	plan, apply,
	migration.Stops("osapi-controller"),
	migration.Reads("/var/lib/osapi/audit.log"),
	migration.Writes("/var/lib/osapi/audit/*"),
))
```

- The migrations of osapi are in `internal/behaviors/install/migrations/`. Each
  migration has its own file, named by its number, such as
  `0005_move_audit_log.go`.
- The name identifies a migration in the ledger, the span, the audit entry and
  the commands. A migration of osapi has a name with no dot, such as
  `move-audit-log`. A migration of an extension is a part of the kind
  `migration`, with the name `<vendor>.<name>` of each part, such as
  `acme.move-store`.
- The number gives the order of a migration in its module: osapi, or the Go
  module of the extension. A number is never used again. A change that deletes a
  migration keeps its number and its name in the list of retired migrations of
  its module.
- `Stops`, `Reads` and `Writes` declare the units and the files that the
  migration touches. The kit has `migration.Move`, the move in five steps,
  because an extension cannot import `atomicfile`.
- `plan` tells what the migration changes on the host, and changes nothing.
  `apply` makes the change.
- `just migration-new <name>` in the osapi repository writes the file of the
  next number and its test. The next number is higher than each number of a
  migration and of a retired migration.
- A unit test fails on a number that two migrations have, or that a migration
  and a retired migration have. It also fails on a migration with no doc or with
  no test. The kit has this check of a module. The test of an extension runs it
  on its own migrations, and `osapi dsl migration validate` runs it on the
  build.
- The test helper of the kit runs `plan`, `apply` and `apply` again. It fails
  when the second `apply` changes something.

The install keeps a ledger of the migrations on each host, as a migration tool
keeps a table in its database. The ledger is a file of root under
`/var/lib/osapi`, with the mode `0644`, as the `limits.json` of a component has.
Each row has the name, the number, the time, the build and the result. A
migration is pending when the ledger has no row of it with the result `ok`. The
install runs each pending migration, and skips each migration with an `ok` row.
`plan` still reads the host, so a lost ledger changes nothing that is done.

The install runs the migrations of osapi first. Then it runs the migrations of
each extension, in the order of the names of their modules. The migrations of a
module run in the order of their numbers.

A user sees the migrations through `osapi dsl migration` and the commands of the
install and of the cluster. They have no command at the root:

| What a user asks                                                            | Command                                                        |
| --------------------------------------------------------------------------- | -------------------------------------------------------------- |
| The migrations of this build                                                | `osapi dsl migration list`, and `get --name` for one migration |
| The state of each migration on this host, and what each pending one changes | `osapi install --dry-run`                                      |
| What each migration did                                                     | `osapi install`                                                |
| The state of each migration on each host, by module                         | `osapi cluster migration status`                               |
| What one migration changes on each host where it is pending                 | `osapi cluster migration get --name acme.move-store`           |
| What the upgrade of the cluster changes                                     | `osapi cluster apply --dry-run`                                |

Each command shows a table and gives the same data with `--json`. The agent
sends the ledger of its host with its registration, as it sends its limits. Thus
the CLI and the UI show the same rows. `osapi cluster apply --dry-run` and
`osapi cluster migration get` check the signature of the new binary, as the
apply does. Then they write it as root to a path on each host that only root can
write, run its `install --dry-run`, and remove it. Thus the plan comes from the
new build, which has the new migrations.

A migration goes forward only. It has no step that undoes it, because a second
path needs its own upgrade test. An older release cannot read a state that a
migration moved. Thus a host goes back only to a release with the same
migrations, and a fix goes forward in a new release.

A migration of an extension is a power of the extension. The request for the
approval of the extension names each migration, with its units and the files
that it reads and writes. A release of the extension that adds a migration waits
for a new approval. The install runs the migration in a transient unit, in its
own domain, from what it declares
([ADR 0066](0066-each-root-call-and-step-is-confined.md)). This also holds under
`sudo osapi install`. The install loads the policy module of the new build
before it runs the migrations of an extension, because that module has their
domains. Only the migrations of osapi run in the trust domain.

When a migration fails, the install stops, and the row of the migration in the
ledger has the error. Each unit that a pending migration names stays stopped,
because a unit does not start while its migration is pending. Each other unit
starts again. The next run of the install continues from the failed migration.
The install does not go back to the old build, because an earlier migration can
have moved a state that the old build cannot read. `osapi cluster apply` shows
the host as failed.

While ADR 0031 holds, a change writes a migration only for a state that a
release with `osapi install` has. v0.3.0 has no `osapi install`. Thus a v0.3.0
host gets a fresh install. Each of its agents needs a new admission
([An agent that was admitted with an older key](../components/osapi/agent-identity.md#an-agent-that-was-admitted-with-an-older-key)).
A host with a state that only a lab build has also gets a fresh install. Thus
`controller signer adopt` is not a migration. The change that builds the list of
migrations deletes it and the `ExecStartPre=` of the signer.

## Rejected alternatives

- A migration in the `ExecStartPre=` of a unit. It runs at each start, inside
  the mounts of the unit, and before NATS, which its audit entry needs.
- No migrations, and a fresh install for each release. A host of a release has
  keys, an audit log and stored state that a fresh install loses.
- A migration that renames a file across directories. The rename fails across a
  mount or a file system, as the move of the keys showed.
- Migrations that the controller runs through the API. The state moves before
  the controller can start, as the keys of the signer show.
- `controller signer adopt` as the first migration. No release has its state, so
  the upgrade scenario cannot test it.
- A command `osapi migration` at the root. A migration is a step of the install,
  and the cluster runs the install. Thus the views of a migration go with
  `osapi dsl migration`, `osapi install` and `osapi cluster`.
- The kit of the migrations in `internal/`. An extension keeps a state of its
  own, and an extension cannot import a package of `internal/`.
- A down step for each migration, as goose has. Each down step is a second path,
  and the upgrade test must prove it too.

## Consequences

- An upgrade from a release with `osapi install` keeps the state of the host.
- A v0.3.0 host loses its keys, its audit log and its stored state at the
  upgrade.
- Each change that moves the state of a release with `osapi install` ships its
  migration and its upgrade test in the same change.
- The install has one list of migrations for each module. A unit test keeps the
  order of each list, and runs each migration two times to show that the second
  run does nothing.
- A host that is more than one minor release behind upgrades through a release
  between.
- A release that moves a state of the agent, the broker or NATS upgrades only
  with `sudo osapi install` on each host.

## Sources

- https://github.com/osapi-io/osapi/issues/2405#issuecomment-8232500985
- https://github.com/osapi-io/osapi/pull/2411
- https://github.com/osapi-io/specs/pull/1024
- [ADR 0008](0008-root-broker.md),
  [ADR 0031](0031-no-backward-compatibility.md), [ADR 0044](0044-key-signer.md),
  [ADR 0059](0059-a-write-waits-for-its-audit-entry.md) and
  [ADR 0066](0066-each-root-call-and-step-is-confined.md)
- [The move at an upgrade](../components/osapi/signer.md#the-move-at-an-upgrade)
