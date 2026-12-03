# For Oscar: the MIT segment with arpanet-zoo

This is for running your ITS hosts (MIT-DMS, MIT-AI, MIT-ML from
`obsolescence/arpanet`, `mini/host70`, `host134`, `host198`) as **your own
segment** of a joint ARPANET with arpanet-zoo, the network that aap runs
(BBN-TENEX, SRI-AI, UTAH-20, ELF and a Linux NCP host).  Your IMP 6 is
joined to our backbone by the two modem lines it had in 1972-73: to IMP 12
(ILLINOIS) and to IMP 31 (CCA).  Each of us runs and administers only his
own machines; the other side is known from a small JSON file that each
exports for the other.

Everything here was tried on one computer with two separate runtimes (aap's
segment and the MIT segment, different port offsets), not yet between two
sites.  What works and what does not is at the end.

## What arpanet-zoo is, in three lines

A description of the network in JSON (`network.json`, overlays), one program
`arpa` (standard-library Python) that derives ports, IMP configurations and
host tables from it, builds the simulators, starts every node in a tmux
window of its own, halts each system the way its operators did, and judges
the state of each from evidence.  `arpa web` is the same in a browser.
README.md is the user's guide; doc/design.md says why things are as they
are; doc/cages.md how a kind of system (a *cage*) is driven.

## What you need

* Linux, Python 3 (nothing from pip), git, a C compiler, make, tmux,
  telnet, rsync; for the simulators libpcre2, libpng, zlib and SDL2 (with
  their -dev/-devel packages).
* arpanet-zoo itself: `git@github.com:aap/arpanet-zoo.git` (ask aap whether
  it is public yet, and whether this document's commit has been pushed).  Its build fetches from
  GitHub: `aap/ka10-simh` (the KA10 simulator with the ITS options and the
  MIT and BBN IMP interfaces), `open-simh/simh` (H316 for the IMPs) and
  `aap/tenex-zoo` (only for the IMP program files, `net/impcode.simh` and
  `net/impconfig.simh`, which are the same files as your `mini/`; you can
  point arpa at yours instead, below).
* Your ITS systems: the `mini/hostNN` directories of your repository as
  they are (`mini-run`, `dskdmp.rim`, the packs in `106/`, `134/`, `306/`).
  arpa never writes there: `arpa install` copies the packs into its own
  runtime directory (copy-on-write where the file system can) and every
  start runs on that copy.  Your `pdp10-ka` binary is **not** used: the
  ITS cage runs the KA10 simulator that arpa builds (aap's ka10-simh, which
  boots your packs; yours needs a Debian `libpcre.so.3` here).

## Setting it up

    git clone https://github.com/aap/arpanet-zoo
    cd arpanet-zoo

Your machine's own settings go into `network.local.json` (gitignored; it is
read with every configuration):

    {
      "portoffset": 30000,
      "machines": {"oscar": {"control": true, "address": "10.11.12.13"}},
      "settings": {
        "its": {"mini": "/home/oscar/arpanet/mini"},
        "imp": {"code": "/home/oscar/arpanet/mini"}
      }
    }

* `portoffset`: every port arpa uses is `class base + 100*k + n + offset`
  (n the IMP, k the host interface 0-3 or modem line 1-5; bases: modem
  11000, tty 12000, IMP host link 20000/21000, web 18000).  At offset 0
  IMP 6's modem lines would be UDP 11106 and 11206, exactly the ports your
  own `mini/` network uses; 30000 keeps clear of it (41106 ...) so that both
  can run at once.  Any offset works as long as the ports stay below 65536.
* `machines.oscar.address`: the IPv4 address under which **aap's machine
  reaches yours**, and from which your datagrams arrive there (see "UDP"
  below).  For a test on one machine, leave `machines` out.
* `settings.its.mini`: where your `mini/` is; host N is found in
  `mini/hostNN` (70, 134, 198).  Or per system:
  `"its": {"mit-ai": {"dir": "/path/to/host134"}}`.
* `settings.imp.code` (optional): take the IMP program from your `mini/`
  (`impcode.simh`, `impconfig.simh`) instead of cloning tenex-zoo for it.

