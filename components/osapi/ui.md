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
The page says that the build has no UI and says to run `just build`. A build of
[osapi xbuild](xbuild.md#the-ui) gets the UI of its release, or the `ui/dist` of
a checkout.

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
| a chip                     | `components/ui/chip.tsx`                                             |
| a host                     | `Host` in `components/domain/host.tsx`, with the hostname of the API |
| the JSON of a resource     | `components/ui/raw-view.tsx`, read only, with copy                   |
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
the time zone. Thus the Audit and Jobs pages keep the time.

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
page of that job. A click on the trace opens `/traces/<id>`.

The trace comes from the `traceresponse` header of the answer. The controller
sets this header on each answer. The CLI reads it for its trace line
(`lib/trace.ts`). A step that failed keeps its trace too. The links are
`IdBadge`s, with no underline.

**The Audit page shows the changes first.** The list hides the reads at first.
The UI's own polling reads fill the log, and an operator looks for a change. The
chip With reads adds them. The two chips count from one call. The answer has
`writes` and `reads`, and neither count has the `writes` filter. Thus Changes
shows `writes` and With reads shows `writes` plus `reads`, also when the other
list is open. The filters are the user, text of the operation or the path, and
the status, and the controller applies them to the whole log.

The page is a [ListPage](#listpage-and-detailpage). A row has the status of the
result, what the entry did, who made it, the time and the links of the entry.
What it did is `what`, the words that `osapi client audit list` prints. The path
of the request is after it in gray, or the target of a change that no request
made. Who made it is the user, with the `actor` of the entry as a badge. The
actor is `user` for a request through the API. For a change that no request
made, it is the actor of that change, such as `system` or `agent`
([Changes with no request](audit.md#changes-with-no-request)). An agent is a
`Host` with the `hostname` of the entry. The links of a row are the job, the
trace and the agent of the `hostname`, when the entry has them.

The status word of a row is `result` of the entry
([What an entry holds](audit.md#what-an-entry-holds)). It is `ok`, `refused` for
401 and 403, `rejected` for another 4xx, or `failed` for a 5xx. `result_counts`
of the list counts the same words.

A row opens `/audit/<id>`, the page of the entry, with `what` as its title. Each
event of a [timeline](#the-timeline) that comes from the audit log links to it.
The page reads the entry one time, because an entry does not change. It has
these parts:

- the user
- the roles
- the targets of the token
- the source IP
- the operation
- the method and the path of a request, or the actor and the target of a change
  that no request made
- the status and the `result`
- the duration, the time and the ID
- the request with each secret replaced
- the links to its job and its trace (`RunLinks`)

**The Secrets page writes a value and never shows one.** It is at `/secrets`,
and its link in the side bar shows under `canCall("GetSecretVaults")`. The keys
are in a group for each vault. The columns are those of
`osapi client secret list`: the key, the version, when it changed and who
changed it. A row opens `/secrets/<vault>/<key>`, the page of the key, with its
timeline. A form after the table writes a value to a new key or to a key of the
table, under `canCall("PutSecret")`.

Its value field is a password field, and it is empty again after each write. The
page of a key has Delete under `canCall("DeleteSecret")`, and Delete asks first.
The page calls no method that answers a value. Only
`osapi client secret reveal`, with `secret:reveal`, gives one. Thus the page has
no value to show.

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

The `Permission` type of the UI is a string, from the `Permission` schema of the
spec. The schema also takes the permission of an extension, such as
`acme.hello:read` ([Permissions](permissions.md)), and TypeScript has no type
for a pattern. Thus the permissions come from the catalog at run time, and no
list is in the source of the UI. A hand copy of the list was out of date. It had
`cron:*`, `hostname:*` and `group:*`, which no token has. It did not have
`schedule:*` (osapi-io/osapi#749). The published site also tells what each role
permits for an *operator*, because a person who configures a role looks there.

A page, its link in the side bar and each control that writes check the API
operation that they call, not a permission. `useAuth().canCall("GetAdmissions")`
reads the permission of the operation from the operations of the catalog. The
type of the argument is `OperationID`, a string, because the catalog of a build
with an extension has the operations of the extension too.
`ui/src/lib/operations.test.ts` fails on an operation that the UI names and the
spec does not have. An operation that the catalog does not have is refused. Thus
a link and its page cannot disagree.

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
- each endpoint group of an extension, a group whose name has a dot, with the
  spec of each method. The spec has the route, the operationId and the
  permission. It also has the fields of the input, each in the path, the query
  or the body. Then it has the fields of the output, as the CLI reads them.
- each gohai extension of the binary, with each field of its fact, its Go type
  and its doc, as `gohai extension get` gives them. The controller asks gohai
  one time, because the binary has the same extensions for its life.

Each behavior has:

- its name, its title from its definition, such as "Package updates", its area,
  its doc and its parent, such as `user` for `sshkey`. A behavior of an
  extension has its name as its title, such as `acme.grub`, unless its
  definition gives one.
- for a behavior of an extension, its `source`: the vendor and the
  `module@version`, such as `acme github.com/acme/osapi-backup@v0.4.0`
  ([Where an extension shows](extensions.md#where-an-extension-shows)).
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
`ui/src/lib/catalog.ts` uses them. The `Permission` and the `OperationID`
schemas take the values of `Values()` of each type
([Endpoints](endpoints.md#the-definition)). They also take a value that matches
its `Pattern()`, the form of the value of an extension. `types.Permission` has
the generated list of the permissions, and `OperationID` reads the registries.
TypeScript has no type for a pattern, so `orval` makes each of the two a string.

`CatalogProvider` (`ui/src/lib/catalog-provider.tsx`) loads the catalog one time
after sign-in. Until it has the catalog, it shows the top bar with the logo and
Sign out, and a spinner under it, and no page. Thus a reload does not show a
blank window. When the load fails, it shows the reason, with Retry and Sign out.
Each page reads the catalog only through `useCatalog()` in
`ui/src/hooks/use-catalog.ts`, and `useStatus()` gives the colors of a status
word from its tones. `ui/src/lib/catalog-index.ts` indexes the catalog:

- the behaviors by name
- the endpoint groups of the extensions and the gohai extensions by name
- the sections of the Behaviors page by area
- the definition of each step that a plan can run
- the roles
- the permission of each operation

The controller builds the catalog on each request. The call tree of each
behavior comes from a run of its examples on a fake host. That run is the
expensive part, so the controller keeps the behaviors and runs the examples
again only when the registry changed. The examples run with no span and no
metric, because they run on no host. Thus a behavior that an extension adds is
in the catalog of the binary that `osapi xbuild` builds
([Extensions](extensions.md)). No file of the UI holds a copy, so no test checks
that a file is current. Until osapi-io/osapi#1256 Go wrote four TypeScript files
beside the spec, and a Go test failed on each when it was stale:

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
  calls, and a mark for each method. A behavior of an extension has the tag of
  its source after its name. The name keeps its width in the cell of 17rem. The
  title and the tag shrink, and the tag cuts its module, which its tooltip has
  whole. An extension with no title has its name as its title. Such a row shows
  the name one time, in full, in the place of the title. The mark is `R` for a
  read, `W` for a write and `A` for an action. A behavior with a parent is after
  its parent, with an arrow, so "User SSH key" is after "User".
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
`osapi dsl chain get` print it. Its heading is the title, then the name, or the
name one time when the title is the name. It shows the tag of its source. It
shows the area, the parent, the platforms, the behaviors that the behavior calls
and that call it, and each method in a card. The card of a method has:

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

`/plans` is the composer. A plan is a list of steps that run in order. A step
has the shape of a step of a workflow file ([Workflows](workflows.md)). It has
these fields:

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

- each host of a target where a method does not run. The page asks the agent
  list for the hosts of each target of its steps, `GET /api/agent?target=`
  (`useTargetAgents`, each 30 seconds). The controller answers with the rule of
  the job routing, so `group:web` takes a host with `group=web.dev` too
  ([Routing and targeting](job-system.md#routing-and-targeting)). The page
  matches no label itself. A step on `_any` is not asked for. The controller
  picks one host, so no host is sure to skip. The preflight reads the platform
  of a host from `os_info.family` of the answer. The agent reports there the
  family that it picks providers by, from gohai's `family.Detect` (osapi#1224).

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
list. The Audit page, at `/audit`, lists, opens and exports the entries.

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

Each token is a `--text-*` variable in the `@theme` block, with its line height
and its weight. Tailwind makes the class `text-section` from `--text-section`.
The Behaviors pages keep the Tailwind sizes that they had before the redesign.
Some shared components keep them too. They are the method card, the behavior
list, its navigation, the step tree, the call tree, the pending changes and the
TLS section. This command lists each size class that is not a token:

```sh
rg -nP '\btext-(xs|sm|base|lg|xl|[2-9]xl)\b(?!-)|\btext-\[\d+px\]' -g '*.tsx' ui/src
```

A size token never has the name of a color token. Tailwind compiles
`text-<name>` to a color when `--color-<name>` exists, and gives it no size.
`--color-card` is the background of a card, so `text-card` is black text on the
black card, and the token of a card title is `text-card-title`.

Before this scale, the text was 12px, a section heading 14px, and a detail or a
mark 10px. That text was too small.

### What a control looks like at rest

A person sees at rest what a click does. A hover only confirms it.

| Thing                              | At rest                                              | On hover and focus                        |
| ---------------------------------- | ---------------------------------------------------- | ----------------------------------------- |
| a tile or a card that opens a page | a border, and → at the top right                     | a pointer, a lighter border, a focus ring |
| a text link                        | the link color, the cyan of the logo, and → after it | an underline                              |
| a row that opens a page            | → at its end                                         | a pointer, a background, a focus ring     |
| a part that expands in place       | a chevron that turns down when the part is open      | a background, a focus ring                |
| a row with no page                 | no arrow                                             | no change                                 |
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

Text that is not a link does not use the link color. A section heading has the
ink color.

→ (`ArrowRight` of lucide) means that a click opens a page of the app. A row, a
card, a tile or a link that opens a page has → at its end. The sign ↗ shows an
address outside the app. It opens in a new tab. A chevron is only on a part that
expands in place, and it turns. Only a row that has a page looks clickable. A
row of a list with no page has no hover, no pointer and no focus. Thus a person
sees at rest which rows open.

A process links to its own page in each place that names it. The controller
links to `/controller/<host>`, a NATS server to `/nats/<host>`, and an agent to
`/agents/<host>`. The rows of Crypto and the Where of a use are examples. The
component of a certificate, a host of a reconciler, and the hosts of a job and
of a result are other examples. `processPage` (`ui/src/lib/reconciler.ts`) gives
the page of a process from its kind and its host.

### The keyboard and a screen reader

The shared components do this, so a page does not:

- `DataTable`: only a row that opens or expands is a focus stop. Enter and Space
  act as a click, and an expanding row has `aria-expanded`. A row has no
  buttons, so each row has one height. The actions of a resource are on its
  page. A table that is wider than the window scrolls in its card.
- `Modal`: it has the role `dialog`, `aria-modal`, and its title as its label.
  Esc closes it. The focus stays in it while it is open, and goes back to the
  control that opened it.
- `IconButton`: `label` is a required property. It is the tooltip and the
  `aria-label`. Thus TypeScript fails the build on an icon-only button with no
  label.
- `HealthDot`: it has its status word as text for a screen reader. Thus the
  color is not the only sign of a status.
- The user menu closes with Esc.

### A question before a change

A button that changes the fleet asks first, in `ConfirmModal`: a delete, a
reject, a revoke, a drain, a pause and a run. The modal names the resource and
tells what the change does. A Resume and an Undrain do not ask, because each
undoes the change before it. An Admit does not ask, because its fingerprint
field is its check. A delete, a reject and a revoke have the red button and a
trash icon. The other actions have the primary button. A drain asks on the card
of an agent and on the page of the agent.

The CLI does not ask. A person types a command for one resource, but a click can
hit the wrong row. Before, the Admission page asked with a second click, the
Secrets and Jobs pages with a modal, and the Reconcilers page did not ask.

### An error keeps the data

`usePolling` keeps the last answer when a call for the same inputs fails. A page
shows that answer under an `ErrorBanner`, which has Retry. Retry calls `refresh`
of the poll. A page shows only the banner when it has no answer yet. When the
inputs change, such as a filter, and the call for the new inputs fails,
`usePolling` drops the answer of the old inputs. Thus a page never shows the
data of other inputs. `hooks/use-polling.test.tsx` checks the two cases. Before,
the Dashboard, the Jobs page and the Audit page hid their data on an error, so
one failed poll made the page empty.

### A host has its hostname

The UI calls a computer a host, as a target and a result do. The agent is the
osapi process on the host, with its version, its state and a drain. `Machine ID`
is the name of a field.

`Host` shows a machine ID as the hostname of its host, with the machine ID in
its tooltip and a copy button. The API names the host next to a machine ID. Thus
the UI keeps no map of the hostnames and reads no list to make one:

- `hostname` of an audit entry
- `target_host` of a job and of a dead letter
- `key_name` of a result of a reconciler, in the Keys tab

`Host` takes the hostname as `name`. When the value names an agent, such as the
target of a job, `to` is the page of the agent. Then the hostname is a link to
that page. A value that has no hostname, such as `_all` or a machine ID that
osapi does not know, shows as it is. An event of the [timeline](#the-timeline)
has the hostname in its `host`. The key of a result of a reconciler has it too.
The API puts it in place of the machine ID. An event of a reconciler whose key
names an agent has `agent`, the hostname, and links to the page of that agent.
The command palette reads the agent list for its hosts each minute, and only
while it is open.

### A filter is in the URL

Each filter of a list is a parameter of the URL of the page, such as
`/jobs?status=failed` or `/agents?label=distro:ubuntu`. Thus Back, a reload and
a shared link keep the filter. A page reads its filters from `useSearchParams`
of React Router, and keeps no copy in its state. A tile or a link that opens a
list with a filter sets the parameter.

### ListPage and DetailPage

Each list is a `ListPage` (`components/layout/list-page.tsx`), in the look of
the Reconcilers page. It has the title, one line that tells what the list is,
and a chip for each status with its count. A chip sets `?status=`, and All
clears it. The tabs come next, then one table. The first column is the status,
as a `StatusBadge`, and the second column is the name. A row opens the page of
its thing: a click on the row, Enter, or the name, which is a link for a new
tab. The row has → at its end. A row with no page does not open and does not
look clickable. A list can put its rows in groups, such as by process, and the
heading of a group has its count. One page of the rows is `?offset=` in the URL.
A list has no action. The actions of a thing are on its page.

Each page of one thing is a `DetailPage` (`components/layout/detail-page.tsx`),
at a URL that names the thing ([Navigation](#navigation)). The list is a link
with → above the title. The title has the status, one line under it, and at its
right the actions of a role that can use them. Then come the tabs: Overview
first when the page has one, then the parts of the thing, and Raw last. Raw
shows the JSON of the answer that the page read, read only, with a copy button.
It is the JSON that `osapi client <resource> get --json` prints. It shows
nothing that the API did not send, so it has no secret. The job API masks each
secret of an operation, and the other answers have none.

## Navigation

The side bar has the pages in groups by task. `hooks/use-nav-groups.ts` holds
the groups, and a new page goes in its group:

| Group       | Pages                                  |
| ----------- | -------------------------------------- |
| Overview    | Dashboard                              |
| Fleet       | Agents, Extensions, Admission, Rollout |
| Work        | Jobs, Plans, Reconcilers               |
| Catalog     | Behaviors, each extension group        |
| Security    | Audit Log, Roles, Crypto, Secrets      |
| Diagnostics | Traces                                 |

The Catalog group has a link for each endpoint group of an extension, from
`endpoints` of the catalog, with the title of the group. Thus a group that an
extension adds has a link with no change to the UI. Its page reads only the
catalog, so each role sees the link.

A link shows under `canCall` of the operation that its page reads. Plans does
not show to a role that can change nothing. A group with no link does not show.
Three links have a count of what waits for a person. Admission has the pending
requests in amber, and Jobs has the failed jobs in red. Reconcilers has the
reconcilers with an error in red, or the paused ones in amber. The side bar
folds to icons when a person asks, and the browser keeps the choice. It is
always folded when the window is narrower than 1024px.

The top bar has the logo, the search and the user menu. The user menu has the
role of the session, with a `read only` badge for a role that can change
nothing, and Sign out. For a token of the admin role, it also has the role
selector.

Each page has one level of URL:

| Page         | Path                                           |
| ------------ | ---------------------------------------------- |
| Dashboard    | `/`                                            |
| Agents       | `/agents`, `/agents/<hostname>`                |
| Extensions   | `/extensions`                                  |
| Rollout      | `/rollout`                                     |
| Admission    | `/admission`, `/admission/<machine ID>`        |
| Jobs         | `/jobs`, `/jobs/<id>`, `/deadletters/<seq>`    |
| Plans        | `/plans`                                       |
| Reconcilers  | `/reconcilers`, `/reconcilers/<name>`          |
| Behaviors    | `/behaviors`, `/behaviors/<name>`              |
| a group      | `/endpoints/<name>`                            |
| Audit Log    | `/audit`, `/audit/<id>`                        |
| Roles        | `/roles`, `/roles/<name>`                      |
| Crypto       | `/crypto`                                      |
| Secrets      | `/secrets`, `/secrets/<vault>/<key>`           |
| Traces       | `/traces`, `/traces/<id>`                      |
| Certificates | `/certificates`, `/certificates/<host>/<name>` |
| a process    | `/controller/<host>`, `/nats/<host>`           |

Certificates and the page of a process have no link in the side bar. The rows of
Health on the Dashboard open them.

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
| the logo colors     | links, the active page and the spinner      | `heading-1` to `heading-3`                  |
| dark blue `#2300fd` | the logo accent: a border, such as a box    | `accent`                                    |

**Green, amber and red mean status, and nothing else.** The chrome is neutral:
borders, the navigation, the stat numbers and URLs. A count of zero is gray,
because `failed: 0` is not a failure. The `admin` role chip is gray, because a
role is not a problem. A URL is a link in the logo's cyan that underlines on
hover, as a link of the docs site is. A URL that a browser cannot open, such as
`tls://`, is text in the same cyan. A component row shows its status word only
when the status is not ok. The green dot says ok, so a card of healthy rows has
one mark on each row, not two.

**A section heading has the ink color.** `SectionLabel` gives each heading the
text color and no bar. A color on a page tells a status. The CLI gives its
headings the logo colors, and the UI does not.

**A label is gray, under each heading.** A label is one of these:

- a `CopyField` label, such as `ID:`
- a key of a `KVList`
- a table header
- the icon of a `MetricValue`
- the icon of a card

A value has the text color. An ID, a unit and a missing value are gray too.

Before 21 November 2026 a label took a dark tint of its heading, as the CLI's
labels do. Under the green Agents heading, the dark green labels mixed with the
status green of the Ready badges and the health dots. The cards had too much
color. The CLI keeps its tints.

The dark blue of the logo, `#2300fd`, has a contrast of 2.3:1 on the page. That
is too low for text. Thus blue text and a focus ring use `#6b5cff`, the
`LogoBlueText` of the CLI (`accent-light`), and the dark blue is only a border.

The page background is one plain color, with no image behind the cards.

The loading spinner takes one heading color, which `spinner-color.ts` selects
one time for each page load.

**A status word has the color that the CLI gives it.** `StatusTones` in
`internal/cli/theme.go` gives each status word a tone: ok, warn or err. The
catalog serves the map as `status_tones`. `statusVariant()` in
`ui/src/lib/status.ts` reads the whole status, lowercased, then its first word,
as `cli.ToneOf` does. It gives the `Badge` variant. `statusDot()` and
`statusText()` give the `HealthDot` and `Text` colors of the same word.
`useStatus()` gives the three with the tones of the catalog, and each badge, dot
and status text uses it. A page does not map a status to a color of its own. A
word that the CLI does not color, such as `processing`, is gray. Thus `skipped`,
`submitted`, `draining`, `requeue` and a condition are amber on each page and in
the terminal. The expiry of a certificate is amber for `soon` and red for
`expired`. Each verdict of a use of crypto is a key of the map, because two
verdicts start with `approved`. `StatusBadge` shows `unknown` in gray, because a
person cannot fix it.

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

The dashboard tells whether something is wrong, and where. The line under the
title is `Nothing needs attention`, or the count of the things that need
attention, with the color of the worst. Then come three sections:

- **Needs you** has the counts that wait for a person: Pending admission,
  Pending approval, Failed jobs and Dead letters. Each count is a tile that
  opens its list, such as `/admission?status=pending` or `/jobs?status=failed`.
  A count shows only to a role that can open its page. The section shows only
  when a count is above 0. Pending admission is `pending` of `state_counts` of
  `GET /api/admission`. The side bar shows the same count. Pending approval is
  `pending` of `state_counts` of `GET /api/extension/approval`, from
  `usePendingApprovals`, and opens the approvals, `/extensions?view=approvals`.

- **Health** has one thin row for each part of the system: the controller, NATS,
  the agents, the reconcilers, the certificates and FIPS. Each row has a dot,
  the name, the host and its values, such as `6/6 Ready`. The Controller and
  NATS rows have the `parts` of the component, such as `2/3 parts`, then its
  age, its version and its FIPS mode. The Controller row has `build` of its
  entry after its version, such as `release v1.4.0`, and the names of its
  extensions last. A row that is not healthy is first. Each row opens its page:
  the page of the process, `/agents`, `/reconcilers`, `/certificates` or
  `/crypto`.

  The color of the Controller row is the tone of the worst line of Needs
  attention for the controller and its checks. The Reconcilers row has the tone
  of the check `reconcilers`. The NATS row takes the `health` of its entry in
  the registry. The Agents, Certificates and FIPS rows take the `tone` of
  `agents`, `certificates` and `fips` of the health status
  ([Observability](observability.md#a-sub-component-has-an-address-and-a-url)).
  Thus the Agents row is amber when its ready count is below its admitted count.
  A process that is not approved in FIPS mode makes the FIPS row amber, because
  it needs a look, not a fix. The FIPS row shows the counts of `fips`, such as
  `5/6 processes approved in FIPS mode`. They count `fips_approved`, as the
  Crypto page does. The Certificates row says when `soonest` of
  `GET /api/pki/cert` expires, such as `first expires in 62 days`, or
  `one expired`.

- **Needs attention** has the `attention` lines of `GET /api/health/status`, the
  worst first.
  [Observability](observability.md#a-sub-component-has-an-address-and-a-url)
  tells which things get a line. The page prints the `text` and the `tone` of
  each line, and builds no line itself. A line opens the page of its thing by
  its `kind`. The page is the controller, NATS, an agent or a certificate. The
  check `reconcilers` opens `/reconcilers`.

The original cards come after these sections: the controller card, the NATS
card, and a card for each agent. **Show details** adds Storage and the full
versions. The Agents row of Health counts the hosts that admission admitted, not
the agents that report
([Observability](observability.md#a-sub-component-has-an-address-and-a-url)).
Thus an admitted host that stopped reporting is a host that is not ready. The
row shows the ready agents of the admitted machines, such as `5/6 Ready`. The
Admitted chip of the Admission page has the same count, from `state_counts` of
`GET /api/admission`. Each chip of that page reads `state_counts`, and All reads
`total_items` ([Admission](admission.md#the-api)).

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
`canCall("GetReconcilers")`. Needs attention has the line of this check, from
the API, with the counts and the names of the reconcilers.
`pages/dashboard.test.tsx` reads the sections, the rows and their links.

A component shows its version only when the version is not the version of the
controller, and then in amber. A mismatch is the case that a person looks for.

A process has an age, and a system has an uptime. The dashboard says `age 2m`
for a process. The controller has it from `uptime` of the health status, and the
other processes from `age` of their registry entry. `Uptime` is the uptime of
the system of an agent, in
[the page of an agent](#agents-and-the-page-of-an-agent).

## Agents and the page of an agent

`/agents` lists the agents, as `osapi client agent list` prints them, in a
[ListPage](#listpage-and-detailpage). The list is a table, which scales to many
hosts, or a card for each agent. The browser keeps the choice. A chip for each
state, with its count, sets `?status=`, and a label sets `?label=`. The Limits
chip, with its count, sets `?limits=1`: it lists each host whose
`limit_conditions` in `GET /api/agent` has an entry. That field has each
`LimitsDiffer` and `LimitsNear` of the agent and of each controller and NATS
server on the host. Thus a host whose NATS nears a cap is in the view. The page
works out no limit itself
([The limits of a host](install.md#the-limits-of-a-host)). The registry of
agents gives the agents in no fixed order. Thus `use-agents.ts` sorts them by
hostname. Without the sort, two cards changed places on each poll
(osapi-io/osapi#823). The Dashboard shows the same cards.

The table has a Version column: the short version, then `build` of the API, such
as `v1.4.0 · built by this fleet, key 2`. Its Extensions column is
`extension_count` of the API, such as `3 differs`, in amber when
`extensions_differ` is true. Thus a host whose set of extensions differs from
the controller is flagged, and the UI works out no difference itself.

A card lists its fields in the order of `osapi client agent list`: the
conditions, the labels, the age, the load and the OS. Under the OS, a NATS line
gives the NATS server that the agent is on, from `agent.nats`, with the tooltip
of the controller card. `NATSServer` in `components/domain/nats-server.tsx`
makes the two lines (osapi-io/osapi#2231). `agent-card.test.tsx` reads the line
of an agent card. The card shows the version of the agent only when it is not
the version of the controller, in amber. The metrics row always has two columns,
the age and the load. A value that the agent does not report is `-`. Thus the
cards align when a host, such as Fedora, does not report the load.

The age is `age` and the time since `started_at`, as `FormatAge` of the CLI
prints it. The uptime of the system is in the tooltip. A process has an age, and
a system has an uptime. The memory line is
`7.7 GB total, 3.4 GB used, 4.3 GB free`, as `osapi client agent get` prints it.

A card has an Identity disclosure, with the machine ID and the fingerprint. A
card of an agent that is not pending has a Timeline disclosure. While it is
open, it reads [the timeline of the API](#the-timeline) with `agent=<hostname>`.
Thus it has the events of the Timeline tab of the page of the agent. A card also
has Drain or Undrain for a role that can call it. Drain asks first, and Undrain
does not ([A question before a change](#a-question-before-a-change)).

Some hosts have changes that wait for the confirm of the controller. Such a host
has a badge with their count, such as `1 pending`. The badge is on its card and
in the Pending column of the table. The count is `pending_changes` of the agent
list ([See what is pending](pending-changes.md#see-what-is-pending)). Thus the
page reads no other list for it. A click on the badge reads
`GET /api/node/{hostname}/pending` and shows each change, with the time to its
rescue. An agent that cannot read its changes has no count, and the badge says
`pending unknown` in gray.

A card or a row opens `/agents/<hostname>`, the page of the agent, a
[DetailPage](#listpage-and-detailpage). The page reads
`GET /api/agent/{hostname}` (`osapi client agent get`) each 10 seconds, under
`canCall("GetAgentDetails")`. Its tabs:

| Tab        | Shows                                                                                                  |
| ---------- | ------------------------------------------------------------------------------------------------------ |
| Overview   | the fields of `agent get`, in its order, then the limits, the TLS listeners, the network and the facts |
| Timeline   | the [timeline](#the-timeline) of the agent, and the actions of people                                  |
| Conditions | a table of the conditions: the type, the reason, and the last change as an age                         |
| Raw        | the JSON of the answer                                                                                 |

The Overview has the fields that only the CLI showed before. They are the OS
family, the time that the agent was last seen, the controller key, the next
controller key, and the next NATS certificate. The version has `build` beside
it, and `Gohai version` follows it. Each chip of Labels has the owner of its
label from `label_owners` of the API, such as `group:web · file`. A chip of
Reported labels has a dashed border. Under the fields, Extensions is one table
of the gohai collectors and the osapi parts of the binary, `ExtensionTable` in
`components/domain/extension-table.tsx`. A row has the name, the kind, the
module, the module version and the sum status. It also has `differs` of the API
in amber, and the entry on the deny list. Its heading has `extension_count`.

Limits has `limits` of the agent. It has the cgroup version and the version of
systemd, then a table of the directives of each component. A row has the value
set, the value that systemd read, `differs`, and `no_effect` in amber. Under it
are the use of `osapi.slice` and the pressure of the host. A host where
`applies` is false shows the `reason` of the API in place of the table, such as
on macOS. Then TLS listeners has the `crypto.listeners` of the agent.

Facts is one table of the fact of each gohai extension, from `facts` of the
agent. When `collectors` of the catalog has the fields of the extension, each
field is one row with its Go type. A nested value has one line for each dotted
key in it. A key that the fields do not name shows each value as its text, and
so does a fact with no fields in the catalog. Each dotted key is one row, as
gohai's `Facts.Flat()` gives them (`ui/src/lib/facts.ts`). The page never hides
a fact that it cannot type. The text of `osapi client agent get` has the same
lines, from `render:"flat"` of the field. The page says `Age`, from
`started_at`, and `Uptime`, the uptime of the system that the agent reports.

The header of the page has Drain or Undrain, under `canCall("DrainAgent")` and
`canCall("UndrainAgent")`. Drain asks first
([A question before a change](#a-question-before-a-change)).

A drain or an undrain applies up to 10s after the controller accepts it, when
the `agent-config` loop of the agent reads it. The page shows the request at
once. The badge reads `Draining` or `Undraining` in amber. The button has a
spinner. A line says that the request was accepted and when it applies.

The page then reads the agent every 2s, not each 10s, until the state the agent
reports matches. After 60s it says that the agent has not acted on it yet. A
request that fails shows its error on the page.

## The extensions of the fleet

`/extensions`, Fleet > Extensions, shows `GET /api/extension` under
`canCall("GetExtensions")`, as `osapi client extension list` prints it
([Where an extension shows](extensions.md#where-an-extension-shows)). It has one
row for each version of each extension:

| Column      | Value                                                               |
| ----------- | ------------------------------------------------------------------- |
| Status      | `disabled` when the row has an entry on the deny list, or `enabled` |
| Name        | `name`, then `kind`                                                 |
| Source      | `vendor` and `module`                                               |
| Version     | `module_version`                                                    |
| Sum         | `sum_status`, with `sum` as its tooltip                             |
| Hosts       | each agent at the version, a link to its page                       |
| Controllers | each controller at the version, a link to its page                  |
| Disabled    | the version of the entry, or each version, who, when and why        |

A row opens the part in the catalog: the page of its behavior, of its endpoint
group or of its reconciler. A behavior or a group that the catalog does not have
has no page. A gohai collector has no page, so its row does not look clickable.
A link of a host opens the host, not the row.

For a role with `extension:write`, the menu of a row has `Disable <version>` and
`Disable each version`, or `Enable` when the row is disabled. A disable opens
`ExtensionDisable` (`components/domain/extension-disable.tsx`), which asks for
the reason, as `osapi client extension disable --reason` takes it. Disable is
off until the reason has text. Enable sends the version of the entry, and asks
nothing, because it undoes a disable. A refusal of the controller shows in the
dialog or on the page. The API audits each disable and each enable
([The kill switch](extensions.md#the-kill-switch)).

Above the table, **Waiting for approval** has a card for each pending entry of
`GET /api/extension/approval`, under `canCall("ListExtensionApprovals")`
([The approval of an extension](extensions.md#the-approval-of-an-extension)).
`ExtensionApprovalCard` (`components/domain/extension-approval-card.tsx`) has
the module at its version, who asked and when, and the ID of the request. It has
each extension of the module with its declared powers, in the words of
`osapi client extension approval get`. An extension that declares no power says
so. A card is not a link, so it does not look clickable. For a role with
`extension:approve`, a card has Approve and Deny, as the card of a host that
asks to join has Admit and Reject. Deny opens a field for the reason in the
card, and the button is off until the field has text. After a decision, the page
reads the approval list and the extensions again. A refusal of the controller
shows in the card. The section shows only when an entry waits.

For a role that can list the approvals, the page has two tabs, Extensions and
Approvals. Approvals, `?view=approvals`, is the whole approval list of
`GET /api/extension/approval`, pending and decided, as
`osapi client extension approval list` prints it. The cards of the pending
entries are above it. The page reads the list one time for both. A chip for each
state, with its count of `state_counts`, sets `?status=`. Each entry is a row
that is not a link:

| Column       | Value                                        |
| ------------ | -------------------------------------------- |
| Status       | `state`, with `reason` as its tooltip        |
| Module       | `module`, with `sum` as its tooltip          |
| Version      | `module_version`                             |
| Extensions   | the `name` of each of `parts`                |
| Requested by | `requested_by`                               |
| Requested    | `requested_at`                               |
| Decided by   | `decided_by`                                 |
| Decided      | `decided_at`                                 |
| Reason       | `reason`, why an admin denied or disabled it |

`/endpoints/<name>` is the one page of each endpoint group of an extension,
`EndpointPage`. It reads only `endpoints` of the catalog. It shows the title,
the doc, the name, the area and the tag of the source. Each method is a card. A
card has the HTTP method and the path, the doc, the operationId, and the
permission with whether the role of the viewer has it. It also has the fields of
the input with the place, the kind and the options of each, and the fields of
the output. Raw has the spec.

The tag of a source is `SourceTag` (`components/domain/source-tag.tsx`): the
vendor, then the `module@version` in monospace. A built-in has no tag. A tag in
a narrow cell shrinks and cuts its module, and its tooltip has the source whole.

## The Jobs page

`/jobs` lists the jobs, as `osapi client job list` does, each 10 seconds under
`canCall("GetJobs")`, in a [ListPage](#listpage-and-detailpage). Three tabs:
Jobs, Writes (`?view=writes`) and Dead letters (`?view=deadletters`). Writes
sends `writes=true`, as `osapi client job list --writes` does. Thus the reads of
the pending changes of each host do not fill it
([The job list](job-system.md#the-job-list)). The Jobs and the Writes tab show
the count of the list that is open. The Dead letters tab always shows its count,
`total_items` of the dead letter list. The dead letters tab pages with
`?offset=`, as the jobs do. Its count is the total of the API, not the count of
one page.

Under the title, a chip for each status has its count from `status_counts`, in
plain words: `Not found`, `Partial failure`. A click on a chip sets `?status=`,
and All shows each job. The counts are of all the jobs, whatever the filter. The
columns are the status, the operation, the target, Done, the time when it was
created, and the start of the job ID. The operation is `words` of the operation
in the API, such as `sysctl · create`, with its `type` in the tooltip. The
target is a `Host` with `target_host`. Done is `hosts_done` of `hosts_expected`,
such as `2/3`. The API leaves out a count of 0, so the page shows a missing
count as 0. A dead letter has the columns operation, target, deliveries, error
and time. Its operation and its target are the words and the `target_host` of
the API too. A row of a dead letter opens `/deadletters/<seq>`, the page of the
dead letter, also when the job is gone. Its Overview has what
`osapi client job deadletter get` prints. That is the operation, the target, the
error, the job, the status of the job, the deliveries, the consumer and the
time. The job is a link to the page of the job while the API gives `job_status`.
Raw is last.

A row opens `/jobs/<id>`, the page of the job. Overview is the job as
`osapi client job get` prints it, with the target, Done, Changed and each host
that answered. Changed is `yes`, `no`, or `-` when the API gives null. The table
of the hosts has a Changed column only when a host has a value. The cell of a
host with null is empty. The page has no count of the agent states of its own:
Done is the count of the API. Timeline has the events of the job, the request
that made it, and its retries and deletes by people
([The timeline](#the-timeline)). Raw is last. The header has Retry, for a job
that failed or a dead letter, and Delete, for a job that failed. Each asks
first, and shows only to a role that can call it. `GET /api/job/{id}` answers
`dead_letter`, so the page shows Retry for a dead letter of any age, and reads
no dead letter list for it. The result of a step on the Plans page links to the
page of its job.

## The timeline

The page of a thing has a Timeline tab: what happened to that thing, newest
first ([The timeline](timeline.md)). `Timeline` in
`components/domain/timeline.tsx` shows it, and `lib/timeline.ts` makes each
`TimelineItem` from an event of the API. An event has the time in a column of
its own, what happened, and who or what did it. It also has the result as a
status word, the related thing with a link to its page, a note and the error.
Details shows the fields of its record. Problems only shows the events with an
error, or with a result in the red tone.

The Timeline tab of six kinds of page reads
[the timeline of the API](timeline.md) and merges nothing. They are the pages of
an agent, a machine, a job, a reconciler, a certificate and a key of a vault.
The Changes list of a process reads it too. `useTimeline` in
`hooks/use-timeline.ts` reads `GET /api/timeline` with the filter of the thing,
each 10 seconds, under `canCall("GetTimeline")`. The controller merges the
events of the records of the thing with each change of it in the audit log. The
tab shows them in the order of the API. It reads the first page, 100 events. A
role without `timeline:read` gets no event.

| Page          | Filter of the API      | Its events                                                                            |
| ------------- | ---------------------- | ------------------------------------------------------------------------------------- |
| an agent      | `agent=<hostname>`     | its events, and the actions of people                                                 |
| a machine     | `machine=<machine ID>` | the admission events of its agent, and each admit, reject, revoke and delete          |
| a job         | `job=<id>`             | its status events, the request that made it, its retries and deletes                  |
| a reconciler  | `reconciler=<name>`    | each result of each key, and each pause, resume and run                               |
| a certificate | `certificate=<name>`   | its changes, and for `nats` the rotations that people ask                             |
| a key         | `secret=<vault>/<key>` | the write that made it, its writes and its delete                                     |
| a process     | `component=<type>`     | the rotations of its key or certificate, and each change of its keys and certificates |

An event shows the fields that the API gives:

- What happened is the `message`. A message that is empty, or only its `reason`
  such as `admitted`, shows as the reason in words, with no badge that says it
  again.
- Who made it is the `actor`: its kind, then its name, such as
  `by join-token t1`. This is the By column of `osapi client timeline list`. An
  event names who made it one time.
- The `reason` is the status word, a badge in the tone that `useStatus` gives
  it. The reason of an audit event is the result of the request: `ok`,
  `refused`, `rejected` or `failed`.
- The `host` is `on web-01`. The API gives the hostname and not the machine ID.
- An event of the audit log links to `/audit/<id>`. An event of a reconciler
  with `agent` links to `/agents/<agent>`.

The page of a process also has Events, the events that the process wrote, from a
different list
([The controller and NATS pages](#the-controller-and-nats-pages)).

## The Reconcilers page

The Reconcilers page shows the [reconcilers](reconcilers.md) of the controller,
the agents and the NATS server. It has the status and the three actions of
`osapi client reconciler`.

The page is at `/reconcilers`. Its link in the side bar shows under
`canCall("GetReconcilers")`. The page reads `GET /api/reconciler` through
`usePolling` each 10 seconds, as the other lists do. The page has no list of
names. Thus a reconciler that a later change registers, such as a loop of
[Which loops move](reconcilers.md#which-loops-move), shows with no change to the
UI.

The look of this page is the standard for each list and each page of a thing
([ListPage and DetailPage](#listpage-and-detailpage)). The chips are healthy,
paused and error, each with its count. A reconciler is `paused` when a person
paused it, `error` when it has a `last_error`, and `healthy` else. The page
prints the `status` of the API, and the chips count `status_counts`
([The framework](reconcilers.md#the-framework)). The dashboard and the side bar
count `status_counts` too. The rows are in groups by process, so the process is
the heading of each group, with its count, and not a column:

| Column    | Value                                                                      |
| --------- | -------------------------------------------------------------------------- |
| Status    | `status`: `healthy`, `paused` or `error`, with the last error as a tooltip |
| Name      | `name`, such as `hostname`, then `kind`, and the tag of `source`           |
| Runs on   | `runs_on`, the words of the API, such as `each agent: web-01`              |
| Ready     | `ready` of `keys`, such as `6/6`                                           |
| Last sync | the age of `last_run`, such as `30s ago`, or `never`                       |

`none` and `never` are the `none` tags of the API type. The CLI prints them for
an empty value. The API leaves out a `ready` of 0, so the page shows a missing
value as 0. The page of a reconciler prints `status` and `runs_on` too.

A row opens `/reconcilers/<name>`, the page of the reconciler. The page reads
`GET /api/reconciler/{name}` under `canCall("GetReconciler")`, each 10 seconds.
Under the title, the page tells what the reconciler does, from `description`,
one sentence that the reconciler gives. A reconciler of an extension has the tag
of its `source` under it. A summary line follows: where it runs, its ready keys
of its keys, such as `Ready 6/6`, its queue, its last sync and its errors. In
mode `each`, it also has the count of its hosts that have no error. The tabs:

- Timeline: the [timeline](#the-timeline) of the reconciler, from
  `GET /api/timeline?reconciler=<name>`. It has each result of each key, not
  only the last, and each pause, resume and run of a person.
- Hosts, only in mode `each`: a table with one row for each controller, agent or
  NATS server. The columns are Host, Queue, Ready, Last run and Last error.
- Keys: a table with one row for each key, as `osapi client reconciler get`
  prints it. The columns are Key, Host, Outcome, Note, Revision, Error, Retries
  and Time. The Host is the one that ran the key, in each mode: the runner sets
  it on each result (`internal/reconciler/manager.go`). The Note is the text
  that the handler gives, such as `pending removal`. The Revision is that of the
  desired state that the handler read, such as the Cluster spec, or `-`. In mode
  `each`, a key has one row for each host. The CLI prints each result as a block
  (`table:"sections"`). A table is shorter on a page, and a person can compare
  the keys. An empty list shows `No key was reconciled yet.`, the `empty` tag of
  the API. A key that is gone has no row, because its result ends with it
  ([The framework](reconcilers.md#the-framework)). The Key is a `Host` with
  `key_name` of the result: the key with the hostname in place of the machine ID
  at its end.
- Raw.

The page shows the Hosts tab, and the count of the hosts with no error, only in
mode `each`. `mode` is a string in the spec, so the page compares it with
`"each"` (`ui/src/pages/reconciler.tsx`).

The outcome is a status word, with the color that `useStatus` gives it.
`StatusTones` in `internal/cli/theme.go` gives `done` the ok tone, and `ended`
and `error` the err tone. An `ended` key does not run again until its desired
state changes, so a person must act on it. An `error` key runs again after a
backoff. On the timeline, the reason of a result is its outcome, as a badge in
the same color. `StatusTones` gives `requeue` the warn tone, as it gives
`pending`, because the key runs again soon. Thus that badge is amber. The
`Outcome` field of `KeyResult` has the tag `render:"status"`, so
`osapi client reconciler get` prints the outcome in the same color. Only the
reconcile outcomes use the words `done` and `ended`, so no other status changes
color. The catalog serves `StatusTones` as `status_tones`, so `useStatus` gives
the same colors with no change to `ui/` (osapi-io/osapi#2226).

### The actions

The header of the page of a reconciler has Run now, and Resume when the
reconciler is paused, else Pause. The menu of each result has Run now for its
key. A loop of an agent or of NATS has no button, and a reconciler with
`no_pause` has no Pause. The buttons show under `canCall("PauseReconciler")`,
`canCall("ResumeReconciler")` and `canCall("RunReconciler")`. The three
operations need `reconciler:write`, and only the admin role has it. The
operator, automation and read roles have `reconciler:read`, so they see the page
with no button. The auditor and observer roles have neither, so they do not see
the link. `osapi controller role get --name <role>` shows what a role has.

- Pause sends `POST /api/reconciler/{name}/pause`, and Resume sends
  `POST /api/reconciler/{name}/resume`. After the 204, the page reads the
  reconciler again. The manager reads `paused` from the control key in the
  bucket, not from the status that a runner writes each 5 seconds. Thus the next
  read shows the change at once. After the action, the page does not poll
  faster. The page of an agent polls faster after a drain
  ([Agents and the page of an agent](#agents-and-the-page-of-an-agent)).
- Run now sends `POST /api/reconciler/{name}/run`. Run now of the header sends
  no key, and each key that the reconciler saw goes in its queue. Run now of a
  result sends `{"key": "<key>"}`. The API answers 204 when the keys are in the
  queue, not when they are reconciled. Thus the button shows `queued`, as the
  CLI prints, until the next read. The result of the key changes at a later
  read. A paused reconciler keeps the keys in its queue until a Resume. In mode
  `each`, each controller that runs the reconciler gets the key. Thus the two
  rows of one key in two controllers do the same Run.
- A refusal shows the `error` of the answer in an `ErrorBanner`, as on the
  Secrets page.

Pause and Run now ask first, and Resume does not
([A question before a change](#a-question-before-a-change)). A pause stays until
a Resume, also after a restart of the controller, and the status shows `paused`.

The page has no field for a key that is not in the results.
`osapi client reconciler run --key` takes any key.

### Audit and spans of the page

The page adds no route and no change of state on the controller. Each call goes
through a route that exists, so the audit entries and the spans are the ones of
that route. The audit middleware, `internal/controller/api/middleware_audit.go`,
writes one entry for each request outside `/api/health`, `/metrics` and `/mcp`.
The entry has the user, the roles, the method, the path and the operation ID of
the route, such as `PauseReconciler`. It also has the request, the status, the
duration and the trace ID. The manager of the reconcilers starts a span under
the span of the request:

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

The page adds no command and no SDK service. `description` is a field of
`ReconcilerStatus` and `ReconcilerDetail`. Thus `osapi client reconciler get`
prints it, and the `--json` answer of `list` and `get` has it. The pages of the
two commands in the docs show it. The `osapi-operations` skill names
`osapi client reconciler` in its `references/fleet.md`. The page of the UI in
the docs, `docs/docs/sidebar/architecture/ui.md`, has a
`### Reconcilers (/reconcilers)` section.

### Files and tests

- `ui/src/pages/reconcilers.tsx`: the list, in groups by process.
- `ui/src/lib/reconciler.ts`: the name of a process in words, `processLabel`.
- `ui/src/pages/reconciler.tsx`: the page of one reconciler, its poll and its
  actions.
- `ui/src/components/domain/reconciler-detail.tsx`: the hosts and the results of
  one reconciler. It gets the handler of each action from the page, as
  `AdmissionCard` gets `canWrite`. Thus `reconciler-detail.test.tsx` renders it
  with no page, under `WithCatalog`, which gives the colors of the status words.
  The table of the hosts shows only with its data. No Run shows without its
  handler.
- The routes in `App.tsx`, and the link in `hooks/use-nav-groups.ts`.

A click-through in the lab ([AGENTS.md](../../AGENTS.md#use-the-lab)) checks the
page, its actions, its roles, and the audit entries and the spans of its calls.

## The rollout page

`/rollout`, Fleet > Rollout, is the page of the rollout of the Cluster spec, a
[DetailPage](#listpage-and-detailpage). It reads `GET /api/cluster/rollout`
under `canCall("GetClusterRollout")` each 10 seconds, as
`osapi client cluster rollout get` prints it
([The rollout](reconcilers.md#the-rollout)). The title has the state of the
rollout as a `StatusBadge`. The line under it has the revision and the failures
of `max_failures`, such as `Failures 1 of 1`. It also has the count of the hosts
in each state of `state_counts`. A spec with no plan shows
`The Cluster spec has no rollout.`, the `empty` tag of the API.

The Batches tab has one section for each batch, with its number, its state, its
start and its end. A section has its gates, each with its kind, its state, who
decided and when, and the reason of a denial. Then it has a table of its hosts:

| Column     | Value                                                                          |
| ---------- | ------------------------------------------------------------------------------ |
| Status     | `state` of the host, with the color that `useStatus` gives it                  |
| Host       | a `Host` with the `hostname`, or the address, and a link to its agent          |
| Upgrade    | `from` to `to`, the versions of the upgrade of the host                        |
| Step       | `step` of a host that upgrades, with the count of `jobs` in the step `quiet`   |
| Started    | the age of `started`, the start of the upgrade of the host                     |
| Error      | `error`, why the update failed or why the host is held                         |
| Ended      | the age of `at`, the end of the host                                           |
| Migrations | each migration of `migrations`, with its number, its name, its state and `why` |

The Migrations tab shows `GET /api/cluster/migration` under
`canCall("ListClusterMigrations")`, each 10 seconds, as
`osapi client cluster migration list` prints it
([The migrations of a release](install.md#the-migrations-of-a-release)).
`ClusterMigrations` (`components/domain/cluster-migrations.tsx`) has a table of
the hosts:

| Column     | Value                                                                                                  |
| ---------- | ------------------------------------------------------------------------------------------------------ |
| Host       | a `Host` with `host`, and a link to its agent when `agent` is true                                     |
| Agent      | `agent`, `yes` or `no`                                                                                 |
| Migrations | each migration of `migrations`, with its number, its name, its state, `why` and each line of `changes` |
| Note       | `note`, why the host has no state or no plan, or `none`                                                |

A failed read of the list shows its error in an `ErrorBanner` with Retry, above
the last answer when the tab has one.

For a role with `canCall("GetClusterMigration")`, each migration has `plan ›`.
It reads `GET /api/cluster/migration/{name}` one time, and shows the answer
under the table, with the same columns, as `osapi client cluster migration get`
prints it. A second click closes it. The page does not poll the plan, because
each read sends a job to each host where the migration did not run. A failed
read of the plan shows its error under the table.

Raw is the last tab.

Above the batches, a card of the gate that waits for an admin has its batch, its
ID and since when it waits. `RolloutGateCard`
(`components/domain/rollout-gate-card.tsx`) has the look of the card of an
extension that waits for its approval. For a role with
`canCall("ApproveClusterGate")` and `canCall("DenyClusterGate")`, the card has
Approve and Deny. Deny opens a field for the reason in the card, and the button
is off until the field has text. A refusal of the controller shows in the card.
The header has Resume when a host is `failed` or `held`, or a gate is denied,
under `canCall("ResumeClusterRollout")`. Resume asks first
([A question before a change](#a-question-before-a-change)), and sends the
revision that the page read. A refusal shows in an `ErrorBanner`. After each
204, the page reads the rollout again.

The page of the `cluster` reconciler, the loop that runs the rollout, has a link
`Rollout →` in its summary line. The page of an agent whose machine ID is in the
plan has a row Rollout. The row has the number of its batch, its state and a
link to the page. The page of an agent reads the rollout one time, with no poll.

`osapi cluster status` reads the same route, and prints the same states. With
`--watch` it shows them in the
[live view of the CLI](cli.md#the-live-view-of-a-long-command).

The page adds no change of state of its own. Each call is a route of the
`cluster` group, with its audit entry and its spans
([Audit, spans and metrics of a rollout](reconcilers.md#audit-spans-and-metrics-of-a-rollout)).
The files are `ui/src/pages/rollout.tsx` and its test,
`components/domain/rollout-gate-card.tsx`, `components/domain/rollout-of.tsx`
for the row of an agent, the route in `App.tsx`, and the link in
`hooks/use-nav-groups.ts`.

## Crypto

`/crypto` tells whether each process of osapi uses approved algorithms in FIPS
140-3 mode, and why not. It is a [ListPage](#listpage-and-detailpage) on
`GET /api/pki/tls`, the sections that `osapi client pki tls list` prints, under
`canCall("ListPKITLS")`. The Crypto link of the side bar and the FIPS row of the
dashboard need the same operation. Thus a role without `pki:read` has no link to
a page that it cannot read. Each section is one process, with `fips_mode` and
`fips_approved` as the health status and the agent list have them
([Crypto](crypto.md)). A component that reports no crypto has neither, and no
row. The line under the title counts the processes whose `fips_approved` is
true, such as `5 of 6 processes use approved algorithms in FIPS mode`. It also
names the Go Cryptographic Module. It gives the version of a frozen module, or
says that the module is the one of the toolchain.

- The chips are Approved in FIPS mode and Not approved in FIPS mode, each with
  its count. The page counts them from `fips_approved`, as the line under the
  title does. Thus a process in mode `on` with a listener that is not approved
  is not approved.
- The rows are in groups by kind: the controller, NATS, then the agents, as the
  Reconcilers page has them by process. In a group, a process that is not
  approved is first.
- The status of a row is `FIPS <fips_mode>`: green when `fips_approved`, else
  amber. The columns are Host, Module, Go, and Why not in FIPS mode, the
  `reasons` of the section. A row opens the page of its process.
- Uses, after the table, has one row for each name, algorithm, standard and
  verdict that the API gives for a use of crypto. A row has what it protects,
  the algorithm, the standard that it meets, and where it runs. Its status is
  the `verdict`, with the `reason` as a tooltip. The `verdict` is
  `approved in FIPS mode`, `approved in FIPS mode but refused in only mode`, or
  `not approved in FIPS mode`. Its color is the tone that `status_tones` gives
  the whole verdict ([Color](#color-one-palette-with-the-cli)). Red is not
  approved, amber is refused in only mode, and green is approved. The red rows
  are first, then the amber rows. The page also puts the same use of each
  process in one row. Where names the controller and NATS, each a link to its
  page, and counts the agents.
- Show details opens one card with four parts. They tell what FIPS 140-3 means
  here, what makes osapi compliant, how NATS protects the data, and the
  post-quantum crypto of today and next. The first part names the `module` that
  the processes report, as the line under the title does. [Crypto](crypto.md) is
  the source of the four parts, and the page has a copy of their text.

The FIPS badge of an agent and the FIPS line of a card show the mode from
`fips_mode` and `fips`. Their color comes from `fips_approved`. The badge is
green when it is true, else gray. The line is gray when it is true, else amber.
The tooltip has each gap of the `crypto` report. The FIPS row of Health on the
dashboard opens this page.

## Certificates

`/certificates` lists each certificate of the fleet, the first to expire first,
in the order of `GET /api/pki/cert`, under `canCall("ListPKICerts")`, in a
[ListPage](#listpage-and-detailpage). The status of a row is the `expiry` of the
API: `ok`, `soon` at 30 days or less, `expired`, or `unknown`. The chips are
those words, each with its count from `expiry_counts`
([Crypto](crypto.md#what-a-report-has)). A chip with a count of 0 does not show.
Expires is `days_left` in words, such as `in 89 days`, with the time in the
tooltip.

A row opens `/certificates/<host>/<name>`. The page reads one certificate with
`GET /api/pki/cert/<name>?hostname=<host>`, as `osapi client pki cert get` does,
and not the list. The status of the page is its `expiry`. Overview has the
fields of the answer. Timeline is [the timeline](#the-timeline) of the
certificate, `GET /api/timeline?certificate=<name>`: its changes in the audit
log, and for `nats` the rotations that people ask (`POST /api/pki/nats`). An
agent host keeps no audit log, so the certificate of an agent has no event.

The TLS line of a card reads `expiry` and `days_left` of the TLS section:
`cert 62d`, `cert expired`, or `no certificate` when `days_left` is null. The
page of a process shows it too. Its color is the color of `expiry`. The page of
an agent has a Certificate row. It shows `soonest` of
`GET /api/pki/cert?hostname=<host>`, the certificate of its host that expires
first, in red when its `expiry` is not `ok`. The Certificates row of the
dashboard shows `soonest` of the fleet.

## The controller and NATS pages

`/controller/<host>` and `/nats/<host>` show one process, from its entry of the
registry in `GET /api/health/status`, under `canCall("GetHealthStatus")`. The
Health rows and the cards of the dashboard open them. The header has the host,
the status, the age of the process, and the version, short, with the full
version in the tooltip.

- Overview has the card of the dashboard in full. It has the status and the
  conditions, the age, the version, FIPS, CPU and memory. It also has the NATS
  line, the TLS summary, and each component with its dot, address, URL and
  error. It also has the rotation, as `osapi client pki key get` and
  `osapi client pki nats get` print it. The controller reads `GET /api/pki/key`,
  and NATS reads `GET /api/pki/nats`, each under its own `canCall`. The rotation
  has the current and the next fingerprint, and the time of the request, of the
  start and of the switch. It has a refusal, when there is one. A table lists
  each agent that the switch waits for, and whether it has the next one.
- Timeline has two lists, as the CLI has two commands. Events reads
  `GET /api/health/timeline` for the component and its host, as
  `osapi client health timeline list` prints it. It has the starts and stops of
  the process, the changes of its health, its leases and the rotations of its
  certificates. It shows under `canCall("GetHealthTimeline")`. Changes reads
  `GET /api/timeline?component=controller` or `component=nats`
  ([The timeline](#the-timeline)). Each change is an audit event, so Changes
  shows under `canCall("GetTimeline")` and `canCall("GetAuditLogs")`. It has the
  certificates and the keys that osapi made or rotated. It also has the
  rotations that people asked: `POST /api/pki/key` for the controller, and
  `/api/pki/nats` for NATS. The tab shows when the role can read one of the two.
- Raw has the entry of the registry.

## The Traces page

`/traces` finds a trace by its ID, because the API has no list of traces.
`/traces/<id>` shows the span tree of a request, from
`GET /api/telemetry/trace/{id}` under `canCall("GetTrace")`
([Reading a trace through the controller](observability.md#reading-a-trace-through-the-controller)).
The page prints what the API gives and makes no value of its own. The trace has
`started`, `duration`, `services` and `failed_spans`. Each span has its
`status`, such as `404 not found`, and its `duration`. The bar of a span has the
color of its status, as `useStatus` gives it, so a 4xx code is amber. The API
gives no status for the whole trace, so the page has none. The page only lays
out the bar of each span against the whole trace.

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
components. They do not render a whole page against the API.

The flow tests in `ui/flows` do. Playwright runs them in Chromium against the
controller and the agent of the integration suite, which serve the UI that the
binary embeds. `TestMain` of the suite starts the two.
`test/integration/ui_test.go` gives Playwright the URL, a token of the role
admin, a token of the role read and the host of the agent. Its build tag `ui`
keeps it out of each run of `runs.txt`. `just react-flows` builds the UI and
runs them, on Linux only, because the agent does not run on macOS. The check
`react-flows` of the UI Flows workflow runs them on each pull request that
changes `ui/` or `test/integration/`. Each test of `ui/flows/flows.flow.ts`
names the flow that it covers.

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

These rules of [the design system](#the-design-system) have a test in
`bun test`:

| Test                                   | Fails when                                                                     |
| -------------------------------------- | ------------------------------------------------------------------------------ |
| `components/ui/data-table.test.tsx`    | a row with no click looks clickable, or a row with one ignores Enter and Space |
| `components/layout/list-page.test.tsx` | a row with no page looks clickable, or a row with a page has no → at its end   |
| `components/ui/stat-card.test.tsx`     | a tile with a page has no →, or a tile with no page changes on hover           |
| `components/ui/modal.test.tsx`         | the modal has no role `dialog`, Esc does not close it, or the focus leaves it  |
| `components/ui/health-dot.test.tsx`    | the dot has no text for a screen reader                                        |
| `components/ui/error-banner.test.tsx`  | Retry does not call its handler                                                |
| `components/ui/raw-view.test.tsx`      | the text is not the JSON of the value, or copy does not copy it                |
| `components/domain/host.test.tsx`      | a machine ID with a hostname does not show it, or its tooltip has no ID        |
| `sdk/fetch.test.ts`                    | a 401 with a token does not sign out with the reason, or a 403 signs out       |
| `pages/dashboard.test.tsx`             | a tile is not a link to its page, or an error hides the tiles                  |

The type check fails an `IconButton` with no `label`. The API changes that the
pages read have their own tests:

- [the timeline](timeline.md#tests)
- `ready` ([The framework](reconcilers.md#the-framework))
- the hosts of a job and `writes` ([The job list](job-system.md#the-job-list))
- `admitted`
  ([Observability](observability.md#a-sub-component-has-an-address-and-a-url))

A click-through in the lab checks each flow that changed. A person signs in, and
then the agent continues ([AGENTS.md](../../AGENTS.md#use-the-lab)):

- On the dashboard, each count of Needs you, each row of Health and each line of
  Needs attention opens its page. The filter is in the URL.
- Each group of the side bar shows only the links of the role.
- A token that expires sends the page to sign-in with the reason.
- The page of an agent shows its tabs. A drain asks on the page and on a card,
  and an undrain does not.
- The Jobs page has the status chips and All. A row opens the page of its job,
  with its Timeline and Raw. The Dead letters tab pages, and the page of an old
  dead letter has Retry.
- The Audit page shows a count on Changes and on With reads, with either list
  open.
- The drain of a host is an event on the Timeline of its agent. Problems only
  and Details operate, and the event names who made it one time.
- The Timeline tab of a machine, a job, a reconciler and a certificate has
  events. An event of the audit log links to its entry. The Timeline tab of the
  controller and of NATS has Events and Changes.
- The Plans page flags a host of a label with the rule of the controller, such
  as `group:web` for a host with `group=web.dev`.
- The Traces page shows the status of a request that answered 404 as amber, and
  no status of its own for the trace.
- The Reconcilers page shows the groups. A row opens its page. A pause and a run
  ask, and a resume does not.
- On the page of a machine, a revoke and a delete ask.
- Crypto counts the processes approved in FIPS mode, and its chips select them.
- Tab moves to a row, Enter opens it, and Esc closes a modal.
- The computed text sizes of each page are on the scale, and none is below 12px.
  The Behaviors pages and the shared components that
  [the type scale](#the-type-scale) names are the exceptions.

The pages add no change of state of their own. Each action goes through its
route, which writes its audit entry and its spans
([Audit and spans of the page](#audit-and-spans-of-the-page)). Thus the
click-through also finds an entry for each action on the Audit page, and its
trace on the Traces page. Undrain the host and resume each reconciler at the
end.

## What a user learns of the UI

The page of the UI in the docs, `docs/docs/sidebar/architecture/ui.md`, has a
section for each page with its path, the paths of [Navigation](#navigation)
included. It tells the groups of the side bar, the sections of the dashboard and
what each opens, and the Timeline tab. It also tells Agents and the page of an
agent, the Jobs page and the page of a job, Certificates and Crypto. A new field
is in the pages of its commands.

## Where this connects

[Behaviors](behaviors.md#generated-and-committed) tells what the client comes
*from*, and the checks that hold the full specification to the server.
[The timeline](timeline.md) is the list of the CLI and the API. Each Timeline
tab of the UI reads it ([The timeline](#the-timeline)).

______________________________________________________________________

Written from `ui/`, `internal/controller/api/ui/`,
`internal/controller/endpoints/catalog/` and
`internal/controller/endpoints/reconcilers/`.
