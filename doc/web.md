# arpa web: the control room in a browser

    ./arpa web                      # http://127.0.0.1:18400/ with port offset 400
    ./arpa web --port 8080          # another port
    ./arpa web --bind 0.0.0.0       # reachable from other machines: read "Safety" first

A small HTTP server (`lib/arpaweb.py`, Python standard library only) serving
one page (`web/index.html`, `style.css`, `app.js`: no frameworks, no CDNs,
no requests to anything but this server) and the JSON API below.  The
default port follows the port scheme of doc/design.md: class `web`, base
18000 + port offset (18400 here).  Control-C stops the web server, never
the network: the nodes live in arpa's own tmux server, and a job the server
started (a halt half-way, say) runs on in a session of its own.

The server keeps no state that matters: the network is what `arpa status`
judges, the consoles are tmux windows, the log is the nodes' log files.  Any
number of pages (and `arpa` on the command line) can look at the same
network at once.

## The page

![all up, SRI-AI selected](screenshots/3-all-up-sri-ai.png)

* **The header** — the current profile (a selector: choosing another one
  switches the CLI and the page, with the guard of `arpa use`: when nodes
  run that the new profile has differently, a dialog names them and offers
  HALT AND SWITCH; disabled when the server was started with
  `ARPA_NETWORK`), the network's name and port offset, the counts of states.
* **The network** — a graph computed from the topology, redrawn every few
  seconds.  The active IMPs stand in the order of a walk along their modem
  lines (from an IMP at an end of the net, depth first, the lines in the
  order of network.json), in one row or, when that would make everything
  small, in two or three rows that snake (the second row runs right to left,
  the line from the end of one row to the start of the next goes round the
  side, labelled vertically): of one to three rows the page takes the one
  that leaves the text largest in the panel.  A line between IMPs that are
  not neighbours in that order (a ring, a branch) runs in a lane below its
  row.  Each IMP's hosts hang above it, the second half below; planned hosts
  in smaller dashed boxes; an IMP without hosts (a transit IMP) gets a narrow
  column with its name and site under it.  Planned IMPs with their hosts, and
  hosts not on the net, are one line of small marks at the bottom.  Every node and
  line shows its state in colour *and* as a word (UP, BOOTING, HALTING,
  HALTED, DOWN, NOT INSTALLED, PLANNED, OFFLINE, UNKNOWN; "UP, NET OFF" when
  the system says its network is off); each host wire says whether the IMP
  sees the host's ready line.  A TELNET or FTP session opened from the page
  is drawn along its route (BFS over the active lines) in the accent colour,
  labelled "TELNET, socket 23" / "FTP, socket 3".  Clicking a node selects
  it.  With every node down, a strip at the top offers UP ALL.  Every text
  of the map has a colour: a state word the page does not know is drawn as
  UNKNOWN is (red), and the SVG has a default text colour, so nothing falls
  back to SVG's black (`tests/webshot.py` checks the contrast of every text).
* **Zoom, pan and placing nodes by hand** — the wheel (or a trackpad's
  pinch, or two fingers) zooms around the pointer, dragging the background
  pans, a double-click on the background or FIT (or the 0 key) shows the
  whole network again; − and + zoom around the middle, and with the map
  focused (click it) the keys + - 0 and the arrows (SHIFT: further) do the
  same.  The zoom is the SVG's viewBox, so the text stays sharp; selection,
  clicks and the route highlight work at any zoom, and the view stays as it
  is through the refreshes (while zoomed, the automatic layout keeps the
  panel size it was made for).  Dragging a node moves it — an IMP takes its
  hosts along (SHIFT drags the IMP alone) — and the positions are remembered
  per profile in the browser's localStorage ("N placed by hand" in the
  panel's title; RESET LAYOUT forgets them); lines and wires to a moved node
  are drawn straight or as an elbow, with their labels along the line.
  MAP places the IMPs by the `pos` hints of the description (Oscar's 60x20
  map of the 1972-73 topology: the east-coast IMPs 6, 31, 5 and 49 lie within
  three units of each other, so overlapping groups are pushed apart,
  sideways first), their hosts above and below them, as a start for placing
  by hand.  The automatic layout stays the default: the hints are not used
  unless MAP is pressed.  Another profile starts with the whole network in
  view.
