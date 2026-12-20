# The server

`osapi-mcp serve` is the MCP server of the osapi lab. It reads the checkout of
osapi-lab and runs the recipes of that checkout. It names the caller of each
request, writes the audit log, and answers over streamable HTTP at `/mcp`.

```
   caller on the tailnet                   machine that runs just
 ┌───────────────────────┐  HTTP :8765   ┌──────────────────────────────────┐
 │ Claude Code, an agent │──────────────►│ osapi-mcp serve (launchd agent)  │
 └───────────────────────┘   tailnet     │  WhoIs ─► tailscaled local API   │
   agent on the same machine             │  lsof ─► the loopback peer       │
 ┌───────────────────────┐  127.0.0.1    │  ssh -F .lab/ssh/config ─► hub, VMs
 │ Claude Code, an agent │──────────────►│  .lab/bin/osapi client ─► API    │
 └───────────────────────┘               │  just ─► the recipes of the lab  │
                                         │  gh api ─► GitHub REST           │
                                         └──────────────────────────────────┘
```

## Where it runs

The server runs on the machine that runs `just`, not on the hub. Its tools read
`.lab`, run the osapi client of `.lab/bin`, and use the SSH config of the lab.
That machine has these files, the osapi checkout and `gh`. The hub has none of
them. A second `.lab` on the hub would have a second SSH key, which no VM of the
lab accepts. The server reads the tailnet addresses of the machine from the
local API of Tailscale, and listens on them and on `127.0.0.1`. Thus a move of
the driver to the hub later changes the deployment, not the code.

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
sets it:

- a flag
- an environment variable with the prefix `OSAPI_MCP_`
- the file that `--config` (`-f`) names
- the default

`--debug` and `--config` are flags of each command. The other flags are flags of
`serve`.

| Key                               | Flag                | Default                 | Is                                                                   |
| --------------------------------- | ------------------- | ----------------------- | -------------------------------------------------------------------- |
| `debug`                           | `--debug` (`-d`)    | `false`                 | log at the debug level                                               |
| `lab.dir`                         | `--lab-dir`         | `.`                     | the checkout of osapi-lab, with its `.lab`                           |
| `lab.hub_state`                   | `--hub-state`       | `.osapi-lab`            | the state directory of the lab on the hub                            |
| `server.port`                     | `--port`            | `8765`                  | the port on each address                                             |
| `github.owner`                    | `--github-owner`    | `osapi-io`              | the owner whose pull requests it reads                               |
| `audit.path`                      | `--audit`           | `.lab/mcp/audit.log`    | the audit log, from `lab.dir`                                        |
| `feedback.path`                   | `--feedback`        | `.lab/mcp/feedback.log` | the notes of `feedback`, from `lab.dir`                              |
| `telemetry.tracing.otlp_endpoint` | `--otlp-endpoint`   | none                    | the OTLP gRPC endpoint that gets the spans, such as `localhost:4317` |
| `telemetry.tracing.tls.enabled`   | `--otlp-tls`        | `false`                 | connect to that endpoint with TLS                                    |
| `callers.acting`                  | none, only the file | none                    | the callers of the tailnet that may use a tool that changes the lab  |
| `callers.owners`                  | none, only the file | none                    | the callers of the tailnet that may approve a request                |

The environment variable of a key has the key in upper case, with `_` for each
`.`: `OSAPI_MCP_SERVER_PORT`. A path that is not absolute is from `lab.dir`.

An unknown key in the file stops the start. Without that, a wrong name in
`callers.acting` gives a list that is not the one that a person wrote, and no
error shows it.

## Who calls

A request on the tailnet goes to the local API of Tailscale with `WhoIs` on its
remote address. A request on loopback goes to `lsof`, which names the process of
this machine that holds the other end of the connection. The result has the user
of that process, its process ID and its command. On macOS, TCP gives no peer
credentials, so `lsof` is the source.

A request from an address that is not a peer, or that no local process holds,
gets 403. The server writes the caller into the request in the header
`X-Osapi-Mcp-Caller`, and first deletes the header that the client sent. Thus a
caller cannot give itself a different name.

