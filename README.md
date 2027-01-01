# arpanet-zoo

A small ARPANET of the 1970s under emulation, described in one file and run
with one command.  Eight IMPs (the original IMP program on simulated
Honeywell 316s) on the backbone of 1972-73, from SRI across the country to
MIT and BBN, carry eleven hosts of seven kinds:

| Host | Address | System | Hardware |
|---|---|---|---|
| BBN-TENEX (BBN-SYSTEM-C, BBNC) | IMP 49 host 3 = 241 = 361 octal | BBN TENEX 1.34.0 (1975), "stuffed": 47 more programs built from source on it, EMACS, TENEX BASIC, TECO 1.30, RUNOFF 10 among them ("What is on BBN-TENEX") | KA10 with BBN pager, SA-10 and 3330s |
| SRI-AI | IMP 2 host 1 = 66 = 102 octal | SRI-AIC TENEX 1.33.23 (1975) | KA10, RP10 and RP02s |
| UTAH-20 | IMP 4 host 3 = 196 = 304 octal | TOPS-20AN Release 4 (1980) | KL10 model B, RP06, AN20 |
| ELF | IMP 49 host 1 = 113 = 161 octal | ELF-I, ISI VOICE (1974) | PDP-11/45 with an ISI IMP interface |
| LINUX | IMP 49 host 2 = 177 = 261 octal | this computer: linux-ncp | — |
| MIT-DMS, MIT-AI, MIT-ML | IMP 6 hosts 1-3 = 70, 134, 198 = 106, 206, 306 octal | ITS 1652, from [Oscar Vermeulen's ARPANET reconstruction](https://github.com/obsolescence/arpanet) (his packs, in the release with credit) | KA10, ITS options, MIT IMP interface |
| MIT-MULTICS | IMP 6 host 0 = 6 = 6 octal | Multics MR12.8 (2023), the public QuickStart, standing in for MIT's 1972 Multics; behind a Linux NCP front end (Multics speaks no NCP here) | DPS8M (a Honeywell DPS-8/M), linux-ncp's ncpd |
| SU-AI (SAIL) | IMP 11 host 0 = 11 = 13 octal | WAITS 6.17/K (Stanford, Aug 1974), the image of Oscar's reconstruction plus `[NET,SYS]` from SAILDART (in the release with credit to both) | KA10, WAITS options, 3330 packs, WAITS IMP interface |
| ILLINOIS | IMP 12 host 0 = 12 = 14 octal | Unix V6 with the Illinois/NOSC NCP ("Network Unix", 1975-79), [Oscar Vermeulen's port](https://github.com/obsolescence/ncp-unix-v6) (his disk, fetched from his repository) | PDP-11/45, RL02, ACC LH-DH/11 IMP interface |
| UCB (BERKELEY) | IMP 34 host 1 = 98 = 142 octal | "Unix V6.5": Ken Thompson's updated Sixth Edition kernel with the same NCP merged in, 2BSD (1979: vi, csh, Mail), Lisp-11, B ("Unix V6.5", below) | PDP-11/45, RP03, eight DC11 lines, ACC LH-DH/11 |
| BBN-NCC | IMP 5 host 0 = 5 = 5 octal | NCC 52 (BBN, 5 Nov 1971), the Network Control Center's program, from [Oscar Vermeulen's reconstruction](https://github.com/obsolescence/BBN-NCC): every IMP's reports, its lamp panel and its "ARPA NETWORK LOG" | Honeywell 316, 12K, the NCC's lamp panel and log Teletype; a converter from IMP 3050's reports to 1971's |

The lines follow the map of 1972-73 (`mini/arpanet-topology.conf` of
Oscar's project): SRI (2) - LBL (34) - UTAH (4) - ILLINOIS (12) - MIT (6) -
CCA (31) - BBN (5); IMP 31 has no hosts of ours and only carries
traffic.  UCB, host 1 of LBL's IMP 34, runs Unix V6.5 with 2BSD ("Unix
V6.5", below).  ILLINOIS, host 0 of IMP 12, runs Unix V6 with the NCP that
the University of Illinois wrote ("Unix V6", below).  IMP 49, System C's IMP of 1975 (not on that map), hangs on
BBN's IMP 5.  From the Linux host to UTAH-20 a message crosses 49-5-31-6-12-4.
MIT can also be somebody else's segment (Oscar runs it: doc/for-oscar.md);
then our net is cut in two without it.  SU-AI, Stanford's WAITS, hangs
on IMP 11 (STANFORD), which joins SRI's IMP 2 through IMP 16 (AMES), as on
the 1972-73 map; it is on by default since December 2026 (before, profile
`su-ai` turned it on: that name now means `single`), its disks are in the
release (or `cages/waits/files-README.md` for your own), and
`examples/no-su-ai.json` turns it and its two IMPs off.  WAITS cannot idle
in the simulator: it always runs throttled, about 3% of a core.  From the
Linux host and from TENEX you can TELNET to it and log in as `NET,GUE`;
its own user TELNET towards TENEX does not show the other side yet, and
after a restart of IMP 11 it must be rebooted (`cages/waits/README.md`
says what works).  MIT-MULTICS runs
Multics MR12.8 on DPS8M as host 6, with linux-ncp's ncpd as its NCP and a
front end that takes each TELNET visitor to a Multics terminal line;
visitors type `enter Guest` (`cages/multics/README.md`).  It is on by
default since December 2026; a machine that cannot build DPS8M (it needs
libuv's development package) simply goes without it, and
`examples/no-multics.json` turns it off.  BBN-NCC, the Network Control
Center of 1971, is host 0 of IMP 5, where the IMP program sends every
IMP's reports: NCC 52 on a Honeywell 316 of its own, with its lamps (one
per IMP), its alarm and its log Teletype, which prints the "ARPA NETWORK
LOG" pages (`arpa log bbn-ncc`, and a row of its own lamps in the web
page's Lamps tab beside arpa's view, which can differ).  It costs next to
nothing (0.2% of a core, nothing to install) and is on by default since
December 2026, wherever IMP 5 runs (`cages/ncc/README.md`);
`examples/no-ncc.json` turns it off.
`network.json` is the description: IMPs, the lines between them, hosts with
their addresses and what they are, where their software comes from.  `arpa`
derives everything else from it — ports, IMP configurations, host tables in
each system's format — starts and stops the nodes in a tmux server of its
own, tells their state from evidence, and gets you onto their consoles and
terminals.  Each family of systems is a *cage* that knows how to build,
install, run and halt itself (`cages/`, doc/cages.md); TENEX is the cage
around [tenex-zoo](https://github.com/aap/tenex-zoo).

`arpa graph` (here with everything up, in a test runtime at port offset 600):

    arpanet-zoo   (=== line up, --- line down, ... planned; port offset 600)

    IMP 2   SRI    up
      |  mi1 ======= IMP 34   (up)
      |  mi2 ======= IMP 16   (up)
      `-- h1 SRI-AI        102  up net on  SRI-AIC TENEX 1.33.23 (May 1975)

    IMP 34  LBL    up
      |  mi1 ======= IMP 2   (up)
      |  mi2 ======= IMP 4   (up)

    IMP 4   UTAH   up
      |  mi1 ======= IMP 34   (up)
      |  mi2 ======= IMP 12   (up)
      +-- h0 UTAH-10         4  planned    UTAH TENEX 1.28.03 (1972), from the 1.28
      `-- h3 UTAH-20       304  up net on  TOPS-20AN Release 4, Monitor 4(3247) (19

    IMP 12  ILLINOIS up
      |  mi1 ======= IMP 4   (up)
      |  mi2 ======= IMP 6   (up)
      `-- h0 ILLINOIS       14  up net on  Unix V6 with the Illinois/NOSC NCP (Netw

    IMP 6   MIT    up
      |  mi1 ======= IMP 12   (up)
      |  mi2 ======= IMP 31   (up)
      +-- h0 MIT-MULTICS     6  up net on  Multics MR12.8 (2023) standing in for MI
      +-- h1 MIT-DMS       106  up net on  ITS (Dynamic Modeling, from Oscar Vermeu
      +-- h2 MIT-AI        206  up net on  ITS (AI Lab, from Oscar Vermeulen's ARPA
      `-- h3 MIT-ML        306  up net on  ITS (Mathlab, from Oscar Vermeulen's ARP

    IMP 31  CCA    up
      |  mi1 ======= IMP 6   (up)
      |  mi2 ======= IMP 5   (up)

    IMP 5   BBN    up
      |  mi1 ======= IMP 31   (up)
      |  mi2 ======= IMP 49   (up)
      +-- h1 BBN-TENEXA    105  planned    BBN TENEX 1.29 (1972), System A
      `-- h2 BBN-TENEXB    205  planned    BBN TENEX 1.29 (1972), System B

    IMP 49  BBN    up
      |  mi1 ======= IMP 5   (up)
      +-- h1 ELF           161  up net on  ELF-I, ISI VOICE configuration (1974)
      +-- h2 LINUX         261  up net on  this Linux machine: linux-ncp's ncpd, nc
      `-- h3 BBN-TENEX     361  up net on  BBN TENEX 1.34.0, BBN-SYSTEM-C (Dec 1975

    IMP 50  BBN    planned
      `-- h1 BBN-TENEXD    162  planned    BBN TENEX (1975)

    IMP 16  AMES   up
      |  mi1 ======= IMP 2   (up)
      |  mi2 ======= IMP 11   (up)

    IMP 11  STANFORD up
      |  mi1 ======= IMP 16   (up)
      `-- h0 SU-AI          13  up net on  WAITS 6.17/K (Stanford, 16 Aug 1974), it

    (SUMEX-AIM, 56 = 70 octal, offline: runs in tenex-zoo (sumex/run.sh), not networked)

`arpa graph --dot | dot -Tsvg > net.svg` draws it with Graphviz.

## Quick start

Needs Linux, Python 3.6 or newer (3.6 with `lib/compat.py`: Ubuntu 18.04;
`arpa test --compat`), git, a C compiler and make, tmux 2.6 or newer (not
screen: arpa runs every node in a window of its own tmux server); telnet
for `arpa tty`; libpcre2, libpng, zlib, SDL2 for the simulators (optional);
for MIT-MULTICS libuv's development package (Debian/Ubuntu `libuv1-dev`,
Fedora and Void `libuv-devel`, Arch `libuv`).  `arpa build` checks these
first and names the packages for Debian/Ubuntu, Fedora and Void.

The short way, with the ready disks of a release: the whole network (times
measured on a laptop, with the sources cloned from local mirrors and the
release served from the same machine; from GitHub add the time of about
1 GB of clones and 300 MB of images):

    git clone https://github.com/aap/arpanet-zoo && cd arpanet-zoo
    ./arpa build                 # simulators and tools from source: 2 minutes (DPS8M only with libuv's headers)
    ./arpa images fetch          # every host's disks, 300 MB: 1.5 minutes (MIT-MULTICS then boots once by itself)
    ./arpa up                    # IMPs first, then the hosts
    ./arpa status                # about half a minute until the hosts say "net on"
    ./arpa log bbn-ncc           # the NCC of 1971: its ARPA NETWORK LOG, every IMP UP
    ./arpa telnet bbn-tenex      # from the Linux host over the ARPANET (^] leaves); LOGIN GUEST SECRET 1
    ./arpa telnet utah-20        # LOGIN GUEST SECRET; LOGOUT
    ./arpa telnet mit-ai         # ITS: :LOGIN name, :USERS, :LOGOUT
    ./arpa telnet mit-multics    # enter Guest; help visitor; logout
    ./arpa telnet su-ai          # WAITS: LOGIN NET,GUE, a name; KJOB
    ./arpa telnet illinois       # Unix V6: login guest, password guest; ^D

**After every `git pull`: `./arpa build`.**  A pull can bring new simulator
patches; the programs in the runtime stay as they were built until `arpa
build` builds them again (only what changed), and a running node keeps its
old program until it is restarted.  `arpa status` says both: a line "BUILD:
..." names what was built before the last change (`arpa build --check` does
the same for scripts, exit 1), and a node shows "OLD BUILD: ..." while it
still runs a program that has been built again since it started.

After a `git pull` with a network running, `arpa status` marks an IMP whose
configuration the description now gives differently from the one it was
started with ("RESTART: ..."; the page's alarm line says it too): `arpa
down impN; arpa up impN` picks it up.  (An IMP started before December
2026's change of this kind cannot tell; restart IMP 5 once when BBN-NCC
is new to you.)

`arpa images fetch` puts every disk image of the release that this
configuration can use in place, checked by size and SHA-256 (section
"Prebuilt images"); the systems are then exactly as `arpa install` would
leave them.  The images are of public systems: TENEX from tenex-zoo's
seeds, DEC's TOPS-20AN V4, the ITS and WAITS systems of Oscar Vermeulen's
ARPANET reconstruction (github.com/obsolescence/arpanet; WAITS with
`[NET,SYS]` from SAILDART), the public Multics QuickStart.  The long way
installs each from scratch, from files you supply where the repository
cannot carry them:

    ./arpa build                 # clone and build: simulators, tenex-zoo, linux-ncp, macro11, ELF sources, DPS8M (run/ext)
    ./arpa install bbn-tenex     # about a minute each: fresh disks with this network's host table
    ./arpa install sri-ai
    ./arpa install elf           # assembles ELF with the host table (seconds)
    ./arpa install mit-multics   # fetches the Multics QuickStart and sets it up (about 7 minutes)
    ./arpa install utah-20       # DEC's tapes (yours): see "What each cage needs"; 80 s
    ./arpa install mit-dms mit-ai mit-ml   # Oscar's ITS packs (yours): see "What each cage needs"; 2 minutes each
    ./arpa install illinois      # Unix V6: there is only Oscar's disk, so this is arpa images fetch illinois

and then, either way:

    ./arpa up all                # IMPs first, then the hosts, each in a window
    ./arpa status                # what runs, and why arpa thinks so
    ./arpa telnet sri-ai         # TELNET over the ARPANET from the Linux host (^] leaves)
    ./arpa test                  # the network test, PASS/FAIL, about 4 minutes
    ./arpa down all              # halts every system properly, then the IMPs
    ./arpa web                   # all of it in a browser: http://127.0.0.1:PORT/, PORT = 18000 + port offset

`arpa install` with no node says which nodes are not installed and how each
gets its disks; `arpa up` passes over those (and says why), so a host whose
files you do not have, or a MIT-MULTICS whose simulator could not be built
here, does not hold up the rest.  `arpa build` without libuv's headers
builds everything else and says at the end which package DPS8M needs.

Systems that boot need a minute or two before they are on the net (`arpa
status`: `net on`).  The first TELNET or FTP after a start may fail with
`host is disconnected` or time out; try again.

### From an ITS

ITS's host table knows none of our names (it is on the packs, SYSBIN;), so
on an ITS give the foreign host by its number, in octal (`arpa list`: 361 =
BBN-TENEX, 304 = UTAH-20, 102 = SRI-AI, 261 = LINUX, 106/206/306 = MIT-DMS,
-AI, -ML).  Log in first (`^Z`, `:LOGIN name`), on the console or a
terminal line (`arpa tty mit-ai`).

    :NCPTN 361          TELNET over NCP, new Telnet (socket 27 octal = 23)
    :NCPTN 1,361        the same with old Telnet (socket 1): SOCKET,HOST
    ^^ Q Y              (control-^, the TELNET command character) quit;
                        ^^ C closes, ^^ O opens another, ^^ H is the help
    :UT                 the old user TELNET (old protocol, socket 1): at its
                        "^^C" prompt give the host (ML, AI, DMS or a number
                        such as 361); ^^ QUIT leaves
    :FTP                FTP: type NCP first (it starts in TCP mode), then
                        CONNECT 361, LOGIN GUEST (password, account), LISTF,
                        GET file (ITS file name: .TEMP.;MESSAG TXT), BYE, QUIT

Plain `:TELNET` uses TCP ("waiting for response to SYN") until its `N`
command switches it to NCP; `:NCPTN` is TELNET started in NCP mode.  The
user TELNET (TELNET 753) as built for these packs shows nothing over NCP
(it waits for 800 bytes before it prints any: `patches/its-telnet-ncp.patch`);
`arpa install` patches SYS;TS TELNET on our copy of the packs (cages/its),
so install the ITS hosts again if yours were installed before that.  `:UT`
works unpatched.  Names would need our hosts in ITS's host table
(SYSBIN;HOSTS3 >, built by H3MAKE from SYSHST;HOSTS >), which this cage
does not write yet.

### Building PDP-6/PDP-10 programs on an ITS

`tools/its-build` sends MIDAS sources from Linux to an ITS by FTP,
assembles and links them there in a TELNET session (the lines one would
type to DDT, MIDAS and STINK: a "recipe") and fetches the binaries back,
all over the net; files on Linux in the ITS evacuate format of the nts
tools.  `examples/its-build/` has the recipes of the MIT PDP-6 system
(github.com/PDP-6/nts): MIDAS, TECO, DDT, LISP.  doc/its-build.md.

    tools/its-build -s ~/src/nts/syseng examples/its-build/midas-d256   # MIDAS D256: 2 minutes
    tools/its-build -m --with ':MIDAS;73' hello.1                        # one file: hello.bin

By hand: `arpa ftp mit-ai`, `user NTS`, `type i`, `byte 36`, `put f "NTS;FOO
BAR"` (names with blanks in double quotes), `get ...`.  ITS's FTP server
works over NCP with the patch `arpa install` and `arpa images fetch`
apply (cages/its).

### Building PDP-10 programs on a TENEX

`tools/tenex-build` does the same with a TENEX: the sources go to
BBN-TENEX (or SRI-AI) by FTP as 36-bit words, the recipe -- the lines one
types at the EXEC's `@` and at the `*` of MACRO, LINK10, LOADER or TECO --
runs in a TELNET session as GUEST, and the `.REL` and `.SAV` files come
back.  `examples/tenex-build/macro` builds MACRO-10, 50(334)-1 as IMSSS ran
it on TENEX, from the tenex repository's sources, and has it assemble
itself; the result is IMSSS's MACRO.SAV word for word but for the symbol
table.  doc/tenex-build.md.

    tools/tenex-build -s run/ext/tenex-zoo/ext/tenex/cusps \
        -s run/ext/tenex-zoo/ext/tenex/deccusps examples/tenex-build/macro   # 2 minutes
    tools/tenex-build -m hello.mac                                           # one file: hello.rel

By hand: `arpa ftp bbn-tenex`, `login GUEST SECRET 1`, `type i`, `byte 36`,
`put f FOO.BAR`, `get ...`.

### What is on BBN-TENEX

BBN-TENEX is tenex-zoo's System C with its **stuffed userland**
(`STUFFED=1 system-c/run.sh install` there): besides the EXEC, MACRO,
LOADER, TECO, SNDMSG, TELNET and FTP of the plain install, 47
programs of 1970-77, each built from source on this TENEX and checked on
it.  `TYPE <DOC>STUFFED.INDEX` lists them; `TYPE <DOC>NAME.TXT` tells what
one is and how to use it.  Some of them:

* **EMACS** (EMACS 133 on ITS TECO 886): `EMACS` at the EXEC.  `^X ^V`
  visits a file, `^X ^S` saves, `^X ^Z` goes back to the EXEC (`CONTINUE`
  returns), Meta is Altmode.  It draws a VT52 screen: **xterm** has a VT52
  mode, which EMACS switches on and off itself, so `arpa telnet bbn-tenex`
  in an xterm is all; on other terminals (tmux, GNOME Terminal, most
  others) `arpa telnet --vt52 bbn-tenex` runs the TELNET through
  `tools/vt52ansi.py`, which turns the VT52 sequences into ANSI ones.
  `arpa telnet` sends Return as CR NUL to a TENEX and answers its `DONT
  BINARY` ("How `arpa telnet` sends Return", below): EMACS needs both.
* **TENEX BASIC**: `TBASIC`, then `FILE/G` compiles and runs `FILE.BAS`,
  `/SAV/BIN=FILE` saves it as a program, `FILE/D` runs it under its
  debugger; `TYPE <DOC>TBASIC.HELP`.
* **Two TECOs** besides EMACS's: `TECO` is now TECO 1.30 (26 Jan 1976,
  version 2 over the plain install's 1.29; `TECO129` is that 1.29 rebuilt
  from source), `STECO` SUMEX-AIM's TECO 10.30 of 1977; `ITECO` is ITS
  TECO 886, EMACS's engine, by itself.
* `RUNOFF10` (RUNOFF 10, `OUT.MEM=IN.RNO`), `TELN76` (SUMEX TELNET 3.6),
  `DO` (to-do lists), `SIGN` (banners), `SJ` (the SYSJOB communicator),
  SOS from source, the SUMEX operator's tools.

`arpa test tenex-stuffed` logs in over TELNET and runs TENEX BASIC,
RUNOFF10, DO and EMACS (through `arpa telnet` itself).  To install the
plain System C instead, give `"settings": {"tenex": {"stuffed": false}}`
in `network.local.json` and `arpa install bbn-tenex` (the release's image
is the stuffed one).  A BBN-TENEX installed before the stuffed one became
the default keeps working as it is; `arpa status bbn-tenex` says that it
has the plain userland and how to get the other: `arpa images fetch
--force bbn-tenex` (the ready disks, seconds) or `arpa install bbn-tenex`
(about 80 seconds); both replace the packs, so whatever you have put on
them is lost.  SRI-AI (TENEX 1.33) stays plain: tenex-zoo installs the
stuffed userland on System C only (its programs were built and checked on
1.34).

| Command | |
|---|---|
| `arpa list [--json]` | the nodes, addresses, ports (static) |
| `arpa status [--json] [NODE...]` | state of each node and line, with the evidence |
| `arpa graph [--dot]` | the picture above |
| `arpa gen` | writes run/gen: IMP configs, host tables, node environments (`up` and `install` do it too) |
| `arpa build [SOURCE\|NODE...]` | fetch, patch and build (again only when a recipe changed) |
| `arpa install NODE` | fresh disks (the host table goes onto them here) |
| `arpa up [NODE...\|all]`, `arpa down [--force] [NODE...\|all]` | start, halt properly |
| `arpa console NODE` | the simulator console (tmux; control-B d detaches) |
| `arpa tty NODE` | a terminal line of the host (telnet to its port) |
| `arpa telnet [--crlf\|--crnul] [--vt52] HOST`, `arpa ftp HOST` | from the Linux host over the net (FTP commands: `login`, `put`, `get`, `dir`, `bye` ...); how TELNET sends Return: below; `--vt52`: through `tools/vt52ansi.py`, for EMACS on a terminal without VT52 mode |
| `arpa display NODE [FILE.png]` | the picture on a host's display now, as a PNG (UTAH-10 with its E&S LDS-1, profile `utah-10-lds1`) |
| `arpa log [-n N] [-f] [NODE...]` | consoles and operator logs, merged, with times |
| `arpa images [list]`, `arpa images fetch [--force] [NODE...]` | the ready disks of a release: what there is, and download, check and install them (below) |
| `arpa images pack [--release TAG] [--manifest] [--private] DIR [NODE...]`, `arpa images unpack DIR` | the installed disks as release files (the owner, "Making a release"); a pack directory of your own installed elsewhere |
| `arpa test [CHECK...]` | `arpa test --list` shows the checks |
| `arpa web [--port N] [--bind ADDR]` | the control room in a browser: graph, consoles, IMP panel, log, buttons (doc/web.md); `arpa test --web` tests it |
| `arpa profiles`, `arpa use NAME [--down]` | the named configurations, and switching between them (below) |
| `arpa peers`, `arpa ping HOST` | the segments joined to ours and what they told us (below: the shared view); an NCP echo |
| `arpa external HOST ADDRESS [--old-telnet] [--imp-address A]`, `arpa external HOST --remove`, `arpa external [--json]` | HOST is a real machine at ADDRESS on its IMP (a PiDP-10), not run by arpa; ours again; the list (below: "A real machine as a host") |

Logins: TENEX `LOGIN GUEST SECRET 1` (OPERATOR/OPERATOR), TOPS-20 `LOGIN
GUEST SECRET`.  Halting by hand: TENEX `ENABLE OPERATOR`, `QUIT`, `H`, `.`;
TOPS-20 as OPERATOR `ENABLE`, `^ECEASE +0:0:1`; then the simulator's
control-\ (IMP, ELF: control-E) and `q`.  `arpa down` does exactly that, from
whatever state the console is in.

## UTAH-10: TENEX 1.28 of 1971 (planned; profile utah-10)

UTAH-10 (host 0 of IMP 4 = 4) is tenex-zoo's `utah-10`: TENEX 1.28, BBN's
monitor of November-December 1971, the earliest TENEX whose sources
survive, built from them and configured as UTAH-10 (the configuration is
chosen: tenex-zoo `utah-10/README.md`, "Why UTAH-10"), with EXEC 1.54,
BBN's FTP server of 1975 and the user FTP made to run on it.  It is off by default (`"state": "planned"`); profile
`utah-10` (`examples/utah-10.json`) turns it on, beside UTAH-20 on host 3
of the same IMP: both run, for one more KA10 simulator.

    ./arpa use utah-10
    ./arpa build                    # the tenex-zoo checkout has utah-10
    ./arpa images fetch utah-10     # the release's disks, or: ./arpa install utah-10 (90 s, from the seed)
    ./arpa up imp4 utah-10
    ./arpa telnet utah-10           # old Telnet (ncp-telnet -o): LOGIN GUEST SECRET 1
    ./arpa ftp utah-10              # FTP: login GUEST SECRET 1 (an account is wanted)

Its NCP is the old one (no NEW flag, old Telnet on socket 1 only) and its
host names are assembled into its monitor (tenex-zoo
`utah-10/src/hosts.txt`): `arpa hosts` does nothing for it, other hosts
are reached by their octal number.  From UTAH-10, TELNET (User Telnet of
1972-74) connects to BBN-TENEX as `BBNC`, and so does its user FTP (FTP
1.22: `FTP`, `CONNECT BBNC`, `LOGIN GUEST SECRET 1`; a local file name
wants a second RETURN).  It comes up on the net by itself: job 1 runs
NETSER at boot, and NETSER starts the FTP server, FTPSRV 1.43 as on
BBN-TENEX (tenex-zoo README, "The network" and "FTP").  Text, 36-bit words
(TYPE I, BYTE 36) and pages (TYPE X) go both ways between UTAH-10 and
BBN-TENEX, and mail from BBN-TENEX's SNDMSG arrives in
`<GUEST>MESSAGE.TXT` (tests `linux-ftp-utah-10`, `ftp-utah-10-bbn-tenex`,
`ftp-bbn-tenex-utah-10`, `mail-bbn-tenex-utah-10`).  `arpa down` logs the
operator's job out before the halt (1.28's halt does not write pages
still in a working set; the FTP server's files are written when each
transfer ends).  After `arpa down` and `arpa up` UTAH-10 sometimes stays
off the net (IMP 4: host not ready) until IMP 4 is restarted (`arpa down
imp4`, `arpa up imp4`).  The cage is `cages/tenex128`, a variant of
`cages/tenex`.

### UTAH-10's display: the E&S LDS-1 (profile utah-10-lds1)

1.28 has a driver for the Evans & Sutherland LDS-1 display processor
(DISPLA, Tomlinson, 1971) and BBN's System B had one; tenex-zoo builds
UTAH-10 with it as a variant (`LDS1=1`, `seed/utah-10-lds1`: tenex-zoo
`utah-10/README.md`, "The display").  Profile `utah-10-lds1`
(`examples/utah-10.json` + `examples/utah-10-lds1.json`, whose host entry
says `"display": "lds1"`) runs that variant: the monitor with the display's
JSYSes, the simulator's LDS-1 (device 130) and BBN's 1 ms clock (device 20,
which 1.28 also keeps its time with), and `<SUBSYS>DPTEST.SAV`, a program
that draws a square and its diagonal.

    ./arpa use utah-10-lds1
    ./arpa build
    ./arpa images fetch utah-10     # utah-10-lds1.tar.xz, or: ./arpa install utah-10 (90 s)
    ./arpa up imp4 utah-10
    ./arpa telnet utah-10           # LOGIN GUEST SECRET 1, RUN <SUBSYS>DPTEST.SAV, then A C G (P stops, Q quits)
    ./arpa display utah-10          # the picture now, as a PNG: prints its path (run/nodes/utah-10/display.png)

It runs headless: the scope's picture goes to the node's
`media/lds1.scope` as text (every line and point; about 5 KB a second
while a program draws, nothing otherwise; emptied at each boot, and by the
cage above 16 MB), which `arpa display` renders with tenex-zoo's
`utah-10/demo/scope2png.py`; the web page shows it on UTAH-10's card
(Selected host, "display"), fetched again every 3 s from `GET
/api/display/utah-10.png`.  On a desktop, `"display_window": true` in the
host entry (a local overlay) or `LDS1WINDOW=1` in the environment of `arpa
up` (and of arpa's tmux, with `DISPLAY`) opens the simulator's own window
instead.  The packs are the variant's: packs of the plain UTAH-10 are not
booted in this profile (`arpa status` says so; `arpa images fetch --force
utah-10` or `arpa install utah-10`), nor the variant's in profile `utah-10`.
Test `utah-10-display`: from the Linux host over the net, GUEST runs DPTEST
and the scope file shows the square and the diagonal.  Costs: the 1 ms
clock and the display make an idle UTAH-10 cost about 8 % of a core
instead of 3 %, and a program drawing about 45 frames a second 29 %.

## Unix V6 (ILLINOIS)

ILLINOIS (host 0 of IMP 12, on by default) runs Unix V6 with the ARPANET
NCP of the University of Illinois's Center for Advanced Computation
("Network Unix", RFC 681, 1975), as the Naval Ocean Systems Center and
others carried it on until 1979: the NCP daemon, TELNET servers for the
new protocol (socket 23) and the old (socket 1), an FTP server, and the
user programs `telnet`, `tn`, `ftp`, `sndmsg`, `msg` and the mailer.  It is
**Oscar Vermeulen's** port (github.com/obsolescence/ncp-unix-v6, December
2026), built from the Illinois/NOSC sources that **Lars Brinkhoff** put on
GitHub (github.com/pdp11/network-unix-v6), on a PDP-11/45 with **John D.
Bruner's** ACC LH-DH/11 IMP interface for simh (`patches/pdp11-imp.patch`,
with Oscar's fixes).  Its disk is Oscar's: `arpa images fetch illinois`
takes it from his repository (5 MB, checked by SHA-256), and the cage
writes the network's host table and the node's name onto it.  It idles at
about 0.4% of a core.

    ./arpa telnet illinois       # login: guest, Password: guest (root: no password); ^D logs out
    ./arpa console illinois      # the console, logged in as root; the daemons log there
    ./arpa ftp illinois          # user ftp, pass foo; put and dir work, get hangs at its end (cages/v6/README.md)

On the V6, `/usr/bin/telnet BBN-TENEX` (`^bye` returns), `/usr/bin/ftp
BBN-TENEX` (guest, secret, `acct 1`), `/bin/sndmsg` (to `guest@BBN-TENEX`);
from TENEX, `TELNET` `ILLINOIS`, `FTP` `CONNECT ILLINOIS` `LOGIN FTP FOO`,
`SNDMSG` to `root@ILLINOIS` (`cat /.mail` on the V6).  One TELNET session
at a time (one pty pair).  `arpa down illinois` syncs the disk three times
and halts (V6 has no shutdown).  Profile `unix-v6` adds a second V6,
ILL-UNIX on host 1 of IMP 12 (`examples/unix-v6.json`), for V6 to V6.
`cages/v6/README.md` has the rest, with what does not work.

## Unix V6.5 (UCB)

UCB (host 1 of IMP 34, Berkeley's PDP-11 on LBL's IMP in RFC 597; on by
default, `examples/no-ucb.json` turns it off) runs a richer Unix of about
1977-79, built by aap from the tapes: **Ken Thompson's updated Sixth
Edition kernel** (the "50 changes" of the Bell kernel, the 1977 "V6.5" C
compiler of the Users Group tape) with the **same Illinois/NOSC NCP**
merged in, **2BSD** of May 1979 on top (ex/vi, csh, Mail, Pascal,
termcap), Lisp-11, B and two more shells, on an RP03 with eight DC11
terminal lines.  Its NCP programs (daemon, TELNET servers and clients,
FTP, the mail programs) are built from the NOSC sources for its kernel,
and its own /etc/rc starts them.  Its pack is a release image: `arpa
images fetch ucb` (9 MB); there is no install from scratch.

    ./arpa telnet ucb            # login: guest, Password: guest (csh; root: no password); logout
    ./arpa telnet --vt52 ucb     # then vi FILE: 2BSD's vi over the ARPANET, as a VT52
    ./arpa tty ucb               # one of its DC11 lines; arpa console ucb: the console (a getty)

From it `telnet bbn-tenex`, `ftp illinois`, `sndmsg` to `guest@BBN-TENEX`,
`msg` reads what arrives (~/.mail); from TENEX (after `arpa hosts
bbn-tenex`, if its host table is older than UCB) `TELNET UCB`, `FTP`
`CONNECT UCB` `LOGIN FTP FOO`, `SNDMSG` to `root@UCB`.  Eight TELNET
sessions at a time.  It idles at about 2.5% of a core.
`cages/v6/README.md` ("Unix V6.5") has the rest.

## Where things are

    arpa                    the program (standard-library Python)
    lib/arpazoo.py          its library: description, ports, gen, tmux, status, start/stop, build
    lib/arpaweb.py          arpa web: the HTTP server and its JSON API (doc/web.md)
    lib/arpaview.py         the shared view: descriptions over the joining lines (arpa peers)
    lib/arpaimages.py       arpa images: ready-to-run disks of a release (pack, fetch, unpack)
    lib/compat.py           Python 3.6: what arpa uses of 3.7 (subprocess keywords, a UTF-8 locale)
    images.json             the release's images: file, size, SHA-256, what built them (arpa images)
    web/                    the page: index.html, style.css, app.js (no libraries)
    network.json            the network
    network.local.json      your local overlay (gitignored; see below)
    profiles.json           named configurations (arpa profiles, arpa use); profiles.local.json: yours
    examples/               overlays of the profiles, segment descriptions (examples/README.md)
    peers/                  (gitignored) other people's segment exports, imported by "foreign"
    cages/imp               IMP program on the H316 (configs generated)
    cages/tenex             tenex-zoo's System C, SRI-AI (and SUMEX)
    cages/tenex128          tenex-zoo's UTAH-10 (TENEX 1.28 of 1971): a variant of cages/tenex
    cages/tops-20           TOPS-20AN V4 on the KL10 (scripts; the release's RP06, or DEC's tapes from you)
    cages/elf               ELF-I: build from the SAIL sources, run on the PDP-11
    cages/linux             linux-ncp's ncpd and mail server
    cages/its               ITS from Oscar Vermeulen's ARPANET reconstruction (the release's packs, or his from you)
    cages/waits             WAITS (SU-AI): Oscar's image + SAILDART's [NET,SYS] (the release's packs, or the files from you)
    cages/multics           Multics MR12.8 (MIT-MULTICS) on DPS8M behind ncpd and a TELNET front end
    cages/ncc               NCC 52 (BBN-NCC, 1971) on the H316, with Oscar Vermeulen's converter, image and panel
    cages/external          a host that is a real machine elsewhere (a PiDP-10): nothing runs here
    lib/arpaexternal.py     arpa external: network.local.json's entry for an external host
    patches/                to the simulators, tenex-zoo, linux-ncp (below)
    tests/nettest.py        arpa test; tests/dummy-cage + dummy-overlay.json: the cage interface's test
    tests/web.py            arpa test --web; tests/webshot.py: headless Chromium for screenshots
    tests/link.py           arpa test --link: line bridges and rendezvous server on loopback
    tests/view.py           arpa test --view: the shared view's import rules, offline
    tests/images.py         arpa test --images: manifest, archives, sparse unpacking, downloads, offline
    tests/historical.py     arpa test --historical: the historical networks (limits, ports, islands, segments), offline
    tests/ncc.py            arpa test --ncc: BBN-NCC's converter on captured reports, and NCC 52 taking them, offline
    tests/compat.py         arpa test --compat: what a small, older machine needs (Python 3.6, tmux 2.6, simh without SDL)
    tests/external.py       arpa test --external: external hosts (arpa external, the description, JSON, refusals), offline
    tests/helper.py         arpa test --helper: the web page's helper on another machine (start, questions, restart, no orphans, unreachable), offline
    tests/external-fake.sh  an external host without a second machine: SRI-AI booted by hand on 127.0.0.1 (live)
    networks/               the ARPANET of 1973 and of 1975, complete (doc/historical.md); tools/historical.py made them
    tests/natlink.py        the same through real NAT (netfilter in a user namespace, no root)
    tools/rendezvous.py     the rendezvous server: one file, copied alone to a public machine
    tools/its-build         PDP-6/PDP-10 programs built on ITS over the net (doc/its-build.md)
    tools/tenex-build       PDP-10 programs built on TENEX over the net (doc/tenex-build.md); lib/netbuild.py: what the two share
    links.local.json        (gitignored) the secrets of joining lines through bridges (arpa link)
    doc/design.md           decisions, states, the --json schema for a web view
    doc/cages.md            how to write a cage
    doc/web.md              arpa web: the page, the API, safety; doc/screenshots/
    doc/for-oscar.md        running the MIT segment as somebody else's: the hand-over
    run -> runtime          (gitignored) clones and builds (ext/), generated files (gen/),
                            per node (nodes/ID/: console.raw/.log, pid, env.sh, disks of TOPS-20 and ELF),
                            tmux socket, test transcripts

`run` is a symlink (here to `/var/tmp/arpanet-zoo`) or a directory;
`ARPA_RUN=dir` or `"runtime"` in an overlay puts it elsewhere.

## Profiles: choosing a configuration

A *profile* is a named list of overlay files (`profiles.json`, and your own
in the gitignored `profiles.local.json`, same format).  One of them is
current, for every `arpa` command and for `arpa web` alike; it is recorded
in the runtime directory (`run/profile`).

    arpa profiles             # the list; * marks the current one
    arpa use mit-foreign      # MIT becomes somebody else's segment
    arpa use single           # back: everything here, MIT ours (the default)

| Profile | |
|---|---|
| `single` | everything on this machine, MIT (IMP 6 and the ITS hosts) ours: network.json + network.local.json |
| `mit-foreign` | IMP 6 and its hosts are Oscar's segment, imported from `peers/mit.json` (examples/mit-foreign.json) |
| `utah-10` | the default with UTAH-10 on: TENEX 1.28 of 1971 on host 0 of IMP 4 (examples/utah-10.json) |
| `utah-10-lds1` | the same, UTAH-10 with its E&S LDS-1 display (examples/utah-10-lds1.json after utah-10.json) |
| `two-machines` | IMP 2 and SRI-AI on soma (examples/two-machines.json) |
| `west-on-soma` | the western IMPs 2, 34, 4, 12 and SRI-AI on soma (examples/west-on-soma.json) |
| `segment-mit` | standalone: the MIT segment alone, as Oscar runs it (examples/segment-mit.json) |
| `arpanet-1973`, `arpanet-1975` | standalone: the whole ARPANET of September 1973 (42 IMPs, 77 hosts) or October 1975 (60 IMPs, 85 hosts), our systems on their historical addresses, SRI-UTAH-MIT-BBN live and the rest dark (networks/*.json, doc/historical.md) |
| `arpanet-19xx-all`, `arpanet-19xx-every-imp` | the same with every IMP live that has a system of ours (13 / 15 IMPs), or with all IMPs live (for splitting into segments) |

Old names (an `"alias"` in profiles.json): `multics`, `su-ai` and `ncc`
are `single`, `segment-mit-multics` is `segment-mit`, now that MIT-MULTICS,
SU-AI and BBN-NCC are on by default; `arpa use` takes them and a runtime that has one recorded goes on
working.  `examples/multics.json` is kept, empty, for profiles of yours
that name it; `examples/no-multics.json` turns MIT-MULTICS off.  In
`mit-foreign` MIT-MULTICS is the MIT segment's like the ITS hosts (the
overlay says so; adding `multics.json` after it no longer turns it back
into ours).

`arpa use` refuses while a node runs that the new profile does not have, or
has configured differently (another machine, other ports, an IMP with other
lines); it names them.  `arpa use NAME --down` halts exactly those properly
first; the rest goes on running.  The page has the same switch in its
header.  `ARPA_NETWORK=a.json:b.json` still overrides everything (and
`arpa list` says which files it used).  A profile's files are network.json
(for a `"standalone"` one: its first overlay), then network.local.json if it
exists, then its overlays.

## The historical networks: 1973 and 1975

`network.json` mixes dates.  `arpa use arpanet-1973` or `arpa use
arpanet-1975` is instead the whole network of September 1973 or October
1975 (doc/historical.md): every IMP and line of that date's logical map,
every host of the sources at its address, our systems where history had
them (BBN-TENEX, SRI-AI, MIT's hosts, SU-AI, ELF as ISI-SPEECH11; UTAH-20
and LINUX as extras), each saying whether it is the real system of that
date, a later one or an extra (`authenticity`).  Only the IMPs in `"live"`
run (by default the smallest set that joins SRI, UTAH, MIT and BBN: 9 IMPs
in 1973, 11 in 1975); the others are *dark*: shown with `--all`, their lines
down.  An overlay with `"live"` and `"foreign": {NAME: {"file", "imps"}}`
cuts the network into segments for several people; `arpa graph` says which
live IMPs are islands and which dark IMPs would join them.

## network.json

    {
      "name": "...", "description": "...",
      "portoffset": 0,                      every port + this (ARPA_PORTOFFSET overrides)
      "runtime": "run",                     relative to the repository
      "sources": {NAME: {"git": URL, "ref": COMMIT, "am": [patches], "apply": [patches],
                         "make": [targets], "makeargs": [...], "mirror": LOCAL-REPO}},
      "settings": {CAGE: {...}},           per-cage settings (DEC's tape paths ...), for overlays
      "cages": {NAME: {"path": DIR}},      a cage name for a directory elsewhere
      "imps":  [{"number": 49, "site": "BBN", "state": "active|planned|offline",
                 "machine": "...", "pos": [x, y], "note": "..."}],
      "lines": [{"imps": [49, 2], "state": "...", "note": "..."}],
      "hosts": [{"name": "BBN-TENEX", "nicknames": [...], "aliases": [...],
                 "imp": 49, "host": 3,      the address: IMP and host interface 0-3
                 "cage": "tenex", "system": "system-c",   cage, and what the cage needs
                 "type": "TENEX|TOPS20|ELF|DEC|ITS|...", "server": true, "user": true,
                 "new": true,               the host table's NEW flag (below)
                 "telnet_return": "crlf|crnul",   how `arpa telnet` sends Return to it (below; the cage's default if absent)
                 "table": true,             in the generated host tables
                 "imp_options": ["convert"],   simh options of its IMP interface (default: the cage's)
                 "link_address": "192.0.2.10",  where its IMP sends: a real machine ("address" is taken too)
                 "native_cage": "its", "imp_address": "...",   an external host's ("cage": "external"; below)
                 "state": "active|planned|offline",
                 "os": "...", "machine": "...", "needs": "...", "note": "..."}],
      "view": {"hop_limit": 4, "direct_only": false, "refuse": []}   the shared view (below; links.local.json wins)
    }

`pos` is the IMP's place on the 60x20 map of Oscar's topology file, kept for
a geographic layout later (the page does not use it yet).

Derived, never stored: the host number (`64*host + imp`, decimal and octal),
the modem line numbers (each IMP numbers its lines in the order of
`"lines"`), every port (`class base + 100*k + n + offset`, doc/design.md).
`aliases` are names for arpa only; `nicknames` go into the host tables.
`"machine"` is reserved for hosts on other computers (not implemented).

**The NEW flag**: every entry gets `NEW`, also for hosts that only speak the
old protocols: TENEX takes a host without it for one that does not know the
NCP's resynchronisation commands and, at every interface reset from its
IMP, declares it dead and kills its connections (tenex-zoo
`userland/README.md`).  **Host 0**: the IMPs send their status reports to
host 0 of IMP 5 (the NCC) while IMP 5 runs, and (with the deposit at 3623,
see `cages/imp`, run/gen/impN.simh) to host 0 of the lowest-numbered other
IMP that is up when it does not: keep host 0 free there unless it is an NCC
(`arpa gen` warns).  **Interfaces**: IMP 3050 has seven, split by its
HOST34 word into 5 modem lines + 2 hosts, 4 + 3 or 3 + 4; arpa picks the
split per IMP from the lines and host addresses in use and stops when none
fits.

## Adding a host

1. Add an entry to `hosts` (or to your overlay): a free address on an IMP,
   a cage, the flags.  `arpa list` shows the derived number and ports.
2. `arpa gen`: the IMP's configuration gets the interface, every host table
   gets the entry.
3. Systems that keep their table on disk need `arpa install NODE` (TENEX,
   TOPS-20, ELF's table is in its source); `arpa status` says
   `host table changed since the install` until then.  Then restart the IMP
   (`arpa down imp49; arpa up imp49`) and start the new host.

## Local machines (not in the repository)

Some machines may not be published — BBN's 1972 systems A and B come from a
private tape.  They join a local network through an **overlay** and a
**cage of their own**, outside the repository:

* `network.local.json` next to `network.json` is read after it when it
  exists, and is gitignored; or name the files: `ARPA_NETWORK=a.json:b.json`.
* Merge rule: scalars replace; `sources`, `settings`, `cages` merge per key;
  IMPs merge by number, hosts by name, lines by their two IMPs.  An entry
  that exists already takes the overlay's fields — `"state": "active"`
  turns a planned IMP, line or host on — and new ones are added at the end.
  Paths in an overlay are relative to the overlay file.
* Everything generated from it (host tables, IMP configurations,
  environments) goes to `run/`, never into committed files; `arpa list`
  marks overlay entries with `*`.

For systems A and B (they are listed as planned on IMP 5 here, which runs
as a transit IMP of the backbone anyway), an overlay like this, with your
own paths:

    {
      "hosts": [
        {"name": "BBN-TENEXA", "state": "active", "cage": "/home/you/tenex129/cage", "system": "a"},
        {"name": "BBN-TENEXB", "state": "active", "cage": "/home/you/tenex129/cage", "system": "b"}
      ]
    }

and a cage — a directory with a `cage.sh` (doc/cages.md has the interface;
`tests/dummy-cage/cage.sh` is a complete small one).  For the 1.29 systems
of `fable-run/` it would look like this; their `run.sh` takes `PORTOFFSET`
but computes its own ports, so it needs the same small change tenex-zoo got
(take `DCPORT` and `IMPLINK` from the environment when they are set):

    #!/bin/sh
    # cage.sh for BBN TENEX 1.29, systems A and B (fable-run): local only
    F=/home/you/fable-run                      # where run.sh is
    case "$ARPA_NAME" in BBN-TENEXA) L=lite;; *) L=;; esac
    case "$1" in
    start)  cd $F && DCPORT=$ARPA_TTYPORT IMPLINK=$ARPA_IMPLINK exec ./run.sh $L restart net ;;
    stop)   # EXEC 1.28: plain ENABLE; then QUIT, H, . at the mini-exec
            "$ARPA" _send $ARPA_NODE '\003' 0; sleep 3
            "$ARPA" _send $ARPA_NODE 'LOGIN OPERATOR OPERATOR 1\r'; sleep 5
            "$ARPA" _send $ARPA_NODE 'ENABLE\r'; sleep 2
            "$ARPA" _send $ARPA_NODE 'QUIT\r'; sleep 3
            "$ARPA" _send $ARPA_NODE 'H.' 0.3
            "$ARPA" _expect $ARPA_NODE 'HALT TENEX' 30 || exit 1
            sleep 3; "$ARPA" _send $ARPA_NODE '\034' 0; sleep 2; "$ARPA" _send $ARPA_NODE 'q\r' ;;
    status) if grep -aq 'HALT TENEX' console.raw; then echo halted -
            elif grep -aq 'NETWORK ON, IMP ON' console.raw; then echo up on
            elif grep -aq 'IN OPERATION' console.raw; then echo up off
            else echo starting -; fi ;;
    tty)    echo $ARPA_TTYPORT ;;
    *)      exit 3 ;;
    esac

A host that speaks only the old Telnet protocol (socket 1, like the 1972
systems) gets `"old_telnet": true` in its entry: `arpa telnet` and the
page's TELNET then call `ncp-telnet -o` for it.

How `arpa telnet` sends Return (the key is a CR; TELNET's end of line is CR LF
or, for a bare carriage return, CR NUL; RFC 854): by default the cage of the
host says (`telnet_return(host)` in its cage.py), a host's `"telnet_return":
"crlf"` or `"crnul"` in its description overrides that, and `arpa telnet
--crlf HOST` or `--crnul HOST` overrides both (`ncp-telnet -z` is CR NUL; the
web page's TELNET and `tools/tenex-build`, `tools/its-build` run `arpa
telnet`, so they follow the same rule).  **TENEX hosts get CR NUL**: a
program that has put its terminal into display (binary) mode, TECO and EMACS,
is given the LF of a CR LF as a Linefeed of its own (EMACS: an extra blank
line and indent after every line); the EXEC takes both (`arpa test
telnet-return`).  Every other cage keeps CR LF (ITS answers the same to
both; TOPS-20, WAITS and Multics were not tried, so they are as before).  The
old protocol (`old_telnet`, `-o`) keeps CR LF whatever the cage says; only the
host's own key or the option changes that.  Hosts on IMP 5 change IMP
5's generated configuration (`run/gen/imp5.simh`: its host interfaces, the
HOST34 split): a running IMP 5 must be restarted (`arpa down imp5`,
`arpa up imp5`) before they can join.  Until its cage says it is installed
such a node shows as `not installed` (`arpa status`; the page offers
INSTALL instead of BOOT).

(They ask for the date and time at the start: the cage's `start` or the
do-files must answer.  The host table on their disks is the 1972 one; to
have them know the others, install `$ARPA_HOSTS_TENEX` the way their
install does.)  `arpa test dummy-cage` checks the mechanism with a dummy
host from `tests/dummy-overlay.json`.

## Several machines, other people's segments

doc/design.md (Machines, Foreign segments) has the design; here is what to
type.

**One segment over several machines, one control (mode A).**  Describe the
machines and say where nodes run, in an overlay (machine-specific, so a
`*.local.json` or a file of your own):

    {
      "machines": {
        "vishnu": {"control": true, "address": "192.168.0.3"},
        "soma":   {"ssh": "soma.local", "address": "192.168.0.14", "portoffset": 500}
      },
      "imps":  [{"number": 2, "machine": "soma"}],
      "hosts": [{"name": "SRI-AI", "machine": "soma"}]
    }

`address` is the IPv4 address the other machines reach it by (and that its
datagrams come from); ssh to the other machine must work without a
password.  A machine that one peer reaches on the LAN and another over a
VPN gets the second address by peer: `"addresses": {"board": "198.51.100.2"}`
(machine board sends to that one, the others to `address`).  On the
control machine such an address may be `"auto"`: the source address of its
route to that peer, resolved by `arpa gen` (and handed to the other
machine's agent), so that a VPN that gives the laptop another address
needs no edit: `arpa gen`, and the peer's IMP shows RESTART.  `arpa status`,
`arpa machines` and `arpa probe` say (ADDRESS: ...) when an address written
for a machine is not one it has or not the one it reaches that peer from,
with the cure; and an IMP whose UDP socket still sends from an address the
machine no longer has (simh connects its socket, which then keeps the old
source address, also for receiving) shows RESTART with the reason, on the
line's evidence too.  Then, on the control machine:

    arpa machines                 # reachable? deployed? which programs are there
    arpa deploy soma              # this checkout, the simulators built here, SRI-AI's disks
    arpa deploy soma --sources    # or: the sources, built there with its own compiler
                                  # (needed for another processor: a Raspberry Pi)
    arpa probe soma               # (nodes down) UDP both ways on the ports that cross
    arpa probe soma lime          # ... and between two other machines
    arpa up all                   # IMPs everywhere first, then the hosts
    arpa status                   # one table, WHERE says the machine
    arpa console sri-ai           # ssh -t to soma's tmux
    arpa web                      # the page shows and runs both machines' nodes
    arpa down @soma               # the nodes of one machine (also up, status, log)
    arpa down all

A disk image for a node of another machine is fetched on the control
(`arpa images fetch sri-ai`, where the image files and the full checkouts
are) and copied there by `arpa deploy soma` (`--disks` when it has disks
already).  The machines stamp their logs in the control's time zone.  An
mDNS name that resolves to an IPv6 address first may not connect: give that
machine `"ssh_options": ["-o", "AddressFamily=inet"]`.

**Moving a node to another machine**: halt it (`arpa down NODE`), give it
`"machine": "M"` in your overlay, `arpa deploy M` (copies its disks there
when M has none: the copy left behind is stale from then on; `--disks`
copies them again), `arpa up NODE`.  Nothing else changes: the ports and
addresses of every link are derived from where each end runs.

**Joining somebody else's segment (mode B).**  Each person runs their own
arpanet-zoo with their own control.  You agree on the joining modem
lines (which IMP of yours to which of theirs) and both declare them in
your own descriptions; the other side's IMPs and hosts are known only from
their export:

    # on your side: name their IMP (a placeholder), the line, and the import
    {
      "imps":  [{"number": 2, "state": "foreign", "segment": "oscar"}],
      "lines": [{"imps": [49, 2]}],
      "foreign": {"oscar": {"file": "peers/oscar.json"}}
    }

    arpa export > mynet.json      # send this to the peer; they send theirs
    cp theirs.json peers/oscar.json
    arpa list                     # their nodes as [oscar]; the line joined, or "unjoined"
    arpa hosts                    # TENEX: the new table into the running systems
                                  # (TOPS-20, ELF: arpa install NODE)
    arpa up all; arpa status      # their IMP "seen" when our line from it receives
    arpa telnet THEIR-HOST        # by name, like ours

(Over a line through bridges this exchange happens by itself: "Seeing the
whole network" below.)

Their nodes cannot be booted, halted or opened from here (`arpa up THEIR-HOST`
says it belongs to segment oscar); the page shows them with a NOT OURS
mark.  Clashes (an IMP number or host address both claim, UDP ports on one
computer) stop `arpa` with both files named.  When they export again (a new
host), copy the file again and `arpa hosts`.

`arpa test --multi` repeats the checks of both modes (tests/multi.py).

## Joining lines when you cannot open ports (NAT)

A joining modem line is a pair of UDP sockets, and simh accepts datagrams
only from exactly the address and port it was given.  Between two homes
behind NAT routers that does not work by itself.  There are three ways
(doc/design.md, "Joining lines through NAT", has how and why):

1. **Direct** (as above): both machines have addresses the other reaches
   (one LAN, a VPN, forwarded ports).  Nothing to do.
2. **One side can be reached** (a public address, or one forwarded UDP
   port): that side listens, the other connects.  No server.
3. **Neither can be reached**: a **rendezvous server** on any machine with
   a fixed public address (a small VPS) introduces the two ends; they then
   send to each other directly (UDP hole punching).  The traffic does not
   go through the server, unless both of you allow its **relay** and
   punching fails (symmetric NAT, phone hotspots with carrier-grade NAT).

In 2 and 3 each IMP talks to a small **line bridge** on loopback (`arpa
_bridge`, started and stopped with the IMP, one per joining line), which
owns the socket to the outside, finds the other end and forwards the IMP's
datagrams unchanged.  Every datagram between the bridges carries an HMAC
made with the line's **secret**: nobody without it can talk to your IMP,
not even the rendezvous server.  It is authentication, not encryption.

**The rendezvous server** is one file, `tools/rendezvous.py`, Python 3,
nothing else; copy it alone to the VPS:

    scp tools/rendezvous.py vps:
    ssh vps
    python3 rendezvous.py --port 4004 --port 4005            # or: tmux new -d -s rv 'python3 rendezvous.py ...'
    python3 rendezvous.py --port 4004 --port 4005 --relay    # also relays for lines that allow it

Open UDP 4004 (and 4005, which only `arpa link test` uses to tell what
kind of NAT you are behind) in the VPS's firewall.  It keeps nothing on
disk and may be restarted at any time (the bridges register again within
seconds; lines that are through do not need it).  It listens on IPv4 and
IPv6 (open the ports for both); `--bind ADDRESS` (repeatable, IPv4 or
IPv6) for a machine with several addresses, `--bind 0.0.0.0` alone for
IPv4 only.  `--key KEY` makes it serve only
bridges that know KEY (`arpa link new ... --server-key KEY`).  Kept running
as a user service (`~/.config/systemd/user/rendezvous.service`):

    [Service]
    ExecStart=/usr/bin/python3 %h/rendezvous.py --port 4004 --port 4005
    Restart=always
    [Install]
    WantedBy=default.target

    systemctl --user enable --now rendezvous   # loginctl enable-linger: also when you are not logged in

**Setting up a line through the server** (here 12-6, between your IMP 12
and Oscar's IMP 6; the line is in both descriptions as before).  You:

    arpa link test --server vps.example.org:4004     # is it there, what NAT are you behind (per family)
    arpa link new 12-6 --rendezvous vps.example.org:4004 [--relay]

This makes the line's id and secret, keeps them in `links.local.json`
(gitignored, mode 600; `ARPA_LINKS` names another file) and prints one
line, `arpa link add azlink1:...`, to send to the other side over a
channel you trust (it holds the secret).  The other side:

    arpa link add azlink1:...                        # the line gets its "via" from links.local.json
    arpa link test 6-12                              # optional: both run it at the same time (or one side's IMP is up)

and both: `arpa export` / import as before (the export names the server and
the line's id, never the secret), `arpa up all`, `arpa status`:

    line 12-6    up        IMP 12 mi2: receiving (78 words in 5 s); our end receives from segment mit
         bridge IMP 12 line-6-12-3f1a (rendezvous vps.example.org:4004): direct: to 203.0.113.7:41106 (public candidate) [to peer 812, ...]

The bridge says `waiting for peer`, `punching`, `direct`, `relayed`
(**all traffic goes through the server**, named) or `dead`; the page
shows the line's state (UP, UP, RELAYED, PUNCHING, WAITING FOR PEER,
BRIDGE DEAD) and the bridge's addresses and counters among the IMP's
facts.  A bridge that died is started again by `arpa up IMPNAME` (the IMP
keeps running).  Instead of links.local.json the description may say it
itself: `{"imps": [12, 6], "via": {"rendezvous": "HOST:PORT", "id": "ID",
"relay": true}}` (the secret stays in links.local.json under that id),
and `{"imps": [12, 6], "via": false}` keeps the line a plain one in a
profile of yours, whatever links.local.json has for it.

**One side reachable** (say yours, UDP 4100 forwarded to this machine):

    arpa link new 12-6 --listen 4100                  # you
    arpa link add azlink1:... --connect=YOUR.PUBLIC.ADDRESS:4100   # the other side

The listening bridge learns where the other end is from its authenticated
datagrams, so the other side may move (a new address, a restart).

**What does not work over IPv4**: both sides behind symmetric NAT (each
destination gets another port) without `--relay`; one symmetric and one
port-restricted NAT (the usual home router) likewise.  `arpa link test`
says "SYMMETRIC NAT: ... use a relay" when that is you.  Two machines
behind the same router find each other by their local addresses (the
registrations carry them), whether the router hairpins or not.  Over IPv6
it usually does work: see the next section.

### IPv6: around a symmetric NAT

Most home and many public networks also give IPv6, and IPv6 has no NAT:
the other end sees your real address and port, so the only obstacle is
each side's router firewall, which lets in replies only - exactly what
both ends sending to each other at the same time opens.  The bridges do
this by themselves: each has one socket per family (the IPv6 one
IPv6-only, the same port number), registers over every family it has,
gives the other end all its global IPv6 addresses, its public IPv4
address and its local one, tries them all at once and keeps the first
that answers with a valid HMAC, **IPv6 preferred** (then the LAN, then
public IPv4, then the relay).  `arpa status` says `direct: over IPv6 to
[2001:db8:...]:16049`, the page `UP, IPv6`.

Do you have IPv6?

    ip -6 addr | grep 'scope global'          # Linux; macOS/BSD: ifconfig | grep inet6
    arpa link test --server vps.example.org:4004 --server '[2001:db8::4]:4004'

The test says per family whether the server answers, how it sees you
("address NOT translated", "ports preserved"), whether a datagram that is
not a reply gets in ("dropped: a stateful firewall ... punching opens
it" is normal and fine), and which IPv6 addresses this machine has
(temporary "privacy" addresses and deprecated ones marked; link-local
fe80:: and unique-local fc00::/7 ones are never given out).

The server needs an IPv6 address too, but its **name need not have an
AAAA record**: give it both ways (`--rendezvous` may be repeated; a name
gives all its A and AAAA addresses):

    arpa link new 12-6 --rendezvous vps.example.org:4004 --rendezvous '[2001:db8::4]:4004'

(the description then has `"rendezvous": ["vps.example.org:4004",
"[2001:db8::4]:4004"]`; one string as before is still fine, and the
token is still `azlink1:`, readable by older arpa only when it has one
server string).  Even a server reachable over IPv4 only does: the
bridges' signed registrations carry their IPv6 addresses, so they punch
over IPv6 anyway (tested in tests/natlink.py); what it cannot do is tell
an end how its IPv6 address looks from outside.  `"ipv6": false` /
`"ipv4": false` in the via (`arpa link new ... --ipv4-only`,
`--ipv6-only`) leave a family out; `"bind6": ADDRESS` pins the IPv6
socket (and the address given out) to one address.

* **One side has no IPv6**: the line works as over IPv4 alone.  One side
  only IPv6, the other only IPv4: the bridges say `no common family`
  (the page NO COMMON FAMILY); a relay (both allowing it) joins the two
  families.
* **Privacy addresses**: the kernel may send from a temporary address
  that changes every day or so; the bridge registers every usable
  address and registers again when the set changes; the other end follows
  where the datagrams come from.
* **Your real address**: over IPv6 the other end and the server see your
  machine's own address (no NAT hides it).  That is all they learn; the
  HMAC and the threat model are the same as over IPv4.
* **"listen" over IPv6**: a router that lets in one UDP port to one host
  over IPv6 (often "allow incoming IPv6 connection" for a device in the
  router's firewall page) is enough for `arpa link new 12-6 --listen
  4100` there and `arpa link add TOKEN --connect='[2001:db8:1::2]:4100'`
  on the other side.  `arpa link test 12-6` then shows whether it gets
  through.
* **When `arpa link test` says the router blocks it** (IPv6 server no
  answer while IPv6 addresses are there, or the line test: IPv6
  candidates tried, none answered): look for an IPv6 firewall setting in
  the router ("block all incoming IPv6", "IPv6 firewall: high"); a
  setting that allows replies (the usual) is enough, one that drops even
  those is not.  A firewall on the machine itself that lets in
  established UDP only (most Linux desktops) is fine.

## Seeing the whole network (the shared view)

Over a joining line **through bridges** (`arpa link new/add`, previous
section) the two segments send each other their descriptions by
themselves: no `arpa export`, no file in `peers/`.  Each side also passes
on what it has learned from its other neighbours, so with three segments
in a row A - B - C, A sees C's IMPs and hosts too (marked "via B").
doc/design.md, "The shared view", has the protocol, the rules and the
trust.

    arpa link add azlink1:...     # (or link new on the other side) as before
    arpa up all                   # within seconds of the line being through:
    arpa list                     # their nodes as [mit], those behind them as [c via mit]
    arpa peers                    # who we are joined to, what came over each line, how old, conflicts
    arpa status                   # their IMPs seen / reachable (from our IMPs' routing tables); stale host tables
    arpa hosts --all-stale        # TENEX: the new table into every system of ours that needs it (restarts them)
    arpa telnet THEIR-HOST        # by name

What `arpa peers` shows per line: the neighbour, whether its bridge speaks
descriptions (an older arpa there does not: then exchange exports by hand
as before), the version of ours it has, the version of theirs we have and
when it came, how many IMPs and hosts it describes of itself and how many
it passes on.  When their description changes (a new host), ours follows
within seconds; `arpa status` then says which of our systems have a stale
host table and what to run:

    host table of BBN-TENEX is STALE (...: new MIT-XX): arpa hosts bbn-tenex, which loads the table
    into the running system and restarts it (about 70 s)

TENEX: `arpa hosts NODE` or `arpa hosts --all-stale`; TOPS-20 and ELF:
`arpa install NODE` (the table is part of the install); ITS: nothing (its
table is assembled in; use octal numbers); the Linux host: nothing (arpa
gives it the number).  Nothing is loaded by itself, because loading a
table restarts the system.

Settings (links.local.json, never committed; or the same keys in your
description):

    arpa peers refuse 12-6        # nothing more over that line (its accept_description: false)
    arpa peers refuse c           # segment c's description, from wherever it comes ("view": {"refuse": [...]})
    arpa peers accept 12-6        # and back
    arpa peers direct-only yes    # accept only what each neighbour says of itself, nothing passed on
    {"view": {"hop_limit": 4}}    # in the description: how far away a segment may be (default 4)

A segment never accepts a description that claims one of its own IMPs,
host names or addresses; two others claiming the same are a CONFLICT in
`arpa list`, `status` and `peers`, and neither claim goes into any host
table until one of them changes.  A manual `peers/NAME.json` that is there
wins over what the line brings of the same segment (`arpa peers` says so;
delete it to follow the line).  Lines without bridges carry nothing: there
`arpa export` (or `arpa export --full`, which adds what we pass on) and
`peers/NAME.json` as before.

`arpa ping HOST` sends three NCP echoes from the Linux NCP host (only when
you ask; the page can do the same for a foreign host): whether the host
itself answers, which the routing tables cannot say.

## A small always-on segment and a laptop that joins it

An ITS and a TENEX that run all the time on a small machine somewhere (a
board computer, a VPS, an old server), and a laptop that joins them with
one command when you want to TELNET, FTP or assemble something there.
Two profiles (two segments, mode B, joined by one line through a bridge):

| Profile | Where | What |
|---|---|---|
| `playground-server` | the small machine | IMPs 6 (MIT), 31 (CCA), 5 (BBN), 49 (BBN) on the backbone's own lines; MIT-AI (ITS) on 6, BBN-TENEX (System C) on 49, BBN-NCC on 5 (its log shows the laptop's IMP come and go), the machine's own LINUX on 49; everything else dark |
| `playground-server-small` | the small machine | only IMPs 6 and 49, MIT-AI and BBN-TENEX (and LINUX), joined by a line 6-49 that the 1972-73 map does not have; no NCC |
| `playground-laptop` | the laptop | IMP 12 (ILLINOIS) with LINUX-LAPTOP (12/1 = 114 octal), joined to the server's IMP 6 over the line 12-6; the rest is learned over that line |

What it was tried on (Dec 2026): an aarch64 board with 4 cores, 1.7 GB, an
SD card, Ubuntu 18.04 (Python 3.6, tmux 2.6, gcc 7, no SDL, no rsync, no
root), reached from the laptop over a VPN (24 ms) that lets datagrams
*from* the board out and their answers back in, but drops datagrams that
come to it unasked.

**On the small machine** (ssh there; nothing needs root):

    git clone https://github.com/aap/arpanet-zoo && cd arpanet-zoo
    echo '{"runtime": "/home/you/arpanet-zoo-run"}' > network.local.json   # optional: the runtime outside the checkout
    ./arpa use playground-server
    ./arpa build                 # 28 minutes there: H316 and PDP-11 7, the PDP-10s 10, tenex-zoo's clones 10
    ./arpa images fetch          # BBN-TENEX 10 s; MIT-AI 52 MB, then a private boot for the FTP server patch: 3 minutes
    ./arpa up                    # about a minute until both say "net on" (arpa status)

**The line.**  The side that can be reached listens, the other connects
(README, "Joining lines when you cannot open ports"); the bridge on each
end authenticates every datagram with the line's secret, and the two
segments learn each other's hosts over it.  Here the board could not be
reached but the laptop could (its VPN address), so the *laptop* listens:

    laptop$ arpa use playground-laptop
    laptop$ arpa link new 12-6 --listen 4112          # prints: arpa link add azlink1:...
    board$  arpa link add azlink1:... --connect=LAPTOP-VPN-ADDRESS:4112
    laptop$ arpa link test 12-6 & ssh board 'cd arpanet-zoo && ./arpa link test 12-6'   # optional, both at once

(When the board can be reached and the laptop not, the other way round:
`arpa link new 6-12 --listen PORT` on the board, `arpa link add TOKEN
--connect=BOARD:PORT` on the laptop.  Neither: a rendezvous server.)
The connecting end keeps sending (every 2 s), so the line comes up by
itself whenever both bridges run, from whichever side starts.

**On the laptop**, then and every time:

    arpa up                      # IMP 12 and LINUX-LAPTOP; the line is up within seconds of the board answering
    arpa status                  # the board's IMPs and hosts as [playground]: seen, reachable
    arpa telnet mit-ai           # ITS: ^Z, :LOGIN name
    arpa telnet bbn-tenex        # LOGIN GUEST SECRET 1
    arpa ftp bbn-tenex
    tools/its-build -s ~/src/nts/syseng -s ~/src/nts/system examples/its-build/ddt
    arpa down                    # the board notices: its NCC logs "IMP 12: DN", later "UP" again

**Host tables.**  The board's TENEX learns LINUX-LAPTOP from the line;
`arpa status` there says its table is stale until `arpa hosts bbn-tenex`
(once, about a minute: TENEX restarts).  ITS has its table on its packs:
give hosts by number there (LINUX-LAPTOP is 114).  Another name or
address for the laptop's host: a host of your own in the laptop's
network.local.json, LINUX-LAPTOP turned off there (`"state": "planned"`),
and `arpa hosts bbn-tenex` on the board again.

**What it costs** (the board above, idle for 15 minutes, % of one core
over three minutes): BBN-TENEX 7.7, MIT-AI 6.8, each IMP 4-5 (19 for
four), the line's bridge 2.5, BBN-NCC 0.7; 37 % of one core in all, 9 % of
the board.  About 220 MB, 150 of them arpa's ten console stampers (Python,
15 MB each).  `playground-server-small` saves two IMPs and the NCC (about
10 %).  Each more idle TENEX or ITS costs about 8 % and 30 MB, an IMP for
them 5 % and 20 MB (four hosts share one).  The laptop's side: 1 % of a
core.  After a restart of IMP 6 (a profile switch) ITS logs `IMP CRASHED`
and comes back on the net by itself, about two minutes later (ka10-simh
patch 0009 and `h316-down.patch`; before them ITS had to be restarted).
TENEX goes on by itself.

**Over the VPN** (24 ms ping): TELNET echoes in 85-95 ms from the laptop
(on the board itself 30 ms to TENEX, 65 to ITS three IMPs away), FTP moves
1-3 KB a second (100 KB to TENEX in 54 s, back in 101 s; on the board 4).
`tools/its-build ... examples/its-build/ddt` took 103 s, the DDTs
identical to `system/`; `tools/tenex-build ... examples/tenex-build/macro`
381 s, MACRO.SAV as built locally.  `arpa down` on the laptop: the board's
NCC logs "LINE 1: IN LIMBO" and "IMP 12: DN" within two minutes;
`arpa up`: the line is up in 10 s, TELNET works within a minute, the NCC
logs "IMP 12: UP"; nothing on the board is restarted.

**Starting it at boot** (the board's business; neither needs root):

    @reboot cd $HOME/arpanet-zoo && ./arpa up > $HOME/arpanet-zoo-run/boot.log 2>&1   # crontab -e

or `~/.config/systemd/user/arpanet-zoo.service` (which needs `loginctl
enable-linger` to run without a login, and that may need root):

    [Unit]
    Description=arpanet-zoo (arpa up / arpa down)
    [Service]
    Type=oneshot
    RemainAfterExit=yes
    WorkingDirectory=%h/arpanet-zoo
    ExecStart=%h/arpanet-zoo/arpa up
    ExecStop=%h/arpanet-zoo/arpa down
    TimeoutStopSec=900
    [Install]
    WantedBy=default.target

Stop it only with `arpa down` (ITS takes up to a few minutes to shut down
cleanly; a killed ITS can leave its packs inconsistent).

## A real machine as a host: the PiDP-10

A host of ours can be a real machine somewhere else: a PiDP-10 (a
Raspberry Pi with a PDP-10 front panel) running ITS or TENEX in its own
simulator, booted from its own panel.  The zoo runs its IMP and knows it as
any host -- in every host table, a target of TELNET and FTP, at its own
address on that IMP -- but does not start or stop it.  One command makes a
host of the description *external* and prints what the real machine
needs (here MIT-AI, host 2 of IMP 6, and a Pi at 192.0.2.10):

    arpa external MIT-AI 192.0.2.10 --old-telnet

    MIT-AI (0206) external at 192.0.2.10: IMP 6 hi3; host port 21206, IMP port 20206
      the real machine sends to 192.0.2.1 (the route to 192.0.2.10 from here (ip -4 route get))
      its simulator: at -u imp 21206:192.0.2.1:20206
      IMP interface convert; old TELNET (socket 1); its system: cage its
    network.local.json: added MIT-AI; arpa gen: gen/imp6.simh, nodes/mit-ai/env.sh, gen/network.json
    IMP 6 runs: it takes the new address when restarted (arpa down imp6; arpa up imp6)

On the real machine the simulator's IMP interface gets that line (with
`set imp ncp` and `set imp nodhcp`, and the interface type of its system:
`set imp mit` for ITS, `bbn` for TENEX); it sends to the zoo's address on
the IMP port and listens on the host port.  The ports are the grid's
(doc/design.md): the host's end `21000 + 100*host + IMP + offset`, the
IMP's `20000 + ...`, so MIT-AI at port offset 0 is 21206 and 20206.  A
script on the real machine should take them from `arpa list --json`, not
compute them (below).

    arpa external                          # the external hosts and their lines
    arpa external MIT-AI --remove          # MIT-AI is ours to run again (the override goes, arpa gen)
    arpa external --help                   # (exits 0: a script can test for the feature)
    arpa external HOST ADDRESS --imp-address 192.0.2.1   # the zoo's address for the real machine, given
    arpa external HOST ADDRESS --json      # the same as JSON

What it does: it writes the host's entry into network.local.json (the
overlay every profile reads; created if absent, written atomically, the
rest of the file kept, an entry of the host that was there keeps its old
values for `--remove`), then `arpa gen`.  The same call again changes
nothing.  It works with the network running and restarts nothing: the IMP
sends to the new address after `arpa down impN; arpa up impN`.  It
refuses an unknown host, an IMP, somebody else's host, a host that is not
active in the profile, an address that is not an IPv4 literal, a host whose
own system runs here (`arpa down HOST` first), and a profile whose later
overlay would undo it.  The entry it writes, also by hand
(`examples/pidp10.json`):

    {"hosts": [{"name": "MIT-AI", "cage": "external", "link_address": "192.0.2.10",
                "imp_options": ["convert"], "native_cage": "its", "old_telnet": true}]}

* `"cage": "external"` (`cages/external`): not arpa's to run.  `arpa up`,
  `down`, `console`, `tty`, `install` and `hosts` refuse it ("an external
  host: it runs on its own machine"), `arpa up` / `down` with no node, `all`
  or `@MACHINE` pass over it; `arpa telnet`, `arpa ftp` and `arpa ping` go to
  it as to any host.
* `"link_address"`: the real machine's IPv4 address, where the IMP's host
  interface sends (`attach -u hi3 20206:192.0.2.10:21206` in
  `run/gen/imp6.simh`).  **`"address"` at host level is taken as the
  same**, for the overlays of Oscar Vermeulen's arpatest kit; arpa writes
  `link_address` only (in our descriptions a host's address is its ARPANET
  address, IMP and host, and a machine's `address` is its IP).  Several
  external hosts may have one address (MIT-AI and SU-AI on one Pi): their
  ports differ.
* `"imp_options"`, `"telnet_return"`: what the host's own cage gave its IMP
  interface and its TELNET (ITS's `convert`, TENEX's CR NUL), kept in the
  entry; `"native_cage"`: that cage (where the zoo keeps a copy of its
  disks); `"old_telnet"` (`--old-telnet`): only the old TELNET protocol.
* `"imp_address"` (`--imp-address`): the zoo's address that the real machine
  sends to.  Without it arpa takes the address the IMP's machine would send
  from towards the link address (the kernel's route, as `ip -4 route get`:
  with a LAN and a VPN, the one on the way to the Pi), else that machine's
  `"address"`.  An IMP that runs on another machine of ours (`machines`)
  is asked over ssh; the attach line is that IMP's, and the external host's
  state is judged there.

**State.**  `arpa status` judges an external host by its IMP alone: `up`
(net `on`) when the IMP sees its ready line (`IMP 6 hi3: host ready`),
`down` when the interface is attached and not ready (the machine is off, its
simulator has left, its system has not come up on the net yet), `unknown`
when the IMP does not run.  A KA10 simulator with ka10-simh patch 0010
drops the ready line when it leaves (its IMP interface is detached at QUIT),
so a halted and quit TENEX shows `down` at once; a processor that is only
stopped at `sim>`, a simulator without the patch, or a Pi that loses its
power or its network stays `up` for the IMP until it comes back.  The web
page marks it EXTERNAL (on the map, a dotted box with its address; its card
has TELNET and FTP but no BOOT, HALT or CONSOLE), and the Lamps tab and the
logical map light it as its IMP sees it.

**Restarting its IMP.**  When the zoo restarts the IMP while the real
machine stays on (`arpa external` while the network runs, a profile
switch), the IMP's ready line drops toward the host when the old IMP leaves
(`patches/h316-down.patch`) and the host's system sees its IMP go down and
come back: TENEX by itself within seconds, ITS with ka10-simh patch 0009 (the
MIT interface's IMP error flag): it logs `IMP CRASHED` and brings its
interface up again by itself, about two minutes later (its own retry).
Both patches are needed in the **real machine's** simulator too: a PiDP-10
running ITS in a simulator without 0009 stays off the net after every
restart of its IMP until ITS is restarted.

**For a script on the real machine** (what it can rely on):

* `arpa external --help` exits 0 (the feature is there); `arpa profiles
  --json` (the current profile and its files);
* `arpa list --json`, per host: `address` (`imp`, `host`, `number`,
  `octal`), `ports.imp` (the IMP's end) and `ports.host` (the host's end),
  `external`, `link_address` (null unless set), and for an external host
  `native_cage` and `imp_link` (`imp_address`, `imp_address_from`, `imp`,
  `hi`, `host_port`, `imp_port`, `simh`: the line above); for active hosts
  of this machine `media` (the directory of the zoo's copy of its disks),
  `installed` and `installed_image`;
* `installed_image`: where the disks came from, `{"file", "sha256",
  "release", "record"}`: the release's archive (`mit-ai.tar.xz`), its SHA-256,
  the release tag, and the file it is read from,
  `run/nodes/ID/installed-image` (one line: `FILE SHA256 RELEASE`), which
  `arpa images fetch` writes and `arpa install` removes.  null: disks made
  from scratch (or none).  Two copies with the same `installed_image` came
  from the same archive; disks that have been booted differ in content all
  the same.  `arpa images fetch HOST` works for an external host (the zoo's
  copy for the real machine); copy the disks while the host's own system
  does not run here;
* `arpa status --json`, per host: `state`, `net`, `external`,
  `link_address`, `imp_sees_ready`, `evidence`.

`tests/external-fake.sh` tries it all without a second machine: SRI-AI made
external at 127.0.0.1 and booted by hand with tenex-zoo's `run.sh`, outside
arpa (IMP 2 and the way to LINUX up): seen up by IMP 2, TELNET logs in,
halted and its simulator left, seen down; SRI-AI's entry as it was at the
end.

**The PiDP-10's simulator.**  ka10-simh has the PiDP-10 panel driver
(`PDP10/ka10_pipanel.c`, `make PIDP10=1 pdp10-ka`); for TENEX the zoo's
tree is needed (the BBN pager fixes are in the pinned commit and the
patches): the tree of `run/ext/ka10-simh` (or `git archive` of it) builds on
a Pi with the panel when it has Raspberry Pi's `pinctrl` gpiolib
(github.com/raspberrypi/utils, `pinctrl/`: `gpiolib.c`, `gpiochip_*.c`,
`util.c`, put in `PDP10/pinctrl/`) and libedit (`libedit-dev`, or
libedit's library with the four declarations the driver uses):

    (cd PDP10/pinctrl && for f in gpiolib gpiochip_bcm2835 gpiochip_bcm2712 gpiochip_rp1 util; do gcc -O2 -c $f.c; done)
    make TESTS=0 PIDP10=1 KA10_LDFLAGS="$(echo PDP10/pinctrl/*.o) -ledit" pdp10-ka

On a Raspberry Pi Zero 2 W (414 MB) that takes under five minutes and
210 MB.  The panel needs `/dev/gpiomem` (the user in group `gpio`); the
driver's "failed to set RT priority" without root is harmless.  The panel
starts with the simulator (there is no switch to leave it off: build
without `PIDP10=1` for that).  What it cost there, SRI-AI (TENEX 1.33, KA10
with BBN pager) as an external host: the boot to `NETWORK ON` in about 35
s, idle 27% of one core (TENEX 8%, the panel's thread 19%: it multiplexes
the lamps all the time), 28% with a TELNET session busy, 6 MB.

## Prebuilt images

`images.json` (in the repository) lists the ready-to-run disks of a
release: per image the node it is for, the file, its size and SHA-256, the
release (a tag of `aap/arpanet-zoo`) whose assets hold it, what it was
built from (the arpanet-zoo commit, the date, tenex-zoo's commit or the
QuickStart's hash) and what it needs.  `arpa images list` shows them
against this configuration:

    NODE         KIND     IMAGE                        STATE
    BBN-TENEX    disk     bbn-tenex-2.tar.xz 1.8 MB    available: arpa images fetch bbn-tenex
    SRI-AI       disk     sri-ai.tar.xz 1.1 MB         available: arpa images fetch sri-ai
    UTAH-20      disk     utah-20.tar.xz 2.8 MB        available: arpa images fetch utah-20
    ELF          seed     -                            not installed: arpa images fetch elf (its prebuilt image is in the repository ...)
    LINUX        -        -                            nothing to install: this machine itself: arpa build makes linux-ncp, there are no disks
    MIT-MULTICS  disk     mit-multics.tar.xz 88.1 MB   available: arpa images fetch mit-multics
    MIT-DMS      disk     mit-dms.tar.xz 52.3 MB       available: arpa images fetch mit-dms
    MIT-AI       disk     mit-ai.tar.xz 52.5 MB        available: arpa images fetch mit-ai
    MIT-ML       disk     mit-ml.tar.xz 52.7 MB        available: arpa images fetch mit-ml
    SU-AI        disk     su-ai.tar.xz 40.0 MB         available: arpa images fetch su-ai
    UCB          disk     ucb-2.tar.xz 2.5 MB          available: arpa images fetch ucb

`arpa images fetch` (no node: every active node of the current profile
that has an image and is not installed) downloads each file into
`run/images/` (an interrupted download is resumed: `arpa images fetch`
again; each one is tried six times), checks size and SHA-256 before
anything is unpacked (a file that does not match is deleted and said so),
unpacks it sparse into the node's directory and lets the cage put it in
place; only then does the node count as installed.  It refuses a node that
is installed already (`--force` replaces its disks; what is on them is
lost) or running.  `--keep` keeps the downloaded file.

* **TENEX** (BBN-TENEX, SRI-AI): the packs as `arpa install` leaves them,
  with the default network's host table on them; BBN-TENEX's with the
  stuffed userland ("What is on BBN-TENEX"; `bbn-tenex-2.tar.xz` since 22
  December 2026, `bbn-tenex.tar.xz` beside it is the plain one that older
  checkouts fetch).  They go into the
  tenex-zoo checkout, so `arpa build` first.  With another table (an
  overlay of yours with more hosts) `arpa status` says the table is stale:
  `arpa hosts NODE` loads yours.
* **MIT-MULTICS**: the disk of an install from the public QuickStart.  Its
  owner (`Admin`) and `Repair` have **throw-away passwords**, published in
  `images.json`: `fetch` boots it once by itself (DPS8M must be built: it
  says so first otherwise) and changes them, and HFED's anonymous one, to
  yours (`settings.multics.admin_password`/`repair_password`, or random
  ones in `run/nodes/mit-multics/passwords`, mode 600), then checks from
  terminal lines that a visitor gets in with `enter Guest` and that the
  throw-away and the public passwords are refused.  The node counts as
  installed only after that.  A non-default `admin_user` or a
  `guest_password` needs `arpa install mit-multics` (fetch says so).
* **UCB** (Unix V6.5): its RP03 pack with the NCP (`ucb-2.tar.xz`, 2.5 MB:
  msg and sndmsg mended for Ken's raw mode; `ucb.tar.xz` beside it is the
  one before, which older checkouts fetch); the cage writes the node's host
  table and name onto it.  Until the file is in the release its entry
  says `"uploaded": false`, and a fetch from GitHub says so instead of
  trying (`ARPA_IMAGES_URL=DIR` fetches it from a directory that has it).
* **UTAH-10** (profile `utah-10`): its two RP02 packs as `arpa install
  utah-10` leaves them, from tenex-zoo's seed; the host names are in its
  monitor, so nothing is written onto them.  `utah-10-2.tar.xz` (0.3 MB)
  has the FTP server and the user FTP; `utah-10.tar.xz` beside it is the
  one without, which older checkouts fetch.  Until the new file is in the
  release its entry says `"uploaded": false`.  In profile `utah-10-lds1`
  the fetch takes `utah-10-lds1.tar.xz` (0.3 MB), the packs of the variant
  with the display: its entry in `images.json` has `"variant": "lds1"`,
  which the cage asks for when the host entry says `"display": "lds1"`.
* **ELF**: its prebuilt image is in the repository (`cages/elf/seed`);
  `fetch` copies it into place (nothing is downloaded).
* **LINUX**: nothing: `arpa build` makes linux-ncp.
* **UTAH-20**: the RP06 as `arpa install utah-20` leaves it: DEC's
  TOPS-20AN V4 from the installation tape BB-5254D-BM (DEC's software, as
  bitsavers has it), with DEC's front-end loader `boot.exb` beside it, so
  that it boots without the tapes.  Its accounts have the install's
  well-known passwords: `OPERATOR` (password `OPERATOR`) and `GUEST`
  (`SECRET`), the same on every copy (`images.json` says so).  With another
  table than the default network's `arpa status` says the host table is
  stale: `arpa hosts utah-20` types yours into `<SYSTEM>HSTNAM.TXT` and
  restarts it (under a minute).
* **MIT-DMS, MIT-AI, MIT-ML**: the four RP03 packs of each, as `arpa
  install` leaves them: the ITS systems of **Oscar Vermeulen's ARPANET
  reconstruction** (github.com/obsolescence/arpanet, `mini/host70`,
  `host134`, `host198`), with SYS;TS TELNET patched for NCP ("From an
  ITS").  ITS has no passwords; its host table is on the packs (theirs).
  Images packed before the FTP server patch (SYSBIN;FTPS BIN, doc/its-build.md)
  get it at `arpa images fetch`, on a private boot of a minute or two.
* **SU-AI**: the three 3330 packs and the monitor, as `arpa install su-ai`
  leaves them: the WAITS image of Oscar Vermeulen's reconstruction
  (`waits.zip`, `mini/host11.sh`) with WAITS's network programs
  `[NET,SYS]` from **SAILDART** (saildart.org) restored onto them.  In a
  profile where SU-AI is off (`examples/no-su-ai.json`) `arpa images fetch
  su-ai` fetches it all the same and says which profile has it on.

Supplying your own files still works for each: `arpa install NODE` with
the settings of "What each cage needs" makes the disks from scratch
(`settings.CAGE.publish_images: false` keeps a cage's disks out of a pack
of yours).

The files come from `base_url` in `images.json`
(`https://github.com/aap/arpanet-zoo/releases/download/{release}/`); to
take them from elsewhere (a mirror, a directory, a test server) set
`ARPA_IMAGES_URL` (`{release}` is replaced; a plain path is a directory)
or `"settings": {"images": {"base_url": "..."}}` in network.local.json.
`arpa test --images` checks the mechanism offline (manifest, archives,
sparse unpacking, resumed and failed downloads).

The simulators are not in the release: `arpa build` compiles them (and
`fetch` needs `build` first only where it must: TENEX's packs go into
tenex-zoo's checkout, and Multics is booted once).  Without `fetch`,
`arpa install` makes everything from scratch, as before.

### Making a release (for the owner)

On a machine with every publishable node installed from scratch (`arpa
install bbn-tenex sri-ai mit-multics utah-20 mit-dms mit-ai mit-ml su-ai`),
each booted once to see it gets on the net, and
halted:

    ./arpa images pack --manifest /var/tmp/arpanet-zoo-release2 [NODE...]

writes one `NODE.tar.xz` per publishable node (tar, xz -6, members sorted,
owner 0, a fixed time: the same disks give the same file), `images.json`
and `SHA256SUMS` into the directory, and with `--manifest` the entries
(size, SHA-256, built from) into the repository's `images.json`; with
nodes named, only those are packed and the entries of the others (in the
directory's and the repository's `images.json`) are kept.  `--release TAG`
names another release than `images.json`'s.  Nodes that may not be
published are skipped with the reason (`--private` packs them for a
machine of your own: that directory then says `NOT-FOR-RELEASE.txt`;
`arpa images unpack DIR` installs from it).  MIT-MULTICS is packed from a
copy that boots once to get the throw-away passwords (about a minute,
then two of xz: 3 minutes here); the installed system keeps its own.  The
ITS packs take about two minutes of xz each, SU-AI one; TOPS-20 and TENEX
seconds.  What a pack leaves out: logs of the install dialogue, the
installing machine's paths (ITS and WAITS `installed.json` name only where
the system came from).

The release `images-2026-12-04` was made in two rounds: BBN-TENEX, SRI-AI
and MIT-MULTICS first, then UTAH-20, MIT-DMS, MIT-AI, MIT-ML and SU-AI
added to the same tag (the first three files unchanged, so checkouts with
the first `images.json` go on fetching what they know).  Upload first,
then push the commit with the new `images.json` (a checkout that knows a
file the release does not have yet gets a 404):

    gh release upload images-2026-12-04 --repo aap/arpanet-zoo --clobber \
        /var/tmp/arpanet-zoo-release2/utah-20.tar.xz /var/tmp/arpanet-zoo-release2/mit-dms.tar.xz \
        /var/tmp/arpanet-zoo-release2/mit-ai.tar.xz /var/tmp/arpanet-zoo-release2/mit-ml.tar.xz \
        /var/tmp/arpanet-zoo-release2/su-ai.tar.xz \
        /var/tmp/arpanet-zoo-release2/images.json /var/tmp/arpanet-zoo-release2/SHA256SUMS
    gh release edit images-2026-12-04 --repo aap/arpanet-zoo \
        --notes 'Ready-to-run disks for arpa images fetch (README, "Prebuilt images"): BBN-TENEX, SRI-AI, MIT-MULTICS, UTAH-20 (DEC TOPS-20AN V4), MIT-DMS, MIT-AI, MIT-ML (ITS from Oscar Vermeulen'"'"'s ARPANET reconstruction, github.com/obsolescence/arpanet), SU-AI (WAITS from the same, with [NET,SYS] from SAILDART).  SHA256SUMS lists the files.'
    git push            # (master, with the commit that changed images.json)

On 22 December 2026 BBN-TENEX's image was replaced by the stuffed System
C in the same release.  A file name of a release never gets other content
(a checkout with the older `images.json` would fetch it and fail the
checksum): `pack` keeps the name of an unchanged image, gives a changed
one in the same release the next free name, `NODE-2.tar.xz`,
`NODE-3.tar.xz`, ..., and starts from `NODE.tar.xz` again in a new
release.  So the old `bbn-tenex.tar.xz` stays in the release for the older
checkouts, and `SHA256SUMS` lists both:

    gh release upload images-2026-12-04 --repo aap/arpanet-zoo --clobber \
        /var/tmp/arpanet-zoo-release3/bbn-tenex-2.tar.xz \
        /var/tmp/arpanet-zoo-release3/images.json /var/tmp/arpanet-zoo-release3/SHA256SUMS

A new release from scratch is made the same way with `gh release create
TAG --repo aap/arpanet-zoo --target master --title ... --notes ... DIR/*`
after `--release TAG` (a new set of images is better a new release, with
`images.json` changed in the same commit, so that older checkouts keep
fetching what they know).  Test it before announcing: in a fresh clone,
`ARPA_RUN=/var/tmp/x ./arpa build && ARPA_RUN=/var/tmp/x ./arpa images
fetch` (or, before the upload, with `ARPA_IMAGES_URL` at a local
`python3 -m http.server` in the release directory).

## What each cage needs

* **imp** — Open SIMH's H316 (`open-simh`, ref 87eb7d5) with
  `patches/h316-udp.patch` (UDP errors not fatal; the IMP repeats its ready
  line), `h316-eom.patch` (end of message with the last word, except for a
  message of exactly 32 bits — see below), `h316-status.patch` (the
  interfaces' state in a file, for `arpa status`), `h316-idle.patch` (the
  IMP sleeps in its background loop: below), `h316-down.patch` (its ready
  line drops toward its hosts when it stops, so they see it restart).  The IMP program and its
  generic configuration (`impcode.simh`, `impconfig.simh`, from
  github.com/obsolescence/arpanet) are still taken from the tenex-zoo
  checkout's `net/`; they should move into this cage.  The three deposits
  into the IMP program are written, with their reasons, into each
  `run/gen/impN.simh`.
  **Spare time**: the IMP program has no wait instruction; when it has
  nothing to do it runs round its background loop.  By default an IMP
  idles there (`set cpu idle=03360`, `h316-idle.patch`): it sleeps until
  its next clock interrupt or the next message on a line or host interface,
  and runs at a fixed 15 million instructions a second tied to the wall
  clock (`dep cpu idleips`), about 1% of a core idle instead of the 25-30%
  of tenex-zoo's `set throttle 15%`.  In network.local.json:

      "settings": {"imp": {"idle": false}}            # throttle instead ("throttle": "15%")
      "settings": {"imp": {"ips": 5000000}}           # the idling IMP's speed

  An H316 built before the patch rejects the idle lines and stays at 15%
  (`arpa build open-simh` rebuilds it, then restart the IMPs).
* **tenex** — a tenex-zoo checkout (`run/ext/tenex-zoo`, at b2f1202 plus
  `patches/tenex-zoo.diff`), its own `setup.sh` for its submodules and
  tools, and the KA10 simulator (`ka10-simh`, aap's `fable/imp` at 5bd68975
  plus `patches/0001-0010`: the four KL10 commits, which also give
  `pdp10-ki` and `pdp10-kl`, the IMP interface's and the KA10's fixes; "The
  patches").  The packs live in the checkout
  (`system-c/media`, `sri-ai/media`).
* **tops-20** — `pdp10-kl` (same tree) and the RP06: `arpa images fetch
  utah-20` (the release's, nothing else needed), or an install of your own
  from **DEC's files, which you supply** (they are not in this
  repository): the TOPS-20AN V4 installation tape `BB-5254D-BM.tap` and
  the front-end loaders `mtboot.exb` and `boot.exb`
  (`cages/tops-20/files/tapes-README.md` has sizes and MD5s; Richard
  Cornwell's TOPS-20 V4 kit and bitsavers have them).  Tell arpa where
  they are in `network.local.json`:

      "settings": {"tops-20": {"tape": "/path/BB-5254D-BM.tap",
                               "mtboot": "/path/mtboot.exb", "boot": "/path/boot.exb"}}

  and `arpa install utah-20` (80 s).
* **elf** — `pdp11` from the same Open SIMH tree with `patches/pdp11-ii.patch`
  (the ISI/ANTS IMP interface), Rhialto's `macro11`, the ELF sources
  (github.com/pdp11/elf-operating-system); `cages/elf/build.sh` builds it
  (also without arpa), `run-standalone.sh` runs it without a network,
  `seed/` has a prebuilt image; `cages/elf/README.md` tells the rest.
  On its console, `CO` `BBN-TENEX`⏎ connects, control-@ returns to ELF's
  `#`, `CL` closes; RETURN ends a line (ELF sends CR LF while connected,
  `elf-src.diff` edit 3).
* **linux** — linux-ncp (`f76665b` + `patches/linux-ncp.patch`, the TENEX
  work's changes, + `linux-ncp-ready.patch` + `linux-ncp-stale.patch`).
* **its** — `pdp10-ka` (the same ka10-simh tree: `set cpu its`, the MIT IMP
  interface in NCP mode) and the packs: `arpa images fetch mit-dms mit-ai
  mit-ml` (the release's: the ITS systems of **Oscar Vermeulen's ARPANET
  reconstruction**, installed and patched as below), or your own install
  from his files: a clone of github.com/obsolescence/arpanet, its
  `mini/host70`, `host134`, `host198` (each a `mini-run`, `dskdmp.rim` and
  four RP03 packs, 330 MB).  Tell arpa where `mini/` is, in
  network.local.json:

      "settings": {"its": {"mini": "/path/to/arpanet/mini"}}

  `arpa install mit-ai` copies the packs into `run/nodes/mit-ai/media`
  (copy-on-write where possible); the cage turns mini-run into its own
  do-file at each start and halts ITS with `:LOCK` `5KILL` (cages/its/cage.py
  says what and why).  The host address is assembled into ITS (IMPUS): the
  description must match it.  Install also boots the fresh packs once, by
  themselves, to patch the user TELNET (SYS;TS TELNET, with DDT: two
  minutes; `"settings": {"its": {"patch_telnet": false}}` skips it), see
  "From an ITS".

* **waits** — `pdp10-ka` (the same tree, with `patches/0005-0007`: the
  WAITS IMP interface) and the packs (SU-AI is on by default since
  December 2026; `examples/no-su-ai.json` turns it off): `arpa build`,
  `arpa images fetch su-ai` (the release's: the WAITS image of Oscar's reconstruction with
  `[NET,SYS]` from SAILDART restored).  Or your own install: Lars
  Brinkhoff's pdp10-its-disassembler (`dart`, `cat36`: source
  `pdp10-its-disassembler`, built by `arpa build`) and the WAITS image of
  Oscar's reconstruction (`mini/host11.sh` names the archive; the packs
  `SYS000-002.ckd` and `SYSTEM.DMP.K17`); WAITS's network servers, which
  the packs lack, are in the repository (`cages/waits/saildart`, from
  SAILDART; sizes, hashes and the URL rule: `cages/waits/files-README.md`).
  In network.local.json:

      "settings": {"waits": {"dir": "/path/to/waits"}}

  then `arpa install su-ai` (copies the packs, restores `[NET,SYS]` with
  WAITS's DART, two minutes).  WAITS cannot idle in the simulator and
  always runs throttled (about 3% of a core); it has no shutdown command,
  so `arpa down` logs out the console and waits for the disks to go quiet.

* **v6** — `pdp11` from the same Open SIMH tree, with `patches/pdp11-int64.patch`
  (64 interrupts per BR level: simh's own change, b7253dfa) and
  `patches/pdp11-imp.patch` (John D. Bruner's ACC LH-DH/11, Oscar
  Vermeulen's fixes); ELF runs on the same binary.  The disk: `arpa images
  fetch illinois` (Oscar Vermeulen's `release/v6-disks.zip` from
  github.com/obsolescence/ncp-unix-v6 at commit 5c90f3a, member
  `v6-illinois.dsk`, both checked by SHA-256; every V6 node gets a copy with
  its own name and host table written on it).  There is no install from
  scratch.  `cages/v6/README.md`.

* **ncc** — the IMPs' H316 (`open-simh`) with `patches/h316-ncc.patch`
  (the NCC's lamp panel and log Teletype, disabled unless a configuration
  enables them) and `h316-idle-rtc.patch`; nothing to install: NCC 52 is
  in the cage (`ncc52.simh`, extracted by Oscar Vermeulen from BBN's
  listing in Dave Walden's archive), its configuration is written at each
  start.  Python 3 for the converter.  The optional panel window
  (`cages/ncc/panel.sh`) needs Python's tkinter.  `cages/ncc/README.md`.

* **multics** — DPS8M R3.1.0 (`dps8m`, gitlab.com/dps8m/dps8m, fetched and
  built when MIT-MULTICS is on, as it is by default; it needs libuv's
  development files, which `arpa build` checks for first: without them it
  builds the rest and names the package), linux-ncp's ncpd (as for the Linux
  host), and a disk: `arpa images fetch mit-multics` (the release's, 88 MB;
  it then boots once by itself to change the image's throw-away passwords
  to yours, a minute or two), or the public **Multics MR12.8 QuickStart**,
  which `arpa install mit-multics` fetches (144 MB, SHA-256 checked; or
  `"settings": {"multics": {"quickstart": "/path/QuickStart_MR12.8.zip"}}`)
  and sets up: the QuickStart's own `site_setup.sh`, then visitors as
  anonymous users of project Guest and the public passwords (Repair's
  `repair`) replaced by the owner's (`settings.multics.admin_password`, or
  random ones in `run/nodes/mit-multics/passwords`).  About 7 minutes.

`arpa build` clones from the URLs in `network.json`.  On a machine that has
local copies, an overlay can point each source at one (`"sources":
{"tenex-zoo": {"mirror": "/path/to/clone"}}`, and for tenex-zoo's submodules
`"settings": {"tenex": {"submodule-mirrors": {"tenex": "/path", ...}}}`).

## The patches

| Patch | For | What |
|---|---|---|
| `tenex-zoo.diff` | tenex-zoo (upstream candidate) | run.sh takes `DCPORT`, `IMPLINK`, `HOSTS`, `PDP10KA` (`PDP10KI` for SUMEX) from the environment; mkmedia/mktape use `HOSTS`; setup.sh skips building its own simulators when `PDP10KA`/`H316` are given; the fixed `net/h316-eom.patch` and its README text.  All backwards compatible. |
| `h316-eom.patch` | the H316 | as tenex-zoo's, fixed: a message of exactly two words (a leader only, as the NOPs of ELF and ncpd) gets its end of message in the following empty transfer, because the IMP reads the leader in one two-word transfer and takes an end right after it as "less than 32 bits" (error in leader, `HISHRT`); before the fix every NOP of ELF and of ncpd was answered with an error. |
| `h316-status.patch` | the H316 | `H316_STATUS=file`: host and modem interfaces' state, four times a simulated second |
| `h316-udp.patch` | the H316 | tenex-zoo's, unchanged |
| `h316-idle.patch` | the H316 (upstream candidate) | `SET CPU IDLE=addr` and register `IDLEIPS`: at that address of the IMP program's background loop, once round it since the last interrupt and nothing pending, the simulator sleeps (select on the UDP sockets) until the next RTC update the program can notice or a message, and counts the time as instructions at the fixed rate IDLEIPS, which the RTC then also uses; a busy CPU is held to that rate too |
| `pdp11-ii.patch` | the PDP-11 | ELF's IMP interface (findings 27); byte for byte the `pdp11-ii.patch` of Oscar Vermeulen's V6 release |
| `h316-ncc.patch` | the H316 | Oscar Vermeulen's NCC devices (github.com/obsolescence/BBN-NCC): the NCC's lamp panel at 030/031 (switches, 32 lamps, alarm; its state in `NCC_PANEL_STATUS`) and its log Teletype TTY1 at 010 (telnet viewers, `SET TTY1 COPY=file`), the TTY interrupt shared with the console; both disabled by default, so an IMP is unchanged |
| `h316-idle-rtc.patch` | the H316 | with `SET CPU IDLE` the RTC leaves simh's calibrated timer: at the NCC's RTC interval (312 updates a second, slower than the host's tick) simh made it its calibrated timer, never calibrated in idle mode, and simulated time ran backwards at the first CLKON.  The IMPs' (1562 a second) never were; their CPU is unchanged |
| `0001`-`0004` | ka10-simh | the TOPS-20 work's KL10 fixes and the AN20 (findings 28) |
| `0005` | ka10-simh (all PDP-10 hosts) | IMP device in NCP mode: only the device unit reads messages from the IMP; before, the Ethernet unit, started by the first send, polled as well and read a new message over the one the host was still reading (WAITS lost 70 of 256 at boot).  `arpa test` with TENEX, ITS, TOPS-20, ELF and Linux passes with it as without |
| `0006`, `0007` | ka10-simh | the WAITS IMP interface as IMPSER drives it (interrupt channels, the STRIN/CLRWT handshake, host ready), and host ready repeated each second so a restarted IMP learns that WAITS is up; both build for the KS10 too |
| `0008` | ka10-simh | JSA, ORCBM and DFN can be restarted after a fault on their store: a JSA into a fresh copy-on-write page (TENEX BASIC's run-time package) went on at the wrong place with the AC lost (findings in the commit message) |
| `0009` | ka10-simh | the MIT interface sets its IMP error flag when the IMP's ready line drops (the BBN interface already remembered it): ITS takes the IMP for crashed and brings its interface up again by itself.  Before, an ITS that stayed up while its IMP was restarted never came back on the net (it went on waiting for RFNMs of the old IMP) |
| `0010` | ka10-simh | the host's ready line drops when the simulator lets go of its IMP interface (QUIT, DETACH), so the IMP and `arpa status` see a host that has left (an external host: README, "A real machine as a host"); and `udp_send` (`H316/h316_udp.c`) writes a packet in one piece when the simulation is not running: TMXR made a one-byte datagram of every byte then and recursed until the simulator crashed |
| `0011` | ka10-simh | the program counter is linked as `kx10_pc`: in the PiDP-10 panel build the termcap library's global `PC` (a char) shared the simulator's, and every stop at the console zeroed the PC's low byte (TENEX died at the first STOP and CONTINUE on a real panel) |
| `0012` | ka10-simh | an idle sleep never outlasts the clock's tick: about one cold boot in ten took its idle rate from the clock's first ticks and then slept seconds per tick, for good while the system idled (a deaf, crawling ITS with a full IMP socket) |
| `0013` | ka10-simh | the NCP link is read at every clock tick, and a reset restarts the poll |
| `0014` | ka10-simh (UTAH-10 with the display) | the Evans & Sutherland LDS-1 display processor as device 130: `PDP10/lds1.c`, aap's behavioural model of the LDS-1 (after the E&S reference manual of Nov 1970), with BBN's page map as TENEX 1.28's DISPLA drives it; `PDP10/ka10_lds1.c`, the bus side (CONO, CONI, DATAO, the priority interrupt, the scope as a window or, with `set lds1 scope=FILE`, as text); the display's own clock stops while the display is stopped, so that the simulator idles.  Only in the KA10 simulator; disabled unless enabled (the Type 340 is device 130 too): only UTAH-10 with `"display": "lds1"` enables it |
| `0015` | ka10-simh (UTAH-10 with the display) | BBN's 1 ms clock, device 20 (`OAP`, `PDP10/ka10_bbnclk.c`), made from 1.28's own use of it (`sched.mac`: "OTHER PROCESSOR, REALLY 1MS CLOCK"; PIAPR and APCLK1): a tick flag in CONI bit 28, CONO bit 28 clears it, bit 29 turns the clock off and on; on the APR channel.  `DEPOSIT OAP BATCH n` serves n ticks at a time so that the simulator can idle.  Disabled unless enabled.  With 0014 and 0015 and the devices disabled (every system but UTAH-10 with the display) the simulators behave as before: `arpa test` on BBN-TENEX and UTAH-10 as before, an idle UTAH-10 3.3 % of a core with and without them |
| `h316-down.patch` | the H316 | the IMP's ready line drops toward its hosts when the IMP lets go of a host interface (QUIT, a restart), so a host sees its IMP restart (with 0009 for ITS); the same `udp_send` change as in 0010 |
| `pdp11-int64.patch` | the PDP-11 | 64 interrupts per BR level instead of 32 (`int_req` as `t_int_reqs`): simh's own change (github.com/simh/simh b7253dfa, Mark Pizzolato), as Oscar Vermeulen ported it onto 87eb7d5e; the ACC LH-DH/11 takes bits 32 and 33 of BR5.  ELF's checks pass with it as without |
| `pdp11-imp.patch` | the PDP-11 | the ACC LH-DH/11 IMP interface (device IMP, disabled unless enabled) for Unix V6 with the Illinois/NOSC NCP (cages/v6): John D. Bruner's `pdp11_imp.c` (github.com/jdbruner/simh, branch `ncp`, 8df4f68c; MIT licence) with Oscar Vermeulen's fixes from github.com/obsolescence/ncp-unix-v6: the IMP's ready line polled while the host waits for it, the interface's byte swap of every 16-bit word, a message in several UDP datagrams taken whole.  Bruner's device test (`cages/v6/pdp11_imp_test.ini`, 8 checks) passes: `arpa test --pdp11-imp`, offline |
| `linux-ncp-dont-loop.patch` | linux-ncp | ncp-telnet does not answer a DONT that comes within 2 s of its own WONT for the option: Unix V6's TELNET server refuses every option command, a WONT with a DONT, and since `linux-ncp-telnet.patch` the two refused SUPPRESS-GO-AHEAD to each other while the V6 stopped echoing (a session hung after a few characters).  TENEX's DONT BINARY is still answered |
| `linux-ncp-icp8.patch` | linux-ncp | ncpd starts an ICP's socket group at a multiple of 8: V6's FTP server takes the user's data socket as `(U+2 & ~7) + 4`, RFC 354's U+4 only then (Oscar Vermeulen's finding, his log section 17); before, `arpa ftp illinois` had its data connections refused |
| `linux-ncp.patch` | linux-ncp | the Linux-host work's changes (branch `tenex`, 2cf13ca) |
| `its-telnet-ncp.patch` | ITS (PDP-10/its, upstream candidate) | SYSNET;TELNET: over NCP read only the bytes that are there; before, TELNET's SIOT for 800 bytes with the "don't hang" bit, which only ITS's TCP honours, hung until 800 bytes had come, so `:NCPTN` showed nothing.  Not assembled here; cages/its applies the same change as a binary patch to SYS;TS TELNET. |
| `h316-repeat.patch` | the H316 | the ready line's once-a-second repeat to a host only between messages: sent between two packets of a message, its flag-only datagram (end of message) cut the message there, and the host filled the rest from an old buffer (a big FTP transfer lost about one packet in a hundred messages) |
| `linux-ncp-quote.patch` | linux-ncp | ncp-ftp: a name in double quotes may have blanks (ITS's `"NTS;MIDAS X50"`) |
| `linux-ncp-36.patch` | linux-ncp | ncpd sends the five octets of an odd last 36-bit word (a `STOR` of an odd number of words hung); ncp-ftp sends 954 octets a message instead of 198 |
| `its-ftps-ncp.patch` | ITS (PDP-10/its, upstream candidate) | SYSNET;FTPS over NCP: started by NETRFC it listened on the wrong socket (516 octal), and its data connections went to net 2 (`TLZ A,777000` on ITS 1652's host numbers).  cages/its applies the same as a binary patch to SYSBIN;FTPS BIN (doc/its-build.md). |
| `linux-ncp-ready.patch` | linux-ncp | ncpd takes the IMP's ready line also from a datagram that carries nothing else.  Needed with the fixed eom patch: before, the IMP's error replies to ncpd's NOPs were what told ncpd that the IMP was up. |
| `linux-ncp-rfnm.patch` | linux-ncp | ncpd forgets the RFNMs it waits for when its IMP comes up again, and counts one that did not come in time as lost: before, a host with four RFNMs lost (the IMP restarted in the middle of an FTP) got every later message only after the RFNM timeout, about 30 s each (an FTP of 32 bytes a second until ncpd was restarted) |
| `linux-ncp-telnet.patch` | linux-ncp | ncp-telnet answers `IAC DONT x` with WONT (and `WONT BINARY` with DONT): TENEX 1.34 sends DONT BINARY when a program (TECO, EMACS) takes its terminal out of binary mode and waits for the answer; before, that job hung for ever, ^C too.  New option `-z`: Return as CR NUL instead of CR LF (`arpa telnet`: above) |
| `linux-ncp-stale.patch` | linux-ncp | ncpd closes a connection whose applications have all gone (it probes their sockets every 5 s), so the remote learns of it; a link the remote gives for a new connection drops an older connection on that link (one the remote has forgotten, after its NCP was restarted), and the send-link lookup passes over closing connections; ncp-telnet's reader and writer end with their parent.  Before, an abandoned TELNET session stayed open at both ends, and after a restart of the remote ncpd a new connection on the same link never got its allocation ("Timeout sending data": the lost input of PR #1's review) |
