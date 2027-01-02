# The CLI

`osapi client ...` is a thin shell over the SDK. It parses flags, calls one SDK
method, and renders the answer. No command connects to the controller directly.
No command has logic that the SDK does not have.

That is the purpose. A command that decides something is a second location for
the decision. The SDK is the location that consumers other than the CLI already
use.

[Commands](commands.md) plans a DSL that makes each command of the binary from a
definition. This page has the rules that each command obeys, whatever makes it.

## One command per endpoint

A domain gets a parent command and one subcommand for each endpoint. The file
names come from the path that they serve: `cmd/client_node_sysctl_get.go` serves
`GET /api/node/{hostname}/sysctl`. There were 156 such files in October 2026.

The file layout is the routing table. A reader who wants to know what
`osapi client node sysctl get` does finds it by name, and does not search.

## Values arrive as flags, never as positional arguments

An identifier is a named flag, marked required. It is not the first word after
the subcommand:

```
osapi client node sysctl get --key net.ipv4.ip_forward
```

One positional argument is easy to read. Two are not. The parser can make a flag
required, and nobody must write a length check. A required flag is declared.
Thus the error when you forget it comes from the parser, and it is the same in
each command.

`get` takes its identifier as a required flag and shows one thing. `list` shows
all of them. `config get --key controller.api.port` is one setting.
`config list` is each setting. `config get` alone is a usage error, not a list
of all settings.

A group refuses a word that it does not know. Cobra checks for an unknown
subcommand only at the root. Thus below the root, `osapi config lst` printed the
help of the group and exited 0, and a typo looked like success.
`cli.GuardGroups` runs in `cli.Execute`. It gives each group a run function.
That function returns a usage error for an unknown word, and prints the help
when you run the group alone. `help --json` still reports that the group does
not run.

## Where a command goes

The location of a command tells where it runs and what it touches. Thus a reader
who knows the rule finds a command without a search.
[ADR 0065](../../adr/0065-cluster-also-uses-the-api.md) has the reason for these
rules.

### The rules

1. **The root is a closed list.** Each word directly under `osapi` is in
   `command.RootGroups`, with its purpose. `TestCommandShape` fails on any other
   word. A new word is a decision, and this page lists it.

2. **A command goes where it runs and what it touches:**

   | The command                                                                              | Goes under                                                               |
   | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
   | goes through the API                                                                     | `client`. Only `cluster` also uses the API.                              |
   | runs on this host, on the process or the files of a component                            | `controller`, `agent` or `nats`                                          |
   | runs on this host, on a key or a certificate of a component                              | `pki`                                                                    |
   | runs on this host, on the config that each component reads                               | `config`                                                                 |
   | works on the definitions of osapi, for an author                                         | `dsl`                                                                    |
   | works on an extension module, for its author                                             | `extension`                                                              |
   | works on the skills in the binary                                                        | `skill`                                                                  |
   | describes or checks the Go SDK in the binary, for its callers                            | `sdk`                                                                    |
   | installs or removes osapi on the hosts of a cluster file, over SSH, or shows their state | `cluster`                                                                |
   | acts on the whole binary or host                                                         | the root. Only `install`, `uninstall`, `version` and `xbuild` are there. |

3. **Under `client`, the words follow the API path.** The group is the endpoint
   group. `client node` has the behaviors, each by its own name, and nested only
   under a parent behavior. There are no category words. The areas are help
   headings in `osapi client node --help`, the same areas as the UI, the docs
   and the SDK.

