"""The Linux cage: this computer as an ARPANET host, with Lars Brinkhoff's
linux-ncp (github.com/larsbrinkhoff/linux-ncp + patches/linux-ncp.patch: the
TENEX fixes, an FTP client, a mail server; wip/linux-ncp README).  The node's
window runs ncpd and ncp-mailsrv (run.sh); `arpa telnet HOST` and `arpa ftp
HOST` run ncp-telnet and ncp-ftp against its socket (nodes/linux/ncp.sock)."""
import os
import re
import subprocess

from arpazoo import CageBase, readtext, fsize


class Cage(CageBase):
    sources = ('linux-ncp',)

    def tree(self):
        return os.path.join(self.net.ext, 'linux-ncp')

    def build(self, verbose=False):
        ok = True
        for d in ('src', 'apps'):
            r = subprocess.run(['make', '-C', d], cwd=self.tree(), capture_output=True, text=True)
            ok = ok and r.returncode == 0
        return ok and self.installed(None)

    def installed(self, node):
        return all(os.access(os.path.join(self.tree(), p), os.X_OK)
                   for p in ('src/ncpd', 'apps/ncp-telnet', 'apps/ncp-ftp', 'apps/ncp-mailsrv'))

    def install(self, node):
        return self.build()

    def env(self, node):
        e = super().env(node)
        e['LINUXNCP'] = self.tree()
        return e

    def command(self, node):
        return 'exec %s' % os.path.join(self.path, 'run.sh')

    def socket(self, node):
        return os.path.join(node.dir, 'ncp.sock')

    def client(self, node, prog, target, opts):
        p = os.path.join(self.tree(), 'apps', prog)
        if prog == 'ncp-telnet':
            return [p] + opts + ['-c', str(target.number)]
        return [p] + opts + [str(target.number)]

    def stop(self, node, con):
        con.send(b'\003', 0)
        if con.wait(r'stopped', 10):
            return True, 'ncpd and mail server stopped'
        return False, 'no "stopped" after control-C'

    def status(self, node, con):
        log = os.path.join(node.dir, 'ncpd.log')
        t = readtext(log, -200000)
        ev, netst = [], None
        m = list(re.finditer(r'NCP: IMP going (up|down)\.', t))
        if m:
            netst = 'on' if m[-1].group(1) == 'up' else 'off'
            ev.append('ncpd.log: "%s"' % m[-1].group(0))
        else:
            netst = 'off'
            ev.append('ncpd.log: no "IMP going up" yet')
        st = 'up' if os.path.exists(self.socket(node)) else 'starting'
        ev.append('socket %s' % ('there' if st == 'up' else 'missing'))
        return {'state': st, 'net': netst, 'evidence': ev}
