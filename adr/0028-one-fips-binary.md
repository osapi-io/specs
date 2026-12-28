# 0028. osapi ships one binary, with the FIPS 140-3 module

- Date: 2026-12-20
- Status: accepted

## Context

Some sites need FIPS 140-3. Go has a FIPS 140-3 module, and `GOFIPS140` builds
it in. A binary with the module can run out of FIPS 140-3 mode with
`GODEBUG=fips140=off`.

## Decision

osapi has one binary for each platform. Its build sets `GOFIPS140` from the
`[env]` of `.mise.toml`.

## Rejected alternatives

- A second binary out of FIPS 140-3 mode. It gives nothing that
  `GODEBUG=fips140=off` does not give.

## Consequences

CI, the release, the image and the build of the lab read the version of the
module from one file.

## Sources

- [The binary](../components/osapi/crypto.md#the-binary)