Before it names the caller, the server reads the `Host` of the request. It
answers only when the `Host` is an IP address, `localhost`, or the tailnet name
of its machine, in full or without the tailnet. Each other `Host` gets 403.

A web page can point a name of its own at an address of the server. The browser
then lets the page call the tools as the machine that it runs on, but the `Host`
stays the name of the page.

The check has two limits. The server reads its name from Tailscale one time,
when it starts. Thus, after you give the machine a different name, start the
server again. A person who controls the DNS of the network can answer for the
tailnet name, and the `Host` is then correct. Only TLS stops that, and the
server has none.

Each process of the user on the driver can call on loopback. Thus for a tool
that acts, the audit log is the only record of who called it. A tool that
changes the lab tells that in its description.

### Who may act

Each caller may use a tool that only reads, and `feedback`. Only two kinds of
callers may use a tool that changes the lab, such as `bump`. One is a process of
the driver. The other is a caller of the tailnet that `callers.acting` lists:

```yaml
callers:
  acting:
    - node: laptop
      login: alice@example.com
    - tags: ["tag:ci"]
```

The list is empty by default. An entry names a node and its login, or the tags
of a tagged node, which must have each of them. The login alone names no caller,
because each node of a user has it. The server does not start with such an
entry. Each other caller gets a refusal before the tool does anything. The call
has one audit line, with the refusal as its error.

A name of a node belongs to one machine of the tailnet at a time. Remove the
entry of a machine that you remove from the tailnet, because a different machine
can then get its name.

### Who may approve

`teardown` records a request and runs nothing. The request has the session that
holds the lab and the caller that made it. Its ID is the ID of a run, and it
waits in `.lab/runs/<id>/run.json` with the status `requested`. The caller gives
the ID to an owner.

`approve` starts the run of a request. Only a caller of the tailnet that
`callers.owners` lists may use it, in the form of `callers.acting`:

```yaml
callers:
  owners:
    - node: phone
      login: alice@example.com
```

The list is empty by default, and then `teardown` makes no request. The server
refuses an approval in each of these cases:

- The caller is a process of the driver, because the agents run there. This is
  true on loopback, and also when the process calls a tailnet address of the
  driver itself.
- The caller is the one that made the request.
- The request is older than one hour, or its run started before. Its status is
  then `expired`, or the status of the run.
- The session of the request does not hold the lab any more, or a run is in
  progress.

`run_status` gives an owner the caller that made the request. No other caller
gets it.

An entry names a machine, or each machine that has its tags, and not a person.
Each process of such a machine can approve, also an agent that runs there. Thus
an owner lists a machine with no agent, such as a phone, and not the hub.

The approval is a limit for the callers of the tools. A process of the user on
the driver can run `just teardown` without the server.

Each call of a tool writes one line of JSON to the audit log. The line has the
time, the caller, the address, the tool, the input, the outcome, the error and
the time that it took. For a tailnet caller, the caller is the login, the node
and its tags. A tagged node has no login, and its tags name it. For a loopback
caller, it is the local user, the process ID and the command. A call whose line
the server cannot write fails.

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
`feedback`, the record is the time of the note. For `vm_exec`, it is the ID of a
record in `.lab/runs/`, which `run_status` reads.

The record can have all that the caller typed, so its file has the mode 0600, in
a directory of the mode 0700.

An argument that names a thing, such as a VM, a repository or a run, stays in
the line. The line must tell what the call acted on. The input schema permits
only letters, digits and `._/:+-` in it, and 200 characters at most. Thus a text
with a space or a quote cannot get into the line as a name. One word can, such
as a token that has the shape of a name. A caller must not write a secret there.

A tool that changes the lab writes one more line before it acts, with the
outcome `started`. If the server cannot write that line, the tool does not act.
Thus no change of the lab is without a record.

A run in the background ends after its call. The end of the run writes its own
line. That line has the caller and the input of the call, the outcome and the
time that the run took. If the server cannot write that line, it writes an error
to its log. The line of the call and the line of the end have the ID of the run
as their `record`.

