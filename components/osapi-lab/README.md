# osapi-lab

`osapi-lab` is a small fleet of real machines. It runs the osapi checkout that
you point it at. One Mac is the hub. Tart VMs on it run one agent each. One
command builds your osapi branch, with the uncommitted changes, and restarts all
of the fleet on it. People restart osapi and send new builds here, by hand,
before a release.

It ships nothing. Its content is:

- Ansible roles and playbooks that `uv` runs
- Packer templates for the VM images
- a justfile that calls them
- `known-failures.yaml`, the known failures of the integration suite

## The shape

```
            Mac (hub)                        your machine on the tailnet
   ┌──────────────────────────┐           ┌──────────────────────────────┐
   │ osapi nats server :4222  │◄──────────│ uv run ansible-playbook      │
   │ osapi controller  :8080  │ Tailscale │ osapi client                 │
   │ jaeger     :4317, :16686 │           └──────────────────────────────┘
   └────────────▲─────────────┘
                │ vmnet, the subnet's .1
    ┌───────────┼───────────┬───────────┬────────────┐
 ubuntu-1    debian-1    fedora-1    opensuse-1   debian-lts    Tart VMs, one agent each
```

The hub runs the embedded NATS server of osapi, the controller and Jaeger as
launchd agents. Jaeger is the native darwin-arm64 binary from its release,
pinned by checksum. `~/.osapi-lab/bin/jaeger.version` records the version that
the hub unpacked, so a new `lab_tracing_version` replaces the binary. Thus the
hub needs no Docker.

