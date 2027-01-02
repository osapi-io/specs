# 0007. Extensions are Go modules that a build compiles in

- Date: 2026-12-04
- Status: accepted

## Context

A team wants to add a collector to gohai, or a behavior to osapi, without a pull
request to the repository. Go cannot load code into a binary that runs. The
`plugin` package of Go needs the same toolchain and the same version of each
dependency as the binary that loads the plugin.

## Decision

An extension is a plain Go module whose `init` registers it. A custom build
compiles it in, as `xcaddy` does: `gohai xbuild --with <module>`, and
`osapi xbuild --with <module>`. Go modules are the registry, and `go.sum` and
the checksum database are the trust. A small public interface of gohai takes an
extension, and the built-in collectors of gohai stay internal. On 11 December
2026, osapi took the same design.

## Rejected alternatives

- The `plugin` package of Go. A plugin breaks when one dependency of the plugin
  and of the binary has a different version.

## Consequences

A host runs a binary that has its extensions in it. Thus a change to an
extension is a new build, and the fleet must trust that build
([ADR 0094](0094-a-root-key-signs-members-and-policy.md)). The binary describes
each extension, so an extension has the commands, the docs and the skills of a
built-in part.

## Sources

- https://github.com/osapi-io/gohai/issues/799
- https://github.com/osapi-io/gohai/issues/566#issuecomment-7233118175
- https://github.com/osapi-io/osapi/issues/1064#issuecomment-7641069435
- [osapi xbuild](../components/osapi/xbuild.md)
- [Extensions of gohai](../components/gohai/README.md#extensions)
