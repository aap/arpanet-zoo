#!/usr/bin/env python3
"""MIT-MULTICS's front end: the ARPANET TELNET server of the Multics cage.

Multics MR12.8 does not speak NCP.  The ARPANET host is linux-ncp's ncpd
(started by run.sh); this program talks to ncpd's application socket
directly (src/wire.h: LISTEN, READ, WRITE, CLOSE) and carries each visitor's
TELNET connection to a terminal line of DPS8M's FNP (the HSLA lines, a TCP
port on 127.0.0.1), so that every visitor has a Multics line of its own.

  * It listens on socket 1 (the old TELNET of 1971-72, which the TENEXes of
    the zoo speak) and socket 23 (the new TELNET), and starts listening only
    when Multics answers on its terminal lines.
  * Multics echoes: the front end says so (new TELNET: WILL ECHO and
    SUPPRESS-GO-AHEAD; old TELNET: NO ECHO, i.e. "do not echo locally").
    The visitor's end of line (CR LF, CR NUL, LF) becomes the CR that
    Multics wants; DEL and backspace become Multics's erase character #;
    TELNET's IP and BREAK (old TELNET: BREAK) become a Multics QUIT.  Output
    loses Multics's NUL padding and gets NVT line ends.
  * When Multics hangs up the line (after logout) the NCP connection is
    closed; when the visitor's connection closes (or its NCP reports it
    gone), the line is hung up and Multics logs the process out.  A session
    with no input for --idle minutes is ended the same way.
  * At most --lines visitors at a time; the next one gets a polite "all
    lines busy".
  * nodes/ID/fep.json says what it is doing (arpa status reads it);
    fep.log has one line per event, never what anybody typed.

Usage: fep.py --ncp SOCKET --hsla PORT --dir NODEDIR [--lines N] [--idle MIN]
              [--name MIT-MULTICS] [--hint TEXT]

Written for arpanet-zoo after the front end of Oscar Vermeulen's PR #1
(ncp-telnet -s -- fep-line.py): the same last hop, in one process.
"""
import argparse
import json
import os
import re
import select
import signal
import socket
import sys
import time

# ncpd's application requests (linux-ncp src/wire.h); a reply is the type + 1
W_LISTEN, W_READ, W_WRITE, W_CLOSE = 5, 7, 9, 13

IAC, DONT, DO, WONT, WILL, SB, GA, EL, EC, AYT, AO, IP, BRK, DM, NOP, SE = \
    255, 254, 253, 252, 251, 250, 249, 248, 247, 246, 245, 244, 243, 242, 241, 240
O_ECHO, O_SGA, O_TM, O_BINARY = 1, 3, 6, 0
# old TELNET (1971) control codes
OLD_BREAK, OLD_NOECHO = 0o201, 0o203

READ_SIZE = 200        # octets per NCP read (the allocation ncpd gives)
WRITE_CHUNK = 800      # octets per NCP write
ATTACH_TIMEOUT = 15    # s for DPS8M to give a line and Multics its greeting
CLOSE_TIMEOUT = 20


def log(fmt, *a):
    sys.stdout.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), fmt % a))
    sys.stdout.flush()


class Ncp:
    """One datagram socket to ncpd: one outstanding request at a time (ncpd
    sends each reply to the socket that asked)."""
    count = 0

    def __init__(self, ncp, tag):
        Ncp.count += 1
        d = os.path.dirname(ncp) or '.'
        self.path = os.path.join(d, 'client.%d.%s%d' % (os.getpid(), tag, Ncp.count))
        if len(self.path.encode()) > 100:
            raise OSError('socket path too long: %s' % self.path)
        try:
            os.unlink(self.path)
        except OSError:
            pass
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.s.bind(self.path)
        self.s.connect(ncp)
        self.busy = False

    def fileno(self):
        return self.s.fileno()

    def ask(self, msg):
        self.s.send(bytes(msg))
        self.busy = True

    def reply(self):
        self.busy = False
        return self.s.recv(2048)

    def close(self):
        try:
            self.s.close()
        finally:
            try:
                os.unlink(self.path)
            except OSError:
                pass


