"""arpalink: joining lines through NAT (doc/design.md, "Joining lines through NAT").

A modem line whose description has "via" does not go from IMP to IMP
directly: each of our IMPs on it talks UDP over loopback to a small line
bridge (`arpa _bridge CONFIG`, one process per line end, started and stopped
with the IMP), and the bridge owns the outward socket.  The bridges of the
two ends find each other

  * through a rendezvous server ("via": {"rendezvous": "HOST:PORT", "id": ID}):
    both register, learn the other's public address:port as the server sees
    it (and the other's local address:port, for two machines behind one
    router), and punch: both send until they hear each other.  With
    "relay": true and a server started with --relay, the traffic goes
    through the server when punching fails ("relayed" in arpa status);
  * or directly, when one side can be reached: "via": {"listen": PORT} there,
    "via": {"connect": "HOST:PORT"} on the other.

Every datagram between the bridges carries an HMAC with the line's key
(from its secret, which `arpa link new` makes and which lives only in the
gitignored links.local.json); the payload is the IMP's datagram, unchanged.

The protocol itself is in tools/rendezvous.py (which is also the server, and
is self-contained so that it can be copied alone to a rented machine).
"""

import base64
import binascii
import json
import os
import random
import select
import socket
import struct
import sys
import time

import arpazoo as Z

sys.path.insert(0, os.path.join(Z.REPO, 'tools'))
import rendezvous as RV  # noqa: E402

DEAD = 15          # s without an authenticated datagram from the peer: it is gone, punch again
KEEPALIVE = 2.0    # s between PEER datagrams once the line is through (the NAT mappings stay open)
FAST = 0.5         # s between PEER datagrams while punching (the first FAST_FOR seconds)
FAST_FOR = 12
RELAY_AFTER = 12   # s of punching without success before the relay is used (when allowed)
SERVER_DEAD = 30   # s without an answer from the server: it is unreachable
REG_WAIT, REG_UP = 4, 10   # s between registrations while waiting / once through
# Punching goes in rounds (both ends start one when the server tells them of
# each other, so they keep step): first LOW_FOR seconds of datagrams with a
# small TTL, which open our own NAT's mapping but die before the other end's
# NAT (otherwise the first datagram to arrive there, before that end has sent
# anything, leaves an "unreplied" entry in a Linux-style NAT that makes it
# give the other end's own datagrams another port, and both sides then wait
# for each other for ever); then ordinary datagrams until ROUND; if the line
# is not through by then, QUIET seconds of silence (such stale NAT entries
# time out after 30 s) and a new round.
LOW_FOR, ROUND, QUIET = 2.0, 15.0, 35.0
PUNCH_TTL = 3      # passes a home router (and a second NAT in the house), not the internet

TOKEN_PREFIX = 'azlink1:'


# ---------------------------------------------------------------------------
# links.local.json: the secrets (never in git: *.local.json is ignored)

def links_path():
    return os.environ.get('ARPA_LINKS') or os.path.join(Z.REPO, 'links.local.json')


def load_links():
    try:
        with open(links_path()) as f:
            d = json.load(f)
    except FileNotFoundError:
        return {'links': {}}
    except ValueError as e:
        Z.die('%s: %s' % (links_path(), e))
    d.setdefault('links', {})
    return d


def save_links(d):
    p = links_path()
    tmp = p + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(d, f, indent=1)
        f.write('\n')
    os.replace(tmp, p)


def parse_hostport(s, what='address'):
    h, _, p = s.rpartition(':')
    if not h or not p.isdigit():
        Z.die('%s %r: give HOST:PORT' % (what, s))
    return h.strip('[]'), int(p)


def check_via(via, where):
    """Die on a malformed "via"."""
    if not isinstance(via, dict):
        Z.die('%s: "via" must be an object' % where)
    modes = [k for k in ('rendezvous', 'listen', 'connect') if k in via]
    if len(modes) != 1:
        Z.die('%s: "via" needs exactly one of "rendezvous", "listen", "connect"' % where)
    if 'id' not in via or not isinstance(via['id'], str) or not via['id']:
        Z.die('%s: "via" needs an "id" (the line\'s name both ends agree on: arpa link new)' % where)
    if 'secret' in via:
        Z.die('%s: no "secret" in a description: it belongs into links.local.json (arpa link new / add)' % where)
    if via.get('relay') not in (None, False, True, 'force'):
        Z.die('%s: "relay" is true, false or "force"' % where)
    m = modes[0]
    if m in ('rendezvous', 'connect'):
        parse_hostport(str(via[m]), '%s: via.%s' % (where, m))
    elif not isinstance(via['listen'], int):
        Z.die('%s: via.listen is a UDP port number' % where)
    return m


def via_public(via):
    """The parts of a "via" that may be shown or exported (no secrets)."""
    return {k: v for k, v in via.items() if k not in ('secret', 'server_key', '_file', '_files')}


# ---------------------------------------------------------------------------
# The bridge.

def fmt(a):
    return '%s:%d' % tuple(a) if a else None


