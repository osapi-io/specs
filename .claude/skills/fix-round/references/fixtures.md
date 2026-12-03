# Test data from real hosts

A test fixture that a person writes shares the assumptions of the parser that it
tests. Output from a real host finds the bugs that such a fixture hides. But the
repositories are public, and a branch is public when you push it. Output from a
real host holds data about the person and the lab.

## Scrub before the first commit

Scrub with a script, never by hand. Then run a final check that fails on each
value that is not a placeholder. The gohai round found these leaks, and each one
passed a scrub that looked correct:

| Leak | Why the first scrub missed it |
| --- | --- |
| A partition UUID | systemd writes each `-` in a unit name as `\x2d` |
| A disk label | it was a `by-label` name, not a UUID |
| A host name in a file name | the scrub read the contents, not the paths |
| IPv6 addresses | the scrub replaced only the addresses of the host |
| Installed software | the launchd labels of a personal Mac |

Thus the final check must find each UUID in each separator form, each disk ID
and label, IPv4 and IPv6 in each form, MAC addresses, and the names of users and
hosts, in the contents and in the paths. Software from a personal machine that is
not from the vendor of the system becomes a placeholder.

## Never loosen a pattern

The leak check uses the same patterns as the scrub. Thus a pattern that you make
narrower lets values through, and the check cannot see them. In the gohai round,
a change that stopped a kernel version from matching the macOS app pattern also
let `com.1password.*` through. When a pattern matches a value that is not
private, add a narrow exception for that exact shape. Add a test that shows that
the private values of the same kind are still scrubbed.

## Choose the source

Use the VMs of the lab. Do not capture from the personal machine of the owner
the sources that list people or software, such as processes, packages and
users. Never capture `/etc/shadow`. Keep only the lines that the collector reads
from a command that prints more than that.

## When a leak is pushed

Fix the scrub, scrub again, and rewrite each commit that holds the value. Never
add a fix commit on top. The value then stays in the history. Tell the owner.
GitHub can still serve the old commit by its SHA until it removes it, and only a
request to GitHub support removes it sooner.