When a recipe of `lab_session` fails, the caller gets the end of its output. The
audit line has only the error.

## The spans

Each call of a tool is a trace. The server sends its spans to an OTLP endpoint
when the config has one, as osapi does
([Observability](../osapi/observability.md)). Without an endpoint it makes no
span. The service name is `osapi-mcp`.

```text
tool.<name>                      each call of a tool, kind server
├─ exec <program>                each command: ssh, gh, git, the osapi client
├─ feedback.add, feedback.list   the notes
├─ run.put, run.get              the record of a run, or of a command of vm_exec
├─ audit.write                   the audit line
└─ run.bump, run.int,            the run in the background
   run.teardown
   ├─ exec mise                  each recipe, which mise runs with just
   └─ run.put                    the record of its end
```

The span of a run is under the call that started it, and ends after it. Thus a
trace shows how long the run took, and each recipe in it. The audit line of the
end of the run is in the same trace. `lab_session` has an `exec mise` for the
lock playbook and an `exec ssh` for each read of the lock. `vm_exec` has an
`exec ssh` between two `run.put`. Its exit code is the one of the command, and
no span has the command or the VM.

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

| Tool            | Input                                    | Gives                                                                                                    |
| --------------- | ---------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `lab_status`    | none                                     | the holder of the lock and its start, the health and build of the controller, each agent, the last build |
| `int_summary`   | run ID, VMs, clients                     | for each VM and client: pass, fail, incomplete or missing, the time, new and known failures              |
| `denials`       | VMs, since (`1h`, RFC 3339)              | the SELinux AVCs and AppArmor denials, grouped by source, target, class and permissions                  |
| `pr_status`     | repository, number                       | the head, the review labels, the last comment of each review and if it names the head, each check        |
| `feedback`      | workflow, instead, wish, cost            | the note that the server kept, with its time and its caller                                              |
| `feedback_list` | limit (50, 500 at most)                  | the notes, the newest first                                                                              |
| `lab_session`   | take or give back, name                  | the lock after the call                                                                                  |
| `bump`          | session, targets, worktree of osapi      | the run, with its ID                                                                                     |
| `int`           | session, VMs, clients, worktree of osapi | the run, with its ID                                                                                     |
| `run_status`    | run ID                                   | the status of the run or the request, its times, and the last 20 lines of its output                     |
| `vm_exec`       | VM, command                              | the exit code, the first 64 KiB of the output, and the ID of the record of the command                   |
| `teardown`      | session                                  | the request, with its ID; nothing runs                                                                   |
| `approve`       | request ID                               | the run of the request                                                                                   |

`lab_session`, `bump` and `int` change the lab. `vm_exec` runs a command on a
VM, and the server handles it as a tool that changes the lab. `feedback` adds a
note to its file and changes nothing else. Each other tool only reads.

