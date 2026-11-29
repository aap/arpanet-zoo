"""The IMP cage: the original IMP program (IMP 3050, Sep 1973) on Open SIMH's
H316 with the h316-udp and h316-eom patches.  Configuration: run/gen/impN.simh,
written by arpa gen (lib/arpazoo.py imp_config).  The IMP program and its
generic configuration still live in tenex-zoo (net/impcode.simh,
net/impconfig.simh, from github.com/obsolescence/arpanet); they should move
here."""
import json
import os
import re
import socket
import time

from arpazoo import CageBase


class Cage(CageBase):
    sources = ('open-simh', 'tenex-zoo')
    wru = b'\005'                       # control-E

    def code_dir(self):
        return os.path.join(self.net.ext, 'tenex-zoo', 'net')

    def h316(self):
        return os.path.join(self.net.ext, 'open-simh', 'BIN', 'h316')

    def installed(self, node):
        return os.access(self.h316(), os.X_OK) and os.path.exists(os.path.join(self.code_dir(), 'impcode.simh'))

    def command(self, node):
        return 'exec %s %s' % (self.h316(), os.path.join(self.net.gen, 'imp%d.simh' % node.number))

    def stop(self, node, con):
        if not con.simh_prompt(self.wru, tries=2):
            return False, 'no sim> prompt after control-E'
        con.send('q\r')
        return True, 'simulator left'

    def ask(self, node, cmds, timeout=3):
        """Single commands on the simh remote console (never ^E: that would
        stop the IMP); {command: answer}."""
        out = {}
        try:
            s = socket.create_connection(('127.0.0.1', node.port('imp-console')), timeout=timeout)
        except OSError as e:
            return None
        s.settimeout(0.4)
        buf = b''
        def rd(until, t):
            nonlocal buf
            end = time.time() + t
            while time.time() < end and until not in buf:
                try:
                    d = s.recv(4096)
                    if not d:
                        break
                    buf += d
                except socket.timeout:
                    pass
        rd(b'Running...', 2)
        for c in cmds:
            buf = b''
            s.sendall(c.encode() + b'\r')
            rd(b'\r\nsim> ', 2)
            rd(b'sim> ', 0.3)
            out[c] = buf.decode('latin-1')
        s.close()
        return out

    def status(self, node, con):
        ev, lines, ifs = [], {}, {}
        hosts = [h for h in self.net.hosts_on(node) if h.active]
        mls = [(k, peer) for k, peer, pk, ln in self.net.lines_of(node) if self.net.line_active(ln)]
        cmds = ['examine hi%d ready,rxtot,txtot' % (h.index + 1) for h in hosts] + \
               ['examine mi%d rxtot,txtot' % k for k, _ in mls]
        ans = self.ask(node, cmds)
        if ans is None:
            return {'state': 'starting', 'net': None,
                    'evidence': ['remote console %d not answering' % node.port('imp-console')]}
        def num(txt, reg):
            m = re.search(reg + r':\s*(\d+)', txt)
            return int(m.group(1)) if m else None
        # modem lines: receiving if the packet count grew since the last look
        # (kept in nodes/impN/sample.json; a first look samples twice)
        sf = os.path.join(node.dir, 'sample.json')
        try:
            old = json.load(open(sf))
        except (OSError, ValueError):
            old = {}
        cur = {'t': time.time()}
        for k, peer in mls:
            cur['mi%d' % k] = num(ans['examine mi%d rxtot,txtot' % k], 'RXTOT')
        if not old or not 1 <= cur['t'] - old.get('t', 0) <= 120:
            time.sleep(2)
            again = self.ask(node, ['examine mi%d rxtot,txtot' % k for k, _ in mls]) or {}
            old = cur
            cur = {'t': time.time()}
            for k, peer in mls:
                cur['mi%d' % k] = num(again.get('examine mi%d rxtot,txtot' % k, ''), 'RXTOT')
        json.dump(cur, open(sf, 'w'))
        for k, peer in mls:
            a, b = old.get('mi%d' % k), cur.get('mi%d' % k)
            if a is None or b is None:
                lines[k] = 'unknown'
            elif b > a:
                lines[k] = 'receiving (%d packets in %.0f s)' % (b - a, cur['t'] - old['t'])
            else:
                lines[k] = 'silent (rx %d)' % b
            ev.append('mi%d to IMP %d: %s' % (k, peer, lines[k]))
        for h in hosts:
            t = ans['examine hi%d ready,rxtot,txtot' % (h.index + 1)]
            r = num(t, 'READY')
            ifs[h.index] = {'host': h.name, 'ready': r, 'rx': num(t, 'RXTOT'), 'tx': num(t, 'TXTOT')}
            ev.append('hi%d %s: host %s' % (h.index + 1, h.name, 'ready' if r else 'not ready'))
        return {'state': 'up', 'net': None, 'lines': lines, 'interfaces': ifs,
                'evidence': ['remote console answers'] + ev}
