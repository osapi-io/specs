# Endpoints

A plan, partly built. Each group of the controller is served from its
definition, and its CLI commands are made from it. Its spec, routes, decoders
and commands are generated. Its handlers are typed functions. The part that is
not built is [behaviors on endpoints](#behaviors-on-endpoints), osapi#826.

An endpoint is one HTTP operation of the controller itself, such as
`GET /api/agent` or `POST /api/job/{id}/retry`. Its definition is Go. The route,
the part of the OpenAPI spec, the CLI command, its page, the permission and the
HTTP tests come from that definition. They come from it as they come from the
definition of a [behavior](behaviors.md). Thus no part of the API uses a spec
that a person writes.

The issue is osapi#744.

## Why

The controller has 46 operations, in ten groups. Before osapi#744, a person
wrote each one four times: the spec, the handler, the service of the SDK and the
CLI command. Each one comes from a definition now. The groups are admission (6),
agent (8), audit (3), catalog (1), file (6), health (3), job (5), pki (6),
secret (7) and telemetry (1). `osapi dsl endpoint list` gives the groups and
their methods.

A new operation of the controller had no generator. Behaviors cover the work on
a host, and nothing covered the work on the controller.

## An endpoint and a behavior

|                       | Endpoint                                                                            | Behavior                               |
| --------------------- | ----------------------------------------------------------------------------------- | -------------------------------------- |
| Where the work occurs | on the controller, in the request                                                   | on each target host, as a job          |
| Target                | none                                                                                | a hostname, a label, `_all` or `_any`  |
| Response              | an object or a list, with totals                                                    | one result for each host               |
| What it uses          | the job client, the KV buckets, the object store, the audit store, the trace reader | the host: its filesystem, its commands |
| Who adds one          | a contributor to osapi                                                              | a contributor to osapi, with the skill |

"Behavior" keeps one meaning: a thing that osapi manages on a host. An endpoint
is a part of the platform. A user of osapi does not define one. Thus the
endpoint has its own name, its own package and its own commands. The
`build-a-behavior` skill does not make endpoints. The skill for endpoints is a
dev skill only, which `osapi skill` serves to a checkout of osapi.
`osapi skill install` does not install it.

Later, a behavior builds on the endpoint layer.
[Behaviors on endpoints](#behaviors-on-endpoints) tells how.

## The inventory

Each group is in this table, with its methods and what the DSL must say for
them. The methods are the names that `osapi dsl endpoint list` gives. That
command is the current list.

| Group     | Methods                                                       | What the DSL needs for it                                                                                                                                                                                                                                                                                                                                |
| --------- | ------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| admission | list, get, admit, reject, revoke, delete                      | a key in the path (`{machine_id}`); actions on the key (`/admission/{machine_id}/admit`); a query filter of the state; 409                                                                                                                                                                                                                               |
| agent     | facts, list, get, join, drain, getconfig, setconfig, undrain  | a fixed sub-path beside the key (`/agent/facts`), so the order of the routes is important; a key in the path (`{hostname}`); actions on the key (`/agent/{hostname}/drain`); a public method with no command, which a join token authorizes (`join`); a word in the path and in the command, `.Sub("config")` (`/agent/config/{hostname}`, `config get`) |
| audit     | list, get, export                                             | pagination (`limit`, `offset`) and a total; an export by a cursor, `.Pages("after", "next")`                                                                                                                                                                                                                                                             |
| catalog   | get                                                           | one document, not a list; an enum of the spec from a registry, with the pattern of an extension (`Permission`, `OperationID`); the permission `catalog:read`, which each built-in role has                                                                                                                                                               |
| file      | list, stale, get, upload, update, delete                      | a streamed upload, the name in the path and the SHA-256 in the query; 201 with `Location`; 200 for a file that exists with the SHA-256; 409; 400 for a body over the limit, an empty body or another SHA-256; 404 for an update of a file that is not there; 503 when no Object Store is set; 507 when the Object Store is full                          |
| health    | liveness, ready, status                                       | no auth for liveness and ready, which probes call; 503; the permission `health:read`                                                                                                                                                                                                                                                                     |
| job       | list, deadletters, get, delete, retry                         | a filter (`status`); a limit from 1 to 100 and an offset (`deadletters`); 204 with no body; a JSON body; 201                                                                                                                                                                                                                                             |
| pki       | list, get, rotation, rotate, natscertrotation, natscertrotate | a word in the path and in the command for each part, `.Sub("cert")` (`/pki/cert`, `cert list`), `key` and `nats`; a filter of the host; a key in the path (`{name}`)                                                                                                                                                                                     |
| secret    | vaults, list, get, reveal, create, update, delete             | a key of two fields in the path, `.Key("vault", "key")`; a command under a word that is not in the path, `.CommandSub("vault")`; a `secret.Value` in the body, which is never in a log or a span; a permission that only the admin role has (`secret:reveal`)                                                                                            |
| telemetry | get                                                           | a permission with a different name (`trace:read`); 503 when the backend is not set                                                                                                                                                                                                                                                                       |

The 94 operations under `/api/node/{hostname}` are host work. They become
behaviors, not endpoints.

The status of a node is one of them. It is the `status` behavior at
`GET /api/node/{hostname}/status`, which requires the hostname, uptime, os,
load, memory and disk behaviors (osapi-io/osapi#945).

Some things are not API operations, and stay code:

- the middleware: auth, audit, request validation, tracing
- the metrics server of each component, with its own `/health` and
  `/health/ready`
- the commands that run on the local machine: `agent start`, `controller start`,
  `nats start`, `start`, `config`, `controller token`, `dsl`, `skill`,
  `version`. Their pages are already generated from cobra.
  [Commands](commands.md) plans a definition for each of them, in the layer that
  the endpoint DSL embeds.
- the files of the UI

## The definition

Each group is written on `pkg/sdk/extension/endpoint`, the endpoint package of
the [extension kit](extension-kit.md), as the group of an extension is. The
agent group, as `internal/controller/endpoints/agent/agent.go` has it, cut
short:

```go
var Group = endpoint.Register(endpoint.Define(
	"agent", "The agents of the fleet",
	endpoint.Area(types.AreaFleet),
	endpoint.Title("Agent Management API"),
	endpoint.Tag("agent_operations", "Agent",
		"Operations related to agent discovery and details."),
	endpoint.Get[ListInput, ListAgentsResponse]("list").
		ID("getAgents").
		Describe("List active agents").
		Returns("List of active agents."),
	endpoint.Get[ListInput, ListPendingAgentsResponse]("pending").
		Sub("pending").
		ID("getAgentsPending"),
	endpoint.Post[DrainInput, Message]("drain").
		Action("drain").
		ID("drainAgent").
		Errors(
			endpoint.NotFound(ErrNotFound, "Agent not found."),
			endpoint.Conflict(ErrState, "Agent already in requested state."),
		),
))
```

- **A group** is one name, such as `agent`. It is the first segment of each
  path, the CLI group, and the default permissions `agent:read` and
  `agent:write`. `Title` and `Tag` keep the title and the tag of the
  hand-written spec. The full spec puts the title in front of each tag, and the
  UI's client files get their names from the result. Thus the move does not
  rename them.

- **An area** is a constant of `types.Area`, such as `types.AreaFleet`.
  `endpoint validate` refuses a group with no area, or with an area that is not
  in `area.All`, under the rule `area`. [Areas](#areas) tells what the area
  decides.

- **A method** is `Get`, `Post`, `Put` or `Delete`, with its input and output
  types. A field of the input tagged `in:"path"` is the key, and a field tagged
  `in:"query"` is a query parameter. The other fields are the JSON body, or one
  field tagged `in:"body"` is the whole body. `endpoint validate` fails any
  other value of `in`, under the rule `in`, because such a field went into the
  body with no error. The path is `/api/<group>[/<sub>][/{key}...][/<action>]`.
  The `default` tag of a field, but a key, is the one default of the field. The
  spec and the flag of the CLI have it. The decoder of the route sets it with
  `server.Defaults`, before the request sets the fields that it gives. Thus a
  handler puts no value of its own in place of a zero, such as a limit of a page
  ([ADR 0048](../../adr/0048-defaults-in-flags.md)). A field with a `default`
  tag has no `omitempty` in its `validate` tag. Thus a request that gives the
  zero, such as `?limit=0`, is a 400, and the handler never gets a limit of 0.
  The exception is `target_hostname` of the body of a job retry. The body is
  optional, and the decoder sets no default in a body that is not there. Thus
  the field keeps `omitempty`, and the handler sends a retry with no target to
  `_any`.

- **A key** is one `in:"path"` field, or more than one in the order of the path.
  The DSL allows path keys in order: `.Key("vault", "key")` makes
  `/api/secret/{vault}/{key}`, for a key that is unique only in the thing that
  holds it. A list of the keys of one vault names only the holder,
  `.Key("vault")`. A method with one key field can leave out `.Key`. The last
  field names what the method acts on, as the CLI line of a method with no body
  says, such as `[ok] registry-token deleted`. Under the rule `key`,
  `endpoint validate` refuses these:

  - a field that `.Key` names and the input does not have in the path
  - a field that `.Key` names twice
  - a `secret.Value` field
  - a path field that neither `.Key` nor the prefix names

  `dsl endpoint method get` shows the key as `Keys`, the scaffold writes `.Key`,
  and the build-an-endpoint skill tells when to use it.

- **`Location` and `Example[T]`** name a field by its json name. Under the rule
  `field`, `endpoint validate` checks the names. Each field that `Location`
  names is a json field of the output. The field that `Example[T]` names is a
  json field of `T`.

  `Location` takes one field or more. The header is the path of the group, then
  the value of each field, joined by `/` and escaped, such as
  `/api/secret/default/registry-token` for `.Location("vault", "key")`. Before
  the rule, a misspelled name gave the header `Location: .../<nil>`, or dropped
  the example from the spec, with no error.

- **An example** names the flags of the method's command. Under the rule
  `example`, `endpoint validate` refuses a flag that the command does not have.
  The flags are the fields of the input, with the `flag` and `short` tags, and
  the fields of the struct that `in:"body"` names. `--json`, `--debug` and
  `--osapi-file` are the flags of each command. The command DSL checks its
  examples with the same function, `command.ExampleFlagProblems`. Before the
  rule, a misspelled flag put a command that fails on the docs page.

- **The HTTP method** of a method is unexported: `Get`, `Post`, `Put` and
  `Delete` set it, and `Method.HTTPMethod()` reads it. Thus an author cannot
  name a method that is not one.

- **The output type** is the response. A named struct is a schema in the
  components, with its name. A struct with no name, such as `Message`, is in
  place. A field is required when its json tag has no `omitempty`. A required
  pointer to a schema in place is also `nullable`, because the server writes
  null for nil. A pointer to a named schema is a `$ref`, and OpenAPI 3.0 ignores
  each key beside a `$ref`, so it stays as it is. A value that can be not known,
  such as the `days_left` of a certificate, is a pointer with no `omitempty`.
  The API sends null for it, and its SDK field is a pointer. Thus a `false` or a
  `0` stays a value. Under the rule `nullable`, `endpoint validate` refuses such
  a pointer with `omitempty` or `omitzero`. It examines each pointer to a bool,
  a number or a string in an output type, at each depth. A pointer to a named
  type is a `$ref`, and the rule does not examine it. A row of a behavior keeps
  `omitempty` on its pointers, because its `status` tells a row that has no
  values. `time.Time` is a `date-time`. A `float64` is a `number` of format
  `double`, and a `float32` a `number` with no format, as oapi-codegen maps them
  back.

  A `pattern:"..."` tag gives a string a regular expression, and the route
  answers 400 for a value that does not match. The controller compiles each
  expression one time, when it makes the route. An expression that does not
  compile stops the controller before it serves (osapi#1795). A closed set gives
  an enum.

  In the input, a field is required when it is tagged `validate:"required"`.
  Each input field has a validate tag, and the spec carries the whole tag in
  `x-oapi-codegen-extra-tags`. The rules are the behavior DSL's, from
  `internal/validation/rule`; [behaviors](behaviors.md) has them. Each rule of
  each input field has a `.Fails(doc, input)` that breaks it, as a behavior's
  refusals do. `dsl endpoint validate` names a rule that has none.

- An optional field of a write's body has `omitempty` in its validate tag. That
  field has `omitempty` in its `json` tag too, also inside the type that
  `in:"body"` names. Otherwise a client sends `""` or `0`, and the field's other
  rules refuse it. The `optional` rule fails it, and the behavior DSL asks the
  same check of its writes. admission's `reason` was the one field that broke
  it.

- The rules after `dive` are each item's: `max=10,dive,max=255` is at most 10
  items of at most 255 characters, in the server and in the spec. On a map, the
  rules after `dive` are each value's, and the spec puts them in
  `additionalProperties`. After `dive` on a map, the rules between `keys` and
  `endkeys` are each key's, and the rules after `endkeys` are each value's. Thus
  `dive,keys,no_linebreak,endkeys,no_linebreak` refuses a line break in a key or
  a value. OpenAPI 3.0 has no `propertyNames`, so the spec carries the key rules
  only in `x-oapi-codegen-extra-tags`, and the server checks them. The spec
  builder, `rule.Apply`, refuses a tag that the validator panics on at the first
  request. A pointer to a type counts as that type. It refuses:

  - `dive` on a type that is not a slice, an array or a map
    (osapi-io/osapi#2190)
  - `keys` that is not immediately after `dive` on a map
  - `endkeys` with no `keys` before it
  - `min`, `max` or `len` on a type that is not a string, a number, a slice, an
    array or a map. Examples are a bool, an interface and a struct
    (osapi-io/osapi#2196)

  A `secret.Value` field is write-only, with the password format, in the spec.
  Under the rule `secret`, `endpoint validate` refuses one in the path or the
  query ([Secrets](dsls.md#secrets)). `TestRefusals`, in
  `internal/controller/endpoints/all`, sends each one through the routes and
  expects 400 with `{"error": "..."}`. The route is the only place a handler
  runs, so the route's check holds for every call. `TestHandlersRunFromRoutes`,
  in the same package, fails a call of a handler from other code, as
  `behaviortest` fails a direct call of a behavior's method.

- **`ID`** keeps the operationId of the hand-written spec. The UI client gets
  its names from it. Thus the move does not change a name that the UI calls. The
  Go SDK takes its names from the `x-osapi-method` extension, not from the
  operationId ([the Go SDK](sdk.md#names-come-from-the-spec)). Without `ID`, the
  operationId is the verb, the group, the sub-path and the method name, in
  Pascal case, as [the API conventions](api.md) require.

- **`Errors`** maps the errors of a method to status codes. An error that is not
  in the list is a 500. Each method also gets 400 when it has an input, 401 and
  403 when it is not public, and 500.

- **`Permission`** and **`Public`** change the default auth. `Public` is for the
  health probes, and for the agent's join, which its join token authorizes.

- **`NoCommand`** gives a method no CLI command, for a method that a program
  calls, not a person, such as the agent's join. Its route, spec and SDK method
  are as each other method's. The spec marks it `x-osapi-program`, which the SDK
  reads, so `osapi sdk validate` needs no example of it.

- **`Uses[Deps]()`** names the struct of what the handlers use, such as the job
  client and the admission store, as interfaces. The controller gives one at
  startup, in `internal/controller/handlers.go`. A test gives the mockgen mocks
  of the group's `mocks/`, never a fake written by hand. It is the place of the
  host in a behavior. `dsl endpoint spec get` lists each service that a `Deps`
  takes now (`Jobs`, `Store`, `Objects`, `States`, `Health`, `Traces`, `Vaults`)
  under "What a Deps takes". A test fails on a field of a `Deps` that has no
  entry there.

- **`.Handle(fn)`** sets the function of a method,
  `func(ctx, Deps, In) (Out, error)`. `Validate` checks the signature. A handler
  answers 404 or 409 with `endpoint.Errorf(sentinel, "...")`, so the message
  names what it was called with. Any other error is a 500. The log gets the
  error with the ID of the request, and the caller gets a fixed message that
  names the `X-Request-Id` of the response. An `endpoint.Internal(msg)` gives
  the caller its `msg` ([api](api.md), osapi#1858).

- **A closed set** is a named string type with the methods `Values()` and
  `Valid()`, such as `types.ContentType`. The spec has the type as a schema of
  the components, with the values of `Values()` as its enum. A field of the type
  has the rule `validate:"enum"`, and the server calls `Valid()`. Thus the
  values are in one list, the type's. `Values()` can read the registries. The
  catalog's `OperationID` gives the operationId of each operation that needs a
  permission. The permissions of `types.Permission` are generated from
  `authtoken.AllPermissions`. `orval` makes a union type of the values, and the
  SDK a string type. A set that an extension adds to also has `Pattern()`, the
  form of a value of an extension, such as `types.Permission` and `OperationID`.
  Its schema is an `anyOf` of the enum and a string with the pattern. The SDK
  keeps a constant for each value, and `orval` makes it a string. `oneof` on a
  type with `Values()` fails the spec. Use `validate:"oneof=..."` only on a
  field with no such type. The catalog and the help of a CLI flag read the
  values that the spec has.

- **`Doc[T]("...")`** describes a named type, and **`example:"..."`** gives a
  field an example. The generator fails when two groups define one schema in
  different words, so a group that shares a schema with another group copies
  them.

- **`.Command(short, long)`** and **`.Example("--flag value")`** give the CLI
  command its own help, for a person at a shell, and its examples. Each input
  field is a flag, named for its json name with `_` as `-`. **`.Prints(out)`**
  gives the last example the answer of the API, which the page of the command
  shows ([the docs site](docs-site.md)). `Prints` takes any value, so
  `endpoint validate` refuses one that is not of the method's output type, under
  the rule `prints`.

- **The output** of each command comes from the output type of its method, with
  the tags of its fields ([the CLI](cli.md#output-comes-from-the-output-type)).
  No command has a renderer.

- **The help of the group's commands** comes from the definition, so a group has
  no file in `cmd/`. The group's one line is the help of its command, and
  `CommandLong("...")` adds more. `SubDoc("segment", "...")` is the one line of
  the command that a `.Sub` segment makes, such as `stale` in
  `osapi client file stale list`. `validate` fails a `.Sub` segment that makes a
  command of its own and has no `SubDoc`. `.CommandSub("vault")` puts a command
  under a word that is not in the path, such as `osapi client secret vault list`
  for `GET /api/secret`. The word needs a `SubDoc` too. The page of each names
  the permission that covers each command under it. A parent that has flags or
  hooks, such as `client` and `client node`, stays in `cmd/`. So does
  `client controller`, while its `key` command is hand-written.

- **`.Pages("after", "next")`** makes a method a
  [cursor list](api.md#a-list-is-items-and-total_items). `after` is a string
  query field of the input, and `next` is a string field of the output, empty on
  the last page. `validate` checks the two fields. The command reads each page,
  with `after` set to the `next` of the page before, and prints each page when
  it reads it. The export of the audit log uses it (osapi-io/osapi#1861).

## What it generates

`go generate ./internal/controller/endpoints/all` runs the generator,
`internal/controller/endpoint/gen`. It is in Go, with jen, as the generator of
behaviors is. For each group that Uses a type, it writes four files:

- `gen/api.yaml`, from kin-openapi
- `gen/api.go`, with the routes
- `gen/decode.go`, with one decoder for each method
- `gen/cli.go`, with one cobra command for each method under
  `osapi client <group>`

`internal/controller/endpoints/all/gen` registers the routes and the commands of
each group. The controller imports it. Each generated route calls `Serve` of
`internal/controller/endpoint/server`. `Serve` decodes and validates the input,
runs the handler and writes the output, or the error with the status that
`Errors` maps it to. Auth is the same `ScopeMiddleware` as each route has.

It writes these:

| File                                                  | Has                                                           |
| ----------------------------------------------------- | ------------------------------------------------------------- |
| `internal/controller/endpoints/<group>/gen/api.yaml`  | the part of the spec for the group                            |
| `internal/controller/endpoints/<group>/gen/api.go`    | the routes: verb, path, operationId, permission and handler   |
| `internal/controller/endpoints/<group>/gen/decode.go` | a decoder for each method: path, query, body and validation   |
| `internal/controller/endpoints/<group>/gen/cli.go`    | a CLI command for each method, its flags, help and permission |
| `docs/docs/sidebar/usage/cli/client/<group>/`         | the CLI pages, from cobra                                     |

## The full spec

`internal/controller/api/gen/api.yaml` is the full spec of the API. The SDK
client, the UI client, the API docs and `internal/apicontract` read it. No part
of it is written by hand (osapi#833).

`internal/behavior/gen/group` writes it, in the `go generate` step of
`internal/behaviors/all`. That step builds the spec of each endpoint group that
the controller serves and of each behavior. `specgen.Full`, in
`internal/controller/endpoint/gen/specgen`, then joins them:

- The info is the info of the API: the title "osapi", its tagline, the version,
  the contact and the license. A constant in `specgen` holds it.
- The endpoint groups come first, in the order of the directory of each spec.
  Then the behaviors come, in the order of `behavior.All`: the order of their
  commands, so `sshkey` is after `user`.
- Each group keeps its paths and its schemas in that order. Its tag gets the
  title of its group in front, with `_` for each space, such as
  `Agent_Management_API_agent_operations`. The tags are in the order of the
  areas of `area.All`, and in the order above in an area. `x-tagGroups` puts
  each tag under the label of its area. A tag with no area of `area.All` is an
  error.
- `ErrorResponse` is the first schema. `endpoint.ErrorSchema` builds it from the
  `Values()` of `types.Reason` and `endpoint.ReasonDocs`. Thus the schema has
  each reason that the server sends, with what it means.
- Two groups that serve one path are an error. Two groups that give one schema
  or one parameter two shapes are an error too. A schema that two groups give
  the same shape is in the spec one time.

The spec of each group is in `gen/api.yaml` of the group too. That spec has its
own copy of `ErrorResponse`. Thus it is complete, and the generated tests of a
behavior validate each answer against it.

Each operation has an `x-osapi-method` extension: the name of the method in its
group, such as `get`. `internal/sdk/gen` writes the typed services of the SDK
from the spec, and names each method from it ([the Go SDK](sdk.md)).
`just sdk-generate` runs that generator after `go generate ./...`, so it reads
the new spec. Thus one run of `just generate` leaves nothing stale.

Each operation also has an `x-osapi-area` extension: the area of its group, such
as `fleet`. The full spec has the `x-osapi-areas` extension at its top. It lists
each area of `area.All`, in order, with its name and its label.

`behavior-gen-check` runs `go generate ./internal/behaviors/all`, and fails when
a spec of a behavior or the full spec changed.

## Areas

An area groups the operations of osapi for a person, such as Networking or
Fleet. The UI, the docs site and the SDK pages show the same areas, with the
same labels, in the same order. Before osapi-io/osapi#1204, the UI had a list of
the areas, with their labels and order, in `ui/src/hooks/use-stack.ts`. An
endpoint group had no area. Thus the SDK pages were one list.

The areas are in two places, and each place has one part. `types.Area` in
`pkg/sdk/types` has a constant for each area, such as `types.AreaFleet`. A
behavior, an endpoint group and an extension name an area with it, and
`osapi sdk get --name Area` lists them. `area.All` in `internal/area` gives the
label of each area in its order. A test of `internal/area` fails when the two
lists are different:

| Area          | Label        | Has                                                                                             |
| ------------- | ------------ | ----------------------------------------------------------------------------------------------- |
| `services`    | Services     | behaviors                                                                                       |
| `software`    | Software     | behaviors                                                                                       |
| `config`      | Config       | behaviors                                                                                       |
| `node`        | Node         | behaviors                                                                                       |
| `logs`        | Logs         | behaviors: log and log source                                                                   |
| `networking`  | Networking   | behaviors                                                                                       |
| `security`    | Security     | behaviors                                                                                       |
| `containers`  | Containers   | behaviors                                                                                       |
| `objectstore` | Object Store | the `file` endpoint group, the Object Store                                                     |
| `secrets`     | Secrets      | the `secret` endpoint group, the vaults of the controller                                       |
| `command`     | Command      | behaviors                                                                                       |
| `hardware`    | Hardware     | behaviors                                                                                       |
| `audit`       | Audit        | the `audit` endpoint group                                                                      |
| `fleet`       | Fleet        | `agent`, `admission`, `catalog`, `job`, `health`, `controller`, `nats`, `facts` and `telemetry` |

`objectstore` has the Object Store only. Until osapi-io/osapi#1208 its name was
`files`, but the `file` behavior, which deploys an object to a host, is in
`config`. `logs` is after `node`, because log entry and log source were in
`node` before. `audit` and `fleet` have no behavior, thus the Behaviors page of
the UI has no section for them ([the UI](ui.md)).

A behavior declares its area with `behavior.Area`, and an endpoint group with
`endpoint.Area`. The generated group of a behavior gets the area of the
behavior. The area goes from the definition to these outputs:

- **The spec.** Each operation and each tag has `x-osapi-area`, and the full
  spec has `x-osapi-areas` ([the full spec](#the-full-spec)). The full spec puts
  the tags in the order of `area.All`. `x-tagGroups` has a group for each area
  that has a tag, with the label of the area.
- **The API reference.** The OpenAPI plugin of the docs site groups the pages by
  `x-tagGroups`. Thus the API sidebar has the areas of the UI and the SDK pages
  ([the docs site](docs-site.md#the-api-reference)).
- **The UI.** The catalog endpoint serves `area.All` as `areas`. The Behaviors
  page has a section for each area that has a behavior. The list of steps of the
  Plans page has the same areas ([the UI](ui.md#the-catalog)).
- **The SDK pages.** `internal/sdk/gen` reads the areas from the spec. It puts
  the page of each service in the folder of its area ([the Go SDK](sdk.md)).
- **The reference pages.** The page of each behavior, each chain and each
  endpoint group is in the folder of its area. Each folder has a
  `_category_.json` from `area.All` ([the docs site](docs-site.md)).
- **The navbar.** The SDK dropdown and the Behaviors dropdown have a section for
  each folder of an area ([the docs site](docs-site.md)).
- **The feature pages.** The feature pages are in a folder for each area, with a
  `_category_.json` that a person writes from `area.All`
  ([the docs site](docs-site.md#the-feature-pages)).
- **The catalogs.** `osapi dsl behavior list` and `osapi dsl endpoint list` show
  the area of each behavior and each group. The reference pages of the behaviors
  and the endpoints show these tables.

Thus a change to `area.All` changes each output in the same `just generate`.
`behavior-gen-check`, `sdk-gen-check` and `cli-docs-gen-check` fail when an
output is stale. The UI reads the areas at run time, so it has no output that
can be stale.

Before osapi#833, `just generate` joined the specs with `redocly join`. The join
read a hand-written components spec, which had the info and `ErrorResponse`. The
generator writes the same spec: a comparison of the two, with the keys sorted,
found no difference. The join also added `servers: []` to each path. The
generator does not add it. An empty list on a path has no effect.

## The commands

The commands are under the process that the endpoints belong to:

```sh
osapi dsl endpoint list                                 # the groups and their methods
osapi dsl endpoint get --name agent                     # the routes, permissions and operationIds
osapi dsl endpoint openapi get --name agent             # the group's part of the spec, as YAML
osapi dsl endpoint spec get                             # each part of the DSL, and when to use it
osapi dsl endpoint validate                             # the rules of each definition, each with its fix
osapi dsl endpoint create --name x --description "..."  # a new group that passes its tests
```

`spec` and `validate --help` come from the tables of the `internal/guide`
package, as the commands of behaviors do: `endpoint.Spec` and `endpoint.Checks`.
A test fails on an exported option of the DSL that has no term in
`endpoint.Spec`. It also fails on a rule of `Validate` that has no check. Thus
the help cannot fall behind the code. `spec` also lists what is not built yet,
so an agent stops there.

`new` writes a group with a list and a get, an empty `Deps`, its types and the
tests of its methods. It also registers the group, as
`osapi dsl behavior create` does for a behavior. An empty `Deps` needs no wiring
in the controller, so the group works once it is generated. Its first field
makes the controller give it, in `internal/controller/handlers.go`.
`just endpoint-scaffold-check` writes a group in a copy of the checkout,
generates it, and runs its tests and the controller's.

## How we know that the output is correct

No group moves until its generated output agrees with what is there now. The
hand-written specs stay, and keep serving the API, until then.

1. **The spec first, and nothing served.** Built for the agent group. The group
   has its types and IDs, and no methods that run. The controller does not serve
   its spec.

2. **A parity test for the contract.** Built. `TestEndpointParity`, in
   `internal/controller/endpoints/all`, has one row for each group that moves.
   It reduces the two specs to their contract with `internal/apicontract`, and
   compares them. The contract has one line for each tag, each operation and
   each schema property. It records these:

   - the path
   - the verb
   - the operationId
   - the tags
   - the auth
   - each parameter
   - the request body
   - each response with its schema

   A difference fails the test, unless the row accepts it with its reason.

3. **The prose.** `osapi dsl endpoint openapi get --name agent` prints the
   generated spec, to read next to the hand-written spec. A person reads the
   descriptions and the examples. The test does not compare them.

4. **The CLI.** Built for the agent group. The help of each generated command,
   as JSON (`--help --json`), was compared with the help of the hand-written
   command. The two have the same flags, the same types and the same required
   flags. The flag help has the words of the input field's `doc`.

   `agent list --pending` called two methods. It is now `agent pending list`, a
   resource and a verb, which `.Use("list")` names apart from the group's own
   `list`. The CLI pages gained the permission of each command.

5. **Golden files.** The generated files of the first group have golden copies,
   as the files of `osapi dsl behavior create` have. A change to the generator
   shows as a diff of what it writes.

6. **The handlers last.** Built for the agent group. The methods are written.
   Each case of the hand-written handler tests moved into one of two places:

   - a test of the method, on mocks of `Deps`
   - an HTTP test through the generated routes, for auth, 400 and each status

   Then the controller serves the generated routes, and the hand-written spec
   and handler of the group are deleted. The commands come from the definition
   too.

7. **The whole spec, at each step.** Built.
   `internal/apicontract/testdata/joined.golden` is the contract of the full
   spec, and a test holds the full spec to it. Each pull request that moves a
   group must leave the full spec equal to that file. Thus a difference that
   falls between the groups also fails, such as a shared schema that changes
   shape.

   A change to the API that is wanted, such as a new endpoint, writes the file
   again in the same pull request (`-update`). Thus the diff shows it. When the
   last group moves, the file stays as the contract of the API.

The agent group agrees with its hand-written spec on each line. The first run
found two that did not: drain and undrain. They listed no 500, because their
handlers answered 409 when the controller failed. A 409 says that the agent is
already in that state.

They answer 500 now (osapi#788). A row of the parity test can accept a line that
differs on purpose, with its reason. The agent row accepts none, and it went
when the hand-written agent spec was deleted.

When the agent group switched, `TestJoinedSpec` passed without `-update`: the
contract of the API did not change. The Go SDK made from the full spec is the
same, byte for byte. The UI client has the same exports, with its fields in the
order of kin-openapi. The prose of the agent group's API pages changed: the
generated 400 and 500 have one description each, not one for each operation.

The full spec has the title of the API, "osapi", and its tagline, whatever the
order of the groups (osapi#798). Before, the API had the title of the first
group, "Agent Management API".

## The order

The agent group is served from its definition. It was first because its eight
operations have most of the hard cases. These are a key, a fixed sub-path beside
the key, actions, query parameters and 409. The DSL gets its shape there.

Then each group moves in its own pull request, from the easiest:

1. agent

2. telemetry: one GET, a permission with a different name, and 503. Moved. On 24
   November 2026 the group became `trace`, and its command
   `osapi client trace get` (osapi-io/osapi#1257). On 25 November it became
   `telemetry` again, with `osapi client telemetry trace get` at
   `GET /api/telemetry/trace/{id}`, because the group's word is its area
   (osapi-io/osapi#1386). `--all` is the query parameter `all`, and a backend
   that fails is `endpoint.Internal`, so the caller does not get the backend's
   error.

3. audit: pagination and an export. It is served from its definition. Its CLI
   paths stay `audit list`, `audit get` and `audit export`. `export`'s
   `--output` and `--type` are `.StringFlag`s. An input field's `default` tag is
   its flag's value too.

   With no `nats.audit.stream`, each audit endpoint answers 503, where the
   controller had no route before. The DSL gained `Example[T]` for an example
   with a double quote, because the formatters drop the backslash of a quote in
   a struct tag

4. job: a filter, 204, and a JSON body with 201. It is served from its
   definition. `job list --json` prints the API's answer, as each generated
   command does. A field of an `in:"body"` struct is a flag, and the `flag` and
   `short` tags keep retry's `-T/--target`. The rule `retry_job` gives the 400
   of a retry of a job with no operation data

5. facts: a permission of a different group. It is served from its definition.
   On 24 November 2026 it moved into the agent group, as
   `osapi client agent facts list`. The method is `facts`, with `.Sub("facts")`
   and `.Use("list")`, as `file stale list` is (osapi-io/osapi#1257)

6. file: a streamed upload
   ([ADR 0067](../../adr/0067-a-large-file-goes-through-a-staged-copy.md)). It
   is served from its definition. An `io.Reader` field tagged `in:"body"` makes
   the body `application/octet-stream`. The handler reads the body, and the
   server holds none of it. The input then has a string field `sha256` tagged
   `in:"query"`. The name is in the path, and the content type and the SHA-256
   are in the query. In the CLI, the flag of an `io.Reader` field is the path of
   a local file. The command opens the file, and it has no flag for `sha256`.
   The SDK client hashes a file that it can seek, goes back to its start and
   streams it. A file that it cannot seek, such as a pipe, has no `sha256`.
   `endpoint.Forbidden` maps a write to an osapi file to 403.

   A create refuses a name that exists before it reads the body. A create or an
   update with the SHA-256 of the stored file answers that the file is
   unchanged, and does not read the body. The client asks the server to continue
   before the body, so it sends none of an unchanged file. The handler gives the
   body to the Object Store through a reader that counts and hashes the bytes.
   The reader fails at the first byte over `controller.api.max_upload`, whose
   default `osapi config default get` prints. At the end, it fails when the body
   is empty or its SHA-256 is not the SHA-256 of the query. Then `Put` stops,
   and the file before stays. A template is at most 1 MiB, because its check
   reads the whole template. A `[]byte` field tagged `in:"form"` stays for a
   small file that a check reads whole, such as the Cluster spec.

   With no Object Store, each file endpoint answers 503, and `file stale list`
   answers 503 with no state bucket. The file group gets the agent registry as
   `Agents`, to name the host of each stale deploy. A registry that it cannot
   read is a 500. `file list --stale` is now `file stale list`, one command for
   each operation

7. health: no auth, and the probes depend on it. It went before file, because
   file needed a multipart body, which the DSL did not have then. It is served
   from its definition. The readiness probe answers 503 with its own body, which
   `.Answers(code, doc)` declares and `endpoint.Answer(code)` sends. The CLI
   prints that body, as the SDK's `APIError` keeps it.

   `health status` answers 200 with the overall status `degraded`. It is a
   report, not a probe. Thus a non-2xx answer means only a failed request, as at
   each other endpoint. The checker, the metrics and the status builder are the
   controller's, in `internal/controller/health`

No cutover of a behavior (osapi#731) occurs before the DSL is settled.

## Behaviors on endpoints

The issue is osapi#826. Each method of a behavior becomes a method of an
endpoint group, and the endpoint layer serves it. The endpoint layer writes the
spec, the route, the decoder, the validation and the CLI command. The behavior
layer adds only the host work: the job, the result for each host, the providers,
and the examples on a fake host. Thus each rule of the API, such as the error
body or `TestConventions`, holds for a behavior with no second copy. The
validation rules showed the cost of two copies: osapi#827, #828 and #837 built
each one twice.

### What a behavior method becomes

| Part of the endpoint method | What the behavior generator writes                                                                                                                                                                    |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The group                   | one group for each behavior, under the prefix `next/node/{hostname}`, then `node/{hostname}` at the cutover (osapi#731)                                                                               |
| The input type              | a request type in `gen/`: a `hostname` path field, tagged `validate:"required,min=1,valid_target"` and `flag:"target" short:"T"`, then the method's input fields                                      |
| The key                     | the method's key field, as an `in:"path"` field of the request type                                                                                                                                   |
| The body                    | for a write, the other input fields as an `in:"body"` struct with the name `<Behavior><Method>Request`; for a read, `in:"query"` fields                                                               |
| The output type             | `<Behavior>CollectionResponse` for a list and `<Behavior><Method>Response` for each other method: `job_id`, and `results` with one row for each host, such as `SysctlEntry` or `SysctlMutationResult` |
| The handler                 | one generic handler of the behavior package. It sends the job to one host or to each host of the target, and makes the result rows                                                                    |
| The permission              | `<behavior>:read` or `<behavior>:write`, with `.Permission`                                                                                                                                           |
| The errors                  | 404 for a keyed method when the host does not have the item, from a sentinel of the behavior package                                                                                                  |
| The refusals                | each `.Fails` of the method whose input breaks a validate rule                                                                                                                                        |

The handler keeps the behavior's own checks: the agent checks the input again
with `Method.Check`, and `behavior.Call` checks the input of a call between
behaviors. The endpoint route is the check at the API.

### What the endpoint DSL gains

Only general parts. The endpoint DSL does not learn about hosts, targets or
jobs.

- A group prefix with path fields, such as `Prefix("next/node/{hostname}")`. The
  rule of one path field becomes one key, besides the fields of the prefix.
- A shared path parameter is a path field tagged `param:"Hostname"`. The field
  is a reference to that parameter in the components of the spec, not a
  parameter in place.

A behavior that needs more than these is a sign that the design is wrong. A part
of the endpoint DSL that knows about a host is also a sign that the design is
wrong. Stop and decide it again.

### What the behavior layer loses

The spec writer (`internal/behavior/openapi`), the server runtime
(`internal/behavior/server`) and most of the command runtime
(`internal/behavior/command`). The behavior generator stays. It writes the
definition of the endpoint group, the generated HTTP tests on the fake job
client, and the pages of each behavior. The result table for each host stays:
the behavior runtime prints it through `command.PrintsGroups`, the one printer
that a kind of group adds.

### How we know that the output is correct

The API that sysctl serves must not change: its paths, operationIds, parameters,
schemas, status codes and permissions. A golden file of these, in the form of
`TestJoinedSpec`, holds them. The wording of the spec moves to the wording of
the endpoint layer. For example, a 400 of a behavior says "The request is not
valid." and not "Bad request - validation error.". Thus a byte for byte copy of
the old spec is not the test. It would make the endpoint layer copy the wording
that the change removes.

The generated HTTP tests of sysctl must pass with no change, against the
endpoint routes. These must not change, except for one line:

- `osapi client next node sysctl ... --help`, as sysctl was before its cutover
- the pages of the commands

The line is `--target`: it is a flag of each command, not a global flag of
`next node`.

### The order

Each step is one pull request, with its own specs change.

1. The spec. The endpoint builder makes the spec of each behavior, and
   `internal/behavior/openapi` goes. The endpoint DSL gains the prefix and the
   shared parameter.

2. The routes. The endpoint server serves each behavior, and
   `internal/behavior/server` goes. The generic handler of a behavior,
   `internal/behavior/dispatch`, replaces it. Built: the route and decoder
   writer of the endpoint generator moved to
   `internal/controller/endpoint/gen/routegen`, which the behavior generator
   uses too.

   A write with only a key, such as a delete, has no body in its spec. Its route
   reads no body. Thus its generated tests have no case for a body that is not
   JSON.

3. The commands. The endpoint command runtime makes the behavior commands, with
   the result table as a renderer, and the rest of `internal/behavior/command`
   goes. Built: the command writer is `internal/cli/command/gen/commandgen`. The
   route writer is `internal/controller/endpoint/gen/routegen`. The two read the
   fields of an input with `jsontag.Fields`. The behavior generator writes the
   `gen/cli.go` of each behavior with the command writer. The route writer, the
   behavior generator, `behaviorgen`, the SDK generator and the scaffolds lay
   out a jen group with `internal/controller/endpoint/gen/layout`. The endpoint
   DSL gained an example's doc, `CommandNotes` and the command path of a prefix.
   The endpoint command runtime gives a renderer the trace ID of its call.

   The two generators also share their file writer,
   `internal/cli/command/gen/filegen`. It cleans, writes, groups imports,
   formats and writes the registry of blank imports. They also share their spec
   writer, `gen/specgen`, with one encoding and one reference to the shared
   `ErrorResponse`. A `filegen.Writer` changes nothing on disk until the run
   calls `Flush` at its end. Thus a run that fails or panics part way leaves the
   files of the last run. Before, a panic in jennifer left a `gen/` directory
   empty, and a commit removed its files (osapi#1070).

After step 3, a node domain that moves to a behavior (osapi#731, osapi#838) is
an endpoint group too.

## Not decided

- The rule for the operationIds after osapi#732.

## What this page does not cover

The middleware and the auth model are in [permissions](permissions.md). The
generator of behaviors is in [behaviors](behaviors.md). Why each behavior that
osapi ships operates as it does is in
[built-in behaviors](built-in-behaviors.md).