Then choose the MIT segment as your configuration and build:

    ./arpa profiles               # the named configurations
    ./arpa use segment-mit        # examples/segment-mit.json + network.local.json
    ./arpa build                  # ka10-simh and open-simh (and tenex-zoo unless imp.code), a few minutes
    ./arpa install mit-dms mit-ai mit-ml     # copies your packs (seconds)
    ./arpa images fetch mit-multics   # MIT-MULTICS's ready disk (or: ./arpa install mit-multics, 7 minutes)
    ./arpa list                   # IMP 6, MIT-MULTICS, the three ITS, our IMPs 12 and 31 as placeholders

(`segment-mit-multics`, the profile you used for MIT-MULTICS, is an old
name of `segment-mit` now: MIT-MULTICS is on in `segment-mit.json` since
December 2026.  Nothing to do: `arpa use` and a runtime that has it
recorded take it.  Without libuv's headers `arpa build` builds the rest and
MIT-MULTICS stays "not installed", which holds up nothing.)

`examples/segment-mit.json` is the whole description of your segment: IMP 6
with MIT-MULTICS (host 0, cages/multics/README.md), MIT-DMS (host 1 = 70 = 106
octal), MIT-AI (host 2 = 134 = 206 octal), MIT-ML (host 3 = 198 = 306 octal),
the two joining lines `6-12` and `6-31`, and our IMPs 12 and 31 as
placeholders until our export is imported.  Change it if you like (e.g.
your HILTON hosts on IMP 62); it is yours.

## Exchanging the descriptions

**Over lines through bridges (the usual case now, next section) you need
not do anything**: after `arpa link add` and `arpa up` the other side's
hosts appear by themselves, within seconds of the line being through, and
follow when aap changes his (doc/design.md, "The shared view"):

    ./arpa link add azlink1:...   # the tokens aap sends you (below)
    ./arpa up all
    ./arpa peers                  # line 6-12: neighbour zoo, its description and how old it is; what you sent
    ./arpa list                   # aap's IMPs and hosts as [zoo] (and anybody behind him as [x via zoo])
    ./arpa status                 # his IMPs "seen" or "reachable" (from IMP 6's routing table)
    ./arpa telnet bbn-tenex       # by name (needs a Linux NCP host on your side: see below)

If a `peers/zoo.json` from an earlier hand exchange is still there, it wins
over what the line brings (`arpa peers` says "manual file wins"): delete it
to follow the line.  Your ITS keep their own host table (assembled into
SYSBIN;, see below), so nothing on your side needs reloading when aap adds
a host; `arpa status` says so.  On aap's side `arpa status` names his
TENEXes whose table is stale after your description changed, and he runs
`arpa hosts` (or `arpa hosts --all-stale`).  If you would rather not take
his description (or what he passes on of others): `arpa peers refuse 6-12`,
`arpa peers direct-only yes`.  This needs the new arpa on both sides; with
an older one on either side the line works as before and the descriptions
are exchanged by hand as follows.

**By hand** (lines without bridges, or an older arpa on one side).  Each
side exports what the other needs to know (the IMPs and hosts for the
host tables, and where its end of each joining line is: address and UDP
port), and imports the other side's export:

    ./arpa export > mit.json      # you: send this file to aap
    mkdir -p peers; cp zoo.json peers/zoo.json      # aap's export, which he sends you
    ./arpa list                   # our hosts appear as [zoo]; lines 6-12 and 6-31 "active", no longer "unjoined"

On aap's side the same with the profile `mit-foreign` (his IMP 6 becomes a
placeholder for yours and his lines 12-6 and 6-31 become the joining lines):

    cp mit.json peers/mit.json; ./arpa use mit-foreign

Do it again whenever one side's hosts or addresses change (a new host, a new
port offset, another address): export, send, copy, and on a TENEX side
`arpa hosts` loads the new host table into the running TENEXes.  arpa stops
with a message naming both files when the two descriptions clash (an IMP
number or host address claimed by both, the same UDP port on the same
address); nothing is silently resolved.

Running:

    ./arpa up all                 # IMP 6 first, then the three ITS (each boots in about 20 s)
    ./arpa status                 # states, with evidence; our IMPs "seen" when your IMP 6 hears them, the others
                                  # "reachable" when IMP 6's routing table has a path to them
    ./arpa telnet bbn-tenex       # needs a Linux NCP host in your segment (not in segment-mit.json: see below)
    ./arpa console mit-ai         # the ITS console (tmux; control-B d detaches)
    ./arpa tty mit-ai             # its TK10 line (telnet to the host's tty port)
    ./arpa down all               # ITS shut down properly, then IMP 6
    ./arpa web                    # http://127.0.0.1:(18000+offset)/

