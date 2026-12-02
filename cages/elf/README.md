# ELF-I on the simulated ARPANET

ELF is the PDP-11 operating system written for the ARPANET by David Retz and
others at the Speech Communication Research Laboratory (SCRL) from
1973, later carried on at ISI, SRI and UC Berkeley; it was a
small network host and the front end of larger machines (the papers are in
the ELF repository's `papers/`: *Structure of the ELF Operating System*,
*An Arpanet Front-End for Large Computers*, the *ELF System Programmer's
Guide*).  This directory rebuilds one ELF from its surviving sources and runs
it on Open SIMH's PDP-11, alone or as host 113 (161 octal) on IMP 49 of the
arpanet-zoo network.

**Which ELF.**  ELF-I, the ISI "VOICE" configuration (ISI's speech group;
the sources carry `<VOICE>` TENEX edit headers by Raveling, Feb–May 1974),
as Tovar (`[TMP,TVR]` at SAIL) had it at the end of 1974.  The
build list is his `olfasm.run[tmp,tvr]119` / `olflin.run[tmp,tvr]119`.
ELF-II (1975–77) survives only in part and is not built.  The speech
hardware of the VOICE system is not in these 18 modules (the name is the
configuration's); nothing had to be stubbed for it.

    sh build.sh -s ~/elf-operating-system -a ~/macro11   # -> elf-build/elf.lda (0.6 s)
    sh run-standalone.sh -p ~/open-simh/BIN/pdp11        # the prebuilt seed/elf.lda: ELF's "#" prompt

## Five commands, without arpa

    git clone https://github.com/pdp11/elf-operating-system          # c541130
    git clone https://gitlab.com/Rhialto/macro11                    # c8fa73a (built by build.sh)
    (git clone https://github.com/open-simh/simh && cd simh && git checkout 87eb7d5e &&
     git apply ../arpanet-zoo/patches/pdp11-ii.patch && make pdp11 TESTS=0)
    sh arpanet-zoo/cages/elf/build.sh -s elf-operating-system -a macro11 -o elf-build
    sh arpanet-zoo/cages/elf/run-standalone.sh -p simh/BIN/pdp11 -i elf-build/elf.lda

Leave out the two `build.sh` steps and `-i` to run the prebuilt image in
`seed/`.  ELF types its herald after the first key (run-standalone.sh types
a RETURN for you):

    ISI VOICE ELF SYSTEM
    #?
    COMMANDS ARE:
    CL[OSE]
    CO[NNECT TO]
    ...
    #S OPERATOR
    IMP IS DOWN.
    #CONNECT TO BBN-TENEX
    CONNECTION FAILED -- IMP IS DOWN.

Control-E stops simh, `q` leaves.  Without the `II` device ELF halts at once
(its first access to 164016 traps to 4, `ETRAP` calls `$DUMP`, a `HALT`).

## On the ARPANET (arpa)

The node is `ELF` in `network.json` (IMP 49, host 1 = 113 = 161 octal, on
the IMP of BBN-TENEX and LINUX).

    ./arpa build                  # simulators (pdp11 with II), macro11, the ELF sources
    ./arpa install elf            # build.sh with the network's host table (a second)
    ./arpa up imp49 bbn-tenex elf # the least that makes sense
    ./arpa console elf            # ELF's console (tmux; control-B d detaches)
    ./arpa test telnet-elf-bbn-tenex echo-elf-linux

A session (RETURN alone ends a line; NUL, control-@, goes back to `#`):

    #CONNECT TO BBN-TENEX
    CONNECTION COMPLETED.
     BBN-TENEX 1.34.0, BBN-SYSTEM-C (KA10 EMULATOR, SA-10) EXEC 1.54
    @LOGIN GUEST  1
     JOB 1 ON TTY11 2-DEC-75 13:44
    @SYSTAT
     TENEX UP 21:09  2 JOBS
     LOAD AV  0.05  0.01  0.01
     JOB TTY  USER      SUBSYS
     1   11   GUEST     EXEC
     0   DET  SYSTEM    SYSJOB
    @LOGOUT
    KILLED JOB 1, USER GUEST, ACCT 1, TTY 11, AT 12/02/75 1345
    ^@
    #CL
    CONNECTION CLOSED.

What was tried (December 2026, all with RETURN alone):

| From ELF to | Socket | Result |
|---|---|---|
| BBN-TENEX (TENEX 1.34) | 1 (default, old TELNET) | login, SYSTAT, logout (check `telnet-elf-bbn-tenex`) |
| UTAH-20 (TOPS-20AN 4) | 1 | `LOGIN GUEST SECRET`, SYSTAT (lists the job's foreign host as `(ELF)`), logout (check `telnet-elf-utah-20`) |
| MIT-AI (ITS 1652) | 1 | herald, `:LOGIN ELF`, `:USERS`, `:LOGOUT` (check `telnet-elf-mit-ai`, or the first ITS installed) |
| LINUX (linux-ncp) | 7, `ncp-echo -s` | `CONNECT TO LINUX 7`: what is typed comes back (check `echo-elf-linux`) |

`CONNECT TO host n` gives the foreign socket in decimal (default 1, the old
TELNET logger).  ELF's TELNET is transparent: it sends what is typed and
types what comes, with no TELNET option or IAC handling, and no local echo
(the server echoes).

Other hosts reach ELF only on the sockets it listens to; ELF-I has no
TELNET server (see "Incoming", below).

## The host table

ELF talks only to hosts in its own table, assembled into `elftbl.m11`
(module NETTBL): `$HLIST`, one `$DFH n` per host (octal address), and
`$HNDIR`, the name directory, alphabetical, `$DFDIR next,min,len,host,<'NAME'>`
(`min` is the shortest abbreviation that is unique; names up to 12
characters).  `build.sh` without `-t` keeps ISI's table of 1974 (AIC,
BBN-TENEX = 105, ISI-SPEECH11, SU-AI ...).  `arpa gen` writes the network's
table to `run/gen/elftbl-hosts.m11` (all hosts of the description,
nicknames included; a foreign name longer than 12 characters is left out,
one of ours stops `gen`), and `arpa install elf` assembles with it
(`tools/elftbl.py` puts it in place of ISI's lists).  To change it, change
the network description, then `arpa install elf` (`arpa status` says when
the table changed since the install).

**The seed** (`seed/elf.lda`, `elf.map`, `elf.sym`, `MANIFEST`) is built
with the table of the published `network.json` (`seed/elftbl-hosts.m11`:
BBN-TENEX, BBN-SYSTEM-C, BBNC, the planned BBN-TENEXA/B/D, ELF, LINUX,
MIT-AI/-DMS/-ML, MIT-MULTICS, SAIL, SRI-AI, SU-AI, UTAH-10, UTAH-20).
`build.sh --check` rebuilds it and compares word for word; `--seed`
rewrites it.  An installed image differs from the seed only through the
table: the table is all in NETTBL, but a table of another size moves the
four modules linked after it (NETTC, NETWD, NETIOC, DSKRET), so their
relocated words differ as well.  Same network description, same image.

## What build.sh does

    build.sh [-s ELF-REPO] [-a MACRO11] [-t HOSTS.m11] [-o OUTDIR]
    build.sh --check | --seed

1. **Converts** each SAIL file of `modules.txt` to text
   (`tools/sailtext.py`): drops the NUL padding, the SOS line numbers (five
   characters, the last with bit 35 set, and a TAB) and page marks, CR LF to
   LF, and deletes RUBOUTs (MACRO-11 ignores them; `elfdis` has 1000).
   Result: `src.pristine/`.
2. **Edits** (`elf-src.diff`, every edit with its reason in the file's
   header): two MACN11 dialect points in `elftc` (`.sbhed`; `<15,12>` in
   `.ASCII`), which change no bit (checked with MACN11 itself, below), and
   one change of behaviour in `voiioc`: a CR typed while connected is
   followed by an LF (the old TELNET protocol's end of line; `NVTEOL = 0`
   assembles ELF as it was).  Then the host table (`-t`).  Result: `src/`.
3. **Assembles** each object as `olfasm.run` does, `voimac` + module
   (`voirk` alone), with Rhialto's macro11 (`-rt11 -e LC`: no folding to
   upper case, MACN11's default at ISI).  0 messages.  `lst/`, `obj/`.
4. **Links** with `tools/link11.py` as `olflin.run` does:
   `OLF<VOIDIS,...,VOIRK/B:4000`: blank sections concatenated, word aligned,
   from 4000.  Image 004000–137334, start 007764 (`NETINI`).
5. Writes `elf.lda` (absolute loader), `elf.map` (modules and addresses;
   every global with its value, defining module and the modules that use
   it), `elf.sym` (address, name, module, global/local: the globals and
   every relocatable label from the listings), `MANIFEST` (repository
   commit, macro11 version, sha256 of every SAIL file, converted and
   assembled source, object and output; why a copy that is not the newest
   was used) and `build.log`.

Two builds give identical files (the listings' date line is removed).
`tools/elfsym.py elf.sym 012100 NETINI` turns addresses into names and
back; `elfsym.py elf.sym -` annotates every 6-digit octal number of a simh
trace on standard input.  simh's PDP-11 has no symbol table of its own.

### Where the sources come from

All from github.com/pdp11/elf-operating-system (`files/`), copies of SAIL's
`[TMP,TVR]`, converted there from 36-bit words to text octets.  `modules.txt`
is the list; the newest copy is used except:

| Module | Copy used | Why not the newest |
|---|---|---|
| elfncp | `[tmp,tvr]118` | 119 differs in one byte: `BEQ IZRNNQ` for `IHRNNQ` (line 294), an undefined label |
| elfnp2 | `[tmp,tvr]118` | 119 is corrupt (binary garbage, bytes 5575–11186 of the text) |
| elftc  | `[tmp,tvr]114` | 119 is Tovar's unfinished UCB rework (duplicate `TENXT2`, no `.END`); 114 is Raveling's last ISI edit (25 May 74) |

`voimac`, `voiclk`, `elfnio`, `voiioc` exist only as 114; `elfdis`, `elfsa`
have a 114 besides the 119 used (`elfsa` 114 has 22 big buffers instead of
16).  So the image mixes Tovar's 119 copies with ISI's 114 macros: "ISI VOICE
as rebuilt at SAIL in late 1974", not an ISI binary of spring 1974.

### Why not MACN11 and LNKX11 — and building on TENEX, as it was done

ELF was cross-assembled with MACN11 on TENEX at ISI (the `<VOICE>` edit
headers; MACN11 also ran on WAITS at SAIL) and linked with LNKX11
(`olflin.run`).  **LNKX11 is lost** (not in any
collection searched; CMU's LINK11 survives only as SAIL source), so a
linker had to be written: `tools/link11.py` (RT-11/DOS object format, about
280 lines).  `/U` and `/E` of the original command are not reproduced; what
they did is not known.

**MACN11 is not lost**, and it runs: `tenex/macn11-check.sh` takes
`pdp11/macn11.mac.426` of the TENEX collection (MACN11 V4.26T, Raveling and
Koda at ISI, Sept 1976), assembles it with MACRO 53A on BBN TENEX 1.34
(tenex-zoo's System C, halted, its packs used), loads it with LOADER, starts
it, and lets it assemble the 18 ELF objects and the original `elftc.o11`
(with its `.sbhed` and `<15,12>`).  All 19: `Errors detected: 0`.  The
packed objects (one PDP-11 word right-adjusted in each PDP-10 halfword)
come back by DUMPER tape and link with `link11.py` to an image **identical
word for word** to build.sh's, with our `elftc` and with the original alike.
So macro11 produces MACN11's code for this source, and the two dialect edits
change nothing.  (About 35 s of simulated work; RUN of a SAVEd
`MACN11.SAV` stops at its first PMAP with "Unassigned JFN", START right
after LOADER works.  The 1974 `omacn11.mac.1` was not tried.)

An all-TENEX build would still need a linker.  MACN11 writes absolute
loader output itself (`.ENABL ABS`, `.BIN`), so a single assembly of all
modules could do without one: across the 18 listings only one relocatable
label (`LP`) is defined twice and no absolute symbol has two values; it
would take one `voimac`, the modules without their inner `.END`, `.=4000`
and `.EVEN` between them.  Not tried.

## The hardware simulated

| Item | ELF-I's expectation | simh |
|---|---|---|
| CPU | 11/45 configuration (MUL/DIV used in `voiclk`; no MMU, FP, SPL used) | `set cpu 11/45`, `idle` |
| Memory | image to 137334, stack from 157776 | `set cpu 64k` |
| Console | DL11 177560, vectors 60/64 | standard |
| Terminals 2 and 3 | DL11 at 176510 (vec 310/314) and 176500 (300/304) | `set dli enabled; set dli lines=2` (not attached, untested) |
| Clock | KW11-P 172540, vector 104, one-shot intervals at 100 kHz | `set pclk enabled` |
| IMP interface | ISI (modified ANTS) 164000–164017, vectors 170/174 | `II` (below) |
| Printer | `elflp`: CSR 176500, buffer 176506, vector 304 (the DL11 of terminal 3) | see "Incoming" |
| RK05 | 177400, vector 220 (BACKUP/RESTORE/SEND/GET) | present, untested |
| DOS bootstrap | `JMP @#173110` with R1=177450 | not simulated |

### The II device (`patches/pdp11-ii.patch`, `PDP11/pdp11_ii.c`)

The ISI/ANTS IMP interface as `elfnio` drives it, speaking the H316 `hi`
UDP framing to the IMP.  `set ii enabled`, `set ii isi|ants`,
`attach ii localport:host:remoteport`, `set ii debug=REG;PKT;DAT;INT;RDY`
(`tools/iilog.py` decodes a PKT;DAT trace into leaders and host-host
commands).

| Addr | Reg | Use |
|---|---|---|
| 164000 | SPI | input start pointer (advances as words are stored) |
| 164002 | BCI | input byte count (ISI) / end pointer (ANTS); writing starts a read |
| 164004 | S1I | 100000 IMP error, 040000 NXM, 010000 BC=0, 004000 busy, 000400 end of message, 000200 input waiting, 000100 int. enable, 000020 no byte swap, 000006 memory extension |
| 164006 | S2I | 002000 test incr, 001000 lock, 000400 loop out→in, 000200 IMP ready |
| 164010 | SPO | output start pointer |
| 164012 | BCO | output byte count (ISI) / end pointer (ANTS); writing starts a write |
| 164014 | S1O | 040000 NXM, 010000 BC=0, 004000 busy, 000200 done, 000100 int. enable, 000020 no swap, 000006 memex, 000001 no end of message |
| 164016 | S2O | 000400 interface reset, 000001 host ready (drops HRTMO ms after the last write; ELF refreshes it every second) |

simh registers: the eight above, `IMPRDY`, `HRTMO` (3000 ms), `POLL` (500 µs
while busy), `IDLEPOLL` (10 ms while quiet), `BUSYTIME` (200 ms),
`RXMSGS`, `TXMSGS`, `RXPKTS`.  **Tested** (against the real IMP program):
ISI mode, no-swap, reads and writes, end of message, IMP ready / host
ready, interrupts.  **Not tested:** ANTS mode, loop, lock, swap mode, BC=0
on input, memory extension, NXM, IMP error and restart.  The unit is
idle-able: ELF's idle process is a `WAIT` loop (`$DUMMY` in `elfdis`), so
with `set cpu idle` simh sleeps there.  Measured with top: stand-alone 2%
of a core; on the net 5–9% (before the change: 99.7%, "Can't idle: II").

## ELF's commands

From the command table in `elftc` (`$CMDTB`; `?` prints the names, the
brackets mark what recognition completes).  Nineteen commands; "operator"
means the terminal that gave `OPERATOR` last (initially none).

| Command | What it does |
|---|---|
| `CL[OSE]` | close this terminal's connection |
| `CO[NNECT TO] host [socket]` | user TELNET: ICP to the host's socket (decimal, default 1), then transparent; NUL returns to `#`, `CO` again resumes |
| `S[TATUS] host` / `S[TATUS] *` | status of a host, or `IMP IS UP.`/`IMP IS DOWN.` |
| `E[CHO]`, `N[OECHO]` | accepted, answer `OK`; not implemented (`CMF`) |
| `T[ALK TO] host [socket]` | the same code as CONNECT |
| `P[AGE MODE]`, `-P[AGE MODE]` | set/clear page mode on this terminal |
| `DOS[-BOOTSTRAP]` | operator: jump to the DOS bootstrap at 173110 |
| `?[HELP]` | list the commands |
| `DEBUG`, `-D[EBUG]` | operator: set / clear ELF's debug flag (`$DEBUG`) |
| `ODT` | operator: jump to ODT if one was linked in (location 424); not in this image |
| `OPERATOR` | make this terminal the operator |
| `BACKUP` | dump the whole RK05 cartridge to a network host (`DSKHOS`; TENEX side `elfbak.mac`) |
| `RESTORE` | the reverse: listen and restore the cartridge from the host |
| `SEND` | BACKUP of a range: asks STARTING DISK ADDRESS and NUMBER OF BLOCKS |
| `GET` | RESTORE of a range |
| `NOTIFY` | operator: type a one-line message on every terminal |

BACKUP, RESTORE, SEND, GET and NOTIFY were not tried.

## Incoming: the socket-8 "FTP" listener

`elfftp` ("A TEMPORARY MECHANISM FOR RECEIVING PRINT FILES FROM THE
NETWORK", 28 Aug 73) is not FTP: a process that listens on local socket 8,
accepts one connection directly (no ICP), and prints what arrives with
`elflp`.  In this configuration it **does not work**, for two reasons found
in the source and seen on the net:

- the process is never started: `NETINI` readies the RTP input/output, the
  dummy and the watchdog processes, not `$FTPCT` (its saved PC is still the
  entry, `$LSLST` stays empty).  TENEX's `COPY TTY: NET:11.161-10` sends an
  STR to socket 8; ELF does not answer, TENEX gives up and closes, and ELF
  answers the CLS.
- `elflp` has `LP.CSR = 176500`, the DL11's *receiver* status, with the
  *transmitter's* buffer (176506) and vector (304): it would wait for an
  interrupt that never comes (176504 would match), on the DL11 that is also
  terminal 3.

So ELF-I VOICE took no connections at all: it was a user host.

## Known problems

1. **The first CONNECT after the other host's NCP (re)started times out**
   (`CONNECTION FAILED -- TIMED OUT.` after about two minutes; the second
   works).  Traced (II debug, TENEX just booted): ELF sends RTS for the ICP;
   TENEX, meeting host 161 for the first time since its start, answers RST
   and drops the RTS; ELF answers RRP (the "quick & dirty" code at
   `HHRST` in `elfncp`) but does not fail or resend its pending RTS, so it
   waits for an STR that never comes, then sends CLS, which TENEX answers
   with ERR (no such connection).  Try again; the tests retry.  A fix would
   make ELF fail or resend its pending requests to a host that resets it.
2. **Typing faster than a terminal** (a whole line pasted into the console
   at once) lost characters at TENEX (`LOGIN GST ?`) and once gave TENEX's
   `IMPBUG ... MESSAGE HAS BAD SIZE OR COUNT` from host 161, though the
   messages in ELF's trace look right.  At typing speed (0.15 s a key, the
   tests) nothing is lost.  Not understood.
3. ELF's NOPs (a 32-bit leader alone) needed the zoo's `h316-eom.patch`
   (end of message after the leader, not with its last word).
4. Host-ready hold time is 3 s against about 1.5 s on the hardware.
5. Untested: terminals 2 and 3, RK05, DOS bootstrap, ODT/DEBUG.

## Not known

- The exact meaning of LNKX11's `/U` and `/E` in `olflin.run`.
- Whether ISI's own binary of spring 1974 used the 114 copies throughout
  (`elfsa` 114 was never assembled with `voimac`).
- The real interrupt priority of the ISI interface (simh: BR4).
- Whether the real IMP saw an end of message with the 32nd bit of a NOP.
- Where ELF-II's missing modules are, and anything of BBN's ELF hosts
  (BBN-11X / BBN-11XB, 1975).

## Files

    build.sh            the build (README above); modules.txt: modules and copies
    elf-src.diff        every source edit, with reasons
    run-standalone.sh   ELF without a network
    seed/               prebuilt image, map, symbols, manifest, its host table
    cage.py             arpa's cage: install = build.sh -t run/gen/elftbl-hosts.m11
    tools/sailtext.py   SAIL text -> plain text
    tools/link11.py     the linker (map, symbol file)
    tools/elftbl.py     puts a host table into elftbl.m11
    tools/elfsym.py     addresses <-> names
    tools/ldadiff.py    two LDA images word by word
    tools/iilog.py      decodes an II debug trace
    tenex/              MACN11 on TENEX: macn11-check.sh, macn11.do
    ../../patches/pdp11-ii.patch   the II device for Open SIMH

Findings 27 of the TENEX project (`findings/27-elf-bringup.md`) has the
first bring-up in detail.
