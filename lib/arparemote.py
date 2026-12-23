"""arparemote: the control machine's side of the other machines (doc/design.md,
Machines).

Every remote operation is the same `arpa` on the other machine, run over ssh
as `arpa _agent REQUEST`: REQUEST (base64 JSON, an argument, so that stdin and
a terminal stay free) carries the network description as the control has it
(the files' contents), the machine's name and the arpa command to run there.
The agent writes the description into its runtime directory, sets
ARPA_MACHINE, ARPA_NETWORK and ARPA_RUN and becomes `arpa COMMAND`, so the
remote side judges and acts on its own nodes with the same code as a single
machine, and never on a stale description.

ssh is the only trust between machines: BatchMode (no passwords, no
questions), short ConnectTimeout, one master connection per machine
(ControlMaster, socket in the control's runtime directory, never ~/.ssh), and
a timeout on every call.  A machine that does not answer makes its nodes
'unreachable'; nothing waits longer than the call's timeout.
"""

import base64
import json
import os
import select
import shlex
import subprocess
import sys
import threading
import time

import arpazoo as Z

CONNECT_TIMEOUT = 5


class Unreachable(Exception):
    pass


# {ssh destination: True|False}: whether the machine has rsync (else tar and python over ssh)
HAS_RSYNC = {}

# the other machine's side of sync_logs without rsync: SPEC (argv[1], JSON) is
# {"base", "ids", "have": {path: [size, mtime]}}; prints JSON {path: [offset,
# base64, mtime]} for what changed: a log from the size we have on (logs only
# grow; a shorter one is sent whole), status and pid whole.  The mtimes go
# along (like rsync -a): the status file's age and the pid file's are judged
# by them.
LOGS_PY = r'''
import base64, json, os, sys
spec = json.loads(sys.argv[1])
out = {}
for i in spec["ids"]:
    d = os.path.join(spec["base"], i)
    for top, dirs, files in os.walk(d):
        for f in files:
            if not (f.endswith(".log") or f in ("status", "pid")):
                continue
            p = os.path.join(top, f)
            rel = os.path.relpath(p, spec["base"])
            try:
                st = os.stat(p)
                have = spec["have"].get(rel)
                if have is not None and have[0] == st.st_size and abs(have[1] - st.st_mtime) < 0.001:
                    continue
                off = have[0] if f.endswith(".log") and have is not None and have[0] <= st.st_size else 0
                with open(p, "rb") as fh:
                    fh.seek(off)
                    data = fh.read(max(0, st.st_size - off))
            except OSError:
                continue
            out[rel] = [off, base64.b64encode(data).decode(), st.st_mtime]
print(json.dumps(out))
'''


def control_tz():
    """The control machine's time zone (TZ, else the name /etc/localtime
    links to): the remote machines stamp their logs in it, so that arpa log
    and the web page merge them in order."""
    if os.environ.get('TZ'):
        return os.environ['TZ']
    p = os.path.realpath('/etc/localtime')
    return p.split('/zoneinfo/', 1)[1] if '/zoneinfo/' in p else None


# the last thing known of each remote machine: {name: {'ok', 'time', 'error', 'took'}}
SEEN = {}
SEEN_LOCK = threading.Lock()


def seen(m, ok, error=None, took=None):
    with SEEN_LOCK:
        SEEN[m] = {'ok': ok, 'time': time.time(), 'error': error, 'took': took}


