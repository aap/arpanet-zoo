#!/usr/bin/env python3
"""BBN-NCC's converter: IMP 3050's reports to NCC 52's report of 1971.

NCC 52 (5 Nov 1971) takes one kind of report from an IMP: code 101, 56
words.  The IMPs of the zoo run IMP 3050 (Sep 1973), which sends each IMP's
reports to host 0 of IMP 5 (BBNIMP) as two messages from its fake host 3:

  303  the trouble report (TRBL, 22057 in the 3050 listing: code 301 there,
       303 since BBN's PATCH.3050, which the zoo's impcode.simh carries: "de
       22524 000303").  Sent every TRBF ticks, and at once when SWCH sees an
       anomaly change (then alone).  Words, counting the interface's flag
       word as 0:
         3 code, 4 anomaly (SWS: host-up bits, switches), 5 RSFNCC (restart
         indicator), 6-8 halt P, A, X, 9-12 free, REAS, S+F, allocate counts,
         13 version, 14 HOST34, 15 TIPVER, 16 host under test, 17 its NOPs
         sent, 18 received, 19+2i routing messages sent on line i (to 377),
         20+2i line i's word (below), 29 line speeds, 30-32 trap P, A, X,
         33 checksum (words 3-33 sum to 0).
  302  the statistics, right after a periodic 303: 4+2i line i's packet and
       word throughput, 14+10h host h's ten throughput counts, 54 checksum.

  The line word is the 1971 one (TRBL builds it so): bit 15 line down, bit
  14 looped, bits 8-13 the neighbour IMP, bits 0-7 errors (routing messages
  missed).

NCC 52's 101 (its BTR, 3000 in the listing; leader checked against 040300
with mask 177740, so only IMPs 0-31; code 101; buffer words 3-55 sum to 0):

    0 flags  1 leader: 040000 FOR-IMP + 300 (host 3) + IMP  2 leader 2
    3 code 101   4 anomaly   5 free   6 S+F   7 REAS   8 version
    9 host under test  10 NOPs sent  11 received  12 routing messages sent
    13+2i line i's word   14+2i line i's packet throughput
    23+8h host h's first eight throughput counts   55 checksum

What the two programs mean by the numbers, from NCC 52's BTR: it takes
the free, S+F and REAS counts with 1000 (octal) added (it subtracts that
before it compares them with its limits, 121-126); word 12 is the number of
routing messages the IMP sent on each line in the interval, against which
it sets each line's missed ones ("LINE 3: ERRORS MINUS 15/94").  NCC 52
had a report a minute from each IMP; the zoo's IMPs send theirs every 10
seconds (TRBF ticks of an RTC that counts 20 us, where BBN's counted 100).
So the converter passes one 101 a minute per IMP (--every): the last
trouble report's state, and the counts of the minute (throughput, routing
messages sent and missed) added up.  The first report of an IMP goes at
once (it comes UP at once), and so does a trouble report SWCH sends alone
(an anomaly changed: no 302 follows it within two seconds).  A line that
is down missed everything it was sent: its count is that number, which
NCC 52 does not report as errors (the line's DOWN is the news).  A line to
an IMP above 31 is passed as no line (down, no neighbour): NCC 52 would
take the neighbour's number modulo 32 ("MODEM 2 CONNECTED TO IMP 17" for
IMP 49, every minute; in 1973 IMP 17 is MITRE).

The source IMP stays in the leader: NCC 52 itself drops IMPs above 31.
Everything else is passed on unchanged both ways: the ready line (flag-only
datagrams), and whatever else the IMP or the NCC sends.

The H316 host interface's UDP format (h316_udp.c): "H316", a sequence
number, a word count, the words (big-endian); word 0 is the interface's
flags (FINAL 1, READY 2).  A message of several datagrams ends with the one
that has FINAL; a flag-only datagram is the ready line, not a message.

Usage: converter.py --imp-bind [H:]P --imp-peer H:P --ncc-bind [H:]P
                    --ncc-peer H:P [--every SECONDS] [--state FILE]
                    [--capture FILE] [--verbose]

The state file (JSON, rewritten when something changes and at least every
10 s) says what was passed to the NCC from which IMP; --capture appends
every message from the IMP as a JSON line (test fixtures).

After Oscar Vermeulen's converter (github.com/obsolescence/BBN-NCC,
work/conv/converter.py, Dec 2026), for arpanet-zoo's cages/ncc: per IMP,
with the trouble report's line words, a minute's counts.
"""
import argparse
import json
import os
import select
import signal
import socket
import struct
import sys
import time

