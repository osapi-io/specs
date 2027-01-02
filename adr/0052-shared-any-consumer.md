# 0052. The agents share one consumer of \_any, and each agent has one consumer

- Date: 2026-12-29
- Status: superseded by [0091](0091-one-job-for-each-host-subject.md)

## Context

Each agent made a durable consumer on the jobs stream for each subject that it
takes, for reads and for changes. The subjects were `_any`, `_all`, its machine
ID and each prefix of each label. Two problems came from this:

- A job to `_any` ran on each agent. Each agent had its own consumer of
  `jobs.<kind>._any`, and NATS gives each consumer each message. In the lab,
  `osapi client node hostname get --target _any` ran on all six agents:
  `hosts_expected` 1, `hosts_done` 6, six responses and 18 timeline events. The
  catalog says "One agent, any that is free, answers."
- The number of consumers grew with the agents and with their labels. An agent
  with three labels made 12 consumers, thus 1000 agents made 12000 on one
  stream. NATS runs about five goroutines for each consumer: in the lab, 729 for
  142 consumers.

NATS also gives a stream with no limit of its own a limit of 1000 consumers
(`DefaultMaxConsumers` of nats-server v2.15). The account of osapi has no limit,
and NATS counts that as no limit set. Thus the jobs stream takes 1000 consumers:
83 agents with three labels. A run of the scale test below stopped at 1000
consumers, and the agents after them had no consumer.

nats-server v2.15.4 takes a list of filter subjects on one consumer
(`FilterSubjects`), and it changes the list of a consumer that exists.

`just scale-test 1000` in osapi ran 1000 simulated agents with three labels on
one NATS server, with a pause of 15 seconds before each job. The run of the old
consumers removed the limit of the server:

| Measure                 | One consumer for each subject | Two for each agent |
| ----------------------- | ----------------------------- | ------------------ |
| consumers of the stream | 12000, made in 23 s           | 2002, made in 2 s  |
| heap of NATS, about     | 250 MiB                       | 46 MiB             |
| goroutines of NATS      | 50000                         | 10008              |
| a job to `_any`, p50    | 260 ms, on 1000 hosts         | 12 ms, on one host |
| a job to `_all`, p50    | 7.3 s                         | 620 ms             |

## Decision

- `_any` has one durable consumer of each kind, `<name>_query_any` and
  `<name>_modify_any`. Each agent pulls from it, thus NATS gives each job to one
  agent. An agent that cannot run the job gives it back at once (Nak), and NATS
  gives it to the next agent, up to `agent.consumer.max_deliver` times. Such an
  agent is drained or cordoned, or its build or its platform does not have the
  operation. A job that no agent takes is a dead letter, and its row is
  `timeout`, as for a job that no agent consumes.
- Each agent has one durable consumer of each kind,
  `<name>_<kind>_<machine id>`. Its filter subjects are `_all`,
  `host.<machine id>` and each prefix of each label. When the labels change, the
  agent changes the filters of the consumer.

Thus the stream has two consumers for each agent and two more, whatever the
labels. `nats.stream.max_consumers`, 25000 by default, sets the limit of the
jobs stream: two for each agent of a fleet of 10000, with room.

## Rejected alternatives

- A push consumer of `_any` with a queue group. The agent pulls through
  nats-client. A pull consumer with many pullers also gives each message to one
  of them.
- The old consumers, with a check that drops each answer of `_any` after the
  first. Each agent still runs the job, and the number of consumers stays.
- A controller that selects one agent for `_any`. The controller does not know
  which agent is free. NATS gives the job to an agent that pulls, and an agent
  pulls only when it has a free place among its `agent.max_jobs`.

## Consequences

- A broadcast still costs one result for each host. A job to `_all` or to a
  label writes the status events and the response of each agent that it reaches.
  The controller collects one row for each host. Only the number of consumers
  falls.
- The shared consumer holds one pull request of each agent. NATS refuses a pull
  request past the `MaxWaiting` of the consumer, 512 by default, and it does not
  change `MaxWaiting` on a consumer that exists. Thus
  `agent.consumer.max_waiting`, 10000 by default, sets it. The consumer keeps
  the highest value of the agents. An agent with a higher value makes the
  consumer again. An agent with a lower value updates the consumer with the
  config of the agent, and the consumer keeps its `MaxWaiting`. Thus agents with
  different values do not remove the consumer of each other. To lower the value,
  a person sets it on each agent, then deletes the consumer.
- NATS delivers a job of `_any` at most `agent.consumer.max_deliver` times in
  all, to each agent that gives it back too. On a fleet where few agents can run
  the job, it can become a dead letter while one agent could run it.
- A change of the filters keeps the position of the consumer. Thus a label that
  an agent gets while it runs takes only the jobs that come after the change.
  The agent applies the controller's config of the agent before it starts its
  consumers, so the first filters have those labels too.
- No code removes the consumers of the old names. They expire after
  `agent.consumer.inactive_threshold`, 24 hours by default.
- `just scale-test` in osapi measures the consumers, the heap of NATS and the
  latency of each target with simulated agents.

## Sources

- [The consumers of an agent](../components/osapi/job-system.md#the-consumers-of-an-agent)
- https://github.com/osapi-io/osapi/pull/2402
