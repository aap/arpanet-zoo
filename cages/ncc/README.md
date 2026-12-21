# BBN-NCC: the Network Control Center of 1971, node 0

**BBN-NCC** is host 0 of IMP 5 (BBN), host 5, the address the IMP program
sends every IMP's status reports to (`BBNIMP`, "1ST REPORT MUST GO TO
NCC").  What runs there is **NCC 52**, BBN's Network Control Center program
of 5 November 1971, on a simulated 12K Honeywell 316 with the NCC's own two
devices: the **lamp panel** (32 lamps, one per IMP, 16 switches, an alarm)
and the **log Teletype**, which prints the "ARPA NETWORK LOG" pages.

This is **Oscar Vermeulen's reconstruction**
([github.com/obsolescence/BBN-NCC](https://github.com/obsolescence/BBN-NCC),
December 2026): he extracted the program from BBN's listing, built the two
devices for the H316 simulator, worked out the report formats of 1971 and
1973 and wrote the first converter between them, and the virtual panel.
This cage runs his work as a node of the zoo; what is changed and why is
below.  His `first-plan.md` there is the design record: the NCC's hardware
map, the report formats of 1971 and 1973, what he tried and measured.  The listing itself is in **Dave Walden's archive** of IMP and NCC
code, [walden-family.com/impcode](https://www.walden-family.com/impcode/)
(`ncc52.txt`, its concordance, BBN's TIR-90 on the later NCC software, the
1972 ICCC paper); the BBN documents are not in this repository.

BBN-NCC is **on by default** since December 2026, in `network.json` and
in the historical networks, wherever IMP 5 runs (a segment without IMP 5
leaves it to IMP 5's owner: a placeholder there, never started).
`examples/no-ncc.json` turns it off; `examples/ncc.json` (which turned it
on) is empty now, and the profile `ncc` is an old name of `single`.  What
changed for a running network: IMP 5's configuration gets host interface
0, so IMP 5 must be restarted once (`arpa status` says so: "RESTART"); the
host tables do not change (`"table": false` in network.json; in the
historical ones BBN-NCC already stood where BBN-11X was).

    ./arpa build                   # the H316 with the NCC devices (patches/h316-ncc.patch)
    ./arpa up imp5 imp31 imp49 imp6 bbn-ncc
    ./arpa status bbn-ncc          # NCC believes 3 IMPs up: 5, 6, 31; lamps 5, 6, 31; ...
    ./arpa log bbn-ncc             # its console and its log Teletype ("printer")
    ./arpa tty bbn-ncc             # the log Teletype live (telnet)
    ./arpa console bbn-ncc         # the NCC's console Teletype (its DDT; ^E for sim>)
    ./arpa test ncc-sees-imps      # stops an IMP, waits for its DN, starts it again (3 minutes;
                                   # a plain arpa test only checks that it sees every IMP up)
    ./arpa down bbn-ncc

## What runs

The node's window runs `run.sh`, which starts two processes and stops both:

* **`converter.py`**, in the background: the host's end of the link to IMP
  5's host interface 0 (`ARPA_HOSTPORT`, to `ARPA_IMPHOST:ARPA_IMPPORT`, so
  IMP 5 may run on another machine), and a link to the simulator over two
  UDP ports of the node's own on 127.0.0.1 (the port class `aux`: k = 0
  for the converter, k + 4 for the simulator).  It turns IMP 3050's reports
  of 1973 into NCC 52's report of 1971 (below) and passes everything else
  (the ready line both ways) unchanged.  Log `converter.log`, state
  `converter.json`.
* **the H316** in the foreground, with `ncc.simh` (written by `cage.py` at
  each start): NCC 52 (`ncc52.simh`), the time of day and date (the year of
  the network: 1973, or 1975 in `arpanet-1975`), the IMP version it should
  expect (3050), the limits of the counts it checks, its table of lines
  (from the network's lines), the IMPs it can name that are not in the
  network (dead from the start: see below), and the NCC's two devices: the
  log Teletype on the node's terminal port (`arpa tty`) with a copy into
  `tty1.txt`, which arpa follows as the operator's log `printer` (`arpa
  log`, the web page's log); the panel's state in `panel.status` (lamps,
  switches, alarm; the switch word is read back from `panel.cmd`).

Both are recorded with pid and start time in `procs`; `arpa down` gives
the simulator ^E and `q`, and `run.sh` then stops the converter (TERM, KILL
after 3 seconds).  If the window goes away, `run.sh` stops both; what a run
killed with `kill -9` left behind is stopped at the next start, only if pid
and start time both still match.

**The clock.**  The machine runs at 1 million instructions a second
(`settings.ncc.ips`) tied to the wall clock, sleeping in NCC 52's
background loop (`SET CPU IDLE=732`, `settings.ncc.idle`: the `JMP 721`
that closes the loop 721-732), as the IMPs do in theirs.  Its clock (the
RTC at 100 us, an interrupt every 25.6 ms, 2344 to the minute) therefore
keeps real time: the minute check-ins, the three-minute timeout, the times
on the log pages.  It costs about 0.15 % of a core; the converter less.

**`status`**: `starting` until the panel file exists and the Teletype has
printed its first page; `halted` when the panel file is more than 30 s old
(the simulation stopped); else `up`, net `on` when the converter sees IMP
5's ready line.  The evidence: how many IMPs NCC 52 believes up (from its
own log: the last "IMP n: UP" or "IMP n: DN" of each), its lamps, its
alarm, the converter's count of reports and the IMPs above 31 it passes
over.  `arpa status --json` has all of it as `ncc` (the web page's lamps).

## What NCC 52 sees

A run of the default network with IMPs 5, 31, 49 and 6 (December 2026),
IMP 6 stopped at 01:56:30:

    0154  DECEMBER 21  1973   ARPA NETWORK LOG        PAGE   1

         NCC TIMEOUT RESUMED *****

          IMP  5: UP *****

          IMP  5: VERSION  3050
          IMP  5: HOST 1 UP
          IMP  5: MEM PROTECT OFF
          IMP  5: SS4 ON
         LINE  5: ERRORS MINUS  0/81
          IMP 31: UP *****
          ...
    0155 LINE  4: UP *****
         LINE  5: UP *****
    0157 LINE  4: IN LIMBO *****
    0158  IMP  6: DN *****
         LINE  4: UNKNOWN *****

and its lamps: 5, 6 and 31 lit, then 6 dark and the alarm on.  "HOST 1 UP"
on IMP 5 is the NCC itself (NCC 52 numbers the hosts 1-4); "SS4 ON" and
"MEM PROTECT OFF" are the zoo's IMPs as they are (sense switch 4 for DDT).
NCC 52 knows nothing of IMP 49: see the limits.

## The report: 1973 to 1971

NCC 52 takes one report, code 101, 56 words (BTR, at 3000).  IMP 3050
sends two to host 0 of IMP 5 from its fake host 3: the trouble report
(code 301 in the listing, **303** since BBN's `PATCH.3050`, which the zoo's
`impcode.simh` carries) and the statistics (302), every TRBF ticks; a
trouble report also comes alone when an anomaly changes.  `converter.py`
has the layouts (its docstring); what was learned in the cage:

* **The trouble report has two words per line, not three** (TRBL, 22057
  in the 3050 listing: routing messages sent, then the line word), and the
  line word is the 1971 one: bit 15 down, 14 looped, 8-13 the neighbour,
  0-7 the routing messages missed.  Oscar's converter took the 303 for a
  status message of unknown layout and the 302's second word per line (the
  word throughput) for the neighbour; that is why his NCC printed
  "CONNECTED TO IMP 0".  With the 303's line words NCC 52 knows each line.
* **NCC 52 subtracts 1000 (octal)** from the free, S+F and REAS counts
  before it compares them with its limits (121-126): the converter adds
  it.  Its limits are those of a 12K IMP of 1971 (free 26-36); IMP 3050
  on a 16K machine has about 76 buffers free when idle, so the cage sets
  the free list's to 40-99 (`settings.ncc.limits`).
* **Word 12** is the number of routing messages sent per line in the
  interval, against which NCC 52 sets each line's missed ones ("LINE 3:
  ERRORS MINUS 15/94"): the converter gives the largest of the lines that
  are up; a dead line is given as having missed all of them, which NCC 52
  does not print as errors (its DOWN is the news).
* **One report a minute.**  NCC 52 had one a minute from each IMP; the
  zoo's IMPs send every 10 seconds (their RTC counts 20 us where BBN's
  counted 100).  The converter passes the first report of an IMP at once,
  then one a minute with the minute's counts added up (`--every`), and a
  trouble report that comes alone (an anomaly) at once.
* **Its version (NOMVER, 114) is 3050**, else every IMP's first report
  would be logged as a version change.

## Limits

* **IMPs 1-31 only.**  NCC 52 checks the leader against 040300 under the
  mask 177740: IMP numbers have five bits.  It drops the reports of IMP 34
  and 49 (default network) and of every IMP above 31 (the historical
  networks have many) without a word; the converter passes a line to such
  an IMP as no line (NCC 52 would print it every minute as "CONNECTED TO
  IMP 17", 49 modulo 32 - MITRE's number in 1973).  Its panel has 32 lamps.
* **Its table of lines** (MODLNS, 32 entries, modem*32 + IMP per byte) is
  made from the network's lines between IMPs 1-31; a network with more
  lines than that keeps the first 32 (`ncc.simh` names the others).
* **The IMPs it can name that are not in the network** would each be
  declared DN at the first scan (its timeout scan goes over 1-31).  The
  cage stops NCC 52 at its background loop after INIT (which clears the
  tables) and sets their timeout counters to 4, past "DN": the scan sets
  them back to 3 without a word.  IMPs of the network that are not running
  are declared DN, as they should be.
* **Line state is half the story.**  NCC 52's lines come from both ends'
  reports and its transition table; a line to an IMP that is not running
  goes IN LIMBO, then UNKNOWN.
* **Not the 1973 NCC.**  BBN's NCC of 1973-75 (host 0 of IMP 40 in RFC 597
  and the 1975 surveys) was a later program for a later report; none of it
  is here.  In the historical networks BBN-NCC is NCC 52 on host 0 of IMP
  5, `earlier`: where the IMP program sends the reports (`BBNIMP`); BBN-11X,
  which RFC 597 has there "for #69, 12/73", is left out for it.
* The 303's restart, halt and trap words are not passed (NCC 52's report
  has no place for them); its 1971 anomaly bits mostly mean what the 3050's
  do (the hosts, statistics, trace, switches), but its "ARV STAT" and
  "RELOADED FROM NET" are the 3050's VDH and OVERRIDE bits.
* The NCC's console Teletype (DDT) is the window: `E 1000` examines (see
  Oscar's first-plan.md); the Teletype at 9600 baud (`ktime`/`ttime`).
* The H316 cannot be throttled by percentage with this program (`SET
  THROTTLE 15%` never gets past INIT, as Oscar found); `SET CPU IDLE`
  replaces that, and `SET THROTTLE 1000/1` also works.

## The simulator

One H316 binary serves the IMPs and the NCC (the NCC's devices are
disabled unless a configuration enables them; the IMPs' configurations do
not), built by `arpa build` from the open-simh source with two patches of
this cage:

* `patches/h316-ncc.patch`: Oscar's NCC devices (`H316/h316_ncc.c`, the
  panel at 030/031 and the log Teletype at 010, the TTY interrupt shared
  between the console and TTY1 in `h316_stddev.c`), with his diagnostic
  words dropped, both devices disabled by default, the panel's files named
  by the environment (`NCC_PANEL_STATUS`, `NCC_PANEL_CMD`; the defaults are
  his `/tmp/ncc-panel.*`), the status file rewritten on a change and once a
  second (with `TIME`), the panel's service counted in instructions under
  `SET CPU IDLE`, and `SET TTY1 COPY=file` (the printer to a file as well as
  to telnet viewers).
* `patches/h316-idle-rtc.patch`: with `SET CPU IDLE` the RTC leaves simh's
  calibrated timer.  At the NCC's RTC interval (100 us, 312 updates a
  second, slower than the host's tick) simh made the RTC its calibrated
  timer, which nobody calibrates in idle mode: the delays overflowed,
  simulated time ran backwards and NCC 52 never got past CLKON.  Oscar's
  `h316-rtc.patch` (an instruction-driven RTC, for `SET THROTTLE`) solved the
  same; it is not used here (two of its hunks conflict with the idle patch,
  and idling covers what it was for).  The IMPs (1562 updates a second)
  were never affected; their CPU is the same with the new binary.

## Files

    cage.py             the cage (ncc.simh, status, the NCC's view for the web page)
    run.sh              the window: converter and H316, procs
    converter.py        IMP 3050's reports to NCC 52's (Oscar's, per IMP, the 303's line words, a minute's counts)
    ncc52.simh          NCC 52 as deposits, from extract_ncc52.py (Oscar's, unchanged)
    extract_ncc52.py    makes ncc52.simh from the listing (ncc52.txt of walden-family.com/impcode)
    ncc52.coverage.txt  what the extraction found, its checks and its one correction
    panel.py            Oscar's virtual NCC panel (tkinter), optional: panel.sh
    panel.sh            runs panel.py on this node's files and printer port

`tests/ncc.py` (`arpa test --ncc`) checks the converter on captured reports
(`tests/ncc/reports.jsonl`) and, with the binary, that NCC 52 takes them;
`arpa test ncc-sees-imps` the whole thing live.

## The panel

`cages/ncc/panel.sh` runs Oscar's panel (`panel.py`: the 32 lamps with
their IMPs' names, the switches, the alarm, the printer on a sheet of
paper beside them) on this node: `NCC_PANEL_STATUS`, `NCC_PANEL_CMD` and
`NCC_PANEL_PRN_PORT` from the node's `env.sh`.  It needs Python's tkinter
(Debian/Ubuntu `python3-tk`) and a display; `NCC_PANEL_FULLSCREEN=0` for a
window.  Its labels are those of 1971 (lamp n is IMP n).  The fonts it
prefers (Swiss 721, Teletype33) are in Oscar's repository, not here; it
falls back to what Tk has.  The web page's Lamps tab shows the same lamps
in a row above the IMPs (doc/web.md).
