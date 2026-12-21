# The historical networks: the ARPANET of 1973 and of 1975

`network.json` is an artistic mix: the backbone of 1972-73 with our systems
on it, some of them of 1975 or later.  Two more descriptions are the whole
network of a date, wired as it was, with our systems on their historical
addresses and everything we cannot run in place as history:

| Profile | File | Date | IMPs | Lines | Hosts |
|---|---|---|---|---|---|
| `arpanet-1973` | `networks/arpanet-1973.json` | the logical map of September 1973; hosts of RFC 597 (10 Dec 1973) | 42 (41 of the map and our IMP 49) | 46 (2 satellite) | 77 |
| `arpanet-1975` | `networks/arpanet-1975.json` | the logical map of 1 October 1975; hosts of RFC 597 and the TELNET surveys of 1974-75 | 60 | 69 (2 satellite) | 85 |

    arpa use arpanet-1975       # or arpanet-1973; arpa use single goes back
    arpa list                   # what runs; the dark rest: arpa list --all
    arpa graph                  # and the islands, when the live IMPs are not one network

They are separate configurations: nothing of `network.json`'s topology is
in them (they inherit only its `sources`, `settings`, `portoffset` and
`runtime`, so the pinned simulators and the runtime directory stay one).
`tools/historical.py` made them from the tables of arpanet_history
(`data/network.json`, `topology.txt`, `hosts-597.tsv`,
`telnet-surveys.tsv`, `imps.tsv`) and records every decision; run again,
it remakes them from scratch.

## Which dates, and why

**1973 rather than 1972.**  The default network's backbone, SRI (2) - LBL
(34) - UTAH (4) - ILLINOIS (12) - MIT (6) - CCA (31) - BBN (5), is the
September 1973 logical map's (which has SRI - LLL (21) - LBL where the zoo
has a direct SRI - LBL line).  LBL, CCA and MIT-44 are not on any map of
1972: in March 1972 SRI reaches UTAH through McClellan, MIT and BBN are
joined through the BBN TIP, and there is no LBL or CCA.  The host list
nearest to September 1973 is RFC 597 (10 Dec 1973, the NIC's list of
hosts with their computers, systems and service), and it gives exactly the
default's addresses: SRI-AI 66, UTAH-10 4, BBN's TENEXes 69 and 133,
MIT-MULTICS 6, MIT-DMS/AI/ML 70/134/198, SU-AI 11.  March 1972 has hosts too
(RFC 289's names of Dec 1971, RFC 330's machines), but on a map that has
none of the zoo's transit IMPs.  So the "1972/73" network is September 1973
(the profile could as well have been called 1972-73).

**October 1975**: the logical map of 1 October 1975 (BBN Report 4799 p.181,
as transcribed in arpanet_history), with RFC 597 brought up to date by the
TELNET surveys RFC 701, 702, 669, 679 and 703 (Aug 1974 - Jul 1975), the
latest name per address; the rules are those of the UI mock-ups
(wip/ui/fullnet, `hosts1975`): a host whose address no source after June
1975 lists is left out (except TIPs, which the server surveys never list),
and on an IMP number that belonged to another site before (13: CASE, then
GUNTER) only 1975 listings count.

## What is in a description

* **IMPs**: `number`, `site` (the map's name), `type` (`IMP`, `TIP` or
  `Pluribus`: what the site was; all of them are the same simulated H316
  with the IMP 3050 program here, no TIP terminal handler, no Pluribus),
  `place`, `geo` ([latitude, longitude], from arpanet_history's imps.tsv,
  for a geographic view), `pos` (the logical map, below), `map_name` for the
  four the map leaves unnumbered, `extra` for ours, `uncertain` (a list of
  what is a guess, with why).
* **Lines**: every line of the map, `satellite: true` for the two
  satellite circuits (AMES-I4 15 - HAWAII 36, SDAC 26 - NORSAR 41: here
  ordinary modem lines, no satellite delay), `extra: true` for ours.
* **Hosts** in three tiers (`tier` in `arpa list --json`; derived, not
  written in the file):
  * **runnable** (a cage): our systems on their historical addresses.
    `authenticity` says what each is beside the historical host there:
    `real` (that system, within about a year of the date), `earlier` /
    `later` (the same site's system of another date), `stand-in` (another
    system in its place), `extra` (no historical host there: ours only);
    `note` says it in words, `history` is the source's entry (name,
    computer, system, status, the RFC and line).  Runnable hosts are
    `active` (they run when their IMP runs) or `planned` (the private
    systems A and B of 1972).
  * **described** (`planned`, no cage yet): UTAH-10 (TENEX 1.28, could be
    built), SUMEX-AIM 1975 (tenex-zoo runs it, but without the network).
  * **historical** (`"state": "historical"`): everything else of the
    sources, with `history`; nothing to run.