class Remote:
    def __init__(self, net, machine):
        self.net = net
        self.m = machine if isinstance(machine, Z.Machine) else net.machines[machine]
        if self.m is net.here:
            raise ValueError('%s is this machine' % self.m)

    # -- ssh
    def control_path(self):
        d = os.path.join(self.net.run, 'ssh')
        os.makedirs(d, mode=0o700, exist_ok=True)
        # per destination (%C: a hash of it): a changed ssh target gets its own master
        return os.path.join(d, '%C')

    def ssh_opts(self):
        o = ['-o', 'BatchMode=yes', '-o', 'ConnectTimeout=%d' % CONNECT_TIMEOUT,
             '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=2',
             '-o', 'ControlMaster=auto', '-o', 'ControlPath=' + self.control_path(),
             '-o', 'ControlPersist=600']
        extra = self.m.cfg.get('ssh_options') or []
        return o + list(extra)

    def ssh_argv(self, remote_cmd, tty=False):
        return ['ssh'] + self.ssh_opts() + (['-t'] if tty else ['-T']) + [self.m.ssh, remote_cmd]

    def rsync_e(self):
        return ' '.join(shlex.quote(x) for x in ['ssh'] + self.ssh_opts())

    @property
    def runtime(self):
        return self.m.runtime or self.net.run

    def repo(self):
        r = self.m.repo
        return r if not r.startswith('~/') else '"$HOME"/' + shlex.quote(r[2:])

    # -- the agent
    def request(self, argv):
        files = []
        for f in self.net.files:
            files.append({'path': f, 'rel': os.path.relpath(f, Z.REPO) if f.startswith(Z.REPO + os.sep) else None,
                          'text': open(f, encoding='utf-8').read()})
        # the foreign segments' exports, too: the remote must see what we see
        for s in self.net.segments.values():
            if not os.path.exists(s['file']):
                continue                        # not received yet: only a warning here, too
            files.append({'path': s['file'], 'rel': None, 'segment': True,
                          'text': open(s['file'], encoding='utf-8').read()})
        r = {'v': 1, 'machine': self.m.name, 'runtime': self.runtime, 'argv': list(argv), 'files': files}
        # what our bridges learned (lib/arpaview.py): the other machine imports the same view
        vin = {}
        for src in (getattr(self.net, 'view', None) or {}).get('sources', []):
            if src.get('kind') == 'line' and os.path.exists(src['file']):
                vin[os.path.basename(src['file'])] = open(src['file'], encoding='utf-8').read()
        r['view_in'] = vin
        if os.environ.get('ARPA_PORTOFFSET') not in (None, ''):
            r['portoffset'] = os.environ['ARPA_PORTOFFSET']
        tz = control_tz()
        if tz:
            r['tz'] = tz
        return base64.b64encode(json.dumps(r).encode()).decode()

    def agent_cmd(self, argv):
        return '%s %s/arpa _agent %s' % (shlex.quote(self.m.python), self.repo(), self.request(argv))

    def run(self, argv, timeout=60, check_json=False):
        """`arpa ARGV` there; (rc, stdout, stderr).  Unreachable when ssh
        itself fails (rc 255) or the call takes longer than TIMEOUT."""
        t0 = time.time()
        try:
            r = subprocess.run(self.ssh_argv(self.agent_cmd(argv)), capture_output=True, text=True,
                               timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            seen(self.m.name, False, 'no answer within %d s' % timeout)
            raise Unreachable('%s: no answer within %d s' % (self.m, timeout))
        if r.returncode == 255:
            err = (r.stderr.strip().splitlines() or ['ssh failed'])[-1]
            seen(self.m.name, False, err)
            raise Unreachable('%s (ssh %s): %s' % (self.m, self.m.ssh, err))
        seen(self.m.name, True, took=round(time.time() - t0, 2))
        return r.returncode, r.stdout, r.stderr

    def json(self, argv, timeout=60):
        rc, out, err = self.run(argv, timeout)
        try:
            return json.loads(out)
        except ValueError:
            raise Unreachable('%s: arpa %s gave no JSON (rc %d): %s' % (
                self.m, ' '.join(argv), rc, (err or out).strip()[-300:]))

    def stream(self, argv, prefix=None, timeout=3600, out=sys.stdout):
        """`arpa ARGV` there, its output passed on line by line (with PREFIX);
        the exit status, or 255 when the machine cannot be reached."""
        p = subprocess.Popen(self.ssh_argv(self.agent_cmd(argv)), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True)
        timer = threading.Timer(timeout, p.terminate)
        timer.start()
        try:
            for line in p.stdout:
                out.write((prefix or '') + line)
                out.flush()
            rc = p.wait()
        finally:
            timer.cancel()
        if rc == 255:
            seen(self.m.name, False, 'ssh failed')
        else:
            seen(self.m.name, True)
        return rc

    def exec_tty(self, remote_cmd):
        """Replace this process by an interactive ssh running REMOTE_CMD."""
        argv = self.ssh_argv(remote_cmd, tty=True)
        os.execvp(argv[0], argv)

    def shell(self, cmd, timeout=30):
        """A plain shell command there (for deploy and the probe)."""
        try:
            return subprocess.run(self.ssh_argv(cmd), capture_output=True, text=True, timeout=timeout,
                                  stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise Unreachable('%s: no answer within %d s' % (self.m, timeout))

    def rsync(self, args, timeout=3600, quiet=False):
        argv = ['rsync', '-e', self.rsync_e()] + args
        r = subprocess.run(argv, capture_output=quiet, text=True, timeout=timeout)
        return r

    def has_rsync(self):
        """Whether rsync is there (asked once per run of arpa); without it
        deploy and the logs go with tar and python over ssh."""
        if self.m.ssh not in HAS_RSYNC:
            r = self.shell('command -v rsync >/dev/null 2>&1 && echo yes || echo no', timeout=20)
            if r.returncode == 255:
                raise Unreachable('%s (ssh %s): %s' % (self.m, self.m.ssh, r.stderr.strip()))
            HAS_RSYNC[self.m.ssh] = r.stdout.strip().endswith('yes')
        return HAS_RSYNC[self.m.ssh]

    def put(self, base, rels, dest, sparse=False, excludes=(), mode=None, dry=False, timeout=3600):
        """Copy the files and trees RELS (relative to BASE here) to the
        directory DEST there, under the same relative paths: rsync -a (-S)
        -R when the machine has it, else tar over ssh.  MODE: the files'
        mode there (e.g. '600').  A CompletedProcess (returncode, stdout,
        stderr)."""
        rels = list(rels)
        if self.has_rsync():
            args = ['-a', '-R', '--stats'] + (['-S'] if sparse else []) + \
                (['--chmod=F' + mode] if mode else []) + (['--dry-run'] if dry else []) + \
                ['--exclude=' + e for e in excludes] + [os.path.join(base, '.', x) for x in rels] + \
                [self.dest(dest.rstrip('/') + '/')]
            return self.rsync(args, timeout=timeout, quiet=True)
        if dry:
            return subprocess.CompletedProcess([], 0, 'dry run (tar): %d paths' % len(rels), '')
        tar = ['tar', '-C', base, '-cf', '-'] + (['-S'] if sparse else []) + \
            ['--exclude=' + e for e in excludes] + ['--null', '-T', '-']
        there = 'mkdir -p %s && tar -C %s -xpf -%s' % (
            shlex.quote(dest), shlex.quote(dest),
            ''.join(' && chmod %s %s' % (mode, ' '.join(shlex.quote(os.path.join(dest, x)) for x in rels))
                    if mode else ''))
        t = subprocess.Popen(tar, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        sp = subprocess.Popen(self.ssh_argv(there), stdin=t.stdout, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE)
        t.stdout.close()
        t.stdin.write(b''.join(x.encode() + b'\0' for x in rels))
        t.stdin.close()
        try:
            out, err = sp.communicate(timeout=timeout)
            terr = t.stderr.read()
            t.wait(timeout=30)
        except subprocess.TimeoutExpired:
            sp.kill()
            t.kill()
            return subprocess.CompletedProcess(tar, 124, '', 'tar over ssh: no end within %d s' % timeout)
        rc = t.returncode or sp.returncode
        return subprocess.CompletedProcess(tar, rc, 'tar over ssh (no rsync there)%s' % (
            ': %d files' % len(rels) if len(rels) > 1 else ''), (terr.decode(errors='replace') +
                                                                 err.decode(errors='replace')).strip())

    def dest(self, path):
        return '%s:%s' % (self.m.ssh, path)

    def close(self):
        subprocess.run(['ssh'] + self.ssh_opts() + ['-O', 'exit', self.m.ssh], capture_output=True)

    # -- the logs of its nodes, mirrored for arpa log and the web's log
    def sync_logs(self, nodes, timeout=20):
        """Copy the nodes' *.log (and an IMP's status file) into their mirror
        directories here (node.dir of a remote node)."""
        if not nodes:
            return True
        base = os.path.join(self.runtime, 'nodes')
        args = ['-a', '--timeout=%d' % timeout, '--include=*/', '--include=*.log', '--include=status',
                '--include=pid', '--exclude=*']
        for n in nodes:
            os.makedirs(n.dir, exist_ok=True)
        try:
            if not self.has_rsync():
                return self._sync_logs_py(nodes, base, timeout)
        except Unreachable:
            return False
        srcs = [self.dest(os.path.join(base, n.id)) for n in nodes]
        try:
            r = self.rsync(args + srcs + [os.path.dirname(nodes[0].dir) + '/'], timeout=timeout + 5, quiet=True)
            ok = r.returncode in (0, 23, 24)       # 23: a node without files there yet
        except subprocess.TimeoutExpired:
            ok = False
        return ok

    def _sync_logs_py(self, nodes, base, timeout):
        """sync_logs on a machine without rsync: what grew since the last
        time, in one ssh call (LOGS_PY there)."""
        here = os.path.dirname(nodes[0].dir)
        have = {}
        for n in nodes:
            for top, _, files in os.walk(n.dir):
                for f in files:
                    if f.endswith('.log') or f in ('status', 'pid'):
                        p = os.path.join(top, f)
                        st = os.stat(p)
                        have[os.path.relpath(p, here)] = [st.st_size, st.st_mtime]
        spec = json.dumps({'base': base, 'ids': [n.id for n in nodes], 'have': have})
        cmd = '%s -c %s %s' % (shlex.quote(self.m.python), shlex.quote(LOGS_PY), shlex.quote(spec))
        try:
            r = self.shell(cmd, timeout=timeout + 5)
            got = json.loads(r.stdout) if r.returncode == 0 else None
        except (Unreachable, ValueError):
            return False
        if got is None:
            return False
        for rel, (off, b64, mtime) in got.items():
            p = os.path.join(here, rel)
            if os.path.relpath(p, here).startswith('..'):
                continue
            os.makedirs(os.path.dirname(p), exist_ok=True)
            data = base64.b64decode(b64)
            if off:
                with open(p, 'r+b') as fh:
                    fh.seek(off)
                    fh.write(data)
                    fh.truncate()
            else:
                tmp = p + '.sync'
                with open(tmp, 'wb') as fh:
                    fh.write(data)
                os.replace(tmp, p)
            os.utime(p, (mtime, mtime))
        return True


class ConsoleStream:
    """The console of a node on another machine as a byte stream, over one
    ssh call (`arpa _console NODE DELAY` there, through the master
    connection): read() what it printed since the stream began, write()
    keys.  For the tests that type on a console (tests/nettest.py)."""

    def __init__(self, net, node, delay=0.1, timeout=30, limit=7200):
        self.node = node
        r = Remote(net, node.machine)
        argv = r.ssh_argv(r.agent_cmd(['_console', node.id, '%g' % delay, '%d' % limit]))
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  bufsize=0)
        self.fd = self.p.stdout.fileno()
        self.pending = b''
        self.closed = False
        head = b''
        end = time.time() + timeout
        while b'\n' not in head:
            left = end - time.time()
            r_, _, _ = select.select([self.fd], [], [], max(0, left))
            b = os.read(self.fd, 4096) if r_ else None
            if not b:
                self.close()
                err = b''
                try:
                    err = self.p.stderr.read() or b''
                except (OSError, ValueError):
                    pass
                seen(r.m.name, False, 'no console stream')
                raise Unreachable('%s: no console stream for %s %s' % (
                    r.m, node, '(no answer within %d s)' % timeout if b is None else
                    '(' + (err.decode('latin-1', 'replace').strip()[-200:] or 'ended') + ')'))
            head += b
        line, self.pending = head.split(b'\n', 1)
        if not line.startswith(b'ARPA-CONSOLE '):
            self.close()
            raise Unreachable('%s: the console stream of %s began with %r' % (r.m, node, line[:80]))
        self.offset = int(line.split()[1])
        seen(r.m.name, True)

    def read(self, t):
        """What came within T seconds (b'' if nothing), None once the stream has ended."""
        if self.pending:
            b, self.pending = self.pending, b''
            return b
        if self.closed:
            return None
        r_, _, _ = select.select([self.fd], [], [], t)
        if not r_:
            return b''
        try:
            b = os.read(self.fd, 65536)
        except OSError:
            b = b''
        if not b:
            self.closed = True
            return None
        return b

    def write(self, b):
        if self.closed:
            return
        try:
            self.p.stdin.write(b)
            self.p.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass

    def close(self):
        """End the stream (its end of stdin ends `arpa _console` there)."""
        self.closed = True
        try:
            self.p.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()


def remote_status(net, machine, nodes, timeout=30):
    """node_status of NODES on MACHINE, from its agent; 'unreachable' ones if
    it does not answer."""
    t0 = time.time()
    try:
        res = Remote(net, machine).json(['_status'] + [n.id for n in nodes], timeout=timeout)
        out = {}
        for s in res:
            if isinstance(s.get('lines'), dict):
                s['lines'] = {int(k): v for k, v in s['lines'].items()}
            if isinstance(s.get('interfaces'), dict):
                s['interfaces'] = {int(k): v for k, v in s['interfaces'].items()}
            s['machine'] = machine
            out[s['id']] = s
        for n in nodes:
            if n.id not in out:
                out[n.id] = unreachable(n, machine, 'the agent did not judge it')
        return out, None
    except Unreachable as e:
        return {n.id: unreachable(n, machine, str(e)) for n in nodes}, str(e)


def unreachable(n, machine, why):
    r = {'id': n.id, 'name': n.name, 'kind': n.kind, 'config': n.cfgstate, 'state': 'unreachable',
         'net': None, 'pid': None, 'evidence': ['machine %s unreachable: %s' % (machine, why)], 'since': None,
         'machine': machine}
    if n.kind == 'host':
        r['address'] = {'imp': n.imp, 'host': n.index, 'number': n.number, 'octal': n.octal}
    return r


# ---------------------------------------------------------------------------
# The agent: the remote end of Remote.run.

class Tolerant:
    """stdout of an action run by the agent: also into run/agent.log, and a
    closed connection does not stop the action (SIGHUP is ignored too)."""

    def __init__(self, out, log):
        self.out, self.log, self.broken = out, open(log, 'a', buffering=1), False

    def write(self, s):
        self.log.write(s)
        if not self.broken:
            try:
                self.out.write(s)
                self.out.flush()
            except (BrokenPipeError, OSError):
                self.broken = True
        return len(s)

    def flush(self):
        pass


def action_mode():
    log = os.environ.get('ARPA_AGENT_ACTION')
    if not log:
        return
    import signal
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    sys.stdout = Tolerant(sys.stdout, log)
    sys.stderr = sys.stdout
    sys.stdout.log.write('---- %s arpa %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), ' '.join(sys.argv[1:])))

def agent(arg):
    try:
        r = json.loads(base64.b64decode(arg))
    except ValueError:
        Z.die('_agent: bad request')
    if r.get('v') != 1:
        Z.die('_agent: request version %r: deploy this arpa again (arpa deploy)' % r.get('v'))
    run = os.path.expanduser(r['runtime'])
    netdir = os.path.join(run, 'net')
    os.makedirs(netdir, exist_ok=True)
    paths = []
    for i, f in enumerate(r['files']):
        # each file where the control has it relative to the checkout (so
        # that relative paths in it mean the same), else under run/net
        if f.get('rel'):
            p = os.path.join(Z.REPO, f['rel'])
        else:
            p = os.path.join(netdir, 'abs', f['path'].lstrip('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if not os.path.exists(p) or open(p, encoding='utf-8').read() != f['text']:
            with open(p + '.tmp', 'w', encoding='utf-8') as fh:
                fh.write(f['text'])
            os.replace(p + '.tmp', p)
        if not f.get('segment'):
            paths.append(p)
    # this machine's own overlay (arpa deploy writes it): paths of this
    # machine only, nothing about the topology
    own = os.path.join(netdir, 'machine.json')
    if os.path.exists(own):
        try:
            d = json.load(open(own))
        except ValueError as e:
            Z.die('%s: %s' % (own, e))
        bad = [k for k in d if k not in ('sources', 'settings', 'note')]
        if bad:
            Z.die('%s may only hold "sources" and "settings" (has %s)' % (own, ', '.join(bad)))
        paths.append(own)
    env = dict(os.environ, ARPA_MACHINE=r['machine'], ARPA_NETWORK=':'.join(paths), ARPA_RUN=run)
    if r.get('view_in') is not None:
        # the control's learned descriptions (its bridges'), not this machine's own
        vd = os.path.join(netdir, 'view-in')
        os.makedirs(vd, exist_ok=True)
        for fn in os.listdir(vd):
            if fn not in r['view_in']:
                os.unlink(os.path.join(vd, fn))
        for fn, text in r['view_in'].items():
            if '/' in fn or fn.startswith('.'):
                continue
            with open(os.path.join(vd, fn + '.tmp'), 'w', encoding='utf-8') as fh:
                fh.write(text)
            os.replace(os.path.join(vd, fn + '.tmp'), os.path.join(vd, fn))
        env['ARPA_VIEW_IN'] = vd
    env.pop('ARPA_PORTOFFSET', None)
    if r['argv'] and r['argv'][0] in ('up', 'down', 'install', 'hosts', 'build', 'images'):
        # an action goes on to its end when the ssh connection breaks
        env['ARPA_AGENT_ACTION'] = os.path.join(run, 'agent.log')
    if r.get('portoffset') is not None:
        env['ARPA_PORTOFFSET'] = str(r['portoffset'])
    tz = r.get('tz')
    if tz and (tz.startswith(':') or os.path.exists(os.path.join('/usr/share/zoneinfo', tz))):
        env['TZ'] = tz          # (the control's: the time stamps of the logs here)
    os.execve(sys.executable, [sys.executable, Z.ARPA] + r['argv'], env)
