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
  | bridge | 15000 | UDP on loopback, the line bridge's end toward IMP n's line k (a line with `via`) |
  | link | 16000 | UDP, that bridge's outward socket (unless `via` gives `listen` or `port`) |
  | aux | 17000 | UDP on loopback, a link between two of a host's own processes (BBN-NCC: the converter at k, the simulator at k + 4) |

  The host links do not keep tenex-zoo's numbers (23051, 24051 ...): those
  were picked one by one and follow no rule; a rule that reproduced them
  would have to store them.  tenex-zoo's scripts take the ports from the
  environment (`patches/tenex-zoo.diff`), so its own defaults stay as they
  are.  `ARPA_PORTOFFSET` (or `"portoffset"`) shifts everything; the merged
  run here uses 400, which overlaps nothing of tenex-zoo's defaults.  Two
  networks of this kind on one machine need offsets that differ by at least
  1000 to be safe for every class (400 is enough while no IMP uses modem
  lines 4-5) — but not by about 1000-1600 either: the classes are 1000
  apart, so a modem port at offset 1800 is a tty port at offset 600
  (11149+1800 = 12949 = 12349+600, System C's terminal lines), and simh's
  UDP attach fails on a number that a TCP listener holds ("bind error 98").  Two *segments* (below) never clash at offsets that differ by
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

## Historical networks: inherit, live, dark, foreign IMPs

`networks/arpanet-1973.json` and `arpanet-1975.json` (doc/historical.md)
are whole networks of a date, 42 and 60 IMPs, most of which nobody runs.
Four small additions to the format, documented there in full:

* `"inherit": {"from": FILE, "keys": [...]}`: those top-level keys of FILE
  are merged first (the historical files take `sources`, `settings`,
  `portoffset`, `runtime` from network.json: one set of pinned simulators,
  one runtime).
* `"state": "historical"` for IMPs and hosts: **dark**, history only.
  Never started, in every host table (like a host that is down), left out
  of `arpa list`, `status` and `graph` unless `--all` (a one-line count
  instead), always in `--json`.  A dark IMP or host gives way to a segment
  that claims it, like a placeholder.
* `"live": {"imps": [...], "machines": {M: [...]}}`: the IMPs that run;
  every other IMP that is not another segment's is dark, and so is every
  host on a dark IMP.  An overlay's `live` replaces the file's.
* `"imps": [...]` in a `"foreign"` segment: those IMPs and every host on
  them are that segment's placeholders.  Lines between two of them are
  theirs (shown, not configured).

Derived for the page and `arpa list --json` (only in a historical
description, so that network.json's generated files do not change): host
`tier` (`runnable`: a cage; `described`: planned without one;
`historical`), the description's `history`, `live` and `islands` (the live
IMPs grouped by the lines between them, and the dark IMPs that would join
the groups); copied through when present: IMP `type`, `place`, `geo`,
`extra`, `uncertain`, `map_name`; host `authenticity`, `uncertain`,
`history`; line `satellite`, `extra`.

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

An **external host** (cage `external`, below) has no process here: it is
`up` (net `on`) when its IMP sees its ready line up (`IMP 2 hi2: host
ready`), `down` when the IMP's interface is attached but not ready (the
real machine is off, its simulator has left, or its system has not brought
the interface up), `unknown` when the IMP does not run or its status file
is older than a minute.  Its `pid` is always null.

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
                "ports": {"imp", "host", "tty", "console"},
                "external": false, "link_address": null,     (every host of ours)
                "media", "installed", "installed_image",     (active hosts here: their disks)
                "native_cage", "imp_link": {...}}],          (external hosts: below)
     "lines": [{"imps": [a, b], "mi": [ka, kb], "ports": [pa, pb], "config", "local", "note"}]}

