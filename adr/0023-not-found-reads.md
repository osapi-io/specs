# 0023. A read that finds nothing is an answer, not a failure

- Date: 2026-12-12
- Status: accepted

## Context

On the lab controller, 836 of 919 failed jobs were reads whose answer was "not
found". Examples are a read of a service, a package or a user that the host does
not have. The job list, the dashboard and osapi-orchestrator counted them as
failures. On 6 December 2026 the read of `managedfile` got three states for the
same reason: `missing`, `unmanaged` and `managed`.

## Decision

A read, a get or a list, whose provider error wraps `provider.ErrNotFound` ends
in its own terminal status, `not_found`, as `skipped` does. It is not a failure,
and the API still answers 404. A write or an action on an item that is not there
stays `failed`, because the change that the caller asked for did not occur.

## Rejected alternatives

- The cause in the status key, with the job still `failed`. The lists and the
  dashboard still counted the answer as a failure.
- `not_found` for each method. A workflow must stop when a write finds no item.

## Consequences

The job model changed: the statuses, the failure rule of osapi-orchestrator and
the SDK. A test that reads an item that is not there leaves no failure behind.

## Sources

- https://github.com/osapi-io/osapi/issues/2209#issuecomment-7657195584
- https://github.com/osapi-io/osapi/issues/2209#issuecomment-7657589982
- https://github.com/osapi-io/osapi/issues/1963#issuecomment-7473767048
- [Which answers are not_found](../components/osapi/job-system.md#which-answers-are-not_found)