Nothing of the other side can be started, halted or opened from here
(`arpa up bbn-tenex` says it belongs to segment zoo); the page shows such
nodes with a NOT OURS mark.

## How the ITS cage runs your systems

(`cages/its/cage.py`.)

* **Start**: your `mini-run` is turned into `run/nodes/ID/its.do` at every
  start: the same devices and the same DSKDMP dialogue (`ITS`, or `L$2$NITS`
  for host 70, then `IMPUS=$G`), but the IMP link from the description
  (`at -u imp HOSTPORT:IMPADDR:IMPPORT`, `set imp ncp`, MIT interface), the
  packs from the runtime copy, the TK10 on the host's tty port at 9600 baud
  (mini-run's 300 baud is authentic and too slow to work with), the DPK and
  MTY lines not attached (one terminal port per host in our scheme), and
  **no `set throttle 35%`**: a percentage throttle calibrates itself while
  DSKDMP waits idle, ends up at about 450 000 instructions a second, and
  ITS then loses console input (the DSKDMP dialogue stopped after "I").
  `set cpu idle` keeps an idle ITS at a few per cent of a CPU.
* **The IMP side**: an ITS host's interface gets `set hiN convert` (the
  H316 converts between the 96-bit leaders your ITS NCP uses and the 32-bit
  leaders of IMP 3050), as in your `imp06.simh`.  The IMP configuration is
  generated: `run/gen/imp6.simh`.
* **Up**: "KA ITS 1652 IN OPERATION" on the console (it is printed with
  bells in it); the network "on" when IMP 6 sees the host's ready line.
  `arpa status` also checks the address: ITS prints `IMPUS=206` in the
  DSKDMP dialogue; if that is not the address in the description, it says
  ADDRESS MISMATCH.
* **Stop**: control-Z on the console (a DDT), `:LOCK`, `5KILL`, `Y`, an empty
  message (control-C), `Q`; ITS says SHUTDOWN COMPLETE and falls into DDT,
  then the simulator is left (control-\, `q`).  About 30 s with nobody
  logged in; **5 minutes when somebody is** (that is what 5KILL means: the
  users are warned and the system goes down then).
* **The address is assembled in.**  IMPUS (106, 206, 306 octal) is a
  symbol of the ITS build; moving a host to another address means another
  ITS build.  The description has to follow ITS, not the other way round.

## What ITS knows about our hosts

ITS's host table is on its disks (SYSBIN; HOSTS3, compiled from the
SYSHST; host table source), not generated by arpa.  The table on these packs
knows none of our hosts: in ITS's TELNET the name completion rejects
"BBN-TENEX", "MIT-ML" alike.  Numbers work: they are octal (`361` is
BBN-TENEX, 241; `102` SRI-AI; `304` UTAH-20; `261` LINUX).  For names, the
host table would have to be rebuilt on ITS (H3MAKE from a SYSHST; source
with our entries) - not attempted.

The other direction is fine: every system of ours gets a host table
generated from the description, and your hosts are in it after the import
(TENEX `TELNET` `MIT-AI`, TOPS-20 likewise, ELF, the Linux host).

## UDP between the two sites

Only the two joining modem lines cross between the sites.  Each line is a
pair of UDP sockets: your IMP 6 binds its end and sends to ours, our IMP
binds its end and sends to yours.  simh `connect()`s each socket to the far
end, so a datagram is only accepted when it comes **from exactly the
address and port** in the other side's export.  The ports are in the
exports (`border`: `{"imps": [ours, theirs], "address", "port"}`); with
aap's offset 400 and yours 30000 they would be:

| Line | aap's end (his machine) | your end (your machine) |
|---|---|---|
| 12-6 | IMP 12 mi2, UDP 11612 | IMP 6 mi1, UDP 41106 |
| 6-31 | IMP 31 mi1, UDP 11531 | IMP 6 mi2, UDP 41206 |

