# The crypto of each process

Each process of osapi reports its crypto: the controller, the NATS server and
each agent. FIPS 140-3 mode is a setting of a process, not of the fleet.
`GODEBUG=fips140` sets it when the process starts. Thus the report is per
process.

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
  `only_mode`;
- the gaps: each reason that the process is not in FIPS 140-3 mode with only
  approved algorithms.

The fleet view shows the report. `osapi client health status` has a FIPS column
for each component. `osapi client agent get` has the report of the agent. The
dashboard and the agent card in the UI show a FIPS line, with each gap in its
tooltip. `osapi pki list` and `osapi pki key list` say whether FIPS 140-3
approves the algorithm of each key.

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

Not built: osapi-io/osapi#2171. Each key that seals or signs a record on the bus
becomes a hybrid. It has a classic part and a post-quantum part from the Go
standard library. The seal of a job key uses HPKE with MLKEM768-P256, in place
of P-256 ECDH. Each osapi key that signs has an Ed25519 part and an ML-DSA-65
part. It signs jobs, responses, registrations, requests of admission and records
of the controller. A quantum computer breaks P-256 and Ed25519, and ML-KEM and
ML-DSA are new, so a hybrid holds while one of its two parts holds.

A hybrid signature is the Ed25519 signature, then the ML-DSA-65 signature with
the context `osapi-sign-v1`, over the same bytes. A verifier needs both. It
refuses a record when one of the two does not verify, as it refuses a bad
signature now. `agent.mkey` and `controller.mkey` keep the 32-byte seed of each
ML-DSA-65 key, and `agent.ekey` the seed of the MLKEM768-P256 key. A signature
is 3,373 bytes (64 now). A public signing key is 1,984 bytes (32 now). The
public encryption key of an agent is 1,249 bytes (65 now).

The FIPS 140-3 status of each algorithm in Go:

| Algorithm                            | Standard                           | Approved in the module |
| ------------------------------------ | ---------------------------------- | ---------------------- |
| ML-KEM-768                           | FIPS 203                           | v1.0.0 and later       |
| ML-DSA-65                            | FIPS 204                           | v1.26.0 and later      |
| Ed25519                              | FIPS 186-5                         | v1.0.0 and later       |
| P-256 ECDH, HKDF-SHA256, AES-256-GCM | SP 800-56A, SP 800-56C, SP 800-38D | v1.0.0 and later       |

HPKE is RFC 9180, not a FIPS standard, and each algorithm in the suite that
osapi uses is approved. `crypto/mldsa` returns an error with the module v1.0.0,
which the `osapi-fips` build links now. Thus that build links v1.26.0, which the
toolchain lists as in process, not certified:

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
connection reads what each NATS user reads now: facts, results and the audit. An
API token relies on the certificate of the API at the time of the request. The
API tokens (HS256), the vault key and the job key are symmetric keys of 256
bits, which a quantum computer does not break.

### The switch

osapi keeps no compatibility. One release changes each key:

1. Let the job queue empty. A reader refuses a record with one signature, and a
   sealed value from before does not open.
2. Upgrade the controller and the agents. Each process keeps its Ed25519 key and
   makes its ML-DSA-65 key. An agent makes its MLKEM768-P256 key in place of its
   P-256 key.
3. An agent with a new fingerprint and no ML-DSA-65 key of the controller is
   pending again, and sends an enrollment request. Admit each machine again, as
   in
   [Agent identity](agent-identity.md#an-agent-that-was-admitted-with-an-x25519-key).

`osapi pki key rotate` rotates the two parts of a hybrid key together. The
request of a rotation has the hybrid signatures of the current key and the next
key.

When a process makes a key at its start, it writes the audit entry `key.create`
of the actor `system`. The entry has the name and the algorithm of the key, and
the span is `pki.key.create`. The entry and the span do not have the key. A
signature and a seal change no state, so they run in the spans that they run in
now. `osapi pki key list` and the report name the new algorithms, with
`approved` and `only_mode`, and the report gives the module version. No command
changes, so no skill reference changes.

## Not covered

The report does not validate osapi. A validation is of a module, not of a
program that uses it. The report tells which algorithms a process uses, and
whether the mode and each algorithm are approved.