* `history` (top level): the date, the map (id, title, source, the
  transcriber's note), the host sources, and `dropped`: every host of the
  sources that is left out, with why.
* `live`: which IMPs run (below).

### Our systems in each year

| Host | 1973 | 1975 |
|---|---|---|
| BBN-TENEX (System C, TENEX 1.34, Dec 1975) | 49/3 = 241, **extra**: IMP 49 is not on the 1973 map; ours, on IMP 5, as in network.json | 49/3 = 241, **real** (RFC 703: BBN-TENEX 241) |
| SRI-AI (TENEX 1.33.23, May 1975) | 2/1 = 66, later | 2/1 = 66, real |
| UTAH-20 (TOPS-20AN, 1980) | 4/3 = 196, extra (no host there) | 4/3, extra |
| ISI-SPEECH11 (ELF-I, ISI VOICE configuration, 1974; aliases `elf`, `elf-i`) | 22/0 = 22, real (uncertain) | 22/0, real (uncertain) |
| LINUX | 49/2 = 177, extra | 49/2, extra (a free port) |
| MIT-MULTICS (MR12.8 behind ncpd) | 6/0 = 6, later | 44/0 = 44, later |
| MIT-DMS, MIT-AI, MIT-ML (ITS of Oscar's reconstruction) | 6/1-3, later | 6/1-3, later |
| SU-AI (WAITS 6.17/K, Aug 1974) | 11/0 = 11, later | 11/0, earlier |
| BBN-TENEXA, BBN-TENEXB (TENEX 1.29 of 1972, private) | 5/1 = 69, 5/2 = 133, earlier, planned | 5/1, 5/2 (history: 197 and 49), earlier, planned |
| UTAH-10 | 4/0, described | 4/0, described |
| SUMEX-AIM | (no IMP 56 in 1973) | 56/0, described |
| BBN-NCC (NCC 52 of Nov 1971, cages/ncc; on where IMP 5 runs, examples/no-ncc.json turns it off) | 5/0 = 5, earlier (BBN-11X, RFC 597's "for #69, 12/73", left out) | 5/0, earlier (history: BBN-NCC, host 40, IMP 40/0; BBN-11X left out) |

The private systems of fable-run are turned on the same way as on the
default network, with a local overlay naming them (the one of
`fable-run/arpa-cage` works unchanged in both years: it names BBN-TENEXA and
BBN-TENEXB, which are on IMP 5 in both).  A profile of one's own in
`profiles.local.json`:

    "arpanet-1973-bbn": {"description": "1973 with BBN's systems A and B",
                         "standalone": true,
                         "overlays": ["networks/arpanet-1973.json",
                                      "/u/aap/fun/tenex/fable-run/arpa-cage/overlay.json"]}

## Where history does not fit, and what was done

Each is resolved with the least change; the decision is in the data
(`note`, `uncertain`, `history.dropped`) and here.

1. **Monitors that know their own address.**  TENEX's `LHOSTN` is assembled
   in: System C is host 241, SRI-AI 66, systems A and B 69 and 133; the ITS
   systems are 70, 134, 198.  They stay on those addresses in both years.
   Movable (the address comes from the environment or the IMP port):
   UTAH-20, MIT-MULTICS (ncpd), ELF, LINUX, SU-AI.
2. **BBN-TENEX in 1973.**  Host 241 needs IMP 49, which BBN installed in
   1974.  Kept as in network.json: IMP 49 (`extra`) on a line to IMP 5
   (`extra`), with BBN-TENEX and LINUX on it.  The alternative, System C on
   IMP 5 under a wrong `LHOSTN`, would need a monitor patch (not done).
3. **The name BBN-TENEX in 1973.**  RFC 597 calls host 69 (System A)
   BBN-TENEX; our BBN-TENEX is System C (and the name has been System C's
   since 1975).  Host 69 is called BBN-TENEXA here (its 1974-75 name, and the
   default network's), with `history.name` BBN-TENEX.  The node names (and
   so the disks in `run/nodes/`) stay those of the default network.
4. **Systems A and B in 1975** were hosts 197 (5/3) and 49 (49/0); their
   1972 monitors believe they are 69 and 133, so they stay on 5/1 and 5/2
   (both free in 1975: BBN-TENEX moved to 241, BBN-TENEXD to 114), with the
   historical address in `history.address`.  Host 49 (IMP 49 host 0) is
   left empty (it would also receive the IMPs' status reports, item 9).
5. **MIT-MULTICS** is listed twice in RFC 597 (IMP 6 "till 12/17/73", IMP
   44 "Server 12/17/73"): in September 1973 it is on IMP 6; in 1975 on IMP
   44 (RFC 703).  It moves with the year (ncpd takes any address).
6. **I4-TENEX** is listed twice in RFC 597 (15 and 79, "peripheral
   processor for #15"): one name cannot have two addresses; 15 keeps it,
   79 is dropped.
7. **Hosts on IMPs not on the map** (1973: BBN-NCC, NCC-TIP and BBN-1D on IMP
   40, RUTGERS-TIP 46, WPAFB-TIP 47; they are in the December list but the
   IMPs are not on the September map) are dropped.  RFC 597's hosts "to be
   scheduled later" are left out; those with a future date ("User 1/74")
   are in, with the status as the source gives it.
8. **IMP numbers.**  The 1974-77 maps print none.  arpanet_history keeps a
   site's number of the 1982 map (13 GUNTER, 45 MOFFETT, 53 EGLIN, 55
   ARGONNE, 56 SUMEX, 57 NSA, 58 NYU, 59 SCOTT: `uncertain`).  Four nodes
   have no number anywhere: PURDUE, SCRL, PENTAGON and the Pluribus SDAC-2;
   they got free numbers of ours, 38, 39, 54, 60 (made up; `map_name` keeps
   the map's name).  **45**: arpanet_history's imps.tsv calls 45 SCI (Palo
   Alto), RFC 703 lists host 45 SCI-TENEX, the map has a node MOFFETT that
   the 1982 map numbers 45; followed: the map (IMP 45 MOFFETT), with
   SCI-TENEX on it as RFC 703 says.
9. **Host 0 and the IMPs' status reports.**  The generated IMP configuration
   sends each IMP's status reports to host 0 of IMP 5 while IMP 5 runs (the
   IMP program's BBNIMP; in RFC 597 and 1975 the NCC was IMP 40 host 0,
   BBN-NCC; our BBN-NCC, NCC 52 of 1971, is host 0 of IMP 5, where the
   reports come: it takes BBN-11X's place there, and in 1975 BBN-NCC's name
   and history),
   else to host 0 of the lowest-numbered other IMP that runs.  Real host
   0s abound here: UCLA-NMC 1, SRI-ARC 2, UTAH-10 4, BBN-11X 5, MIT-MULTICS 6
   (1973), SU-AI 11, ISI-SPEECH11 22, MIT-MULTICS 44 (1975)...  A dark host 0
   costs nothing (the IMP finds the host dead and drops the report).  A
   running one gets the reports only when IMP 5 is not live and its IMP is
   among the two lowest live ones; `arpa gen` warns then (and `arpa test
   --historical` checks that the default and `-all` live sets avoid it:
   IMP 5 is live in all of them).  A segment without IMP 5 whose lowest IMP
   has a running host 0 should know it: MIT-MULTICS (ncpd) answers with
   ERRs and is fine; TENEX was held up 10 s per report once (the reason
   for the patch); WAITS and ELF are untested.
10. **Hosts per IMP, lines per IMP.**  Four host interfaces and five modem
    lines at most (HOST34: 5 lines + 2 hosts, 4 + 3, 3 + 4): history fits.
    The most lines: 4 (BBN 5 in 1973 with our line to 49, AMES-I4 15 in
    1975); IMP 6 has four hosts and three lines.  Each IMP could run all
    its lines and all its runnable hosts at once (checked).  Modem lines
    are numbered in the order of the file's lines, which is the map's.
11. **TIP ports.**  A TIP's terminal handler is its host 2 (here a
    historical host, `...-TIP`): no runnable host is on host 2 of a TIP.
12. **Host tables.**  Every table gets every host, historical ones too
    (they answer nothing, like a host that is down): 1975 is 92 names
    (with nicknames) in about 190 words; TENEX 1.34 takes 256 names in 384 words,
    1.33 (SRI-AI) 512 words; TOPS-20AN of 1980 was made for the much longer
    NIC table.  ELF takes names of at most 12 letters; all fit
    (ISI-SPEECH11 is 12).  WAITS and ITS have their tables built in.
13. **Names.**  Host names are the sources' (UCLA-CCn is UCLA-CCN); no two
    hosts share a name.  IMPs have no names of their own (`IMP n`): `site`
    is the label, so SRI the site and SRI-AI's alias `sri` do not collide.
14. **The Linux host** is not historical: one per segment, on a free port
    of one of its owner's IMPs (`authenticity: extra`).  The descriptions
    have one, LINUX on 49/2 (free in both years).  Free ports of the default
    live IMPs: 1973: 2/3, 4/1, 5/3, 12/3, 21/1-3, 31/3, 34/0,2,3, 49/0-1;
    1975: the same and 6/0, 12/2, 44/1-3, 47/0,1,3.
15. **Positions.**  `pos` is the logical map of the mock-ups, read by eye
    off the March 1977 logical map and scaled to the 60-wide coordinates of
    network.json's `pos` (y downwards); UCSB, SDC, UCSD, RML, PURDUE, ETAC,
    SDAC-2 and NSA are placed by us where their lines put them, CASE (1973)
    too (`uncertain`).  1973 uses the same places (the BBN layout changed
    little).  `geo` is the real place.
16. **Sources that disagree**: 45 (item 8); MIT-44 is on the September 1973
    map although the Q3 1973 quarterly says it would be installed in Q4
    (followed: the map); RFC 597 is three months after the map (followed:
    the hosts of December on the IMPs of September).  ISI-SPEECH11 running
    ELF is our inference from ELF-I's "ISI VOICE" configuration.

## Live, dark and other people's IMPs (segments)

Two additions to the description format, both small, make a historical
network splittable:

* **`"live": {"imps": [N...], "machines": {MACHINE: [N...]}}`**: the IMPs
  that run here (`active`; on MACHINE if listed, their hosts with them).
  Every other IMP that is not another segment's is **dark**: state
  `historical`, nobody runs it, its lines to live IMPs are down ("dark" in
  `arpa list` and `status`).  A host on a dark IMP is dark too.  An
  overlay's `live` replaces the description's (scalars replace).
* **`"foreign": {NAME: {"file": ..., "imps": [N...]}}`**: the IMPs N are
  segment NAME's.  They and every host on them become placeholders (as if
  each were listed `"state": "foreign", "segment": NAME`), until NAME's
  export (its `arpa export`, in that file, or what comes over a bridged
  line) replaces them.  Lines between two of them are theirs (on our map
  only).  This works on network.json too: `"foreign": {"mit": {"file":
  "../peers/mit.json", "imps": [6]}}` is all of `examples/mit-foreign.json`.

And one rule: a dark IMP or host gives way to a segment that claims it
(manually or over the shared view), like a placeholder; a running one of
ours never does (as before).  So a third party who lights IMPs that are
dark for us appears by itself over the shared view.

`arpa list`, `status` and `graph` leave the dark nodes out and say how many
(`--all` shows them; `--json` always has everything).  `arpa up` starts only
active nodes.

### The worked example: three people, four machines (1975)

| Who | IMPs | Hosts | Overlay |
|---|---|---|---|
| aap, on vishnu (control) and soma | 2, 21, 34, 4 on vishnu; 12, 47 (transit) on soma | SRI-AI, UTAH-20, LINUX-AAP (4/1) | `examples/arpanet-1975-segment-aap.json` |
| Oscar | 6, 44 | MIT-DMS, MIT-AI, MIT-ML, MIT-MULTICS, LINUX-OSCAR (44/1) | `examples/arpanet-1975-segment-oscar.json` |
| Lars (say) | 31, 5, 49 | BBN-TENEX, LINUX | `examples/arpanet-1975-segment-lars.json` |

Everything else is dark.  The joining lines are the map's own: 47-6 (aap -
Oscar) and 6-31 (Oscar - Lars).  aap's overlay, without the comments:

    {"name": "aap",
     "live": {"imps": [2, 21, 34, 4, 12, 47], "machines": {"soma": [12, 47]}},
     "foreign": {"oscar": {"file": "../peers/oscar.json", "imps": [6, 44]},
                 "lars":  {"file": "../peers/lars.json",  "imps": [31, 5, 49]}},
     "hosts": [{"name": "LINUX-AAP", "imp": 4, "host": 1, "cage": "linux"}]}

(plus `machines` for vishnu and soma, as in west-on-soma.json).  Each puts
the profile in `profiles.local.json` (standalone: `networks/arpanet-1975.json`
and the overlay), `arpa export > their peers/NAME.json` once, or
`arpa link new 47-6 ...` for a bridged line (the shared view then carries
the descriptions).  `arpa test --historical` builds all three, with their
exports to each other, and checks that each sees one island and the same
host table.

### Islands

A network where most IMPs are dark routes among the live ones only where
live IMPs join them.  `arpa graph` (and `islands` in `arpa list --json`)
groups the live IMPs (ours running and other segments') by the lines of the
description and says which dark IMPs would join the groups: the owner's
first idea, "aap 2, 34, 4; Oscar 6, 44, 31", is three islands in both
years:

    3 islands of live IMPs (ours running, other segments'):
      1: IMP 2 with SRI-AI
      2: IMP 4 34 with UTAH-20
      3: IMP 6* 31* 44*
      island 2 joins island 3 if IMP 12, 47 run (path 4-12-47-6)     (1973: IMP 12)
      island 1 joins island 2 if IMP 21 runs (path 2-21-34)

In 1973 SRI reaches LBL only through LLL (21), UTAH reaches MIT through
ILLINOIS (12); in 1975 also through WPAFB (47).  The transit IMPs that must
run to join SRI, UTAH, MIT and BBN:

| Year | Smallest live set | IMPs |
|---|---|---|
| 1973 | 2 - 21 - 34 - 4 - 12 - 6 - 31 - 5 (and our 49 for BBN-TENEX) | 9 (the profile's default) |
| 1975 | 2 - 21 - 34 - 4 - 12 - 47 - 6 - 31 - 5 - 49, and 44 for MIT-MULTICS | 11 (the default) |
| 1973, all our systems | the above and 16 - 15 - 11 - 22 (SU-AI, ISI-SPEECH11) | 13: `examples/arpanet-1973-all.json` |
| 1975, all our systems | the above and 34 - 45 - 15 - 11 - 22 | 15: `examples/arpanet-1975-all.json` |
| every IMP | | 42 / 60: `examples/arpanet-19xx-every-imp.json` (for splitting; at about 15 % of a core per IMP, 6-9 cores for the IMPs alone) |

The default network's shortcuts are not 1975 lines: 2-34 (SRI-LBL), 12-6
(ILLINOIS-MIT), 2-16 and 16-11 (SRI-AMES-STANFORD: in 1975 SRI reaches
AMES through SRI-51, and STANFORD through AMES-I4).

## The web page

The page opens a historical network on its **logical map** (doc/web.md,
"The full network"): all 42 or 60 IMPs where the BBN map has them, TIPs
square, the Pluribus a triangle, the satellite circuits zig-zag, our IMP 49
and its line to IMP 5 (1973) marked as not on the map; the live hosts named
while the whole map is in view, every host once zoomed in; dark nodes dim
and without actions, a host's card with its `authenticity` and `history`.
The foot line says which running IMPs form islands and which dark IMPs
would join them (from the status as it is, the same reckoning as `islands`
of `arpa list --json`, which is the description's).  The **lamp panel** is
the NCC's view of all IMPs at once, with an alarm line; the **console
tiles** beside the map show what runs.  The fields drawn: IMP `type`, `pos`,
`place`, `uncertain`, `extra`, `map_name`; host `tier`, `authenticity`,
`history`, `note`; line `satellite`, `extra`; `history` (the map's title in
the tooltips), `islands`.  `geo` is not drawn (a geographic view was mock-up
B, not taken).

## What was run (December 2026)

* `arpa test --historical` (tests/historical.py, offline, 193 checks):
  both descriptions alone, with `-all` and `-every-imp`, with the private
  overlay, the three segments with their exports to each other, and the
  owner's first split; `arpa gen`, `list`, `status`, `graph` (text and dot)
  at 60 IMPs.  The generated files of the profiles `single`,
  `mit-foreign`, `two-machines`, `west-on-soma`, `su-ai`, `segment-mit` and
  a private one with fable-run's systems were compared before and after
  these additions: identical (and `arpa graph` no longer fails with a
  foreign segment).
* `arpanet-1973` live, on one machine: the nine IMPs of the default live
  set with BBN-TENEX, SRI-AI and LINUX (the MIT hosts and UTAH-20 turned
  off): routes complete 23 s after the last IMP started; TELNET from LINUX
  to both TENEXes, FTP to SRI-AI, mail from BBN-TENEX to SRI-AI by name.
  Then the 1973 host table (84 names) loaded into both TENEXes with `arpa
  hosts` (no "full" from HSTINI), and the TELNET and mail checks again:
  PASS.  `arpa test --web --no-updown` against it: 10 PASS (119 nodes
  drawn).
* ISI-SPEECH11 (ELF) built with the 1975 table (86 hosts; the program ends
  at 144640 octal, 2.7 KB above the default network's 137334) and booted to
  its herald, without the network.
* Not run: the 1975 network live, the MIT hosts, UTAH-20, SU-AI and
  MIT-MULTICS on their historical addresses (MIT-MULTICS moves to IMP 44
  in 1975), the segments over real lines between machines.
