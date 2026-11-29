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
  it.  With every node down, a strip at the top offers UP ALL.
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
* **Terminal** — the consoles and sessions as tabs.  The server reads the
  tmux pane (`capture-pane -p -e`, colours and the cursor) by long poll; the
  page draws it at a font size that fits the pane's 132 columns and shows
  the rows around the cursor.  Click into it to type: printable keys,
  RETURN (CR), BACKSPACE/DELETE (DEL, rubout), TAB, ESC, control-letters,
  arrows; control-C copies instead when text is selected; a paste is typed.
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
* **Host list / Jobs and tests** — the host table (click a row to select)
  and the jobs: UP ALL, DOWN ALL (asks first), TEST (`arpa test`, its
  PASS/FAIL lines streaming in), and each BOOT and HALT, with their output.
* **Command bar** — the CLI's verbs for the common cases: `up NODE...|all`,
  `down NODE...` (`down all` asks, like the button), `console NODE`, `tty
  NODE`, `telnet NODE`, `ftp NODE`, `status [NODE]`, `select NODE`, `test`,
  `help`; the result on the line next to it; ↑/↓ for the history.

Nothing in the page knows the five hosts of this network: nodes added by an
overlay (unknown cages included) are drawn by the same rules, planned and
offline ones too; buttons depend on what the cage offers (a terminal port,
a simulator console).

## API

All JSON.  POSTs need the header `X-Arpa-Token` (below); so do the reads of
terminals, the log and the client errors.  Errors are `{"error": text}` with
400 (bad request), 403 (token, Host or Origin), 404 (no such node,
terminal, job), 409 (the node is busy with another job).

| Request | |
|---|---|
| `GET /api/status` | the status, exactly `arpa status --json` (doc/design.md), as last judged by the server's poller (every 2 s; a request never waits for an IMP) |
| `GET /api/state` | what the page polls: `{status, status_age, status_took, status_error, topology_version, busy: {node: {job, action}}, jobs: [...], terminals: [...], log_seq, server}` |
| `GET /api/topology` | `arpa list --json` plus per host `tty` (port or null), `simh`, `wru` (octal), `telnet` (can be reached from the Linux host); `linux` (the Linux host's id), `version`, `warnings` |
| `GET /api/imp/N`, `GET /api/imp` | the IMP panel's data, below |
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
| `POST /api/clienterror` | the page reports its JavaScript errors here; `GET /api/clienterrors` lists them |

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
bar, and the page in headless Chromium without JavaScript errors.  Needs the
network up for the terminal checks (they say SKIP otherwise).

`tests/webshot.py` drives headless Chromium over `--remote-debugging-pipe`
(standard library): screenshots after the page has its data (the long
polls keep `--virtual-time-budget` from ever finishing), JavaScript in the
page, key presses, the console's errors.  The pictures in
`doc/screenshots/` were taken with it:

    python3 tests/webshot.py http://127.0.0.1:18400/ out.png --wait 6 \
        --js "select('utah-20')" --js "document.querySelector('[data-act=telnet]').click()" \
        --after 10 --keys 'LOGIN GUEST SECRET\r' --keys 'DAYTIME\r'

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
