# osapi xbuild

`osapi xbuild` builds an osapi binary with extensions compiled in. An extension
is a Go module whose `init` registers it, such as a
[gohai extension](../gohai/README.md#extensions). Go cannot load code into a
binary that runs. Go's `plugin` package needs the same toolchain and dependency
versions as the host binary. Thus osapi compiles extensions in, as
`gohai xbuild` and `xcaddy` do.
[ADR 0007](../../adr/0007-extensions-compiled-in.md) has the reason. Go modules
are the registry, and `go.sum` and the checksum database are the trust.
[Extensions](extensions.md) has the parts of an extension that are not built.

## The command

```bash
osapi xbuild --with github.com/acme/gohai-raid@v1.2.0 -o ./osapi
GOOS=linux GOARCH=arm64 osapi xbuild --with github.com/acme/gohai-raid=../gohai-raid \
  -o ./dist/osapi-linux-arm64 --json
```

`--with` has the forms of `gohai xbuild`: `<package>` and `<package>@<version>`
from the module proxy, or `<package>=<dir>` from a directory that is not
published. The rule `xbuild_with` refuses another form as a usage error. For a
private module, set `GOPRIVATE`, such as `GOPRIVATE=github.com/acme/*`. The go
command then gets the module from git, with the credentials of git, and not
through the proxy or the checksum database.

xbuild writes a `main.go` that runs the `main` of osapi, and an `extensions.go`
that blank-imports each package, whose `init` registers its part. It writes a
`go.mod` for the module `osapi.invalid/xbuild`. Then it runs `go mod tidy` and
`go build` with the `go` command on `PATH`. `GOOS` and `GOARCH` of the
environment select the platform. `--dir` keeps the source of a build that
failed. With no `--dir`, the source is in a temporary directory, which xbuild
removes.

The binary builds from the version of the osapi that runs xbuild. Its gohai is
the newest that osapi or an extension requires. The command refuses:

- with no `--with`, as a usage error
- with only `--with github.com/osapi-io/osapi`, because the build has no
  extension
- with no `go` command
- on a development build of osapi, whose version `go get` cannot fetch. The
  error says to give `--with github.com/osapi-io/osapi=<dir>` for a checkout.

`releaseVersion` in `cmd/version.go` gives the version that xbuild builds from.
It is the `-X` version of a release, or the version of the main module of a
binary of `go install`. A pseudo-version of a checkout is not a release.

The output has the path of the binary, its SHA-256, its platform and each
`--with`. It also tells whether the binary has the UI, where the UI is from, and
the steps in `Next`. `--json` prints the same object. For a Linux build, a step
says to put the path in `binaries` of the cluster file.

The binary keeps the powers that each extension declares, in
`-X main.parts=<base64url of JSON>` of its `-ldflags`. After the build, xbuild
runs `osapi extension list --json` and
`osapi extension get --name <name> --json` of the binary. Then it links the
binary again with the flag. Thus xbuild runs the code of each extension on this
computer, before an admin approved it. That run gets only `PATH`, a `HOME` of
its own and `GOSUMDB=off`. `HOME` is `.home` in the work directory, and xbuild
removes it. No other variable of the process gets to the code, such as a token
of `controller.client`, which can have `build:sign`. The run does not limit the
files. The code can read each file that the user can read, such as the config
file of the CLI. `RunBare` of `xbuildcmd` runs the binary, and `Run` gives
`go build` the environment of the user. A build for another platform does not
run here. Then xbuild builds the same source for this computer, as
`osapi-declared` in the work directory. It runs that binary, and removes it.
Thus `cluster apply` reads the powers of a binary of each platform from its
build information, as it reads its modules. A part that only a build tag of the
other platform registers is not in the binary of this computer.
`extensions.Parts` reads the flag, and `extensions.PartsFlag` writes it.

`--sign` asks the controller of the config of the CLI to sign the build, which
needs `build:sign`. The request has the SHA-256, the module of each extension
and the declared powers of each part. They come from the build information of
the binary. The command writes the answer beside the binary as `<output>.sig`,
the file that `osapi install` checks. The output has `key`, the number of the
build key, and `signature`, the file
([The builds of the fleet](build-signatures.md)). A module that no admin
approved fails `--sign` with the ID of its request. After the approval, run the
same xbuild again: the same source builds the same binary
([The approval of an extension](extensions.md#the-approval-of-an-extension)).

### The builder is gohai's

The builder is the public package `pkg/gohai/xbuild` of gohai. Its options
include the module of the program and its `main.go`. osapi uses it from a
release of gohai. The author of a gohai extension tests it with `gohai xbuild`,
then gives the same `--with` to `osapi xbuild`. One builder gives the two
commands the same forms, the same refusals and the same rule for a `replace`. A
copy in osapi would become different. The cost is a public package of gohai that
builds binaries and reads no fact.

The builder runs the go command through a runner that osapi gives it. The runner
of osapi is `xbuildcmd.Run`: the `xbuild.Toolchain` of gohai, with variables of
the environment added. A command runs with `GOWORK=off` and an empty `GOFLAGS`,
so that a `go.work` or a `GOFLAGS` of the user does not change the build.

xbuild does not check the rules of gohai, such as a read only through `src`. The
test of the extension checks them with `extensiontest.Check`, and
`osapi extension validate` checks them in the build.
`osapi dsl behavior validate` checks that the policy of the agent can have each
read of each extension
([The policy of the agent](security-policy.md#the-policy-of-the-agent)).

## The flags of a release

The runner sets the flags that `.goreleaser.yaml` sets for a release:

| Flag                                                 | Value                                                                                                                      |
| ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `CGO_ENABLED`                                        | `0`                                                                                                                        |
| `GOFIPS140`                                          | The value of the environment, or else the version of the `GOFIPS140` of the build info of this osapi, such as `v1.26.0`    |
| `-ldflags`                                           | `-s -w`                                                                                                                    |
| `-X github.com/osapi-io/osapi/cmd.version=<version>` | The release that the binary builds from, with its `v`, as the release sets it                                              |
| `-X main.with=<package>,...`                         | The package of each extension. The build information of the binary keeps it, so a signature of the build names its modules |

The runner also adds `-trimpath` to each `go build`, which a release does not
set. The work directory is a new temporary directory for each run. Without
`-trimpath`, its path is in the binary, and two builds of the same source have a
different SHA-256.

A release records `GOFIPS140` in its build info, from the `[env]` of
`.mise.toml`. The build info names the snapshot of the module, such as
`v1.26.0-cd900eea`. A go command before go1.27.5 refuses that value with
`unknown GOFIPS140 version`. Thus `buildFIPS` in `cmd/version.go` removes the
suffix, and xbuild gives `v1.26.0`. A build of xbuild then links the Go
Cryptographic Module of the osapi that runs it, and starts in FIPS 140-3 mode
([The binary](crypto.md#the-binary)). `just go-fips-build-check` passes on such
a build.

## The UI

`ui/dist/` is not in git, so the osapi module that `go get` fetches has no UI.
Thus each release publishes the built UI as `osapi_<version>_ui.tar.gz`, in its
`checksums.txt` ([The files of a release](install.md#the-files-of-a-release)).

For a release, xbuild:

1. Runs `go mod download -json` on the osapi module at the version of the build.
   This also resolves a query, such as `--with github.com/osapi-io/osapi`, which
   is the latest release.
2. Downloads `checksums.txt` of that release, and verifies its attestation with
   the check of `osapi cluster apply`
   ([The check of osapi cluster apply](install.md#the-check-of-osapi-cluster-apply)).
   The release workflow of osapi must have signed it for the tag of the release.
   Then it downloads the UI asset, which must have the SHA-256 that
   `checksums.txt` gives for its name. Thus the JavaScript that the controller
   serves comes from the release workflow.
3. Copies the module from the module cache, and writes each file of `ui/dist/`
   of the asset into `ui/dist` of the copy. It refuses an asset with a file
   outside `ui/dist`, or with no `ui/dist/index.html`.
4. Gives the builder `--with github.com/osapi-io/osapi=<copy>`.

A check that fails, or an attestation that is not there, stops the build, and
the error says which. `cluster.Verify` is the check of `apply`, which the CLI
gives to xbuild. It needs GitHub and `tuf-repo-cdn.sigstore.dev`, as `apply`
does.

A build overlay cannot do this. The go command refuses an overlay of a file
under `GOMODCACHE`. The copy is in `--dir`, or in a temporary directory that
xbuild removes after the build.

A build from a checkout, `--with github.com/osapi-io/osapi=<dir>`, has no asset,
and checks no attestation. It embeds the `ui/dist` of the checkout: run
`just react-build` there first. A version that is not a release, such as a
branch, also has no asset. A binary with no UI shows
[a page that says so](ui.md) at each path of the UI. The output of xbuild also
says so. For a checkout with no `ui/dist`, the first step of `Next` builds the
UI.

## The version of a build

The build info of a build of xbuild names the main package
`osapi.invalid/xbuild`, and the osapi module as a dependency:

| Built from                      | The osapi module in the build info | `osapi version`                         |
| ------------------------------- | ---------------------------------- | --------------------------------------- |
| A release                       | `v0.0.0 => <the copy>`             | The version of `-X`, such as `v1.4.0`   |
| A version that is not a release | Its pseudo-version                 | The pseudo-version, from the build info |
| A checkout                      | `v0.0.0 => <dir>`                  | `devel`                                 |

`go-version` reads only the version of the main module, which is `(devel)` in
such a binary. Thus `moduleVersion` in `cmd/version.go` reads the osapi module
when the main package is not osapi.

`osapi version` lists each extension of the binary, in the table and in
`extensions` of `--json`, as `gohai version` does. An item has `name`, `kind`,
`module` and `module_version`, as the items of `osapi extension list --json`.
The items are the gohai extensions, of the kind `collector`, and the behaviors,
the endpoint groups and the reconcilers of osapi.

## Put the build on the hosts

Each host of a fleet runs the same build. Build one binary for each platform of
the hosts, and give each path in `binaries` of the cluster file:

```yaml
binaries: { linux/amd64: ./dist/osapi-linux-amd64, linux/arm64: ./dist/osapi-linux-arm64 }
```

[`osapi cluster apply`](reconcilers.md#osapi-cluster-apply) refuses a platform
with no path when the binary that runs it has extensions. The rule
`install_object` accepts the binary for an upgrade
([The binary of an upgrade](install.md#the-binary-of-an-upgrade)). `apply` asks
the controller to sign each binary, and an agent installs only a signed binary
([The builds of the fleet](build-signatures.md)).

## Audit and spans

`osapi xbuild` changes no host and no store of osapi, so it writes no audit
entry. Its definition says so with `NoAudit`. The controller audits the request
of `--sign`. It makes a root span `xbuild.build`, with each `--with` in
`osapi.with`. Under it:

- `xbuild.go` for each run of the go command, with its subcommand in
  `osapi.subcommand`, such as `mod tidy`. The runner of osapi makes it.
- `xbuild.download` for `checksums.txt` and for the UI asset, with `osapi.url`
  and `osapi.size`.
- The spans of the check of `apply`: `cluster.download` of `attestations.jsonl`,
  `cluster.trusted_root` and `cluster.verify`.
- `xbuild.parts` for the read of the declared powers, with
  `osapi.extension.count`.
- `xbuild.sign` for `--sign`, with `osapi.sha256` and `osapi.build.key`.

A span has no secret. A `--with` is a package, a version or a path.

## What a user learns without the source

- The page of the command is generated from its definition, as for each local
  command.
- The `osapi` skill routes a fact that no collector has to `osapi xbuild`.
  `references/binary.md` of `osapi-operations` has its `--json` use, its output
  and its page.
- `TestSkillsTeachEachGroup` fails on a command of the root, such as `xbuild`,
  that no skill names. `TestSkillsTeachTheExtensions` fails when no skill names
  `osapi xbuild` with `--json`.
- The `osapi-extension` skill builds an extension with `osapi xbuild`, with
  `--with` and `--sign`.
- The guides `operate/add-a-gohai-extension.md` and
  `operate/add-a-behavior-extension.md` build an extension with `osapi xbuild`.
  `operate/secure/verify-a-release.md` tells what xbuild checks of the UI asset.

## What this page does not cover

- The parts of an extension that are not built: [Extensions](extensions.md).
  These include the generators of osapi on an osapi extension.
- The release itself:
  [The files of a release](install.md#the-files-of-a-release).
