# osapi-lab

`osapi-lab` is a small fleet of real machines. It runs the osapi checkout that
you point it at. One Mac is the hub. Tart VMs on it run one agent each, and one
of them also runs NATS and the controller. One command builds your osapi branch,
with the uncommitted changes, and restarts all of the fleet on it. People
restart osapi and send new builds here, by hand, before a release.

It ships nothing. Its content is:

- Ansible roles and playbooks that `uv` runs
- Packer templates for the VM images
- a justfile that calls them
- `known-failures.yaml`, the known failures of the integration suite

## The shape

```
        your machine                          Mac (hub)
   ┌──────────────────────┐          ┌───────────────────────────┐
   │ Ansible, osapi client│─────────►│ Tart, Packer, Jaeger      │
   └──────────┬───────────┘          └─────────────▲─────────────┘
              │ the API :8080                      │ traces :4317
    ┌─────────▼─────────────────────────────────────────────────────────┐
    │ controller-1  ubuntu-1  debian-1  fedora-1  opensuse-1  debian-lts│  Tart VMs, one agent each
    └───────────────────────────────────────────────────────────────────┘
      NATS :4222 and the controller
```

Each machine is on one Tailscale network, [the tailnet](#the-tailnet), and the
connections of the diagram use its names.

The hub runs Jaeger and each VM as launchd agents. Jaeger is the native
darwin-arm64 binary from its release, pinned by checksum.
`~/.osapi-lab/bin/jaeger.version` records the version that the hub unpacked, so
a new `lab_tracing_version` replaces the binary. Thus the hub needs no Docker.
The launchd agent of a VM runs `tart run`. Thus the fleet starts again when the
hub reboots.

`controller-1` is a VM of Ubuntu with the roles `nats`, `controller` and
`agent`. Each other VM has only the agent. The hub is only the Mac, so no VM has
that name. [`osapi cluster apply`](../osapi/reconcilers.md#osapi-cluster-apply)
installs and updates osapi on each VM, as an operator does. Thus each run of the
lab also tests the install of osapi. The VMs and the images stay outside osapi,
because osapi manages hosts, not the hypervisor. Ansible stays for the images,
the VMs, the lock and the MCP server. The image has no osapi.
[Each component as its own user](#each-component-as-its-own-user) has the users
and the units. Your machine is not an agent, because the agent of osapi does not
start on macOS.

Each process sends its traces to Jaeger on the hub, over OTLP gRPC on 4317.
There is one collector, because one trace goes from the controller through NATS
to an agent. The UI has no authentication, and a trace can hold request data.
Thus the UI, on port 16686, and the OTLP receiver listen only on the hub's
tailnet address. The `jaeger` role reads that address with `tailscale ip -4` on
each run. You open the UI from a machine on the tailnet, at the tailnet name of
the hub. A machine on the LAN or on the vmnet bridge cannot open it
(osapi-io/osapi-lab#87).

The API and NATS serve [the certificate of `controller-1`](#the-certificate).
Jaeger serves the Tailscale certificate of the hub, for its UI and its OTLP
receiver. Each connection checks the certificate: the CLI, the controller, each
agent and each exporter. Plain text to any of the four is refused.
[TLS](../osapi/configuration.md#tls) has the settings.

`osapi client health status` shows the location of the UI of Jaeger. The cluster
file gives it in `tracing.url`, and the Cluster reconciler writes it in the
config of the controller. [Observability](../osapi/observability.md) has the
`url` field. The name comes from `lab_hub_addr` in `inventory.yml`, the name of
the hub on the tailnet.

Ansible runs on your machine, not on the hub. It gets to the hub over SSH, and
to each VM through the hub, because a new clone is not on the tailnet yet. Thus
the hub needs no checkout of this repository.

```
ansible/
  pyproject.toml, uv.lock   the ansible package, pinned; uv installs and runs it
  ansible.cfg               inventory = inventory.yml, roles_path = roles
  inventory.example.yml     committed: the shape of an inventory
  inventory.yml             gitignored: the hub, its tailnet name, the checkout
  group_vars/all.yml        committed: the VMs, a name, a base image and a memory each
  playbooks/
    lab.yml                 each workflow: a mode, the VMs and the parts of the run
    list, logs, teardown    read the lab, or remove it from the hub
    vm-check                checks each VM, as `just int` does after its suites
    join-test               joins a new VM at its first boot, then removes it
    build, client           the build and the configs of this machine alone
    lock, unlock            the lock, which each other playbook takes
    mcp, firewall-sudoers   osapi-mcp on this machine, and its sudoers file
  roles/
    build                   compiles the osapi checkout for each OS that the run needs
    secrets                 the directory of the secrets and the VMs' SSH key, kept
    client                  the SSH config and the MCP config on your machine
    hub_tls                 the hub's Tailscale certificate, which Jaeger serves
    jaeger                  the trace collector on the hub
    mcp_server              osapi-mcp under launchd on this machine
    lab_images              bakes the image of each VM that needs one
    lab_vm                  clones one of the lab's VMs, mapped onto tart_vm
    vm_inventory            adds each running VM to the inventory
    tailnet                 joins a VM to the tailnet or logs it out, and the certificate of controller-1
    cluster                 the cluster file, and osapi cluster apply
    nats_cluster            three NATS servers on controller-1, and the way back to one
    vm_check                checks a VM for a fault that its agent does not show
    nats_consumers          checks that each running agent has its consumers
    join_test               a new VM that joins at its first boot with cloud-init
    packer                  builds a Packer template on a host      (generic)
    tart_vm                 one Tart VM: clone, launchd, stop, start (generic)
    tart_base               a local base image from a disk image    (generic)
    launchd                 one launchd agent: run, stop, start     (generic)
    firewall                admits one app through the macOS firewall (generic)
    firewall_sudoers        the sudoers file that lets firewall run on this machine
    lock                    the lock of the hub                     (generic)
packer/                     one image for each VM: the whole VM but osapi, in HCL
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

| Recipe           | Mode      | Does                                                         |
| ---------------- | --------- | ------------------------------------------------------------ |
| `just deploy`    | `deploy`  | Bake each image that changed, replace its VM, update osapi   |
| `just bump`      | `bump`    | Put a new build on each VM; bake no image                    |
| `just rebuild`   | `rebuild` | Bake each image again and replace each VM but `controller-1` |
| `just restart`   | `restart` | Restart each process; no build and no copy                   |
| `just stop`      | `stop`    | Stop each process and VM, so that launchd does not start it  |
| `just start`     | `start`   | Start what `stop` stopped                                    |
| `just list`      |           | Every VM, its image and its osapi build; changes none        |
| `just ssh vm`    |           | Refresh `.lab/ssh/config`, then `ssh -F` through it          |
| `just join-test` |           | Join a new VM at its first boot, then remove it              |
| `just teardown`  |           | Remove the lab from the hub                                  |

Each recipe with a mode runs `playbooks/lab.yml`. The recipe gives it three
things:

- `lab_mode`, the mode of the table.
- `lab_only`, a comma list of VMs. Empty is each VM.
- the tags of the parts: `nats`, `controller`, `jaeger`, `vms` and `client`.
  With no tag, each part runs.

The recipe makes these from its targets. `ui` is `controller`, because osapi
embeds the UI. `hub` is what the Mac itself runs, which is `jaeger`. A VM's name
goes to `lab_only` and adds `vms`. In a `restart`, a `stop` or a `start`, `nats`
and `controller` are the units on `controller-1`. In a `deploy` or a `bump`,
each of them is the VM `controller-1`. `just rebuild debian-lts` bakes the image
of one VM and clones it again. The lock, a check of the run, the build and the
secrets run on each run.

`group_vars/all.yml` turns the mode into what the run does to each VM of the
run. `lab_replace_vms` get an image and a clone, `lab_update_vms` get a new
build, and `lab_restart_vms` restart:

| Mode      | Replaced                | Updated                     | Restarted |
| --------- | ----------------------- | --------------------------- | --------- |
| `deploy`  | each, when it changed   | each that upgrades in place | none      |
| `bump`    | none                    | each                        | none      |
| `rebuild` | each but `controller-1` | none                        | none      |
| `restart` | none                    | none                        | each      |

`controller-1` has the NATS operator, the keys and the JetStream store. Thus
`just rebuild` with no name does not replace it. `just rebuild controller-1`
makes a new cluster, so it replaces each other VM too.

`just rebuild controller-1` also removes each VM of the lab that `lab_vms` does
not name, such as the old VM after a change of name. The machine of that VM on
the tailnet, its launchd agent and its disk go. A VM that the lab did not make
stays.

`osapi cluster apply` gives no join token to a VM that has an agent. Thus the
agents of an old cluster cannot join a new one. When the lab has VMs and no
`controller-1`, `deploy` stops before it bakes an image, and tells you to run
`just rebuild controller-1`.

A `deploy`, a `bump` and a `rebuild` need each VM to run, because
[the cluster file](#the-apply) has each one. A `restart` needs `controller-1`
and the VMs that it restarts. If such a VM does not run, the run stops, names
the VM, and says to run `just start` first. Tart gives the last address of a
stopped VM too, so `vm_inventory` asks for the state of the VM first.

`start` waits up to 60 seconds until each VM that it starts runs and has an
address. Each mode but `stop` then waits until the VM answers SSH, because a VM
has its address before its sshd is up. `restart`, `stop` and `start` copy no
build, but the run asks the controller with the darwin build. Thus a checkout
with no darwin build builds it first.

Jaeger restarts only when it is a part of the run. Then it restarts in only
these cases:

- a file that it reads at its start is not the file that it started on
- it is in a `restart`

The files are its binary, its config, the certificate and its key. When Jaeger
starts, the `launchd` role records a checksum of these files in
`~/.osapi-lab/run/jaeger.inputs`. Each run compares the files with that record.

On `controller-1`, the apply restarts NATS and the controller for a new build, a
new config or a new certificate. After a `stop`, a `deploy`, a `bump` and a
`rebuild` start them again, also when the apply changes nothing.

`teardown` removes the lab from the hub. It does these steps:

- It logs each VM that runs out of the tailnet, which frees its name.
- It stops each `io.osapi.lab.*` launchd agent, Jaeger included, and deletes its
  plist.
- It deletes the `lab-*` VMs. NATS and the controller go with `controller-1`.
- It removes the firewall entry for Jaeger.
- It deletes the state directory of the hub, but for `images/`.

It keeps two things:

- the `img-*` images that the VMs clone from, and `~/.osapi-lab/images/`, which
  has the fingerprint that each image was baked from. Without the fingerprint,
  the next `deploy` bakes each image again. `-e lab_teardown_images=true`
  deletes both.
- the `.lab` of this machine, which has the SSH key of the VMs and the auth key
  of the tailnet. `-e lab_teardown_local=true` deletes it.

The NATS operator and the JetStream store are on `controller-1`. Thus the next
`deploy` makes a new cluster, with no job history, no audit log and an empty
vault. An image has no token, so that deploy can clone the images that the
teardown kept.

The `client` role writes `.lab/config/mcp.json`, the MCP config for the tools of
osapi, which the controller serves at `/mcp`. The file has the admin token of
the lab and mode 0600. No run prints it, also with `--diff`. Before the first
apply there is no token, so the role writes only the SSH config. Thus `just ssh`
opens a shell on a VM when that apply fails.

`.lab/ssh/config` has a `Host` for each VM, with its name on the tailnet. Thus
`ssh`, `scp` and `rsync` get to a VM with `-F`. Its `lab-hub` names the hub by
`lab_hub_addr`. It does not use `ansible_host`, because that can be an alias of
`~/.ssh/config`, and ssh does not read an alias again in a `HostName`. The file
includes `~/.ssh/config` for its defaults, because `-F` replaces it. For a VM,
ssh offers only the key of the lab (`IdentitiesOnly yes`). Otherwise ssh offers
each key of an agent first, and the VM stops at its `MaxAuthTries`.
`BatchMode yes` makes a failed login exit at once, so a script never waits on a
password prompt.

### Set up the tailnet

`controller-1` and each other VM are on a Tailscale network, the tailnet. The
hub and your machine are on it too. An admin of the tailnet does these steps one
time, before the first deploy:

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
   and the controller on `controller-1` reads them on port 16686.

   The fourth grant is for your machine and the Mac, because each connects to
   the other. Your machine uses SSH, the UI of Jaeger and, for the traces of
   osapi-mcp, port 4317. The Mac connects to osapi-mcp on your machine, when
   `just mcp` tests the path. This grant applies to each machine on which a
   person signed in to Tailscale. Thus sign in on the Mac, and do not give it a
   tag. The VMs have a tag, so this grant gives them no access.

3. Open DNS. Turn on MagicDNS, because the cluster file has the MagicDNS name of
   each VM. Then turn on HTTPS certificates, because `controller-1` gets its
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

`just deploy` and `just rebuild` stop before the build when this file is missing
or empty.

When the key expires, a VM that joined stays on the tailnet. A VM that must join
cannot, until the file has a new key. Do steps 4 and 5 again.

## The tailnet

Each VM joins the tailnet, `controller-1` too, and the Mac relays no port
([the reasons](#why-it-is-built-this-way)). These are the connections:

```
 your machine ─────────── :22, :8080, :4222 ──► osapi-lab-controller-1  NATS, the controller, an agent
 your machine ───────────────────────── :22 ──► each VM                 just ssh, osapi cluster apply
 the agent of each VM ─────────────── :4222 ──► osapi-lab-controller-1
 each VM ──────────────────────────── :4317 ──► the Mac                 Jaeger, Tart, Packer
 osapi-lab-controller-1 ──────────── :16686 ──► the Mac                 Jaeger, where the controller reads traces
 your machine ────────── :22, :4317, :16686 ──► the Mac                 SSH, Jaeger
 the Mac ──────────────────────────── :8765 ──► your machine            osapi-mcp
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
`tailscale ping osapi-lab-controller-1` on a VM shows the path. On 19 December
2026, two VMs on the Mac had no direct path, and a ping through the relay took
33 to 35 ms.

The agent, and the controller on `controller-1`, start after
`tailscale-online.target`. A systemd drop-in of each service gives this order.
Each image has the two drop-ins. An agent that starts first resolves the name,
and its connection goes through the Mac, which is on the tailnet too. Tailscale
then takes the route, and the connection stops. On 19 December 2026, such an
agent did not come back in five minutes after a reboot. With the order, the
reboot scenario of osapi's suite passed in 75 seconds.

### The certificate

NATS and the API serve the certificate that `tailscale cert` makes on
`controller-1` for its tailnet name. Let's Encrypt signs it. Thus a browser, the
CLI, `just int`, osapi-mcp, the `nats` CLI and each agent trust it with no
setting. A join string has the name of the server and no fingerprint, so a
renewal changes nothing for an agent.

Each run calls `tailscale cert --min-validity 720h`, which renews the
certificate in its last 30 days. The first request of a new VM can fail with a
404 of the CA, and the next one gets the certificate. Thus the run asks again up
to five times.

osapi has no setting for Tailscale. The `tailnet` role gets the certificate in
`/etc/osapi-lab/tls` before the apply. Only root can read the files. `tls` of
the cluster file names them for the API and for NATS, and `config` has the other
keys of the lab:

```yaml
tls:
  api: { cert_file: /etc/osapi-lab/tls/tls.crt, key_file: /etc/osapi-lab/tls/tls.key }
  nats: { cert_file: /etc/osapi-lab/tls/tls.crt, key_file: /etc/osapi-lab/tls/tls.key }
config:
  nats:
    nats.kv.ttl: 24h
  controller:
    controller.pki.delete_after: 24h
    nats.kv.ttl: 24h
```

`osapi cluster apply` writes a drop-in of each unit with `LoadCredential=`,
which gives the files to the service. It names the copies in the TLS of each
config
([The certificates of the API and NATS](../osapi/reconcilers.md#the-certificates-of-the-api-and-nats)).
systemd reads the files when the unit starts. Thus the apply starts a unit again
when its certificate is not the copy that it loaded, such as after a renewal.
Let's Encrypt signs at most five certificates for one name in a week, so do not
repeat `just rebuild controller-1`.

`nats.kv.ttl` keeps a job on the Jobs page for as long as the stream keeps it
(osapi-io/osapi#1096).

`cluster apply` puts `config` in the Cluster spec. Without it, the Cluster
reconciler removes these keys when it writes the configs again
([The config from the cluster](../osapi/configuration.md#the-config-from-the-cluster)).
The controller connects to NATS at the tailnet name of the URL, because the
certificate does not name `localhost`.

## How a build reaches the fleet

`just deploy` brings the fleet to your checkout. `lab.yml` runs its roles in
this order:

- **`build`** compiles the osapi checkout that the inventory names, on your
  machine. It refuses a checkout that is a detached HEAD, or a branch that is
  behind `origin/main`. It names the commit and how far behind it is. On 26
  November 2026 a build from an old commit put a NATS in the lab that could not
  open the store, two times. A branch ahead of `origin/main` passes, with its
  uncommitted changes.

  A `git fetch` that fails, such as offline, does not stop the run: it says
  which `origin/main` it compared with. A checkout with no `origin/main` fails,
  and says so.

`-e build_allow_stale=true` builds an old checkout. The role always builds
darwin, which this machine runs. It builds linux only when the run gives a VM a
build. It builds the UI first, because osapi embeds `ui/dist`.
`-e build_extension=<dir>` builds each OS with `osapi xbuild` and the extension
module of that directory, in place of `go build`
([A build with an extension](#a-build-with-an-extension)).

Each OS records the branch and the commit, and if the tree had changes, in
`.lab/bin/<os>.REVISION` and `<os>.TAG`. It also records a fingerprint of the
source in `<os>.FINGERPRINT`: the commit, the uncommitted diff and the untracked
files. An OS whose fingerprint did not change is not built again.

A run that has linux also copies `install.sh` of the checkout to
`.lab/bin/install.sh`, beside the linux build. Thus `just join-test` gets the
build and the install script of one checkout. A checkout with no `install.sh`
removes the copy.

- **`hub_tls`** and **`jaeger`** bring Jaeger to its version, get the
  certificate of the hub, and admit Jaeger through the firewall. Jaeger restarts
  only as [How to run it](#how-to-run-it) says.

- **`lab_images`** bakes an image for each VM of the run, with the name
  `img-<vm>-<tag>`. The image has the hostname, the package of Tailscale and
  each package that a behavior runs, such as Docker and chrony. It has no osapi
  and no secret. The tag, `lab_image_tag`, is a hash of `packer/` with
  `packer/bases`. Thus a new build of osapi bakes no image. The hub keeps the
  tag of each image and the memory of its VM as its fingerprint. It builds an
  image again when the image is missing or the fingerprint is different.

  The image has the memory of its VM, `memory_gb` of `lab_vms`, and a clone of
  the image has the same memory. `controller-1` has 4 GB, because NATS used
  close to 2 GB under `just int` on five VMs. Each other VM has 2 GB. A VM that
  upgrades in place gets a new `memory_gb` only from a rebuild.

  Each image gets its bake and its two records in turn (`tasks/bake.yml`). Thus
  a bake that fails leaves each image before it baked and recorded, and each
  image after it as it was. A run on each VM deletes the images of other tags
  (`tasks/prune.yml`). It keeps the image that each VM on the hub was cloned
  from. `~/.osapi-lab/vms/<vm>.source` names that image. A deploy back to that
  `packer/` clones the VM from it again. On 20 December 2026 a deploy of a
  different build deleted the six images that the VMs ran. The deploy back baked
  four of them again. It also keeps an image that a bake recorded in the last
  hour. After the deletes, it lists the images again, and fails when an image
  that a VM uses is gone. A run on some VMs deletes none, because the other VMs
  run from theirs. It does not bake an image for a VM that upgrades in place
  while that VM exists.

- **`lab_vm`** clones a VM again when its image changed. Before that, it deletes
  the admission of the VM and logs the VM out of the tailnet. It clones a VM
  that upgrades in place only when the VM does not exist.

- **`vm_inventory`** adds each running VM to the inventory, in the groups that
  the run acts on.

- **`tailnet`** joins each VM that is not on [the tailnet](#the-tailnet) under
  its name. On `controller-1` it gets [the certificate](#the-certificate).

- **`cluster`** writes the cluster file, and runs `osapi cluster apply --wait`
  in each run. [The apply](#the-apply) has the steps. **`nats_cluster`** then
  runs [the NATS cluster](#the-nats-cluster), in a run that asks for it.

- **`client`** writes the configs on your machine.

- The run waits until the controller reports each agent of the run as `Ready`.
  The apply waited already. The lab also restarts agents itself: in a `restart`,
  in a `start`, and when an agent joins the NATS of the other mode. An agent
  that stops deletes its registration, so the list has no old process. If an
  agent does not come back in 3 minutes, the run fails.

- **`vm_check`** checks each VM of the run for a fault that a `Ready` agent does
  not show, as [Checks on each VM](#checks-on-each-vm) tells.

- **`nats_consumers`** checks that each running agent has its consumers on the
  jobs stream. It removes none, because NATS removes an idle consumer by itself
  (osapi-io/osapi#1154). Also, the lab's nats CLI connects as the controller's
  user, which can list consumers but not delete them.

Each VM, except `controller-1` and `debian-lts`, is then a clone of its image
with osapi installed on it. When `packer/` changed, this takes some minutes.
Most of the time is Packer, which boots one VM for each image. When only the
source changed, a deploy bakes no image and clones no VM, and the apply puts the
build on each VM. When nothing changed, a deploy changes nothing. `just rebuild`
bakes each image again and replaces each VM but `controller-1`, also with no
change.

`bump` is the fast path for a change to the osapi binary. It builds, puts the
binary on each VM with the apply, and waits for each new agent process to be
Ready. It bakes no image and clones no VM, the two that take most of the time of
a deploy (osapi-io/osapi-lab#70).

A `bump` bakes no image. Thus it refuses to run when `packer/` changed since the
image of a VM of the bump was baked. `lab_images` records the checksum of
`packer/` for each VM, in `~/.osapi-lab/images/<vm>.packer.sum`, when it bakes
the VM's image or finds the image current. A run that bakes some VMs records
only theirs, so the other VMs keep the record of their own image. A change of
`packer/`, such as a new package, needs `deploy` of the VMs that the refusal
names. A VM that upgrades in place is not checked, because only `rebuild` bakes
it again.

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
the images of each other. The reason is that each run deletes the images that it
does not clone (osapi-io/osapi-lab#38).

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

### The apply

The run writes `.lab/config/osapi-cluster.yaml` from `lab_vms`:

```yaml
url: https://osapi-lab-controller-1.example.ts.net:8080
ssh: { user: admin, key: <the SSH key of the VMs> }
tracing:
  otlp_endpoint: hub.example.ts.net:4317
  url: https://hub.example.ts.net:16686/
  tls: { enabled: true }
tls: {...}      # as above
binaries: { linux/arm64: <the linux build> }
config: {...}   # as above
hosts:
  - { address: osapi-lab-controller-1.example.ts.net, roles: [nats, controller, agent], privileged: [...] }
  - { address: osapi-lab-ubuntu-1.example.ts.net, roles: [agent], labels: {...}, privileged: [...] }
```

1. Your machine runs `osapi cluster apply`, which connects to each VM by its
   tailnet name. It reads only `~/.ssh/known_hosts`. So the run sets `HOME` to a
   directory of `.lab`, and writes there the host keys that it read through the
   hub.
2. The command writes the URL, the pin of the certificate and an admin token to
   `.lab/config/osapi.yaml`, with mode 0600. The run does not print the token,
   also when the apply fails. It then prints the error of each host that needs
   attention, or the error of the phase that failed.
3. With `--wait`, the command returns when the Cluster reconciler did each host,
   and the agent of each host is `Ready`
   ([The wait for the hosts](../osapi/reconcilers.md#the-wait-for-the-hosts)).
   The reconciler can restart NATS and the controller.

Each `deploy`, `bump` and `rebuild` applies. A second apply of the same file and
build gives `unchanged` for each host, and writes no new revision of the spec
([osapi cluster apply](../osapi/reconcilers.md#osapi-cluster-apply)). It keeps
the admin token of `osapi.yaml` while the token lives for 30 days more. The task
of the apply reports `changed` only when a host is not `unchanged`. Thus a
second `just deploy` changes nothing.

The file has each VM, because the spec has each host. Thus each `deploy`, `bump`
and `rebuild` puts the build on each VM. A target, such as
`just deploy ubuntu-1`, limits only the images and the clones.

### The NATS cluster

`just deploy -e lab_nats=cluster` puts the lab on three NATS servers
(osapi-io/osapi-lab#166). Each `deploy`, `bump` and `rebuild` puts the lab in
the mode that it names. A run that names none goes back to one server, and
prints a line that says so. `just int` prints the mode at its start and in its
result.

The `nats_cluster` role does what osapi asks of
[an admin with a cluster](../osapi/transport.md#a-nats-cluster-that-an-admin-runs):

1. The role writes a drop-in of `osapi-nats` on `controller-1`, with a condition
   that holds it back, because the unit of the controller wants it. Then
   `osapi-nats` stops.
2. Three `nats-server` processes start on `controller-1`, at the version that
   `go.mod` of osapi pins. They have the `resolver.conf` of osapi and the
   certificate of `controller-1`. The clients use the ports 4222, 4232 and 4242.
3. The controller gets the three URLs and `nats.replicas: 3`, and the run calls
   `osapi nats setup`.
4. Each agent joins again, with a join string that has the three addresses. It
   keeps its keys, so it is the same machine in each mode. This occurs in the
   run that changes the mode, and in a run that clones the VM.

A server of a cluster announces the addresses of the others to each client. So
`client_advertise` gives each server the tailnet name with its own port. Without
it, a server announces each address of `controller-1`, and a VM cannot reach
most of them. The routes between the servers listen only on 127.0.0.1, because a
route reads all subjects.

The three servers are on one VM. Thus the lab shows that osapi moves to a
different server, and not that a cluster survives the loss of a host.

`cluster apply` knows only the NATS of osapi. Thus each run that applies goes
back to one server first, and then to the cluster again. The way back removes
the three units and the drop-in, and puts the config of the controller back.

Each mode has its own JetStream store. The first run of a mode starts with no
job history, no audit log and an empty vault. A change of the mode deletes no
store. A clone deletes the old machine only from the store of the mode that
runs. In the other store it stays admitted until `controller.pki.delete_after`.

### A build with an extension

The `build` role compiles osapi with `go build`, so a run of the lab has no
extension. `just xbuild` builds osapi with [osapi xbuild](../osapi/xbuild.md)
and the sample extension of the lab, `extensions/acme`. Thus an extension runs
under an enforcing SELinux and AppArmor, and in the integration suite. The
module `example.com/acme/osapi-sample` has a part of each kind
([Extensions](../osapi/extensions.md)). They are the behavior `acme.grub`, the
gohai collector `acme.hostname` and the endpoint group `acme.greet`, with the
reconciler `acme.tick` and the sink type `acme.relay`. Each part but the sink
type only reads. The behavior reads `/etc/default/grub`, and the collector reads
`/etc/hostname`. Each VM has the two files. The policy of a go build does not
let the agent read them. Its AppArmor profile does not have their paths, and its
SELinux module does not have their types, `bootloader_etc_t` and
`hostname_etc_t`. Thus only the policy of a build with the extension lets the
agent read them. A build whose policy has no rule for the read of the behavior
fails the run at the call of the behavior. A denial of the read of the behavior
or of the collector fails it at the denials step. On openSUSE, the denials tool
finds no denial for a read that the policy refuses. Thus on openSUSE the run
does not find a refused read of the collector.

```bash
just lab-session osapi-1064 "just xbuild ubuntu-1 fedora-1"
```

1. The recipe runs `just bump -e build_extension=extensions/acme`. The `build`
   role gives the module a version from a hash of its files, such as
   `v0.1.0-lab-7a17f2c50b59`. It writes the module to a module proxy in
   `.lab/xbuild`. The osapi of the checkout runs `osapi xbuild` for darwin and
   linux, with `--with example.com/acme/osapi-sample@<version>`,
   `--with github.com/osapi-io/osapi=<checkout>` and the proxy first in
   `GOPROXY`. The records of the build name the module, and the tag ends in `-x`
   and the start of the hash.
2. `osapi cluster apply` asks the controller to sign the linux build. The first
   build of a version stops with a pending request
   ([The approval of an extension](../osapi/extensions.md#the-approval-of-an-extension)).
   The lab owns its fleet. Thus the `cluster` role approves the pending request
   of the module of the build, and of no other module. It uses the admin token
   of `.lab/config/osapi.yaml`, names the request, and applies again.
3. The recipe calls each part, then runs `just int` on the VMs that it names.
   The CLI exits 0 when a host fails. Thus the recipe reads the answer of the
   behavior, of the reconciler `acme.tick` and of the reconciler of the sink,
   `audit-sink-acme-relay`, with `--json`. A host whose status is not `ok`, or a
   reconciler whose status is not `healthy`, fails the run.
4. The `denials` tool of [the MCP server](#the-mcp-server) reads each VM since
   the start of the recipe. A denial of `osapi_agent_t` or of the profile
   `osapi-agent` fails the run, as in the `vm` jobs of Go Integration of osapi.
   A VM that the tool cannot read also fails it.

The sink type `acme.relay` shows a sink of an extension
([Sinks](../osapi/audit.md#sinks-push-the-log-out)) from end to end. With the
sample, the cluster file gives the controller the sink `acme-relay` of that
type. It starts at the next audit entry, and has no filter of actions. It
appends each audit entry to `/var/lib/osapi/controller/acme-relay.jsonl` on
`controller-1`, as one line of JSON. The state directory of the controller is
the one directory that the unit of the controller can write. A batch that the
type does not write makes the reconciler of the sink not `healthy`, and the run
fails at step 3. A different module, or a go build, gets no sink.
`osapi cluster validate` refuses a sink of a type that the build does not have.

A controller does not start with a sink of a type that its build does not have.
The apply puts the build on the host before it writes the spec. A run with no
type `acme.relay` can find the sink on the controller. Then it first takes the
sink out of the spec with `osapi client cluster update`. The Cluster reconciler
of the build that runs writes the config of the controller again, and starts it
again. When `osapi client audit sink list` does not have the sink, the run
applies.

A module of a directory, `--with <module>=<dir>`, has the version `(devel)` and
no `go.sum` hash. The controller signs no build with such a module, because no
approval covers it. The proxy gives the module a version and a hash. A change to
a file of the sample is a new version, so the next run asks for a new approval.
The lab keeps the build until the next `just bump`, which builds with `go build`
again.

### Checks on each VM

An agent can be `Ready`, and the integration suite can pass, on a VM with a
fault. The `vm_check` role finds such a fault. `lab.yml` runs it on each VM of
the run after the agents are `Ready`. `just int` runs it on each VM that it
tested, after the last suite. It changes nothing. A fault fails the run, and the
output names the VM and the line that shows the fault. The check of `just int`
also fails when it does not reach a VM of the run, so it never passes with
nothing checked. A test of the suite can reboot its VM, and the suite can end
before the VM is up again. Thus the check first gives each VM
`LAB_INT_BOOT_WAIT` seconds, 300 by default, to answer over SSH. A VM that does
not answer in that time fails the check, and the message names the VM.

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

| VM                                                   | Module     | The check passes when                              |
| ---------------------------------------------------- | ---------- | -------------------------------------------------- |
| `controller-1`, `ubuntu-1`, `debian-1`, `debian-lts` | `apparmor` | `aa-status --enforced` counts one or more profiles |
| `fedora-1`, `opensuse-1`                             | `selinux`  | `getenforce` prints `Enforcing`                    |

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

The role also fails when the memory of the VM is not `memory_gb` of `lab_vms`.
`MemTotal` in `/proc/meminfo` is a little less than the memory of the VM,
because the kernel keeps a part for itself. Thus the check permits up to 1 GB
less. A VM that was cloned from an image of a different memory fails it. The
output tells you to run `just rebuild` with the name of the VM.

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

A process of the user can admit this one program, and no other. The rule has no
wildcard: a `*` of sudoers also matches a space, so `--add /Users/alice/*` would
allow `--add /Users/alice/x --setglobalstate off`. It does not allow a change to
the global state of the firewall, such as block-all. The role checks that the
user and the path have no character that sudoers reads. The path is in the real
`.lab`, also in a run from a worktree. A move of the checkout changes the path:
run `just firewall-sudoers` again.

If the hub cannot reach the server after the admit, the role says whether sudo
refused the admit. When the admit ran, it says to check block-all of the
firewall and Tailscale.

## Each component as its own user

The lab installs each component as the docs of osapi say
([A user for each component](../osapi/install.md#a-user-for-each-component)).
Each component has its own system user, with only its own files. `osapi install`
makes the users, the units, the configs and the keys, and `osapi cluster apply`
runs it on each VM.

The hub is a Mac, and `osapi install` installs services only on Linux with
systemd ([Install osapi on a host](../osapi/install.md#platforms)). Thus NATS
and the controller have a VM, `controller-1`, where osapi installs them as at a
customer. The Mac runs only Tart, the VMs and Jaeger.

The lab follows the pages of osapi. When it needs a rule that they do not have,
the rule goes into osapi's docs first. The lab has no mode with a root agent:
osapi has no root agent.

| Component   | Where          | User                | Runs as                                                       |
| ----------- | -------------- | ------------------- | ------------------------------------------------------------- |
| NATS server | `controller-1` | `osapi-nats`        | `osapi-nats.service`                                          |
| Controller  | `controller-1` | `osapi-controller`  | `osapi-controller.service`                                    |
| Agent       | each VM        | `osapi`             | `osapi-agent.service`, with the root broker and no capability |
| Jaeger      | hub            | the user of the hub | a launchd agent                                               |
| Each VM     | hub            | the user of the hub | a launchd agent that runs `tart run`                          |

The user owns each file of its component, with the modes that osapi's page
gives:

- 0600 for a secret
- 0700 for a directory
- 0644 for a CA certificate and the certificate of a server, which each client
  reads
- 0640 with the group `osapi-admin` for a key that an admin command reads

root owns the binaries and the units.

### On each VM

The image has no osapi. `osapi cluster apply` connects to the VM over SSH,
copies the build, and runs `osapi install --agent` there. An agent that is new
to the cluster gets a join token of one use. The cluster file enables each
behavior that `osapi dsl behavior list` of the build names. The install makes:

- the `osapi` user and the `osapi-admin` group
- the state directory and the key directory
- the agent's unit (`User=osapi`, `NoNewPrivileges=yes`, an empty bounding set)
- the socket and the service of the root broker
  ([The root broker](../osapi/root-broker.md))
- the enabled list and the units of the rescue of a pending change
  (osapi-io/osapi#1707)

The broker starts from the binary on disk at each connection, so it has the
declarations of the new build at once. The `osapi` user has no sudo rule. The
install does not change the sudo rule of the lab's `admin` user.

The VM enables each behavior, including those marked `RootEquivalent()`, because
the write tests of `just int` use each behavior. On the lab, the `osapi` user
can thus reach root through the broker for docker. A host outside the lab
enables only the behaviors that it needs.

`just int` runs under these units. Thus each write test proves that the broker
lets the real calls through, on each VM that it tests. It also proves that the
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

### On controller-1

`controller-1` has `upgrade_in_place: true`, because it holds the NATS operator,
the keys and the JetStream store. Its two units have these drop-ins beside the
units of the install:

- `osapi-cluster.conf` of `osapi cluster apply`, with the credentials of
  [the certificate](#the-certificate), in both
- the order after `tailscale-online.target`, from the image, for the controller
- the condition that holds `osapi-nats` back while the lab runs
  [a NATS cluster](#the-nats-cluster), from the `nats_cluster` role

`just logs`, `restart`, `stop` and `start` of `nats` and `controller` use
`journalctl` and `systemctl` on `controller-1`.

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
`.lab/config/osapi.yaml`, and `OSAPI_INTEGRATION_TARGET` names one VM. The suite
then starts nothing and tests the lab's controller and that VM's agent. With
`OSAPI_INTEGRATION_WRITE_BEHAVIORS=1`, the write examples run on the VM, and the
VM gets its state back after each one.

`just int` also sets `OSAPI_INTEGRATION_HOST_SHELL` to the `ssh` command of the
VM, as `just ssh` uses it. Through it, the report of verify reads the records of
the policy of the agent on the VM as root.
[Verify one behavior on a host](../osapi/privileges.md#verify-one-behavior-on-a-host)
has the report. Without it, the report says that it could not read them.

The suite prepares the VM through osapi, the same as it prepares the CI runner:
the ping parameter, chrony, and the dummy interface `osapi0`. Thus the image
does not make `osapi0`, and CI and the lab run the same suite with no setup
outside it. `just int` runs it on each VM but `controller-1`, because the write
tests change the host that serves each run. A run goes through the CLI or
through the SDK.

A run through the SDK has `OSAPI_INTEGRATION_CLIENT=sdk`. That setting sends
each request of the CLI through the typed method of `pkg/sdk/client` for its
operation. One VM alone runs both clients. With two or more VMs, each VM takes
one client, in turn. Thus both clients run in the time of one. The cost is that
one run does not cover both clients on each distribution.
`LAB_INT_CLIENTS="cli sdk"` runs both on each VM, and `LAB_INT_CLIENTS=cli` runs
only the CLI.

`LAB_INT_RUN` names the tests to run, as `go test -run` does. Use it to fix a
test that fails, in place of the complete suite:

```bash
LAB_INT_RUN=TestBehaviorSmokeSuite/TestWrites/hostname_update just int ubuntu-1 debian-1
```

`go test` passes when the pattern matches no test. `just int` reports that run
as failed, and prints the line `[no tests to run]` of its log.

Each VM has 90 minutes for all of its clients. Five VMs run at the same time and
share one controller. Thus a full run takes 48 to 57 minutes on each VM. A VM of
the Go Integration workflow of osapi has its own controller, and its run takes
28 minutes. The 90 minutes are the longest run and half of it again. The minutes
start before the build. Each run gets the time that is left as its `go test`
timeout, also the second client of a VM that runs both. A client with no time
left does not start. Thus the runs stop after 90 minutes, also when a test does
not end. `LAB_INT_TIMEOUT` sets a different number of minutes, under 120, the
minutes of `lock_session_ttl`:

```bash
LAB_INT_TIMEOUT=100 just int ubuntu-1
```

A session that waits breaks the lock of a session whose start time is older than
`lock_session_ttl`. Only an ansible run writes that time again, and the runs of
`just int` are not ansible runs. Thus when `LAB_SESSION` is set, `just int` runs
`just ansible-run lock` after its minutes start. That run writes the start time
of the session again, so the runs stop before the lock is stale, also after a
long `just deploy`. If the lock run fails, `just int` stops before the build.

The last line of each log gives the time of its run:

```bash
rg '^(ok|FAIL)\s+github.com/osapi-io/osapi/test/integration' .lab/int/*.log
```

Each run writes `.lab/int/<vm>-<client>.log`. At its start, `just int` removes
the logs of the last run for its VMs. It then makes an empty log for each client
that it runs. Thus each log of those VMs is of this run. `LAB_INT_DIR` names a
different directory for the logs, so that osapi-mcp keeps the logs of each of
its runs. The lab has no recipe of its own for this: `just int-run deployment`
in osapi is the one entry point. It sets the switches of the run `deployment` of
`test/integration/runs.txt`, and `just int` gives only where the suite runs
([The runs](../osapi/integration-tests.md#the-runs)). The run also upgrades the
agent of each Linux VM that runs only the agent, from the newest release to the
build of the VM. It also sends `install update` and `install delete` of that
agent through the controller. It puts the build and the config of the agent back
at the end ([The upgrade](../osapi/integration-tests.md#the-upgrade)).

**The VMs run at the same time.** A full pass in sequence takes some hours. Each
VM is a different target, so `just int` starts one chain for each VM in the
background. The clients of one VM run in sequence in their chain, because they
write the same host. First the recipe builds osapi and the suite one time, into
the build cache of Go, and writes `.lab/int/build.log`. Thus a build error shows
one time, and the runs do not compile the same packages at the same time.

The runs share one local file, the lock of the controller's key below. Each run
has its own directory under the temporary directory of the hub (`$TMPDIR`), its
own ports and its own binary. The build cache of Go is safe for runs at the same
time.

When each chain stops, the recipe prints one line for each VM and client. Then
it runs `vm_check` on the VMs, writes `.lab/int/vm-check.log`, and prints the
time of the pass. It fails if one run or the check fails. A background process
ignores SIGINT. Thus an interrupt sends SIGTERM to each process of each chain.

The runs share one controller. Thus the suite gives each run its own names on
the controller. Each object that a run uploads has a prefix of the run. A run
finds its own failed job by a user name with the stamp of the run
(osapi-io/osapi#1950). The netplan rescue scenario finds its job by the name of
its interface, which has the stamp of the run, such as `osapi56339000`. Thus the
cleanup of one run does not delete what a different run uses.

The controller has one key, and each run rotates it. A run waits for the switch
to the key of its rotation. A rotation of a different run can start one second
after that switch, and then the run does not see its key again. Thus a scenario
that rotates the controller's key locks a file while it runs. The file is
`osapi-integration-controller-key.lock` in the temporary directory of the hub,
not in the directory of the run. The example of `client pki key rotate` locks it
too. The runs then rotate the key one at a time. The lock is a file on the hub,
so it holds only the runs on the hub.

**Ansible, not a justfile of shell.** The first version was bash in the
justfile. It had a render script for templates, an scp loop for the VMs and a
sudo check written by hand. It also needed a copy of the repository on the hub,
for the recipes that ran there.

Ansible has a module for each of those. It makes each step safe to run two
times, and keeps the VMs in an inventory. The cost is a Python toolchain, and
`uv` reduces that to one lock file. PyTorch runs Ansible through `uv` from a
justfile for the runner fleet of its `ci-infra`.

**The image is the whole VM, but for osapi.** The image has the hostname and
each package. Ansible installs no package on a VM that runs. After its boot, a
VM gets its place on the tailnet and what `osapi cluster apply` installs, as a
host of an operator does. `controller-1` also gets its certificate. Thus a new
build of osapi bakes no image. The cost is one image for each VM, not one for
each distribution. The images are local Tart images on the hub and never leave
it (osapi-io/osapi-lab#29).

**The image is written in HCL.** `packer/lab.pkr.hcl` uses only the provisioners
of Packer: `file` copies each file in, and `shell` runs short `inline` steps. A
difference between distributions is a map in `locals`, such as the Docker
package.

**Packer still builds the images.** No Ansible collection controls Tart. The
`packer` role copies `packer/` to the hub and runs it there, because Tart runs
only on the Mac that has the VMs. It removes the earlier copy first, so a file
that `packer/` no longer has does not reach the build. Packer gets no secret, so
a failed bake shows its output. The `tart_vm` role controls Tart with plain
commands and `add_host`, as each public Ansible-and-Tart setup does.

**A role for each part, and one playbook that puts them together.** `jaeger` and
`tart_vm` have `main`, `stop` and `start` tasks. NATS and the controller are
units on `controller-1`, which `lab.yml` restarts, stops and starts by name.
Thus a run targets one part, and a restart or a stop of one part leaves the
others as they are. `packer`, `tart_vm`, `tart_base`, `launchd`, `firewall` and
`lock` know nothing about osapi, and take their inputs as variables. The osapi
roles use them.

**One launchd agent for each VM, not a daemon.** Tart keeps VMs under the home
directory of the user. A launchd daemon starts with no `HOME`. An agent in the
session of the user has it. `KeepAlive` restarts a VM that stops.

**Build where you edit.** The checkout that changes is on your machine. Thus the
build occurs there, and only binaries move.

**An image tells what it is.** Packer writes the name of the image and the time
of the bake to `/etc/osapi-lab/image`. `list.yml` reads it from each VM, with
`osapi version`. Thus you can read what a VM runs. You do not guess.

**`debian-lts` upgrades in place, on purpose.** Each VM that is only its image
is a new clone after each change. It has a new machine ID, a new disk and no
history. That tests osapi on a new host, but never the upgrade of a host that
ran an earlier build. Two upgrade bugs reached main on 23 November 2026, and a
host with history shows both:

- the durable consumers of old machine IDs on `osapi-JOBS` grew to the limit of
  1000 and stopped each job (osapi-io/osapi#1154)
- NATS refuses a new deliver policy on a consumer that exists, thus an upgraded
  agent reports `ConsumersUnavailable` (osapi-io/osapi#1181)

Thus `debian-lts` has `upgrade_in_place: true` in `group_vars/all.yml`. It is
cloned one time. After that, each deploy puts a new build on it and restarts its
agent, as an operator upgrades a host. It keeps its machine ID, the KV records
of its agent, its file state, its consumers and its job history. This breaks the
rule that a VM is its image, and only [`controller-1`](#on-controller-1) breaks
it too.

`debian-lts` keeps the packages of its first image. A change to `packer/` does
not get to it. The units of osapi do, because the apply runs the install of each
new build. When a build cannot use the state of the one before it, the install
can refuse, and only `just rebuild debian-lts` helps (osapi-io/osapi-lab#144).
`just rebuild debian-lts` bakes its image again and replaces it, so a person can
reset it. `osapi cluster apply --wait` and `nats_consumers` check it as they
check the other VMs (osapi-io/osapi-lab#49).

**Each clone gets its own machine ID.** osapi identifies an agent by
`/etc/machine-id`. The image ships that file empty. Thus systemd writes a new
one on the first boot of each clone.

**A tailnet, not port forwards.** macOS does not let two VMs of Tart connect to
each other. `ifconfig bridge100` on the hub shows `PRIVATE` for the port of each
VM. Thus the agent of a VM cannot connect to `controller-1` on the network of
Tart.

With port forwards, the Mac relays each connection. It then needs a process for
the relay, and the controller sees the address of the relay for each caller. On
[the tailnet](#the-tailnet), each caller connects to `controller-1` itself, so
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

**Secrets never go into the repository or an image.** Two are in `.lab/` of your
machine. They are the SSH key of the VMs and the auth key of the tailnet. On
`controller-1`, osapi makes each other key: the NATS operator, and the keys that
sign an admin token and a join token. Thus your machine and the other VMs hold
no key that can sign an admin token.

Your machine has one admin token, in `.lab/config/osapi.yaml`. An apply keeps it
while it lives for 30 days more, and makes a new one after that. The CLI and
`.lab/config/mcp.json` use this token.

## NATS in operator mode, and the join

`controller-1` runs the NATS server of osapi in operator mode, the decentralized
JWT model of NATS. `osapi install` makes its auth one time, as
[transport](../osapi/transport.md#who-may-connect) tells:

- the operator
- osapi's account
- the resolver file of the server
- the scoped signing keys of the join
- a credentials file for each osapi role, with the least permissions of the role

NATS has its files in `/var/lib/osapi/nats/pki/nats-auth`, and the controller
has its files in `/var/lib/osapi/controller/nats-auth`. The keys stay on
`controller-1`. A teardown or `just rebuild controller-1` removes them, and the
next apply makes new ones.

The permissions of each role are in the account JWT and the credentials files.
NATS signs them again when it starts on a new build, with the same keys. Thus a
build that adds a subject needs no other step
([The NATS permissions of a new build](../osapi/reconcilers.md#the-nats-permissions-of-a-new-build)).

When the lab revokes, rejects or deletes a VM, the controller cuts the VM's NATS
user from the server at once ([Agent join](../osapi/agent-join.md#revocation)).

| User       | Used by                                       | From                               |
| ---------- | --------------------------------------------- | ---------------------------------- |
| setup      | the server's own setup and heartbeat          | `setup.creds` of NATS              |
| controller | the controller, and the `nats` CLI of the lab | `controller.creds`                 |
| revocation | the controller, to cut a removed agent        | `system.creds`                     |
| each agent | the agent of one VM                           | minted by the controller at a join |

A VM joins as a host of an operator does. For each new agent,
`osapi cluster apply` makes a join token of one use, and gives the join string
to the install over SSH. The token admits the agent, and the controller mints
its NATS user. `auto_admit` is off, so a request with no token waits for a
person.

The join string dials `controller-1` by its tailnet name, which its certificate
names. A CA that the VM trusts issued the certificate. Thus the agent checks
that name against the roots of the VM, and a renewal of the certificate changes
nothing (osapi-io/osapi#1491).

`just nats` runs the `nats` CLI as the controller. It reads `controller.creds`
from `controller-1` over SSH, and deletes the copy when the command ends. The
CLI reads the lab's streams, buckets and consumers. It cannot delete a consumer,
and it has no system user, so the server-wide reports of `nats server` do not
work.

### The join at the first boot

`just join-test` joins a new VM as
[Join a machine with no SSH](../osapi/agent-join.md#join-a-machine-with-no-ssh)
tells. At the first boot, cloud-init runs the install script with a join string.
Nothing connects to the VM to install osapi. The VMs of the lab do not show this
path, because `osapi cluster apply` installs each of them over SSH.
`playbooks/join-test.yml` takes the lock, and the `join_test` role does the run
on the hub. Run it in a lab session after a deploy:

```sh
just lab-session join-test "just join-test"
```

The role first checks for `img-ubuntu-1-<tag>`, the image of `ubuntu-1` of
`packer/`, and for a running `controller-1`. When one is missing, it stops and
tells you to deploy. It also stops when `.lab/bin` has no `install.sh`, and
tells you to run `just build` from the osapi checkout of the build of the lab.
Then it does these steps:

1. It deletes each admission record with the hostname `join-test`, in each
   state. A VM of an earlier run that stopped before its end holds that
   hostname. The controller refuses a join with the hostname of an admitted
   machine.
2. It makes a join token on `controller-1`, with one use, an expiry of 15
   minutes and the label `group=join-test`.
3. It clones `lab-join-test` from `img-ubuntu-1-<tag>`.
4. It boots the VM one time with no seed. The `tailnet` role joins the VM to the
   tailnet over SSH, as it joins each VM. A cloud machine has its network when
   cloud-init runs the install script, and the join string names NATS by its
   name on the tailnet. The auth key is not in the user data, because other
   people and processes can read the user data.
5. The base images of Cirrus Labs have
   `/etc/cloud/cloud.cfg.d/99_cirruslabs.cfg`, which sets
   `datasource_list: [None]`, so cloud-init ignores a seed. The role removes the
   file and runs `cloud-init clean --machine-id`. Thus the next boot is the
   first boot of a new machine, with a new machine ID. The reset keeps the node
   of Tailscale in `/var/lib/tailscale`, so the VM is on the tailnet at that
   boot. Then the role runs `sync` and stops the VM. `tart stop` ends the VM at
   once, with no shutdown of the guest. The root file system of the image
   commits its journal each 30 seconds. Without `sync`, the reset does not get
   to the disk, and the next boot reads no seed.
6. It boots the VM with a NoCloud seed, an ISO with the label `cidata`. The seed
   has the cloud-config of the guide, and the linux build and `install.sh` of
   `.lab/bin`. The lines of `runcmd` mount the seed and give its files the names
   of a release. The script reads them through
   `OSAPI_INSTALL_TEST_URL=file:///run/osapi-release`, not from GitHub. The ISO
   of `hdiutil makehybrid -joliet` drops the dots of a file name, so the files
   of the seed have none: `osapi`, `checksums` and `install`.
7. After the reset, the VM asks DHCP with a different client ID, and can get a
   different address. The role finds the address of each boot with
   `tart ip --resolver agent`, from the guest agent of Tart in the VM. The lease
   file of the hub keeps the old address for the MAC address of the VM. The ARP
   table of the hub can also name the address of `docker0` in the VM.
8. The run waits until `osapi client agent list` shows the machine ID of the VM
   as `Ready`. It passes when the agent has the hostname `join-test` of the meta
   data and the label of the token.

When a step fails, the `rescue` part of the block reads the logs of the VM over
SSH. It shows them with the values of `token=`, `creds=` and `pass=` hidden. The
logs are the hostname, `cloud-init status --long`, the end of
`/var/log/cloud-init-output.log`, the jobs of systemd, and the status and the
journal of `osapi-agent`. Then it fails with the name of the step that failed.

The `always` part of the block logs the VM out of the tailnet, deletes the VM
and the seed, and revokes the token. Then it deletes each admission record with
the hostname `join-test` or the machine ID of the VM, in each state. `lab_vm`
does the same for a VM that it clones again. A revoke keeps a record of the
machine, so each run would add one. A task on the VM that cannot connect skips
the `always` part. Thus the block has `ignore_unreachable`, and a later step
fails in place of that task. Each boot is an async task with a limit of 30
minutes. Thus a run that stops before its end does not leave a VM that runs.

To read more on the VM of a run that fails, keep it:

```sh
just lab-session join-test "just join-test -e join_test_keep=true"
```

A run that fails then keeps the VM, its tailnet node and its admission. It still
deletes the seed and revokes the token. It shows the `ssh` command that reaches
the VM through the hub, and how to remove the VM. The VM stops when its boot
gets to the limit of 30 minutes. Log it out of the tailnet before you delete it.
Else the next run gets a name with a suffix on the tailnet, and stops.

## What will surprise you

**The hub needs passwordless sudo.** The macOS firewall of the hub admits a
binary by its code signature. The `jaeger` role reads the state of Jaeger
through sudo on each run. It admits Jaeger when the firewall blocks it or does
not have it. A recipe does not ask for a password. Thus the user on the hub must
have a `NOPASSWD: ALL` rule in `/etc/sudoers.d`. A rule for one command is not
sufficient, because Ansible runs a different command through sudo each time. The
VMs also have passwordless sudo for the user that the lab logs in as. The
`osapi` user of the agent has no sudo rule. Thus an agent can deploy the lab
with no person present; [AGENTS.md](../../AGENTS.md#use-the-lab) says when.

**A binary is never overwritten in place.** macOS kills a signed binary whose
bytes change while it runs. The `jaeger` role unpacks a new version beside the
old one and renames it over the target, which gives the new binary its own
inode.

**Ansible goes through the hub, also to a VM on the tailnet.** A new clone is
only on the vmnet subnet of the hub. Nothing on your network can reach it before
it joins the tailnet in the run. Thus Ansible jumps through the hub to each VM,
and a run also reaches a VM that Tailscale removed.

**SSH checks the hub's host key, but not a VM's.** A clone of a VM gets a new
host key. Thus the connection to a VM turns the check off, for the VM only:
`vm_inventory`, `lab_vm` and the `client` role's `.lab/ssh/config`. The jump
through the hub, and each play on the hub, check the hub's key in
`~/.ssh/known_hosts`. `osapi cluster apply` checks the key of each VM, because
[the run gives it the keys](#the-apply). `group_vars/hub.yml` records the key of
the hub at the first connection (`StrictHostKeyChecking=accept-new`), and a
different key later stops the run. After you reinstall the hub, remove the old
key and connect one time:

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

**A deploy turns off the hub firewall's "block all incoming".** The VMs send
their traces to Jaeger on the hub, and this setting refuses them. Thus the
`firewall` role turns it off when it is on, and admits Jaeger. The firewall
still blocks each other program. The hub is not on a public network, so the lab
accepts this.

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
every VM whose image changed. A rebuild reclones each VM but `controller-1`.
`controller-1` and `debian-lts` are the exceptions for a deploy. `debian-lts`
keeps its state until a rebuild, and `controller-1` until
`just rebuild controller-1`.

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
