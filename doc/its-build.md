# Building PDP-6 and PDP-10 programs on ITS, over the ARPANET

`tools/its-build` sends MIDAS sources from Linux to an ITS host of the
network by FTP, assembles and links them there in a TELNET session -- the
lines one would type to DDT, MIDAS and STINK -- and fetches the products
back by FTP.  Everything goes over the simulated ARPANET, from the Linux
NCP host (linux-ncp's `ncp-ftp` and `ncp-telnet`), as a person at a TENEX
or at MIT's own machines would have done it.  The case it was made for:
the MIT PDP-6 non-timesharing system (github.com/PDP-6/nts: DDT, MIDAS,
TECO, STINK, LISP, MACDMP), whose programs are rebuilt with the old
`MIDAS;TS 73` and `MUDSYS;TS STINK` that the ITS of the release images
has (both from the its repository's build).

## Quick start

    ./arpa up imp6 imp31 imp5 imp49 linux mit-ai    # (or all): 4 IMPs, Linux, MIT-AI
    ./arpa status mit-ai                            # wait for "net on"
    mkdir out && cd out
    ../tools/its-build -s ~/src/nts/syseng ../examples/its-build/midas-d256

which prints (MIT-AI fresh from the release image, on a laptop)

    its-build: made the directory NTS; on ITS
    its-build: sent /home/.../syseng/AIO.R25 as NTS;AIO R25 (2352 words)
    its-build: sent /home/.../syseng/MIDDPY.R1 as NTS;MIDDPY R1 (490 words)
    its-build: sent /home/.../syseng/MACTAP.F68 as NTS;MACTAP F68 (2606 words)
    its-build: sent /home/.../syseng/mactap.10-5 as NTS;MACTAP 10-5 (2563 words)
    its-build: sent /home/.../syseng/midas.x50 as NTS;MIDAS X50 (29938 words)
    its-build: building (13 lines typed to ITS)
    its-build: messages from the build:
        UGA 5236 CLKCHN
    its-build: fetched NTS;MIDAS D256 as ./midas.d256 (10511 words)
    its-build: errors in 117 s; the session: ./its-build.log

STINK's `UGA` (an undefined global, CLKCHN) and exit status 1: the
repository's `mactap.10-5` is not the one this recipe was run with (see
"The nts programs"); with that one (a copy in a directory given first)

    ../tools/its-build -s ../fixed -s ~/src/nts/syseng ../examples/its-build/midas-d256
    cmp midas.d256 ~/src/nts/system/midas.d256       # the same, octet for octet

`its-build.log` has what ITS printed (MIDAS's constants areas, STINK's
answers).  One file alone, assembled by MIDAS into `FN1 BIN`:

    tools/its-build -m path/to/hello.1                    # the system's :MIDAS (458)
    tools/its-build -m --with ':MIDAS;73' path/to/hello.1 # the old one; hello.bin comes back

Options: `-H HOST` (default mit-ai; any ITS of the network), `-d DIR` (the
directory on ITS, default `NTS`, made if it is missing), `-u NAME` (the
login name, default the directory's), `-s DIR` (where sources are looked
for; repeatable, the first that has a file wins), `-o DIR` (where products
go), `--put FILE`, `--get "FN1 FN2"` (more transfers), `--verify` (each
file sent is fetched back and compared, each product fetched twice), `-v`
(show the TELNET session), `--keep` (keep the work directory).  Exit
status 0: built and fetched; 1: MIDAS or STINK complained (their lines
are printed); 2: anything else (ITS down, a transfer failed, a source
missing -- with the reason).

## Recipes

A recipe is the lines one types, in the order one types them: DDT
commands (they start with `:`) and the lines the program a command starts
reads, `$` for altmode.  `examples/its-build/` has the owner's own, as he
kept them on his ITS (`NTS;XX MIDAS` and so on, run there with `:XFILE`):

| Recipe | ITS file | Builds |
|---|---|---|
| `midas-d256` | `NTS;XX MIDAS` | `MIDAS D256`: AIO R25, MIDDPY R1, MACTAP 10-5, MIDAS X50 (and MACTAP F68, not linked) |
| `midas-d40` | `NTS;YY MIDAS` | `MIDAS D40`: AIO R23, MACTAP REL10 (made by `midas-d256` or `teco-parts` before), MIDAS X40 |
| `midas-u35` | `NTS;ZZ MIDAS` | `MIDAS U35`: AIO R24, MIDDPY, `MACTAP BIN` (a file no recipe makes), MIDAS X35 |
| `teco-d256` | `NTS;XX TECO` | `TECO D256`: TECO6 MOBY with TECOD REL, LPT REL11, MACTAP REL10 made before |
| `lisp-u256` | `NTS;XX LISP` | `LISP U256`: LISPD XX, LISP XX, MACTAP REL, LPT REL6 |
| `teco-parts` | (ours) | TECOD REL, LPT REL11, MACTAP REL10 for `teco-d256` |
| `ddt` | (ours) | DDT 16K (DDT X40), DDT D16K (DDT X50D), NTSDDT BIN (NTSDDT N77H) |

    :midas;73
    NTS;AIO REL_AIO R25            MIDAS: output_input (AIO REL from AIO R25)
    ...
    :mudsys;stink
    MNTS;AIO REL$L$$MMIDDPY REL$L$$MMACTAP REL10$L$$MMIDAS REL$L$$MMIDAS D256$Y$$

STINK's commands end with altmode altmode: `M` names a file, `$L` loads it,
`$Y` writes the linked program to the file named last and STINK kills
itself (SYSEN2;STINK 121T, DUMPY: a `JRST 1`, then the core image as
blocks of `-n,,address` and data, then the symbols).  From the recipe the
tool works out what to send (each MIDAS input, looked for in the `-s`
directories: `AIO R25` is `aio.r25`, case ignored) and what to fetch (what
STINK writes with `$Y`; without STINK, what MIDAS writes).  Several recipes
on the command line are typed one after the other as one
(`its-build teco-parts teco-d256`).

How the typing goes: after a line that the next line answers (`:midas;73`,
then MIDAS's command), the tool waits until ITS has been quiet for two
seconds (MIDAS 73 and STINK ask without a prompt); after the others until
DDT's `*` is back (a program that ends says `:KILL`).  `:TCTYP NOMORE`
comes first, as in the owner's recipes, so that nothing waits at --MORE--.

## The nts programs, rebuilt

Verified word for word (and octet for octet, in the evacuate format) on
MIT-AI against the files of the nts repository:

| Product | Recipe | Result |
|---|---|---|
| `midas.d256` | `midas-d256` | identical to `system/midas.d256`, with MACTAP 10-5 as it is on the owner's ITS: there it has `ELSE APRINT",[.ZZSW"=0`, the repository `ELSER APRINT",...` (edited after the build: the repository's version gives STINK's `UGA 5236 CLKCHN` and a program 3 words longer from APRET1 on) |
| `teco.d256` | `teco-parts teco-d256` | identical to `system/teco.d256`, with `TECO6 MOBY` as on the owner's ITS: `teco6.64k` with `MOBY==740000` and the YANK8 fix (`;;TLNN FF,7R`, `;;JRST YANK4`), a file the repository does not have; TECO DUMMY is `teco.dummy`, LPT 11 is `LPT.11` (not `lpt.11`) |
| `ddt.16k` | `ddt` | identical to `system/ddt.16k` (DDT X40, MIDAS 73's absolute output with its loader) |
| `ddt.d16k` | `ddt` | identical to `system/ddt.d16k` (DDT X50D) |
| `ntsddt.bin` | `ddt` | assembles; no file of the repository to compare with (`system/ddt.x256b` is another DDT: 3485 words, ours 3539) |
| `midas.d40` | `midas-d40` | builds (STINK says nothing); no file of the repository to compare with (`nts.midas.d16k` is AIO R23, MACTAP TD10 and MIDAS X40 by `syseng/build`, another recipe) |
| `midas.u35`, `lisp.u256` | `midas-u35`, `lisp-u256` | not tried: `MACTAP BIN` comes from no recipe, and `LISP XX` on the owner's ITS differs from `lisp/lisp.x67` in some 200 places |

`ddt.256k` and `ddt.d256k` are the same sources with `MOBY==740000`
instead of `MOBY==0` (the line is there, commented out): a copy with that
line changed, in a directory given first with `-s`.

## What goes over the net, and the formats

On Linux the files are in the ITS "evacuate" format of the nts tools
(`_tools/pdp6common.c`, `readwits`/`writewits`; Lars Brinkhoff's `cat36
-Wits`): a word whose low bit is clear is five 7-bit characters, with LF
standing for CR LF and 0356 for a lone CR, 0200+c for rubout-c; a word
with the low bit set is five octets, 0360 + its top four bits and four
octets.  `its-build` reads and writes exactly that (`lib/netbuild.py` has
a copy of the two functions): the same words give the same file as the
owner's tools.

On the net a file goes as 36-bit words: FTP `TYPE I`, `BYTE 36`, which
linux-ncp's `ncp-ftp` keeps as nine octets for two words (an odd last word
in five octets, its last four bits zero).  So a source arrives on ITS as
exactly the words `mkdectape` would put on a DECtape, and a product comes
back word for word.  To do the same by hand:

    ./arpa ftp mit-ai            # then:
    user NTS
    type i
    byte 36
    put aio.r25.net "NTS;AIO R25"      (names with blanks in double quotes)
    get "NTS;MIDAS D256" midas.d256.net
    bye

with the conversion between the two formats by `tools/its-build`'s
functions, or `cat36 -Wits -Xbin` and `cat36 -Wbin -Xits` (Lars's
encoding of text differs in places, not the words).

What is not kept exactly: a text file whose length is not a multiple of
five characters gets the rest of its last word filled (with rubouts, as
`readwits` fills it; ITS's own programs fill with ^C).  `its-build` sends
it so; a text file fetched back with `--get` comes back with that fill.
Text in `TYPE A` (8-bit NVT ASCII, CR LF) works too (`arpa ftp`'s default),
but loses the fifth bit of the word (bit 35, set in line-numbered files)
and anything that is not 7-bit text.

## What it needed

ITS's FTP server had never worked over NCP on these packs (the its
repository's ITS uses TCP).  Four fixes, all in this repository:

* `SYSBIN;FTPS BIN` (FTPS 336), patched by `cages/its` with DDT like the
  user TELNET (`patches/its-ftps-ncp.patch` is the source form): started
  by NETRFC for socket 3, it listened on socket 516 octal (its SNAME,
  'RFC003, was overwritten by a `MOVE A,C`), and each data connection
  failed with `454 Can't connect to your socket` (a `TLZ A,777000` made
  net 10 of ITS 1652's host numbers net 2).  `arpa install` and `arpa
  images fetch` apply it; the old file stays as `SYSBIN;FTPS OBIN`.
* `patches/h316-repeat.patch`: the IMP repeated its ready line to the host
  once a second as a flag-only datagram, also between two packets of a
  message going to the host; the host took that as the end of the message
  and filled the missing packet from an old buffer.  Big transfers lost a
  packet in about one message of a hundred (seven of ten transfers of 134
  KB came back wrong); the repeat now waits for the end of a message.
* `patches/linux-ncp-36.patch`: ncpd sent 36-bit data only in units of
  nine octets, so a file with an odd number of words never finished
  (`STOR` hung); and ncp-ftp now sends 954 octets a message instead of
  198, five times as fast (30000 words in about a minute).
* `patches/linux-ncp-quote.patch`: ncp-ftp takes a name in double quotes,
  for ITS's two-word file names.

Logging in: ITS asks for no password; `:LOGIN NTS` makes the name, the
directory is made by opening `NTS;..NEW. (UDIR)` (the tool does it when
`:LISTF` says NON-EXISTENT DIRECTORY).  A session that ended without
`:LOGOUT` leaves a detached tree, and the next `:LOGIN` with that name
asks `--Attach Your Detached Tree--`: the tool takes the tree over,
stops what runs in it with control-Z (a program waiting for terminal
input, as MIDAS 73 for its command line, takes control-G as input) and
logs it out, then logs in afresh.  Twenty runs one after the other of the
`arpa test` build (23 s each) left no job on ITS and no connection.

## TELNET and control-Z

Control-Z is ITS's "call DDT" character: it stops the program and gives
the DDT above it (at the herald, a fresh DDT to log in with).  `arpa
telnet` (linux-ncp's `ncp-telnet`) passes it on like any other
character: its only character of its own is control-], which closes the
connection.  `arpa console` is tmux, whose prefix is control-B.  `arpa
tty` runs the system's `telnet` to a terminal line, whose escape is
control-] as well.  (Not tried here: a Unix telnet in line mode with
`localchars` may take control-Z as its own suspend key; `toggle
localchars` at its `telnet>` prompt, or a client whose escape is not
control-Z, `telnet -e '^]'`, leaves it to ITS.)

## Limits

* One build at a time per directory (the files are fixed names).
* MIDAS's messages are recognised by their form (error lines are
  `LABEL+n  ADDR  PAGE.  LINE  text`) and STINK's by their three letters
  (UGA, MDG, UND, CKS ...); a message of another form passes as text in
  `its-build.log`, not as an error.
* Sources are sent every time (30000 words take about a minute).
* The published images of MIT-DMS, MIT-AI and MIT-ML do not have the FTP
  server patch yet: `arpa images fetch` patches it on the fetched packs (a
  private boot, a minute or two); `arpa images pack` then carries it.

TENEX: `tools/tenex-build`, doc/tenex-build.md (the formats, the TELNET
session and FTP are shared, in `lib/netbuild.py`).
