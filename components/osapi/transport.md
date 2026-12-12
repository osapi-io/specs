# The message bus

In osapi, all communication that is not a single HTTP request goes over NATS.
These are all subjects and buckets on one bus:

- the queue that the [job system](job-system.md) describes
- the registration and facts that [agent identity](agent-identity.md) uses
- the [audit trail](audit.md)

**osapi runs the bus itself.** `server.New` in `internal/bus/server/server.go`
starts a NATS server as a goroutine in the process of the controller, through
[nats-server](../nats-server/README.md). It then connects to it through
[nats-client](../nats-client/README.md). The two wrappers are separate
repositories, and neither knows that the other exists. osapi is where they come
together.

Thus there is no broker to install or operate. The cost: the bus stops when the
process that has it stops. `server.New` returns an error if the server does not
start, or if it cannot configure JetStream. The start command returns that
error, and the process exits with a value that is not zero. Thus a controller
that cannot start a bus does not start in a degraded state.

You can also start the bus alone. `osapi nats start` runs the same function
without a controller. A deployment uses this to separate the bus from the API.

## What lives on it

| Name             | Kind         | Holds                                            |
| ---------------- | ------------ | ------------------------------------------------ |
| `JOBS`           | stream       | the job notifications an agent consumes          |
| `job-queue`      | KV bucket    | job definitions and their status events          |
| `job-responses`  | KV bucket    | the signed result an agent writes back           |
| `agent-registry` | KV bucket    | registrations, the only thing targeting resolves |
| `agent-facts`    | KV bucket    | what an agent gathers on its own schedule        |
| `agent-state`    | KV bucket    | drain flags and timeline events                  |
| `file-objects`   | object store | file bodies too large for a KV value             |
| `AUDIT`          | stream       | the audit entries                                |

The life of a job uses two buckets, not one. This is deliberate. The controller
writes a definition and an agent reads it. The agent writes a response and the
controller reads it. With two buckets, neither side writes where the other side
writes. Their TTL is not separate. [The job system](job-system.md) explains
this.

## Two osapi deployments can share one server

None of the names above is fixed. `job.Init` in `internal/job/subjects.go` takes
a namespace. An empty namespace keeps the default `jobs.query` and
`jobs.modify`. A value goes at the start. Thus `osapi` gives `osapi.jobs.query`.

```go
Init("")      // jobs.query, jobs.modify
Init("osapi") // osapi.jobs.query, osapi.jobs.modify
```

Bucket and stream names use the same namespace in a different way.
`ApplyNamespaceToInfraName` joins with a hyphen, not a dot, because a KV bucket
name cannot contain a dot. Thus the namespace `osapi` changes `job-queue` to
`osapi-job-queue`.

Note that one setting has two mechanisms. A subject uses dots, and a bucket name
cannot. Thus the same namespace has two shapes. A person who adds a third kind
of NATS object must select one.

## Who may connect

osapi runs its own NATS server, or connects to a server that somebody else runs.
You configure authentication on each side separately.

| Side                               | Where                                     | Modes                                   |
| ---------------------------------- | ----------------------------------------- | --------------------------------------- |
| osapi's own server                 | `nats.server.auth`                        | `none`, `user_pass`, `nkey`, `operator` |
| a client: the controller, an agent | `controller.nats.auth`, `agent.nats.auth` | `none`, `user_pass`, `nkey`, `creds`    |

**Operator mode is the decentralized JWT model of NATS**, and it is the correct
model for a fleet. An operator signs accounts. An account signs users. The JWT
of each user has its own permissions and expiry.

Each osapi process is its own user: the setup and heartbeat of the server, the
controller, and each agent. To add a host, give it a credential. The
configuration of the server does not change. The server refuses a connection
without a credential that the account signed.

On the server of osapi, `auth.type: operator` takes two files:

