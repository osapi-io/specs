# The MCP server

This page is the design of osapi-io/osapi#2019. Nobody built it yet. The
controller serves the Model Context Protocol (MCP) at `/mcp`. Each method of a
served behavior is one MCP tool. A call of a tool is one API request, with the
token, the permission, the target scope and the audit entry of that request. The
osapi agents, the jobs and the audit log are MCP resources, so that an AI agent
can follow a change.

The [skills](agent-skills.md) teach an AI agent to run the CLI and read its
JSON. The MCP server gives the same operations as typed tools. The client gets
the schema of each input from the tool, and the AI agent does not compose a
command.

```text
 MCP client, such as Claude Code              controller, on the listener of the API
┌──────────────────────────────┐ POST /mcp  ┌─────────────────────────────────────────┐
│ Authorization: Bearer <token>│───────────►│ check the token, as ScopeMiddleware     │
└──────────────────────────────┘            │ tools/list: the tools of its permissions│
                                            │ tools/call: one API request, in process │
                                            │   POST /api/node/{hostname}/sysctl      │
                                            │     └─ job ─► osapi agents              │
                                            └─────────────────────────────────────────┘
```

## Where it runs

The controller serves `/mcp` on the listener of the API, with the TLS of the
API. The MCP server has no process, port or config key of its own. Each
controller that serves the API also serves `/mcp`, and the controller of the
lab's hub is one of them. No `osapi mcp serve` command exists, because Claude
Code connects over HTTP with a header. A local stdio process is a second client
with its own config.

The transport is streamable HTTP, from the official Go SDK of MCP,
`github.com/modelcontextprotocol/go-sdk`. osapi-mcp uses the same module. The
handler sets `Stateless` and `JSONResponse` of `mcp.StreamableHTTPOptions`. Thus
it answers with JSON, and the controller keeps no session. A restart of the
controller, such as `just bump` in the lab, does not stop a client. No tool
sends a notification, so a session has nothing to keep. A `GET` or a `DELETE` on
`/mcp` gets 405.

osapi imports nothing from osapi-mcp. osapi-mcp names its caller from Tailscale
or `lsof`, writes its audit to a file and reads the lab. The controller has a
token, an audit store and the registry, and needs none of those parts. Thus
osapi-io/osapi-mcp#6, a `pkg/` for osapi to import, has no consumer.

## Who calls

Each request to `/mcp` has the header `Authorization: Bearer <token>`. The MCP
server checks the token, and resolves its permissions, with the functions that
`ScopeMiddleware` uses. The build moves that check into one function, and the
two use it. Thus the two checks cannot become different. A request with no
token, or with a token that is not valid, gets 401 with the error body of the
API.

