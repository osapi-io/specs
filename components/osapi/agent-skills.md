# Agent skills

The osapi binary has the skills that an agent needs to operate osapi.
`osapi skill install` writes them into a repository. The skills are short on
purpose. They tell the agent to ask the binary, through `osapi help --json` and
`osapi dsl behavior get --json`. They do not have a copy of the docs, because a
copy is incorrect after the next release.

This page covers the skills that operate hosts and osapi. The skill that builds
a new behavior is in the osapi repository, because a new behavior is a change to
the code of osapi. It is described below.

## Where the skill lives

The files are under `internal/skills/resources/skills/`, with one directory for
each skill. `internal/skills/resources.go` embeds them with
`//go:embed resources/skills resources/dev-skills`. `go:embed` gets only files
in the directory of its own package. Thus the files are in `resources/` of the
package that reads them. The osapi CONTRIBUTING states this rule for each
embedded file. The source of the skill is in the repository next to the code
that it describes. Thus a release ships exactly the skill that matches it.

There are four skills, because different requests start them. `osapi` changes
hosts through osapi. `osapi-operations` runs osapi itself. `osapi-sdk` writes a
Go program that uses osapi. `osapi-extension` writes an extension in a module
outside osapi, and builds osapi with it. A request to start the controller must
not load the sysctl guide, and the opposite is also true.

```
internal/skills/resources/skills/osapi/
  SKILL.md                  rules and a routing table
  references/behaviors.md   reading behavior get --json and building a request
  references/targets.md     --target: a host, _any, _all, a label
  references/errors.md      the error codes and what to do about each
  references/pages.md       the docs page of each command that the skill names

internal/skills/resources/skills/osapi-operations/
  SKILL.md                  rules and a routing table
  references/components.md  the NATS server, controller and agent, together or apart
  references/config.md      config list, get and validate; precedence; required keys
  references/tokens.md      generating and checking tokens; unauthorized versus forbidden
  references/health.md      health, agent list, a missing host, a stuck job
  references/pages.md       the docs page of each command that the skill names

internal/skills/resources/skills/osapi-sdk/
  SKILL.md                  the SDK catalog, a client, a call and a job
  references/pages.md       the docs page of each command that the skill names

internal/skills/resources/skills/osapi-extension/
  SKILL.md                  when an extension fits, and its steps from create to the fleet
  references/pages.md       the docs page of each command that the skill names
```

`SKILL.md` starts with YAML frontmatter, `name` and `description`. The tool uses
it to decide if it loads the skill. `internal/skills/resources_public_test.go`
fails a skill without it. `just md-fmt` formats the directory with the
`mdformat-frontmatter` plugin, which keeps the frontmatter. One time, mdformat
without the plugin changed the frontmatter into a heading, and the installed
skill never loaded. Nothing reported it.

The name of each skill starts with `osapi`, because `gohai skill install` writes
its skills into the same directory. A skill of osapi with the same name as a
skill of gohai replaces that skill, and nothing tells the user
([ADR 0045](../../adr/0045-skill-names.md)). `TestNamesStartWithOsapi` in
`internal/skills` fails when the name of a skill that `osapi skill install`
writes does not start with `osapi`.

### The skill that writes an extension

`osapi-extension` has the outline of `gohai-extension`, the skill of gohai that
writes an extension, with the same words for the same steps. First it tells when
an extension fits, and when a built-in, a collector of gohai or
osapi-orchestrator fits better. Then it has the steps from
`osapi extension create` to a host that runs the part. It starts the module,
writes the part, and generates and tests it. Then it builds osapi with the part,
puts the build on the hosts, shows and stops the extension in the fleet, and
upgrades osapi.

In the module, the skill runs osapi as `go tool osapi`, the osapi of `go.mod`.
Each step reads a catalog of that binary: `extension spec get`,
`dsl behavior|endpoint|reconciler spec get` and `sdk get`. The skill copies no
rule of them. Each spec ends with what is not built, and the skill tells the
agent to stop there. A collector is a gohai extension. Thus the skill sends the
agent to the skills of gohai for its code, and back for the build of osapi.

`TestSkillsTeachTheExtensions` reads each command of `osapi extension`,
`osapi client extension`, `osapi client build` and `osapi xbuild`. It fails when
no skill that a user installs names one with `--json` on one line. The docs site
has the same steps for a person, with the output of each command:
`operate/add-a-behavior-extension.md`.

### The skill that builds a behavior

A dev skill changes osapi. The binary also has it, in
`internal/skills/resources/dev-skills/build-a-behavior/`. The binary is the only
source of the skill. No repository keeps a copy.