MAGIC = 0x48333136
FINAL, READY = 0o1, 0o2
TROUBLE, TROUBLE_1973, STATS, NCC_REPORT = 0o301, 0o303, 0o302, 0o101
LEADER_FROM_STATS = 0o40300          # FOR-IMP and fake host 3
LINES, HOSTS = 5, 4
PAIR_WAIT = 2.0                      # seconds a 303 waits for its 302


def decode(data):
    """(sequence, [words]) of a datagram, or None."""
    if len(data) < 10:
        return None
    magic, seq, count = struct.unpack('!IIH', data[:10])
    if magic != MAGIC or len(data) != 10 + 2 * count:
        return None
    return seq, list(struct.unpack('!%dH' % count, data[10:]))


def encode(seq, words):
    return struct.pack('!IIH', MAGIC, seq & 0xffffffff, len(words)) + \
        struct.pack('!%dH' % len(words), *[w & 0o177777 for w in words])


def checksum_ok(words, first, last):
    return sum(words[first:last + 1]) & 0o177777 == 0


def line_word(w):
    """The 1971/1973 line word: {'down', 'looped', 'neighbour', 'errors'}."""
    return {'down': bool(w & 0o100000), 'looped': bool(w & 0o40000),
            'neighbour': (w >> 8) & 0o77, 'errors': w & 0o377}


def parse_trouble(m):
    """IMP 3050's trouble report (code 301 or 303), words as on the wire
    (0: flags).  None when it is too short."""
    if len(m) < 34:
        return None
    return {'imp': m[1] & 0o77, 'code': m[3], 'anomaly': m[4], 'restart': m[5],
            'halt': m[6:9], 'free': m[9], 'reas': m[10], 'sf': m[11], 'alloc': m[12],
            'version': m[13], 'host34': m[14], 'tipver': m[15],
            'hltest': m[16], 'hlsent': m[17], 'hlrcvd': m[18],
            'routing': [m[19 + 2 * i] for i in range(LINES)],
            'lines': [m[20 + 2 * i] for i in range(LINES)],
            'speeds': m[29], 'trap': m[30:33], 'checksum': checksum_ok(m, 3, 33)}


def parse_stats(m):
    """IMP 3050's statistics (code 302)."""
    if len(m) < 55:
        return None
    return {'imp': m[1] & 0o77, 'thru': [m[4 + 2 * i] for i in range(LINES)],
            'thruw': [m[5 + 2 * i] for i in range(LINES)],
            'hosts': [m[14 + 10 * h:24 + 10 * h] for h in range(HOSTS)],
            'checksum': checksum_ok(m, 3, 54)}


COUNT_BIAS = 0o1000                  # NCC 52 subtracts it from free, S+F, REAS
EVERY = 60.0                         # seconds between two 101s of an IMP


class Minute:
    """The counts of one IMP since its last 101."""
    def __init__(self):
        self.sent = [0] * LINES          # routing messages sent per line
        self.missed = [0] * LINES
        self.thru = [0] * LINES
        self.hosts = [[0] * 8 for _ in range(HOSTS)]

    def add_trouble(self, t):
        for i in range(LINES):
            r = t['routing'][i]
            if r != 0o177777:            # -1: a line the IMP does not have
                self.sent[i] += r
                self.missed[i] += t['lines'][i] & 0o377

    def add_stats(self, s):
        for i in range(LINES):
            self.thru[i] += s['thru'][i]
        for h in range(HOSTS):
            for k in range(8):
                self.hosts[h][k] += s['hosts'][h][k]


