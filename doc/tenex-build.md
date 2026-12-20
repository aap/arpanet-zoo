# Building PDP-10 programs on TENEX, over the ARPANET

`tools/tenex-build` does for TENEX what `tools/its-build` (doc/its-build.md)
does for ITS: it sends the sources from Linux to a TENEX host of the network
by FTP, assembles, loads and saves the program there in a TELNET session --
the lines one would type to the EXEC, MACRO, LINK10 or LOADER -- and fetches
the products back by FTP.  Everything goes over the simulated ARPANET, from
the Linux NCP host (linux-ncp's `ncp-ftp` and `ncp-telnet`).  The case it was
made for: MACRO-10 itself, the DEC assembler as BBN and IMSSS ran it on
TENEX, built from its 1975 source and then made to assemble itself.

## Quick start

BBN-TENEX is on IMP 49, the Linux host's IMP: one IMP is enough.

    ./arpa up imp49 linux bbn-tenex      # (or all)
    ./arpa status bbn-tenex              # wait for "net on"
    mkdir out && cd out
    ../tools/tenex-build -s ../run/ext/tenex-zoo/ext/tenex/cusps \
        -s ../run/ext/tenex-zoo/ext/tenex/deccusps ../examples/tenex-build/macro

which prints (BBN-TENEX fresh from the release image, on a laptop)

    tenex-build: sent .../deccusps/helper.mac as HELPER.MAC (692 words, text)
    tenex-build: sent .../cusps/macro.mac as MACRO.MAC (57477 words, text)
    tenex-build: sent .../deccusps/c.mac as C.MAC (17681 words, text)
    tenex-build: building (18 lines typed to TENEX)
    tenex-build: fetched MACRO.REL as ./macro.rel (13392 words)
    tenex-build: fetched HELPER.REL as ./helper.rel (222 words)
    tenex-build: fetched MACRO.SAV as ./macro.sav (11279 words)
    tenex-build: fetched MACRO2.REL as ./macro2.rel (13392 words)
    tenex-build: done in 132 s; the session: ./tenex-build.log
    cmp macro.rel macro2.rel                # the new MACRO assembled itself: the same

Of that, logging in and deleting the files of the run before take 14 s,
the sources (75850 words) 33 s, the build (two assemblies of MACRO, LINK10,
SAVE) 50 s, fetching the four files 35 s.  `tenex-build.log` has what TENEX
printed.  One file alone, assembled into `NAME.REL`:

    tools/tenex-build -m hello.mac                       # by MACRO (53A); hello.rel comes back
    tools/tenex-build -m --with MACRO50 hello.mac        # by MACRO 50

Options: `-H HOST` (default bbn-tenex; SRI-AI has the same userland, not
tried), `-u NAME -p PASSWORD -a ACCOUNT` (default GUEST SECRET 1: the
build happens in that user's directory), `-s DIR` (where sources are looked for; repeatable,
the first that has a file wins), `-o DIR` (where products go), `-f FORMAT`
(of the fetched files, below), `--put FILE`, `--get NAME.EXT` (more
transfers), `--verify` (each file sent is fetched back and compared, each
product fetched twice), `-v` (show the TELNET session), `--keep` (keep the
work directory).  Exit status 0: built and fetched; 1: the build complained
(MACRO's, LINK10's, LOADER's or the EXEC's lines are printed); 2: anything
else (TENEX down, a transfer failed, a source missing -- with the reason).

## Recipes

A recipe is the lines one types, in the order one types them, each after
the prompt it is typed at: `@` for the EXEC, `*` for the program the EXEC
started (MACRO, LINK10, LOADER, TECO all prompt with `*`); `$` is altmode,
`#` begins a comment.  The prompt is not typed, it says where the line goes:

    @MACRO50
    *ZOO_ZOO
    @RESET
    @LOADER
    *ZOO$
    @SAVE 20 777 ZOO.SAV
    @RUN ZOO.SAV

(`tests/tenex-build/zoo`, `arpa test tenex-macro-build`).  How the typing goes:
after each line the tool waits for the next prompt with a second of quiet;
before an `@` line a program still waiting at its `*` gets a control-C; a
line that ends in altmode gets no RETURN (LOADER and TECO act on the
altmode); the EXEC's `[New file]` and `[Confirm]` are answered with a RETURN.
`RESET` throws away the EXEC's fork of the last program: without it LOADER
or LINK10 would load on top of what the fork still has (EXEC 1.54 keeps a
program stopped by control-C).

From the recipe the tool works out what to send and what to fetch:

* sent: each input of a MACRO or FAIL command line (`BIN,LST_IN1,IN2`,
  default `.MAC` or `.FAI`), each file LINK10 or LOADER loads (default
  `.REL`), each file TECO reads (`ER`, `EB`), each file the EXEC is told
  to `RUN` -- unless a line before makes it.  Looked for in the `-s`
  directories and the recipe's own, case ignored: `MACRO.MAC` is
  `macro.mac`.  Names with a directory (`<SUBSYS>`) or another device are
  TENEX's own and not sent.
* fetched: what `SAVE` and `SSAVE` write, and the binary of each assembly
  (not the listing: `--get NAME.LST`).
* deleted first: every version of each of these names (and of what TECO
  writes) that is in the directory, then `EXPUNGE`: each build starts
  afresh and old versions do not fill the directory (GUEST may have 1024
  pages).

The EXEC acts on each field of a command as it is typed (recognition), and
after a `?` it takes the rest of the line as new commands -- `@RUN
NOFILE.SAV` typed blindly becomes `RUN NOFILE.` (refused), then `SAV`, ...
So the tool types the EXEC's lines a character at a time and stops at the
first `?` the EXEC prints; the build stops there (status 1, "the EXEC
refused ...").

## MACRO-10 for TENEX

`examples/tenex-build/macro` builds **MACRO 50(334)-1**: DEC's MACRO-10
version 50 edit 272 with edits 274 and 334, merged with BBN's TENEX changes
by Crossland in April-May 1975 (`<SOURCES>MACRO.MAC;2`, 21 May 1975), the
file `cusps/macro.mac` of the tenex repository (tenex-zoo's `ext/tenex`;
`deccusps/macro.mac` is DEC's 50(272) before the merge).  It is a TOPS-10
program: on TENEX the UUOs go to PA1050, the compatibility package; its one
JSYS (STDIR) turns `[<DIRECTORY>]` in a command into a "PPN".  The TENEX
changes: the `ASSIGN` pseudo-op and the user-mode opcodes UMOVE..UMOVES,
"PAGES USED" instead of K, all of core taken at the start, the `<DIR>` names.

With it goes DEC's HELPER 5(41) (`deccusps/helper.mac`, its `.REL` loaded
with every DEC program for `/H`; needs `deccusps/c.mac`), with a TENEX edit
":1": when there is no help file under the caller's name it tries the name
assembled in, which in this copy is LINK10's.  The recipe changes it to
MACRO with TECO on TENEX, as it was in MACRO's copy.

What the recipe does, and why:

| Lines | |
|---|---|
| `@TECO` ... `*EX$` | HELPER's LINK10 becomes MACRO (TECO 1.29: one altmode executes, `N` searches on through the pages) |
| `@MACRO50`, `*MACRO_MACRO.MAC`, `*HELPER_C,HELPER` | assembled by MACRO 50 (`<SUBSYS>MACRO50.SAV`; `MACRO`, 53A, gives the same but for one word of the name block).  MACRO.MAC alone, with `TEMP` (TMPCOR) on: `cusps/macro.par` (`TEMP==0`) belongs with `macro.10x` (below) |
| `@LINK10`, `*MACRO,HELPER/SYMSEG:HIGH/G` | LINK10, because LOADER 57 stops at MACRO's `.REQUEST REL:HELPER` (`?REL UNAVAILABLE`: TENEX has no REL:); the symbols at the end of the high segment |
| `@SAVE 20 677777 MACRO.SAV` | SAVE takes addresses (SSAVE takes pages): every word not zero from 20 to below PA1050's pages at 700000 |
| `@RUN MACRO.SAV`, `*MACRO2_MACRO.MAC` | the new MACRO assembles itself |

**The proof.**  `MACRO2.REL`, made by the new MACRO, is `MACRO.REL`, made by
MACRO 50, word for word.  And the program is the one IMSSS ran: the IMSSS
tape (tenex-zoo's `ext/imsss`) has `files/exec/macro.sav.1`, MACRO
50(334)-1; its code and data, 400010-420071 (MACRO and HELPER), and its
job data area are those of ours word for word.  What differs (8 words up
to 420171, and the symbols):

* the symbol table: IMSSS's has a newer JOBDAT.REL's module (`%JOBDT` 440
  against 431, a few other `.JB` symbols) and a `PAT..` that DDT puts
  there, so it is ten words longer and starts 300 (octal) words lower; so
  do the words that say where it is and where the high segment ends
  (`.JBSYM` and `.JBHRL`, 116 and 115, and their copies at 400006 and
  400003);
* 400007, `.JBHGA` (the high segment's first page), which IMSSS's newer
  LINK filled in;
* 420170, just below IMSSS's symbol table: the name GETSYS (in RADIX50),
  left there when the table moved;
* 45 and 130, which a run of the program had set when IMSSS saved it.

The same tape's `files/mon/macro.sav.2` (= `files/subsys/macro.sav.2`) is
that file with one instruction patched in DDT (416326, PUSHJ to JRST).
System C's `<SUBSYS>MACRO50.SAV` (from build-tenex) is the same code loaded
by LOADER without HELPER: `.HELPR` undefined (`.JBERR` 1), the call to it
a `PUSHJ P,0`, the symbols in the low segment.

With `cusps/macro.par` first (`*MACRO_MACRO.PAR,MACRO.MAC`) MACRO.MAC
assembles too, without TMPCOR: the high segment ends at 417660 instead of
417715, the low segment 3 words sooner.  `cusps/macro.10x` is the older
BBN TENEX MACRO, 47(113)-3 (Plummer and Murphy, edits to 28 March 1974 by
Tomlinson); `cusps/macro.run`, the RUNFIL file that went with it, is
damaged in the archive: its first
words say `MACRO`, `MACRO=MACRO.PAR,MACRO.10X`, control-Z, `LINK10`, the
rest does not decode.  `cusps/smacro.run` (SUMEX) makes a MACRO with
STENEX's symbols already in it (assemble STENEX, `REE`, `SSAVE 0 677`).

## What goes over the net, and the formats

On the net a file goes as 36-bit words: FTP `TYPE I`, `BYTE 36`, which
TENEX's FTPSRV 1.43 stores and retrieves as 36-bit bytes and linux-ncp's
`ncp-ftp` keeps as nine octets for two words (an odd last word in five,
its last four bits zero).  To do the same by hand:

    ./arpa ftp bbn-tenex          # then:
    login GUEST SECRET 1
    type i
    byte 36
    put macro.mac.net MACRO.MAC
    get MACRO.SAV macro.sav.net
    bye

On TENEX a text file is five 7-bit characters a word, the low bit zero,
lines ending in CR LF.  The tool sends a text file so (a file whose octets
are all below 200 octal: LF without CR gets one, the last word is filled
with NULs, which MACRO skips), as 36-bit words: the file has byte size 36
and its length in words, which MACRO and TECO read like any text file.  That is faster than `TYPE A` (NVT text, 8 bits a
character, CR LF: `macro.mac` in 55 s instead of 23 s) and gives the same
assembly.  Any other file is taken as 36-bit words in the evacuate format.

What comes back is written in the format `-f` names, the first under the
plain name, the others with the format added (`-f its,a5,oct`:
`macro.sav`, `macro.sav.a5`, `macro.sav.oct`):

| `-f` | |
|---|---|
| `its` (default) | the ITS "evacuate" format of the nts tools and its-build (`_tools/pdp6common.c`, `cat36 -Wits`): a word whose low bit is clear is five 7-bit characters, one whose low bit is set five octets 0360+... |
| `a5` | five octets a word, 7+7+7+7+8 bits, the word's low bit at the top of the fifth: TENEX's own files as DUMPER and tenex-zoo's mini-dumper write them (`cat36 -Wascii`, tenex-zoo's `lib/cmp36.py`); squoze's `run10` loads a SAVE file in this form |
| `oct` | one word a line, twelve octal digits |
| `net` | as FTP left it: nine octets for two words |

The products:

* **`.REL`**: LINK10/LOADER relocatable binary, DEC's block format (blocks
  of type, count, relocation word, data: name, code, symbols, high segment,
  `.REQUEST`, start address, end).
* **`.SAV` from `SAVE`** (the EXEC's SAVE, TENEX's "non-sharable" save):
  blocks of an IOWD `-n,,address-1` and n words, one for each run of
  words that are not zero, both segments in one file; then the entry word,
  `JRST start` (254000,,start).  The same as a TOPS-10 `.SAV` (but that
  holds the low segment only).  `macro.sav`: 35 blocks, 11279 words,
  entry 410445.
* **`.SAV` from `SSAVE`**: TENEX's sharable save: a directory page (word 0
  `1000,,n`, then n words `access+page,,file page`, then the entry vector)
  and the pages themselves.

## Logging in, the directory, jobs left behind

The default is GUEST (password SECRET, account 1), which may write its own
directory, 1024 pages.  The build's files stay there after a run (for a
look with `arpa telnet bbn-tenex`), until the next run deletes them.  One
build at a time per directory: the files have fixed names.

