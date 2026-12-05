# SU-AI: WAITS on the network

The Stanford Artificial Intelligence Laboratory's PDP-10 system, WAITS, as
**SU-AI**, ARPANET host 11 (IMP 11, STANFORD, host interface 0; RFC 597:
"013 11 SU-AI PDP-10 Server SAIL").  The monitor is "Stanford 6.17/K
08-16-74" with its own NCP (IMPSER); the servers are WAITS's own LOGGER,
LISTNR and FTPS of August 1974.  IMP 11 hangs on IMP 2 (SRI) through IMP 16
(AMES), as in the 1972-73 map.

SU-AI is on by default since December 2026, with IMPs 16 and 11, which
carry nothing else (before, it was `planned` and profile `su-ai` turned it
on; that name now means `single`).  `examples/no-su-ai.json` turns the
three off, for a machine that need not run WAITS: it always runs throttled
(below).  Its disks come ready from the
release (`arpa images fetch su-ai`): the WAITS system image of Oscar
Vermeulen's ARPANET reconstruction (github.com/obsolescence/arpanet,
`mini/host11.sh` names the archive: three 3330 packs and the monitor) with
WAITS's network programs, `[NET,SYS]`, from SAILDART (Bruce Baumgart's
archive of the SAIL disk) restored onto them, as `arpa install su-ai`
leaves them.  Credit for the system image goes to Oscar Vermeulen and the
PiDP-10 project, for the `[NET,SYS]` files to SAILDART.

## Getting SU-AI running

    ./arpa build                  # pdp10-ka with patches 0005-0007 (and dart, cat36 for an install)
    ./arpa images fetch su-ai     # the ready packs (40 MB), nothing else needed (plain arpa images fetch takes it too)
    ./arpa up                     # or only its way: arpa up imp2 imp16 imp11 su-ai ...
    ./arpa telnet su-ai           # from the Linux host: LOGIN NET,GUE, a name, then e.g. SYSTAT, KJOB
    ./arpa down su-ai

Not installed, SU-AI is passed over by `arpa up` like any other node
(`arpa status` says what to type).  `arpa images fetch su-ai` in a profile
where SU-AI is off fetches it all the same and says which profile has it
on.

### Installing from the files yourself

Instead of the fetch: the files of `files-README.md`.  The packs you get
yourself; WAITS's network programs, which the packs lack, come with this
repository: `saildart/`, ten small files from SAILDART (`saildart/README.md`
says where they are from).  `arpa install` puts them on the disk.  In
`network.local.json`:

    "settings": {"waits": {"dir": "/path/to/arpanet/mini/host11"}}

and `./arpa install su-ai` (copies the packs, restores [NET,SYS] from a
DART tape: 2 minutes).

`install` boots the fresh packs once by themselves (no IMP), logs in as
`NET,SYS` on the CTY (which creates the directory), runs `R DART`,
`RESTORE *.*[NET,SYS]`, checks `DIR [NET,SYS]` (kept in
`run/nodes/su-ai/media/netsys-dir.txt`) and halts.  On the way to the tape
one word of LOGGER.DMP is patched (its first data sockets, below).

## What the cage does

* **start**: `run/nodes/su-ai/waits.do`: the hardware of Oscar's
  `waits.ini` (KA10 with `set cpu waits maoff`, three IBM 3330-2 on the PMP
  channel, the DC, DT and DK devices; the III display off), the packs of
  `media/`, the IMP interface (`set imp waits`, `set imp ncp`, the node's
  `ARPA_IMPLINK`), `load -d SYSTEM.DMP.K17`, `go 200`.  The CTY is the
  node's console (`arpa console su-ai`); the simulator's WRU is control-\
  (`set console wru=034`), because T, WAITS's user TELNET, uses control-E.
* **throttle**: WAITS cannot idle in the simulator (the 3330 model keeps
  the disks turning with an event every 100 cycles), so it runs with
  `set throttle 1000/1`: about a million instructions a second and 3% of a
  core (`settings.waits.throttle`).
* **up**: the console says `DDT STARTS AT`.  **net on**: IMP 11 sees the
  host ready (its status file) *and* a SYSTAT shows the LOGGER phantom
  (`NETSYS DET LOGGER`), which BATMAN starts from `[NET,SYS]` ten seconds
  after the boot.  The cage types that one SYSTAT itself, once per boot, 20
  seconds after `DDT STARTS AT`, and only on a CTY nobody has typed on;
  until then `arpa status` says "LOGGER not checked yet".  It also says when
  IMP 11 was restarted after WAITS booted (WAITS does not recover from that:
  `arpa down su-ai; arpa up su-ai`).
