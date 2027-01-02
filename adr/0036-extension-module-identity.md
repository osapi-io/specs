# 0036. An extension is known by its name and its module

- Date: 2026-12-26
- Status: accepted

## Context

The fleet must show which extensions each host runs, and where they come from.
An author can declare an owner field, but nothing checks it. The list of the
extensions of gohai already has a name, a kind, a module and a version.

## Decision

One item type names an extension in each place:
`{name, kind, module, module_version}`, the item of `gohai extension list`. The
kind is a value of `ExtensionKind` in `pkg/sdk/types` of osapi, such as
`collector` or `behavior`. The source of an extension is its vendor, the
`<vendor>.` of its name, and its Go module path. On 27 December 2026 each item
also got the `go.sum` hash of the module and a status: verified, private or
devel.

## Rejected alternatives

- An owner field that the author declares. Go verified the module path with its
  checksum, so the path cannot claim a different owner.
- A second list for the extensions of gohai. It says the same thing.
- A signature of the author. The module path and the checksum database are the
  trust.

## Consequences

`osapi extension list`, the heartbeat of the agent, the API, the SDK,
`osapi client agent get` and the UI use one type. The controller flags a host
whose set of extensions is different from its own set.

## Sources

- https://github.com/osapi-io/osapi/issues/2343#issuecomment-8111245775
- https://github.com/osapi-io/osapi/issues/2344#issuecomment-8109493361
- https://github.com/osapi-io/osapi/issues/2343#issuecomment-8134189456
- [Where an extension shows](../components/osapi/extensions.md#where-an-extension-shows)
