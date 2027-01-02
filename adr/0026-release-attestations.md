# 0026. A release proves its origin with attestations, not a key

- Date: 2026-12-19
- Status: accepted

## Context

A host must know who built the binary that it installs. `checksums.txt` finds a
damaged download, but anybody who can change the binary can also change the file
of checksums.

## Decision

The release workflow makes an attestation for the files of a release. It has the
SHA-256 of each file, and the workflow, the tag and the commit of the build. The
workflow signs it with a short-lived certificate of Sigstore that names the
workflow. osapi keeps no signing key.

## Rejected alternatives

- A signing key of the project. Somebody must keep it secret and rotate it, and
  a key that leaks signs any binary.

## Consequences

`osapi cluster apply`, `osapi install` and an upgrade check the attestation. A
build of `osapi xbuild` has no release, so the signed policy names its digest
instead ([ADR 0094](0094-a-root-key-signs-members-and-policy.md)).

## Sources

- [The files of a release](../components/osapi/install.md#the-files-of-a-release)