def local_ip(toward):
    """The address the kernel would send from toward TOWARD (no datagram is sent)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((toward, 9))
        a = s.getsockname()[0]
        s.close()
        return a
    except OSError:
        return None


class Bridge:
    """One end of a joining line: IMP <-> (loopback) <-> bridge <-> (the
    world) <-> the other end's bridge.  CFG (the file arpa gen writes):
    line, imp, peer_imp, side, mode, server, id, secret, relay, local,
    bind, out_port, bridge_port, imp_port (None: no IMP, for arpa link test),
    status."""

    def __init__(self, cfg, log=None):
        self.cfg = cfg
        self.log_fn = log
        self.mode = cfg['mode']
        self.side = int(cfg['side'])
        secret = binascii.unhexlify(cfg['secret'])
        self.rid, self.key = RV.link_keys(secret, cfg['id'])
        sk = cfg.get('server_key')
        self.server_key = sk.encode() if sk else None
        self.relay_cfg = cfg.get('relay') or False
        self.session = os.urandom(8)
        self.sts = RV.ms()
        self.seq = 0
        self.t0 = time.time()
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.out.bind((cfg.get('bind') or '0.0.0.0', int(cfg.get('out_port') or 0)))
        self.out_port = self.out.getsockname()[1]
        self.imp = None
        if cfg.get('imp_port'):
            self.imp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.imp.bind(('127.0.0.1', int(cfg['bridge_port'])))
            self.imp.connect(('127.0.0.1', int(cfg['imp_port'])))
        self.server = None
        if self.mode == 'rendezvous':
            self.server_name = cfg['server']
            self.resolve_server()
        self.fixed = None
        if self.mode == 'connect':
            h, p = parse_hostport(cfg['connect'])
            self.fixed = (socket.gethostbyname(h), p)
        # what is known of the server
        self.cookie = b''
        self.srv_rx = None          # time of its last answer
        self.public = None          # our address as the server sees it
        self.relay_avail = False
        self.confirmed = False
        self.next_reg = 0
        self.peer_registered = False
        # the peer
        self.cands = []             # [(addr, kind)] to punch
        self.cands_t = 0
        self.psess = None
        self.psts = 0
        self.pmax = 0
        self.precent = set()
        self.paddr = None           # where its authenticated datagrams come from (directly)
        self.pkind = None
        self.t_direct = 0           # last authenticated datagram directly from it
        self.t_relay = 0            # ... through the relay
        self.t_hears_direct = 0     # last time it said it hears us directly
        self.t_hears_relay = 0
        self.relaying = self.relay_cfg == 'force'
        self.next_peer = 0
        self.round_t = 0            # when the present punching round began
        self.rounds = 0
        self.psess_reg = None       # the other end's session as its registration says
        self.punch_ttl = int(cfg.get('punch_ttl') or PUNCH_TTL)
        self.state, self.detail, self.since = None, '', time.time()
        self.events = []
        self.c = dict.fromkeys(('imp_rx', 'imp_tx', 'imp_drop', 'peer_rx', 'peer_tx', 'relay_rx', 'relay_tx',
                                'srv_rx', 'srv_tx', 'bad_mac', 'stranger', 'replay', 'stale', 'peer_restarts',
                                'moves', 'relay_refused'), 0)
        self.next_status = 0
        local = cfg.get('local', True)
        toward = self.server[0] if self.server else (self.fixed[0] if self.fixed else '192.0.2.1')
        lip = cfg.get('local_address') or local_ip(toward)
        self.local_cands = [(lip, self.out_port)] if local and lip and not lip.startswith('127.') else []
        if local and lip and lip.startswith('127.') and cfg.get('bind', '').startswith('127.'):
            self.local_cands = [(cfg['bind'], self.out_port)]      # (tests on one machine)

    # -- bookkeeping
    def event(self, msg):
        self.events.append([time.strftime('%H:%M:%S'), msg])
        del self.events[:-12]
        if self.log_fn:
            self.log_fn(msg)

    def resolve_server(self):
        h, p = parse_hostport(self.server_name)
        try:
            self.server = (socket.gethostbyname(h), p)
        except OSError as e:
            if self.server is None:
                self.server = None
            self.event('cannot resolve %s: %s' % (h, e))

    def sendto(self, b, addr, counter, ttl=None):
        try:
            if ttl:
                self.out.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
            self.out.sendto(b, addr)
            self.c[counter] += 1
        except OSError:
            pass
        finally:
            if ttl:
                self.out.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 64)

    def new_round(self, now, why):
        self.round_t = now
        self.rounds += 1
        self.next_peer = now

    def phase(self, now):
        """'low', 'normal' or 'quiet': where the present punching round is."""
        t = now - self.round_t
        if t < LOW_FOR and self.mode == 'rendezvous':
            return 'low'
        if t < ROUND:
            return 'normal'
        if t < ROUND + QUIET:
            return 'quiet'
        return 'next'

    # -- datagrams of ours
    def next_seq(self):
        self.seq += 1
        return self.seq

    def peer_pkt(self, now):
        flags = (RV.P_HEAR_DIRECT if now - self.t_direct < DEAD else 0) | \
            (RV.P_HEAR_RELAY if now - self.t_relay < DEAD else 0)
        b = RV.hdr(RV.T_PEER) + bytes([self.side]) + self.session + struct.pack(
            '>QQQ', self.sts, RV.ms(), self.next_seq()) + bytes([flags]) + (self.psess or b'\0' * 8)
        return b + RV.mac(self.key, b)

    def data_pkt(self, payload):
        b = RV.hdr(RV.T_DATA) + bytes([self.side]) + self.session + struct.pack('>Q', self.next_seq()) + payload
        return b + RV.mac(self.key, b)

    def via_relay(self, inner):
        if self.server:
            self.sendto(RV.hdr(RV.T_RELAY) + self.rid + bytes([self.side]) + inner, self.server, 'relay_tx')

    def register(self, now):
        if not self.server:
            self.resolve_server()
            if not self.server:
                return
        flags = RV.F_RELAY if self.relay_cfg else 0
        b = RV.make_reg(self.rid, self.side, flags, self.session, self.sts, self.local_cands, self.key,
                        self.cookie, self.server_key)
        self.sendto(b, self.server, 'srv_tx')

    # -- the state
    def direct_both(self, now):
        return now - self.t_direct < DEAD and now - self.t_hears_direct < DEAD

    def relay_both(self, now):
        return now - self.t_relay < DEAD and now - self.t_hears_relay < DEAD

    def judge(self, now):
        srv_ok = self.srv_rx is not None and now - self.srv_rx < SERVER_DEAD
        if self.direct_both(now):
            st = 'direct'
            d = 'to %s (%s candidate)' % (fmt(self.paddr), self.pkind) if self.mode == 'rendezvous' else \
                'to %s' % fmt(self.paddr)
            if self.mode == 'rendezvous' and not srv_ok:
                d += '; server %s not answering (not needed now)' % self.server_name
        elif self.relaying and self.relay_both(now):
            st = 'relayed'
            d = 'through the rendezvous server %s: ALL TRAFFIC GOES THROUGH IT' % self.server_name
        elif self.mode == 'rendezvous' and not srv_ok and now - self.t0 > SERVER_DEAD and \
                now - max(self.t_direct, self.t_relay) > DEAD:
            st = 'dead'
            d = 'rendezvous server %s not answering for %s' % (
                self.server_name, '%d s' % (now - self.srv_rx) if self.srv_rx else 'ever')
        elif now - self.t_direct < DEAD:
            st = 'punching'
            d = 'hear the peer at %s; it does not hear us yet' % fmt(self.paddr)
        elif self.cands or (self.relaying and self.peer_registered):
            st = 'punching'
            ph = self.phase(now)
            d = 'trying %s for %d s (round %d%s)%s' % (
                ', '.join('%s (%s)' % (fmt(a), k) for a, k in self.cands) or 'the relay', now - self.cands_t,
                self.rounds, {'low': ', TTL %d' % self.punch_ttl, 'quiet': ', quiet until the next'}.get(ph, ''),
                '; relay asked for' if self.relaying else '')
        else:
            st = 'waiting for peer'
            if self.mode == 'rendezvous':
                d = ('registered with %s, the other end is not there' % self.server_name) if srv_ok else \
                    'waiting for the rendezvous server %s' % self.server_name
            elif self.mode == 'listen':
                d = 'listening on UDP %d for the other end' % self.out_port
            else:
                d = 'sending to %s, no answer' % fmt(self.fixed)
        if st != self.state:
            self.event('state %s: %s' % (st, d))
            self.state, self.since = st, now
        self.detail = d

    def status(self, now):
        return {'pid': os.getpid(), 'time': now, 'line': self.cfg.get('line'), 'imp': self.cfg.get('imp'),
                'mi': self.cfg.get('mi'), 'peer_imp': self.cfg.get('peer_imp'), 'side': self.side,
                'mode': self.mode, 'server': self.cfg.get('server'), 'connect': self.cfg.get('connect'),
                'id': self.cfg['id'], 'relay_allowed': self.relay_cfg, 'relay_offered': self.relay_avail,
                'state': self.state, 'detail': self.detail, 'since': self.since,
                'path': 'direct' if self.direct_both(now) else ('relay' if self.relaying and self.relay_both(now)
                                                              else None),
                'local': '%s:%d' % (self.cfg.get('bind') or '0.0.0.0', self.out_port),
                'local_candidates': [fmt(a) for a in self.local_cands],
                'public': fmt(self.public), 'peer': fmt(self.paddr), 'peer_kind': self.pkind,
                'candidates': [[fmt(a), k] for a, k in self.cands],
                'heard': round(now - max(self.t_direct, self.t_relay), 1) if max(self.t_direct, self.t_relay) else None,
                'server_heard': round(now - self.srv_rx, 1) if self.srv_rx else None,
                'imp_port': self.cfg.get('imp_port'), 'bridge_port': self.cfg.get('bridge_port'),
                'counters': dict(self.c), 'events': self.events}

    def write_status(self, now):
        p = self.cfg.get('status')
        if not p:
            return
        tmp = p + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(self.status(now), f)
        os.replace(tmp, p)

    # -- receiving
    def from_imp(self, b, now):
        self.c['imp_rx'] += 1
        if self.direct_both(now) or (not self.relaying and self.paddr and now - self.t_direct < DEAD):
            self.sendto(self.data_pkt(b), self.paddr, 'peer_tx')
        elif self.relaying and self.peer_registered:
            self.via_relay(self.data_pkt(b))
        elif self.paddr:
            self.sendto(self.data_pkt(b), self.paddr, 'peer_tx')
        else:
            self.c['imp_drop'] += 1

    def accept_seq(self, sess, seq):
        if sess != self.psess:
            return False
        if seq > self.pmax:
            self.pmax = seq
            self.precent.add(seq)
            if len(self.precent) > 256:
                self.precent = {s for s in self.precent if s > self.pmax - 128}
            return True
        if seq <= self.pmax - 128 or seq in self.precent:
            return False
        self.precent.add(seq)
        return True

    def learned(self, src, relayed, now):
        if relayed:
            self.t_relay = now
            return
        if src != self.paddr:
            kinds = {a: k for a, k in self.cands}
            self.pkind = kinds.get(src) or ('fixed' if self.mode == 'connect' else 'seen')
            self.event('peer at %s (%s)' % (fmt(src), self.pkind) if self.paddr is None else
                       'peer moved from %s to %s' % (fmt(self.paddr), fmt(src)))
            if self.paddr is not None:
                self.c['moves'] += 1
            self.paddr = src
        self.t_direct = now

    def from_peer(self, b, src, relayed, now):
        t = RV.ptype(b)
        if t == RV.T_PEER:
            if len(b) != 4 + 1 + 8 + 24 + 1 + 8 + RV.MACLEN:
                self.c['stranger'] += 1
                return
            if not RV.ok_mac(self.key, b[:-RV.MACLEN], b[-RV.MACLEN:]):
                self.c['bad_mac'] += 1
                return
            side, sess = b[4], b[5:13]
            sts, ts, seq = struct.unpack('>QQQ', b[13:37])
            flags, heard = b[37], b[38:46]
            if side == self.side:
                self.c['bad_mac'] += 1          # our own datagram reflected back
                return
            if not RV.fresh(ts, now):
                self.c['stale'] += 1
                return
            if sess != self.psess:
                if self.psess is not None and sts <= self.psts:
                    self.c['stale'] += 1        # an older session of the peer (a replay)
                    return
                if self.psess is not None:
                    self.c['peer_restarts'] += 1
                    self.event('the other end restarted (new session)')
                self.psess, self.psts, self.pmax, self.precent = sess, sts, 0, set()
                self.t_hears_direct = self.t_hears_relay = 0
            if not self.accept_seq(sess, seq):
                self.c['replay'] += 1
                return
            self.c['relay_rx' if relayed else 'peer_rx'] += 1
            self.learned(src, relayed, now)
            if heard == self.session:
                if flags & RV.P_HEAR_DIRECT:
                    self.t_hears_direct = now
                if flags & RV.P_HEAR_RELAY:
                    self.t_hears_relay = now
            if not relayed and now - self.t_hears_direct > 1 and self.next_peer > now + 0.2:
                self.next_peer = now        # answer at once: the punching then finishes in one round trip
        elif t == RV.T_DATA:
            if len(b) < 4 + 1 + 8 + 8 + RV.MACLEN:
                self.c['stranger'] += 1
                return
            if not RV.ok_mac(self.key, b[:-RV.MACLEN], b[-RV.MACLEN:]):
                self.c['bad_mac'] += 1
                return
            side, sess, seq = b[4], b[5:13], struct.unpack('>Q', b[13:21])[0]
            if side == self.side:
                self.c['bad_mac'] += 1
                return
            if sess != self.psess:
                self.c['stale'] += 1            # wait for its PEER datagram (sent every 2 s)
                return
            if not self.accept_seq(sess, seq):
                self.c['replay'] += 1
                return
            self.c['relay_rx' if relayed else 'peer_rx'] += 1
            self.learned(src, relayed, now)
            if self.imp:
                try:
                    self.imp.send(b[21:-RV.MACLEN])
                    self.c['imp_tx'] += 1
                except OSError:
                    pass                        # the IMP is not running (yet): it will be
        else:
            self.c['stranger'] += 1

    def from_server(self, b, now):
        t = RV.ptype(b)
        try:
            if t == RV.T_COOKIE:
                if b[4:20] != self.rid or len(b) != 4 + 17 + 16:
                    return
                self.c['srv_rx'] += 1
                self.srv_rx = now
                self.cookie = b[21:37]
                self.register(now)
            elif t == RV.T_INFO:
                i = RV.parse_info(b)
                if i['rid'] != self.rid or i['side'] != self.side:
                    return
                self.c['srv_rx'] += 1
                self.srv_rx = now
                if not self.confirmed:
                    self.event('registered with %s, which sees us as %s' % (self.server_name, fmt(i['you'])))
                elif i['you'] != self.public:
                    self.event('our public address changed from %s to %s' % (fmt(self.public), fmt(i['you'])))
                self.confirmed = True
                self.public = i['you']
                self.relay_avail = bool(i['flags'] & RV.I_RELAY)
                self.peer_registered = bool(i['peer'])
                if i['peer']:
                    self.peer_info(i['peer'], i['blob'], now)
            elif t == RV.T_RELAYED:
                if not self.relay_cfg:
                    self.c['relay_refused'] += 1    # our line does not allow the relay: nothing through it
                    return
                self.from_peer(b[4:], self.server, True, now)
            elif t == RV.T_SEEN:
                pass
            else:
                self.c['stranger'] += 1
        except (ValueError, IndexError, struct.error):
            self.c['stranger'] += 1

    def peer_info(self, addr, blob, now):
        """The other end as the server knows it: check its registration's
        MAC (the server could lie about who registered, not forge that)."""
        try:
            p = RV.parse_reg(blob + b'\0')
        except (ValueError, IndexError):
            self.c['bad_mac'] += 1
            return
        if p['rid'] != self.rid or p['side'] != 1 - self.side or \
                not RV.ok_mac(self.key, p['signed'], p['mac']):
            self.c['bad_mac'] += 1
            return
        if not RV.fresh(p['ts'], now):
            self.c['stale'] += 1
            return
        cands = [(addr, 'public')]
        if self.cfg.get('local', True):
            cands += [(tuple(a), 'local') for a in p['cands'] if tuple(a) != addr]
        if cands != self.cands or p['session'] != self.psess_reg:
            self.event('the other end registered: %s' % ', '.join('%s (%s)' % (fmt(a), k) for a, k in cands))
            if cands != self.cands:
                self.cands_t = now
            self.cands, self.psess_reg = cands, p['session']
            if self.paddr and self.pkind == 'seen':
                self.pkind = dict(cands).get(self.paddr, 'seen')
            if not self.direct_both(now):
                self.new_round(now, 'the other end registered')

    # -- the loop
    def tick(self, now):
        if self.mode == 'rendezvous' and now >= self.next_reg:
            self.register(now)
            through = self.direct_both(now) or self.relay_both(now)
            self.next_reg = now + (REG_UP if through and self.confirmed else REG_WAIT) * random.uniform(0.9, 1.1)
            if self.srv_rx and now - self.srv_rx > SERVER_DEAD:
                self.resolve_server()
        if self.paddr and now - self.t_direct > DEAD:
            self.event('nothing from the peer at %s for %d s: punching again' % (fmt(self.paddr), DEAD))
            self.paddr = None
            self.next_reg = now
            self.cands_t = now
            self.new_round(now, 'peer lost')
        # the relay: when allowed, offered, and punching has not worked
        if self.relay_cfg and self.relay_cfg != 'force' and self.mode == 'rendezvous':
            if self.direct_both(now):
                if self.relaying:
                    self.event('direct now: the relay is no longer used')
                self.relaying = False
            elif not self.relaying and self.relay_avail and self.peer_registered and \
                    now - max(self.cands_t, self.t_direct) > RELAY_AFTER:
                self.event('punching failed for %d s: using the relay of %s' % (RELAY_AFTER, self.server_name))
                self.relaying = True
        if now >= self.next_peer:
            ttl = None
            ph = 'normal'
            if self.paddr and now - self.t_direct < DEAD:
                targets = [self.paddr]          # we hear it: answer there, plainly
            elif self.fixed:
                targets = [self.fixed]
            elif not self.cands:
                targets = []
            else:
                targets = [a for a, k in self.cands]
                ph = self.phase(now)
                if ph == 'next':
                    self.new_round(now, 'next round')
                    ph = self.phase(now)
                if ph == 'quiet':
                    targets = []
                elif ph == 'low':
                    ttl = self.punch_ttl
            if self.relay_cfg != 'force':
                for a in targets:
                    self.sendto(self.peer_pkt(now), a, 'peer_tx', ttl if a[0] != '127.0.0.1' and
                                not a[0].startswith('127.') else None)
            if self.relaying and self.peer_registered:
                self.via_relay(self.peer_pkt(now))
            punching = not (self.direct_both(now) or self.relay_both(now))
            fast = punching and ph in ('low', 'normal') and now - self.round_t < ROUND
            self.next_peer = now + (FAST / 2 if ph == 'low' else FAST if fast else KEEPALIVE)
        self.judge(now)
        if now >= self.next_status:
            self.write_status(now)
            self.next_status = now + 1

    def run(self, until=None, stop=None):
        socks = [self.out] + ([self.imp] if self.imp else [])
        while True:
            now = time.time()
            if until and now >= until:
                break
            if stop and stop(self, now):
                break
            rd, _, _ = select.select(socks, [], [], 0.2)
            now = time.time()
            for s in rd:
                try:
                    b, src = s.recvfrom(65535)
                except OSError:
                    continue            # ECONNREFUSED from the IMP's port while it is down
                if s is self.imp:
                    if len(b) <= RV.MAXPKT - 64:
                        self.from_imp(b, now)
                    continue
                src = src[:2]
                if len(b) > RV.MAXPKT:
                    self.c['stranger'] += 1
                elif self.server and src == self.server:
                    self.from_server(b, now)
                else:
                    self.from_peer(b, src, False, now)
            self.tick(now)
        self.write_status(time.time())


def bridge_main(cfgfile):
    """arpa _bridge CONFIG"""
    import signal
    cfg = json.load(open(cfgfile))
    if not cfg.get('secret'):
        Z.die('bridge %s: no secret for line id %r in links.local.json on this machine (arpa link add, '
              'or arpa deploy copies it)' % (cfgfile, cfg.get('id')))
    def bye(*a):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    logf = open(os.path.join(os.path.dirname(cfgfile), 'bridge-mi%s.log' % cfg.get('mi')), 'a', buffering=1)
    log = lambda m: logf.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), m))
    try:
        b = Bridge(cfg, log)
    except OSError as e:
        log('cannot start: %s' % e)
        with open(cfg['status'], 'w') as f:
            json.dump({'pid': os.getpid(), 'time': time.time(), 'state': 'dead', 'detail': 'cannot start: %s' % e,
                       'id': cfg.get('id'), 'mode': cfg.get('mode'), 'counters': {}, 'events': []}, f)
        sys.exit(1)
    b.event('bridge started: line %s, IMP %s mi%s, %s %s, UDP %d out, loopback %s to the IMP' % (
        cfg.get('line'), cfg.get('imp'), cfg.get('mi'), cfg['mode'],
        cfg.get('server') or cfg.get('connect') or '', b.out_port, cfg.get('bridge_port')))
    try:
        b.run()
    finally:
        b.state, b.detail = 'dead', 'bridge stopped'
        b.write_status(time.time())
        log('stopped')


# ---------------------------------------------------------------------------
# What arpa needs: the bridge configurations of an IMP, starting and stopping.

def bridge_ends(net, imp):
    """[(k, line)] of IMP's line ends that go through a bridge."""
    return [(k, ln) for k, peer, pk, ln in net.lines_of(imp) if ln.get('via') and net.line_active(ln)]


