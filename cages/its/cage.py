"""The ITS cage: an ITS system as Oscar Vermeulen's ARPANET reconstruction
(github.com/obsolescence/arpanet, directory mini/) has it, run on the KA10
simulator that arpa builds (ka10-simh: `set cpu its`, the MIT IMP interface
`set imp mit ncp`).

Oscar's project keeps one directory per host, `mini/hostNN` (NN the host
number, decimal): a simh script `mini-run`, `dskdmp.rim` and a subdirectory
with the four RP03 packs (`106/`, `134/` ...).  arpa never writes there:

* `install` copies the pristine packs, dskdmp.rim and mini-run into the
  node's directory (`run/nodes/ID/media/`, copy-on-write where the file
  system can); every start then runs on that copy, so a halt keeps what ITS
  wrote, and a new `arpa install` starts afresh (Oscar's hostNN.sh copy the
  packs at every start).
* `start` turns mini-run into `run/nodes/ID/its.do`: the same devices and
  DSKDMP dialogue, but this network's ports (the IMP link, the TK10 lines on
  the host's tty port), the packs from media/, and no `set throttle`
  (a percentage throttle calibrates itself against an idle DSKDMP and then
  runs ITS at about 0.4 MIPS, so slowly that console input is lost; with
  `set cpu idle` ITS needs a few per cent of a CPU when idle).
* `stop` shuts ITS down the way its operators did: control-Z on the console
  (a DDT), `:LOCK`, `5KILL`, `Y`, an empty message (control-C), `Q`; ITS
  logs out its users, says SHUTDOWN COMPLETE and falls into DDT; then the
  simulator is left with control-\\ and `q`.  Takes a minute or two.

The host's address is assembled into ITS (the symbol IMPUS, which the
DSKDMP dialogue prints: `IMPUS=206` for MIT-AI, 134 = 206 octal).  The
description must give the same address; `arpa status` says when it does
not.  Moving an ITS host to another address needs a rebuilt ITS.

Settings (in an overlay, never in the repository: the packs are Oscar's):

    "settings": {"its": {"mini": "/path/to/arpanet/mini"}}

finds host N in mini/hostNN; or per system, overriding that:

    "settings": {"its": {"mit-ai": {"dir": "/path/to/host134"}}}

The host entry's "system" names the system ("mit-ai"); without it the host
number picks the directory.  The IMP needs `set hiN convert` for an ITS
host (its NCP uses the 96-bit leaders of the later IMP programs; the H316's
host interface converts them to the 32-bit leaders of IMP 3050): imp_options().
"""
import json
import os
import re
import shutil
import subprocess
import time

from arpazoo import CageBase, imp_view


