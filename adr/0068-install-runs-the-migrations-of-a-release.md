# 0068. The install runs the migrations of a release

- Date: 2026-12-30
- Status: superseded by [0099](0099-one-release-v0-5-0.md)

## Context

osapi kept no backward compatibility while the initial version was built.
[ADR 0082](0082-each-release-is-compatible-with-the-last-minor.md) replaced that
rule. From v0.4.0, a release keeps what the last minor release gives its users.
Stored state moves only through a migration.

The first state that moved between builds is the keys of the controller. The
signer keeps them in `/var/lib/osapi/signer` ([ADR 0044](0044-key-signer.md)).
`osapi controller signer adopt` moved the keys that a build before the signer
kept in `/var/lib/osapi/controller/pki`. It was the `ExecStartPre=+` of
`osapi-signer.service`, so it ran at each start of the signer.

On 30 December 2026, the upgrade of a lab controller from a build before the
signer failed in three ways:

- The rename of `adopt` failed with `invalid cross-device link`. The two
  directories are on one ext4 file system. In the unit,
  `ReadWritePaths=/var/lib/osapi/signer` makes the directory a mount of its own,
  and a rename cannot cross a mount.
- The entry `signer.adopt` is not in the audit log, because NATS was not up.
- The install did not start the new signer before it waited for the key of the
  controller. The start of an active controller does nothing, and the restart
  comes at the end of the run.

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

- A migration is a named step that does nothing when its work is done. It is Go
  code, in the kit `pkg/sdk/extension/migration` of the SDK. Thus osapi and each
  extension write a migration in the same way.
- Each run of the install runs each pending migration one time, in a fixed
  order, before it starts the services. It runs them as root on the host, not in
  the unit of a service. The install keeps a ledger of the migrations on each
  host.
- Each path runs the migrations of the new build. Through the controller, the
  old broker checks the new binary, puts it in place, and starts the broker of
  the new build. That broker runs the step `install`
  ([ADR 0008](0008-root-broker.md)). The agent, the broker and NATS carry the
  step. Thus the old broker refuses an upgrade with a pending migration that
  names one of them. Such an upgrade needs `sudo osapi install` on the host.
- Each migration names the units whose state it moves. A unit of a build does
  not start while a migration of that build that names the unit is pending.
  Before a migration moves a state, it stops each active unit that uses that
  state.
- A migration moves a file with a copy, a sync and a rename in the new
  directory, not with a rename across directories. When the two files have
  different content, it stops the install and changes neither file. Thus the
  install never removes the only copy of a key.
- A migration goes forward only. When a migration fails, the install stops, and
  the next run continues from the failed migration.
- A migration stays in the code for two minor releases: the one that adds it,
  and the next. Then a change deletes it with its test.
- An upgrade converges in the same order as a fresh install.
- A migration of an extension is a power of the extension, in the request for
  its approval. It runs in a transient unit, in its own domain
  ([ADR 0066](0066-each-root-call-and-step-is-confined.md)). Only the migrations
  of osapi run in the trust domain.
- A change writes a migration only for a state that a release with
  `osapi install` has
  ([ADR 0082](0082-each-release-is-compatible-with-the-last-minor.md)). A v0.3.0
  host, and a host with a state that only a lab build has, get a fresh install.
  Thus `controller signer adopt` is not a migration.

[The migrations of a release](../components/osapi/install.md#the-migrations-of-a-release)
has the kit, the ledger, the order, the commands, the failure of a migration,
and its span and audit entry.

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
  `osapi dsl migration`, `osapi install`, `osapi cluster` and
  `osapi client cluster`.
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
- [ADR 0008](0008-root-broker.md), [ADR 0044](0044-key-signer.md),
  [ADR 0066](0066-each-root-call-and-step-is-confined.md) and
  [ADR 0080](0080-a-cluster-run-keeps-its-own-audit-entry.md)
- [Make a change](../AGENTS.md#make-a-change)
- [The move at an upgrade](../components/osapi/signer.md#the-move-at-an-upgrade)