def bridge_config(net, imp, k, ln):
    via = ln['via']
    peer = ln['b'] if ln['a'] == imp.number else ln['a']
    link = net.links.get('links', {}).get(via['id'], {})
    mode = check_via(via, 'line %d-%d' % (ln['a'], ln['b']))
    cfg = {'line': '%d-%d' % (ln['a'], ln['b']), 'imp': imp.number, 'mi': k, 'peer_imp': peer,
           'side': 0 if imp.number < peer else 1, 'mode': mode, 'id': via['id'],
           'secret': link.get('secret'), 'server_key': link.get('server_key'),
           'relay': via.get('relay', False), 'local': via.get('local', True),
           'bind': via.get('bind', '0.0.0.0'), 'local_address': via.get('local_address'),
           'out_port': via['listen'] if mode == 'listen' else via.get('port') or net.port('link', imp.number, k,
                                                                                         imp.mach),
           'bridge_port': net.port('bridge', imp.number, k, imp.mach),
           'imp_port': net.port('modem', imp.number, k, imp.mach),
           'status': os.path.join(imp.dir, 'bridge-mi%d.status' % k)}
    if mode == 'rendezvous':
        cfg['server'] = str(via['rendezvous'])
    elif mode == 'connect':
        cfg['connect'] = str(via['connect'])
    return cfg


