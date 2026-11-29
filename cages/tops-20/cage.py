"""The TOPS-20 cage: TOPS-20AN Release 4 on the KL10 (pdp10-kl with the AN20),
installed from DEC's own tape, which the user supplies (settings."tops-20":
tape, mtboot, boot in a local overlay; never in the repository).  The scripts
(files/) are the TOPS-20 bring-up's prototype (findings/28), taking the ports,
the host table and the own address from the environment.  A node's working
directory is run/nodes/ID: files/ is copied there, the RP06 is media/ps.rp06."""
import os
import re
import shutil
import socket
import subprocess
import time

from arpazoo import CageBase, sha, die, keep_table


class Cage(CageBase):
    sources = ('ka10-simh',)
    tables = ('tops20',)
    wru = b'\034'

    def files(self):
        return os.path.join(self.path, 'files')

    def sync(self, node):
        """files/ into the node's directory (media/ stays); the tapes as links."""
        d = node.dir
        os.makedirs(d, exist_ok=True)
        for root, dirs, fs in os.walk(self.files()):
            rel = os.path.relpath(root, self.files())
            os.makedirs(os.path.join(d, rel), exist_ok=True)
            for f in fs:
                shutil.copy2(os.path.join(root, f), os.path.join(d, rel, f))
        t = os.path.join(d, 'tapes')
        os.makedirs(t, exist_ok=True)
        for key, name in (('tape', 'BB-5254D-BM.tap'), ('mtboot', 'mtboot.exb'), ('boot', 'boot.exb')):
            src = self.net.setting('tops-20', key)
            dst = os.path.join(t, name)
            if src and os.path.exists(src):
                if os.path.islink(dst) or os.path.exists(dst):
                    os.unlink(dst)
                os.symlink(src, dst)

    def env(self, node):
        e = super().env(node)
        e.update({'SIM': os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-kl'),
                  'TAPES': os.path.join(node.dir, 'tapes'), 'TTYPORT': node.port('tty'),
                  'ANLINK': e['ARPA_IMPLINK'], 'HSTNAM': e['ARPA_HOSTS_TOPS20'],
                  'HOSTNUM': node.octal})
        return e

    def installed(self, node):
        return os.path.exists(os.path.join(node.dir, 'media', 'installed'))

    def command(self, node):
        self.sync(node)
        return 'exec ./run.sh net'

    def install_command(self, node):
        self.sync(node)
        return 'exec ./run.sh install'

    def install(self, node):
        from arpazoo import start_node, Console, Proc
        for key in ('tape', 'mtboot', 'boot'):
            p = self.net.setting('tops-20', key)
            if not p or not os.path.exists(p):
                print('%s: DEC file "%s" not configured or missing (%s): set settings."tops-20".%s '
                      'in network.local.json (cages/tops-20/README.md)' % (node, key, p, key))
                return False
        m = os.path.join(node.dir, 'media', 'installed')
        if os.path.exists(m):
            os.unlink(m)
        ok, msg = start_node(self.net, node, mode='install')
        print('%s: %s; DEC\'s install takes a few minutes' % (node, msg))
        end = time.time() + 1800
        while Proc(node).alive() and time.time() < end:
            time.sleep(5)
        if Proc(node).alive():
            print('%s: install still running after 30 minutes (arpa console %s)' % (node, node.id))
            return False
        ok = os.path.exists(m)
        if ok:
            open(os.path.join(node.dir, 'installed-hosts'), 'w').write(sha(self.env(node)['HSTNAM']) + '\n')
            keep_table(node, self.env(node)['HSTNAM'])
            self.net.tmux.kill_window(node.id)
        return ok

    def tty(self, node):
        return node.port('tty')

    def status(self, node, con):
        txt = con.text(since=0)
        ev, st, netst = [], 'starting', None
        if re.search(r'SYSTEM IN OPERATION|SYSJOB \S+ STARTED', txt):
            st = 'up'
            ev.append('"SYSJOB STARTED"/"SYSTEM IN OPERATION"')
        if 'Shutdown complete' in txt:
            st = 'halted'
            ev.append('"Shutdown complete"')
        if re.search(r'sim> ?$', con.tail(60).rstrip()):
            ev.append('at sim>')
            if st != 'up':
                st = 'halted'
        m = list(re.finditer(r'\[Network (on|off), IMP (on|off)', txt, re.I))
        if m:
            netst = 'on' if m[-1].group(1).lower() == 'on' and m[-1].group(2).lower() == 'on' else 'off'
            ev.append('console: "%s"' % m[-1].group(0)[1:])
        elif st == 'up':
            netst = 'off'
        try:
            if open(os.path.join(node.dir, 'installed-hosts')).read().strip() != sha(self.env(node)['HSTNAM']):
                ev.append('host table changed since the install: arpa install %s' % node.id)
        except OSError:
            pass
        return {'state': st, 'net': netst, 'evidence': ev}

    def shutdown_via_tty(self, node):
        """files/shutdown.py's way: OPERATOR on a terminal line, ENABLE, ^ECEASE."""
        r = subprocess.run(['python3', os.path.join(node.dir, 'shutdown.py'), str(node.port('tty'))],
                           capture_output=True, text=True, timeout=120)
        return r.stdout.strip() + r.stderr.strip()

    def stop(self, node, con):
        if re.search(r'sim> ?$', con.tail(60).rstrip()):
            con.send('quit\r')
            return True, 'was at sim>'
        m = con.mark()
        if 'Shutdown complete' not in con.text(since=0):
            try:
                said = self.shutdown_via_tty(node)
            except Exception as e:
                said = repr(e)
            if not con.wait(r'Shutdown complete', 120, since=m):
                return False, 'no "Shutdown complete" (shutdown.py: %s)' % said
        con.quiet(2, 10)
        if not con.simh_prompt(self.wru):
            return False, 'shut down, but no sim> prompt'
        con.send('quit\r')
        return True, 'Shutdown complete'

    def images(self, op, d):
        nodes = [n for n in self.net.hosts if n.active and n.get('cage') == self.spec]
        out = []
        for n in nodes:
            f = os.path.join(d, 'tops-20-%s.tar.xz' % n.id)
            if op == 'pack':
                if not self.installed(n):
                    continue
                r = subprocess.run('tar -cSf - media/ps.rp06 media/installed installed-hosts | xz -2 > %s' % f,
                                   shell=True, cwd=n.dir)
                out.append('%s: %s' % (n.id, f if r.returncode == 0 else 'FAILED'))
            elif os.path.exists(f):
                os.makedirs(n.dir, exist_ok=True)
                r = subprocess.run('xz -dc %s | tar -xSf -' % f, shell=True, cwd=n.dir)
                out.append('%s: %s' % (n.id, 'unpacked' if r.returncode == 0 else 'FAILED'))
        return '; '.join(out) or None
