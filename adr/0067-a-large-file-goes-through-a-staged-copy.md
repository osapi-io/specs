# 0067. A file larger than the inline step goes through a staged copy

- Date: 2026-12-30
- Status: accepted

## Context

On osapi `main` at `307cab84b2`, the limits of a file are different on each hop:

- The input of `file` takes `content` of at most 1 MiB, in
  `internal/behaviors/file/types.go`. In place of the content, it takes an
  object of the object store.
- The CLI reads a file to upload into memory. `osapi client file upload` and
  `file update` read it with `command.ReadFile` in
  `internal/cli/command/command.go`. They make the form in memory, send it as
  one body from `internal/controller/endpoint/command/command.go`, and do not
  hash the file.
- The SDK reads a file to upload into memory too. `Upload` and `Update` in
  `pkg/sdk/client/file_upload.go` call `io.ReadAll(file)`. `Upload` hashes the
  bytes to find an unchanged file, and `Update` does not. `cluster apply` uses
  the SDK. `GetChanged` reads a whole file to hash it.
- The UI is a third client. Its generated client sends the parts of the form in
  the order of its schema: `content_type`, `file` and `name`.
- The upload form of the controller takes at most 1 GiB, as `maxFormBody` in
  `internal/controller/endpoint/server/decode.go`. The controller reads each
  file of the form into memory with `io.ReadAll(file)`. The file endpoint then
  puts those bytes in the object store, with
  `objects.Put(ctx, meta, bytes.NewReader(w.data))` in
  `internal/controller/endpoints/file/methods.go`.
- The agent reads an object into memory. `Object.Content` in
  `pkg/sdk/extension/behaviors/object/types.go` is a string.
- Each write of `file` goes through the `write` step of `managedfile`, in
  `pkg/sdk/extension/behaviors/managedfile/debian.go`. `WriteInput.Content` in
  `steps.go` is `[]byte`, which is base64 in the JSON of the step.
- The step takes at most `MaxContent`, 48 KiB, in the 64 KiB of
  `behavior.MaxStepInput` (`internal/behavior/privileged.go`).

Each hop between the agent and the step holds the input in memory. The broker
reads one request of at most `MaxRequest`, which is `MaxStepInput` and 16 KiB.
It waits at most `RequestTimeout`, 5 s (`internal/privileged/protocol.go`). The
broker writes the standard input of the unit to a file in `/run`, which is
memory (`internal/privileged/unitrun.go`). It does not pass a descriptor to the
unit. systemd 257 on openSUSE closes the connection when a service passes it a
pipe. SELinux on Fedora keeps systemd from using a descriptor of the broker.

Thus a file of more than 48 KiB passes the API, then fails on the host. The
`file` behavior must also write a large file, such as a firmware image.

## Decision

A file that is larger than the inline step goes through a staged copy. Only a
small input goes through the broker, so no hop holds the file in memory. The
step copies only the bytes that it checks.

1. The agent streams the content into a staged file that it owns. The file is in
   a staging directory of the state of the agent. The broker names that
   directory, not the request.
2. The input of the step stays small. It has the name of the file, the size, the
   sha256, the mode, the owner and the group. The name is 32 hex characters.
3. The step opens the file by that name with `O_NOFOLLOW` and `O_NONBLOCK`, as
   the guard in `internal/privileged/guard_unix.go` does. It refuses a file that
   is not a regular file with one link that the agent owns.
4. The step copies exactly the size in bytes, then it requires the end of the
   file. It hashes the same bytes while it writes them to a temporary file next
   to the destination.
5. The step renames the temporary file only when the size and the sha256 agree.
   It never renames the staged file. When the destination already has the
   sha256, the step does not write it again.

The inline step stays for small content. A secret also stays inline. The audit
entry of a staged copy has the sha256, and an attacker can find a short secret
from its sha256.

The other hops stream too. The agent streams an object from NATS, and the object
reader of nats.go checks the digest at the end. The agent renders a template to
a writer that has a size limit.

An upload streams on each hop from the client to the object store. The request
carries the file as its body. The path names the object, and the query gives the
content type and the sha256. Thus the controller has them before the first byte
of the file. The CLI, the SDK and the UI each send this request. A client hashes
a file that it can seek in one pass, then goes back to the start and streams it.
A client that cannot seek sends no sha256.

A create refuses a name that exists before it reads the body. A create or an
update can find that the object already has the sha256. Then it answers that the
file is unchanged, and does not read the body. The controller gives the body to
the object store through a reader that counts and hashes the bytes. The reader
gives an error at the first byte over the limit. At the end of the body, it
gives an error in place of the end of the file in these cases:

- the sha256 of the body is not the sha256 of the query
- the body is empty

Thus `Put` stops before it writes the metadata of the new object, and the object
that was there before stays. A template is at most 1 MiB, the limit of inline
content, because its check reads the whole template.

Each of these settings is the default of a cobra flag that is bound to viper
([ADR 0048](0048-defaults-in-flags.md)):

- the maximum size of a file
- the maximum size of an upload
- the staging directory
- the maximum runtime of the step
- the free disk that a copy must keep
- the maximum number of staged files at one time
- the age of a stale staged file

The step runs in the domain that
[ADR 0066](0066-each-root-call-and-step-is-confined.md) gives it. The domain
reads the staging directory and writes the paths of the allowlist.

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
Until this is built, a file of more than 48 KiB fails on the host. The pages
that tell the limit link this ADR. A secret of more than 48 KiB still fails on
the host after the build, because a secret stays inline. When osapi must write
such a secret, a new ADR decides how.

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
