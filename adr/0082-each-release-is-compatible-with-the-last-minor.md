# 0082. Each release is compatible with the last minor release

- Date: 2027-01-01
- Status: accepted

## Context

AGENTS.md and each CONTRIBUTING.md had the rule that osapi keeps no backward
compatibility while the initial version is built. A change that made a form old
changed it or deleted it everywhere, with no deprecated flag and no field for
old callers. The rule had an ADR, which specs#1079 moved out of `adr/`.

osapi has releases now, and a team builds its platform on a release. During an
upgrade, the agents of the fleet and the controller run two releases:

```sh
cd ~/git/osapi-io/osapi
git tag --sort=-v:refname | head -3    # v0.4.1, v0.4.0, v0.3.0
```

## Decision

From v0.4.0, a release of osapi keeps what the last minor release gives its
users. The rule covers these parts of a release:

- the API, the SDK, and the CLI commands with their flags and their `--json`
  output
- the config keys, the cluster file and the join string
- the NATS subjects and KV keys that components share
- the stored state

A release obeys these rules:

- A form that a change removes or renames keeps working, with a warning, for one
  minor release. The next minor release removes it.
- A controller works with the agents of the last minor release.
- Stored state moves only through a migration
  ([ADR 0068](0068-install-runs-the-migrations-of-a-release.md)).
- A form that no release has, such as a form that only `main` has, is not in the
  rule. A change can change it or delete it everywhere, with no warning.
- CI checks the rule where it can. In osapi, the facts of the last release in
  `internal/apicontract` are the gate of the API and of the commands. A test
  fails when a route, a parameter, a field, a command or a flag of the release
  is gone or changed. A form that the release marked with the release that
  removes it can go.

The reason is that a team can build only on a release that the next commit does
not break.

## Rejected alternatives

- A longer window, such as two minor releases, with agents two releases behind.
  Each old form, and each path for an old agent, stays in the code and its tests
  for longer. One minor release gives a user one release with a warning before
  the form goes.
- Nothing breaks before 1.0: each form of a release stays until 1.0. osapi has
  no date for 1.0. Thus the old forms collect in the code and the docs with no
  end. A user does not know when a form goes.

## Consequences

- AGENTS.md, the standards review and each CONTRIBUTING.md have the rule in
  place of the old rule.
- v0.3.0 and the builds before it are not in the rule. An agent that v0.3.0
  admitted enrolls again
  ([Agent identity](../components/osapi/agent-identity.md#an-agent-that-was-admitted-with-an-older-key)).
- The extension kit is in the rule, because it is part of the SDK. The runtime
  of the generated code is not in the rule. An extension generates its code
  again with the osapi that it pins
  ([ADR 0063](0063-the-sdk-boundary-is-rules.md)).
- A config key that a release removes or renames is a key that osapi has for one
  more minor release. A start and `osapi config validate` accept it with a
  warning ([ADR 0056](0056-check-refuses-unknown-key.md)).
- Phase 3 of high availability keeps the HS256 tokens and
  `controller.api.security.signing_keys` working, with a warning, for one minor
  release ([ADR 0071](0071-controllers-trust-a-keyring.md)).
- In osapi, an operation, a parameter, a schema or a property of the API gets
  the mark `x-osapi-removed-in: v0.6.0`. A command or a flag gets the
  `Deprecated` message of cobra, with the release that removes it, such as
  `removed in v0.6.0; use --target`. Cobra writes the message as the warning.

## Sources

- The decision of the owner, 1 January 2027: "We should not have in docs no
  backwards compatibility. Of course we want that. I just told you not to worry
  about it while we develop. We should always be compatible once releases ship."
- The answer of the owner to the window, 1 January 2027: one minor release, and
  agents one minor release behind.
- [Make a change](../AGENTS.md#make-a-change)
- https://github.com/osapi-io/osapi/pull/2525, the gate in
  `internal/apicontract`
