# 0030. The API computes each value that a person reads

- Date: 2026-12-21
- Status: accepted

## Context

The UI computed some values in the browser. Examples are the words of an audit
entry, the timeline of a thing, the verdict of the crypto and the status of an
HTTP span. The CLI could not show them, so the CLI and the UI showed different
data.

## Decision

A value that a person reads comes from the API. Examples are a word, a count, a
merge of records, a verdict and a status. The CLI prints it, and the UI shows
it. Neither makes it again. The UI only renders and lays out.

## Consequences

A change of the UI that needs a derived value adds it to the API and the CLI
first. A reviewer finds a client that maps or merges the data of the API. Where
the UI still derives a value, the page of its subject says so.

## Sources

- [Output comes from the output type](../components/osapi/cli.md#output-comes-from-the-output-type)