Closing an NCP TELNET connection does not log the job out on TENEX: it
detaches it, and it stays.  The tool logs out at the end of each run; a
run that is interrupted or cut off leaves its job detached.  The tool notes
its jobs in the runtime directory (`run/tenex-build/`) while they last, and
the next run logs out those that are still there detached
(`logged out job 3, which an earlier run left detached`) -- and no other
job of the user's.  Twenty runs one after the other of the `arpa test`
build (30 s each) left no job on TENEX and no connection open in ncpd.

## Tests

`arpa test linux-ftp-bbn-tenex`: a text file (TYPE A) and 301 words of all
bit patterns (TYPE I, BYTE 36) put into GUEST's directory, fetched back,
compared, deleted.  `arpa test tenex-macro-build`: `tests/tenex-build/zoo`
(MACRO 50, LOADER, SAVE, RUN; the program says HELLO FROM THE ZOO), the
`.REL` and `.SAV` compared with `tests/tenex-build/zoo.rel` and `zoo.sav`
word for word.  Both need BBN-TENEX and the Linux host up.

## Limits

* Programs that prompt with something other than `*` (RUNFIL's `COMMANDS
  FROM FILE:`, DUMPER's questions) are not waited for: the tool waits for
  `@`, `!` or `*` at the start of a line.
* A program's messages are recognised by their form (`?...`, `%...`,
  MACRO's error lines with their flags and location, `UNASSIGNED`,
  `MULTIPLY DEFINED`, `UNDEFINED` ...); others pass as text in
  `tenex-build.log`.
* Sources are sent every time.
* Universal files (`.UNV`) a recipe makes are not fetched unless asked
  (`--get`): their names are in the sources, not the command line.
