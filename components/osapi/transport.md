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

- `resolver_file`: the server half of the operator. It has these, as
  `nsc generate config --mem-resolver` writes them:

  - the JWT of the operator
  - the system account
  - the JWT of each account

  osapi reads it with the config parser of NATS. It starts the server from the
  options that the parser returns, and then sets host, port and JetStream on
  them. It does not copy the fields one by one, because NATS keeps the preloaded
  account JWTs in a field that osapi cannot get to.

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
connection updated each bucket from its own config. The lab hub had
`nats.kv.ttl: 1h` and the agents had no TTL, so the maximum age of the job queue
changed at each connection. Each change to one hour removed each job older than
one hour at once.

`nsc`, the NATS tool, can make the operator, the accounts and the users.
[osapi-lab](../osapi-lab/README.md#nats-in-operator-mode-and-the-join) does not
use it, because `osapi install` makes them.

You cannot make a credential narrower than the bucket. An agent needs its own
job subjects. It also needs the JetStream API and the key-value buckets that it
reads and writes. NATS controls key-value access for each bucket, not for each
key. Thus you can limit the NATS permissions of a host to its subjects and those
buckets, and not more.

Each agent and each join user has an inbox of its own, `_INBOX_<role>_<id>`, and
subscribes only to it. The controller and setup keep `_INBOX`.
[What each NATS setup needs](agent-join.md#what-each-nats-setup-needs) tells the
template of the inbox, and how the NATS server of osapi signs its account again
at its start.

osapi also makes the credentials itself, so a user does not need `nsc`.
`osapi nats auth operator create` makes the operator, the account and a
credential for each role. `osapi nats auth password create` makes a credential
for each role on a server with static users ([agent join](agent-join.md),
osapi-io/osapi#1420).

### What the controller takes from NATS

The NATS server and the controller run as two users
([A user for each component](install.md#a-user-for-each-component)). One
agreement crosses the two users, and the install makes it. Neither component
reads the private directory of the other.

The credentials. In operator mode, NATS makes the operator, the account and the
credentials of each role in `nats-auth` at its first start.

The controller cannot read that directory. Thus `osapi install`, as root, copies
the files that the controller uses into `/var/lib/osapi/controller/nats-auth`,
with the owner `osapi-controller`, the group `osapi-admin` and mode 0640. The
files are `controller.creds`, `system.creds`, `agent-signing.nk`,
`join-signing.nk`, `account.pub`, `operator-signing.nk` and `account.jwt`. Its
config names each copy, and the controller reads `account.pub` beside
`join-signing.nk`. `operator.nk`, `account.nk` and `setup.creds` stay with NATS.
When NATS has no `nats-auth`, such as with static users, the install copies
nothing, and the admin gives the controller its auth in its config.

The certificate. NATS makes, keeps and switches its own certificate
(osapi-io/osapi#2259). The controller only decides, and signs the record
([A rotation of the NATS server's certificate](agent-join.md#a-rotation-of-the-nats-servers-certificate)).
Thus the controller unit has no supplementary group of NATS, and
`ReadWritePaths=` has only `/var/lib/osapi/controller`. The `tls` directory in
`nats.server.key_dir` has mode 0711, and the key of NATS has mode 0600,
`config.NATSKeyMode`.

`nats.crt` has mode 0644, as the certificate of each server has.
`config.TrustLocal` gives it as the `ca_file` to a client on the same host that
has no `ca_file` and no `fingerprint`. These clients are the controller and an
agent with no NATS join string (`nats://` or `tls://`). An agent with an
[`osapi://` join](agent-join.md#the-join-over-https) also gets this `ca_file`
(osapi-io/osapi#2184). Mode 0711 lets a client pass through `tls` to `nats.crt`.
The install still refuses a config of the agent that gets this `ca_file`, or the
credentials of NATS ([A second run](install.md#a-second-run)).

## A NATS cluster that an admin runs

This section is the design of osapi-io/osapi#1673. These parts are built:

- the refusal of a cluster (osapi-io/osapi#2254)
- the lists of URLs (osapi-io/osapi#2256)
- the trust of the join (osapi-io/osapi#2258)
- `nats.replicas` (osapi-io/osapi#2260)
- the tests on a cluster (osapi-io/osapi#2261)

[The cluster of the lab](../osapi-lab/README.md#the-nats-cluster) is three
servers on one VM (osapi-io/osapi-lab#166).

The embedded server is one server, for a small install. osapi does not make it a
cluster. If it did, osapi would manage the routes, the replicas and the recovery
of the cluster ([ADR 0005](../../adr/0005-embedded-nats-one-server.md)). When
the jobs must continue after a server stops, an admin runs a NATS cluster, and
the controller and the agents connect to it. `osapi cluster apply` cannot reach
this shape yet, because the cluster file has no key for a NATS that osapi does
not install. The shape is supported when `apply` reaches it with a key of the
file ([ADR 0070](../../adr/0070-cluster-apply-is-the-contract.md),
osapi-io/osapi#2298).

| NATS                | A stop of one server                                           | Who runs NATS                                                 |
| ------------------- | -------------------------------------------------------------- | ------------------------------------------------------------- |
| the embedded server | stops the jobs until the server starts again                   | osapi, in the controller or in `osapi nats start`             |
| an admin's cluster  | moves each client to a different server, and the jobs continue | the admin: the servers, their upgrades and their certificates |

These commands show a cluster of nats-server v2.15.3. They start three servers,
make a bucket with three replicas, write a key, stop the first server, and read
the key. They need `go` and the `nats` CLI:

```sh
d=$(mktemp -d)
GOBIN=$d go install github.com/nats-io/nats-server/v2@v2.15.3
routes=nats://127.0.0.1:16221,nats://127.0.0.1:16222,nats://127.0.0.1:16223
for i in 1 2 3; do
  $d/nats-server -n nats-$i -a 127.0.0.1 -p 1422$i -js -sd $d/js$i \
    --cluster_name c --cluster nats://127.0.0.1:1622$i --routes $routes >/dev/null 2>&1 &
done
s=nats://127.0.0.1:14221,nats://127.0.0.1:14222,nats://127.0.0.1:14223
until nats -s $s kv add check --replicas 3 >/dev/null 2>&1; do sleep 1; done
nats -s $s kv put check k v >/dev/null
kill %1; sleep 3
nats -s $s kv get check k --raw; echo
nats -s $s kv info check | grep -E 'Leader|Replica:'
kill %2 %3; wait; rm -rf $d
```

```text
v
                 Leader: nats-3
                Replica: nats-1, current, OFFLINE, seen 3.04s ago
                Replica: nats-2, current, seen 63ms ago
```

### The embedded server refuses a cluster

osapi's config has no setting of a cluster. In operator mode,
`bus.ServerOptions` starts from the options that the config parser of NATS reads
from `resolver_file`. A `cluster` block in that file gives a cluster port and
its routes, and the server would start as a member of a cluster.
`bus.ServerOptions` refuses a file with a cluster, a route, a gateway or a
`leafnodes` block with remotes, with `ErrCluster`. Thus `server.New` refuses to
start. The error and the NATS page of the docs send the admin to run their own
NATS servers. A unit test shows the refusal for each of the four.

### Each connection has a list of URLs

`urls` replaces `host` and `port` in each NATS connection of the config,
`config.NATSConnection`. The controller, an agent, and each command that
connects as the controller, such as `osapi nats setup`, use it.
`controller.join.urls` replaces `controller.join.url`. When it is empty, the
join has `nats.server.url`. `nats.server.url` stays one URL, because the
embedded server is one server. The default of each list is
`tls://localhost:4222`, and `osapi agent start` has `--agent-nats-urls`.

```yaml
controller:
  nats:
    urls:
      - tls://nats-1.example.com:4222
      - tls://nats-2.example.com:4222
      - tls://nats-3.example.com:4222
    tls:
      enabled: true
      ca_file: /etc/osapi/nats/ca.crt
  join:
    urls:
      - tls://nats-1.example.com:4222
      - tls://nats-2.example.com:4222
      - tls://nats-3.example.com:4222
```

Each URL of a list has the same scheme, and `tls://` goes with
`tls.enabled: true`. A URL has no user and no password, because the credentials
are in `auth`. The rule `urls` of `osapi config validate` refuses a list that
does not agree. Its error names the host, never the credentials.
`bus.ConnectionOptions` gives the list to nats-client v1.12.0 as `Options.URLs`,
in place of `Host` and `Port`
([nats-client](../nats-client/README.md#the-servers-of-a-connection)). With a
`ca_file`, the check of the certificate of each server uses `server_name`, or
the name that the connection dialed.

nats.go connects to the URLs of the list in a random order, and tries the next
URL when a server does not answer. After it connects, the server gives the
client URLs of the other members of the cluster. nats.go adds them to its list
for each reconnect. A process that starts again starts from its configured list.
The heartbeat of each process shows the server that it moved to
([the server that each process is on](#the-server-that-each-process-is-on)).

One DNS name with an address for each server also operates as a list. nats.go
looks up each address of a name. It tries them in a random order (`createConn`
in nats.go v1.56.0).

The local audit entry of `osapi nats setup`, `nats.setup`, has the URLs as its
target. The output of `osapi nats setup` has `urls`.

### The join string names each server

```text
tls://nats-1.example.com:4222,nats-2.example.com:4222,nats-3.example.com:4222?token=<token>&creds=<creds>&ca=<ca>&ns=osapi
```

The hosts are in the authority, with a comma between them, and the string has
one scheme. Thus two servers cannot have different schemes.
`config.SplitNATSJoin` splits the hosts before it reads the string, because
`url.Parse` refuses an IPv6 address after the first server. `nats-join.json`
keeps the list as `urls`. A saved join with no `urls` is from an earlier
version, and the agent joins again. The `ca` of the example is the trust of the
next section.

### An agent trusts the servers as the controller trusts them

osapi-io/osapi#2258 built this section. A pin of the leaf certificate of one
server, in `fp`, cannot trust a cluster, because each server has its own
certificate.

`join token create` reads the chain of a server with the TLS settings of
`controller.nats`. The controller checks the chain against the CA of
`controller.nats.tls.ca_file`, or else the roots of the system. It checks the
name too: `server_name`, or else the host of the URL. When the chain verifies,
the string carries that trust, and no `fp`. The admin does not install the CA on
each host, because the join string is the one value that a host needs
([agent join](agent-join.md)):

| Parameter | Is                                                                  | When                               |
| --------- | ------------------------------------------------------------------- | ---------------------------------- |
| `ca`      | the certificates of `controller.nats.tls.ca_file`, as base64url DER | the controller has a `ca_file`     |
| `sn`      | `controller.nats.tls.server_name`                                   | the controller has a `server_name` |

With no `ca`, the agent checks against the roots of its system. With no `sn`, it
checks the host of each URL that it dials. It keeps the CA as `ca` and the name
as `server_name` in `nats-join.json`. A `tls://` string with no `fp` is not an
error. `config.ClientTLS.CACerts` reads the `ca_file` through avfs. A new
server, or a renewal, with a certificate of the same CA needs nothing from the
agents. A P-256 CA adds about 450 characters to the string:

```sh
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout /dev/null \
  -subj /CN=ca 2>/dev/null | openssl x509 -outform der | base64 | tr -d '\n=' | wc -c
```

When no CA issued the chain, as for the self-signed certificate of the embedded
server, the string has `fp`. That chain verifies only as its own chain of one.
The
[rotation of that certificate](agent-join.md#a-rotation-of-the-nats-servers-certificate)
does not change. `join token create` refuses a list of URLs whose chain does not
verify, and the error names `controller.nats.tls.ca_file`.

A certificate that a root of the system issued gets no pin of its leaf. The
agent trusts it by its CA and its name at the join, as at each later connection.

A server can announce an IP address to the clients. nats.go checks that server's
certificate with the name of the server that announced it. A `server_name`
applies to each server. Thus each certificate names the name that the clients
use, or each server announces its own name with `client_advertise`.

### The replicas of each stream and bucket

Each stream and bucket that osapi makes has a `replicas` setting: thirteen
settings under `nats`, such as `nats.registry.replicas`. `nats.replicas` is the
default of each one that sets none, and its own setting wins. The thirteen keys
have no default of their own, and their doc says "empty is nats.replicas".
`nats.replicas` is 1 by default, and the validator takes 1 to 5. The default is
one setting, because an admin who forgets one of thirteen makes a bucket that
stops with one server. Nothing shows that bucket until its server stops.

The default applies when the config loads. Thus each place that makes a bucket
gets it. These places are `osapi nats setup`, the connection of a controller or
an agent, and five buckets of the controller. The five are audit, file,
enrollment, reconcile and cluster.

One server refuses more than one replica:

```sh
d=$(mktemp -d)
GOBIN=$d go install github.com/nats-io/nats-server/v2@v2.15.3
$d/nats-server -a 127.0.0.1 -p 14221 -js -sd $d/js >/dev/null 2>&1 &
until nats -s nats://127.0.0.1:14221 account info >/dev/null 2>&1; do sleep 1; done
nats -s nats://127.0.0.1:14221 kv add check --replicas 3
kill %1; wait; rm -rf $d
```

```text
nats: error: nats: API error: code=500 err_code=10074 description=replicas > 1 not supported in non-clustered mode
```

On a cluster of three, the admin sets `nats.replicas: 3`, and runs
`osapi nats setup`. `osapi config get` and `config list` show `nats.replicas`
with the source `default` when the file does not set it.

A bucket with more than one replica gives a different error for a lost compare
and swap. The client nats.go v1.56 gives `jetstream.ErrKeyExists` for a `Create`
of a key that is there. It gives `jetstream.ErrKeyRevisionMismatch` for an
`Update` at a revision that is not the last one. A bucket with one replica
answers the server error 10071 for each, and 10071 also matches `ErrKeyExists`.
A replicated bucket answers 10164 to most losers of a race, and 10164 does not
match `ErrKeyExists`. Three nats-server v2.15.3 servers in one cluster, with a
bucket of three replicas and eight writers of one key, showed it.

Thus `kvconflict.Is`, in `internal/bus/kvconflict`, matches each form of the
conflict. These sites use it to retry a lost swap:

- the consume and the release of a join token
- the version of the config of an agent
- the rotation of a vault key
- the claim of the audit entry of a rollback

Some sites take each error as a failed write, and change nothing. These are the
lease of the reconcilers, the records of the rotations and the serial of the
NATS certificate. A row of a replicated bucket fails with a check of
`ErrKeyExists` only. A stream or a bucket with one replica stops when its server
stops, and the jobs with it.

### The auth of osapi on the cluster

The files of `osapi nats auth operator create` load on each server of the
cluster. They load as on one server that osapi does not run
([operator mode](agent-join.md#what-each-nats-setup-needs)). The config of each
server includes `resolver.conf` and has `max_control_line: 32KB`.

A [revocation](agent-join.md#revocation) sends osapi's account on
`$SYS.REQ.ACCOUNT.<account>.CLAIMS.UPDATE`. With the `MEMORY` resolver of
`resolver.conf`, each server subscribes to that subject (`events.go` of
nats-server v2.15.3), so each server of the cluster takes the update. A server
that starts again has the account of its file. The revocation reconciler sends
the account again within a minute, as for the embedded server. With the `full`
resolver of an admin, the resolver keeps the update and gives it to each server.

With auth callout, each server has the `auth_callout` block. The request of each
server gets to the controller through the cluster.

### No new audit entry and no new span

The cluster adds no write. A join writes its `agent.join` entry and its spans.
The `ca` and the `sn` of a join string are not secret. The string keeps its
token and its credentials. A refusal of a `cluster` block is an error at the
start of the server, as each other error of the config.

### What teaches the cluster

- `docs/docs/sidebar/operate/nats.md` tells when to use the embedded server and
  when to use a cluster. It has the steps for the admin of a cluster:
  - `resolver.conf` on each server
  - the certificates of one CA
  - the `urls` and the `ca_file` of the controller
  - `nats.replicas`
  - `osapi nats setup`
- `references/setup.md` and `references/join.md` of the `osapi-operations` skill
  name `controller.nats.urls` and `controller.join.urls`.
- The reference of the config comes from the `doc` tags of the new keys.

### How the tests show the cluster

`go tool nats-server` runs the version of the embedded server, v2.15.3, from a
`tool` line in `go.mod`. The integration suite has a cluster mode,
`OSAPI_INTEGRATION_NATS=cluster` (osapi-io/osapi#2261). It runs the server of
the suite on a cluster, as the NATS page tells an admin:

- a CA, and a certificate of the servers that it issued
- the files of `osapi nats auth operator create`
- three servers with `resolver.conf`, `max_control_line: 32KB` and routes
- `osapi nats setup` as the setup user, with `nats.replicas: 3`

The controller runs as a process with the three URLs and the CA. As root, the
agent joins with `osapi install --agent` and a join string of the cluster, which
carries the CA. Else it runs as a process. The tests of the NATS server of osapi
skip, or run on a fixture.

`ClusterSuite` stops the server that the agent is on, sends a job, and gets its
result. Then it starts the server again. A scenario in operator mode, such as
the revocation, runs on a cluster of its own. Its controller connects to the
first server, and its agent joins the second. Thus the cut of a revoked agent
crosses the routes of the cluster.

The go-int workflow has a row with the CLI client and the cluster, with the join
scenarios and no writes of the host. `CONTRIBUTING.md` of osapi has the
variable.

`just deploy -e lab_nats=cluster` puts
[the lab](../osapi-lab/README.md#the-nats-cluster) on a cluster of three
servers, and `just int` runs the same suite against it (osapi-io/osapi-lab#166).

## The bus can use TLS

`nats.server.tls` makes the embedded server serve TLS with a certificate, and
`controller.nats.tls` and `agent.nats.tls` make each connection use it. TLS is
off by default. The shapes are the same as each other server and connection of
osapi ([TLS](configuration.md#tls)).

Without TLS, the integrity of a job still holds. The controller signs each job,
it verifies each answer, and a secret is sealed to its agents. These parts cross
the network readable:

- the payload of a job
- the output of a command
- the facts
- the content of a file

`user_pass` sends its password in the clear. Operator mode sends no seed: the
client signs a nonce. Turn TLS on when an agent reaches the server over a
network that you do not control. In the lab, Tailscale encrypts the traffic.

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
      key_file: /var/lib/osapi/nats/pki/jetstream/jetstream.key
```

`server.New` reads the file and sets `JetStreamKey` in the options of the
server. NATS derives a key for each account from it. NATS encrypts each file
store with AES-256-GCM. `bus.ServerOptions` sets `JetStreamCipher` to `AES`,
because FIPS 140-3 approves AES-256-GCM and not the server's default,
ChaCha20-Poly1305.

The server does not open a stream with no messages that ChaCha20-Poly1305
encrypted. Thus a store from before osapi-io/osapi#1528 is removed, and each
agent joins again. With no `key_file`, the server does not encrypt.

In FIPS 140-3 only mode the server does not make an encrypted stream, because it
makes the GCM with a nonce that it selects. Not built (osapi-io/osapi#1549): in
that mode the validator `no_fips_only` of the field refuses `key_file` when the
config loads, and the process does not start:

```
nats.server.jetstream.key_file breaks its rule "no_fips_only": FIPS 140-3 only
mode cannot encrypt the JetStream store. osapi seals each secret that it writes
to NATS, and the disk encryption of the host covers the rest. Remove key_file,
remove the store in store_dir, and join each agent again.
```

The hint also tells the operator to remove the store. A store that the key
encrypted does not open without the key. The server returns `errNoMainKey` for
it, and the create of the `JOBS` stream then fails with an error that does not
give the cause. Each agent joins again, as after the removal of a store from
before osapi-io/osapi#1528.

The refusal changes no state, so it writes no audit entry and makes no span.

`key_file` has no default, so encryption is opt-in. NATS makes the key at its
first start, in the span `nats.jetstream_key.create` (osapi-io/osapi#2068). It
does so when `key_file` names a file that does not exist and the store has no
stream. The file has mode 0640.

The install makes its directory, `pki/jetstream`, with the owner `osapi-nats`,
the group `osapi-admin` and mode 2750. Thus `osapi pki key get --name jetstream`
runs with no root. The audit entry is `key.create`, of the actor `system`, the
user `nats` and the target `jetstream`. Neither the entry nor the span has the
key.

When the file does not exist and the store has streams, the server does not
start. A new key cannot read the streams, so osapi does not replace a lost key
in silence. To encrypt a store that has streams, an admin stops NATS and writes
a random key of 32 bytes as hex to the file. Then the admin starts NATS, which
encrypts each stream and bucket of the plain store. `osapi pki key create`
refuses the JetStream key.

Four things can surprise you:

- **A store with no encryption becomes encrypted**. When a server with a key
  starts on a `store_dir` that has plain files, NATS encrypts each block as it
  loads it. You do not delete the store first.
- **Only the accounts that the server loads become encrypted.** NATS keeps each
  account in its own directory under `store_dir`. A directory of an account that
  the server no longer has stays plain. The lab hub had a `$G` directory from
  before it used operator mode, with plain JSON in it, after each other
  directory was encrypted. Remove such a directory yourself.
- **Only file storage is encrypted.** A stream or a bucket with
  `storage: memory` is not on the disk. Thus the key does not apply to it.
- **The key is the data.** If the key is lost, or a different key is set, NATS
  cannot load the streams. The setup of osapi then fails to create them again.
  The server does not start, and the files stay on the disk. Keep a copy of the
  key apart from the backup of `store_dir`.

osapi does not rely on this key for a secret. It seals each secret itself
([Each secret on the bus](secrets.md#each-secret-on-the-bus)). The key protects
the other files from a person who reads the disk or a backup. It does not
protect a value from a NATS user, because the server decrypts each message for
each user that can read the stream.

The key is for the embedded server only. A NATS server that osapi does not run
has its own `jetstream { key }` setting, and `osapi nats setup` does not change
it.

### A rotation of the key

osapi does not use the rotation of NATS, `JetStreamOldKey`. In NATS v2.15.3 it
writes a block again with the new key only when it loads the block. It never
writes the key of a consumer again. A later start with only the new key removes
each block that it did not write again, and each durable consumer
([nats-server #8884](https://github.com/nats-io/nats-server/issues/8884)).

Instead, osapi copies each stream to a new store with the new key
(osapi-io/osapi#1274). The admin writes the new key first, so that a copy exists
before the store uses it:

```sh
umask 077 && openssl rand -hex 32 > jetstream.new
sudo osapi pki key rotate --name jetstream --key-file jetstream.new
```

The rule `jetstream_new_key` on the field `key_file` refuses the input before
NATS stops. The name `jetstream` requires the field, and each other name refuses
it. The rule refuses a file with no key of 32 bytes as hex. It also refuses a
store with no key, and the key that the store has now. It refuses a host where
no `osapi-nats` unit runs the server. It refuses a file system of `store_dir`
with less free space than `jetstream/`, because the rotation makes a second copy
of the store. On the host of the embedded server, the command then does these
steps:

1. It stops `osapi-nats`, so that nothing writes after the snapshot.
2. It writes the ID of the new key to `rotate/key_id` of `store_dir`. Then it
   moves `jetstream/` to `rotate/jetstream/`. The key, the certificates and the
   credentials stay in place.
3. It starts two servers in its own process, with no listener. One has the old
   key and the old store, and one has the new key and an empty `jetstream/`. The
   two servers do not use the auth of the store. Each has an account with the
   name of each account directory of the store, with one user of the command.
4. It takes the snapshot of each stream, which includes each KV bucket, with its
   consumers from the old server. It restores it on the new server as it reads
   it. In NATS v2.15.4, the stop of a server waits until each restore on the
   server ends. Thus, when the copy fails after the new server accepts a
   restore, the command ends the restore first.
5. It compares the counts of messages and of consumers of each stream on the two
   servers, and stops them. The command cannot end a restore when the request of
   the restore failed, and then the stop can wait forever. Thus a stop of the
   new server that does not end in 30 seconds after its JetStream stopped is an
   error of the rotation. While JetStream of the new server runs, the command
   waits, because JetStream writes at the path where the undo puts the old
   store.
6. It gives the new store the owner and the mode of the old store. Then it syncs
   each file and directory of the new store and of `rotate/` to the disk. A
   clean stop of NATS does not sync the blocks. Without the sync, a loss of
   power after step 7 can leave a short store under the new key.
7. It writes the new key to `key_file` with one rename, with the owner and the
   mode of the old file. This write is the one point where the new store becomes
   the store.
8. It starts `osapi-nats` and waits until it is ready.
9. It removes `rotate/jetstream/` first and `rotate/key_id` last, then
   `rotate/`. Thus `rotate/key_id` stays while a part of the old store stays.

When a count is different or a step before step 9 fails, the command undoes only
the steps that occurred, in this order:

1. When step 7 occurred, it writes the old key to `key_file`. From this write,
   each start of NATS gets the refusal below until the old store is back.
2. It stops `osapi-nats`, because systemd starts the unit again 5 seconds after
   it fails.
3. When `rotate/jetstream/` exists, it removes `jetstream/` and moves
   `rotate/jetstream/` back to `jetstream/`.
4. It removes `rotate/` and starts `osapi-nats`.

After step 8 the new store is the store, with each write since step 8. Thus a
failure of step 9 does not undo. The command returns the error with the warning
that names `rotate/`, as `server.New` does when the IDs are the same.

A failure before step 7 writes no key, so a full disk does not stop the undo.
The snapshot goes from one server to the other in memory, because a snapshot of
NATS has each message in clear text.

`rotate/jetstream/` is the record of a rotation that did not complete. A stop of
the process, a full disk or a loss of power can leave it. While it exists, the
rule `jetstream_new_key` refuses each rotation. `server.New` compares the ID of
the key in `key_file` with `rotate/key_id`:

- The IDs are the same. Step 7 occurred, and the new store is complete.
  `server.New` starts, and logs a warning that names `rotate/`. Remove
  `rotate/`.
- The IDs are different. Step 7 did not occur, or the undo wrote the old key
  again. `key_file` has the old key, and `jetstream/` is not the store of that
  key. `server.New` does not start, as it does not start with a lost key. The
  error tells what to do: remove `jetstream/`, move `rotate/jetstream/` back to
  `jetstream/`, and remove `rotate/`.

The refusal of the rule tells the same two cases.

The controller and each agent see a restart of NATS that lasts until step 8.
Each connection tries again each two seconds
([How the bus logs and reconnects](#how-the-bus-logs-and-reconnects)). Each
consumer keeps its state, so a job that no agent acknowledged comes again.

The command writes the audit entry `key.rotate`, of the actor `local` and the
target `jetstream`, after step 8. The audit log is a stream of the store. Its
summary has the ID of the new key, and the counts of streams, messages and
consumers. A rotation that fails before step 9 writes the same entry with the
code 500 and the error. The span `nats.jetstream_key.rotate` has `osapi.path`,
and a child span `nats.stream.copy` for each stream has its name and its two
counts. Neither the entry nor a span has a key, and `audittest.Leaks` checks the
old key and the new key.

The help of `osapi pki key rotate`, and its page in the docs, give the steps,
the stop of NATS and the free space. The reference `keys.md` of the
`osapi-operations` skill names the command with `--json`. The NATS page of the
docs gives the rotation.

## The caps of the embedded server

The settings of JetStream do not cap the Go heap of NATS. `max_memory_store`
caps only the streams with memory storage, and the streams of osapi use file
storage. Thus the cap of the memory of NATS is `MemoryHigh` of
`nats.resources.systemd`, with `GOMEMLIMIT`
([The resource limits of the units](install.md#the-resource-limits-of-the-units)).
Two keys of NATS cap the rest. Each is a flag of `osapi nats start`, with its
default:

| Key                                    | Default | What it caps                                                               |
| -------------------------------------- | ------- | -------------------------------------------------------------------------- |
| `nats.server.max_pending`              | 64 MiB  | the memory that the server keeps for each connection that reads too slowly |
| `nats.server.jetstream.max_file_store` | 0       | the bytes of the store in `store_dir` on the disk                          |

64 MiB and 0 are the values of NATS: 0 is 75 percent of the free disk of
`store_dir` at the start. The lab measures each value. JetStream refuses a
stream or a bucket whose `max_bytes` the store has no room for. Thus
`max_file_store` is more than the sum of the `max_bytes` of the buckets of
osapi. A NATS that an admin runs has the caps of its own config.

## Nothing on the bus is trusted because it arrived

A job and a response both go as a `SignedEnvelope`, in `internal/job/types.go`.
The envelope has a signature over the payload: the ID of the suite, then an
Ed25519 signature and an ML-DSA-65 signature. A verifier needs both
([The suite](crypto.md#the-suite)). An agent verifies the envelope before it
acts. The controller verifies it before it records the result.

Publish access to NATS puts a message on a subject. It does not make the message
run. Thus [agent identity](agent-identity.md) can say that only enrollment
changes a key, and that is true.

## How the bus logs and reconnects

The two wrapper repositories once decided three things that osapi could not
change:

- trace logging was always on
- the startup log went to the default logger of NATS
- a dropped connection gave no notification

nats-server v1.2.0 and nats-client v1.5.0 changed all three. osapi sets them as
follows.

**The embedded server logs its debug lines only at debug.** `server.New` in
`internal/bus/server` sets `Debug` when the logger of osapi is at debug.
`--debug` or `debug: true` puts the logger at debug. It never sets `Trace`. A
trace line is each protocol message with its payload, such as a sealed job or a
credential.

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
before NATS fails, and its service manager starts it again. The unit that
`osapi install` writes has `Restart=always`. A one-time command, such as
`osapi nats setup`, fails at once on a wrong address.

**An agent runs up to `agent.max_jobs` jobs of each kind at the same time.** Two
consumers share each limit
([The consumers of an agent](job-system.md#the-consumers-of-an-agent)). Before
nats-client v1.5.0, `MaxInFlight` did nothing. Each consumer ran one job at a
time. There is no queue group: a JetStream pull consumer has none.

## The server that each process is on

This section is the design of osapi-io/osapi#1680. osapi-io/osapi#2228 built the
name, osapi-io/osapi#2230 the report, and osapi-io/osapi#2231 the line of the
UI.

The controller and each agent report the NATS server that they are on, in each
heartbeat. A person reads it in the CLI, the UI and the SDK, not in a log. With
the embedded server, each process is on that one server. NATS can move to a new
host with the same DNS name
([a move to a different NATS server](agent-join.md#a-move-to-a-different-nats-server)).
Then it shows the host that each agent reconnected to. With the cluster of an
admin (osapi-io/osapi#1673), it shows the member that each process is on, and
the other members that it knows.

### The embedded server has a name

`nats.server.name` is the name of the embedded server. `bus.ServerOptions` sets
it as `ServerName` in the options of the server. In operator mode, it sets the
name after it reads `resolver_file`, as it does for the host and the port. When
the key is empty, the name is the host name of the process, from `os.Hostname`.
When the host name cannot be read, the name stays empty, and NATS uses its ID.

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

NATS refuses a name that starts with a space when the server starts. Thus the
validator of the config refuses each name with a space, with the rule
`excludes= `. It refuses the name when osapi loads the config, and the error
names the key.

### What a process reports

nats-client reads the connection, and `Client.Connection()` returns it
([nats-client](../nats-client/README.md#what-a-consumer-reads-about-the-connection)).
osapi calls NATS only through nats-client
([ARCHITECTURE.md](../../ARCHITECTURE.md#the-transport)). Thus nats-client
changes first (`Client.Connection()` of nats-client v1.10.0). osapi copies the
value into `natsconn.Connection`, in a package of its own, `internal/natsconn`.
`job` carries the type, and `job` cannot import `bus`, which imports `job`. That
one type is the field in the registrations and in the answers of the API, as
`cryptoreport.Report` is. Thus the API, the SDK and the UI use the same names:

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

`configured` comes from `controller.nats.urls` for the controller, and from
`nats.server` for the server itself. For an agent, it comes from the `urls` of
its join, which the join string has from `controller.join.urls`.

`known` has URLs, not names. A server announces the client URLs of the other
members of its cluster, and not their names. When the server of a client stops,
the client reconnects to a different member, and the name, the address and the
URL change with it. With the embedded server, `known` is empty. The test of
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

The top-level `nats` of the health status is the `natsconn.Connection` of the
controller that answered, which it reads at the request. It has no `render:"-"`,
so `health status` prints it as a section. No command shows one controller. Thus
this section is the one place where the CLI prints each field of a controller.
The top-level `version` is also the version of the controller that answered
([observability](observability.md#a-sub-component-has-an-address-and-a-url)).
The NATS card of the dashboard keeps its line, the version and the URL, from
this field.

The generator of the SDK writes the fields from the spec. A NATS line of the UI
is `nats-2 · 192.0.2.12:4222`. Its tooltip has the configured URLs, the ID, the
known servers and the time of the last reconnect. The agent card reads `nats` of
its agent. The controller card reads `nats` of the registry entry of the
controller, as its header reads the other fields of that entry.

### No secret, no audit entry, no new span

The rule `urls` refuses a URL with a user or a password, and nats-client gives
the credentials as options. Thus no URL has a user, a password or a token.
`Connection()` also removes the user part of each URL that it gives. nats.go
reads the user of a URL with no password as a token. `ConnectedUrlRedacted`
replaces only a password.

Thus without the removal, a token URL that got past the rule puts the token in
each heartbeat. A test of nats-client connects with a user and a password, and
with a token in the URL, and checks that no field has either. A test of osapi
checks the registration of each process for the credentials of its config.

The change adds no write. It adds a field to the registration that each
heartbeat writes now, and fields to three answers. Thus it adds no audit entry.
The audit trail records the two reads of the agents, `GET /api/agent` and
`GET /api/agent/{hostname}`, as it records each authenticated request
([the audit trail](audit.md)). It does not record `GET /api/health/status`, as
it does not record the probes: `excludedAuditPaths` in
`internal/controller/api/middleware_audit.go` skips each path under
`/api/health`.

`Client.Connection()` reads the state of the connection in the process. It sends
nothing to the server, so it has no span. The write of a heartbeat is in the
span of the run of its loop. `agent.list` and `agent.get` keep their spans
([observability](observability.md#tracing-carries-across-the-queue)).

### What teaches it

- `references/health.md` of the `osapi-operations` skill tells which server each
  process is on: `.nats` and `.registry[].nats` of `health status --json`, and
  `.nats` of `agent get --json`.
- `docs/docs/sidebar/operate/nats.md` tells how to read the server of each
  process, and `nats.server.name`. The reference of the config comes from the
  `doc` tag of `nats.server.name`. The pages of the endpoints and of the SDK
  come from `samples.go` of `agent` and of `health`, which have a `nats` value.

### How the tests show it

In nats-client, a test with a real server reads `Connection()`: the configured
URL, the name, the ID and the address. A test with a cluster of three servers
reads `known`, stops the server of the client, and reads the new server and
`reconnected_at`.

In osapi, unit tests show that `bus.ServerOptions` sets the name, and the host
name when the key is empty. In operator mode, it sets the name after it reads
`resolver_file`. The validator refuses a name with a space. Each heartbeat puts
the connection in the registration.

An integration scenario reads `health status --json`, and `agent get --json` of
a Ready agent. It takes the name of the server from the heartbeat of the NATS
server, because the suite can run on a different host. The controller and the
agent report the same name in `server_name`. `addr` and each `configured` URL
have a value. `server_id` starts with `N`. osapi-io/osapi#2230 has the check in
the lab, with the value that each process of the lab shows.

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