Each VM is also a launchd agent that runs `tart run`. Thus the fleet starts
again when the hub reboots. Each VM runs `osapi-agent` under systemd as the user
`osapi`, with the root broker of osapi ([On each VM](#on-each-vm)). The image
bakes no unit of osapi. `lab_agent` runs `osapi install --agent` on each VM that
a run reaches.

The install writes the units of the agent, of the broker and of the rescue of a
pending change (osapi-io/osapi#1707). Agents connect out to NATS. Thus nothing
needs a route into a VM. A VM gets to the hub at the `.1` address of its vmnet
subnet. Your machine gets to the hub by its tailnet name. It is not an agent,
because the agent of osapi does not start on macOS.

Today the NATS server and the controller run as the user of the hub.
[Each component as its own user](#each-component-as-its-own-user) has the design
that changes this.

Each process sends its traces to Jaeger on the hub, over OTLP gRPC on 4317:

- the controller to `127.0.0.1`
- the agent of a VM to the `.1` address of the subnet

There is one collector, because one trace goes from the controller through NATS
to an agent. The UI has no authentication, and a trace can hold request data.
Thus the UI listens only on the hub's tailnet address, port 16686. The `jaeger`
role reads that address with `tailscale ip -4` on each run. You open the UI from
a machine on the tailnet, at the tailnet name of the hub. A machine on the LAN
or on the vmnet bridge cannot open it. The OTLP receiver still listens on each
interface, because the VMs send spans on the vmnet bridge
(osapi-io/osapi-lab#87).

The API, NATS, Jaeger's UI and its OTLP receiver each serve the hub's Tailscale
certificate. Each connection checks it: the CLI, the controller, each agent and
each exporter. The certificate names the tailnet name only. Thus a connection
that dials `127.0.0.1` or the `.1` address of the subnet sets `server_name` to
the tailnet name. Plain text to any of the four is refused.
[TLS](../osapi/configuration.md#tls) has the settings.

The hub writes these locations into the `url` keys of its config:
`controller.api.url`, `controller.ui.url`, `telemetry.tracing.url` and
`nats.server.url`. Thus `osapi client health status` shows a location that you
can open, next to the bind address. [Observability](../osapi/observability.md)
has the `url` field. The tailnet name comes from `lab_hub_addr` in
`inventory.yml`, which git ignores. Set `lab_controller_url`,
`lab_tracing_view_url` or `lab_nats_url` in the inventory to show a different
location. The metrics servers answer the hub only, thus they get no `url`.

Ansible runs on your machine, not on the hub. It gets to the hub over SSH, and
to each VM through the hub. Thus the hub needs no checkout of this repository.

```
ansible/
  pyproject.toml, uv.lock   the ansible package, pinned; uv installs and runs it
  ansible.cfg               inventory = inventory.yml, roles_path = roles
  inventory.example.yml     committed: the shape of an inventory
  inventory.yml             gitignored: the hub, its tailnet name, the checkout
  group_vars/all.yml        committed: the VMs, a name and a base image each
  playbooks/
    lab.yml                 each workflow: a mode, the VMs and the parts of the run
    list, logs, teardown    read the lab, or remove it from the hub
    vm-check                checks each VM, as `just int` does after its suites
    build, client           the build and the configs of this machine alone
    lock, unlock            the lock, which each other playbook takes
    mcp, firewall-sudoers   osapi-mcp on this machine, and its sudoers file
  roles/
    build                   compiles the osapi checkout for each OS that the run needs
    secrets                 the lab's secrets and the VMs' SSH key, kept, and the admin token, renewed
    client                  the configs on your machine
    hub_tls                 the hub's Tailscale certificate, which the hub's processes serve
    hub_host                what NATS and the controller share: directories, the build, hub.yaml
    nats_server             osapi's NATS server on the hub
    controller              the controller on the hub, with the API and the UI
    jaeger                  the trace collector on the hub
    mcp_server              osapi-mcp under launchd on this machine
    lab_images              bakes the image of each VM that needs one
    lab_vm                  clones one of the lab's VMs, mapped onto tart_vm
    vm_inventory            adds each running VM to the inventory
    lab_agent               a new build into a running VM's agent, or a restart
    fleet_ready             waits until each agent is Ready, and a new process after a restart
    vm_check                checks a VM for a fault that its agent does not show
    nats_consumers          checks that each running agent has its consumers
    packer                  builds a Packer template on a host      (generic)
    tart_vm                 one Tart VM: clone, launchd, stop, start (generic)
    tart_base               a local base image from a disk image    (generic)
    launchd                 one launchd agent: run, stop, start     (generic)
    firewall                admits one app through the macOS firewall (generic)
    firewall_sudoers        the sudoers file that lets firewall run on this machine
    lock                    the lock of the hub                     (generic)
packer/                     one image for each VM: the whole VM, in HCL
.lab/ (gitignored)          builds, secrets, the VMs' SSH key, rendered configs
```

`ansible/inventory.yml` is the only file that names a machine. git ignores it.
It starts as a copy of `inventory.example.yml`, as k3s-ansible keeps
`inventory-sample.yml`. The VM names in `group_vars/all.yml` are in git, because
they name nothing outside the lab.

To run a change from a git worktree, make two links in it. Link `.lab` and
`ansible/inventory.yml` to those of the main checkout.

`lab_state` is the real path of `.lab`. Thus the files that a run writes there,
such as `.lab/ssh/config`, name the main checkout. They continue to work when
the worktree is gone. The MCP server also runs in the main checkout. On 6
December 2026 a run from a worktree wrote the path of the worktree into
`.lab/ssh/config`. When somebody removed the worktree, each agent lost SSH to
the VMs (osapi-io/osapi-lab#135).

## How to run it

All work goes through `just`. Each lab recipe is one call to
`just ansible-run <playbook>`. The `ansible` module from
[osapi-justfiles](../osapi-justfiles/README.md) defines it. It runs
`uv run ansible-playbook playbooks/<playbook>.yml` from `ansible/`, where
`ansible.cfg` is.

`uv` supplies the Ansible version that `ansible/uv.lock` pins. Thus a person and
an agent run the same version. Nothing calls `ansible-playbook` from the path.
The reason is the same as the reason that agents in osapi never call `go build`
directly. The version on the path is the version that somebody installed. The
same module gives `ansible-lint`, `ansible-fmt` and `ansible-test`, which
`just test` runs.

| Recipe          | Mode      | Does                                                         |
| --------------- | --------- | ------------------------------------------------------------ |
| `just deploy`   | `deploy`  | Bake each image that changed, replace its VM, update the hub |
| `just bump`     | `bump`    | Put a new build into each running process; bake no image     |
| `just rebuild`  | `rebuild` | Bake each image again and replace each VM                    |
| `just restart`  | `restart` | Restart each process; no build and no copy                   |
| `just stop`     | `stop`    | Stop each process and VM, so that launchd does not start it  |
| `just start`    | `start`   | Start what `stop` stopped                                    |
| `just list`     |           | Every VM, its image and its osapi build; changes none        |
| `just ssh vm`   |           | Refresh `.lab/ssh/config`, then `ssh -F` through it          |
| `just teardown` |           | Remove the lab from the hub                                  |

Each recipe with a mode runs `playbooks/lab.yml`. The recipe gives it three
things:

- `lab_mode`, the mode of the table.
- `lab_only`, a comma list of VMs. Empty is each VM.
- the tags of the parts: `nats`, `controller`, `jaeger`, `vms` and `client`.
  With no tag, each part runs.

The recipe makes these from its targets. `ui` is `controller`, because osapi
embeds the UI. `hub` is `nats`, `controller` and `jaeger`. A VM's name goes to
`lab_only` and adds `vms`. Thus `just deploy ui` builds darwin, copies it to the
hub, restarts the controller alone, and waits for each agent.
`just rebuild debian-lts` bakes the image of one VM and clones it again. The
lock, a check of the run, the build and the secrets run on each run.

`group_vars/all.yml` turns the mode into what the run does to each VM of the
run. `lab_replace_vms` get an image and a clone, `lab_update_vms` get a new
build, and `lab_restart_vms` restart:

| Mode      | Replaced              | Updated                     | Restarted |
| --------- | --------------------- | --------------------------- | --------- |
| `deploy`  | each, when it changed | each that upgrades in place | none      |
| `bump`    | none                  | each                        | none      |
| `rebuild` | each                  | none                        | none      |
| `restart` | none                  | none                        | each      |

A VM that the run updates or restarts must be running. If it is not, the run
stops before it changes a VM, names the VM, and says to run `just start` first.
Tart gives the last address of a stopped VM too, so `vm_inventory` asks for the
state of the VM first. `start` waits up to 60 seconds until each VM that it
starts runs and has an address. Each mode but `stop` then waits until the VM
answers SSH, because a VM has its address before its sshd is up. `restart`,
`stop` and `start` copy no build, but each run checks the admin token with the
darwin build. Thus a checkout with no darwin build builds it first.

A process on the hub restarts only when it is a part of the run. Then it
restarts in only these cases:

- a file that it reads at its start is not the file that it started on
- it is in a `restart`

The files are its binary, `hub.yaml`, the certificate and its key, and the NATS
auth. Jaeger also reads its own binary and config. The JetStream key is not one
of the files: NATS makes it at its first start, while the store has no stream.
When a process starts, the `launchd` role records a checksum of these files in
`~/.osapi-lab/run/<process>.inputs`. Each run compares the files with that
record. Thus a run on the controller leaves NATS as it is. The next run on NATS
restarts it if the controller's run changed its binary or `hub.yaml`.

`teardown` reverses `deploy` on the hub. It does these steps:

- It stops each `io.osapi.lab.*` launchd agent, Jaeger included, and deletes its
  plist.
- It deletes the `lab-*` VMs.
- It removes the firewall entries for the osapi build and for Jaeger.
- It deletes the state directory of the hub, but for `images/`.

It keeps two things that are slow or impossible to make again:

- the `img-*` images that the VMs clone from, and `~/.osapi-lab/images/`, which
  has the fingerprint that each image was baked from. Without the fingerprint,
  the next `deploy` bakes each image again. `-e lab_teardown_images=true`
  deletes both.
- the `.lab` of this machine, which has the NATS operator and its keys.
  `-e lab_teardown_local=true` deletes it.

If you delete the operator, each credential that it gave stops working. Thus the
next `deploy` makes a new operator. The operator is part of the fingerprint of
each image, as the next section says. Thus that deploy also bakes each image
again, because a kept image holds a join token that only the old operator
accepts.

The `client` role also writes `.lab/config/mcp.json`, the MCP config for the
tools of osapi, which the controller serves at `/mcp`. The file has the admin
token of the lab and mode 0600. No run prints it, also with `--diff`.

`.lab/ssh/config` has a `Host` for each VM, with its current address and a jump
through the hub. Thus `ssh`, `scp` and `rsync` get to a VM with `-F`. Its
`lab-hub`, and the jump of each VM, name the hub by `lab_hub_addr`, its name on
the tailnet. It does not use `ansible_host`, because that can be an alias of
`~/.ssh/config`, and ssh does not read an alias again in a `HostName`. The file
includes `~/.ssh/config` for its defaults, because `-F` replaces it. For a VM,
ssh offers only the key of the lab (`IdentitiesOnly yes`). Otherwise ssh offers
each key of an agent first, and the VM stops at its `MaxAuthTries`.
`BatchMode yes` makes a failed login exit at once, so a script never waits on a
password prompt.

### Set up the tailnet

`hub-1` and each VM are on a Tailscale network, the tailnet, in the design of
[the hub VM](#on-the-hub). That design is not built. The lab of today has only
the Mac and your machine on the tailnet. An admin of the tailnet does these
steps one time, before the first deploy of the design:

1. Open Access controls in the admin console, and add the tag to the policy
   file. Do this first, because a key can have only a tag that the file has.

   ```json
   "tagOwners": {"tag:osapi-lab": ["autogroup:admin"]}
   ```

2. Look at the grants of the policy file. The default grant lets each device
   connect to each other device. It is sufficient, but the VMs then reach each
   device of the tailnet. If you have other devices there, remove the default
   grant and add these four:

   ```jsonc
   "hosts": {"lab-mac": "192.0.2.1"},  // the tailnet address of the Mac
   "grants": [
     {"src": ["tag:osapi-lab"], "dst": ["tag:osapi-lab"], "ip": ["*"]},
     {"src": ["autogroup:member"], "dst": ["tag:osapi-lab"], "ip": ["*"]},
     {"src": ["tag:osapi-lab"], "dst": ["lab-mac"], "ip": ["tcp:4317", "tcp:16686"]},
     {"src": ["autogroup:member"], "dst": ["autogroup:member"], "ip": ["*"]},
   ]
   ```

   The third grant is for the traces. The VMs send them to Jaeger on port 4317,
   and the controller on `hub-1` reads them on port 16686.

   The fourth grant is for your machine and the Mac, because each connects to
   the other. Your machine uses SSH, the UI of Jaeger and, for the traces of
   osapi-mcp, port 4317. In the lab of today, it also uses the API and NATS on
   the Mac. The Mac connects to osapi-mcp on your machine, when `just mcp` tests
   the path. This grant applies to each machine on which a person signed in to
   Tailscale. Thus sign in on the Mac, and do not give it a tag. The VMs have a
   tag, so this grant gives them no access.

3. Open DNS. Turn on MagicDNS, because the cluster file has the MagicDNS name of
   each VM. Then turn on HTTPS certificates, because `hub-1` gets its
   certificate with `tailscale cert`. Tailscale asks you to accept that a public
   ledger shows the name of each machine that has a certificate.

4. Open Settings, then Keys, and generate an auth key. Give it these values:

   - the description `osapi-lab`
   - reusable
   - ephemeral
   - an expiration of 90 days, which is the maximum
   - the tag `tag:osapi-lab`
   - pre-approved, if the tailnet has device approval. If it does not, the form
     does not show this value.

5. Copy the key. Then, in the checkout of osapi-lab on your machine, write it to
   its file:

   ```bash
   (umask 077; mkdir -p .lab/secrets; pbpaste > .lab/secrets/tailscale_auth_key)
   chmod 600 .lab/secrets/tailscale_auth_key
   ```

   `pbpaste` reads the clipboard of a Mac, so the key is not in the history of
   the shell. `umask` applies only to a new file. Thus `chmod` sets the mode of
   a file that is there.

When the key expires, a VM that joined stays on the tailnet. A VM that must join
cannot, until the file has a new key. Do steps 4 and 5 again.

## How a build reaches the fleet

`just deploy` brings the fleet to your checkout. `lab.yml` runs its roles in
this order:

- **`build`** compiles the osapi checkout that the inventory names, on your
  machine. It refuses a checkout that is a detached HEAD, or a branch that is
  behind `origin/main`. It names the commit and how far behind it is. On 26
  November 2026 a build from an old commit put a NATS on the hub that could not
  open the store, two times. A branch ahead of `origin/main` passes, with its
  uncommitted changes.

  A `git fetch` that fails, such as offline, does not stop the run: it says
  which `origin/main` it compared with. A checkout with no `origin/main` fails,
  and says so.

`-e build_allow_stale=true` builds an old checkout. It always builds darwin,
which this machine and the hub run. It builds linux only when the run reaches a
VM. It builds the UI first, because osapi embeds `ui/dist`.

Each OS records the branch and the commit, and if the tree had changes, in
`.lab/bin/<os>.REVISION` and `<os>.TAG`. It also records a fingerprint of the
source in `<os>.FINGERPRINT`: the commit, the uncommitted diff and the untracked
files. An OS whose fingerprint did not change is not built again. Thus
`just deploy ui` takes about 30 seconds.

- **`hub_tls`**, **`hub_host`**, **`nats_server`**, **`controller`** and
  **`jaeger`** bring the hub to the build. `hub_host` copies the darwin build,
  renders `hub.yaml`, and admits the build through the firewall again. Each of
  the other three runs its process under launchd, and restarts it only as the
  last section says.

- **`lab_images`** bakes an image for each VM of the run, with the name
  `img-<vm>-<tag>`. The image is the whole VM. It has the linux build, its
  config, its join string, its hostname and each package that a behavior runs,
  such as Docker and chrony. The tag is the short commit of the linux build. It
  ends with `-dirty` when the checkout had uncommitted changes.

  The fingerprint of an image has three parts. They are the fingerprint of the
  build, a hash of `packer/`, and a hash of `nats/account.pub`, which names the
  NATS operator. The account key is public, and a new operator has a new one.
  The hub keeps the fingerprint, and builds an image again when the image is
  missing or the fingerprint is different. Before a build, the role makes a join
  token for the VM, which admits one agent, because the join string goes into
  the image.

  The token expires in `lab_join_expires`, 24 hours. A VM that boots from an
  image spends its token. So when the record `vms/<vm>.source` names an image
  and that VM no longer exists, the image is spent. The role bakes it again
  before it clones the VM. `just rebuild <vm>` also bakes a new one.

  Each image gets its token, its bake and its two records in turn
  (`tasks/bake.yml`). Thus a bake that fails leaves each image before it baked
  and recorded, and each image after it as it was. A run on each VM deletes the
  images from other builds, except an image that a build recorded in the last
  hour. A run on some VMs deletes none, because the other VMs run from theirs.
  It does not bake an image for a VM that upgrades in place while that VM
  exists.

- **`lab_vm`** deletes the admission of a VM and clones it again when its image
  changed. It clones a VM that upgrades in place only when the VM does not
  exist.

- **`vm_inventory`** adds each running VM to the inventory, in the groups that
  the run acts on.

- **`lab_agent`** copies the linux build to `/usr/local/bin/osapi` on each VM
  that the run updates. On each VM that the run updates or clones, it then runs
  `osapi install --agent --privileged <each behavior>` of the build.
  [On each VM](#on-each-vm) says this. The install restarts the agent when the
  build is new.

  The role restarts the agent when it runs a binary that a copy replaced, which
  `/proc/<pid>/exe` shows as deleted. Thus a run that stopped after the copy and
  before the restart leaves the restart to the next run. In a `restart`, it only
  restarts the agent.

- **`fleet_ready`** waits until the controller reports each agent of the run as
  `Ready`. For an agent that the run restarted, it waits for a process with a
  new `started_at`. If an agent does not come back in 3 minutes, the run fails.

- **`vm_check`** checks each VM of the run for a fault that a `Ready` agent does
  not show, as [Checks on each VM](#checks-on-each-vm) tells.

- **`client`** writes the configs on your machine, and **`nats_consumers`**
  checks that each running agent has its consumers on the jobs stream. It
  removes none, because NATS removes an idle consumer by itself
  (osapi-io/osapi#1154). Also, the lab's nats CLI connects as the controller's
  user, which can list consumers but not delete them.

Each VM, except `debian-lts`, is then exactly its image. When the source or
`packer/` changed, this takes some minutes. Most of the time is Packer, which
boots one VM for each image. When nothing changed, a deploy changes nothing.
`just rebuild` bakes each image again and replaces each VM, also with no change.

`bump` is the fast path for a change to the osapi binary. It builds, puts the
binary on the hub and into each running VM, and restarts each process whose
binary changed. Then it waits for each new agent process to be Ready. It bakes
no image and clones no VM. The first bump took 100 seconds, where a deploy takes
about twenty minutes (osapi-io/osapi-lab#70).

A VM then runs a build that is not in its image, until the next deploy. Thus a
`bump` that reaches a VM refuses to run when `packer/` changed since the image
of a VM of the bump was baked. `lab_images` records the checksum of `packer/`
for each VM, in `~/.osapi-lab/images/<vm>.packer.sum`, when it bakes the VM's
image or finds the image current. A run that bakes some VMs records only theirs,
so the other VMs keep the record of their own image. A change of `packer/`, such
as the config of an agent, needs `deploy` of the VMs that the refusal names. A
VM that upgrades in place is not checked, because only `rebuild` bakes it again.

Only one run at a time changes the images and the VMs. `lab.yml`, `build.yml`
and `teardown.yml` take a lock on the hub, `~/.osapi-lab/lock`, with one
`mkdir`. The lock names its holder: the machine, the process of
`ansible-playbook`, the build and the start time. A second run says which run
holds the lab, and waits for it, for up to `lab_lock_wait` minutes (30). It
fails only then.

The wait is one shell loop, because Ansible prints each try of an `until` loop
as `FAILED - RETRYING`. That text reads as an error while the lab is only busy.
A playbook that a run imports takes the lock that the run holds, and the
outermost playbook gives it back. On 22 November 2026, two runs at once deleted
the images of each other. The reason is that each run deletes the images that
its own build does not clone (osapi-io/osapi-lab#38).

A run that stops before its end keeps the lock. The next run on the same machine
finds that the process is gone, and breaks the lock. It breaks it only if the
holder is still the one that it found gone. It checks the holder and moves the
lock aside in one shell step. Thus two runs that both find the same holder gone
cannot both break and take the lock.

A run that stops between the `mkdir` and the write of its holder leaves a lock
with no holder. The next run waits 60 seconds for a holder, because a run that
only now made the lock writes it within seconds. Then it breaks the lock. Two
runs that reach the `mkdir` in the same moment do not both fail.

The run that loses waits for the winner. It breaks the lock if the winner's
process is gone (osapi-io/osapi-lab#89). A lock from a run on a different
machine needs `-e lab_lock_break=true`, as in
`just deploy -e lab_lock_break=true`. Each recipe passes `-e` and its value to
Ansible. Ansible cannot run a step after a play fails in a different play, so
the lock has no release on failure. The check of the process takes its place.

The lock of one run does not cover the tests after the deploy. Thus a second
deploy can replace the build while the tests of the first still run against it
(osapi-io/osapi-lab#41). A session holds the lock from the deploy through the
end of the tests:

- `just lock <name>` takes the lock for the session `<name>`. It waits while a
  different run or session holds the lock.
- Each recipe that runs with `LAB_SESSION=<name>` is the holder of the lock, so
  it runs, and it keeps the lock when it ends.
- `just unlock <name>` gives the lock back.
- `just lab-session <name> <command>` takes the lock, runs the command with
  `LAB_SESSION` set, and gives the lock back, also when the command fails.

The holder of a session is `session <machine> <name>`. Each run of the session
writes its start time again. Thus a session is stale, and the next run breaks
it, `lock_session_ttl` hours (2) after its last run, not after its first. The
lock reads the time with BSD `date` or GNU `date`. It keeps a session whose time
it cannot read, and does not break it.

A Mac that sleeps stops the run, and the run keeps the lock. On 12 December 2026
a session held the lab for more than an hour in this way, for some minutes of
work (osapi-io/osapi-lab#171). Thus each recipe with a mode, `int`, `lock` and
`lab-session` hold the Mac awake with `caffeinate -i -s`. The hold ends with the
shell of the recipe, also when somebody kills it. `lab-session` starts the hold
before it asks for the lock, so the hold covers the wait, the command and the
unlock.

`-s` operates only on AC power. On battery, `-i` still stops the sleep of an
idle Mac, but not each other sleep, such as when somebody closes the lid. The
hold does not cover the time between `just lock` and `just unlock`, because the
shell of `just lock` ends when it has the lock. A machine with no `caffeinate`
gets no hold.

The lock play refuses a run whose inventory has no hub: it would hold nothing
(osapi-io/osapi-lab#93).

### Checks on each VM

An agent can be `Ready`, and the integration suite can pass, on a VM with a
fault. The `vm_check` role finds such a fault. `lab.yml` runs it on each VM of
the run after the agents are `Ready`. `just int` runs it on each VM that it
tested, after the last suite. It changes nothing. A fault fails the run, and the
output names the VM and the line that shows the fault. The check of `just int`
also fails when it does not reach a VM of the run, so it never passes with
nothing checked.

On Ubuntu and Debian, netplan writes the files of `systemd-networkd`. The role
fails when one of these is true:

- networkd does not manage a link that has a device. The bridge of Docker and
  `lo` have no device, and netplan does not configure them.
- The user of networkd cannot read a file in `/run/systemd/network`.
- The journal of networkd has `Permission denied` since the run started.

The broker of osapi once ran `netplan apply` without `CAP_CHOWN`. networkd could
not read the new files, and it no longer managed the link. The CI runner lost
its address, but `just int` passed, because the VMs kept the address that DHCP
gave them (osapi-io/osapi-lab#123). Fedora and openSUSE use NetworkManager and
have no netplan, so the role does not check their links.

The role also fails when the security module of the VM does not enforce. Each VM
keeps the module that its distribution turns on by default, because osapi meets
both modules on its hosts. A VM that does not enforce hides each denial.
`security_module` of `lab_vms` in `group_vars/all.yml` declares it:

| VM                                   | Module     | The check passes when                              |
| ------------------------------------ | ---------- | -------------------------------------------------- |
| `ubuntu-1`, `debian-1`, `debian-lts` | `apparmor` | `aa-status --enforced` counts one or more profiles |
| `fedora-1`, `opensuse-1`             | `selinux`  | `getenforce` prints `Enforcing`                    |

`packer/lab.pkr.hcl` sets the mode in each image: it enables `apparmor.service`,
or writes `SELINUX=enforcing` to `/etc/selinux/config`. It also installs the
tools, `apparmor-utils` or `policycoreutils`.

The work on the root broker found two failures that only SELinux shows:

- it refused the mounts over the shadow files
- it denied `ping` the files of the broker
  ([osapi#1943](https://github.com/osapi-io/osapi/pull/1943))

On a VM with SELinux, the role also fails when a file of a local file system has
the type `unlabeled_t`. The kernel gives this type to a file with no label, or
with a label that the policy does not know. The policy of the agent must not
allow it, and the policy enforces. Thus each read of such a file fails, and
makes a record.

Two base images ship such a file, and the bake repairs each one:

- openSUSE ships `/var/tmp/zypp.tmp`, the temp directory of zypper. The bake
  removes it before zypper runs, and zypper makes it again with a label. Each
  download of zypper goes into that directory. Then zypper moves each file to
  `/var/cache/zypp`.

  A move keeps the label. Thus each new index was `unlabeled_t` too
  (osapi-io/osapi-lab#167). `restorecon` cannot repair the directory, because
  the policy has no default label for it.

- Fedora ships `/boot/lost+found`. The bake repairs it with `restorecon`.

This repairs the images of the lab only. A host that a person installs from the
same openSUSE image still has the directory.

## The MCP server

[osapi-mcp](../osapi-mcp/README.md) gives agents typed tools for the lab. It
runs on this machine and reads this checkout. `known-failures.yaml` of this
checkout names each known failure of the integration suite, with its issue, for
its `int_summary` tool.

`just mcp` runs `playbooks/mcp.yml` on this machine. The `mcp_server` role
installs osapi-mcp at `mcp_version` of `group_vars/all.yml`, with
`go install github.com/osapi-io/osapi-mcp@<version>` into `.lab/bin`. It runs
`osapi-mcp serve` under launchd as `io.osapi.lab.mcp`, with the `PATH` of the
run. `just mcp-stop` stops it. The role writes the config of the server to
`.lab/mcp/config.yaml`, and restarts the server when the config or the binary
changed. The config names the Jaeger of the hub, with TLS. Thus each call of a
tool is a trace, and the `trace_id` of its audit line finds it. `lab_mcp_acting`
of `inventory.yml` lists the callers of the tailnet that can use a tool which
changes the lab. With no list, only a process of this machine can.

The macOS firewall holds each incoming connection to an unsigned binary that it
did not admit. It also reports such a binary as permitted. Thus the role admits
the server on each run, through the `firewall` role, with
`sudo -n socketfilterfw --add` and `--unblockapp`. It does not trust the report:
a build from before the sudoers file, which nobody admitted, reads as permitted
too (osapi-io/osapi-lab#142). An admit of an admitted program changes nothing.
The role never asks for a password. Then it tests the real path: it runs `curl`
on the hub to the tailnet address of this machine. If no answer comes in 5
seconds, it tells why, and does not fail. Loopback does not go through the
firewall, so an agent on this machine can use the server before the admit.

`sudo -n` works on the driver because of one sudoers file. A person writes it
one time with `just firewall-sudoers`, which asks for the sudo password. The
`firewall_sudoers` role writes `/etc/sudoers.d/osapi-lab-firewall`, and
`visudo -cf` checks it first. Each line names the user of the run and one
literal path, the real path of `.lab/bin/osapi-mcp` of this checkout:

```text
alice ALL=(root) NOPASSWD: /usr/libexec/ApplicationFirewall/socketfilterfw --add /Users/alice/osapi-lab/.lab/bin/osapi-mcp
alice ALL=(root) NOPASSWD: /usr/libexec/ApplicationFirewall/socketfilterfw --unblockapp /Users/alice/osapi-lab/.lab/bin/osapi-mcp
alice ALL=(root) NOPASSWD: /usr/libexec/ApplicationFirewall/socketfilterfw --getappblocked /Users/alice/osapi-lab/.lab/bin/osapi-mcp
```

The owner approved this rule. A process of the user can admit this one program,
and no other. The rule has no wildcard: a `*` of sudoers also matches a space,
so `--add /Users/alice/*` would allow
`--add /Users/alice/x --setglobalstate off`. It does not allow a change to the
global state of the firewall, such as block-all. The role checks that the user
and the path have no character that sudoers reads. The path is in the real
`.lab`, also in a run from a worktree. A move of the checkout changes the path:
run `just firewall-sudoers` again.

If the hub cannot reach the server after the admit, the role says whether sudo
refused the admit. When the admit ran, it says to check block-all of the
firewall and Tailscale.

## Each component as its own user

The lab installs each component as the docs of osapi say
([Least privilege](../osapi/least-privilege.md#a-user-for-each-component)). Each
component has its own system user, with only its own files. The agent of each VM
runs this way, in osapi-io/osapi-lab#115. NATS and the controller do not: they
run as the user of the hub.

The owner decided in osapi-io/osapi-lab#159 that they move to a Linux VM on the
hub, where osapi installs them as at a customer. [On the hub](#on-the-hub) has
the design. It is not built.

The lab follows the pages of osapi. When it needs a rule that they do not have,
the rule goes into osapi's docs first. The lab has no mode with a root agent:
osapi has no root agent.

| Component   | Where   | User                | Runs as                                                       |
| ----------- | ------- | ------------------- | ------------------------------------------------------------- |
| NATS server | `hub-1` | `osapi-nats`        | `osapi-nats.service`                                          |
| Controller  | `hub-1` | `osapi-controller`  | `osapi-controller.service`                                    |
| Agent       | each VM | `osapi`             | `osapi-agent.service`, with the root broker and no capability |
| Jaeger      | hub     | the user of the hub | a launchd agent, as today                                     |
| Each VM     | hub     | the user of the hub | a launchd agent that runs `tart run`                          |

The hub is a Mac, and `osapi install` installs services only on Linux with
systemd ([Install osapi on a host](../osapi/install.md#platforms)). Thus NATS
and the controller get a VM, `hub-1`, and the Mac runs only Tart, the VMs and
Jaeger.

The user owns each file of its component, with the modes that osapi's page
gives:

- 0600 for a secret
- 0700 for a directory
- 0644 for a CA certificate and the certificate of a server, which each client
  reads
- 0640 with the group `osapi-admin` for a key that an admin command reads

root owns the binaries and the units.

### On each VM

The image bakes the binary and the lab's agent config, and no unit of osapi.
`lab_agent` installs the agent. A `bump` installs on each VM of the run. A
`deploy` also installs each time on a VM that upgrades in place.

In a `deploy` or a `rebuild`, `vm_inventory` puts each VM of the run in the
group `vms_install`. This includes a VM that the run does not clone again. The
role runs there too. It installs when one of these files does not exist:

- `/var/lib/osapi/osapi.sha256`. The install writes it last. Thus the next
  `deploy` finishes a first install that stopped (osapi-io/osapi-lab#163).
- `/etc/systemd/system/osapi-agent.service`. `osapi uninstall` removes it, and
  with no `--purge` it keeps the first file.

The role does these steps. The first three are only for an install:

1. Reads the behaviors from `osapi dsl behavior list`.
2. Runs `osapi install --agent --privileged <each behavior>`. The image has the
   lab's agent config, with the join string, the hostname, the labels and the
   tracing. The install keeps a config that is there. The install makes:
   - the `osapi` user and the `osapi-admin` group
   - the state directory and the key directory
   - the agent's unit (`User=osapi`, `NoNewPrivileges=yes`, an empty bounding
     set)
   - the socket and the service of the root broker
     ([The root broker](../osapi/least-privilege.md#the-root-broker))
   - the enabled list and the units of the rescue
3. Reads from the JSON of the install if it changed the VM, and if it restarted
   the agent. The install gives `osapi` the config that the image wrote as root.
   It restarts the agent only when the binary, the config or a unit changed.
   Thus a second `deploy` changes nothing on `debian-lts`
   (osapi-io/osapi-lab#153).
4. Restarts the agent in a `restart`, or when the agent still runs a binary that
   a copy replaced.

The broker starts from the binary on disk at each connection, so it has the
declarations of the new build at once. The `osapi` user has no sudo rule. The
sudo rule of the lab's `admin` user and the firewall do not change.

The VM enables each behavior, including those marked `RootEquivalent()`, because
the write tests of `just int` use each behavior. On the lab, the `osapi` user
can thus reach root through the broker for docker. A host outside the lab
enables only the behaviors that it needs.

`just int` runs as before, under the final units. Thus each write test proves
that the broker lets the real calls through, on each VM. It also proves that the
transient unit of each call has what the call needs. No recipe checks the
refusals yet. A person or an agent runs them by hand in the lab session, on each
VM:

- a declared command line with one extra argument must be refused
- a request from a different user than `osapi` must be refused
- with one `RootEquivalent()` behavior disabled, its call must be refused. The
  check then enables it again.
- `sudo -n -l` as `osapi` must fail
- `CapBnd` in `/proc/<pid>/status` of the agent is 0, and the bounding set of a
  transient unit has only the capabilities that its call declares
- no declared read path of a call is writable by the `osapi` user
- after a restart of the agent, `/var/lib/osapi/agent/pki` is still
  `osapi:osapi-admin` with mode 2750

### On the hub

This is a design that is not built (osapi-io/osapi-lab#159 and
osapi-io/osapi-lab#126). `hub-1` is a VM of Ubuntu with the roles `nats`,
`controller` and `agent`. It has `upgrade_in_place: true`, because it holds the
NATS operator, the keys and the JetStream store. A new `hub-1` is a new cluster.

[`osapi cluster apply`](../osapi/reconcilers.md#osapi-cluster-apply) installs
and updates osapi on each VM. The design uses
[the config of the CLI](../osapi/reconcilers.md#the-config-of-the-cli) that the
command writes, and
[the config in the cluster file](../osapi/reconcilers.md#the-config-in-the-cluster-file)
for [the certificate](#the-certificate).

#### What goes and what stays

| Part                                                         | Then                                                                                                   |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------ |
| `nats_server`, `controller`, `lab_agent`, most of `hub_host` | gone: `osapi install` makes the users, the units, the configs and the keys                             |
| `hub_tls`                                                    | only for Jaeger                                                                                        |
| `secrets`                                                    | only the SSH key of the VMs: osapi makes the signing key and the admin token                           |
| The config and the join token in an image                    | gone: `cluster apply` gives each agent a token over SSH                                                |
| `lab_vm`                                                     | also joins the VM to the tailnet. It still deletes the admission before a clone                        |
| `client`                                                     | writes `mcp.json` and the SSH config. `just nats` reads `controller.creds` over SSH, and keeps no copy |
| The firewall entry of osapi on the Mac                       | gone, and a deploy admits no build of osapi                                                            |
| Tart, Packer, Jaeger, `vm_inventory`, `vm_check`, the lock   | stay, in Ansible                                                                                       |

#### The tailnet

Each VM joins the tailnet, `hub-1` too, and the Mac relays no port
([the reasons](#why-it-is-built-this-way)).
[Set up the tailnet](#set-up-the-tailnet) has the steps that a person does one
time. These are the connections:

```
 your machine ─────────── :22, :8080, :4222 ──► osapi-lab-hub-1   NATS, the controller, an agent
 your machine ───────────────────────── :22 ──► each VM           just ssh, osapi cluster apply
 the agent of each VM ─────────────── :4222 ──► osapi-lab-hub-1
 each VM ──────────────────────────── :4317 ──► the Mac           Jaeger, Tart, Packer
 osapi-lab-hub-1 ─────────────────── :16686 ──► the Mac           Jaeger, where the controller reads traces
 your machine ────────── :22, :4317, :16686 ──► the Mac           SSH, Jaeger
 the Mac ──────────────────────────── :8765 ──► your machine      osapi-mcp
```

Packer installs only the package of Tailscale. An image has no auth key and no
node state. After each clone and each start, the run reaches the VM through the
Mac and joins it:

```bash
sudo tailscale up --auth-key=file:<path> --hostname=osapi-lab-ubuntu-1 \
  --advertise-tags=tag:osapi-lab
```

Only the tailnet name has the prefix. The agent is still `ubuntu-1`, because the
hostname does not change. Only root of the VM can read the file of the key. The
run deletes the file after the join, also when the join fails. Thus the key is
in no argument list and in no log.

An ephemeral key has two results for a run:

- Tailscale removes a machine 30 to 60 minutes after its last activity. After a
  longer stop of the Mac or of a VM, `just start` joins the VM again. It then
  has a new address and the same name. Thus the lab uses only the names.
- Tailscale adds a suffix to a name that is in use, such as
  `osapi-lab-ubuntu-1-1`. Thus `lab_vm` and `just teardown` run
  `tailscale logout` on each VM that runs before they delete it, which frees the
  name at once. After a join, the run reads the name from
  `tailscale status --json`. If it has a suffix, the run logs the VM out and
  stops, and the error names the machine that has the name.

A VM that is stopped, or that does not answer SSH, cannot log out. Its name
stays in use after the run deletes the VM. Delete its machine on the Machines
page of the admin console before the next `just rebuild` or `just deploy`. If
you do not, wait until Tailscale removes it.

Tailscale uses a relay when it finds no direct path between two VMs.
`tailscale ping osapi-lab-hub-1` on a VM shows the path. On 19 December 2026,
two VMs on the Mac had no direct path, and a ping through the relay took 33 to
35 ms.

The agent, and the controller on `hub-1`, start after `tailscale-online.target`.
An agent that starts first resolves the name, and its connection goes through
the Mac, which is on the tailnet too. Tailscale then takes the route, and the
connection stops. In the trial, such an agent did not come back in five minutes
after a reboot. With the order, the reboot scenario of osapi's suite passed in
75 seconds.

Jaeger listens for traces only on the tailnet address of the Mac, as its UI
does, because no VM sends them on the vmnet bridge.

#### The certificate

NATS and the API serve the certificate that `tailscale cert` makes on `hub-1`
for its tailnet name. Let's Encrypt signs it. Thus a browser, the CLI,
`just int`, osapi-mcp, the `nats` CLI and each agent trust it with no setting. A
join string has the name of the server and no fingerprint, so a renewal changes
nothing for an agent.

Each run calls `tailscale cert --min-validity 720h`, which renews the
certificate in its last 30 days. Only root can read the files. A drop-in of each
unit has `LoadCredential=`, which gives them to the service. systemd reads them
when the unit starts. Thus the run restarts NATS and the controller after a
renewal. Let's Encrypt signs at most five certificates for one name in a week,
so do not repeat `just rebuild hub-1`.

osapi has no setting for Tailscale. It takes the paths in `config` of the
cluster file:

```yaml
config:
  nats:
    nats.server.tls.cert_file: /run/credentials/osapi-nats.service/tls.crt
    nats.server.tls.key_file: /run/credentials/osapi-nats.service/tls.key
    nats.kv.ttl: 24h
  controller:
    controller.api.tls.cert_file: /run/credentials/osapi-controller.service/tls.crt
    controller.api.tls.key_file: /run/credentials/osapi-controller.service/tls.key
    controller.pki.delete_after: 24h
    nats.kv.ttl: 24h
    nats.server.tls.cert_file: /run/credentials/osapi-controller.service/tls.crt
    nats.server.tls.key_file: /run/credentials/osapi-controller.service/tls.key
```

The controller tells from its own config if NATS serves a certificate of the
operator. Thus its config names the certificate too. `nats.kv.ttl` keeps a job
on the Jobs page for as long as the stream keeps it (osapi-io/osapi#1096).

`cluster apply` puts `config` in the Cluster spec. Without it, the Cluster
reconciler removes these keys when it writes the configs again
([The config from the cluster](../osapi/configuration.md#the-config-from-the-cluster)).
NATS then serves a self-signed certificate, and each agent refuses it.

NATS needs the certificate at its first start, before there is a spec. So for a
new `hub-1`, the run writes `/etc/osapi/nats.yaml` and
`/etc/osapi/controller.yaml`, and the install keeps them
([A second run](../osapi/install.md#a-second-run)). They have what the install
writes, the tracing and the keys of `config`. `controller.nats.urls` has the
tailnet name, because the certificate does not name `localhost`. The reconciler
keeps that key. The two files have the form that the reconciler writes. Thus its
first run changes nothing, and does not restart NATS.

#### A deploy

The run writes `.lab/config/osapi-cluster.yaml` from `lab_vms`:

```yaml
url: https://osapi-lab-hub-1.example.ts.net:8080
ssh: { user: admin, key: <the SSH key of the VMs> }
tracing: { otlp_endpoint: hub.example.ts.net:4317, tls: { enabled: true } }
binaries: { linux/arm64: <the linux build> }
config: {...}   # as above
hosts:
  - { address: osapi-lab-hub-1.example.ts.net, roles: [nats, controller, agent], privileged: [...] }
  - { address: osapi-lab-ubuntu-1.example.ts.net, roles: [agent], labels: {...}, privileged: [...] }
```

1. Packer bakes each image with the packages and the osapi binary, and with no
   config of osapi and no secret.
2. Tart clones and starts the VMs. The run joins each one to the tailnet, and
   reads its SSH host key.
3. The run puts the certificate, the drop-ins and, for a new `hub-1`, the two
   configs on `hub-1`.
4. Your machine runs `osapi cluster apply`, which connects to each VM by its
   tailnet name. It reads only `~/.ssh/known_hosts`. So the run sets `HOME` to a
   directory of `.lab`, and writes the host keys of step 2 there.
5. The command writes the URL, the pin of the certificate and the admin token to
   `.lab/config/osapi.yaml`, with mode 0600. This file replaces `cli.yaml`. The
   run does not print the token.

For a new build, the command also signs the permissions of NATS again
(osapi-io/osapi-lab#94). The run skips steps 4 and 5 when all of these are true:

- The agent of each VM runs the build.
- The cluster file is the same as at the last apply, and that apply succeeded.
- The token is good for more than two weeks.
- The certificate is the same, because `osapi.yaml` pins it.

Thus a second `just deploy` changes nothing. `just bump` is steps 3 to 5 with a
new build. After step 5, the run waits until the Cluster reconciler did each
host, because the reconciler can restart NATS and the controller.

The file has each VM, because the spec has each host. Thus each `deploy`, `bump`
and `rebuild` puts the build on each VM, and needs each VM to run. A target,
such as `just deploy ubuntu-1`, limits only the images and the clones.

`just logs`, `restart`, `stop` and `start` of `nats` and `controller` use
`journalctl` and `systemctl` on `hub-1`.

#### The NATS cluster

`just deploy -e lab_nats=cluster` puts the lab on three NATS servers
(osapi-io/osapi-lab#166). Each `deploy`, `bump` and `rebuild` puts the lab in
the mode that it names. A run that names none goes back to one server, and
prints a line that says so. `just int` prints the mode at its start and in its
result.

The `nats_cluster` role does what osapi asks of
[an admin with a cluster](../osapi/transport.md#a-nats-cluster-that-an-admin-runs):

1. `osapi-nats` stops on `hub-1`. A condition in its drop-in holds it back,
   because the unit of the controller wants it.
2. Three `nats-server` processes start on `hub-1`, at the version that `go.mod`
   of osapi pins. They have the `resolver.conf` of osapi and the certificate of
   `hub-1`. The clients use the ports 4222, 4232 and 4242.
3. The controller gets the three URLs and `nats.replicas: 3`, and the run calls
   `osapi nats setup`.
4. Each agent joins again, with a join string that has the three addresses. It
   keeps its keys, so it is the same machine in each mode. This occurs in the
   run that changes the mode, and in a run that clones the VM.

A server of a cluster announces the addresses of the others to each client. So
`client_advertise` gives each server the tailnet name with its own port. Without
it, a server announces each address of `hub-1`, and a VM cannot reach most of
them. The routes between the servers listen only on 127.0.0.1, because a route
reads all subjects.

The three servers are on one VM. Thus the lab shows that osapi moves to a
different server, and not that a cluster survives the loss of a host.

`cluster apply` knows only the NATS of osapi. Thus a run that must apply goes
back to one server first, and then to the cluster again. The way back removes
the three units, and puts the config of the controller back.

Each mode has its own JetStream store. The first run of a mode starts with no
job history, no audit log and an empty vault. A change of the mode deletes no
store. A clone deletes the old machine only from the store of the mode that
runs. In the other store it stays admitted until `controller.pki.delete_after`.

#### The move to hub-1

Nobody writes code for a move that occurs one time. A person or an agent does
these steps:

1. Run `playbooks/lab.yml` of the new lab on two VMs with other names, while the
   lab of today still runs. The run uses the key, `tailscale cert` and each
   grant of [the tailnet](#set-up-the-tailnet). Give it these values, so that it
   does not change the lab of today:
   - its own `lab_vms`, `.lab`, state directory on the Mac and launchd prefix
   - `-e lab_images_prune=false`, because a `deploy` deletes each image on the
     Mac that its own VMs do not use
   - `--skip-tags jaeger`, because a second Jaeger would use the ports of the
     first. The two VMs send their traces to the Jaeger of today.
2. If a step fails, stop. If no step fails, run `playbooks/teardown.yml` with
   the same `lab_vms`, `.lab`, state directory and launchd prefix. It logs the
   two VMs out of the tailnet, and deletes them and their launchd agents. The
   `just deploy` of step 4 deletes their images.
3. Run `just teardown` from the commit of osapi-lab before the move. It removes
   NATS and the controller from the Mac, with the firewall entry of osapi. Ask
   the owner first.
4. Run `just deploy` from the commit of the move.

The new hub starts empty, because the teardown deletes the old store.

After the move, `just rebuild` with no name does not replace `hub-1`.
`just rebuild hub-1` makes a new cluster, so it replaces each other VM too.

## Why it is built this way

**Many real hosts, not one runner.** CI in osapi runs the write examples of each
behavior against one agent on its Ubuntu runner. That shows that a provider does
what its examples say. It cannot show what an operator sees:

- many agents that answer one broadcast
- a distribution that osapi does not support
- a restart under systemd

The lab shows those.

**The same suite, pointed at the lab.** osapi's integration suite runs against
the lab from an osapi checkout. `OSAPI_INTEGRATION_OSAPIFILE` names the lab's
`.lab/config/cli.yaml`, and `OSAPI_INTEGRATION_TARGET` names one VM. The suite
then starts nothing and tests the hub's controller and that VM's agent. With
`OSAPI_INTEGRATION_WRITE_BEHAVIORS=1`, the write examples run on the VM, and the
VM gets its state back after each one.

`just int` also sets `OSAPI_INTEGRATION_HOST_SHELL` to the `ssh` command of the
VM, as `just ssh` uses it. Through it, the report of verify reads the records of
the policy of the agent on the VM as root.
[Verify one behavior on a host](../osapi/least-privilege.md#verify-one-behavior-on-a-host)
has the report. Without it, the report says that it could not read them.

The suite prepares the VM through osapi, the same as it prepares the CI runner:
the ping parameter, chrony, and the dummy interface `osapi0`. Thus the image
does not make `osapi0`, and CI and the lab run the same suite with no setup
outside it. `just int` runs it two times on each VM. One run goes through the
CLI.

The other run goes through the SDK, with `OSAPI_INTEGRATION_CLIENT=sdk`. That
setting sends each request of the CLI through the typed method of
`pkg/sdk/client` for its operation. `LAB_INT_CLIENTS` names fewer clients, such
as `cli`. Each run writes `.lab/int/<vm>-<client>.log`. `LAB_INT_DIR` names a
different directory for the logs, so that osapi-mcp keeps the logs of each of
its runs. The lab has no recipe of its own for this: `just go-unit-int` in osapi
is the one entry point.

**The VMs run at the same time.** A full pass in sequence takes some hours. Each
VM is a different target, so `just int` starts one chain for each VM in the
background. The clients of one VM run in sequence in their chain, because they
write the same host. First the recipe builds osapi and the suite one time, into
the build cache of Go, and writes `.lab/int/build.log`. Thus a build error shows
one time, and the runs do not compile the same packages at the same time.

The runs share no local files. Each run has its own temporary directory, its own
ports and its own binary. The build cache of Go is safe for runs at the same
time.

When each chain stops, the recipe prints one line for each VM and client. Then
it runs `vm_check` on the VMs, writes `.lab/int/vm-check.log`, and prints the
time of the pass. It fails if one run or the check fails. A background process
ignores SIGINT. Thus an interrupt sends SIGTERM to each process of each chain.

The runs share one controller. Thus the suite gives each run its own names on
the controller. Each object that a run uploads has a prefix of the run. A run
finds its own failed job by a user name with the stamp of the run
(osapi-io/osapi#1950). Thus the cleanup of one run does not delete what a
different run uses. The netplan rescue scenario is an exception. It finds its
job by the interface name `osapi8`, which each target uses, so a run can read
the job of a different target (osapi-io/osapi#1983).

**Ansible, not a justfile of shell.** The first version was bash in the
justfile. It had a render script for templates, an scp loop for the VMs and a
sudo check written by hand. It also needed a copy of the repository on the hub,
for the recipes that ran there.

Ansible has a module for each of those. It makes each step safe to run two
times, and keeps the VMs in an inventory. The cost is a Python toolchain, and
`uv` reduces that to one lock file. PyTorch runs Ansible through `uv` from a
justfile for the runner fleet of its `ci-infra`.

**The image is the whole VM.** A VM that you build again from its image runs
exactly what went into it. That is the build, the config, the join string and
the packages. Nothing configures a VM after it boots, so a VM cannot drift from
its image. The cost is one image for each VM, not one for each distribution, and
an image that holds the join string of its VM. The images are local Tart images
on the hub and never leave it. The owner decided this in osapi-io/osapi-lab#29.

**The image is written in HCL.** `packer/lab.pkr.hcl` uses only the provisioners
of Packer: `file` copies each file in, and `shell` runs short `inline` steps.
`templatefile()` renders the config of the agent from
`packer/agent.yaml.pkrtpl.hcl`. A difference between distributions is a map in
`locals`, such as the Docker package. The join string is a `sensitive` variable,
and the playbook passes it in `PKR_VAR_join`. Thus it is in no argument list and
no log.

**Packer still builds the images.** No Ansible collection controls Tart. The
`packer` role copies `packer/` to the hub and runs it there, because Tart runs
only on the Mac that has the VMs. It removes the earlier copy first, so a file
that `packer/` no longer has does not reach the build. The join string goes to
Packer in the environment, and the template marks it sensitive. Thus Packer
prints no secret, and a failed bake shows its output. The `tart_vm` role
controls Tart with plain commands and `add_host`, as each public
Ansible-and-Tart setup does.

**A role for each part, and one playbook that puts them together.**

Each process of the lab has its own role, with `main`, `stop` and `start` tasks.
The roles are `nats_server`, `controller`, `jaeger`, and `tart_vm` for a VM.
Thus a run targets one part, and a restart, a stop or a deploy of one part
leaves the others as they are. Before, each workflow was a playbook of its own
with the same ten imports.

The hub restarted NATS and the controller together. No VM could be bumped or
rebuilt alone. `packer`, `tart_vm`, `tart_base`, `launchd`, `firewall` and
`lock` know nothing about osapi, and take their inputs as variables. The osapi
roles use them.

**One launchd agent for each VM, not a daemon.** Tart keeps VMs under the home
directory of the user. A launchd daemon starts with no `HOME`. An agent in the
session of the user has it. `KeepAlive` restarts a VM that stops.

**Build where you edit.** The checkout that changes is on your machine. Thus the
build occurs there, and only binaries move.

**An image tells what it is.** Packer writes the name of the image and the
description of the build to `/etc/osapi-lab/image`. `list.yml` reads it from
each VM, with `osapi version`. Thus you can read what a VM runs. You do not
guess.

**One VM upgrades in place, on purpose.** Each other VM is a new clone after
each change. It has a new machine ID, a new disk and no history. That tests
osapi on a new host, but never the upgrade of a host that ran an earlier build.
Two upgrade bugs reached main on 23 November 2026, and a host with history shows
both:

- the durable consumers of old machine IDs on `osapi-JOBS` grew to the limit of
  1000 and stopped each job (osapi-io/osapi#1154)
- NATS refuses a new deliver policy on a consumer that exists, thus an upgraded
  agent reports `ConsumersUnavailable` (osapi-io/osapi#1181)

Thus `debian-lts` has `upgrade_in_place: true` in `group_vars/all.yml`. It is
cloned one time. After that, each deploy copies a new build into it and restarts
its agent, as an operator upgrades a host. It keeps its machine ID, the KV
records of its agent, its file state, its consumers and its job history. This
breaks the rule that a VM is its image, for one VM only. It keeps the config and
the packages of its first image. A change to `packer/` does not get to it. The
units of osapi do: `lab_agent` runs the install of the build on each deploy.
When a build cannot use the state of the one before it, the install can refuse,
and only `just rebuild debian-lts` helps (osapi-io/osapi-lab#144).
`just rebuild debian-lts` bakes its image again and replaces it, so a person can
reset it. `fleet_ready` and `nats_consumers` check it as they check the other
VMs (osapi-io/osapi-lab#49).

**Each clone gets its own machine ID.** osapi identifies an agent by
`/etc/machine-id`. The image ships that file empty. Thus systemd writes a new
one on the first boot of each clone.

**A tailnet, not port forwards.** macOS does not let two VMs of Tart connect to
each other. `ifconfig bridge100` on the hub shows `PRIVATE` for the port of each
VM. Thus the agent of a VM cannot connect to `hub-1` on the network of Tart.

With port forwards, the Mac relays each connection. It then needs a process for
the relay, and the controller sees the address of the relay for each caller. On
[the tailnet](#the-tailnet), each caller connects to `hub-1` itself, so
`source_ip` of an audit entry is correct. The cost is an account at Tailscale,
and a new key each 90 days.

**A tag, not a user.** No person signs in to a VM of the lab. A machine with a
tag has the identity of the tag and not of a person. Thus one grant names all
the VMs, and a VM does not get the access of the person who made the key. The
login of a machine with a tag also does not expire by default.

**An ephemeral key.** To Tailscale, each clone is a new machine. With an
ephemeral key, Tailscale removes the machine of a VM that is gone, and nobody
deletes old machines by hand. The cost is that a VM joins again after a long
stop.

**No auth key in an image.** A key is good for 90 days at most, and the hub can
keep an image for longer. With the key in the images, a new key means a new bake
of each image. An image also has no node state, because clones with the same
state are one machine to Tailscale.

**Secrets never go into the repository.** The lab makes them one time on your
machine, in `.lab/`. The hub gets its rendered config. Each image gets the
config and the join string of its own VM.

The admin token is the exception to "one time". osapi signs a token for three
months. Thus each run of the `secrets` role checks `.lab/secrets/token` with
`osapi controller token validate` against the current signing keys, and reads
`exp` from the token. The role sends the token on standard input, as
`--token -`, because a secret flag refuses a literal value. Before, the check
failed on each run, so each run signed a new token and restarted the controller.
The role signs a new token when the token is missing, when the keys refuse it,
or when it expires within `secrets_token_renew_days`, 14 by default. A new token
uses the same key, thus the hub needs no change. The CLI, the client of the hub
and the web UI all send this token.

`lab_signing_keys` in `group_vars/all.yml` is the list of signing keys, as
`controller.api.security.signing_keys` takes it. It has one key, `lab`, from
`.lab/secrets/signing_key`. A token that has no `kid`, such as a token from
before the list, fails the check. Thus the next run of the role signs a new
token with the `kid` of `lab`.

The controller keeps the signing keys in its vault, as an operator does, and
`hub.yaml` refers to them as `secret://default/jwt-signing-key-<id>`. The
controller resolves the references at its start. The controller role writes each
key from standard input:

- with `osapi client secret create`, when the vault does not hold the key
- with `osapi client secret update`, when the vault holds a different value

A record in the JetStream store, `jetstream/signing-keys.in-vault`, says that
the vault holds them. The record is in the store because the vault is, and it
counts only while the store's data, `jetstream/jetstream/`, is there. Thus the
first run after a teardown, or after the store or only its data is removed,
finds no record that counts. It starts the controller with the keys themselves,
writes them, and then starts it again on the references (osapi-io/osapi-lab#54,
#96). Both starts of the controller name the same list of files that it reads,
so the next run does not start it again. A NATS password and the key of a vault
cannot be a reference, because osapi needs them before it reads a vault.

`cli.yaml` on your machine holds the keys themselves. Thus
`osapi controller token generate` on your machine signs a token that the
controller accepts. The config of an agent holds no signing key, only its join
string. Thus a VM holds no key that can sign an admin token.

## NATS in operator mode, and the join

The hub runs the NATS server of osapi in operator mode, the decentralized JWT
model of NATS. The hub makes its auth one time with osapi itself:

```bash
osapi nats auth operator create --out ~/.osapi-lab/nats
```

It writes:

- the operator
- osapi's account
- the resolver file of the server
- the scoped signing keys of the join
- a credentials file for each osapi role, with the least permissions of the role

`hub.yaml` names them. The keys stay on the hub. A teardown removes them, and
the next deploy makes new ones. The design is in osapi's
[transport](../osapi/transport.md#who-may-connect) page.

The permissions of each role are in the account JWT and the credentials files.
Thus a build that adds a subject does not reach the lab by itself.

`hub_host` signs the auth again with `osapi nats auth operator update`, which
keeps the same keys. It does this when the hub's build is not the one that the
record `nats/signed-with` names (osapi-io/osapi-lab#94). It skips this on a
build that has no `update`. NATS and the controller then start again on the new
auth. A run without NATS, such as `just bump controller`, restarts NATS itself
after it signs.

`hub.yaml` also names the files of the revocation, in
`controller.join.revocation`: `account.jwt`, `operator-signing.nk` and
`system.creds`. When the lab revokes, rejects or deletes a VM, the controller
cuts the VM's NATS user from the server at once
([Agent join](../osapi/agent-join.md#revocation)). `operator update` writes
these files for auth from before osapi-io/osapi#1523.

| User       | Used by                                       | From                               |
| ---------- | --------------------------------------------- | ---------------------------------- |
| setup      | the server's own setup and heartbeat          | `nats/setup.creds` on the hub      |
| controller | the controller, and the `nats` CLI of the lab | `nats/controller.creds` on the hub |
| revocation | the controller, to cut a removed agent        | `nats/system.creds` on the hub     |
| each agent | the agent of one VM                           | minted by the controller at a join |

A VM joins as a host of an operator does. `lab_images` makes a join token for
each image with `osapi controller join token create --uses 1`. The image bakes
only its join string, in `agent.join`. The agent joins at its first boot: the
token admits it, and the controller mints its NATS user. `auto_admit` is off, so
a request with no token waits for a person.

The join string of a VM dials the gateway of tart's network, `192.168.64.1`. The
certificate of the hub names its tailnet name, and a CA that the VM trusts
issued it. Thus after the join the agent checks that name against the roots of
the VM, and a renewal of the certificate changes nothing (osapi-io/osapi#1491).

The `nats` CLI in the lab directory connects as the controller. It reads the
lab's streams, buckets and consumers. It cannot delete a consumer, and the lab
has no system user, so the server-wide reports of `nats server` do not work.
Before, `nsc` made an operator on your machine, a user for each VM and a system
user. The lab no longer uses `nsc`.

## What will surprise you

**The hub needs passwordless sudo.** The macOS firewall of the hub admits a
binary by its code signature. Each build has a new signature, so each rebuild
admits the binary again through sudo. A recipe does not ask for a password. Thus
the user on the hub must have a `NOPASSWD: ALL` rule in `/etc/sudoers.d`. A rule
for one command is not sufficient, because Ansible runs a different command
through sudo each time. The VMs also have passwordless sudo for the user that
the lab logs in as. The `osapi` user of the agent has only the rules that osapi
renders. Thus an agent can deploy the lab with no person present;
[AGENTS.md](../../AGENTS.md#use-the-lab) says when.

**A binary is never overwritten in place.** macOS kills a signed binary whose
bytes change while it runs. Ansible's `copy` writes a temporary file and renames
it over the target, which gives the new binary its own inode.

**Fedora runs with `IGNORE_LINUX=1`.** The agent of osapi stops at startup on a
distribution that is not on its supported list. The Fedora image has the
override of osapi in a systemd drop-in. Thus the agent starts, runs the generic
Linux providers and skips the others. The Ubuntu and Debian images have no
drop-in. Thus the check for supported distributions still runs where it passes.
The two are the `debian` platform of osapi, so each behavior runs on them.

**A config that osapi refuses stops the build of its image.** The image runs
`client health liveness` with its baked config. `invalid config` stops the
build. A failure for a different reason does not stop it, for example a
controller that the build VM cannot reach.

**The VMs are reachable only through the hub.** They sit on the hub's vmnet
subnet. Ansible jumps through the hub to reach them; nothing on your network can
reach a VM directly.

**SSH checks the hub's host key, but not a VM's.** A clone of a VM gets a new
host key. Thus the connection to a VM turns the check off, for the VM only:
`vm_inventory`, `lab_vm` and the `client` role's `.lab/ssh/config`. The jump
through the hub, and each play on the hub, check the hub's key in
`~/.ssh/known_hosts`. `group_vars/hub.yml` records the key at the first
connection (`StrictHostKeyChecking=accept-new`), and a different key later stops
the run. After you reinstall the hub, remove the old key and connect one time:

```sh
ssh-keygen -R <hub address> && ssh <hub address> true
```

**A VM has no password.** The base images make the user `admin` with the
password `admin`. The lab logs in with its key and runs sudo with no password.
Thus each run of the `vms` plays sets the password of `admin` to `*`, which
matches no password. A lock (`passwd -l`, which writes `!`) is not used, because
sshd refuses key login to a locked user when it runs without PAM. Packer still
logs in with the password while it bakes an image, before the first clone. To
get into a VM that SSH cannot reach, use the Tart guest agent on the hub:

```sh
tart exec lab-<vm> <command>
```

**A deploy turns off the hub firewall's "block all incoming".** The VMs reach
NATS and Jaeger on the hub. The setting "block all incoming" refuses each of
them. Thus the `firewall` role turns it off when it is on, and admits each lab
binary. The firewall still blocks each other program. The hub is not on a public
network, so the lab accepts this.

**A ping from a VM fails while the hub's firewall is in stealth mode.** The VMs
reach the network through the NAT of the hub. In stealth mode, the macOS
firewall drops the ICMP replies to the VMs, but not the replies to the hub's own
pings. Thus each `osapi client node network ping` from a VM, and the `ping` of
the VM, times out. TCP and DNS from the VM work. Turn stealth mode off on the
hub, or use bridged networking for the VMs. A capture on a VM shows the echo
requests and no replies:

```sh
/usr/libexec/ApplicationFirewall/socketfilterfw --getstealthmode   # on the hub
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --setstealthmode off
```

The hub's network can also lose a reply now and then. osapi then reports the
loss, not a failed ping.

**Stopping a VM by hand does not keep it stopped.** Its launchd agent restarts
it. Unload the agent to stop a VM for good.

**A deploy after a change throws away anything done inside a VM.** It reclones
every VM whose image changed, and a rebuild reclones each VM. `debian-lts` is
the exception for a deploy: it keeps its state until a rebuild.

**openSUSE deletes the image that the lab pins.** Cirrus Labs publishes no
openSUSE image. Thus the hub makes a base from the cloud image of openSUSE.
`packer/bases/opensuse/source.yml` pins that image with its checksum. openSUSE
keeps only the last build of that image. A hub that has the base does not need
the download. A hub with no base fails at the download when the pinned build is
gone, and the error names the file to change (osapi-io/osapi-lab#168).

## Where it sits

It depends on osapi as a checkout, not as a module: it builds whatever the
inventory points at. Its justfile fetches the `md`, `just` and `ansible` modules
from [osapi-justfiles](../osapi-justfiles/README.md). `just mcp` installs
[osapi-mcp](../osapi-mcp/README.md) at a version, as a binary. osapi-mcp reads
this checkout. Nothing else depends on it.

## Not covered here

How to install Tart and prepare the Mac.
[Make the lab](https://github.com/osapi-io/osapi-lab/blob/main/CONTRIBUTING.md#make-the-lab)
in osapi-lab has those steps. The documentation of Tailscale tells how to
install it on the Mac and on your machine.
