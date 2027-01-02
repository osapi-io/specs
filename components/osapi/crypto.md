# The crypto of each process

Each process of osapi reports its crypto: the controller, the NATS server and
each agent. FIPS 140-3 mode is a setting of a process, not of the fleet.
`GODEBUG=fips140` sets it when the process starts. Thus the report is per
process.

## The binary

osapi has one binary for each platform. Its build sets `GOFIPS140=v1.26.0`, from
the `[env]` of `.mise.toml`. Through mise, that file gives it to `just`, to `go`
and to the build of the lab. Each workflow that builds osapi reads it from the
same file: CI, the release and the image.
[The flags of a release](xbuild.md#the-flags-of-a-release) tells the `GOFIPS140`
of a build of `osapi xbuild`. A second binary out of FIPS 140-3 mode gives
nothing that `GODEBUG=fips140=off` does not give, so osapi ships none
([ADR 0028](../../adr/0028-one-fips-binary.md)).

The binary links the frozen Go Cryptographic Module v1.26.0, and starts in FIPS
140-3 mode (`DefaultGODEBUG=fips140=on`). In this mode, it uses the approved
algorithms of the module. `GODEBUG` of the process changes the mode:

| `GODEBUG`      | Mode   | What Go does                                                |
| -------------- | ------ | ----------------------------------------------------------- |
| Not set        | `on`   | FIPS 140-3 mode                                             |
| `fips140=off`  | `off`  | The mode is off                                             |
| `fips140=only` | `only` | FIPS 140-3 mode, and it refuses each algorithm not approved |

`just go-fips-build-check` fails when `go version -m` of a binary does not show
the `GOFIPS140` of `.mise.toml` and `DefaultGODEBUG=fips140=on`. The
`fips140=only` CI job runs it on a build, and the release runs it on each binary
while the release is a draft.

## What a report has

The package `internal/cryptoreport` makes the report. A process makes it at its
start, and sends it in each heartbeat. The report has:

- the Go version, and the version of the Go Cryptographic Module, from
  `crypto/fips140.Version()`;
- the mode: `off`, `on`, or `only`, from `fips140.Enabled()` and
  `fips140.Enforced()`;
- each TLS listener of the process: its lowest TLS version, its suites and its
  groups;
- each use of crypto, such as the seal or the API tokens, with `approved` and
  `only_mode`, the `standard` that its algorithm meets, and its `verdict`;
- the gaps: each reason that the process is not in FIPS 140-3 mode with only
  approved algorithms.

The `standard` of an approved algorithm names the standards of its parts. An
example is `FIPS 186-5, FIPS 204` for the signatures of Ed25519 and ML-DSA-65.
Other examples are `FIPS 198-1, FIPS 180-4` for the API tokens, and
`FIPS 197, SP 800-38D` for AES-256-GCM. The suite names the standards of its
signing parts, its seal and its NATS key, so a new suite names its own. A
certificate that [`pki` approves](#where-the-facts-come-from) meets FIPS 186-5.
The `verdict` puts `approved` and `only_mode` in words:

| Verdict                                          | `approved` | `only_mode` |
| ------------------------------------------------ | ---------- | ----------- |
| `approved in FIPS mode`                          | true       | true        |
| `approved in FIPS mode but refused in only mode` | true       | false       |
| `not approved in FIPS mode`                      | false      | any         |

A verdict says that FIPS 140-3 approves the algorithm when the process runs in
FIPS 140-3 mode. It does not say that osapi or its host is certified or
validated. A page, a table or a message says "approved algorithms in FIPS mode",
and never "certified" or "validated". The toolchain lists whether the Go
Cryptographic Module is certified or in process ([The suite](#the-suite)).

A process in mode `off` has one gap that names the reason. When `GODEBUG` has
`fips140=off`, the gap says that the setting of the process turns the mode off,
and that a person removes it. Else the gap says that the build does not start in
the mode. Then the build does not have the `GOFIPS140` of `.mise.toml`. A person
builds it with that value, or sets `GODEBUG=fips140=on`. The build of osapi
starts in the mode, so a process is out of it for one of these two reasons. The
report of the health status, the report of the agents and the reasons of the TLS
sections carry this text. Thus the CLI and the UI show one reason.

The fleet view shows the report. `osapi client health status` has a FIPS column
for each component. `osapi client agent get` has the report of the agent. The
dashboard and the agent card in the UI show a FIPS line, with each gap in its
tooltip. `osapi pki list` and `osapi pki key list` say whether FIPS 140-3
approves the algorithm of each key. The sample of `osapi pki list` in the docs
says `yes` for each key, and a test holds it.

Each agent of `agent list` and `agent get`, and each component of
`health status`, answers two fields: `fips_mode`, `off`, `on` or `only`, and
`fips_approved`. `fips_approved` is true when the mode is `on` or `only`, and
each TLS listener and each algorithm is approved
(`cryptoreport.Report.Approved`). A process that reports no crypto has neither
field. Each section of `pki tls` has both too. `fips` of the health status
counts the processes whose `fips_approved` is true
([Observability](observability.md#a-sub-component-has-an-address-and-a-url)).
`agent get` prints both, and the CLI prints the verdict of a use in place of
`approved` and `only_mode`. `StatusTones` has each verdict, whole, with its
tone. Thus the CLI and the UI show a verdict in the same color. The UI reads the
mode and `fips_approved`, and shows the verdict and the standard of a use that
the API gives ([Crypto](ui.md#crypto)).

`osapi client pki tls` has one section for each process: the controller, the
NATS server and each agent. A section has `expiry` and `days_left` for the
certificate that expires first. `days_left` is -1 when that certificate expired.
Each certificate of `pki cert list` and `pki cert get` has `expiry`: `ok`,
`soon` at 30 days or less, `expired`, or `unknown`.

`pki cert list` gives the certificates in order, the first to expire first. A
certificate that osapi could not read has a `days_left` of null, and is last.
The list also answers `expiry_counts`, the count of each expiry, and `soonest`,
the certificate that osapi read that expires first. With `hostname`, the counts
and `soonest` are of that host. The CLI prints each.

The TLS line of the UI reads `expiry` and `days_left` of a section. The
Certificates page shows the list in its order, with the chips of
`expiry_counts`. The dashboard and the page of an agent show `soonest`
([Certificates](ui.md#certificates)).

## Where the facts come from

The report reads what the process does, not a list that a person keeps:

- **The mode** comes from `crypto/fips140` of the running process.
- **A listener** comes from `config.ServerTLS.Negotiation()`. The server serves
  the same `tls.Config` through `ServerTLS.Config()`. Thus the two cannot
  disagree.
- **A certificate** comes from `pki.ReadCerts`, which reads the key and the
  signature algorithm of the certificate that the process serves.
- **The key of `osapi pki key`** names its use of crypto, and the use says
  whether FIPS 140-3 approves its algorithm.

A listener that sets no groups uses the default groups of crypto/tls. Go does
not export that list. Outside FIPS 140-3 mode it includes X25519, which FIPS
140-3 does not approve. Thus such a listener is approved only in FIPS 140-3
mode, where crypto/tls negotiates only approved suites and groups.

## How a test holds `only_mode` true

An approved algorithm can still fail in FIPS 140-3 only mode. The cause is code
that calls the module in a way that the mode refuses. One use does this now:

| Use                 | Why it fails in only mode           | Issue               |
| ------------------- | ----------------------------------- | ------------------- |
| The JetStream store | nats-server picks its own GCM nonce | osapi-io/osapi#1549 |

Not built (osapi-io/osapi#1549): osapi does not need the store key for a secret
([Each secret on the bus](secrets.md#each-secret-on-the-bus)). Thus in only mode
a validator refuses `nats.server.jetstream.key_file`, with the error in
[The message bus](transport.md#the-streams-are-encrypted-on-the-disk).

NATS JWTs failed until nkeys v0.4.18, which makes a key from a seed in a way
that only mode accepts (osapi-io/osapi#1527).

The `fips140=only` CI job runs the tests of `go_fips_packages`. It holds each
claim:

- A use that claims to work in only mode is in a package that the job tests. A
  unit test reads `go_fips_packages` from the justfile and fails when the
  package is not there.
- For each use that fails, the job runs the same call that the library makes,
  and expects it to fail. When a fix upstream makes the call work, the test
  fails until the use says that it works.

## Post-quantum keys

Each key that seals or signs a record on the bus is a hybrid. It has a classic
part and a post-quantum part from the Go standard library. The seal of a job key
uses HPKE with MLKEM768-P256. Each osapi key that signs has an Ed25519 part and
an ML-DSA-65 part. It signs jobs, responses, registrations, requests of
admission and records of the controller. A quantum computer breaks P-256 and
Ed25519, and ML-KEM and ML-DSA are new, so a hybrid holds while one of its two
parts holds.

### The suite

One table selects each algorithm: the suites in `internal/pki/suite.go`. A row
of the table is a suite. It has a one-byte ID, a name, and the algorithm of each
key:

| ID  | Name     | Signs                 | Seals                                | NATS key |
| --- | -------- | --------------------- | ------------------------------------ | -------- |
| 1   | `hybrid` | Ed25519 and ML-DSA-65 | HPKE MLKEM768-P256, then AES-256-GCM | Ed25519  |

The setting `crypto.suite` names the suite of each key that a process makes: at
its first start, and at each rotation. Its default is `hybrid`. A validator
refuses a name that the table does not have. The code that signs, verifies or
seals takes its algorithms from the table:

- `internal/pki/keypair.go`, the signing key
- `internal/pki/encryption.go`, the encryption key of an agent
- `internal/secret/seal/seal.go`, the seal of a job key
- `internal/controllerkey/follow.go`, the key of the controller that NATS takes
  in `Follower.Take`. It refuses a key with an unknown suite ID, or with the
  wrong size for its suite (`ErrKey`).

The column NATS key names an algorithm only for the report. The nkeys of
`internal/natsauth` and `internal/natsjwt` are Ed25519
([What stays classic](#what-stays-classic)). `internal/cryptoreport/uses.go`
reads the names of the signature, the seal and the NATS key from the table. Thus
the report and the code that signs or seals cannot disagree. A certificate is
not in the table. `internal/config/selfsigned.go` makes an ECDSA P-256 key, and
the report reads the algorithms of each certificate that osapi serves.

Each public key, signature, sealed key and sealed value of osapi starts with the
ID of its suite. A reader reads the ID first, and uses the algorithms of its
row. It refuses an ID that its table does not have, with an error that names the
ID, such as `signature: unknown suite ID 7`. A verifier also refuses a signature
with an ID that is not the ID of the key of the signer. The bytes that a
signature covers start with the ID, and the additional data of a seal has the
ID. Thus a changed ID does not verify or open. A certificate and an nkey name
their algorithm in their own format.

A hybrid signature is the suite ID, the Ed25519 signature, then the ML-DSA-65
signature with the context `osapi-sign-v1`, over the same bytes. A verifier
needs both. It refuses a record when one of the two does not verify.

Each process keeps its private keys in files, each the suite ID and then the
32-byte seed of each part. `agent.skey` and `controller.skey` have the signing
key: the Ed25519 seed, then the ML-DSA-65 seed. `agent.kkey` has the seed of the
MLKEM768-P256 key. A process makes a file that does not exist, then removes
`agent.key`, `controller.key`, `agent.ekey` and `agent.xkey`. Thus an upgraded
agent does not read the PKCS #8 PEM of its old P-256 key as a seed.
`{prefix}.pub` and `agent.epub` keep their names, and each public key in them
starts with the suite ID. A rotation writes `{prefix}.next.skey` and
`agent.next.kkey`. A later suite uses the same files, because the ID tells which
suite a file has.

`pki.FingerprintOfKeys` gives the fingerprint of an agent. It is the SHA-256 of
the public signing key, then the public encryption key. Each starts with its
suite ID. The signing key is the ID, the 32-byte Ed25519 key and the 1,952-byte
ML-DSA-65 key. The encryption key is the ID and the 1,249-byte MLKEM768-P256
key. `pki.FingerprintOf` gives the fingerprint of the controller: the SHA-256 of
its public signing key in the same form. Thus a fingerprint also covers the
suite.

A signature is 3,374 bytes. A public signing key is 1,985 bytes. The public
encryption key of an agent is 1,250 bytes. Each size includes the byte of the
ID.

The FIPS 140-3 status of each algorithm in Go:

| Algorithm                            | Standard                           | Approved in the module |
| ------------------------------------ | ---------------------------------- | ---------------------- |
| ML-KEM-768                           | FIPS 203                           | v1.0.0 and later       |
| ML-DSA-65                            | FIPS 204                           | v1.26.0 and later      |
| Ed25519                              | FIPS 186-5                         | v1.0.0 and later       |
| P-256 ECDH, HKDF-SHA256, AES-256-GCM | SP 800-56A, SP 800-56C, SP 800-38D | v1.0.0 and later       |

HPKE is RFC 9180, not a FIPS standard, and each algorithm in the suite that
osapi uses is approved. `crypto/mldsa` returns an error with the module v1.0.0.
Thus [the binary](#the-binary) links v1.26.0, which the toolchain lists as in
process:

```sh
cat "$(go env GOROOT)"/lib/fips140/{certified,inprocess}.txt
```

### What stays classic

The TLS certificates stay ECDSA P-256, because `crypto/x509` makes no ML-DSA
certificate. The NATS nkeys stay Ed25519, because the NATS protocol uses only
Ed25519. The TLS key exchange is SecP256r1MLKEM768, first in `tlspolicy.Groups`,
so a recorded connection between osapi processes stays closed.

A broken certificate or nkey gives at most a connection to NATS. That connection
gets no secret and runs no command. ML-KEM or the vault key seals each secret,
and an agent runs only a job with the hybrid signature of the controller. The
connection reads what each NATS user reads: facts, results and the audit. An API
token relies on the certificate of the API at the time of the request. The API
tokens (HS256), the vault key and the job key are symmetric keys of 256 bits,
which a quantum computer does not break.

### The switch

v0.4.0 changes each key. The compatibility rule starts at v0.4.0, so it does not
cover the keys of v0.3.0
([ADR 0082](../../adr/0082-each-release-is-compatible-with-the-last-minor.md)).
An upgrade from v0.3.0 does these steps:

1. Let the job queue empty. A record from before has no suite ID, so a reader
   refuses it, and a sealed value from before does not open.
2. Upgrade the controller and the agents. Each process makes its new keys in
   `{prefix}.skey` and `agent.kkey`, and removes its old key files. NATS takes
   the new `controller.pub` as it takes the first key
   ([Who trusts whom](agent-join.md#who-trusts-whom)). `Follower.Take` reads the
   suite ID of the key, and refuses an ID that it does not know.
   `osapi cluster apply` does not do this step. It refuses a host with an old
   key file, and the cluster needs a new install
   ([NATS and the controller on two hosts](reconcilers.md#nats-and-the-controller-on-two-hosts)).
3. Admit each machine again, as in
   [Agent identity](agent-identity.md#an-agent-that-was-admitted-with-an-older-key).
   On each host, delete `enrolled-controller.pub` and restart the agent. The
   agent then sends an enrollment request with its new keys. Admit the new
   fingerprint. The agent gets the hybrid key of the controller with its
   admission.

`osapi pki key rotate` rotates the two parts of a hybrid key together. The
request of a rotation has the hybrid signatures of the current key and the next
key.

When a process makes a key at its start, it writes the audit entry `key.create`
of the actor `system`. The entry has the name and the algorithm of the key, and
the span is `pki.key.create`. The signer makes the keys of the controller: the
request of the controller that makes one is `key.create`, with the span
`signer.load`. The entry and the span do not have the key. A signature and a
seal of the agent change no state, so they have no audit entry and no span of
their own. Each signature and each seal of the controller is a request of its
signer, with its entry and its span
([Audit and spans](signer.md#audit-and-spans)). `osapi pki key list` names the
algorithms of the suite with `approved`. The report also gives `only_mode` and
the module version.

In `internal/controller/endpoints/agent/types.go`, the validators
`suite_signing_key`, `suite_encryption_key` and `suite_signature` check
`public_key`, `encryption_key` and `signature` of the join request. Each reads
the suite ID. It refuses an ID that the table does not have, and a length that
is not the length of its suite. In the hybrid suite, the signing key and the
signature are 2,648 and 4,500 characters in base64. The MLKEM768-P256 key is
1,667 characters in base64url. The doc string of each field gives its size in
bytes in the hybrid suite. The doc string of `controller_public_key` in the
reply says that the key starts with its suite ID.

### A later change of an algorithm

A later change adds a row to the suite table. A release with the new row reads
the records of each suite in its table. Then set `crypto.suite` to the name of
the row, and run the rotations that exist. Each rotation makes its next key in
the suite of the setting, and the current key signs the record of the rotation.
Thus the change needs no new format, no empty queue and no new admission:

| Change                                             | Row                                   | Rotation                                                                  |
| -------------------------------------------------- | ------------------------------------- | ------------------------------------------------------------------------- |
| Pure ML-KEM or pure ML-DSA                         | `hpke.MLKEM768()`, or ML-DSA-65 alone | `osapi pki key rotate --name agent` on each host, and `--name controller` |
| ML-DSA certificates, when `crypto/x509` makes them | none: `internal/config/selfsigned.go` | `osapi pki cert rotate --name api` and `--name nats`                      |
| Post-quantum nkeys, when NATS has them             | the new nkey                          | `osapi nats auth operator update`                                         |

The operator update keeps each nkey of the suite, as it does now. It makes a new
nkey in place of an nkey of a different suite, then signs the credentials again.
Remove a row in a later release, when no key of its suite is left.

## Not covered

The report does not validate osapi. A validation is of a module, not of a
program that uses it. The report tells which algorithms a process uses, and
whether the mode and each algorithm are approved.
