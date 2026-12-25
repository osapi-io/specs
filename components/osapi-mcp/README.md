# osapi-mcp

osapi-mcp is an MCP server that gives an agent, or a person, typed tools for the
[osapi lab](../osapi-lab/README.md), in place of recipes and text output. It is
one Go binary with a cobra CLI: `osapi-mcp serve` runs the server, and
`osapi-mcp version` prints the build. It uses the official Go SDK of MCP, over
streamable HTTP, at the path `/mcp`.

Its tools read the lab:

- the lock
- the controller and the agents
- the result of the integration suite
- the SELinux and AppArmor denials of the VMs
- the state of a pull request

Other tools take the lab for a session, and run `just bump` and `just int` in
the background. Two tools keep the notes of agents about the tools that they
need.

## Where it sits

osapi-mcp runs on the machine that runs `just` in osapi-lab, and reads the
checkout of osapi-lab there. It depends on no other repository of the
organization as a module. It runs the recipes of osapi-lab, the osapi client in
`.lab/bin` of the lab, and `mise`, `git`, `ssh` and `gh` of the machine. The
osapi-lab recipe `just mcp` installs it at a version. The controller of osapi
serves its own [MCP server](../osapi/mcp.md) for the API (osapi-io/osapi#2019),
and imports nothing from osapi-mcp.

One more connection exists, and no `go.mod` records it. The build of osapi-mcp
gets the `go`, `just` and `md` modules from
[osapi-justfiles](../osapi-justfiles/README.md) with a shallow `git clone`.

## Read about it

| Subject                 | What it answers                                                                                    |
| ----------------------- | -------------------------------------------------------------------------------------------------- |
| [The server](server.md) | Where it runs, its config, who may call, the audit, the spans, and what each tool reads or changes |

## The package layout

| Package              | What it has                                                               |
| -------------------- | ------------------------------------------------------------------------- |
| `cmd`                | The cobra commands `serve` and `version`, and the config that viper reads |
| `internal/server`    | The MCP tools, the identity of each caller, and the audit of each call    |
| `internal/lab`       | The reads of the lab, its session, and the runs of its recipes            |
| `internal/github`    | The read of a pull request through `gh api`                               |
| `internal/tailnet`   | The caller of a tailnet request, from the local API of Tailscale          |
| `internal/localpeer` | The caller of a loopback request, from `lsof`                             |
| `internal/caller`    | The caller, as the audit records it                                       |
| `internal/audit`     | The audit log                                                             |
| `internal/feedback`  | The notes of the `feedback` tool                                          |
| `internal/tracing`   | The spans, and the OTLP endpoint that gets them                           |
| `internal/command`   | The commands that the tools run                                           |
| `internal/pattern`   | The regular expressions, compiled one time                                |
| `internal/cli`       | The theme, the banner and the help of the CLI, as in gohai                |

Each package is in `internal/`. No program imports osapi-mcp.

## Not covered here

How to make, deploy and use the lab. The [osapi-lab](../osapi-lab/README.md)
page has that.