So: UDP from your address, port 41106, to his address, port 11612, and the
reverse; likewise 41206 <-> 11531.  Both directions must arrive; your
firewall must let in UDP 41106 and 41206 from his address.  `arpa probe`
checks the UDP paths only between machines of one segment (it binds both
ends); between two sites, run `arpa up` on both and look at `arpa status`:
the joining line is "up" when your end receives.

### When neither of us can open ports: through a rendezvous server

Between two homes behind NAT the above rarely holds (the source port of
your datagrams is rewritten, his reply has nowhere to go), and aap is often
on a wifi he does not control.  So arpa can join a line through **line
bridges** (README.md, "Joining lines when you cannot open ports";
doc/design.md, "Joining lines through NAT"): each IMP talks to a small
bridge process on loopback; the two bridges meet through a **rendezvous
server** on a machine with a fixed public address (aap runs it on a small
VPS) and then send to each other directly (UDP hole punching).  The
server only introduces; the IMP traffic goes from your machine to his,
unless you both allow its relay and punching fails.  Every datagram carries
an HMAC with the line's secret, so nobody else (the server included) can
put anything into your IMP 6.  Nothing to install: it is part of `arpa`.

aap, once per line (VPS = the server's name, which he tells you):

    ./arpa link new 12-6 --rendezvous VPS:4004 --relay
    ./arpa link new 6-31 --rendezvous VPS:4004 --relay

Each prints one line `arpa link add azlink1:...`, which he sends you (by
mail or chat: it contains the line's secret, so not in public).  You:

    ./arpa link add azlink1:....        # the one for 12-6
    ./arpa link add azlink1:....        # the one for 6-31
    ./arpa link show                    # the two links, kept in links.local.json (gitignored)
    ./arpa link test --server VPS:4004  # is the server there; your public address; what kind of NAT you have

Then `./arpa up all` (no exports needed: the bridges carry the
descriptions, "Exchanging the descriptions" above), and `./arpa status`:

    line 6-12    up        IMP 6 mi1: receiving (78 words in 5 s); our end receives from segment zoo
         bridge IMP 6 line-6-12-3f1a (rendezvous VPS:4004, relay allowed): direct: to 198.51.100.7:58474 (public candidate) [...]

`direct` is what we want; `relayed` means that all traffic of that line
goes through aap's server (it says so, with the server's name);
`punching` / `waiting for peer` that the other end is not there yet or
cannot be reached; `dead` that the bridge is not running (`./arpa up imp6`
starts it again without touching the IMP).  `./arpa link test 6-12` (with
your IMP 6 down, and aap's side up or running the same test) tries the
whole rendezvous without any IMP and says whether we reached each other
directly.  No port needs to be opened on your router, and nothing in
`machines.*.address` matters for these lines.  If one of us *can* open a
UDP port, no server is needed: that side runs `arpa link new 12-6 --listen
PORT`, the other `arpa link add TOKEN --connect=ADDRESS:PORT`.

What does not work over IPv4: both of us behind symmetric NAT (`arpa link
test` says "SYMMETRIC NAT") without the relay, and one symmetric NAT with
an ordinary home router likewise.  The wifi aap tested from (Nov 2026)
*is* such a NAT.  Over **IPv6** that does not matter (next section).

### Over IPv6 (when IPv4 punching fails)

IPv6 has no NAT: your router passes your machine's own address and port
unchanged and only keeps a stateful firewall (replies only), which both
of us sending at the same time opens.  The bridges do it by themselves
when both machines have IPv6; nothing to configure beyond giving the
server's IPv6 address (its name has no AAAA record).  Below VPS is the
server's name, VPS6 its IPv6 address, both from aap.

1. **Have you IPv6?**

       ip -6 addr | grep 'scope global'      # macOS/BSD: ifconfig | grep inet6

   One line or more with an address that does not start with `fe80` or
   `fd`/`fc` (those are local only): yes.  (`temporary` ones are privacy
   addresses; fine.)

2. **Both of us**, with your IMP 6 down:

       ./arpa link test --server VPS:4004 --server '[VPS6]:4004'

   It reports per family.  What we want for IPv6: `ANSWERS`, "address NOT
   translated", "ports preserved"; "a datagram from a server port we
   never sent to was dropped" is normal (your router's firewall; the
   punching opens it); "GOT IN" means no firewall at all, also fine.

3. **aap** makes the line with both server addresses (instead of the
   tokens of the IPv4 section; `arpa link forget ID` the old one first):

       ./arpa link new 12-6 --rendezvous VPS:4004 --rendezvous '[VPS6]:4004'

   and sends you the `arpa link add azlink1:...` line.  **You**:

       ./arpa link add azlink1:...
       ./arpa link test 6-12        # at the same time as aap's ./arpa link test 12-6 (or his IMP 12 running)

   It lists the candidates of the other end it tried, which answered, and
   ends with `RESULT: ... DIRECTLY over IPv6`.  Then `arpa up all`;
   `arpa status` says `direct: over IPv6 to [2001:db8:...]:...`, the page
   `UP, IPv6` on the line.

**If it does not work**:

* "no global IPv6 address" or "no IPv6 route": your network gives no
  IPv6; then only IPv4 (and its relay) is left.  `RESULT: NO COMMON
  ADDRESS FAMILY` says the same when one of us has only IPv6 and the
  other only IPv4.
* IPv6 server `NO ANSWER` although you have addresses: something drops
  even the replies: the router's IPv6 firewall set to "block all" or
  "high" (look for "IPv6 firewall" / "allow incoming IPv6 for a device"
  in its pages), or a firewall on your machine that does more than pass
  established UDP (most desktop defaults pass it).
* the server answers, but the line test says the IPv6 candidates were
  tried and none answered: one of the two routers drops our punching
  too.  Allowing UDP in to your machine's IPv6 address on the line's
  port in the router (`arpa link show` names it; 16000 + 100*line +
  IMP + your offset) fixes it; then even `--listen` works without any
  server: you `./arpa link new 6-12 --listen PORT`, aap `arpa link add
  TOKEN --connect='[YOUR-IPV6-ADDRESS]:PORT'`.
* `conflict`: the server saw two bridges register as the same end of
  the line (both of us think we have the higher - or the lower - IMP
  number of it): check `arpa link show` on both sides; side 0 is IMP 6.

Over IPv6 aap and the server see your machine's real IPv6 address (no
NAT hides it); with privacy addresses one that changes daily.  The line's
traffic is authenticated as before, not encrypted.

