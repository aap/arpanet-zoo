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
* **stop**: V6 has no shutdown.  The cage gets the console back to root's
  shell (DEL, `^bye`, `bye`, or `root` at a login prompt), types `sync`
  three times and leaves the simulator.  `icheck` and `dcheck` of the next
  boot are clean (`arpa test v6-restart-illinois` checks it).

## Tests

`arpa test` runs the V6 checks of `tests/v6test.py` for every V6 node that
is up (with BBN-TENEX, an ITS and a second V6 when they are up too):
`linux-telnet-illinois`, `linux-ftp-illinois` (put), `telnet-`, `ftp-` and
`mail-` both ways with BBN-TENEX and between two V6, `telnet-illinois-mit-ai`,
and `v6-restart-illinois` (arpa down and up, then `icheck` and `dcheck`).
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
* The clock is not set at boot (V6 prints dates of 1 Jan 1970).
