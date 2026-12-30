# Vaults

A vault is a store of secrets on the controller. It has a name and a type. The
controller resolves a `secret://<vault>/<key>` reference through the vault that
the reference names. A vault type is a part of the
[extension kit](extension-kit.md): `pkg/sdk/extension/vault` defines a type, and
`internal/secret/vault` keeps the registry of types. `nats`, in
`internal/secret/vault/natsvault`, is the one type that osapi ships. A different
backend, such as HashiCorp Vault, a cloud secrets manager or 1Password, is the
vault type of an extension
([ADR 0061](../../adr/0061-vault-types-are-an-extension-kind.md)).
[The secret endpoint group](#the-secret-endpoint-group) reads and writes the
keys through the API. [Secrets](secrets.md) has the plan that uses the vaults:
the reference syntax, and the values that the controller seals to an agent.

## The interface

Each type makes a `vault.Vault` of `pkg/sdk/extension/vault`:

```go
type Vault interface {
    Get(ctx context.Context, key string) ([]byte, Meta, error)
    Meta(ctx context.Context, key string) (Meta, error)
    Put(ctx context.Context, key string, value []byte) (Meta, error)
    Delete(ctx context.Context, key string) error
    List(ctx context.Context) ([]Meta, error)
}
```

`Meta` is `types.SecretMeta`: the key, its version, the time of the last `Put`
and who did it. The version is 1 for the first value of a key, and one more for
each `Put` after it. `Meta` and `List` give metadata, and no value. `Get`,
`Meta` and `Delete` of a key that is not there give `vault.ErrNotFound`. The
controller gives each vault that it opens its name, so a type does not keep it.

`Put` does not take the caller as an argument. The caller puts its subject in
the context with `vault.WithActor` of `internal/secret/vault`, and the type
reads it with `vault.Actor` of the kit. A type that does not record the caller
ignores it.

A value is `[]byte` now. It becomes `secret.Value` when that type is built
([osapi #1240](https://github.com/osapi-io/osapi/issues/1240)).

A key is 1 to 128 letters, digits, `-` or `_`. `vault.CheckKey` checks it. A dot
is not in a key, because the `nats` type uses the dot to separate the vault from
the key.

## A vault type is an extension part

A vault type is a kind of extension part, as a sink type is
([ADR 0061](../../adr/0061-vault-types-are-an-extension-kind.md)). A type
registers with `pkg/sdk/extension/vault`:

- its name
- one sentence that names its backend
- the Go struct of its `config` block
- a check of the block
- `open`, which makes one vault

For example:

```go
var Type = vault.Register(vault.Define(
    "acme.store", "Each secret in the store of Acme.",
    check, // func(cfg Config) error, or nil
    open,  // func(ctx context.Context, cfg Config, env vault.Env) (vault.Vault, error)
))
```

The name of a built-in type has no dot. The name of the type of an extension is
`<vendor>.<name>` ([A name with a dot](extension-kit.md#a-name-with-a-dot)).
`Register` forwards to the registry of `internal/secret/vault`, with the package
that registered the type. A second type with a name that is registered stops the
start, with an error that names the two packages, as a second behavior does. A
name with no dot from a package outside `github.com/osapi-io/osapi/` also stops
the start, because only a built-in type gets `Store`.
`osapi extension create --kind vault` writes a module with a type that keeps
each secret as a file, and its test.

`vault.Define` is generic over the config struct. Thus `open` gets its config as
a typed value, not as a map. The check gives each problem that the struct rules
cannot give, joined with `errors.Join`. `Type.Decode` decodes the `config` block
of a vault into the struct. A key that the struct does not have is an error that
names the key, so a typo does not pass.

The struct does the same work as each other config block of osapi:

- **The config check.** `osapi config validate`, and `start` through
  `config.Load`, run the rule `vault`. It decodes each block, validates the
  struct with its `validate` tags, and runs the check of the type. A problem
  names its key, such as `controller.secrets.vaults[0].config.address`.
- **The rules of a definition.** `vault.Validate` refuses a name that is not
  lower case, and a type with no sentence or no `open`. It also refuses a field
  of the config struct with no `mapstructure` name or no `doc` tag.
  `osapi dsl vault validate` runs it on each type, and
  `osapi extension validate` on the type of an extension.
- **The docs table.** `config.VaultKeys` walks the spec of a vault, then the
  struct of each registered type, under `controller.secrets.vaults[]`. A
  `<!-- osapi:config controller.secrets -->` table on the docs site shows them.
  It puts the type in front of the doc of each setting of a type.

`vault.Env` is what the controller gives `open`: `Name`, the name of the vault,
and `Store`, the store of osapi on the bus. `Store` has the NATS client, the
secrets bucket with its namespace, and the `vault.Sealer` of the vault keys.
Only a built-in type gets `Store`. A type of an extension gets nil, because it
keeps each secret in its own backend. It reads only its own config block, as
`Env.Secret` of a sink reads only its own references. The controller gives the
client of its signer as the sealer
([The signer of the controller](signer.md#the-keys)). A command of the admin
that resolves a reference gives `natsvault.Keys`, which reads the key files in
`signer.key_dir` itself.

```go
type Sealer interface {
    Seal(ctx context.Context, vault string, value, aad []byte) (keyID string, data []byte, err error)
    Open(ctx context.Context, vault, keyID string, data, aad []byte) ([]byte, error)
}
```

A reference names the vault, not the type. Thus the keys of a vault can move to
a different type, and each reference still resolves.

A vault of the type of an extension stores and reads the secrets of the fleet in
a backend outside osapi. Thus `osapi extension get` of the type gives the power
`stores_secrets`. Its item is the name of the type and its sentence, such as
`acme.store: Each secret in the store of Acme.`. The approval of its module
shows the power to the admin
([The approval of an extension](extensions.md#the-approval-of-an-extension)).

## The vault DSL

The vault DSL has each part of [The parts that each DSL shares](dsls.md). Thus a
person or an agent learns a vault type from the binary, as for a sink type:

- `osapi dsl vault list` shows each vault type of the build, built-in or of an
  extension, with the sentence that names its backend.
- `osapi dsl vault get --name <type>` shows each key of the config block of the
  type, from its struct. A key has its name, its type, whether it is required,
  its default, its `validate` rules and its `doc` tag.
- `osapi dsl vault spec get` prints each term of the DSL, from `vault.DSL` in
  `internal/secret/vault`. The terms are `Define`, the config struct, the check,
  `open` and the `Env`. They are also the `Vault`, `Meta`, `ErrNotFound` and
  `Actor`.
- `osapi dsl vault validate` checks each type with the rules of a definition,
  from `vault.Checks`.
- The dev skill `build-a-vault` tells when a backend needs a type of its own. It
  sends an agent to `spec get` and `validate`.

The DSL has no `create`, because `osapi extension create --kind vault` writes a
vault type in a module. A type has no methods of its own and serves no route, so
the DSL has no `method get` and no `openapi get`.

## The config

```yaml
controller:
  secrets:
    vaults:
      - name: default
        type: nats
      - name: prod
        type: vault # from an extension
        targets: [group:prod]
        config:
          address: https://vault.internal:8200
nats:
  secrets:
    bucket: secrets
    history: 10
```

A config with no `controller.secrets.vaults` has one vault, `default`, of type
`nats`. It is a default of `config.Defaults`, so `config list` shows it, and a
list in the file or the environment replaces it. Thus `secret://default/<key>`
works on a new install with no config (osapi-io/osapi#1308). The signer keeps
the key of each `nats` vault as `vault-<name>.key` in `signer.key_dir`
(`natsvault.KeyFile`). No config value names the key. The controller runs the
code of each extension in its process. Thus it cannot read the key, or point the
signer at a different file ([ADR 0044](../../adr/0044-key-signer.md)).

Each item of `controller.secrets.vaults` is a `vault.Spec`:

| Field     | What it is                                                        |
| --------- | ----------------------------------------------------------------- |
| `name`    | the name in a reference. Letters, digits, `-` and `_`, 64 at most |
| `type`    | a registered type, such as `nats`                                 |
| `targets` | the targets that its secrets can go to. Empty is each host        |
| `config`  | the settings of the type, which the struct of the type gives      |

The rule `vault` also refuses two vaults with one name. Each vault has its own
key file, by its name.

The route enforces `targets` when it resolves a reference
([How a route resolves a reference](#how-a-route-resolves-a-reference)).

The controller opens each vault at startup, in `internal/controller/vaults.go`,
after it connects to NATS. Before that, it asks the signer for the key of each
`nats` vault, with `vault_key`. The signer makes the key when its file is not
there, with mode 0640 and the group `osapi-admin`. The controller logs
`vault key created` with the name and the key ID.

The signer never replaces a file that is there, also one that it cannot read.
Each value under the old key would then not decrypt. Only the signer makes a
key: a command that resolves a reference of the config reads the key, and does
not write it.

Each of these stops the controller, with the name of the vault:

- a type that is not registered
- a block that does not decode
- a check that fails
- a bucket that is not there
- a key that the signer cannot make or read
- a signer that does not answer

```
start the controller: vault "default": make its key: the signer refused the request:
vault_key default: failed: read the key of vault "default": ...
```

The controller does not start with a vault that it cannot use, because each
request that uses a secret of that vault would fail later. `open` does not wait
for the backend, so a backend that is down at the start does not stop the
controller. [The health of a vault](#the-health-of-a-vault) shows it.

## The health of a vault

A vault answers when a read of the metadata of the key `osapi-probe` gives a
value or `ErrNotFound`, before a time limit. No vault has that key, and each
backend can read the metadata of a key.

At each heartbeat, the controller reads the probe of each vault, all at the same
time, for at most `controller.secrets.timeout`, 3s by default. Thus one vault
that does not answer does not delay the others, and the heartbeat ends in its
deadline of 10s. The condition `VaultUnreachable` of the controller is true
while a vault does not answer. Its reason names each such vault:

```
prod does not answer in 3s
```

The health status gives the reason of each true condition, in `reasons`. The
Health page and `osapi client health status` show it in the line of the
controller. An example is
`controller-01 has VaultUnreachable (prod does not answer in 3s)`.
`osapi client secret vault list` gives `answers` for each vault, from the same
probe.

## The audit and the spans of a vault

The API middleware writes the audit entry of each call of the secret group, and
of each request that uses a reference. It makes the summary of the request
before the route reads the vault, and it does not read the type. Thus a vault of
an extension has the same entries, with the reference and no value.

osapi wraps each vault that it opens, in `internal/secret/vault`. The wrapper
makes the span of each call: `vault.get`, `vault.meta`, `vault.put`,
`vault.delete` and `vault.list`. A span has `osapi.vault.name`,
`osapi.vault.type` and `osapi.secret.key`, and never a value. An error of a type
can have the value of the call. The wrapper then gives a different error, which
names only the vault, the key and the type. Thus the value of a type of an
extension reaches no span, no log line and no answer. A test registers such a
type through the kit and checks each of them.

## The nats type

The `nats` type is written on the kit, as the type of an extension is. It is a
built-in type, so it gets `Env.Store`.

NATS has no secret store. The `nats` type keeps each value encrypted in the KV
bucket of `nats.secrets`, which is `osapi-secrets` with the namespace `osapi`.
`osapi nats setup` and `osapi nats start` make the bucket with each other
bucket. The bucket keeps `nats.secrets.history` versions of each key, 10 by
default and 64 at most.

The KV key of a value is `<vault>.<key>`, such as `default.registry-token`. Thus
two `nats` vaults share one bucket, and `List` reads only the keys of its own
vault, with the filter `<vault>.>`.

Each KV value is a JSON record:

```json
{
  "version": 3,
  "changed": "2026-11-23T22:56:50Z",
  "by": "ops@example.com",
  "key_id": "7a10fe4922e2390a",
  "data": "..."
}
```

- **The encryption.** `data` is a 12-byte nonce, then the value that AES-256-GCM
  encrypts under the vault key, then the 16-byte tag. The GCM makes a new random
  nonce at each `Put`, from `cipher.NewGCMWithRandomNonce`, because FIPS 140-3
  only mode refuses a nonce that the caller selects. The additional data is
  `<vault>/<key>`. Thus a value that somebody copies to a different key does not
  decrypt.
- **The metadata.** `version`, `changed` and `by` are plain text. Thus `List`
  reads the metadata with no key, and the metadata of an earlier version stays
  readable after a rotation.
- **The key ID.** It is the first 16 hex digits of the SHA-256 of the key. The
  record tells which key encrypts it, and the key never leaves the signer.

A `Put` writes with the revision that it read: `KVCreate` for a new key, and
`KVUpdate` at the revision for a key that is there. Thus a `Put` at the same
time as a different `Put` fails, and does not overwrite it. A `Delete` writes a
delete marker, and the bucket keeps the earlier versions as its history allows.
A `Put` after a `Delete` starts again at version 1.

The signer reads the key at each call, not one time at startup. The cost is a
read of a small file. The advantage is that a rotation applies to a controller
that runs, with no restart. The vault seals a value before it reads the record
of its key, so a vault whose key the signer does not have reads nothing.

## The vault key

The key file has one key on each line, as 64 hex digits. The first key is the
current key, which encrypts. Each key decrypts. A blank line and a line that
starts with `#` are not keys.

The signer makes the key at the first start of the controller, so
`osapi pki key create --name vault:<name>` refuses it. The rotation runs as root
on the host of the controller, because the key file is there. The API does not
give the key or change it:

```bash
sudo osapi pki key rotate --name vault:default --json
```

It prints the name of the vault, the file and the ID of the new key, not the
key. It also prints how many values it encrypted again.

`rotate` follows the model of `JetStreamOldKey` in NATS:

1. It writes the file with the new key first and the old keys after it.
2. It connects to NATS as the controller does, and encrypts each value of the
   vault that is not under the new key again. The metadata of each value stays.
   When a `Put` changes a value during the rotation, the command reads it again,
   up to three times.
3. It writes the file with only the new key.

Each write replaces the file in place, so the file keeps its owner,
`osapi-signer`. The signer reads the file at each call, so a controller that
runs puts each new value under the new key after step 1. If the rotation stops
in step 2, the file keeps the old keys, so each value still decrypts, and a
second rotation completes it.

A rotation does not encrypt the earlier versions in the history of the bucket
again. The KV cannot change an earlier version. Thus an earlier version stays
under the old key, and does not decrypt after step 3. Its metadata stays
readable.

## How a route resolves a reference

Built in osapi-io/osapi#1244. `Serve` in `internal/controller/endpoint/server`
resolves each reference of the input before it calls the handler of the method.
Thus each method of the behavior DSL and of the endpoint DSL resolves a
reference, with no code in the method. The controller gives the server its
vaults as `server.Secrets`. `secrets.go` does these steps, in this order:

1. **Find the vault.** Each reference has the form `secret://<vault>/<key>`, a
   key that `CheckKey` accepts, and a vault of `controller.secrets.vaults`. If
   not, the request gets 400.
2. **Check the limits of use.** The token has the permission `secret:use`. The
   host of the route is in the `targets` of each vault that has targets. If not,
   the request gets 403. A route with no host, such as a method that runs on the
   controller, gets no secret from a vault with targets. A target such as `_all`
   is not in the targets, as it is not in a target scope. The middleware refused
   a host outside the target scope of the token before this step.
3. **Read each value.** `secret.Resolve` reads each value from its vault, and
   puts it in place of the reference. A key that the vault does not have gives
   400\. A vault that does not answer gives 500, and the controller logs the
   cause.
4. **Validate the values.** `Valid` checks the input again, so each value obeys
   the `validate` tags of its field, such as `no_linebreak` on a password.

The limits come before the read. Thus a caller without `secret:use` does not
learn if a key exists, and the controller reads no value that it does not use.
Each refusal gives the reference, never the value.

The middleware puts the permissions of the token in the context of the request
with `authtoken.WithPermissions`. `authtoken.Granted` reads them.

The handler gets the value. A `.Before` step runs on the value, and the job
keeps the value that the step leaves. The audit entry keeps the reference,
because the audit records the body of the request. A span never records a
secret. A chain record on the agent has `[redacted]`. The job has the value
sealed to its target agents
([Job system](job-system.md#a-secret-in-the-definition-is-sealed)).

## The secret endpoint group

The `secret` endpoint group reads the vaults and writes a key through the API
(osapi-io/osapi#1243). It is in `internal/controller/endpoints/secret`, in the
area `secrets`. A secret is data that an operator adds at run time, as a file in
the Object Store is. Thus it is a group of the endpoint DSL, not a new DSL. It
gets each generated part: the spec, the routes, the SDK service, the CLI
commands and their pages.

| Method | Path                              | Permission      | CLI                              |
| ------ | --------------------------------- | --------------- | -------------------------------- |
| GET    | `/api/secret`                     | `secret:read`   | `osapi client secret vault list` |
| GET    | `/api/secret/{vault}`             | `secret:read`   | `osapi client secret list`       |
| GET    | `/api/secret/{vault}/{key}`       | `secret:read`   | `osapi client secret get`        |
| POST   | `/api/secret/{vault}`             | `secret:write`  | `osapi client secret create`     |
| PUT    | `/api/secret/{vault}/{key}`       | `secret:write`  | `osapi client secret update`     |
| DELETE | `/api/secret/{vault}/{key}`       | `secret:write`  | `osapi client secret delete`     |
| GET    | `/api/secret/{vault}/{key}/value` | `secret:reveal` | `osapi client secret reveal`     |

**Only `reveal` gives a value.** Each other answer is the metadata of a key. It
has its vault, its key, its version, when it changed and who changed it. `get`
finds the key in `List`, not with `Get`, so the controller does not decrypt a
value to answer.

`reveal` is for a tool that needs the value itself, such as ansible, as
`swamp vault get` and the read of HashiCorp Vault are (osapi-io/osapi#1309):

- It needs `secret:reveal`, which only `admin` has. The method marks it
  `AdminOnly()`, so a custom role gets it only when it names it. `automation`
  does not get it: a request of `automation` gives a reference, and the
  controller resolves it.

- The CLI prints only the value, with no heading and no trace line, so a pipe
  gets the value. `--json` prints `{"value": "..."}`. The output field is
  `render:"body"`, and a printed body has no trace line after it.

- The audit log records each call, as each GET: the caller, its roles, and the
  path, which has the vault and the key. The audit records no answer, so the
  value is not in it. No log line and no span records an answer either.

- The UI has no button for it.

- `vault list` gives each vault of `controller.secrets.vaults`, with its type
  and its targets. It also gives `answers`: true when the vault answered the
  probe of [The health of a vault](#the-health-of-a-vault).

- `create` writes the value as version 1 of a new key, and answers 201 with the
  metadata and a `Location` header, `/api/secret/{vault}/{key}`. The body is
  `{"key": "...", "value": "..."}`, with the name in the body, as each create
  has it. A key that exists is 409, whatever its value, and `update` changes it.
  `create` checks only that the key is in the list of the vault. It never reads
  the value of the key.

- `update` writes the value as the next version of a key that exists, and
  answers 200 with the metadata. A key that is not there is 404: `create` makes
  it. The body is `{"value": "..."}`. Each value is a `secret.Value` of at most
  64 KiB. Each write puts the subject of the token in the context with
  `vault.WithActor`, so `by` is who wrote it. A reference as the value resolves
  first, as in each route
  ([How a route resolves a reference](#how-a-route-resolves-a-reference)). Thus
  `create` or `update` with `secret://default/other` copies the value of that
  key, and needs `secret:use`. `create` lists the keys first, then writes. The
  vault has no write that only creates, so two creates of one new key at the
  same time can both write.

- A vault that the config does not name is 404, and so is a key that is not in
  its vault. A vault name and a key are letters, digits, `-` and `_`, the rule
  `resource_name`. A vault name has 64 characters at most, and a key 128, as the
  config and `vault.CheckKey` require.

The CLI reads the value from standard input with `--value -`. It refuses a
literal value in a flag, because the shell history keeps it:

```bash
osapi client secret create --vault default --key registry-token --value - < token.txt
osapi client secret update --vault default --key registry-token --value - < new-token.txt
osapi client secret list --vault default
```

The commands are under `osapi client`, because they go through the API. They
work from each host. Each call has a permission check and an audit entry. The
vault key is a file of the signer on the controller host, which the API does not
give or change. Thus its rotation is `osapi pki key rotate` on that host.

The endpoint DSL got two refinements for the group. `.Key("vault", "key")` names
the path fields of a key in order, for `/api/secret/{vault}/{key}`.
`.CommandSub("vault")` puts a command under a word that is not in the path, for
`secret vault list`. [Endpoints](endpoints.md#the-definition) has both.

The permissions and the roles that get them:

| Permission      | Roles                                     | Why                                                                  |
| --------------- | ----------------------------------------- | -------------------------------------------------------------------- |
| `secret:read`   | `admin`, `operator`, `automation`, `read` | the rule of the `read` verb. It gives names and metadata, no value   |
| `secret:write`  | `admin`, `automation`                     | the rule of the `write` verb                                         |
| `secret:use`    | `admin`, `automation`                     | a secret goes into a write, and `automation` is the role that writes |
| `secret:reveal` | `admin`                                   | admin only: it gives the value of a secret                           |

`authtoken` declares `secret:use`, because no method of this group needs it. It
declares `secret:reveal` too, because `reveal` names it with `.Permission`. A
request needs it for each reference that it gives
([How a route resolves a reference](#how-a-route-resolves-a-reference)).

The UI has a Secrets page in the Security group of the side bar, at `/secrets`
([The UI](ui.md#the-four-kinds-of-component)).

## What this page does not cover

- The seal of a value to an agent.
  [Job system](job-system.md#a-secret-in-the-definition-is-sealed) has it.
  [Configuration](configuration.md#a-secret-can-be-a-reference-to-a-vault) has
  the references in the config, which `Set.Resolve` resolves.
- JetStream encryption at rest, with its own key, which NATS makes. That key
  protects each stream and bucket on the disk. It does not protect against a
  NATS user, which is why the vault encrypts each value too.
- A key from a KMS or a TPM. It can come through the same setting later.

______________________________________________________________________

Written from `pkg/sdk/extension/vault/`, `internal/secret/vault/`,
`internal/secret/vault/natsvault/`, `internal/cli/commands/vaultdsl/`,
`internal/controller/vaults.go`, `internal/config/vaults.go`,
`internal/cli/commands/vaultkey/`,
`internal/controller/endpoint/server/secrets.go` and
`internal/controller/endpoints/secret/`.