`osapi skill install` does not install it, because only a checkout of osapi can
build a behavior. `osapi skill` serves each embedded skill:

```sh
osapi skill list                                         # each embedded skill
osapi skill get --name build-a-behavior                  # its SKILL.md
osapi skill get --name build-a-behavior --reference references/services.md
```

The osapi repository has a short pointer at
`.claude/skills/build-a-behavior/SKILL.md`. It has the frontmatter of the skill,
so that agents find it. Its body tells the agent to run
`go run . skill get --name build-a-behavior` and obey the output. It has no
rules of its own, so it cannot become different from the skill. `.agents/skills`
is a link to `.claude/skills`, so each coding agent in the checkout finds the
pointer.

The other dev skills have the same shape: `build-a-command`, `build-an-endpoint`
and `build-a-dsl`. `build-a-dsl` is the guide to the parts that the three DSLs
share, for a change to one of those parts or a new DSL. The skill of each DSL
sends the agent to it when the change touches a shared part.

It sends the agent to the sources that cannot become incorrect. It does not copy
them:

- `go doc ./internal/behavior` for the options of the definition
- `osapi dsl behavior create` for the layout. The first design kept templates in
  the references of the skill, for the agent to copy. The build showed that the
  templates were a second copy of the layout, which people must keep current by
  hand. Thus the layout exists one time, in the command, and
  `just behavior-scaffold-check` builds and tests what it writes.
- `behavior get` and `validate` for what registered
- `internal/behaviors/sysctl` as the reference

It adds these things:

- the decisions to make with the user before any code
- the order of the work
- the rule that examples are tests
- the cutover of a domain, in one change
- what each test failure means
- what the platform cannot express yet

The decisions come first, because each one is a declaration that other code will
use:

- if a close behavior already exists
- if the behavior is served or internal
- which platforms it runs on
- if it requires an internal behavior, or must split one out under the rule of
  two
- what is an input and what is a setting
- what runs as root through the broker, and what is a secret
- if the request is a workflow across hosts, which belongs to osapi-orchestrator

The skill asks only what the request does not tell. It recommends an answer to
each question. It has defaults for a user with no preference.

The skill gives a procedure and decisions. It is not a catalog. The platform
describes itself. Thus the skill sends an agent to `behavior list`,
`behavior get` and `go doc` to learn what each behavior, chain and option is. It
tells the agent to believe them over the skill.

The [MCP server](mcp.md) has the same rule. It makes each tool from the registry
when the controller starts, and keeps no copy that can become different from the
routes.

If a capability is not there, the agent reports the gap. The skill does not list
gaps before they occur. For example, the `apptoken` eval found that
`managedfile` could not set the owner of a file. After the fix, `behavior get`
showed the new capability, and the skill did not change.

The skill keeps one catalog: the short list of what the platform cannot express
yet. A session that finds these by trial loses its time. The list becomes
shorter when `behavior validate` learns to report them.

The skill is complete in itself. What an agent needs, other than the code and
the CLI, is in its own `references/`. The agent loads a reference only when a
step sends it there. The docs site can move or change, and the skill does not
see that. Thus the skill does not depend on the site.

- `references/services.md` tells how a behavior uses the platform. It covers:
  - each service that a provider gets (filesystem, commands, files that osapi
    owns, secrets and settings)
  - how the fake host replaces it in tests
  - which provider to copy for each kind of state
  - the input checks that the probes enforce

The docs site links to these files and does not keep a copy. `SKILL.md` adds the
questions that select the pattern. Examples are: where is the truth about the
thing, and what does "already done" look like.

The "Not yet" list names what a behavior cannot express. An example is an action
method that streams. When an agent gets a request for one, it says so and stops.
It does not add code around the platform. The list becomes shorter as people
build the items.

The requests that measure the skill are in its `evals/` directory, with
`run.sh`: `internal/skills/resources/dev-skills/build-a-behavior/evals/` in
osapi. Each skill keeps all of its files in its directory, and `internal/skills`
embeds the full directory. Thus the binary has the evals too, but
`osapi skill install` does not install them. `run.sh` runs each request in a new
session and checks the result with commands. Nobody reads the result to check
it.

The requests cover these cases:

- a served behavior
- a behavior with a key, that runs a program as root through the broker and
  declares refusals
- an internal behavior, with no routes and no commands
- a behavior that requires `managedfile`, and does not copy it
- a behavior for the `linux` platform
- a secret input
- a behavior under a parent behavior
- a request that the platform cannot express. It passes when the skill says so.
- a request that is not clear enough to build. It passes when the skill asks.

