# 0029. One word, timeline, names what happened to a thing

- Date: 2026-12-21
- Status: accepted

## Context

The UI said Activity. The card of an agent and the API said timeline. A round
added an event list, and the reconcilers had a history. Thus one list had four
names, and Simplified Technical English uses one word for one thing.

## Decision

The list of what happened to a thing is a timeline, in the UI, the CLI, the API
and the docs. One entry of it is an event.

## Rejected alternatives

- Activity, history and event list. Each was already in use for the same list.

## Consequences

A new endpoint is `/…/timeline`, a new command is `… timeline`, and a tab is
Timeline. A reviewer finds a different word for this list. The controller merges
the events of a thing, and the UI merges nothing
([ADR 0030](0030-api-computes-values.md)).

## Sources

- [The timeline](../components/osapi/timeline.md)
- [The timeline of the UI](../components/osapi/ui.md#the-timeline)
