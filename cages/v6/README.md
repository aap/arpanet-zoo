# cages/v6: Unix V6 with the Illinois/NOSC NCP

Unix V6 with the ARPANET NCP of the University of Illinois's Center for
Advanced Computation ("Network Unix", RFC 681, 1975) as NOSC and others
carried it on to 1979, on a simulated PDP-11/45 with an RL02 and the ACC
LH-DH/11 IMP interface.  The node is **ILLINOIS**, host 0 of IMP 12
(host 12 = 014 octal), on by default; `examples/unix-v6.json` adds a
second, ILL-UNIX (host 1 of IMP 12), for V6 to V6.

## Whose it is

* **The system**: Oscar Vermeulen's port, github.com/obsolescence/ncp-unix-v6
  (Dec 2026): the Illinois/NOSC sources of github.com/pdp11/network-unix-v6
  (Lars Brinkhoff's import of the SRI-NOSC tape, as TUHS has it), rebuilt
  with the PWB compiler on a V6, fixed and completed where the tape was
  damaged or short (his `log.html` tells it all), on an RL02 disk.  The
  disk is his `release/v6-disks.zip`, member `v6-illinois.dsk`, which
  `arpa images fetch` takes from his repository at commit 5c90f3a, checked
  against the SHA-256 in `images.json` (the zip and the member both).
  Nothing of it is in this repository.
* **The IMP interface**: John D. Bruner's `pdp11_imp.c`
  (github.com/jdbruner/simh, branch `ncp`), with Oscar's three fixes, and
  simh's 64-interrupts-per-level change it needs: `patches/pdp11-imp.patch`
  and `patches/pdp11-int64.patch` on our Open SIMH.  The pdp11 binary is
  the one ELF runs too (the device is disabled unless a configuration
  enables it).
* **The cage** (this directory): the boot typed by simh itself, the stop,
  the status, the node's identity and host table written onto the disk from
  the host with `v6fs.py` (a V6 file system reader and writer of our own:
  Oscar's tools carry no licence), and the checks in `tests/v6test.py`
  (ported from his `development/tests/v6nettest.py`).

## Logging in

The console (`arpa console illinois`) is logged in as root and stays so;
the daemons print their logs there.  Over the net:

| Login | Password | |
|---|---|---|
| `root` | none | the console's |
| `guest` | `guest` | uid 4, home `/usr/guest`, prompt `%` |
| `ftp` | `foo` | the FTP server's (uid 0); `FTP`/`FOO` for TENEX, which sends upper case |

From the Linux host: `arpa telnet illinois` (new TELNET, socket 23, CR LF:
the default; `-o` for the old protocol on socket 1, which `srvrtelnet` serves)
and `arpa ftp illinois` (`user ftp`, `pass foo`, then `put`; see below for
`get`).  From TENEX: `TELNET`, `CONN 14 27` (or `ILLINOIS` once its host
table has it: `arpa hosts bbn-tenex`), and `FTP`, `CONNECT ILLINOIS`,
`LOGIN FTP FOO`.  On the V6: `/usr/bin/telnet HOST` (`^bye` leaves it),
`/usr/bin/tn HOST`, `/usr/bin/ftp HOST`, `/bin/sndmsg` (mail to
`user@HOST`, sent by the mailer within 30 s), `cat /.mail` (root's mail).
The V6 terminal's erase character is `#` and its kill character `@`
(sndmsg turns the `@` off for addresses); DEL interrupts.

## What the cage does

* **install**: there is no install from scratch (the system is Oscar's
  build): `arpa install illinois` is `arpa images fetch illinois`, which
  downloads the zip (5 MB, kept in `run/images` with `--keep`), unpacks the
  member into `run/nodes/ID/media/v6.dsk` and writes the node's identity and
  host table onto it.
* **identity and host table** (`customise` in cage.py, before every boot
  when the network's table changed): `/usr/net/hnames` (`NAME decimal`, the
  NCP daemon sends its resets to these hosts, the mail programs look names up
  in it; V6's readers take only its first 500 bytes, so nicknames are left
  out when it would be longer: `arpa gen` warns), a `/dev/net/NAME` node
  (character major 128, minor the host number) for every name and nickname
  of the network's table (stale ones removed, `anyhost` kept), the host's
  name in `/usr/sys/h/siteinfo.h` and in the `From: ... at HOST` of
  `/bin/snd` and `/bin/sndmsg` (patched in place: a name of at most 8
  characters, else they keep ILLINOIS and status says so), and the
  upper-case `FTP` login in `/etc/passwd`.  `arpa hosts NODE` restarts the
  node so that this happens.  Our arpa gen writes the table to
  `run/gen/hnames-v6.txt`.
* **boot** (`v6.ini`, written at each start): `set cpu 11/45`, `set cpu idle`
  (V6 idles in a WAIT: about 0.4% of a core idle), the RL02, `set imp
  enabled`, `attach imp` to the IMP's port, `d sr 1`, `boot rl0`; then simh's
  own EXPECT/SEND types `rlnew` at the boot loader's `!`, `root` at
  `login:` and starts `/usr/net/etc/smalldaemon`, `ftpsvr`, `svrtel`
  (socket 23), `srvrtelnet` (socket 1) and `mailer 30 3 1` (a pass every
  30 s, its log on the console).  The kernel is `/rlnew`; `/rlunix` is
  the plain V6 one.
* **status**: starting, up (root's shell after the last daemon), halted
  (at `sim>`, also after a `panic:`), net on/off from the IMP's view of the
  host's ready line; "Unix NCP Initialization" as evidence.
* **clock** (before every boot, both systems): V6 has no time-of-day
  clock; the kernel takes the time from the root file system's super-block
  (s_time, its last update) when it mounts it.  The cage writes the time it
  is now there, in **1979** (the NOSC tape's year and 2BSD's; a host
  entry's `"year"`, 1971-1999, sets another): `date` says e.g. `Mon Dec 31
  14:15:33 EST 1979` (both kernels show GMT as EST, as Bell's V6 did).
* **stop**: V6 has no shutdown.  The cage gets the console back to root's
  shell (DEL, `^bye`, `bye`, or `root` at a login prompt), types `sync`
  three times and leaves the simulator.  `icheck` and `dcheck` of the next
  boot are clean (`arpa test v6-restart-illinois` checks it).

## Tests

`arpa test` runs the V6 checks of `tests/v6test.py` for every V6 node that
is up (with BBN-TENEX, an ITS and a second V6 when they are up too):
`linux-telnet-illinois`, `linux-ftp-illinois` (put), `telnet-`, `ftp-` and
`mail-` both ways with BBN-TENEX and between two V6, `telnet-illinois-mit-ai`,
`msg-illinois` (as guest over ncp-telnet: a letter to himself with sndmsg,
`msg` lists it and shows its two lines, deletes it) and
`v6-restart-illinois` (arpa down and up, then `icheck` and `dcheck`).
`arpa test --pdp11-imp` runs John Bruner's device test of the ACC
LH-DH/11 offline (8 checks).

## Limits

* One TELNET session at a time: the kernel has one pty pair (`/dev/ptyA`,
  `/dev/ttyA`).  A new session within about 10 s of the end of the last
  gets "Sorry, no ptys" (Oscar's log, section 45).
* `arpa ftp`: `put` works (with `patches/linux-ncp-icp8.patch`: V6's FTP
  server takes the user's data socket as `(U+2 & ~7) + 4`, which is RFC
  354's U+4 only for a U that is a multiple of 8); `get` transfers the
  file, then hangs until ncp-ftp's timeout: V6's server sends its "252"
  on the control connection *before* it closes the data connection
  (TENEX's closes first), and ncpd gives a sender allocation only for a
  read the application has pending (one message, `allocate` in ncpd), while
  ncp-ftp reads the data connection to its end before it reads the control
  connection again.  So V6 cannot send the 252 and does not close: a
  deadlock.  A fix would read the control connection during the transfer
  (a child process for the data, as ncp-telnet has a reader and a writer)
  or let ncpd hold a message for a later read; not done.  `dir` (LIST)
  works: there the server closes the data connection first.  `ls` (NLST)
  puts the names on the control connection without a final reply (Oscar's
  log, section 17).  TENEX's and the V6's
  own FTP clients get files from the V6 fine.
* SU-AI refuses the V6's connections ("Host is Unavailable"; Oscar's log,
  section 47): not looked into here.

# Unix V6.5 (UCB)

The cage's other system: **Unix V6.5**, as aap's v6ken tree (not public)
makes it, with the same NCP.  It runs as **UCB**, host 1 of IMP 34 (98 = 142
octal), on by default (`examples/no-ucb.json` turns it off): `"system":
"v65"` in its host entry.

## What it is

* **Ken Thompson's updated Sixth Edition kernel**: V6 with the "50
  changes" (the diff "between level 6 unix and bell unix" with Mike
  O'Brien's change notes, of the Feb 1980 tape `v6unix_patched`: alarm,
  pause, access, tell, accounting, a run queue, long times, larger
  tables ...), built with the 1977 "V6.5" C compiler of the Users Group
  tape, for a PDP-11/45 with separate I and D space, with your RL driver,
  eight DC11 lines and an RP03 root.
* **the Illinois/NOSC NCP** merged into it (the same as ILLINOIS's:
  github.com/pdp11/network-unix-v6, under a build switch of the kernel): the ACC LH-DH/11 IMP interface, eight pseudo-teletype
  pairs, the NCP daemon, both TELNET servers, the FTP server, the mailer
  and the user programs, all built from the tape's sources for this kernel.
* **2BSD** (the Second Berkeley Software Distribution, May 1979) on top:
  ex/vi 2.1, csh, Mail, the Pascal system, termcap, the 2BSD manual
  pages beside V6's; **Lisp-11** (Princeton 1975, from the UNSW tape), **B**
  (from Ken's V4 sources), the Yale shell and Bill Joy's ashell of 1977.
* One **RP03** pack (SIMH's RR device): root with /usr (36000 blocks), swap,
  /usr/source on the second half; **eight DC11 lines** on the node's tty
  port.

The name: RFC 597 (December 1973) lists UCB, host 1 of the Lawrence Berkeley
Laboratory's IMP 34, as Berkeley's PDP-11/45; Berkeley's later PDP-11
Unix on that IMP was UCB-ING70 (host 2, the INGRES 11/70, 1982 table).
Ken Thompson's kernel changes were made while he was at Berkeley
(1975-76), and 2BSD is Berkeley's.  BERKELEY is a nickname here (in the
1982 table it was UCB-ARPA's).

## Logging in

| Login | Password | |
|---|---|---|
| `root` | none | `/bin/sh`, as on aap's pack |
| `guest` | `guest` | `/bin/csh`, home `/usr/guest` (`.login`: /usr/ucb in the path, `tset -h`: the terminal is a VT52) |
| `ftp`, `FTP` | `foo`, `FOO` | the FTP server's (uid 9, home `/usr/ftp`); upper case for TENEX |

    ./arpa telnet ucb            # login: guest, Password: guest; logout
    ./arpa telnet --vt52 ucb     # for vi on a terminal without VT52 mode (xterm has one)
    ./arpa tty ucb               # one of its eight DC11 lines
    ./arpa console ucb           # the console: a getty (root, no password); the daemons log here

On it: `telnet BBN-TENEX` (or `telnet bbn-tenex`: /dev/net has the names
in lower case too; `^bye` returns), `tn HOST 1` (old TELNET; `^\`
leaves), `ftp HOST`, `sndmsg` (mail to `user@HOST`; the mailer delivers
within 30 s), `msg` to read `~/.mail` (single-letter commands: `h a` the
headers of all, `t 2` RETURN types message 2, `n` the next, `d 2` RETURN
deletes, `o` y writes the mailbox back without the deleted, `q`, `?`), `hosts`,
`netreset HOST`.  (2BSD's `Mail` reads ~/.mail too, but does not know
sndmsg's message separators: it says "No messages".)  vi of 2BSD (ex 2.1, April 1979) has no j, k, l yet: h or ^H goes left,
space right, + or ^N down, - or ^P up.  DEL interrupts
(the backspace key of most terminals sends it); erase is ^H after tset,
kill @.

## What the cage does differently for it

* **image**: the pack is a release file (`ucb-2.tar.xz`, 2.5 MB; `arpa images
  fetch ucb`), packed by `arpa images pack` from a pack that aap's v6ken
  tree and its NCP build make: there is no install from scratch (that
  material is not public).
* **identity and host table**: as for the stock V6, written onto the pack
  from the host before a boot that needs it (`/usr/net/hnames`, the
  /dev/net nodes, the name in sndmsg's and snd's From: line, up to 15
  characters); hnames gets every nickname (V6.5's programs read all of
  it) and /dev/net every name in lower case too.  Tested on this
  36000-block root: icheck and dcheck clean after it.
* **boot** (`v65.ini`): `set cpu 11/45`, `set cpu idle`, the RP03 on RR
  (`set rp disabled`: the two share vector 254), the IMP, `set dci
  lines=8` attached to the tty port, `d sr 1`, `unix` at the boot loader's
  `@`; the system's own /etc/rc starts the daemons (logs on the console;
  a file /etc/nonet leaves them out).  Up when the console has shown the
  NCP daemon's "Unix NCP Initialization" and the getty's login:.
* **stop**: root at the console's getty (or a "root: not found" in a shell
  already there), sync three times, leave the simulator.

## Tests

For a V6.5 host `arpa test` runs the V6 checks above (`msg-ucb` on a DC11
line, with `/dev/rrp0`, the
FTP files in /usr/ftp, and the root's inode 362 that dcheck has always
named on aap's pack ignored), and `linux-telnet2-ucb` (two TELNET sessions
at once), `vi-ucb` (2BSD's vi over the ARPANET as a VT52: the screen with
cursor addressing, a line inserted and written); `soak-ucb` (asked by name
or with `--soak`, and `--deadline 3600`: half an hour idle, then about
300 KB to the other V6 and back by its own ftp, the sums the same, icheck
clean).

## Limits

* Idle it costs about 2.5% of a core (1-4% measured; ILLINOIS 0.4%): the
  guest itself executes some 140 instructions per clock tick, the rest is
  the simulator (the IMP interface's input polling while the NCP has input
  armed, the DC11 lines, many more processes); not looked into further.
* 2BSD's `Mail` does not recognise sndmsg's messages in ~/.mail (they are
  separated by lines of four ^A, not "From " lines): `msg` reads them.
  That is how it was: on Network Unix the ARPANET mail was Rand's and
  NOSC's (sndmsg, the mailer, msg: the ^A format), 2BSD's `Mail` read
  the "From " lines of V6's `mail` and of Berkeley's own network (Berknet's
  netmail); 2BSD has no ARPANET mail.  Both kinds can sit in one ~/.mail.
* `ps` reads kernel tables with the stock V6 layout: it prints garbage on
  Ken's kernel (a rebuild against its proc.h would mend it).
* As on ILLINOIS: `arpa ftp ucb` get hangs at its end; SU-AI refuses.