def build_101(imp, trouble, minute=None, flags=FINAL | READY):
    """NCC 52's report (56 words with the flag word) from IMP's last trouble
    report (or None) and the counts of its minute (a Minute, or None: the
    trouble report's own)."""
    t = trouble or {}
    if minute is None:
        minute = Minute()
        if trouble:
            minute.add_trouble(trouble)
    lines = t.get('lines') or [0o100000] * LINES
    up = [minute.sent[i] for i in range(LINES) if not lines[i] & 0o100000]
    sent = min(max(up or minute.sent), 0o377)
    words = []
    for i in range(LINES):
        w = lines[i]
        missed = min(minute.missed[i], 0o377)
        if (w >> 8) & 0o77 > 31 and not w & 0o100000:
            w = 0o100000                 # to an IMP NCC 52 cannot name: no line for it
        if w & 0o100000:
            missed = sent                # a dead line missed all of them
        words.append((w & 0o177400) | missed)
    r = [flags, LEADER_FROM_STATS | (imp & 0o77), 0, NCC_REPORT,
         t.get('anomaly', 0)]
    r += [(t.get(k, 0) + COUNT_BIAS) & 0o177777 if t else 0 for k in ('free', 'sf', 'reas')]
    r += [t.get('version', 0), t.get('hltest', 0), t.get('hlsent', 0), t.get('hlrcvd', 0), sent]
    for i in range(LINES):
        r += [words[i], min(minute.thru[i], 0o177777)]
    for h in range(HOSTS):
        r += [min(x, 0o177777) for x in minute.hosts[h]]
    r.append((-sum(r[3:55])) & 0o177777)
    assert len(r) == 56
    return [w & 0o177777 for w in r]


def endpoint(spec, default_host='127.0.0.1'):
    host, _, port = spec.rpartition(':')
    return (host or default_host, int(port))


