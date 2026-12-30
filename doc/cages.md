# Cages: how arpa runs a kind of system

A *cage* is a directory that knows how to build, install, start, stop and
judge one family of systems.  `arpa` knows nothing about TENEX, TOPS-20 or
ELF itself: every system-specific step is in a cage.  The repository has
ten (`cages/imp`, `tenex`, `tops-20`, `elf`, `linux`, `its`,
`waits`, `multics`, `ncc`, `v6`); a cage can also live
anywhere on disk, which is how machines that cannot be published (BBN's 1972
systems A and B) join a local network (README, "Local machines").  The ITS
cage (`cages/its`) is the example of a cage around somebody else's systems:
it runs Oscar Vermeulen's ITS directories from where they are (copies of
their packs, a do-file derived from their own simh script) without changing
anything there.  The WAITS cage (`cages/waits`, SU-AI) goes one step
further: its system image is Oscar's too, but the network servers it lacks
come from SAILDART, so `install` writes them on a DART tape and restores
them with WAITS's own DART on a private boot of the fresh packs (a
`PtyConsole` dialogue, like the ITS cage's TELNET patch); its `status`
types one SYSTAT on an untouched CTY to see the LOGGER phantom, and its
`stop` has no shutdown command to give, so it logs out the CTY's job and
waits until the packs have not been written for 10 seconds.  The Multics
cage (`cages/multics`, MIT-MULTICS) runs a system that speaks no NCP: its
window runs DPS8M in the foreground (the window is Multics's operator
console) with two helpers in the background, linux-ncp's ncpd as the
ARPANET host and a TELNET front end (`fep.py`, on ncpd's application
protocol) that carries each visitor to a terminal line; `run.sh` records
the helpers as pid and start time and stops exactly those.  Its `install`
runs the kit's own set-up, then a dialogue on a terminal line of a private
boot (`PtyConsole` for the console), and checks the result from terminal
lines; its `build_needs` tells `arpa build` what the machine lacks before
anything is fetched, and its `image_pack`/`image_install` change the
passwords on a private boot, so that a published image carries only
throw-away ones and each fetched copy gets its own.  The NCC cage
(`cages/ncc`, BBN-NCC, Oscar Vermeulen's reconstruction of NCC 52, on by
default) has
nothing to install: its `command` writes the simulator's configuration
from the network (the lines NCC 52 should know, the IMPs it should not
miss) and its window runs `run.sh`, a converter between IMP 5 and the
simulator in the background (recorded in `procs` like Multics's helpers)
and the H316 in the foreground; its operator's log (`oplogs`) is the log
Teletype, its `status` is NCC 52's own belief (its log, its lamps), with
an `ncc` field the web page draws, and it uses two UDP ports of its own
(port class `aux`).

The v6 cage (`cages/v6`, ILLINOIS, on by default) runs Unix V6 with the
Illinois/NOSC NCP, Oscar Vermeulen's port (github.com/obsolescence/ncp-unix-v6),
on the PDP-11 that ELF uses (with the ACC LH-DH/11 of `patches/pdp11-imp.patch`).
It has no install from scratch: its one disk image is Oscar's, which
`images.json` takes from his repository at a pinned commit (an entry with
its own `"url"`, a `"zip_member"` and `"any_of_cage"`: one image for every
node of the cage), and what makes the disk a node's (the host table as
`/usr/net/hnames` and `/dev/net/NAME` nodes, the host's name in the mail
programs) the cage writes onto it from the host before each boot that
needs it, with a V6 file system writer of its own (`cages/v6/v6fs.py`);
so its `update_hosts` only lets `arpa hosts` restart it.  Its boot is typed
by simh itself (EXPECT/SEND in the generated do-file), and its `stop`, as
V6 has no shutdown, types `sync` three times at root's shell and leaves the
simulator.  A node of the cage with `"system": "v65"` (UCB) runs its other
system, Unix V6.5 (Ken Thompson's updated V6 kernel with the same NCP and
2BSD, on an RP03): there the image is a packed release file like the
others' (`image_pack` packs `media/rp03.dsk`), the daemons start from the
system's own `/etc/rc`, its console has a getty (the `stop` logs in as
root first), and its eight DC11 lines are on the node's `tty` port (`arpa
tty ucb`); the host table goes onto its pack the same way, with every
nickname (its programs read all of `/usr/net/hnames`) and the `/dev/net`
names in lower case too.

One more cage runs nothing at all: `cages/external` is the cage of an
*external host*, a real machine elsewhere (a PiDP-10 with its own
simulator) that is a host of one of our IMPs (doc/design.md, "External
hosts"; README, "A real machine as a host").  arpa never starts, halts or
opens it (`start_node`, `stop_node` and the CLI refuse; `up all` and `down
all` pass over it), and `arpa status` judges it by its IMP's ready line
(`arpazoo.external_status`), not by its cage.  The cage only passes on what
the host's own system's cage says, its *native cage* (`"native_cage"` of
the entry, else the cage the description itself gives the host):
`telnet_return`, `imp_options`, and the `image_*` methods, so that the
zoo's copy of the disks (`arpa images fetch HOST`, `arpa list --json`
`media`, `installed_image`) is where that cage keeps them.  Its marker for
the rest of arpa is the class attribute `external = True`.

## Where a host's cage is found

The host entry's `"cage"`:

* a bare name (`"tenex"`): `cages/tenex` of the repository, unless the
  network's `"cages"` section maps the name to a path
  (`"cages": {"tenex129": {"path": "../fable-run/cage"}}`, relative to the
  file that says it);
* a path (anything with a `/`: `"./my-cage"`, `"/home/me/cages/bbn129"`):
  relative to the network file that defines the host.

The directory holds `cage.py` (a Python class, the full interface) or
`cage.sh` (a shell script, the small interface).  Both are only *called* by
arpa; they run with the node's environment (below) and must not write
anything into the repository: their working files go to the node's
directory `run/nodes/ID/` or to their own trees under `run/ext/`.

## The node's environment

Every command a cage runs gets these (also written to `run/nodes/ID/env.sh`
by `arpa gen`):

| Variable | Meaning |
|---|---|
| `ARPA_NODE`, `ARPA_NAME` | the node's id (window name, lower case) and name (`BBN-TENEXA`) |
| `ARPA_NODEDIR` | `run/nodes/ID`: the node's own directory (console log, pid, its files) |
| `ARPA_RUN`, `ARPA_EXT`, `ARPA_GEN`, `ARPA_REPO` | runtime directory, built sources, generated files, the repository |
| `ARPA_NETWORK` | the network files in use (for calling `$ARPA` back) |
| `ARPA_IMP`, `ARPA_HOSTINDEX` | the address: IMP number and host interface (0-3) |
| `ARPA_HOST`, `ARPA_HOSTOCT` | the host number, decimal and octal (`ARPA_HOST = 64*index + IMP`) |
| `ARPA_IMPPORT`, `ARPA_HOSTPORT` | UDP ports of the link to the IMP: the IMP's end and the host's |
| `ARPA_IMPHOST` | the IPv4 address of the IMP's machine as seen from the host's (`127.0.0.1` on one machine) |
| `ARPA_IMPLINK` | the same as simh wants it: `HOSTPORT:IMPHOST:IMPPORT` (`attach -u imp $ARPA_IMPLINK` on the KA10) |
| `ARPA_SYSTEM` | the host entry's `"system"` (which system of the cage), or empty |
| `ARPA_TTYPORT` | a TCP port for the host's terminal lines (DC10 etc.), if it has any |
| `ARPA_CONSOLEPORT` | a TCP port reserved for the simulator's console, if wanted |
| `ARPA_HOSTS_TENEX` | the host table in TENEX's format (`HOST-NAME/DESCRIPTOR-FILE.TXT`, CRLF) |
| `ARPA_HOSTS_TOPS20` | the same for TOPS-20 (`HSTNAM.TXT`, LF, type `TOPS20`) |
| `ARPA_HOSTS_ELF` | ELF-I's tables as MACRO-11 source (`elftbl.m11`'s `$DFH`/`$DFDIR` lists) |
| `ARPA_HOSTS_V6` | Unix V6's `/usr/net/hnames` (`NAME decimal-number`, names first, then nicknames while it stays within the 500 bytes the stock V6's programs read; the v6 cage adds the other nicknames for V6.5) |
| `ARPA_PORTOFFSET` | the port offset of the node's machine |
| `ARPA_MACHINE` | the machine the node runs on (`"machines"`; `local` without a table) |
| `ARPA` | (shell cages) the arpa program, for `$ARPA _send` / `$ARPA _expect` |

The host tables list every active and planned host of the network (not the
`offline` ones, nor those with `"table": false`), with each nickname on a
line of its own; a cage that keeps its table on the system's disk has to put
it there at `install` and should say in its status when the table changed
since (the TENEX and TOPS-20 cages do).

## The shell interface: cage.sh

`cage.sh COMMAND`, run in `$ARPA_NODEDIR` with the environment above.
Exit status 3 means "not supported: do the default".

| Command | Called by | Must |
|---|---|---|
| `start` | `arpa up` | run the system **in the foreground** (it becomes the process of the node's tmux window; use `exec`).  Its terminal is the node's console: `arpa console`, and what it prints goes to `console.raw` / `console.log`. |
| `stop` | `arpa down` | halt the system properly, typing into the console with `"$ARPA" _send "$ARPA_NODE" 'TEXT\r' [DELAY]` and waiting with `"$ARPA" _expect "$ARPA_NODE" REGEX [SECONDS]` (both on `console.raw`; `_expect` looks at everything since the start).  Exit 0 when the system is down and its process is ending; non-zero (and a message) when not.  Default: simh's control-\ then `q`. |
| `status` | `arpa status` (only while the process lives) | print one line `STATE [on\|off\|-] [evidence...]`: STATE one of `starting up halted unknown`, then the network state as the system sees it.  Default: `up`. |
| `installed` | `arpa up` | exit 0 when the system can boot (its disks exist). |
| `install` | `arpa install` | make the system's disks afresh (it may start the system itself). |
| `build` | `arpa build` | fetch and build what the cage needs (no node environment). |
| `tty` | `arpa tty` | print the TCP port of a terminal line, if any. |

`tests/dummy-cage/cage.sh` is a complete (trivial) example, used by
`arpa test dummy-cage` through `tests/dummy-overlay.json`.

## The Python interface: cage.py

`cage.py` defines `class Cage(arpazoo.CageBase)`; arpa makes one per cage
with `Cage(net, path)`.  Everything is optional except `command`; the
defaults are in `lib/arpazoo.py` (`CageBase`).

| Member | |
|---|---|
| `sources` | names of `network.json` `"sources"` that `arpa build` must fetch for it |
| `tables` | host-table formats it uses (documentation; all are always generated) |
| `wru` | the simulator's WRU character (b'\034' = control-\; the H316 and PDP-11 use control-E) |
| `simulator` | True (default): the node's window runs a simulator; `arpa web` offers its sim> prompt (through `wru`).  The Linux cage sets False |
| `workdir(node)` | where its process runs (the pid's cwd is checked against it); default the node's directory |
| `command(node)` | the shell command for the node's window (`exec ./run.sh net`) |
| `install_command(node)` | the same for an install that runs in the window |
| `env(node)` | the environment (start from `super().env(node)` = the table above) |
| `build()` | after the sources are fetched: build tools, prepare trees |
| `build_needs()` | what `build()` needs and this machine lacks (messages naming the packages), asked before the cage's sources are fetched; `[]` by default |
| `installed(node)` / `install(node)` | whether it can boot; make its disks.  `arpazoo.start_node(net, node, mode='install')` runs `install_command` in the window, `Console` waits on it, `stop_node` halts it. |  `arpazoo.PtyConsole(argv, cwd, log)` runs a simulator on a pseudo-terminal with `Console`'s methods, for a private boot during `install` (cages/its, cages/waits). |
| `after_start(node, con)` | something to type once the system runs (ELF: a RETURN to get its herald) |
| `stop(node, con)` | halt properly; return `(ok, message)`.  `con` is a `Console`: `mark()`, `wait(regex, timeout, since=None)`, `quiet(secs)`, `tail(n)`, `text(since)`, `send(text, delay)`, `simh_prompt(wru)` |
| `status(node, con)` | `{'state': ..., 'net': 'on'\|'off'\|None, 'evidence': [strings]}` (and, for IMPs, `lines`/`interfaces`) |
| `oplogs(node)` | `[(label, path)]`: files the system writes its operator's log to; arpa follows them into `run/nodes/ID/LABEL.log` with times (`arpa log`) |
| `tty(node)` | the TCP port of a terminal line, or None |
| `image_kind`, `image_publish`, `image_why`, `image_instead`, `image_requires` | ready-to-run images (`arpa images`, lib/arpaimages.py): `'disk'` (installed disks to pack), `'seed'` (a prebuilt image in the repository: ELF) or `'none'` (the default; the Linux host); whether a public release may carry them (all disk cages of this repository do; `settings.CAGE.publish_images` overrides, e.g. false for disks of your own that must stay private), why, how to install from scratch instead of a fetch (`{id}` is the node; `not_installed` names it after the fetch), what the image needs |
| `image_media(node)`, `image_node_files` | where the disks are (default `node.home/media`) and which files of the node's directory go along (default `installed-hosts`, `installed-hosts.txt`) |
| `image_pack(node, work)` | `([(member, path)], {manifest fields})`: members `media/...` and `node/...`; `work` for copies that must be changed first (Multics: a boot that sets the image's throw-away passwords).  Default: every file of `image_media` and `image_node_files` |
| `run_tools` | `((program, what for), ...)`: programs only some commands of the cage call (Multics: curl, unzip for `arpa install`); `arpa build` names the missing ones in a note |
| `image_needs(node)` | what is missing before an image can be put in place (`arpa build first`), or None: fetch then downloads nothing |
| `image_install(node, stage, entry)` | put `stage/media`, `stage/node` (unpacked and verified) in place and mark the node installed only when all of it worked; `(ok, message)`.  Default: the media directory replaced, `arpazoo.mark_image(node, entry)` |
| `image_seed(node)`, `image_origin(node)` | kind `'seed'`: install from the repository; the words for `arpa images list` (default: from `installed-image`) |
| `not_installed(node)` | why it cannot boot and what to type; `arpa up` and `arpa status` print it (default: `arpa install ID`, with `arpa images fetch ID` when images.json has an image) |
| `install_notes(node)` | of an installed node: what `arpa status` adds to its evidence about the installation, e.g. that the settings now ask for another one and what to type (default: nothing; the tenex cage: BBN-TENEX installed without the stuffed userland that is the default now, or with it while `settings.tenex.stuffed` is false) |
| `deploy_files()`, `deploy_exclude` | for `arpa deploy MACHINE` (binaries): paths under the runtime directory that a node of this cage needs on another machine as built here, and rsync exclude patterns (anchored at the runtime directory) |
| `state_files(node)` | the node's own state (its disks, `installed-hosts` in `node.home`): copied by `arpa deploy` when the machine has none yet; moves with the node |
| `submodule_sources()` | `{name: checkout}` of further git trees the cage's `build()` fetches itself; `arpa deploy --sources` pushes them to the machine and writes `settings.CAGE.submodule-mirrors` there |
| `update_hosts(node, con)` | with the system up: load the generated host table into it without reinstalling; `(ok, message)`; `arpa hosts` then halts and boots it (TENEX: a DUMPER tape, doc/design.md) |
| `tables = ()`, `hosts_note` | a system whose host table is built in (BBN TENEX 1.29: assembled into the monitor) has no table of arpa's; `arpa hosts` prints its `hosts_note` instead of updating anything |
| `imp_options(node)` | simh options for the host's interface on its IMP, e.g. `['convert']` for ITS (96-bit leaders converted to IMP 3050's 32-bit ones); a host entry's `"imp_options"` overrides |
| `external` | True only in `cages/external`: the host is a real machine elsewhere, judged by its IMP; arpa runs nothing for it |
| `telnet_return(node)` | `"crlf"` (default) or `"crnul"`: how `arpa telnet` sends Return to a host of this cage over the new TELNET protocol (`ncp-telnet -z` is CR NUL); a host entry's `"telnet_return"` and `arpa telnet --crlf/--crnul` override.  The tenex cage says `crnul` (README, "old_telnet") |

On another machine (doc/design.md, Machines) a cage runs unchanged: the
agent there is the same arpa with `ARPA_MACHINE` set, so `node.dir`,
`net.run` and the environment are that machine's.  `ARPA_IMPHOST` is the
address the host sends to its IMP from its own machine (`127.0.0.1` when
both are on one machine), and `ARPA_IMPLINK` already has it: a cage that
passes `ARPA_IMPLINK` on (or uses `ARPA_IMPHOST`, never a literal
`127.0.0.1`) works across machines.  `node.home` is the node's directory on
the machine that runs it, `node.dir` the same there, and on the control a
mirror of its logs.

What arpa does around the cage: it writes the node's pid (the window's
process) to `run/nodes/ID/pid` and judges "alive" by `/proc/PID` with the
cwd check; it pipes the window through `arpa _stamp` (raw console and
time-stamped lines); it waits for the process to end after `stop`; it never
kills a simulator itself, except `arpa down --force`, which sends SIGTERM
(never SIGKILL) to the node's own process tree after a failed stop.

## Rules for a cage

* Halt systems the way their operators did; `stop` must cope with a console
  that is logged in, inside a program, or already halted, and say so when
  it cannot.
* Never kill by name; never touch processes outside the node's own tree.
* Runtime state (disks, logs, copies of scripts) under `run/`; nothing
  generated, local or licensed (DEC's tapes) in the repository.
* Report state from evidence (the console, the operator's log, the IMP's
  view) and say in `evidence` what it was.
