# 0067. A file larger than the inline step goes through a staged copy

- Date: 2026-12-30
- Status: accepted

## Context

On osapi `main` at `307cab84b2`, each hop of a file held the whole file in
memory. The hops were the clients, the upload form of the controller, the object
that the agent reads, and the input of the step. The clients are the CLI, the
SDK and the UI. The `write` step of `managedfile` takes at most `MaxContent`, 48
KiB, in the 64 KiB of `behavior.MaxStepInput`. The broker reads one request, and
waits at most 5 s for it. It writes the standard input of the unit to a file in
`/run`, which is memory. It cannot pass a descriptor to the unit. systemd 257 on
openSUSE closes the connection when a service passes it a pipe. SELinux on
Fedora does not let systemd use a descriptor of the broker.

Thus a file of more than 48 KiB passed the API, then failed on the host. The
`file` behavior must also write a large file, such as a firmware image.

## Decision

A file that is larger than the inline step goes through a staged copy. Only a
small input goes through the broker, so no hop holds the file in memory. The
step copies only the bytes that it checks.

- The agent streams the content into a staged file that it owns, in a staging
  directory that the broker names, not the request. The input of the step has
  the name of the file, the size and the sha256, and never the content.
- The step copies exactly the size, hashes the same bytes, and renames its copy
  only when the size and the sha256 agree.
- The inline step stays for small content. A secret also stays inline. The audit
  entry of a staged copy has the sha256, and an attacker can find a short secret
  from its sha256.
- An upload streams on each hop from the client to the object store. The request
  carries the file as its body. The path names the object, and the query gives
  the content type and the sha256. Thus the controller has them before the first
  byte of the file.
- The controller checks the size and the sha256 of the body while it reads the
  body, before `Put` writes the metadata of the new object. Thus the object that
  was there before stays when a check fails.

[Steps that write a file](../components/osapi/privileges.md#steps-that-write-a-file)
has the steps of the copy, and the file endpoint of
[Endpoints](../components/osapi/endpoints.md) has the upload. Each setting of
the copy is the default of a flag ([ADR 0048](0048-defaults-in-flags.md)). The
step runs in the domain that
[ADR 0066](0066-each-root-call-and-step-is-confined.md) gives it.

## Rejected alternatives

- A limit of 1 MiB on the inline step. A firmware image is still larger, and the
  broker holds the whole input in memory.
- The content on the standard input of the step. Each hop holds the input in
  memory, and the request has a deadline of 5 s. The input goes into `/run`,
  which is memory, and the broker cannot pass a descriptor.
- The content in chunks. That is a new protocol of the broker, and each hop has
  the same limits.
- A staged copy of a secret, with its sha256 as a `Secret()` field of the input,
  out of the audit entry and the span. The staged file then keeps the secret on
  the disk of the agent until the agent removes it, also after a crash.
- A multipart form with the name and the sha256 before the file part. The
  generated client of the UI sends the parts in the order of its schema, and
  nothing checks the order. Thus the rule of order is a rule that no tool keeps.
- A check of the sha256 after `Put`, which removes a new object that does not
  match. On an update, `Put` already removed the old object, so the object store
  then has no object of that name.

## Consequences

At the peak, the disk holds two or three copies of the file. Thus the agent and
the step check the free disk first. The agent removes a staged file when the
write ends, and it removes the stale files when it starts. The step removes its
temporary file when the write fails or stops.

The audit entry and the span have the path, the size, the sha256 and whether the
file changed. They have no sha256 of a secret, and never the content.

The step copies a file that the agent writes, as the `install` step of an agent
upgrade already does
([The binary of an upgrade](../components/osapi/install.md#the-binary-of-an-upgrade)).
The change osapi-io/osapi#2456 built it. A secret of more than 48 KiB still
fails on the host, because a secret stays inline. When osapi must write such a
secret, a new ADR decides how.

## Sources

- https://github.com/osapi-io/specs/pull/1022
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/pkg/sdk/extension/behaviors/managedfile/steps.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/privileged/protocol.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/privileged/unitrun.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/controller/endpoint/server/decode.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/pkg/sdk/client/file_upload.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/controller/endpoints/file/methods.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/cli/command/command.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/internal/controller/endpoint/command/command.go
- https://github.com/osapi-io/osapi/blob/307cab84b25b5e627faf823c9247c48a83c71f5a/ui/src/sdk/gen/file-management-api-file-operations/file-management-api-file-operations.ts
- [ADR 0008](0008-root-broker.md), [ADR 0048](0048-defaults-in-flags.md),
  [ADR 0066](0066-each-root-call-and-step-is-confined.md)
- [Steps that write a file](../components/osapi/privileges.md#steps-that-write-a-file)