* **stop**: WAITS 6.17 has no shutdown command, only a "Why Reload the
  System?" checklist.  The cage types control-C twice (out of T or any
  program), `KJOB` (logs out a logged-in CTY; else "LOGIN PLEASE"), waits
  until the three pack files have not been written for 10 seconds, then
  leaves the simulator with control-\ and `q`.  Jobs of network users are
  not logged out first: they go as at a reload.
* **address**: WAITS takes its host number from the IMP port: any address
  works.  Its host-name table, `NAMES[NET,SYS]`, is assembled into LOGGER,
  LISTNR, T, FTP and MAIL (`.INSERT NAMES[NET,SYS]`), so there is no table
  of ours to load (`arpa hosts` says so).  The names it knows that are ours:
  SU-AI (11), SRI-AI (66), MIT-DMS (70), MIT-AI (134), MIT-ML (198),
  UTAH-10 (4); BBN-TENEX means 69 (System A) there.  Everything else by
  number: in T, `Site: 241` for BBN-SYSTEM-C.
* **terminals**: none.  The DCS lines stall while the IMP device is enabled
  (below); `"settings": {"waits": {"tty": true}}` attaches them to the
  host's tty port anyway, for experiments.  `"imp_debug": true` writes
  every word to and from the IMP to `run/nodes/su-ai/imp.dbg`.

## Logging in

* Over the net (LISTNR): `LOGIN NET,GUE` (WAITS asks other PPNs "We prefer
  that our ARPA NET guests login as NET,GUE"), then a name.  `KJOB` logs
  out.
* On the CTY: `LOGIN NET,GUE` asks for the CTY password, which is
  `FEEPER` (`CPASS` in the LOGIN source); the CTY is "for debugging only".
* `TELNET` (or `TN`) is T: `Site:` takes a name or a decimal number; its
  escape is control-E (`^E Q` closes).  `FTP` is the user FTP.

## What works and what does not (Dec 2026)

Works (tested end to end with this cage, `arpa test`):
* Linux NCP host → SU-AI TELNET: herald `SU-AI 3.7, EXEC Stanford 6.17/K
  08-16-74.`, `LOGIN NET,GUE`, SYSTAT, KJOB (`linux-telnet-su-ai`).
* **TENEX → SU-AI TELNET**: BBN-TENEX `TELNET`, `CONNECT 13`, the same
  login (`telnet-bbn-tenex-su-ai`).  TENEX's TELNET recognises host names
  as you type: with a TENEX host table from before SU-AI was added, `S`...
  becomes SRI-AI; give the number, or `arpa hosts bbn-tenex`.
* The first connection after a boot: this used to fail (WAITS closed it
  after the ICP; TENEX was refused with "receive connection can't be
  opened").  Cause: LOGGER's first data socket pair is 100/101 octal, and
  101 is its own listening socket for MISTNR (IMSSS), whose listen block
  answers with byte size 32.  The install patches one word of LOGGER.DMP
  (its socket counter NSNS starts at 20*100 instead of 20*74: first pair
  104/105); `"settings": {"waits": {"patch_logger": false}}` skips it.
  cage.py (`patch_logger`) has the details.
* FTP from Linux: greeting and `USER` (bring-up; not retested).
* Stop with a logged-in CTY inside T, and a second boot.

Does not work (yet):
* **SU-AI → TENEX**: T says "CONNECTION ESTABLISHED"; the IMP trace
  (`imp_debug`) shows the connections opened properly (RTS/STR byte size
  8, allocation 36 messages) and TENEX's herald arriving at WAITS on the
  receive link (it starts with octal 203, an old-TELNET control code), but
  T prints nothing and WAITS sends no further allocation: T does not take
  the data.  T's source (TELNET[NET,SYS]) is not among the files here.
* **SU-AI → LINUX**: T connects to socket 1, and the Linux host here runs
  no TELNET server ("CAN'T CONNECT TO LOGGER").
* **FTP `get`** from Linux hangs (bring-up).
* **DCS terminal lines** stall whenever the IMP device is enabled.
* **IMP restart**: reboot SU-AI after its IMP has been restarted.
* **No idling**: always throttled (above).

## The simulator

`pdp10-ka` of `ka10-simh` with three patches of the WAITS work
(`patches/0005-0007`, also in the series for upstream):

* 0005: in NCP mode the Ethernet unit, started by the first send, kept
  polling UDP and read each new message into the buffer of the one the host
  was still reading (WAITS lost 70 of 256 messages at boot).  For every
  host type; tested with TENEX and ITS (no change in `arpa test`).
* 0006: the WAITS interface as IMPSER drives it: interrupt channels
  (output done PIA<2:0>, input done <5:3>, input end <8:6>), the
  STRIN/CLRWT word handshake, input end held until the next STRIN, host
  ready at the first CONO, the error bit cleared by IDPIEN.
* 0007: host ready repeated each second for the WAITS type, so that a
  restarted IMP learns that host 11 is up.
