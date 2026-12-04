# DEC's files for UTAH-20 (not in this repository)

You need these only to install UTAH-20 from scratch: `arpa images fetch
utah-20` puts the ready RP06 of a release in place (DEC's TOPS-20AN V4,
installed from this tape, with BOOT's `boot.exb` beside it), and a boot
needs nothing else.

`run.sh install` reads DEC's TOPS-20AN Release 4 installation tape; the
boot loaders come from the front end.  Put these files here (or point
TAPES at a directory that holds them):

| File | What | Size | MD5 |
|---|---|---|---|
| `BB-5254D-BM.tap` | TOPS-20AN V4 installation tape for the KL10 (written 6 Jun 1980): file 0 the AN monitor, 1 EXEC, 2 DLUSER, 3 its directory data, 4 DUMPER, 5 the savesets NEW-SYSTEM, NEW-SUBSYS, UETP.LIB.  SIMH tape image in E11 layout. | 18555607 | 29e8957099e78758474ebd5219d4a650 |
| `mtboot.exb` | MTBOOT for the KL10 front end (RSX-20F `.EXB` image), loads the monitor from tape | 23040 | ef48088fbb147c4d9db0bb003de4f0a4 |
| `boot.exb` | BOOT, loads `<SYSTEM>MONITR.EXE` from the RP06 | 23040 | b5362bf71c0671cc998a7dfc0a4eb408 |

All three as in Richard Cornwell's TOPS-20 V4 kit (`t20v4/tapes/BB-5254D-BM.tap`,
`t20v4/bts/mtboot.exb`, `t20v4/bts/boot.exb`); the tape is also on bitsavers
(`magtape/dec_distribs/TOPS-20`).  DEC's notice on its software: "THIS SOFTWARE
IS FURNISHED UNDER A LICENSE AND MAY ONLY BE USED OR COPIED IN ACCORDANCE WITH
THE TERMS OF SUCH LICENSE".