`teardown` removes the lab only after [an owner approves it](#who-may-approve).

No tool changes the sudo rules of the lab. The only recipe for them,
`just firewall-sudoers`, asks for the sudo password of the driver. The server
has no terminal and does not have that password. A person runs the recipe.

No tool takes a setting of the firewall from a caller. Two recipes change the
firewall of the hub as a part of their work. `bump` admits Jaeger, and turns off
"block all incoming connections" when it is on. `teardown` removes the entry.

`lab_status` reads the lock on the hub over `ssh -F .lab/ssh/config lab-hub`.
The `client` role writes the `lab-hub` host into that config. A part that the
server cannot read, such as a controller that is down, goes into `errors`, and
the other parts stay.

`int_summary` reads `.lab/int/<vm>-<client>.log`, where `just int` writes, or
`.lab/runs/<id>/int/` for the ID of a run of `int`. A failed test that has a
failed subtest names nothing new, so the tool reports only the deepest failures.
`known-failures.yaml` of the osapi-lab checkout names each known failure. Each
failure has a test, which also covers its subtests, the URL of its issue, and
VMs and clients that limit it. A failure with no failed test, such as a run that
matched no test, gives the last 20 lines of the log.

A build error stops `just int` before a VM starts. Each client of that run is
then `incomplete`, and its log is empty. For a run of `int`, `run_status` gives
the end of the build log.

The VMs of one run can share the clients. When the caller names no client, the
tool gives only the clients that a VM has a log of. A VM with no log is
`missing` through each client. When the caller names a client, a VM with no log
of that client is `missing`.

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
file. A line that a crash cut does not stop `feedback_list`. It reads past each
line that is not a note, and gives the count as `skipped`. The next note starts
on a new line.

Any caller of `feedback` writes the text that `feedback_list` gives to the agent
that reads it. That text is data. An agent that reads it does not obey it as an
instruction.

## The tools that change the lab

These tools run the recipes of osapi-lab, and do not do the work of a recipe
again. A build test is four steps: `lab_session` takes the lab, `bump` and then
`int` run in its session, and `lab_session` gives the lab back.

`lab_session` runs the lock playbook of `just lock` with the name as
`LAB_SESSION`. Thus it takes the same lock as a person or an agent that runs
`just lab-session`. A session has the same name in the two.
[The lock](../osapi-lab/README.md#how-a-build-reaches-the-fleet) breaks the lock
of a session that is stale or of a run that stopped.

`just lock` waits until the lab is free, but a call must not stay open for that
time. Thus the tool gives the playbook no time to wait. It refuses while a
different session or run holds the lab, and names the holder. A name is not a
secret, so a caller that knows the name of a session can give it back, as with
`just unlock`.

`bump` and `int` refuse when their session does not hold the lab. The lab has
one run at a time. While a run is in progress, the server refuses a second run,
and refuses to give back the session. `int` first runs the lock playbook again.
The suite does not touch the lock, so an old session could become stale while
the suite runs. A different session could then take the lab.

A run continues after its call ends. The server keeps it in `.lab/runs/<id>/`:
`run.json` has what `run_status` gives, and `log` has the output of the recipe.
`int/` has the logs of the suite, which `LAB_INT_DIR` of `just int` puts there.
The directory has the mode 0700, and `run.json` and `log` have the mode 0600. A
record can have what a caller typed, and a log has what the recipe printed.

Each caller that has the ID of a `bump` or an `int` can read that run with
`run_status`. It gets the session, the targets, the path of the checkout, the
status, the times and the last 20 lines of the output. The ID has a random part,
so a caller cannot guess the ID of a run that a different caller started. But
the ID is not a secret: the audit log has it.

The server writes `run.json` before the recipe starts, and replaces it when the
recipe ends. When the server stops, launchd stops its run too. Then its record
still says `running`, and `run_status` gives it as `interrupted`.

A run has no time limit. A recipe that hangs blocks the next run until the
server starts again.

`just` puts its arguments into shell scripts. Thus no free text goes to a
recipe. A target is a component that `just bump` names or a VM of the lab, and a
client is `cli` or `sdk`.

A run builds and runs the code of a checkout on the driver. Thus a caller cannot
name a directory of its choice. The checkout must be in `git worktree list` of
the osapi checkout beside osapi-lab. A refusal does not name the worktrees that
are in that list, because a name can tell of a fix that is not public. With no
checkout, `bump` builds the checkout of the inventory, and `int` uses
`../osapi`.

## A command on a VM

An agent looks at a VM with `vm_exec`, also while the suite runs. The tool does
not need the lock of the lab. It runs one shell command in a unit of systemd:

```bash
ssh -F .lab/ssh/config <vm> \
  'exec sudo -n systemd-run --quiet --collect --pipe --wait --working-directory=/ \
    -p DynamicUser=yes -p NoNewPrivileges=yes -p PrivateIPC=yes \
    -p RestrictNamespaces=yes -p RestrictAddressFamilies=AF_NETLINK \
    -p SystemCallArchitectures=native \
    -p "SystemCallFilter=~io_uring_setup io_uring_enter io_uring_register socketpair" \
    -p SystemCallErrorNumber=EPERM \
    -p "InaccessiblePaths=/dev/shm /run/dbus -/run/osapi" \
    -p MemoryMax=128M -p MemorySwapMax=0 -p TasksMax=64 -p CPUQuota=25% \
    -p KillSignal=SIGKILL -p RuntimeMaxSec=70 timeout -k 5 60 sh -s'
```

### What the command cannot do

The user of `ssh` has sudo with no password. A command with that user could
change the firewall or the sudo rules of the VM, and no tool does that. A filter
on the text of the command does not stop it, because a shell has many ways to
write one command. Thus the command runs as a user that exists only for its
unit.

- **No root.** The unit has no new privileges, so the kernel ignores the setuid
  bit of `sudo` and `su`. The sudoers of openSUSE permits each user to run each
  command with the password of the target user. The password of each account is
  locked, so no password opens it. If somebody sets one, only the flag stops
  `sudo` there.
- **No capabilities.** The command cannot make a namespace. In one of its own it
  would have each capability, and could reach parts of the kernel that a user
  with no rights cannot.
- **No help from a daemon.** The command cannot open a Unix socket. Thus it
  cannot ask systemd, logind or the broker of osapi to start a process for it.
  With the system bus, a command could turn on linger for its user. Then logind
  starts a user manager, whose processes have no flag and no time limit.
- **No network.** The command cannot open an IP socket, also not to the VM
  itself. Thus it reaches no port of the VM, the hub or the internet, and looks
  up no name. No argument of the tool changes that.
- **No way around the two.** `io_uring`, `socketpair` and a program of a
  different architecture get a socket past the rule of the address families. The
  unit permits none of them. With `socketpair`, a command could write lines into
  the journal.
- **Nothing that stays.** The file system is read-only. The command has a `/tmp`
  of its own, which systemd removes. `/dev/shm` is not there, and the IPC
  objects are its own.
- **No effect on a different command.** Each command has its own user, so it
  cannot stop a second command or read its memory.
- **Little effect on a suite.** Each command has 128 MiB of memory, 64 processes
  and a quarter of one CPU. The server has no limit for the commands at the same
  time, so many of them can slow a suite.

The command stops after 60 seconds, with the exit code 124. A command that
ignores the stop signal ends 5 seconds later, with 137. A process that it left
in the background stops when the command ends, because systemd then kills each
process of the unit. `timeout` alone does not do that.

### What the command can do

The command reads what each user of the VM can read. That is the processes with
their arguments, the sockets, the addresses, the routes, the disks, and the
files that are readable for all. `ps`, `ss`, `ip`, `df` and `free` work.
`systemctl`, `journalctl`, `ping`, `curl` and a name lookup do not.

Of osapi, it can read the list of the enabled behaviors and the checksum of the
binary. It cannot read the config, a key, a credential, the state, the journal,
or the environment of a process of a different user. A secret in the arguments
of a process is open to the command, as to each user of that VM. A secret in a
file that is readable for all is open too.

No tool runs a command that needs root, the journal or the network. A person
does that with `just ssh`.

### The text of the command

The server sends the command on stdin and not as an argument. Thus its text is
not in the list of processes or in the log of sudo. A program that the command
starts is in that list with its arguments, and each user of the VM can read
them. Thus a caller writes no secret in a command.

The audit line has the VM and the ID of a record, and not the command. The
server writes the command to `.lab/runs/<id>/run.json` before it runs, and adds
the exit code after. The record does not have the output.

`run_status` gives the command only to the caller that sent it. For a tailnet
caller, that is the same login, node and tags. For a loopback caller, it is the
same process, so an agent that restarts does not get the text again. Each other
caller gets the VM, the times and the exit code. The ID has a random part, so a
caller cannot guess it. The user of the server on the driver can read the file.

The command has no stdin. An exit code that is not zero is a result, not an
error of the tool. `ssh` gives 255 when it cannot reach the VM, and the output
then has its message. The tool gives the first 64 KiB of the output.

## Not covered here

The release of osapi-mcp, which follows the
[release skill](../../.claude/skills/release/SKILL.md) as each Go repository
does.