- `resolver_file`: the server half of the operator. It has the JWT of the
  operator, the system account and the JWT of each account, as
  `nsc generate config --mem-resolver` writes it. osapi reads it with the config
  parser of NATS. It starts the server from the options that the parser returns,
  and then sets host, port and JetStream on them. It does not copy the fields
  one by one, because NATS keeps the preloaded account JWTs in a field that
  osapi cannot get to.
- `creds_file`: the user for the setup and heartbeat connections of the server.
  The setup connection makes the streams and buckets. Thus it must authenticate,
  as each other connection does.

A client uses `auth.type: creds` with a `creds_file`, which has the JWT and seed
of a user. When osapi does not run the server, `osapi nats setup` makes the
streams and buckets of osapi with the connection of the controller. It is the
one place that creates a bucket from the config, or changes the settings of one
that exists.

The agent and the controller each connect with their own config, and
`jobclient.Connect` opens the job, registry, facts and state buckets. It binds
to a bucket that exists, and creates one only when it is missing. It never
changes the settings of a bucket that exists. Before osapi-io/osapi#1096, each
connection updated each bucket from its own config. The lab hub sets
`nats.kv.ttl: 1h` and the agents set no TTL, so the maximum age of the job queue
changed at each connection. Each change to one hour removed each job older than
one hour at once.

