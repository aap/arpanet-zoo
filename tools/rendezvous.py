#!/usr/bin/env python3
"""rendezvous.py: the meeting point of arpanet-zoo's joining lines.

Two people whose computers sit behind NAT routers (no port forwarding) join
their segments by a modem line anyway: each end's line bridge (`arpa
_bridge`, lib/arpalink.py) registers here, learns the other end's public
address and port as this server sees it, and the two ends then send their
datagrams to each other directly (UDP hole punching).  The IMP traffic does
not pass through this server, unless both a server started with --relay and
a line configured with "relay" ask for that: the fallback for NAT routers
where punching fails (symmetric NAT, carrier-grade NAT of phone networks).

This file is self-contained (Python 3.6+, standard library only): copy it
alone to any machine with a fixed public address and run

    python3 rendezvous.py --port 4004            # one UDP port in the firewall
    python3 rendezvous.py --port 4004 --port 4005 --relay

The second port only serves `arpa link test`'s NAT-type estimate.  The
server keeps nothing on disk and can be restarted at any time: the bridges
register again every few seconds.

What it knows: an opaque 16-byte rendezvous id per line (derived from the
line's secret, which it never sees) and the addresses of the two ends.
Registrations are checked for return routability (a cookie bound to the
sender's address), so that nobody can register somebody else's address;
replies are never larger than what reaches only a confirmed address, every
source address is rate-limited and datagrams are size-limited, so the
server cannot be used as an amplifier.  The bridges authenticate each other
with an HMAC on every datagram (doc/design.md, "Joining lines through NAT"):
the server, or anybody on the path, can drop or delay the traffic but not
inject into an IMP.  This is authentication, not encryption.

The protocol (all integers big-endian; MAC = HMAC-SHA256 truncated to 16
bytes) is defined here and used by arpa's bridge too.
"""

import argparse
import hashlib
import hmac
import ipaddress
import os
import select
import socket
import struct
import sys
import time

MAGIC = b'AZ\x01'           # 'AZ', protocol version 1
T_REG, T_COOKIE, T_INFO, T_PROBE, T_SEEN, T_PEER, T_DATA, T_RELAY, T_RELAYED = range(1, 10)
TYPES = {T_REG: 'reg', T_COOKIE: 'cookie', T_INFO: 'info', T_PROBE: 'probe', T_SEEN: 'seen',
         T_PEER: 'peer', T_DATA: 'data', T_RELAY: 'relay', T_RELAYED: 'relayed'}
MAXPKT = 1500               # larger datagrams are dropped (an IMP's are < 300 bytes)
MACLEN = 16
F_RELAY = 1                 # REG flags: this end wants the relay
I_RELAY, I_PEER = 1, 2      # INFO flags: the server relays; the other end is registered
P_HEAR_DIRECT, P_HEAR_RELAY = 1, 2   # PEER flags: I hear you (directly / through the relay)
FRESH = 300                 # seconds: how old a timestamped message may be (clock skew included)
PROBE_MIN = 48              # a probe is at least this long; its answer is shorter

# REG   hdr rid(16) side(1) flags(1) session(8) sts(8) ts(8) ncand(1) cand*  mac(16)  clen(1) cookie  [smac(16)]
#       (hdr .. mac is the "blob" the server hands the other end, which checks the MAC with the line's key)
# COOKIE hdr rid side cookie(16)
# INFO  hdr rid side flags(1) your-addr [peer-addr blen(2) blob]
# PROBE hdr nonce(8) padding (>= PROBE_MIN bytes)
# SEEN  hdr nonce(8) your-addr server-port(2) nports(1) port(2)*
# PEER  hdr side session(8) sts(8) ts(8) seq(8) flags(1) heard-session(8) mac(16)
# DATA  hdr side session(8) seq(8) payload mac(16)
# RELAY hdr rid side inner          (inner: a whole PEER or DATA datagram)
# RELAYED hdr inner
# addr: family(1: 4 or 6) address(4 or 16) port(2)


