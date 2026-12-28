# 0044. A signer process keeps the keys of the controller

- Date: 2026-12-28
- Status: accepted

## Context

The controller keeps the controller key, the build key and the vault key in its
own process. The controller also runs the code of each extension that the build
has.

## Decision

The controller key, the build key and the vault key move out of the controller
process into a unit of their own. The controller asks that signer over a socket.

## Consequences

The code of an extension in the controller cannot read a key. The controller
asks the signer for each use of a key.

## Sources

- https://github.com/osapi-io/osapi/issues/1064#issuecomment-8160311749
