"""The Multics cage: MIT-MULTICS, Multics MR12.8 (the public QuickStart) on
DPS8M, behind a Linux NCP front end.

Multics does not speak NCP here.  The ARPANET host is linux-ncp's ncpd;
fep.py takes each visitor's TELNET connection to a terminal line of DPS8M's
FNP (an HSLA line, a TCP port on 127.0.0.1).  Built after Oscar Vermeulen's
PR #1 (the cage, the front end idea, the shutdown and the pid handling of
its review): README.md says what was taken and what is new.

Settings (network.local.json, "settings": {"multics": {...}}), all optional:

    quickstart       an already downloaded QuickStart_MR12.8.zip (else install fetches it)
    system_name      the installation's name in Multics's greeting
    admin_user       the owner's own account (projects SysEng and SysAdmin): "Admin"
    admin_password   its password; also Repair's (and HFED's anonymous one)
                     unless repair_password is given.  Without them install
                     makes random ones and writes them to nodes/ID/passwords
                     (mode 600).  1-8 letters and digits.
    repair_password  Repair's (the QuickStart's administrator, public password "repair")
    guest_password   the visitors' password: with one, visitors type "enterp Guest";
                     without (the default, a public guest) "enter Guest"
    lines            visitors at a time (default 6; DPS8M has 32 lines)
    idle_minutes     a visitor's line is hung up after this long without input (30; 0: never)
    time_zone        Multics's time zone (default "est": MIT)
"""
import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import string
import subprocess
import time

from arpazoo import CageBase, PtyConsole, Proc, fetch_source, fsize, readtext, mark_image

QUICKSTART_URL = 'https://s3.amazonaws.com/eswenson-multics/public/releases/MR12.8/QuickStart_MR12.8.zip'
QUICKSTART_SHA256 = '0c67af417950ca529249ce16568e8cc97cd8b4d7fde34081bd25af03cf64fac2'
QUICKSTART_SIZE = 143942587
ZIPNAME = 'QuickStart_MR12.8.zip'
PASSWORD = re.compile(r'[A-Za-z0-9]{1,8}')
READY = r'\nr \d\d:\d\d [\d.]+ \d+'
# the throw-away passwords of a published image (arpa images pack): fetch
# changes them before the node counts as installed (image_install)
PACKED = {'admin': 'ZooImgA1', 'repair': 'ZooImgR1'}

# What a visitor sees after "help visitor" (>doc>info>visitor.info), and in
# the README: ten commands for a first session.
VISITOR_INFO = """\
2026-12-02  visitor   (MIT-MULTICS of arpanet-zoo)

Welcome, ARPANET visitor.  This is Multics MR12.8 (the restored
release of 2023, descended from Bull's last of 1992) standing in for
MIT's GE 645 Multics of 1972-73, reached through a front end that
speaks NCP for it.  You are an anonymous user of project Guest; your
home is >udd>Guest>anonymous, shared by all visitors (be nice to it).

Ten things to try:
  who                     who is logged in (how_many_users: just the count)
  help who                the manual page of a command (q ends it)
  list                    the segments here (ls); list >udd for the projects
  pwd                     where you are (print_wdir); cwd PATH goes elsewhere
  print >doc>info>who.info    print a segment (pr)
  qedx                    the editor (help qedx; Multics users wrote in it)
  calc                    a calculator: 2+2*3, then q
  lisp                    Multics MacLisp: (plus 1 2), then (quit)
  date; time              the date and the time
  logout                  the end (the connection closes)

Multics tells upper from lower case: commands are lower case.  # erases
the last character and @ the whole line (the front end turns DEL and
backspace into #).  A QUIT (TELNET IP or BREAK) stops a program.
"""

MOTD = """\
Welcome to MIT-MULTICS on arpanet-zoo: Multics MR12.8 on the DPS8M
simulator, as ARPANET host 6 behind a Linux NCP front end.
Visitors: type  help visitor  for ten commands to try.
"""