class Cage(CageBase):
    sources = ('ka10-simh',)
    tables = ()          # ITS's host table is on its disks (SYSBIN;), not ours: see doc/for-oscar.md
    wru = b'\034'

    # -- where the system comes from
    def source_dir(self, node):
        s = self.net.setting('its', node.get('system') or node.id)
        if isinstance(s, dict) and s.get('dir'):
            return self._path(s['dir'], s)
        if isinstance(s, str):
            return self._path(s, self.net.settings.get('its', {}))
        mini = self.net.setting('its', 'mini')
        if mini:
            return os.path.join(self._path(mini, self.net.settings.get('its', {})), 'host%02d' % node.number)
        return None

    def _path(self, p, d):
        p = os.path.expanduser(p)
        if not os.path.isabs(p) and d.get('_file'):
            p = os.path.join(os.path.dirname(d['_file']), p)
        return os.path.realpath(p)

    def packs_dir(self, src):
        """The subdirectory of SRC with the packs (106/, 134/ ...), or SRC."""
        cand = [d for d in sorted(os.listdir(src)) if os.path.isfile(os.path.join(src, d, 'rp03.0'))]
        if os.path.isfile(os.path.join(src, 'rp03.0')) and not cand:
            return src
        if len(cand) != 1:
            raise RuntimeError('%s: %s subdirectories with an rp03.0 (want one)' % (src, len(cand) or 'no'))
        return os.path.join(src, cand[0])

    def sim(self):
        return os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ka')

    def media(self, node):
        return os.path.join(node.home, 'media')

    # -- arpa deploy
    def deploy_files(self):
        return [self.sim()]

    def state_files(self, node):
        return [self.media(node)]

    # -- the IMP's side (cages/imp, lib/arpazoo.py imp_config)
    def imp_options(self, node):
        return ['convert']

    # -- install
    def installed(self, node):
        m = self.media(node)
        return os.access(self.sim(), os.X_OK) and all(
            os.path.exists(os.path.join(m, f)) for f in ('rp03.0', 'rp03.1', 'rp03.2', 'rp03.3', 'dskdmp.rim',
                                                       'mini-run', 'installed.json'))

    def install(self, node):
        src = self.source_dir(node)
        if not src or not os.path.isdir(src):
            print('%s: no ITS system to install: tell arpa where Oscar\'s mini/ is, in an overlay:\n'
                  '    "settings": {"its": {"mini": "/path/to/arpanet/mini"}}\n'
                  '(or {"its": {"%s": {"dir": "/path/to/host%02d"}}})%s' % (
                      node, node.get('system') or node.id, node.number,
                      '; %s does not exist' % src if src else ''))
            return False
        try:
            pk = self.packs_dir(src)
        except (OSError, RuntimeError) as e:
            print('%s: %s' % (node, e))
            return False
        run = os.path.join(src, 'mini-run')
        rim = os.path.join(src, 'dskdmp.rim')
        if not os.path.exists(rim):
            rim = os.path.join(pk, 'dskdmp.rim')
        for f in (run, rim):
            if not os.path.exists(f):
                print('%s: %s missing' % (node, f))
                return False
        m = self.media(node)
        tmp = m + '.new'
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        t0 = time.time()
        for f in ('rp03.0', 'rp03.1', 'rp03.2', 'rp03.3'):
            r = subprocess.run(['cp', '--reflink=auto', '--sparse=always', os.path.join(pk, f), os.path.join(tmp, f)])
            if r.returncode:
                print('%s: copying %s failed' % (node, f))
                return False
        shutil.copy(rim, os.path.join(tmp, 'dskdmp.rim'))
        shutil.copy(run, os.path.join(tmp, 'mini-run'))
        info = {'source': src, 'packs': pk, 'time': time.strftime('%Y-%m-%d %H:%M:%S')}
        json.dump(info, open(os.path.join(tmp, 'installed.json'), 'w'), indent=1)
        shutil.rmtree(m, ignore_errors=True)
        os.rename(tmp, m)
        print('%s: packs from %s copied to %s (%.0f s)' % (node, pk, m, time.time() - t0))
        return True

    # -- the do-file, from Oscar's mini-run
    def do_file(self, node):
        e = self.env(node)
        m = self.media(node)
        src = open(os.path.join(m, 'mini-run'), encoding='latin-1').read().splitlines()
        out = ['; %s: generated by arpa (cages/its) from %s/mini-run, do not edit' % (
            node.name, json.load(open(os.path.join(m, 'installed.json'))).get('source', '?'))]
        for l in src:
            s = l.strip()
            low = s.lower()
            w = low.split()
            if not w or s.startswith('#') or s.startswith(';'):
                out.append(l)
                continue
            if w[0] == 'expect':
                # only the DSKDMP dialogue (it loads ITS, prints IMPUS and
                # starts it); the shutdown is done by stop()
                out.append(l if 'DSKDMP' in s else '; (arpa) ' + l)
                continue
            if w[0] == 'cd':
                out.append('; (arpa) ' + l)
                continue
            if w[0] == 'set' and len(w) > 1 and w[1] == 'throttle':
                out.append('; (arpa) %s -- no percentage throttle: it calibrates on an idle DSKDMP '
                           'and makes ITS lose console input; set cpu idle keeps it light' % l)
                continue
            if w[0] in ('at', 'attach'):
                dev = w[2] if len(w) > 2 and w[1].startswith('-') else w[1]
                rest = s.split()
                if dev == 'imp':
                    out.append('at -u imp %s' % e['ARPA_IMPLINK'])
                    continue
                if dev in ('tk', 'dpk', 'mty'):
                    if dev == 'tk' and 'line=' not in low:
                        # (mini-run has speed=300: authentic, and too slow to
                        # work on; settings.its.tty_speed)
                        out.append('at -u tk %d speed=%s' % (e['ARPA_TTYPORT'],
                                                             self.net.setting('its', 'tty_speed') or '9600'))
                    else:
                        out.append('; (arpa) %s -- only the TK10 lines, on the host\'s tty port' % l)
                    continue
                if dev == 'ptr' or dev.startswith('dpa'):
                    f = os.path.basename(rest[-1])
                    out.append('%s %s %s' % (rest[0], dev.upper(), os.path.join(m, f)))
                    continue
                if dev in ('ten11', 'auxcpu', 'ch'):
                    out.append('; (arpa) ' + l)
                    continue
            out.append(l)
        return '\n'.join(out) + '\n'

    def command(self, node):
        p = os.path.join(node.dir, 'its.do')
        open(p, 'w').write(self.do_file(node))
        return 'exec %s %s' % (self.sim(), p)

    def tty(self, node):
        return node.port('tty')

    # -- state
    def status(self, node, con):
        txt = con.text(since=0).replace('\007', '')      # ITS rings the bell in its herald
        ev, st = [], 'starting'
        m = re.search(r'IMPUS=(\d+)', txt)
        if m:
            if m.group(1) == node.octal:
                ev.append('IMPUS=%s: ITS is host %s octal, as described' % (m.group(1), node.octal))
            else:
                ev.append('ADDRESS MISMATCH: ITS says IMPUS=%s (host %d), the description says %s (%d); '
                          'the address is assembled into ITS' % (m.group(1), int(m.group(1), 8), node.octal,
                                                                 node.number))
        ops = list(re.finditer(r'(\w+ ITS \d+) (NOT IN OPERATION|IN OPERATION)', txt))
        if ops:
            st = 'up' if ops[-1].group(2) == 'IN OPERATION' else 'stopping'
            ev.append('"%s %s"' % (ops[-1].group(1), ops[-1].group(2)))
        after = txt[ops[-1].end():] if ops else txt
        if 'SHUTDOWN COMPLETE' in after:
            st = 'halted'
            ev.append('"SHUTDOWN COMPLETE"')
        elif ops and re.search(r'BUGDDT|YOU ARE NOW IN DDT', after):
            st = 'halted'
            ev.append('ITS fell into DDT (BUGDDT): crashed or halted')
        if re.search(r'sim> ?$', con.tail(80).rstrip()):
            st = 'halted'
            ev.append('at sim>')
        netst = None
        if st == 'up':
            v = imp_view(self.net, node)
            if v is not None:
                netst = 'on' if v else 'off'
        return {'state': st, 'net': netst, 'evidence': ev}

    # -- stopping ITS
    def stop(self, node, con):
        def at(rx, n=200):
            return re.search(rx, con.tail(n).rstrip(' \r\n'))
        def quit_simh(why):
            if not con.simh_prompt(self.wru):
                return False, why + '; no sim> prompt'
            con.send('q\r')
            return True, why
        if at(r'sim> ?$'):
            con.send('q\r')
            return True, 'was at sim>; simulator left'
        txt = con.text(since=0).replace('\007', '')
        last = txt.rfind('IN OPERATION')
        if 'SHUTDOWN COMPLETE' in txt[last:] or 'IN OPERATION' not in txt:
            # down already (or never up: DSKDMP or DDT)
            return quit_simh('ITS was not running')
        steps = [(b'\032', r'\*|Please Log In|DDT|Fair share', 20),       # control-Z: a DDT on the console
                 (':LOCK\r', r'LOCK\.\d+\s*\r?\n?_', 30),
                 ('5KILL', r'GO DOWN\?', 20),
                 ('Y', r'BRIEF MESSAGE|\^C', 20),
                 (b'\003', r'_\s*$|CULPRIT|going down', 20),
                 ('Q', None, 0)]
        m0 = con.mark()
        for keys, rx, secs in steps:
            m = con.mark()
            con.send(keys, 0.15)
            if rx and not con.wait(rx, secs, since=m):
                return False, 'no %r after %r (arpa console %s)' % (rx, keys, node.id)
            con.quiet(1, 5)
        if not con.wait(r'SHUTDOWN COMPLETE', 400, since=m0):
            return False, 'no SHUTDOWN COMPLETE within 400 s after LOCK 5KILL'
        con.wait(r'BUGPC/', 20)
        con.quiet(2, 10)
        return quit_simh('SHUTDOWN COMPLETE')
