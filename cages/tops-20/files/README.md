# UTAH-20: TOPS-20AN Release 4 on the network

DEC's TOPS-20AN Release 4 (the ARPANET monitor and programs of 1980,
"TOPS-20AN Monitor 4(3247)", EXEC 4(560)) installed from DEC's own
installation tape, on a KL10 model B with an AN20 IMP interface.  It is
**UTAH-20**, host 3 on IMP 4 (304 octal, 196): the University of Utah's
DECSYSTEM-2060 of the early 1980s (NIC HOSTS.TXT of 5 Mar 1983:
`HOST UTAH-20, 3/4,SERVER,TOPS-20,PDP10,[UTAH]`).  IMP 4 is joined to
IMP 2 (SRI), Utah's neighbour on the real net.

    run.sh install      fresh RP06 from DEC's tape (minutes); ends with a shutdown
    run.sh net          boot, with the AN20 on IMP 4 (../net/imp.sh 4)
    nettest.sh          IMPs 49, 2, 4, System C and UTAH-20 at once: FTP, mail
                        and TELNET both ways, PASS/FAIL lines

DEC's files are not in this repository: see `tapes/README.md`.  Under
arpanet-zoo, `arpa images fetch utah-20` gives the RP06 of such an install
ready (with `boot.exb` in `media/`: `run.sh` boots from it when `tapes/`
has none), so the tapes are needed only for an install of your own.  The
simulator is `pdp10-kl` of our branch of the PDP-10 simulators, which has
the AN20 (`PDP10/kl10_an.c`) and three KL10 fixes TOPS-20 Release 4 needs.

## What the install does

`install.do` (`simh/install.do`, `simh/post.do`): MTBOOT loads the AN
monitor from tape file 0 and builds a new PS: on the RP06 (all defaults);
the mini-EXEC gets the EXEC from tape file 1 (the first `G` reads file 0
and fails, "INTERRUPT AT 0"); DLUSER (file 2) loads the directories (file
3); DUMPER (file 4) restores `<NEW-SYSTEM>` and `<NEW-SUBSYS>` (file 5 holds
three savesets without tape marks between them: each RESTORE goes on with
the next) into `<SYSTEM>` and `<SUBSYS>`.  Then: FTPSER.EXE made readable
(it comes as 777700, and the FTP listener FTSCTL could not start it),
AN-MONSML.EXE copied to MONITR.EXE, OPERATOR (password OPERATOR) and GUEST
(password SECRET: both the well-known defaults, the same on every install
and in the release image; change them with `^ECREATE` if your terminal
lines are reachable from outside), `<SYSTEM>4-CONFIG.CMD` (`TIMEZONE 7`, `HOST 304`) and
`<SYSTEM>HSTNAM.TXT` (from `../userland/hosts.txt`, made by `mkfiles.sh`),
and a shutdown.

## Using it

The console is the terminal of `run.sh`; after the boot it is connected
to the operator's PTYCON subjob: `^C` gives a login.  Terminal lines:
`telnet localhost 12349` (+PORTOFFSET).  About half a minute after the boot
the console says `[NETWORK ON, IMP ON ...]` when IMP 4 is up.

    @LOGIN GUEST SECRET
    @TELNET                         (^Z for TELNET's #; DISCONNECT, QUIT)
    #SRI-AI
    @FTP                            (CONNECT host, LOGIN GUEST SECRET 1, SEND, GET, DIRECTORY, BYE, QUIT)
    @SNDMSG                         (user@host)
    @MS                             (reads <GUEST>MAIL.TXT)

From the TENEXes: `TELNET` `UTAH-20`, `FTP` `UTAH-20`, `SNDMSG`
`GUEST@UTAH-20`.

Stopping: log in as OPERATOR, `ENABLE`, `^ECEASE +0:0:1`, wait for
`Shutdown complete`, then `^\` (twice if the first only ends the do-file)
and `quit`.

## Known faults

* DEC's FTSCTL took a connection that came within ~5 s of the last one
  before it had a job for it and left it hanging (a TENEX SNDMSG to two
  users here lost the second).  The install patches one word of
  FTSCTL.EXE (simh/post.do) so that the job is made first.
* A text file typed into TENEX with COPY TTY: has EOL (037) line ends; on
  TOPS-20 TYPE shows them as `^_`.
* TOPS-20 lives in the present (the simulated front end gives the host's
  date); the TENEXes in 1975.
