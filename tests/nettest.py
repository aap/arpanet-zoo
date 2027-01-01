"""arpa test: the network test of the merged net, PASS/FAIL lines.

Needs the active nodes up (arpa up all).  Each check talks to the systems the
way a user would: TELNET and FTP from the Linux NCP host (ncp-telnet and
ncp-ftp under a pseudo-terminal), terminal lines of the hosts (telnet to the
simulators' terminal ports), ELF's console.  Transcripts go to
run/test/NAME.txt.

  arpa test            all checks
  arpa test NAME...    only these (status, linux-telnet-bbn-tenex, ...: arpa test --list)
  arpa test --deadline SECS   the most one check may take (default 1200): then it
                       FAILs, its sessions are closed and the next one runs

The nodes may run on any machine of the description: a console of another
machine is typed on through its agent (one ssh stream, R.ConsoleStream),
its terminal lines are reached at its address.
"""
import json
import os
import pty
import re
import select
import socket
import subprocess
import sys
import time

import arpazoo as Z
import arparemote as R

TELNET_NEG = re.compile(rb'\xff[\xfb-\xfe].|\xff[\xf0-\xfa]')


class Session:
    """Common expect logic; subclasses provide _read and _write."""
    delay = 0.08

    def __init__(self, log):
        self.buf = ''
        self.pos = 0
        self.logf = open(log, 'w')
        OPEN.append(self)

    def _closed(self):
        if self in OPEN:
            OPEN.remove(self)
        if not self.logf.closed:
            self.logf.close()

    def pump(self, t=0.2):
        b = self._read(t)
        if b:
            s = TELNET_NEG.sub(b'', b).decode('latin-1').replace('\0', '').replace('\177', '')
            self.buf += s
            self.logf.write(s.replace('\r', ''))
            self.logf.flush()
        return b

    def expect(self, pattern, timeout=30, flags=re.I):
        rx = re.compile(pattern, flags)
        end = time.time() + timeout
        while True:
            m = rx.search(self.buf, self.pos)
            if m:
                self.pos = m.end()
                return m
            if time.time() > end:
                self.logf.write('\n[arpa test: no %r after %d s]\n' % (pattern, timeout))
                return None
            if self.pump(0.3) is None:
                m = rx.search(self.buf, self.pos)
                if m:
                    self.pos = m.end()
                    return m
                self.logf.write('\n[arpa test: connection closed waiting for %r]\n' % pattern)
                return None

    def send(self, text, delay=None):
        d = self.delay if delay is None else delay
        b = text.encode('latin-1') if isinstance(text, str) else text
        for c in b:
            self._write(bytes([c]))
            time.sleep(d)
            self.pump(0)

    def settle(self, secs=1.5):
        end = time.time() + secs
        while time.time() < end:
            self.pump(0.2)
        self.pos = len(self.buf)


class Pty(Session):
    def __init__(self, argv, env, log):
        super().__init__(log)
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execve(argv[0], argv, env)

    def _read(self, t):
        r, _, _ = select.select([self.fd], [], [], t)
        if not r:
            return b''
        try:
            b = os.read(self.fd, 4096)
        except OSError:
            return None
        return b if b else None

    def _write(self, b):
        try:
            os.write(self.fd, b)
        except OSError:
            pass                # the program has ended (the connection closed)

    def close(self):
        try:
            os.kill(self.pid, 15)
        except OSError:
            pass
        try:
            os.waitpid(self.pid, 0)
        except OSError:
            pass
        self._closed()


class Tcp(Session):
    def __init__(self, port, log, host='127.0.0.1'):
        super().__init__(log)
        try:
            self.s = socket.create_connection((host, port), timeout=10)
        except OSError:
            self._closed()
            raise

    def _read(self, t):
        r, _, _ = select.select([self.s], [], [], t)
        if not r:
            return b''
        b = self.s.recv(4096)
        return b if b else None

    def _write(self, b):
        self.s.sendall(b)

    def close(self):
        self.s.close()
        self._closed()


class ConsoleSession(Session):
    """A node's simulator console (tmux window), as a session: here its
    console.raw and our tmux; on another machine one stream through the
    agent there (R.ConsoleStream: `arpa _console`)."""
    delay = 0.15

    def __init__(self, net, node, log):
        super().__init__(log)
        self.stream = None
        if not node.here:
            try:
                self.stream = R.ConsoleStream(net, node, self.delay)
            except R.Unreachable as e:
                self.logf.write('[arpa test: %s]\n' % e)
                self._closed()
                raise
            return
        self.con = Z.Console(net, node)
        self.off = self.con.mark()

    def _read(self, t):
        if self.stream:
            return self.stream.read(t)
        time.sleep(t)
        try:
            with open(self.con.raw, 'rb') as f:
                f.seek(self.off)
                b = f.read()
        except OSError:
            return b''
        self.off += len(b)          # (bytes: pump drops the NULs and rubouts)
        return b

    def _write(self, b):
        if self.stream:
            self.stream.write(b)
        else:
            self.con.send(b, 0)

    def close(self):
        if self.stream:
            self.stream.close()
        self._closed()


# the sessions open now: what a check leaves open when its deadline passes
OPEN = []


class Deadline(BaseException):
    """A check took longer than its deadline (BaseException: the checks'
    own `except Exception` do not swallow it; their `finally` still run)."""


DEADLINE = 1200


def run_checks(t, checks, want, deadline=DEADLINE, trace=False):
    """Run CHECKS [(name, fn)] (only those in WANT, if any), each with an
    overall DEADLINE in seconds (SIGALRM): a check that takes longer FAILs
    and the sessions it left open are closed."""
    import signal

    def alarm(*_):
        raise Deadline()
    outer = signal.alarm(0)             # (run inside a check: its deadline goes on afterwards)
    t_in = time.time()
    old = signal.signal(signal.SIGALRM, alarm)
    try:
        for c, fn in checks:
            if want and c not in want:
                continue
            mine = list(OPEN)
            signal.alarm(max(1, int(deadline)))
            try:
                fn()
            except Deadline:
                t.result(c, False, 'no result within the deadline of %d s (arpa test --deadline SECS)' % deadline)
            except SystemExit as e:
                # (Z.die inside a check: its message is on stderr; the other checks still run)
                t.result(c, False, 'arpa stopped it (exit %s)' % e.code)
            except Exception as e:
                if trace:
                    import traceback
                    traceback.print_exc()
                t.result(c, False, 'exception %r' % e)
            finally:
                signal.alarm(0)
                for s in [x for x in OPEN if x not in mine]:
                    try:
                        s.close()
                    except Exception:
                        s._closed()
    finally:
        signal.signal(signal.SIGALRM, old)
        if outer:
            signal.alarm(max(1, int(outer - (time.time() - t_in))))


def deadline_arg(args):
    """--deadline SECS out of ARGS: (seconds, the other args)."""
    args = list(args)
    d = DEADLINE
    if '--deadline' in args:
        k = args.index('--deadline')
        try:
            d = float(args[k + 1])
        except (IndexError, ValueError):
            Z.die('--deadline SECS')
        del args[k:k + 2]
    return d, args


# ---------------------------------------------------------------------------

