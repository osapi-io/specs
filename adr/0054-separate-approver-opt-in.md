# 0054. A fleet can refuse an approval by the requester of the build

- Date: 2026-12-29
- Status: accepted

## Context

An admin approves each extension of a build before the controller signs it
([ADR 0043](0043-extension-approval.md)). The pending entry records who asked
for the signature, in `requested_by`. An admin who asks for the signature can
then approve the same entry. Thus one admin can put an extension with each power
in the fleet, with no second person.

Many fleets have one admin. In such a fleet, a rule that needs a second admin
stops each signature with an extension.

## Decision

The controller setting `controller.extensions.separate_approver` refuses an
approval by the subject that asked for the signature. It is off by default. A
fleet with more than one admin turns it on, and then a second admin approves
each extension that a first admin asked for.

- The refusal is a validator on the ID of the approve request. The 400 names the
  requester and the setting.
- A deny by the requester is not refused, because it signs nothing.
- An entry with no `requested_by` is not refused.

## Rejected alternatives

- On by default. A fleet with one admin cannot sign a build with an extension.
- A second approval of each entry. Two admins approve, and a fleet with one
  admin has the same problem.

## Consequences

The setting is a config key with a flag, as each setting is
([ADR 0048](0048-defaults-in-flags.md)), so the cluster file can set it. The API
audits the refused request with its status, as each request, and the check has
its span.

## Sources

- [The approval of an extension](../components/osapi/extensions.md#the-approval-of-an-extension)