4. **A command is `<resource> <verb>`**, from the [verbs](#verbs) and
   `command.Actions`.

5. **One fact has one command.**

6. **A group's word is the name of its area**: the word that the config and the
   docs use for it. Thus `telemetry trace get` matches `telemetry.tracing`, and
   metrics or logs can join traces there later. A group has no wrapper word that
   is not such a name. `facts`, `controller` and `nats` were not areas, so their
   commands moved under `agent` and `health` (osapi-io/osapi#1257).

7. **Each DSL has the same commands**, under `dsl <name>`. Each other thing that
   describes itself has the four that they share, each with `--json`: `list`,
   `get --name`, `spec get` and `validate`. These are `sdk`, from `types.All()`
   and `client.Services()`, `agent collector` and `extension`. `agent collector`
   is the own command of gohai, `gohai collector`, mounted with its path. It
   reads the persistent `-j, --json` of osapi, and prints a list as
   `{"items": [...]}`. Thus the two binaries print the same collectors.
   `extension` lists the gohai extensions with the parts of osapi, in the items
   of `gohai extension list`. It also has `create` and `generate`
   ([The commands](extensions.md#the-commands)).

8. **Each process is `<component> start`.** `install` installs each component as
   a service ([Install osapi on a host](install.md)).

9. **The keys and the certificates on a host are under `pki`, not under each
   component.** One host often runs each component, from `osapi install`. Thus
   one command shows each certificate and its expiry, and one command rotates
   it. Before, the keys were in four groups, `controller key`, `agent key`,
   `nats key` and `controller secret key`. A certificate command for each
   component made seven.

   A token, a join token and a role are grants of the controller, not files of
   the host, so they stay under `controller`. `nats auth` stays under `nats`,
   because it prepares a NATS server that possibly does not run on this host.
   `pki cert` holds the certificates (osapi-io/osapi#1461), `pki key` the keys,
   and `pki list` each key and certificate (osapi-io/osapi#1477). Only a vault
   key rotates: `pki key rotate` refuses each other key, with what to do
   instead.

### The root

| Word         | Purpose                                                                                |
| ------------ | -------------------------------------------------------------------------------------- |
| `install`    | Install osapi on this host as services                                                 |
| `uninstall`  | Stop and remove osapi on this host                                                     |
| `version`    | Show the version of this binary                                                        |
| `xbuild`     | Build an osapi binary with extensions compiled in                                      |
| `controller` | Run the controller on this host, and work on its key, its tokens and its roles         |
| `agent`      | Run the agent on this host, and work on its key                                        |
| `nats`       | Run the embedded NATS server on this host, or prepare a NATS server                    |
| `pki`        | List and rotate the keys and the TLS certificates of osapi on this host                |
| `config`     | List, get and validate the config that each component reads                            |
| `skill`      | Show the agent skills in this binary, and install them into a repository               |
| `sdk`        | List, describe and check the Go SDK in this binary: its types and its services         |
| `cluster`    | Install osapi on the hosts of a cluster file over SSH, show their state, and remove it |
| `snapshot`   | Save the stores of osapi in NATS to a file, and restore them                           |
| `dsl`        | Describe, check and document the definitions of osapi, for authors                     |
| `extension`  | Generate the code of an extension module of osapi, for authors                         |
| `client`     | Call the API of the controller                                                         |

[The commands](extensions.md#the-commands) has the design of `extension`. It has
`generate` now, and osapi-io/osapi#2343 adds the other verbs.

### The tree

```
osapi
  install               each component on this host, as services
  uninstall
  version
  xbuild                an osapi binary with extensions compiled in
  controller  start | key fingerprint | token generate|validate | role list|get | secret key create|rotate
  agent       start | key fingerprint | collector list|get|spec get|validate
  nats        start | setup | key create
  pki         cert list|get|rotate
  config      list | get | spec get | validate
  skill       list | get | install
  sdk         list | get | spec get | validate
  cluster     apply | validate | status | reset
  snapshot    save | restore
  dsl         behavior … | chain … | endpoint … | command … | docs generate
  extension   generate
  client
    admission   list | get | admit | reject | revoke | delete
    agent       list | get | drain | undrain | facts list
    audit       list | get | export
    cluster     get | update | delete | rollout get|approve|deny|resume | migration list|get
    event       list
    file        list | get | upload | update | delete | stale list
    health      liveness | ready | status [--component] | timeline list
    job         list | get | retry | delete
    reconciler  list | get | pause | resume | run | timeline list
    secret      list | get | update | delete | reveal | vault list
    telemetry   trace get
    node        <behavior> …   (each behavior by its name; help grouped by area)
```

The tree is the plan. Three pull requests build it, in sequence, because each
edits the same registration lists. The first builds the rules, the root and the
local commands ([moved on 24 November 2026](#moved-on-24-november-2026)). The
second moved the client groups (osapi-io/osapi#1257):

- `facts keys list` to `agent facts list` (`GET /api/agent/facts`)
- `telemetry trace get` to `trace get` (`GET /api/trace/{id}`). Later,
  osapi-io/osapi#1386 moved it back to `telemetry trace get`
  (`GET /api/telemetry/trace/{id}`) when rule 6 became the general rule.
- `controller status`, `nats status` and `agent status` to
  `health status --component controller|nats|agent`

The `facts`, `controller` and `nats` endpoint groups went. The third moved the
node paths (osapi-io/osapi#1258; see
[node paths](#node-paths-moved-on-24-november-2026)):

- the behaviors without category words
- the area help headings
- `file get`
- `package updates`
- `user password update`

The `secret`, `vault` and `nats key` commands come with secret management
(osapi-io/osapi#1065), not with these moves.

### Where the rules are

The rules are in three locations, and each one agrees with this page:

- This page has the rules, the root and the tree.

- `command.RootGroups`, in `internal/cli/command/validate.go`, has each word of
  the root with its purpose. `command.DescribeRoot` gives each command of the
  root its purpose as its help. Thus `osapi --help` and the CLI page of the docs
  site list each word with its purpose from that one list. Nobody writes the
  list by hand. `TestCommandShape` fails on a word of the root that is not in
  the list, and on a help that is not its purpose.

- The command DSL checks a local group against the rules. `RuleRoot` refuses:

  - a group whose first word is not a group of `command.RootGroups`
  - a local group under `client`
  - a command of the root that is not `install`, `uninstall`, `version` or
    `xbuild`

  `osapi dsl command validate` reports it, and `osapi dsl command spec get`
  states the rules under "Root(word) and RootGroups". The `build-a-command` dev
  skill sends an author to them.

## Command and flag names

The same rules name each command and flag. Thus a reader who knows one domain
can guess the next. The rules came from an audit of all 136 commands on 13
November 2026. The audit found that the core was already consistent, with a
small number of exceptions. The counts were `get` 23 times, `list` 18, `update`
14, `delete` 13 and `create` 11.

### Verbs

There is one verb for each meaning:

| Verb                         | Means                                                                            |
| ---------------------------- | -------------------------------------------------------------------------------- |
| `list`                       | many of a resource                                                               |
| `get`                        | one, by its identifier                                                           |
| `create`, `update`, `delete` | change a resource                                                                |
| `status`                     | the health of a running component, or the state of the hosts of the Cluster spec |

An action that is not one of those keeps the verb that tells what it does:

- `start` and `stop`
- `enable` and `disable`
- `drain` and `undrain`
- `exec`
- `shell`
- `ping`
- `reboot`
- `shutdown`
- `signal`
- `pull`
- `install` and `uninstall`
- `retry`
- `export`
- `upload`
- `accept` and `reject`
- `validate`
- `rotate` for a key
- `reveal` for the value of a secret, which `get` does not give
- `apply` and `reset` for the hosts of a cluster file: `apply` installs osapi on
  each host, and `reset` removes it
- `save` and `restore` for a snapshot of the stores of osapi in NATS

A paired action keeps its pair. An action of a behavior has the permission
`<name>:execute`. Thus a change that must keep the `write` permission is
`create`, `update` or `delete`, also when a different verb tells it better. The
deploy of a file is `node file update`, and its undeploy is `node file delete`.
A deploy writes each path as root, and `file:write` stays with `automation`.

A command is `<resource> <verb>`. A noun that is used as a command becomes a
filter on `list`, or a resource with its own verbs under it. Examples are
`file stale list`, `package updates list`, `log source list`,
`user password update` and `agent facts list`.

Do not use synonyms. Use `delete`, never `remove` or `rm`. Use `create`, never
`add` or `new`. Use `get`, never `describe` or `show`.

A command directly under `osapi` that acts on the whole binary or host is not a
resource and a verb. Each command line tool has these, as `kubectl version` is.
Only `install`, `uninstall`, `version` and `xbuild` are such commands. They are
the leaves of `command.RootGroups`
([where a command goes](#where-a-command-goes)). `xbuild` builds a new binary
from this one ([osapi xbuild](xbuild.md)).

The verbs cost one natural name. `user ssh-key add` became `create`, which is
less natural than "add a key". The change was made anyway, because one verb set
lets the generator enforce it.

### Identifier flags

| Flag     | For                                                      |
| -------- | -------------------------------------------------------- |
| `--name` | a thing with a name: a user, a service, a behavior       |
| `--id`   | an opaque identifier: a job, an audit entry, a container |
| `--key`  | a keyed value, such as a sysctl parameter                |

A flag does not repeat the noun of its command: `job get --id`, not `--job-id`.

### Other flags

- One concept has one flag in each command: `--interface`, not
  `--interface-name`. `-T, --target` is where a node command runs, never
  `--target-hostname`.
- Each list that can grow takes `--limit` and `--offset`. A list that pages by a
  cursor, such as `audit export`, takes `--limit` and `--after`.
- Flags are kebab-case. A boolean has the name of what it turns on.

### Renamed on 12 November 2026

The audit made these renames without aliases, because nothing depended on the
old names yet:

| Was                                         | Now                                         |
| ------------------------------------------- | ------------------------------------------- |
| `behavior describe`                         | `behavior get`                              |
| `client node container docker remove`       | `client node container docker delete`       |
| `client node container docker image-remove` | `client node container docker image delete` |
| `client node user ssh-key add`              | `client node user ssh-key create`           |
| `client node user password`                 | `client node user set-password`             |
| `client file stale`                         | `client file stale list`                    |
| `client node package updates`               | `client node package list --updates`        |
| `client node log unit --name`               | `client node log query --unit`              |
| `client node log source`                    | `client node log list-sources`              |
| `--job-id`, `--audit-id`                    | `--id`                                      |
| `--interface-name`                          | `--interface`                               |
| `client job retry --target-hostname`        | `client job retry -T, --target`             |

### Renamed on 17 November 2026

The endpoint groups moved to `<resource> <verb>`, and these commands moved with
them. `TestCommandShape`, in `cmd/help_style_test.go`, fails on a command under
`osapi client` whose last word is not a CRUD verb or a listed action:

| Was                                    | Now                                       |
| -------------------------------------- | ----------------------------------------- |
| `client agent pending`                 | `client agent pending list`               |
| `client agent remove`                  | `client agent delete`                     |
| `client node log query`                | `client node log list`                    |
| `client node log list-sources`         | `client node log source list`             |
| `client node container docker inspect` | `client node container docker get`        |
| `client node container docker pull`    | `client node container docker image pull` |
| `client node user set-password`        | `client node user password update`        |

### Moved to admission on 18 November 2026

Admission of a machine became its own group, keyed by the machine ID
([admission](admission.md)):

| Was                              | Now                                     |
| -------------------------------- | --------------------------------------- |
| `client agent pending list`      | `client admission list --state pending` |
| `client agent accept --hostname` | `client admission admit --machine-id`   |
| `client agent reject --hostname` | `client admission reject --machine-id`  |
| `client agent delete --hostname` | `client admission revoke --machine-id`  |
| `client agent key fingerprint`   | `agent admission`, on the machine       |

### Renamed on 19 November 2026

`token` moved to the [command DSL](commands.md), and its verb rule applies to
local groups too:

| Was           | Now                |
| ------------- | ------------------ |
| `token roles` | `token roles list` |

### Moved on 24 November 2026

The [placement rules](#where-a-command-goes) moved these local commands, with no
aliases:

| Was                                                                         | Now                                                      |
| --------------------------------------------------------------------------- | -------------------------------------------------------- |
| `init`                                                                      | `skill install`                                          |
| `token generate`, `token validate`                                          | `controller token generate`, `controller token validate` |
| `token roles list`, `token roles get`                                       | `controller role list`, `controller role get`            |
| `behavior ...`, `behavior chain ...`                                        | `dsl behavior ...`, `dsl chain ...`                      |
| `controller endpoint ...`                                                   | `dsl endpoint ...`                                       |
| `cli command ...`                                                           | `dsl command ...`                                        |
| `cli docs generate`, `cli docs dsl generate`, `cli docs reference generate` | `dsl docs generate`, one command                         |
| `nats server start`                                                         | `nats start`                                             |
| `agent admission get`                                                       | `agent key fingerprint`                                  |

### Moved on 26 November 2026

The keys moved under `pki`, with no aliases (osapi-io/osapi#1477):

| Was                                           | Now                                  |
| --------------------------------------------- | ------------------------------------ |
| `agent key fingerprint`                       | `pki key get --name agent`           |
| `controller key fingerprint`                  | `pki key get --name controller`      |
| `nats key create`                             | none: NATS makes the key             |
| `controller secret key create --vault <name>` | `pki key create --name vault:<name>` |
| `controller secret key rotate --vault <name>` | `pki key rotate --name vault:<name>` |

The two fingerprint commands made each key that was not there. `pki key get`
makes none: `pki key create` makes a key.

### Node paths, moved on 24 November 2026

The node paths moved, with no aliases (osapi-io/osapi#1258). Each behavior is
directly under `node`, by its own name, and nested only under a parent behavior.
Each path moved with its command, such as `/api/node/{hostname}/dns`:

| Was                                                    | Now                                            |
| ------------------------------------------------------ | ---------------------------------------------- |
| `client node network dns`                              | `client node dns`                              |
| `client node network interface`, with `route` under it | `client node interface`, with `route` under it |
| `client node network connectivity`                     | `client node connectivity`                     |
| `client node container docker`                         | `client node docker`                           |
| `client node container image`                          | `client node image`                            |
| `client node log entry list`                           | `client node log list`                         |
| `client node file status`                              | `client node file get`                         |
| `client node updatepackages list`, `update`            | `client node package updates list`, `update`   |
| `client node user passwd`                              | `client node user password update`             |

The names that come from the paths moved too: the operation IDs, the names of
the schemas, the SDK services and the API tags. `NetworkDnsEntry` is `DnsEntry`,
and the SDK service `NetworkDNS` is `DNS`. The permissions `entry:read` and
`source:read` became `log:read`, `updatepackages:read` and
`updatepackages:write` became `package:read` and `package:write`, and
`user:execute` went ([permissions](permissions.md)).

`osapi client node --help` lists the behaviors under the label of their area, in
the order of `area.All`, with cobra command groups. `GroupByArea` in
`internal/cli/command` sets them from the area of each endpoint group, so no
person types a heading.

### Required flags

`MarkFlagRequired` marks a required flag. `--help` and the CLI page show
"(required)" from it, so a flag's help does not say it. The same test fails on a
flag whose help says it.

### Behaviors follow them by construction

osapi generates the commands of a behavior from its method names.
`osapi dsl behavior validate` refuses a method with a synonym as its name
(`remove`, `add`, `describe`, `show`, `rm`, `ls`, `new`, `destroy`). It names
the verb to use. A read is `list`, `get` or `status`.

## `--json` and `--target`

`--json`, `-j` is global. The root command declares it one time.

Each command that runs on hosts declares `--target`, `-T`, a read too. The
command generator writes it from the `hostname` field of the method, so its help
and its values are the same in each command. It accepts a hostname, the reserved
values `_any` and `_all`, or a label selector such as `group:web.dev`. It has no
default, and each such command requires it. Thus the CLI refuses a reboot with
no `--target`, and the reboot does not go to each host. `--target _all` is the
fan-out, and the caller sets it (osapi-io/osapi#1786).
`TestEveryHostCommandNeedsATarget` in `cmd/` fails on a command whose `--target`
is not there, has a default, or is not required. `client node` has no `--target`
of its own. A command of the controller, such as `agent`, `job` or `audit`,
selects no host. `audit list` has a `--target` of its own, with no `-T`: it
shows only the entries whose target is exactly its value.

## JSON returns before anything is formatted

When `--json` is set, the command prints the raw JSON of the response and
returns. It does not render a table and then serialize it.

```go
if jsonOutput {
    cli.PrintJSON(resp.RawJSON())
    return
}
```

Thus a script sees what the API sent, not a reconstruction of it. A field that
is added to a response gets to `--json` consumers, and no command changes. A
long command prints one JSON object for each event first, and its result on the
last line ([The live view of a long command](#the-live-view-of-a-long-command)).

## Rendering is shared helpers, not per-command formatting

The helpers are in `internal/cli`. A command prints through them, not with
`fmt`:

| Helper              | For                                                                                         |
| ------------------- | ------------------------------------------------------------------------------------------- |
| `PrintHeading`      | the heading every block sits under, in the next logo color                                  |
| `PrintKV`           | labelled values; the block is buffered and printed aligned by `FlushKV`                     |
| `PrintJobID`        | the job a result came from, printed gray at the end of the summary line                     |
| `PrintCompactTable` | rows, including the broadcast result table, with an empty section's `Empty` hint as "None." |
| `PrintErrors`       | skipped and failed hosts, under Details, with the outcome word                              |
| `PrintRawOutput`    | output that is already text, such as a log tail                                             |

Each printer calls `FlushKV` before it prints. `cli.Execute` calls it when a
command returns. Thus a key-value block always prints. `PrintNote` stays for the
few commands that print a line where no table fits. An empty list is a table
section with `Empty` set, not a note.

`BuildBroadcastTable` changes `[]ResultRow` into headers and rows. Thus an
answer from one host and an answer from forty hosts render through the same
path. A domain that formats its own table looks different from the others.

## Output comes from the output type

A command does not write its own output. The command layer prints the output of
a method from its Go type, by the [output style](#output-style) below. Thus two
commands with the same shape of answer look the same, and a new command looks
right with no code. osapi-io/osapi#903 built it.

| The output                                      | Prints as                                                                     |
| ----------------------------------------------- | ----------------------------------------------------------------------------- |
| a list: `Items []T` with `TotalItems`, or `[]T` | a heading with the count, then a table with one column for each field of `T`  |
| a list with fewer items than `TotalItems`       | the count as `(3 of 120)`                                                     |
| an empty list                                   | the heading with `(0)`, then `None.` and the hint of the list, if it has one  |
| one object                                      | a heading, then an aligned key-value block                                    |
| an object in an object                          | a section under the key-value block                                           |
| a list in an object                             | a table under the key-value block, with its count                             |
| an object with one field                        | the value of that field: the envelope is not shown                            |
| no body (204)                                   | one line: the key of the input and what occurred, such as `[ok] m-1 admitted` |

These rules have no options:

- The columns and the keys have the order of the fields. To change the order,
  change the order of the fields.
- A field with `omitempty` and no value is not shown. The zero that JSON leaves
  out of a value type, such as `false` for a `bool`, is not shown either. The
  `false` or `0` of a pointer or of an `any` is a value, and shows.
- A `bool` is `yes` or `no`. A `[]string` is its values, joined with `, `. A
  `float32` or `float64` has two decimals, such as `0.00`, so a column lines up.
- A label is the json name in sentence case: `last_seen` is `Last seen`. A
  column header is the json name in capitals: `LAST SEEN`.
- A table leaves out a column that has no value in any row, except a column with
  a `none` tag. `agent list` always has CONDITIONS, with `-` when no condition
  is true.
- A field tagged `render:"body"` is the whole output, as it is, such as the text
  of a skill that `skill get` prints. The other fields are only in `--json`.
- A list tagged `table:"blocks"` prints each item as a block, not a row. The
  first field is on a line, then each other field is a wrapped paragraph with
  its label. A field tagged `label:"-"` is a paragraph with no label. It is for
  a list of long text, such as the terms of a DSL, which the cells of a table
  cut.
- A list tagged `table:"sections"` prints each item as a section. The value of
  its first field is the heading, and the rest of the item prints under it as an
  object does. A section that is only one list prints that list under the
  heading. `spec get` is a section for each kind of the DSL, with a block for
  each term. Both tags are opt-in: a list of rows that hold lists, such as
  `agent list`, stays a table.
- A row whose type has a list of its own type has a tree: the items print as
  rows under it, with `├─` and `└─`. Each component of `health status` has its
  sub-components under it.
- In a table cell, an object is its values, with a space between them, such as
  `Ubuntu 24.04`. A list of objects is the first field of each, with commas,
  such as `HighLoad, DiskPressure`.
- The heading is the name of the group in sentence case, plural for a list. The
  name of an extension, such as `acme.greet`, is the heading as the extension
  gives it, with no capital and no plural: `acme.greet (1)`. One function,
  `reference.DisplayName`, gives this name, and the catalog gives a behavior the
  same name as its title. Thus the CLI and the UI show one name.
- In a table cell, an object leaves out its `table:"-"` fields. The `operation`
  of a job is its `words`, such as `sysctl · update`.
- A list's fields other than its items and its count print after the table.
  Examples are the count of each status of `job list`, and the writes, the reads
  and the count of each result of `audit list`.
- A field of `any`, or of a map of `any`, prints as a section of its keys, each
  with its value. A value with more in it is a count, and `--json` has all of
  it. The `result` of a job prints so.

A field changes its own output with tags:

| Tag                 | Effect                                                            |
| ------------------- | ----------------------------------------------------------------- |
| `render:"-"`        | the field is not shown                                            |
| `render:"bytes"`    | a size, such as `3.4 GB`                                          |
| `render:"age"`      | the time since a `time.Time` or a number of seconds, such as `3s` |
| `render:"time"`     | a time in the one time format of the CLI                          |
| `render:"duration"` | a duration; `render:"duration=ms"` for a number of milliseconds   |
| `render:"status"`   | a status word, in its color                                       |
| `render:"short=N"`  | in a table, the first N columns, with `...`; a block shows all    |
| `label:"..."`       | a different label and header                                      |
| `none:"..."`        | the text for a field with no value, such as `never` for a time    |
| `empty:"..."`       | on a list: the hint after `None.`                                 |
| `prefix:"..."`      | text in front of each value, such as `@fact.`                     |
| `table:"-"`         | not in a table; the key-value block of a get shows it             |
| `title:"..."`       | on the field `_ struct{}`: a different heading                    |

`short=N` counts the columns of a terminal, not bytes. Thus a cut never splits a
character, and a wide character, such as 日, counts as two columns. A
`duration=ms` keeps its fraction, such as `1.5ms`. An `age` of a number of
seconds prints whole seconds. 0.5 prints `0s`, not an empty value. A value too
large for a duration prints the largest age, `106751d 23h` (osapi#1797).

A 204 says the past tense of the method, such as `admitted` for `admit`. A
method whose result is a state, not a past tense, names it: `.Says("draining")`.
With `--json`, a 204 prints the key and the result, such as
`{"machine_id":"m-1","result":"admitted"}`. A behavior prints its table of
results for each host, which the behavior runtime gives.

**No command writes its own output.** A command that prints a different shape
from its data changes its data. `token roles list` was a matrix of each
permission against each role. It is now a table of the roles, and
`controller role get` shows what one role grants. `audit export` wrote a file.
It now prints the entries, and `--json > audit.json` keeps them.

**The CLI and the UI show the same data.** A value that a person reads comes
from the API. Examples are a word, a count, a merge of records and a verdict.
The CLI prints it, and the UI shows it. Neither makes it again, and the UI only
shows the value and arranges it. A change of the UI that needs a derived value
adds it to the API and the CLI first. A field that the UI shows has no
`table:"-"` tag when its cell can hold it. `agent get` prints the missing
programs and the facts, and the table of `job deadletter list` prints the
operation of each dead letter. Where the UI still derives a value in the
browser, the page of its subject says so, and the API has the value already.

The DSL had a renderer, `command.Render(...).Because("...")`, for a shape that
no output type gave. Each response that needed one changed instead, the last
when the controller began to answer the span tree of a trace
(osapi-io/osapi#904). The renderer had no user, and it is removed
(osapi-io/osapi#913). A tree is a list of the row's own type.

`osapi dsl command spec get` teaches the tags. With `--json`, a command prints
its output, and nothing renders it.

## Errors go through one handler

`cli.HandleError` unwraps an `APIError` and prints the status code and message
as `✗ api error (403): …`. It does not exit. It records the exit code, and the
command returns. A command that fails returns its error. `cli.Execute` in
`internal/cli/root.go` prints that error and returns the exit code.
`cmd.Execute` gives the code to `main`, which calls `os.Exit` with it. Nothing
else calls `os.Exit`. Thus each deferred step of a command runs before the
process stops (osapi-io/osapi#1770).

An error that stops a command before it starts, for example a config that does
not load, is a `cli.FatalError`. `Fatal` in `internal/cli/log.go` makes it, with
the details. `cli.Execute` prints it with the details in gray below it, and the
process exits 1. The config loads in the `PersistentPreRunE` of the root
command, so a config that does not load fails each command. Before
osapi-io/osapi#1770, `cli.LogFatal` printed this error and exited at once, and
the deferred steps did not run.

A command does not decide what an error means, and does not print its own
message. The user sees the status code that the API declared.

Cobra makes its own errors: an unknown command or flag, a missing required flag,
or incorrect arguments. `cli.PrintError` prints them from `cli.Execute`. It
prints the error, then the usage of the command in the theme, as cobra prints
it. Thus the reader sees what was incorrect and how to call the command, in one
location. The "Did you mean" suggestion of cobra stays. A runtime error prints
no usage, because the call was correct and something else failed.

This replaces the first version, which printed only a gray
`Run 'osapi <cmd> --help' for usage.` hint and never the usage, until 13
November 2026. It was a bad decision to make the reader run a second command to
learn the flags that they had just used incorrectly.

With `--json`, an error is one JSON document on stderr, from
`internal/cli/errors.go`. Nothing else prints:

```json
{"error": "insufficient permissions", "reason": "forbidden", "status": 403}
```

| `reason`                                   | When                                                                                                          |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------- |
| `usage_error`                              | an unknown command, flag or help topic, or a missing required flag                                            |
| `fatal`                                    | the command could not start, such as a config that will not load, with `details`                              |
| a reason of the API, such as `not_managed` | the API's answer: the reason that the API gave, or the reason of its status when it gave none, or `api_error` |
| `error`                                    | anything the CLI cannot name more precisely                                                                   |

A program matches on `reason`. The message can change between releases. The
field was `code` until osapi-io/osapi#1020. The name read as the HTTP code,
which is `status`. Before that change, the CLI made the reason from the status
only, so each 409 was `conflict`. Now it passes the API's reason through, such
as `not_managed`. The exit code is 2 for a usage error, and 1 for each other
failure. Thus a script can tell "I called it incorrectly" from "it ran and
failed" without stderr.

## Help as JSON, for agents

`--json` on any help prints the command as JSON, not as text. It comes from
`cli.HelpJSON` in `internal/cli/helpjson.go`:

```sh
osapi help client node sysctl get --json
osapi client node sysctl get --help --json
```

A topic that names no command is a usage error, as an unknown command is.
`osapi help token generate --json` exits 2 with the error document. Cobra's own
help command prints the usage of the root as text and exits 0, so osapi has its
own help command, `helpCommand` in `internal/cli/help.go`.

The document has the path, usage, description and example of the command. It has
each flag with its type, its default, if it is required and if it is inherited.
It also has the subcommands. It lists subcommands by name and description only.
Thus an agent asks for the next one that it needs, and does not read 120
commands at one time.

The document of the root also has the contract that all commands share. Errors
under `--json` are `{"error", "reason"}` on stderr. The exit codes are 0 for
success, 1 for an error and 2 for a usage error.

It reads `--json` from the persistent flag of the root, not from the variable
that the flag binds. Cobra prints help before it runs the initializers that set
that variable.

## Commands that teach, for agents

An agent learns what to write from the binary, not from a skill or a page that
can be out of date. Each command group for something that an agent writes has
the same commands:

| Command                   | Tells                                                                     |
| ------------------------- | ------------------------------------------------------------------------- |
| `<group> spec`            | each part of the DSL or format, what it makes osapi do and when to use it |
| `<group> validate`        | the problems, each with its rule and its fix                              |
| `<group> validate --help` | each rule, what it requires and its fix, before the agent breaks one      |
| `<group> list`, `get`     | what exists already                                                       |

Each one takes `--json`. The terms and the rules are tables in Go, of the types
in `internal/guide`: `guide.Spec` and `guide.Checks`. The command, the help and
each problem read the same table. A test fails on a part of the DSL or a rule
without an entry. Thus what the command tells cannot be different from what the
code does.

Five groups have them today. The behavior group has
`osapi dsl behavior spec get` and `osapi dsl behavior validate`. The chain group
has `osapi dsl chain spec get` and `osapi dsl chain validate`. The endpoint
group has `osapi dsl endpoint spec get` and `osapi dsl endpoint validate`. The
command group has `osapi dsl command spec get` and `osapi dsl command validate`.
The config group has `osapi config list` and `config get` in place of `spec`,
and `osapi config validate`. [The parts of a DSL](dsls.md) has what each DSL
shares. A workflow DSL in osapi-orchestrator gets the same commands, from
`guide` in a public package, in osapi-io/osapi#764.

A skill keeps only judgment: what to ask the person, and which way to select. It
sends the agent to these commands for each fact.

## Output style

The output of each command obeys these rules. Thus a reader who knows the output
of one command can read each other command. The rules came from an audit of the
CLI on 13 November 2026. The audit ran 63 read-only commands against a Linux
agent, and read the code of the 71 commands that change a host. Root help is the
reference, and the rest copies it.

There is one theme, in `internal/cli/theme.go` and nowhere else. Nothing in
`cmd/` imports lipgloss or names a color. A new command obeys these rules
because it prints through the helpers above.

```sh
grep -rlE 'lipgloss\.(Color|NewStyle)' --include='*.go' cmd internal | grep -v _test | grep -v internal/cli/theme.go
```

### Layout

- Each block is under a heading. A heading is at the left margin with a colon.
  Its block is indented two spaces below it.
- Exactly one blank line separates blocks. Nothing prints above the first
  heading.
- The one exception is a one-line verdict, `✓ 1 behavior valid` or the `✗ ...`
  of an error. It is alone at the left margin.
- A table of results for each host with no title of its own gets the heading
  `Results:`.

The audit found that 58 of 63 outputs printed something before their first
heading. Most often, a `Job ID:` line was above `Results:`. That, more than any
color, made commands look like they were at different levels.

### Color

The web UI uses the same palette.
[Color in the UI](ui.md#color-one-palette-with-the-cli) tells how it maps these
tiers to its tokens. A change to a color changes both.

There are four tiers. Nothing outside them gets a color:

| Tier   | Color                                          | Only for                                                                      |
| ------ | ---------------------------------------------- | ----------------------------------------------------------------------------- |
| Vivid  | a logo color, a different one for each heading | headings                                                                      |
| Tint   | a dark tint of that block's heading color      | the block's table headers and key-value labels                                |
| Status | green `#67ea94`, amber `222`, red `#ef4444`    | state: status words, set conditions, outcome counts above zero                |
| Gray   | the logo's `#8a8a8a`                           | IDs, times, units, URLs, `{params}`, zeroes, tree branches, the job ID, hints |

Data is in the default color of the terminal. Bold marks what a reader looks
for: names, hostnames, `TYPE`, HTTP verbs and writes. Headers and labels have a
tint, but are not bold. Thus a label never uses bold.

The heading colors are cyan, magenta, and a lighter form of the blue of the
logo, `#6b5cff`. The original `#2300fd` is almost invisible on a dark terminal.
osapi mixes their order one time for each run, and each heading takes the next.
Thus no two headings in one output have the same color until all three are used.
Red is never a heading, because it means an error. The yellow and the green of
the logo are not headings either, because they look like the amber and the green
of a status. Thus a heading never has the color of the text under it, and a
green `Agents:` heading is not above green `Ready` words. The UI has the same
three ([The embedded UI](ui.md#color-one-palette-with-the-cli)). The docs
palette comes from `headingColors` too, so the docs site has the same three
([The look](docs-site.md#the-look)).

Status colors mean state and nothing else. An HTTP `POST` is not green, and a
write is not amber, because green already means "ok" and amber means "skipped".
Weight tells kinds of things apart, not color. `statusStyles` maps status words
to their colors. `cli.Count` colors a count by what it counts. `renderCell` has
the rules for each column. All three are in `internal/cli/theme.go`.

### Key-value blocks

Each line has one pair: the label, a colon, then the value. The values align in
the block. Labels are full words in sentence case: `Service manager`,
`Primary interface`, `Updated`. Not `Service Mgr` or `Updated At`.

The help has one style too. The one line of a command, and the help of each
flag, start with a capital letter and have no period at the end. The lines of
cobra have none. The long help is sentences. A test of each command holds this,
for the commands that a person writes and the ones that a definition makes.

### Tables

- Headers are capitals with spaces, never underscores: `UTC OFFSET`.
- A header names its column one time in a table. `service list` had two `STATUS`
  columns: the result of the host, and the state of the service. The second is
  now `STATE`.
- A cell never has cut JSON. It has a summary, `12 packages`, and `--json` gives
  the full value.
- If a listing is too wide for one table, it splits into one headed table for
  each top-level group. The key-value block above says the rule that each row
  shares, one time. `config list` has a table for each config section, and its
  block tells how a key becomes an environment variable.

### Counts

The count of a list is in its heading: `Files (6):`, or
`Audit entries (3 of 88):` when it has pages. A breakdown goes on a summary line
below the table, in the form that a result already uses:
`30 jobs: 28 completed, 2 skipped`. There is no separate `Total:` line and no
summary block.

### Results across hosts

One renderer prints each result for each host. The same command looks the same
on one host and on forty.

- The table always has a `HOSTNAME` column, also for one host. Thus more hosts
  only add rows.
- A host that returned data is a row. A host that was skipped or failed is not a
  row. It is listed one time under `Details:`: its name, what occurred
  (`skipped` in amber or `failed` in red), then why.
- When all hosts were skipped or failed, there is no empty table. The summary
  comes after `Results:`, and then `Details:`.
- A list from many hosts is in groups by host. The hostname is bold on the first
  row of a host and gray on the others. Thus the rows of each host read as a
  block.
- Hosts sort by name. Thus a fleet prints in the same order on each run.
- The summary counts each host and ends with the job ID in gray:
  `3 hosts: 2 changed, 1 skipped   job 0d485436-...`. A command with no summary
  line shows the job ID as the first pair of its block.

The generated docs page for each behavior method renders its example two times
through the real renderer:

- one time for one host
- one time for three hosts with one skipped

Thus each page shows the shape for many hosts, and nobody learns it in
production.

### Showing a behavior

`osapi dsl behavior get --name <behavior>` is the one location where a reader
sees the full contract of a behavior. It prints from its output type, as each
command does:

```text
Behavior:
  Name:         sysctl
  Placement:    node
  Internal:     no
  API:          yes
  CLI:          yes
  Platforms:    debian
  Root:         none
  Privileged:   write, remove, apply, reload
  Uses:         managedfile
  Used by:      none

Methods (5):
  NAME    VERB   HTTP  ROUTE                                   PERMISSION    DESCRIPTION
  list    read   GET   /api/node/{hostname}/sysctl             sysctl:read   List the kernel's parameters ...

Types (5):
  NAME    INPUT                         OUTPUT
  list    ListInput { prefix }          []Entry { key, value, managed }
  create  CreateInput { key*, value* }  MutationResult { key, changed }

Settings (1):
  KEY                   AGENT FLAG    TYPE    DEFAULT
  behaviors.sysctl.dir  --sysctl-dir  string  /etc/sysctl.d

Telemetry:
  Span:             behavior.sysctl.<method>
  Child spans:      behavior.managedfile.<method>, exec sysctl, file.write, ...
  Recorded inputs:  key (get, create, update, delete)
```

- **Types.** Each method shows its input and output by their Go type names, with
  the fields in braces. A required input field has a `*`. A list output is `[]`
  and its element.
- **Chains.** `Uses` is the behaviors that this one requires, through
  `Requires`. `Used by` is the behaviors that require this one. A behavior that
  uses none says `none`.
- **Telemetry.** What each call of the behavior records: the span, the spans
  under it, the three metrics and the attributes that each method gets. Then the
  input fields that each method records, and the methods that record each. A
  method records the field that `.Key` names, and each field with the tag
  `telemetry:"attr"`. The names come from `internal/behavior`. Thus the block
  cannot be different from what osapi records.

`osapi dsl behavior method get --name <behavior> --method <method>` shows one
method in full:

- its route, permission and command
- each input field with its type, constraints and description
- the fields of its output
- its examples as input and output pairs

It is a command of its own because it prints a different thing from `get`.

`--json` of `get` has the same content, with `uses` and `used_by` as lists of
names, and the command, route and permission of each method. `--json` of
`method get` adds the input and the output of the method as JSON Schema, with
the Go type name of each. It also adds its examples and refusals.

### Empty lists

An empty list keeps its heading with `(0)`, and tells what to do next:
`None. Upload one with osapi client file upload.` A header row with no rows
under it is incorrect. A heading with nothing under it is also incorrect.

### Values

- Times are local, `2026-11-12 18:15:13`. With `--json`, they are RFC 3339.
  `cli.FormatTime` prints a time that comes as text, and `cli.LocalTime` a
  `time.Time`. A command does not call `Format` on a time of its own. The audit
  list did, and printed the zone that the controller stored, not the local zone
  (osapi-io/osapi#864).
- Durations are rounded to a useful precision: `6ms`, `1.2s`, `3m4s`.
- Sizes have one decimal and their unit: `3.4 GB used of 7.7 GB`.
- A percentage is a whole number with `%`, such as `67%` of packet loss or `45%`
  of a disk. A CPU percentage has one decimal, `12.3%`, because it is often
  below 1%.
- The noun of a count agrees with it: `1 key`, `2 keys`.
- A control character of an answer prints as its escape, such as `\x1b`, so the
  terminal does not act on it. `internal/cli/termtext` does this for the values
  of tables and blocks, and for the hostname and the error of a host. It also
  does it for the job ID, the trace ID and the error line. A newline and a tab
  stay. A field that is the whole output, such as a document or the value of a
  secret, prints as it is, for a pipe. `--json` does not change.

### JSON

Human output never has raw JSON. A nested object shows as key-value pairs, with
a note that `--json` prints all of it. `osapi version` prints a key-value block,
as each other command does. It prints JSON only with `--json`.

### The logo, and plain output

The logo shows above the root help only. Each grid row is one terminal line, and
each cell is two columns of `█`. A terminal cell is approximately two times as
tall as it is wide. Thus two columns make the square cells that the SVG has.

With `NO_COLOR` set, or when the output is not a terminal, all output prints
with the same layout and no color. The logo does not show. Renderers bind to the
writer that they print to. Thus osapi examines stderr and stdout separately.

### Kept from earlier versions

The first version of the theme gave a color only to headings, and printed table
headers and labels in bold white. Status got colors when the output was changed
to look like help. The tiers above replaced the bold white headers on 12
November 2026, after the audit.

## The live view of a long command

A command that a person waits for during minutes shows each step while it runs,
not only one summary at its end
([ADR 0064](../../adr/0064-a-long-command-shows-a-live-view.md)). `cli.Live`, in
`internal/cli/live.go`, is the one view, with the theme. Each long command sends
its steps to it, and has no printer of its own. These commands use it:

- `osapi cluster apply`, with its `--wait` and its rollout. It runs
  `osapi install` and the join of each host over SSH. Each one is an event of a
  host in its phase `install`
  ([osapi cluster apply](reconcilers.md#osapi-cluster-apply)).
- `osapi cluster status --watch`, which shows the wait of `apply` again
  ([osapi cluster status](reconcilers.md#osapi-cluster-status)).

`osapi install` on one host, also with `--join`, prints only its result.

A command sends four kinds of event:

| Event       | When                                                              |
| ----------- | ----------------------------------------------------------------- |
| `phase`     | a step starts (`running`), or ends (`done` or `failed`)           |
| `host`      | the state of a host changes in the phase that runs                |
| `rollout`   | the state of the rollout, its batch or the gate that waits change |
| `migration` | the state of a migration of a host, or why it did not run, change |

The install over SSH of `apply` sends each migration that the install of a host
ran. After an install that failed, `apply` reads the ledger of the host. It
sends the migration that failed and each one that waits. The wait sends the
`migrations` of each host of the rollout
([The record of a rollout](reconcilers.md#the-record-of-a-rollout)). For a spec
with no plan, it reads the list of the agents, and sends the `build_migrations`
of each host
([The migrations of a release](install.md#the-migrations-of-a-release)). A read
of the list that fails does not end the wait, and the view keeps the last
migrations. `osapi cluster status` with no `--watch` has no live view, so it
does not read the list. A host, a rollout or a migration that did not change
sends no event. Thus a wait gives the state of each host at each read, and only
a change prints.

The view has three forms:

| The output                                                       | The form                                                        |
| ---------------------------------------------------------------- | --------------------------------------------------------------- |
| a terminal with color, large enough for the board                | the board, drawn again in place at each event                   |
| not a terminal, `NO_COLOR`, `TERM=dumb`, or a terminal too small | one plain line for each event                                   |
| `--json`                                                         | one JSON object on its own line for each event, then the result |

The board has a line for each phase, with its state. The line also has the count
of its hosts that have an end, the rollout with the time of its batch, or its
error. Under the phases, a line counts the hosts in each state. Then each host
that upgrades has its name, its versions, its step and its time. The hosts are
in the order of their first event. Then each migration of a host that runs or
needs attention has its host, its number and name, and its state. It also has
why it did not run. Then each host that failed, is held or is late has its name,
its state and its reason, in name order:

```text
Cluster apply:
  check    done
  connect  done     3 of 3 hosts
  install  done     3 of 3 hosts
  spec     done
  wait     running  batch 2 of 3, running, for 4m10s
  1000 hosts: 412 done, 4 running, 576 waiting, 3 failed, 5 held

Upgrading (4):
  192.0.2.21  0.2.0 to 0.3.0, waits for 2 jobs, for 40s
  192.0.2.22  0.2.0 to 0.3.0, install update sent, for 12s
  192.0.2.23  0.2.0 to 0.3.0, waits for the new agent, for 20s
  and 1 more

Migrations (3):
  192.0.2.21  0005 move-audit-log  pending  the install did not run it yet
  192.0.2.23  0005 move-audit-log  ran
  192.0.2.14  0005 move-audit-log  failed   the files of /var/lib/osapi/audit differ

Attention (8):
  192.0.2.14  failed  install update exited 1: the unit did not start
  192.0.2.15  held    the registry had no admitted agent for it one minute after its batch started
```

A time is the time at the last event: the view has no timer
([ADR 0064](../../adr/0064-a-long-command-shows-a-live-view.md)). The install
over SSH of a host of NATS or of the controller says that it restarts them at
once.

The board draws only when each line of its phases and its counts fits the width
of the terminal. The board also has fewer lines than the height. It cuts the
reason and the upgrade of a host to the width. It shows the hosts that fit the
height, and then `and 4 more`. The hosts that upgrade leave room for one
migration and one host that needs attention, and the migrations for one host
that needs attention. A terminal that becomes too small during a run gets the
plain lines from that event on. Thus a line never wraps, and the board that it
draws again covers the last one.

A plain line has the phase, then the host or the rollout, its state and its
reason:

```text
install: 192.0.2.10 running, restarts nats and controller at once
install: 192.0.2.11 installed
wait: rollout running, batch 1 of 3, for 7s
wait: 192.0.2.12 running, 0.2.0 to 0.3.0, waits for 2 jobs, for 12s
wait: 192.0.2.12 migration 0005 move-audit-log pending: the install did not run it yet
wait: 192.0.2.14 failed, 0.2.0 to 0.3.0, in 1m30s: install update exited 1: the unit did not start
wait: rollout waiting, batch 2 of 3, gate 7-2
```

A JSON event has `event`, `time`, `phase` and `state`. It also has `host`,
`error`, `hosts`, `batch`, `batches` and `gate` when they apply. An event of a
host also has `restarts`, `from`, `to`, `step`, `jobs`, `started` and `ended`
when they apply. An event of the rollout has the `started` and `ended` of its
batch. An event of a migration has `host`, `migration`, its name, and `number`,
and `error` is why it did not run:

```json
{"event":"host","time":"2026-12-30T09:00:21Z","phase":"wait","host":"192.0.2.14","state":"failed","error":"install update exited 1"}
{"event":"migration","time":"2026-12-30T09:00:22Z","phase":"wait","host":"192.0.2.14","state":"failed","error":"the files differ","migration":"move-audit-log","number":5}
```

A script reads the result on the last line, such as with `tail -n 1`.

At its end, the command prints its output from its output type, as each command
does. The output counts the hosts in each state in `state_counts`, and lists in
`attention` only the hosts that need attention. `--json` also has each host in
`hosts`. Thus a run of 1000 hosts prints no table of 1000 rows.

A screen reader reads the plain lines. A board that it draws again is noise to
it. Thus a person with a screen reader sets `NO_COLOR`, which gives the plain
lines, as a narrow terminal and a pipe do. The view has no setting and no timer:
it draws at each event.

The CLI and the UI read the same data. The wait of `apply` and `cluster status`
read `GET /api/reconciler/cluster` and `GET /api/cluster/rollout`, as
[the rollout page](ui.md#the-rollout-page) does. The view prints the states of
the API, and makes none.

The view writes no span and no audit entry of its own. Its events are the steps
that already have them. These are the spans of `apply`, such as `cluster.dial`,
`cluster.ssh` and `cluster.wait`, and the audit entry of each request on the
controller. A nil `*Live` shows nothing, so a test of a command needs no view.

## Where this connects

[The SDK](sdk.md) tells what the CLI calls, and the envelope that each method
returns.

[The job system](job-system.md) tells what `_any`, `_all` and a label selector
resolve to.

[Behaviors](behaviors.md#how-a-behavior-is-served) tells how the commands of a
behavior come from its definition, with its route and its part of the spec.

______________________________________________________________________

Written from `cmd/client_*.go` and `internal/cli/`.
