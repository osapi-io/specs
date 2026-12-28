# 0041. A switch disables an extension in the whole fleet

- Date: 2026-12-27
- Status: accepted

## Context

An extension is code in the binary of each host. When a version of an extension
is bad, it must stop in the whole fleet before a new build gets to each host.

## Decision

A person disables an extension in the fleet with
`osapi client extension disable --name <vendor>.<name> --reason <text>`, with an
optional `--version`. `enable` reverses it, and Fleet > Extensions has the same
switch. The controller keeps the deny list in NATS KV. It refuses the routes and
the jobs of a disabled extension, and stops its reconcilers. The agents do not
run its behaviors, and skip its gohai collector. Each change writes an audit
entry and a span.

## Consequences

The switch stops osapi from calling the extension. It is not a defence against a
malicious extension: the code is still in the binary, and its `init` runs at the
start. Only a binary without the extension removes it. On 28 December 2026 the
deny list became the denied side of the list of approvals
([ADR 0043](0043-extension-approval.md)).

## Sources

- https://github.com/osapi-io/osapi/issues/2343#issuecomment-8134189456
- [The kill switch](../components/osapi/extensions.md#the-kill-switch)