`tools/list` gives only the tools whose permission the token has. The client
puts each tool in the context of the model. At 762741d the input schemas and the
docs of the 99 tools have 65 KB of JSON. A `read` token needs 40 of the tools.
[The tools](#the-tools) has the command that measures them.

The list does not protect anything. The API request of a call has the same
header, and its route checks the token again, with its permission and its target
scope. The MCP server never decides if a call is permitted. The route decides.

## The tools

The controller makes the tools one time, when it starts. For each behavior with
an endpoint group (`behavior.GroupOf`), it reads `endpoint.OpenAPI` of the
group. `osapi dsl behavior openapi get` prints the same document, and
`gen/api.yaml` of the behavior holds it. Each operation of the document is one
tool. An internal behavior has no route, and thus no tool. At 762741d there are
99 tools: 40 reads, 44 writes and 15 actions. This command prints the counts,
and the size of the JSON of the input schemas, of the docs and of the output
rows. The input schemas do not have the `hostname` of each tool:

```sh
osapi dsl behavior list --json |
  jq -r '.items[] | .name as $b | .methods[] | "\($b) \(.)"' |
  while read -r b m; do osapi dsl behavior method get --name "$b" --method "$m" --json; done |
  jq -s 'map(select(.http_method)) | {tools: length,
    reads: map(select(.verb == "read")) | length,
    actions: map(select(.permission | test(":(execute|exec|shell)$"))) | length,
    input_kb: (map(.input | tojson | length) | add / 1000),
    docs_kb: (map(.doc + .long | length) | add / 1000),
    output_kb: (map(.output | tojson | length) | add / 1000)}'
```

| Part of the tool | From the operation                                                               |
| ---------------- | -------------------------------------------------------------------------------- |
| `name`           | `operationId`, such as `PostNodeSysctl`                                          |
| `title`          | `summary`                                                                        |
| `description`    | `description`, then the permission: `Needs sysctl:write.`                        |
| `inputSchema`    | an object: each path parameter, each query parameter, and each field of the body |
| its examples     | the inputs of `x-osapi-examples`, as `examples` of the input schema              |
| `annotations`    | the kind of the method                                                           |

The name is the `operationId`. The spec, the SDK, the catalog and the
`operation_id` of an audit entry use that name already. A second name for one
operation is a second name to keep unique.

```json
{
  "name": "PostNodeSysctl",
  "title": "Manage a kernel parameter and apply it",
  "description": "Writes osapi-net.ipv4.ip_forward.conf ... Needs sysctl:write.",
  "inputSchema": {
    "type": "object",
    "properties": {
      "hostname": {
        "type": "string",
        "minLength": 1,
        "description": "Target: _all, _any, hostname, or label (group:web.dev)."
      },
      "key": {
        "type": "string",
        "minLength": 1,
        "pattern": "^[a-zA-Z0-9][a-zA-Z0-9._-]*$",
        "description": "Parameter name, such as net.ipv4.ip_forward"
      },
      "value": {
        "type": "string",
        "pattern": "^[^\\r\\n]*$",
        "description": "Value to set"
      }
    },
    "required": ["hostname", "key", "value"],
    "examples": [
      { "hostname": "web-01", "key": "net.ipv4.ip_forward", "value": "1" }
    ]
  },
  "annotations": { "idempotentHint": true }
}
```

The kind of a method and its `.Always()` give the annotations of its tool. The
controller reads the two from the method of the behavior, `Method.AlwaysChanges`
for `.Always()`, because the spec does not have `.Always()`. When a tool has no
annotations, MCP reads it as a tool that writes, can destroy, and is not
idempotent.

| Kind                     | Annotations            | Why                                                                            |
| ------------------------ | ---------------------- | ------------------------------------------------------------------------------ |
| `read`                   | `readOnlyHint: true`   | it changes nothing                                                             |
| `write`                  | `idempotentHint: true` | a second run gives `changed: false`                                            |
| `write` with `.Always()` | none                   | each call changes the host, such as `password update`, which writes a new hash |
| `action`                 | none                   | a restart or a reboot occurs again at each call                                |

`hostname` is the target, as in each route: a host, `_any`, `_all` or a label.
Thus a tool sends to many hosts as the API does, and its result has one row for
each host.

The input schema puts the parameters and the body in one object. A test fails on
an operation where a parameter and a field of the body have the same name. It
also fails on a body that is not an object. The same test makes each tool from
the registry, and fails on a served operation that it cannot make into a tool.
No generated file and no gen check exist, because the tools and the routes come
from one registry when the controller starts. A generated file does not have a
behavior that an extension adds at run time (osapi-io/osapi#1064). The UI
catalog left its generated files for the same reason (osapi-io/osapi#1256).

The test covers the registry of the build, but not a behavior that an extension
adds at run time. `AddTool` of the SDK panics on an input schema that is not an
object, or that does not marshal. osapi code never panics. Thus the controller
checks each schema before `AddTool`. It skips a tool whose schema it cannot
serve, and logs a warning with the tool and the reason.

### A call is an API request

The MCP server makes the API request of a call from its arguments:

- the method and the path of the operation
- the path parameters and the query parameters
- the other arguments, as the JSON body
- the `Authorization` header of the `/mcp` request
- the remote address of the `/mcp` request, and the headers that give the
  address of the client

The echo instance of the controller serves that request in the process, with
`ServeHTTP`. Thus the request goes through each middleware of the API: the
trace, the log, the audit, `ScopeMiddleware`, the validation and the handler.
The MCP server does not validate an argument. The route validates it, and the
client gets the 400 with its `reason`.

The result of the call is the body of the response, as JSON text. A tool has no
output schema. The output rows alone have 35 KB of JSON schema, and the response
adds the job and the status of each host. `osapi dsl behavior method get` gives
the shape of an output. A status of 400 or more sets `isError`, and the body has
the `reason`, the `error` and the `details` of the API. When the body has a
`job_id`, the result also has a resource link to `osapi://job/{job_id}`.

A call waits as long as its API request. A write waits until each host answers,
or until the job times out. A client with a shorter timeout stops the call, and
the job continues. The AI agent then finds the job in `osapi://job`.

### A secret is a reference

A field of type `secret.Value`, `x-osapi-secret` in the spec, takes only a
`secret://<vault>/<key>` reference in a tool. The MCP server refuses a literal
value before it makes the API request. The arguments of a call stay in the
transcript of the client and in the context of the model. The CLI refuses a
literal in a flag for the same reason: the shell history keeps it
([Secrets](dsls.md#secrets)). The refusal names the field, not the value. A
person puts the value in a vault with `osapi client secret create --value -`.

## The resources

| URI                                                         | API request                 | Permission   |
| ----------------------------------------------------------- | --------------------------- | ------------ |
| `osapi://agent`                                             | `GET /api/agent`            | `agent:read` |
| `osapi://agent/{hostname}`                                  | `GET /api/agent/{hostname}` | `agent:read` |
| `osapi://job{?status,limit,offset}`                         | `GET /api/job`              | `job:read`   |
| `osapi://job/{id}`                                          | `GET /api/job/{id}`         | `job:read`   |
| `osapi://audit{?limit,offset,writes,user,operation,status}` | `GET /api/audit`            | `audit:read` |
| `osapi://audit/{id}`                                        | `GET /api/audit/{id}`       | `audit:read` |

A read of a resource is an API request, as a call is. Its result is the body of
the response, as `application/json`. The list of the resources and the list of
the templates give only the ones whose permission the token has. `audit:read` is
admin only. Thus no role that a rule makes from the verbs has it: `operator`,
`automation` and `read` do not. The `admin` and `auditor` roles have it.

## The audit entry of a call

Each call writes one entry. The API request writes it, through the audit
middleware, as each API request does. Its `user` is the subject of the token,
and its `operation_id` is the name of the tool. Its summary has the redaction of
the secret fields ([The audit trail](audit.md)). Thus `osapi client audit list`
shows a call of a tool as the same request from the CLI. No field tells MCP from
the CLI or the UI. The token tells who called. A read of a resource writes the
entry of a `GET`, with no summary.

The `/mcp` request writes no entry of its own. `excludedAuditPaths` gets `/mcp`,
as it has `/api/health`. The body of a `/mcp` request has the arguments of the
call, and a second entry records each call two times. Thus `initialize`,
`tools/list` and the two lists of the resources write no entry. They read the
registry and the token, and change nothing.

The MCP server refuses these calls before it makes the API request:

- a call of a tool that does not exist
- a call with arguments that are not an object
- a call with a literal value in a secret field

A refused call writes no entry, because nothing changes. The controller logs a
warning with the tool, the subject of the token and the reason. The warning has
no argument.

## The spans of a call

```text
osapi-controller  POST /mcp                        otelecho, the root
└─ tools/call PostNodeSysctl                       mcp.method.name, gen_ai.tool.name, osapi.target
   └─ POST /api/node/{hostname}/sysctl             otelecho, the API request
      ├─ job.publish                               as in each request
      ├─ job.collect
      ├─ response.encode
      └─ response.write
```

Now `untraced` traces only the paths under `/api/`. The build adds `/mcp`. The
span of a call has the name of the MCP method and of the tool, with the
attributes of the OpenTelemetry conventions for MCP. A read of a resource has
the span `resources/read` with `mcp.resource.uri`. The API request has the
context of the call, so its span is a child of the span of the call. Thus one
trace shows the call, the job and each host
([Observability](observability.md#the-span-tree-of-a-request)).

No argument is an attribute of a span. A test makes a call with a secret
reference, reads the attributes of its spans, and fails on the value of an
argument.

## What a user learns without the source

- The docs page "Working with an agent", `docs/docs/sidebar/agents.md`, gets a
  section that connects an MCP client. It gives the URL, the token in the
  environment, and the role for each kind of work.
- The `osapi-operations` skill gets a reference, `references/mcp.md`. It tells
  how to connect a client, and how to make its token with
  `osapi controller token generate`, a role and a target scope.
- The `osapi` skill gets a rule: when the client has the tools of osapi, call a
  tool in place of a command. The other rules stay: read before a write, check
  the status of each host, and give a secret as a reference.

The `.mcp.json` of Claude Code reads the token from the environment. Thus no
file holds the token:

```json
{
  "mcpServers": {
    "osapi": {
      "type": "http",
      "url": "https://<controller>:8080/mcp",
      "headers": {
        "Authorization": "Bearer ${OSAPI_API_CLIENT_SECURITY_BEARER_TOKEN}"
      }
    }
  }
}
```

## In the lab

The controller of the hub serves `/mcp` at the URL that `.lab/config/cli.yaml`
of osapi-lab names. Then osapi-lab adds the URL to the MCP config of the AI
agents, with the token of the lab. After that, an AI agent tests a change
through the tools, as a customer does. The osapi-mcp server still serves the
tools of the lab itself: the lock, the integration results, the denials and the
pull requests.

## Order of work

1. osapi: `/mcp` on the controller with the tools, their audit entries and their
   spans. The docs section, the skill reference, the skill rule and an
   integration test come in the same change.
2. osapi: the resources. This change edits the same files, so it starts after
   the first one merges.
3. osapi-lab: the AI agents of the lab connect to the `/mcp` of the hub.
4. osapi-mcp: its README says that `osapi mcp serve` can use its server later.
   That changes, and osapi-io/osapi-mcp#6 closes.

## What this page does not cover

- OAuth. The MCP specification describes OAuth 2.1 for an HTTP server. osapi has
  bearer tokens and no authorization server. Thus a client that can only use
  OAuth cannot connect, and a client that sends a header can.
- The other operations of the controller as tools, such as a retry of a job or
  the admission of an agent. Only a method of a behavior becomes a tool
  (osapi-io/osapi#2019). The CLI and the API have the rest. A tool of the
  `secret` group puts a value through the model, and the file upload is
  multipart.
- Prompts, sampling, subscriptions and the stdio transport.
- The tools of the lab. [osapi-mcp](../osapi-mcp/server.md) has them.
