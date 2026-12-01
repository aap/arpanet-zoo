"""The Multics cage: DPS8M running the public MR12.8 QuickStart, behind a
Linux NCP front end.

The guest does not speak NCP.  The host on the IMP is linux-ncp's ncpd; the
visitor's NCP TELNET connection ends there, and fep-line.py carries the byte
stream to DPS8M's HSLA terminal port.  This is the same last-hop pattern as
Kurt Hamm's FEP layer, with Angelo's ncpd and ncp-telnet.

Settings (network.local.json, never in the repository):

    "settings": {
      "multics": {
        "system_name": "MIT Project MAC Multics",
        "account": "Iccc",
        "password": "…",
        "opc_password": "…",
        "max_simh_line": 7
      }
    }

The QuickStart zip is fetched at install, checked against its SHA-256, and
kept out of the repository.  root.dsk is a runtime file under the node's
media/ directory.
"""
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import time

from arpazoo import CageBase, Proc


class Cage(CageBase):
    sources = ('dps8m', 'linux-ncp')
    tables = ()
    wru = b'\034'
    simulator = True

    QUICKSTART_URL = 'https://s3.amazonaws.com/eswenson-multics/public/releases/MR12.8/QuickStart_MR12.8.zip'
    QUICKSTART_SHA256 = '0c67af417950ca529249ce16568e8cc97cd8b4d7fde34081bd25af03cf64fac2'

    # -- paths
    def dps8(self):
        return os.path.join(self.net.ext, 'dps8m', 'src', 'dps8', 'dps8')

    def linuxncp(self):
        return os.path.join(self.net.ext, 'linux-ncp')

    def media(self, node):
        return os.path.join(node.dir, 'media')

    def zip_path(self, node):
        return os.path.join(node.dir, 'QuickStart_MR12.8.zip')

    def env(self, node):
        e = super().env(node)
        e.update({'DPS8': self.dps8(),
                  'LINUXNCP': self.linuxncp(),
                  'MULTICS_MEDIA': self.media(node),
                  'MULTICS_OPC_PASSWORD': str(self.net.setting('multics', 'opc_password', 'MulticsRulez')),
                  'MULTICS_MAX_LINE': str(self.net.setting('multics', 'max_simh_line', 7))})
        return e

    # -- build
    def build(self, verbose=False):
        ncp = self.linuxncp()
        ok = True
        for d in ('src', 'apps'):
            r = subprocess.run(['make', '-C', d], cwd=ncp, capture_output=True, text=True)
            if r.returncode:
                print('multics: linux-ncp %s: %s' % (d, (r.stderr or r.stdout).strip()[-400:]))
                ok = False
        if not os.access(self.dps8(), os.X_OK):
            r = subprocess.run(['make', 'all'], cwd=os.path.join(self.net.ext, 'dps8m'),
                               capture_output=True, text=True)
            if r.returncode:
                print('multics: dps8m build failed: %s' % (r.stderr or r.stdout).strip()[-800:])
                ok = False
        return ok and os.access(self.dps8(), os.X_OK)

    # -- install
    def installed(self, node):
        m = self.media(node)
        return (os.access(self.dps8(), os.X_OK) and
                os.access(os.path.join(self.linuxncp(), 'src', 'ncpd'), os.X_OK) and
                os.access(os.path.join(self.linuxncp(), 'apps', 'ncp-telnet'), os.X_OK) and
                all(os.path.exists(os.path.join(m, f)) for f in
                    ('root.dsk', '12.8MULTICS.tap', 'MR12.8_boot.ini', 'installed.json')))

    def _sha256(self, path):
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for b in iter(lambda: f.read(1024 * 1024), b''):
                h.update(b)
        return h.hexdigest()

    def _fetch_zip(self, node):
        z = self.zip_path(node)
        os.makedirs(node.dir, exist_ok=True)
        if not os.path.exists(z) or self._sha256(z) != self.QUICKSTART_SHA256:
            if os.path.exists(z):
                os.unlink(z)
            print('%s: fetching %s' % (node, self.QUICKSTART_URL))
            r = subprocess.run(['curl', '-L', '--fail', '-o', z, self.QUICKSTART_URL],
                               capture_output=True, text=True)
            if r.returncode:
                print('%s: download failed: %s' % (node, (r.stderr or r.stdout).strip()[-400:]))
                return None
        got = self._sha256(z)
        if got != self.QUICKSTART_SHA256:
            print('%s: QuickStart SHA-256 mismatch: %s' % (node, got))
            return None
        return z

    def _set_shell_var(self, text, var, value):
        value = str(value).replace('\\', '\\\\').replace('"', '\\"').replace('$', '\\$').replace('`', '\\`')
        return re.sub(r'(?m)^%s=.*$' % re.escape(var), '%s="%s"' % (var, value), text)

    def _customize_site(self, node, path):
        text = open(path, encoding='latin-1').read()
        settings = [
            ('SYSTEM_NAME', self.net.setting('multics', 'system_name', 'MIT Project MAC Multics')),
            ('PROJECT_ADMINISTRATOR', self.net.setting('multics', 'project_admin', 'Administrator, System')),
            ('ORGANIZATION_ADMINISTRATOR', self.net.setting('multics', 'org_admin', 'MIT Project MAC')),
            ('ACCOUNT_NAME', self.net.setting('multics', 'account', 'Iccc')),
            ('ACCOUNT_PASSWORD', self.net.setting('multics', 'password', 'iccc2026')),
            ('NAME', self.net.setting('multics', 'name', 'Visitor, ICCC')),
            ('ORGANIZATION', self.net.setting('multics', 'org', 'ARPANET ICCC')),
        ]
        for var, value in settings:
            text = self._set_shell_var(text, var, value)
        # SysEng.pdt gets the multip attribute, but the SAT must agree or
        # the second concurrent login is still refused.  Add it at install
        # time so a fresh disk is multi-visitor from the start.
        lines = text.splitlines(True)
        out = []
        for line in lines:
            out.append(line)
            if line.startswith('autoinput install SysEng.pdt'):
                out.append('autoinput edit_proj SysEng attributes multip\\n' + '\n')
                out.append('autoinput install smf.cur.sat -a\\n' + '\n')
        text = ''.join(out)
        open(path, 'w', encoding='latin-1').write(text)

    def _boot_ini(self, node, path):
        text = open(path, encoding='latin-1').read()
        tty = node.port('tty')
        console = node.port('console')
        pw = str(self.net.setting('multics', 'opc_password', 'MulticsRulez'))
        insert = ('fnpserveraddress 127.0.0.1\n'
                  'fnpserverport %d\n'
                  'set opc0 port=%d\n'
                  'set opc0 address=127.0.0.1\n'
                  'set opc0 pw=%s\n' % (tty, console, pw))
        if 'fnpserveraddress' not in text:
            text = text.replace('clrautoinput\n', 'clrautoinput\n' + insert, 1)
        open(path, 'w', encoding='latin-1').write(text)

    def install(self, node):
        z = self._fetch_zip(node)
        if not z:
            return False
        m = self.media(node)
        tmp = m + '.new'
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        log = os.path.join(node.dir, 'install.log')
        try:
            with open(log, 'w') as lf:
                lf.write('QuickStart %s\n' % z)
                r = subprocess.run(['unzip', '-q', '-o', z, '-d', tmp],
                                   stdout=lf, stderr=subprocess.STDOUT)
                if r.returncode:
                    print('%s: unzip failed (see %s)' % (node, log))
                    return False
            qs = os.path.join(tmp, 'QuickStart_MR12.8')
            for f in ('root.dsk', '12.8MULTICS.tap', 'MR12.8_boot.ini', 'site_setup.sh'):
                shutil.move(os.path.join(qs, f), os.path.join(tmp, f))
            shutil.rmtree(qs, ignore_errors=True)
            setup = os.path.join(tmp, 'site_setup.sh')
            self._customize_site(node, setup)
            os.chmod(setup, 0o755)
            configure = os.path.join(tmp, 'configure.ini')
            with open(configure, 'w') as out, open(log, 'a') as err:
                r = subprocess.run(['./site_setup.sh'], cwd=tmp, stdout=out, stderr=err, timeout=120)
            if r.returncode:
                print('%s: site_setup.sh failed (see %s)' % (node, log))
                return False
            with open(log, 'a') as lf:
                lf.write('\n--- dps8 configure.ini ---\n')
                r = subprocess.run([self.dps8(), '-t', 'configure.ini'], cwd=tmp,
                                   stdin=subprocess.DEVNULL, stdout=lf,
                                   stderr=subprocess.STDOUT, timeout=1800)
            if r.returncode:
                print('%s: Multics site configuration failed (see %s)' % (node, log))
                return False
            self._boot_ini(node, os.path.join(tmp, 'MR12.8_boot.ini'))
            info = {'source': self.QUICKSTART_URL, 'sha256': self.QUICKSTART_SHA256,
                    'system_name': self.net.setting('multics', 'system_name', 'MIT Project MAC Multics'),
                    'account': self.net.setting('multics', 'account', 'Iccc'),
                    'installed_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'dps8': 'R3.1.0'}
            json.dump(info, open(os.path.join(tmp, 'installed.json'), 'w'), indent=1)
        except Exception as e:
            print('%s: install failed: %r (see %s)' % (node, e, log))
            return False
        old = m + '.old'
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(m):
            os.rename(m, old)
        os.rename(tmp, m)
        shutil.rmtree(old, ignore_errors=True)
        print('%s: installed (Multics MR12.8, site "%s"; log %s)' % (
            node, self.net.setting('multics', 'system_name', 'MIT Project MAC Multics'), log))
        return True

    # -- run
    def command(self, node):
        return 'exec %s' % shlex.quote(os.path.join(self.path, 'run.sh'))

    def tty(self, node):
        # The HSLA port is an internal last hop.  Visitors enter through NCP.
        return None

    def state_files(self, node):
        return [self.media(node)]

    def deploy_files(self):
        return [self.dps8(),
                os.path.join(self.linuxncp(), 'src', 'ncpd'),
                os.path.join(self.linuxncp(), 'apps', 'ncp-telnet')]

    # -- status and stop
    def status(self, node, con):
        txt = con.text(since=0)
        ev, st, netst = [], 'starting', None
        if re.search(r'Multics MR12\.8', txt) and re.search(r'Answering Service', txt):
            st = 'up'
            ev.append('console: "Multics MR12.8"; Answering Service')
        if re.search(r'shutdown complete|sim> ?$', txt, re.I | re.M):
            st = 'halted'
            ev.append('console: shutdown/sim>')
        try:
            log = open(os.path.join(node.dir, 'ncpd.log'), 'r', errors='replace').read()
            m = list(re.finditer(r'NCP: IMP going (up|down)\.', log))
            if m:
                netst = 'on' if m[-1].group(1) == 'up' else 'off'
                ev.append('ncpd.log: "%s"' % m[-1].group(0))
            else:
                netst = 'off'
                ev.append('ncpd.log: no IMP up/down yet')
        except OSError:
            netst = 'off'
            ev.append('ncpd.log: missing')
        sock = os.path.join(node.dir, 'ncp.sock')
        if os.path.exists(sock):
            ev.append('ncp.sock: there')
        else:
            ev.append('ncp.sock: missing')
        if os.path.exists(os.path.join(node.dir, 'fep.log')):
            ev.append('fep.log: there')
        if st == 'up' and not os.path.exists(sock):
            st = 'starting'
        return {'state': st, 'net': netst, 'evidence': ev}

    # -- OPC console
    def _read_until(self, sock, pattern, timeout=5):
        data = b''
        end = time.time() + timeout
        while time.time() < end:
            sock.settimeout(max(0.1, end - time.time()))
            try:
                b = sock.recv(4096)
            except socket.timeout:
                break
            if not b:
                break
            data += b
            if re.search(pattern, data.decode('latin-1', 'replace'), re.S):
                break
        return data.decode('latin-1', 'replace')

    def _opc(self, port, password):
        s = socket.create_connection(('127.0.0.1', port), 5)
        s.settimeout(2)
        self._read_until(s, r'password:', 5)
        s.sendall(str(password).encode() + b'\r')
        self._read_until(s, r'\bok\b', 5)
        return s

    def _drain(self, sock):
        sock.setblocking(False)
        try:
            while sock.recv(4096):
                pass
        except BlockingIOError:
            pass
        except OSError:
            pass
        sock.setblocking(True)
        sock.settimeout(2)

    def _read_for(self, sock, seconds):
        data = b''
        end = time.time() + seconds
        while time.time() < end:
            sock.settimeout(max(0.1, end - time.time()))
            try:
                b = sock.recv(4096)
            except socket.timeout:
                break
            if not b:
                break
            data += b
        return data.decode('latin-1', 'replace')

    def _get_m(self, s):
        for _ in range(5):
            self._drain(s)
            s.sendall(b'\x1b')
            out = self._read_for(s, 1.0)
            if 'M->' in out and 'CONSOLE: RELEASED' not in out:
                return True
        return False

    def _acquire(self, s):
        return self._get_m(s)

    def stop(self, node, con):
        if 'sim>' in con.tail(10):
            con.send('quit\r')
            return True, 'was at sim>'
        port = node.port('console')
        password = self.net.setting('multics', 'opc_password', 'MulticsRulez')
        mark = con.mark()
        txt = con.text(since=0)
        last_ready = max(txt.rfind('Answering Service'), txt.rfind('Multics MR12.8'))
        at_bce = txt.rfind('bce (boot)') > last_ready
        recent = con.tail(30).lower()
        shut_ok = at_bce and 'shutdown complete' in txt.lower()
        try:
            # If Multics is still running, log out its daemons and shut it down.
            if not at_bce and 'shutdown complete' not in recent:
                s = self._opc(port, password)
                if not self._get_m(s):
                    s.close()
                    return False, 'no M-> on the OPC console'
                s.sendall(b'logout * * *\r')
                time.sleep(4)
                if not self._get_m(s):
                    s.close()
                    return False, 'no M-> before shut'
                s.sendall(b'shut\r')
                # With interactive users still logged in, Multics asks
                # "shutdown: N users still on. Do you want to shut down?"
                # and waits at M->.  The OPC console is still connected here,
                # so answer yes; otherwise the shutdown times out.
                if con.wait(r'Do you want to shut down\?', 15, since=mark):
                    s.sendall(b'yes\r')
                    time.sleep(1)
                s.close()
                if not con.wait(r'shutdown complete', 90, since=mark):
                    return False, 'no "shutdown complete"'
                shut_ok = True
            # BCE is up: die, confirm, then quit the simulator.
            s = self._opc(port, password)
            if not self._get_m(s):
                s.close()
                return False, 'no M-> at BCE'
            s.sendall(b'die\r')
            time.sleep(1.0)
            s.sendall(b'yes\r')
            time.sleep(0.5)
            s.close()
            end = time.time() + 30
            while time.time() < end:
                if 'sim>' in con.tail(20):
                    con.send('quit\r')
                    return True, 'Multics shut down, simulator left'
                if not Proc(node).alive():
                    return True, ('Multics shut down; simulator left' if shut_ok
                                  else 'simulator exited')
                time.sleep(0.5)
            return False, 'no sim> after die'
        except Exception as e:
            return False, 'OPC stop failed: %r' % (e,)
