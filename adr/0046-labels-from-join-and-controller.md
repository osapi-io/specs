# 0046. The join and the controller decide the labels of an agent

- Date: 2026-12-28
- Status: superseded by [0084](0084-a-host-is-one-object.md)

## Context

The labels of an agent select the hosts of a label target, and the agents that
the job key of a secret is sealed to. They also select the hosts that the scope
of a token and of a vault cover. The job client took them from the registration
of the agent. Thus a label that an agent set in its own config could open the
secrets of a job for that label.

## Decision

The labels that count come from the join and the controller. They are the labels
of the join token in the admission record, then the labels of the signed config
of the agent over them. Only a registration that the admitted key of the agent
signed has them. One set of labels counts in each place on the controller.

## Rejected alternatives

- The labels that the agent reports. The agent then decides who opens a secret.
- One set for the secrets and a second set for the targets. A target check could
  accept a label that a secret then refuses.

## Consequences

A label that only the agent reports is in `reported_labels` of the API. The CLI
shows it as Reported labels, and the UI shows it with a dashed border. On the
agent, a label of the join token wins over a label of `agent.labels` with the
same key.

## Sources

- https://github.com/osapi-io/osapi/pull/2393
- https://github.com/osapi-io/specs/pull/988
- [The labels that count](../components/osapi/agent-join.md#the-labels-that-count)
