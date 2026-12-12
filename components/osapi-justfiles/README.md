# osapi-justfiles

`osapi-justfiles` is a library of shared `just` recipes. It has no service. It
has recipes, the shell that they call, and one Go module, the check of the shape
of the tests. It exists so that a convention for more than one repository is
written one time, not nine times.

It has six modules, 51 recipes and 32 override variables.

| Module       | What it is for                                                          |
| ------------ | ----------------------------------------------------------------------- |
| `ansible`    | Runs, lints and formats Ansible content through uv                      |
| `docusaurus` | Builds, serves, deploys and formats a Docusaurus documentation site     |
| `go`         | Builds, tests, formats, lints and measures coverage for a Go project    |
| `just`       | Formats and checks a repository's justfiles, using just's own formatter |
| `md`         | Formats every markdown file in a repository with mdformat               |
| `react`      | Builds, lints, formats and serves a React application                   |

## Where it sits

It depends on no other repository in the organization, and nine repositories
depend on it. It is the only node in the dependency graph with no outgoing
connection. Thus a change here has the widest effect in the organization. It
gets to the next continuous integration run of each consumer with no release, no
tag and no review in the consumer.

| Consumer             | Modules | Which                                  |
| -------------------- | ------: | -------------------------------------- |
| `osapi`              |       5 | all                                    |
| `gohai`              |       3 | `go`, `just`, `md`                     |
| `nats-client`        |       3 | `go`, `just`, `md`                     |
| `nats-server`        |       3 | `go`, `just`, `md`                     |
| `osapi-orchestrator` |       3 | `go`, `just`, `md`                     |
| `osapi-mcp`          |       3 | `go`, `just`, `md`                     |
| `specs`              |       2 | `just`, `md`, having no Go and no site |
| `osapi-lab`          |       3 | `ansible`, `just`, `md`                |
| `osapi-justfiles`    |       1 | `md`, from itself                      |

Thus `md` goes to all nine, `just` to eight, `go` to six, and `react`,
`docusaurus` and `ansible` to one each. **A change to `md` has the widest
effect.** `specs` uses it, and the `just test` of `specs` checks each change to
these docs.

Get the consumer list from
`gh repo list osapi-io --no-archived --visibility public`, and read each `fetch`
recipe. Do not trust the table above. The table was incorrect one time. It said
six consumers, because the writer used the six *components*, and `specs` is not
a component.

## How a consumer gets a module

```
fetch:
    #!/usr/bin/env bash
    set -euo pipefail
    sha=$(git ls-remote https://github.com/osapi-io/osapi-justfiles refs/heads/main | cut -f1)
    base="https://raw.githubusercontent.com/osapi-io/osapi-justfiles/$sha"
    mkdir -p .just/remote
    for module in go md just; do
        curl -sSfL "$base/$module/$module.just" -o ".just/remote/$module.just"
    done
    echo "$sha" > .just/remote/VERSION
    echo "osapi-justfiles $sha"
```

