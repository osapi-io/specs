# 0057. An audit sink is an extension kind

- Date: 2026-12-29
- Status: accepted

## Context

The audit log of osapi is pull-only. Each entry goes to the audit stream, and a
reader asks for it: `GET /api/audit`, the export, or the UI. A SIEM or a log
server must poll the export to keep a copy. The queue of 28 December 2026 asks
for push sinks: a webhook and a syslog server.

The first build of the sinks had a closed switch of two types, `webhook` and
`syslog`, in the runner of the sinks. A different receiver, such as ELK, needed
a change of osapi. An extension could not add a sink. OpenTelemetry has a log
signal, OTLP. ELK, Loki, Splunk and Datadog take OTLP logs, directly or through
an OpenTelemetry Collector.

## Decision

A sink is a kind of extension part, as a behavior, an endpoint group, a
reconciler and a collector are. The package `pkg/sdk/extension/sink` defines a
sink type: its name, a typed config and the function that sends a batch. A
registry keeps each type. `webhook`, `syslog` and `otlp` are the built-in types,
on the same API. Thus a different receiver is a type of an extension, and osapi
does not change.

Each sink of `controller.audit.sinks` names a type, and has the config block of
that type. `osapi config validate` and `osapi cluster validate` check the block
with the struct of the type and with its check.

## Rejected alternatives

- A closed list of types in osapi. Each new receiver needs a change of osapi,
  and an extension cannot add one.
- One sink type, OTLP, with a Collector in front of each receiver. A webhook and
  syslog are what many SIEMs take with no Collector, and a sink type of an
  extension is a small module.

## Consequences

`osapi extension create --kind sink` writes a module, and `osapi extension list`
and `validate` know the kind.
[ADR 0078](0078-each-audit-sink-is-a-reconciler.md) has the delivery of each
sink.

## Sources

- [Sinks](../components/osapi/audit.md#sinks-push-the-log-out)
- [ADR 0035](0035-extension-parts.md), the parts of an extension
