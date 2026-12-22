"""The NCC cage: BBN-NCC, the ARPA Network Control Center's program NCC 52 (5
Nov 1971) on a 12K Honeywell 316, host 0 of IMP 5 (BBN): the host the IMP
program sends every IMP's status reports to (BBNIMP).  Oscar Vermeulen's
reconstruction (github.com/obsolescence/BBN-NCC): the program extracted from
BBN's listing (ncc52.simh, extract_ncc52.py; README.md), the NCC's two
devices the H316 lacked (its lamp panel and its log Teletype:
patches/h316-ncc.patch), and the converter from IMP 3050's reports of 1973 to
NCC 52's of 1971 (converter.py), which runs beside the simulator between it
and IMP 5.

The node's window runs run.sh: the converter in the background (pid and
start time in procs, stopped with the simulator), the H316 in the
foreground with run/nodes/ID/ncc.simh (written here at each start).  Its
console is the NCC's Teletype (DDT; ^E for sim>).  The log Teletype (TTY1)
prints "ARPA NETWORK LOG" pages into tty1.txt, which arpa follows as the
operator's log `printer` (arpa log, the web page's log), and serves them
live on the node's terminal port (arpa tty).  The lamps, the switches and
the alarm are in run/nodes/ID/panel.status (the device writes it; cages/ncc
panel.sh shows them in Oscar's window, panel.py).

The machine runs at settings.ncc.ips instructions a second (1 million),
tied to the wall clock and sleeping in NCC 52's background loop
(settings.ncc.idle, 732: SET CPU IDLE as for the IMPs): its clock (RTC,
25.6 ms) keeps real time, so its minute check-ins, its three-minute timeout
and the times in its log are real ones.

Ports: the converter has the host's end of the link to IMP 5 (ARPA_HOSTPORT,
so the IMP may be on another machine); converter and simulator talk over a
pair of the node's own UDP ports ('aux': k = host interface for the
converter, k + 4 for the simulator), on 127.0.0.1.
"""
import json
import os
import re
import shlex
import time

from arpazoo import CageBase

HERE = os.path.dirname(os.path.abspath(__file__))

# NCC 52's memory (addresses from Oscar Vermeulen's first-plan.md and the
# program itself; octal)
MIN, HOUR, DAY, MONTH, YEAR = 0o105, 0o106, 0o107, 0o110, 0o111
NITP, NLTP = 0o112, 0o113          # minus the number of IMPs and of lines it watches
NOMVER = 0o114                     # the IMP version it expects (BTR: a report of another is logged)
LIMITS = 0o121                     # free list, S+F, REAS: low and high limits (BTR logs a count outside)
# NCC 52's own limits are for the 12K IMP of 1971 (free 26-36, S+F and REAS 0-10); IMP 3050 on a
# 16K H316 has about 76 buffers free when idle (the zoo's IMPs: 75-77): the free list's 40-99
DEFAULT_LIMITS = {'free': [40, 99], 'sf': [0, 10], 'reas': [0, 10]}
MODLNS, NLINES = 0o7000, 32        # its lines: (modem*32 + IMP) << 8 | (modem*32 + IMP)
IDLE_PC = '732'                    # JMP 721, the end of the background loop (BACK, 721-732)
BACK = 0o721                       # the background loop: INIT is done (it clears 127-446 on the way)
TIMEOUT = 0o245                    # per IMP 0-31: minutes since its last report; the minute scan
                                   # (2207-2275) declares an IMP DN at 3, and leaves one above 3 at 3
IPS = 1000000
IMP_VERSION = 0o3050               # what IMP 3050 reports as its version


def lamp_imps(lamps):
    """The IMPs (1-32) whose lamps are lit: the program writes each 16-lamp
    word most significant bit first, IMP 1 = bit 15 of the first word
    (Oscar's panel README: IMP 5 lights bit 11)."""
    out = []
    for n in range(1, 33):
        bit = (16 - n) if n <= 16 else 16 + (32 - n)
        if lamps >> bit & 1:
            out.append(n)
    return out


def read_kv(path):
    try:
        st = os.stat(path)
        txt = open(path).read()
    except OSError:
        return None, None
    d = {}
    for l in txt.splitlines():
        w = l.split()
        if len(w) == 2:
            d[w[0]] = w[1]
    return time.time() - st.st_mtime, d


