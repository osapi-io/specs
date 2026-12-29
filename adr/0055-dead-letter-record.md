# 0055. The controller keeps a record of the job of each dead letter

- Date: 2026-12-29
- Status: accepted

## Context

When a consumer delivers a message `agent.consumer.max_deliver` times with no
acknowledgement, NATS writes a max deliveries advisory to the dead letter
stream. The advisory has the consumer, the count of the deliveries and the
sequence of the message in the jobs stream. It does not have the job. The list
of the dead letters read the job ID from the message of the jobs stream, then
read the job from the job store.

The message and the job go after one hour, at `nats.kv.ttl`. The advisory stays
for seven days, at `nats.dlq.max_age`. In the lab, a dead letter 15 hours old
showed `Unknown operation` and no target. Its row on the Jobs page did not open,
because the UI opens a row only when the row has a job ID.

## Decision

The `dead-letters` reconciler runs in each controller, in mode `each`. It reads
each new advisory of the dead letter stream while the jobs stream and the job
store still have its job. It writes a record of the job to the reconcile bucket,
under `deadletters.<seq>`. The record has the job ID, the target, the type of
the operation and the error of the job. The list of the dead letters, and the
page of one dead letter, read the record. The record goes when the dead letter
stream does not have its advisory any more. Thus a dead letter shows its job for
as long as the dead letter stays.

## Rejected alternatives

- A longer `nats.kv.ttl`. Each job then stays longer, and the job store fills
  with jobs to keep the few that become dead letters.
- A new bucket with the TTL of the dead letter stream. It needs a setting, a
  permission and a step of the setup, for a few records. The reconcile bucket
  already holds the records of the reconcilers, and the controller writes it.
- A record in memory, as the index of the jobs has. A restart of the controller
  loses the records of the jobs that are gone.
- A record that the controller writes when it sends the job. The controller does
  not know which job becomes a dead letter, so it writes a copy of each job.
- The data of the operation in the record. It can hold a secret, and the record
  stays seven days. The type of the operation gives the words that the list
  shows.

## Consequences

- A dead letter whose job went before a controller read the advisory has no
  record. This occurs when no controller runs for `nats.kv.ttl`.
- Two controllers write one record, because each write is a create.
- The record copies what the job store has. It changes no state that a person or
  an agent set, so it writes no audit entry. Each run of the reconciler is the
  span `job.deadletter.record`.
- Each dead letter has a page in the UI and `osapi client job deadletter get`,
  also when its job is gone.

## Sources

- [A job that used up its deliveries is a dead letter](../components/osapi/job-system.md#a-job-that-used-up-its-deliveries-is-a-dead-letter)
