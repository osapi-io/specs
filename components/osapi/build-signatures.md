# The builds of the fleet

A build of [osapi xbuild](xbuild.md) has no release, so it has no attestation of
the release workflow. The fleet signs it instead. Each controller keeps a build
key, and signs a build for a person with `build:sign`. Each place that puts a
binary on a host checks it. It takes a release whose attestation verifies, or a
build that a key of the fleet signed. `--allow-unsigned` takes a development
build ([ADR 0040](../../adr/0040-fleet-build-signatures.md)).

A signature proves that a person with `build:sign` built this binary with these
extension versions. It also proves that an admin approved each module at its
version with its `go.sum` hash
([The approval of an extension](extensions.md#the-approval-of-an-extension)). It
is separate from the provenance of a release of osapi. It does not vouch for the
code of an extension: the module path, the checksum database and
[the kill switch](extensions.md#the-kill-switch) do that part. An approval
covers the declared powers of the code. They include the steps, the calls and
the groups that a part gets from the behaviors that it requires. An example is
the `write` step of `managedfile`. On a host, the
[policy of the agent](security-policy.md) holds the code of a part to them. The
powers include the settings of the sandbox that a part turns off. They also
include the settings that a required behavior turns off for the steps and the
calls that it grants. They also include its root-equivalent calls and steps.
These let the code do more than its files and programs.

A signature does not protect against a compromised controller. The signer of the
controller keeps the build key, and signs each build that the controller asks
for. Thus a person who controls the controller can sign each build. That person
can also already run each job as root on each agent, so a signature adds no
limit there. The code of an extension in the controller cannot read the key
([The signer of the controller](signer.md)).

## The build key

The build key is a hybrid signing key of [the suite](crypto.md#the-suite), as
the controller key is. The signer of each controller keeps the key in
`signer.key_dir`, beside the controller key. The private key is in `build.skey`,
and the public key is in `build.pub`, each with mode 0640 and the group
`osapi-admin`. The private key does not leave the signer. `internal/buildkey`
has the key, the list of the keys, and the bytes that a signature covers. In the
controller, the key is a `pki.Manager` whose holder is the signer, and
`Key.Sign` asks the signer.

A controller makes its build key at its first start, when the signer has none.
`osapi install` starts the controller, so the install of a controller makes the
first key. The request that makes it writes the audit entry `key.create` of the
actor `system`, with the span `signer.load`, at once.

A rotation asks the signer for the new key as `build.next.skey` and
`build.next.pub`. Then the signer moves the two files in place of the old key.
The controller key rotates in the same way
([The rotation of the controller's key](agent-identity.md#the-rotation-of-the-controllers-key)).
A rotation that stops before the moves keeps the old key. At the next start, the
controller finishes the moves of a rotation that stopped between them, and
removes a new key that did not move.

The fleet keeps the public part of each key in the key `build-keys` of the
reconcile bucket:

| Field                     | What it is                                                     |
| ------------------------- | -------------------------------------------------------------- |
| `number`                  | 1 for the first key, and one more for each key after it        |
| `controller`              | the hostname of the controller that has the private key        |
| `public_key`              | the public key, which starts with the ID of its suite          |
| `created_at`              | when the controller made the key                               |
| `revoked_at`,`revoked_by` | who revoked the key and when; absent for a key that is valid   |
| `signs`                   | in the API only: the newest key of its controller, not revoked |

At each start, a controller enters its key in the list when the list does not
have it. A write reads the list and writes it over the revision that it read. It
tries three times at most, as the deny list of the extensions does. Each
controller has its own key, so a fleet with two controllers has two keys that
sign.

```bash
osapi client build key list                  # each key, its controller, SIGNS, REVOKED
osapi client build key create                # a key, when the controller has none that signs
osapi client build key rotate --number 2     # a new key in place of key 2, which signs
osapi client build key revoke --number 1     # a signature of key 1 is not valid
```

`create` refuses a controller with a key that signs, with a 409: rotate it.
`rotate` refuses a key that the controller does not sign with, with a 409. It
refuses a key that the fleet does not have, with a 404. The old key stays in the
list, and its signatures stay valid until a person revokes it. `revoke` keeps
the first revocation of a key. A controller whose key is revoked signs nothing
until a person makes a key. The three writes are `AdminOnly`, with
`build:write`.

## The signature

`POST /api/build/signature` signs a build with the key of the controller that
answers. It needs `build:sign`, which only the admin role has, and has no
command: `osapi xbuild --sign` and `osapi cluster apply` call it.

```json
{
  "sha256": "9b74c9897bac770ffc029102a200c5de3a1b2c4d5e6f708192a3b4c5d6e7f809",
  "release": "v1.4.0",
  "extensions": [
    {
      "module": "github.com/acme/osapi-backup",
      "module_version": "v0.4.0",
      "sum": "h1:2Fm3W0E0IlqmEbmNHhv5k6sMFqlpdT6rH4uW+wgRyMs="
    }
  ]
}
```

`release` is the release whose attestation the caller checked: `cluster apply`
gives it for a binary of a release. `extensions` is the module of each
extension, with its version and its `go.sum` hash. `parts` is each extension of
the modules, with its module and its declared powers. They come from
`-X main.parts` of the build information ([The command](xbuild.md#the-command)).
The signature covers the number of the key, the SHA-256 and the release. It also
covers the subject of the token, the time, and each module by path, after the
domain `osapi-build-v1`. It does not cover `parts`. Each text is quoted, so no
text can end a line.

The controller does not sign a build with the module of an extension that the
[deny list](extensions.md#the-kill-switch) disables at the version of the
module. After the check of its key, it reads the deny list. When the list has
entries, it reads the extensions that the agents and the controllers report.
They and `parts` give the module of each extension, because an entry names the
extension, not its module. A module of the build whose extension an entry
disables, with no version or with the version of the module, is `ErrDenied`, a
409\. The error names the module, who disabled the extension, when and why. An
entry of a different version does not refuse the build. An entry of an extension
that neither names refuses no build, because the controller does not know its
module. A list that does not read is a 500, and the controller signs nothing.

Then the controller signs the build only when the
[approval list](extensions.md#the-approval-of-an-extension) has an approved
entry of each module at its version with its hash:

| The entry of the module                  | The answer                                            |
| ---------------------------------------- | ----------------------------------------------------- |
| approved, with the same hash             | the signature                                         |
| none, or approved with a different hash  | a pending entry, with `parts` of the module, then 409 |
| pending                                  | `ErrPending`, a 409 that names the request            |
| denied                                   | `ErrDenied`, a 409 with who denied it, when and why   |
| a module with no hash, such as `(devel)` | `ErrNoSum`, a 409: no approval covers it              |

The 409 of `ErrPending` names each module that waits with the ID of its request,
and the command that approves it. A person runs `xbuild --sign` or
`cluster apply` again after the approval. A list that does not read is a 500. A
build of a release has no module, so it needs no approval.

The controller keeps the signature in the key `build-signature.<sha256>` of the
reconcile bucket, in place of a signature of the same build. The answer also has
the public key of the build key, and its endorsement. The endorsement is the
signature of the controller key over the number and the fingerprint of the build
key, after the domain `osapi-build-key-v1`. A host that trusts the controller
key trusts the build key with it, with no request. The controller makes the
endorsement at each answer, with its current key. A host checks it with its
current controller key. Thus a `.sig` file from before a rotation of the
controller key does not pass: get the signature again.

`osapi client build signature get --sha256 <sha256> --json` gives the same
answer. It is a 404 for a build with no signature, and a 409 for a signature of
a revoked key. Its JSON is the file `<binary>.sig` that `osapi install` checks.

### The extensions of a build

The signer and each check read the modules of a build from its bytes. `xbuild`
puts `-X main.with=<package>,<package>` in the `-ldflags` of the build, and the
build information of the binary keeps the flag. `extensions.Built` maps each
package to the module that has it, with its version and its hash, as
`osapi extension list` does. A module that a `replace` points to a directory has
the version `(devel)` and no hash. A binary that `xbuild` did not build has no
module.

## The checks

| Where                 | It takes                                                                  | The trust                                         |
| --------------------- | ------------------------------------------------------------------------- | ------------------------------------------------- |
| An agent upgrade      | a binary of the object store that a key of the fleet, not revoked, signed | the reconcile bucket, which the controller writes |
| `osapi install`       | a release whose attestation verifies, or `<binary>.sig` beside the binary | a controller key of the host                      |
| `osapi cluster apply` | a release whose attestation verifies, or a binary that it signs           | the controller of the config of the CLI           |

`--allow-unsigned` of each of them takes a development build.

### An agent upgrade

[The binary of an upgrade](install.md#the-binary-of-an-upgrade) gets the object
first, as the agent. Then it reads the signature of the SHA-256 and the build
keys through `h.Builds`, before it writes the object at `Staged`.
`allow_unsigned` skips the check. The agent role reads `build-keys` and
`build-signature.>` of the reconcile bucket, and nothing writes them but the
controller. `buildkey.Check` passes when the fleet has the key and the key is
not revoked. The signature must name the SHA-256 and the modules of the build
information of the object, and the key must have signed the statement. Else the
job fails with `ErrUnsigned` and the reason. The step checks the SHA-256 of the
bytes that it copies, so the bytes are the signed bytes.

The agent cannot reach Sigstore, so it checks no attestation of a release.
`cluster apply` signs a release after its attestation passed, with its version.
A release that a person uploads by hand needs `--allow-unsigned`, after the
person verified it
([Join a machine with no SSH](agent-join.md#join-a-machine-with-no-ssh)).

The Cluster spec has `allow_unsigned`, which `cluster apply --allow-unsigned`
writes. The reconciler gives it to each `install update` that has a binary.

### osapi install

`osapi install` checks this binary when the host has an install of a different
binary of a component of the run. The sums of `/var/lib/osapi/osapi.sha256` tell
it ([A second run](install.md#a-second-run)). A host with no sums file has no
install, and takes the binary, because the first install trusts the binary that
the person gives it. A sums file that does not read stops the install. A host
whose sum is this binary needs no check.

Else the install takes the binary when `<binary>.sig` beside it is a signature
of the fleet of its SHA-256 and its modules. The controller key of the agent,
`enrolled-controller.pub`, or of the controller of the host, `controller.pub`,
must have endorsed the build key. The file has the build key, so the host needs
no request, and it does not see a revocation. Else it takes a release of its own
version whose attestation verifies, with the check of `cluster apply`, which
needs GitHub and `tuf-repo-cdn.sigstore.dev`. Else it refuses, with
`ErrUnsigned` and both reasons. A binary cannot check itself, so the check finds
a mistake: the person who runs `osapi install` is root.

### osapi cluster apply

At its start, `cluster apply` reads the Cluster spec through the config of the
CLI ([osapi cluster apply](reconcilers.md#osapi-cluster-apply)). When that
controller answers, it signs each binary before the copy to a host, and copies
the signature beside the binary as `/usr/local/bin/osapi.sig`. It also copies
the signature to a host that already has the binary, so the install of that host
takes it. After the upload of each binary to the object store, it signs the
binaries that it did not sign yet. It signs each platform one time in a run.

When that controller does not answer, `cluster apply` refuses a build for a host
that has osapi, before the copy. The install of that host refuses a binary with
no signature. It copies a release whose attestation verifies, because the
install checks the release. The first run has no controller, and its hosts have
no osapi: it signs after the upload, and the first install trusts the binary.
One run with a build of `xbuild` installs, signs and rolls out.

`--allow-unsigned` signs nothing, gives `--allow-unsigned` to each
`osapi install`, and writes `allow_unsigned` in the spec.

## Who built a host

Each agent reports the SHA-256 of its binary in its signed registration, as
`binary_sha256`. The agent reads it at its start, from `os.Executable`. Each
controller reports the SHA-256 of its binary in its registration too, which
nothing signs. The API looks up the signature of the SHA-256, and gives `build`
beside `version`. `buildkey.Of` makes the words for the agent and for the row of
a controller in the health status:

| `build`                                          | The binary                                   |
| ------------------------------------------------ | -------------------------------------------- |
| `release v1.4.0`                                 | a release that a key of the fleet signed     |
| `built by this fleet, key 2`                     | a build that key 2 signed                    |
| `signed by key 1, which is revoked`              | a build of a key that a person revoked       |
| `signed by key 9, which the fleet does not have` | a signature of a key that is not in the list |
| `not signed`                                     | a binary that the fleet has no signature of  |

`build` is absent when the process reports no SHA-256, or when the controller
cannot read the signatures. `osapi client agent get` and `agent list` show it
beside VERSION, and `osapi client health status` shows it in the BUILD column of
each controller. The SDK has it in `AgentInfo` and in the `ComponentEntry` of a
controller. The UI shows it beside the version on the agent list and on the page
of an agent
([Agents and the page of an agent](ui.md#agents-and-the-page-of-an-agent)). The
dashboard row of the controller shows it too. A release that a person put on a
host with `install.sh` alone has no signature of the fleet, so it shows
`not signed`.

## Audit and spans

- Each request of the build group writes the audit entry of the API, with the
  subject of the token. These are the three writes of a key and each signature.
  The body of a signature has the SHA-256 and the modules, and no key.
- Each key that the signer makes for a controller writes `key.create` and the
  span `signer.load`, with no key. The target is `build`, or `build.next` for a
  rotation. Each signature and each endorsement is a request of the signer, with
  the entry `signer.sign` and its span
  ([Audit and spans](signer.md#audit-and-spans)).
- The job client writes the spans `build.key.list`, `build.key.update`,
  `build.signature.get` and `build.signature.put`. The last has `osapi.sha256`
  and `osapi.build.key`, and no key and no signature.
- `osapi xbuild --sign` makes the span `xbuild.sign`, and `cluster apply` makes
  `cluster.sign` for each platform, with `osapi.platform`, `osapi.sha256` and
  `osapi.build.key`.
- A signature that the deny list or a denied module refuses is the 409 of the
  audit entry of the API. The span of the request has `osapi.build.denied`, the
  module and its version, and no key.
- A signature that waits for an approval is the 409 of the audit entry of the
  API, which has the modules of the body. The span of the request has
  `osapi.build.pending`, each module that waits with its version. The job client
  writes the pending entries in the span `extension.approval.request`.
- A refusal of a check of a binary changes nothing, so it writes no entry. The
  job of an agent upgrade that fails has its error in the result of the job.

## What a user learns without the source

The `osapi-operations` skill names each command with its `--json` use.
`references/keys.md` has `osapi client build key`,
`osapi client build signature get`, the refusal of a disabled extension, and
what a signature does not protect. `references/binary.md` has `xbuild --sign`.
`references/components.md` has `cluster apply --allow-unsigned` and the check of
`osapi install`. `references/fleet.md` tells `build` of `agent get`. The `osapi`
skill tells `install update --allow-unsigned`. The guide
`operate/secure/verify-a-release.md` has the builds of the fleet, with the same
two points.

## What this page does not cover

- The attestation of a release:
  [The files of a release](install.md#the-files-of-a-release).
- A command that signs a binary of the object store by hand. The sign route has
  no command, because the CLI has no flag for a list of objects.
- The approval list and its commands:
  [The approval of an extension](extensions.md#the-approval-of-an-extension).
- The UI of the build of a host.
