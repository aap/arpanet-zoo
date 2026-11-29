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
  lines 4-5).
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

## What the states mean

`arpa status` judges each node from evidence and says which:

| State | Meaning | Evidence |
|---|---|---|
| `planned` | in the description, not (yet) a running system | `"state": "planned"` |
| `offline` | exists, but not on this network | `"state": "offline"` |
| `down` | no process | no pid file, or `/proc/PID` gone / not ours |
| `starting` | the process lives, the system has not said it is up | per cage, below |
| `up` | the system says it runs | TENEX: `TENEX IN OPERATION` (console or operator's log); TOPS-20: `SYSJOB ... STARTED` / `SYSTEM IN OPERATION`; ELF: its herald; Linux: ncpd's socket; IMP: a fresh status file |
| `halted` | the operating system is down, the simulator still there | TENEX `HALT TENEX`, TOPS-20 `Shutdown complete`, `sim>` at the end of the console, an IMP status file older than 60 s |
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

## Known limits of this round

* One machine: `"machine"` per node is reserved (the links are UDP, the
  generated configs say 127.0.0.1); remote start is not implemented.
* `arpa telnet/ftp` need the Linux NCP host up; ncp-telnet has no command
  mode (`^]` leaves).
* A host table on disk changes only with `arpa install NODE`
  (`status` says when the generated table differs from the installed one).
