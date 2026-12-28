# 0021. The records of a command keep only a hash of its arguments

- Date: 2026-12-11
- Status: accepted

## Context

`command exec` and `command shell` run a command line on a host. An argument can
be any text, also a secret, and the API request has no standard input. The audit
entry of `command exec` kept the full arguments. The journal of the broker and
the chain record kept only their length and SHA-256.

## Decision

The audit entry of `command exec` and `command shell` keeps only the length and
the SHA-256 of the arguments. The journal and the chain record do the same. A
test checks that no audit entry and no span holds the arguments.

## Consequences

The audit log cannot show the command line of a run. A person who knows the
command compares its SHA-256 with the record.

## Sources

- https://github.com/osapi-io/osapi/issues/2244#issuecomment-7646216954
- [The records of a command](../components/osapi/built-in-behaviors.md#the-records-of-a-command)
