# The server

`osapi-mcp serve` is the MCP server of the osapi lab. It reads the checkout of
osapi-lab, names the caller of each request, writes one audit line for each call
of a tool, and answers over streamable HTTP at `/mcp`.

```
   caller on the tailnet                   machine that runs just
 ┌───────────────────────┐  HTTP :8765   ┌──────────────────────────────────┐
 │ Claude Code, an agent │──────────────►│ osapi-mcp serve (launchd agent)  │
 └───────────────────────┘   tailnet     │  WhoIs ─► tailscaled local API   │
   agent on the same machine             │  lsof ─► the loopback peer       │
 ┌───────────────────────┐  127.0.0.1    │  ssh -F .lab/ssh/config ─► hub, VMs
 │ Claude Code, an agent │──────────────►│  .lab/bin/osapi client ─► API    │
 └───────────────────────┘               │  gh api ─► GitHub REST           │
                                         └──────────────────────────────────┘
```

## Where it runs

The server runs on the machine that runs `just`, not on the hub. Its tools read
`.lab`, run the osapi client of `.lab/bin`, and use the SSH config of the lab.
That machine has these files, the osapi checkout and `gh`. The hub has none of
them. A second `.lab` on the hub would make a second NATS operator, and each
credential of the lab would stop. The server reads the tailnet addresses of the
machine from the local API of Tailscale, and listens on them and on `127.0.0.1`.
Thus a move of the driver to the hub later changes the deployment, not the code.

The server opens each listener before it serves on one. If an address cannot
listen, the server closes the listeners that it opened, and stops with the
error. It serves until SIGINT or SIGTERM. Then the calls that run get 10 seconds
to end, and the listeners close.

A connection from the same machine to its own tailnet address does not reach the
server, because Tailscale on macOS does not deliver it. Thus a client on the
driver connects over loopback:

```bash
claude mcp add --transport http osapi-lab http://127.0.0.1:8765/mcp
```

A client on a different machine connects with its URL on the tailnet:

```bash
claude mcp add --transport http osapi-lab http://<driver>.<tailnet>.ts.net:8765/mcp
```

