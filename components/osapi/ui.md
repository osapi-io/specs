# The embedded UI

osapi ships a React single-page application inside the controller binary. There
is no separate deployment, no second process and no additional port. The build
puts the assets into the Go binary through `//go:embed`. The controller serves
them from the same host and port as the REST API.

`ui/embed.go` embeds `dist*`: `ui/dist`, the build of the UI, and
`ui/dist.keep`, an empty file in git. Thus `go build` and `go test` operate in a
new checkout with no build of the UI (osapi-io/osapi#2180). `ui/dist.keep` is
next to `ui/dist`, not in it, because Vite empties `ui/dist` at each build. A
binary with no build of the UI answers each path of the UI with 404 and a page.
The page says that the build has no UI and says to run `just build`.

```yaml
controller:
  ui:
    enabled: true # default
```

If you set it to false, the controller does not register the SPA handler. It
serves only the REST API. This is the only UI setting that an operator changes.

## Its API client is generated from the same specification as the Go SDK

Nobody writes the client by hand, and there is no second specification. `orval`
generates it from the combined OpenAPI file. The Go SDK comes from the same
file. Thus **an endpoint that you add to a domain goes to the two clients**, and
nobody writes TypeScript for it.

A fetch mutator changes the generated client for the browser. It attaches the
bearer token.

`orval` reads the combined file where `just generate` writes it, in
`internal/controller/api/gen/`. It empties `ui/src/sdk/gen/` before it writes.
Thus the client of an endpoint or a tag that the spec no longer has is deleted.
A page that still imports it fails the type check. Before this, `orval` left the
old files. The configure page imported three clients whose tags had changed
names, and it used code from an older `orval` (osapi#784).

`just react-generate-check` writes the client again and compares it with the
committed files. If a file is different, the check fails and tells you to run
`just react-generate`. `just test` and CI run it with the quick checks.
`go generate` does not run `orval`. Thus, before this check, a bump of `orval`
that changes its output went to main with the old client two times (osapi#686,
osapi#1150). Now the pull request of the bump fails until somebody regenerates
the client.

## The four kinds of component

Two answers separate the kinds: **what each one knows, and if it renders**. The
name does not separate them. Put a new file where those two answers put it.

| Kind             | Knows                           | Lives in                    |
| ---------------- | ------------------------------- | --------------------------- |
| primitive        | no osapi resource               | `ui/src/components/ui/`     |
| domain component | exactly one osapi resource      | `ui/src/components/domain/` |
| layout           | none; it holds page chrome      | `ui/src/components/layout/` |
| hook             | a resource, and renders nothing | `ui/src/hooks/`             |

The shared components that each page uses for the same thing:

| Thing                      | Component                                                            |
| -------------------------- | -------------------------------------------------------------------- |
| a card                     | `components/ui/card.tsx`                                             |
| a tile that opens a page   | `StatCard` with `to`, in `components/ui/stat-card.tsx`               |
| a table                    | `components/ui/data-table.tsx`: CLI headers, and "None." if empty    |
| tabs                       | `components/ui/tabs.tsx`: a bar under the active tab, and a count    |
| a chip                     | `components/ui/chip.tsx`; `LabelTag` is a chip                       |
| a host                     | `Host` in `components/domain/host.tsx`, with `useHostnames`          |
| the JSON of a resource     | `components/ui/raw-json.tsx`, read only, with copy                   |
| a question before a change | `components/ui/confirm-modal.tsx`                                    |
| an icon-only button        | `IconButton`, with its `label`                                       |
| a status                   | `Badge`, `HealthDot` and `Text`, with `useStatus`                    |
| a page that loads          | `components/ui/spinner.tsx`                                          |
| a page without its perm    | `components/layout/permission-denied.tsx`                            |
| an empty page              | `components/ui/empty-state.tsx`                                      |
| an error                   | `components/ui/error-banner.tsx`                                     |
| key-value pairs            | `components/ui/kv-list.tsx`: the values line up, as `PrintKV`        |
| a count                    | `components/ui/count.tsx`, with the count tones of the catalog       |
| a result's summary line    | `components/domain/result-summary.tsx`                               |
| a job                      | `JobView` in `components/domain/job-detail.tsx`, as `job get`        |
| a time, age or duration    | `lib/format.ts`                                                      |
| a pick from a list         | `Picker` in `components/ui/popover.tsx`, with a hook for the list    |
| a list of words            | `components/ui/tag-input.tsx`                                        |
| a read, write or action    | `KindMark` in `components/domain/method-kind.tsx`                    |
| a text field               | `Input`, with an `icon`, and `Textarea` in `components/ui/input.tsx` |
| a checkbox                 | `components/ui/checkbox.tsx`                                         |
| a load for a form          | `hooks/use-load.ts`, under each resource hook such as `useObjects`   |

A table header is in capitals and gray. A page uses these, not a raw `<button>`,
`<input>` or `<textarea>`. A picker of a resource gives `Picker` only its
options. The trigger, the keyboard, the loading state and the empty list,
`None.`, are the same in each.

A hook that loads choices for a form builds on `useLoad`. `useLoad` keeps the
value as it was when the load fails. Thus a picker stays empty and the form
still works. A page that must show a failure, such as Admission, keeps its own
error state. A result card counts its summary line from its per-host `results`,
so a card never shows a status that it did not count. A panel inside a card has
the `surface` token, not a hex value.

**A value has the format that the CLI gives it.** `lib/format.ts` has the
formatters of `internal/cli/ui.go` in TypeScript:

- `formatTime` prints `2006-01-02 15:04:05` in local time
- `formatAge` prints `3d 4h`
- `formatDurationMs` rounds as `FormatDuration` does and prints `3m4s`
- `formatBytes` prints `5.2 KB`

A page does not call `toLocaleString` or write a formatter of its own. A field
has the name that the CLI gives it, such as `Machine ID`. A page lists the
fields in the order of the CLI command for the same resource. Two counts of the
same things are two columns in the CLI and one cell on a page, such as `2/3`. An
example is the hosts of a job that are done, and the hosts that it expects. A
field with `render:"time"` shows the time, and a field with `render:"age"` shows
the age, as the CLI prints them. The tooltip of each shows the other one, and
the time zone. Thus the Audit and Jobs pages keep the time, and the Events page
shows an age.

A result's summary line is `2 hosts: 1 ok, 1 skipped`, then the whole job ID in
gray, as the CLI prints it. A job ID is never cut. The status of a host is the
generated `RowStatus` (`ok`, `failed`, `skipped` or `timeout`), not a union that
a page writes.

A host that did not answer is `timeout`, with a clock icon and its own count. It
is not `failed`, because nobody knows if the operation ran. The CLI still counts
it as `failed` (osapi-io/osapi#1338).

**A result links its job and its trace.** On the Plans page, each step that ran
shows a line under its card. The line has the job and the trace of its call,
whole, each with a copy button (`RunLinks` in
`components/domain/run-links.tsx`). A click on the job opens `/jobs/<id>`, the
page of that job. A click on the trace opens `/admin/traces/<id>`.

The trace comes from the `traceresponse` header of the answer. The controller
sets this header on each answer. The CLI reads it for its trace line
(`lib/trace.ts`). A step that failed keeps its trace too. The links are
`IdBadge`s, with no underline.

**The Audit page shows the changes first.** The list hides the reads at first.
The UI's own polling reads fill the log, and an operator looks for a change. A
box shows the reads. The filters are the user, text of the operation or the
path, and the status, and the controller applies them to the whole log.
`/admin/audit?id=<id>` opens one entry, as the Events page links a `system`
event.

The columns are the time, the user, the method, the operation, the status and
the duration. The operation column shows the path when the entry has no
operation ID. A click on an entry opens it in full, with these parts:

- the user
- the roles
- the source IP
- the operation
- the path
- the status
- the duration
- the request with each secret replaced
- the links to its job and its trace (`RunLinks`)

**The Secrets page writes a value and never shows one.** It is at
`/admin/secrets`, and its link in the Admin menu shows under
`canCall("GetSecretVaults")`. A picker selects a vault. A table lists its keys
with the columns of `osapi client secret list`: the key, the version, when it
changed and who changed it. A form writes a value to a new key or to a key of
the table, under `canCall("PutSecret")`.

Its value field is a password field, and it is empty again after each write.
Each row has a delete button under `canCall("DeleteSecret")`. The page calls no
method that answers a value. Only `osapi client secret reveal`, with
`secret:reveal`, gives one. Thus the page has no value to show.

Thus:

- Markup with one resource is a domain component.
- A resource with no markup is a hook.
- Markup with no resource is a primitive. If it is page chrome, it is a layout.

The knowledge column cannot separate a primitive from a layout, because neither
knows a resource. A primitive can be used again in any location. A layout exists
to put pages in position.

The file extension enforces the hook rule. Each file in `ui/src/hooks/` is
`.ts`, not `.tsx`. Thus a hook **cannot** contain markup.

## Authentication, and the difference to know

The UI uses the same JWT as the rest of osapi. A token comes from
`osapi controller token generate`. You paste it into the sign-in page, or you
give it through the environment. The UI sends it as a bearer header on each
request.

**The UI decodes that token, but it does not verify it.** It reads the roles
claim to decide what to show. The server verifies the token on each request.

A contributor who reads only the client can think that the decode is a check. It
is not a check. When the UI hides something, that does not protect it.

The sign-in page refuses two kinds of token before it keeps one.
`checkTokenFormat` in `ui/src/lib/token-format.ts` refuses a token that has
whitespace, a character outside base64url, or a number of parts that is not
three. The page does not remove the bad character. A token that the terminal
wrapped gets a space at the line break, and `atob` ignores that space. The
server does not ignore it, and it returns 401 to each request. Thus the page
tells the person to copy the token again.

Then the page sends one request, `GET /api/health/status`, with the new token. A
401 means that the server refused the token, for example because a different
signing key made it. The page shows the reason from the server and does not keep
the token. Any other status means that the server accepted the token, and the
page keeps it. This is the verification of the server, not of the UI. The server
still checks each request after sign-in.

A token in `localStorage` from an earlier session gets no check. The server
checks it at the first request. **A 401 after sign-in signs out.** `apiFetch` in
`ui/src/sdk/fetch.ts` sees each answer. When a request that sent a token gets
401, it removes the token, and the sign-in page says
`Your session expired. Sign in again.` A 403 does not sign out, because it
refuses one operation and not the token. Before, a token that expired gave each
page the error `Invalid token`, and the person had to find Sign out.

The sign-in page needs no catalog. `SessionProvider` (`ui/src/lib/session.tsx`)
keeps the token, and `useSession()` reads it. After sign-in, the UI loads the
catalog, and only then shows a page ([the catalog](#the-catalog)).

The permission model of the UI is the model of osapi. The roles claim uses the
permissions and the six built-in roles that the API checks.
[Permissions](permissions.md) describes them. The UI does not keep its own list.

The catalog has each permission, and each built-in role in order with its
description and its permissions, from `AllPermissions`, `Roles`,
`RoleDescription` and `RolePermissions` in `internal/authtoken`. `AuthProvider`
(`ui/src/lib/auth.tsx`) is inside the catalog. It finds the role of the token,
or of the role switch, in the roles of the catalog. A role that the catalog does
not have gets the last role, which has the least. The role switch and the Roles
page show the roles of the catalog.

The `Permission` type of the UI is the `Permission` enum of the spec. Thus
TypeScript fails the build on a permission that the controller does not have. A
hand copy came before the generated list, and it was out of date. It had
`cron:*`, `hostname:*` and `group:*`, which no token has. It did not have
`schedule:*` (osapi-io/osapi#749). The published site also tells what each role
permits for an *operator*, because a person who configures a role looks there.

A page, its link in the Admin menu and each control that writes check the API
operation that they call, not a permission. `useAuth().canCall("GetAdmissions")`
reads the permission of the operation from the operations of the catalog. The
type of the argument is the `OperationID` enum of the spec. Thus TypeScript
fails the build on an operation that the API does not have. An operation that
the catalog does not have is refused. Thus a link and its page cannot disagree.

Before, the Admin menu showed each link to a role with `audit:read`, and each
page typed its own permission. An auditor saw Admission, and the page refused it
(osapi-io/osapi#1232). `ui/src/lib/can-call.test.ts` fails on a permission typed
into `can("...")`. Roles calls no API, so each role sees it.

The UI also reads the targets claim, the target scope of the token.
`jwtClaimStrings` in `ui/src/lib/jwt.ts` reads the roles and the targets. The
Roles page shows the targets, or "each host" for a token without a scope. The
detail of an audit entry shows the scope that the entry records. The UI does not
hide a host outside the scope. The controller refuses a request to it with 403.
[Permissions](permissions.md#a-tokens-target-scope) tells the rule.

## The catalog

The UI gets its metadata from one operation of the controller,
`GET /api/catalog` (`osapi client catalog get`), through the generated client.
The `catalog` endpoint group builds it on each request from the registries of
the controller ([Endpoints](endpoints.md#the-inventory)). The catalog has:

- each behavior that the API serves, and each internal behavior.
- each area of `area.All`, in order, with its label.
- each permission, and each built-in role in order, with its description and its
  permissions.
- the permission of each operation that needs one, by its operationId, from
  `authtoken.Operations`.
- the tones of the status words and of the counts, from `StatusTones` and
  `CountTones` of the CLI ([color](#color-one-palette-with-the-cli)).
- the host families, the platforms that gohai names.

Each behavior has:

- its name, its title from its definition, such as "Package updates", its area,
  its doc and its parent, such as `user` for `sshkey`.
- the platforms of its providers, such as `debian` and `linux`.
- the behaviors that it calls, `uses`, and the behaviors that call it,
  `used_by`, and its chain, as `osapi dsl chain list` prints it.
- its methods.

Each method has:

- its kind: `read`, `write` or `action`. The kind is the verb of the permission
  of the method: `read`, `write`, or a verb of an action (`execute`, `shell` or
  `exec`).
- its doc and its long doc.
- the HTTP method and the path of its route, `http_method` and `path`, and its
  permission. An internal behavior has no route and no permission.
- the platforms that it runs on: the platforms that its `On` limits it to, else
  each platform of the behavior.
- its input and output types, with their fields, as `osapi dsl behavior get`
  shows them: `UpdateInput { interface_name*, servers }`.
- the fields of its input. Each field has these properties:
  - its place in the request (the path, the query or the body)
  - its kind
  - its doc
  - whether it is required
  - the values of its enum, from a closed set or a `oneof` rule
  - whether it is a secret
- the fields of the rows that it answers, as the CLI's output reads them:
  - the label
  - the `render` tag
  - the `prefix`
  - the `none` text
  - the `decimals` of a float
  - the fields of an object or of a list of objects
- its calls: the calls that its examples make to other behaviors, under the call
  that made them, each one time. `behaviortest.Chains` runs each example on a
  fake host and records the calls, as `osapi dsl chain get` does. It takes
  approximately 20 ms for each request.
- its examples, with their input and output. A secret of an input is
  `[redacted]`.

The spec has the types of the catalog, so `orval` generates them, and
`ui/src/lib/catalog.ts` uses them. The `Permission` and the `OperationID` types
are enums of the spec, from the `Values()` of each type
([Endpoints](endpoints.md#the-definition)). `types.Permission` has the generated
list of the permissions, and `OperationID` reads the registries.

`CatalogProvider` (`ui/src/lib/catalog-provider.tsx`) loads the catalog one time
after sign-in. Until it has the catalog, it shows the top bar with the logo and
Sign out, and a spinner under it, and no page. Thus a reload does not show a
blank window. When the load fails, it shows the reason, with Retry and Sign out.
Each page reads the catalog only through `useCatalog()` in
`ui/src/hooks/use-catalog.ts`, and `useStatus()` gives the colors of a status
word from its tones. `ui/src/lib/catalog-index.ts` indexes the catalog:

- the behaviors by name
- the sections of the Behaviors page by area
- the definition of each step that a plan can run
- the roles
- the permission of each operation

The controller builds the catalog on each request. The call tree of each
behavior comes from a run of its examples on a fake host. That run is the
expensive part, so the controller keeps the behaviors and runs the examples
again only when the registry changed. The examples run with no span and no
metric, because they run on no host. Thus a behavior that an extension adds at
run time (osapi-io/osapi#1064) is in the next catalog. No file of the UI holds a
copy, so no test checks that a file is current. Until osapi-io/osapi#1256 Go
wrote four TypeScript files beside the spec, and a Go test failed on each when
it was stale:

| File                            | Generator                           |
| ------------------------------- | ----------------------------------- |
| `ui/src/lib/catalog.gen.ts`     | `internal/behavior/uicatalog/gen`   |
| `ui/src/lib/permissions.gen.ts` | `internal/authtoken/gen`            |
| `ui/src/lib/operations.gen.ts`  | `internal/authtoken/gen/operations` |
| `ui/src/lib/status.gen.ts`      | `internal/cli/gen`                  |

Each was a second channel beside the spec, which the build fixed. The catalog
was also most of the size of the UI, so the pages that read it loaded it on the
first visit.

Each test of the UI that needs a catalog uses `ui/src/test/catalog.ts`, a small
catalog in the shape that the controller answers.

Before osapi-io/osapi#1197 the generator was `internal/behavior/uiblocks`. It
wrote `blocks.gen.ts`, with a block of the Configure page for each method: the
form, the route, the permission and the columns. It did not write the kind, the
platforms, the chain or the examples. Thus the page showed a method as a verb
only, such as "Update". It did not show what the method changes, the permission
that it needs, the platforms that it runs on, or the behaviors that it calls.

## The Behaviors page

`/behaviors` lists the behaviors by area, in the order of the areas of the
catalog. An area with no behavior, such as `fleet`, has no section. The three
levels look different:

- An area is a section heading.
- A behavior is a row: its title, its name, its doc, the behaviors that it
  calls, and a mark for each method. The mark is `R` for a read, `W` for a write
  and `A` for an action. A behavior with a parent is after its parent, with an
  arrow, so "User SSH key" is after "User".
- A method is on the page of its behavior only.

The marks use colors of the logo, not the status colors. A read is gray, a write
is the blue of the logo, and an action is magenta. A write is not a warning. A
mark is `text-small` and has its kind as a tooltip. A legend above the list
tells the three, on the Behaviors page and on the Plans page.

A mark is faint when the role of the viewer does not have the permission of the
method. A behavior whose methods the role cannot run has a lock. The filter
matches each word of the query in the title, the name, the doc or a method of a
behavior. Thus `dns update` and `dns.update` both find DNS. The internal
behaviors are last, in their own section, because a plan cannot run them.

`/behaviors/<name>` is the page of a behavior, as `osapi dsl behavior get` and
`osapi dsl chain get` print it. It shows the area, the parent, the platforms,
the behaviors that the behavior calls and that call it, and each method in a
card. The card of a method has:

- its kind
- its doc
- its input and output types
- its route
- its permission, with whether the role of the viewer has it
- its platforms
- a disruption, when the method has one
- its chain as a tree
- its examples

**Add to plan** adds the method to the plan as a step. It is disabled when the
role does not have the permission. A link such as `/behaviors/dns#update` opens
the page at the card of the method. Each call of a chain links to the page of
its behavior.

## Plans

`/plans/new` is the composer. A plan is a list of steps that run in order. A
step has the shape of a step of a workflow file ([Workflows](workflows.md)). It
has these fields:

- `run`, the method as `behavior.method`, such as `dns.update`
- `target`
- `with`, the input of the method

`ui/src/lib/plan.ts` has the model, as pure functions that `bun test` checks.
`PlanProvider` keeps the plan while the person moves between pages. Thus a
method that a person adds from the page of its behavior is a step on the Plans
page.

The list at the left has each area, then each behavior of the area, then the
methods of the behavior. A click on a behavior opens it; a click on a method
adds a step. A filter opens each behavior that matches. A method that the role
cannot run is disabled and has a lock. The list stays in view as the plan grows,
and scrolls on its own when it is taller than the window.

The card of a step has its place in the plan, and the title of its behavior and
its method, such as "DNS · Update". It also has the input and output types of
the method, the behaviors that the method calls, its kind and its status. A step
can move up and down. The form of a step comes from the input of its method:

- A field with the values of an enum is a select.
- A list is a field of tags. Enter, a comma or a space adds a tag.
- A flag is a checkbox, and an object is JSON.
- A string that the input tags `form:"text"`, such as the content of a file or
  of a unit, is a text area of several lines. A one-line field drops the line
  breaks of a file, and systemd then refuses the unit.
- A secret field takes a reference, `secret://<vault>/<key>`, from a picker
  beside it, as a text field takes a `@fact.` reference. The picker lists each
  key of each vault, grouped by vault, from `GET /api/secret` and
  `GET /api/secret/{vault}`. It shows only when the role may call both. A value
  that is not a reference is a password field. A reference shows as text,
  because it is not a secret. A map of secrets, such as the `env` of
  `docker.create`, is JSON, as each object is.
- Another field takes text or a `@fact.` reference.
- The doc of each field stays under the field, so it does not go when a person
  types.

A new read starts with the target `_all`. A new write or action has no target.
The card asks for the hosts, and the step is pending, until it has a target. Run
does not run a pending step. Before osapi-io/osapi#1166 each new block of the
Configure page started with `_all`, also a reboot or a delete. Thus a person who
applied with no look changed each host.

Above the steps, a preflight shows what the plan needs:

- each permission of its steps, and whether the role of the viewer has it. The
  controller makes the same check on each call.

- each host of a target where a method does not run. The preflight reads the
  platform of a host from `os_info.family` of the agent list. The agent reports
  there the family that it picks providers by, from gohai's `family.Detect`
  (osapi#1224).

  The catalog gives each method `runs_on`. It lists the host platforms that the
  method runs on, from `Behavior.RunsOnHost`, the rule that the agent itself
  calls. It also has `*` for a Linux host whose platform gohai has no family
  for. A platform that is not one of the host families of the catalog is such a
  host. The UI does not copy the rule (osapi#1235).

- the count of steps that wait for input or a target.

The preflight refuses nothing. **Run** runs each step that can run, in order,
and continues after a step fails. Each step that ran shows its job and its
trace, its result, and the chain of calls of its job on each host. The bar with
Run is pinned to the bottom of the window. After a run, the bar says what the
run did, and has Clear, to start over, and Run again.

The bar counts each host of each step that ran, as the summary of the CLI does,
such as `3 ran: 3 hosts: 3 ok`. A step that ran can still have a host that
failed. A step whose call failed, such as a refusal of the controller, is a step
that failed to run. The bar says so, such as
`2 ran: 1 host: 1 ok; 1 failed to run` (osapi#1966).

**Export YAML** shows the plan as a workflow file, read only, with a button that
copies it. A step with no target has a comment in place of its target. A plan
holds only references: a secret field keeps its reference, and a value is
`<secret>`, also each value of a map of secrets. The UI does not save a plan.
Save comes with workflow files. Before osapi-io/osapi#1197 the Configure page
had saved stacks, which were mock data behind a flag, and a Save that wrote to
the console.

The Object Store area of the list has four steps that run on the controller:
`objectstore.list`, `objectstore.upload`, `objectstore.delete` and
`objectstore.stale`. They are not behaviors, so they are not on the Behaviors
page. They take no target. Each names the operation that it calls in
`catalog-index.ts`, and its permission comes from the operations of the catalog.
TypeScript fails the build on an operation that the spec does not have. A step
whose operation the catalog does not have is not in the list. A workflow cannot
run them yet, so the YAML has them as a comment. The audit log is not in the
list. The Audit page, at `/admin/audit`, lists, opens and exports the entries.

A step is refused when it has no permission. `permitted` in
`ui/src/lib/permissions.ts` allows a permission only when the role has it, and a
role has only the permissions of the catalog. Before osapi-io/osapi#1161 the
panel of the Configure page enabled a block that had no permission. Command exec
and ping had no entry, so a role that cannot run a command saw both enabled.

The result of a method groups its rows by host and shows each field of the
output by its label (`GenericRowsResult` in `result-card.tsx`). It formats a
value by its `render` tag, as the CLI does:

- bytes as a size, such as 1.9 GB
- a time in the one format
- an age, such as `3d`
- a flag as yes or no

An object is one line, such as `total 1.9 GB, free 843.7 MB, used 253.2 MB`. A
list of objects, such as the disks of a host, is one line for each item under
the row. A host whose one row is only a list counts the items: `4 disks`.

No behavior has a card of its own. Thus a new method gets its step, and a
changed input or output changes its step, with no change to the UI. Before
osapi-io/osapi#1027 the blocks of disk, memory and status had hand-written
cards. Before osapi-io/osapi#1007 each behavior block had a hand-written form,
call and card. The cards of packages and services read the nested lists of the
hand-written domains. Those domains became behaviors, and the cards showed "0
packages" on each row (osapi-io/osapi#972, #1018). A click-through in the lab
found them, which a type check of the UI does not
([AGENTS.md](../../AGENTS.md#use-the-lab)).

A float has the `decimals` of its column, such as `0.00` for a packet loss. The
`prefix` of the column goes in front of a value. A field with no value shows the
`none` text of its column. No value is an absent field, null, an empty string or
list, or the zero `time.Time`. A row that has only `none` texts is a row. A
skipped host shows why, as the CLI does under Details.

Some behavior of a request is not clear from the code:

- The request keeps `@` and `:` in a path key. The controller reads a path key
  as the client sends it. Thus an escaped `@fact.` reference does not resolve,
  and the controller refuses it.
- A flag goes in the request only after a person sets it. Thus a flag that
  nobody touched keeps the default of the API.
- A refusal (a status of 400 or more) puts the step in its error state, with the
  `error` and the `reason` of the answer.

`JobView` shows the chain of calls of a job, as `osapi client job get` does. For
each host that answered with steps, its Chain section shows each call as
`behavior.method`, under the call that made it. Each call has `changed`, the
error of a call that failed, and its duration. A job that has `chain` lines and
no steps shows the lines. The Jobs page and the job panel of a step's result
both use `JobView`. Under the result of a step, `JobChain` shows the same tree
with no click. Before osapi-io/osapi#1162 the UI did not show the steps that the
job API returns.

## The design system

The rules of this section apply to each page. A page that needs a thing that is
not here adds it here first. `ui/src/index.css` holds the tokens of the type
scale and of the colors, and a page uses only the tokens.

### The type scale

| Token             | Size | Weight   | For                                       |
| ----------------- | ---- | -------- | ----------------------------------------- |
| `text-title`      | 28px | semibold | the title of the page, one on each page   |
| `text-section`    | 18px | semibold | a section heading, `SectionLabel`         |
| `text-card-title` | 16px | semibold | the title of a card or of a modal         |
| `text-body`       | 14px | normal   | text, and the cells of a table            |
| `text-small`      | 12px | normal   | labels, table headers, details and badges |
| `text-code`       | 13px | normal   | monospace: IDs, keys and code blocks      |

No text is smaller than 12px. Each token is a `--text-*` variable in the
`@theme` block, with its line height and its weight. Tailwind makes the class
`text-section` from `--text-section`. `ui/src/lib/type-scale.test.ts` reads each
`.tsx` file under `src` and fails on a size class that is not a token, such as
`text-xs`, `text-sm` or `text-[10px]`. Thus a page cannot add a size.

A size token never has the name of a color token. Tailwind compiles
`text-<name>` to a color when `--color-<name>` exists, and gives it no size.
`--color-card` is the background of a card, so `text-card` is black text on the
black card, and the token of a card title is `text-card-title`. The type-scale
test also fails on a `--text-*` token whose name is a `--color-*` token.

Before this scale, the text was 12px, a section heading 14px, and a detail or a
mark 10px. On 20 December 2026 the dashboard of the lab had 210 text elements at
12px and 32 at 10px. The owner found the text and the headings too small.

### What a control looks like at rest

A person sees at rest what a click does. A hover only confirms it.

| Thing                              | At rest                                              | On hover and focus                        |
| ---------------------------------- | ---------------------------------------------------- | ----------------------------------------- |
| a tile or a card that opens a page | a border, and an arrow at the top right              | a pointer, a lighter border, a focus ring |
| a text link                        | the link color, the cyan of the logo                 | an underline                              |
| a row that opens or expands        | a chevron at the right; it turns down on an open row | a background, a focus ring                |
| tabs                               | a bar under the active tab, and a count on each tab  | the text color                            |
| a button                           | a filled or an outlined shape with a label           | a lighter fill                            |
| an icon-only button                | the icon, and its label as a tooltip                 | a background                              |
| a change that cannot be undone     | red text or a red outline                            | it asks first                             |
| a disabled control                 | 50% opacity, and a tooltip that tells why            | no pointer                                |
| a chip that filters                | filled                                               | a pointer                                 |
| a static value, card or chip       | no link color; a chip has an outline only            | no change                                 |

A static `Card` has no hover. Before, each card got a lighter border on hover.
Thus the Failed jobs and Dead letters tiles looked the same as the Agents tile.
They were links and it was not, but only a hover showed it.

Text that is not a link does not use the link color. A section heading can be
cyan ([Color](#color-one-palette-with-the-cli)), but it is a heading, with a bar
at its left.

### The keyboard and a screen reader

The shared components do this, so a page does not:

- `DataTable`: a row that opens or expands is a focus stop. Enter and Space act
  as a click, and an expanding row has `aria-expanded`. A row has no buttons, so
  each row has one height. The actions of a resource are on its page. A table
  that is wider than the window scrolls in its card.
- `Modal`: it has the role `dialog`, `aria-modal`, and its title as its label.
  Esc closes it. The focus stays in it while it is open, and goes back to the
  control that opened it.
- `IconButton`: `label` is a required property. It is the tooltip and the
  `aria-label`. Thus TypeScript fails the build on an icon-only button with no
  label.
- `HealthDot`: it has its status word as text for a screen reader. Thus the
  color is not the only sign of a status.
- The Admin menu opens with Enter, moves with the arrow keys, and closes with
  Esc.

### A question before a change

A button that changes the fleet asks first, in `ConfirmModal`: a delete, a
reject, a revoke, a drain, a pause and a run. The modal names the resource and
tells what the change does. A Resume and an Undrain do not ask, because each
undoes the change before it. An Admit does not ask, because its fingerprint
field is its check. A delete, a reject and a revoke have the red button and a
trash icon. The other actions have the primary button.

The CLI does not ask. A person types a command for one resource, but a click can
hit the wrong row. Before, the Admission page asked with a second click, the
Secrets and Jobs pages with a modal, and the Reconcilers page did not ask.

### An error keeps the data

`usePolling` keeps the last answer when a call fails. A page shows that answer
under an `ErrorBanner`, which has Retry and the time of the last answer. Retry
calls `refresh` of the poll. A page shows only the banner when it has no answer
yet. Before, the Dashboard, the Jobs page and the Audit page hid their data on
an error, so one failed poll made the page empty.

### A host has its hostname

The UI calls a computer a host, as a target and a result do. The agent is the
osapi process on the host, with its version, its state and a drain. `Machine ID`
is the name of a field.

`Host` shows a machine ID as the hostname of its host, with the machine ID in
its tooltip and a copy button. `useHostnames` makes the map from the agents
(`GET /api/agent`) and the admission records (`GET /api/admission`), each under
`canCall`. It reads the two lists one time for each page, and again each minute.
A machine ID that the map does not have shows as the ID. The Jobs, Reconcilers,
Events and Admission pages use it.

### A filter is in the URL

Each filter of a list is a parameter of the URL of the page, such as
`/jobs?status=failed` or `/events?kind=agent&host=web-01`. Thus Back, a reload
and a shared link keep the filter. A page reads its filters from
`useSearchParams` of React Router, and keeps no copy in its state. A tile or a
link that opens a list with a filter sets the parameter.

### The page of a resource

An agent, a job and a reconciler each have a page, at a URL that names the
resource ([Navigation](#navigation)). The page has tabs: Overview first, then
the parts of the resource, then Raw. Raw shows the JSON of the answer that the
page read, read only, with a copy button (`RawJson`). It is the JSON that
`osapi client <resource> get --json` prints. It shows nothing that the API did
not send, so it has no secret. The job API masks each secret of an operation,
and the other answers have none. An admission record has no page, so its card
has Raw.

## Navigation

The top bar has the pages of daily work: Dashboard, Jobs, Events, Reconcilers,
Behaviors and Plans. The Admin menu has Audit Log, Admission, Secrets, Roles and
Traces, each with its own icon. A link shows under `canCall` of the operation of
its page. Admission has a count of the pending requests in amber, from
`GET /api/admission?state=pending`, each 10 seconds, under
`canCall("GetAdmissions")`. When the window is narrower than the `lg` width of
Tailwind, the links of the top bar go into one menu.

| Page        | Path                                                                                  |
| ----------- | ------------------------------------------------------------------------------------- |
| Dashboard   | `/`                                                                                   |
| an agent    | `/agents/<hostname>`                                                                  |
| Jobs        | `/jobs`, `/jobs/<id>`                                                                 |
| Events      | `/events`                                                                             |
| Reconcilers | `/reconcilers`, `/reconcilers/<name>`                                                 |
| Behaviors   | `/behaviors`, `/behaviors/<name>`                                                     |
| Plans       | `/plans/new`                                                                          |
| Admin       | `/admin/audit`, `/admin/admission`, `/admin/secrets`, `/admin/roles`, `/admin/traces` |

Jobs and Reconcilers are not in the Admin menu, because an operator opens them
each day. `/admin/jobs` and `/admin/reconcilers` are gone.

`:` opens the command palette, and a Search button in the top bar shows the key.
The palette finds each page that the role can open, each host, which opens the
page of its agent, each behavior and each reconciler.

## Color: one palette with the CLI

The UI and the CLI use one palette. The palette is the six colors of the logo,
`asset/logo-dark.svg`, and the status colors in `internal/cli/theme.go`.
`ui/src/index.css` holds the colors as tokens, and each token names the CLI
color that it copies. Thus a page and a terminal show the same color for the
same thing. [The output style of the CLI](cli.md#color) has the rules for the
terminal. A change to a color changes both.

| Color               | Means                                       | Tokens                                      |
| ------------------- | ------------------------------------------- | ------------------------------------------- |
| green `#67ea94`     | ok: ready, completed, applied               | `primary`, `status-ready`, `status-applied` |
| amber `#ffd787`     | needs attention: pending, retried           | `status-pending`                            |
| red `#ef4444`       | wrong: failed, error                        | `status-error`                              |
| gray `#8a8a8a`      | secondary text, labels, and a count of zero | `text-muted`                                |
| the logo colors     | section headings                            | `heading-1` to `heading-3`                  |
| dark blue `#2300fd` | the logo accent: the heading bar            | `accent`                                    |

**Green, amber and red mean status, and nothing else.** The chrome is neutral:
borders, the navigation, the stat numbers and URLs. A count of zero is gray,
because `failed: 0` is not a failure. The `admin` role chip is gray, because a
role is not a problem. A URL is a link in the logo's cyan that underlines on
hover, as a link of the docs site is. A URL that a browser cannot open, such as
`tls://`, is text in the same cyan. A component row shows its status word only
when the status is not ok. The green dot says ok, so a card of healthy rows has
one mark on each row, not two.

**Section headings take the logo colors in page order:** cyan, magenta, blue.
These are the three heading colors of the CLI. The yellow and the green of the
logo are not heading colors, because they look like the amber and the green of a
status. A green Agents heading was above green Ready badges. The CLI mixes the
order for each run; the UI keeps one order, so a page looks the same on each
load. `PageLayout` sets `data-heading-color` on each `SectionLabel` when the
page changes. Thus two headings next to each other never have the same color.
Each heading has a short bar in the dark blue of the logo at its left.

**A label is gray, under each heading.** A label is one of these:

- a `CopyField` label, such as `ID:`
- a key of a `KVList`
- a table header
- the icon of a `MetricValue`
- the icon of a card

A value has the text color. An ID, a unit and a missing value are gray too. Only
the heading takes the color of its section.

Before 21 November 2026 a label took a dark tint of its heading, as the CLI's
labels do. Under the green Agents heading, the dark green labels mixed with the
status green of the Ready badges and the health dots. The cards had too much
color. The CLI keeps its tints.

The dark blue of the logo, `#2300fd`, has a contrast of 2.3:1 on the page. That
is too low for text. Thus a heading uses `#6b5cff`, the `LogoBlueText` of the
CLI, and the dark blue is only a shape: the heading bar and the background
network.

**The background network is part of the design.** `network-map-background.tsx`
draws it in the dark blue. A flood that moves through it sparkles white. Do not
remove it to make a page quieter. osapi-io/osapi#1031 removed it, and
osapi-io/osapi#1052 put it back. A card and a table are opaque, so the network
shows only between them, and no dot moves behind text. When the browser asks for
reduced motion (`prefers-reduced-motion`), the network draws one time and does
not move.

The loading spinner takes one heading color, which `spinner-color.ts` selects
one time for each page load.

**A status word has the color that the CLI gives it.** `StatusTones` in
`internal/cli/theme.go` gives each status word a tone: ok, warn or err. The
catalog serves the map as `status_tones`. `statusVariant()` in
`ui/src/lib/status.ts` reads the first word of a status, lowercased, as the CLI
does. It gives the `Badge` variant. `statusDot()` and `statusText()` give the
`HealthDot` and `Text` colors of the same word. `useStatus()` gives the three
with the tones of the catalog, and each badge, dot and status text uses it. A
page does not map a status to a color of its own. A word that the CLI does not
color, such as `processing`, is gray. Thus `skipped`, `submitted`, `draining`
and a condition are amber on each page and in the terminal.

A count has a tone too. `CountTones` in the same file gives the tone of a count
above zero by what it counts:

- `failed`, `timeout` and `dlq` are red
- `submitted` and `skipped` are amber
- `completed` is green

A zero is gray. The catalog serves `CountTones` as `count_tones`, and `Count`
reads it.

An HTTP method, an HTTP code, a role and a target group are not statuses, so
they never take green, amber or red. The audit log shows a method in bold, as
the CLI does, and a code in the text color. A permission that writes is in bold.
Blue `#3b82f6`, `status-running`, is not a status color: it is the color of
command output in a code block.

`--font-mono` starts with the mono font of the system. JetBrains Mono is not in
the bundle. When it was first in the list, a browser without it showed a serif
Courier.

## The dashboard

The dashboard shows what needs attention first. Each tile is a link to the page
of what it counts:

| Tile              | Value                                              | Opens                              |
| ----------------- | -------------------------------------------------- | ---------------------------------- |
| Agents            | `ready/admitted`, such as `5/6`                    | the agent cards, `#agents`         |
| Pending admission | the pending requests, amber above zero             | `/admin/admission?state=pending`   |
| Failed jobs       | the `failed` jobs, with the `not_found` jobs apart | `/jobs?status=failed`              |
| Dead letters      | the jobs that used up their retries                | `/jobs?view=deadletters`           |
| Reconcilers       | `healthy/total`, with the error and paused counts  | `/reconcilers`                     |
| Certificates      | the days until the first certificate expires       | the TLS section, `#tls`            |
| Controller        | the uptime and the version                         | the controller card, `#controller` |

A count of zero is gray and a count of failures is red. The Agents tile counts
the hosts that admission admitted, not the agents that report
([Observability](observability.md#a-sub-component-has-an-address-and-a-url)).
Thus an admitted host that stopped reporting is a host that is not ready. The
tile of the failed jobs counts only `failed`. Its detail counts the `not_found`
jobs apart, in amber, as text. A read that found no item is an answer, not a
failure ([The status not_found](job-system.md#the-status-not_found)). A tile is
one link, so its detail has no link of its own; the Jobs page has a chip for
each status.

The Reconcilers tile reads `GET /api/reconciler` under
`canCall("GetReconcilers")`. A reconciler is healthy when it is not paused and
has no `last_error`, the rule of the `reconcilers` check of the health status.
The tile shows the count with an error in red, and the paused count in amber.
The Pending admission tile reads `GET /api/admission?state=pending` under
`canCall("GetAdmissions")`. A role without the operation does not see the tile.

A label chip of an agent card is a filter. A click sets `?label=distro:ubuntu`,
and the dashboard shows only the cards of the agents with that label. The chip
is filled while it filters, and a second click clears it.

The NATS version and its URL are a line of the NATS card. The controller card
has a NATS line too. It gives the name and the address of the NATS server that
the controller is on, from `nats` of its registry entry. Its tooltip has the
configured URLs, the ID of the server, the other servers that it announced and
the time of the last reconnect. The consumer count is on the line of the stream
in Storage.

The controller card has one row for all the reconcilers. It is the check
`reconcilers` of `GET /api/health/status`, which the dashboard reads each 10
seconds ([The health of the loops](reconcilers.md#the-health-of-the-loops)).
When the check is not `ok`, the row has its status and its text. An error is
red. A pause is amber, because `StatusTones` gives `paused` the warn tone. The
name is a link to [the Reconcilers page](#the-reconcilers-page) under
`canCall("GetReconcilers")`. It has the link color and an arrow, so it does not
look like the static rows next to it.

The line at the top comes from the overall status of that answer. It is
`Some components are not healthy` while a reconciler has an error, and stays
`All components healthy` with only a pause. `pages/dashboard.test.tsx` reads the
row, its link and the line.

The controller card is at the left. The NATS card and Storage are at the right,
one above the other, so the short NATS card does not leave a gap. A component
shows its version only when the version is not the version of the controller,
and then in amber. A mismatch is the case that a person looks for. An age is
`up 2m`, not `2m`, so that the number has a meaning.

## The agent cards and the agent page

The dashboard shows a card for each agent. The registry of agents gives the
agents in no fixed order. Thus `use-agents.ts` sorts them by hostname. Without
the sort, two cards changed places on each poll (osapi-io/osapi#823).

A card lists its fields in the order of `osapi client agent list`: the
conditions, the labels, the age, the load and the OS. Under the OS, a NATS line
gives the NATS server that the agent is on, from `agent.nats`, with the tooltip
of the controller card. `NATSServer` in `components/domain/nats-server.tsx`
makes the two lines (osapi-io/osapi#2231). `agent-card.test.tsx` reads the line
of an agent card. `pages/dashboard.test.tsx` renders the dashboard with its data
hooks mocked, and reads the line of the controller card. The card shows the
version of the agent only when it is not the version of the controller, in
amber. The metrics row always has two columns, the age and the load. A value
that the agent does not report is `-`. Thus the cards align when a host, such as
Fedora, does not report the load.

The age is `up` and the time from `started_at`, as `FormatAge` of the CLI prints
it. The uptime of the system is in the tooltip. The memory line is
`7.7 GB total, 3.4 GB used, 4.3 GB free`, as `osapi client agent get` prints it.

The card is a tile that opens `/agents/<hostname>`, the page of the agent. The
card has no button and no disclosure. Before, the Identity and the Timeline of
an agent opened inside its card, and an open card made its row of the grid
taller.

The page of the agent reads `GET /api/agent/{hostname}`
(`osapi client agent get`) each 10 seconds, under `canCall("GetAgentDetails")`.
Its tabs:

| Tab        | Shows                                                                            |
| ---------- | -------------------------------------------------------------------------------- |
| Overview   | the fields of `agent get`, in its order, with the machine ID and the fingerprint |
| Conditions | a table of the conditions: the type, the reason, and the last change as an age   |
| Timeline   | the timeline of the agent, newest first                                          |
| Raw        | the JSON of the answer                                                           |

The header of the page has Drain or Undrain, under `canCall("DrainAgent")` and
`canCall("UndrainAgent")`. Drain asks first
([A question before a change](#a-question-before-a-change)).

A drain or an undrain applies up to 10s after the controller accepts it, when
the `agent-config` loop of the agent reads it. The page shows the request at
once. The badge reads `Draining` or `Undraining` in amber. The button has a
spinner. A line says that the request was accepted and when it applies.

The page then reads the agent every 2s, not each 10s, until the state the agent
reports matches. After 60s it says that the agent has not acted on it yet. A
request that fails shows its error on the page. Before, the card showed nothing
until the next heartbeat and poll, and a failure was silent.

## The Jobs page

`/jobs` lists the jobs, as `osapi client job list` does, each 10 seconds under
`canCall("GetJobs")`. Two tabs, Jobs and Dead letters (`?view=deadletters`),
each have their count.

Under the title, a chip for each status has its count from `status_counts`, in
plain words: `not found`, `partial failure`. A click on a chip sets `?status=`.
The list hides the reads at first, and a box shows them. The page sends
`writes=true` ([The job list](job-system.md#the-job-list)). The dashboard reads
the pending changes of each host each 5 seconds, and each read is a job of the
person who looks. Thus the reads hide the jobs that a person ran, as they hide
the changes on the Audit page.

The columns are the columns of the CLI. The target shows through `Host`. Hosts
shows `hosts_done/hosts_expected`, such as `2/3`. A row opens `/jobs/<id>`, the
page of the job: `JobView`, then Raw.

## The Events page

`/events` shows the [event list](events.md), as `osapi client event list` does,
each 10 seconds under `canCall("GetEvents")`. The columns are Age, Kind, Host,
Reason and Message. The reason is a status word, with the color that `useStatus`
gives it. Chips for the four kinds set `?kind=`, and a host field sets `?host=`.
Older reads the next page with `after`.

Each line links to its resource:

| Kind         | Opens                                                      |
| ------------ | ---------------------------------------------------------- |
| `agent`      | `/agents/<hostname>`                                       |
| `job`        | `/jobs/<id>`                                               |
| `reconciler` | `/reconcilers/<name>`                                      |
| `system`     | `/admin/audit?id=<id>`, under `canCall("GetAuditLogByID")` |

A kind that the role cannot read is not in the list, and its chip does not show.

## The Reconcilers page

The Reconcilers page shows the [reconcilers](reconcilers.md) of the controller,
the agents and the NATS server. It has the status and the three actions of
`osapi client reconciler`.

The page is at `/reconcilers`. Its link in the top bar shows under
`canCall("GetReconcilers")`. The page reads `GET /api/reconciler` through
`usePolling` each 10 seconds, as the Audit, Jobs, Admission and Secrets pages
do. The page has no list of names. Thus a reconciler that a later change
registers, such as a loop of
[Which loops move](reconcilers.md#which-loops-move), shows with no change to the
UI.

The table has the columns of `osapi client reconciler list`, in that order, and
then Last error. The rows are in groups by Process, so the process is the row
above each group and not a column:

| Column     | Value                                                              |
| ---------- | ------------------------------------------------------------------ |
| Name       | `name`, such as `hostname`                                         |
| Kind       | `kind`, the thing that it owns, such as `AgentHostname`            |
| Mode       | `leader` or `each`                                                 |
| Leader     | the host of the controller that holds the lease, `each`, or `none` |
| Paused     | yes or no                                                          |
| Queue      | the keys that wait in its queue                                    |
| Ready      | `ready/keys`, such as `6/6`, or `-` when `keys` is 0               |
| Last run   | the age of `last_run`, such as `30s`, or `never`                   |
| Last error | `last_error` in red, on one line                                   |

`ready` is the count of the keys whose last outcome is `done`
([The framework](reconcilers.md#the-framework)). A loop that only ticks, such as
`agent-config`, has no key, so its Ready is `-`. Its last error tells its
health.

`none` and `never` are the `none` tags of the API type. The CLI prints them for
an empty value. In mode `each`, the last error starts with its host. The table
of the CLI does not have the last error (`table:"-"`), because a long error
makes a line too wide for a terminal. The page has the column, because
osapi-io/osapi#2109 asks for it, and a person looks for the reconciler that
fails. The cell cuts the error at the end of its line. The page of the
reconciler shows all of it.

A row has no button, and it opens `/reconcilers/<name>`, the page of the
reconciler. The page reads `GET /api/reconciler/{name}` under
`canCall("GetReconciler")`, each 10 seconds. It shows what
`osapi client reconciler get` prints, then Raw:

- The hosts, in mode `each`: a table with one row for each controller, agent or
  NATS server. The columns are Host, Queue, Ready, Last run and Last error.
- The results: a table with one row for each key. The columns are Key, Host,
  Outcome, Note, Revision, Error, Retries and Time. The Host is the one that ran
  the key, in each mode: the runner sets it on each result
  (`internal/reconciler/manager.go`). The Note is the text that the handler
  gives, such as `pending removal`. The Revision is that of the desired state
  that the handler read, such as the Cluster spec, or `-`. In mode `each`, a key
  has one row for each host. The CLI prints each result as a block
  (`table:"sections"`). A table is shorter on a page, and a person can compare
  the keys. An empty list shows `No key was reconciled yet.`, the `empty` tag of
  the API. A key that is gone has no row, because its result ends with it
  ([The framework](reconcilers.md#the-framework)). A key that is a machine ID,
  or ends with one, shows the hostname through `Host`.

The page decides from the data, not from `mode`. It shows the table of the hosts
when `hosts` has an item, which occurs only in mode `each`. Thus the page
compares no string with `each`, and `mode` stays a string in the spec.

The outcome is a status word, with the color that `useStatus` gives it.
`StatusTones` in `internal/cli/theme.go` gives `done` the ok tone, and `ended`
and `error` the err tone. An `ended` key does not run again until its desired
state changes, so a person must act on it. An `error` key runs again after a
backoff. `requeue` has no tone, so it is gray, because a reconciler asks for it
in normal work, such as a wait for a deadline. The `Outcome` field of
`KeyResult` has the tag `render:"status"`, so `osapi client reconciler get`
prints the outcome in the same color. Only the reconcile outcomes use the words
`done` and `ended`, so no other status changes color. The catalog serves
`StatusTones` as `status_tones`, so `useStatus` gives the same colors with no
change to `ui/` (osapi-io/osapi#2226).

### The actions

The header of the page of a reconciler has Run, and Resume when the reconciler
is paused, else Pause. Each row of the results has Run for its key. A loop of an
agent or of NATS has no button, and a reconciler with `no_pause` has no Pause.
The buttons show under `canCall("PauseReconciler")`,
`canCall("ResumeReconciler")` and `canCall("RunReconciler")`. The three
operations need `reconciler:write`, and only the admin role has it. The
operator, automation and read roles have `reconciler:read`, so they see the page
with no button. The auditor and observer roles have neither, so they do not see
the link. `osapi controller role get --name <role>` shows what a role has.

- Pause sends `POST /api/reconciler/{name}/pause`, and Resume sends
  `POST /api/reconciler/{name}/resume`. After the 204, the page reads the list
  again. The manager reads `paused` from the control key in the bucket, not from
  the status that a runner writes each 5 seconds. Thus the next read shows the
  change at once. After the action, the page does not poll faster. The page of
  an agent polls faster after a drain
  ([The agent cards and the agent page](#the-agent-cards-and-the-agent-page)).
- Run sends `POST /api/reconciler/{name}/run`. The Run of a row sends no key,
  and each key that the reconciler saw goes in its queue. The Run of a result
  sends `{"key": "<key>"}`. The API answers 204 when the keys are in the queue,
  not when they are reconciled. Thus the button shows `queued`, as the CLI
  prints, until the next read. The result of the key changes at a later read. A
  paused reconciler keeps the keys in its queue until a Resume. In mode `each`,
  each controller that runs the reconciler gets the key. Thus the two rows of
  one key in two controllers do the same Run.
- A refusal shows the `error` of the answer in an `ErrorBanner`, as on the
  Secrets page.

Pause and Run ask first, and Resume does not
([A question before a change](#a-question-before-a-change)). A pause stays until
a Resume, also after a restart of the controller, and the Paused column shows
it.

The page has no field for a key that is not in the results.
`osapi client reconciler run --key` takes any key.

### Audit and spans of the page

The page adds no route and no change of state on the controller. Each call goes
through a route that exists, so the audit entries and the spans are the ones of
that route. The audit middleware, `internal/controller/api/middleware_audit.go`,
writes one entry for each request outside `/api/health` and `/metrics`. The
entry has the user, the roles, the method, the path, the request, the status,
the duration and the trace ID. It has no operation ID, so the Audit page shows
the path, such as `POST /api/reconciler/hostname/pause`. The manager of the
reconcilers starts a span under the span of the request:

| Request                              | Span                                                     |
| ------------------------------------ | -------------------------------------------------------- |
| `GET /api/reconciler`                | `reconciler.list`                                        |
| `GET /api/reconciler/{name}`         | `reconciler.get`, with `osapi.reconciler.name`           |
| `POST /api/reconciler/{name}/pause`  | `reconciler.pause`, with `osapi.reconciler.paused` true  |
| `POST /api/reconciler/{name}/resume` | `reconciler.pause`, with `osapi.reconciler.paused` false |
| `POST /api/reconciler/{name}/run`    | `reconciler.run`, with `osapi.reconciler.key`            |

The polls of the page are reads, and the Audit page hides the reads at first. No
entry and no span has a secret. A key is the name of a thing that the reconciler
owns, such as `agents.web-01`.

### What a user learns without the source

The page adds no command and no SDK service. `ready` is a field of the list that
exists, so `osapi client reconciler list` prints it as the column `READY`. The
`osapi-operations` skill names `osapi client reconciler` in its
`references/fleet.md`. The page of the UI in the docs,
`docs/docs/sidebar/architecture/ui.md`, has a `### Reconcilers (/reconcilers)`
section.

### Files and tests

- `ui/src/pages/reconcilers.tsx`: the list, in groups by process.
- `ui/src/pages/reconciler.tsx`: the page of one reconciler, its poll and its
  actions.
- `ui/src/components/domain/reconciler-detail.tsx`: the hosts and the results of
  one reconciler. It gets the handler of each action from the page, as
  `AdmissionCard` gets `canWrite`. Thus `reconciler-detail.test.tsx` renders it
  with no page, under `WithCatalog`, which gives the colors of the status words.
  The table of the hosts shows only with its data. No Run shows without its
  handler.
- The routes in `App.tsx`, and the link in `navbar.tsx`.

A click-through in the lab ([AGENTS.md](../../AGENTS.md#use-the-lab)) checks the
page, its actions, its roles, and the audit entries and the spans of its calls.

## Coverage says nothing about it

`/ui/` is in `.coverignore`. Thus the coverage figure of osapi does not include
the UI. The gate does not cover the UI, and nothing in the output of the gate
says so.

The UI has its own checks: `just react-lint`, `just react-test`,
`just react-unit` and the Docusaurus build for its documentation.
`just react-unit` runs `bun test` on the `src/**/*.test.ts` and
`src/**/*.test.tsx` files of the UI, and `tsconfig.test.json` checks their
types. It is one of the quick checks of `just test`, so CI runs it.

`just react-lint` runs oxlint with the rules of `ui/.oxlintrc.json`. Its
type-aware rules run in tsgolint, which reads the types with TypeScript 7, the
TypeScript of the UI. The UI does not use ESLint, because typescript-eslint has
no parser for TypeScript 7.

bun preloads happy-dom (`src/test/dom.ts`). Thus a test renders a component or a
hook with React Testing Library. `src/test/cleanup.ts` unmounts it after each
test. The tests cover the logic of the pages, the shared hooks and the shared
components. They do not render a whole page against the API. Thus a
click-through in the lab is still necessary
([AGENTS.md](../../AGENTS.md#use-the-lab)).

One test compares the result rows with the CLI's. `ui/gen` renders the fleet
response of each example of each served method through the row printer of the
CLI, `command.Table`. It fixes the clock, uses UTC and no color, and writes the
responses and the rows to `ui/src/test/gen/cli-rows.json`. `go generate` runs
it, so `go-generate-check` fails a file that is not current. The test renders
`GenericRowsResult` from the same response and the same catalog columns. It
compares each host and each row with the CLI's: the hosts, the status, the
message of a skipped host, `changed` and each cell.

A value, or a list of values, is the text of the CLI's cell. An object and a
list of objects are a layout, not data. Thus each word of the CLI's cell is in
the field or the row of the UI, in order. `ui/gen` also writes `cells`, a
behavior that no host runs. It has an age, a prefix, a zero time and a row with
only a `none` text.

A page reads the API through `usePolling` (`ui/src/hooks/use-polling.ts`). It
calls at once and then at each interval, while `enabled`. It drops an answer
that comes after the page left or after its inputs changed. A page passes
`enabled: canCall(operation)`, so a role that the API refuses sends no request.

Before, the Jobs, Audit and Admission pages polled each 10 seconds and got a 403
for a refused role (osapi-io/osapi#1236). `useJob` reads one job. A value that
the API gives as an enum comes from the orval client's constants, such as
`GetJobsStatus`. A job status and an agent state are examples. The page does not
use a typed string for it (osapi-io/osapi#1234).

## The checks of the design system

Each rule of [the design system](#the-design-system) has a test in `bun test`:

| Test                                   | Fails when                                                                                        |
| -------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `lib/type-scale.test.ts`               | a `.tsx` file has a size class that is not a token, or a size token has the name of a color token |
| `components/ui/data-table.test.tsx`    | a row that opens has no chevron, is not a focus stop, or ignores Enter and Space                  |
| `components/ui/modal.test.tsx`         | the modal has no role `dialog`, Esc does not close it, or the focus leaves it                     |
| `components/ui/confirm-modal.test.tsx` | the action runs before the confirm, or a delete is not red                                        |
| `components/ui/stat-card.test.tsx`     | a tile with `to` has no arrow, or a static tile changes on hover                                  |
| `components/ui/health-dot.test.tsx`    | the dot has no text for a screen reader                                                           |
| `components/ui/error-banner.test.tsx`  | Retry does not call its handler                                                                   |
| `components/ui/raw-json.test.tsx`      | the text is not the JSON of the value, or copy does not copy it                                   |
| `components/domain/host.test.tsx`      | a known machine ID does not show its hostname, or its tooltip has no ID                           |
| `sdk/fetch.test.ts`                    | a 401 with a token does not sign out with the reason, or a 403 signs out                          |
| `pages/dashboard.test.tsx`             | a tile is not a link to its page, or an error hides the tiles                                     |

The type check fails an `IconButton` with no `label`. The API changes that the
pages read have their own tests:

- [the event list](events.md#tests)
- `ready` ([The framework](reconcilers.md#the-framework))
- the hosts of a job and `writes` ([The job list](job-system.md#the-job-list))
- `admitted`
  ([Observability](observability.md#a-sub-component-has-an-address-and-a-url))

A click-through in the lab checks each flow that changed. A person signs in, and
then the agent continues ([AGENTS.md](../../AGENTS.md#use-the-lab)):

- Each tile of the dashboard opens its page, with its filter in the URL.
- A token that expires sends the page to sign-in with the reason.
- The page of an agent shows its tabs. A drain asks, and an undrain does not.
- The Jobs page has the status chips, the box of the reads, and the hosts as
  `2/3`. A row opens the page of its job, with Raw.
- The drain of a host is an `agent` event on the Events page, and the event
  opens the agent. The kind and the host filters stay after a reload.
- The Reconcilers page shows the groups. A row opens its page. A pause and a run
  ask, and a resume does not.
- On the Admission page, a revoke and a delete ask.
- Tab moves to a row, Enter opens it, and Esc closes a modal.
- The computed text sizes of each page are on the scale, and none is below 12px.

The pages add no change of state of their own. Each action goes through its
route, which writes its audit entry and its spans
([Audit and spans of the page](#audit-and-spans-of-the-page)). Thus the
click-through also finds an entry for each action on the Audit page, and its
trace on the Traces page. Undrain the host and resume each reconciler at the
end.

## What a user learns of the UI

The page of the UI in the docs, `docs/docs/sidebar/architecture/ui.md`, has a
section for each page with its path, the paths of [Navigation](#navigation)
included. It tells the tiles of the dashboard and what each opens. It also tells
the page of an agent, the Jobs page and its box of the reads, and the Events
page. The new command and the new fields are in the skill of their user:
[the event list](events.md#what-a-user-learns) and the pages of the fields.

## Where this connects

[Behaviors](behaviors.md#generated-and-committed) tells what the client comes
*from*, and the checks that hold the full specification to the server.
[The event list](events.md) is the API of the Events page.

______________________________________________________________________

Written from `ui/`, `internal/controller/api/ui/`,
`internal/controller/endpoints/catalog/` and
`internal/controller/endpoints/reconcilers/`.