`fetch` asks `git ls-remote` for the commit that `main` is at, and gets each
module at that commit. It does not get `refs/heads/main` from
`raw.githubusercontent.com`. That URL is cached for five minutes, so a run just
after a merge got the old module, and nothing said so. On 19 November 2026 that
failed a plan job in gohai, and ran gohai's unit shards with no coverage check.
`git ls-remote` asks the server and has no cache, and the URL of a commit never
changes. The fix is
[osapi-justfiles#108](https://github.com/osapi-io/osapi-justfiles/issues/108).

```
import? '.just/remote/go.just'
```

The consumer gets the module at build time. It does not keep a copy in git. Each
consumer ignores `.just/` in git. `.just/remote/VERSION` has the commit that the
last `fetch` got, and `fetch` prints it, so the log of a CI run shows which
version of the modules it used. The import is optional. Thus the justfile of a
consumer parses before `just fetch` ran, and a missing module shows as an
unknown recipe, not as a parse error.

Recipes come out and variables go in. Nothing else crosses the boundary: no
configuration file, no environment contract and no generated file. A consumer
sets the variables that it wants to change, then imports the module. The recipes
of the module read them.

## It is its own consumer, asymmetrically

The root justfile gets `md.just` from `main` and imports it. But it runs its own
`just` module directly from the working tree.

```
import? '.just/remote/md.just'

test:
    just --justfile just/just.just --working-directory . just-fmt-check
    just md-fmt-check
```

Thus one half of its own `test` recipe checks the local file. The other half
checks the file on `main`. The repository that owns `md.just` cannot test a
change to it until the change is on `main`. No other repository in the
organization has this shape.

## The recipes

The name of each recipe starts with its group, and its `[group(...)]` is that
prefix. Thus an import adds a predictable namespace, and `just --list` shows one
block for each tool. The prefix is the name of the module, except for
`docusaurus`, whose recipes are `docs-*`. The group tells what the recipes are
for, not which tool runs them.

| Module       | Group     | Recipes |                                                                                                                                                                                                                                                                                                                                                                  |
| ------------ | --------- | ------: | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ansible`    | `ansible` |       6 | `ansible-deps`, `ansible-fmt`, `ansible-fmt-check`, `ansible-lint`, `ansible-run`, `ansible-test`                                                                                                                                                                                                                                                                |
| `docusaurus` | `docs`    |      10 | `docs-build`, `-bump`, `-clean`, `-deploy`, `-deps`, `-fmt`, `-fmt-check`, `-generate`, `-serve`, `-start`                                                                                                                                                                                                                                                       |
| `go`         | `go`      |      23 | `go-ci-checks`, `go-cover-merge`, `go-dead-check`, `go-deps`, `go-fmt`, `go-fmt-check`, `go-generate`, `go-mod`, `go-mod-bump`, `go-mod-check`, `go-run`, `go-test`, `go-test-name-check`, `go-test-shape-check`, `go-unit`, `go-unit-cov`, `go-unit-cov-check`, `go-unit-cov-gaps`, `go-unit-cov-map`, `go-unit-int`, `go-unit-plan`, `go-unit-shard`, `go-vet` |
| `just`       | `just`    |       2 | `just-fmt`, `just-fmt-check`                                                                                                                                                                                                                                                                                                                                     |
| `md`         | `md`      |       2 | `md-fmt`, `md-fmt-check`                                                                                                                                                                                                                                                                                                                                         |
| `react`      | `react`   |       8 | `react-build`, `react-deps`, `react-dev`, `react-fmt`, `react-fmt-check`, `react-generate`, `react-lint`, `react-test`                                                                                                                                                                                                                                           |

Four recipes take arguments, and the name does not tell you. `docs-bump` needs a
`version`. `go-run` takes any number of arguments and gives them to `go run`.
`go-unit-shard` needs a `shard` and its `packages`. `ansible-run` needs a
`playbook`, and gives more arguments to `ansible-playbook`. The other 47 take
none.

Until all repositories change, the old names, `docusaurus-*` and `run`, still
work as hidden aliases. A consumer with its own `run` recipe, as voidspan and
psion have, does not conflict with `go` now.

## The variables

There are thirty-two, and all have defaults. A consumer sets
`allow-duplicate-variables` and sets the variables that it wants to change in
its own justfile. The value of the consumer applies, before or after the import.
A module reads no environment variable. A variable in the justfile is the only
way to change a value.

```sh
# just 1.45: prints "before", then "after"
printf 'x := "module"
show:
    @echo {{x}}
' > mod.just
printf 'set allow-duplicate-variables
x := "before"
import "mod.just"
' > b.just
printf 'set allow-duplicate-variables
import "mod.just"
x := "after"
' > a.just
just -f b.just show; just -f a.just show
```

| Module       | Variable                 | Default                                                                |
| ------------ | ------------------------ | ---------------------------------------------------------------------- |
| `ansible`    | `ansible_dir`            | `ansible`                                                              |
| `ansible`    | `ansible_playbooks`      | `playbooks`                                                            |
| `docusaurus` | `docusaurus_dir`         | `docs`                                                                 |
| `docusaurus` | `docusaurus_host`        | `localhost`                                                            |
| `docusaurus` | `docusaurus_port`        | `3001`                                                                 |
| `go`         | `go_git_root`            | computed, `git rev-parse --show-toplevel`                              |
| `go`         | `go_main_package`        | `main.go`                                                              |
| `go`         | `go_coverage_dir`        | `.coverage`                                                            |
| `go`         | `go_coverage_target`     | `100`                                                                  |
| `go`         | `go_shared_quick_checks` | `go-mod-check go-test-name-check`                                      |
| `go`         | `go_shared_slow_checks`  | `go-fmt-check go-vet go-dead-check`                                    |
| `go`         | `go_extra_quick_checks`  | empty                                                                  |
| `go`         | `go_extra_slow_checks`   | empty                                                                  |
| `go`         | `go_quick_checks`        | computed, the shared quick checks and then the extra ones              |
| `go`         | `go_slow_checks`         | computed, the shared slow checks and then the extra ones               |
| `go`         | `go_test_name_skip`      | empty                                                                  |
| `go`         | `go_shard_weight`        | `20000`                                                                |
| `go`         | `go_shard_max`           | `10`                                                                   |
| `go`         | `go_os_tags`             | computed, `-tags=ubuntu` on Ubuntu and empty elsewhere                 |
| `go`         | `go_packages`            | computed, `go list ./...` less `node_modules`                          |
| `md`         | `md_version`             | `1.0.0`                                                                |
| `md`         | `md_gfm_version`         | `1.0.0`                                                                |
| `md`         | `md_frontmatter_version` | `2.2.0`                                                                |
| `md`         | `md_wrap`                | `80`                                                                   |
| `md`         | `md_python`              | `3.13`                                                                 |
| `md`         | `md_agent_exclude`       | excludes `.claude`                                                     |
| `md`         | `md_site_dir`            | `docs`                                                                 |
| `md`         | `md_excludes`            | `md_agent_exclude`, and excludes `node_modules`, `.worktrees`, `.just` |
| `md`         | `md_site_exclude`        | derived from `md_site_dir`, empty when that is empty                   |
| `md`         | `md_extra_excludes`      | empty                                                                  |
| `react`      | `react_dir`              | `.`                                                                    |
| `react`      | `react_fmt_pattern`      | `src/**/*.{ts,tsx,css}`                                                |

An empty default and a missing default look the same in a table that prints
neither. But they are opposite facts. The first means that a consumer need not
act. The second means that the consumer must act. The header block of each
module declares thirty-one variables. `go_packages` is declared at
`go/go.just:228`, next to the recipe that uses it.

`go-test-name-check` fails on a test file that has no production file of the
same name in its directory. Each entry of `go_test_name_skip` is a directory or
the path of one test file. A consumer puts a test file there when the file
covers a concern that no production file owns, such as a round trip through a
reader and a writer.

`just` takes no configuration.

## What a consumer may depend on

Consumers depend on 51 recipe names and 32 variable names, and nothing in the
repository declares them.

**The contract of the recipes is the content of `main`.** They have no release,
no tag, no version number and no deprecation path. If somebody renames a recipe
on `main`, each consumer gets the new name at its next `just fetch`. Thus you
can depend on the names above as `main` has them today, and on nothing about
tomorrow.

Each module pins the tools that it calls, but nothing pins the module. `md` pins
mdformat 1.0.0, mdformat-gfm 1.0.0 and Python 3.13. `go` pins a coverage target
of 100. The inner versions are fixed, and the outer version is not. A reader
expects the opposite from either half alone.

## Go formats through golangci-lint

`go-fmt` runs `golangci-lint fmt`, and `go-fmt-check` runs
`golangci-lint fmt --diff`. Each uses the `.golangci.yml` of the consumer. Thus
the consumer decides the formatters, and the module decides only that
golangci-lint runs them. `go-vet` runs `golangci-lint run`, which reports the
same formatters.

Thus one tool and one version of each formatter decide the format, in each of
the three recipes. Before 19 November 2026, golines and gofumpt ran as tools of
their own. golangci-lint has a fork of golines, `github.com/golangci/golines`,
and the fork breaks some long lines that `github.com/segmentio/golines` does not
break. In osapi, 48 files had a different format. Two versions of one formatter
make a file that one check accepts and the other check refuses.

A consumer of `go` does these things:

- It enables `gofumpt`, `gci` and `golines` under `formatters:` in
  `.golangci.yml`. `gofumpt` includes the rules of `gofmt`. `gci` checks the
  three import groups and their order.
- It records golangci-lint in the `tool (...)` block of `go.mod`. It does not
  record golines or gofumpt there. A separate tool gives a second version.
- It adds a path that the formatters skip to `formatters.exclusions.paths`.
  golangci-lint skips generated files and hidden directories, such as
  `.worktrees`, without configuration. osapi skips `node_modules`.

A consumer that does not enable a formatter gets no check of that formatter, and
no error. The check passes.

## The check of the shape of the tests

`go/testshape` is the only Go module of the repository. It is a command that
reads the test files of a repository. It fails on two breaks of the Test file
conventions, which the `CONTRIBUTING.md` of each Go repository has:

- a second test method for one function, such as `TestGetWithALabel` beside
  `Get`, when no function has the full name
- a testify assertion with a custom message, or its `f` form

The check reads the syntax tree of Go, so it is a program and not a recipe. It
is a Go module of its own, so that a consumer gets no other dependency from this
repository.

A consumer takes it in two steps. It records the command in its `go.mod`:

```sh
go get -tool github.com/osapi-io/osapi-justfiles/go/testshape@latest
```

Then it adds the recipe to its own quick checks, which `just test` and CI run:

```
go_extra_quick_checks := "go-test-shape-check"
```

The recipe is not in `go_shared_quick_checks`. Each consumer gets the recipes
from `main`, but the command from its own `go.mod`. Thus a shared check fails in
each consumer that did not record the command.

A repository fixes its breaks in the pull request that takes the check. osapi
has too many for that, so it lists them in `.testshape-known.txt` at its root. A
line is `message <file> <count>` or `method <file> <name>`. The check fails for
a line that no longer matches, so a fix also changes the list. No other
repository has the file. A test file states an exception with
`//testshape:allow <rule> <reason>`, where the rule is `method` or `message`.

`just testshape-test` checks the module. It fails when the module is not tidy,
not formatted, or breaks its own rules, when `go vet` or a test fails, and when
the coverage is less than 100%. `just test` runs it, and so does the workflow
`go.yml`. CI installs the Go version that the `go.mod` of the module names. A
consumer cannot have a lower Go version than that. Thus the `go.mod` names the
first release of a Go minor, such as `1.27.0`, and not the patch release that
the repositories build with.

The module has a release, and the recipes do not. Go finds a module in a
subdirectory by a tag that starts with the path of that directory, such as
`go/testshape/v0.1.0`. A tag such as `v0.1.0` gives it no version. A change to
the check gets to a consumer only when its `go.mod` names the new version.

## How big it is

There are six modules, 51 recipes and 32 override variables, and one Go module
of about 870 lines, without its tests.

## Known limitations

**Nothing pins the modules to a version that you choose.** Each `fetch` gets the
commit that `main` is at when it runs. `.just/remote/VERSION` records that
commit, but no consumer asks for a different one. Thus a merge to `main` gets to
each consumer at its next `fetch`. The rule about committed output does not
apply, because each consumer ignores `.just/` in git and does not commit it.

**The asymmetric self-use** above. This repository cannot test a change to
`md.just` before the change is on `main`.

**One recipe breaks the namespace.** `run` in `go`, the module that most
repositories import.

## Not covered here

What each recipe does inside. The recipes are the statement of record, and prose
about their shell becomes incorrect.

The content of the six module READMEs. Each one documents the interface of the
file next to it.

The contributor conventions of the repository, its `Dockerfile` and its six
GitHub workflows.

If each recipe is correct. This page describes the contract, not if a recipe
does what its name says.

______________________________________________________________________

Written from the osapi-justfiles repository.
