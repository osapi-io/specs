# 0001. osapi reads containers through gohai

- Date: 2026-11-21
- Status: superseded by [0089](0089-a-unit-carries-what-systemd-does.md)

## Context

osapi reads the facts of a host through gohai. A read that a daemon answers was
an exception, and stayed in osapi. The Docker daemon answers the list of
containers, and Ohai has no plugin for it. Thus the old rule kept the container
reads in osapi, with their own shape and their own fake host for the tests.

## Decision

osapi reads containers and images through the `docker` collector of gohai. A
container on a host is a fact for each caller of gohai, as a package is. It is
not only state that osapi manages.

## Consequences

The container and image behaviors of osapi read the collector. A field that
osapi shows and that the collector does not have goes into gohai first, then
into a release of gohai, then into osapi. One collector gives one shape and one
fake host for the tests. The `docker` collector is the exception to the rule
that a read that a daemon answers stays in osapi.

## Sources

- https://github.com/osapi-io/osapi/issues/994#issuecomment-7066710773
- [What gohai reads](../components/gohai/collectors.md#what-gohai-reads)