class Test:
    def __init__(self, net, outdir):
        self.net, self.out = net, outdir
        self.results = []
        lx = [h for h in net.hosts if h.active and h.get('cage') == 'linux']
        self.linux = lx[0] if lx else None

    def log(self, name):
        return os.path.join(self.out, name + '.txt')

    def result(self, name, ok, why=''):
        self.results.append((name, ok))
        print('%s %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok or not why else '  (%s)' % why), flush=True)

    def ncp(self, prog, target, log, extra=()):
        c = self.net.cage(self.linux)
        argv = c.client(self.linux, prog, target, list(extra))
        return Pty(argv, dict(os.environ, NCP=c.socket(self.linux), TERM='dumb'), log)

    # -- checks
    def t_routes(self, timeout=180):
        """Wait until the routing has converged: every running IMP of ours has
        a route to every other active IMP (their routing tables, from the
        status files: cages/imp; those of other machines mirrored here as for
        arpa log).  Says how long that took since the last IMP started."""
        imps = [i for i in self.net.imps if i.active and not i.foreign]
        want = {i.number for i in self.net.imps if i.active}
        c = self.net.cage(imps[0]) if imps else None
        far = {}
        for i in imps:
            if not i.here:
                far.setdefault(i.machine, []).append(i)

        def sync():
            for m, ns in far.items():
                try:
                    R.Remote(self.net, m).sync_logs(ns)
                except R.Unreachable:
                    pass

        def alive(i):
            if i.here:
                return Z.Proc(i).alive()
            age = c.read_status(i)[0]            # (the mirror: its status file is fresh)
            return age is not None and age < 30
        sync()
        t0 = time.time()
        started = max((os.path.getmtime(Z.Proc(i).file) for i in imps
                       if alive(i) and os.path.exists(Z.Proc(i).file)), default=t0)
        last = None
        while True:
            miss, unknown = {}, []
            if far and last is not None:
                sync()
            for i in imps:
                if not alive(i):
                    miss[i.number] = 'not running'
                    continue
                age, d, _ = c.read_status(i)
                pf = Z.Proc(i).file
                if age is not None and os.path.exists(pf) and time.time() - age < os.path.getmtime(pf):
                    miss[i.number] = 'no status file since it started'     # (that of its previous run)
                    continue
                rt = (d or {}).get('routes')
                if rt is None:
                    unknown.append(i.number)
                    continue
                m = sorted(want - set(rt))
                if m:
                    miss[i.number] = m
            last = (miss, unknown)
            if not miss:
                break
            if time.time() - t0 > timeout:
                break
            time.sleep(1)
        with open(self.log('routes'), 'w') as f:
            f.write('missing routes: %r; IMPs without a routing table in their status file: %r\n' % last)
            f.write('converged %.0f s after the last IMP started, waited %.0f s\n' % (
                time.time() - started, time.time() - t0))
        miss, unknown = last
        if unknown and not miss:
            return self.result('routes', True, '')
        self.result('routes', not miss, 'no route: ' + '; '.join('IMP %s: %s' % (k, v) for k, v in miss.items()))
        if not miss:
            waited = time.time() - t0
            print('     (routes %s)' % ('complete %.0f s after the last IMP started' % (time.time() - started)
                                     if waited > 1.5 else 'were complete when the test began'), flush=True)

    def t_status(self):
        st = Z.network_status(self.net)
        bad = []
        for s in st['imps'] + st['hosts']:
            if s['config'] != 'active' or s.get('installed') is False:
                continue
            if s['state'] != 'up':
                bad.append('%s %s' % (s['name'], s['state']))
            elif s['kind'] == 'host' and s.get('net') not in ('on', None):
                bad.append('%s net %s' % (s['name'], s['net']))
        for ln in st['lines']:
            if ln['state'] not in ('up', 'planned', 'inactive'):
                bad.append('line %d-%d %s' % (ln['imps'][0], ln['imps'][1], ln['state']))
        with open(self.log('status'), 'w') as f:
            import json
            json.dump(st, f, indent=1)
        self.result('status', not bad, ', '.join(bad))

    def tenex_fresh(self, s):
        """A TENEX terminal line at a fresh EXEC, not logged in: a job that an
        earlier check left logged in (or inside TELNET) when it failed half-way
        is logged out first, so that one failure does not fail the rest."""
        for attempt in range(3):
            s.send(b'\x03')
            m = s.expect(r'EXEC 1\.\d+|\n@|\n#', 20)
            if not m:
                continue
            if 'EXEC' in m.group(0):
                s.settle(2)
                return True
            if '#' in m.group(0):
                s.send('DISCONNECT\r')
                s.settle(2)
                s.send('QUIT\r')
                s.expect(r'@', 10)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 20)
            s.settle(2)
        return False

    def tenex_login(self, s, herald, logout='KILLED JOB|LOGOUT JOB'):
        """At a TENEX's herald: log in as GUEST, SYSTAT, log out."""
        if not s.expect(herald, 240):
            return 'no herald %r' % herald
        s.settle(2)
        s.send('LOGIN GUEST SECRET 1\r')
        if not s.expect(r'JOB \d+ ON TTY', 60):
            return 'no login'
        s.settle(2)
        s.send('SYSTAT\r')
        if not s.expect(r'LOAD AV', 60):
            return 'no SYSTAT'
        s.settle(2)
        s.send('LOGOUT\r')
        if not s.expect(logout, 60):
            return 'no logout'
        return None

    def t_linux_telnet(self, target):
        name = 'linux-telnet-' + target.id
        if not self.linux:
            return self.result(name, False, 'no Linux host')
        why = None
        for attempt in range(3):
            s = self.ncp('ncp-telnet', target, self.log(name))
            if target.get('cage') == 'its' or target.get('type') == 'ITS':
                why = self.its_login(s)
            elif target.get('cage') == 'waits':
                why = self.waits_login(s)
            elif target.get('cage') == 'multics':
                why = self.multics_visit(s, target)
            elif target.get('cage') == 'v6':
                import v6test
                why = v6test.V6Checks(self, ConsoleSession).v6_login(s)
            elif target.get('cage') == 'tops-20':
                if not s.expect(r'TOPS-20AN', 120):
                    why = 'no herald'
                else:
                    s.settle(2)
                    s.send('LOGIN GUEST SECRET\r')
                    why = None if s.expect(r'Job \d+ on TTY', 60) else 'no login'
                    if not why:
                        s.settle(2)
                        s.send('SYSTAT\r')
                        why = None if s.expect(r'Load av', 60) else 'no SYSTAT'
                        s.settle(2)
                        s.send('LOGOUT\r')
                        why = why or (None if s.expect(r'Killed Job', 60) else 'no logout')
            else:
                why = self.tenex_login(s, r'TENEX|Tenex')
            time.sleep(3)
            s.send(b'\x1d')            # ^] leaves ncp-telnet
            s.close()
            if not why or 'herald' not in why:
                break
            time.sleep(20)
        self.result(name, not why, why)

    def waits_login(self, s):
        """At WAITS's herald (over the net): LOGIN NET,GUE, SYSTAT, KJOB.
        The first connection after WAITS's boot is often closed at once:
        the caller tries again ('no herald')."""
        if not s.expect(r'SU-AI [\d.]+, EXEC', 120):
            return 'no herald'
        s.settle(3)
        s.send('LOGIN NET,GUE\r', 0.15)
        m = s.expect(r'name, please|Type Y', 120)
        if not m:
            return 'no login'
        if 'Y' in m.group(0):
            s.send('Y\r', 0.15)
            s.expect(r'name, please', 60)
        s.settle(2)
        s.send('arpa test\r', 0.15)
        if not s.expect(r'\n\.', 60):
            return 'no prompt after login'
        s.settle(2)
        s.send('SYSTAT\r', 0.15)
        if not s.expect(r'UPTIME', 180):
            return 'no SYSTAT'
        s.settle(5)
        s.send('KJOB\r', 0.15)
        if not s.expect(r'Logged off|LOGGED OFF', 120):
            return 'no logout'
        return None

    # -- MIT-MULTICS (cages/multics): Multics behind its NCP front end
    def multics_ready(self, s, timeout=60):
        return s.expect(r'\nr \d\d:\d\d [\d.]+ \d+', timeout)

    def closed(self, s, timeout=30):
        """The connection has closed (ncp-telnet ends; TENEX's TELNET says so)."""
        end = time.time() + timeout
        while time.time() < end:
            if s.pump(0.5) is None:
                return True
            if re.search(r'(?i)connection (is )?closed|closed by|foreign host|disconnected', s.buf[s.pos:]):
                return True
        return False

    def multics_visit(self, s, node, who=True, logout=True):
        """At Multics's greeting (through its front end): log in as a
        visitor, who, logout, and the connection closes."""
        if not s.expect(r'Load = [\d.]+ out of', 120):
            return 'no herald'
        s.settle(1)
        s.send(self.net.cage(node).guest_hint() + '\r')
        if self.net.setting('multics', 'guest_password'):
            s.expect(r'Password:', 30)
            s.send(self.net.setting('multics', 'guest_password') + '\r')
        if not s.expect(r'Anonymous user \S+ logged in', 60):
            return 'no login as a visitor'
        if not self.multics_ready(s):
            return 'no ready message'
        if who:
            s.settle(1)
            s.send('who\r')
            if not s.expect(r'interactive', 30) or not self.multics_ready(s, 30):
                return 'no who'
        if logout:
            s.settle(1)
            s.send('logout\r')
            if not s.expect(r'logged out', 60):
                return 'no logout'
            if not self.closed(s, 30):
                return 'the connection did not close after logout'
        return None

    def multics_session(self, node, name):
        return self.ncp('ncp-telnet', node, self.log(name))

    def t_multics_two(self, node):
        """Two visitors at once from the Linux host, each on a line of its
        own: both log in, who shows both, both log out."""
        name = 'multics-two-visitors'
        a = self.multics_session(node, name + '-1')
        b = self.multics_session(node, name + '-2')
        why = None
        try:
            why = self.multics_visit(a, node, who=False, logout=False) or \
                self.multics_visit(b, node, who=False, logout=False)
            if not why:
                b.settle(1)
                b.send('who\r')
                m = b.expect(r'(\d+) interactive', 30)
                if not m or int(m.group(1)) < 2:
                    why = 'who does not show two visitors (%s)' % (m.group(0) if m else 'no who')
                self.multics_ready(b, 30)
            for x in (a, b):
                x.settle(1)
                x.send('logout\r')
                if not x.expect(r'logged out', 60) or not self.closed(x, 30):
                    why = why or 'a visitor did not log out cleanly'
        finally:
            a.close()
            b.close()
        self.result(name, not why, why)

    def t_multics_vanished(self, node):
        """A visitor whose client vanishes (ncp-telnet killed with SIGKILL,
        no NCP close): its line is hung up and freed, Multics logs the
        process out, the front end forgets the session."""
        name = 'multics-vanished-client'
        fj = os.path.join(node.dir, 'fep.json')

        def sessions():
            try:
                import json
                return [x for x in json.load(open(fj)).get('sessions', []) if x.get('state') == 'run']
            except (OSError, ValueError):
                return []
        before = {x['id'] for x in sessions()}
        s = self.multics_session(node, name)
        why = self.multics_visit(s, node, who=False, logout=False)
        mine = [x for x in sessions() if x['id'] not in before]
        if not why and not mine:
            why = 'the front end shows no session for the visitor'
        if not why:
            line = mine[0]['line']
            con = Z.Console(self.net, node)
            mark = con.mark()
            os.kill(s.pid, 9)
            t0 = time.time()
            gone = False
            while time.time() - t0 < 90:
                if mine[0]['id'] not in {x['id'] for x in sessions()}:
                    gone = True
                    break
                time.sleep(1)
            if not gone:
                why = 'line %s still in use 90 s after the client vanished' % line
            elif not con.wait(r'LOGOUT .* %s .*\(hngp\)' % re.escape(line), 30, since=mark):
                why = 'no hang-up logout for %s on the console' % line
            else:
                print('     (line %s free and logged out %.0f s after the client vanished)' % (
                    line, time.time() - t0), flush=True)
        s.close()
        self.result(name, not why, why)

    def multics_packed(self, node):
        """The throw-away passwords of the image MIT-MULTICS was fetched from, or None."""
        try:
            info = json.load(open(os.path.join(net_cage_media(self.net, node), 'installed.json')))
        except (OSError, ValueError):
            return None
        if info.get('source') != 'image':
            return None
        import arpaimages
        e = arpaimages.entry_for(arpaimages.load_manifest(), node) or {}
        if e.get('file') == info.get('image') and e.get('passwords'):
            return e['passwords']
        mod = sys.modules.get('cage_multics')
        return getattr(mod, 'PACKED', None)

    def t_multics_closed(self, node):
        """The public passwords and SysAdmin are closed to a visitor:
        Repair/repair (SysAdmin, SysDaemon), HFED's anonymous "fed", a
        visitor's name in SysAdmin; and, when MIT-MULTICS came from a
        published image, the image's throw-away passwords (Admin, Repair,
        HFED).  Multics hangs a line up after six failed logins: each set
        of tries gets a connection of its own."""
        name = 'multics-not-sysadmin'
        sets = [[('login Repair', 'repair'), ('login Repair SysAdmin', 'repair'),
                 ('login Repair SysDaemon', 'repair'), ('enterp HFED', 'fed'),
                 ('login Guest SysAdmin', 'guest'), ('enter Guest SysAdmin', None)]]
        packed = self.multics_packed(node)
        if packed:
            sets.append([('login Admin', packed['admin']), ('login Repair', packed['repair']),
                         ('enterp HFED', packed['repair'])])
        why = None
        for k, tries in enumerate(sets):
            if why:
                break
            s = self.multics_session(node, name + ('' if not k else '-%d' % (k + 1)))
            try:
                if not s.expect(r'Load = [\d.]+ out of', 120):
                    why = 'no herald'
                for text, pw in tries:
                    if why:
                        break
                    s.settle(1)
                    s.send(text + '\r')
                    if pw is not None:
                        if not s.expect(r'Password:', 30):
                            why = 'no password prompt after %r' % text
                            break
                        s.send(pw + '\r')
                    m = s.expect(r'logged in|Incorrect password|not registered|not .*anonymous|try to login', 60)
                    if not m or 'logged in' in m.group(0):
                        why = '%r with %r: %s' % (text, pw, 'LOGGED IN' if m else 'no answer')
            finally:
                s.close()
        if not why and packed:
            print('  (the image\'s throw-away passwords were tried too: refused)')
        self.result(name, not why, why)

    def t_tenex_telnet_multics(self, src, dst):
        """On a TENEX's terminal line: TELNET by name to MIT-MULTICS (old
        TELNET, socket 1), log in as a visitor, who, logout: the connection
        closes.  Multics wants lower case: NO RAISE, LOWERCASE first."""
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.tty(src, name)
        why = None
        try:
            s.settle(1)
            if not self.tenex_fresh(s):
                return self.result(name, False, 'no EXEC on the terminal line')
            s.settle(2)
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'JOB \d+ ON TTY', 60):
                return self.result(name, False, 'no login on %s' % src.name)
            s.settle(2)
            s.send('NO RAISE\r')
            s.expect(r'@', 20)
            s.send('LOWERCASE\r')
            s.expect(r'@', 20)
            s.settle(1)
            for attempt in range(3):
                s.send('TELNET\r')
                s.expect(r'#', 30)
                s.settle(1)
                s.send(dst.name + '\r')
                m = s.expect(r'is complete|incomplete|rejecting|disconnected', 180)
                if m and m.group(0).lower() == 'is complete':
                    break
                s.settle(2)
                s.send(b'\x03')
                s.expect(r'@', 20)
                time.sleep(15)
                s.settle(1)
            else:
                return self.result(name, False, 'no connection')
            why = self.multics_visit(s, dst)
            s.settle(3)
            s.send(b'\x1a')            # TENEX TELNET's escape (if still connected)
            s.expect(r'#', 10)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def its_login(self, s):
        """At an ITS's herald (over the net): :LOGIN, :USERS, :LOGOUT."""
        if not s.expect(r'ITS\.\d+\. DDT', 120):
            return 'no herald'
        s.settle(3)
        s.send(':LOGIN ARPA\r')
        if not s.expect(r'ARPA', 30):
            return 'no login'
        s.settle(2)
        s.send(':USERS\r')
        if not s.expect(r'ARPA', 30):
            return 'no :USERS'
        s.settle(2)
        s.send(':LOGOUT\r')
        if not s.expect(r'Console \d+ Free|LOGOUT', 30):
            return 'no logout'
        return None

    def t_tenex_telnet_waits(self, src, dst):
        """On a TENEX's terminal line: TELNET to WAITS by number (CONNECT
        13: the TENEX's own host table may predate SU-AI, and TELNET's
        recognition then makes SU-AI into something else), log in, SYSTAT,
        KJOB."""
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.tty(src, name)
        why = None
        try:
            s.settle(1)
            if not self.tenex_fresh(s):
                return self.result(name, False, 'no EXEC on the terminal line')
            s.settle(2)
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'JOB \d+ ON TTY', 60):
                return self.result(name, False, 'no login on %s' % src.name)
            s.settle(2)
            for attempt in range(2):
                s.send('TELNET\r')
                s.expect(r'#', 30)
                s.settle(1)
                s.send('CONNECT %s\r' % dst.octal)
                m = s.expect(r'is complete|incomplete|rejecting|disconnected|can.t be opened', 180)
                if m and m.group(0).lower() == 'is complete':
                    break
                s.settle(2)
                s.send(b'\x03')
                s.expect(r'@', 20)
                time.sleep(15)
                s.settle(1)
            else:
                return self.result(name, False, 'no connection')
            why = self.waits_login(s)
            s.settle(3)
            s.send(b'\x1a')
            s.expect(r'#', 20)
            s.send('DISCONNECT\r')
            s.settle(3)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def t_tenex_telnet_its(self, src, dst):
        """On a TENEX's terminal line: TELNET to an ITS by name, log in, out."""
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.tty(src, name)
        why = None
        try:
            s.settle(1)
            if not self.tenex_fresh(s):
                return self.result(name, False, 'no EXEC on the terminal line')
            s.settle(2)
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'JOB \d+ ON TTY', 60):
                return self.result(name, False, 'no login on %s' % src.name)
            s.settle(2)
            for attempt in range(3):
                s.send('TELNET\r')
                s.expect(r'#', 30)
                s.settle(1)
                s.send(dst.name + '\r')
                m = s.expect(r'is complete|incomplete|rejecting|disconnected', 180)
                if m and m.group(0).lower() == 'is complete':
                    break
                s.settle(2)
                s.send(b'\x03')
                s.expect(r'@', 20)
                time.sleep(15)
                s.settle(1)
            else:
                return self.result(name, False, 'no connection')
            why = self.its_login(s)
            s.settle(3)
            s.send(b'\x1a')            # TENEX TELNET's escape
            s.expect(r'#', 20)
            s.send('DISCONNECT\r')
            s.settle(3)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def t_its_telnet(self, src, dst, socket=None):
        """On an ITS's console: :NCPTN to DST by number (SOCKET 1 = old
        Telnet; default 27, new), log in, a command, log out, quit TELNET.
        Needs the patched SYS;TS TELNET (cages/its: arpa install)."""
        name = 'its-telnet-%s-%s%s' % (src.id, dst.id, '-old' if socket == 1 else '')
        s = ConsoleSession(self.net, src, self.log(name))
        why = None
        try:
            for attempt in range(2):
                s.send(b'\x1a')                   # a DDT on the console
                if s.expect(r'\*|Fair share|DDT', 20):
                    break
                # a TELNET that an earlier check left there: quit it, log out
                s.send(b'\x1e')
                if s.expect(r'TELNET>', 10):
                    s.send('QY')
                    s.expect(r':KILL', 20)
                s.settle(2)
                s.send(':LOGOUT\r')
                s.expect(r'Free|LOGOUT', 30)
                s.settle(3)
            else:
                return self.result(name, False, 'no DDT on the console of %s' % src.name)
            s.settle(3)
            s.send(':LOGIN ARPA\r')
            s.settle(3)
            arg = ('%o,' % socket if socket else '') + dst.octal
            s.send(':NCPTN %s\r' % arg)
            if not s.expect(r' Open', 120):
                why = 'no connection'
            elif dst.get('cage') == 'its':
                why = self.its_login(s)
            elif dst.get('cage') == 'multics':
                why = self.multics_visit(s, dst)
            elif dst.get('cage') == 'tops-20':
                if not s.expect(r'TOPS-20AN', 120):
                    why = 'no herald'
                else:
                    s.settle(2)
                    s.send('LOGIN GUEST SECRET\r')
                    why = None if s.expect(r'Job \d+ on TTY', 60) else 'no login'
                    s.settle(2)
                    s.send('LOGOUT\r')
                    why = why or (None if s.expect(r'Killed Job', 60) else 'no logout')
            else:
                why = self.tenex_login(s, r'TENEX 1\.\d+')
            if why == 'no herald' or (why or '').startswith('no herald'):
                why += ' (output not shown: is SYS;TS TELNET of %s patched? arpa install %s)' % (src.name, src.id)
            # leave TELNET: the foreign host may have closed (TELNET then
            # goes back to DDT by itself), else its command character ^^, Q, Y
            s.settle(5)
            if not s.expect(r':KILL', 10):
                s.send(b'\x1e')
                if s.expect(r'TELNET>', 10):
                    s.send('Q')
                    s.send('Y')
                    s.expect(r':KILL', 20)
                else:
                    s.send(b'\x07')                # (DDT: forget the ^^)
            s.settle(2)
            s.send(':LOGOUT\r')
            s.expect(r'Free|LOGOUT', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def tty(self, node, name):
        """A terminal line of NODE, wherever it runs (its machine's address)."""
        return Tcp(self.net.cage(node).tty(node), self.log(name), self.net.addr(self.net.here, node.machine))

    def t_tenex_telnet_t20(self, src, dst):
        """On a TENEX's terminal line: TELNET to a TOPS-20, log in and out."""
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.tty(src, name)
        why = None
        try:
            s.settle(1)
            if not self.tenex_fresh(s):
                return self.result(name, False, 'no EXEC on the terminal line')
            s.settle(2)
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'JOB \d+ ON TTY', 60):
                return self.result(name, False, 'no login on %s' % src.name)
            s.settle(2)
            for attempt in range(4):
                s.send('TELNET\r')
                s.expect(r'#', 30)
                s.settle(1)
                s.send(dst.name + '\r')
                m = s.expect(r'is complete|incomplete|rejecting|disconnected', 180)
                if m and 'complete' == m.group(0).lower()[-8:] and 'incomplete' not in m.group(0).lower():
                    break
                s.settle(2)
                s.send(b'\x03')
                s.expect(r'@', 20)
                time.sleep(15)
                s.settle(1)
            else:
                return self.result(name, False, 'no connection')
            if not s.expect(r'TOPS-20AN', 60):
                why = 'no TOPS-20 herald'
            else:
                s.settle(2)
                s.send('LOGIN GUEST SECRET\r')
                if not s.expect(r'Job \d+ on TTY', 60):
                    why = 'no login on %s' % dst.name
                else:
                    s.settle(2)
                    s.send('LOGOUT\r')
                    if not s.expect(r'Killed Job', 60):
                        why = 'no logout on %s' % dst.name
            s.settle(5)
            s.send(b'\x1a')
            s.expect(r'#', 20)
            s.send('DISCONNECT\r')
            s.settle(3)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def t_tenex_telnet_tenex(self, src, dst, dstname=None):
        """On a TENEX's terminal line: User Telnet (old protocol) to another
        TENEX, log in there (GUEST, SYSTAT), log out, back.  dstname: the
        name in src's host table (UTAH-10's 1.28 knows BBN-TENEX as BBNC)."""
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.tty(src, name)
        why = None
        try:
            s.settle(1)
            if not self.tenex_fresh(s):
                return self.result(name, False, 'no EXEC on the terminal line')
            s.settle(2)
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'JOB \d+ ON TTY', 60):
                return self.result(name, False, 'no login on %s' % src.name)
            s.settle(2)
            for attempt in range(4):
                s.send('TELNET\r')
                s.expect(r'#', 30)
                s.settle(1)
                s.send('CONNECT ' + (dstname or dst.name) + '\r')
                m = s.expect(r'is complete|incomplete|rejecting|disconnected|TENEX|Tenex|Abnormal', 180)
                if m and ('complete' == m.group(0).lower()[-8:] or 'tenex' in m.group(0).lower()) \
                        and 'incomplete' not in m.group(0).lower():
                    break
                s.settle(2)
                s.send(b'\x03')
                s.expect(r'@', 20)
                time.sleep(15)
                s.settle(1)
            else:
                return self.result(name, False, 'no connection')
            why = self.tenex_login(s, r'TENEX|Tenex|\n@')
            s.settle(5)
            s.send(b'\x1a')
            s.expect(r'#', 20)
            s.send('DISCONNECT\r')
            s.settle(3)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def t_t20_telnet_tenex(self, src, dst):
        """On a TOPS-20's terminal line: TELNET to a TENEX."""
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.tty(src, name)
        why = None
        try:
            s.settle(1)
            s.send('\r')
            if not s.expect(r'TOPS-20AN[^\n]*\n@|\n@', 30):
                return self.result(name, False, 'no TOPS-20 herald on the terminal line')
            s.settle(2)
            s.send('LOGIN GUEST SECRET\r')
            if not s.expect(r'Job \d+ on TTY', 60):
                return self.result(name, False, 'no login on %s' % src.name)
            s.settle(2)
            for attempt in range(4):
                s.send('TELNET\r')
                s.expect(r'User Telnet', 30)
                s.settle(1)
                s.send(dst.name + '\r')
                m = s.expect(r'is complete|rejecting|disconnected|Can.t connect|refused', 180)
                if m and 'complete' in m.group(0):
                    break
                s.settle(2)
                s.send('QUIT\r')
                s.expect(r'@', 20)
                time.sleep(15)
                s.settle(1)
            else:
                return self.result(name, False, 'no connection')
            why = self.tenex_login(s, r'TENEX|Tenex')
            s.settle(5)
            s.send(b'\x1a')
            s.expect(r'#', 20)
            s.send('DISCONNECT\r')
            s.settle(3)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'Killed Job', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def t_elf_telnet(self, elf, dst):
        name = 'telnet-%s-%s' % (elf.id, dst.id)
        s = ConsoleSession(self.net, elf, self.log(name))
        why = None
        try:
            s.send('\r')
            s.settle(2)
            if not self.elf_connect(s, dst):
                return self.result(name, False, 'no connection')
            # RETURN alone ends a line: ELF follows a CR typed while connected
            # with an LF (old TELNET's CR LF, cages/elf/elf-src.diff edit 3)
            if not s.expect(r'TENEX|Tenex', 60):
                why = 'no herald'
            else:
                s.settle(3)
                s.send('\r')
                s.settle(2)
                s.send('LOGIN GUEST SECRET 1\r')
                if not s.expect(r'JOB \d+ ON TTY', 60):
                    why = 'no login'
                else:
                    s.settle(2)
                    s.send('SYSTAT\r')
                    if not s.expect(r'LOAD AV', 60):
                        why = 'no SYSTAT'
                    s.settle(2)
                    s.send('LOGOUT\r')
                    if not s.expect(r'KILLED JOB|LOGOUT JOB', 60):
                        why = why or 'no logout'
            s.settle(3)
            s.send(b'\0')               # ELF's escape back to its "#"
            s.settle(2)
            s.send('CL\r')
            s.expect(r'CONNECTION CLOSED', 30)
        finally:
            s.close()
        self.result(name, not why, why)

    def elf_connect(self, s, dst, socket=None):
        """CONNECT TO a host from ELF's "#" (retried: the first RTS after the
        other host's NCP was (re)started is lost to its RST, cages/elf/README.md)"""
        for attempt in range(4):
            s.send('CO')
            s.send(' ')
            s.send(dst.name + (' %d' % socket if socket else '') + '\r')
            m = s.expect(r'CONNECTION (COMPLETED|FAILED[^\r\n]*)', 150)
            if m and 'COMPLETED' in m.group(0):
                return True
            s.settle(10)
        return False

    def elf_close(self, s):
        s.settle(3)
        s.send(b'\0')               # ELF's escape back to its "#"
        s.settle(2)
        s.send('CL\r')
        s.expect(r'CONNECTION CLOSED', 30)

    def t_elf_telnet_other(self, elf, dst, login, check, logout):
        """ELF's user TELNET (old protocol, socket 1) to a TOPS-20 or an ITS:
        RETURN alone ends a line (elf-src.diff edit 3)."""
        name = 'telnet-%s-%s' % (elf.id, dst.id)
        s = ConsoleSession(self.net, elf, self.log(name))
        why = None
        try:
            s.send('\r')
            s.settle(2)
            if not self.elf_connect(s, dst):
                return self.result(name, False, 'no connection')
            s.settle(8)
            s.send(login + '\r')
            s.settle(6)
            s.send(check[0] + '\r')
            if not s.expect(check[1], 60):
                why = 'no answer to %s' % check[0]
            s.settle(2)
            s.send(logout[0] + '\r')
            if not s.expect(logout[1], 60):
                why = why or 'no logout'
            self.elf_close(s)
        finally:
            s.close()
        self.result(name, not why, why)

    def t_elf_echo_linux(self, elf):
        """ELF connects to the Linux host's NCP echo server (ncp-echo -s,
        socket 7): a line typed comes back."""
        name = 'echo-%s-%s' % (elf.id, self.linux.id)
        c = self.net.cage(self.linux)
        log = open(self.log(name) + '.server', 'w')
        srv = subprocess.Popen([os.path.join(c.tree(), 'apps', 'ncp-echo'), '-s'], stdout=log, stderr=log,
                               env=dict(os.environ, NCP=c.socket(self.linux)))
        s = ConsoleSession(self.net, elf, self.log(name))
        why = None
        token = 'ELF ECHO %d' % (int(time.time()) % 100000)
        try:
            time.sleep(3)               # (ncp-echo listening before ELF asks)
            s.send('\r')
            s.settle(2)
            if not self.elf_connect(s, self.linux, 7):
                return self.result(name, False, 'no connection')
            s.settle(2)
            s.send(token + '\r')
            if not s.expect(re.escape(token), 30):
                why = 'nothing came back'
            self.elf_close(s)
        finally:
            s.close()
            if srv.poll() is None:
                srv.terminate()
            srv.wait()
            log.close()
        self.result(name, not why, why)

    def t_linux_ftp(self, dst, user, passwd, acct=None):
        name = 'linux-ftp-' + dst.id
        if not self.linux:
            return self.result(name, False, 'no Linux host')
        d = os.path.join(self.out, 'ftp-' + dst.id)
        os.makedirs(d, exist_ok=True)
        token = 'ARPANET-ZOO FTP TEST %d' % int(time.time())
        open(os.path.join(d, 'up.txt'), 'w').write(token + '\nSECOND LINE\n')
        for f in ('back.txt',):
            if os.path.exists(os.path.join(d, f)):
                os.unlink(os.path.join(d, f))
        cmds = 'login %s %s%s\nput up.txt ZOOTEST.TXT\nget ZOOTEST.TXT back.txt\ndir\nbye\n' % (
            user, passwd, ' ' + acct if acct else '')
        c = self.net.cage(self.linux)
        argv = c.client(self.linux, 'ncp-ftp', dst, ['-t', '120'])
        r = subprocess.run(argv, input=cmds, cwd=d, capture_output=True, text=True, timeout=600,
                           env=dict(os.environ, NCP=c.socket(self.linux)))
        open(self.log(name), 'w').write(cmds + '----\n' + r.stdout + r.stderr)
        back = open(os.path.join(d, 'back.txt')).read() if os.path.exists(os.path.join(d, 'back.txt')) else ''
        ok = token in back and 'ZOOTEST' in r.stdout.upper()
        self.result(name, ok, '' if ok else 'file did not come back (%s)' % self.log(name))

    def t_linux_ftp_its(self, dst):
        """FTP from Linux to an ITS (its FTP server, patched by cages/its):
        a text file (TYPE A) and 36-bit words (TYPE I, BYTE 36, an odd
        number of them, with every bit pattern of a word's last octet) put
        into .TEMP.; and fetched back, compared; then deleted."""
        name = 'linux-ftp-' + dst.id
        if not self.linux:
            return self.result(name, False, 'no Linux host')
        d = os.path.join(self.out, 'ftp-' + dst.id)
        os.makedirs(d, exist_ok=True)
        token = 'ARPANET-ZOO FTP TEST %d' % int(time.time())
        text = token + '\nSECOND LINE\twith a tab\f\nTHIRD\n'
        open(os.path.join(d, 'up.txt'), 'w').write(text)
        words = [(k * 0o1234567 + (k << 27)) & 0o777777777777 for k in range(301)]
        net = bytearray()
        for k in range(0, len(words) - 1, 2):
            net += ((words[k] << 36) | words[k + 1]).to_bytes(9, 'big')
        net += (words[-1] << 4).to_bytes(5, 'big')
        open(os.path.join(d, 'up.bin'), 'wb').write(net)
        for f in ('back.txt', 'back.bin'):
            if os.path.exists(os.path.join(d, f)):
                os.unlink(os.path.join(d, f))
        cmds = ('user ARPA\ncwd .TEMP.\nput up.txt "ZOOTST TXT"\nget "ZOOTST TXT" back.txt\n'
                'type i\nbyte 36\nput up.bin "ZOOTST BIN"\nget "ZOOTST BIN" back.bin\n'
                'delete "ZOOTST TXT"\ndelete "ZOOTST BIN"\nbye\n')
        c = self.net.cage(self.linux)
        argv = c.client(self.linux, 'ncp-ftp', dst, ['-t', '120'])
        r = subprocess.run(argv, input=cmds, cwd=d, capture_output=True, text=True, timeout=600,
                           env=dict(os.environ, NCP=c.socket(self.linux)))
        open(self.log(name), 'w').write(cmds + '----\n' + r.stdout + r.stderr)
        rd = lambda f: open(os.path.join(d, f), 'rb').read() if os.path.exists(os.path.join(d, f)) else b''
        why = []
        # (ITS pads a text file to a whole word with ^C: they come back)
        if rd('back.txt').rstrip(b'\003') != text.encode():
            why.append('the text did not come back as it went')
        if rd('back.bin') != bytes(net):
            why.append('the words did not come back as they went')
        self.result(name, not why, '; '.join(why) + ' (%s)' % self.log(name) if why else '')

    def t_linux_ftp_tenex(self, dst):
        """FTP from Linux to a TENEX (FTPSRV 1.43) as GUEST: a text file (TYPE
        A) and 36-bit words (TYPE I, BYTE 36, an odd number of them, with
        every bit pattern of a word's last octet) put, fetched back,
        compared; then deleted."""
        name = 'linux-ftp-' + dst.id
        if not self.linux:
            return self.result(name, False, 'no Linux host')
        d = os.path.join(self.out, 'ftp-' + dst.id)
        os.makedirs(d, exist_ok=True)
        token = 'ARPANET-ZOO FTP TEST %d' % int(time.time())
        text = token + '\nSECOND LINE\twith a tab\f\nTHIRD\n'
        open(os.path.join(d, 'up.txt'), 'w').write(text)
        words = [(k * 0o1234567 + (k << 27)) & 0o777777777777 for k in range(301)]
        net = bytearray()
        for k in range(0, len(words) - 1, 2):
            net += ((words[k] << 36) | words[k + 1]).to_bytes(9, 'big')
        net += (words[-1] << 4).to_bytes(5, 'big')
        open(os.path.join(d, 'up.bin'), 'wb').write(net)
        for f in ('back.txt', 'back.bin'):
            if os.path.exists(os.path.join(d, f)):
                os.unlink(os.path.join(d, f))
        cmds = ('login GUEST SECRET 1\nput up.txt ZOOTST.TXT\nget ZOOTST.TXT back.txt\n'
                'type i\nbyte 36\nput up.bin ZOOTST.BIN\nget ZOOTST.BIN back.bin\n'
                'delete ZOOTST.TXT\ndelete ZOOTST.BIN\nbye\n')
        c = self.net.cage(self.linux)
        argv = c.client(self.linux, 'ncp-ftp', dst, ['-t', '120'])
        r = subprocess.run(argv, input=cmds, cwd=d, capture_output=True, text=True, timeout=600,
                           env=dict(os.environ, NCP=c.socket(self.linux)))
        open(self.log(name), 'w').write(cmds + '----\n' + r.stdout + r.stderr)
        rd = lambda f: open(os.path.join(d, f), 'rb').read() if os.path.exists(os.path.join(d, f)) else b''
        why = []
        if rd('back.txt') != text.encode():
            why.append('the text did not come back as it went')
        if rd('back.bin') != bytes(net):
            why.append('the words did not come back as they went')
        self.result(name, not why, '; '.join(why) + ' (%s)' % self.log(name) if why else '')

    def linux_ftp(self, dst, cmds, d, name):
        """ncp-ftp from the Linux host to DST with CMDS, in directory D; the
        transcript appended to the log NAME."""
        c = self.net.cage(self.linux)
        for attempt in range(4):
            r = subprocess.run(c.client(self.linux, 'ncp-ftp', dst, ['-t', '120']), input=cmds, cwd=d,
                               capture_output=True, text=True, timeout=600,
                               env=dict(os.environ, NCP=c.socket(self.linux)))
            open(self.log(name), 'a').write('\n---- ncp-ftp to %s\n%s----\n%s%s' % (dst.name, cmds, r.stdout, r.stderr))
            # (a TENEX FTP server listens again a moment after a connection ends)
            if 'Open refused' not in r.stdout:
                break
            time.sleep(15)
        return r.stdout

    def t_tenex_ftp(self, src, dst, dstname=None):
        """On a TENEX's terminal line: the user FTP (FTP 1.22) to another
        TENEX's FTP server, as GUEST: a text file made with COPY TTY: sent
        and fetched back; <SUBSYS>UDDT.SAV sent and fetched back as 36-bit
        words (TENEX: TYPE I, BYTE 36) and as pages (PAGED: TYPE X); the
        directory listed.  Then the Linux host fetches every copy from both
        systems (TYPE I, BYTE 36) and compares it with the original word for
        word, and deletes them.  dstname: the name in src's host table
        (UTAH-10's 1.28 knows BBN-TENEX as BBNC)."""
        name = 'ftp-%s-%s' % (src.id, dst.id)
        if not self.linux:
            return self.result(name, False, 'no Linux host')
        token = 'ZOO FTP %s TO %s %d' % (src.name, dst.name, int(time.time()))
        s = self.tty(src, name)
        why = []
        def get(remote, local):
            s.send('GET %s\r' % remote)
            if not s.expect(r'local-file', 30):
                return False
            s.settle(1)
            s.send(local + '\r')
            s.settle(3)
            s.send('\r')               # (confirms the new file)
            return bool(s.expect(r'Transfer completed', 180)) and bool(s.expect(r'\*', 30))
        def send(local, remote):
            s.send('SEND %s\r' % local)
            s.settle(3)
            s.send('\r')               # (confirms the local file)
            if not s.expect(r'remote-file', 30):
                return False
            s.settle(1)
            s.send(remote + '\r')
            return bool(s.expect(r'Transfer completed', 180)) and bool(s.expect(r'\*', 30))
        try:
            s.settle(1)
            if not self.tenex_fresh(s):
                return self.result(name, False, 'no EXEC on the terminal line')
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'JOB \d+ ON TTY', 60):
                return self.result(name, False, 'no login on %s' % src.name)
            s.settle(2)
            s.send('COPY TTY: ZFTPS.TXT\r')
            s.expect(r'New|Old', 20)
            s.settle(1)
            s.send('\r')
            s.settle(2)
            s.send(token + '\rSECOND LINE\r')
            s.send(b'\x1a')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('FTP\r')
            if not s.expect(r'FTP User process', 30):
                return self.result(name, False, 'no FTP on %s' % src.name)
            s.expect(r'\*', 20)
            for attempt in range(3):
                s.send('CONNECT %s\r' % (dstname or dst.name))
                m = s.expect(r'Connection opened|rejecting|disconnected|refused|No ', 180)
                if m and 'opened' in m.group(0):
                    break
                s.expect(r'\*', 20)
                time.sleep(15)
            else:
                return self.result(name, False, 'no connection')
            if not s.expect(r'FTP Server', 60):
                why.append('no greeting')
            s.expect(r'\*', 20)
            s.settle(1)
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'Login completed', 60):
                return self.result(name, False, 'no login on %s' % dst.name)
            s.settle(2)
            steps = [('ASCII', None), ('send', ('ZFTPS.TXT', 'ZFTPT.TXT')), ('get', ('ZFTPT.TXT', 'ZFTPU.TXT')),
                     ('TENEX', None), ('send', ('<SUBSYS>UDDT.SAV', 'ZFTPI.SAV')), ('get', ('ZFTPI.SAV', 'ZFTPJ.SAV')),
                     ('PAGED', None), ('send', ('<SUBSYS>UDDT.SAV', 'ZFTPP.SAV')), ('get', ('ZFTPP.SAV', 'ZFTPQ.SAV'))]
            for what, arg in steps:
                if arg is None:
                    s.send(what + '\r')
                    s.expect(r'\*', 20)
                    s.settle(1)
                elif not (send if what == 'send' else get)(*arg):
                    why.append('%s %s %s did not complete' % (what, arg[0], arg[1]))
                s.settle(1)
            s.send('DIRECTORY\r')
            if s.expect(r'local-file', 30):
                s.settle(1)
                s.send('TTY:\r')
                s.settle(3)
                s.send('\r')
                if not s.expect(r'ZFTPP\.SAV', 60):
                    why.append('the directory did not list the files')
            s.expect(r'\*', 30)
            s.settle(2)
            s.send('BYE\r')
            s.settle(5)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            s.close()
        # the copies, fetched by the Linux host and compared
        d = os.path.join(self.out, name)
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            os.unlink(os.path.join(d, f))
        login = 'login GUEST SECRET 1\n'
        self.linux_ftp(src, login + 'get ZFTPS.TXT s.txt\nget ZFTPU.TXT u.txt\ntype i\nbyte 36\n'
                       'get <SUBSYS>UDDT.SAV orig.sav\nget ZFTPJ.SAV j.sav\nget ZFTPQ.SAV q.sav\n'
                       'delete ZFTPS.TXT\ndelete ZFTPU.TXT\ndelete ZFTPJ.SAV\ndelete ZFTPQ.SAV\nbye\n', d, name)
        self.linux_ftp(dst, login + 'get ZFTPT.TXT t.txt\ntype i\nbyte 36\nget ZFTPI.SAV i.sav\nget ZFTPP.SAV p.sav\n'
                       'delete ZFTPT.TXT\ndelete ZFTPI.SAV\ndelete ZFTPP.SAV\nbye\n', d, name)
        rd = lambda f: open(os.path.join(d, f), 'rb').read() if os.path.exists(os.path.join(d, f)) else None
        text = rd('s.txt')
        if not text or token.encode() not in text:
            why.append('the text file is not on %s' % src.name)
        for f, where in (('t.txt', dst.name), ('u.txt', src.name + ' (back)')):
            if rd(f) != text:
                why.append('the text on %s differs' % where)
        orig = rd('orig.sav')
        if not orig:
            why.append('no <SUBSYS>UDDT.SAV from %s' % src.name)
        for f, where in (('i.sav', dst.name + ', TENEX'), ('j.sav', src.name + ', TENEX back'),
                         ('p.sav', dst.name + ', PAGED'), ('q.sav', src.name + ', PAGED back')):
            b = rd(f)
            if b != orig:
                why.append('the words on %s differ (%s against %s bytes)' % (
                    where, len(b) if b is not None else 'no file', len(orig or b'')))
        self.result(name, not why, '; '.join(why) + ' (%s)' % self.log(name) if why else '')

    def t_tenex_macro(self, dst):
        """tools/tenex-build on a small program (tests/tenex-build/zoo.mac,
        recipe tests/tenex-build/zoo): sent to TENEX by FTP, assembled by
        MACRO 50, loaded by LOADER, saved and run in a TELNET session as
        GUEST; the REL and the SAV fetched back and compared with
        tests/tenex-build/zoo.rel and zoo.sav word for word."""
        name = 'tenex-macro-build'
        d = os.path.join(self.out, 'tenex-build')
        os.makedirs(d, exist_ok=True)
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tenex-build')
        tool = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'tenex-build')
        for f in ('zoo.rel', 'zoo.sav', 'tenex-build.log'):
            if os.path.exists(os.path.join(d, f)):
                os.unlink(os.path.join(d, f))
        r = subprocess.run([tool, '-H', dst.id, '-o', d, os.path.join(here, 'zoo')],
                           capture_output=True, text=True, timeout=900)
        open(self.log(name), 'w').write(r.stdout + r.stderr)
        why = [] if r.returncode == 0 else ['status %d' % r.returncode]
        for f in ('zoo.rel', 'zoo.sav'):
            got = open(os.path.join(d, f), 'rb').read() if os.path.exists(os.path.join(d, f)) else None
            if got is None:
                why.append('no ' + f)
            elif got != open(os.path.join(here, f), 'rb').read():
                why.append(f + ' differs')
        logf = os.path.join(d, 'tenex-build.log')
        if not why and 'HELLO FROM THE ZOO' not in (open(logf).read() if os.path.exists(logf) else ''):
            why.append('ZOO.SAV did not greet')
        self.result(name, not why, '; '.join(why) + ' (%s)' % self.log(name) if why else '')

    def tenex_build(self, name, recipe, dst, timeout=420):
        """tools/tenex-build on tests/tenex-build/RECIPE: -> (the finished process or None on a
        timeout, the output directory)."""
        d = os.path.join(self.out, 'tenex-build-' + recipe)
        os.makedirs(d, exist_ok=True)
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tenex-build')
        tool = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'tenex-build')
        try:
            r = subprocess.run([tool, '-H', dst.id, '-o', d, os.path.join(here, recipe)],
                               capture_output=True, text=True, timeout=timeout)
            open(self.log(name), 'w').write(r.stdout + r.stderr)
        except subprocess.TimeoutExpired as e:
            r = None
            open(self.log(name), 'w').write('[arpa test: tools/tenex-build did not finish in %d s]\n%s' % (
                timeout, (e.stdout or b'').decode('latin-1') if isinstance(e.stdout, bytes) else e.stdout or ''))
        return r, d

    def t_telnet_dont(self, dst):
        """A TENEX program changes its terminal's data mode (SFMOD, as TECO
        and EMACS do for a display): TENEX 1.34 sends IAC DONT BINARY and
        waits for the answer.  ncp-telnet used not to give one: the job hung
        for ever (not even control-C).  tests/tenex-build/termmo.mac sets the
        terminal binary and back in a session of tools/tenex-build; the
        session must go on to the end."""
        name = 'telnet-dont-answer'
        r, d = self.tenex_build(name, 'termmode', dst)
        logf = os.path.join(d, 'tenex-build.log')
        got = open(logf).read() if os.path.exists(logf) else ''
        if r is None:
            why = 'the session hung (no answer to DONT BINARY?)'
        elif r.returncode != 0:
            why = 'status %d' % r.returncode
        elif 'TERMINAL MODES CHANGED AND BACK' not in got:
            why = 'TERMMO.SAV did not finish'
        else:
            why = ''
        self.result(name, not why, '%s (%s)' % (why, self.log(name)) if why else '')

    def t_telnet_return(self, dst):
        """How `arpa telnet` sends Return (the host's telnet_return, or
        --crlf / --crnul): a program in binary mode (tests/tenex-build/keys.mac,
        PBIN) is typed A, Return, B and prints the codes it got: CR NUL (15 0)
        by default on a TENEX, CR LF (15 12) with --crlf.  And a host of the
        other cages keeps CR LF."""
        name = 'telnet-return'
        c = self.net.cage(self.linux)
        why = []
        for h in self.net.hosts:
            if h.active and h.get('cage') in ('its', 'tops-20', 'waits', 'multics') and \
                    '-z' in c.client(self.linux, 'ncp-telnet', h, []):
                why.append('%s gets -z' % h.name)
        if '-z' in c.client(self.linux, 'ncp-telnet', dst, ['-o']) or \
                '-z' in c.client(self.linux, 'ncp-telnet', dst, ['--crlf']):
            why.append('-z with -o or --crlf')
        if '-z' not in c.client(self.linux, 'ncp-telnet', dst, []) or \
                '-z' not in c.client(self.linux, 'ncp-telnet', dst, ['--crnul']):
            why.append('%s does not get -z' % dst.name)
        r, d = self.tenex_build(name, 'keys', dst)
        if r is None or r.returncode != 0:
            why.append('KEYS did not build (%s)' % self.log(name))
        else:
            for opts, want in (([], '0'), (['--crlf'], '12')):
                s = self.ncp('ncp-telnet', dst, self.log(name + ('-crlf' if opts else '')), opts)
                try:
                    e = self.tenex_login_only(s)
                    if e:
                        why.append(e)
                        continue
                    s.send('RUN KEYS.SAV\r')
                    if not s.expect(r'TYPE A, RETURN, B', 30):
                        why.append('KEYS did not start')
                        continue
                    s.settle(1)
                    s.send('A')
                    s.send('\r')
                    s.send('B')
                    m = s.expect(r'CODE 101 CODE 15 CODE (\d+) CODE 102 END', 30)
                    if not m:
                        why.append('no codes with %s' % (opts or 'the default'))
                    elif m.group(1) != want:
                        why.append('%s: the program got code %s, not %s' % (opts or 'default', m.group(1), want))
                    s.settle(1)
                    s.send('LOGOUT\r')
                    s.expect(r'KILLED JOB|LOGOUT JOB', 30)
                finally:
                    time.sleep(2)
                    s.send(b'\x1d')
                    s.close()
        self.result(name, not why, '; '.join(why))

    def t_tenex_stuffed(self, dst):
        """The stuffed userland of System C (tenex-zoo userland/stuffed, the
        default install of BBN-TENEX): <DOC>STUFFED.INDEX names the programs;
        TENEX BASIC compiles and runs a two-line program, RUNOFF10 formats a
        small file (both sent by FTP), DO adds a line to a list; and EMACS,
        over `arpa telnet` itself (the merged ncp-telnet: it answers TENEX's
        DONT BINARY, and Return goes as CR NUL): a file visited, two lines
        typed, saved with ^X ^S, ^X ^Z back to the EXEC, the file typed with
        no extra blank line between the lines."""
        name = 'tenex-stuffed'
        why = []
        d = os.path.join(self.out, 'stuffed-' + dst.id)
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'zoob.bas'), 'w').write('10 PRINT "ZOO BASIC";6*7\n20 END\n')
        open(os.path.join(d, 'zoor.rno'), 'w').write(
            '.PAGE SIZE 20,60\n.CENTER;ZOO RUNOFF\n.SKIP 1\n.PARAGRAPH\n'
            'THESE WORDS ARE FILLED\nBY RUNOFF TEN.\n')
        cmds = ('login GUEST SECRET 1\nput zoob.bas ZOOB.BAS\nput zoor.rno ZOOR.RNO\nbye\n')
        c = self.net.cage(self.linux)
        r = subprocess.run(c.client(self.linux, 'ncp-ftp', dst, ['-t', '120']), input=cmds, cwd=d,
                           capture_output=True, text=True, timeout=600, env=dict(os.environ, NCP=c.socket(self.linux)))
        open(self.log(name + '-ftp'), 'w').write(cmds + '----\n' + r.stdout + r.stderr)
        arpa = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'arpa')
        s = Pty([arpa, 'telnet', dst.id], dict(os.environ, TERM='xterm'), self.log(name))

        def cmd(line, want, t=60, what=None):
            s.send(line + '\r')
            if not s.expect(want, t):
                why.append(what or '%s: no %r' % (line, want))
                return False
            return True

        def exec_prompt(t=30):
            return s.expect(r'\n@\s*$|\n@', t)
        try:
            e = self.tenex_login_only(s)
            if e:
                why.append(e)
                return
            cmd('TYPE <DOC>STUFFED.INDEX', r'EMACS[\s\S]*\n@', 60, '<DOC>STUFFED.INDEX: no EMACS in it')
            idx = s.buf
            for p in ('TBASIC', 'RUNOFF10', 'TECO'):
                if p not in idx:
                    why.append('<DOC>STUFFED.INDEX does not name %s' % p)
            s.settle(1)
            # TENEX BASIC: compile and go
            if cmd('TBASIC', r'\*', 30, 'TBASIC did not start'):
                cmd('ZOOB/G', r'ZOO BASIC\s+42', 60, 'TBASIC: ZOOB/G did not print ZOO BASIC 42')
                s.expect(r'Program halted', 30)
                exec_prompt()
            s.settle(2)
            # RUNOFF 10: a .MEM from the .RNO, typed
            if cmd('RUNOFF10', r'\*', 30, 'RUNOFF10 did not start'):
                cmd('ZOOR.MEM=ZOOR.RNO', r'ZOOR\s+\d+ pages?', 60, 'RUNOFF10 did not format ZOOR.RNO')
                s.expect(r'\*', 10)
                s.send('\003')
                exec_prompt()
                s.settle(2)
                cmd('TYPE ZOOR.MEM', r'ZOO RUNOFF[\s\S]*THESE WORDS ARE FILLED BY RUNOFF TEN\.', 30,
                    'ZOOR.MEM is not the formatted text')
            s.settle(2)
            # DO: a dated line into ZOO.LIST
            s.send('DO\r')
            s.settle(3)
            s.send('ZOO ')
            s.settle(2)
            s.send('feed the tenex\r')
            s.settle(3)
            cmd('TYPE ZOO.LIST', r'\d\d?/\d\d?/\d\d \d\d:\d\d\s+FEED THE TENEX', 30, 'DO: no line in ZOO.LIST')
            s.settle(2)
            # EMACS over arpa telnet, on a new file (the EXEC's DELETE of a file
            # that is not there waits on its "?": a name of this run instead)
            em = 'EMZ%d' % (int(time.time()) % 100000)
            if not cmd('EMACS', r'EMACS Editor, version 133', 90, 'EMACS did not start'):
                return
            s.settle(3)
            s.send('\030\026')                                   # ^X ^V: visit a file
            if not s.expect(r'Visit File', 30):
                why.append('EMACS: no "Visit File" after ^X ^V')
            if not s.expect(r'EMACS  \(Fundamental\)', 30):
                why.append('EMACS: no mode line "EMACS  (Fundamental)"')
            s.send(em + '.TXT\r')
            if not s.expect(r'\(New File\)', 30):
                why.append('EMACS: %s.TXT not visited as a new file' % em)
            s.settle(2)
            s.send('EDITED OVER ARPA TELNET\r')
            s.send('SECOND LINE')
            s.settle(2)
            s.send('\030\023')                                   # ^X ^S: save
            if not s.expect(r'Written: .*%s\.TXT' % em, 30):
                why.append('EMACS: ^X ^S did not write %s.TXT' % em)
            s.settle(2)
            s.send('\030\032')                                   # ^X ^Z: back to the EXEC
            s.settle(3)
            s.send('\r')
            s.settle(1)
            s.send('TYPE %s.TXT\r' % em)
            if not s.expect(r'EDITED OVER ARPA TELNET\r?\nSECOND LINE', 30):
                why.append('%s.TXT is not the two lines as typed (Return as CR LF gives a blank line '
                           'and an indent)' % em if 'EDITED OVER' in s.buf[-600:] else '%s.TXT not typed' % em)
            s.settle(1)
            cmd('DELETE ZOOB.BAS,ZOOR.RNO,ZOOR.MEM,%s.TXT,ZOO.LIST' % em, r'@', 20)
            s.settle(1)
            cmd('EXPUNGE', r'@', 20)
            s.settle(1)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            time.sleep(1)
            s.send(b'\x1d')
            s.close()
            self.result(name, not why, '; '.join(why) + ' (%s)' % self.log(name) if why else '')

    def tenex_login_only(self, s):
        if not s.expect(r'TENEX|Tenex', 240):
            return 'no herald'
        s.settle(2)
        s.send('LOGIN GUEST SECRET 1\r')
        if not s.expect(r'JOB \d+ ON TTY', 60):
            return 'no login'
        s.settle(2)
        return None

    def t_utah10_display(self, target):
        """UTAH-10 with its E&S LDS-1 (profile utah-10-lds1; tenex-zoo
        utah-10/README.md, "The display"): from the Linux host over the
        ARPANET, GUEST runs <SUBSYS>DPTEST.SAV: A (ASNDP), C (ASNDC), G
        (STRDP); after some seconds of frames the scope file has DPTEST's
        square and diagonal (utah-10/demo/scope2png.py); P (STPDP), Q
        (RELDP, RELDC), LOGOUT."""
        name = 'utah-10-display'
        c = self.net.cage(target)
        f = c.scope_file(target)
        s = self.ncp('ncp-telnet', target, self.log(name))
        why = self.tenex_login_only(s)
        steps = (('RUN <SUBSYS>DPTEST.SAV\r', r'COMMANDS: A C G'), ('A', r'ASNDP: PROCESS 0'),
                 ('C', r'ASNDC: CONSOLE 0'), ('G', r'STRDP: STARTED'))
        for k, rx in steps if not why else ():
            s.send(k)
            if not s.expect(rx, 60):
                why = 'no %r after %r' % (rx, k.strip())
                break
            s.settle(1)
        detail = ''
        if not why:
            n0 = Z.fsize(f)
            time.sleep(8)
            m = c.scope2png(target)
            items = m.picture(m.read_tail(f))
            sq, dg = m.is_dptest(items)
            detail = 'square %s, diagonal %s, %d items, the scope file grew by %d bytes in 8 s' % (
                'yes' if sq else 'no', 'yes' if dg else 'no', len(items), Z.fsize(f) - n0)
            if not (sq and dg and Z.fsize(f) > n0):
                why = detail
            for k, rx in (('P', r'STPDP: STOPPED'), ('Q', r'RELDP, RELDC'), ('LOGOUT\r', r'KILLED JOB')):
                s.send(k)
                if not s.expect(rx, 60) and not why:
                    why = 'no %r after %r' % (rx, k.strip())
                s.settle(1)
        time.sleep(2)
        s.send(b'\x1d')            # ^] leaves ncp-telnet
        s.close()
        if not why:
            print('  (%s)' % detail, flush=True)
        self.result(name, not why, why)

    def t_its_midas(self, dst):
        """tools/its-build on a small program (tests/its-build/zoo.mid): sent
        to ITS by FTP, assembled by :MIDAS;73 in a TELNET session, the binary
        fetched back and compared with tests/its-build/zoo.bin word for word."""
        name = 'its-midas-build'
        d = os.path.join(self.out, 'its-build')
        os.makedirs(d, exist_ok=True)
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'its-build')
        tool = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools', 'its-build')
        if os.path.exists(os.path.join(d, 'zoo.bin')):
            os.unlink(os.path.join(d, 'zoo.bin'))
        r = subprocess.run([tool, '-H', dst.id, '-d', 'ZOOTST', '-m', '--with', ':MIDAS;73', '-o', d,
                            os.path.join(here, 'zoo.mid')], capture_output=True, text=True, timeout=900)
        open(self.log(name), 'w').write(r.stdout + r.stderr)
        got = open(os.path.join(d, 'zoo.bin'), 'rb').read() if os.path.exists(os.path.join(d, 'zoo.bin')) else None
        want = open(os.path.join(here, 'zoo.bin'), 'rb').read()
        ok = r.returncode == 0 and got == want
        self.result(name, ok, '' if ok else 'status %d, %s (%s)' % (
            r.returncode, 'no binary' if got is None else 'binary differs' if got != want else 'binary same',
            self.log(name)))

    def t_mail(self, src, dst):
        """SNDMSG on a TENEX's terminal line to GUEST at another TENEX; then
        the mailbox there, fetched with FTP from Linux."""
        name = 'mail-%s-%s' % (src.id, dst.id)
        token = 'ZOO MAIL %d' % int(time.time())
        s = self.tty(src, name)
        why = None
        try:
            s.settle(1)
            self.tenex_fresh(s)
            s.send('LOGIN GUEST SECRET 1\r')
            if not s.expect(r'JOB \d+ ON TTY', 60):
                return self.result(name, False, 'no login')
            s.settle(2)
            for attempt in range(3):
                s.send('SNDMSG\r')
                s.expect(r'To \(\? for help\):', 30)
                s.send('GUEST@%s\r' % dst.name)
                s.expect(r'cc \(\? for help\):', 30)
                s.send('\r')
                s.expect(r'Subject: ', 30)
                s.send('ARPA TEST\r')
                s.expect(r'Message \(\? for help\):', 30)
                s.send('%s.\r\x1a' % token)
                s.expect(r'carriage-return:', 30)
                s.send('\r')
                m = s.expect(r'GUEST at %s -- ([^\r\n]*)[\r\n]' % re.escape(dst.name), 300)
                if m and m.group(1).lower().startswith('ok'):
                    break
                s.settle(20)
            else:
                why = 'SNDMSG did not deliver'
            s.settle(2)
            s.send('LOGOUT\r')
            s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        finally:
            s.close()
        if not why and self.linux:
            d = os.path.join(self.out, 'mail-' + dst.id)
            os.makedirs(d, exist_ok=True)
            c = self.net.cage(self.linux)
            argv = c.client(self.linux, 'ncp-ftp', dst, ['-t', '120'])
            r = subprocess.run(argv, input='login GUEST SECRET 1\nget MESSAGE.TXT message.txt\nbye\n', cwd=d,
                               capture_output=True, text=True, timeout=600,
                               env=dict(os.environ, NCP=c.socket(self.linux)))
            open(self.log(name), 'a').write('\n---- mailbox by FTP\n' + r.stdout + r.stderr)
            mb = open(os.path.join(d, 'message.txt'), errors='replace').read() \
                if os.path.exists(os.path.join(d, 'message.txt')) else ''
            if token not in mb:
                why = 'delivered, but not in <GUEST>MESSAGE.TXT on %s' % dst.name
        self.result(name, not why, why)

    def t_ncc_sees_imps(self, ncc, stop=True):
        """BBN-NCC (cages/ncc): NCC 52 believes every running IMP 1-31 up (its
        log Teletype says "IMP n: UP", its lamp n is lit); one of them stopped
        (one without running hosts whose going leaves the others joined to
        IMP 5; if there is none, only the first part) is declared "IMP n: DN" and its lamp goes out
        (the stop takes NCC 52's timeout, two to three minutes: only when the
        check is asked for by name, arpa test ncc-sees-imps; in a plain arpa
        test only the first part)
        within NCC 52's timeout (three minutes without a report, checked once a
        minute); started again, "IMP n: UP" and the lamp come back."""
        c = self.net.cage(ncc)
        log = open(self.log('ncc-sees-imps'), 'w')

        def say(m):
            log.write('%s %s\n' % (time.strftime('%H:%M:%S'), m))
            log.flush()

        def running(i):
            return i.active and not i.foreign and i.here and Z.Proc(i).alive()
        imps = [i for i in self.net.imps if running(i)]
        want = sorted(i.number for i in imps if i.number <= 31)

        def view():
            return c.view(ncc)

        def wait(pred, secs, what):
            end = time.time() + secs
            while time.time() < end:
                v = view()
                if pred(v):
                    return v
                time.sleep(2)
            say('no %s after %d s: %s' % (what, secs, json.dumps(view())))
            return None
        t0 = time.time()
        v = wait(lambda v: v['panel'] and set(want) <= set(v['up']) and set(want) <= set(v['panel']['imps']), 240,
                 'all of IMP %s up' % want)
        if v is None:
            log.close()
            return self.result('ncc-sees-imps', False, 'NCC 52 does not believe IMP %s up' % ', '.join(
                map(str, sorted(set(want) - set(view()['up'])))))
        say('NCC 52 believes IMP %s up (lamps %s) after %.0f s' % (v['up'], v['panel']['imps'], time.time() - t0))
        # an IMP to stop: not the NCC's, the others still joined to it without it
        nums = {i.number for i in imps}
        adj = {n: set() for n in nums}
        for ln in self.net.lines:
            if ln['a'] in nums and ln['b'] in nums and self.net.line_active(ln):
                adj[ln['a']].add(ln['b'])
                adj[ln['b']].add(ln['a'])

        def joined_without(x):
            seen, todo = {ncc.imp}, [ncc.imp]
            while todo:
                for y in adj[todo.pop()]:
                    if y != x and y not in seen:
                        seen.add(y)
                        todo.append(y)
            return seen == nums - {x}
        hosts_on = lambda n: [h for h in self.net.hosts if h.imp == n and h.active and h.here and Z.Proc(h).alive()]
        # (an IMP with a running host is not stopped: SU-AI, for one, must be rebooted after its IMP was)
        cand = sorted((n for n in want if n != ncc.imp and joined_without(n) and not hosts_on(n)), reverse=True)
        if not stop:
            log.close()
            self.result('ncc-sees-imps', True, '')
            print('     (NCC 52 believes IMP %s up after %.0f s; arpa test ncc-sees-imps also stops one and waits for '
                  'its DN, about 3 minutes)' % (', '.join(map(str, want)), time.time() - t0), flush=True)
            return
        if not cand:
            say('no IMP 1-31 without running hosts whose stop leaves the others joined to IMP %d' % ncc.imp)
            log.close()
            return self.result('ncc-sees-imps', True, 'IMP %s up; no IMP to stop (each one 1-31 has a running '
                                                       'host or joins others to IMP %d)' % (want, ncc.imp))
        x = self.net.impnum[cand[0]]
        say('stopping IMP %d (running hosts on it: %s)' % (x.number, [h.name for h in hosts_on(x.number)] or 'none'))
        mark = len(c.printed(ncc))
        ok, msg = Z.stop_node(self.net, x)
        say('arpa down imp%d: %s' % (x.number, msg))
        t1 = time.time()
        dn = re.compile(r'IMP\s+%d:\s+DN' % x.number)
        v = wait(lambda v: dn.search(c.printed(ncc)[mark:]) and x.number not in v['panel']['imps'], 330,
                 'DN for IMP %d' % x.number)
        t_dn = time.time() - t1
        say('NCC 52: %s after %.0f s; lamps %s' % ('IMP %d DN' % x.number if v else 'nothing', t_dn,
                                                    (view()['panel'] or {}).get('imps')))
        mark2 = len(c.printed(ncc))
        ok2, msg2 = Z.start_node(self.net, x)
        say('arpa up imp%d: %s' % (x.number, msg2))
        t2 = time.time()
        up = re.compile(r'IMP\s+%d:\s+UP' % x.number)
        w = wait(lambda w: up.search(c.printed(ncc)[mark2:]) and x.number in w['panel']['imps'], 180,
                 'UP for IMP %d' % x.number)
        t_up = time.time() - t2
        txt = c.printed(ncc)[mark:]
        say('the log from the stop on:\n' + txt.replace('\x7f', '').replace('\f', '').replace('\r', ''))
        log.close()
        self.result('ncc-sees-imps', bool(v and w),
                    'IMP %d stopped: %s; started again: %s' % (
                        x.number, 'DN after %.0f s' % t_dn if v else 'no DN in %.0f s' % t_dn,
                        'UP after %.0f s' % t_up if w else 'no UP in %.0f s' % t_up))
        if v and w:
            print('     (NCC 52 saw IMP %s up; IMP %d DN %.0f s after its stop, UP %.0f s after its start)' % (
                ', '.join(map(str, want)), x.number, t_dn, t_up), flush=True)

    def t_dummy(self):
        """The cage mechanism with a cage from outside the repository: a
        dummy host as in tests/dummy-overlay.json (but on a free host port of
        an IMP of this machine: a historical network has UTAH-TIP on 4/2),
        started, judged, stopped."""
        ov = dummy_overlay(self.net, os.path.join(self.net.run, 'tmp'))
        if ov is None:
            return self.result('dummy-cage', False, 'no IMP of this machine with a free host port')
        files = self.net.files + [ov]
        net = Z.Net(files)
        n = net.find('dummy')
        ok, why = True, ''
        Z.gen(net, quiet=True)
        st = Z.node_status(net, n)
        if st['state'] != 'down':
            ok, why = False, 'before start: %s' % st['state']
        good, msg = Z.start_node(net, n)
        time.sleep(3)
        st = Z.node_status(net, n)
        if not (good and st['state'] == 'up'):
            ok, why = False, 'after start: %s %s %s' % (msg, st['state'], st['evidence'])
        tbl = open(os.path.join(net.gen, Z.HOSTFILES['tenex'])).read()
        if '%s,DUMMY,' % n.octal not in tbl:
            ok, why = False, 'not in the generated TENEX table'
        stopped, msg = Z.stop_node(net, n)
        st = Z.node_status(net, n)
        if not stopped or st['state'] != 'down':
            ok, why = False, 'stop: %s, %s' % (msg, st['state'])
        Z.gen(self.net, quiet=True)          # the tables without the dummy again
        self.result('dummy-cage', ok, why)