* **The full network** (`web/fullnet.js`) — for a description with many
  IMPs, most of them dark (the historical networks of doc/historical.md):
  three views beside and instead of the graph, described in the next
  section: the **logical map** (the map view of a description whose IMPs
  have a `pos`; the historical ones start with it, the others with the graph;
  LOGICAL MAP / GRAPH in the map's title switches, remembered per profile),
  the **lamp panel** (the tab *Lamps* beside *The network*) and the
  **console tiles** (CONSOLES: a column beside the map).  LARGER in the
  map's title gives the map the whole left column.
* **The panel handles** — between the map and the terminal, the terminal
  and the operator log, and the two columns: drag to resize (the arrow keys
  on a focused handle move it by 20 px), double-click to go back to the
  default; sizes are remembered in localStorage, and kept within minimums
  (map 140 px, terminal 150, log 60, right column 380, left 560).  The
  terminal measures again whenever its panel changes size (as with LARGER).
* **Selected host / IMP** — names, address in decimal and octal with IMP and
  host index, machine, system, cage, terminal-line port, console window,
  net as the system reports it and as the IMP sees the ready line, process
  and since when, the evidence `arpa status` judged from, the job that runs
  for it (with its last output line) or its outcome.  Buttons: BOOT (`arpa up
  NODE`), HALT (`arpa down NODE`, the proper halt; asks first), CONSOLE,
  TERMINAL LINE (a telnet to the host's terminal port, in a window of its
  own), TELNET and FTP from the Linux NCP host (`arpa telnet|ftp NODE` in a
  window of its own; enabled when the Linux host and the target are up).
  Each disabled button says why in its tooltip.
* **IMP panel** — the IMP of the selected node from its status file
  (`patches/h316-status.patch`): READY while the simulator runs and writes
  the file; four host-interface lamps (lit = the host's ready line is up)
  with the host's name and message counters, five modem lamps (lit = words
  received since the last look) with the neighbour and word counters, the
  words per second, the file's age.
* **Terminal** — the consoles and sessions as tabs.  A console opens by the
  CONSOLE button of the selected node's card (or a double-click on its
  console tile), not by selecting the node.  The server reads the
  tmux pane (`capture-pane -p -e`, colours and the cursor) by long poll; the
  page draws it at a font size that fits the pane's 132 columns and shows
  the rows around the cursor.  Click into it to type: printable keys,
  RETURN (CR), BACKSPACE/DELETE (DEL, rubout), TAB, ESC, control-letters,
  arrows; control-C copies instead when text is selected; a paste is typed.
  The font size fits the widest line the terminal has shown (at least 80
  columns, at most the pane's 132), so a console stays readable in a narrow
  panel; the tmux pane itself stays 132x40 whatever the panel's size (it is
  shared with `arpa console` and other pages, and the systems do not know a
  terminal size anyway): a taller panel shows more of its 40 rows.
  No local echo (TENEX and TOPS-20 echo themselves).  Keys are queued on the
  server and typed into the pane one by one (25 ms apart on simulator
  consoles).  The simulator's break character (control-\ on the PDP-10s,
  control-E on the IMPs and ELF) is never typed from the keyboard: the
  server filters it out of every key request to a console, and the
  SIMULATOR PROMPT… button sends it after a confirmation.  CTRL… types a
  control character the browser keeps for itself (control-W, -N, -T).
  END SESSION (or a session's ×) stops a session's program and closes its
  window; a session whose program ended (LOGOUT at the far end) is closed by
  the server, its last screen kept for the page.  LARGER gives the terminal
  the graph's space.
* **Operator log** — `arpa log`: the consoles and operator's logs of every
  node, merged, with times; follows live (scroll up to pause, click
  "paused" to follow again), filters by node, by source and by text.
* **Host list / Jobs and tests / Files (FTP)** — the host table (click a
  row to select) and the jobs: UP ALL, DOWN ALL (asks first), TEST (`arpa
  test`, its PASS/FAIL lines streaming in), and each BOOT and HALT, with
  their output.  The third tab is the file panel, below.
* **Files (FTP)** — the files of a host with an FTP server, through
  `ncp-ftp` on the Linux NCP host (linux-ncp's `apps/ftp.c`, which takes its
  commands on standard input).  The hosts offered are those the page knows
  to answer on socket 3: TENEX (FTPSRV) and TOPS-20 by their `type`; a host
  in the description can say `"ftp": true` or `false`.  User, password and
  account are filled in with GUEST, SECRET, 1 (TOPS-20: no account) and kept
  in the page only, per host; another directory (`SYSTEM` or `<SYSTEM>`;
  empty: the login directory) is put in front of the names, `LIST <SYSTEM>`,
  `RETR <SYSTEM>USERS.TXT`, not sent with CWD (TENEX's FTPSRV takes `CWD
  SYSTEM` but not `CWD <SYSTEM>`; TOPS-20's FTPSER wants the directory's
  password to connect to it, but lists and fetches `<DIR>NAME` for a
  guest).  LIST shows the server's listing (the directory, then the files
  with their versions: TENEX `NAME.EXT;5,4,3`, TOPS-20 `NAME.EXT.2`); MIT's
  ITS hosts refuse a connection to socket 3 ("Open refused": no NCP FTP
  server answers there), so they get no file panel.  A click on a name fetches the
  file into the browser's downloads: as text (TYPE A, lines with LF) or, with
  "36-bit", as TYPE I with BYTE 36 the way ncp-ftp stores it: two 36-bit
  words in 9 octets, most significant bit first (the file name gets
  `.36bit`).  UPLOAD sends a local text file (≤ 512 KB) under the name
  given (STOR, TYPE A), then lists again.  One operation at a time, each a
  connection of its own (login, CWD, the operation, BYE: two or three
  seconds on a TENEX), its dialogue (`> ` sent, `< ` the server's replies,
  `ftp:` the client's notes) in the collapsible "FTP dialogue"; the client
  writes `PASS ....`, never the password.  (The TELNET and FTP buttons of
  the selected host still open the interactive clients in a terminal tab.)
  While this tab is open the IMP panel shows only its title, to give the
  file list the room.
* **Command bar** — the CLI's verbs for the common cases: `up NODE...|all`,
  `down NODE...` (`down all` asks, like the button), `console NODE`, `tty
  NODE`, `telnet NODE`, `ftp NODE`, `status [NODE]`, `select NODE`, `test`,
  `help`; the result on the line next to it; ↑/↓ for the history.

Nothing in the page knows the five hosts of this network: nodes added by an
overlay (unknown cages included) are drawn by the same rules, planned and
offline ones too; buttons depend on what the cage offers (a terminal port,
a simulator console).

## The full network: logical map, lamps, console tiles

The second round of the mock-ups of wip/ui/fullnet (A, D and E), for 42 and
60 IMPs of which a few run:

* **Logical map** — every IMP where BBN's logical map has it (`pos`, scaled
  to the panel; the page fits the whole map, the wheel zooms, a drag pans,
  FIT or 0 or a double-click goes back; no placing by hand here: the map is
  the layout).  An IMP is a circle, a TIP a square, a Pluribus a triangle; a
  satellite circuit is the zig-zag of the BBN maps; an IMP or line of ours
  that is not on the historical map (`extra`) has a dotted ring, its line is
  an arc beside the straight way.  Every host is a box on a stub, put where
  it covers no other text, box or line (a greedy placer: the IMP labels
  first, then the host stacks, the live ones first; a label that would
  overlap is left out rather than drawn over another; its IMP's tooltip
  still says it).  The text is in map units, so the page draws it in levels:
  while the whole network is in view the text is larger and only the live
  hosts (ours and other segments') are named, the others counted ("+3");
  zoomed in to about 90 % every host is named, by the selector in the
  title: its name, its machine (the source's computer, as BBN drew them), or
  only the live ones.  Colours and strokes: ours lit (filled green), ours
  down (a bright outline), booting amber, halted orange; planned (described,
  no cage) dashed; dark (historical) dim grey with a thin outline; another
  segment's violet dashed (seen: filled); unreachable red dashed.  Lines: up
  thick green, half amber dashed, down red dotted, dark thin.  Hovering an
  IMP keeps its lines, its neighbours and its hosts and dims the rest.  A
  click selects (the host or IMP card on the right, with its actions; the
  IMP panel); a dark node's card says DARK and offers no action, a planned
  one PLANNED, another segment's TELNET and FTP only.  A host's card says
  what it is beside history (`authenticity`: REAL, EARLIER, LATER,
  STAND-IN, EXTRA) and the source's entry (`history`); an IMP's its type,
  place and what is uncertain.  The foot line: the **islands** — groups of
  running IMPs (ours, and other segments' that our IMPs see) that reach
  each other along the description's lines, from the status as it is now —
  and for each pair of islands the IMPs that would join them if they ran
  (a button: their path drawn on the map in amber; those IMPs get an amber
  ring); then the legend.
* **Lamps** — the NCC's view: every IMP a row (sort by NUMBER, LIVE first,
  or REGION, west to east), a lamp for the IMP, a pair of lamps per line (left:
  this IMP hears the neighbour, right: the neighbour hears this IMP — each
  from that IMP's own status, `lines` of `arpa status`: "receiving" lit,
  "silent" red, not running dim; a line to another segment's IMP has only
  our end), a lamp per host.  The alarm line lists what needs attention,
  from the status only: nodes of ours that should run and do not (DOWN,
  HALTED, UNKNOWN, UNREACHABLE), NET OFF, a host its IMP sees not ready,
  lines half or down with an end of ours running, a running IMP without a
  route to a live IMP of its island, islands, other segments' hosts SILENT,
  stale host tables (`host_tables` of the status), machines that do not
  answer, and (dim) the active nodes that are not installed.  A click on a
  row, a lamp or an alarm selects the node.  When BBN-NCC is in the
  description (cages/ncc), a row above the IMPs has **the NCC's own lamps**:
  NCC 52's panel as its simulator writes it (`ncc` in its status), 32
  lamps, lamp n for IMP n, lit for the IMPs it believes up from their
  reports, and its ALARM.  That is the NCC's belief, not arpa's: a lamp
  that differs from arpa's status of the same IMP has an amber ring (an IMP
  it has not timed out yet, one that runs but does not reach IMP 5), and
  the row names the running IMPs above 31, which NCC 52 cannot see.  Its
  alarm is also in the alarm line.
* **Console tiles** — everything that runs, grouped by IMP (in the map's
  order): our running hosts as small tiles with the last three lines of
  their console; another segment's hosts as a tile with the screen of a
  TELNET session of this page to them, else a line with their lamp, like
  ours that do not run.  The screens come from `GET /api/screens` (below),
  every 3 s for the tiles in view while the page is visible (10 s hidden),
  one request for all of them; a console on another machine shows its last
  console lines of the operator log instead (no ssh per tile).  A click
  selects the host (its card); a double-click also shows its console (or
  the session) in the terminal panel.  On by default beside the logical
  map when the map panel is at least 960 px wide; CONSOLES switches
  (remembered per profile).

| | |
|---|---|
| ![](screenshots/32-logical-1973-live.png) | arpanet-1973, the default live set running (nine IMPs, SRI-AI, BBN-TENEX, LINUX): the whole map at 49 %, the live hosts named, the console tiles |
| ![](screenshots/33-logical-1975-zoomed.png) | arpanet-1975 (made-up status) zoomed in: every host named, dark IMP 1 selected (DARK, no actions) |
| ![](screenshots/34-lamps-1975-segments.png) | the lamp panel of the 1975 segments example: the alarm line (IMPs 12 and 47 on soma UNREACHABLE, MIT-ML SILENT, two islands) |
| ![](screenshots/35-logical-1975-segments-1280x800.png) | the same on the logical map at 1280x800 (tiles off: the panel is narrow): IMP 12 and 47 with the amber ring of IMPs that would join the islands |
| ![](screenshots/36-logical-1973-telnet-route.png) | TELNET LINUX → SRI-AI opened from the card: its route 49-5-31-6-12-4-34-21-2 in the accent colour |
| ![](screenshots/37-lamps-1973-ncc.png) | arpanet-1973 with every IMP live and BBN-NCC (cages/ncc): the row of NCC 52's own lamps, 1-31 lit from the reports, lamp 32 ringed (IMP 32 runs, NCC 52 cannot name it); its log Teletype in the operator log |

The page stays light at 60 IMPs: the placement is made once per text
level and set of live hosts (30-35 ms for 1975), a refresh rebuilds the map's
markup as a string and touches the DOM only when it changed; measured with
1975 (60 IMPs, 86 hosts) and nine IMPs and three hosts running: first full
draw 0.15 s after the page was requested, a refresh 8 ms on average, idle
(polling) 3 % of a core in headless Chromium.

## API

All JSON.  POSTs need the header `X-Arpa-Token` (below); so do the reads of
terminals, the log and the client errors.  Errors are `{"error": text}` with
400 (bad request), 403 (token, Host or Origin), 404 (no such node,
terminal, job), 409 (the node is busy with another job).

| Request | |
|---|---|
| `GET /api/status` | the status, exactly `arpa status --json` (doc/design.md), as last judged by the server's poller (every 2 s; a request never waits for an IMP) |
| `GET /api/state` | what the page polls: `{status, status_age, status_took, status_error, topology_version, busy: {node: {job, action}}, jobs: [...], terminals: [...], log_seq, server}` |
| `GET /api/topology` | `arpa list --json` plus per host `tty` (port or null), `simh`, `wru` (octal), `telnet` (can be reached from the Linux host), `ftp` (null, or the FTP server the file panel can use: `{server, user, password, account}`, the defaults offered); per IMP `pos` (the description's `[x, y]` or null); `linux` (the Linux host's id), `version`, `warnings` |
| `GET /api/imp/N`, `GET /api/imp` | the IMP panel's data, below |
| `GET /api/display/ID.png?s=N` | the picture on a host's display now, N pixels a side (64-1024, default 512) (UTAH-10's E&S LDS-1 in profile `utah-10-lds1`: its scope's last refreshes, as `arpa display` writes it); 404 when the host has none or nothing has been drawn.  The topology's host entries say `"display": true` for a host that has one; the Selected host card shows it while the host runs, fetched again every 3 s |
| `GET /api/profiles` | `{current, how, arpa_network, files, profiles: [{name, description, current, default, files, missing}]}` |
| `POST /api/profile` `{"name": N, "down": false}` | switch the current profile (`arpa use N` as a job, 202); 409 `{error, conflicts: [{id, why}]}` when running nodes would change (nothing done); with `"down": true` those are halted first; 409 also while jobs run or when the server has ARPA_NETWORK |
| `GET /api/log?since=SEQ&node=ID[,ID]&n=500&wait=S` | `{seq, entries: [{seq, t, node, id, src, text}]}`, entries after SEQ; with `wait` it waits up to S seconds (≤ 20) for new ones |
| `POST /api/node/NODE/up`, `.../down` | start a job (`arpa up NODE`, `arpa down NODE`); 202 `{job, title, url}`; 409 while the node has a job |
| `POST /api/all/up`, `POST /api/all/down` `{"confirm": true}` | `arpa up all`, `arpa down all` |
| `POST /api/test` | `arpa test` |
| `GET /api/job/ID?since=N`, `GET /api/jobs` | `{id, action, nodes, title, command, state: running\|done\|failed, rc, started, ended, seconds, pid, nlines, lines: [{t, text}]}` |
| `GET /api/terms` | the terminals: consoles of the nodes that have a window (`con-NODE`) and the page's sessions (`sN`): `{id, kind: console\|tty\|telnet\|ftp, node, window, title, closable, route, simh, wru, alive, created, ended}` |
| `POST /api/term/open` `{"kind": "console\|tty\|telnet\|ftp", "node": ID}` | a console's terminal, or a new session in a window `w-KIND-NODE-N` |
| `GET /api/term/ID/screen?hash=H&wait=S` | `{lines (with SGR escapes), cursor: [x, y], width, height, dead, ended, hash, term}`; with `hash` and `wait` it returns when the screen differs from H, or after S seconds (≤ 20) |
| `POST /api/term/ID/keys` `{"hex": "0d"}` or `{"text": "..."}` | queued, typed in order; `{queued, blocked, note}` (blocked: break characters taken out); ≤ 8192 bytes |
| `POST /api/term/ID/simh` `{"confirm": true}` | the simulator's break character, for its sim> prompt |
| `POST /api/term/ID/close` | end a session (not a console: 400) |
| `POST /api/command` `{"line": "up sri-ai"}` | the command bar: `{ok, message, job?, jobs?, term?, select?}` |
| `GET /api/screens?ids=ID[,ID]&rows=N` | the console tiles: `{screens: {ID: {lines, hash, alive}}}`, the last N (≤ 12, default 4) lines that say something up to the cursor, plain text cut to 60 columns, for up to 40 terminals; one capture per terminal and second at most, whoever asks; `{remote: true, machine}` for a console on another machine (not fetched), `{missing: true}` for none |
| `POST /api/clienterror` | the page reports its JavaScript errors here; `GET /api/clienterrors` lists them |
| `POST /api/ftp` `{"node", "op": "list\|get\|put", "user", "password", "account", "directory", "name", "mode": "text\|binary", "data"}` | one FTP operation through ncp-ftp on the Linux host (202 `{id, url}`): login, then `dir [<DIR>]`, `get <DIR>NAME`, `put … <DIR>NAME`, bye; 400 for a host without an FTP server, a name with blanks or control characters (each must be one word of the client's command line), the Linux host or the target not up; 409 while another operation runs.  `name`: the file (get, put; for list optional); `data`: the text to put |
| `GET /api/ftp/ID`, `GET /api/ftp` | `{id, node, host, op, args, directory, state: running\|done\|failed, rc, error, seconds, lines: [the dialogue], result: {ok, why, listing: [lines], octets}, file: {name, size, mode, url}}` |
| `GET /api/ftp/ID/file` | the fetched file (`Content-Disposition: attachment`); the last 8 operations and their files are kept (in RUNTIME/web-ftp, mode 700; cleared when the server starts) |

### For a front panel: `GET /api/imp/N`

No token needed; cheap (it reads the IMP's status file, which the simulator
rewrites four times a simulated second, and remembers the previous sample
for rates); poll it as often as once a second.

    {"imp": 2, "id": "imp2", "name": "IMP 2", "site": "SRI", "config": "active",
     "running": true, "pid": 21953, "ready": true,          ready: running and the file fresh (< 20 s)
     "status_file": "/var/tmp/arpanet-zoo/nodes/imp2/status", "status_age": 1.7, "time": 1795955133,
     "hosts":  [{"interface": "hi2", "host_index": 1, "host": "SRI-AI", "host_id": "sri-ai",
                 "host_config": "active", "number": 66, "enabled": true, "attached": true,
                 "ready": true, "rx": 259, "tx": 266, "rx_rate": 0.0, "tx_rate": 0.5,
                 "unit": "messages"}, ... four, host index 0-3 = hi1-hi4],
     "modems": [{"interface": "mi1", "line": 1, "peer": 49, "peer_line": 1, "config": "active",
                 "enabled": true, "attached": true, "receiving": true,
                 "rx": 2120, "tx": 2121, "rx_rate": 16.0, "tx_rate": 16.0,
                 "unit": "words"}, ... five],
     "routes": {"2": 0, "34": 1, "4": 1, ...}}     the IMP's routing table: the modem line
                                                 of the best path to each IMP it reaches
                                                 (0: itself); null without the status patch's
                                                 memory dump

`enabled` = the interface is configured in the simulator; `receiving` = rx
grew since the previous sample (null before there is one); rates are per
second over the last ≥ 0.9 s.

## Safety

* The server binds to 127.0.0.1 unless told otherwise, and then accepts
  only requests whose `Host` header is `127.0.0.1:PORT`, `localhost:PORT`
  or `[::1]:PORT`: another web site cannot reach it by DNS rebinding.
* Every server start makes a random token (128 bits).  The page gets it in
  a `<meta>` element when it is served and sends it back in `X-Arpa-Token`;
  every POST without it (or with a foreign `Origin`) is refused, and so are
  reads of terminal screens and the log.  Another page in the same browser
  can send requests but cannot read ours (same-origin policy), so it cannot
  learn the token: it cannot halt the machines or type on the consoles.
* The page has a strict Content-Security-Policy (scripts and styles only
  from the server itself, no inline code, no other connections), and may
  not be framed.
* FTP from the page: the password is sent to the server in the POST and
  handed to `ncp-ftp` on its standard input; it is not on a command line,
  not in a file, not in the dialogue the page shows (the client writes
  `PASS ....`), and the page keeps it in memory only.  User, password,
  account, directory and file names must each be one word of printable
  characters (the client's command lines are words), so no line of the
  script can be injected.
* Node names are looked up in the topology (names, aliases, nicknames,
  octal addresses; `[A-Za-z0-9._-]` only) before anything happens; the
  programs are started with argument lists, never through a shell with
  names in them; keys go to `tmux send-keys -H` as hex bytes.  Only windows
  named `w-...` (the page's sessions) can be closed through the API.
* `--bind 0.0.0.0` (or any non-loopback address) prints a warning: anybody
  who can reach the port can load the page, and with it the token: see the
  consoles, type on them, halt the machines.  There is no password.  Use it
  on a trusted network only, or better an SSH tunnel (`ssh -L
  18400:127.0.0.1:18400 host`).

## Tests

    ./arpa test --web                 # starts its own server on a free port
    ./arpa test --web --url http://127.0.0.1:18400/ --node elf --no-browser

`tests/web.py`: the page and its token, refusals without the token and with
a foreign Host or Origin, node-name checks, the status schema against `arpa
status --json`, a node halted and booted again through the API (ELF by
default: seconds; a second action on the busy node refused), a TENEX console
session (LOGIN GUEST SECRET 1, SYSTAT, LOGOUT through the key endpoint;
the break character filtered; the simh prompt refused without confirmation),
a terminal-line session opened and closed, the log following, the command
bar, the profiles, the file panel's FTP (refusals; on a TENEX that is up a
text file stored, listed and fetched back, a second operation refused while
one runs), and the page in headless Chromium without JavaScript errors: with
real mouse events through the debugging protocol the wheel zooms around the
pointer, a drag pans, a click selects while zoomed, a node dragged is
remembered and RESET LAYOUT forgets it, a panel handle resizes and its
double-click resets; no text below 2.5:1 contrast.  Needs the network up for
the terminal and FTP checks (they say SKIP otherwise).

The `fullnet` check (`arpa test --web --fullnet-only [--shots DIR]` alone,
about 75 s; `--no-fullnet` leaves it out) needs no simulators: for
arpanet-1973, arpanet-1975 and the 1975 segments example it starts a server
of its own with a made-up status (`tests/webfixture.py`: our nodes up, a
remote machine's unreachable, other segments' seen, one host booting, one
down, one silent; no ssh from it), and in headless Chromium at 1600x1000 and
1280x800 checks the logical map (every IMP drawn, no two texts overlapping,
none below 8.5 px, the contrast), a real click on a running host (selected,
with actions) and on a dark IMP (selected, no actions), the zoomed-in map
(every host named, still no overlap), the lamp panel (a row per IMP, the
alarm line, a click selects), the console tiles (the running hosts), no
sideways scroll, no JavaScript errors.

The `external` check (with `fullnet`, also with `--fullnet-only`) does the
same for an external host (README, "A real machine as a host"): network.json
with `examples/pidp10.json` (MIT-AI a PiDP-10 at 192.0.2.10), made up once
up and once `--down MIT-AI`: the map marks it EXTERNAL, its card has TELNET
and FTP but no BOOT, HALT or CONSOLE, the API answers 403 to boot, halt and
console, its lamp is lit as its IMP sees it, and down it has an alarm line
of its own.  An external host has no process here (`pid` null); the page
takes its state from the status alone (its IMP's ready line).

`tests/webshot.py` drives headless Chromium over `--remote-debugging-pipe`
(standard library): screenshots after the page has its data (the long
polls keep `--virtual-time-budget` from ever finishing), JavaScript in the
page, key presses, the console's errors.  The pictures in
`doc/screenshots/` were taken with it:

    python3 tests/webshot.py http://127.0.0.1:18400/ out.png --wait 6 \
        --js "select('utah-20')" --js "document.querySelector('[data-act=telnet]').click()" \
        --after 10 --keys 'LOGIN GUEST SECRET\r' --keys 'DAYTIME\r'

    # real input: zoom with the wheel at a point, drag a node, drag a handle
    python3 tests/webshot.py http://127.0.0.1:18400/ out.png --storage-clear \
        --wheel 417,420,-200 --drag-node bbn-tenex,150,60 --drag-split net,0,-200

Besides `--js` and `--keys` it sends real input events (`--wheel X,Y,DY`,
`--drag X0,Y0,X1,Y1`, `--click X,Y`, `--dblclick X,Y`, `--pinch X,Y,SCALE`,
`--drag-node ID,DX,DY` and `--drag-split net|log|col,DX,DY`, which only
look up where the node or handle is; `--shift` holds SHIFT for the next
drag), and at the end checks the contrast of every text on the page (SVG
fill or CSS colour against the background it is drawn on, the terminal's
own SGR colours left out): below 2.5:1 it names the element and fails
(`--no-contrast` skips it; black on the panel would be 1.1:1, our dimmest
planned-node grey is 2.85:1).  `--storage-clear` starts without the
page's localStorage.

| | |
|---|---|
| ![](screenshots/1-all-down.png) | everything down: the page invites UP ALL |
| ![](screenshots/2-booting.png) | 15 s after UP ALL: the TENEXes and TOPS-20 up, not yet on the net (UP, NET OFF; the IMP sees BBN-TENEX not ready) |
| ![](screenshots/3-all-up-sri-ai.png) | all up, SRI-AI selected, its console |
| ![](screenshots/4-imp-panel.png) | IMP 2 selected: the IMP panel |
| ![](screenshots/5-tenex-console-session.png) | LOGIN, SYSTAT on SRI-AI's console, typed through the key endpoint |
| ![](screenshots/6-telnet-linux-utah-20.png) | TELNET from LINUX to UTAH-20 opened with the page's button, typed with key presses; the route in the graph |
| ![](screenshots/7-test.png) | TEST: `arpa test`'s PASS lines in the jobs panel |
| ![](screenshots/8-halting.png) | DOWN ALL (button and confirmation in the page) ten seconds in: HALTING, SRI-AI's console at its HALT |
| ![](screenshots/9-after-down-all.png) | after DOWN ALL: the job's output |
| ![](screenshots/10-overlay-ring-branch.png) | a test overlay (not committed): IMP 5 made active closes a ring 49-2-5 (the line 5-2 in a lane below), a new IMP 7 on a branch from IMP 4 with a host whose cage path is wrong (UNKNOWN, with the reason) |

## Several machines and foreign segments

The web server runs on the control machine only (doc/design.md, Machines);
everything about the other machines goes through their agent over ssh:

* the status poller judges remote nodes with one `arpa _status` call per
  machine per round; a machine that does not answer makes its nodes
  UNREACHABLE (red) and the header says "machine M unreachable";
* `/api/topology` has `machines`, `here`, `control`, `segments`, and per node
  `machine`, `segment` and `admin` (false for foreign nodes); `/api/state`
  has `machines` (`reachable`, `error`, `took`);
* the map: every node says where it runs (`on soma`), lines between
  machines say `(LAN)`; foreign IMPs and hosts are drawn dashed in violet
  with their segment, the lines to them say `(to SEGMENT)`, a line whose far
  end is not declared yet `NOT JOINED`;
* a remote node's console is an ordinary terminal tab: the screen comes from
  `arpa _screen` (a long poll on the remote side), keys go in one
  `arpa _keys` call per burst, the simulator prompt button works the same;
* BOOT/HALT/UP ALL/DOWN ALL are jobs of `arpa up/down`, which go to the
  other machines themselves;
* the remote nodes' logs (and an IMP's status file, for the IMP panel) are
  mirrored every 3 s into `run/machines/M/nodes/ID` (rsync over the ssh
  master connection) and appear in the operator log like the local ones;
* foreign nodes: NOT OURS instead of BOOT/HALT/CONSOLE/TERMINAL LINE;
  TELNET and FTP (from the Linux host) work.  The API refuses
  `/api/node/F/up|down` and consoles and terminal lines of foreign nodes
  with 403.
* The TELNET/FTP buttons need the Linux NCP host on the control machine.

| | |
|---|---|
| ![](screenshots/11-two-machines.png) | one segment over two machines (mode A): SRI-AI and IMP 2 run on soma, the rest on vishnu; SRI-AI's console (on soma) with LOGIN and SYSTAT typed through the page |
| ![](screenshots/12-soma-unreachable.png) | the same with soma's ssh made to fail: its nodes and the lines to it UNREACHABLE, the header says so |
| ![](screenshots/13-foreign-segment.png) | vishnu's own segment with soma's as a foreign one (mode B): SRI-AI and IMP 2 SEEN, NOT OURS |
| ![](screenshots/14-backbone-1600x1000.png) | the backbone of 1972-73 (profile single, everything up, 1600x1000): eight IMPs in two snaking rows, the transit IMPs 34, 12, 31, 5 narrow, the line 6-31 round the right side; planned hosts small, the band one line |
| ![](screenshots/15-backbone-1280x800.png) | the same at 1280x800 |
| ![](screenshots/16-mit-foreign.png) | profile mit-foreign: IMP 6 and the ITS hosts are segment mit's, SEEN; the lines 12-6 and 6-31 "(to mit)" |
| ![](screenshots/20-bridge-direct.png) | a joining line through line bridges (mode B, vishnu and soma, the rendezvous server on soma): "modem line UP (to soma, rendezvous)"; the IMP's facts name the bridge: DIRECT, the peer's address, our address as the server sees it, the counters |
| ![](screenshots/21-bridge-relayed.png) | the same with the relay forced on both ends: "UP, RELAYED" dashed in amber, the bridge says that all traffic goes through the server and names it |
| ![](screenshots/17-profile-switch.png) | choosing another profile in the header while nodes run that it has differently: the dialog names them and offers HALT AND SWITCH |
| ![](screenshots/18-west-on-soma.png) | the western IMPs and SRI-AI on soma (third label line: the machine), the line 12-6 "(LAN)"; the header's profile selector disabled because this server runs with ARPA_NETWORK |
| ![](screenshots/19-west-on-soma-1280x800.png) | the same at 1280x800 |

Zoom, hand layout, panel handles and the file panel (taken with real input
events through tests/webshot.py's debugging pipe; every one passed the
contrast check):

| | |
|---|---|
| ![](screenshots/22-default-1600x1000.png) | the backbone at 1600x1000, everything fitted; the map's tools in its title: zoom, −, +, FIT, MAP, RESET LAYOUT |
| ![](screenshots/22-default-1280x800.png) | the same at 1280x800: the page fits the window (no page scroll) |
| ![](screenshots/23-zoom-imp49-1600x1000.png) | two wheel steps over IMP 49: its hosts at full size, the text sharp |
| ![](screenshots/24-panned-1600x1000.png) | zoomed and then panned by dragging the background (served from a recorded status, `ARPA_WEB_FIXTURE`: nothing running, so the IMP panel says DOWN) |
| ![](screenshots/25-node-dragged-1600x1000.png) | ELF, IMP 5 (with its planned host) and BBN-TENEX dragged: "5 placed by hand", the lines to them straight with their labels along them |
| ![](screenshots/26-panels-resized-1600x1000.png) | the handles dragged: a short map, a tall terminal, a narrower right column |
| ![](screenshots/26-panels-resized-1280x800.png) | the same at 1280x800 |
| ![](screenshots/27-mit-foreign-1600x1000.png) | profile mit-foreign without their export: the joining lines NOT JOINED in violet (they were drawn black before) |
| ![](screenshots/28-two-machines-1600x1000.png) | two machines, soma's ssh pointed nowhere: its nodes and lines UNREACHABLE; IMP 2's label gives up its site rather than run into IMP 34's |
| ![](screenshots/29-ftp-1600x1000.png) | the file panel: LIST of GUEST on BBN-TENEX, MESSAGE.TXT clicked and fetched, the dialogue open |
| ![](screenshots/29-ftp-1280x800.png) | the same at 1280x800 |
| ![](screenshots/30-map-1600x1000.png) | MAP: the IMPs by their pos hints, the east-coast cluster pushed apart |
| ![](screenshots/31-state-gallery-1600x1000.png) | every state word at once (faked in the page): BOOTING, HALTED, HALTING, UNKNOWN, UNREACHABLE, UP NET OFF, SEEN, SILENT, FOREIGN; lines UP RELAYED, UP IPv6, PUNCHING, NOT JOINED, SIDE CONFLICT, HALF, UNREACHABLE, INACTIVE; the machine lines |

`arpa web --stop` ends the server of `run/web.pid` (it writes `PID PORT CWD`
there when it starts).

## Limits

* The terminal shows the pane's current screen (40 rows of 132 columns),
  not its scrollback; for history there is the operator log and `arpa
  console NODE`.
* The browser keeps some keys for itself (control-W, -N, -T, -Q): the CTRL…
  button types those.
* Several pages may type into one console at the same time, as several
  `tmux attach` would.
* A job runs `arpa` as a child process; `arpa up`/`down` started elsewhere
  at the same time are not seen as conflicts (the node's state shows them).
* Status comes from `arpa status`'s judgement, every 2 s; booting systems
  can show UP, NET OFF for a while before NET ON.

## Without simulators: a recorded or made-up status

    curl -s http://127.0.0.1:18400/api/status > /tmp/fixture/status.json     # once, with the net up
    ARPA_WEB_FIXTURE=/tmp/fixture ./arpa web --port 18401

The server then serves that status back (with the time of now) instead of
judging the network: the page shows the recorded states, lines and
bridges with nothing running, for working on the page and its screenshots
on a loaded machine.  The description (topology, profiles) is still read
live; terminals, the IMP panel's counters and jobs of course are not
recorded.

Or made up from the description, for states that need machines or other
people's segments (`tests/webfixture.py`; `--booting`, `--down`, `--silent
NAME` change one node):

    ARPA_NETWORK=networks/arpanet-1975.json:examples/arpanet-1975-segment-aap.json \
        python3 tests/webfixture.py /tmp/fixture/status.json --booting UTAH-20 --silent MIT-ML
    ARPA_NETWORK=... ARPA_WEB_FIXTURE=/tmp/fixture/status.json ./arpa web --port 18401

(a description that names other machines makes the server look at them
over ssh for their logs only when the status says they answer; the made-up
one says they do not.)