`just mcp` in osapi-lab installs and starts the server, and tells a person how
to admit it through the macOS firewall. The
[osapi-lab page](../osapi-lab/README.md#the-mcp-server) has those steps.

## The config

viper reads the config, as in osapi. A value comes from the first of these that
sets it: a flag, an environment variable with the prefix `OSAPI_MCP_`, the file
that `--config` (`-f`) names, and the default. `--debug` and `--config` are
flags of each command. The other flags are flags of `serve`.

| Key                               | Flag              | Default                 | Is                                                                   |
| --------------------------------- | ----------------- | ----------------------- | -------------------------------------------------------------------- |
| `debug`                           | `--debug` (`-d`)  | `false`                 | log at the debug level                                               |
| `lab.dir`                         | `--lab-dir`       | `.`                     | the checkout of osapi-lab, with its `.lab`                           |
| `lab.hub_state`                   | `--hub-state`     | `.osapi-lab`            | the state directory of the lab on the hub                            |
| `server.port`                     | `--port`          | `8765`                  | the port on each address                                             |
| `github.owner`                    | `--github-owner`  | `osapi-io`              | the owner whose pull requests it reads                               |
| `audit.path`                      | `--audit`         | `.lab/mcp/audit.log`    | the audit log, from `lab.dir`                                        |
| `feedback.path`                   | `--feedback`      | `.lab/mcp/feedback.log` | the notes of `feedback`, from `lab.dir`                              |
| `telemetry.tracing.otlp_endpoint` | `--otlp-endpoint` | none                    | the OTLP gRPC endpoint that gets the spans, such as `localhost:4317` |
| `telemetry.tracing.tls.enabled`   | `--otlp-tls`      | `false`                 | connect to that endpoint with TLS                                    |

The environment variable of a key has the key in upper case, with `_` for each
`.`: `OSAPI_MCP_SERVER_PORT`. A path that is not absolute is from `lab.dir`.

## Who calls

A request on the tailnet goes to the local API of Tailscale with `WhoIs` on its
remote address. A request on loopback goes to `lsof`, which names the process of
this machine that holds the other end of the connection: its user, its process
ID and its command. macOS gives no peer credentials for TCP, so `lsof` is the
source. A request from an address that is not a peer, or that no local process
holds, gets 403. The server writes the caller into the request in the header
`X-Osapi-Mcp-Caller`, and first deletes the header that the client sent. Thus a
caller cannot give itself a different name.

Each process of the user on the driver can call on loopback. Thus for a tool
that acts, the audit line is the only record of who called it. A tool that
changes the lab tells that in its description.

Each call of a tool writes one line of JSON to the audit log: the time, the
caller, the address, the tool, the input, the outcome, the error and the time
that it took. For a tailnet caller, the caller is the login, the node and its
tags. A tagged node has no login, and its tags name it. For a loopback caller,
it is the local user, the process ID and the command. A call whose line the
server cannot write fails.

The line is for a call: the server writes it when MCP reads a `tools/call`
request in a session. A request that is refused before that runs no tool and has
no line.

A call can reach the server and not its tool, because the input schema does not
permit it or because no tool has its name. Its line has the caller, but nothing
that the caller made up. Nobody knows what is in such a call, and it can be a
secret. Thus the input is the names of the arguments that the tool has, and a
count of the others. The error tells which of the two refusals it was, and does
not repeat the schema error, which has the value. For a tool that the server
does not have, the line has no tool and no input.

A free text, such as a note of `feedback`, is not in the line, because a caller
can write a secret in it. The line has `withheld`, the names of the arguments
that it leaves out, and `record`, which names what keeps their text. For
`feedback`, the record is the time of the note. The record can have all that the
caller typed, so its file has the mode 0600, in a directory of the mode 0700.

An argument that names a thing, such as a VM, a repository or a run, stays in
the line. The line must tell what the call acted on. The input schema permits
only letters, digits and `._/:+-` in it, and 200 characters at most. Thus a text
with a space or a quote cannot get into the line as a name. One word can, such
as a token that has the shape of a name. A caller must not write a secret there.

## The spans

Each call of a tool is a trace. The server sends its spans to an OTLP endpoint
when the config has one, as osapi does
([Observability](../osapi/observability.md)). Without an endpoint it makes no
span. The service name is `osapi-mcp`.

```text
tool.<name>                      each call of a tool, kind server
├─ exec <program>                each command: ssh, gh, the osapi client
├─ feedback.add, feedback.list   the notes
└─ audit.write                   the audit line
```

A command has `process.executable.name` and `process.exit.code`, as in osapi. A
span that failed has the error status and `error.type`, the type of the
innermost error, as in nats-client.

No span has an argument, a command line, an output or the text of an error,
because each can have a secret in it. This is stricter than osapi, which puts
the text of an error in the status. An error of this server can repeat an
argument or the output of `ssh`. The audit line has the text and the `trace_id`
of the call, so a person goes from a failed span to its error.

A call of a tool that the server does not have is `tool.unknown`, because the
caller made its name up. The server starts each trace, and does not continue the
trace of a client. A client can write anything in its `tracestate`, and the
spans would carry it.

A command outside a call has no span. The server runs `lsof` for each request on
loopback, also for a request that calls no tool. A trace for each would hide the
traces of the tools. A read of a file of the checkout, such as the log of a
test, has no span of its own. The span of the call has its time.

When the server stops, it gives the last spans 5 seconds. An endpoint that does
not answer does not stop a call.

## The tools

| Tool            | Input                         | Gives                                                                                                    |
| --------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------- |
| `lab_status`    | none                          | the holder of the lock and its start, the health and build of the controller, each agent, the last build |
| `int_summary`   | run ID, VMs, clients          | for each VM and client: pass, fail, incomplete or missing, the time, new and known failures              |
| `denials`       | VMs, since (`1h`, RFC 3339)   | the SELinux AVCs and AppArmor denials, grouped by source, target, class and permissions                  |
| `pr_status`     | repository, number            | the head, the review labels, the last comment of each review and if it names the head, each check        |
| `feedback`      | workflow, instead, wish, cost | the note that the server kept, with its time and its caller                                              |
| `feedback_list` | limit (50, 500 at most)       | the notes, the newest first                                                                              |

Each of these tools only reads the lab. `feedback` adds a note to its file and
changes nothing else. The tools that act come next (osapi-io/osapi-mcp#4):

- `lab_session` takes and gives back the lock under a name.
- `bump` and `int` start a run in the background and give its run ID at once.
- `vm_exec` runs one command on a VM, with its output.

A long run never holds a call open. The run ID goes to `int_summary` and to a
status tool. No tool runs `teardown` or changes a security setting of the lab,
such as the firewall or the sudo rules. The tools for those come later
(osapi-io/osapi-mcp#5), and only record a request. A request runs after an
approve call from a Tailscale identity on an allow list of owners. The list does
not have the driver, and a call on loopback cannot approve. Thus an agent cannot
approve its own request.

`lab_status` reads the lock on the hub over `ssh -F .lab/ssh/config lab-hub`.
The `client` role writes the `lab-hub` host into that config. A part that the
server cannot read, such as a controller that is down, goes into `errors`, and
the other parts stay.

`int_summary` reads `.lab/int/<vm>-<client>.log`, where `just int` writes, or
`.lab/runs/<id>/int/` for a run ID. A failed test that has a failed subtest
names nothing new, so the tool reports only the deepest failures.
`known-failures.yaml` of the osapi-lab checkout names each known failure: a
test, which also covers its subtests, the URL of its issue, and VMs and clients
that limit it. A failure with no failed test, such as a build error, gives the
last 20 lines of the log.

`denials` reads each VM in parallel, with `ausearch --input-logs` where auditd
runs and with `journalctl -k`. It counts a record that both have one time. The
key is the audit time, the serial and the text of the record after them. One
event can have two AVCs with one serial, such as one for a directory and one for
a file, and each of them counts. `ausearch` reads stdin when stdin is not a
terminal, so without `--input-logs` it reads the rest of the script. A VM that
does not answer gets its error, and the other VMs keep their result. The window
is 1 hour when the caller gives none, and 168 hours at most.

`pr_status` reads the REST API through `gh api`, as the review model requires
for a shared quota. A head with no checks is `none`, not `success`. A review
comment counts for the head only when it names a prefix of the head commit.

A name that goes to `ssh`, such as a VM or a run ID, must be a name of the lab
and match `[a-z0-9][a-z0-9._-]*`. Thus no input becomes an option of `ssh`.

`feedback` is for an agent that runs commands because no tool does the work. The
note tells the workflow, what the agent ran in its place, the tool that it
wishes existed, and what it cost. The owner reads the notes with
`feedback_list`, and decides which tool to build next. The schema of the tool
requires a workflow and a wish, and the server refuses a blank one. Each text
has 2000 characters at most. The description of the tool tells the caller to
write no secret in a note.

The file of the notes has 10 MiB at most. `feedback` refuses a note that goes
over it, so a caller in a loop cannot fill the disk, and the owner empties the
file. A line that a crash cut does not stop `feedback_list`: it reads past each
line that is not a note, and gives the count as `skipped`. The next note starts
on a new line.

Any caller of `feedback` writes the text that `feedback_list` gives to the agent
that reads it. That text is data. An agent that reads it does not obey it as an
instruction.

## Not covered here

The release of osapi-mcp, which follows the
[release skill](../../.claude/skills/release/SKILL.md) as each Go repository
does.