class Converter:
    def __init__(self, a):
        self.imp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.imp.bind(endpoint(a.imp_bind, '0.0.0.0'))
        self.ncc = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ncc.bind(endpoint(a.ncc_bind))
        self.imp_peer, self.ncc_peer = endpoint(a.imp_peer), endpoint(a.ncc_peer)
        self.seq = {'imp': 0, 'ncc': 0}
        self.verbose, self.state_file, self.capture = a.verbose, a.state, a.capture
        self.every = a.every
        self.partial = []                 # words of a message from the IMP so far
        self.imp_ready = False
        self.last_imp = 0.0               # time of the last datagram from the IMP
        self.imps = {}                    # IMP: {'trouble', 'stats', 'pending', ...}
        self.n = {'trouble': 0, 'stats': 0, 'reports': 0, 'other': 0, 'bad': 0,
                  'from_ncc': 0, 'ready': 0, 'above31': 0}
        self.started = time.time()
        self.changed, self.written = True, 0.0

    def log(self, msg):
        print('%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg), flush=True)

    def send(self, side, words):
        sock, peer = (self.ncc, self.ncc_peer) if side == 'ncc' else (self.imp, self.imp_peer)
        try:
            sock.sendto(encode(self.seq[side], words), peer)
        except OSError as e:
            self.log('send to %s %s:%d: %s' % (side, peer[0], peer[1], e))
        self.seq[side] += 1

    def report(self, imp):
        st = self.imps[imp]
        st['pending'] = None
        r = build_101(imp, st.get('trouble'), st.get('minute'),
                      FINAL | (READY if self.imp_ready else 0))
        st['minute'] = Minute()
        self.send('ncc', r)
        self.n['reports'] += 1
        st['reports'] = st.get('reports', 0) + 1
        st['last'] = time.time()
        if imp > 31:
            self.n['above31'] += 1
        self.changed = True
        if self.verbose:
            self.log('101 for IMP %d: anomaly %06o, free %d, sent %d, lines %s' % (
                imp, r[4], r[5] - COUNT_BIAS, r[12], ' '.join('%06o' % r[13 + 2 * i] for i in range(LINES))))

    def from_imp(self, words):
        self.last_imp = time.time()
        if not words:
            return
        if len(words) == 1:               # the ready line
            r = bool(words[0] & READY)
            if r != self.imp_ready:
                self.log('IMP %s' % ('ready' if r else 'not ready'))
            self.imp_ready = r
            self.n['ready'] += 1
            self.send('ncc', words)
            return
        self.imp_ready = bool(words[0] & READY)
        self.partial += words[1:] if self.partial else words
        if not words[0] & FINAL:
            return
        m, self.partial = self.partial, []
        if self.capture:
            with open(self.capture, 'a') as f:
                f.write(json.dumps({'t': round(time.time(), 1), 'words': m}) + '\n')
        code = m[3] if len(m) > 3 else None
        if code in (TROUBLE, TROUBLE_1973):
            t = parse_trouble(m)
            if t is None or not t['checksum']:
                self.n['bad'] += 1
                self.log('trouble report of %d words with a bad checksum or too short: passed on' % len(m))
                self.send('ncc', m)
                return
            st = self.imps.setdefault(t['imp'], {'minute': Minute()})
            if st.get('trouble') is None:
                self.log('first report from IMP %d%s' % (t['imp'],
                         ' (above 31: NCC 52 takes IMPs 1-31 only)' if t['imp'] > 31 else ''))
            if st.get('pending'):          # the last one had no 302 after it
                self.report(t['imp'])
            st['trouble'] = t
            st['minute'].add_trouble(t)
            st['pending'] = time.time() + PAIR_WAIT
            self.n['trouble'] += 1
        elif code == STATS:
            s = parse_stats(m)
            if s is None or not s['checksum']:
                self.n['bad'] += 1
                self.send('ncc', m)
                return
            st = self.imps.setdefault(s['imp'], {'minute': Minute()})
            st['minute'].add_stats(s)
            st['pending'] = None
            self.n['stats'] += 1
            if not st.get('last') or time.time() - st['last'] >= self.every - PAIR_WAIT:
                self.report(s['imp'])
        else:
            self.n['other'] += 1
            if self.verbose:
                self.log('message from the IMP, %d words, leader %06o %06o: passed on' %
                         (len(m), m[1] if len(m) > 1 else 0, m[2] if len(m) > 2 else 0))
            self.send('ncc', m)

    def from_ncc(self, words):
        self.n['from_ncc'] += 1
        self.send('imp', words)

    def tick(self):
        now = time.time()
        for imp, st in self.imps.items():
            if st.get('pending') and now >= st['pending']:
                self.report(imp)          # a 303 of its own (SWCH): no 302 came
        if self.imp_ready and self.last_imp and now - self.last_imp > 5:
            self.log('nothing from the IMP for 5 s: not ready')
            self.imp_ready = False
            self.send('ncc', [FINAL])
        if self.state_file and (self.changed and now - self.written >= 1 or now - self.written >= 10):
            self.write_state()

    def write_state(self):
        self.changed, self.written = False, time.time()
        out = {'pid': os.getpid(), 'started': self.started, 'time': self.written,
               'imp_ready': self.imp_ready, 'last_from_imp': self.last_imp or None,
               'counts': self.n, 'imps': {}}
        for imp, st in sorted(self.imps.items()):
            t = st.get('trouble') or {}
            out['imps'][str(imp)] = {
                'last': st.get('last'), 'reports': st.get('reports', 0),
                'anomaly': t.get('anomaly'), 'version': t.get('version'),
                'counts': {k: t.get(k) for k in ('free', 'reas', 'sf', 'alloc')} if t else None,
                'lines': [dict(line_word(w), word=w) for w in t.get('lines') or []],
                'for_ncc': imp <= 31}
        tmp = self.state_file + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(out, f, indent=1)
        os.replace(tmp, self.state_file)

    def run(self):
        self.log('converter: IMP at %s:%d (here %s), NCC at %s:%d (here %s)' % (
            self.imp_peer[0], self.imp_peer[1], '%s:%d' % self.imp.getsockname(),
            self.ncc_peer[0], self.ncc_peer[1], '%s:%d' % self.ncc.getsockname()))
        while True:
            r, _, _ = select.select([self.imp, self.ncc], [], [], 0.5)
            for sock in r:
                try:
                    data, addr = sock.recvfrom(65535)
                except OSError:
                    continue
                d = decode(data)
                if d is None:
                    self.n['bad'] += 1
                    continue
                (self.from_imp if sock is self.imp else self.from_ncc)(d[1])
            self.tick()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--imp-bind', required=True)
    p.add_argument('--imp-peer', required=True)
    p.add_argument('--ncc-bind', required=True)
    p.add_argument('--ncc-peer', required=True)
    p.add_argument('--every', type=float, default=EVERY)
    p.add_argument('--state')
    p.add_argument('--capture')
    p.add_argument('--verbose', action='store_true')
    a = p.parse_args(argv)
    c = Converter(a)

    def bye(sig, frame):
        c.log('converter: signal %d, ending (%s)' % (sig, ', '.join('%s %d' % kv for kv in c.n.items())))
        if c.state_file:
            c.write_state()
        sys.exit(0)
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    signal.signal(signal.SIGHUP, bye)
    c.run()


if __name__ == '__main__':
    main()
