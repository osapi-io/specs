# 0038. The dot of an extension name stays in each name

- Date: 2026-12-27
- Status: accepted

## Context

The name of an extension is `<vendor>.<name>`, and a built-in name has no dot.
Thus the two cannot clash. The name goes into a route, a permission, a setting,
an environment variable, the name of a step and a NATS bucket.

## Decision

The dot stays in each name that can hold it, because a path segment names one
resource: `/api/node/{hostname}/acme.hello`, as `sysctl` is one resource. The
permission is `acme.hello:read`. The setting is `behaviors.acme.hello.<key>`,
with `OSAPI_BEHAVIORS_ACME_HELLO_<KEY>`. A name that cannot hold a dot, such as
a NATS bucket, maps it to one reserved character that no name has. Thus the map
is reversible. Validation refuses a vendor with the name of a built-in.

## Rejected alternatives

- A route `/acme/hello`. It makes a level `/acme` that no request can get, and
  it clashes with the `/{key}` routes of a built-in.
- A prefix `/extensions/`. It puts how a part is built into its address.

## Consequences

A dot is an unreserved character of a URI (RFC 3986), so a route needs no
encoding. The name of a plan step and the link of a step keep the dot.

## Sources

- https://github.com/osapi-io/osapi/issues/2343#issuecomment-8129728610
- [A name with a dot](../components/osapi/extension-kit.md#a-name-with-a-dot)