def hdr(t):
    return MAGIC + bytes([t])


def ptype(b):
    """The type of datagram B, or None if it is not ours."""
    if len(b) < 4 or b[:3] != MAGIC or b[3] not in TYPES:
        return None
    return b[3]


def mac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()[:MACLEN]


def ok_mac(key, data, tag):
    return hmac.compare_digest(mac(key, data), tag)


def link_keys(secret, lid):
    """(rendezvous id, MAC key) of the line LID with SECRET (bytes): the
    server sees only the rendezvous id, which says nothing about LID."""
    rid = hmac.new(secret, b'arpanet-zoo rendezvous id ' + lid.encode(), hashlib.sha256).digest()[:16]
    key = hmac.new(secret, b'arpanet-zoo line key ' + lid.encode(), hashlib.sha256).digest()
    return rid, key


def pack_addr(a):
    ip = ipaddress.ip_address(a[0])
    return bytes([ip.version]) + ip.packed + struct.pack('>H', a[1])


def unpack_addr(b, off):
    """((address, port), new offset); ValueError on garbage."""
    if off >= len(b):
        raise ValueError('short')
    fam = b[off]
    n = {4: 4, 6: 16}.get(fam)
    if n is None or off + 1 + n + 2 > len(b):
        raise ValueError('bad address')
    ip = str(ipaddress.ip_address(b[off + 1:off + 1 + n]))
    port = struct.unpack('>H', b[off + 1 + n:off + 3 + n])[0]
    return (ip, port), off + 3 + n


def ms():
    return int(time.time() * 1000)


def fresh(ts_ms, now=None):
    return abs((now or time.time()) - ts_ms / 1000.0) <= FRESH


def parse_reg(b):
    """The fields of a REG datagram (without checking any MAC)."""
    if len(b) < 4 + 16 + 1 + 1 + 8 + 8 + 8 + 1 + MACLEN + 1:
        raise ValueError('short')
    o = 4
    rid, side, flags = b[o:o + 16], b[o + 16], b[o + 17]
    o += 18
    session, sts, ts = b[o:o + 8], struct.unpack('>Q', b[o + 8:o + 16])[0], struct.unpack('>Q', b[o + 16:o + 24])[0]
    o += 24
    n = b[o]
    o += 1
    cands = []
    for _ in range(n):
        a, o = unpack_addr(b, o)
        cands.append(a)
    if o + MACLEN + 1 > len(b):
        raise ValueError('short')
    blob_end = o + MACLEN
    tag = b[o:blob_end]
    cl = b[blob_end]
    cookie = b[blob_end + 1:blob_end + 1 + cl]
    if len(cookie) != cl:
        raise ValueError('short cookie')
    rest = b[blob_end + 1 + cl:]
    return {'rid': rid, 'side': side, 'flags': flags, 'session': session, 'sts': sts, 'ts': ts,
            'cands': cands, 'mac': tag, 'blob': b[:blob_end], 'signed': b[:o], 'cookie': cookie,
            'smac_data': b[:blob_end + 1 + cl], 'smac': rest}


def make_reg(rid, side, flags, session, sts, cands, key, cookie=b'', server_key=None):
    body = hdr(T_REG) + rid + bytes([side, flags]) + session + struct.pack('>QQ', sts, ms()) + \
        bytes([len(cands)]) + b''.join(pack_addr(c) for c in cands)
    b = body + mac(key, body) + bytes([len(cookie)]) + cookie
    if server_key:
        b += mac(server_key, b)
    return b


def make_probe(nonce):
    b = hdr(T_PROBE) + nonce
    return b + b'\0' * (PROBE_MIN - len(b))


