# 0053. Each controller reads the jobs from an index in its memory

- Date: 2026-12-29
- Status: superseded by [0091](0091-one-job-for-each-host-subject.md)

## Context

The job list, the queue summary of health status and the timeline read the job
store, `job-queue`. Each read listed each key of the store: the records
`jobs.<id>`, the status events `status.<id>.<event>.<host>.<time>` and the
responses `responses.<id>.<host>.<time>`. A mutex let only one list run at a
time. Two lists of a large store passed the 64 MiB that the connection of the
controller can hold.

The keys grow with the hosts. A job writes about three status events and one
response for each host that it reaches. Thus one job to `_all` on 1000 hosts
writes about 4000 keys.

In the lab, the store had 136,441 keys, 106 MB, with a TTL of one hour. A heap
profile of NATS had 53% in `StoreMsg.copy`, from `fileStore.LoadNextMsg` and
`consumer.getNextMsg`. A CPU profile of 20 seconds had 61% in the consumers of
`KV_osapi-job-queue`. In 20 minutes, the timeline got 57 requests and health
status got 50. Each page of the timeline listed the store one time for each of
its two statuses. The requests waited for the mutex: `/api/timeline` was slow,
and `just int` on five VMs got 500 and 502.

`just scale-test 1000 100` in osapi runs 1000 simulated agents on one NATS
server, and sends 100 jobs to `_all`. Then it reads the store as the API does,
each read ten times, and then all thirty reads at the same time:

| Measure                                       | Before           | After        |
| --------------------------------------------- | ---------------- | ------------ |
| keys of the store                             | 420,155          | 420,155      |
| a page of the timeline, p50 and max           | 8.96 s, 9.05 s   | 5 ms, 502 ms |
| a page of the job list, p50 and max           | 38.94 s, 39.06 s | 35 ms, 91 ms |
| health status, p50 and max                    | 861 ms, 871 ms   | 5 ms, 7 ms   |
| the thirty reads at the same time             | 104.6 s          | 222 ms       |
| CPU of the NATS server in the reads           | 222 s            | 0.88 s       |
| CPU of the process in the reads               | 1494 s           | 5.5 s        |
| allocations of the NATS server, the whole run | 60.6 GB          | 14.8 GB      |
| heap of the NATS server 30 s after the reads  | 45 MiB           | 46 MiB       |

The max of the timeline is the first read, which starts the index. Its watches
read the 420,155 keys in about 0.5 s. Just after the reads, the heap of NATS was
799 MiB, with the blocks of the store in its cache. After 30 seconds, it was 46
MiB. `go tool pprof -top -focus=nats-server/v2/server` on the CPU profile of the
reads gives the CPU of the NATS server.

## Decision

Each controller keeps an index of the jobs in its memory. Two watches of
`job-queue` fill it, one of `jobs.>` and one of `status.>`. The index gets each
record and each event one time, when the store writes it. For each job, it keeps
the fields of the record, the status of each host and the newest event.

The job list, the counts of each status, health status, the timeline and the
removal of a full store read the index. A page of the list reads only the record
of each of its jobs. Only a get reads the events and the responses of its one
job. No request lists the keys of the store.

The agents write their events as before, each to a new key. Thus a broadcast to
many hosts has no key that two writers change. The `job-index` reconciler starts
the watches, and starts them again when one ends
([ADR 0027](0027-loops-are-reconcilers.md)).

An index in memory gives the order, the filters and the counts of a page with no
read of the store. It reads each key one time, and the record of a job stays the
signed definition that the controller writes one time.

## Rejected alternatives

- One writer, the controller, that folds the status events of the agents into a
  summary in the record of the job. The record is the signed definition that
  each agent reads and runs. A fold writes it again, signed, at each change of
  the status, with `expected`, which has one hostname for each host. A summary
  gives the status of one job with one read, but it does not give the order or
  the counts of the jobs. Thus a list of the failed jobs, and the counts of each
  status, still read the record of each job.
- A stream of timeline events, read by time from a start sequence. It gives the
  timeline one page at a time, but it is a new store, with a writer at each
  change of a status. It does not help the job list or the counts.
- Counts of each status that the controller keeps and builds again at its start.
  A count changes when the status of a job changes, so the counter must know the
  status of each job. That is the index, and the index gives the counts.
- The counts of the subjects of the stream, `StreamInfo` with a subjects filter.
  The answer has one entry for each subject that matches, and each event is a
  subject. Thus the answer grows with the keys, as the list did. The status of a
  job is the highest status of each of its hosts, which a count of subjects does
  not give.

## Consequences

- The start of a controller reads each record and each status event of the store
  one time. A read waits until the two watches gave each key. NATS then loads
  each block of the store in its cache, for some seconds.
- The store removes a key at its TTL, and a purge removes a key, with no event.
  Thus the index takes out a job whose record is older than the TTL. The
  controller that removes jobs from a full store takes them out of its own
  index. A different controller counts them until the TTL of their records.
- An item of the job list has no state, event or response of a host. Only
  `job get` has them.
- The index keeps one entry for each job and one status for each host of a job.
  The memory of the controller grows with the jobs in the TTL, not with the
  reads.
- The index changes no state, so it writes no audit entry. Each run of
  `job-index` is a `job.index` span with the count of the jobs in the index. The
  failed jobs of the timeline are a `job.failed` span.

## Sources

- [The index of the jobs](../components/osapi/job-system.md#the-index-of-the-jobs)
- [What a request reads](../components/osapi/timeline.md#what-a-request-reads)
