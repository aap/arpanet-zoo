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

    def deploy_files(self):
        return [self.h316(), self.code_dir()]

    def installed(self, node):
        return os.access(self.h316(), os.X_OK) and os.path.exists(os.path.join(self.code_dir(), 'impcode.simh'))

    def command(self, node):
        return 'exec %s %s' % (self.h316(), os.path.join(self.net.gen, 'imp%d.simh' % node.number))

    def stop(self, node, con):
        if not con.simh_prompt(self.wru, tries=2):
            return False, 'no sim> prompt after control-E'
        con.send('q\r')
        return True, 'simulator left'

    def env(self, node):
        e = super().env(node)
        # patches/h316-status.patch: the interfaces' state, once a second
        e['H316_STATUS'] = os.path.join(node.dir, 'status')
        return e

    def read_status(self, node):
        """(age in seconds, {interface: {field: n}}, the file's time) or Nones."""
        try:
            st = os.stat(os.path.join(node.dir, 'status'))
            txt = open(os.path.join(node.dir, 'status')).read()
        except OSError:
            return None, None, None
        d, t = {}, None
        for l in txt.splitlines():
            w = l.split()
            if w and w[0] == 'time':
                t = int(w[1])
            elif w:
                d[w[0]] = {w[i]: int(w[i + 1]) for i in range(1, len(w) - 1, 2)}
        return time.time() - st.st_mtime, d, (st.st_mtime_ns, t)

    def status(self, node, con):
        ev, lines, ifs = [], {}, {}
        age, d, ver = self.read_status(node)
        if d is None:
            return {'state': 'starting', 'net': None, 'evidence': ['no status file yet']}
        if age > 60:
            return {'state': 'halted', 'net': None,
                    'evidence': ['status file %d s old: the simulation is not running' % age]}
        # modem lines: "receiving" if the word count grew between two versions
        # of the status file (the last one seen is kept in sample.json; a
        # first look waits for the next version)
        mls = [(k, peer) for k, peer, pk, ln in self.net.lines_of(node) if self.net.line_active(ln)]
        sf = os.path.join(node.dir, 'sample.json')
        try:
            old = json.load(open(sf))
        except (OSError, ValueError):
            old = {}
        pid = open(os.path.join(node.dir, 'pid')).read().split()[0]
        if old.get('pid') != pid:
            old = {}             # from an earlier run of the simulator
        def sample(d, ver):
            x = {'t': time.time(), 'ver': list(ver), 'pid': pid}
            for k, _ in mls:
                x['mi%d' % k] = d.get('mi%d' % k, {}).get('rx')
            return x
        cur = sample(d, ver)
        if not old or old.get('ver') == cur['ver'] or cur['t'] - old.get('t', 0) > 300:
            old = cur
            end = time.time() + 12
            while time.time() < end:
                time.sleep(0.5)
                a2, d2, v2 = self.read_status(node)
                if d2 is not None and list(v2) != cur['ver']:
                    cur = sample(d2, v2)
                    break
        if cur['ver'] != old.get('ver'):
            json.dump(cur, open(sf, 'w'))
        for k, peer in mls:
            a, b = old.get('mi%d' % k), cur.get('mi%d' % k)
            if a is None or b is None or cur['ver'] == old.get('ver'):
                lines[k] = 'unknown'
            elif b > a:
                lines[k] = 'receiving (%d words in %.0f s)' % (b - a, cur['t'] - old['t'])
            else:
                lines[k] = 'silent (rx %d)' % b
            ev.append('mi%d to IMP %d: %s' % (k, peer, lines[k]))
        for h in self.net.hosts_on(node):
            if not h.active:
                continue
            i = d.get('hi%d' % (h.index + 1), {})
            ifs[h.index] = {'host': h.name, 'ready': i.get('ready'), 'rx': i.get('rx'), 'tx': i.get('tx')}
            ev.append('hi%d %s: host %s' % (h.index + 1, h.name, 'ready' if i.get('ready') else 'not ready'))
        return {'state': 'up', 'net': None, 'lines': lines, 'interfaces': ifs,
                'evidence': ['status file %.0f s old' % age] + ev}