def parse_seen(b):
    o = 4
    nonce = b[o:o + 8]
    addr, o = unpack_addr(b, o + 8)
    sport = struct.unpack('>H', b[o:o + 2])[0]
    n = b[o + 2]
    ports = [struct.unpack('>H', b[o + 3 + 2 * i:o + 5 + 2 * i])[0] for i in range(n)]
    return nonce, addr, sport, ports


def parse_info(b):
    o = 4
    rid, side, flags = b[o:o + 16], b[o + 16], b[o + 17]
    you, o = unpack_addr(b, o + 18)
    r = {'rid': rid, 'side': side, 'flags': flags, 'you': you, 'peer': None, 'blob': None}
    if flags & I_PEER:
        r['peer'], o = unpack_addr(b, o)
        bl = struct.unpack('>H', b[o:o + 2])[0]
        r['blob'] = b[o + 2:o + 2 + bl]
        if len(r['blob']) != bl:
            raise ValueError('short blob')
    return r


# ---------------------------------------------------------------------------
# The server.

class Bucket:
    """A token bucket: RATE per second, up to BURST."""
    __slots__ = ('rate', 'burst', 'tokens', 't')

    def __init__(self, rate, burst):
        self.rate, self.burst, self.tokens, self.t = rate, burst, burst, time.time()

    def take(self, n=1.0, now=None):
        now = now or time.time()
        self.tokens = min(self.burst, self.tokens + (now - self.t) * self.rate)
        self.t = now
        if self.tokens >= n:
            self.tokens -= n
            return True
        return False


class Reg:
    __slots__ = ('addr', 'sock', 'blob', 'flags', 'session', 't', 'relay_pk', 'relay_by', 'relayed')

    def __init__(self, addr, sock, p, now):
        self.addr, self.sock, self.blob, self.flags, self.session, self.t = addr, sock, p['blob'], p['flags'], \
            p['session'], now
        self.relay_pk = Bucket(500, 1000)               # packets/s through the relay
        self.relay_by = Bucket(256 * 1024, 512 * 1024)  # bytes/s
        self.relayed = 0


