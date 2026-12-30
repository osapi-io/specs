# 0061. A vault type is an extension kind, and osapi gives each vault its spans, its audit and its health

- Date: 2026-12-30
- Status: accepted

## Context

A vault is a store of secrets on the controller. `internal/secret/vault` has the
registry of vault types: `Define`, `Register`, `Types` and `TypeOf`. osapi ships
one type, `nats`, in `internal/secret/vault/natsvault`. An extension cannot add
a type, because the registry is internal and the extension kit has no package
for it (osapi-io/osapi#1250, osapi-io/osapi#1319).

An operator can need a store that the controller cannot read. Such an operator
uses a backend that keeps each secret in its own system. Examples are HashiCorp
Vault, a cloud secrets manager and 1Password. osapi does not ship such a backend
as a built-in type ([Secrets](../components/osapi/secrets.md)).

These facts limit the design:

- The controller runs the code of each extension in its process. Thus the
  controller does not hold the vault keys: the signer holds them
  ([ADR 0044](0044-key-signer.md)).
- The route resolves a reference through the `Vault` interface. The API
  middleware writes the audit entry of each call, with its path and a summary of
  the request with no secret field. The middleware reads the request before the
  route resolves a reference, so the summary has the reference, not the value.
  No part of that path reads the type.
- The `nats` type makes the span of each of its operations itself. A type of an
  extension must write the same code, or it has no spans.
- `osapi client secret vault list` reads the metadata of the key `osapi-probe`
  in each vault, and shows whether the vault answers. Nothing reports a vault
  that stops answering between two calls of that command.
- A sink type of the audit log is an extension kind. It has a kit package, a
  registry, a DSL and a power on the approval ([ADR 0057](0057-audit-sinks.md)).

## Decision

A vault type is a kind of extension part, as a sink type is. The package
`pkg/sdk/extension/vault` defines a vault type. A type has its name, one
sentence that names its backend, a typed config, a check of the config, and
`open`. The `Vault` interface has `Get`, `Meta`, `Put`, `Delete` and `List`.
`Register` adds the type to the registry of `internal/secret/vault`. The
built-in `nats` type is written on the same API. Thus a new backend is a vault
type of an extension, and osapi does not change.

- Each vault of `controller.secrets.vaults` names a type and has the config
  block of the type. `open` gets that block as the struct of the type, the name
  of the vault, and nothing more. The `Env` has the store of osapi, the NATS
  connection, the bucket of `nats.secrets` and the signer, only for a built-in
  type. A type of an extension gets no store: it keeps each secret in its own
  backend. This is the limit of `Env.Secret` of a sink. A built-in type is a
  type with no dot in its name, and the registry refuses such a name from a
  package outside osapi.
- `open` makes the vault from its block, and does not wait for the backend. Thus
  a backend that is down at the start does not stop the controller. The health
  condition shows it.
- At each heartbeat, the controller reads the metadata of `osapi-probe` in each
  vault, all at the same time, for at most `controller.secrets.timeout`. A vault
  answers when the read gives a value or `ErrNotFound`. The condition
  `VaultUnreachable` of the controller is true while a vault does not answer,
  and its reason names each such vault. The Health page and
  `osapi client health status` show the reason with the condition.
- The API middleware writes the entry of each read and each write of a secret,
  and of each request that uses a reference. It makes the summary of the request
  before the route reads the vault, and it does not read the type. Thus a vault
  of an extension has the same entries, with no value in them.
- osapi wraps each vault that it opens. The wrapper makes the span of each
  operation, `vault.get`, `vault.meta`, `vault.put`, `vault.delete` and
  `vault.list`, with the name of the vault, its type and the key. A value is
  never an attribute. An error of a type can have the value of the call. The
  wrapper then gives a different error, which names only the vault, the key and
  the type.
- A vault of the type stores and reads the secrets of the fleet in a backend
  outside osapi. Thus `osapi extension get` of the type gives the power
  `stores_secrets`, with the name of the type and its sentence. The approval of
  its module shows it.
- `osapi dsl vault list`, `get`, `spec get` and `validate` teach a type from the
  binary, as `osapi dsl sink` does. `osapi extension create --kind vault` writes
  a module with a type and its test.

## Rejected alternatives

- Give each type the NATS connection and the signer. A type of an extension
  could then read each bucket of the controller, and open each value of each
  `nats` vault.
- A `Ping` method on the interface. Each backend can read the metadata of a key
  that is not there, and the vault list uses that read already.
- The spans in each type. Each type of an extension copies the same code, and a
  type that does not copy it has no spans.
- A closed list of types in osapi. Each backend needs a change of osapi, and an
  extension cannot add one ([ADR 0057](0057-audit-sinks.md) rejects the same for
  the sinks).

## Consequences

- A new backend is a module that `osapi extension create --kind vault` writes,
  and that `osapi extension validate` checks.
- The `nats` type no longer makes the spans of its five operations. It keeps
  `vault.rotate`, which only it has.
- The health entry of a component has the reason of each true condition, so the
  Health page shows the name of the vault. The reason of each other condition
  shows too.
- `controller.secrets.timeout` is a new key of the config.

## Sources

- osapi-io/osapi#1250, osapi-io/osapi#1319 and the tracker osapi-io/osapi#1064.
- [Vaults](../components/osapi/vaults.md) and
  [Secrets](../components/osapi/secrets.md).
