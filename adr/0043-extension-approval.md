# 0043. An admin approves each extension before the fleet signs a build

- Date: 2026-12-28
- Status: superseded by [0094](0094-a-root-key-signs-members-and-policy.md)

## Context

A signature of the fleet proves who built a binary, not what its extensions do
([ADR 0040](0040-fleet-build-signatures.md)). Thus a person with `build:sign`
could put an extension with each power in the fleet.

## Decision

The controller signs a build only when an admin approved each of its extensions:
the module at its version, checked by its `go.sum` hash. A sign request with an
extension that nobody approved stays pending. It shows the powers that the
extension declares. These are the files that it reads, the programs that it
runs, its capabilities, its privileged steps, its routes and its permissions. An
admin approves or denies it in the CLI or on Fleet > Extensions, as Admission
admits an agent. Then the controller signs the build.

## Consequences

An approval holds for each later build of that version. A new version needs a
new approval. The deny list of the kill switch is the denied side of the same
list ([ADR 0041](0041-extension-kill-switch.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/1064#issuecomment-8160311749
- https://github.com/osapi-io/specs/pull/989
- [Admission](../components/osapi/admission.md)
