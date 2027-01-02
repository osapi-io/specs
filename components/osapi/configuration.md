# Configuration

There is one config file and one struct. osapi resolves the config one time, at
startup, and validates it before anything runs. `internal/config` has the shape.
`cmd/root.go` resolves it.

```yaml
controller:
  api:
    port: 8080
    job_timeout: 30s
  ui:
    enabled: true
nats:
  stream:
    name: JOBS
    subjects: jobs.>
  kv:
    bucket: job-queue
```

## Where a value comes from

Viper reads four sources. A later source replaces an earlier source:

1. the defaults:
   - the values that the definition of each section declares
   - the field values of the settings that each behavior declares
     ([Each default has one owner](#each-default-has-one-owner))
2. the config file, in YAML, at the path that the `--osapi-file` flag gives
3. the environment
4. a flag that is bound to the key, for example
   `controller start --controller-api-port`

The name of an environment variable is the config path with `OSAPI_` at the
start. Underscores replace the dots. Thus `controller.api.port` is
`OSAPI_CONTROLLER_API_PORT`. `config.Read` binds each key to its variable.

The name of a flag is the config path with dashes for its dots and underscores,
such as `--controller-api-port`. A process names its keys with `.Flag` in the
[command DSL](commands.md#processes). `config.BindFlags` makes each flag from
the type, the default and the doc of its key. A flag with a name of its own,
such as `osapi client --url` for `controller.client.url`, uses
`config.BindFlagAs`. Thus the default of a key is in the definition that owns it
only, and `config get` shows the default that the flag has.

Before that change, `AutomaticEnv` read only the keys that viper already knew
from a default or from the file. Thus viper ignored a variable for each other
key, and nothing reported it.

## The config from the cluster

A host needs only a join string, and the local file that the install writes:
what the host must know before it connects to NATS. The rest of the config of a
component comes from the Cluster spec, in two ways.
[ADR 0019](../../adr/0019-config-from-cluster-spec.md) has the reason. The
Cluster reconciler does the work of the first way
([Cluster](reconcilers.md#cluster-the-first-new-reconciler)).
[A reconcile of a host](reconcilers.md#a-reconcile-of-a-host) tells how. The
second way is built for the agent.

- **A key that applies at a start.** The Cluster reconciler writes the config
  file of each component from the spec. It does this with the install through
  the controller ([Through the controller](install.md#through-the-controller)).
  It restarts a component when its file changed. The NATS server gets its config
  in the same way. The file stays the one source that a component reads when it
  starts, and the start validates it
  ([Validation](#validation-happens-before-the-process-starts)).

  The spec has the keys of each component in `config`, with the names of
  `osapi config` ([The Cluster spec](reconcilers.md#the-cluster-spec)). Each
  value has the type of its key: a number, a boolean, a text, a list or a map.
  `config` at the top of the spec is for the whole cluster. A host can have its
  own `config`, and a key of the host replaces the same key of the cluster for
  that host. Hosts with different hardware need different values
  ([ADR 0049](../../adr/0049-cluster-file-takes-each-key.md)). `KeysOf` of
  `internal/clusterspec` gives the keys of a host: the keys of the spec, with
  the keys of the host over them. `config.Key.Decode` checks a value against the
  Go type of its key, with no conversion of one type into another. Thus the text
  `"8"` is not an int, and a whole number of JSON, such as `8.0`, is.

  The request of `install update` has `managed`, and the keys of each component
  for the host: `nats_keys`, `controller_keys` and `agent_keys`. With `managed`,
  the agent writes the file of each component from three parts. The first part
  is a new config of the install. The second part is the keys that the file
  keeps: `agent.join`, and each key that
  [the spec refuses](reconcilers.md#the-route). Examples are the NATS settings
  and a certificate of the operator. The file keeps only the keys of the release
  that runs the install. An upgrade writes the file with the release before the
  new one. Thus the first start of the new release can find a key that it
  dropped. The start warns of the key and continues, and the next reconcile
  removes the key. The third part is the keys of the host, each as the type of
  its key. A host with no file keeps the NATS settings of the new config. On a
  host with `nats` and `controller`, the URL of NATS follows `url` of the spec.
  It has the host of that URL and the port of the file, also in each join
  string. The agent checks the file as the start of the component does, with
  each default, but with no environment variable. A file that fails the check
  stays as it was. The job then fails with `ErrConfig` and each problem. Without
  `managed`, as for `osapi install`, the install writes a config only when the
  host has none.

  With
  [NATS and the controller on two hosts](reconcilers.md#nats-and-the-controller-on-two-hosts),
  the second part also has `nats.server.url` and `controller.join.urls`. A new
  config has the NATS settings of one host with the two roles. Thus, when the
  file of NATS or of the controller is not there, the install refuses with
  `ErrConfig`. The next `osapi cluster apply` writes the file.

  With `managed`, an edit of the file goes away at the next reconcile. Thus an
  edit goes in the spec. The install checks each key with
  `clusterspec.KeyProblems`, and the file with `config.CheckData`, as the route
  and `osapi cluster validate` do. A key that breaks a rule is `ErrConfig`
  before the agent builds the file. Thus a key never replaces a kept setting.
  Through the broker, `ErrConfig` is a 400 of
  `PUT /api/node/{hostname}/install`, and an ended key of the reconciler. The
  privileged step of `install` takes `managed`, each label as `key=value`, and
  each key as `key=<the value as JSON>`.

- **A key that applies at once.** The controller keeps such a key in the
  `reconcile` bucket, at `agent-config.<machine-id>`, and signs it
  (osapi-io/osapi#2270). Only the controller writes that bucket when NATS has
  users or an operator. The agent role reads only the `agent-config` keys of the
  bucket, by a direct get. It also has `STREAM.INFO` of the bucket, because
  nats.go reads the info of the stream before a get. The info has the config of
  the stream, and no key. The `agent-config` loop of the agent reads its key
  each 10 seconds, and applies a change with no restart.
  `osapi client agent config update` writes these keys
  ([The config of the agent](agent-join.md#the-config-of-the-agent)). They are
  the labels, the maximum of jobs, the log level and the interval of the facts.

The controller signs each config with its key, with the domain prefix
`osapi-agent-config-v1` and the machine ID in it. Each version is one higher
than the highest version that the controller wrote for the agent. The controller
keeps that version at `agent-config-version.<machine-id>` in the `reconcile`
bucket, with a compare and set. Thus a config that somebody writes back cannot
lower the next version. The controller writes the config at the revision that it
read (`writeAgentConfig` in `internal/job/client/agent_config.go`). When the
bucket has a config of a higher version, the controller does not write. A write
that took its version later replaced this one already. Thus a slow write does
not put a lower version over a higher one. The agent applies a config only when
each of these is true:

- a key of the controller signed it
- it names the machine of the agent
- its version is higher than the last version that the agent took

The job client makes the first two checks, and the agent makes the third. The
agent keeps the last version in `config.version` in `agent.pki.key_dir`. At its
start, it applies that version again. Thus an older signed config has no effect,
also after a restart. A refusal changes nothing, and logs a warning.

An agent has only the current key and the previous key of the controller. Thus
`controller-key` signs again each stored config that the current key did not
sign. It does this after a switch of the key, and at its first step after a
start. The version and the values stay the same, and each write is at the
revision that it read. A scan that fails runs again at the next step. A config
that no key of the controller signed stays as it is, with a warning. Each config
that is signed again has the audit entry `agent.config.sign`, and the scan has a
span of the same name. Neither has a value of the config or a key.

The signature is the check that holds with each `auth.type` of NATS, also `none`
([ADR 0020](../../adr/0020-controller-key-signs.md)). It is the same check as
for the record of the NATS certificate
([A rotation of the NATS server's certificate](agent-join.md#a-rotation-of-the-nats-servers-certificate)).

A write of a config is a request of the API, with its audit entry. The write is
a step of that entry, on the host of the agent. The step has the version, such
as `agent config.set version 7 (changed)`, or the failure. `audit.RecordStep`
keeps a step of a request with no job. The new version is also in the answer,
and on the span `agent.config.set` under the request. The KV writes are spans
under it. A read of a config has the span `agent.config.get`. The agent writes
`config.version` in a run of `agent-config`, which has
[its own span](reconcilers.md#the-audit-and-the-spans-of-the-loops).

The reconciler does not change the NATS settings in the file of a component. The
join wrote them, and the controller does not push them
([ADR 0004](../../adr/0004-nats-settings-from-join.md)). The enabled list of a
host comes from the spec. The reconciler writes it through `install`, which a
host enables with `osapi agent privileged enable`.

A component does not watch each key in a bucket. It validates its config one
time, at its start, and the NATS server cannot read a bucket before it starts.

A host in the spec gets its file from the reconciler, so an edit of the admin
goes in the spec. A host that is not in the spec keeps the rule of
[A second run](install.md#a-second-run). Each change goes through the API with
its audit entry: the write of the spec, and the write of a key that applies at
once. The reconciler writes a file with a job of `install`, which has its chain
and its spans.

## Each default has one owner

The process group that uses a section of the config declares its defaults, in
its definition, with `command.Config`:

| Group              | Section      | Defaults in                                       |
| ------------------ | ------------ | ------------------------------------------------- |
| `controller start` | `controller` | `internal/cli/commands/controllercmd/defaults.go` |
| `agent start`      | `agent`      | `internal/cli/commands/agentcmd/defaults.go`      |
| `nats start`       | `nats`       | `internal/cli/commands/natsserver/defaults.go`    |
| `pki key`          | `crypto`     | `internal/cli/commands/pkikey/defaults.go`        |

A behavior declares the defaults of its settings with `behavior.Config`. The
value is a struct of the section's type, so a key that does not exist does not
compile. `command.Config` puts the value in `internal/settings`, a package that
imports nothing of osapi. `config.Keys` reads the defaults from there. Thus the
`config` package does not import the groups, and there is no cycle from config
to behavior to the command DSL. Two groups that claim one section panic at
startup.

Before osapi-io/osapi#1387, `config.Defaults` in `internal/config/keys.go` had
the defaults of each section, and `configs/osapi.yaml` had about 110 values that
no default had. Thus a config file without those keys did not get those values,
and the two lists disagreed.

Each key has a default, or the tag `choice:"<why>"`. The tag says why the
operator picks the value, such as a URL, a token, a certificate or the labels of
a host. A test fails on a key that has neither. Thus an empty config file runs a
controller, an agent and a NATS server on one host.

No group owns `telemetry`: each of its keys is a choice of the operator.

When the config gives no value, osapi uses the default of the key, from the
owner of its section. Examples are a timeout, an interval, a count and a limit,
such as `agent.exec.timeout`, `controller.client.timeout` and `crypto.suite`.
The code has no other default and no fallback, and it does not put a value in
place of a zero or an empty value. A duration that the code waits on has the
rule `positive_duration`, or a bound above zero, such as `min_duration=1m` of
`<process>.reconcilers.resync`. Thus zero is not a value of it. A default that
the help does not show is a default that nobody can find or change
([ADR 0048](../../adr/0048-defaults-in-flags.md)). The default of a field of a
request is its `default` tag ([The definition](endpoints.md#the-definition)).

A default of a DSL is a key too. The value of a definition replaces the key for
that definition:

| Key                             | Default | The value of a definition |
| ------------------------------- | ------- | ------------------------- |
| `<process>.reconcilers.resync`  | `10m`   | `Resync(d)`               |
| `<process>.reconcilers.workers` | `1`     | `Workers(n)`              |
| `agent.broker.runtime`          | `5m`    | `.MaxRuntime(d)`          |

`<process>` is `controller`, `agent` or `nats.server`: the process that runs the
reconciler. The root broker reads no config, so the install gives it
`agent.broker.runtime` in its unit ([The root broker](root-broker.md)).

`just hidden-default-check` (`internal/hiddendefault`) fails a default in the
code:

- a constant or a variable named `default` or `fallback`, with a value
- an `if` that puts a constant in place of a zero number
- a `cmp.Or` that ends in a number, a duration or a default

A value that is not a setting takes `//hiddendefault:allow <reason>`. Examples
are the default of the flag `--osapi-file`, the name of the cluster file beside
the config file, and a fact of the host.

`osapi config default get` prints the whole config at its defaults, as YAML,
each key with its doc. A key that is a choice is commented out, with why. The
output loads as a valid config. osapi has no sample config file to keep up to
date.

## The signing key of the controller

`controller.api.security.signing_keys` can be empty. Then the controller makes
an HS256 key of 32 random bytes in `controller.pki.key_dir`, as `signing.key`
with mode 0600, at its first start. It uses the key with the id `local`.
`controller token generate` on the same host reads the same file. Thus a token
that it signs passes the API with no key in the config.

A key in the config, or a reference to one, replaces the file.
`config.EnsureSigningKey` runs after the references resolve.

Each key must have 32 characters or more. The controller checks each key after
it reads the file and after the references resolve, and a shorter key stops the
controller with `ErrShortSigningKey`. An empty `signing.key`, which a failed
first write can leave, is a short key too. The controller writes a new key to a
temp file and links it into place. Thus two processes that start at the same
time use one key, and no process reads a part of a key.

`controller.client.security.bearer_token` can be empty too. A request without a
token gets 401 from the API, which tells the person what to set.

## The binary describes its own settings

`config.Keys` reads the `mapstructure` tags of the config struct. Thus the code
is the list of settings, not a page about it. Each field has a `doc` tag, and a
test fails on a field without one.

```sh
osapi config list                           # every key: value, source, env var
osapi config list --json                    # plus type, default, rules, description
osapi config get --key controller.api.port  # one key in full
osapi config validate                       # the checks start runs, starting nothing
```

The commands come from the `config` group of the [command DSL](commands.md), in
`internal/cli/commands/config/`. `list` prints one table of each key, sorted by
key. Thus the keys of a section sit together. `--json` is the file and the keys,
`{file, items}`. `get` prints the file and the setting.

`list` and `get` read the config as `start` does, but they do not run the
checks. They also work without a file. Thus they can show what is incorrect. The
source of each value is `env`, `file`, `default` or `unset`. A field with the
tag `mask:"password"` prints as `********`.

`validate` runs the checks of `start`, which are the table `Checks` in
`internal/config/checks.go`: `file`, `parse`, `value`, `setting`, `bucket`,
`urls`, `vault`, `reference` and `key`. `validate` lists each problem, not only
the first, with its rule, its key and the fix of the rule, in text and in
`--json`. It prints its report, then exits 1 when the config is not valid. The
method returns its output with `command.Fail()`. Thus a script or CI fails on
it. That is the shape of `behavior validate`.

`validate --help` lists each rule with its fix. A value that breaks its
`validate` tag is named by its config key, such as
`controller.api.security.signing_keys[0].key`, not by its Go field. Thus the key
goes straight to `config get --key`. `start` reads the same problems through
`Load`, and refuses to start on any of them. A test fails on a `Rule` constant
without a check. It follows
[the commands that teach](cli.md#commands-that-teach-for-agents).

The configuration page of the site points to these commands. It does not list
the keys, because its old list was incorrect. Its sample YAML put NATS settings
in a location that osapi never reads.

## The shape

There are four top-level sections, a flag and the behavior settings.

| Section      | For                                              |
| ------------ | ------------------------------------------------ |
| `controller` | the API, the UI, metrics, PKI, notifications     |
| `agent`      | the agent's NATS connection, consumer and PKI    |
| `nats`       | the embedded server, and the streams and buckets |
| `telemetry`  | tracing and the metrics server                   |
| `debug`      | a boolean, set from the CLI                      |
| `behaviors`  | each behavior's own settings, under its name     |

`behaviors` is not in the config struct. Each behavior declares its settings
next to its definition. They join the registry under `behaviors.<name>`.
[Behaviors](behaviors.md#settings-a-behavior-declares) tells how.

`agent` is `omitempty`, because a deployment with only a controller does not
need it. The same binary reads the same file and uses the half that it needs.

## Validation happens before the process starts

`config.Validate` gives the struct to the shared validator. The validator
registers the rules of osapi first. Thus an incorrect value fails at startup,
with a message that names the field. It does not fail later, when osapi first
uses the value.

Each bucket name and each namespace must be a name that NATS accepts for a
bucket. The `nats_name` rule checks it. A namespace is in the rule because it
becomes the prefix of each bucket name. Then `config.Validate` checks that no
two settings name the same KV bucket, because each role keeps its own keys in
its bucket. An empty bucket turns its role off, and the check skips it. The
Object Store buckets are compared only with each other, because NATS keeps them
in different streams from the KV buckets.

`config.Validate` is the one check of a config. A start,
`osapi config validate`, the install of a config from the Cluster spec and
[the check of the Cluster spec](reconcilers.md#the-route) run it. It finds each
problem of the rules `value`, `setting`, `bucket`, `urls`, `vault` and
`reference`. `config.Read` and `config.Decode` keep the settings of each
behavior and endpoint group of the config. Thus the rule `setting` checks the
settings of the file, not those of the process.

`osapi config validate` refuses a key of the file that osapi does not have, such
as a misspelled key. The problem has the rule `key` and the name of the key.
`osapi cluster validate` and the install refuse such a key in a config from the
Cluster spec too (`config.UnknownData`). A misspelled key does nothing, so a
check does not let it pass. A start of each component warns of the key, with its
name and the fix, and continues. In the install of an upgrade, the broker of the
new build writes the config. A host that is not in the Cluster spec, or where
the rest of the install fails, keeps its file. There, a start that refused the
key would stop an agent that no reconcile can reach
([ADR 0056](../../adr/0056-check-refuses-unknown-key.md)). The check reads the
keys of the file alone, with no default and no environment. A key under a key of
the type map, such as a label, and an empty section are keys of osapi.

A map of resources, such as `nats.resources.systemd`, is of the type
`initsys.Directives`, with the rule `no_problem`. Its `Problem` refuses each
directive that is not in the allowlist of the resource directives of systemd. It
also refuses a value that is not of the kind of its directive, and a value with
a line break. Thus a value cannot add a line to a unit. The problem names each
directive. The check of a key of the Cluster spec gives the same problem in the
line of the key
([The resource limits of the units](install.md#the-resource-limits-of-the-units)).

[Behaviors](behaviors.md#types-become-json-schema) describes the same validator
for request input. Thus a custom rule that you register for one is also
available to the other.

## A secret never gets to a log or a printout

The tag `mask:"password"` marks a secret of the config. Five fields have it:
`NATSAuth.Password`, `NATSServerUser.Password`, `ServerSecurity.SigningKeys`,
`SigningKey.Key` and `ClientSecurity.BearerToken`.

```go
Password string `mapstructure:"password" mask:"password"`
```

Two parts of osapi read the tag. They are not decoration:

- `internal/config/keys.go` sets `Key.Secret` for the field. Thus
  `osapi config list` and `config get` print its value as `********`.
- `internal/config/references.go` lets the field be a reference,
  `secret://<vault>/<key>`, which a vault resolves.

**The controller and the agent log only named fields.** At start, the controller
logs these fields (`internal/cli/commands/controllercmd/methods.go`):

- the config file
- the API port
- the NATS host, port, client name, namespace and auth type
- the CORS origins

It never logs the config struct. Before osapi #927, go-masker masked the struct
before the controller logged all of it. This stays safe only while nobody adds a
secret to the fields that are logged.

A key that osapi keeps on the disk is a file, and the config has only its path.
`nats.server.jetstream.key_file` is one: the key that encrypts the streams of
the embedded server. A path is not a secret, so it has no mask, and the
controller logs it.
[The message bus](transport.md#the-streams-are-encrypted-on-the-disk) has the
key.

## A secret can be a reference to a vault

A field with the tag `mask:"password"` takes a reference,
`secret://<vault>/<key>`, in place of its value. The file and the environment
take it in the same form:

```yaml
controller:
  api:
    security:
      signing_keys:
        - id: 2026-11
          key: secret://default/jwt-signing-key
  client:
    security:
      bearer_token: secret://default/cli-token
```

`internal/config/references.go` finds each reference. It walks the config struct
for the string fields with the mask tag, and names each one by its config key,
such as `controller.api.security.signing_keys[0].key`.

**The checks.** The rule `reference` of `validate` and `start` refuses three
references:

- a reference that does not parse. `vault.ParseReference` in
  `internal/secret/vault` has the syntax.
- a reference to a vault that `controller.secrets.vaults` does not have. A
  config with no vaults has one, `default`, so `secret://default/<key>` works on
  a new install ([Vaults](vaults.md) has its key file).
- a reference in a field with the tag `noref`. The tag holds the reason.

The rule `value` does not apply to a reference. The rule of the key applies to
the value when osapi resolves it. Thus `signing_key` does not refuse
`secret://default/jwt` because it is short.

**The resolution.** `config.ResolveReferences` resolves each reference under a
key prefix, and puts the value in its place. Then it checks the value against
the `validate` tag of its key. An error names the key and the reference. It
never shows the value. Each process resolves only the values that it reads:

| Process                                          | Prefix                                 | When                                  |
| ------------------------------------------------ | -------------------------------------- | ------------------------------------- |
| the controller                                   | `controller.api`                       | at startup, after it opens the vaults |
| `osapi controller token generate` and `validate` | `controller.api.security.signing_keys` | before the command signs or checks    |
| each `osapi client` command                      | `controller.client`                    | before the command makes its client   |

A command calls no API. Thus a command opens the vaults itself, with
`controller.OpenVaults` on a NATS connection of `controller.nats`, as the
controller does. It connects only when a value that it reads is a reference. A
host that cannot connect to NATS as the controller, or cannot read the vault
key, needs the value in its config.

**What cannot be a reference.** osapi needs some values before it can read a
vault. A reference to a vault in one of them is a loop:

- **A NATS password.** The `nats` vault reads its values through NATS. Thus
  `NATSAuth.Password` and `NATSServerUser.Password` have the tag `noref`. The
  tag covers `controller.nats.auth.password`, `agent.nats.auth.password` and
  `nats.server.auth.users[].password`. The agent never resolves a reference.
- **The vault key.** No config value names it: the signer keeps it in
  `signer.key_dir` ([The signer of the controller](signer.md#the-keys)). The
  `nats` type refuses a line of the key file that is a reference.

A vault of a type that does not use NATS can hold a NATS password later. Now
osapi ships only the `nats` type. Thus the tag refuses each NATS password.

## TLS

Each server and each connection over HTTP or gRPC has its own `tls` block. TLS
is off in each by default. There is no top-level block, and a block does not
take a value from another block. Two shapes are used, each in `internal/config`
with one function that builds its `tls.Config`:

| Shape  | Keys                                                                                                | Blocks                                                                                                                                       |
| ------ | --------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| server | `enabled`, `cert_file`, `key_file`                                                                  | `controller.api.tls`, `nats.server.tls`, `controller.metrics.tls`, `agent.metrics.tls`, `nats.server.metrics.tls`                            |
| client | `enabled`, `ca_file`, `fingerprint`, `cert_file`, `key_file`, `server_name`, `insecure_skip_verify` | `controller.client.tls` (the CLI), `controller.nats.tls`, `agent.nats.tls`, `telemetry.tracing.tls` (the OTLP exporter and the trace reader) |

Each server serves TLS by default (osapi-io/osapi#1413). The certificate of a
server comes from one of two places:

- `controller.api.tls.cert_file` and `key_file`: a certificate from any source,
  such as `tailscale cert`, certbot, step-ca or a company CA. A new certificate
  replaces the old one with no other change.

- Neither set: the process makes a self-signed ECDSA P-256 certificate in its
  key directory at its first start, for this host and `localhost`. After that it
  uses the certificate. One function makes each,
  `config.ServerTLS.WithSelfSigned`:

  | Server                    | Files                                                                                    | Directory                |
  | ------------------------- | ---------------------------------------------------------------------------------------- | ------------------------ |
  | the API                   | `api.crt`, `api.key`, also for the hosts of `controller.api.url` and `controller.ui.url` | `controller.pki.key_dir` |
  | the NATS server           | `nats.crt`, `nats.key`, also for the host of `nats.server.url`                           | `nats.server.key_dir`    |
  | the controller's metrics  | `controller-metrics.crt`                                                                 | `controller.pki.key_dir` |
  | the agent's metrics       | `agent-metrics.crt`                                                                      | `agent.pki.key_dir`      |
  | the NATS server's metrics | `nats-metrics.crt`                                                                       | `nats.server.key_dir`    |

A metrics server whose certificate cannot be made or loaded does not start. It
does not serve plain HTTP in place of HTTPS. Its process continues. A NATS
server whose certificate cannot be made does not start. Before
osapi-io/osapi#1413 only the API had a self-signed certificate, and TLS was off
by default everywhere.

A client trusts the system's roots, and `ca_file` if it is set, such as the
`api.crt` of a self-signed controller. A client of a server on the same host,
with no `ca_file` and no `fingerprint`, trusts that server's self-signed
certificate. `config.TrustLocal` sets:

- the CLI's `ca_file` to `api.crt`, for an `https://` URL of `localhost` or a
  loopback address
- the controller's and the agent's NATS `ca_file` to `nats.crt`, for a loopback
  NATS host

`fingerprint` pins one certificate, as `SHA256:<hex>`, the form that
`osapi pki cert get` gives. The client then trusts only that certificate. The
pin replaces the roots, `ca_file` and the check of the name, and it wins over
`insecure_skip_verify`. A server with a new certificate needs a new pin, and the
error says so. A value in a different form stops the load of the config.
`osapi cluster apply` writes the pin of the API in
[the config of the CLI](reconcilers.md#the-config-of-the-cli).
`tlspolicy.Pinned` makes each pin: this one, the one of `apply`, and the one of
a join string.

A client on another host needs `ca_file`, `fingerprint` or the pin of a join
string. `cert_file` and `key_file` send a client certificate to a server that
asks for one. A URL that starts with `https://` uses TLS without `enabled`. The
OTLP endpoint has no scheme, so `telemetry.tracing.tls.enabled` decides for the
exporter. Before osapi-io/osapi#1385 the exporter always connected in plain
text.

`insecure_skip_verify` accepts each certificate. Thus it also accepts the
certificate of an attacker in the path. At each start that has it on, osapi logs
a warning that names the setting. Use it only for a test.

A NATS connection has no scheme in the config, so `enabled` decides. Five places
dial NATS:

- the job client of the controller and of each agent
- `nats setup`
- the references of the config
- the join token command
- the vault key command

Each of them builds its options with `bus.ConnectionOptions`. Thus a new place
that dials NATS gets TLS without a change. The NATS server's own connection, for
its setup and heartbeat, trusts the certificate that the server serves. It
checks the first name in the certificate, because it dials its bind address.
Health shows its address as `tls://` (osapi-io/osapi#1396).

osapi has no ACME client. Let's Encrypt cannot issue a certificate for an
internal name, such as a `.internal` or `.local` name, without a DNS-01
challenge. Thus osapi takes a certificate from a tool that gets one. Agent join
([Agent join](agent-join.md)) needs HTTPS on, because the join token pins the
certificate (osapi-io/osapi#1381).

## Where this connects

[The job system](job-system.md) has the two clocks of a job. You configure the
two here.

[Secrets](secrets.md) has the plan of the secrets, and [Vaults](vaults.md) has
the vaults that a reference names.

[The embedded UI](ui.md) has `controller.ui.enabled`, the only dashboard setting
that an operator changes.

[Agent identity](agent-identity.md) has the PKI switches. With them, you can
enable enforcement in stages on a live fleet.

______________________________________________________________________

Written from `cmd/root.go`, `cmd/references.go` and `internal/config/`.
