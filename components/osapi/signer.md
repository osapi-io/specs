# The signer of the controller

The signer is a process of its own on the host of the controller. It holds the
controller key, the build key and the key of each vault of type `nats`. The
controller asks it for each use of a key, on a Unix socket, and cannot read the
keys itself ([ADR 0044](../../adr/0044-key-signer.md)).

`internal/signer` has the server, the client of the controller, and the move of
the keys at an upgrade. `osapi controller signer start` runs the server.

## Why the keys leave the controller

The controller runs the code of each extension of the build in its own process.
This is the `init` of each package, the generated routes, and each declared
validator. `behavior.Validator` gives its check to `rule.Declare`, and the
validation of each request of the API runs the check in the controller:

```sh
cd ~/git/osapi-io/osapi
rg -n 'func Validator' -A 9 internal/behavior/rule.go
rg -n 'func Declare' -A 13 internal/validation/rule/rule.go
```

The sandbox of the unit of the controller keeps it from root. It has no
capability, `NoNewPrivileges=yes` and `ProtectSystem=strict`, and it writes only
`/var/lib/osapi/controller`
([The units of NATS and the controller](install.md#the-units-of-nats-and-the-controller)).
The sandbox does not separate the code of an extension from the memory and the
files of the process. Thus a key in the controller is a key that each extension
can read and send away.

```sh
rg -n 'func ControllerSandbox' -A 5 internal/initsys/initsys.go
```

With the signer, the code of an extension in the controller can still ask for a
signature, because the signer answers the controller. It cannot take a key away,
and each request has a record in the journal of the signer and an entry in the
audit log. A person who controls the controller can still sign each job and each
build, as before ([The builds of the fleet](build-signatures.md)).

## The unit

The install adds the signer to the controller. The two units are in the chain of
the controller ([The chain](install.md#the-chain)):

```ini
[Unit]
Description=osapi signer
PartOf=osapi-controller.service

[Service]
ExecStartPre=+/usr/local/bin/osapi -f /etc/osapi/controller.yaml controller signer adopt
ExecStart=/usr/local/bin/osapi -f /etc/osapi/signer.yaml controller signer start
Type=notify
User=osapi-signer
Group=osapi-signer
ReadWritePaths=/var/lib/osapi/signer
RuntimeDirectory=osapi-signer
RuntimeDirectoryMode=0750
PrivateNetwork=yes
```

Each other line is the sandbox of the other components
(`initsys.SignerSandbox`). The unit of the controller has
`Wants=osapi-signer.service`, `After=osapi-signer.service` and
`SupplementaryGroups=osapi-signer`. Thus the controller starts after the signer
listens, and only a process with the group `osapi-signer` reaches the socket.
`PartOf=` gives each stop and each restart of the controller to the signer too,
so a new binary restarts the two.

The signer has no network. It talks only on its socket and to the journal.

## The config

The section `signer` has four keys, which `controller signer start` owns:

```yaml
signer:
  socket: /run/osapi-signer/signer.sock
  key_dir: /var/lib/osapi/signer
  peer: osapi-controller
  timeout: 10s
```

The signer reads `/etc/osapi/signer.yaml`, which the install does not write.
With no file, the signer runs on the defaults. The controller reads
`signer.socket` and `signer.timeout` from its own config, so the two agree with
no file.

## The socket and the peer

The signer makes `signer.socket` with mode 0660, in place of a socket that an
earlier start left. For each connection, the kernel gives the user ID of the
process at the other end. This is `SO_PEERCRED` on Linux, and `LOCAL_PEERCRED`
on macOS, for a development of osapi. The signer looks up the user ID of
`signer.peer` at its start. It answers only that user. It refuses each other
process before it reads the request, and a host that gives no peer refuses each
connection.

A connection has one request, one JSON object, and one answer. The signer reads
4 MiB of a request at most, which holds a job of 1 MiB in base64.
`signer.timeout` bounds the read and the write of the signer, and each request
of the controller.

```json
{"op": "sign", "key": "controller", "data": "<base64>", "trace_id": "4bf92f35..."}
{"code": "ok", "peer_uid": 990, "signature": "<base64>"}
```

| Operation         | What it does                                                         |
| ----------------- | -------------------------------------------------------------------- |
| `load`            | loads the keys of `key`, or makes them with `create`; the public key |
| `sign`            | signs `data` with the private key of `key`                           |
| `promote`         | moves the keys of `from` in place of the keys of `key`               |
| `keep_replaced`   | keeps the public key that a `promote` replaces                       |
| `replaced`        | the public key that `keep_replaced` kept                             |
| `forget_replaced` | removes that public key                                              |
| `resume`          | finishes a `promote` that stopped between its renames                |
| `resume_next`     | `resume` to the next public key on the host                          |
| `drop`            | removes the keys of `key`                                            |
| `vault_key`       | makes the key of the vault `key` when it has none; its key ID        |
| `seal`            | encrypts `data` under the key of the vault, with `aad`               |
| `open`            | decrypts `data` of the key `key_id` of the vault, with `aad`         |

`key` is `controller`, `controller.next`, `build` or `build.next` for the nine
operations of the keys, and the name of a vault for the last three. A name of a
vault passes `vault.CheckKey`, so it has no dot and no slash, and stays in
`signer.key_dir`. The answer has the code `ok`, `refused`, `invalid` or
`failed`, with the reason.

The signer runs one request at a time.

## The keys

| File in `signer.key_dir`                      | Key                          |
| --------------------------------------------- | ---------------------------- |
| `controller.skey`, `controller.pub`           | the controller key           |
| `controller.next.skey`, `controller.next.pub` | the next key of a rotation   |
| `controller.replaced.pub`                     | the key that a switch moved  |
| `build.skey`, `build.pub`, `build.next.*`     | the build key                |
| `vault-<name>.key`                            | the key of each `nats` vault |

The install makes `/var/lib/osapi/signer` with the owner `osapi-signer`, the
group `osapi-admin` and mode 2750. Each key has mode 0640, so the admin reads it
through `osapi-admin`. The controller is not in that group. The signer reads and
writes the files with `pki.Manager` and `natsvault.Keys`.

In the controller, the controller key and the build key are each a `pki.Manager`
with `pki.WithHolder`. The manager keeps the public keys and the state of a
rotation, and the client of the signer is its `pki.Holder`. Each method that
uses a private key or a key file asks the holder. `SignContext` is the signature
with a ctx and an error. The vaults get the client as their `vault.Sealer`. Thus
the controller uses the signer for these:

- the signature of each job, and of each config of an agent
- the record of a rotation of the controller key, and of the NATS certificate
- the signature of a build and the endorsement of the build key
- the key of each vault at the start, and each value of a vault

When the signer does not answer, the controller does not start, and a request
that needs a key fails with `reach the signer on <socket>`.

## The admin on the host

A command of the admin reads the key files through `osapi-admin`, as it read
them in the directory of the controller. These are `osapi pki key list` and
`get`, and `osapi pki cert rotate` of the NATS certificate. A command that
resolves a reference of its config opens the vaults in the same way. The signer
does not answer the admin.

Only the signer makes the controller key, the build key and each vault key, so
the files have its owner. `osapi pki key create` refuses them.
`osapi pki key rotate --name controller` refuses too:
`osapi client pki key rotate` asks the controller, which rotates the key through
the signer. `osapi client build key create` and `rotate` do the same for the
build key. `osapi pki key rotate --name vault:<name>` runs as root. It writes
the key file in place, which keeps its owner, and the signer reads the file at
its next call.

## The move at an upgrade

An older install kept the keys in the state of the controller. Before each start
of the signer, root runs `controller signer adopt` with the config of the
controller. It moves each key file of `controller.pki.key_dir` and
`/var/lib/osapi/controller/secrets.key` to `signer.key_dir`, as
`vault-default.key`, and gives it the owner `osapi-signer` and the group
`osapi-admin`. Thus an upgrade keeps the keys, and no agent needs a new
admission. Not built: the install drops this move and the `ExecStartPre=` of the
unit, because no release has this state
([ADR 0068](../../adr/0068-install-runs-the-migrations-of-a-release.md)).

A file that is in both places stops the move and the start: the controller can
read the copy in its own state. A stop between a move and its owner leaves the
file to the next start, which gives it its owner. `osapi install` and
`osapi cluster apply` take the key of the controller in each place. Thus the
first run of an upgrade passes before the move.

## Audit and spans

- Each request of the controller has the audit entry `signer.<op>`, such as
  `signer.sign`, of the actor `system` and the user `controller`. The target is
  the key, or `vault:<name>`. The code is 200, 400 for `invalid`, 403 for
  `refused`, or 500. The summary has `peer_uid`, the bytes of `data` and `from`.
  A request that makes a key is `key.create`.
- Each request has the span `signer.<op>`, with `osapi.signer.op`,
  `osapi.signer.key`, `osapi.signer.code` and `osapi.signer.peer_uid`.
- The signer writes one record of each request to the journal. It has the
  operation, the key, the user ID of the peer, the code, the trace ID and the
  reason. A refusal is a warning.
- A move at an upgrade has the span `signer.adopt`, with `osapi.signer.moved`,
  the count of the files that moved. It writes the local entry `signer.adopt`,
  with the files that moved. The code is 200. When the move stops, the code is
  500, and the summary has the error and the files that moved before the stop. A
  start that moves no file and does not fail writes no entry.
- No entry, no span and no record has a key, a signature or a value. A test
  checks it with `audittest.Leaks`.

The controller writes the audit entry, so a controller that a person controls
can leave it out. The record of the signer is in the journal of the host, which
the controller cannot write.

## What this page does not cover

- The rotation of the controller key:
  [The rotation of the controller's key](agent-identity.md#the-rotation-of-the-controllers-key).
- The signature of a build and its checks:
  [The builds of the fleet](build-signatures.md).
- A type of vault from an extension, which keeps its own key:
  [Vaults](vaults.md).
- A key in a hardware module or a remote service.
