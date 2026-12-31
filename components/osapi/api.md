# The API conventions

Each operation of the osapi API obeys the same rules: its status codes, its
error body, the shape of a list, and its name. This page states the rules.
`TestConventions`, in `internal/apicontract`, reads the full spec and fails on
an operation that breaks one.

The CLI has its own page, [The CLI](cli.md). The two pages agree: a CLI command
is one operation, and `--json` prints its answer as it came.

## The status code tells what happened

The verb does not select the status code. The code tells the caller whether the
work is done, and what the body holds:

| Code | It means                                        | The body           |
| ---- | ----------------------------------------------- | ------------------ |
| 200  | The work is done.                               | The result         |
| 201  | The work is done, and a new resource exists.    | The new resource   |
| 202  | The job is sent, and the work is not done.      | The job            |
| 204  | The work is done, and it has nothing to return. | None               |
| 4xx  | The request is not correct, or not permitted.   | `{"error": "..."}` |
| 5xx  | The controller failed, or a backend is not set. | `{"error": "..."}` |

A 201 has a `Location` header. The header names the resource that the request
created, such as `/api/job/7c9e6679-...` after a retry.

### A request that does not wait

A 202 tells the caller that the work is not done yet, and where to read it. An
operation of a behavior answers 202 when its request has `no_wait=true`. The
controller sends the job, and does not wait for the agents
([The job system](job-system.md#a-request-that-does-not-wait)). The health and
each operation on the state of the controller, such as a job or the audit log,
have no `no_wait`.

The behavior generator adds `no_wait`, a boolean query parameter, to each
method, next to the target. `no_wait` is in `reservedInputs` with `hostname` and
`target`, so no input of a behavior can have the name. Its validator,
`one_host`, refuses it when `_all` or a label names more than one host. It
permits `_any`, and `_all` or a label of one host. The 400 starts with the
field. The reason of `refuseManyHosts` names no kind of value: "the target \_all
is 3 hosts, and the field is for one host". The job does not keep the hosts that
a broadcast expects, so `job get` cannot tell that a host did not answer yet.
Each other check of the request runs before the 202, so a refused request makes
no job.

The 202 body is the output of the method with no rows. `.Answers(202, ...)`
gives the 202 the schema of the output, and the method returns
`endpoint.Answer(202)`. Thus the body agrees with the spec, and the SDK
`Collection` reads it with no change:

```json
{ "job_id": "550e8400-e29b-41d4-a716-446655440000", "results": [] }
```

The server sets `Location: /api/job/{job_id}` on the 202, and the generator
declares the header on the 202 of the spec. `.Location` cannot make it, because
it makes `/api/<group>/...`, and only on the success status.

### Node operations and controller operations

An operation under `/api/node/{hostname}` runs on one host or on many hosts. It
answers with the job ID and the result of each host, in `job_id` and `results`.
Thus each node operation that waits answers 200, for each verb:

- A create is not 201. The request can go to many hosts, and an idempotent
  create changes nothing on a host that has the resource already. Each result
  has `changed`.
- A delete is not 204. Each result tells whether the host changed.

A request to one host for an item that the host does not have answers 404. An
example is `user get` for a user that does not exist. The error names the item.
A request to many hosts answers 200, and the result of each host that does not
have the item says so. [Providers](providers.md#the-not-found-rule) tells how a
provider reports an absent item.

An operation of the controller itself, such as an agent, a job, a file or the
audit log, changes one resource:

| The operation                                       | It answers           |
| --------------------------------------------------- | -------------------- |
| A read                                              | 200                  |
| A create                                            | 201, with `Location` |
| A write to a resource that exists already           | 200                  |
| A delete                                            | 204                  |
| An action with only a confirmation, such as `drain` | 204                  |

A create is a POST, and a replace is a PUT. The files show both:

- `POST /api/file/{name}` creates a file. A new name answers 201. A name that
  exists answers before the controller reads the body. When the query has the
  SHA-256 of the stored file, the answer is 200, `changed: false`. Otherwise it
  is 409.
- `PUT /api/file/{name}` replaces a file. It answers 200, and `changed` tells
  whether the content changed. A name that is not there is a 404.

A flag never turns a create into a replace. Thus the CLI has `file upload` for
the POST and `file update` for the PUT, one command for each operation.

## Each error is `{"error": "..."}`

Each 4xx and each 5xx has the same body, `{"error": "..."}`. This includes a
path or query parameter that does not bind. The error handler of the API server,
in `internal/controller/api/server.go`, writes the body for each error that a
route returns. Without it, echo writes `{"message": "..."}`.

A route reads a JSON body of at most 4 MiB, and a form of at most 1 GiB. Thus a
form has room for an uploaded file. A larger body is a 400 that names the limit.
The read stops at the limit, so the rest of the body does not go to memory or to
a temporary file.

A 500 does not give the cause to the caller. The text of an error that no rule
maps can name a bucket or a URL of NATS. Thus a route that returns such an error
answers a fixed message. The message is
`the controller failed: its log has the cause, under the X-Request-Id of the response`.
The log has the error, with the `request_id` of the request. The response gives
the same ID in `X-Request-Id`.

A handler that returns `endpoint.Internal(msg)` gives the caller its `msg`, and
the log gets the cause (osapi#1858). A 500 that the error handler of the API
server writes gives only its status text, `Internal Server Error`. An example is
a panic that the audit middleware recovers.

### The exception: the readiness probe

`GET /api/health/ready` answers 503 with its own body, `ReadyResponse`, when the
controller cannot take traffic. A load balancer reads the 503. The probe needs
no token, so its body does not give the cause. The `error` of the body is a
fixed message, and the controller log has the cause, as the warning
`the controller is not ready` (osapi#1858). This is the only non-2xx answer that
is not an error body.

`GET /api/health/status` is not a probe. It is a report for a person and the
CLI. When a component is not healthy, it answers 200, and its overall status is
`degraded`. A non-2xx answer tells that the request failed, and this request did
not fail.

## A list is `items` and `total_items`

A list of the controller answers with its things in `items`, and their count in
`total_items`. The agents, the pending agents, the audit log, the fact keys, the
files, the stale deployments and the jobs all use this shape. The dead letters
use it too. `total_items` counts the items that match each filter, not only the
page.

A list that a person filters by one word also answers the count of each word.
The CLI and the UI show the same counts:

| List                  | Counts                                                        |
| --------------------- | ------------------------------------------------------------- |
| jobs                  | `status_counts` ([Job system](job-system.md#the-job-list))    |
| the audit log         | `writes`, `reads` and `result_counts` ([Audit](audit.md))     |
| the admission records | `state_counts` ([Admission](admission.md#the-api))            |
| the reconcilers       | `status_counts` ([Reconcilers](reconcilers.md#the-framework)) |

A list that pages by a cursor answers with `items` and `next`, and has no
`total_items`. A total reads the whole list, and the cursor is there so that a
request does not read it all. The request takes `after` and `limit`. `next` is
the `after` of the page that follows, and it is empty on the last page. The
export of the audit log, `GET /api/audit/export`, is this list
([audit](audit.md#an-export-reads-one-page)). So are the timeline
([timeline](timeline.md#the-api)), the timeline of a reconciler
([reconcilers](reconcilers.md#the-timeline-of-a-reconciler)) and the timeline of
the controllers and the NATS servers
([observability](observability.md#the-timeline-of-a-controller-and-of-nats)). On
these three, `next` has the time of the last item of the page, in unix
nanoseconds. The timeline adds a dot and a sequence of the audit log
([timeline](timeline.md#the-api)). A page does not end between two items with
the same time. The `.Pages("after", "next")` option of the endpoint DSL makes a
method a cursor list, and `TestConventions` accepts `next` in place of
`total_items` (osapi-io/osapi#1861).

A node operation answers `results`, which is not a list of things. It is the
answer of each host. Each host cuts the answer of a `list` to its `limit`, and
each row of a cut list has `truncated` ([a list](behaviors.md#a-list)). The
catalog, `GET /api/catalog`, is one document, not a list of things, as the
health is. `TestConventions` does not ask them for `items`.

## A read is a GET

A read is a GET, with its input in the path and the query. A read never has a
body. `GET /api/node/{hostname}/file/status?path=...` was a POST with a body.

A list in the query is the parameter one time for each item, such as
`?components=nats&components=agent` of `install get`. The server reads each
item, and the CLI and the SDK send each (osapi-io/osapi#2264).

## Names

- **operationId** is Pascal case, such as `GetJobs` or `DeleteAgent`. The UI
  client gets its function names from it. The Go SDK gets its names from the
  `x-osapi-method` extension. The endpoint DSL makes this name when a method
  does not set one. `osapi dsl endpoint validate` refuses a name that starts
  with a small letter.
- **Response schemas of a node operation** use the names that the behavior DSL
  gives: `...CollectionResponse` for a list, `...GetResponse`,
  `...CreateResponse`, `...UpdateResponse` and `...DeleteResponse`. A
  hand-written node group gets these names when it moves to a behavior. Until
  then, some hand-written groups use other names, such as `...ListResponse` and
  `...MutationResponse`.

## Each error says why

An error answer is `ErrorResponse`:
`{"error": "<message>", "reason": "<word>"}`. The HTTP status is the class of
the problem. `reason` is the cause, a word that a program branches on. `error`
is the message for a person, and its words can change between releases. The
schema lists each reason, with what it means:

| `reason`               | Status | Means                                                                      |
| ---------------------- | ------ | -------------------------------------------------------------------------- |
| `invalid_request`      | 400    | the request breaks a rule, such as a missing field, or the host refuses it |
| `unauthorized`         | 401    | no token, or a token that is not valid                                     |
| `forbidden`            | 403    | the token does not have the permission                                     |
| `not_found`            | 404    | the host or osapi does not have what the request names                     |
| `not_managed`          | 409    | the item is there, but osapi did not deploy it, so it does not change it   |
| `not_installed`        | 409    | the host does not have a program that the request needs                    |
| `conflict`             | 409    | the state of the item blocks the request                                   |
| `unavailable`          | 503    | a part that osapi depends on is down, such as NATS                         |
| `job_store_full`       | 503    | the job store is at its max_bytes and has no finished job to remove        |
| `insufficient_storage` | 507    | a store of the controller is at its max_bytes, such as the Object Store    |
| `server_error`         | 500    | the controller failed; its log has the cause                               |

The generated routes take the reason from the error that the method maps
(`endpoint.NotFound`, `.Conflict(...).Because(types.ReasonNotManaged)`). The
token check gives `unauthorized` or `forbidden`, and the error handler of the
API takes the reason from the status. The agent already names the cause of a
failed job (`internal/job/errors.go`), and the reason carries it to the caller.
`endpoint.ErrorSchema` makes the schema from the `Values()` of `types.Reason`
and `endpoint.ReasonDocs`, so the enum has each reason in order, with what it
means. A test fails when a reason has no text in `endpoint.ReasonDocs`. A reason
is the type `types.Reason`, and `Because` takes one. Go converts an untyped
string literal to the type. Thus `endpoint validate` checks each error that a
method maps, under the rule `reason`, and refuses a reason that `Valid()` of
`types.Reason` refuses.

Two answers changed with the reason. A not found on a method with no key, such
as a create whose object is not in the Object Store, was a 500. Not managed and
not installed were a 404 that said "not found". The `ErrorResponse` before it
had an integer `code`, which repeated the status, and almost nothing set it.

## The test

`TestConventions` checks the full spec, `internal/controller/api/gen/api.yaml`.
It fails when:

- an operationId starts with a small letter
- an operation outside `/api/node/{hostname}` answers 202
- a 201 or a 202 has no `Location` header
- a 4xx or a 5xx is not `ErrorResponse`, except the readiness probe
- a delete of the controller does not answer 204
- a list of the controller does not answer `items` and `total_items`

Its first run, on `main` before these changes, found 30 failures.

## Changed on 17 November 2026

The audit made these changes, and kept no old forms, because nothing outside
osapi used them:

| Was                                                                    | Now                                       |
| ---------------------------------------------------------------------- | ----------------------------------------- |
| `getAgents`, `removeAgent`, and 7 more camel-case IDs                  | `GetAgents`, `DeleteAgent`, and so on     |
| `agents` and `total`, `files` and `total`, `stale` and `total`, `keys` | `items` and `total_items`                 |
| 202 on 13 node writes                                                  | 200                                       |
| 201 without `Location`                                                 | 201 with `Location`                       |
| A file upload of an existing name: 201                                 | 200                                       |
| `POST /api/file?force=true`, and `file upload --force`                 | `PUT /api/file/{name}`, and `file update` |
| `DELETE /api/file/{name}`: 200, `{"deleted": true}`                    | 204                                       |
| Agent delete, accept, reject, drain, undrain: 200, a message           | 204                                       |
| `POST /api/node/{hostname}/file/status` with a body                    | `GET ...?path=`                           |
| A parameter that does not bind: `{"message": "..."}`                   | `{"error": "..."}`                        |
| `GET /api/health/status` degraded: 503                                 | 200, `degraded`                           |
