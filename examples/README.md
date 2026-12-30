# Examples: other machines, other segments

Overlays and descriptions for the profiles in `../profiles.json` (`arpa
profiles`, `arpa use NAME`), and the records of earlier tests.  vishnu
(192.168.0.3) is the control machine of these, soma (192.168.0.14, Fedora)
the second machine; doc/design.md explains machines and segments, README.md
says what to type.

* `two-machines.json` (profile `two-machines`, mode A): IMP 2 and SRI-AI run
  on soma, everything else on vishnu, one control (the lines 2-34 and 2-16
  cross the LAN).
* `west-on-soma.json` (profile `west-on-soma`, mode A): the western IMPs of
  the backbone (SRI 2, LBL 34, UTAH 4, ILLINOIS 12) and SRI-AI on soma.
  UTAH-20 stays on vishnu (DEC's software stays here) and talks to IMP 4
  across the LAN; so do the lines 12-6.  SU-AI and its IMPs 16 and 11 stay
  on vishnu too (WAITS's packs on one machine, where `arpa images fetch`
  puts them), so the line 2-16 crosses the LAN as well.  `arpa deploy soma` first.  Tested
  in Nov 2026 with soma's paths changed to a test runtime.
* `mit-foreign.json` (profile `mit-foreign`, mode B, our side): IMP 6 and the
  MIT hosts belong to somebody else's segment, imported from
  `../peers/mit.json` (their `arpa export`; `peers/` is gitignored).  Our
  lines 12-6 and 6-31 become the joining lines.  Without their segment our
  net is cut in two between IMP 12 and IMP 31.
* `pidp10.json`: MIT-AI as an external host, a real machine (a PiDP-10
  at the documentation address 192.0.2.10) on our IMP 6, not run by arpa
  (README, "A real machine as a host"); `arpa external MIT-AI ADDRESS
  --old-telnet` writes the same into network.local.json with your
  machine's address.  Its "link_address" may also be written "address"
  (as in Oscar Vermeulen's arpatest overlays).
* `no-su-ai.json`: turns SU-AI (WAITS on host 11, IMP 11 STANFORD,
  `cages/waits/README.md`) off, with IMP 16 (AMES) between it and IMP 2
  (SRI), which carry nothing else; for a machine that need not run WAITS
  (always throttled, about 3% of a core).  It is on by default since
  December 2026, in `network.json`.  Add it to a profile of yours in
  `profiles.local.json`.
* `unix-v6.json`: a second Unix V6 (`cages/v6/README.md`), ILL-UNIX on host 1
  of IMP 12 beside ILLINOIS, for V6 to V6 (TELNET, FTP and mail between the
  two: `arpa test`); profile `unix-v6`.  Its disk is the same image as
  ILLINOIS's: `arpa images fetch ill-unix`.
* `no-v6.json`: turns ILLINOIS (Unix V6, on by default since December 2026)
  off; it costs about 0.4% of a core idle.
* `su-ai.json`: empty now, kept for profiles that name it (it turned SU-AI
  on when it was off by default).  The profile `su-ai` is an old name of
  `single`.
* `no-multics.json`: turns MIT-MULTICS (Multics MR12.8 on DPS8M behind a
  Linux NCP front end, host 0 of IMP 6, `cages/multics/README.md`) off,
  for a machine that cannot or need not run it; it is on by default since
  December 2026, in `network.json` and in `segment-mit.json`.  Add it to a
  profile of yours in `profiles.local.json`.  Not needed with
  `mit-foreign`: there MIT-MULTICS belongs to the MIT segment, like the
  ITS hosts.
* `no-ncc.json`: turns BBN-NCC (NCC 52 of 1971 on host 0 of IMP 5,
  `cages/ncc/README.md`) off; it is on by default since December 2026,
  in `network.json` and in the historical networks, wherever IMP 5 runs.
  In the two-machine overlays it runs with IMP 5 on vishnu; in a segment
  without IMP 5 (`segment-mit`, the 1975 examples of aap and Oscar) it is
  IMP 5's owner's (Lars's side in the 1975 example), a placeholder like
  their other hosts, never started here.
* `ncc.json`: empty now, kept for profiles that name it (it turned
  BBN-NCC on when it was off by default).  The profile `ncc` is an old
  name of `single`.
* `multics.json`: empty now, kept for profiles that name it (it turned
  MIT-MULTICS on when it was off by default).  The profiles `multics` and
  `segment-mit-multics` are old names of `single` and `segment-mit`.
* `segment-mit.json` (profile `segment-mit`, standalone, mode B, their side):
  the MIT segment as Oscar Vermeulen runs it (doc/for-oscar.md): IMP 6 with
  MIT-MULTICS and the ITS hosts, the lines to our IMPs 12 and 31, our export imported from
  `../peers/zoo.json`.  Its own machine's settings (where the ITS packs are,
  port offset, address) go into that machine's network.local.json.
* `playground-server.json` (profile `playground-server`), with
  `playground-server-small.json` (profile `playground-server-small`), and
  `playground-laptop.json` (profile `playground-laptop`): an always-on
  segment on a small machine (MIT-AI and BBN-TENEX, IMPs 6-31-5-49 with
  BBN-NCC, or only IMPs 6 and 49 with a line 6-49 of their own) and a
  laptop's IMP 12 with its Linux NCP host that joins it over the line 12-6
  through a bridge (README, "A small always-on segment and a laptop that
  joins it").  Generic: the machines' addresses, the runtime and the line's
  secret go into each machine's network.local.json and links.local.json.
* `segment-vishnu.json`, `segment-soma.json` (mode B): the descriptions of
  the two-segment test of Nov 2026, from before the backbone of 1972-73
  (soma's segment was IMP 2 and SRI-AI, joined by lines 2-49 and 2-4):
  records, not profiles.

* `arpanet-1973-all.json`, `arpanet-1975-all.json`,
  `arpanet-1973-every-imp.json`, `arpanet-1975-every-imp.json` (profiles of
  the same names, with `networks/arpanet-19xx.json`): every IMP live that
  has a system of ours and the transit IMPs between them, or all of them.
* `arpanet-1975-segment-aap.json`, `-oscar.json`, `-lars.json`: the worked
  example of doc/historical.md, the network of 1975 cut into three
  segments (the west with two machines, MIT, BBN), each one's overlay on
  `networks/arpanet-1975.json`; `arpa test --historical` builds all three.

The exports themselves are not here: each side makes its own with
`arpa export` and gives it to the other.

* `its-build/`: not overlays but recipes for `tools/its-build`
  (doc/its-build.md), the lines typed to an ITS to build the MIT PDP-6
  system's programs (github.com/PDP-6/nts).  `midas-d256`, `midas-d40`,
  `midas-u35`, `teco-d256` and `lisp-u256` are its owner's own, as kept on
  his ITS (`NTS;XX MIDAS`, `YY MIDAS`, `ZZ MIDAS`, `XX TECO`, `XX LISP`);
  `teco-parts` and `ddt` are ours.