def dummy_overlay(net, work, name='DUMMY', machine=None, extra=()):
    """An overlay (a file in WORK) with the dummy host of
    tests/dummy-overlay.json called NAME, on the first free host port of an
    active IMP of ours (of this machine, unless MACHINE is given: it runs
    there, described in the overlays EXTRA); None when there is none."""
    d = json.load(open(os.path.join(Z.REPO, 'tests', 'dummy-overlay.json')))
    h = dict(d['hosts'][0], name=name, cage=os.path.join(Z.REPO, 'tests', 'dummy-cage'))
    if machine:
        h['machine'] = machine
    os.makedirs(work, exist_ok=True)
    ov = os.path.join(work, '%s.json' % name.lower())
    import contextlib
    import io
    for i in net.imps:
        if not i.active or i.foreign or (machine is None and not i.here):
            continue
        used = {x.index for x in net.hosts if x.imp == i.number}
        for k in [k for k in range(4) if k not in used]:
            h.update(imp=i.number, host=k)
            with open(ov, "w") as f:
                json.dump({"hosts": [h]}, f)
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    x = Z.Net(net.files + list(extra) + [ov])
                    Z.host34(x, x.impnum[i.number])     # (an IMP serves 5 modems + 2 hosts, 4 + 3 or 3 + 4)
                return ov
            except SystemExit:
                continue
    return None