class Server:
    EXPIRE = 60             # s: a registration not renewed is forgotten
    MAX_REGS = 20000
    MAX_REGS_PER_IP = 64
    MAX_IPS = 65536

    def __init__(self, ports, bind='0.0.0.0', relay=False, key=None, log=print, ip_rate=60, ip_burst=120,
                 relay_total=2 * 1024 * 1024):
        self.ports, self.relay, self.key, self.log = list(ports), relay, key, log
        self.socks = {}
        fam = socket.AF_INET6 if ':' in bind else socket.AF_INET
        for p in self.ports:
            s = socket.socket(fam, socket.SOCK_DGRAM)
            s.bind((bind, p))
            self.socks[s] = p
        self.secret = os.urandom(32)          # for cookies; new at every start
        self.regs = {}                         # (rid, side) -> Reg
        self.per_ip = {}                       # ip -> number of registrations
        self.buckets = {}                      # ip -> Bucket
        self.ip_rate, self.ip_burst = ip_rate, ip_burst
        self.relay_total = Bucket(relay_total, relay_total)
        self.stats = dict.fromkeys(('rx', 'tx', 'big', 'limited', 'strange', 'badkey', 'cookies', 'regs',
                                    'probes', 'relayed', 'relay_refused'), 0)
        self.t_stats = time.time()

    def cookie(self, addr, rid, side, epoch):
        return mac(self.secret, pack_addr(addr) + rid + bytes([side]) + struct.pack('>Q', epoch))

    def good_cookie(self, c, addr, rid, side, now):
        e = int(now // 60)
        return len(c) == MACLEN and any(hmac.compare_digest(c, self.cookie(addr, rid, side, x)) for x in (e, e - 1))

    def send(self, sock, b, addr):
        try:
            sock.sendto(b, addr)
            self.stats['tx'] += 1
        except OSError:
            pass

    def expire(self, now):
        for k, r in list(self.regs.items()):
            if now - r.t > self.EXPIRE:
                self.drop(k)

    def drop(self, k):
        r = self.regs.pop(k, None)
        if r:
            ip = r.addr[0]
            self.per_ip[ip] = self.per_ip.get(ip, 1) - 1
            if self.per_ip[ip] <= 0:
                self.per_ip.pop(ip, None)

    def info(self, rid, side, now):
        """The INFO datagram for end SIDE of RID."""
        me = self.regs[(rid, side)]
        other = self.regs.get((rid, 1 - side))
        flags = (I_RELAY if self.relay else 0) | (I_PEER if other else 0)
        b = hdr(T_INFO) + rid + bytes([side, flags]) + pack_addr(me.addr)
        if other:
            b += pack_addr(other.addr) + struct.pack('>H', len(other.blob)) + other.blob
        return b

    def handle(self, sock, b, addr, now):
        self.stats['rx'] += 1
        if len(b) > MAXPKT:
            self.stats['big'] += 1
            return
        ip = addr[0]
        bk = self.buckets.get(ip)
        if bk is None:
            if len(self.buckets) >= self.MAX_IPS:
                self.stats['limited'] += 1
                return
            bk = self.buckets[ip] = Bucket(self.ip_rate, self.ip_burst)
        t = ptype(b)
        # relayed traffic has its own (larger) limits per registration
        if t != T_RELAY and not bk.take(1, now):
            self.stats['limited'] += 1
            return
        if t == T_PROBE:
            if len(b) < PROBE_MIN:
                self.stats['strange'] += 1
                return
            self.stats['probes'] += 1
            ports = self.ports[:4]
            r = hdr(T_SEEN) + b[4:12] + pack_addr(addr) + struct.pack('>HB', self.socks[sock], len(ports)) + \
                b''.join(struct.pack('>H', p) for p in ports)
            self.send(sock, r, addr)
        elif t == T_REG:
            self.reg(sock, b, addr, now)
        elif t == T_RELAY:
            self.relay_one(sock, b, addr, now)
        else:
            self.stats['strange'] += 1

    def reg(self, sock, b, addr, now):
        try:
            p = parse_reg(b)
        except (ValueError, IndexError):
            self.stats['strange'] += 1
            return
        if p['side'] not in (0, 1) or not fresh(p['ts'], now):
            self.stats['strange'] += 1
            return
        if self.key is not None:
            if len(p['smac']) != MACLEN or not ok_mac(self.key, p['smac_data'], p['smac']):
                self.stats['badkey'] += 1
                return
        rid, side = p['rid'], p['side']
        if not self.good_cookie(p['cookie'], addr, rid, side, now):
            # return routability first: the answer is smaller than the question
            self.stats['cookies'] += 1
            self.send(sock, hdr(T_COOKIE) + rid + bytes([side]) +
                      self.cookie(addr, rid, side, int(now // 60)), addr)
            return
        k = (rid, side)
        old = self.regs.get(k)
        if old is None:
            if len(self.regs) >= self.MAX_REGS or self.per_ip.get(addr[0], 0) >= self.MAX_REGS_PER_IP:
                self.stats['limited'] += 1
                return
            self.per_ip[addr[0]] = self.per_ip.get(addr[0], 0) + 1
            r = self.regs[k] = Reg(addr, sock, p, now)
            what = 'new'
            self.stats['regs'] += 1
        else:
            what = None
            if old.addr != addr:
                what = 'moved from %s:%d' % old.addr
                self.per_ip[old.addr[0]] = self.per_ip.get(old.addr[0], 1) - 1
                if self.per_ip[old.addr[0]] <= 0:
                    self.per_ip.pop(old.addr[0], None)
                self.per_ip[addr[0]] = self.per_ip.get(addr[0], 0) + 1
            elif old.session != p['session']:
                what = 'restarted'
            old.addr, old.sock, old.blob, old.flags, old.t = addr, sock, p['blob'], p['flags'], now
            old.session = p['session']
            r = old
        other = self.regs.get((rid, 1 - side))
        if what:
            self.log('%s side %d of %s from %s:%d%s%s' % (what, side, rid.hex()[:12], addr[0], addr[1],
                     ' (relay wanted)' if p['flags'] & F_RELAY else '',
                     '; peer at %s:%d' % other.addr if other else '; peer not here yet'))
        self.send(sock, self.info(rid, side, now), addr)
        if what and other:
            # tell the other end at once: both then punch at the same time
            self.send(other.sock, self.info(rid, 1 - side, now), other.addr)

    def relay_one(self, sock, b, addr, now):
        if len(b) < 4 + 17 + 4:
            self.stats['strange'] += 1
            return
        rid, side = b[4:20], b[20]
        r = self.regs.get((rid, side))
        if not self.relay or r is None or r.addr != addr or not r.flags & F_RELAY or side not in (0, 1):
            self.stats['relay_refused'] += 1
            return
        other = self.regs.get((rid, 1 - side))
        inner = b[21:]
        if other is None or ptype(inner) not in (T_PEER, T_DATA):
            self.stats['relay_refused'] += 1
            return
        if not (r.relay_pk.take(1, now) and r.relay_by.take(len(inner), now) and
                self.relay_total.take(len(inner), now)):
            self.stats['limited'] += 1
            return
        if r.relayed == 0:
            self.log('relaying side %d of %s (%s:%d -> %s:%d)' % (side, rid.hex()[:12], addr[0], addr[1],
                                                                 other.addr[0], other.addr[1]))
        r.relayed += 1
        self.stats['relayed'] += 1
        self.send(other.sock, hdr(T_RELAYED) + inner, other.addr)

    def serve(self, until=None):
        last = time.time()
        while until is None or time.time() < until:
            rd, _, _ = select.select(list(self.socks), [], [], 1.0)
            now = time.time()
            for s in rd:
                try:
                    b, addr = s.recvfrom(65535)
                except OSError:
                    continue
                self.handle(s, b, addr[:2], now)
            if now - last > 5:
                last = now
                self.expire(now)
                for ip in [ip for ip, bk in self.buckets.items() if now - bk.t > 120]:
                    del self.buckets[ip]
            if now - self.t_stats > 600:
                self.t_stats = now
                self.log('stats: %d registrations; %s' % (len(self.regs), ' '.join(
                    '%s=%d' % kv for kv in self.stats.items())))


def main(argv=None):
    ap = argparse.ArgumentParser(description='rendezvous server for arpanet-zoo joining lines (UDP)')
    ap.add_argument('--port', type=int, action='append', help='UDP port (default 4004; may be repeated: '
                    'a second port lets arpa link test estimate the NAT type)')
    ap.add_argument('--bind', default='0.0.0.0', help='address to bind (default all IPv4)')
    ap.add_argument('--relay', action='store_true', help='also forward the traffic of lines that ask for it '
                    '(off by default: the fallback where punching fails)')
    ap.add_argument('--key', help='a server key: only registrations that carry its MAC are served '
                    '(the bridges get it with "server_key"); KEY or @FILE')
    ap.add_argument('--quiet', action='store_true', help='no log of registrations')
    a = ap.parse_args(argv)
    key = a.key
    if key and key.startswith('@'):
        key = open(key[1:]).read().strip()
    log = (lambda m: None) if a.quiet else \
        (lambda m: print('%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), m), flush=True))
    try:
        srv = Server(a.port or [4004], a.bind, a.relay, key.encode() if key else None, log)
    except OSError as e:
        sys.exit('rendezvous: %s' % e)
    log('rendezvous server on UDP %s %s%s%s' % (a.bind, ', '.join(map(str, srv.ports)),
        ', RELAY ON' if a.relay else ', no relay', ', server key required' if key else ''))
    try:
        srv.serve()
    except KeyboardInterrupt:
        log('stopped')


if __name__ == '__main__':
    main()
