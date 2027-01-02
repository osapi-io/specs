# Agent join

An agent host joins osapi with one value: a join string. The agent needs to
reach NATS, and nothing else. The controller admits it, and gives it the rest of
its config and its NATS credentials over NATS. Thus a host can come up from an
image or a cloud-init file with no configuration management.

This page is the design of osapi-io/osapi#1313. The parts that are built:

- the join tokens (osapi-io/osapi#1377)

- the join over HTTPS (osapi-io/osapi#1378): an agent with `agent.join` set
  joins at its first start, and is admitted at once

- the NATS permissions of each role (osapi-io/osapi#1415): the controller, an
  agent and setup. `osapi nats permissions get --role <role>` prints them, and
  the embedded server applies them to a user with a `role`

- the join over NATS with static users (osapi-io/osapi#1416): osapi's embedded
  server, or a server with a join user and an agent user. The join user has the
  role `join`, which can send the join request and nothing else

- the join over NATS in operator mode (osapi-io/osapi#1416). With an account
  signing key, the controller mints a bootstrap JWT for each token and a JWT for
  each agent's own user key. The keys are scoped (osapi-io/osapi#1432). The
  template of the agent's key and of the join's key is the permissions of the
  role. The JWTs that they sign carry no permissions or limits. Thus the
  controller cannot give more than an agent or a join user has

- `osapi nats auth password create` and `operator create` (osapi-io/osapi#1420):
  a credential for each role, made by osapi. `operator update`
  (osapi-io/osapi#1531) signs the account and each role's credentials again with
  the same keys. It is for an upgrade that adds a subject to a role, on a server
  that osapi does not run. The NATS server of osapi does the same at its start
  ([What each NATS setup needs](#what-each-nats-setup-needs)). The account's JWT
  holds the agents' permissions as the template of their signing key. Each
  credentials file holds the permissions of its role

- the labels of a join token, which win over the agent's own `agent.labels`. The
  controller counts them ([The labels that count](#the-labels-that-count))

- JWTs that expire and renew (osapi-io/osapi#1380). With
  `controller.join.agent_ttl`, an agent renews its JWT over NATS
  (`<ns>.join.renew`) when a third of its life is left. Its admitted key signs
  the request. The controller renews only an admitted machine, and only
  [the NATS user of its record](#one-nats-user-for-each-machine)

- the cut of a removed agent's NATS user at once (osapi-io/osapi#1523). In
  operator mode, a revocation, a rejection or a delete of an admitted machine
  adds its NATS user to the revocations of osapi's account. The server then
  closes the user's connections. [Revocation](#revocation) has how

- the rotation of an agent's keys (osapi-io/osapi#1531).
  `osapi pki key rotate --name agent` sends the new public keys over NATS
  (`<ns>.join.rotate`), signed with the admitted key and the new key. The
  controller moves the admission to them with no new admission.
  [Agent identity](agent-identity.md#the-rotation-of-an-agents-keys) has the
  steps

- the join with a NATS server's auth callout (osapi-io/osapi#1416): the server
  sends each connection to the controller. The controller decides:

  - a join token that admits now gets the join role for ten minutes at most
  - the NATS user key that an agent sent at its join gets the agent role while
    the machine is admitted. The connection must sign the server's nonce with
    the key
  - the controller refuses the rest

  Each decision is a `nats.connect` audit entry. A join token that the
  controller cannot read, such as when the enrollment bucket is down, is not
  refused. The connection is undecided. The server gets no reason, and the cause
  goes to the controller's log. The server must have an nkey user, such as the
  callout user, or it offers no nonce

  The controllers subscribe to the callout in the queue group
  `osapi-controllers`. The server sends each request as an ordinary message
  (`auth_callout.go` and `events.go` of nats-server v2.15.3). Thus one
  controller decides each connection and writes its entry

The part that is not built is the identity on each NATS auth type
([Agent identity](agent-identity.md#the-identity-on-each-nats-auth-type)). The
target of osapi-io/osapi#2526 does not build it. NATS runs in operator mode only
([ADR 0092](../../adr/0092-nats-in-operator-mode-only.md)), and an agent joins
only with a bootstrap token over NATS
([ADR 0093](../../adr/0093-one-join-path.md)). The phase R2 changes this page
with the code.

## Why NATS is the transport

An agent must reach NATS to take a job. Often NATS is the only thing that it can
reach, for example:

- a NATS leaf node in its site
- an edge cluster
- a NATS port that a firewall lets through when it blocks each other port

An agent that must also reach the controller's API needs a second route, and
that breaks a zero-touch join at such a site. Thus the rule is: an agent needs
to reach NATS, and nothing else
([ADR 0003](../../adr/0003-agent-reaches-only-nats.md)).

To give an agent its NATS config over NATS is not circular. The join string
carries the minimum that a first contact needs, as the HTTPS join string carries
the API's URL.

The join over HTTPS stays, for a site where the API is the route that the agent
has. The two transports send the same signed request and get the same answer.

## The join string

| Transport | Join string                                                                                                                                  |
| --------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| NATS      | `tls://<host>:<port>[,<host>:<port>...]?token=<token>&fp=SHA256:<hex>&ck=SHA256:<hex>&ca=<ca>&sn=<name>&user=<user>&pass=<password>&ns=<ns>` |
| HTTPS     | `osapi://<host>:<port>?token=<token>&fp=SHA256:<hex>&ck=SHA256:<hex>`                                                                        |

- `token` is the join token. It admits the agent.
- `ck` pins the controller. It is the fingerprint of the controller key, or of
  the version of the keyring when there are several controllers. The agent takes
  a join reply or an enrollment response only when a key of the pin signed it.
  `osapi cluster apply` also writes the pin in the config of each agent, as
  `agent.pki.controller_pin`, for an enrollment with no join string. Thus on a
  NATS with no auth, a different publisher cannot give the agent a false
  controller key. The agent reads its inbox until a reply verifies, or until the
  request times out, because a different client can answer first. The first
  record of each rotation names the next key, and the current key signs it. The
  controller keeps each such record at `pki.controller.rotation.<n>` in the
  state bucket. It keeps each for `controller.pki.retired_key_lifetime`. The
  reply carries the records from the pinned key to the current key. The agent
  takes the current key only at the end of that chain. A join string older than
  that lifetime fails its pin, and needs a new token.
- `fp` is the fingerprint of the server's certificate: the NATS server's, or the
  API's. The agent refuses a server whose certificate does not match it. Thus a
  host in the path cannot answer for the server. A `nats://` string, with no
  TLS, has no `fp`.
- `ca` and `sn` replace `fp` when a CA issued the chain of the server. `ca` is
  the certificates of `controller.nats.tls.ca_file`, as base64url DER. `sn` is
  `controller.nats.tls.server_name`. Neither is secret.
- `creds` is, in operator mode, the bootstrap user's credentials: a JWT with the
  join role that expires with the token, and its seed.
- `user` and `pass` are the bootstrap user, where the NATS setup has static
  users ([What each NATS setup needs](#what-each-nats-setup-needs)). The user
  can send the join request and nothing else, so the string gives no access to
  osapi's data.
- `seed` is the seed of the bootstrap nkey, on a server with nkey users. It can
  send the join request and nothing else, as `user` can.
- `ns` is the namespace of osapi's subjects.

The agent connects with one of these, in order:

- the NATS user of its config, when the config has one, such as a shared user
  that `osapi cluster apply` put on the host
- `creds`, when the string has them
- `user` or `seed`, when the string has no `creds`
- the token, for a server whose auth callout checks the token or a server with
  no auth

`join token create` writes at most one of `creds`, `user` and `seed`.

The NATS string has a host for each server of `controller.join.urls`, with a
comma between them (osapi-io/osapi#2256). When a CA issued the chain, the string
has `ca` and `sn` in place of `fp` (osapi-io/osapi#2258).
[An agent trusts the servers as the controller trusts them](transport.md#an-agent-trusts-the-servers-as-the-controller-trusts-them)
has the checks.

`join token create` makes the NATS string by default, and the HTTPS string with
`--transport https`. For a `tls://` server, it reads the chain of the NATS
server with a TLS handshake only. It sends no credentials to the server. It
takes the chain of a server of the list that answers, also when the last server
is down. The NATS string names the host and the port of each URL of
`controller.join.urls`, or port 4222 when a URL has none (osapi-io/osapi#2204).
When the list is empty, the string names `nats.server.url`.

The agent also needs `agent.pki.key_dir`, where it makes its keys before it
sends them. The default, `/var/lib/osapi/agent/pki`, needs no setting. It is
under the `StateDirectory=` of the agent
([The agent's unit](install.md#the-agents-unit)).

## Join tokens

An operator makes a join token on the controller:

```bash
osapi controller join token create --expires 1h [--uses 1] [--labels k=v]
osapi controller join token list
osapi controller join token revoke --id <id>
```

A token has an expiry, a number of uses, and labels that each agent that uses it
gets. The controller stores a hash of the token, not the token. In operator
mode, `create` also makes a bootstrap JWT that expires with its token, signed
with `controller.join.signing_key_file`. The admission record keeps the token's
labels, and the join reply gives them to the agent.

The rules of the inputs hold the bounds of a token
(`internal/cli/commands/join/types.go`). `create` takes an expiry of more than
zero and at most 5 labels, and each key and value obeys the label rule of a
target. `revoke` takes an ID of 8 hexadecimal characters. The CLI is the only
caller of the store, so the store does not check the bounds again.

A token that expired or has no use left admits no one, so the controller deletes
it. `list` deletes such tokens and does not show them, and each `create` does a
`list` first. Thus the bucket keeps only the tokens that can still admit an
agent. If a delete fails, `list` and `create` fail.

## The join over NATS

The agent does these steps one time, at its first start:

1. The agent makes its signing key and its encryption key in `agent.pki.key_dir`
   ([Agent identity](agent-identity.md)).

2. The agent connects to NATS with the user of
   [the join string](#the-join-string). It refuses a server whose certificate
   does not match `fp`.

3. The agent sends the join request as a NATS request. The request has the
   token, its hostname, its machine ID, its two public keys and a new NATS user
   key, signed with its signing key. A bootstrap credential can send this
   request and get its reply, and nothing else. An agent user can send it too,
   so the join operates with each user that the agent has.

4. The controller checks the signature, then the token: not expired, uses left,
   not revoked. A valid token **admits the machine at once**, and the admission
   record names the token ([Admission](admission.md)).

5. The controller replies with the controller's public keys, the agent's NATS
   user and the labels of the token, and signs the reply. The agent takes the
   reply only when the key of the pin `ck` signed it. In operator mode, the user
   is a JWT for the user key that the agent sent in the request; its seed never
   leaves the host. With static users, the user is the shared user, or a user
   for the machine ([What each NATS setup needs](#what-each-nats-setup-needs)).
   The reply seals each password and seed to the agent. The controllers answer
   in the queue group `osapi-controllers`, so one controller answers each join
   and takes one use of the token. The controller answers in the inbox of the
   join role or of the agent role, the one of the user that sent the request.

6. The agent saves the key as `enrolled-controller.pub`, and the user and the
   server's certificate in `nats-join.json` (mode 0600), in `agent.pki.key_dir`.
   It connects again with its own user. With a static user for each agent, the
   server takes the user only after the administrator adds its entry. Until then
   the agent tries again with a backoff, and health shows that the machine waits
   for its NATS user. Each later start with the same `agent.join` reads
   `nats-join.json` and does not join again. The file has the SHA-256 of the
   join string, never the string. With a different `agent.join`, the agent
   [joins again](#a-move-to-a-different-nats-server). The agent writes
   `nats-join.json` last.

   If a write fails, the agent puts back each file as it was, so an earlier join
   still works with its own string. It stops with a message to join again with a
   new token. The controller has already taken the use of the token.

   The agent trusts the server through `nats-join-ca.pem`, which it writes from
   `nats-join.json` only when the file is not there.
   [A rotation](#a-rotation-of-the-nats-servers-certificate) writes the new
   certificate to that file, and a restart of the agent keeps it. A new join
   removes the file first. When it cannot, the join fails and saves nothing.

A token that does not admit gets a reply that says why, and admits nothing. The
agent stops with the reason.

A reply can be lost after the controller admitted the machine. The agent then
asks again. The controller answers again with no second use of the token. The
machine is admitted, by that token, with the keys that the request has. The
signature shows that the request holds those keys.

### One NATS user for each machine

Where each agent has its own NATS user, the admission record names the NATS user
of the machine, and a removal revokes that user. Thus the record and the
credentials of a machine always name the same user. With a static user for each
agent, the user is the nkey that the agent sent, or `agent-<M>` with a new
password. The record keeps the public key, or a bcrypt hash of the password.

The agent makes a new NATS user key for each join, also when it asks again after
a lost reply. The record takes the new key first, and then the controller
revokes the user that the key replaces. The record keeps the replaced key until
the controller recorded the revocation. When the revocation fails, the join
fails. The agent can join again with the same token, with no second use of it.
That join, or a removal, revokes each user that is left.

A renewal gives a JWT only for the user of the record. For a different user, or
a record with no user, the answer is a 403 that says to join again. The
controller refuses a join whose key is not a NATS user key before it takes a use
of the token.

### The audit and the spans of a join

Each join writes an audit entry:

- the actor is `join-token:<id>`
- the operation is `agent.join`
- the response code is 200 or 403
- the summary is the machine ID and the hostname

The agent's join has an `agent.join` span, and the controller's has
`admission.join`. A join over NATS sends its request through nats-client, so the
request is a `nats.request` span under `agent.join`, with the subject
(osapi-io/osapi#2183). None of them holds the token or a password.

The controller checks the signature before it takes a use of the token. Thus a
request that does not hold its key spends nothing. The signature covers each
field with the domain prefix `osapi-join-v1`, so that it is not a signature of
anything else.

## A rotation of the NATS server's certificate

It is built (osapi-io/osapi#1533, osapi-io/osapi#2259). Each joined agent pins
the NATS server's self-signed certificate, so a new certificate must reach each
agent before the server serves it. The rotation has an overlap, as the rotation
of the controller's key has.

NATS makes, keeps and switches its own certificate. The key of NATS never leaves
the NATS process. The controller only decides, and signs the record that the
agents read. Thus the rotation works on one host and on two hosts in the same
way. The controller needs no access to the files of NATS
([The files of NATS](#the-files-of-nats)).

On two hosts, the controller trusts its own copy of the certificate,
`nats-ca.pem`. The `nats-cert` reconciler writes the two certificates there
before the record with `next`, and only the new one when NATS serves it. Thus
the controller can connect again at each step. Each write has the span
`nats_cert.trust` and the audit entry `cert.trust`, with the fingerprints.

The record at `pki.cert.nats`, in the state bucket, has `current`, `next`,
`started_at`, `requested_at`, `switch` and `refused`. The controller's key signs
it, with the domain prefix `osapi-cert-v1`. NATS writes one key,
`pki.cert.nats.offer`. Each agent reads the record with the rules of
[Who trusts whom](#who-trusts-whom).

1. `osapi client pki nats rotate`, or `osapi pki cert rotate --name nats` on the
   host of the controller, asks for a rotation. The controller reads the
   certificate that NATS serves with a handshake (`bus.ServedCert`), as
   `controller join token create` does. It writes the record with that
   certificate as `current` and the time as `requested_at`. The record has no
   `next`, so each agent keeps only `current`.

2. NATS reads the record in each run of `nats-follow`, after the record of the
   controller's key. When a controller key that NATS trusts signed a request,
   NATS makes `nats.next.crt` and `nats.next.key` in its `tls` directory. Then
   it writes the offer: the serial of the request and the next certificate. The
   key of the certificate that NATS serves signs the offer.

3. The `nats-cert` reconciler of the controller reads the offer, and reads the
   certificate that NATS serves with a handshake. It writes the record with
   `next` and `started_at` only when these are true:

   - The key of `current` signed the offer.
   - NATS serves `current` of the record.
   - The serial of the offer is the serial of the request that the controller
     wrote.

   When NATS refused the rotation, the controller writes the reason in
   `refused`.

4. The `agent-follow` loop of each agent reads the record each 10 seconds. When
   a controller key that the agent trusts signed it, the agent writes both
   certificates to the CA file of its join. Its signed registration reports the
   next one as `nats_cert_next`. An agent on the NATS server's host that trusts
   `nats.crt` itself only reports it. An agent with its own
   `agent.nats.tls.fingerprint` trusts only that pin. It keeps no certificate of
   the record and reports none, so the rotation waits for the grace period.
   After the switch, that agent needs the new pin to connect again.

5. The controller writes the record with `switch` when one of these occurs:

   - each admitted agent that reported within
     `controller.pki.rotation_grace_period` trusts the next certificate
   - the grace period ends

   The value of `switch` is the reason: `trusted` or `grace`.

6. NATS reads the switch, and renames its next files into place: the key first,
   then the certificate. It serves the new certificate at its next handshake,
   with no restart. The connections of the agents stay up.

7. When NATS serves `next`, the controller writes the record of the switch, with
   the new certificate alone. Each agent keeps only that one in its CA file.

The `nats-cert` reconciler takes each step of the controller
(osapi-io/osapi#2123). It runs in the leader, with the record and the offer as
its sources, and an `Every(10s)` source for the grace period. Each step finds
its work done when it runs two times, so two holders of the lease do no harm.

| State     | Fields of the record                      | Who acts next                     | What an agent trusts |
| --------- | ----------------------------------------- | --------------------------------- | -------------------- |
| a request | `current`, `requested_at`                 | NATS makes and offers `next`      | `current`            |
| rotating  | `current`, `next`, `started_at`           | the controller, at the switch     | both                 |
| a switch  | `current`, `next`, `started_at`, `switch` | NATS renames, then the controller | both                 |
| done      | `current`                                 | nobody                            | `current`            |

Two changes make the switch work with no restart:

- Each server of osapi reads its certificate files at each handshake. When their
  content changes, it serves the new pair at that handshake. This is also true
  for a `cert_file` of the operator. The server keeps no cache of the files. A
  cache can serve the old certificate to a client whose `ca_file` has only the
  new one.
- A NATS client with a `ca_file` reads the file again at each handshake. Thus an
  agent that connects again after the switch trusts the certificate that its
  file got after it first connected.

`controller join token create` reads the certificate that the server serves.
Thus the join strings that are made after the switch have the new certificate.
An agent that was away for the whole overlap gets the new certificate from the
record if it still has a connection. If it does not, it joins again. NATS
refuses to rotate a certificate of the operator's `cert_file`
([When a step fails](#when-a-step-fails)).

A rotation of the API's certificate has no overlap. The controller serves the
new certificate at its next handshake. An agent does not use the API after it
joins, so a join string made before the rotation is the only thing that stops
working.

### Who trusts whom

Each agent can write the state bucket. Thus NATS and the controller each check a
signature, and neither trusts a write because it is in the bucket.

- NATS takes a request or a switch only when a controller key that it trusts
  signed the record. A switch before the agents trust `next` cuts each agent off
  until it joins again.
- NATS also checks each record against its own files, as the next two paragraphs
  tell. Thus an older signed record has no effect on its files.
- A signature covers the fingerprint of one certificate. Thus osapi signs and
  takes only a certificate that is one PEM block, with no PEM header and no
  other data.
- The controller takes an offer only when the key of `current` signed it. Only
  the NATS process has that key. A forged offer would make the controller sign a
  certificate of an attacker, and each agent would trust it.

NATS renames only when `next` of a switch is the fingerprint of its
`nats.next.crt`. A switch to the certificate that NATS already serves is done.

NATS makes a next certificate only when `current` of a request is the
certificate that it serves. When it already has `nats.next.crt`, it offers that
one again and makes no other. For each other record, such as a request or a
switch of an earlier rotation, NATS logs a warning and does nothing.

Each reader takes the records of a rotation in the order of their serials, so
that an older signed record has no effect:

- Each agent keeps the serial of the last record of `pki.cert.nats` that it
  took, in `nats-cert-serial` beside the CA file of its join. It refuses a
  signed record with a lower serial. It writes its CA file only when `current`
  or `next` of the record is a certificate that the file holds now. An agent
  that trusts the `nats.crt` of the server itself checks the serial too, before
  it reports `next`.
- The controller keeps the highest serial that it wrote, in the key
  `certserial.nats` of the `reconcile` bucket. No agent can write that bucket
  when NATS has users or an operator. With `auth.type` `none`, the handshake of
  step 3 is the check. The controller reads a record with a lower serial as no
  record. At its start, it then writes a record with a serial above it. Each
  write of a record writes its serial there, unless a different controller wrote
  a higher one.

NATS keeps the public key of the controller as `controller.pub` in
`nats.server.key_dir`, with mode 0644. It reads the file every 10 seconds, and
takes a new key with no restart. `controller.pub.trusted` has the fingerprint of
the last key that it took, so each key has one audit entry. On one host,
`osapi install` copies it from the key directory of the controller, after the
controller makes it. The install waits up to a minute for the key. A controller
that does not make its key in time fails the install with
`ErrControllerNotReady`. The install copies the NATS files to the controller in
the same way. On two hosts,
[`osapi cluster apply`](reconcilers.md#nats-and-the-controller-on-two-hosts)
copies them over SSH.

NATS follows the record of the rotation of the controller's key at
`pki.controller`, as each agent does
([The rotation of the controller's key](agent-identity.md#the-rotation-of-the-controllers-key)).
The code that follows the record is a `Follower` in `internal/controllerkey`, so
the agent and NATS use one copy. NATS keeps the next key as
`controller.next.pub`. Its `nats-follow` loop follows the record at each change,
and every 10 seconds. Each change of a key file has a span. NATS keeps its audit
entry through `audit.Pending`, with the actor `system`, the user `nats` and the
file, and never the key.

The signature of the controller's key is the check
([ADR 0020](../../adr/0020-controller-key-signs.md)). It holds with each
`auth.type` of NATS, also `none`, and it is the check that each agent already
does. The nkey of the controller's NATS user was the second option. NATS made
that credential, but static users and `none` have no nkey. NATS authorization
was the third option: a request in the `reconcile` bucket, which no agent can
write. But with `auth.type` `none`, each client can write it.

The process of NATS connects as the role `setup`. That role reads the state
bucket, to read the two records. It writes only the offer,
`pki.cert.nats.offer`, and no other key of the state bucket.

### The files of NATS

| Item                                          | Owner and mode                   |
| --------------------------------------------- | -------------------------------- |
| `/var/lib/osapi/nats/pki/tls`                 | `osapi-nats:osapi-nats`, 0711    |
| `nats.key`, `nats.next.key`                   | 0600, `config.NATSKeyMode`       |
| `nats.crt`                                    | 0644                             |
| `SupplementaryGroups=` of the controller unit | none                             |
| `ReadWritePaths=` of the controller unit      | `/var/lib/osapi/controller` only |

Only NATS reads its key, also the next one. The directory has mode 0711, as
`pki` has. A client on the same host still reads `nats.crt` through it as its
`ca_file` (`config.TrustLocal`). The controller reads only `nats.crt` in `tls`,
and writes no file there.

### When a step fails

- NATS has no `controller.pub`, or the request has a key that NATS does not
  trust. NATS logs a warning at each pass, and makes nothing. The record stays a
  request, and `osapi client pki nats get` shows `requested_at` with no `next`.
- NATS serves the operator's `cert_file`. NATS refuses the rotation: its offer
  has the reason and no certificate. The controller writes the reason in
  `refused` of the record, and `pki nats get` shows it.
- NATS stops after it made the next files. At the next pass, it finds
  `nats.next.crt` with the fingerprint of `next`, and does not make it again.
- NATS stops between the two renames. At the next pass, it renames only the
  certificate. A start renames it too, before NATS checks its certificate. Else
  a start would find a pair that does not load, and make a new certificate that
  no agent trusts.

### Audit and spans

Each change of a file of NATS writes one audit entry, of the actor `system` and
the user `nats`. Each entry has fingerprints and the target `nats`, and never a
key:

| Change                          | Action        | Summary                                                           |
| ------------------------------- | ------------- | ----------------------------------------------------------------- |
| a person or a token asks        | `cert.rotate` | from the request or the local command                             |
| NATS makes the next certificate | `cert.create` | `file=nats.next.crt`, `next=<fingerprint>`                        |
| NATS switches                   | `cert.switch` | `previous=…`, `current=…`, and `reason=trusted` or `reason=grace` |

The writes of the controller to the record are steps of the rotation that the
`cert.rotate` entry started. Thus they write no entry of their own. NATS copies
the reason of the switch from the signed record.

The serials and the CA file are steps of the same rotation, so they write no
entry of their own either:

- The controller writes its highest serial in the same reconcile as the record.
  Its KV write is a span under `reconciler.reconcile`.
- Each agent writes its serial file and its CA file when it takes a record, in
  the span of the run of `agent-follow`. An agent host keeps no audit log.
  During a rotation, its signed registration reports the next certificate that
  it trusts as `nats_cert_next`.
- A reader that refuses a record with a lower serial changes nothing. It logs a
  warning, and writes no entry.

NATS keeps each entry in `audit.pending` before its write, as `audit.Pending` in
`internal/audit` does for the first-start writes
([Changes with no request](audit.md#changes-with-no-request)). It sends the
entry after the write, and the next start sends an entry that it did not send. A
first-start entry is keyed by its file. A rotation writes the same files again,
so its entry is keyed by the file and the fingerprint that the file has after
the write.

| Operation                          | Span                                                       |
| ---------------------------------- | ---------------------------------------------------------- |
| NATS makes and offers `next`       | `nats.tls_cert.next`, a root span, with its KV write       |
| NATS renames the files             | `nats.tls_cert.switch`, a root span                        |
| each reconcile of the controller   | `reconciler.reconcile`, `osapi.reconciler.name=nats-cert`  |
| each step of the reconciler        | `nats_cert.step`, with `osapi.nats_cert.switched`          |
| the handshake that reads `current` | `pki.nats_cert.served`, under the request or the reconcile |

A run of `nats-follow` that changes nothing has only the span of the run. A test
checks that no entry and no span holds a key or a certificate.

### What a user learns without the source

`osapi client pki nats get`, its API and its SDK type have `requested_at` and
`refused`, the reason of a refusal. These pages tell the steps: the reference
pages of the command and the endpoint, and `operate/nats.md` of the osapi docs.
The reference `certificates.md` of the `osapi-operations` skill tells them too.
The skill reads the command from `osapi help --json`.

### What the rotation does not cover

The rotation is for the embedded server. A NATS cluster that an admin runs
(osapi-io/osapi#1673) has a certificate for each server, which the admin
rotates.

## The join over HTTPS

It is built (osapi-io/osapi#1378). The agent sends the same signed request to
`POST /api/agent/join`, which is public, because the join token authorizes it.
The route has no CLI command: the agent calls it, not a person (`.NoCommand()`
in the [endpoint DSL](endpoints.md)). The spec marks it `x-osapi-program`, so
the SDK has the method and needs no example of it, which would spend a token.

The agent pins the API's certificate. It skips the check of the roots and
compares the SHA-256 of the leaf certificate with `fp`. Thus a self-signed
certificate works. A certificate that renews, such as a Let's Encrypt
certificate every 90 days, makes the join strings made before it not match. A
join token is short-lived, so this is a small cost.

The join waits at most `agent.pki.join_timeout` for the controller, 1 minute by
default. A join is one short request. When the join fails or the time ends, the
agent asks to be admitted over NATS. Thus a controller that completes the TLS
handshake and does not answer does not stop the start of the agent.

An `osapi://` join admits the agent, and gives it no NATS settings. `joinNATS`
leaves the config of such an agent as it is. Thus the agent has its NATS server,
its TLS and its auth in its own config.

## The config of the agent

The controller holds each agent's config in the `reconcile` bucket, at
`agent-config.<machine-id>`, and signs it.
[The config from the cluster](configuration.md#the-config-from-the-cluster)
tells the signature and the version. The config has:

- the labels
- `removed_labels`, the keys of the join token that do not count
- the maximum number of jobs
- the log level
- the interval of the facts

The `agent-config` loop of the agent reads its key every 10 seconds, with
`GetAgentConfig` (`internal/agent/config.go`). A change thus applies up to 10
seconds after its write, with no HTTP. Nothing needs a restart. The config has a
version, one higher at each change. `osapi client agent get` and the UI show the
version that the agent runs, and `behind` when the agent does not have the
newest one.

### The labels that count

The job client takes the labels of an agent from the controller, not from the
registration of the agent (`withLabels` in `internal/job/client`). They are the
labels of the join token in the admission record, then the labels of this config
over them, less each key of `removed_labels`. Only a registration that the
admitted key of the agent signed has them. These labels select:

- the hosts of a label target
- the agents that the job client seals the job key of a secret to
  ([A secret in the definition is sealed](job-system.md#a-secret-in-the-definition-is-sealed))
- the hosts that the target scope of a token and the targets of a vault cover

The labels decide who opens a secret, so the join and the controller decide them
([ADR 0046](../../adr/0046-labels-from-join-and-controller.md)). A label that
only the agent reports, such as a label of `agent.labels` with a key that
neither sets, is in `reported_labels` of the API. The CLI shows it as
`Reported labels`, and the UI shows it in chips with a dashed border. The
controller does not count it. A config that does not read gives the agent no
label. Thus a label that the config changed or removed does not come back from
the join.

Each label key of a host of the Cluster spec has one owner
([The labels in the signed config](reconcilers.md#the-labels-in-the-signed-config)).
A key that the stored spec declares for the host belongs to the cluster file,
and `osapi cluster apply` changes it. Each other key belongs to a person, and
`osapi client agent config update --labels` changes it. That command refuses a
key of the file. For a host of the spec, the config removes each key of the join
token that neither the spec nor a person sets. Thus a key that the spec no
longer declares stops counting, also on a host that joined with it. A person can
also remove a key of the join token. `label_owners` of the API gives the owner
of each label that counts: `file` or `hand`. The CLI shows it as `Label owners`,
and the UI shows the owner in the chip of each label. A spec that the controller
cannot read leaves `label_owners` out, because the agent itself is what the
request asks for.

On the agent, a label of the join token wins over a label of `agent.labels` with
the same key (`applyJoin` in `internal/agent/natsjoin.go`). The config wins over
both, and the agent removes each key of `removed_labels`. Thus the agent
consumes the jobs of each label that selects it.

The config has no NATS settings. A NATS join gives the agent its NATS server,
its TLS and its user, and the renewal gives it new credentials. The agent reads
its config over that NATS connection. Thus a config that changed the NATS server
would have to come over the connection that it replaces. If the new settings did
not operate, the agent would lose the controller and could not get a correction.

The controller does not push NATS settings
([ADR 0004](../../adr/0004-nats-settings-from-join.md)). A new name of NATS
needs a new join. A new host with the same name, and a new certificate, do not
([A move to a different NATS server](#a-move-to-a-different-nats-server)).

## A move to a different NATS server

Give NATS a DNS name, and set `controller.join.urls` to that name. The join
string then carries the name, and each agent keeps it in `nats-join.json`. The
agent reconnects to NATS with no limit, and it looks up the name again at each
attempt. Thus NATS can move to a different host with no join, when the new host:

- has the same DNS name,
- serves the same certificate, or a certificate that a root of the agent's
  system verifies for that name, and
- has the JetStream store of the old host, from
  `nats.server.jetstream.store_dir`.

The certificate must have the DNS name in its subject alternative names. With a
self-signed certificate, the agent pins that certificate, so each server that it
reaches must serve it. With a certificate that a system root verifies, the agent
checks only the name.

The embedded server stays one server, so a move cannot add the new server beside
the old one and then remove the old one. A cluster that an admin runs can. Each
process connects to it with a list of URLs (osapi-io/osapi#2256), as
[a NATS cluster that an admin runs](transport.md#a-nats-cluster-that-an-admin-runs)
tells.

A move to a different name, or to a different self-signed certificate, needs a
join of each agent:

1. Set `controller.join.urls` to the new address of NATS. Make a join token with
   a use for each host and the labels of the hosts:
   `osapi controller join token create --uses <n> --labels <k=v>`.
2. On each host, set `agent.join` to the new join string, and restart the agent.

The SHA-256 of the string is then not the one in `nats-join.json`. Thus the
agent joins with the new string and the keys that it has, and logs it. The
controller admits the machine again with those keys, and the token gives its
labels. After the new join worked, the agent replaces the files of the earlier
one. It also removes the next key of the controller and the serial of the NATS
certificate, because the new controller can be a different one. A
`nats-join.json` of an older build has no SHA-256. The agent uses that join, and
adds the SHA-256 of the `agent.join` that it has then.

A new certificate on the same address does not need a join. The
[rotation](#a-rotation-of-the-nats-servers-certificate) gives it to each agent.

## What each NATS setup needs

The NATS server does not decide the role of an agent. What the agent connects
with carries its permissions. What osapi can give an agent depends on what the
NATS administrator, the person who runs the NATS infrastructure, gives osapi:

osapi's embedded server runs in operator mode by default (osapi-io/osapi#1413).
With no `resolver_file` it makes these at its first start, in `nats-auth` of
`nats.server.key_dir`:

- the operator
- the account
- a credential for each role
- the three scoped signing keys: of the agents, of the join, and of the key of a
  controller

A controller or an agent on the same host uses them with no setting.

| NATS server                                             | The administrator provisions for osapi                                                                       | Bootstrap credential                | Agent credential                                                 | One agent cut from the bus                                                                                             |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | ----------------------------------- | ---------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| osapi's embedded server, in operator mode               | nothing                                                                                                      | a JWT for each token                | a JWT for each agent, with the tag of its machine                | at once: the account's revocation list                                                                                 |
| another server, in operator mode                        | an account for osapi, and two scoped signing keys whose templates are the agent's and the join's permissions | a JWT for each token                | a JWT for each agent, with the tag of its machine                | at once, with an operator signing key and a system account user for osapi; else when its JWT expires, with `agent_ttl` |
| another server, with auth callout                       | an `auth_callout` block that names osapi's issuer key (NATS 2.10 or later), and an nkey callout user         | the callout decides, per connection | the callout decides, per agent, with the subjects of its machine | at its next connection; with `agent_ttl`, at most that time later                                                      |
| another server, with `user_pass`, a user for each agent | a join user, and the entry of each agent user that `apply` prints                                            | the join user, in the join string   | `agent-<M>`, with a password that the join reply seals           | when the administrator removes the entry                                                                               |
| another server, with `nkey`, a user for each agent      | a join nkey, and the entry of each agent nkey that `apply` prints                                            | the join nkey, as `seed`            | the nkey that the agent makes at its join                        | when the administrator removes the entry                                                                               |
| another server, with `user_pass` or `nkey`, shared      | a join user or nkey, and one agent user, the same for each agent                                             | the join user or nkey               | the agent user, which the join reply seals                       | no: osapi refuses what the agent signs                                                                                 |
| no authentication, for development                      | nothing                                                                                                      | none                                | none                                                             | no                                                                                                                     |

A JWT or a callout decision with an empty `controller.join.agent_ttl` does not
expire. Thus a cut when the JWT expires, or at the next connection, needs
`agent_ttl`.

In operator mode, the role is in the user JWT. The controller signs a bootstrap
JWT that can send only the join request, and after the join an agent JWT with
the agent's subjects. The change of role is a new connection with the second
JWT. The server checks only the signature, and applies the permissions that the
JWT has. A scoped signing key keeps the operator's key with the administrator:
its template sets the most that osapi can give, and osapi cannot give more. Each
agent that connects with `agent.creds` connects as one user, so those agents
share it.

With static users, osapi cannot make a user on the server.
`controller.join.agent_users` selects the agent users: `own`, a user for each
agent, or `shared`, one agent user. The cluster file sets it as
`nats.join.agent_users`. The default is `own`. Only a user for each agent lets
NATS keep each agent to its own keys and cut one agent
([ADR 0077](../../adr/0077-each-job-is-sealed-to-each-recipient.md)).

- The administrator makes the join user, or the join nkey, and gives it to the
  controller's config as `controller.join.user`. The join string carries it. For
  an nkey, `controller.join.user.nkey_file` is the path of its seed file, as
  `agent.nats.auth.nkey_file` is. The config holds only the path, so the key
  needs no mask.
- With `own`, the controller makes the agent user of each machine at its join
  ([One NATS user for each machine](#one-nats-user-for-each-machine)).
  `osapi cluster apply` says that the users are `own`. It prints the server
  entry of each agent user, and each entry to remove. The administrator adds and
  removes the entries, and reloads the server.
- With `shared`, the administrator also makes the agent user, and gives it to
  the controller's config as `controller.join.agent`, with
  `controller.join.agent.nkey_file` for an nkey. The join reply carries it.
  `osapi cluster apply` says that the user is `shared`, and health shows the
  NATS users of the agents as `shared`.

An entry that `apply` prints has the subjects of one machine:

```text
authorization {
  users = [
    { user: "agent-4c1d9e0f...", password: "$2a$11$...",
      permissions: {
        publish: { allow: ["$KV.osapi-agent-facts.facts.4c1d9e0f...", ...] },
        subscribe: { allow: ["_INBOX_agent_agent-4c1d9e0f....>", ...] } } }
    { nkey: "UDXU4RCSJNZOIQHZNWXHXORDPRTGNJAHAHFRGZNEEJCPQTT2M7NLCNF4",
      permissions: { ... } }
  ]
}
```

The permissions of each role come from `bus.RolePermissions` in osapi, built
from the names of the streams and buckets of the config. An agent cannot make or
change a stream or a bucket, and cannot write the secrets, the enrollment
records or the object store. The agent's set names the keys of one machine
([The NATS user of each agent](agent-identity.md#the-nats-user-of-each-agent)).
A scoped signing key's template has it with `{{tag(machine)}}`. Each other user
of one agent has it with the machine ID. A shared user has the set of each
machine, with `*` in place of the machine ID. The join's bootstrap set is part
of osapi-io/osapi#1416.

Each ID of an agent or of a join has an inbox of its own, `_INBOX_<role>_<id>`
(osapi-io/osapi#2256). A connection subscribes only to the inbox of its ID, not
to `_INBOX.>`. The ID is the username of the user, the public key of its nkey or
of its JWT, or the ID of its join token. The controller and setup keep `_INBOX`.

Agents or joins that have the same ID share one inbox. Thus the agents of a
shared static user share one inbox, and so do the agents of `agent.creds`. The
joins of one join user share one inbox. In each setup, the joins of one token
share one inbox. Each agent has an inbox of its own with a JWT that the
controller mints, a callout user, or a static user of one agent. A reply that
holds a password or a seed is sealed to the agent.

- The template of a scoped signing key has `_INBOX_<role>_{{subject()}}.>`. The
  server puts in the public key of each user that the key signs.
- For each other user, `Permissions.ForUser` puts in the ID. These users are a
  user or an nkey of the server config, a JWT that the controller mints, and a
  callout user.
- The function `bus.SetInbox` gives each connection of the agent and of the join
  the inbox prefix of its user, as `Options.InboxPrefix` of
  [nats-client](../nats-client/README.md#the-inbox). That is the connection of
  the agent, its renewal and its rotation, and the join.
- The renewal and the rotation answer only in the inbox of the agent role. The
  join answers in the inbox of the join role or of the agent role,
  `bus.Inbox(role)`.
- The command `osapi nats permissions get` prints the template, and its help
  tells what `{{subject()}}` is.

A test on a NATS server shows that an agent gets its answer in its own inbox.

The credentials of `operator create` have the subjects of the version that made
them. The template of the signing key of the agents has them too. At each start,
the NATS server of osapi compares them with those of its version,
`natsauth.Current`. It compares the templates of the scoped signing keys in
`account.jwt`, and the user in `setup.creds`, `controller.creds` and
`agent.creds`. For each of those users, it checks the permissions of its role
and the seed in its file. It also checks that the account key signed the user,
with no expiry and no bearer token. The account key signs those three users with
their own permissions and no template. Thus a version that adds a subject only
to the setup role or to the controller changes no template. When one of them
differs, the server signs the account and the credentials again, before it reads
`resolver.conf`. The signing keys stay, so no agent joins again. The three users
of the credentials files get new user keys. The update writes the audit entry
`natsauth.update`, with the summary `type=operator templates`, and the span
`nats.operator.update`. `osapi install` then copies the new credentials to the
controller and restarts it ([The chain](install.md#the-chain)). With no install,
restart the controller. On a server that osapi does not run,
`osapi nats auth operator update` signs them again.

In each setup, the NATS credential is not the identity of the agent. The
controller verifies each record of an agent with the key that it admitted, and
seals each job to the admitted agents only
([Agent identity](agent-identity.md#the-identity-on-each-nats-auth-type)). Thus
in each setup, the controller refuses each record of a revoked agent, and seals
no new job to it. Until the bus cuts it, a revoked agent still receives jobs,
such as the jobs for `_any` and `_all`. The controller sends again each job of
`_any` that it took
([A removal in osapi](agent-identity.md#a-removal-in-osapi)). With a shared
static user, the bus never cuts it. The table's last column is only the cut from
the bus.

A host that has the join string can send the join request. Without a valid token
and the agent's signature, the controller admits nothing.

## Join a machine with no SSH

Nothing connects to the machine that joins. It gets osapi from GitHub with
[the install script](install.md#the-install-script), and joins over NATS. The
token has one use for each other machine:

```bash
# On the first machine
sudo sh install.sh && sudo osapi install --url https://ops.example.ts.net
sudo osapi -f /etc/osapi/controller.yaml controller join token create --expires 1h --uses 3 --labels group=web
# On each other machine, with the join string in join.txt
sudo sh install.sh --join join.txt
```

A cloud machine joins at its first boot, with this file for cloud-init:

```yaml
#cloud-config
packages: [curl]
write_files:
  - path: /run/osapi-join.txt
    permissions: "0600"
    content: "tls://nats.example.ts.net:4222?creds=...&token=..."
runcmd:
  - curl -fsSLo /run/install.sh https://github.com/osapi-io/osapi/releases/download/v0.4.0/install.sh
  - sh /run/install.sh --version v0.4.0 --join /run/osapi-join.txt
  - rm -f /run/osapi-join.txt
```

Name the version that the controller runs. A new machine has no `gh`, so the
script compares only the checksum. cloud-init runs the `rm` also when the line
before it failed. But the user data keeps the join string, and these can read
it:

- root on the machine, in the copy that cloud-init keeps
- each process on the machine, when the metadata service of the cloud gives the
  user data with no login, as that of EC2 does
- each person whose cloud account can read the settings of the machine

With it, each of them can join a machine. That machine gets the labels of the
token, the jobs for those labels and the secrets of those jobs. Thus give the
token a short life and only the uses that you need.
`osapi controller join token revoke` ends a token that has uses left. Put no
other secret in the user data.

A machine that joined in this way keeps its version until you upgrade it:

- Run the install script on it with no `--join`, then
  `sudo osapi install --agent`. The install checks the attestation of the
  release, so the machine needs GitHub and `tuf-repo-cdn.sigstore.dev`.
- Or run `sudo osapi agent privileged enable --name install` on it one time,
  also as a line of `runcmd`. Then `osapi client node install update` upgrades
  it ([The trust](install.md#the-trust)). The agent takes only a binary that a
  build key of the fleet signed, and it cannot check the attestation of a
  release. Verify a release that you upload yourself, and give
  `--allow-unsigned` ([The builds of the fleet](build-signatures.md)).

It cannot be in the file of `osapi cluster apply`, which connects to each host
over SSH. `osapi client cluster update` can put it in the Cluster spec, but the
next `apply` writes a spec without it. `operate/join.md` of the osapi docs has
these steps, and the `osapi-operations` skill names that page.

## Hosts that come and go

In operator mode and with the callout, the controller makes a NATS user for each
host. Thus a fleet that scales up and down needs nothing from the NATS
administrator at each host. With static users that are `own`, the administrator
adds the entry of each new host and removes the entry of each host that goes.
With a shared static user, the administrator does nothing for each host. NATS
then does not keep an agent to its own keys
([What each NATS setup needs](#what-each-nats-setup-needs)).

- **One join token for each group of hosts.** A token with enough uses and an
  expiry that outlives the image. It has the labels of the group, such as
  `role=web`. Each host that joins with it gets the labels. Rotate the token in
  the image or the launch template often:
  [others can read it there](#join-a-machine-with-no-ssh).
- **A machine ID for each host.** An agent's identity is `/etc/machine-id` on
  Linux. An image that ships a filled-in machine ID gives each clone the same
  identity, and the second clone replaces the first in admission. Ship the image
  with an empty `/etc/machine-id`, so that systemd makes one at the first boot.
- **Labels, not hostnames.** A host whose hostname is random is targeted by its
  labels: `--target role:web`.
- **`controller.pki.delete_after`.** It deletes an admitted machine that has not
  reported for that time, such as `24h`. Thus a host that went away leaves no
  record. Empty, the default, keeps each one.

## Revocation

An operator revokes an agent with the command of today:
`osapi client admission revoke --machine-id <id>`, or `reject` or `delete`
([Admission](admission.md)). No new command is necessary. The controller refuses
each record that the agent signs, seals no job to it, and writes no new config
for it ([A removal in osapi](agent-identity.md#a-removal-in-osapi)). The cut
from the bus is the last column of
[What each NATS setup needs](#what-each-nats-setup-needs).

With static users that are `own`, the next `osapi cluster apply` prints the
entry of the removed machine as an entry to remove. The bus cuts the agent when
the administrator removes the entry and reloads the server. A shared static user
is not cut, because each other agent uses it too.

In operator mode, the controller cuts the NATS user of an admitted machine that
it removes at once. First it writes the `revoked.` record, which stops each
renewal ([Admission](admission.md#a-removal-that-stops-in-the-middle)). Then it
does these steps:

1. It records the time of the revocation in the enrollment bucket, as
   `natsrevoked.<user key>`. Only a record that does not write stops the
   removal, and the removal can then run again.
2. It adds each recorded user to the revocations of osapi's account, in the JWT
   of `account_jwt_file`. It signs the account again with an operator signing
   key, `operator_signing_key_file`.
3. It sends the account to the server on
   `$SYS.REQ.ACCOUNT.<account>.CLAIMS.UPDATE` as a user of the system account,
   `system_creds_file`. That user can send only this update and read the reply.
4. The server closes each connection of the user, and refuses each JWT of the
   user from before the revocation. The agent logs
   `nats: authentication revoked`.

The settings are under `controller.join.revocation`.
`osapi nats auth operator create` writes the files: `account.jwt`,
`operator-signing.nk`, `system-signing.nk` and `system.creds`. The operator JWT
lists the operator signing key, and the system account lists its signing key.
Thus the operator's own key stays with the administrator.

The server keeps an account that it gets in memory only. The `MEMORY` resolver
of `resolver.conf` takes the update, and at its next start the server has the
account of its resolver file again. Thus the `revocation`
[reconciler](reconcilers.md) sends the account again each minute while a
revocation is left. It has one key, `tick`, because one send has the whole list.
It runs in each controller, because only a controller with `account_jwt_file`
can send. Each send has a `revocation.send` span. The admission change that
revokes the user writes the audit entry, and a send that repeats the account
writes none. The controller removes a revocation that is older than
`controller.join.agent_ttl`, because each JWT that it refuses has expired. Each
removal writes a system audit entry, `nats.revocation.remove`, with the user
`agent_ttl`. Its target is the public key of the NATS user, and it has the time
of the revocation. Two controllers can remove the same revocation at the same
time, and then each one writes an entry. With an empty `agent_ttl`, the
controller keeps each revocation.

A revocation names one user key. A machine that joins again gets a new user key,
so the revocation does not stop it. The machine needs a new token, or a new
admission.

A setup from before osapi-io/osapi#1523 has no `account.jwt`. At its next start,
osapi's own NATS server adds the files, with the keys that the setup has. For
another server, `osapi nats auth operator update` adds them. Until then, the
controller logs a warning, and a removed agent is cut when its JWT expires.

A revocation that the administrator makes with their own tools, such as
`nsc revocations add-user`, needs nothing from osapi. The agent cannot connect,
logs the error of the server, tries again with a backoff, and shows as an agent
that stopped reporting ([Admission](admission.md#machines-that-stop-reporting)).

## The lab joins in the same way

An image of the lab has no join string and no token. `osapi cluster apply` gives
a join string to each new agent, as it does in production. Thus a break in the
join breaks the lab first.
[NATS in operator mode and the join](../osapi-lab/README.md#nats-in-operator-mode-and-the-join)
tells how a VM joins.

## What this page does not cover

- The controller makes its own secrets at its first start (after #1308).
- How the join string gets to a host: a value in an image, cloud-init, DNS SRV
  discovery, or an install over SSH.
- A binary with extensions ([Extensions](extensions.md)).