def net_cage_media(net, node):
    return net.cage(node).media(node)


def up_anywhere(net, node, args):
    """(usable, why not): NODE installed and up, here or on its machine (its
    agent judges it there)."""
    if node.here:
        if not net.cage(node).installed(node):
            return False, 'not installed: ' + net.cage(node).not_installed(node)
        return bool(Z.Proc(node).alive() or '--list' in args), 'not up'
    if '--list' in args:
        return True, ''
    st, err = R.remote_status(net, node.machine, [node])
    s = st[node.id]
    if s.get('installed') is False:
        return False, 'not installed on %s' % node.machine
    return s['state'] == 'up', '%s on %s' % (s['state'], node.machine)


def main(net, args):
    deadline, args = deadline_arg(args)
    out = os.path.join(net.run, 'test')
    os.makedirs(out, exist_ok=True)
    t = Test(net, out)
    H = {h.id: h for h in net.hosts if h.active}
    def h(i):
        return H.get(i)
    checks = [('routes', t.t_routes), ('status', t.t_status)]
    its = [x for x in H.values() if x.get('cage') == 'its' and net.cage(x).installed(x)]
    for n in ('bbn-tenex', 'sri-ai', 'utah-20', 'utah-10'):
        if h(n):
            checks.append(('linux-telnet-' + n, lambda n=n: t.t_linux_telnet(h(n))))
    # UTAH-10 (TENEX 1.28, cages/tenex128; profile utah-10): TELNET both ways
    # with BBN-TENEX, which its 1971-style host table calls BBNC
    if h('utah-10') and h('bbn-tenex'):
        checks.append(('telnet-utah-10-bbn-tenex',
                       lambda: t.t_tenex_telnet_tenex(h('utah-10'), h('bbn-tenex'), 'BBNC')))
        checks.append(('telnet-bbn-tenex-utah-10',
                       lambda: t.t_tenex_telnet_tenex(h('bbn-tenex'), h('utah-10'))))
    # SU-AI (cages/waits, on by default) when it is installed and up; else said why not
    wx = []
    for x in H.values():
        if x.get('cage') == 'waits':
            ok, why = up_anywhere(net, x, args)
            if ok:
                wx.append(x)
            elif '--list' not in args:
                print('(no SU-AI checks: %s is %s)' % (x.name, why))
    for x in wx:
        checks.append(('linux-telnet-' + x.id, lambda x=x: t.t_linux_telnet(x)))
        if h('bbn-tenex'):
            checks.append(('telnet-bbn-tenex-' + x.id, lambda x=x: t.t_tenex_telnet_waits(h('bbn-tenex'), x)))
    if h('bbn-tenex') and h('utah-20'):
        checks.append(('telnet-bbn-tenex-utah-20', lambda: t.t_tenex_telnet_t20(h('bbn-tenex'), h('utah-20'))))
        checks.append(('telnet-utah-20-bbn-tenex', lambda: t.t_t20_telnet_tenex(h('utah-20'), h('bbn-tenex'))))
    for x in its:
        checks.append(('linux-telnet-' + x.id, lambda x=x: t.t_linux_telnet(x)))
    if its:
        if h('bbn-tenex'):
            checks.append(('telnet-bbn-tenex-' + its[-1].id, lambda: t.t_tenex_telnet_its(h('bbn-tenex'), its[-1])))
            checks.append(('its-telnet-%s-bbn-tenex' % its[0].id, lambda: t.t_its_telnet(its[0], h('bbn-tenex'))))
        if len(its) > 1:
            checks.append(('its-telnet-%s-%s' % (its[0].id, its[-1].id), lambda: t.t_its_telnet(its[0], its[-1])))
        if h('utah-20'):
            checks.append(('its-telnet-%s-utah-20-old' % its[-1].id, lambda: t.t_its_telnet(its[-1], h('utah-20'), 1)))
    # MIT-MULTICS (cages/multics, on by default) when it is installed and up; else said why not
    # (its checks read the front end's files: on the control machine only)
    mx = []
    for x in H.values():
        if x.get('cage') == 'multics':
            ok, why = up_anywhere(net, x, args) if x.here else (False, 'on machine %s (its checks need it on '
                                                                     'the control machine)' % x.machine)
            if ok:
                mx.append(x)
            elif '--list' not in args:
                print('(no MIT-MULTICS checks: %s is %s)' % (x.name, why))
    for x in mx:
        checks.append(('linux-telnet-' + x.id, lambda x=x: t.t_linux_telnet(x)))
        checks.append(('multics-two-visitors', lambda x=x: t.t_multics_two(x)))
        checks.append(('multics-vanished-client', lambda x=x: t.t_multics_vanished(x)))
        checks.append(('multics-not-sysadmin', lambda x=x: t.t_multics_closed(x)))
        if h('bbn-tenex'):
            checks.append(('telnet-bbn-tenex-' + x.id, lambda x=x: t.t_tenex_telnet_multics(h('bbn-tenex'), x)))
        if its:
            checks.append(('its-telnet-%s-%s' % (its[0].id, x.id), lambda x=x: t.t_its_telnet(its[0], x)))
    # BBN-NCC (cages/ncc, on by default) when it runs here
    for x in H.values():
        if x.get('cage') == 'ncc':
            ok, why = up_anywhere(net, x, args) if x.here else (False, 'on machine %s' % x.machine)
            if ok:
                checks.append(('ncc-sees-imps', lambda x=x: t.t_ncc_sees_imps(x, 'ncc-sees-imps' in args)))
            elif '--list' not in args:
                print('(no BBN-NCC check: %s is %s)' % (x.name, why))
    # ELF (in the historical networks ISI-SPEECH11, elf an alias)
    elf = h('elf') or next((x for x in H.values() if x.get('cage') == 'elf'), None)
    if elf and h('bbn-tenex'):
        checks.append(('telnet-%s-bbn-tenex' % elf.id, lambda: t.t_elf_telnet(elf, h('bbn-tenex'))))
    if elf and t.linux and t.linux.here:
        checks.append(('echo-%s-%s' % (elf.id, t.linux.id), lambda: t.t_elf_echo_linux(elf)))
    if elf and h('utah-20'):
        checks.append(('telnet-%s-utah-20' % elf.id, lambda: t.t_elf_telnet_other(
            elf, h('utah-20'), 'LOGIN GUEST SECRET', ('SYSTAT', r'Load av'), ('LOGOUT', r'Killed Job'))))
    if elf and its:
        checks.append(('telnet-%s-%s' % (elf.id, its[0].id), lambda: t.t_elf_telnet_other(
            elf, its[0], ':LOGIN ELF', (':USERS', r'ELF'), (':LOGOUT', r'Console \d+ Free'))))
    if its and t.linux and t.linux.here:
        checks.append(('linux-ftp-' + its[0].id, lambda: t.t_linux_ftp_its(its[0])))
        checks.append(('its-midas-build', lambda: t.t_its_midas(its[0])))
    if h('utah-20'):
        checks.append(('linux-ftp-utah-20', lambda: t.t_linux_ftp(h('utah-20'), 'GUEST', 'SECRET')))
    if h('sri-ai'):
        checks.append(('linux-ftp-sri-ai', lambda: t.t_linux_ftp(h('sri-ai'), 'GUEST', 'SECRET', '1')))
    if h('utah-10') and t.linux and t.linux.here:
        checks.append(('linux-ftp-utah-10', lambda: t.t_linux_ftp_tenex(h('utah-10'))))
        # with its display (profile utah-10-lds1): DPTEST over the net draws on the LDS-1
        if h('utah-10').here and net.cage(h('utah-10')).image_variant(h('utah-10')) == 'lds1':
            checks.append(('utah-10-display', lambda: t.t_utah10_display(h('utah-10'))))
        if h('bbn-tenex'):
            checks.append(('ftp-utah-10-bbn-tenex', lambda: t.t_tenex_ftp(h('utah-10'), h('bbn-tenex'), 'BBNC')))
            checks.append(('ftp-bbn-tenex-utah-10', lambda: t.t_tenex_ftp(h('bbn-tenex'), h('utah-10'))))
            checks.append(('mail-bbn-tenex-utah-10', lambda: t.t_mail(h('bbn-tenex'), h('utah-10'))))
    if h('bbn-tenex') and t.linux and t.linux.here:
        checks.append(('linux-ftp-bbn-tenex', lambda: t.t_linux_ftp_tenex(h('bbn-tenex'))))
        checks.append(('tenex-macro-build', lambda: t.t_tenex_macro(h('bbn-tenex'))))
        checks.append(('telnet-dont-answer', lambda: t.t_telnet_dont(h('bbn-tenex'))))
        checks.append(('telnet-return', lambda: t.t_telnet_return(h('bbn-tenex'))))
        bt = h('bbn-tenex')
        # (on another machine: the packs here are the ones arpa deploy copied there)
        if net.cage(bt).has_stuffed(bt):
            checks.append(('tenex-stuffed', lambda: t.t_tenex_stuffed(h('bbn-tenex'))))
        elif '--list' not in args:
            print('(no tenex-stuffed check: BBN-TENEX has the plain userland (settings.tenex.stuffed '
                  'false, or installed before; arpa status says)')
    if h('bbn-tenex') and h('sri-ai'):
        checks.append(('mail-bbn-tenex-sri-ai', lambda: t.t_mail(h('bbn-tenex'), h('sri-ai'))))
    # Unix V6 (cages/v6): tests/v6test.py
    import v6test
    checks += v6test.checks(t, H, its, ConsoleSession, args)
    checks.append(('dummy-cage', t.t_dummy))
    if '--list' in args:
        for c, _ in checks:
            print(c)
        return 0
    want = [a for a in args if not a.startswith('-')]
    t0 = time.time()
    run_checks(t, checks, want, deadline)
    n_ok = sum(1 for _, ok in t.results if ok)
    print('%d/%d PASS in %d s; transcripts in %s' % (n_ok, len(t.results), time.time() - t0, out))
    return 0 if n_ok == len(t.results) else 1