class Cage(CageBase):
    sources = ('dps8m', 'linux-ncp')
    tables = ()
    hosts_note = ('MIT-MULTICS has no host table of arpa\'s: Multics does not speak NCP here, and its '
                  'front end (linux-ncp\'s ncpd) needs none')
    wru = b'\005'                     # DPS8M's sim> character, control-E

    # -- paths
    def dps8(self):
        return os.path.join(self.net.ext, 'dps8m', 'src', 'dps8', 'dps8')

    def ncpd(self):
        return os.path.join(self.net.ext, 'linux-ncp', 'src', 'ncpd')

    def media(self, node):
        return os.path.join(node.dir, 'media')

    def s(self, key, default=None):
        return self.net.setting('multics', key, default)

    def guest_hint(self):
        return 'enterp Guest' if self.s('guest_password') else 'enter Guest'

    def env(self, node):
        e = super().env(node)
        e.update({'DPS8': self.dps8(), 'NCPD': self.ncpd(),
                  'MULTICS_LINES': str(int(self.s('lines', 6))),
                  'MULTICS_IDLE': str(int(self.s('idle_minutes', 30))),
                  'MULTICS_HINT': self.guest_hint()})
        return e

    # -- build
    def build(self, verbose=False):
        """DPS8M needs a C compiler, make and libuv's headers; its `make all`
        says 0 even when it failed, so the binary is what counts."""
        missing = self.build_needs()
        if missing:
            print('multics: DPS8M cannot be built here: %s' % '; '.join(missing))
            return False
        for name in self.sources:       # (arpa build mit-multics: the node, not its sources)
            fetch_source(self.net, name)
        src = os.path.join(self.net.ext, 'dps8m')
        ok = True
        ncp = os.path.join(self.net.ext, 'linux-ncp')
        for d in ('src', 'apps'):
            r = subprocess.run(['make', '-C', d], cwd=ncp, capture_output=True, text=True)
            if r.returncode:
                print('multics: linux-ncp %s: %s' % (d, (r.stderr or r.stdout).strip()[-400:]))
                ok = False
        if not os.access(self.dps8(), os.X_OK):
            log = os.path.join(self.net.ext, 'dps8m-build.log')
            print('multics: building DPS8M (about half a minute; log %s)' % log)
            with open(log, 'w') as f:
                subprocess.run(['make', 'all'], cwd=src, stdout=f, stderr=subprocess.STDOUT)
            if not os.access(self.dps8(), os.X_OK):
                tail = readtext(log, -1500).strip().splitlines()[-12:]
                print('multics: DPS8M did not build (no %s); the end of %s:\n    %s' % (
                    self.dps8(), log, '\n    '.join(tail)))
                ok = False
        return ok and os.access(self.dps8(), os.X_OK) and os.access(self.ncpd(), os.X_OK)

    run_tools = (('curl', 'arpa install mit-multics (fetching the QuickStart; not needed for arpa images fetch)'),
                 ('unzip', 'arpa install mit-multics (unpacking the QuickStart; not needed for arpa images fetch)'))

    def build_needs(self):
        """What DPS8M's build needs and this machine lacks (packages named);
        nothing once it is built."""
        if os.access(self.dps8(), os.X_OK):
            return []
        out = []
        for prog, pkg in (('make', 'make'), ('cc', 'a C compiler (gcc or clang)')):
            if not shutil.which(prog):
                out.append('no %s (%s)' % (prog, pkg))
        if shutil.which('cc'):
            r = subprocess.run(['cc', '-x', 'c', '-E', '-'], input='#include <uv.h>\n',
                               capture_output=True, text=True)
            if r.returncode:
                out.append('no libuv headers (uv.h): install libuv\'s development package '
                           '(Debian/Ubuntu libuv1-dev, Fedora libuv-devel, Void libuv-devel, '
                           'Arch libuv, macOS brew install libuv)')
        return out

    def missing_packages(self):
        need = self.build_needs()
        return [k for k, word in (('make', 'no make'), ('cc', 'no cc'), ('uv.h', 'libuv')) if any(word in x for x in need)]

    def deploy_files(self):
        return [self.dps8(), self.ncpd()]

    def state_files(self, node):
        return [self.media(node), os.path.join(node.dir, 'passwords')]

    # -- install
    def installed(self, node):
        m = self.media(node)
        return (os.access(self.dps8(), os.X_OK) and os.access(self.ncpd(), os.X_OK) and
                all(os.path.exists(os.path.join(m, f)) for f in ('root.dsk', '12.8MULTICS.tap', 'installed.json')))

    def _sha256(self, path):
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
        return h.hexdigest()

    def quickstart(self, node):
        """The QuickStart zip: settings.multics.quickstart, or the copy from
        an earlier install, or a download (pinned URL and SHA-256)."""
        given = self.s('quickstart')
        if given:
            p = os.path.expanduser(given)
            if not os.path.isfile(p):
                print('%s: settings.multics.quickstart: no file %s' % (node, p))
                return None
            if self._sha256(p) != QUICKSTART_SHA256:
                print('%s: %s is not the QuickStart this cage knows (SHA-256 differs)' % (node, p))
                return None
            return p
        z = os.path.join(node.dir, ZIPNAME)
        if os.path.exists(z) and fsize(z) == QUICKSTART_SIZE and self._sha256(z) == QUICKSTART_SHA256:
            return z
        if not shutil.which('curl'):
            print('%s: curl is needed to fetch the QuickStart (or give settings.multics.quickstart)' % node)
            return None
        print('%s: fetching %s (%.0f MB)' % (node, QUICKSTART_URL, QUICKSTART_SIZE / 1e6))
        part = z + '.part'
        r = subprocess.run(['curl', '-L', '--fail', '-sS', '-o', part, QUICKSTART_URL])
        if r.returncode or not os.path.exists(part):
            print('%s: the download failed (curl status %d)' % (node, r.returncode))
            return None
        got = self._sha256(part)
        if got != QUICKSTART_SHA256:
            os.unlink(part)
            print('%s: the download is not the expected QuickStart (SHA-256 %s)' % (node, got))
            return None
        os.replace(part, z)
        return z

    def passwords(self, node, create=True):
        """{admin, repair, guest}: from the settings, else random ones kept
        in nodes/ID/passwords (mode 600) from the first install on.  Without
        CREATE: None unless both are known, and nothing is written."""
        f = os.path.join(node.dir, 'passwords')
        kept = {}
        try:
            for ln in open(f):
                k, _, v = ln.strip().partition(' ')
                kept[k] = v
        except OSError:
            pass
        alnum = string.ascii_letters + string.digits
        if not create:
            pw = {'admin': self.s('admin_password') or kept.get('admin'),
                  'repair': self.s('repair_password') or self.s('admin_password') or kept.get('repair'),
                  'guest': str(self.s('guest_password') or '')}
            return pw if pw['admin'] and pw['repair'] else None
        pw = {}
        for k in ('admin', 'repair'):
            v = self.s(k + '_password') or (self.s('admin_password') if k == 'repair' else None) \
                or kept.get(k) or ''.join(secrets.choice(alnum) for _ in range(8))
            pw[k] = str(v)
        pw['guest'] = str(self.s('guest_password') or '')
        for k, v in pw.items():
            if v and not PASSWORD.fullmatch(v):
                raise ValueError('settings.multics.%s_password: 1 to 8 letters and digits' % k)
        old = os.umask(0o077)
        try:
            with open(f + '.new', 'w') as fh:
                fh.write('# MIT-MULTICS (cages/multics): log in with "login %s" (project SysEng; '
                         '"login %s SysAdmin" to administer) or "login Repair"\n' % (
                             self.admin_user(), self.admin_user()))
                fh.write('admin %s\nrepair %s\n' % (pw['admin'], pw['repair']))
            os.replace(f + '.new', f)
        finally:
            os.umask(old)
        return pw

    def admin_user(self):
        u = str(self.s('admin_user', 'Admin'))
        if not re.fullmatch(r'[A-Z][A-Za-z0-9_]{0,19}', u):
            raise ValueError('settings.multics.admin_user: a capital letter, then letters and digits')
        return u

    def site_setup(self, text, pw):
        """The QuickStart's site_setup.sh with our values: the owner's
        account (instead of the visitor of PR #1) in SysEng and SysAdmin,
        not HFED; the rest as the QuickStart's authors made it."""
        def setvar(t, var, value):
            v = str(value).replace('\\', '\\\\').replace('"', '\\"').replace('$', '\\$').replace('`', '\\`')
            return re.sub(r'(?m)^%s=.*$' % re.escape(var), lambda m: '%s="%s"' % (var, v), t)
        for var, value in (('SYSTEM_NAME', self.s('system_name', 'MIT Project MAC Multics')),
                           ('PROJECT_ADMINISTRATOR', 'Owner, Zoo'),
                           ('ORGANIZATION_ADMINISTRATOR', 'arpanet-zoo'),
                           ('ACCOUNT_NAME', self.admin_user()),
                           ('ACCOUNT_PASSWORD', pw['admin']),
                           ('NAME', 'Owner, Zoo'), ('ORGANIZATION', 'arpanet-zoo'),
                           ('TIME_ZONE', self.s('time_zone', 'est'))):
            text = setvar(text, var, value)
        text = re.sub(r'(?m)^autoinput ec master upmf HFED .*\n', '', text)
        if 'upmf SysAdmin' not in text or 'new_proj Guest' not in text:
            raise ValueError('site_setup.sh is not the one this cage knows')
        return text

    def boot_ini(self, node, media, path):
        """DPS8M's boot script, written at each start (ports and paths of the
        node as it is now): the QuickStart's MR12.8_boot.ini with absolute
        paths and the terminal lines on 127.0.0.1:ARPA_TTYPORT."""
        q = open(os.path.join(media, 'MR12.8_boot.ini'), encoding='latin-1').read()
        q = q.replace('attach -r tape0 12.8MULTICS.tap', 'attach -r tape0 %s' % os.path.join(media, '12.8MULTICS.tap'))
        q = q.replace('attach disk0 root.dsk', 'attach disk0 %s' % os.path.join(media, 'root.dsk'))
        if os.path.join(media, 'root.dsk') not in q:
            raise ValueError('MR12.8_boot.ini is not the one this cage knows')
        head = ('; MIT-MULTICS, written by cages/multics at each start: do not edit\n'
                'fnpserveraddress 127.0.0.1\nfnpserverport %d\n' % node.port('tty'))
        old = os.umask(0o077)
        try:
            with open(path, 'w') as f:
                f.write(head + q)
        finally:
            os.umask(old)

    def install(self, node):
        if not os.access(self.dps8(), os.X_OK) or not os.access(self.ncpd(), os.X_OK):
            print('%s: DPS8M or ncpd is not built: arpa build first' % node)
            return False
        try:
            pw = self.passwords(node)
        except ValueError as e:
            print('%s: %s' % (node, e))
            return False
        z = self.quickstart(node)
        if not z:
            return False
        port = node.port('tty')
        if not self._port_free(port):
            print('%s: port %d (its terminal lines) is in use: is MIT-MULTICS running? (arpa down mit-multics)'
                  % (node, port))
            return False
        os.chmod(node.dir, 0o700)
        m = self.media(node)
        tmp = m + '.new'
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        log = os.path.join(node.dir, 'install.log')
        old_umask = os.umask(0o077)     # the logs hold what was typed, passwords too
        try:
            lf = open(log, 'w')
            for f in ('install-console.log',):
                if os.path.exists(os.path.join(node.dir, f)):
                    os.chmod(os.path.join(node.dir, f), 0o600)
        finally:
            os.umask(old_umask)
        lf.write('QuickStart %s (sha256 %s)\n' % (z, QUICKSTART_SHA256))
        lf.flush()
        t0 = time.time()
        if not shutil.which('unzip'):
            from arpazoo import packages_line
            print('%s: unzip is needed to unpack the QuickStart (%s); or arpa images fetch %s' % (
                node, packages_line(['unzip']), node.id))
            return False
        try:
            r = subprocess.run(['unzip', '-q', '-o', z, '-d', tmp], stdout=lf, stderr=subprocess.STDOUT)
            if r.returncode:
                print('%s: unzip failed (%s)' % (node, log))
                return False
            qs = os.path.join(tmp, 'QuickStart_MR12.8')
            for f in os.listdir(qs):
                shutil.move(os.path.join(qs, f), os.path.join(tmp, f))
            os.rmdir(qs)
            # 1. the QuickStart's own site set-up (projects, the owner's account)
            setup = os.path.join(tmp, 'site_setup.sh')
            text = self.site_setup(open(setup, encoding='latin-1').read(), pw)
            open(setup, 'w', encoding='latin-1').write(text)
            r = subprocess.run(['sh', setup], cwd=tmp, capture_output=True, text=True)
            if r.returncode:
                print('%s: site_setup.sh failed: %s' % (node, r.stderr.strip()[-300:]))
                return False
            cfg = os.path.join(tmp, 'configure.ini')
            open(cfg, 'w').write(r.stdout)
            print('%s: Multics configures itself (the QuickStart\'s site_setup: about 5 minutes at one core)' % node)
            lf.write('\n--- dps8 configure.ini ---\n')
            lf.flush()
            r = subprocess.run([self.dps8(), '-t', 'configure.ini'], cwd=tmp, stdin=subprocess.DEVNULL,
                               stdout=lf, stderr=subprocess.STDOUT, timeout=1800)
            os.unlink(cfg)                # it holds the owner's password
            os.unlink(setup)
            if r.returncode or 'shutdown complete' not in readtext(log):
                print('%s: the QuickStart\'s configuration did not finish (%s)' % (node, log))
                return False
            # 2. our part, on a private boot: the visitors' door, the old
            # passwords closed, checked from a terminal line
            print('%s: accounts: Repair\'s password, the visitors\' project Guest, checks' % node)
            ok, why = self.accounts(node, tmp, pw, lf)
            if not ok:
                print('%s: %s (%s, %s)' % (node, why, log, os.path.join(node.dir, 'install-console.log')))
                return False
            info = {'source': QUICKSTART_URL, 'sha256': QUICKSTART_SHA256,
                    'system_name': self.s('system_name', 'MIT Project MAC Multics'),
                    'admin_user': self.admin_user(), 'guest': self.guest_hint(),
                    'installed_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'dps8m': self._dps8_version()}
            json.dump(info, open(os.path.join(tmp, 'installed.json'), 'w'), indent=1)
        except subprocess.TimeoutExpired:
            print('%s: the configuration took more than 30 minutes (%s)' % (node, log))
            return False
        except (OSError, ValueError) as e:
            print('%s: install failed: %s (%s)' % (node, e, log))
            return False
        finally:
            lf.close()
        old = m + '.old'
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(m):
            os.rename(m, old)
        os.rename(tmp, m)
        shutil.rmtree(old, ignore_errors=True)
        print('%s: installed in %d s: Multics MR12.8, "%s"; visitors: %s; the owner: login %s '
              '(passwords in %s)' % (node, time.time() - t0, info['system_name'], self.guest_hint(),
                                     self.admin_user(), os.path.join(node.dir, 'passwords')))
        return True

    def _dps8_version(self):
        try:
            r = subprocess.run([self.dps8(), '--version'], capture_output=True, text=True, timeout=10)
            return (r.stdout.strip().splitlines() or [''])[0]
        except (OSError, subprocess.TimeoutExpired):
            return ''

    def _port_free(self, port):
        s = socket.socket()
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(('127.0.0.1', port))
            return True
        except OSError:
            return False
        finally:
            s.close()

    def accounts(self, node, media, pw, lf):
        """Boot the configured system privately, and from a terminal line:
        give Repair a password of the owner's (its public one is "repair";
        Repair is in SysAdmin and SysDaemon), make the visitors' project
        Guest an anonymous one with a home of its own, close HFED's public
        anonymous password ("fed"), put the visitors' help in; then check
        it as a visitor and with the old passwords; shut down."""
        def work(port, ln):
            steps = []
            ok, why = self._setup_accounts(ln, pw, steps)
            ln.close()
            lf.write('\n'.join(steps) + '\n')
            if not ok:
                return False, why
            ok, why = self.check_accounts(port, pw, lf)
            if not ok:
                return False, 'check failed: ' + why
            return True, ''
        return self.private_boot(node, media, lf, work)

    def private_boot(self, node, media, lf, work):
        """Boot the system on MEDIA privately (DPS8M on a pseudo-terminal, the
        terminal lines on the node's tty port), wait for a terminal line,
        run WORK(port, line), shut down properly; (ok, why)."""
        ini = os.path.join(media, 'boot.ini')
        self.boot_ini(node, media, ini)
        # (TERM=dumb: DPS8M's sim> line editor asks a real terminal where
        # its cursor is, and would wait for the answer)
        term = os.environ.get('TERM')
        os.environ['TERM'] = 'dumb'
        old_umask = os.umask(0o077)
        try:
            con = PtyConsole([self.dps8(), '-t', ini], node.dir, os.path.join(node.dir, 'install-console.log'))
        finally:
            os.umask(old_umask)
            if term is None:
                del os.environ['TERM']
            else:
                os.environ['TERM'] = term
        port = node.port('tty')
        try:
            if not con.wait(r'Answering service|Multics MR12\.8', 300):
                return False, 'the private boot did not come up'
            end = time.time() + 120
            ln = None
            while time.time() < end:
                try:
                    ln = Line(port, lf)
                    break
                except OSError:
                    time.sleep(3)
            if ln is None:
                return False, 'no terminal line after the boot'
            ok, why = work(port, ln)
            if not ok:
                return False, why
            return self.opc_shutdown(con, private=True)
        finally:
            try:
                os.unlink(ini)
            except OSError:
                pass
            con.kill()

    def _dialogue(self, ln, steps):
        """cmd(text, ok, bad, t) and qedx(script) on terminal line LN, each
        step recorded in STEPS; a failed one raises StepError."""
        def cmd(c, ok=None, bad=r'(?m)^\w+: .*(not found|Incorrect|[Ee]rror|denied|[Ii]nsufficient)', t=60):
            out = ln.cmd(c, t)
            if out is None:
                steps.append('> %s\n(no ready message)' % c)
                raise StepError('no ready message after "%s"' % c)
            steps.append('> %s\n%s' % (c, out.strip()))
            if bad and re.search(bad, out):
                raise StepError('"%s": %s' % (c, out.strip().splitlines()[-1] if out.strip() else '?'))
            if ok and not re.search(ok, out):
                raise StepError('"%s" did not say %r' % (c, ok))
            return out

        def qedx(script):
            # erase, kill and escape processing off: the text goes in as it is
            ln.send('qedx\r')
            for l in script:
                ln.send(l + '\r')
            out = ln.expect(READY, 60)
            steps.append('qedx: %s' % ' / '.join(script[:2] + ['...'] + script[-2:]))
            if not out:
                raise StepError('qedx did not end (%s)' % script[-2])

        return cmd, qedx

    def _cpw(self, ln, user, old, new, steps):
        """login USER -cpw with OLD, NEW twice: logged in with NEW (or StepError)."""
        ln.send('login %s -cpw\r' % user)
        if not ln.expect(r'Password:', 30):
            raise StepError('no password prompt for %s' % user)
        ln.send(old + '\r')
        m = ln.expect(r'New [Pp]assword:|Incorrect password|logged in', 30)
        if not m or not m.group(0).lower().startswith('new'):
            raise StepError('%s -cpw: %s' % (user, m.group(0) if m else 'no answer'))
        ln.send(new + '\r')
        if not ln.expect(r'(?i)again:', 30):
            raise StepError('no second new-password prompt for %s' % user)
        ln.send(new + '\r')
        if not ln.expect(r'%s\.\w+ logged in' % re.escape(user), 60) or not ln.expect(READY, 60):
            raise StepError('%s did not log in with the new password' % user)
        steps.append('%s: password changed, logged in' % user)

    def _setup_accounts(self, ln, pw, steps):
        cmd, qedx = self._dialogue(ln, steps)

        try:
            ln.send('login Repair -cpw\r')
            if not ln.expect(r'Password:', 30):
                return False, 'no password prompt for Repair'
            ln.send('repair\r')
            m = ln.expect(r'New [Pp]assword:|Incorrect password|logged in', 30)
            if not m or not m.group(0).lower().startswith('new'):
                return False, 'Repair -cpw: %s' % (m.group(0) if m else 'no answer')
            ln.send(pw['repair'] + '\r')
            if not ln.expect(r'(?i)again:', 30):
                return False, 'no second new-password prompt'
            ln.send(pw['repair'] + '\r')
            if not ln.expect(r'Repair\.\w+ logged in', 60) or not ln.expect(READY, 60):
                return False, 'Repair did not log in with the new password'
            steps.append('Repair: password changed, logged in')
            cmd('set_tty -modes ^erkl,^esc,ll200', bad=None)
            cmd('cwd >udd>SysAdmin>a')
            cmd('ac x pmf Guest.pmf HFED.pmf')
            guest = ['Projectid:          Guest;',
                     'Initproc:           process_overseer_;',
                     'Grace:              0;',
                     'Attributes:         none;',
                     'Max_foreground:     16;',
                     'Max_background:     0;',
                     '',
                     'personid:           *;']
            if pw['guest']:
                guest.append(' password:          %s;' % pw['guest'])
            guest += [' homedir:           >udd>Guest>anonymous;', 'end;']
            cmd('dl Guest.pmf')
            qedx(['a'] + guest + ['\\f', 'w Guest.pmf', 'q'])
            cmd('cv_pmf Guest', bad=r'ERROR|SEVERITY [34]')
            cmd('install Guest.pdt', bad=r'(?i)error|not installed|refused')
            # HFED's anonymous user has the public password "fed" (harmless:
            # the T&D programs need an access the visitor has not; closed anyway)
            qedx(['r HFED.pmf', '/password:/s/fed;/%s;/' % pw['repair'], 'w', 'q'])
            cmd('cv_pmf HFED', bad=r'ERROR|SEVERITY [34]')
            cmd('install HFED.pdt', bad=r'(?i)error|not installed|refused')
            cmd('ac u pmf Guest.pmf HFED.pmf')
            cmd('dl Guest.pdt HFED.pdt', bad=None)
            # the visitors' home: shared, writable, with a quota of its own
            cmd('cwd >udd>Guest')
            cmd('create_dir anonymous')
            cmd('set_acl anonymous sma *.Guest.*')
            cmd('move_quota anonymous 800')
            # their help (help visitor) and the message of the day
            cmd('cwd >doc>info')
            cmd('dl visitor.info', bad=None)
            qedx(['a'] + VISITOR_INFO.rstrip('\n').split('\n') + ['\\f', 'w visitor.info', 'q'])
            cmd('cwd >sc1')
            qedx(['a'] + MOTD.rstrip('\n').split('\n') + ['\\f', 'w message_of_the_day', 'q'])
            cmd('pr >sc1>message_of_the_day', ok=r'help visitor', bad=None)
            ln.send('logout\r')
            ln.expect(r'logged out', 30)
        except StepError as e:
            return False, str(e)
        return True, ''

    def check_accounts(self, port, pw, lf, closed_too=()):
        """From terminal lines: the visitor gets in, has a home of its own
        and a help; the public passwords and SysAdmin are closed to it (and
        the doors CLOSED_TOO: [(login line, password)]); the owner's
        account works."""
        def line():
            return Line(port, lf)

        def login(text, password, want, t=60):
            ln = line()
            try:
                ln.send(text + '\r')
                if password is not None:
                    if not ln.expect(r'Password:', 30):
                        return None, ln
                    ln.send(password + '\r')
                return ln.expect(want, t), ln
            except OSError:
                return None, ln

        hint = self.guest_hint()
        m, ln = login(hint, pw['guest'] or None, r'logged in|ncorrect|not registered|rror')
        if not m or m.group(0) != 'logged in':
            return False, '"%s" did not log in (%s)' % (hint, m.group(0) if m else 'no answer')
        ln.expect(READY, 60)
        out = ln.cmd('pwd') or ''
        if '>udd>Guest>anonymous' not in out.replace('user_dir_dir', 'udd'):
            return False, 'the visitor is not at home (pwd: %s)' % out.strip()[-60:]
        out = ln.cmd('create zoo_check; delete zoo_check') or '?'
        if re.search(r'(?i)incorrect|insufficient|error', out):
            return False, 'the visitor cannot write at home: %s' % out.strip()[-80:]
        ln.send('help visitor\r')
        if not ln.expect(r'Ten things to try', 30):
            return False, 'no "help visitor"'
        if ln.expect(r'More help\?|' + READY, 30) and 'More' in ln.buf[-200:]:
            ln.send('q\r')
            ln.expect(READY, 20)
        ln.send('logout\r')
        ln.expect(r'logged out', 30)
        ln.close()
        lf.write('\ncheck: the visitor logs in with "%s", home >udd>Guest>anonymous, help visitor\n' % hint)
        closed = [('login Repair', 'repair'), ('login Repair SysAdmin', 'repair'),
                  ('login Repair SysDaemon', 'repair'), ('enterp HFED', 'fed'),
                  ('login Guest SysAdmin', 'guest'), ('enter Guest SysAdmin', None)] + list(closed_too)
        for text, password in closed:
            m, ln = login(text, password, r'logged in|ncorrect|not registered|not .*anonymous|'
                          r'not a valid|[Pp]lease try|rror')
            ln.close()
            if not m or 'logged in' in m.group(0):
                return False, '"%s" (password %r) was %s' % (text, password, 'accepted' if m else 'not answered')
            lf.write('check: "%s" with %r refused: %s\n' % (text, password, m.group(0)))
        # ("Incorrect password", not "ncorrect": a refused try before says "Your password was given incorrectly")
        m, ln = login('login %s' % self.admin_user(), pw['admin'], r'logged in|Incorrect password|not registered')
        if not m or m.group(0) != 'logged in':
            return False, 'the owner\'s account %s does not log in' % self.admin_user()
        ln.expect(READY, 60)
        ln.send('logout\r')
        ln.expect(r'logged out', 30)
        ln.close()
        lf.write('check: the owner logs in as %s\n' % self.admin_user())
        return True, ''

    # -- ready-to-run images (arpa images, lib/arpaimages.py).  The disk of an
    # install has the owner's passwords in it (Admin's, Repair's = HFED's).
    # A published image must not give every user of it the same ones: pack
    # changes them on a copy to the throw-away PACKED ones (they are in
    # images.json, as good as public), and fetch changes those to the
    # fetcher's own (settings or random, nodes/ID/passwords) on a private
    # boot before the node counts as installed; it then checks that the
    # packed ones are refused and the visitors' "enter Guest" works.
    image_kind = 'disk'
    image_publish = True
    image_why = 'Multics MR12.8 from the public QuickStart, set up by this cage'
    image_requires = ('arpa build (DPS8M, which needs libuv\'s development package, and linux-ncp); fetch then boots '
                      'it once by itself to give it passwords of its own (a minute or two)')
    MEDIA_FILES = ('root.dsk', '12.8MULTICS.tap', 'MR12.8_boot.ini', 'README.txt')

    def image_pack(self, node, work):
        from arpaimages import ImageError
        m = self.media(node)
        try:
            info = json.load(open(os.path.join(m, 'installed.json')))
        except (OSError, ValueError):
            raise ImageError('no installed.json in %s' % m)
        if info.get('source') == 'image':
            raise ImageError('installed from an image (%s): pack one installed from the QuickStart (arpa install '
                             'mit-multics)' % info.get('image'))
        if info.get('admin_user', 'Admin') != 'Admin' or info.get('guest') != 'enter Guest':
            raise ImageError('an image is made from an install with the defaults: owner Admin, a public guest '
                             '(this one: %s, %s)' % (info.get('admin_user'), info.get('guest')))
        if not os.access(self.dps8(), os.X_OK):
            raise ImageError('DPS8M is not built here (pack boots a copy to change its passwords)')
        if not self._port_free(node.port('tty')):
            raise ImageError('port %d (its terminal lines) is in use' % node.port('tty'))
        try:
            pw = self.passwords(node, create=False)
        except ValueError as e:
            raise ImageError(str(e))
        if not pw:
            raise ImageError('the installed passwords are not known (nodes/%s/passwords or settings.multics)' % node.id)
        wm = os.path.join(work, 'media')
        os.makedirs(wm)
        for f in self.MEDIA_FILES:
            if not os.path.exists(os.path.join(m, f)):
                raise ImageError('no %s in %s' % (f, m))
            r = subprocess.run(['cp', '--reflink=auto', '--sparse=always', os.path.join(m, f), os.path.join(wm, f)],
                               capture_output=True, text=True)
            if r.returncode:
                raise ImageError('copy of %s: %s' % (f, r.stderr.strip()))
        print('%s: a copy boots by itself to get the throw-away passwords of the image (a minute or two)' % node)
        ok, why = self.rekey(node, wm, pw, dict(PACKED, guest=''), os.path.join(work, 'rekey.log'))
        if not ok:
            raise ImageError('password change on the copy failed: %s (%s)' % (why, os.path.join(work, 'rekey.log')))
        members = [('media/' + f, os.path.join(wm, f)) for f in self.MEDIA_FILES]
        return members, {'built_from': {'quickstart_sha256': QUICKSTART_SHA256, 'quickstart': QUICKSTART_URL,
                                        'dps8m': info.get('dps8m', ''), 'installed_at': info.get('installed_at', ''),
                                        'system_name': info.get('system_name', '')},
                         'passwords': {'admin': PACKED['admin'], 'repair': PACKED['repair'],
                                       'note': 'throw-away: arpa images fetch replaces them before the node '
                                               'counts as installed'}}

    def image_needs(self, node):
        if not os.access(self.dps8(), os.X_OK) or not os.access(self.ncpd(), os.X_OK):
            lack = self.build_needs()
            return 'DPS8M is not built%s; fetch boots the image once to give it passwords of its own, so ' \
                'it needs DPS8M first' % (' (%s)' % '; '.join(lack) if lack else ': arpa build')
        if str(self.s('admin_user', 'Admin')) != 'Admin':
            return 'the image\'s owner account is Admin, settings.multics.admin_user says %s: arpa install ' \
                'mit-multics makes that one' % self.s('admin_user')
        if self.s('guest_password'):
            return 'the image has a public guest (enter Guest), settings.multics.guest_password wants ' \
                '"enterp Guest": arpa install mit-multics makes that'
        return None

    def image_install(self, node, stage, entry):
        sm = os.path.join(stage, 'media')
        for f in self.MEDIA_FILES:
            if not os.path.exists(os.path.join(sm, f)):
                return False, 'the image has no %s' % f
        if not self._port_free(node.port('tty')):
            return False, 'port %d (its terminal lines) is in use: is MIT-MULTICS running?' % node.port('tty')
        old = dict(PACKED, guest='')
        old.update({k: v for k, v in (entry.get('passwords') or {}).items() if k in ('admin', 'repair')})
        try:
            pw = self.passwords(node)
        except ValueError as e:
            return False, str(e)
        os.chmod(node.dir, 0o700)
        log = os.path.join(node.dir, 'install.log')
        print('%s: Multics boots by itself to change the image\'s throw-away passwords to yours (a minute or two)'
              % node)
        ok, why = self.rekey(node, sm, old, pw, log)
        if not ok:
            return False, 'the password change failed, the node stays NOT installed: %s (%s, %s)' % (
                why, log, os.path.join(node.dir, 'install-console.log'))
        info = {'source': 'image', 'image': entry['file'], 'image_sha256': entry['sha256'],
                'release': entry.get('release') or '', 'built_from': entry.get('built_from', {}),
                'system_name': (entry.get('built_from') or {}).get('system_name') or 'MIT Project MAC Multics',
                'admin_user': 'Admin', 'guest': 'enter Guest',
                'installed_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'dps8m': self._dps8_version(),
                'passwords': 'the image\'s throw-away ones changed to those of nodes/%s/passwords' % node.id}
        json.dump(info, open(os.path.join(sm, 'installed.json'), 'w'), indent=1)
        m = self.media(node)
        prev = m + '.old'
        shutil.rmtree(prev, ignore_errors=True)
        if os.path.exists(m):
            os.rename(m, prev)
        os.rename(sm, m)
        shutil.rmtree(prev, ignore_errors=True)
        mark_image(node, entry)
        note = ''
        if self.s('system_name') and self.s('system_name') != info['system_name']:
            note = '; its name is "%s" (settings.multics.system_name is for arpa install)' % info['system_name']
        return True, 'Multics MR12.8; visitors: enter Guest; the owner: login Admin (passwords in %s)%s' % (
            os.path.join(node.dir, 'passwords'), note)

    def rekey(self, node, media, old, new, log):
        """On a private boot of MEDIA: Repair's password OLD -> NEW (and
        HFED's anonymous one, which install made the same), Admin's; then
        check: the visitor's door works, the OLD ones and the public ones
        are refused, Admin logs in with NEW.  (ok, why)"""
        old_umask = os.umask(0o077)
        try:
            lf = open(log, 'a')
        finally:
            os.umask(old_umask)
        lf.write('\n--- %s: passwords of %s changed (rekey) ---\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), media))

        def work(port, ln):
            steps = []
            try:
                cmd, qedx = self._dialogue(ln, steps)
                self._cpw(ln, 'Repair', old['repair'], new['repair'], steps)
                cmd('set_tty -modes ^erkl,^esc,ll200', bad=None)
                cmd('cwd >udd>SysAdmin>a')
                cmd('dl HFED.pmf HFED.pdt', bad=None)
                cmd('ac x pmf HFED.pmf')
                qedx(['r HFED.pmf', '/password:/s/%s;/%s;/' % (old['repair'], new['repair']), 'w', 'q'])
                cmd('pr HFED.pmf', ok=r'password: *%s;' % new['repair'], bad=None)
                cmd('cv_pmf HFED', bad=r'ERROR|SEVERITY [34]')
                cmd('install HFED.pdt', bad=r'(?i)error|not installed|refused')
                cmd('ac u pmf HFED.pmf')
                cmd('dl HFED.pdt HFED.pmf', bad=None)
                ln.send('logout\r')
                ln.expect(r'logged out', 30)
                ln.close()
                ln = Line(port, lf)
                self._cpw(ln, 'Admin', old['admin'], new['admin'], steps)
                ln.send('logout\r')
                ln.expect(r'logged out', 30)
                ln.close()
            except (StepError, OSError) as e:
                lf.write('\n'.join(steps) + '\n')
                return False, str(e)
            lf.write('\n'.join(steps) + '\n')        # (the log is mode 600, like install's)
            closed = [('login Admin', old['admin']), ('login Repair', old['repair']), ('enterp HFED', old['repair'])]
            ok, why = self.check_accounts(port, new, lf, closed_too=closed)
            if not ok:
                return False, 'check failed: ' + why
            lf.write('check: the old passwords (%s) are refused\n' % ', '.join(t for t, _ in closed))
            return True, ''
        try:
            return self.private_boot(node, media, lf, work)
        finally:
            lf.close()

    def not_installed(self, node):
        if not os.access(self.dps8(), os.X_OK) or not os.access(self.ncpd(), os.X_OK):
            lack = self.build_needs()
            then = 'the disk is there: then arpa up' if os.path.exists(os.path.join(self.media(node), 'installed.json')) \
                else 'then arpa images fetch %s (or arpa install %s)' % (node.id, node.id)
            return 'DPS8M is not built%s; %s' % (' (%s)' % '; '.join(lack) if lack else ': arpa build', then)
        import arpaimages
        try:
            e = arpaimages.entry_for(arpaimages.load_manifest(), node)
        except arpaimages.ImageError:
            e = None
        if e:
            return 'arpa images fetch %s (a ready disk, %.0f MB, then a minute or two), or arpa install %s (from the ' \
                'QuickStart, about 7 minutes)' % (node.id, e['size'] / 1e6, node.id)
        return 'arpa install %s (from the public QuickStart, about 7 minutes)' % node.id

    # -- the operator's console (the node's window, or a PtyConsole at install)
    def opc(self, con, cmd):
        """Type CMD at Multics's operator console: ESC asks for the M->
        prompt (unless a read is pending), then the command; True when it
        was echoed."""
        for attempt in range(4):
            if not con.tail(60).rstrip().endswith('M->'):
                m = con.mark()
                con.send(b'\x1b', 0)
                if not con.wait(r'M->', 8, since=m):
                    continue
                time.sleep(0.3)
                if 'RELEASED' in con.text(m) or 'TIMEOUT' in con.text(m):
                    continue
            m = con.mark()
            con.send(cmd + '\r', 0.02)
            if con.wait(re.escape(cmd), 6, since=m):
                return True
        return False

    def opc_shutdown(self, con, private=False):
        """logout * * *, shut, die: the QuickStart's way down (and PR #1's)."""
        tail = con.tail(400)
        if re.search(r'sim> ?$', tail.rstrip() + ' '):
            con.send('quit\r', 0.02)
            return True, 'DPS8M was at sim>: quit'
        txt = con.text(0)
        up = max(txt.rfind('Answering Service'), txt.rfind('Multics MR12.8 -'))
        at_bce = max(txt.rfind('bce (boot)'), txt.rfind('bce (crash)'), txt.rfind('shutdown complete')) > up
        said = []
        if not at_bce:
            m = con.mark()
            if not self.opc(con, 'logout * * *'):
                return False, 'the operator\'s console does not answer (no M->)'
            con.wait(r'Ready', 20, since=m)
            con.quiet(3, 30)
            m = con.mark()
            if not self.opc(con, 'shut'):
                return False, 'no "shut" at the console'
            q = con.wait(r'Do you want to shut down\? *M->|shutdown complete', 120, since=m)
            if q and q.group(0).startswith('Do'):
                time.sleep(0.3)
                con.send('yes\r', 0.02)
                q = con.wait(r'shutdown complete', 120, since=m)
            if not q:
                return False, 'no "shutdown complete" in 2 minutes'
            said.append('logout * * *, shut')
        m = con.mark()
        if not self.opc(con, 'die'):
            return False, 'no "die" at BCE'
        if con.wait(r'really wish bce to die\? *M->', 15, since=m):
            time.sleep(0.3)
            con.send('yes\r', 0.02)
        if not con.wait(r'sim> ?|Simulation stop', 60, since=m):
            return False, 'no sim> after die'
        time.sleep(0.5)
        m = con.mark()
        con.send('quit\r', 0.05)
        end = time.time() + 15
        nudged = False
        while time.time() < end:
            if private and not con.alive():
                break
            if not private and not Proc(con.node).alive():
                break
            time.sleep(0.5)
            if not nudged and time.time() > end - 12:
                nudged = True
                con.send('\r', 0)      # (sim> sometimes takes the line only now)
        said.append('die')
        return True, 'Multics shut down (%s)' % ', '.join(said)

    # -- running
    def command(self, node):
        if not os.path.isdir(self.media(node)):
            raise ValueError('not installed')
        self.boot_ini(node, self.media(node), os.path.join(node.dir, 'boot.ini'))
        open(os.path.join(node.dir, 'ncpd.start'), 'w').write('%d\n' % fsize(os.path.join(node.dir, 'ncpd.log')))
        return 'exec %s' % shlex.quote(os.path.join(self.path, 'run.sh'))

    def tty(self, node):
        # a terminal line of Multics straight from this machine (127.0.0.1),
        # past the front end: for the owner
        return node.port('tty')

    def stop(self, node, con):
        return self.opc_shutdown(con)

    def fep(self, node):
        try:
            return json.load(open(os.path.join(node.dir, 'fep.json')))
        except (OSError, ValueError):
            return {}

    def ncp_line(self, node):
        """The last "IMP going up/down" of this run of ncpd (read
        incrementally: ncpd logs every message)."""
        log = os.path.join(node.dir, 'ncpd.log')
        sf = os.path.join(node.dir, 'netstate.json')
        try:
            start = int(open(os.path.join(node.dir, 'ncpd.start')).read())
        except (OSError, ValueError):
            start = 0
        try:
            ns = json.load(open(sf))
        except (OSError, ValueError):
            ns = {}
        if ns.get('start') != start or ns.get('off', 0) > fsize(log):
            ns = {'start': start, 'off': start, 'line': None}
        t = readtext(log, ns['off'])
        ns['off'] += len(t.encode('latin-1'))
        m = list(re.finditer(r'NCP: IMP going (up|down)\.', t))
        if m:
            ns['line'] = m[-1].group(0)
        try:
            json.dump(ns, open(sf, 'w'))
        except OSError:
            pass
        return ns['line']

    def status(self, node, con):
        txt = con.text(0)
        ev = []
        up = txt.rfind('Answering Service')
        down = max(txt.rfind('shutdown complete'), txt.rfind('bce (crash)'), txt.rfind('bce (boot)'))
        f = self.fep(node)
        if re.search(r'sim> ?$', con.tail(200).rstrip() + ' '):
            st = 'halted'
            ev.append('console: sim>')
        elif down > up >= 0 or (up < 0 and txt.rfind('shutdown complete') >= 0):
            st = 'halted'
            ev.append('console: Multics down to BCE')
        elif up >= 0 and f.get('multics'):
            st = 'up'
            ev.append('console: "Answering Service"; a terminal line says "%s"' % f['multics'])
        else:
            st = 'starting'
            ev.append('console: %s' % ('"Answering Service"' if up >= 0 else 'booting'))
        line = self.ncp_line(node)
        ls = f.get('listening') or []
        if line:
            ev.append('ncpd.log: "%s"' % line)
        else:
            ev.append('ncpd.log: no "IMP going up" yet')
        ev.append('front end: %s' % ('listening on sockets %s' % ', '.join(map(str, ls)) if ls
                                     else 'not listening' if f else 'no fep.json'))
        netst = 'on' if line and 'up' in line and ls else 'off'
        ss = [x for x in f.get('sessions', []) if x.get('state') in ('attach', 'run')]
        if f:
            ev.append('visitors: %d of %d lines%s' % (
                len(ss), f.get('lines', 0), ''.join(' %s(%03o)' % (x.get('line') or '-', x.get('host', 0))
                                                    for x in ss)))
        return {'state': st, 'net': netst if st == 'up' else ('off' if st != 'starting' else netst),
                'evidence': ev}



class StepError(Exception):
    pass


class Line:
    """A terminal line of Multics (DPS8M's HSLA port), for install's
    dialogue: expect, send, commands that end in a ready message."""

    def __init__(self, port, logf=None):
        self.s = socket.create_connection(('127.0.0.1', port), 5)
        self.buf = ''
        self.pos = 0
        self.logf = logf
        if not self.expect(r'HSLA Port', 15):
            raise OSError('no HSLA prompt')
        self.send('\r')
        if not self.expect(r'Load = ', 30):
            raise OSError('no Multics greeting on the line')

    def _pump(self, t):
        self.s.settimeout(t)
        try:
            b = self.s.recv(4096)
        except socket.timeout:
            return True
        if not b:
            return False
        b = re.sub(rb'\xff[\xfb-\xfe].|\xff[\xf0-\xfa]', b'', b)
        t = b.decode('latin-1').replace('\0', '').replace('\r', '')
        self.buf += t
        if self.logf:
            self.logf.write(t)
            self.logf.flush()
        return True

    def expect(self, pattern, timeout=30):
        rx = re.compile(pattern)
        end = time.time() + timeout
        while True:
            m = rx.search(self.buf, self.pos)
            if m:
                self.pos = m.end()
                return m
            if time.time() > end:
                return None
            if not self._pump(min(0.5, max(0.05, end - time.time()))):
                m = rx.search(self.buf, self.pos)
                if m:
                    self.pos = m.end()
                return m

    def send(self, text):
        self.s.sendall(text.encode('latin-1'))

    def cmd(self, text, timeout=60):
        start = len(self.buf)
        self.pos = start
        self.send(text + '\r')
        m = self.expect(READY, timeout)
        if not m:
            return None
        return self.buf[start:m.start()]

    def close(self):
        self.s.close()