The host links (ITS to IMP 6) and the terminal ports stay on your machine.

## Your IMP front panel: `GET /api/imp/N`

`arpa web` serves the state of each IMP for a panel, from the IMP's status
file (the H316 writes it four times a simulated second; patch
`patches/h316-status.patch`).  No token is needed for it.

    curl http://127.0.0.1:48000/api/imp/6        # 18000 + your offset 30000

    {"imp": 6, "id": "imp6", "name": "IMP 6", "site": "MIT", "config": "active",
     "running": true, "pid": 24397, "ready": true,   ready: running and the file fresh (< 20 s)
     "status_file": "...", "status_age": 0.8, "time": 1795974000,
     "hosts":  [{"interface": "hi3", "host_index": 2, "host": "MIT-AI", "host_id": "mit-ai",
                 "host_config": "active", "number": 134, "enabled": true, "attached": true,
                 "ready": true, "rx": 259, "tx": 266, "rx_rate": 0.0, "tx_rate": 0.5,
                 "unit": "messages"}, ... four: host index 0-3 = hi1-hi4],
     "modems": [{"interface": "mi1", "line": 1, "peer": 12, "peer_line": 2, "config": "active",
                 "enabled": true, "attached": true, "receiving": true,
                 "rx": 2120, "tx": 2121, "rx_rate": 16.0, "tx_rate": 16.0,
                 "unit": "words"}, ... five],
     "routes": {"2": 1, "4": 1, "5": 2, "6": 0, "12": 1, "31": 2, "34": 1, "49": 2}}

* `hosts[k].ready`: the host's ready line as the IMP sees it (a host lamp);
  `rx`/`tx`: messages; `rx_rate`/`tx_rate` per second (activity lamps).
* `modems[k].receiving`: the line's receive counter grew since the previous
  sample (a line lamp); `rx`/`tx` in words; `peer` the IMP at the far end.
* `routes`: the IMP's own routing table (IMP 3050's RUT at 165, read from
  memory by the status patch): for every IMP it can reach, the modem line of
  its best path (0 = itself).  An IMP that is missing is down or
  unreachable.  Null with an H316 built before this round.
* `GET /api/imp` gives all IMPs at once (`{"imps": [...]}`).

