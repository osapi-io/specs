# nats-client

`nats-client` wraps the upstream NATS client. It has one package, `pkg/client`,
one constructor and no binary. A consumer keeps one `Client`. Through it, the
consumer gets these parts of NATS:

- the connection
- core publish, request, reply and subscribe, also in a queue group
- JetStream streams and consumers
- key-value buckets
- object stores
- OpenTelemetry spans and metrics for each call to NATS

```go
c := client.New(logger, &client.Options{
    URLs: []string{"nats://127.0.0.1:4222"},
    Name: "osapi-controller",
    Auth: client.AuthOptions{AuthType: client.NKeyAuth, NKeyFile: "/etc/osapi/seed.nk"},
})
if err := c.Connect(ctx); err != nil {
    return err
}
defer c.Close()
```

The NATS documentation does not tell what the wrapper adds to the upstream
library. It adds these things:

- One `Client` keeps the connection and the JetStream context together.
- Authentication has five declared modes.
- Streams, consumers, key-value buckets and object stores get create-or-update
  helpers.
- Each call to NATS is a method of `Client`. The method takes `ctx` first, and
  then the name of the bucket or the stream. A consumer keeps no JetStream
  handle. `Client` keeps one handle for each bucket and each stream, and for
  each consumer that `ConsumerFetch` pulls from. It asks the server for the
  handle one time only, and again after `ConsumerDelete` or when the server says
  that it is gone. The handle of a consumer keeps the pin of a `pinned_client`
  priority group. Thus each fetch of the client keeps the pin, and two callers
  of one client share it.
- Each of these methods can make a span and records a metric. Thus a consumer
  that calls NATS only through `Client` gets all of its NATS calls in its traces
  and its metrics.
- A reconnect policy for a process that runs for a long time, and a log of each
  change of the connection.

It does not add a new protocol or a new wire format.

## It does not hide NATS

Upstream types get to a consumer through the signatures of the wrapper. `KVGet`
returns `jetstream.KeyValueEntry`, a message handler gets `jetstream.Msg`, and
the connection gives `nats.Conn`. Thus this is a convenience layer over NATS. It
is not an abstraction over NATS. A consumer is not isolated from the upstream
library.

The package declares no interface for its own methods, and it returns concrete
types. A consumer declares the interface that it needs, in the package that uses
it, and makes its mocks from that interface. `docs/client/README.md` in the
repository states this.

## Where it sits

`osapi` imports it to connect to the message bus. Nothing else in the
organization depends on it, and it depends on nothing in the organization.

osapi pins a released tag of it. Thus a change to the exported API of
`pkg/client` breaks osapi when somebody updates the pin, not when the change
merges. Merge a rename and its pin update together.

`nats-server` wraps the server end of the same upstream library. A person who
works on the transport of osapi reads the two. Neither imports the other.

The build gets `osapi-justfiles` through a justfile recipe, from `main`, not
from a release. No `go.mod` shows that connection.

## The package (`pkg/client/`)

Each file has one type with one responsibility.

```
types.go             Options, AuthOptions, AuthType, Connection, Client
client.go            New
connect.go           connecting and authenticating
connect_wrapper.go   NATSConnWrapper, the only substitutable seam
connection.go        connection state and lifecycle
kv.go                key-value buckets and their keys
objectstore.go       object stores and their objects
stream.go            streams, durable consumers, and reads of a stream
messaging.go         publish, request, respond, subscribe and consume, with handlers that get ctx
telemetry.go         spans, the metric, and MessageContext
carrier.go           the trace context in the headers of a message
mocks/               generated
```

`NATSConnector` is the only interface that the package declares. With it, a test
can replace the connection. A test cannot replace other parts.

The repository has seven examples that you can run: one for each authentication
mode, one for a key-value bucket, and one for a work queue. They are the
documentation in a form that runs. They are not a separate thing to keep
current.

## The servers of a connection

