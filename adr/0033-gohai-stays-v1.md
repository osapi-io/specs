# 0033. gohai stays on v1

- Date: 2026-12-26
- Status: accepted

## Context

gohai is v1. apidiff finds 23 incompatible changes in `pkg/gohai`, and 32 in
`pkg/gohai/collector`, from v1.20.0 to v1.30.0. A proposal was a CI check that
fails an incompatible change against the last tag, after the initial version of
osapi.

## Decision

gohai stays on v1.x, and does not move to v2. No CI check guards the v1 API. A
minor release can change the API, as it does today.

## Rejected alternatives

- A v2 module path. Only osapi depends on gohai, and it takes each change with
  its bump of gohai.
- An apidiff check in CI. It blocks changes that cost nobody outside the
  organization.

## Consequences

osapi takes each change of the API of gohai with its bump. A reviewer does not
ask for apidiff, gorelease or a v2 of gohai.

## Sources

- https://github.com/osapi-io/gohai/issues/883#issuecomment-8101560611