The server binds 127.0.0.1; for a panel on another computer start it with
`arpa web --bind 0.0.0.0` (it then warns: anybody who reaches the port can
see the consoles, and with the page's token type on them; there is no
password - keep it on a trusted network).

## Things you will want to know

* **Status reports of the IMPs.**  IMP 3050 sends its reports to host 0 of
  IMP 5 (the NCC) while IMP 5 is up; that is aap's IMP here (a transit IMP
  without a host 0), so they are dropped.  If your segment ran an NCC host
  on IMP 5 host 0, it would get the reports of all IMPs.  arpa's IMPs get
  three deposits (written with reasons into `run/gen/impN.simh`): HOST34
  per IMP (`177774` = 3 modems/4 hosts for IMP 6), the report destination
  for when IMP 5 is down (3623), and **6512 NOP**, which makes the IMP hand
  on a priority message that overtook a regular one (TENEX sends its NCP
  control messages as priority; without it RFCs and CLSs from TENEX were
  lost at the destination IMP).  Your `mini/` IMPs do not have that one: if
  you ever put TENEX hosts behind your own IMPs, add `dep 6512 101000`.
* **Routing** converges in 15-30 s after the IMPs start (8 IMPs in a chain
  here: about 29 s from `arpa up` of all IMPs to every IMP reaching every
  other; 16 s for the two lines of a joining segment).  `arpa test` waits
  for it by reading the routing tables, it does not sleep.
* **No Linux NCP host in segment-mit.json.**  If you want `arpa telnet`
  on your side, add a host with `"cage": "linux"` on a free address of
  yours (it needs linux-ncp built: `sources.linux-ncp` from network.json).
* **ITS as an NCP *user* does not work yet** (see below).

## What was tested, and what was not

On one machine (aap's laptop), aap's segment at port offset 600 and the MIT
segment at 800, both started by their own `arpa` (exports exchanged, as
above):

* the conflict check: with the MIT segment at offset 606 aap's side refused
  the import ("UDP 11712, 11812 are used by both");
* routing over both segments (aap's IMPs reach each other through your
  IMP 6 again, 16 s after the lines came up), IMP 6 and its hosts "seen";
* BBN-TENEX's `TELNET` to `MIT-AI` by name, `:LOGIN`, `:USERS`, `:LOGOUT`;
  the Linux host (`arpa telnet mit-dms`) likewise;
* `arpa test --multi` on aap's side (the foreign-segment checks: states,
  admin refused with exit 2 and HTTP 403, TENEX and Linux TELNET to all three
  ITS).

The shared view (Nov 30, 2026, three segments on one machine, joined
through bridges and a local rendezvous server, no ITS): each side listed
the other's IMPs and hosts within a second or two of the line being
through, a planned host added on one side appeared on the other within a
few seconds, `arpa peers refuse` / `accept` took them away and back at
once, restarting either side's IMP with its stored view deleted brought it
back in about 5 s, TENEX TELNET and FTP by name both ways after `arpa
hosts --all-stale`; with three in a row the far segment's IMP and host
showed as "via" the middle one, `reachable` from the routing table (16 s
after start), `no route` 13 s after the middle-to-far line was cut and
reachable again 15 s after it came back; `arpa ping` to the far Linux host
answered; the far segment claiming our IMP 49 was refused here and shown
as a CONFLICT in the middle.  A bridge of the previous code on the other
end: the line works, no descriptions (by hand as before).

Not working: **ITS's user TELNET over NCP**.  The NCP program is `:NCPTN
HOST` (in SYS; `TS NCPTN` is a link to `TS TELNET`, which then speaks NCP;
plain `:TELNET` speaks TCP and waits for a SYN), numbers octal.  It says
"Trying... Open" to BBN-TENEX (361), UTAH-20 (304) and MIT-ML (306), but
shows nothing and the far side sees no login; on the wire (IMP 6 host
interface trace) BBN-TENEX's greeting does arrive at MIT-AI's interface,
and BBN-TENEX once logged "ILL FMT CTL MSG" from MIT-AI.  Whether that is
this ITS build, the KA10 IMP device in NCP mode as a user, or the leader
conversion, is open; you may know whether ITS-to-anything over NCP ever
worked in your set-up.

Not tried: two real sites; your `h316ov` IMPs joined to arpa's (they should
interoperate: same IMP program, same line protocol).