`config` is `active | planned | offline` (lines also `inactive`: an end is
not active); `local` = the entry comes from an overlay.  `ports.imp` is
the IMP's end of the host's link (UDP, on the IMP's machine), `ports.host`
the host's end.  `link_address` is the address the IMP's host interface
sends to when the description gives one (an external host's real
machine), else null.  `media` is the directory of the host's disks here,
`installed` whether its cage takes it for installed, `installed_image` the
provenance of the disks: `{"file", "sha256", "release", "record"}` from
`run/nodes/ID/installed-image` (written by `arpa images fetch` and `unpack`,
removed by `arpa install`), null for disks made from scratch.  An external
host adds `native_cage` (the cage of the system it runs) and `imp_link`:
`{"imp_address", "imp_address_from", "imp", "hi", "host_port", "imp_port",
"simh"}`, where `simh` is its simulator's line (`at -u imp
HOSTPORT:IMPADDRESS:IMPPORT`).  With the shared
view (below) a foreign node or segment learned over a line has `learned`:
`{origin, path, hops, via, line, received, version, exported,
signed_by_origin}`; a segment has `source` (`line` or `file`), and the
whole `view` (as in `status --json`, without ages) when there are joining
lines through bridges.

`arpa status --json` is the live state (a few seconds: it may wait for an
IMP's next status file):

    {"network", "time", "portoffset", "runtime", "tmux",
     "imps":  [{"id", "name", "kind": "imp", "config", "state", "net": null,
                "pid", "since", "evidence": [...],
                "lines": {"1": "receiving (78 words in 2 s)", ...},
                "interfaces": {"3": {"host", "ready", "rx", "tx"}}}],
     "hosts": [{"id", "name", "kind": "host", "config", "state", "net",
                "address": {...}, "pid", "since", "evidence": [...],
                "imp_sees_ready": true|false|null, "installed": false (only when not),
                "external": true, "link_address" (external hosts only)}],
     "lines": [{"imps": [a, b], "state": "up|half|down|planned|inactive", "evidence": [...]}],
     "machines": {M: {"reachable", "error", "took", "age" (from the web page's helper)}},
     "address_notes": ["machine vishnu reaches maya from ... now, but ..."]}

`address_notes`: an address written for one of the machines that it does
not have, or that is not the source of its route to that peer (a VPN that
renumbered it), one line each with the cure; each machine judges its own
(the other machines' come with their agent's answer).  An IMP whose UDP
socket still sends from an old address (`/proc/net/udp` against the route
now) has `stale_sockets` (`{"mi2": why}`) and a `restart`, and the line's
evidence says it.

With foreign segments: a foreign node's `state` is one of `seen`,
`reachable`, `silent`, `no route`, `unknown`; it has `reach` (`{reachable,
imp, tables, by: [{imp, line, next}]}`: which of our IMPs' routing tables
have a path, over which line, to which next IMP; null when none of our
IMPs runs), `origin` (the `learned` facts plus `age` and a `text` such as
"c via b (passed on, not signed by c), over line 49-2, 3 min ago") and,
for a host after `arpa ping`, `ping` (`{time, ok, replies, ms, output,
via}`).  At the top, with joining lines through bridges: `view` =
`{settings, peers: [{line, id, segment, from, version, received, age,
made, accept, publish, segments_direct, segments_via, imps: {direct, via},
hosts: {direct, via}, bridge: {state, view: {peer_speaks, ours,
peer_has_ours, theirs, receiving, counters}}}], segments, rejected:
[{segment, path, line, why}], conflicts: [{kind, what, segments,
action}], manual_wins, warnings}`, and `host_tables` = `[{id, name, cage,
format, state, why, changes, action, how}]` (also whenever a table is
stale).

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
  and `ssh_options` are there for odd machines.  `addresses` (`{PEER:
  IPv4}`) is for a machine that some peers reach over another network than
  the rest (a LAN for one, a VPN for another): PEER sends to that address
  instead of `address`, and the datagrams to PEER must come from it (the
  kernel's route towards PEER; `arpa probe PEER` shows it).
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
  here and there and says which direction arrives (`arpa probe M1 M2`: between
  two other machines, both agents probing).  When a direction fails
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
  with rsync (or, on a machine without it, what grew since the last time,
  by a few lines of Python there) into `run/machines/M/nodes/ID` on the control, which is what
  `arpa log` and the web page read (the page's mirror goes through its helper, below).
* the web page (which asks every few seconds) does not start an agent per
  question: it keeps one **helper** per machine, `arpa _serve` started once
  by the agent over one ssh connection (`R.Helper`, `R.serve`).  Requests
  and answers are JSON lines on that connection's stdin/stdout, each with
  an id, each answered in a thread there: `status IDS` (the same judgement
  as `_status`), `screen WINDOW HASH WAIT` (a long poll there: it captures
  the pane again only when the node's console.raw grows, a key was typed
  into it, or every 2 s), `keys WINDOW HEX DELAY` (typed in order, at
  once), `logs` (the log mirror: what grew since the sizes the mirror has)
  and `ping`.  Before, every one of these was an ssh session and three
  Python start-ups there (about 2 s of CPU on a small ARM board): the page
  cost such a machine about half a core, a key took 2 s to echo.  Now the
  page costs it a few per cent and a key echoes in about 0.15 s over a
  24 ms VPN.  The other machines' status is judged at most every 4 s while
  a page looks (asks for /api/state; a hidden page asks every 15 s) and
  every 60 s when none does; the page says how old it is.  The helper ends
  at the end of its stdin (the control or the connection gone), after 90 s
  without a request (a connection that died without closing; the control
  pings every 20 s), and when arpa's files change there (arpa deploy: the
  control starts the new one).  A helper that does not start within 30 s,
  or a connection that breaks, makes the machine unreachable; it is tried
  again 10 s later.  A changed description starts a new helper.
* `arpa test`'s checks that type on a console (ELF's, an ITS's):
  `arpa _console ID DELAY LIMIT`, one ssh call for the whole session
  (`R.ConsoleStream`): its stdout is what the console prints from then on
  (console.raw as it grows), its stdin the keys, typed at least DELAY
  apart; it ends with the connection or after LIMIT seconds.  Terminal
  lines of remote hosts are reached at their machine's address.  Every
  check has an overall deadline (`--deadline SECS`, default 1200): then it
  FAILs, its sessions are closed and the next check runs.

ssh is the only trust between machines: `BatchMode=yes` (no passwords, no
questions), `ConnectTimeout=5`, `ServerAliveInterval`, and one master
connection per machine (`ControlMaster=auto`, `ControlPersist=600`, socket
`run/ssh/MACHINE` in the control's runtime: `~/.ssh` is never touched).
A status call over the master connection costs about 0.1-0.3 s; every call
has a timeout.  The web server stays on the control machine with its
token and loopback rules; it reaches other machines only through the agent.

### arpa deploy MACHINE

Copies what a machine needs, never anything else (with rsync; on a
machine without rsync with tar over the same ssh connection):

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
  `seen` when one of our IMPs receives on its line to it, `reachable` when
  the routing table of one of our IMPs has a path to it, `silent` when our
  IMP on its line runs and hears nothing, `no route` when our running IMPs'
  tables have none, `unknown` otherwise; a foreign host is judged by its
  IMP (probing whether the host itself answers is done only on request:
  `arpa ping HOST`, "The shared view").  A joining line is `up` when our
  end receives.
* Over a joining line through bridges the exports are exchanged by the
  bridges themselves, and passed on to the segments behind: "The shared
  view" below.
* **Admin is refused**: `arpa up|down|console|tty|install|hosts` on a
  foreign node stop with exit status 2 and "belongs to segment NAME"; the
  web API answers 403; the page shows a NOT OURS mark instead of the
  BOOT/HALT/CONSOLE buttons.  TELNET and FTP to foreign hosts work like to
  ours (they are in every host table).

## External hosts: a real machine on our IMP

There are three ways for something of the network to be elsewhere:

| | a machine we drive (mode A) | somebody else's segment (mode B) | an external host |
|---|---|---|---|
| what is elsewhere | some of our IMPs and hosts, on a computer of ours (`machines`) | their IMPs and their hosts | one host of ours, on one of our IMPs |
| who runs it | our control, over ssh (the agent) | its owner, with their arpa | its owner, by hand: a PiDP-10 booted from its panel, a simulator of their own |
| what we know of it | everything: the same code judges it there | their export (or what their bridges tell ours) | its entry in our description, and its IMP's view of its ready line |
| in our host tables, TELNET, FTP | yes | yes | yes |
| boot, halt, console, install | yes, there | no (`arpa up` says whose it is) | no (`arpa up` says where it runs) |
| the link | modem lines and host links between machines, at each machine's `address` | joining lines, declared by both | its IMP's host interface, at the host's `link_address` |

An external host is described like any host: name, `imp`, `host`, type,
nicknames, the host-table flags.  `"cage": "external"` (`cages/external`)
says arpa does not run it, and `"link_address"` is the IPv4 address of the
real machine, which the IMP's host interface sends to:

    attach -u hi2 IMPPORT:LINKADDRESS:HOSTPORT          (run/gen/imp2.simh)

The real machine's simulator attaches its IMP interface to the other end,
`at -u imp HOSTPORT:IMPADDRESS:IMPPORT`, where IMPADDRESS is the address of
the IMP's machine as the real machine reaches it.  The ports are those of
the grid (`host-imp` 21000, `imp-host` 20000, `+ 100*host + imp + offset`),
both on the IMP's machine's offset: an external host's `machine` is its
IMP's, which is also where its state is judged (that machine's agent reads
the IMP's status file).  So an external host on an IMP of another machine
of ours works the same way: the attach is in that IMP's configuration, and
IMPADDRESS is that machine's.  IMPADDRESS is `"imp_address"` of the entry
when given, else the address the IMP's machine would send from towards the
link address (the kernel's route, `ip -4 route get`: with a LAN and a VPN
the one on the way to the real machine; over ssh for another machine),
else that machine's `address`.  Several external hosts may share one link
address (one PiDP-10 that is MIT-AI one day and SU-AI the next, or two
simulators on one board): their ports differ.

What arpa keeps of the host's own system is its *native cage*
(`"native_cage"`, written by `arpa external`; else the cage the first
description file gives the host): how TELNET sends Return to it
(`telnet_return`), the options of its IMP interface (`imp_options`, e.g.
ITS's `convert`; `arpa external` writes them into the entry as the cage gave
them before), and where the zoo keeps a copy of its disks that the real
machine may take (`media`, `installed_image`; `arpa images fetch HOST`
works for it).

The state comes from the ready line alone (above, "What the states mean").
Over UDP the ready line travels only in datagrams: a host's simulator sends
it when it changes and with every message, so the IMP sees a machine that
was switched off only if its simulator said so on the way out (ka10-simh
patch 0010: the KA10's IMP interface drops the line when it is detached, as
at QUIT); a simulator without that patch, a halted processor at `sim>`, or
a machine that lost its power or its network stays "ready" for the IMP
until it is attached again.  The other way round the H316 drops the IMP's
ready line when it lets go of a host interface (`patches/h316-down.patch`),
so that a host sees its IMP restart: TENEX says "IMP was down", linux-ncp
forgets its RFNMs, and ITS, whose MIT interface now sets its IMP error
flag for it (patch 0009), takes the IMP for crashed and its system job
brings the interface up again by itself (about two minutes later in our
tests: ITS's own retry).  A real machine that stays on while the zoo
restarts its IMP needs those two KA10 patches in its own simulator.

`arpa external HOST ADDRESS` (lib/arpaexternal.py) writes the entry into
network.local.json (the overlay every profile reads after its first file),
atomically, keeping the rest of the file; an entry that was there before
keeps its old values in `"before_external"` for `--remove`; the same call
again changes nothing; it refuses an unknown or foreign host, an IMP, a
host that is not active, an address that is not an IPv4 literal, a host
whose own system runs here (it could not be halted once it is external),
and a profile whose later overlay would undo it.  It runs `arpa gen`, never
starts or stops anything: the IMP takes the new address when it is
restarted.

## Joining lines through NAT

simh's UDP sockets are bound and `connect()`ed to one peer address and
port, so a line between two machines needs each to reach the other at a
fixed address and port.  Two people at home behind NAT routers (no port
forwarding; a wifi one does not control; a phone hotspot) do not have
that.  A VPN would do, but needs accounts or keys on both machines and a
third party; what is needed is only that two UDP endpoints find each other.

**The line bridge** (`lib/arpalink.py`, `arpa _bridge CONFIG`).  A line
with `"via"` is attached in the IMP's config to `127.0.0.1:BRIDGEPORT`
(port class `bridge`, 15000; the IMP keeps its own `modem` port); the
bridge binds that port on loopback, `connect()`s to the IMP's, and owns
one outward UDP socket per address family (class `link`, 16000, or
`via.listen` / `via.port`; the same port number for IPv4 and IPv6).  Two
sockets rather than one dual-stack socket: an AF_INET6 socket with
IPV6_V6ONLY off would give IPv4 peers as `::ffff:a.b.c.d`, its default
differs between Linux and the BSDs, and OpenBSD has no such sockets at
all; with IPV6_V6ONLY set explicitly each family behaves the same
everywhere and has its own NAT mapping or firewall state.
So the port that the NAT maps is the one that did the rendezvous, and the
IMP needs no change.  One bridge per line end, a process of its own
(`bridge-miK.pid` in the IMP's node directory, checked by cmdline and cwd
like everything else), started by `arpa up` with the IMP (and again by
`arpa up IMP` when the IMP runs and the bridge does not), stopped with it.
It writes `bridge-miK.status` (JSON, every second) and `bridge-miK.log`;
its config `bridge-miK.json` (mode 600) holds the secret.

* `"via": {"rendezvous": "HOST:PORT" | ["HOST:PORT", ...], "id": ID
  [, "relay": true|"force"] [, "local": false] [, "ipv4": false |
  "ipv6": false] [, "bind6": ADDRESS]}`: through a rendezvous server.
  HOST is a name (all its A and AAAA addresses are used), an IPv4
  address or an IPv6 address in brackets; a list for a server whose name
  lacks an AAAA (`["vps.example.org:4004", "[2001:db8::4]:4004"]`) or for
  several servers.
* `"via": {"listen": PORT, "id": ID}` on the side that can be reached,
  `"via": {"connect": "HOST:PORT", "id": ID}` on the other: no server; the
  listening bridge learns the other end's address from its authenticated
  datagrams (so that end may move).
* The secret is never in a description: `links.local.json` (gitignored,
  `ARPA_LINKS`), `{"links": {ID: {"line": [a, b], "secret": HEX, "via": {...}}}}`.
  `arpa link new LINE ...` makes an entry and prints a token (`azlink1:`,
  base64 JSON with id, line, via, secret) for `arpa link add` on the other
  side.  IPv6 did not change the token: its via may now hold a list, which
  only this arpa reads (an older one refuses it with "give HOST:PORT";
  with one server string a token is the same as before).  A line without `via` in the description takes the via of the link
  for its IMP pair; `"via": false` in the description keeps it a plain
  line whatever links.local.json has for that pair (a profile in which the
  two IMPs are joined directly, while a link of another profile is kept).
  `arpa deploy` copies links.local.json (mode 600) to
  a machine that runs such an IMP.
* Without `via` nothing changes: the generated IMP configs, host tables
  and `arpa list` of every profile were compared before and after
  (identical but for the new `"via": null` in `list --json`).
* Both ends must agree on the id and the way; `arpa` warns when the
  other segment's export disagrees.  The id need be unique only between
  the two peers: the server sees `HMAC(secret, id)`, not the id.
* A via line needs no `"address"` for its machine, and no `border`
  address in the export: the export says `"via": {"rendezvous", "id"}`.

**The rendezvous server** (`tools/rendezvous.py`, also `arpa rendezvous`;
self-contained so that it can be copied alone to a rented machine).  For a
rendezvous id it keeps, per side (0 = the lower IMP number) and per
address family, the observed address:port of that end and its signed
registration, and tells each end the other's.  It listens on both
families (`--bind`, repeatable; default `0.0.0.0` and `::`, the latter
IPv6-only; without IPv6 in the kernel it serves IPv4 and says so).  A
bridge registers over each family it has; the two registrations of one
end are linked by its session (a registration of a new session drops the
other family's of the old one), and INFO carries every address the server
has seen of us and of the other end (an extension after the old fields,
which older bridges ignore; older servers do not send it).  Two different
bridges registering in turn as the same end (both ends of a line believe
they are side 1, or one line running twice) are a **conflict**: the server
logs it once, sets a flag in INFO, and the bridges say `conflict` instead
of waiting for ever.  Registrations repeat every 4 s (10 s once the line is
through), expire after 60 s, and nothing is on disk: a restarted server
knows everything again within seconds, and a line that is through does not
need it at all.  It answers a first registration only with a **cookie**
bound to the sender's address (smaller than the question): only a
registration that echoes it counts, so nobody can register somebody
else's address.  Probes (for `arpa link test`) are answered with the
address seen, smaller than the probe.  Per source address 60 datagrams a
second (burst 120), datagrams over 1500 bytes dropped, at most 64
registrations per address: no amplification, little use for floods.
Over IPv6 the unit of these limits is the /64, not the address (one home
has 2^64 of them).  The same cookies, sizes and limits hold over both
families; a probe that asks for a second answer from another server port
(how `arpa link test` sees whether a datagram that is not a reply gets
in) must be 128 bytes, twice what the two answers are.
`--relay` lets it also forward datagrams for ends whose registration
asks for it (500/s and 256 KB/s per end, 2 MB/s in all), only to the
address the other end registered from.  `--key` restricts it to bridges
that know a server key.

**Punching.**  Each end registers with its local address:port as well
(`local` candidates: two machines behind one router reach each other
directly whether the router hairpins or not); the server's answer gives
the other end's public address:port and its signed registration (whose
MAC the bridge checks: the server can lie about where an end is, not about
who registered).  Both ends then send PEER datagrams to every candidate.
In **rounds**: the first 2 s with IP TTL 3 (`via.punch_ttl`), which opens
our own NAT's mapping but dies in the internet before the other end's NAT;
then normal datagrams every 0.5 s until 15 s; if not through, 35 s quiet,
then the next round.  Both ends start a round when the server tells them
of the other, so they keep step.  The low TTL is not decoration: the
netns test showed that without it the first datagram to arrive at a Linux
NAT before that side has sent anything leaves an "unreplied" conntrack
entry, the other end's own datagrams then get another source port, and
the two wait for each other for ever (`cone-cone-no-low-ttl`).  An
authenticated datagram from anywhere teaches the bridge where the peer
is (`seen`); it answers there at once.  The line is **direct** when we
hear the peer and its datagrams say that it hears us; keep-alives every
2 s hold the NAT mappings open (the IMPs' own traffic is not relied on).
Nothing from the peer for 15 s: re-register at once and punch again
(a new address of the peer, a restarted peer, a rebooted router).

**IPv6.**  The candidates are a list, in this order: the other end's IPv6
address as the server sees it (kind `ipv6` when it is also one the end
registered, i.e. not translated; `ipv6-seen` when not: NAT66, rare), the
other IPv6 addresses it registered, its public IPv4 address:port, its
local IPv4 address.  A bridge registers every usable global IPv6 address
of its machine (up to 8; from /proc/net/if_inet6 on Linux, `ifconfig`
elsewhere; the one the kernel would send from toward the server first,
then stable ones, temporary "privacy" ones, deprecated ones last; never
link-local fe80::/10 or unique-local fc00::/7: two machines in one house
have the local IPv4 candidate), looks at them every 5 s and registers at
once when they change.  It sends to all candidates of the families it
can use (IPv6 only with a global address) and takes the first that
answers with a valid MAC; when several answer, the better **rank**: IPv6,
then the LAN, then public IPv4.  For 6 s after first hearing the peer it
still sends to its better candidates, so that an IPv4 path that answered
a moment earlier gives way to IPv6; afterwards it stays, unless the
chosen address is silent for 3 s while another one is heard (a peer whose
privacy address rotated).  Both ends rank alike, so they settle on the
same path.  A peer whose candidates are all of a family we cannot use:
state **no common family**, said so, rather than punching for ever; with
the relay allowed the server joins the two families (IPv6 in, IPv4 out).
Over IPv6 nothing is translated: the only thing in the way is each
side's stateful firewall (replies only), which the simultaneous sending
opens like a NAT's mapping; the low-TTL start (as hop limit) is harmless
there.  A server reachable over IPv4 only still works for IPv6: the
signed registrations carry the IPv6 addresses (tests/natlink.py
`v6-server-ipv4-only`); it just cannot report how they look from outside.
`arpa status` and the page say `direct: over IPv6 to [ADDR]:PORT (ipv6
candidate)`, `UP, IPv6`; the status file has `family`, `public6`,
`servers` (each with its family and how it sees us), `candidates` (with
when each last answered) and counters per family (`rx6`, `tx4`, ...).

**Relay.**  With `"relay": true` and a server started with `--relay`, a
line not through after 12 s of punching sends its datagrams (still with
their MACs) to the server, which hands them to the other end: state
**relayed**, the server named in `arpa status` and on the page.  Punching
goes on in its rounds; when the direct path works, the relay is no
longer used.  `"relay": "force"` uses only the relay (a test of it, or a
path that punches but loses).  Without `--relay` on the server, or
without `relay` in both ends' via, nothing is ever relayed.

**The datagrams** (all begin `AZ`, version 1, a type; tools/rendezvous.py
has the layouts): PEER (side, session, session start, time, sequence,
"I hear you directly / through the relay", the session heard), DATA (side,
session, sequence, the IMP's datagram), each with an HMAC-SHA256 (16
bytes) under a key derived from the secret and the id.  A bridge accepts
only datagrams with a valid MAC, from the other side (not its own,
reflected), of the current peer session (a new session only with a later
start and a time within 5 minutes of ours: clocks must be roughly right),
with a sequence number not seen before (a window of 128).  Everything else
is counted (`bad_mac`, `stranger`, `replay`, `stale`) and dropped.

**States** (`bridges` of the IMP in `arpa status --json`, the line's
`bridges` and `path`): `waiting for peer` (registered, the other end not;
or the server not answering yet), `punching` (candidates known, not
through; also "hear the peer, it does not hear us yet"), `direct`,
`relayed`, `dead` (no bridge process, a stale status file, or the server
silent for 30 s with no peer).  A via line is `up` only when our IMP
receives on it *and* our bridges are direct or relayed.

**Threat model.**  The bridges authenticate; they do not encrypt.  IPv6
changes nothing in it, but two things are worth knowing: over IPv6 the
other end and the server see the machine's real address (no NAT hides
it; with privacy addresses one that changes daily), and every global
address the bridge registers is in its signed registration, which the
server hands to whoever registers as the other side (that needs the
rendezvous id, i.e. being on the path).
* Anybody on the path (the wifi, the ISPs, the VPS's provider) and the
  server's operator see the IMP traffic (TELNET passwords included, as in
  1975) and can drop, delay or reorder it: a line can always be cut.
* They cannot inject or alter datagrams into an IMP: without the secret
  they cannot make a MAC; replays of captured datagrams are refused
  (sequence window, session order).  Through the relay, the server is just
  another such path.
* Knowing the server and the rendezvous id (it is visible on the path) is
  enough to register as one side with a wrong MAC: the server, which
  cannot check the line's MAC, may then point the real other end at the
  impostor for up to one registration interval; the bridge checks the
  registration's MAC and ignores it.  A captured registration replayed
  from elsewhere (within 5 minutes) can do the same; it costs at most
  the time until the next genuine registration (DoS, not injection).
* A fresh bridge accepts the first authenticated datagram's sender as the
  peer: a replay from another address can divert our keep-alives until
  the real peer's next datagram (2 s).  DoS again, not injection.
* The server itself: rate limits, size limits, cookies (no answers to
  spoofed addresses larger than the question), no relay unless it was
  started with `--relay` and both ends' `via` allow it (a bridge without
  `relay` drops what comes through the relay, `relay_refused`).  Without `--key` anybody may register random ids with it
  (bounded by the limits).
* The secret: in links.local.json (mode 600), the bridge configs in the
  runtime (mode 600), and the token you send.  Send the token over a
  channel you trust; `arpa link forget ID` and a new `arpa link new`
  replace it.  Never in git or in an export.

**Tests.**  `arpa test --link` (tests/link.py, loopback, no NAT, 29
checks: direct, data both ways, strangers and forged datagrams, an
impostor registration, peer restart from another port, server down and
restarted, IMP restart, peer silent and back, forced relay, relay refused
by a server without `--relay`, server key, listen/connect and a moving
connecting side, no amplification; over `::1` (a user cannot add more
loopback addresses, so the ends differ by port only, and address
selection and firewalls are not covered): the `[ADDR]:PORT` syntax, IPv6
chosen over IPv4, the server linking an end's two registrations, data
over IPv6, the simulated firewall, IPv6-only ends, a server over IPv4
only, no common family and the relay joining it, listen/connect over
IPv6; and a side conflict).  `python3 tests/natlink.py [--imps
H316 IMPDIR]` builds real NAT with netfilter in a user namespace (unshare
-Urnm; no root): cone-cone direct, the control without the low TTL,
symmetric with cone (fails, as it must), the same and symmetric-symmetric
through the relay, two hosts behind one NAT (local candidates; and without
them, which needs hairpinning), `arpa link test`'s estimate behind both
kinds; with `--imps` two real H316 IMPs whose routing tables must come to
reach each other.  The same namespaces have routed IPv6 (2001:db8::/32,
no translation) and a stateful ip6tables firewall in each router (in from
the WAN: ESTABLISHED,RELATED only): `arpa link test` over IPv6 (not
translated, ports preserved; the non-reply datagram dropped with the
firewall, let in without it), both ends behind the firewalls with
symmetric IPv4 NAT (direct over IPv6), one side without IPv6 (IPv4 as
before), a server over IPv4 only (still direct over IPv6), no common
family, and the relay joining it.

## The shared view: everybody sees the whole network

Exchanging `arpa export` files by hand gives each side its neighbour's
hosts, but only while somebody remembers to do it again, and never the
segments behind the neighbour.  Over a joining line *through bridges*
there is an authenticated channel anyway; the descriptions now travel
over it (`lib/arpaview.py`; the datagram layouts are in
tools/rendezvous.py).  After `arpa link add` and `arpa up` the other
side's IMPs and hosts appear by themselves, and so do those of the
segments behind it.

**What travels.**  A *bundle*: `{"format": "arpanet-zoo-view", "v": 1,
"from": SENDER, "segments": [{"segment": ORIGIN, "path": [ORIGIN, ...,
SENDER], "exported", "hash", "export": {...}}]}`.  The sender's own entry
is its `arpa export` (IMPs, hosts, own lines, border ends: no secrets, no
local paths; `contact` left out) with path `[SENDER]`; an entry it passes
on keeps the path it came by, with the sender appended.  A sender passes
on only what it accepted itself (the rules below), never what came to it
over the same line (split horizon), never an entry whose path contains the
peer, and nothing longer than its hop limit.  `arpa export --full` prints
the same bundle (for the manual path: a bundle file named in `"foreign"`
is imported like one that came over a line).

**On the wire.**  DESC datagrams, a new type (10) of the bridge protocol,
with the side, session, sequence number and HMAC of the line like DATA:
the same key, the same replay window, accepted only from the peer's
current session.  Operations: OFFER (hash, time, size, number of
fragments), WANT (hash and a bitmap of the missing fragments), FRAG (at
most 1024 bytes of the zlib-compressed JSON; 1103 bytes with the relay
header, under every MTU we meet), HAVE (hash: complete).  The receiver
pulls: it answers an OFFER of a version it does not have with WANT, asks
again every second while fragments are missing (64 per WANT), checks the
SHA-256 of the whole, decompresses at most 4 MB, checks the bundle's form
and stores it; then HAVE.  The sender offers a version every 5 s until
the peer has it, then every 60 s (one OFFER and one HAVE a minute), and at
once when it changes or the peer restarts.  Limits: 512 fragments (512 KB
compressed), 64 segments per bundle, 64 IMPs and 256 hosts per segment.

**Compatibility.**  A bridge sets a new bit (P_DESC, 4) in the flags of
its PEER datagrams and sends DESC only to a peer whose PEER datagrams have
it.  A bridge of the previous code ignores unknown flag bits and never
sets this one, so it never gets a DESC (it would count one as a
`stranger` and drop it); the line itself is unchanged
(tests/link.py `desc-old-peer`, also run against the previous commit's
bridge).  The rendezvous server relays DESC only from this version on: a
line that is **relayed** through a server of the previous code carries
the IMPs' traffic as before but no descriptions (update tools/rendezvous.py
on the server).  An `arpa up IMP` of the new code starts a bridge of the
old code again (its configuration changed), which drops the line for a
few seconds.

**Where it is kept** (the runtime of the machine that runs the bridge,
never the repository): `RUNTIME/view/out.json` (our export and what we
pass on, written by `arpa gen` and by `arpa _view`, which a bridge runs
when a file of the description, links.local.json, the profile or a
received bundle is newer than out.json; the export's time stamp is kept
while its content does not change, so that an unchanged description is
an unchanged version), `RUNTIME/view/in/line-A-B.json` (the bundle
received over line A-B, with when it came and its version).  What came
stays when the peer goes away (the host tables do not flap); `arpa peers`
and the page show its age.

**Importing** (every `arpa` command, `Net`): each bundle received over a
current joining line whose setting accepts descriptions gives foreign
segments, as if their exports were in `peers/`.  Per origin the shortest
path wins (then the newest).  Not accepted, with the reason in `arpa
peers`:

* our own description come back, or one whose path contains us (loops);
* one that claims an IMP number, a host name, nickname or alias, or a host
  address of ours, or puts a host on one of our IMPs ("a segment never
  accepts a description that claims its own nodes"): the whole segment;
* more hops than the hop limit (default 4), or more than one with
  `"direct_only": true`; a segment named in `"refuse"`; anything over a
  line with `accept_description: false`.

Two other segments that claim the same IMP number, host name or host
address are a **conflict**: shown in `arpa list`, `arpa status`, `arpa
peers` and as a warning, and neither claim is used (no host table gets
either; hosts on an IMP in conflict go with it) until one side changes.
A manual `"foreign"` segment whose file is there wins over what a line
brings of the same segment (`arpa peers` says so: remove the file to
follow the line); one whose file is missing is taken over by the line (its
placeholders included).  The local name of a learned segment: a manual
segment of the same name, else the segment of a placeholder IMP it
claims (so `examples/segment-mit.json`'s placeholders for `zoo` get aap's
segment), else its own name.  Host names must be letters, digits and `-`,
a letter first, at most 39 characters (what TENEX, TOPS-20 and ELF take;
ELF at most 12: a longer foreign name is left out of ELF's table, which
reaches that host by number); a host with another name is shown by number
only and kept out of every table, an unacceptable nickname is dropped.
IMP names are always `IMP n` (a learned name cannot collide with ours).

**Settings.**  Per line: `"accept_description"` and
`"publish_description"` (true or false) in the link's entry in
links.local.json (`arpa link new/add` write both true: the peer is
authenticated by the line's secret), or in the line's `via`; without
either, true.  For the whole view: `"view": {"hop_limit": 4,
"direct_only": false, "refuse": [SEGMENT...]}` in the description or in
links.local.json (which wins; `arpa peers accept|refuse NAME` and `arpa
peers direct-only yes|no` write it there).  `refuse` refuses a segment's
own description wherever it comes from; refusing a direct neighbour
(`arpa peers refuse mit` or `refuse 12-6`) turns off the line's
`accept_description`, which refuses everything over it.

**Trust.**  A direct neighbour's own description is authenticated by the
line's secret: only the holder of the secret can have sent it.  A
description it passes on is **not signed by its origin**: A shares no
secret with C, so what A learns of C via B is what B says of C.  B can
invent segments, leave hosts out, or claim free addresses for C.  It
cannot take over A's own IMPs, names or addresses (refused), and it can
make up nothing that A's IMPs would route to unless the line to it is
real: the view only names hosts, it creates no lines.  Such nodes are
marked "via B" (`arpa list` WHERE `[c via b]`, `learned.signed_by_origin:
false`, `arpa peers`); `"direct_only": true` accepts only what each
neighbour says of itself.  The host tables are not changed in the running
systems by any of this (that needs `arpa hosts`, below), so a lie in a
passed-on description costs at most a wrong name in a table that the
operator chose to load.  Within the line's own threat model nothing
changes: a party on the path can drop DESC datagrams (the view then stays
as it was), not forge or replay them.

**Lines without a bridge** (address and port in the exports, mode A
machines) carry no descriptions: the manual path (`arpa export`, a file
in `peers/`) stays as it was, `arpa export --full` adds what we pass on.

**What is seen of the far nodes.**  IMP 3050's routing table (RUT, in the
status file since the backbone round) says for every IMP whether it is
reachable and over which of our IMP's lines.  A foreign IMP is now `seen`
(our IMP receives on its line to it), `reachable` (the table of one of our
running IMPs has a path to it: "IMP 4 is reachable through IMP 2 (routing
table of our IMP 49: line 1, to IMP 2)"), `silent` (our IMP on its line
hears nothing, and no table has a path), `no route` (our IMPs' tables have
none) or `unknown` (no running IMP of ours to ask).  `reachable` says that
a path is there, not that the IMP's hosts are up.  A foreign host gets its
IMP's state (`seen` or `reachable`); the host itself is probed only by
`arpa ping HOST` (one NCP echo, three times, from the Linux NCP host;
the answer kept in RUNTIME/view/ping/ID.json and shown as `ping` in
status), never periodically.

## Host tables

Every system's table holds every host of the network: ours (on any
machine, active or planned) and the foreign ones, **sorted by host number**
so that the same network gives the same table on every machine and in every
segment (before this round the order of the description).  The table is
part of a system's disks or binary, so after a change of the hosts (a new
host, a peer's new export) `arpa status` says "host table changed" and:

`arpa status` lists our systems whose table is stale (`host_tables` in
`--json`: per host `current`, `stale` with the hosts that are new or gone
since, `unknown` or `n/a`, and the command), compared with the table that
the description gives now, so also right after a neighbour's description
changed; the cages keep a copy of the table they installed
(`nodes/ID/installed-hosts.txt`) for the list of changes.  `arpa hosts
--all-stale` does the TENEXes among them.  Nothing is loaded by itself:
loading restarts the system.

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
* Fetched or unpacked images (`arpa images fetch`, `unpack`) carry the
  table of the time they were packed (the default network's, for a
  release); they bring it as `installed-hosts.txt`, so `arpa status` says
  when it differs from this network's: `arpa hosts` afterwards.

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
* **Wi-Fi power saving** on a machine (soma, Dec 2026: `iw dev wlp4s0 get
  power_save` on) delays datagrams *to* it by 0.4-8 s while it sends
  nothing itself: ssh connections time out, rsync breaks on the
  ServerAlive limit.  Turn it off (`iw dev IF set power_save off`, or
  NetworkManager `wifi.powersave = 2`); as a stopgap a ping from that machine
  to the control keeps its radio awake.  Once its IMPs run they send
  enough.
* **The cost of an IMP** with the idle patch is mostly system calls (about
  240 wake-ups a second): 0.7 % of a core on an i7-1185G7, 8 % on an
  i5-6200U whose kernel mitigates with IBRS (a syscall 1.3 us instead of
  0.17), 7-11 % on a Raspberry Pi Zero 2 W.  The Pi (414 MB) carried 20
  IMPs and ELF; memory is its limit (an IMP is 3 MB of h316 and 8 MB of
  console stamper), 16 is comfortable.
* A machine needs one IPv4 address that every other machine can reach and
  that its datagrams come from; NAT between machines is not handled,
  except on lines through bridges ("Joining lines through NAT").
* The page's TELNET/FTP buttons need the Linux NCP host on the control
  machine (`arpa telnet` works from anywhere).
* Whether a foreign host answers is probed only by `arpa ping HOST` (an NCP
  echo from the Linux NCP host, which must be on this machine).
* Descriptions travel only over joining lines through bridges, and are
  imported from the bridges of the control machine: a bridge on another
  machine of a mode A segment keeps what it receives in that machine's
  runtime, where the control does not read it yet (the agents get the
  control's view, so every machine builds the same host tables).
* A line relayed through a rendezvous server of the previous code carries
  no descriptions (the server relays only PEER and DATA): update the
  server.
* `arpa telnet/ftp` need the Linux NCP host up; ncp-telnet has no command
  mode (`^]` leaves).