The first run of the internal behavior found that the fake host could not model
state that a program keeps. `PrintsAfter` now does this. The build of a behavior
in a group found that `osapi dsl behavior create` could not write a behavior in
its group. `--group` did this. Then osapi-io/osapi#1258 removed the groups and
`--group`. The eval now builds a child of the interface, with `Of`.

The tool loads `SKILL.md` when a request matches its description. A reference
loads only when the routing table sends the agent to it. Thus a session pays
only for the part that it uses.

## What the skill tells an agent

`SKILL.md` has five rules:

1. Run `osapi help <command> --json` before a command, and
   `osapi dsl behavior method get --name <behavior> --method <method> --json`
   before a request. Do not use memory.
2. Give `--json` to each command, and match a failure on its `code`. Exit 2
   means that the call was incorrect, and a second try does not help.
3. Read the target with `get` or `list` before an update or a delete.
4. Check the `status` of each host in a result. A command against many hosts
   succeeds when some of them fail, and `skipped` is neither.
5. Give a secret as a reference. Put the value in a vault with
   `osapi client secret create --value -`, from standard input, then give
   `secret://<vault>/<key>`. `osapi client secret list` gives the keys. A value
   in a flag, a plan or a file stays in the shell history or on the disk. Each
   secret field marks its two forms in `method get`
   ([Secrets](secrets.md#what-an-ai-agent-learns)).

`osapi-operations` has its own five rules:

1. Ask the binary (`help --json`, `config list --json`).
2. Run `config validate` before you start a component.
3. Read the config in effect, not the file, because the environment has
   precedence.
4. Never print a secret.
5. Give `--json`.

They use the
[config commands](configuration.md#the-binary-describes-its-own-settings).

The rules of the `osapi` skill use
[help as JSON](cli.md#help-as-json-for-agents), the
[error document](cli.md#errors-go-through-one-handler) and
[behavior get](behaviors.md#inspecting-behaviors-from-the-cli). A change to any
of those is a change to what the skill says. Make the two changes in the same
pull request.

## `osapi skill install`

```sh
osapi skill install                              # claude, in the current directory
osapi skill install --tool claude --tool codex   # both tools
osapi skill install --path ./ops-repo --json
osapi skill install --tool claude,codex --check  # in CI: exit 1 when a file is not current
```

For each tool, it writes the skills to the directory that the tool reads. It
writes one osapi section in `AGENTS.md`, which names the commands and the
skills. Claude Code reads `CLAUDE.md`. Thus for claude it also writes a section
with the line `@AGENTS.md` in `CLAUDE.md`. It does not when `CLAUDE.md` already
has that line. gohai writes its section in the same way.

| `--tool` | Skills                  | Instructions                           |
| -------- | ----------------------- | -------------------------------------- |
| `claude` | `.claude/skills/osapi/` | `AGENTS.md`, which `CLAUDE.md` imports |
| `codex`  | `.agents/skills/osapi/` | `AGENTS.md`                            |

Each section is between `<!-- osapi:begin -->` and `<!-- osapi:end -->`. The
section of `AGENTS.md` is `internal/skills/section.md`, which `just md-fmt`
formats. Thus a repository that formats its markdown with mdformat does not
change it. `skill install` writes again only what is between the markers. When
there are no markers, it adds the section at the end. Thus the instructions of
the repository stay after each run.

A second run of `skill install` is the upgrade. It reports each file as
`created`, `updated`, `unchanged` or `removed`. It removes a file in the skill
directory of osapi that this version does not ship. Thus a renamed reference
with old advice does not stay. Other skills in the same directory do not belong
to osapi, and `skill install` does not touch them.

With `--check`, `skill install` changes no file. It reports the status that each
file would get, and exits 1 when a file is not current. The output has `check`,
and a `Next` section. After an install, the steps are to commit the files and to
run the check in CI. After a check that found a file that is not current, the
step is the install.

Each skill that `skill install` installs has `references/pages.md`. It links the
docs page of each command that the skill names. `TestSkillsLinkTheirCommands`
fails a skill that names a command in code and does not link its page. gohai has
a test with the same name.

`skill install` needs no config file and no controller. The installer is
`internal/skills`. It writes through the same filesystem abstraction as the rest
of the CLI, so its tests run in memory.

## What will surprise somebody

**The skill and the binary can be different on a different machine.**

The skill in a repository comes from the `osapi` that last ran `skill install`.
An agent that runs a newer `osapi` reads older advice until somebody runs
`skill install` again. `skill install --check` in CI finds it, and exits 1.

**Codex reads `.agents/skills`, not `.codex/`.** That is the path of the shared
agent-skills layout. swamp also writes it for Codex.
