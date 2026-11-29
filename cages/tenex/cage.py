"""The TENEX cage: the systems of tenex-zoo (github.com/aap/tenex-zoo), driven
from outside through the environment its run.sh takes (patches/tenex-zoo.diff:
DCPORT, IMPLINK, HOSTS, PDP10KA).  A host entry names the system by its
directory there: "system": "system-c" | "sri-ai" | "sumex".

The packs live in the tenex-zoo checkout (run/ext/tenex-zoo/SYSTEM/media); the
host table is on the packs (installed from the userland tape), so a changed
table needs `arpa install NODE`."""
import os
import re
import subprocess
import time

from arpazoo import CageBase, sha


class Cage(CageBase):
    sources = ('ka10-simh', 'tenex-zoo')
    tables = ('tenex',)
    wru = b'\034'

    def zoo(self):
        return os.path.join(self.net.ext, 'tenex-zoo')

    def sim(self, node):
        return os.path.join(self.net.ext, 'ka10-simh', 'BIN',
                            'pdp10-ki' if node.get('system') == 'sumex' else 'pdp10-ka')

    def workdir(self, node):
        return os.path.join(self.zoo(), node.get('system'))

    def env(self, node):
        e = super().env(node)
        e.update({'PDP10KA': self.sim(node), 'PDP10KI': self.sim(node),
                  'DCPORT': node.port('tty'), 'IMPLINK': e['ARPA_IMPLINK'],
                  'HOSTS': e['ARPA_HOSTS_TENEX']})
        return e

    def build(self, verbose=False):
        z = self.zoo()
        e = dict(os.environ, PDP10KA=os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ka'),
                 PDP10KI=os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ki'),
                 H316=os.path.join(self.net.ext, 'open-simh', 'BIN', 'h316'),
                 GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='protocol.file.allow', GIT_CONFIG_VALUE_0='always')
        # local mirrors of tenex-zoo's submodules (settings.tenex.submodule-mirrors)
        mirrors = self.net.setting('tenex', 'submodule-mirrors') or {}
        for sub, url in mirrors.items():
            subprocess.run(['git', 'submodule', 'init', 'ext/' + sub], cwd=z, capture_output=True)
            subprocess.run(['git', 'config', 'submodule.ext/%s.url' % sub, url], cwd=z)
        r = subprocess.run(['./setup.sh'], cwd=z, env=e, capture_output=not verbose, text=True)
        if r.returncode:
            print((r.stdout or '') + (r.stderr or ''))
        # images.sh (pack/unpack of installed packs) is not in tenex-zoo yet
        src = os.path.join(self.path, 'images.sh')
        if not os.path.exists(os.path.join(z, 'images.sh')) and os.path.exists(src):
            subprocess.run(['cp', src, os.path.join(z, 'images.sh')])
        return r.returncode == 0

    def media(self, node):
        return os.path.join(self.workdir(node), 'media')

    def installed(self, node):
        last = {'system-c': 'pack4.3330', 'sri-ai': 'pack7.rp02', 'sumex': 'pack6.rp03'}[node.get('system')]
        p = os.path.join(self.media(node), last)
        return os.path.exists(p) and os.path.getsize(p) > 0 and \
            os.path.exists(os.path.join(self.media(node), 'installed-mon'))

    def command(self, node):
        return 'exec ./run.sh net'

    def install_command(self, node):
        return 'exec ./run.sh install'

    def install(self, node):
        from arpazoo import start_node, Console, stop_node, Proc
        if node.get('system') == 'sumex':
            print('%s: sumex is not networked here; install it in tenex-zoo (sumex/run.sh install)' % node)
            return False
        ok, msg = start_node(self.net, node, mode='install')
        print('%s: %s' % (node, msg))
        if not ok:
            return False
        con = Console(self.net, node)
        # run.sh install ends at ! as OPERATOR, after DAYTIME
        m = con.wait(r'!DAYTIME\r?\n[^\n]*\d\d:\d\d:\d\d[^\n]*\n!', 600, since=0)
        if not m:
            print('%s: install did not reach its end (console: arpa console %s)' % (node, node.id))
            return False
        ok, msg = stop_node(self.net, node)
        print('%s: %s' % (node, msg))
        if ok:
            open(os.path.join(node.dir, 'installed-hosts'), 'w').write(
                (sha(self.env(node)['HOSTS']) or '') + '\n')
        return bool(ok)

    def oplogs(self, node):
        return [('oplog', os.path.join(self.workdir(node), 'line0.log'))]

    def tty(self, node):
        return node.port('tty')

    # -- judging the state from the console and the operator's log
    def status(self, node, con):
        txt = con.text(since=0)
        op = ''
        try:
            op = open(os.path.join(self.workdir(node), 'line0.log'), 'rb').read().decode('latin-1')
        except OSError:
            pass
        ev, st, netst = [], 'starting', None
        if 'TENEX IN OPERATION' in txt or 'SYSJOB STARTED' in op or 'TENEX IN OPERATION' in op:
            st = 'up'
            ev.append('"TENEX IN OPERATION"')
        if 'HALT TENEX' in txt:
            st = 'halted'
            ev.append('"HALT TENEX" on the console')
        tail = con.tail(80).rstrip()
        if re.search(r'sim> ?$', tail):
            st = 'halted' if st == 'halted' else 'stopped'
            ev.append('at sim>')
        m = list(re.finditer(r'NETWORK (ON|OFF), IMP (ON|OFF)', op))
        if m:
            last = m[-1]
            netst = 'on' if last.group(1) == 'ON' and last.group(2) == 'ON' else 'off'
            ev.append('oplog: "%s"' % last.group(0))
        elif st == 'up':
            netst = 'off'
            ev.append('no NETWORK ON yet')
        if st == 'stopped':
            st = 'halted'
        h = sha(self.env(node)['HOSTS'])
        try:
            if open(os.path.join(node.dir, 'installed-hosts')).read().strip() != h:
                ev.append('host table changed since the install: arpa install %s' % node.id)
        except OSError:
            pass
        return {'state': st, 'net': netst, 'evidence': ev}

    # -- halting TENEX properly from whatever the console is doing
    def stop(self, node, con):
        def at(rx, n=120):
            return re.search(rx, con.tail(n).rstrip(' \n'))
        def quit_simh(why):
            if not con.simh_prompt(self.wru):
                return False, why + '; no sim> prompt'
            con.send('q\r')
            return True, why
        if at(r'sim> ?$'):
            con.send('q\r')
            return True, 'was at sim>; simulator left'
        if 'HALT TENEX' in con.text(since=0) and at(r'\n\.$'):
            return quit_simh('TENEX was halted')
        if not at(r'\n!$'):
            got = False
            for i in range(4):
                m = con.mark()
                con.send(b'\003', 0)
                if con.wait(r'@$', 6, since=m) or at(r'@$'):
                    got = True
                    break
                con.quiet(2, 8)
                if at(r'@$'):
                    got = True
                    break
            if not got:
                return False, 'no EXEC prompt after control-C (the console: arpa console %s)' % node.id
            con.quiet(1.5, 6)
            m = con.mark()
            con.send('LOGIN OPERATOR OPERATOR 1\r')
            r = con.wait(r'JOB \d+ ON TTY|\?|ALREADY|NOT|INCORRECT', 20, since=m)
            if not r or 'JOB' not in r.group(0):
                # logged in already (as somebody): log out, then in again
                con.quiet(1.5, 6)
                m = con.mark()
                con.send('LOGOUT\r')
                con.wait(r'KILLED JOB|USED', 20, since=m)
                con.quiet(2, 10)
                m = con.mark()
                con.send(b'\003', 0)
                if not con.wait(r'@$', 10, since=m):
                    con.quiet(2, 6)
                m = con.mark()
                con.send('LOGIN OPERATOR OPERATOR 1\r')
                if not con.wait(r'JOB \d+ ON TTY', 20, since=m):
                    return False, 'could not log in as OPERATOR'
            con.quiet(1.5, 8)
            m = con.mark()
            con.send('ENABLE OPERATOR\r')
            if not con.wait(r'\n!$', 10, since=m) and not at(r'!$'):
                return False, 'ENABLE OPERATOR gave no !'
        con.quiet(1, 5)
        m = con.mark()
        con.send('QUIT\r')
        if not con.wait(r'QUIT\r?\n[\r\177]*\.', 15, since=m):
            return False, 'QUIT gave no mini-exec prompt'
        time.sleep(1)
        m = con.mark()
        con.send('H.', 0.3)
        if not con.wait(r'HALT TENEX\.', 20, since=m):
            return False, 'no HALT TENEX'
        con.wait(r'\n\.\s*$', 40, since=m)
        con.quiet(2, 20)
        return quit_simh('HALT TENEX')

    def images(self, op, d):
        f = os.path.join(d, 'tenex-images.tar.xz')
        if op == 'unpack' and not os.path.exists(f):
            return None
        e = dict(os.environ, PDP10KA=os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ka'))
        r = subprocess.run(['./images.sh', op, f], cwd=self.zoo(), capture_output=True, text=True, env=e)
        return (r.stdout + r.stderr).strip().replace('\n', '; ')