`nsc`, the NATS tool, makes the operator, the accounts and the users. osapi only
reads the files.
[osapi-lab](../osapi-lab/README.md#nats-in-operator-mode-and-the-join) lists the
exact commands, and the Ansible that runs them.

You cannot make a credential narrower than the bucket. An agent needs its own
job subjects. It also needs the JetStream API and the key-value buckets that it
reads and writes. NATS controls key-value access for each bucket, not for each
key. Thus you can limit the NATS permissions of a host to its subjects and those
buckets, and not more.

**Not built yet: osapi gives credentials itself.** Now an operator must learn
`nsc`. osapi can give credentials itself, with commands such as
`osapi nats operator init` and `osapi nats creds add --name agent-web-01`. Then
a user does not need `nsc`. This work waits until the lab runs operator mode
with `nsc`.

## The bus can use TLS

`nats.server.tls` makes the embedded server serve TLS with a certificate, and
`controller.nats.tls` and `agent.nats.tls` make each connection use it. TLS is
off by default. The shapes are the same as each other server and connection of
osapi ([TLS](configuration.md#tls)).

Without TLS, the integrity of a job still holds: the controller signs each job,
it verifies each answer, and a secret is sealed to its agents. But the payload
of a job, the output of a command, the facts and the content of a file cross the
network readable, and `user_pass` sends its password in the clear. Operator mode
sends no seed: the client signs a nonce. Turn TLS on when an agent reaches the
server over a network that you do not control. In the lab, Tailscale encrypts
the traffic.

nats-server needed no change: its options embed the upstream options, so
`TLSConfig` reaches the server as osapi sets it. nats-client takes a
`*tls.Config` since v1.3.0.

## The streams are encrypted on the disk

The embedded server can encrypt each stream and bucket that it keeps in
`store_dir`. The key is a file that the config names:

```yaml
nats:
  server:
    store_dir: /var/lib/osapi/nats
    jetstream:
      key_file: /etc/osapi/nats/jetstream.key
```

`server.New` reads the file and sets `JetStreamKey` in the options of the
server. NATS derives a key for each account from it, and encrypts each file
store with AES-256-GCM: `bus.ServerOptions` sets `JetStreamCipher` to `AES`,
because FIPS 140-3 approves AES-256-GCM and not the server's default,
ChaCha20-Poly1305. The server does not open a stream with no messages that
ChaCha20-Poly1305 encrypted, so a store from before osapi-io/osapi#1528 is
removed, and each agent joins again. In FIPS 140-3 only mode the server still
does not make an encrypted stream, because it makes the GCM with a nonce that it
selects (osapi-io/osapi#1549). With no `key_file`, the server does not encrypt.

`osapi nats key create` makes the key, on the NATS host. It reads `key_file`
from the config, writes 32 random bytes as hex to it with mode `0600`, and makes
its directory with mode `0700`. It refuses to write a file that exists, because
a new key in place of the old key makes each stream unreadable.

```bash
osapi nats key create -f /etc/osapi/osapi.yaml
```

Four things can surprise you:

- **A store with no encryption becomes encrypted.** When a server with a key
  starts on a `store_dir` that has plain files, NATS encrypts each block as it
  loads it. You do not delete the store first.
- **Only the accounts that the server loads become encrypted.** NATS keeps each
  account in its own directory under `store_dir`. A directory of an account that
  the server no longer has stays plain. The lab hub had a `$G` directory from
  before it used operator mode, with plain JSON in it, after each other
  directory was encrypted. Remove such a directory yourself.
- **Only file storage is encrypted.** A stream or a bucket with
  `storage: memory` is not on the disk, so the key does not apply to it.
- **The key is the data.** If the key is lost, or a different key is set, NATS
  cannot load the streams, and the setup of osapi fails to create them again.
  The server does not start, and the files stay on the disk. Keep a copy of the
  key apart from the backup of `store_dir`.

**osapi does not rotate the key.** The rotation of NATS is `JetStreamOldKey`:
the server starts with the new key and the old key, and writes the store again
with the new key. In NATS v2.15.3, the store of a durable consumer opens its key
only with the new key. Thus a stream with a durable consumer does not load, and
the `JOBS` stream has durable consumers. A KV bucket rotates, and `JOBS` does
not. [nats-server #8884](https://github.com/nats-io/nats-server/issues/8884)
reports it, and [osapi #1274](https://github.com/osapi-io/osapi/issues/1274)
adds `old_key_file` when NATS fixes it.

The key protects the files from a person who reads the disk or a backup. It does
not protect a value from a NATS user, because the server decrypts each message
for each user that can read the stream. [Secrets](secrets.md) has the design
that also encrypts each secret for its user.

The key is for the embedded server only. A NATS server that osapi does not run
has its own `jetstream { key }` setting, and `osapi nats setup` does not change
it.

## Nothing on the bus is trusted because it arrived

A job and a response both go as a `SignedEnvelope`, in `internal/job/types.go`.
The envelope has an Ed25519 signature over the payload. An agent verifies it
before it acts. The controller verifies it before it records the result.

Publish access to NATS puts a message on a subject. It does not make the message
run. Thus [agent identity](agent-identity.md) can say that only enrollment
changes a key, and that is true.

## How the bus logs and reconnects

The two wrapper repositories once decided three things that osapi could not
change: trace logging was always on, the startup log went to the default logger
of NATS, and a dropped connection gave no notification. nats-server v1.2.0 and
nats-client v1.5.0 changed all three, and osapi sets them as follows.

**The embedded server logs its debug lines only at debug.** `server.New` in
`internal/bus/server` sets `Debug` when the logger of osapi is at debug, as
`--debug` or `debug: true` sets it. It never sets `Trace`. A trace line is each
protocol message with its payload, such as a sealed job or a credential.

**The startup log goes to the logger of osapi.** nats-server attaches the logger
before the server starts. Thus a port that is in use, or a bad TLS file, is in
the log of the controller.

**Each connection reconnects forever, and logs each change.** nats-client tries
again each two seconds, with no limit, and logs each drop, reconnect and close.
Before nats-client v1.5.0, the upstream library stopped after 60 tries, which is
two minutes. Then the connection closed for good, and the agent stayed
disconnected until it restarted. That is how the lab lost all of its agents on
26 November 2026, when NATS was down for seven minutes.

**A consumer backs off.** A failed fetch waits before it tries again, from 100
ms up to 5 s. Before nats-client v1.5.0 it tried again at once, and a closed
connection made each agent write millions of log lines in each 30 seconds.

**A start with NATS down exits.** The agent and the controller connect, then
open their buckets at once, so `RetryFirstConnect` is off. A process that starts
before NATS fails, and its service manager starts it again: the unit that
`osapi install` writes has `Restart=always`, and its plist and the plists of the
lab have `KeepAlive`. A one-time command, such as `osapi nats setup`, fails at
once on a wrong address.

**An agent runs up to `agent.max_jobs` jobs of each consumer at the same time.**
Before nats-client v1.5.0, `MaxInFlight` did nothing, and each consumer ran one
job at a time. There is no queue group: a JetStream pull consumer has none.

## The server that each process is on

This section is the design of osapi-io/osapi#1680. It is not built yet.

The controller and each agent report the NATS server that they are on, in each
heartbeat. A person reads it in the CLI, the UI and the SDK, not in a log. With
the built-in server, each process is on that one server. NATS can move to a new
host with the same DNS name
([a move to a different NATS server](agent-join.md#a-move-to-a-different-nats-server)).
Then it shows the host that each agent reconnected to. With the cluster of an
admin (osapi-io/osapi#1673), it shows the member that each process is on, and
the other members that it knows.

### The built-in server has a name

`nats.server.name` is the name of the built-in server. `bus.ServerOptions` sets
it as `ServerName` in the options of the server. In operator mode, it sets the
name after it reads `resolver_file`, as it does for the host and the port. When
the key is empty, the name is the host name of the process, from `os.Hostname`.

Without a name, NATS uses the ID of the server as its name. The ID is a public
key of 56 characters, and the server makes a new one at each start. A new name
keeps the JetStream store of a server that is not in a cluster. Thus an upgrade
to the version with the name needs no step. These commands show the two facts.
They start nats-server v2.15.3 with no name, write a key, start the server again
as `hub` on the same store, and read the key. They need `go`, `curl`, `jq` and
the `nats` CLI:

```sh
d=$(mktemp -d)
GOBIN=$d go install github.com/nats-io/nats-server/v2@v2.15.3
serve() { $d/nats-server -a 127.0.0.1 -p 14222 -m 18222 -js -sd $d/js "$@" >/dev/null 2>&1 & sleep 2; }
serve
curl -s 127.0.0.1:18222/varz | jq -c '{server_name, server_id}'
nats -s nats://127.0.0.1:14222 kv add check >/dev/null
nats -s nats://127.0.0.1:14222 kv put check k v >/dev/null
kill %1; wait
serve -n hub
curl -s 127.0.0.1:18222/varz | jq -c '{server_name, server_id}'
nats -s nats://127.0.0.1:14222 kv get check k --raw
kill %1; wait; rm -rf $d
```

```text
{"server_name":"NCVTPK6IYABB3A4CPUKW4IDWO3ISNJPOTDFIHKX4OERPZZRWZTJMLEUJ","server_id":"NCVTPK6IYABB3A4CPUKW4IDWO3ISNJPOTDFIHKX4OERPZZRWZTJMLEUJ"}
{"server_name":"hub","server_id":"NBZRESHQGXMH4FRQEAPLNUKOPM6N4DSU445HVWNY2N4YB3P475N64BJY"}
v
```

NATS refuses a name with a space when the server starts. Thus the validator of
the config refuses it when osapi loads the config, and the error names the key.

### What a process reports

nats-client reads the connection, and `Client.Connection()` returns it
([nats-client](../nats-client/README.md#what-a-consumer-reads-about-the-connection)).
osapi calls NATS only through nats-client
([ARCHITECTURE.md](../../ARCHITECTURE.md#the-transport)), so nats-client changes
first. osapi copies the value into `bus.Connection`, in
`internal/bus/connection.go`. That one type is the field in the registrations
and in the answers of the API, as `cryptoreport.Report` is. Thus the API, the
SDK and the UI use the same names:

| Field            | Is                                                      | From nats.go                          |
| ---------------- | ------------------------------------------------------- | ------------------------------------- |
| `configured`     | each URL that the process was given                     | the URLs of the options               |
| `url`            | the URL of the server that the process is on now        | `ConnectedUrlRedacted`, with no user  |
| `server_name`    | the name of that server                                 | `ConnectedServerName`                 |
| `server_id`      | the ID of that server                                   | `ConnectedServerId`                   |
| `addr`           | the IP address and the port that the URL resolved to    | `ConnectedAddr`                       |
| `version`        | the version of that server                              | `ConnectedServerVersion`              |
| `known`          | the URLs of the other servers that the server announced | `DiscoveredServers`, with no user     |
| `reconnected_at` | the time of the last reconnect, absent before the first | the reconnect handler, in nats-client |

```json
"nats": {
  "configured": ["tls://nats.example.com:4222"],
  "url": "tls://nats.example.com:4222",
  "server_name": "nats-2",
  "server_id": "NAIW73FSLTWVL7QVSBFSL3JY6R5FOOLCAB2ZLOATNGI2BEGHKZAFB267",
  "addr": "192.0.2.12:4222",
  "version": "2.15.3",
  "known": ["nats://192.0.2.11:4222", "nats://192.0.2.13:4222"],
  "reconnected_at": "2026-12-11T09:14:03Z"
}
```

`configured` comes from `controller.nats` for the controller, and from
`nats.server` for the server itself. For an agent, it comes from the join
string, which has `controller.join.url`. Now it has one URL, and
osapi-io/osapi#1673 makes it a list. A config that gives no host shows
`tls://:4222`, and nats.go then connects to `127.0.0.1`.

`known` has URLs, not names. A server announces the client URLs of the other
members of its cluster, and not their names. When the server of a client stops,
the client reconnects to a different member, and the name, the address and the
URL change with it. With the built-in server, `known` is empty. The test of
`Connection()` in nats-client shows this with a cluster of three servers
(osapi-io/nats-client#311):

```sh
go test -run 'TestConnectionPublicTestSuite/TestConnection' ./pkg/client/
```

### Where a person reads it

The controller and the NATS server put the connection of their client in
`job.ComponentRegistration`, through `internal/heartbeat`. An agent puts it in
`job.AgentRegistration`. Each heartbeat reads the connection again, each 10
seconds, so a reconnect shows at the next heartbeat. The connection is a report,
as the process metrics are. Thus `job.RegistrationSigningBytes` does not sign
it. The NATS server reports the connection of its setup user to itself. Thus its
row shows the name of the server, and a person can find that name in the rows of
the other processes. The controller reports its main connection, the one that
carries the jobs. It does not report the connections of the auth callout and of
the revocation.

| Where                        | Shows                                                                   |
| ---------------------------- | ----------------------------------------------------------------------- |
| `osapi client agent get`     | each field, as a section named NATS                                     |
| `osapi client agent list`    | `server_name` and `addr` in a NATS column                               |
| `osapi client health status` | `server_name` and `addr` of each component in a NATS column             |
| `osapi client health status` | the connection of the controller that answered, as a section named NATS |
| the SDK                      | `AgentInfo.NATS`, `ComponentEntry.NATS` and `StatusResponse.NATS`       |
| the dashboard of the UI      | a NATS line on each agent card and on the controller card               |

A table shows only the fields that do not have the tag `table:"-"`:
`server_name` and `addr` ([the CLI](cli.md#output-comes-from-the-output-type)).
Thus a row shows the server that the process is on, such as
`nats-2 192.0.2.12:4222`. A section shows each field. `reconnected_at` has
`render:"age"`, so the section shows the time since the reconnect.

Now the top-level `nats` of the health status has two fields, the URL and the
version of the server. The controller that answered reads them at the request.
It becomes a `bus.Connection` that the same controller reads at the request. It
has no `render:"-"`, so `health status` prints it as a section. No command shows
one controller. Thus this section is the one place where the CLI prints each
field of a controller. The top-level `version` is also the version of the
controller that answered
([observability](observability.md#a-sub-component-has-an-address-and-a-url)).
The NATS card of the dashboard keeps its line, the version and the URL, from
this field.

The generator of the SDK writes the fields from the spec. A NATS line of the UI
is `nats-2 · 192.0.2.12:4222`. Its tooltip has the configured URLs, the ID, the
known servers and the time of the last reconnect. The agent card reads `nats` of
its agent. The controller card reads `nats` of the registry entry of the
controller, as its header reads the other fields of that entry.

### No secret, no audit entry, no new span

nats-client makes each URL from a host and a port, and gives the credentials as
options. Thus no URL has a user, a password or a token now. `Connection()` also
removes the user part of each URL that it gives. nats.go reads the user of a URL
with no password as a token, and `ConnectedUrlRedacted` replaces only a
password. Thus without the removal, a token URL from the list of
osapi-io/osapi#1673 puts the token in each heartbeat. A test of nats-client
connects with a user and a password, and with a token in the URL, and checks
that no field has either. A test of osapi checks the registration of each
process for the credentials of its config.

The change adds no write. It adds a field to the registration that each
heartbeat writes now, and fields to three answers. Thus it adds no audit entry.
The audit trail records the two reads of the agents, `GET /api/agent` and
`GET /api/agent/{hostname}`, as it records each authenticated request
([the audit trail](audit.md)). It does not record `GET /api/health/status`, as
it does not record the probes: `excludedAuditPaths` in
`internal/controller/api/middleware_audit.go` skips each path under
`/api/health`.

`Client.Connection()` reads the state of the connection in the process. It sends
nothing to the server, so it has no span. The heartbeat writes outside a trace,
and makes no span, as before. `agent.list` and `agent.get` keep their spans
([observability](observability.md#tracing-carries-across-the-queue)).

### What teaches it

- `references/health.md` of the `osapi-operations` skill tells which server each
  process is on: `.nats` and `.registry[].nats` of `health status --json`, and
  `.nats` of `agent get --json`.
- `docs/docs/sidebar/operate/nats.md` tells how to read the server of each
  process, and `nats.server.name`. The reference of the config comes from the
  `doc` tag of `nats.server.name`. The pages of the endpoints and of the SDK
  come from `samples.go` of `agent` and of `health`, which get a `nats` value.

### How the tests show it

In nats-client, a test with a real server reads `Connection()`: the configured
URL, the name, the ID and the address. A test with a cluster of three servers
reads `known`, stops the server of the client, and reads the new server and
`reconnected_at`.

In osapi, unit tests show that `bus.ServerOptions` sets the name, and the host
name when the key is empty. The validator refuses a name with a space. Each
heartbeat puts the connection in the registration.

A new integration scenario reads `health status --json` and `agent get --json`
of the target. `server_name` is the host name that `os.Hostname` gives to the
test. In CI and in the lab, the test runs on the host of the NATS server, and
neither config sets `nats.server.name`. `addr` and each `configured` URL have a
value, and `server_id` starts with `N`. osapi-io/osapi#2230 has the check in the
lab, with the value that each process of the lab shows.

## Where this connects

[The job system](job-system.md) tells what the bus carries, and why
at-least-once delivery has an effect on all later steps.
[Agent identity](agent-identity.md) tells what the signatures protect.
[Configuration](configuration.md) tells where the namespace, the bucket names,
the auth mode and the key of the store come from.

______________________________________________________________________

Written from `internal/bus/server/server.go`, `internal/cli/commands/natskey/`,
`internal/bus/setup.go`, `cmd/nats_setup.go`, `internal/bus/bus.go`,
`internal/job/subjects.go`, `internal/job/config.go` and
`internal/job/types.go`.
