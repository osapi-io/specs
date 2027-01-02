# 0048. Each default of osapi is the default of its flag

- Date: 2026-12-28
- Status: accepted

## Context

The default of a config key is the default of its flag
([Each default has one owner](../components/osapi/configuration.md#each-default-has-one-owner)).
Other values that osapi uses when the config gives none are in the code. On
osapi `main`, about 30 declarations of `Default*` or `fallback*` set such a
value, as `exec.DefaultCommandTimeout` and `reconciler.DefaultResync` do. Also,
54 sites of `if x == "" { x = ... }` put a value in place of an empty one. Not
each site sets a tunable value.

A value in the code is not in `--help`, in `osapi help --json`, in
`osapi config list` or in the docs. Nobody can change it without a new build.

## Decision

Each default of osapi is the default of its cobra flag, and the flag binds to
its key in viper. The code has no other default and no fallback. A value that
osapi uses when the config gives none is a config key with a flag. Examples are
a timeout, an interval, a count and a limit.

- The definition that owns the section of the key declares the default, one
  time.
- The code reads the value from the config. It does not put a different value in
  place of a zero or an empty value.
- A check in CI fails a change that adds a default or a fallback in the code.
- The settings registry (`internal/settings`) has each default. Thus `--help`,
  `osapi help --json`, `osapi config list --json` and `osapi config default get`
  show it.

A default that the help does not show is a default that nobody can find or
change.

## Rejected alternatives

- A constant in the package that uses the value, as now. The help and the docs
  do not show it, and the config cannot change it.
- A sample config file with the defaults. osapi had one until
  osapi-io/osapi#1387, and about 110 of its values had no default in the code.
  The two lists did not agree.

## Consequences

Each tunable value that is in the code now becomes a key, with a flag and a
`doc` tag. Before v0.4.0, a key got its new name with no old name kept. From
v0.4.0, a key that a release renames keeps its old name, with a warning, for one
minor release
([ADR 0082](0082-each-release-is-compatible-with-the-last-minor.md)). Each new
tunable value of osapi, such as a resource limit, starts as a key with a flag.

## Sources

- [Each default has one owner](../components/osapi/configuration.md#each-default-has-one-owner)
- [The binary describes its own settings](../components/osapi/configuration.md#the-binary-describes-its-own-settings)