class Listener:
    def __init__(self, fep, sock):
        self.fep, self.sock = fep, sock
        self.n = None
        self.retry = 0
        self.ok = False

    def start(self):
        s = self.sock
        try:
            if self.n is None:
                self.n = Ncp(self.fep.ncp, 'l%d.' % self.sock)
            self.n.ask([W_LISTEN, s >> 24 & 255, s >> 16 & 255, s >> 8 & 255, s & 255, 8])
            self.ok = True
        except OSError as e:
            log('cannot listen on socket %d (%s): is ncpd running?  Again in 10 s', s, e)
            if self.n is not None:
                self.n.close()
                self.n = None
            self.ok = False
            self.retry = time.time() + 10
        self.fep.changed = True

    def on_reply(self):
        r = self.n.reply()
        if len(r) != 8 or r[0] != W_LISTEN + 1 or r[1] == 0:
            # ncpd: "Already listening" (a listener of an earlier run), table full
            log('listen on socket %d refused by ncpd; again in 5 s', self.sock)
            self.ok = False
            self.retry = time.time() + 5
            self.fep.changed = True
            return
        host, conn = r[1], r[6]
        self.start()                      # one connection per listen request
        self.fep.new_session(host, conn, self.sock)


class Session:
    seq = 0

    def __init__(self, fep, host, conn, sock):
        Session.seq += 1
        self.id = Session.seq
        self.fep, self.host, self.conn, self.sock = fep, host, conn, sock
        self.old = sock == 1
        self.rd = Ncp(fep.ncp, 'r')
        self.wr = Ncp(fep.ncp, 'w')
        self.ct = None
        self.tcp = None
        self.state = 'attach'            # attach -> run -> closing -> done
        self.since = self.last_in = time.time()
        self.line = None
        self.why = None
        self.outq = bytearray()          # to the visitor (TELNET encoded)
        self.toline = bytearray()        # to Multics
        self.att = bytearray()           # DPS8M's output before the line is ours
        self.tn = 0                      # visitor TELNET parser state
        self.tn_verb = 0
        self.cr = False                  # last visitor octet was CR
        self.lcr = False                 # last Multics octet was CR
        self.ltn = 0                     # Multics-side TELNET parser state
        self.enabled = set()             # our options (WILL) in force
        self.refused = set()
        self.caps_hint = False
        self.logged_in = False
        self.inline = bytearray()        # the visitor's line so far (for the caps hint only)
        self.asked = False
        self.deadline = time.time() + ATTACH_TIMEOUT
        self.rd.ask([W_READ, conn, READ_SIZE])

    # -- to the visitor
    def say(self, text):
        b = text.encode('latin-1') if isinstance(text, str) else text
        self.outq += b
        self.pump_write()

    def to_visitor(self, data):
        """Multics output: drop its NUL padding, NVT line ends, escape IAC
        (new TELNET) or keep 7 bits (old)."""
        out = bytearray()
        for c in data:
            if self.ltn:                 # DPS8M's TELNET commands to us
                self.ltn = self.multics_telnet(c)
                continue
            if c == IAC:
                self.ltn = 1
                continue
            if c == 0:
                continue
            if self.old:
                c &= 0o177
            if self.lcr:
                self.lcr = False
                if c == 10:
                    out += b'\r\n'
                    continue
                out += b'\r\0'           # a bare CR (overprinting) is CR NUL
            if c == 13:
                self.lcr = True
                continue
            if c == 10:
                out += b'\r\n'           # a bare LF is CR LF
                continue
            if c == IAC:
                out += b'\xff\xff'       # (new TELNET; old has 7 bits)
                continue
            out.append(c)
        if self.lcr:                     # no LF in this piece: do not hold the CR back
            self.lcr = False
            out += b'\r\0'
        if out:
            self.say(bytes(out))

    def multics_telnet(self, c):
        """Answer DPS8M's negotiation as a TELNET client: it may echo and
        suppress go-ahead (WILL ECHO/SGA/BINARY: DO); we offer nothing."""
        st = self.ltn
        if st == 1:
            if c in (WILL, WONT, DO, DONT):
                self.ltn_verb = c
                return 2
            if c == SB:
                return 3
            if c == IAC:                 # a data 255: not from Multics's 7-bit text
                return 0
            return 0
        if st == 2:
            v = self.ltn_verb
            if v == WILL:
                self.tcp_send(bytes([IAC, DO if c in (O_ECHO, O_SGA, O_BINARY) else DONT, c]))
            elif v == DO:
                self.tcp_send(bytes([IAC, WONT, c]))
            return 0
        if st == 3:                      # subnegotiation: skip to IAC SE
            return 4 if c == IAC else 3
        if st == 4:
            return 0 if c == SE else 3
        return 0

    def pump_write(self):
        if self.wr.busy or not self.outq or self.state == 'done':
            return
        chunk = bytes(self.outq[:WRITE_CHUNK])
        self.wr.ask(bytes([W_WRITE, self.conn]) + chunk)

    def on_write(self):
        r = self.wr.reply()
        n = (r[2] << 8 | r[3]) if len(r) >= 4 else 0
        if n == 0:
            self.end('the connection is gone (write failed)', ncp_dead=True)
            return
        del self.outq[:n]
        if self.state == 'closing' and not self.outq:
            self.close_ncp()
        else:
            self.pump_write()

    # -- from the visitor
    def on_read(self):
        r = self.rd.reply()
        if len(r) < 2 or r[0] != W_READ + 1:
            self.end('bad read reply', ncp_dead=True)
            return
        data = r[2:]
        if not data:
            self.end('the visitor closed the connection', ncp_dead=True)
            return
        if self.state in ('closing', 'done'):
            return
        self.rd.ask([W_READ, self.conn, READ_SIZE])
        self.last_in = time.time()
        b = self.from_visitor(data)
        if b:
            if self.state == 'run':
                self.tcp_send(b)
            else:
                self.toline += b         # typed during the attach: after it

    def from_visitor(self, data):
        out = bytearray()
        for c in data:
            if self.old:
                if c >= 0o200:
                    if c == OLD_BREAK:
                        out += bytes([IAC, BRK])
                    continue
            else:
                if self.tn == 1:         # after IAC
                    self.tn = 0
                    if c == IAC:
                        pass             # a data 255
                    elif c in (WILL, WONT, DO, DONT):
                        self.tn, self.tn_verb = 2, c
                        continue
                    elif c == SB:
                        self.tn = 3
                        continue
                    else:
                        if c in (IP, BRK):
                            out += bytes([IAC, BRK])
                        elif c == EC:
                            out += b'#'
                        elif c == EL:
                            out += b'@'
                        elif c == AYT:
                            self.say('\r\n[%s: yes]\r\n' % self.fep.name)
                        continue
                elif self.tn == 2:
                    self.tn = 0
                    self.negotiate(self.tn_verb, c)
                    continue
                elif self.tn == 3:
                    self.tn = 4 if c == IAC else 3
                    continue
                elif self.tn == 4:
                    self.tn = 0 if c == SE else 3
                    continue
                elif c == IAC:
                    self.tn = 1
                    continue
            # data
            if self.cr:
                self.cr = False
                if c in (0, 10):
                    continue             # CR NUL, CR LF: the CR went already
            if c == 13:
                self.cr = True
                out += b'\r'
                self.line_done()
                continue
            if c == 10:
                out += b'\r'
                self.line_done()
                continue
            if c == 0:
                continue
            if c in (8, 127):
                out += b'#'              # Multics's erase character
                if self.inline:
                    self.inline.pop()
                continue
            out.append(c)
            if len(self.inline) < 200:
                self.inline.append(c)
        return bytes(out)

    def line_done(self):
        """Before login: a line in capitals only gets one hint (TENEX with
        RAISE sends LOGIN GUEST, which Multics cannot know)."""
        ln = self.inline.decode('latin-1')
        self.inline = bytearray()
        if self.logged_in or self.caps_hint:
            return
        letters = [ch for ch in ln if ch.isalpha()]
        if len(letters) >= 3 and all(ch.isupper() for ch in letters):
            self.caps_hint = True
            self.say('\r\n[%s front end: Multics tells upper from lower case, and your terminal '
                     'sends capitals only.  On TENEX, leave TELNET and type NO RAISE (and '
                     'LOWERCASE) to the EXEC first.  Visitors log in with:  %s]\r\n'
                     % (self.fep.name, self.fep.login_hint))

    def negotiate(self, verb, opt):
        if verb == DO:
            if opt == O_TM:
                self.say(bytes([IAC, WILL, O_TM]))
            elif opt in (O_ECHO, O_SGA):
                if opt not in self.enabled:
                    self.enabled.add(opt)
                    self.say(bytes([IAC, WILL, opt]))
            elif opt not in self.refused:
                self.refused.add(opt)
                self.say(bytes([IAC, WONT, opt]))
        elif verb == DONT:
            if opt in self.enabled:
                self.enabled.discard(opt)
                self.say(bytes([IAC, WONT, opt]))
        elif verb == WILL:
            if opt == O_SGA:
                if ('do', opt) not in self.enabled:
                    self.enabled.add(('do', opt))
                    self.say(bytes([IAC, DO, opt]))
            elif ('dont', opt) not in self.refused:
                self.refused.add(('dont', opt))
                self.say(bytes([IAC, DONT, opt]))

    # -- the Multics line
    def attach(self):
        f = self.fep
        try:
            self.tcp = socket.create_connection(('127.0.0.1', f.hsla), 5)
        except OSError as e:
            self.say('\r\n%s: Multics is not answering on its terminal lines (%s).\r\n'
                     'It may be starting or shutting down: please try again in a minute.\r\n'
                     % (f.name, e.strerror or e))
            self.end('no terminal line: %s' % e)
            return
        self.tcp.setblocking(False)

    def tcp_send(self, b):
        if self.tcp is None:
            return
        try:
            self.tcp.sendall(b)
        except (BlockingIOError, InterruptedError):
            # 127.0.0.1 and small amounts: a full buffer means DPS8M is stuck
            self.toline += b
        except OSError:
            self.end('the terminal line failed')

    def on_tcp(self):
        try:
            data = self.tcp.recv(4096)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            data = b''
        if not data:
            if self.state == 'attach':
                self.say('\r\n%s: no terminal line could be had; please try again later.\r\n' % self.fep.name)
            self.end('Multics hung up')
            return
        if self.state == 'attach':
            self.att += data
            t = self.att.decode('latin-1')
            if 'HSLA Port' in t and not self.asked:
                self.asked = True
                self.tcp_send(b'\r')     # the first free line
            m = re.search(r'Attached to line (\S+)\r?\n', t)
            if m:
                self.line = m.group(1)
                self.state = 'run'
                rest = self.att[self.att.index(m.group(0).encode('latin-1')) + len(m.group(0)):]
                self.att = bytearray()
                log('session %d: host %03o socket %d on line %s', self.id, self.host, self.sock, self.line)
                self.fep.changed = True
                if rest:
                    self.to_visitor(bytes(rest))
                if self.toline:
                    b, self.toline = bytes(self.toline), bytearray()
                    self.tcp_send(b)
            elif re.search(r'(?i)no (free|available)|busy|full', t):
                self.say('\r\nAll terminal lines of %s are in use; please try again later.\r\n' % self.fep.name)
                self.end('DPS8M: %s' % t.strip()[-60:])
            return
        if not self.logged_in and re.search(rb'logged in', data):
            self.logged_in = True
        self.to_visitor(data)

    # -- the end
    def end(self, why, ncp_dead=False):
        if self.state in ('closing', 'done'):
            if ncp_dead and self.state == 'closing':
                self.close_ncp()
            return
        self.why = why
        self.state = 'closing'
        if self.tcp is not None:
            try:
                self.tcp.close()         # DPS8M hangs up the line; Multics logs out
            except OSError:
                pass
            self.tcp = None
        log('session %d (host %03o, line %s) ends after %d s: %s', self.id, self.host,
            self.line or '-', time.time() - self.since, why)
        self.fep.changed = True
        if ncp_dead or not self.outq:
            self.close_ncp()
        else:
            self.deadline = time.time() + CLOSE_TIMEOUT   # flush what Multics said last

    def close_ncp(self):
        if self.ct is not None:
            return
        try:
            self.ct = Ncp(self.fep.ncp, 'c')
            self.ct.ask([W_CLOSE, self.conn])
        except OSError as e:
            log('session %d: no close through ncpd (%s)', self.id, e)
            self.done()
            return
        self.deadline = time.time() + CLOSE_TIMEOUT

    def on_close(self):
        self.ct.reply()
        self.done()

    def done(self):
        self.state = 'done'
        for n in (self.rd, self.wr, self.ct):
            if n is not None:
                n.close()
        if self.tcp is not None:
            self.tcp.close()
            self.tcp = None
        self.fep.changed = True

    def tick(self, now):
        if self.state == 'attach' and now > self.deadline:
            self.say('\r\n%s: Multics did not answer on a terminal line; please try again later.\r\n' % self.fep.name)
            self.end('no line within %d s' % ATTACH_TIMEOUT)
        elif self.state == 'run' and self.fep.idle and now - self.last_in > self.fep.idle:
            self.say('\r\n[%s front end: no input for %d minutes; the line is hung up.]\r\n'
                     % (self.fep.name, self.fep.idle // 60))
            self.end('idle for %d minutes' % (self.fep.idle // 60))
        elif self.state == 'closing' and now > self.deadline:
            if self.ct is None:
                self.close_ncp()
            else:
                self.done()

    def socks(self):
        s = []
        for n in (self.rd, self.wr, self.ct):
            if n is not None and n.busy:
                s.append(n)
        if self.tcp is not None:
            s.append(self.tcp)
        return s


class Fep:
    def __init__(self, a):
        self.ncp, self.hsla, self.dir = a.ncp, a.hsla, a.dir
        self.lines, self.idle = a.lines, a.idle * 60
        self.name, self.login_hint = a.name, a.hint
        self.sessions = []
        self.listeners = []
        self.multics = None
        self.changed = True
        self.started = time.time()
        self.stopping = False
        self.status_t = 0

    def greeting(self):
        return ('%s (ARPANET host %d): Multics MR12.8 on the DPS8M simulator, reached\r\n'
                'through a Linux NCP front end.  Visitors log in with:  %s\r\n'
                'Multics tells upper from lower case: type it as shown.\r\n'
                % (self.name, self.host, self.login_hint))

    def new_session(self, host, conn, sock):
        try:
            s = Session(self, host, conn, sock)
        except OSError as e:
            log('host %03o socket %d: no session (%s)', host, sock, e)
            return
        live = [x for x in self.sessions if x.state in ('attach', 'run')]
        if s.old:
            s.say(bytes([OLD_NOECHO]))
        else:
            s.enabled |= {O_ECHO, O_SGA, ('do', O_SGA)}
            s.say(bytes([IAC, WILL, O_ECHO, IAC, WILL, O_SGA, IAC, DO, O_SGA]))
        self.sessions.append(s)
        self.changed = True
        if len(live) >= self.lines:
            s.say('\r\n%s: all %d visitor lines are in use.  Please try again in a few minutes.\r\n'
                  % (self.name, self.lines))
            log('session %d: host %03o socket %d refused: all %d lines in use', s.id, host, sock, self.lines)
            s.end('all lines busy')
            return
        s.say(self.greeting())
        s.attach()

    def probe(self):
        """Does Multics answer on a terminal line (its greeting)?"""
        try:
            t = socket.create_connection(('127.0.0.1', self.hsla), 3)
        except OSError:
            return None
        got = b''
        try:
            t.settimeout(1)
            end = time.time() + 12
            sent = False
            while time.time() < end:
                try:
                    b = t.recv(4096)
                except socket.timeout:
                    b = None
                if b == b'':
                    break
                if b:
                    got += b
                if not sent and b'HSLA Port' in got:
                    t.sendall(b'\r')
                    sent = True
                m = re.search(rb'(Multics MR[\d.]+:[^\r\n]*)', got)
                if m and b'Load =' in got:
                    return m.group(1).decode('latin-1')
        except OSError:
            pass
        finally:
            t.close()
        return None

    def write_status(self, force=False):
        now = time.time()
        if not (self.changed or force or now - self.status_t > 30):
            return
        self.changed = False
        self.status_t = now
        st = {'pid': os.getpid(), 'started': self.started, 'time': now,
              'multics': self.multics, 'lines': self.lines, 'idle_minutes': self.idle // 60,
              'listening': sorted(l.sock for l in self.listeners if l.ok),
              'sessions': [{'id': s.id, 'host': s.host, 'socket': s.sock, 'line': s.line,
                            'state': s.state, 'since': int(s.since), 'idle': int(now - s.last_in)}
                           for s in self.sessions if s.state != 'done']}
        p = os.path.join(self.dir, 'fep.json')
        with open(p + '.new', 'w') as f:
            json.dump(st, f)
        os.replace(p + '.new', p)

    def run(self):
        self.host = int(os.environ.get('ARPA_HOST', '6'))
        signal.signal(signal.SIGTERM, lambda *a: setattr(self, 'stopping', True))
        signal.signal(signal.SIGINT, lambda *a: setattr(self, 'stopping', True))
        signal.signal(signal.SIGHUP, lambda *a: setattr(self, 'stopping', True))
        log('front end for %s: Multics terminal lines at 127.0.0.1:%d, ncpd at %s, %d visitor lines, '
            'idle limit %s', self.name, self.hsla, self.ncp, self.lines,
            '%d minutes' % (self.idle // 60) if self.idle else 'none')
        # 1. Multics up?  2. ncpd there?  Then listen.
        while not self.stopping and self.multics is None:
            self.write_status()
            self.multics = self.probe()
            if self.multics is None:
                time.sleep(3)
        if self.stopping:
            return
        log('Multics answers: "%s"', self.multics)
        while not self.stopping and not os.path.exists(self.ncp):
            time.sleep(0.5)
        for sk in (1, 23):
            ls = Listener(self, sk)
            self.listeners.append(ls)
            ls.start()
        log('listening on sockets 1 (old TELNET) and 23 (new TELNET)')
        self.changed = True
        while not self.stopping:
            self.write_status()
            rl = [l.n for l in self.listeners if l.n is not None and l.n.busy]
            for s in self.sessions:
                rl += s.socks()
            try:
                r, _, _ = select.select(rl, [], [], 1.0)
            except InterruptedError:
                continue
            for x in r:
                for l in self.listeners:
                    if x is l.n:
                        try:
                            l.on_reply()
                        except OSError as e:
                            log('listener on socket %d: %s', l.sock, e)
                            l.n.close()
                            l.n, l.ok, l.retry = None, False, time.time() + 10
                for s in list(self.sessions):
                    if s.state == 'done':
                        continue
                    try:
                        if x is s.rd:
                            s.on_read()
                        elif x is s.wr:
                            s.on_write()
                        elif x is s.ct:
                            s.on_close()
                        elif x is s.tcp:
                            s.on_tcp()
                    except OSError as e:
                        log('session %d: ncpd: %s', s.id, e)
                        s.end('ncpd failed', ncp_dead=True)
                        if s.state != 'done':
                            s.done()
            now = time.time()
            for l in self.listeners:
                if not l.ok and l.retry and now > l.retry:
                    l.retry = 0
                    l.start()
            for s in list(self.sessions):
                s.tick(now)
            self.sessions = [s for s in self.sessions if s.state != 'done']
        # stopping: hang up every line, close every connection (briefly)
        log('stopping: %d sessions', len([s for s in self.sessions if s.state != 'done']))
        for s in self.sessions:
            if s.state in ('attach', 'run'):
                s.say('\r\n[%s is shutting down.]\r\n' % self.name)
                s.end('front end stopped')
        end = time.time() + 5
        while time.time() < end and any(s.state != 'done' for s in self.sessions):
            rl = []
            for s in self.sessions:
                rl += [n for n in (s.wr, s.ct) if n is not None and n.busy]
            if not rl:
                break
            r, _, _ = select.select(rl, [], [], 0.5)
            for x in r:
                for s in self.sessions:
                    if x is s.wr:
                        s.on_write()
                    elif x is s.ct:
                        s.on_close()
            for s in self.sessions:
                if s.state == 'closing' and s.ct is None and not s.outq:
                    s.close_ncp()
        for s in self.sessions:
            if s.state != 'done':
                s.done()
        for l in self.listeners:
            if l.n is not None:
                l.n.close()
        self.listeners = []
        self.multics = None
        self.write_status(force=True)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--ncp', default=os.environ.get('NCP'))
    p.add_argument('--hsla', type=int, required=True)
    p.add_argument('--dir', required=True)
    p.add_argument('--lines', type=int, default=6)
    p.add_argument('--idle', type=int, default=30, help='minutes without input before a hang-up (0: never)')
    p.add_argument('--name', default=os.environ.get('ARPA_NAME', 'MIT-MULTICS'))
    p.add_argument('--hint', default='enter Guest')
    a = p.parse_args()
    if not a.ncp:
        p.error('--ncp (or NCP) is needed')
    Fep(a).run()


if __name__ == '__main__':
    main()