# What the NCC prints about an IMP on its log Teletype: "IMP  5: UP *****"
# (the first line of a page or report starts with the time: "0101  IMP  5: ...").
IMP_EVENT = re.compile(r'IMP\s+(\d+):\s+(UP|DN)\s+\*\*\*\*\*')


def printer_beliefs(text):
    """{imp: last state word} from the NCC's log."""
    out = {}
    for m in IMP_EVENT.finditer(text):
        out[int(m.group(1))] = m.group(2)
    return out


class Cage(CageBase):
    sources = ('open-simh',)
    tables = ()
    hosts_note = 'BBN-NCC has no host table: NCC 52 talks to no host, it only listens to the IMPs.'
    wru = b'\005'                       # control-E

    def h316(self):
        return os.path.join(self.net.ext, 'open-simh', 'BIN', 'h316')

    def deploy_files(self):
        return [self.h316()]

    def s(self, key, default=None):
        return self.net.setting('ncc', key, default)

    def installed(self, node):
        try:
            return b'NCC_PANEL_STATUS' in open(self.h316(), 'rb').read()
        except OSError:
            return False

    def not_installed(self, node):
        return 'arpa build (an H316 with the NCC devices, patches/h316-ncc.patch)'

    def ports(self, node):
        """(converter's port, simulator's port), both on this machine."""
        return (self.net.port('aux', node.imp, node.index, node.mach),
                self.net.port('aux', node.imp, node.index + 4, node.mach))

    def tty(self, node):
        return node.port('tty')

    def oplogs(self, node):
        return [('printer', os.path.join(node.dir, 'tty1.txt'))]

    def env(self, node):
        e = super().env(node)
        conv, sim = self.ports(node)
        e['NCC_CONVERTER_PORT'], e['NCC_SIM_PORT'] = conv, sim
        e['NCC_PANEL_STATUS'] = os.path.join(node.dir, 'panel.status')
        e['NCC_PANEL_CMD'] = os.path.join(node.dir, 'panel.cmd')
        e['H316'] = self.h316()
        # e.g. "--capture /some/file --verbose" (settings.ncc.converter_options)
        e['NCC_CONVERTER_OPTIONS'] = self.s('converter_options', '')
        return e

    # -- the configuration
    def modlns(self, node):
        """MODLNS for the lines of this network that NCC 52 can name (both ends
        IMPs 1-31, at most 32 lines), and the lines left out."""
        words, left = [], []
        seen = set()
        for imp in self.net.imps:
            if not imp.active:
                continue
            for k, peer, pk, ln in self.net.lines_of(imp):
                p = self.net.impnum.get(peer)
                if pk is None and p is not None and p.foreign:
                    # a joining line: the other segment's end, from its description (border "mi")
                    b = self.net.border_decl(p, imp.number)
                    pk = b.get('mi') if b else None
                key = tuple(sorted(((imp.number, k), (peer, pk))))
                if key in seen or k is None or pk is None:
                    continue
                seen.add(key)
                if not (p is not None and (p.active or p.foreign) and self.net.line_active(ln)):
                    continue
                (ia, ka), (ib, kb) = key
                if ia > 31 or ib > 31 or len(words) >= NLINES:
                    left.append('%d-%d' % (ia, ib))
                    continue
                words.append((((ka * 32 + ia) << 8) | (kb * 32 + ib), '%d/%d-%d/%d' % (ia, ka, ib, kb)))
        return words, left

    def year(self):
        y = self.s('year')
        if y:
            return int(y)
        # the date of a historical description (networks/arpanet-1975.json: 1975), else 1973
        h = getattr(self.net, 'd', {}).get('history') or {}
        m = re.match(r'(19\d\d)', str(h.get('date', '')) if isinstance(h, dict) else '')
        return int(m.group(1)) if m else 1973

    def config(self, node):
        conv, sim = self.ports(node)
        words, left = self.modlns(node)
        # (the IMPs of the other segments too: their reports come here as well, and their joining lines)
        imps = [i.number for i in self.net.imps if (i.active or i.foreign) and i.number <= 31]
        nitp = max(imps or [1])
        t = time.localtime()
        ips = int(self.s('ips', IPS))
        idle = self.s('idle', IDLE_PC)
        lim = dict(DEFAULT_LIMITS, **(self.s('limits') or {}))
        o = ['; BBN-NCC: NCC 52 (5 Nov 1971) on a 12K H316, written by cages/ncc at the start: do not edit',
             'reset all',
             'set cpu 12k nohsa dma=0 dmc extint=16',
             '; NCC 52 is a non-extend program (Oscar Vermeulen: in extend mode its',
             '; quick-call dispatcher goes wrong at the first hourly summary)',
             'set cpu noextend',
             'set lpt disabled', 'set mt disabled', 'set clk disabled', 'set fhd disabled', 'set dp disabled',
             'set imp enabled',
             '; the clock: an interrupt every 25.6 ms (2344 to the minute, TOTICK)',
             'set rtc enabled', 'set rtc interval=100', 'set rtc quantum=32',
             'set wdt enabled', 'set wdt delay=0'] + \
            ['set mi%d disabled' % k for k in range(1, 6)] + \
            ['; the host interface, to the converter (cages/ncc/converter.py), which has the link to IMP %d' % node.imp,
             'set hi1 enabled', 'set hi1 noconvert',
             'attach -u hi1 %d:127.0.0.1:%d' % (sim, conv)] + \
            ['set hi%d disabled' % k for k in range(2, 5)] + \
            ['; the lamp panel (panel.status, panel.cmd: NCC_PANEL_STATUS, NCC_PANEL_CMD) and the log Teletype',
             'set ncc enabled', 'set tty1 enabled',
             'deposit cpu stop_dev 0',
             '; SS4: DDT on the console',
             'deposit cpu ss4 1',
             'deposit tty ktime 1000', 'deposit tty ttime 1000',
             '; switches all off (active low; 177775 is the lamp test)',
             'deposit ncc sw 177777',
             'do %s' % os.path.join(HERE, 'ncc52.simh'),
             'deposit p 1000',
             '; the time and date (MIN, HOUR, DAY, MONTH, YEAR at 105-111): now, in %d' % self.year(),
             'deposit %o %o' % (MIN, t.tm_min), 'deposit %o %o' % (HOUR, t.tm_hour),
             'deposit %o %o' % (DAY, t.tm_mday), 'deposit %o %o' % (MONTH, t.tm_mon),
             'deposit %o %o' % (YEAR, self.year() % 100),
             '; NITP: the IMPs it sums up, 1-%d (live here: %s); NLTP: its lines (MODLNS, below)' % (
                 nitp, ', '.join(map(str, imps)) or 'none'),
             'deposit %o %o' % (NITP, (-nitp) & 0o177777),
             'deposit %o %o' % (NLTP, (-len(words)) & 0o177777),
             '; NOMVER: IMP 3050 (else every first report is logged as a new IMP version)',
             'deposit %o %o' % (NOMVER, IMP_VERSION),
             '; the limits of the free list, S+F and REAS counts (121-126), for IMP 3050: %s' % ', '.join(
                 '%s %d-%d' % (k, lim[k][0], lim[k][1]) for k in ('free', 'sf', 'reas'))] + \
            ['deposit %o %o' % (LIMITS + 2 * i + j, lim[k][j]) for i, k in enumerate(('free', 'sf', 'reas'))
             for j in (0, 1)] + \
            ['; MODLNS: the lines of this network between IMPs it can name (1-31; modem*32+IMP per byte)%s' % (
                 '; not: %s' % ', '.join(left) if left else '')]
        for i in range(NLINES):
            w, what = words[i] if i < len(words) else (0, None)
            if what:
                o.append('; line %d: IMP/modem %s' % (i + 1, what))
            o.append('deposit %o %06o' % (MODLNS + i, w))
        silent = [n for n in range(1, 32) if n not in imps]
        o += ['; the log Teletype: viewers on the terminal port (arpa tty), a copy to tty1.txt (arpa log)',
              'set tty1 copy=%s' % os.path.join(node.dir, 'tty1.txt'),
              'attach -u tty1 %d' % node.port('tty'),
              '; spare time: sleep in the background loop (%s) until an interrupt or a message;' % idle,
              '; the machine runs at %d instructions a second, tied to the wall clock' % ips,
              'set cpu idle=%s' % idle,
              'dep cpu idleips %d' % ips,
              '; INIT (it clears the IMP tables), up to the background loop',
              'break %o' % BACK, 'go', 'nobreak %o' % BACK,
              '; the IMPs it can name that are not in this network (%s): dead already, so that the',
              '; minute scan does not declare them DN one by one (their timeout counters at 4: it',
              '; sets them back to 3 without a word; a report from one of them would still count)']
        o[-3] = o[-3] % (', '.join(map(str, silent)) or 'none')
        o += ['deposit %o 4' % (TIMEOUT + n) for n in silent]
        o += ['go']
        return '\n'.join(o) + '\n'

    def command(self, node):
        os.makedirs(node.dir, exist_ok=True)
        with open(os.path.join(node.dir, 'ncc.simh'), 'w') as f:
            f.write(self.config(node))
        for f in ('panel.status', 'converter.json'):
            try:
                os.unlink(os.path.join(node.dir, f))
            except OSError:
                pass
        open(os.path.join(node.dir, 'tty1.start'), 'w').write('%d\n' % fsize(os.path.join(node.dir, 'tty1.txt')))
        return 'exec %s' % shlex.quote(os.path.join(HERE, 'run.sh'))

    def stop(self, node, con):
        if not con.simh_prompt(self.wru, tries=2):
            return False, 'no sim> prompt after control-E'
        con.send('q\r')
        return True, 'simulator left (run.sh stops the converter)'

    # -- what it believes
    def panel(self, node):
        """The panel's state: {'age', 'lamps', 'imps', 'alarm', 'switches'} or None."""
        age, d = read_kv(os.path.join(node.dir, 'panel.status'))
        if d is None or 'LAMPS' not in d:
            return None
        lamps = int(d['LAMPS'], 8)
        return {'age': round(age, 1), 'lamps': lamps, 'imps': lamp_imps(lamps),
                'alarm': d.get('ALARM') == '1', 'switches': int(d.get('SW', '177777'), 8),
                'scans': int(d.get('SCANS', '0'))}

    def printed(self, node):
        """What the log Teletype printed in this run."""
        p = os.path.join(node.dir, 'tty1.txt')
        try:
            start = int(open(os.path.join(node.dir, 'tty1.start')).read())
        except (OSError, ValueError):
            start = 0
        try:
            with open(p, 'rb') as f:
                f.seek(start)
                return f.read().decode('latin-1')
        except OSError:
            return ''

    def converter(self, node):
        try:
            return json.load(open(os.path.join(node.dir, 'converter.json')))
        except (OSError, ValueError):
            return {}

    def view(self, node):
        """The NCC's own view for the web page and arpa status --json."""
        pn = self.panel(node)
        txt = self.printed(node)
        bel = printer_beliefs(txt)
        cv = self.converter(node)
        return {'panel': pn, 'log': {str(k): v for k, v in sorted(bel.items())},
                'up': sorted(k for k, v in bel.items() if v == 'UP'),
                'down': sorted(k for k, v in bel.items() if v == 'DN'),
                'printed': 'ARPA NETWORK LOG' in txt,
                'converter': {'imp_ready': cv.get('imp_ready'), 'counts': cv.get('counts'),
                              'imps': sorted(int(k) for k in (cv.get('imps') or {})),
                              'time': cv.get('time')} if cv else None}

    def status(self, node, con):
        v = self.view(node)
        pn, ev = v['panel'], []
        if pn is None:
            return {'state': 'starting', 'net': None, 'evidence': ['no panel.status yet'], 'ncc': v}
        if pn['age'] > 30:
            return {'state': 'halted', 'net': None, 'ncc': v,
                    'evidence': ['panel.status %d s old: the simulation is not running' % pn['age']]}
        if not v['printed']:
            return {'state': 'starting', 'net': None, 'ncc': v,
                    'evidence': ['the log Teletype has not printed its first page yet']}
        ev.append('NCC believes %d IMP%s up%s' % (len(v['up']), '' if len(v['up']) == 1 else 's',
                  ': ' + ', '.join(map(str, v['up'])) if v['up'] else ''))
        if v['down']:
            ev.append('and down: %s' % ', '.join(map(str, v['down'])))
        ev.append('lamps %s%s' % (', '.join(map(str, pn['imps'])) or 'all dark',
                                  ', ALARM' if pn['alarm'] else ''))
        cv, net = v['converter'], None
        if cv:
            net = 'on' if cv.get('imp_ready') else 'off'
            c = cv.get('counts') or {}
            ev.append('converter: IMP %d %s, %d reports passed from IMP %s' % (
                node.imp, 'ready' if cv.get('imp_ready') else 'not ready', c.get('reports', 0),
                ', '.join(map(str, cv['imps'])) or '-'))
            hi = [i for i in cv['imps'] if i > 31]
            if hi:
                ev.append('IMP %s above 31: NCC 52 does not take their reports' % ', '.join(map(str, hi)))
        else:
            ev.append('no converter state yet')
        return {'state': 'up', 'net': net, 'evidence': ev, 'ncc': v}


def fsize(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0