`Options.URLs` is a list of servers, each a URL with its scheme: `nats://` or
`tls://`. `Connect` joins the list with commas and gives it to nats.go as one
list. nats.go connects to one of the servers, in a random order. It adds the
servers that the cluster announces, and connects to one of them when the
connection drops. A consumer gives each server of a cluster that it knows. The
connect needs only one of them to run.

`Connect` refuses an empty list with `ErrNoURLs`, unless
`Options.InProcessServer` is set. The credentials go in `Options.Auth`, not in a
URL. osapi refuses a URL with a user in its config. `Connect` removes the user
part of each URL from its log, and `Connection()` from its fields.

`Options.InProcessServer` is a server in the same process. `Connect` connects to
it in memory, in place of the list. The rotation of the store key in osapi uses
it, because its two servers have no listener. A test connects to a server with
no listener with it.

It is a list because a connection to a cluster that an admin runs needs each
server (osapi-io/nats-client#313).
[The message bus of osapi](../osapi/transport.md#a-nats-cluster-that-an-admin-runs)
has the design. A test connects to a cluster of three with the list of the
three. It stops the server that the client is on, and sees the client on a
different server. Other tests connect with a list of one URL, and with a list of
three where one server runs.

## Authentication

There are five modes. Each needs a different thing from a consumer.

| Mode           | Needs                                                                    |
| -------------- | ------------------------------------------------------------------------ |
| `NoAuth`       | nothing                                                                  |
| `UserPassAuth` | `Username` and `Password`                                                |
| `NKeyAuth`     | `NKeyFile`, the path to an Ed25519 private seed file                     |
| `CredsAuth`    | `CredsFile`, a credentials file, or `Creds`, its content: a JWT and seed |
| `TokenAuth`    | `Token`, such as a token that the auth callout of the server checks      |

`AuthType` and `AuthOptions` in `types.go` declare them. If a mode needs a field
and does not get it, it fails at connect time, not at construction.

`CredsAuth` connects a client to a NATS server in operator mode (decentralized
JWT). In that mode, the JWT of each user has its permissions and expiry, and a
new user needs no change on the server. `Creds` is for credentials that the
consumer keeps in memory, such as the bootstrap credentials of an osapi join.
The consumer does not write them to a file. `Connect` refuses a `CredsAuth` with
`CredsFile` and `Creds` together.

`nats.UserCredentials` reads the file on each connect. Thus `Connect` first
checks that the file exists. It reports a missing file as
`failed to read creds file`, not as the authorization error of the server.

The log of `Connect` names each URL, with no user part, the mode and the name of
the client. It never has a password, a seed, a JWT or a token. A test checks the
debug log for the token, the JWT and the seed.

## TLS

`Options.TLS` is a `*tls.Config`. When it is set, `Connect` gives nats.go
`nats.Secure`, with the roots, the client certificate and the server name of
that config. Then the client uses TLS with each server, also for a `nats://`
URL. Nil connects in plain text, unless a URL is `tls://`. The package does not
read a certificate file: the consumer builds the config, so osapi builds it from
its own `tls` block (osapi-io/osapi#1396). A test runs a real server that serves
TLS: a trusted certificate connects, and an untrusted certificate or a client
without TLS is refused (osapi-io/nats-client#223).

## The inbox

`Options.InboxPrefix` starts the subject of each inbox of the connection: the
reply subject of each request, and each inbox that nats.go makes. `Connect`
gives it to nats.go as `nats.CustomInboxPrefix`. An empty prefix keeps the
prefix of nats.go, `_INBOX`. `Connect` refuses a prefix with a wildcard or with
a dot at its end.

With a prefix for each user, such as `_INBOX_agent_<user>`, a server can let
each user subscribe only to its own inbox (osapi-io/nats-client#320).

## Telemetry

`Options.Telemetry` turns on the spans and the metric. It is off by default.
`Options.TracerProvider` and `Options.MeterProvider` select the providers. When
they are nil, the client uses the global providers.

A call makes a span only inside a trace that the caller started. A heartbeat or
the setup of a stream at startup is not in a trace, so it makes no span. A root
span for each of these calls would hide the traces of the requests. Each call
records the histogram `nats.client.operation.duration`, also outside a trace.

| What                 | On the span | On the metric |
| -------------------- | ----------- | ------------- |
| `db.system.name`     | yes         | yes           |
| `db.operation.name`  | yes         | yes           |
| `db.namespace`       | yes         | yes           |
| `error.type`         | no          | on a failure  |
| key, object, subject | yes         | no            |

The metric never has a key, an object name or a subject. These values have no
limit, and a subject can name a host.

`Publish`, `PublishCore`, `Request` and `Respond` put the trace context in the
headers of the message. `Subscribe`, `QueueSubscribe` and `Consume` give their
handler a `ctx` with that trace. Thus the work of a handler is a child of the
publish. A handler that gives its `ctx` to `Respond` makes the reply a child of
its work. The headers use the global text map propagator, and the consumer sets
it.

A key, an object, a message or a consumer that is not there is the answer of a
read, not a failure. A key that exists, or a revision that is not the last one,
is the answer of `KVCreate`, `KVUpdate` or `KVDeleteRevision`. It is the compare
that the caller asked for. These answers do not mark the span as an error
(osapi-io/nats-client#232).

## What happens when the connection drops

The client tries to connect again, forever by default, 2 seconds apart.
`Options.Reconnect` (`ReconnectOptions`) sets the count of tries in a row and
the time between them. After the last try, the connection closes, and each call
fails. Before, the upstream default applied: 60 tries, 2 seconds apart. Thus an
outage of approximately two minutes stopped an osapi agent or controller from
NATS until it started again (osapi-io/nats-client#231).

`Connect` registers a handler for each change of the connection:

- a drop
- a reconnect
- the close
- an error that the server sends, such as a permissions violation or a slow
  consumer

Each handler logs through the logger of the client. There is no callback to a
consumer.

The client also keeps one of these errors: the refusal of a subscription. NATS
checks the permission of a subscription after `Subscribe` returned. Thus a
subscription that the server refuses still looks valid, and gets no message.
`Refusal(subject)` returns the error of the server, or nil. The error arrives
some time after the subscribe, so a consumer asks from time to time. The next
`Subscribe` or `QueueSubscribe` to the subject forgets the error.

`RetryFirstConnect` makes `Connect` succeed when the server is not there yet,
and try again in the background. It is off by default. Then `Connect` returns
the error of the first try, which a command that runs one time wants.

`nats.UserCredentials` reads the credentials file at each connect. Thus a
renewed file is used at the next reconnect. `Creds` in memory is read again at
each reconnect too, so the consumer keeps the slice and does not change it.

`Close` forgets the handles of the buckets, the streams and the consumers. A
handle that the server says is gone is also forgotten. A call to JetStream
before `Connect`, or after `Close`, returns `ErrNotConnected`, and a second
`Connect` returns `ErrConnected`.

## What a consumer reads about the connection

`Connection()` returns the state of the connection as one value, from
`connection.go`. In the heartbeat and in the health status, osapi reads all the
fields at the same time (osapi-io/nats-client#311). Thus it is one value, not
one method for each field. Each interface of osapi that reads it has one method,
and each mock has one call.

```go
type Connection struct {
    Configured    []string  // each URL of Options.URLs
    URL           string    // the URL of the server that the client is on
    ServerName    string
    ServerID      string
    Addr          string    // the IP address and the port of that server
    Version       string
    Known         []string  // the URLs of the other servers that the server announced
    ReconnectedAt time.Time // the last reconnect, zero before the first
}
```

Before `Connect`, after `Close` and during a reconnect, the fields of the server
are empty, as nats.go gives them. `Configured` has each URL of `Options.URLs`,
and is empty with no options. The handler that logs each reconnect also keeps
its time. nats.go counts the reconnects, in `Stats().Reconnects`, and does not
keep a time.

No URL has a user part: no user, no password and no token. `withoutUser` removes
it from each URL. `ConnectedUrlRedacted` of nats.go is not sufficient. It
replaces only the password, and nats.go reads the user of a URL with no password
as a token. Tests connect with a user and a password, and with a token in the
URL, and check that no field has either.

`NATSConnector` has the reads of nats.go that `Connection()` needs:
`ConnectedURLRedacted`, `ConnectedServerName`, `ConnectedServerID`,
`ConnectedAddr`, `ConnectedServerVersion` and `DiscoveredServers`. Its names use
the Go initialisms, and each method calls the method of nats.go, such as
`ConnectedUrlRedacted`. The value has the URL and the version, so `Client` has
no `ConnectedURL()` and no `ConnectedServerVersion()`.
[The message bus of osapi](../osapi/transport.md#the-server-that-each-process-is-on)
tells what osapi shows.

## The read of an object

`ObjectGetBytes` and `ObjectGet` pull the chunks of an object, 8 at a time. That
is 1 MiB with the default chunk size. The `Get` of nats.go makes the server push
the object, with up to 32 MiB in the memory of the server for each read. A slow
link does not carry that in time. The server then drops the connection, and the
read starts again. A link to a different object still uses that `Get`.

`ObjectGet` streams the object, so a consumer that writes a large file does not
hold it in memory. It keeps at most the 8 chunks of one pull. An object that has
fewer chunks in the stream than its information fails before the first chunk,
with an error that wraps `io.ErrUnexpectedEOF`. Thus the read does not wait for
`ctx` for a chunk that is not there. At the end, the reader checks the size and
the digest of the object. The reader of nats.go checks only the digest. When the
content is shorter than the size, the reader gives an error that wraps
`io.ErrUnexpectedEOF` in place of `io.EOF`. When the content does not agree with
the digest, it gives `jetstream.ErrDigestMismatch`. `ObjectGetBytes` reads
through the same reader. The reads use the `ctx` of the call. When `ctx` ends,
the pull stops, and the reader gives the error of `ctx` after the rest of its
chunk. The span and the metric of the call end when the consumer closes the
reader.

A read with a `ctx` that has no deadline has no limit. Thus the consumer gives
`ctx` a deadline.

## The contract

The contract is the exported API of `pkg/client`: the constructor `New`,
`MessageContext`, 42 `Client` methods and 12 exported types.

An empty bucket is an empty list from `KVKeys` and from `ObjectList`, not an
error. The two methods agree, and a consumer needs no special case. Everything
under `pkg/client/mocks/` is generated and is not part of it.

The contract does not promise these things:

- a retry of a call that failed
- isolation from the upstream types above
- **stability between releases.** A consumer depends on a tag. A rename on
  `main` gets to the consumer at the next pin update.

## How big it is

There are 11 files that are not tests in `pkg/client`, 42 methods on `Client`,
12 exported types and seven pages under `docs/client/`. These commands count
them, in a checkout of nats-client:

```sh
git ls-files ':(glob)pkg/client/*.go' | grep -vc '_test\.go$'                              # 11
git grep -hE '^func \(c \*Client\) [A-Z]' -- ':(glob)pkg/client/*.go' ':!*_test.go' | wc -l  # 42
git grep -hE '^type [A-Z]' -- ':(glob)pkg/client/*.go' ':!*_test.go' | wc -l               # 12
git ls-files 'docs/client/*.md' | wc -l                                                   # 7
```

`:(glob)` keeps `*` in `pkg/client`, so the generated files of `mocks/` are not
counted.

## Not covered here

How NATS works. Streams, consumers, key-value and object stores are upstream
concepts. This page tells what the wrapper does with them.

What each of the 42 methods does. They are the contract. The seven documentation
pages under `docs/client/` describe how they operate.

The generated mocks.

If this wrapper has the correct shape for its one consumer. osapi decides that.

______________________________________________________________________

Written from `pkg/client/`.
