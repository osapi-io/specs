# 0011. The family of Linux selects the network program

- Date: 2026-12-06
- Status: accepted

## Context

The network behaviors wrote netplan, and netplan is only on the Debian family.
Fedora and openSUSE use NetworkManager. Each behavior of osapi works on each
Linux family that osapi supports.

## Decision

One internal behavior, `netconfig`, writes the network config of an interface,
with one API and one provider for each family. The provider of the Debian family
uses netplan. The provider of each other family uses NetworkManager. The
`family.Detect` of gohai selects the provider, so the selection needs no new
read. `netconfig` replaces the internal behavior `netplan`, with no code for
compatibility.

## Consequences

The behaviors dns, interface and route give their part of the config to
`netconfig`, and do not know which program applies it. The API of `netconfig`
maps to the two programs. A write that can cut the link of the agent is
confirmed or rolled back on each family.

## Sources

- https://github.com/osapi-io/osapi/issues/2002
- [The network config of a host](../components/osapi/network-config.md)
