# MIT-MULTICS: Multics behind an NCP front end

**MIT-MULTICS**, ARPANET host 6 (IMP 6, MIT, host interface 0), as in the
1972-73 map.  What runs there is not MIT's Multics of 1972 (a GE 645, of
which no software survives in runnable form) but **Multics MR12.8**, the
release the Multics restoration made in 2023 from Bull's last one (MR12.5,
1992), in the public QuickStart kit, on the **DPS8M** simulator of a
Honeywell DPS-8/M.  It is a stand-in: the same operating system twenty years
on, on the hardware of its last years.

**Multics does not speak NCP here.**  The ARPANET host is linux-ncp's `ncpd`
(the Linux NCP daemon), and a small front end, `fep.py`, carries each
visitor's TELNET connection to a terminal line of Multics (an HSLA line of
DPS8M's FNP, a TCP port on 127.0.0.1).  For the visitor it looks like a
TELNET server on host 6; for Multics like terminals dialing in.  This is a
hack, and fine for now: Multics had an NCP of its own in the 1970s, and
its code may still exist somewhere, but bringing it back would be a project
of its own.

MIT-MULTICS is on by default (since December 2026; before, it was
`planned` and profile `multics` turned it on: that name is now an alias of
the default, `single`).  A machine without libuv's development package
cannot build DPS8M: `arpa build` builds everything else and names the
package, and `arpa up` passes over MIT-MULTICS ("not installed: DPS8M is
not built ...").  `examples/no-multics.json` turns it off.

It follows Oscar Vermeulen's pull request #1, which brought Multics to the
zoo first: the idea of the front end, the use of the QuickStart and its
`site_setup.sh`, the shutdown (`logout * * *`, `shut`, `die`), and the
pid-and-start-time process records of its review are his or come from it.
What is new is below ("Changes from PR #1").

## Getting it running

    ./arpa build                  # fetches DPS8M R3.1.0 and builds it (it needs libuv's headers)
    ./arpa images fetch mit-multics   # the release's ready disk (88 MB), given passwords of its own (a minute or two)
    ./arpa install mit-multics    # or instead: the QuickStart, set up from scratch (about 7 minutes)
    ./arpa up imp49 imp5 imp31 imp6 linux mit-multics
    ./arpa telnet mit-multics     # from the Linux host: enter Guest, ... logout
    ./arpa down mit-multics

**Build.**  DPS8M needs a C compiler, make and libuv's development files
(Debian/Ubuntu `libuv1-dev`, Fedora and Void `libuv-devel`, Arch `libuv`,
macOS `brew install libuv`).  `arpa build` checks for `uv.h` before it
fetches anything and names the package when it is missing.  DPS8M's own
`make all` says 0 even when the build failed, so the cage judges by the
binary (`run/ext/dps8m/src/dps8/dps8`) and prints the end of
`run/ext/dps8m-build.log` if it is not there.  The clone is about 190 MB,
the build half a minute.

**Media.**  `install` fetches the QuickStart once:
`https://s3.amazonaws.com/eswenson-multics/public/releases/MR12.8/QuickStart_MR12.8.zip`,
143,942,587 bytes, SHA-256 `0c67af41...cf64fac2` (cage.py has it all), and
keeps it in `run/nodes/mit-multics/` for the next install (delete it when
you need the space).  If you have it already, give its path as
`settings.multics.quickstart` and nothing is fetched.  Nothing is fetched at
start.  Where it comes from is what its URL says (the `eswenson-multics`
bucket's MR12.8 release); its own files say nothing about redistribution:
the zip holds `root.dsk`, the tape `12.8MULTICS.tap`, `MR12.8_boot.ini`,
`site_setup.sh` and a `README.txt` on how to boot it, and none of them has a
licence statement.  The Multics software itself carries Bull's permission notice of
2006 ("Permission to use, copy, modify, and distribute these programs and
their documentation for any purpose and without fee is hereby granted ...",
quoted in `site_setup.sh`).  DPS8M is under the ICU License.  None of it is
in this repository.

**Install** (7 minutes, one core):
1. unzips the kit into `run/nodes/mit-multics/media/`;
2. runs the QuickStart's own `site_setup.sh` with our values, and its
   `configure.ini` in DPS8M (about 5 minutes): the system's name, the time
   zone (EST: MIT), the projects SysEng, User and Guest, and the owner's own
   account (below) in SysEng and SysAdmin;
3. boots the result privately and, from a terminal line, as `Repair`: gives
   Repair a password of the owner's, makes `Guest` the visitors' project
   (next section), closes HFED's public anonymous password, writes the
   visitors' help (`help visitor`) and the message of the day;
4. checks it from terminal lines: a visitor gets in and has a home and the
   help; `login Repair` with `repair` (SysAdmin and SysDaemon), `enterp
   HFED` with `fed`, `login Guest SysAdmin` and `enter Guest SysAdmin` are
   refused; the owner's account logs in;
5. shuts down (`logout * * *`, `shut`, `die`).

The log is `install.log`, the private boot's console `install-console.log`
(the node directory is mode 700: both hold what was typed).

## The image of a release, and its passwords

`arpa images fetch mit-multics` takes the disk of an install as above
from the release (`images.json` names it, README "Prebuilt images"):
`root.dsk`, the tape and the boot script of the QuickStart.  An installed
disk holds the owner's passwords (Admin's, Repair's, which is also HFED's
anonymous one).  A published image must not hand everybody the same ones,
so:

* `arpa images pack` packs a **copy**: it boots the copy by itself and, on
  a terminal line, changes Admin's and Repair's passwords (`login USER
  -cpw`) and HFED's (its PMF, `cv_pmf`, `install`) to **throw-away ones**
  (`PACKED` in cage.py, also in `images.json`: as good as public), checks
  them, shuts down; the installed system keeps its own.
* `arpa images fetch` unpacks the image into `nodes/mit-multics/.image-new/`,
  boots it by itself the same way and changes the throw-away passwords to
  **yours** (`settings.multics.admin_password`/`repair_password`, or random
  ones written to `nodes/mit-multics/passwords`, mode 600), then checks from
  terminal lines that a visitor gets in with `enter Guest` (home, `help
  visitor`), that the throw-away passwords (Admin, Repair, HFED), the public
  ones and SysAdmin are refused, and that Admin logs in with yours.  Only
  then does the disk become `media/` (with `installed.json` saying
  `"source": "image"`): until then the node is not installed, and a failed
  attempt leaves nothing usable behind.  DPS8M must be built for this, so
  `fetch` says so before it downloads anything.  About a minute (72 s here,
  with the download); the log is `install.log`.
* `arpa test multics-not-sysadmin` tries the throw-away passwords too when
  the node came from an image.

The image is made with the defaults (owner `Admin`, a public guest); with
`settings.multics.admin_user` or `guest_password` set, `fetch` refuses and
`arpa install` is the way.  The system's name is the image's ("MIT Project
MAC Multics").

## Visitors

A visitor logs in as an **anonymous user of project Guest**:

    enter Guest                   (or: enter YourName Guest)

No password (a public guest, as the TENEXes' GUEST is).  Every visitor
gets a process and a terminal line of its own; their home,
`>udd>Guest>anonymous`, is shared (800 records).  The project has no
SysAdmin or other privileges, no absentee (background) jobs, and its
visitors cannot change a password because they have none.  With
`settings.multics.guest_password` the door becomes `enterp Guest` with that
password.

Why anonymous and not a registered `Guest` user with a published password:
any visitor could then change that password (`login Guest -cpw`) and lock
the others out.  An anonymous user has nothing to change.  (PR #1 made the
visitor account a member of SysAdmin and HFED, and left `Repair` with its
public password: anybody on the net could become the system administrator.)

The front end greets each visitor before Multics does:

    MIT-MULTICS (ARPANET host 6): Multics MR12.8 on the DPS8M simulator, reached
    through a Linux NCP front end.  Visitors log in with:  enter Guest
    Multics tells upper from lower case: type it as shown.

### A first session

Ten things to try (`help visitor` says the same inside Multics):

| Command | |
|---|---|
| `who` | who is logged in (`how_many_users`, `hmu`: just the count) |
| `help who` | the manual page of a command (`q` ends it) |
| `list` | the segments here (`ls`); `list >udd` for the projects |
| `pwd` | where you are (`print_wdir`); `cwd PATH` goes elsewhere |
| `print >doc>info>who.info` | print a segment (`pr`) |
| `qedx` | the editor (`help qedx`) |
| `calc` | a calculator: `2+2*3`, then `q` |
| `lisp` | Multics MacLisp: `(plus 1 2)`, then `(quit)` |
| `date` | the date |
| `logout` | the end (the connection closes) |

Multics tells upper from lower case: commands are lower case.  `#` erases
the last character and `@` the line (Multics's own erase and kill
characters; the front end turns DEL and backspace into `#`).  A QUIT (TELNET
IP or BREAK) stops a program.

From TENEX: Multics wants lower case, so type `NO RAISE` and `LOWERCASE` to
the EXEC before `TELNET MIT-MULTICS`; with RAISE on, TENEX sends `ENTER
GUEST`, which no Multics knows (the front end says so once).  From ITS:
`:NCPTN 6` (new TELNET) or `:NCPTN 1,6` (old); ITS's host table does not
know our names, so by number.

## The front end (fep.py)

* One Python process that speaks linux-ncp's application protocol
  (`src/wire.h`: LISTEN, READ, WRITE, CLOSE) to ncpd directly; it replaces
  the `ncp-telnet -s -- fep-line.py` pair of PR #1 (and that PR's patch to
  `ncp-telnet`).
* It listens on **socket 1** (old TELNET, which the TENEXes speak) and
  **socket 23** (new TELNET), and only once Multics answers on a terminal
  line (until then an RFC is refused, as for a host that is down).
* **Echo: Multics echoes** (its terminals were full duplex).  The front end
  tells the visitor so: new TELNET `WILL ECHO` and `WILL SUPPRESS-GO-AHEAD`;
  old TELNET `NO ECHO` (203: "do not echo locally").  linux-ncp's
  `ncp-telnet` never echoes locally, TENEX's and ITS's TELNETs stop on these.
  The password is not echoed (Multics prints a mask).
* **Line ends**: CR LF, CR NUL or a lone LF from the visitor become the CR
  Multics wants; Multics's output loses its NUL padding and gets NVT line
  ends (a lone CR, Multics's overprinting, becomes CR NUL).  Old TELNET
  gets 7 bits.  DEL and backspace become `#`; TELNET IP and BREAK (old
  TELNET: BREAK, 201) become a line break, which Multics takes as QUIT;
  AYT gets an answer.
* **Lines**: at most `settings.multics.lines` visitors at once (6; DPS8M
  has 32 lines).  The next gets "all 6 visitor lines are in use.  Please
  try again in a few minutes." and the connection is closed.
* **The end of a session**: when the visitor logs out, Multics hangs the
  line up and the front end closes the NCP connection.  When the visitor's
  connection closes or fails, the front end hangs up the line and Multics
  logs the process out ("hngp" in its log).  After
  `settings.multics.idle_minutes` (30) without input the line is hung up
  too, with a word to the visitor.
* `run/nodes/mit-multics/fep.json` says what it is doing (`arpa status`
  shows the lines in use); `fep.log` has one line per session and event,
  never what anybody typed.

**A vanished client** (a killed `ncp-telnet`, a closed window, a crashed
host): this leaked a process pair and a Multics line per session in PR #1,
and was also the cause of the **lost input** of its review (3 of 15
sessions got the banner, but nothing typed arrived: "Timeout sending data"
in the Linux host's `ncpd.log`).  The NCP connection of the abandoned
session stayed open at both ends; when MIT-MULTICS's ncpd was restarted it
handed out the same link numbers again, and the Linux ncpd, which still had
the old connection on link 2, credited the new connection's allocations to
the old one: nothing could be sent.  `patches/linux-ncp-stale.patch` (for
every linux-ncp host of the zoo) fixes both ends:
* ncpd closes a connection whose applications have all gone (it probes
  their sockets every 5 seconds), so the remote host learns of it;
* a link the remote gives for a new connection drops an older connection of
  ours on the same link (the remote would not reuse a link that is in use),
  and the lookup of a send link passes over connections that are closing;
* `ncp-telnet`'s reader and writer processes end with their parent (they
  used to wait in `ncp_read` for ever after the client was killed).

## The owner

**Passwords**: from `settings.multics` in `network.local.json`:
`admin_password` (the owner's account and, unless `repair_password` is
given, Repair and HFED's anonymous user), `guest_password` (none: a public
guest).  Without settings, `install` makes random passwords and writes them
to `run/nodes/mit-multics/passwords` (mode 600); a later install uses the
same ones.  Multics passwords are 1-8 letters and digits.

**Logging in as administrator**: `arpa telnet mit-multics` (or `telnet
127.0.0.1 PORT`, where PORT is `arpa tty mit-multics`: a terminal line of
Multics straight from this machine, past the front end), then

    login Admin SysAdmin          (Admin: settings.multics.admin_user)

or `login Repair`.  The owner's account is in SysEng (the default) and
SysAdmin.

**The operator's console** is the node's window: `arpa console
mit-multics`.  Press ESC, wait for `M->`, type an operator command (`who`,
`help`, `warn`, ...).  Control-E gives DPS8M's `sim>` prompt; control-C is
DPS8M's business (it does not stop the node).

**`arpa down mit-multics`** types `logout * * *`, `shut` (and `yes` if
Multics asks), and at BCE `die`, `yes`; DPS8M ends at `sim>` with `quit`.
It copes with a console left at `M->` or with a half-typed line (it asks for
a fresh `M->` with ESC), and with Multics already at BCE.  Visitors see
Multics log them out, then the connection closes.  About 30 seconds.

**`arpa status`**: up when the console has said "Answering Service" and a
terminal line has given the Multics greeting (the front end's check); net
on when ncpd has seen its IMP come up and the front end listens on sockets
1 and 23; the evidence lists the visitor lines in use, e.g.
`visitors: 2 of 6 lines d.h001(261) d.h002(361)` (line, host in octal).

**Processes**: run.sh starts ncpd and the front end (each in a session of
its own, so that control-C in the window does not reach them), then DPS8M
in the foreground of the window.  Every background process is recorded as
`PID STARTTIME WHAT` in `procs`; when DPS8M ends, and at the next start
after a crash, exactly those (same pid and start time) are stopped: the
front end first (it hangs up its lines), then ncpd, then a DPS8M left from
a crash (TERM, which DPS8M takes as "stop at sim>", then KILL).

## Changes from PR #1

* **Accounts**: anonymous visitors of project Guest instead of a visitor
  in SysEng, SysAdmin and HFED; Repair's public password and HFED's
  replaced; the owner's account and the passwords from settings or random
  ones in a mode-600 file; checked at install.
* **The front end**: one process (`fep.py`) on ncpd's protocol instead of
  `ncp-telnet -s` (and its patch) with a `fep-line.py` per visitor on a
  pseudo-terminal (which echoed in cooked mode); proper TELNET options for
  echo, NVT line ends, a greeting, a line limit of its own, idle hang-up,
  status for `arpa status`.
* **The leak and the lost input**: fixed in linux-ncp (above).
* **The console**: DPS8M reads the window (the PR started it in the
  background, where its input was /dev/null, and stopped it through the OPC
  TCP port with the public `MulticsRulez` password); no console port at
  all now.
* **Build**: requirements checked first, failure judged by the binary,
  `arpa build mit-multics` fetches what it needs.
* **Optional at first** (from the review; on by default since December
  2026, with `arpa build` and `arpa up` passing over it where DPS8M cannot
  be built), the QuickStart from a setting, the boot script written at
  each start (ports and paths of the moment).

## What does not work

* **Outgoing connections**: a Multics user cannot call another host.
  Multics has no NCP here, and the front end only answers.
* **Multics's own network commands** (MR12.8's TCP/IP, mail to other
  hosts) know nothing of the ARPANET of the zoo.
* **Other people's segments**: in profile `mit-foreign` MIT-MULTICS is the
  MIT segment's, like the ITS hosts (on in its `segment-mit` profile; the
  old name `segment-mit-multics` is an alias of it).
* **IMP status reports**: with IMP 5 down, arpa's IMP patch sends the
  IMPs' reports to host 0 of the lowest-numbered other IMP that is up.
  When that is IMP 6 (tested: IMP 5 down, IMPs 49, 31, 6 up) IMP 31's
  reports reach ncpd here from IMP 31's fake host 3 (337 octal) on link 0,
  so ncpd reads them as NCP control messages: one looked like an RST (it
  answered RRP), the rest are illegal opcodes, answered with an ERR every
  few seconds, which the IMP drops ("Host 337 is not up").  Harmless for
  the visitors (nothing of theirs is on host 337), but noise in `ncpd.log`
  and a few messages a minute on the net.  While IMP 5 runs they go to IMP
  5's host 0 as always.
* **A program that ignores the hang-up** (APL did once) keeps its line for a
  while after the visitor has gone; `who` on the console shows it, and the
  operator can `bump` it.
* The visitors share one home directory.