def write_bridge_configs(net, imp):
    out = []
    for k, ln in bridge_ends(net, imp):
        cfg = bridge_config(net, imp, k, ln)
        p = os.path.join(imp.dir, 'bridge-mi%d.json' % k)
        os.makedirs(imp.dir, exist_ok=True)
        data = json.dumps(cfg, indent=1) + '\n'
        try:
            same = open(p).read() == data
        except OSError:
            same = False
        if not same:
            fd = os.open(p + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as f:
                f.write(data)
            os.replace(p + '.tmp', p)
        out.append((k, p, cfg))
    return out


def bridge_pid(imp, k):
    """The pid of IMP's bridge on line K if it runs (pid file, cmdline and cwd checked)."""
    pf = os.path.join(imp.dir, 'bridge-mi%d.pid' % k)
    try:
        pid = int(open(pf).read().split()[0])
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            cl = f.read()
        if b'_bridge' not in cl or os.path.realpath('/proc/%d/cwd' % pid) != os.path.realpath(imp.dir):
            return None
        with open('/proc/%d/stat' % pid) as f:
            if f.read().rsplit(')', 1)[1].split()[0] == 'Z':
                return None
        return pid
    except (OSError, ValueError, IndexError):
        return None


def start_bridges(net, imp):
    """Start the bridges of IMP's line ends that have none running; [messages]."""
    msgs = []
    for k, p, cfg in write_bridge_configs(net, imp):
        if bridge_pid(imp, k):
            continue
        if not cfg.get('secret'):
            msgs.append('bridge mi%d: NO SECRET for line id %r in %s (arpa link new / add)' % (
                k, cfg['id'], links_path()))
            continue
        pr = Z.subprocess.Popen([sys.executable, Z.ARPA, '_bridge', p], stdin=Z.subprocess.DEVNULL,
                                stdout=Z.subprocess.DEVNULL, stderr=open(os.path.join(imp.dir, 'bridge-mi%d.err' % k),
                                                                         'w'),
                                start_new_session=True, cwd=imp.dir)
        with open(os.path.join(imp.dir, 'bridge-mi%d.pid' % k), 'w') as f:
            f.write('%d\n' % pr.pid)
        msgs.append('bridge mi%d started (pid %d, line %s via %s)' % (k, pr.pid, cfg['line'], describe(cfg)))
    return msgs


def describe(cfg):
    if cfg['mode'] == 'rendezvous':
        return 'rendezvous %s%s' % (cfg['server'], ', relay %s' % ('forced' if cfg['relay'] == 'force' else 'allowed')
                                    if cfg['relay'] else '')
    if cfg['mode'] == 'connect':
        return 'connect %s' % cfg['connect']
    return 'listen UDP %d' % cfg['out_port']


def stop_bridges(imp):
    import signal
    if not os.path.isdir(imp.dir):
        return
    for f in sorted(os.listdir(imp.dir)):
        if f.startswith('bridge-mi') and f.endswith('.pid'):
            k = int(f[len('bridge-mi'):-4])
            pid = bridge_pid(imp, k)
            if pid:
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
                for _ in range(30):
                    if not bridge_pid(imp, k):
                        break
                    time.sleep(0.1)
            try:
                os.unlink(os.path.join(imp.dir, f))
            except OSError:
                pass


def bridge_status(net, imp):
    """{k: status} of IMP's bridges (here), judged: a stale file or a dead
    process is 'dead'."""
    out = {}
    for k, ln in bridge_ends(net, imp):
        p = os.path.join(imp.dir, 'bridge-mi%d.status' % k)
        try:
            s = json.load(open(p))
        except (OSError, ValueError):
            s = None
        pid = bridge_pid(imp, k)
        if not pid:
            s = dict(s or {}, state='dead', detail='no bridge process' + (' (arpa up %s starts it again)' %
                                                                         imp.id))
            s['pid'] = None
        elif s is None:
            s = {'state': 'starting', 'detail': 'no status yet', 'pid': pid}
        elif time.time() - s.get('time', 0) > 10:
            s['state'], s['detail'] = 'dead', 'status file %d s old' % (time.time() - s.get('time', 0))
        s['via'] = via_public(ln['via'])
        out[k] = s
    return out


def bridge_line_text(s):
    c = s.get('counters') or {}
    x = '%s: %s' % (s.get('state'), s.get('detail', ''))
    if c:
        x += ' [to peer %d, from peer %d%s, IMP->%d ->IMP %d%s]' % (
            c.get('peer_tx', 0) + c.get('relay_tx', 0), c.get('peer_rx', 0) + c.get('relay_rx', 0),
            ' (relayed %d/%d)' % (c.get('relay_tx', 0), c.get('relay_rx', 0)) if c.get('relay_tx') or
            c.get('relay_rx') else '', c.get('imp_rx', 0), c.get('imp_tx', 0),
            ', ignored: %s' % ', '.join('%s %d' % (k, c[k]) for k in ('bad_mac', 'stranger', 'replay', 'stale')
                                         if c.get(k)) if any(c.get(k) for k in ('bad_mac', 'stranger', 'replay',
                                                                                'stale')) else '')
    return x


# ---------------------------------------------------------------------------
# arpa link

def make_token(entry):
    d = {k: v for k, v in entry.items() if k in ('id', 'line', 'secret', 'via', 'server_key', 'from')}
    return TOKEN_PREFIX + base64.urlsafe_b64encode(json.dumps(d, separators=(',', ':')).encode()).decode()


def read_token(tok):
    tok = tok.strip()
    if not tok.startswith(TOKEN_PREFIX):
        Z.die('not a link token (it starts with %s)' % TOKEN_PREFIX)
    try:
        return json.loads(base64.urlsafe_b64decode(tok[len(TOKEN_PREFIX):].encode()))
    except ValueError:
        Z.die('the link token is damaged (copy it whole)')


def find_line(net, spec):
    """The line of our description named A-B (either order) or by its via id."""
    for ln in net.lines:
        if ln['foreign']:
            continue
        if (ln.get('via') or {}).get('id') == spec:
            return ln
    try:
        a, b = (int(x) for x in spec.split('-'))
    except ValueError:
        Z.die('line %r: give A-B (two IMP numbers) or a link id' % spec)
    for ln in net.lines:
        if not ln['foreign'] and {ln['a'], ln['b']} == {a, b}:
            return ln
    Z.die('no line %d-%d in the description (arpa list)' % (a, b))


def their_via(via, side_of_listener=None):
    """What the other end puts into its description for our VIA."""
    v = {k: x for k, x in via.items() if k in ('rendezvous', 'id', 'relay')}
    if 'listen' in via:
        v = {'connect': 'YOUR-PUBLIC-ADDRESS:%d' % via['listen'], 'id': via['id']}
    elif 'connect' in via:
        v = {'listen': int(str(via['connect']).rpartition(':')[2]), 'id': via['id']}
    return v


def c_link(net, args):
    if not args or args[0] in ('-h', '--help'):
        print(LINK_HELP.strip())
        return
    cmd, rest = args[0], args[1:]
    if cmd == 'new':
        return link_new(net, rest)
    if cmd == 'add':
        return link_add(net, rest)
    if cmd == 'show':
        return link_show(net, rest)
    if cmd == 'test':
        return link_test(net, rest)
    if cmd == 'forget':
        d = load_links()
        if not rest or rest[0] not in d['links']:
            Z.die('arpa link forget ID (arpa link show)')
        del d['links'][rest[0]]
        save_links(d)
        print('forgot link %s' % rest[0])
        return
    Z.die('arpa link: new, add, show, test, forget (arpa link --help)')


LINK_HELP = """
arpa link new LINE --rendezvous HOST:PORT [--relay] [--id ID] [--server-key KEY]
arpa link new LINE --listen PORT [--id ID]      (this side can be reached on UDP PORT)
arpa link new LINE --connect HOST:PORT [--id ID] (the other side listens there)
        make a secret for the joining line LINE (A-B, two IMP numbers), keep it
        in links.local.json, and print the token to send to the other side
arpa link add TOKEN        the other side's token: the same line here
arpa link show [--token ID]  the links here (no secrets), their bridges' state
arpa link test LINE [--secs N] [--server HOST:PORT]
        without any IMP: is the server there, our public address as it sees it,
        what kind of NAT this is, and can the other end be reached directly
        (the other side runs arpa link test at the same time, or its bridge runs)
arpa link forget ID
"""


def link_new(net, args):
    o = {'--rendezvous': None, '--listen': None, '--connect': None, '--id': None, '--server-key': None}
    flags = {'--relay': False, '--force-relay': False, '--no-local': False}
    line = None
    it = iter(args)
    for a in it:
        if a in o:
            o[a] = next(it, None)
        elif a in flags:
            flags[a] = True
        elif line is None:
            line = a
        else:
            Z.die('arpa link new: what is %r?' % a)
    if not line:
        Z.die('arpa link new LINE --rendezvous HOST:PORT | --listen PORT | --connect HOST:PORT')
    ln = find_line(net, line)
    a, b = sorted((ln['a'], ln['b']))
    modes = [m for m in ('--rendezvous', '--listen', '--connect') if o[m]]
    if len(modes) != 1:
        Z.die('arpa link new: give one of --rendezvous HOST:PORT, --listen PORT, --connect HOST:PORT')
    lid = o['--id'] or 'line-%d-%d-%s' % (a, b, binascii.hexlify(os.urandom(2)).decode())
    via = {'id': lid}
    m = modes[0][2:]
    via[m] = int(o['--listen']) if m == 'listen' else o[modes[0]]
    if flags['--relay'] or flags['--force-relay']:
        via['relay'] = 'force' if flags['--force-relay'] else True
    if flags['--no-local']:
        via['local'] = False
    check_via(via, 'arpa link new')
    d = load_links()
    if lid in d['links']:
        Z.die('link id %s exists already (arpa link show; arpa link forget %s)' % (lid, lid))
    entry = {'id': lid, 'line': [a, b], 'secret': binascii.hexlify(os.urandom(32)).decode(), 'via': via,
             'created': time.strftime('%Y-%m-%d %H:%M'), 'from': net.name}
    if o['--server-key']:
        entry['server_key'] = o['--server-key']
    d['links'][lid] = entry
    save_links(d)
    tv = their_via(via)
    tentry = dict(entry, via=tv)
    print('line %d-%d: link %s kept in %s (with its secret; never commit it)' % (a, b, lid, links_path()))
    print('our end: "via": %s  (the line gets it from %s)' % (json.dumps(via), links_path()))
    print()
    print('Send this to the other side over a channel you trust (it contains the secret):')
    print()
    print('    arpa link add %s' % make_token(tentry))
    print()
    print('Their end will be "via": %s' % json.dumps(tv))
    if m == 'listen':
        print('(replace YOUR-PUBLIC-ADDRESS by the address they reach this machine at; UDP %d must be open here)'
              % via['listen'])


def link_add(net, args):
    if not args:
        Z.die('arpa link add TOKEN (the other side\'s arpa link new prints it)')
    e = read_token(args[0])
    for k in ('id', 'line', 'secret', 'via'):
        if k not in e:
            Z.die('the link token has no %r' % k)
    via = dict(e['via'])
    for a in args[1:]:
        if a.startswith('--connect='):
            via['connect'] = a.split('=', 1)[1]
    check_via(via, 'link token')
    find_line(net, '%d-%d' % tuple(e['line']))
    d = load_links()
    if e['id'] in d['links'] and d['links'][e['id']].get('secret') != e['secret']:
        Z.die('link id %s exists here with another secret (arpa link forget %s first)' % (e['id'], e['id']))
    entry = {'id': e['id'], 'line': e['line'], 'secret': e['secret'], 'via': via,
             'created': time.strftime('%Y-%m-%d %H:%M'), 'from': e.get('from')}
    if e.get('server_key'):
        entry['server_key'] = e['server_key']
    d['links'][e['id']] = entry
    save_links(d)
    print('line %d-%d: link %s from %s kept in %s' % (e['line'][0], e['line'][1], e['id'], e.get('from') or '?',
                                                      links_path()))
    print('our end: "via": %s' % json.dumps(via))
    if 'connect' in via and 'YOUR-PUBLIC-ADDRESS' in str(via['connect']):
        print('NOTE: give the address of the listening side: arpa link add TOKEN --connect=HOST:PORT')


def link_show(net, args):
    d = load_links()
    if args[:1] == ['--token']:
        e = d['links'].get(args[1] if len(args) > 1 else '')
        if not e:
            Z.die('arpa link show --token ID')
        print('arpa link add %s' % make_token(dict(e, via=their_via(e['via']))))
        return
    if not d['links']:
        print('no links (%s): arpa link new LINE ...' % links_path())
    for lid, e in sorted(d['links'].items()):
        ln = None
        for x in net.lines:
            if not x['foreign'] and (x.get('via') or {}).get('id') == lid:
                ln = x
        print('%-22s line %s  %s%s' % (lid, '-'.join(map(str, e.get('line', []))), json.dumps(via_public(e['via'])),
                                       '' if ln else '  (no such line in the description)'))
        if ln:
            for n in (ln['a'], ln['b']):
                imp = net.impnum[n]
                if imp.foreign or not imp.here:
                    continue
                for k, s in bridge_status(net, imp).items():
                    if s.get('id') in (None, lid):
                        print('    IMP %d mi%d bridge %s' % (n, k, bridge_line_text(s)))


# -- arpa link test

def nat_probe(server, secs=2.0):
    """Probe SERVER (and the other ports it lists) from two local sockets;
    the mappings the server sees."""
    res = {'server': '%s:%d' % server, 'answers': []}
    s1 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s1.bind(('0.0.0.0', 0))
    s2 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s2.bind(('0.0.0.0', 0))
    sent = {}
    def probe(s, port, label):
        n = os.urandom(8)
        sent[n] = (label, s.getsockname()[1], port)
        try:
            s.sendto(RV.make_probe(n), (server[0], port))
        except OSError as e:
            res.setdefault('errors', []).append(str(e))
    ports = [server[1]]
    got = {}
    end = time.time() + secs
    asked_more = False
    nxt = 0
    while time.time() < end:
        if time.time() >= nxt:
            for p in ports:
                if ('A', p) not in got:
                    probe(s1, p, 'A')
            if ('B', server[1]) not in got:
                probe(s2, server[1], 'B')
            nxt = time.time() + 0.4
        rd, _, _ = select.select([s1, s2], [], [], 0.1)
        for s in rd:
            try:
                b, src = s.recvfrom(2048)
            except OSError:
                continue
            if RV.ptype(b) != RV.T_SEEN:
                continue
            try:
                nonce, addr, sport, sports = RV.parse_seen(b)
            except (ValueError, IndexError, struct.error):
                continue
            if nonce not in sent:
                continue
            label, lport, port = sent[nonce]
            got[(label, sport)] = {'socket': label, 'local_port': lport, 'server_port': sport, 'seen_as': fmt(addr)}
            if not asked_more:
                asked_more = True
                ports = sorted(set([server[1]] + sports))
        if all(('A', p) in got for p in ports) and ('B', server[1]) in got:
            break
    s1.close()
    s2.close()
    res['answers'] = list(got.values())
    res['server_ports'] = ports
    a = [x for x in got.values() if x['socket'] == 'A']
    b = [x for x in got.values() if x['socket'] == 'B']
    if not got:
        res['verdict'] = 'NO ANSWER from %s:%d (server down, wrong address, or UDP blocked)' % server
        return res
    pub = {x['seen_as'].rsplit(':', 1)[0] for x in got.values()}
    res['public_address'] = sorted(pub)
    lip = local_ip(server[0])
    res['local_address'] = lip
    nat = not (lip in pub)
    res['nat'] = nat
    v = []
    if not nat:
        v.append('no NAT: the server sees our own address %s' % lip)
    if len(a) >= 2:
        same = len({x['seen_as'] for x in a}) == 1
        res['mapping'] = 'endpoint-independent' if same else 'endpoint-dependent'
        v.append('one local port to two server ports: %s -> %s' % (
            'the same mapping' if same else 'DIFFERENT mappings',
            'cone NAT (or none): punching should work' if same else
            'SYMMETRIC NAT: punching will most likely fail from here (use a relay)'))
    else:
        v.append('the server has one port only: NAT type not measured (run it with --port 4004 --port 4005)')
    if a and b:
        pa, pb = int(a[0]['seen_as'].rsplit(':', 1)[1]), int(b[0]['seen_as'].rsplit(':', 1)[1])
        pres = [x['local_port'] == int(x['seen_as'].rsplit(':', 1)[1]) for x in a + b]
        res['port_preserving'] = all(pres)
        v.append('two local ports %d, %d appear as %d, %d (%s)' % (
            a[0]['local_port'], b[0]['local_port'], pa, pb,
            'ports preserved' if all(pres) else 'ports rewritten'))
    res['verdict'] = '; '.join(v)
    return res


def link_test(net, args):
    secs = 30.0
    server = None
    line = None
    it = iter(args)
    for a in it:
        if a == '--secs':
            secs = float(next(it))
        elif a == '--server':
            server = next(it)
        elif line is None:
            line = a
    if line is None and server:
        # only the server and the NAT
        h, p = parse_hostport(server)
        r = nat_probe((socket.gethostbyname(h), p))
        print(json.dumps(r, indent=1))
        return
    if line is None:
        Z.die('arpa link test LINE [--secs N] [--server HOST:PORT]')
    ln = find_line(net, line)
    via = ln.get('via')
    if not via:
        Z.die('line %d-%d has no "via" (arpa link new %d-%d ...)' % (ln['a'], ln['b'], ln['a'], ln['b']))
    ours = [net.impnum[n] for n in (ln['a'], ln['b']) if not net.impnum[n].foreign]
    imp = ours[0]
    k = ln['ka'] if imp.number == ln['a'] else ln['kb']
    if bridge_pid(imp, k):
        Z.die('the bridge of line %d-%d runs (IMP %d is up): arpa status shows its state; arpa link test is for '
              'when it does not' % (ln['a'], ln['b'], imp.number))
    cfg = bridge_config(net, imp, k, ln)
    if not cfg['secret']:
        Z.die('no secret for link %s here (arpa link new / add)' % via['id'])
    cfg['imp_port'] = None
    cfg['status'] = None
    t0 = time.time()
    def log(m):
        print('%5.1f s  %s' % (time.time() - t0, m), flush=True)
    ok = True
    if cfg['mode'] == 'rendezvous':
        h, p = parse_hostport(cfg['server'])
        try:
            sa = (socket.gethostbyname(h), p)
        except OSError as e:
            Z.die('cannot resolve %s: %s' % (h, e))
        r = nat_probe(sa)
        log('server %s: %s' % (cfg['server'], 'ANSWERS' if r['answers'] else 'NO ANSWER'))
        if not r['answers']:
            log(r['verdict'])
            sys.exit(1)
        for x in r['answers']:
            log('  local port %d -> server port %d sees us as %s' % (x['local_port'], x['server_port'],
                                                                       x['seen_as']))
        log('NAT: %s' % r['verdict'])
    try:
        b = Bridge(cfg, log)
    except OSError as e:
        Z.die('cannot bind UDP %s: %s' % (cfg['out_port'], e))
    log('line %s (%s, side %d) from UDP %d, for up to %d s' % (cfg['line'], describe(cfg), b.side, b.out_port, secs))
    done = {}
    def stop(br, now):
        if br.direct_both(now) or (br.relaying and br.relay_both(now)):
            done.setdefault('t', now)
            # a few more round trips, so that the other end sees it too
            return now - done['t'] > 3
        return False
    b.run(until=time.time() + secs, stop=stop)
    now = time.time()
    st = b.status(now)
    if b.public:
        log('our public address as the server sees it: %s' % fmt(b.public))
    if st['path'] == 'direct':
        log('RESULT: the other end reached DIRECTLY at %s (%s candidate)' % (fmt(b.paddr), b.pkind))
    elif st['path'] == 'relay':
        log('RESULT: the other end reached only THROUGH THE RELAY of %s' % cfg.get('server'))
    else:
        ok = False
        log('RESULT: the other end NOT reached (%s: %s)' % (st['state'], st['detail']))
    log('counters: %s' % ', '.join('%s %d' % kv for kv in st['counters'].items() if kv[1]))
    if not ok:
        sys.exit(1)
