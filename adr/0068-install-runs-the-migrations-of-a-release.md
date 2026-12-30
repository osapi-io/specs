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
- Each run of the install runs each migration one time, in a fixed order, before
  it starts the services. It runs them as root on the host, not in the unit of a
  service.
- Through the controller, the install runs in the step `install` of the root
  broker ([ADR 0008](0008-root-broker.md)). Thus its migrations run in that
  step, in the trust domain
  ([ADR 0066](0066-each-root-call-and-step-is-confined.md)). Only that domain
  can write the files of the trust, such as the keys of the signer.
- Before a migration moves a state, it stops each active unit that uses that
  state. Thus a unit of the old build cannot write the old file after the move.
  The install starts the unit again in its order.
- When the agent of the host runs the install through the controller, a
  migration does not stop the agent, the broker or NATS. The agent waits for the
  result of the step, the broker runs the step, and NATS carries the result.
  Thus a migration of a state of one of these units runs only from
  `sudo osapi install` on the host. Through the controller, the install stops
  with an error before it changes a file when such a migration has work to do.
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
- Each migration has the span `install.migrate`, with its name. It writes one
  audit entry `install.migrate`, of the actor `local`, with its name as the
  target. Through the controller, the entry has the actor of the job.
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

## Consequences

- An upgrade from a release with `osapi install` keeps the state of the host.
- A v0.3.0 host loses its keys, its audit log and its stored state at the
  upgrade.
- Each change that moves the state of a release with `osapi install` ships its
  migration and its upgrade test in the same change.
- The install has one list of migrations. A unit test keeps the order of the
  list, and runs each migration two times to show that the second run does
  nothing.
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
