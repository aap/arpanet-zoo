#!/usr/bin/env python3
"""tests/ncc.py: BBN-NCC's converter, offline (arpa test --ncc).

tests/ncc/reports.jsonl are messages that IMP 3050 sent to host 0 of IMP 5
in a run of the default network (IMPs 5, 6, 31, 49; converter.py --capture):
trouble reports (303) and statistics (302) of each IMP, and one of IMP 31
whose line to IMP 6 was down (IMP 6 stopped).  Checked: the reports parse
and their checksums hold; the line words name the right neighbours; the
101s for NCC 52 have its length, leader, code and checksum, the counts with
NCC 52's bias, a dead line's missed count equal to the sent count; the
converter's cadence (an IMP's first report at once, then one a minute with
the minute's counts added up, a trouble report alone after two seconds);
the ready line passed through.  With an H316 that has the NCC devices
(argument 1, from arpa test --ncc: run/ext/open-simh/BIN/h316), NCC 52
itself takes the 101s: it prints "IMP  5: UP" and the others on its log
Teletype, and IMP 49 (above 31) not."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'cages', 'ncc'))
import converter as C          # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok)))
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, ': ' + detail if detail else ''), flush=True)


def fixtures():
    return [json.loads(l)['words'] for l in open(os.path.join(REPO, 'tests', 'ncc', 'reports.jsonl'))]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def strftime(self, *a):
        return time.strftime(*a)


def converter(every=60.0):
    a = type('A', (), dict(imp_bind='127.0.0.1:0', imp_peer='127.0.0.1:9', ncc_bind='127.0.0.1:0',
                           ncc_peer='127.0.0.1:9', state=None, capture=None, verbose=False, every=every))
    c = C.Converter(a)
    c.sent = []
    c.send = lambda side, words: c.sent.append((side, list(words)))
    c.log = lambda msg: None
    return c


def main():
    msgs = fixtures()
    tr = [C.parse_trouble(m) for m in msgs if m[3] == C.TROUBLE_1973]
    st = [C.parse_stats(m) for m in msgs if m[3] == C.STATS]
    check('fixtures', len(tr) == 5 and len(st) == 5, '%d trouble reports, %d statistics' % (len(tr), len(st)))
    check('checksums', all(t['checksum'] for t in tr) and all(s['checksum'] for s in st))
    by = {t['imp']: t for t in tr[:4]}
    nb = {i: [C.line_word(w) for w in t['lines']] for i, t in by.items()}
    check('neighbours', (nb[5][0]['neighbour'], nb[5][1]['neighbour'], nb[31][0]['neighbour'],
                         nb[31][1]['neighbour'], nb[49][0]['neighbour']) == (31, 49, 6, 5, 5)
          and not nb[5][0]['down'] and nb[5][2]['down'],
          'IMP 5: 31, 49; IMP 31: 6, 5; IMP 49: 5; IMP 5 line 3 down (it has none)')
    check('dead line in the fixture', C.line_word(tr[4]['lines'][0])['down'] and tr[4]['imp'] == 31,
          'IMP 31 line 1 (to IMP 6) down: %06o' % tr[4]['lines'][0])

    # one 101 from a 303 and its 302
    m = C.Minute()
    m.add_trouble(by[5])
    m.add_stats(st[1])
    r = C.build_101(5, by[5], m)
    check('101 shape', len(r) == 56 and r[1] == 0o40305 and r[3] == 0o101 and sum(r[3:56]) & 0o177777 == 0,
          'leader %06o code %o checksum %s' % (r[1], r[3], sum(r[3:56]) & 0o177777 == 0))
    check('101 counts', r[4] == by[5]['anomaly'] and r[5] == by[5]['free'] + 0o1000 and
          r[6] == by[5]['sf'] + 0o1000 and r[7] == by[5]['reas'] + 0o1000 and r[8] == 0o3050,
          'anomaly %06o free %d (+1000 octal) version %o' % (r[4], r[5] - 0o1000, r[8]))
    up_sent = [by[5]['routing'][i] for i in range(5) if not by[5]['lines'][i] & 0o100000]
    check('101 lines', r[12] == max(up_sent) and (r[13] >> 8) & 0o77 == 31 and not r[13] & 0o100000
          and r[15] & 0o177400 == 0o100000 and r[17] & 0o100000 and r[17] & 0o377 == r[12],
          'sent %d; line 1 to IMP 31; line 2 (to 49, above 31) and line 3 down, missed = sent' % r[12])
    d = C.build_101(31, tr[4], None)
    check('101 dead line', d[13] & 0o100000 and d[13] & 0o377 == d[12], 'IMP 31 line 1: %06o, sent %d' % (d[13], d[12]))
    h = C.build_101(49, by[49], None)
    check('101 IMP above 31', h[1] & 0o77 == 49 and (h[1] ^ 0o40300) & 0o177740,
          'leader %06o: NCC 52 (mask 177740 against 040300) drops it itself' % h[1])

    # cadence
    clock = Clock()
    C.time = clock
    c = converter()
    seq = [m for m in msgs if m[1] & 0o77 == 5]
    c.from_imp(seq[0])
    c.from_imp(seq[1])
    n1 = len([s for s in c.sent if s[0] == 'ncc'])
    for k in range(5):                      # five more cycles, 10 s apart: no report yet
        clock.t += 10
        c.from_imp(seq[0])
        c.from_imp(seq[1])
        c.tick()
    n2 = len([s for s in c.sent if s[0] == 'ncc'])
    clock.t += 10
    c.from_imp(seq[0])
    c.from_imp(seq[1])
    out = [s[1] for s in c.sent if s[0] == 'ncc']
    check('cadence', n1 == 1 and n2 == 1 and len(out) == 2,
          'first report at once, then one after a minute (%d, %d, %d)' % (n1, n2, len(out)))
    if len(out) == 2:
        check('minute sums', out[1][14] == 6 * st[1]['thru'][0] and out[1][12] == min(6 * by[5]['routing'][0], 0o377),
              'line 1 throughput %d = 6 x %d, sent %d' % (out[1][14], st[1]['thru'][0], out[1][12]))
    clock.t += 10
    c.from_imp(seq[0])                      # a 303 alone (SWCH)
    k = len(c.sent)
    clock.t += 1
    c.tick()
    k1 = len(c.sent)
    clock.t += 1.5
    c.tick()
    check('trouble report alone', k1 == k and len(c.sent) == k + 1, 'sent after 2 s without a 302')
    c.from_imp([C.READY | C.FINAL])
    check('ready line', c.sent[-1] == ('ncc', [C.READY | C.FINAL]) and c.imp_ready)
    c.from_ncc([C.READY | C.FINAL])
    check('ready line back', c.sent[-1] == ('imp', [C.READY | C.FINAL]))
    clock.t += 6
    c.tick()
    check('IMP silent', c.sent[-1] == ('ncc', [C.FINAL]) and not c.imp_ready, 'not ready after 5 s of nothing')
    C.time = time

    joining_line()

    h316 = sys.argv[1] if len(sys.argv) > 1 else ''
    if h316 and os.access(h316, os.X_OK) and b'NCC_PANEL_STATUS' in open(h316, 'rb').read():
        ncc52(h316, msgs)
    else:
        print('(no NCC 52 run: no H316 with the NCC devices%s)' % (' at ' + h316 if h316 else ''))
    ok = sum(1 for _, o in RESULTS if o)
    print('%d/%d PASS' % (ok, len(RESULTS)))
    return 0 if ok == len(RESULTS) else 1


def joining_line():
    """NCC 52's configuration in a segment that another segment joins
    (profile playground-server, a laptop's IMP 12 on the line 12-6): the
    other segment's IMP is one NCC 52 sums up, and the joining line is in its
    table of lines (else it logs "IMP 12: MODEM 2 CONNECTED TO IMP 6" at
    every report)."""
    sys.path.insert(0, os.path.join(REPO, 'lib'))
    import arpazoo as Z
    with tempfile.TemporaryDirectory(prefix='arpa-ncc-test-', dir=os.environ.get('TMPDIR', '/var/tmp')) as t:
        os.environ['ARPA_RUN'] = os.path.join(t, 'run')
        exp = {'format': 'arpanet-zoo-segment', 'segment': 'laptop', 'exported': '2026-12-22 03:00',
               'imps': [{'number': 12, 'name': 'IMP 12', 'site': 'ILLINOIS', 'state': 'active'}],
               'hosts': [{'name': 'LINUX-LAPTOP', 'imp': 12, 'host': 1, 'server': True, 'user': True,
                          'new': True, 'state': 'active'}],
               'lines': [], 'border': [{'imps': [12, 6], 'mi': 2, 'address': '192.0.2.1', 'port': 11212}]}
        json.dump(exp, open(os.path.join(t, 'laptop.json'), 'w'))
        json.dump({'foreign': {'laptop': {'file': os.path.join(t, 'laptop.json'), 'imps': [12]}}},
                  open(os.path.join(t, 'over.json'), 'w'))
        profiles, _ = Z.load_profiles()
        files = [f for f in Z.profile_files('playground-server', profiles) if not f.endswith('network.local.json')]
        net = Z.Net(files + [os.path.join(t, 'over.json')])
        node = net.find('bbn-ncc')
        cfg = net.cage(node).config(node)
        check('ncc joining line', 'IMP/modem 6/1-12/2' in cfg,
              ' '.join(l for l in cfg.split('\n') if l.startswith('; line ')))
        live = [l for l in cfg.split('\n') if 'live here' in l][0]
        check('ncc foreign IMP', '12' in live.split('live here: ')[1].split(')')[0].split(', ')
              and 'deposit %o 4' % (0o245 + 12) not in cfg.split('\n'),
              [l for l in cfg.split('\n') if 'live here' in l][0])


def ncc52(h316, msgs):
    """NCC 52 in a simulator of its own, the 101s sent to its host interface."""
    work = tempfile.mkdtemp(prefix='ncc-test-', dir=os.environ.get('TMPDIR', '/var/tmp'))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('127.0.0.1', 0))
    mine = s.getsockname()[1]
    t = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    t.bind(('127.0.0.1', 0))
    theirs = t.getsockname()[1]
    t.close()
    cage = os.path.join(REPO, 'cages', 'ncc')
    tm = time.localtime()
    ini = '\n'.join([
        'reset all', 'set cpu 12k nohsa dma=0 dmc extint=16', 'set cpu noextend',
        'set lpt disabled', 'set mt disabled', 'set clk disabled', 'set fhd disabled', 'set dp disabled',
        'set imp enabled', 'set rtc enabled', 'set rtc interval=100', 'set rtc quantum=32',
        'set wdt enabled', 'set wdt delay=0'] + ['set mi%d disabled' % k for k in range(1, 6)] + [
        'set hi1 enabled', 'set hi1 noconvert', 'attach -u hi1 %d:127.0.0.1:%d' % (theirs, mine)] +
        ['set hi%d disabled' % k for k in range(2, 5)] + [
        'set ncc enabled', 'set tty1 enabled', 'deposit cpu stop_dev 0', 'deposit cpu ss4 1',
        'deposit ncc sw 177777', 'do %s' % os.path.join(cage, 'ncc52.simh'), 'deposit p 1000',
        'deposit 105 %o' % tm.tm_min, 'deposit 106 %o' % tm.tm_hour, 'deposit 107 %o' % tm.tm_mday,
        'deposit 110 %o' % tm.tm_mon, 'deposit 111 %o' % 73, 'deposit 114 3050',
        'deposit 121 50', 'deposit 122 143',
        'set tty1 copy=%s' % os.path.join(work, 'tty1.txt'), 'attach tty1 %s' % os.path.join(work, 'null.txt'),
        'set cpu idle=732', 'dep cpu idleips 1000000', 'go', ''])
    open(os.path.join(work, 'ncc.simh'), 'w').write(ini)
    env = dict(os.environ, NCC_PANEL_STATUS=os.path.join(work, 'panel.status'), NCC_PANEL_CMD='')
    p = subprocess.Popen([h316, 'ncc.simh'], cwd=work, env=env, stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def printed():
            try:
                return open(os.path.join(work, 'tty1.txt'), 'rb').read().decode('latin-1')
            except OSError:
                return ''
        end = time.time() + 30
        while 'TIMEOUT RESUMED' not in printed() and time.time() < end:
            time.sleep(0.3)
        seq = 0
        for imp in (5, 31, 49):
            ms = [m for m in msgs if m[1] & 0o77 == imp][:2]
            mm = C.Minute()
            mm.add_trouble(C.parse_trouble(ms[0]))
            mm.add_stats(C.parse_stats(ms[1]))
            r = C.build_101(imp, C.parse_trouble(ms[0]), mm)
            s.sendto(C.encode(seq, r), ('127.0.0.1', theirs))
            seq += 1
            time.sleep(0.5)
        end = time.time() + 30
        while time.time() < end and not ('IMP 31: UP' in printed() and 'IMP  5: UP' in printed()):
            time.sleep(0.5)
        time.sleep(2)
        txt = printed()
        check('NCC 52 takes the 101s', 'IMP  5: UP' in txt and 'IMP 31: UP' in txt and 'IMP 17' not in txt
              and 'IMP 49' not in txt, 'its log: %s' % ' / '.join(
                  l.strip() for l in txt.replace('\x7f', '').replace('\f', '').splitlines() if 'IMP' in l)[:300])
        st = open(os.path.join(work, 'panel.status')).read() if os.path.exists(os.path.join(work, 'panel.status')) else ''
        lamps = int(st.split('LAMPS ')[1].split()[0], 8) if 'LAMPS ' in st else 0
        check('NCC 52 lamps', lamps & (1 << 11) and lamps & (1 << 17), 'LAMPS %011o: IMP 5 (bit 11), 31 (bit 17)' % lamps)
    finally:
        p.terminate()
        p.stdin.close()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        s.close()
        import shutil
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
