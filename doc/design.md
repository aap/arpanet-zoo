# arpanet-zoo: design notes

## What it is for

Several kinds of 1970s ARPANET hosts run here under emulation: TENEX (KA10),
TOPS-20 (KL10), ELF (PDP-11) and a Linux NCP host, on IMPs (H316) joined by
modem lines, all over UDP on one machine.  Before this, the network existed
only implicitly: in shell scripts, port arithmetic and hand-edited host
tables, each new kind of host a private copy.  The design borrows from
docker-compose/containerlab: **one declarative topology, everything derived
from it**, and one program that brings the whole thing up, down and shows its
state.

## Decisions

* **JSON** (`network.json`): asked for, parsable by the standard library, and
  what a web page reads without conversion.  Comments go into `"note"`
  fields.
* **Nothing derived is stored.**  A host gives its address as IMP and host
  interface (`"imp": 49, "host": 3`); the host number (241 = 361 octal) and
  every port are computed.  Modem lines are numbered per IMP in the order of
  the `"lines"` list, so adding a line at the end changes no existing port.
* **Ports** (`lib/arpazoo.py`, `PORTS`):
  `port = class base + 100*k + n + offset`, n the IMP, k the host interface
  (0-3) or the modem line (1-5):

  | Class | Base | |
  |---|---|---|
  | modem | 11000 | UDP, IMP n's end of its line k (tenex-zoo's 11149/11102 and the TOPS-20 work's 11202/11104 at offset 0) |
  | tty | 12000 | TCP, terminal lines of the host at (n, k) |
  | console | 13000 | TCP, reserved for a host simulator's console |
  | imp-console | 14000 | TCP, reserved for an IMP's console (k = 0) |
  | imp-host | 20000 | UDP, IMP n's end of host interface k |
  | host-imp | 21000 | UDP, the host's end |
  | web | 18000 | TCP, `arpa web` (one per network, n = k = 0) |

  The host links do not keep tenex-zoo's numbers (23051, 24051 ...): those
  were picked one by one and follow no rule; a rule that reproduced them
  would have to store them.  tenex-zoo's scripts take the ports from the
  environment (`patches/tenex-zoo.diff`), so its own defaults stay as they
  are.  `ARPA_PORTOFFSET` (or `"portoffset"`) shifts everything; the merged
  run here uses 400, which overlaps nothing of tenex-zoo's defaults.  Two
  networks of this kind on one machine need offsets that differ by at least
  1000 to be safe for every class (400 is enough while no IMP uses modem
  lines 4-5).  Two *segments* (below) never clash at offsets that differ by
  a multiple of 100, whatever the difference: their IMPs are disjoint and a
  port names its IMP; at 600 and 606 they do (11712 is IMP 12's line 1 at
  600 and IMP 6's line 1 at 606), and arpa says so.
* **Overlays.**  The published file plus `network.local.json` (gitignored), or
  `ARPA_NETWORK=file[:file...]`.  Merge rule: scalars replace; `sources`,
  `settings`, `cages` merge per key; IMPs merge by number, hosts by name,
  lines by their IMP pair — an existing entry takes the overlay's fields
  (so `"state": "active"` turns a planned one on), a new one is appended.
  Paths in an overlay are relative to that overlay.  Everything generated
  (tables, IMP configs, environments) goes to the runtime directory, so a
  local node never reaches a committed file.
* **Cages** (doc/cages.md): the system-specific knowledge, as a Python class
  or a shell script, found by name in `cages/` or by path anywhere.
  tenex-zoo stays TENEX-only and is driven from outside through a small,
  backwards-compatible change to its scripts (environment variables), not
  forked.
* **One tmux server of our own** (`run/tmux.sock`, session `arpa`, one window
  per node, `remain-on-exit`), so the user's tmux is untouched and a crashed
  simulator leaves its last screen.  Every window's output is piped through
  `arpa _stamp` into `console.raw` (for matching) and `console.log` (lines
  with times, for `arpa log`).
* **Processes**: the pid of each window's process in `run/nodes/ID/pid`,
  checked through `/proc/PID` (alive, not a zombie, cwd = the cage's working
  directory).  arpa never kills by name; `down` stops systems through their
  consoles; `down --force` sends SIGTERM (never SIGKILL) to the node's own
  tree after a failed clean stop.
* **The IMP's view**: the H316's simh remote console was tried first for
  reading the interface registers while the IMP runs, and dropped: a
  single-mode remote command kept repeating after the client disconnected
  and wrote 270 MB of console log in two minutes.  Instead
  `patches/h316-status.patch` makes the simulator write its interfaces'
  state to a file (`H316_STATUS`) four times a simulated second.

## Profiles

Which files make the description used to be chosen by `ARPA_NETWORK`, for
every command and separately for the web server.  A profile names a list of
overlays (`profiles.json` in the repository, `profiles.local.json` beside
it for one's own; merged by name).  `arpa use NAME` writes NAME to
`RUNTIME/profile`, where both the CLI and `arpa web` look (the web server
watches that file and the profile lists like the description's files, and
reloads); `ARPA_NETWORK` still overrides.  The runtime directory itself is
found before the profile (ARPA_RUN, or the "runtime" of network.json and
network.local.json), so a profile cannot move it: `arpa use` refuses one
that tries.

**The guard.**  A switch is refused while a node runs that the new profile
does not have as an active node of ours, or has differently: its machine
(the control machine counts as the same whatever it is called), cage,
system, environment (ports, addresses, files) or, for an IMP, its whole
generated configuration (so an IMP whose neighbour becomes foreign, or
moves to another machine, counts as changed).  `--down` halts exactly those
(their cages' proper stops, through `arpa down` with the old description)
and then switches; the others go on.  The page offers the same: the refusal
comes back as 409 with the nodes, and HALT AND SWITCH repeats the request
with `down`.

## IMP 3050 in a larger net

* **HOST34** (location 1005) splits the IMP's seven interfaces: 0 = 5 modem
  lines and 2 hosts, >0 = 4 and 3, <0 = 3 and 4.  arpa computes it per IMP
  from the highest modem line and host interface in use (`177774` for every
  IMP of the present net: none has more than 3 lines) and stops when no
  split fits.
* **Status reports**: with IMP 5 (BBNIMP) up they go to real host 0 of IMP 5;
  only when IMP 5 is down does the deposit at 3623 matter (host 0 of the
  lowest-numbered other IMP up, instead of the fake host 3 that is a real
  host on an IMP with four).  IMP 5 is now a transit IMP of the backbone,
  without a host 0: the reports are thrown away there.
* **The routing table** (RUT at 165, 64 words: RUTDED 100000 = down or
  unreachable, low 5 bits the modem line of the best delay path) is written
  into the status file by the H316 (`H316_STATUS_MEM=165:64`,
  patches/h316-status.patch: a generic memory dump, the IMP cage knows the
  address).  `arpa status` lists the IMPs each IMP reaches (and those it
  does not), `/api/imp/N` gives `routes`, and `arpa test` waits for every
  IMP to reach every other instead of sleeping.  Measured on vishnu: 29 s
  from `arpa up` of the eight IMPs to complete tables (the IMPs start over
  6 s; the first lines come up after about 10 s); 16 s after IMPs 12 and 31
  were started again next to a running net.

## What the states mean

`arpa status` judges each node from evidence and says which:

| State | Meaning | Evidence |
|---|---|---|
| `planned` | in the description, not (yet) a running system | `"state": "planned"` |
| `offline` | exists, but not on this network | `"state": "offline"` |
| `down` | no process | no pid file, or `/proc/PID` gone / not ours |
| `starting` | the process lives, the system has not said it is up | per cage, below |
| `up` | the system says it runs | TENEX: `TENEX IN OPERATION` (console or operator's log); TOPS-20: `SYSJOB ... STARTED` / `SYSTEM IN OPERATION`; ITS: `ITS 1652 IN OPERATION`; ELF: its herald; Linux: ncpd's socket; IMP: a fresh status file |
| `stopping` | going down | ITS: `NOT IN OPERATION` |
| `halted` | the operating system is down, the simulator still there | TENEX `HALT TENEX`, TOPS-20 `Shutdown complete`, ITS `SHUTDOWN COMPLETE` (or BUGDDT), `sim>` at the end of the console, an IMP status file older than 60 s |
| `unknown` | the cage could not judge | the exception |

`net` (hosts) is the network as the system itself last reported it: TENEX
the last `NETWORK ON|OFF, IMP ON|OFF` of its operator's log, TOPS-20 the last
`[Network on|off, IMP on|off]`, Linux ncpd's last `IMP going up|down`, ELF
the IMP's view.  Independently, every host gets the IMP's view of its ready
line (`IMP 49 hi4: host ready`, from the IMP's status file; the register
keeps the last value the host sent).  A modem line is `up` when both IMPs
received on it between two looks, `half` when only one did, `down` when
neither did although an IMP runs.

## For the web view: `arpa status --json` and `arpa list --json`

`arpa list --json` is the static description, merged and derived (no
processes looked at; cheap):

    {"name", "description", "portoffset", "runtime", "files": [...],
     "imps":  [{"name", "id", "number", "site", "config", "local", "note", "machine", "ports": {"console"}}],
     "hosts": [{"name", "id", "nicknames", "aliases",
                "address": {"imp", "host", "number", "octal"},
                "config", "local", "cage", "type", "os", "machine",
                "server", "user", "new", "table", "note",
                "ports": {"imp", "host", "tty", "console"}}],
     "lines": [{"imps": [a, b], "mi": [ka, kb], "ports": [pa, pb], "config", "local", "note"}]}

`config` is `active | planned | offline` (lines also `inactive`: an end is
not active); `local` = the entry comes from an overlay.

`arpa status --json` is the live state (a few seconds: it may wait for an
IMP's next status file):

    {"network", "time", "portoffset", "runtime", "tmux",
     "imps":  [{"id", "name", "kind": "imp", "config", "state", "net": null,
                "pid", "since", "evidence": [...],
                "lines": {"1": "receiving (78 words in 2 s)", ...},
                "interfaces": {"3": {"host", "ready", "rx", "tx"}}}],
     "hosts": [{"id", "name", "kind": "host", "config", "state", "net",
                "address": {...}, "pid", "since", "evidence": [...],
                "imp_sees_ready": true|false|null, "installed": false (only when not)}],
     "lines": [{"imps": [a, b], "state": "up|half|down|planned|inactive", "evidence": [...]}]}

`arpa web` (doc/web.md) is that web view.  Join the two by `id` (nodes) and by `imps` (lines).  A web page polls
`status --json` every 10-30 s; the actions map to `arpa up|down|install
NODE`; `arpa console NODE` is `tmux -S run/tmux.sock attach -t arpa:=ID`
(a web terminal would attach there), `arpa tty NODE` a telnet to
`ports.tty`.

## Machines: one segment over several computers (mode A)

A network can be spread over several computers that one person runs, with
one control: `arpa` (and `arpa web`) on the **control machine** starts,
stops, watches and opens consoles on every node, wherever it runs.

    "machines": {
      "vishnu": {"control": true, "address": "192.168.0.3"},
      "soma":   {"ssh": "soma.local", "address": "192.168.0.14",
                 "runtime": "/var/tmp/arpanet-zoo", "repo": "~/arpanet-zoo",
                 "portoffset": 500}
    },
    "imps":  [{"number": 2, "machine": "soma"}],
    "hosts": [{"name": "SRI-AI", "machine": "soma"}]

* `machines` (merged by name, like `sources`): `control` marks the control
  machine (exactly one; without a table there is one implicit machine
  `local`, which is what every single-machine description gets).  `ssh` is
  the ssh destination (default: the name), `address` the IPv4 address the
  *other machines* send to.  An IP, not a name: the simulators resolve
  names themselves (`localhost` became `::1` for the H316, see
  wip/linux-ncp), the Linux NCP daemon speaks IPv4 only, and the UDP
  sockets of simh are *connected* (below), so the address must be the one the
  datagrams really come from.  `runtime` (default: the same path as on the
  control) and `repo` (default `~/arpanet-zoo`) are where things live
  there, `portoffset` its own offset (default: the network's).  `python`
  and `ssh_options` are there for odd machines.
* `"machine"` on an IMP or a host (default: the control machine) says where
  it runs.  (Until now hosts used `machine` for the emulated hardware; that
  is `hardware` now.)
* **Ports and addresses are derived per end.**  Each end of a modem line or
  host link is a UDP port on the machine of that end, with that machine's
  offset (`port = base + 100*k + n + offset(machine)`).  An IMP's config
  (`run/gen/impN.simh`) attaches each modem line as
  `LOCALPORT:PEERADDR:PEERPORT`, PEERADDR `127.0.0.1` when the peer is on
  the same machine, else the peer machine's `address`; a host's link
  (`ARPA_IMPLINK`, `ARPA_IMPHOST`) the same way.  So links within one
  machine keep using loopback, and a node can move without anything else
  changing in the description.
* **Bind and send.**  simh's UDP (H316 `h316_udp.c`, also used by the KA10
  and KL10 IMP interfaces) binds the local port on the wildcard address of
  the peer's family and `connect()`s the socket to the peer: it only
  accepts datagrams from exactly that address and port.  The peer sends
  from its own bound port, and the kernel picks as source the address of
  the interface that leads to us; that must be the `address` we have for
  it.  Hence one routable IPv4 address per machine.
* **Firewalls.**  `arpa probe MACHINE` (with the nodes down: it binds their
  ports) sends datagrams both ways on every port pair that crosses between
  here and there and says which direction arrives.  When a direction fails
  it prints the command to open the ports on that machine (firewalld:
  `sudo firewall-cmd --add-port=LOW-HIGH/udp`); arpa never changes a
  firewall.  A blocked line is not silent in `arpa status`: the line shows
  `half` or `down` with the receiving counters of each end.

### The remote agent

Every remote operation is the same `arpa`, run on the other machine over
ssh as `arpa _agent REQUEST` (`lib/arparemote.py`).  REQUEST is base64 JSON
in an argument (stdin and the terminal stay free for `arpa console` and
`arpa telnet`) with the description as the control has it (the contents of
its files and of the imported segments), the machine's name and the arpa
command.  The agent writes the files into its checkout and runtime, sets
`ARPA_MACHINE`, `ARPA_NETWORK`, `ARPA_RUN` and becomes `arpa COMMAND`.  So
the remote side never works from a stale description, and judges and acts
on its own nodes with exactly the code of a single machine: its own tmux
server, pid files, cwd checks, consoles, cage stops.  A machine may add an
overlay of its own (`RUNTIME/net/machine.json`, written by `arpa deploy`:
only `sources` and `settings`, i.e. its own paths, never topology).

* `status`: nodes here judged here; for each other machine one call
  (`arpa _status IDS`) in parallel; a machine that does not answer within the
  call's timeout makes its nodes `unreachable` (with ssh's message as the
  evidence); lines between machines are judged from both IMPs' counters as
  before.
* `up`/`down`/`install`/`hosts`: per machine in parallel (IMPs of every
  machine first on up, hosts first on down), the remote output passed on
  prefixed `[soma]`.
* `console NODE`: `ssh -t` to the machine's tmux; `tty NODE`: telnet to the
  machine's address (the terminal port listens on all addresses);
  `telnet/ftp HOST` run where the Linux NCP host is.
* `log`: the remote nodes' `*.log` (and an IMP's status file) are mirrored
  with rsync into `run/machines/M/nodes/ID` on the control, which is what
  `arpa log` and the web page read.
* the web page's consoles of remote nodes: `arpa _screen ID HASH WAIT` (a
  long poll on the remote side: it returns when the screen changes) and
  `arpa _keys ID HEX DELAY` (all keys queued so far in one call).

ssh is the only trust between machines: `BatchMode=yes` (no passwords, no
questions), `ConnectTimeout=5`, `ServerAliveInterval`, and one master
connection per machine (`ControlMaster=auto`, `ControlPersist=600`, socket
`run/ssh/MACHINE` in the control's runtime: `~/.ssh` is never touched).
A status call over the master connection costs about 0.1-0.3 s; every call
has a timeout.  The web server stays on the control machine with its
token and loopback rules; it reaches other machines only through the agent.

### arpa deploy MACHINE

Copies what a machine needs, never anything else:

1. the checkout (`git ls-files -co --exclude-standard`) to `repo` there;
2. **binaries** (default): what the cages of the nodes assigned there need,
   as built here (`deploy_files()` of each cage: the H316 and the IMP
   program for IMPs; the KA10/KI10 simulators and tenex-zoo without the
   monitor sources and other systems' disks for TENEX; the linux-ncp
   programs) into the same paths under its runtime.  The simulators built
   here are dynamically linked; `arpa machines` lists the remote programs,
   `ldd` there shows missing libraries.  Or **`--sources`**: each source the
   cages need, pushed with `git push` over the same ssh connection into a
   bare repository under `RUNTIME/mirrors/` (objects borrowed from
   alternates here go along; nothing comes from the internet), the
   machine's overlay pointing `sources.*.mirror` (and tenex-zoo's
   submodules) there, then `arpa build` run there by its agent with its
   own compiler;
3. the **disks** (`state_files()`: a TENEX's `media/`, `installed-hosts`) of
   the nodes assigned there, but only when the machine has none yet
   (`--disks` copies them again).  A node's disks move with it: the copy left
   behind is stale.  A node that runs here is never copied.

## Foreign segments: somebody else's network (mode B)

Another person's segment is known only as a description: what a host
table needs and where its end of each joining modem line is.  No admin:
nothing of it is started, stopped or opened here.

* `arpa export` prints this segment's description for a peer:
  `{"format": "arpanet-zoo-segment", "segment", "exported", "contact",
  "imps": [{number, name, site, state}], "hosts": [{name, nicknames, imp,
  host, type, os, hardware, server, user, new, state}], "lines": [its own
  lines], "border": [{"imps": [ours, theirs], "address", "port", "mi"}],
  "udp": {address: [ports it binds]}}`.  Nothing in it says how to run it.
* The peer saves it and imports it in its description (an overlay):
  `"foreign": {"vishnu": {"file": "peers/vishnu.json"}}` (paths relative
  to the file that says it).  Its IMPs and hosts become **foreign nodes**
  (`config: foreign`, `segment: NAME`).
* **The joining lines** are ordinary lines of each side's own description
  between one of its IMPs and an IMP of the other's, e.g. `{"imps": [2, 49]}`.
  Each side numbers its own end (mi k, port) as always; the other end's
  address and port come from the other side's export (`border`).  So both
  sides declare the line, then export, then import the other's export: one
  round.  Before the peer's export says where its end is, the line is
  `unjoined` (in `list`, `status`, the map) and its IMP leaves it off.  An
  IMP that is to be the other side's can be named before the import as a
  placeholder `{"number": 49, "state": "foreign", "segment": "vishnu"}`, which
  the import replaces.
* **Conflicts are detected**, never resolved silently: an IMP number, host
  name or host address that both segments claim (other than a placeholder)
  stops `arpa` with both files named; so does a foreign host on one of our
  IMPs, and a UDP port that a foreign segment binds on an address that is
  also one of our machines and that we bind too (two segments on one
  computer must use port offsets that do not overlap).
* **What is seen of them** (`arpa status`, the page): a foreign IMP is
  `seen` when one of our IMPs receives on its line to it, `silent` when our
  IMP runs and hears nothing, `unknown` otherwise (no line of ours to it);
  a foreign host is judged by its IMP and its own state stays `unknown`
  (probing whether a host answers is not done: it would mean opening a
  connection to it).  A joining line is `up` when our end receives.
* **Admin is refused**: `arpa up|down|console|tty|install|hosts` on a
  foreign node stop with exit status 2 and "belongs to segment NAME"; the
  web API answers 403; the page shows a NOT OURS mark instead of the
  BOOT/HALT/CONSOLE buttons.  TELNET and FTP to foreign hosts work like to
  ours (they are in every host table).

## Host tables

Every system's table holds every host of the network: ours (on any
machine, active or planned) and the foreign ones, **sorted by host number**
so that the same network gives the same table on every machine and in every
segment (before this round the order of the description).  The table is
part of a system's disks or binary, so after a change of the hosts (a new
host, a peer's new export) `arpa status` says "host table changed" and:

* **TENEX**: `arpa hosts NODE` (the system up) loads the new table into the
  running system without reinstalling: a 7-track DUMPER tape with
  `<SYSTEM>HOSTS.TXT` (tenex-zoo's `mini-dumper`, `cat36`), attached at
  `sim>`, loaded with DUMPER as enabled OPERATOR on the console and renamed
  to a new version of `<SYSTEM>HOST-NAME/DESCRIPTOR-FILE.TXT` (as the install
  does it); then the system is halted properly and booted, because the
  monitor reads the table at start-up.  About a minute and a half; the disks
  keep everything else.  Every entry carries the NEW flag (tenex-zoo's
  userland/README.md: an entry without it is declared dead at an IMP reset).
* **TOPS-20, ELF**: `arpa install NODE` (the table is part of the install,
  75 s, or of the ELF binary, seconds).
* Unpacked images (`arpa images unpack`) carry the table of the time they
  were packed: `arpa hosts` afterwards.

## Known limits

* **A machine that runs nodes must not suspend.**  When soma's desktop
  (KDE powerdevil) suspended it for 1.5 minutes during the test, the H316
  carried on afterwards, but the KA10 simulator's timer calibration did not
  recover (`show clocks`: 24.7e9 cycles/s, idle sleeps of 6 s): SRI-AI
  answered its console one character every few seconds and could only be
  halted by hand.  Turn off automatic suspend on such machines (KDE:
  System Settings, Power Management, or `AutoSuspendAction=0` in
  `~/.config/powerdevilrc`); `systemd-inhibit` needs interactive
  authorisation over ssh, so arpa cannot hold the machine awake itself.
  While a machine is away its nodes are `unreachable` and the lines to it
  `unreachable`; actions that were running there go on (the agent ignores
  the hang-up) and are logged in `RUNTIME/agent.log` there.
* A machine needs one IPv4 address that every other machine can reach and
  that its datagrams come from; NAT between machines is not handled.
* The page's TELNET/FTP buttons need the Linux NCP host on the control
  machine (`arpa telnet` works from anywhere).
* Whether a foreign host answers is not probed.
* `arpa telnet/ftp` need the Linux NCP host up; ncp-telnet has no command
  mode (`^]` leaves).
