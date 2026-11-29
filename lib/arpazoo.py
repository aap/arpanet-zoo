"""arpazoo: the library behind `arpa`.

One declarative description of a simulated ARPANET (network.json plus local
overlays), everything else derived from it: ports, IMP configurations, host
tables, per-node environments; nodes started and stopped in one dedicated tmux
server; their state read from real evidence.  Standard library only.

Cages (cages/<name>/cage.py, or any directory with a cage.py or cage.sh) know
how to build, install, start, stop and judge one family of systems; see
doc/cages.md for the interface.
"""

import datetime
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARPA = os.path.join(REPO, 'arpa')

# ---------------------------------------------------------------------------
# Ports.  Every TCP and UDP port is   class base + 100*k + n + offset
# where n is the IMP number, k the host interface (0-3) or the modem line
# (1-5) of that IMP, and offset the network's portoffset (ARPA_PORTOFFSET).
PORTS = {
    'modem':       11000,   # UDP, IMP n's end of its modem line k
    'tty':         12000,   # TCP, terminal lines of the host at (n, k)
    'console':     13000,   # TCP, simh remote console of the host at (n, k)
    'imp-console': 14000,   # TCP, simh remote console of IMP n (k = 0)
    'imp-host':    20000,   # UDP, IMP n's end of host interface k
    'host-imp':    21000,   # UDP, the host's end of it
    'web':         18000,   # TCP, arpa web (n = k = 0: one per network)
}

STATES = ('planned', 'offline', 'down', 'starting', 'up', 'halted', 'stopping', 'unknown')


def die(msg, code=1):
    print('arpa: ' + msg, file=sys.stderr)
    sys.exit(code)


def now():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def sha(path):
    try:
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except OSError:
        return None


def readtext(path, start=0, limit=None):
    """A log file as text (latin-1), NULs and rubouts removed."""
    try:
        with open(path, 'rb') as f:
            if start < 0:
                f.seek(0, 2)
                f.seek(max(0, f.tell() + start))
            else:
                f.seek(start)
            b = f.read() if limit is None else f.read(limit)
    except OSError:
        return ''
    return b.decode('latin-1').replace('\0', '').replace('\177', '')


def fsize(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


# ---------------------------------------------------------------------------
# The network: network.json plus overlays.

def default_files():
    env = os.environ.get('ARPA_NETWORK')
    if env:
        return [os.path.abspath(f) for f in env.split(':') if f]
    files = [os.path.join(REPO, 'network.json')]
    local = os.path.join(REPO, 'network.local.json')
    if os.path.exists(local):
        files.append(local)
    return files


def merge(base, over, fname):
    """Overlay rule: scalars replace; 'sources', 'settings' and 'cages' merge
    by key; IMPs merge by number, hosts by name, lines by their pair of IMPs
    (an entry that is there already gets the overlay's fields, a new one is
    appended).  Every entry remembers the file that last set it."""
    for k, v in over.items():
        if k in ('imps', 'hosts', 'lines'):
            key = {'imps': lambda e: e['number'],
                   'hosts': lambda e: e['name'].upper(),
                   'lines': lambda e: tuple(sorted(e['imps']))}[k]
            cur = base.setdefault(k, [])
            index = {key(e): e for e in cur}
            for e in v:
                e = dict(e)
                e['_file'] = fname
                if key(e) in index:
                    index[key(e)].update(e)
                    index[key(e)].setdefault('_files', []).append(fname)
                else:
                    e['_files'] = [fname]
                    cur.append(e)
                    index[key(e)] = e
        elif k in ('sources', 'settings', 'cages') and isinstance(v, dict):
            d = base.setdefault(k, {})
            for kk, vv in v.items():
                if isinstance(vv, dict):
                    vv = dict(vv)
                    vv['_file'] = fname
                    d.setdefault(kk, {}).update(vv)
                else:
                    d[kk] = vv
        else:
            base[k] = v
    return base


class Node:
    """An IMP or a host, with everything derived from the description."""

    def __init__(self, net, cfg, kind):
        self.net, self.cfg, self.kind = net, cfg, kind
        self.cfgstate = cfg.get('state', 'active')
        self.local = any(f != net.files[0] for f in cfg.get('_files', [net.files[0]]))
        if kind == 'imp':
            self.number = cfg['number']
            self.name = cfg.get('name', 'IMP %d' % self.number)
            self.id = 'imp%d' % self.number
            self.names = {self.id, str(self.number), 'imp-%d' % self.number, self.name.lower()}
        else:
            self.name = cfg['name'].upper()
            self.id = self.name.lower()
            self.imp, self.index = cfg['imp'], cfg['host']
            if not 0 <= self.index <= 3:
                die('%s: host index %d (0-3)' % (self.name, self.index))
            self.number = self.index * 64 + self.imp       # the ARPANET host number
            self.octal = '%o' % self.number
            self.names = {self.id} | {n.lower() for n in cfg.get('nicknames', [])} \
                | {n.lower() for n in cfg.get('aliases', [])} | {self.octal}
        self.dir = os.path.join(net.run, 'nodes', self.id)

    def get(self, k, d=None):
        return self.cfg.get(k, d)

    @property
    def active(self):
        return self.cfgstate == 'active'

    def port(self, cls):
        if self.kind == 'imp':
            return self.net.port(cls, self.number, 0)
        return self.net.port(cls, self.imp, self.index)

    def label(self):
        if self.kind == 'imp':
            return self.name
        return '%s (%s)' % (self.name, self.octal)

    def __repr__(self):
        return self.id


class Net:
    def __init__(self, files=None):
        self.files = files or default_files()
        d = {}
        for f in self.files:
            try:
                with open(f) as fh:
                    merge(d, json.load(fh), os.path.abspath(f))
            except FileNotFoundError:
                die('no such network file: ' + f)
            except json.JSONDecodeError as e:
                die('%s: %s' % (f, e))
        self.d = d
        self.name = d.get('name', 'arpanet')
        off = os.environ.get('ARPA_PORTOFFSET')
        self.offset = int(off) if off not in (None, '') else int(d.get('portoffset', 0))
        run = os.environ.get('ARPA_RUN') or d.get('runtime', 'run')
        self.run = os.path.realpath(os.path.join(REPO, run))
        self.ext = os.path.join(self.run, 'ext')
        self.gen = os.path.join(self.run, 'gen')
        self.sources = d.get('sources', {})
        self.settings = d.get('settings', {})
        self.imps = [Node(self, c, 'imp') for c in d.get('imps', [])]
        self.impnum = {i.number: i for i in self.imps}
        self.hosts = [Node(self, c, 'host') for c in d.get('hosts', [])]
        self.lines = []
        count = {}
        for c in d.get('lines', []):
            a, b = c['imps']
            for n in (a, b):
                if n not in self.impnum:
                    die('line %s: no IMP %d' % (c['imps'], n))
                count[n] = count.get(n, 0) + 1
                if count[n] > 5:
                    die('IMP %d: more than five modem lines' % n)
            line = {'a': a, 'b': b, 'ka': count[a], 'kb': count[b], 'cfg': c,
                    'state': c.get('state', 'active'),
                    'local': any(f != self.files[0] for f in c.get('_files', [self.files[0]]))}
            self.lines.append(line)
        self.check()
        self._cages = {}

    def check(self):
        seen = {}
        for n in self.imps + self.hosts:
            for nm in n.names:
                if nm in seen and seen[nm] is not n:
                    die('name %r used by %s and %s' % (nm, seen[nm], n))
                seen[nm] = n
        addr = {}
        for h in self.hosts:
            if h.cfgstate == 'offline':
                continue
            if (h.imp, h.index) in addr:
                die('%s and %s both at IMP %d host %d' % (addr[(h.imp, h.index)], h, h.imp, h.index))
            addr[(h.imp, h.index)] = h
            if h.active and h.imp not in self.impnum:
                die('%s: no IMP %d in the network' % (h, h.imp))
            if h.active and not self.impnum[h.imp].active:
                die('%s is active but IMP %d is %s' % (h, h.imp, self.impnum[h.imp].cfgstate))

    def warnings(self):
        w = []
        up = [i.number for i in self.imps if i.active]
        for h in self.hosts:
            if h.active and h.index == 0 and h.imp != min(up):
                w.append('%s is host 0 of IMP %d: with the status-report deposit (3623=0) '
                         'it gets the reports of other IMPs (doc/design.md)' % (h, h.imp))
        return w

    def port(self, cls, n, k):
        return PORTS[cls] + 100 * k + n + self.offset

    def find(self, name):
        name = name.lower()
        for n in self.imps + self.hosts:
            if name in n.names:
                return n
        die('no node %r (arpa list)' % name)

    def select(self, names, default_all=True, include_inactive=False):
        if not names or names == ['all']:
            if not default_all and not names:
                die('which node? (or "all")')
            return [n for n in self.imps + self.hosts if include_inactive or n.active]
        return [self.find(n) for n in names]

    def lines_of(self, imp):
        out = []
        for ln in self.lines:
            if ln['a'] == imp.number:
                out.append((ln['ka'], ln['b'], ln['kb'], ln))
            elif ln['b'] == imp.number:
                out.append((ln['kb'], ln['a'], ln['ka'], ln))
        return out

    def line_active(self, ln):
        return ln['state'] == 'active' and self.impnum[ln['a']].active and self.impnum[ln['b']].active

    def hosts_on(self, imp):
        return sorted([h for h in self.hosts if h.imp == imp.number and h.cfgstate != 'offline'],
                      key=lambda h: h.index)

    def table_hosts(self):
        return [h for h in self.hosts if h.cfgstate in ('active', 'planned') and h.get('table', True)]

    # -- cages
    def cage(self, node):
        if node.kind == 'imp':
            spec, base = 'imp', REPO
        else:
            spec = node.get('cage')
            base = os.path.dirname(node.get('_file') or self.files[0])
        if not spec:
            return None
        if spec in self._cages:
            return self._cages[spec]
        cs = self.d.get('cages', {}).get(spec)
        if isinstance(cs, dict) and cs.get('path'):
            path = os.path.join(os.path.dirname(cs['_file']), cs['path'])
        elif '/' in spec:
            path = os.path.join(base, spec)
        else:
            path = os.path.join(REPO, 'cages', spec)
        path = os.path.realpath(path)
        if os.path.exists(os.path.join(path, 'cage.py')):
            name = 'cage_' + re.sub(r'\W', '_', spec)
            s = importlib.util.spec_from_file_location(name, os.path.join(path, 'cage.py'))
            m = importlib.util.module_from_spec(s)
            sys.modules[name] = m
            s.loader.exec_module(m)
            c = m.Cage(self, path)
        elif os.path.exists(os.path.join(path, 'cage.sh')):
            c = ShellCage(self, path)
        else:
            die('%s: no cage at %s (cage.py or cage.sh)' % (node, path))
        c.spec = spec
        self._cages[spec] = c
        return c

    def setting(self, cage, key, default=None):
        return self.settings.get(cage, {}).get(key, default)

    # -- tmux
    @property
    def tmux(self):
        return Tmux(os.path.join(self.run, 'tmux.sock'))


# ---------------------------------------------------------------------------
# tmux: one server of our own (socket in the runtime directory), one session
# "arpa", one window per node, named by the node's id.

class Tmux:
    S = 'arpa'

    def __init__(self, sock):
        self.sock = sock

    def cmd(self, *args, check=False, capture=True):
        r = subprocess.run(['tmux', '-S', self.sock] + list(args), capture_output=capture, text=True)
        if check and r.returncode:
            die('tmux %s: %s' % (' '.join(args), r.stderr.strip()))
        return r

    def alive(self):
        return os.path.exists(self.sock) and self.cmd('has-session', '-t', self.S).returncode == 0

    def ensure(self):
        if not self.alive():
            os.makedirs(os.path.dirname(self.sock), exist_ok=True)
            self.cmd('new-session', '-d', '-s', self.S, '-n', '_', '-x', '132', '-y', '40', check=True)
            self.cmd('set-option', '-g', 'remain-on-exit', 'on')
            self.cmd('set-option', '-g', 'history-limit', '20000')
            self.cmd('set-option', '-g', 'default-size', '132x40')

    def windows(self):
        if not self.alive():
            return {}
        r = self.cmd('list-windows', '-t', self.S, '-F', '#{window_name}|#{pane_pid}|#{pane_dead}')
        out = {}
        for l in r.stdout.splitlines():
            n, pid, dead = (l.split('|') + ['', '', ''])[:3]
            out[n] = (int(pid) if pid.isdigit() else 0, dead == '1')
        return out

    def target(self, name):
        return '%s:=%s' % (self.S, name)

    def new_window(self, name, cwd, command):
        self.ensure()
        w = self.windows()
        if name in w:
            if not w[name][1]:
                die('window %s still has a live process' % name)
            self.cmd('kill-window', '-t', self.target(name))
        self.cmd('new-window', '-d', '-t', self.S + ':', '-n', name, '-c', cwd, command, check=True)
        return self.windows()[name][0]

    def pipe(self, name, command):
        self.cmd('pipe-pane', '-o', '-t', self.target(name), command, check=True)

    def send(self, name, data):
        hexes = ['%02x' % b for b in data]
        if hexes:
            self.cmd('send-keys', '-t', self.target(name), '-H', *hexes)

    def capture(self, name):
        return self.cmd('capture-pane', '-p', '-t', self.target(name)).stdout

    def kill_window(self, name):
        self.cmd('kill-window', '-t', self.target(name))


class Console:
    """A node's simulator console: what it printed (console.raw, written by
    tmux pipe-pane through `arpa _stamp`), and keys typed into its window."""

    def __init__(self, net, node):
        self.net, self.node = net, node
        self.raw = os.path.join(node.dir, 'console.raw')
        self.pos = fsize(self.raw)

    def mark(self):
        self.pos = fsize(self.raw)
        return self.pos

    def text(self, since=None):
        return readtext(self.raw, self.pos if since is None else since)

    def tail(self, n=300):
        return readtext(self.raw, -n).replace('\r', '')

    def wait(self, pattern, timeout=30, since=None, flags=0):
        """Wait until PATTERN (a regex) appears in the output since the mark;
        the match, or None after TIMEOUT seconds."""
        start = self.pos if since is None else since
        end = time.time() + timeout
        rx = re.compile(pattern, flags)
        while True:
            m = rx.search(readtext(self.raw, start))
            if m:
                return m
            if time.time() > end:
                return None
            time.sleep(0.5)

    def quiet(self, secs=2, timeout=20):
        """Wait until the console has printed nothing for SECS seconds."""
        end = time.time() + timeout
        last, t = fsize(self.raw), time.time()
        while time.time() < end:
            time.sleep(0.3)
            s = fsize(self.raw)
            if s != last:
                last, t = s, time.time()
            elif time.time() - t >= secs:
                return True
        return False

    def send(self, text, delay=0.12):
        """Type TEXT (str or bytes); one key every DELAY seconds."""
        if isinstance(text, str):
            text = text.encode('latin-1')
        if delay <= 0:
            self.net.tmux.send(self.node.id, text)
            return
        for b in text:
            self.net.tmux.send(self.node.id, bytes([b]))
            time.sleep(delay)

    def simh_prompt(self, wru=b'\034', tries=2):
        """Get the simulator's sim> prompt with its WRU character; with a
        do-file ending in `continue` the first may only end the do-file."""
        for _ in range(tries):
            m = self.mark()
            self.send(wru, 0)
            if self.wait(r'sim> ', 5, since=m):
                self.quiet(1, 5)
                return True
        return False


# ---------------------------------------------------------------------------
# Processes: the pid of each node's window process, checked through /proc.

def proc_alive(pid, cwd=None):
    try:
        with open('/proc/%d/stat' % pid) as f:
            st = f.read().rsplit(')', 1)[1].split()[0]
        if st == 'Z':
            return False
        if cwd and os.path.realpath(os.readlink('/proc/%d/cwd' % pid)) != os.path.realpath(cwd):
            return False
        return True
    except (OSError, ValueError, IndexError):
        return False


def proc_children(pid):
    out = []
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        try:
            with open('/proc/%s/stat' % p) as f:
                ppid = int(f.read().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        if ppid == pid:
            out.append(int(p))
    return out


def proc_tree(pid):
    out = [pid]
    for c in proc_children(pid):
        out += proc_tree(c)
    return out


def proc_comm(pid):
    try:
        with open('/proc/%d/comm' % pid) as f:
            return f.read().strip()
    except OSError:
        return None


class Proc:
    """A node's process record: nodes/ID/pid holds 'PID CWD' of the process
    tmux started in the node's window."""

    def __init__(self, node):
        self.node = node
        self.file = os.path.join(node.dir, 'pid')

    def read(self):
        try:
            pid, cwd = open(self.file).read().split(None, 1)
            return int(pid), cwd.strip()
        except (OSError, ValueError):
            return None, None

    def write(self, pid, cwd):
        os.makedirs(self.node.dir, exist_ok=True)
        with open(self.file, 'w') as f:
            f.write('%d %s\n' % (pid, cwd))

    def alive(self):
        pid, cwd = self.read()
        return pid if pid and proc_alive(pid, cwd) else None


# ---------------------------------------------------------------------------
# Cages.

class CageBase:
    """Defaults for a cage; a cage.py defines `class Cage(CageBase)` and
    overrides what it needs (doc/cages.md)."""
    tables = ()           # host-table formats this cage wants: 'tenex', 'tops20', 'elf'
    sources = ()          # entries of network.json "sources" that build() needs
    wru = b'\034'         # the simulator's WRU character (control-\)
    simulator = True      # the node's window runs a simulator (with a sim> prompt behind wru)

    def __init__(self, net, path):
        self.net, self.path = net, path

    # what to run in the node's window, and where
    def workdir(self, node):
        return node.dir

    def command(self, node):
        raise NotImplementedError

    def install_command(self, node):
        raise NotImplementedError('%s: no install in a window' % node)

    def env(self, node):
        return node_env(self.net, node)

    def build(self, verbose=False):
        return True

    def installed(self, node):
        return True

    def install(self, node):
        print('%s: nothing to install' % node)
        return True

    def after_start(self, node, con):
        pass

    def stop(self, node, con):
        """Stop the system properly; (ok, message)."""
        if not con.simh_prompt(self.wru):
            return False, 'no sim> prompt'
        con.send('q\r')
        return True, 'simulator left'

    def status(self, node, con):
        """{'state': ..., 'net': 'on'|'off'|None, 'evidence': [...]} for a
        node whose process is alive."""
        return {'state': 'up', 'net': None, 'evidence': ['process alive']}

    def oplogs(self, node):
        """Files the system writes its operator's log to: [(label, path)]."""
        return []

    def tty(self, node):
        return None

    def images(self, op, path):
        return None


class ShellCage(CageBase):
    """A cage written as a shell script, cage.sh COMMAND, with the node's
    environment (node_env) and ARPA=the arpa program.  Commands: start (exec
    the system in the foreground; required), stop, status, installed,
    install, build, tty.  Exit status 3 = not supported."""

    def sh(self, node, what, capture=True, timeout=None):
        env = dict(os.environ)
        if node is not None:
            env.update({k: str(v) for k, v in node_env(self.net, node).items()})
        env['ARPA'] = ARPA
        env['ARPA_CAGE'] = self.path
        if node is not None:
            os.makedirs(node.dir, exist_ok=True)
        return subprocess.run([os.path.join(self.path, 'cage.sh'), what], env=env,
                              cwd=node.dir if node is not None else self.path,
                              capture_output=capture, text=True, timeout=timeout)

    def command(self, node):
        return 'exec %s start' % shlex.quote(os.path.join(self.path, 'cage.sh'))

    def build(self, verbose=False):
        r = self.sh(None, 'build', capture=False)
        return r.returncode in (0, 3)

    def installed(self, node):
        r = self.sh(node, 'installed')
        return r.returncode in (0, 3)

    def install(self, node):
        r = self.sh(node, 'install', capture=False)
        return r.returncode in (0, 3)

    def stop(self, node, con):
        r = self.sh(node, 'stop')
        if r.returncode == 3:
            return CageBase.stop(self, node, con)
        return r.returncode == 0, (r.stdout + r.stderr).strip() or 'cage.sh stop'

    def status(self, node, con):
        r = self.sh(node, 'status', timeout=20)
        if r.returncode == 3 or not r.stdout.strip():
            return CageBase.status(self, node, con)
        w = r.stdout.split()
        st = w[0] if w[0] in STATES else 'unknown'
        netst = w[1] if len(w) > 1 and w[1] in ('on', 'off', '-') else None
        return {'state': st, 'net': None if netst == '-' else netst,
                'evidence': ['cage.sh status: ' + r.stdout.strip().splitlines()[0]]}

    def tty(self, node):
        r = self.sh(node, 'tty')
        return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None


def node_env(net, n):
    """The environment every cage gets for a node (also nodes/ID/env.sh)."""
    e = {'ARPA_NETWORK_NAME': net.name, 'ARPA_RUN': net.run, 'ARPA_EXT': net.ext,
         'ARPA_GEN': net.gen, 'ARPA_NODE': n.id, 'ARPA_NAME': n.name, 'ARPA_NODEDIR': n.dir,
         'ARPA_PORTOFFSET': net.offset, 'ARPA_REPO': REPO, 'ARPA_NETWORK': ':'.join(net.files)}
    if n.kind == 'imp':
        e.update({'ARPA_IMP': n.number, 'ARPA_CONSOLEPORT': n.port('imp-console')})
    else:
        e.update({'ARPA_IMP': n.imp, 'ARPA_HOSTINDEX': n.index, 'ARPA_HOST': n.number,
                  'ARPA_HOSTOCT': n.octal,
                  'ARPA_IMPPORT': n.port('imp-host'), 'ARPA_HOSTPORT': n.port('host-imp'),
                  'ARPA_IMPHOST': net.impnum[n.imp].get('machine', '127.0.0.1') if n.imp in net.impnum else '127.0.0.1',
                  'ARPA_IMPLINK': '%d:%s:%d' % (n.port('host-imp'), '127.0.0.1', n.port('imp-host')),
                  'ARPA_TTYPORT': n.port('tty'), 'ARPA_CONSOLEPORT': n.port('console'),
                  'ARPA_SYSTEM': n.get('system') or ''})
        for fmt in ('tenex', 'tops20', 'elf'):
            e['ARPA_HOSTS_' + fmt.upper()] = os.path.join(net.gen, HOSTFILES[fmt])
    return e


# ---------------------------------------------------------------------------
# arpa gen: host tables, IMP configurations, node environments.

HOSTFILES = {'tenex': 'hosts-tenex.txt', 'tops20': 'hstnam-tops20.txt', 'elf': 'elftbl-hosts.m11'}
TENEX_TYPES = {'TENEX', 'DEC', 'ELF', 'ITS', 'MULTICS', 'TIP', 'MTIP', 'ANTS'}
TOPS20_TYPES = TENEX_TYPES | {'TOPS20'}


def table_line(h, name, nick, types, dectype):
    t = h.get('type')
    if t and t not in types:
        t = dectype.get(t)
    f = [h.octal, name]
    if nick:
        f.append('NICKNAME')
    if h.get('server', True):
        f.append('SERVER')
    if h.get('user', True):
        f.append('USER')
    if t:
        f.append(t)
    if h.get('new', True):
        f.append('NEW')
    return ','.join(f)


def tenex_table(net, nl='\r\n', types=TENEX_TYPES, dectype={'TOPS20': 'DEC'}):
    out = []
    for h in net.table_hosts():
        out.append(table_line(h, h.name, False, types, dectype))
        for n in h.get('nicknames', []):
            out.append(table_line(h, n.upper(), True, types, dectype))
    return nl.join(out) + nl


def elf_table(net):
    """ELF-I's host tables (elftbl.m11): the $DFH list of hosts it can talk
    to and the $DFDIR name directory (next, shortest abbreviation, length,
    host, name), alphabetical; replaces the historical entries."""
    hs = net.table_hosts()
    out = ['; generated by arpa gen from the network description: do not edit']
    for h in hs:
        out.append('\t$DFH\t%s\t; %s' % (h.octal, h.name))
    out.append('')
    out.append('HCNT = .-$HLIST-2/HEL\t\t;NUMBER OF ELS IN LIST')
    out.append('')
    names = sorted({(n.upper(), h.octal) for h in hs for n in [h.name] + h.get('nicknames', [])})
    for i, (nm, oc) in enumerate(names):
        if len(nm) > 12:
            die('ELF table: name %s longer than 12' % nm)
        common = 0
        for j, (o, _) in enumerate(names):
            if j != i:
                k = 0
                while k < min(len(o), len(nm)) and o[k] == nm[k]:
                    k += 1
                common = max(common, k)
        mn = min(len(nm), common + 1)
        lab = '$HNDIR:' if i == 0 else 'H%d:' % i
        nxt = 'H%d' % (i + 1) if i + 1 < len(names) else 'HEND'
        out.append("%s\t$DFDIR\t%s,%d.,%d.,%s,<'%s'>" % (lab, nxt, mn, len(nm), oc, nm))
    out.append('HEND\t= -2')
    return '\n'.join(out) + '\n'


IMP_DEPOSITS = """; HOST34: let the IMP program serve all four host interfaces.  Without it
; the third interface stops the IMP.
dep 1005 177774
; Two patches to the IMP program (IMP 3050 of Sep 1973; addresses from its
; listing, open-simh H316/tests/c-listing-ps.txt), as in tenex-zoo's net/imp.sh:
; 1. With the NCC's IMP (5) down, an IMP sends its reports to the discard
;    fake host, host 3, of an IMP that is up (BKWD1-BKWD3, the literal
;    DESTH+FORIMP at 3623): on an IMP with four real hosts that is a real
;    host (System C on IMP 49), and every report held up the traffic to it
;    for about 10 seconds.  The reports now go to host 0 of the lowest-
;    numbered other IMP that is up, which is not there and throws them away
;    at once.  So no real host may be host 0 of an IMP that gets them.
dep 3623 000000
; 2. A priority message (TENEX sends its NCP control messages, link 0, as
;    priority) that overtakes a regular one waits on the destination's
;    message stack until its order number comes up (SRCSTK, 6512); here such
;    a message was never delivered, which lost RFCs and CLSs.  NOP at 6512
;    hands stacked priority messages on in message-number order, like the
;    regular ones.
dep 6512 101000
"""


def imp_config(net, imp, code_dir):
    o = ['; IMP %d (%s), generated by arpa gen from the network description: do not edit' %
         (imp.number, imp.get('site', '')),
         'do %s' % os.path.join(code_dir, 'impconfig.simh'),
         'set imp num=%d' % imp.number,
         'do %s' % os.path.join(code_dir, 'impcode.simh'),
         IMP_DEPOSITS.rstrip('\n'),
         'set hi1 disabled']
    for k, peer, pk, ln in net.lines_of(imp):
        if not net.line_active(ln):
            o.append('; modem line %d to IMP %d: %s' % (k, peer, ln['state'] if ln['state'] != 'active' else 'IMP %d not active' % peer))
            continue
        o.append('; modem line %d to IMP %d (its line %d)' % (k, peer, pk))
        o.append('set mi%d enabled' % k)
        o.append('attach -u mi%d %d:127.0.0.1:%d' % (k, net.port('modem', imp.number, k), net.port('modem', peer, pk)))
    for h in net.hosts_on(imp):
        if not h.active:
            o.append('; host %d: %s (%s)' % (h.index, h.name, h.cfgstate))
            continue
        o.append('; host %d: %s, host %d = %s octal' % (h.index, h.name, h.number, h.octal))
        o.append('set hi%d enabled' % (h.index + 1))
        o.append('attach -u hi%d %d:127.0.0.1:%d' % (h.index + 1, h.port('imp-host'), h.port('host-imp')))
    o.append('go')
    return '\n'.join(o) + '\n'


def write_if_changed(path, text, binary=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = text if binary else text.encode('latin-1')
    try:
        if open(path, 'rb').read() == data:
            return False
    except OSError:
        pass
    with open(path, 'wb') as f:
        f.write(data)
    return True


def gen(net, quiet=False):
    changed = []
    def w(path, text):
        if write_if_changed(path, text):
            changed.append(os.path.relpath(path, net.run))
    w(os.path.join(net.gen, HOSTFILES['tenex']), tenex_table(net))
    w(os.path.join(net.gen, HOSTFILES['tops20']), tenex_table(net, '\n', TOPS20_TYPES, {}))
    w(os.path.join(net.gen, HOSTFILES['elf']), elf_table(net))
    impc = net.cage(net.imps[0]) if net.imps else None
    for imp in net.imps:
        if imp.active:
            w(os.path.join(net.gen, 'imp%d.simh' % imp.number), imp_config(net, imp, impc.code_dir()))
    for n in net.imps + net.hosts:
        e = node_env(net, n)
        w(os.path.join(n.dir, 'env.sh'), ''.join('%s=%s; export %s\n' % (k, shlex.quote(str(v)), k)
                                                  for k, v in sorted(e.items())))
    w(os.path.join(net.gen, 'network.json'), json.dumps(resolved(net), indent=1) + '\n')
    if not quiet:
        for c in changed:
            print('wrote run/' + c)
        if not changed:
            print('arpa gen: everything up to date (%s)' % net.gen)
        for x in net.warnings():
            print('warning: ' + x)
    return changed


def resolved(net):
    """The merged network with everything derived (also arpa list --json)."""
    imps, hosts, lines = [], [], []
    for i in net.imps:
        imps.append({'name': i.name, 'id': i.id, 'number': i.number, 'site': i.get('site'),
                     'config': i.cfgstate, 'local': i.local, 'note': i.get('note'),
                     'machine': i.get('machine'),
                     'ports': {'console': i.port('imp-console')} if i.active else {}})
    for h in net.hosts:
        hosts.append({'name': h.name, 'id': h.id, 'nicknames': h.get('nicknames', []),
                      'aliases': h.get('aliases', []),
                      'address': {'imp': h.imp, 'host': h.index, 'number': h.number, 'octal': h.octal},
                      'config': h.cfgstate, 'local': h.local, 'cage': h.get('cage'),
                      'type': h.get('type'), 'os': h.get('os'), 'machine': h.get('machine'),
                      'server': h.get('server', True), 'user': h.get('user', True),
                      'new': h.get('new', True), 'table': h.get('table', True), 'note': h.get('note'),
                      'ports': {'imp': h.port('imp-host'), 'host': h.port('host-imp'),
                                'tty': h.port('tty'), 'console': h.port('console')}
                      if h.cfgstate != 'offline' else {}})
    for ln in net.lines:
        lines.append({'imps': [ln['a'], ln['b']], 'mi': [ln['ka'], ln['kb']],
                      'ports': [net.port('modem', ln['a'], ln['ka']), net.port('modem', ln['b'], ln['kb'])],
                      'config': ln['state'] if net.line_active(ln) or ln['state'] != 'active' else 'inactive',
                      'local': ln['local'], 'note': ln['cfg'].get('note')})
    return {'name': net.name, 'description': net.d.get('description'), 'portoffset': net.offset,
            'runtime': net.run, 'files': net.files, 'imps': imps, 'hosts': hosts, 'lines': lines}


# ---------------------------------------------------------------------------
# Status.

def imp_view(net, h):
    """The host's ready line as its IMP sees it (the IMP's status file,
    patches/h316-status.patch): True, False, or None when not known."""
    imp = net.impnum.get(h.imp)
    if imp is None or not Proc(imp).alive():
        return None
    p = os.path.join(imp.dir, 'status')
    try:
        if time.time() - os.path.getmtime(p) > 60:
            return None
        for l in open(p):
            w = l.split()
            if w and w[0] == 'hi%d' % (h.index + 1):
                return dict(zip(w[1::2], w[2::2])).get('ready') == '1'
    except OSError:
        return None
    return None


def node_status(net, n):
    r = {'id': n.id, 'name': n.name, 'kind': n.kind, 'config': n.cfgstate,
         'state': n.cfgstate if n.cfgstate in ('planned', 'offline') else 'down',
         'net': None, 'pid': None, 'evidence': [], 'since': None}
    if n.kind == 'host':
        r['address'] = {'imp': n.imp, 'host': n.index, 'number': n.number, 'octal': n.octal}
    if not n.active:
        r['evidence'].append('configured %s in %s' % (n.cfgstate, os.path.basename(n.get('_file', ''))))
        return r
    proc = Proc(n)
    pid = proc.alive()
    cage = net.cage(n)
    if cage is None:
        r['state'] = 'unknown'
        r['evidence'].append('no cage')
        return r
    if not pid:
        p, _ = proc.read()
        r['evidence'].append('no process' + (' (pid %d gone)' % p if p else ''))
        if not cage.installed(n):
            r['installed'] = False
            r['evidence'].append('not installed (arpa install %s)' % n.id)
        return r
    r['pid'] = pid
    try:
        r['since'] = datetime.datetime.fromtimestamp(os.path.getmtime(proc.file)).isoformat(timespec='seconds')
    except OSError:
        pass
    r['evidence'].append('pid %d alive, cwd %s' % (pid, cage.workdir(n)))
    try:
        s = cage.status(n, Console(net, n))
    except Exception as e:      # a cage's judgement must not break status
        s = {'state': 'unknown', 'evidence': ['cage status failed: %r' % e]}
    r['state'] = s.get('state', 'unknown')
    r['net'] = s.get('net')
    r['evidence'] += s.get('evidence', [])
    if n.kind == 'host':
        v = imp_view(net, n)
        r['imp_sees_ready'] = v
        if v is not None:
            r['evidence'].append('IMP %d hi%d: host %sready' % (n.imp, n.index + 1, '' if v else 'not '))
    for k in ('lines', 'interfaces', 'notes'):
        if k in s:
            r[k] = s[k]
    return r


def network_status(net, nodes=None):
    nodes = nodes or (net.imps + net.hosts)
    st = {}
    threads = []
    def one(n):
        st[n.id] = node_status(net, n)
    for n in nodes:
        t = threading.Thread(target=one, args=(n,))
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    lines = []
    for ln in net.lines:
        a, b = net.impnum[ln['a']], net.impnum[ln['b']]
        e = {'imps': [ln['a'], ln['b']], 'state': ln['state'] if ln['state'] != 'active' else 'down',
             'evidence': []}
        if net.line_active(ln):
            ends = []
            for imp, k in ((a, ln['ka']), (b, ln['kb'])):
                s = st.get(imp.id, {})
                li = (s.get('lines') or {}).get(k)
                ends.append(li)
                if li is not None:
                    e['evidence'].append('IMP %d mi%d: %s' % (imp.number, k, li))
            got = [x for x in ends if x is not None]
            if len(got) == 2 and all(x.startswith('receiving') for x in got):
                e['state'] = 'up'
            elif any(x and x.startswith('receiving') for x in got):
                e['state'] = 'half'
            elif any(st.get(i.id, {}).get('state') == 'up' for i in (a, b)):
                e['state'] = 'down'
        elif ln['state'] == 'active':
            e['state'] = 'inactive'
        lines.append(e)
    return {'network': net.name, 'time': datetime.datetime.now().isoformat(timespec='seconds'),
            'portoffset': net.offset, 'runtime': net.run,
            'tmux': os.path.join(net.run, 'tmux.sock'),
            'imps': [st[i.id] for i in net.imps if i.id in st],
            'hosts': [st[h.id] for h in net.hosts if h.id in st],
            'lines': lines}


# ---------------------------------------------------------------------------
# Starting and stopping.

def start_node(net, n, mode=None):
    """Start node N in its window; mode is None (run) or 'install' (the cage's
    install command, for cages that install in a window)."""
    cage = net.cage(n)
    if Proc(n).alive():
        return False, 'already running'
    os.makedirs(n.dir, exist_ok=True)
    gen(net, quiet=True)
    for f in ('console.raw', 'console.log'):
        p = os.path.join(n.dir, f)
        if os.path.exists(p):
            os.replace(p, p + '.1')
    cmd = cage.command(n) if mode is None else cage.install_command(n)
    env = cage.env(n)
    wd = cage.workdir(n)
    go = os.path.join(n.dir, '.go')
    if os.path.exists(go):
        os.unlink(go)
    envs = ' '.join('%s=%s' % (k, shlex.quote(str(v))) for k, v in sorted(env.items()))
    # the window waits until its output is piped to the log, then becomes the system
    script = 'while [ ! -e %s ]; do sleep 0.1; done; rm -f %s; export %s; %s' % (
        shlex.quote(go), shlex.quote(go), envs, cmd)
    pid = net.tmux.new_window(n.id, wd, 'exec sh -c %s' % shlex.quote(script))
    net.tmux.pipe(n.id, 'exec python3 %s _stamp %s' % (shlex.quote(ARPA), shlex.quote(os.path.join(n.dir, 'console'))))
    time.sleep(0.3)
    Proc(n).write(pid, wd)
    open(go, 'w').close()
    for label, path in cage.oplogs(n):
        start_follower(net, n, label, path)
    try:
        cage.after_start(n, Console(net, n))
    except Exception as e:
        print('%s: after start: %r' % (n, e))
    return True, 'started (pid %d, window %s)' % (pid, n.id)


def start_follower(net, n, label, path):
    pf = os.path.join(n.dir, 'follow-%s.pid' % label)
    stop_follower(pf)
    p = subprocess.Popen([sys.executable, ARPA, '_follow', path, os.path.join(n.dir, label)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, cwd=n.dir)
    with open(pf, 'w') as f:
        f.write('%d\n' % p.pid)


def stop_follower(pf):
    try:
        pid = int(open(pf).read())
    except (OSError, ValueError):
        return
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            if b'_follow' in f.read():
                os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    os.unlink(pf)


def stop_followers(n):
    if os.path.isdir(n.dir):
        for f in os.listdir(n.dir):
            if f.startswith('follow-') and f.endswith('.pid'):
                stop_follower(os.path.join(n.dir, f))


def wait_exit(n, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if not Proc(n).alive():
            return True
        time.sleep(0.5)
    return False


def stop_node(net, n, force=False):
    """Stop one node properly; (ok, message).  With force, a node whose clean
    stop failed gets SIGTERM (never SIGKILL) on its own process tree."""
    proc = Proc(n)
    pid = proc.alive()
    if not pid:
        stop_followers(n)
        return True, 'not running'
    cage = net.cage(n)
    con = Console(net, n)
    try:
        ok, msg = cage.stop(n, con)
    except Exception as e:
        ok, msg = False, 'stop failed: %r' % e
    if ok and not wait_exit(n, 60):
        ok, msg = False, msg + '; but the process is still there after 60 s'
    if not ok and force:
        pid = proc.alive()
        if pid:
            _, cwd = proc.read()
            tree = [p for p in proc_tree(pid)]
            for p in reversed(tree):
                try:
                    os.kill(p, signal.SIGTERM)
                except OSError:
                    pass
            if wait_exit(n, 15):
                msg += '; SIGTERM sent to pids %s (disks may not be up to date)' % tree
                ok = None
            else:
                msg += '; still alive after SIGTERM: left alone (no kill -9)'
    if not proc.alive():
        stop_followers(n)
        w = net.tmux.windows()
        if n.id in w and w[n.id][1]:
            if ok:
                net.tmux.kill_window(n.id)
    return ok, msg


def run_parallel(items, fn):
    res = {}
    def one(i):
        res[i.id] = fn(i)
    ts = [threading.Thread(target=one, args=(i,)) for i in items]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return res


# ---------------------------------------------------------------------------
# Building the sources.

def git(args, cwd=None, check=True, quiet=True):
    env = dict(os.environ, GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='protocol.file.allow',
               GIT_CONFIG_VALUE_0='always')
    r = subprocess.run(['git'] + args, cwd=cwd, env=env, capture_output=quiet, text=True)
    if check and r.returncode:
        die('git %s (in %s): %s' % (' '.join(args), cwd, (r.stderr or '').strip()))
    return r


def recipe_id(src):
    h = hashlib.sha256(json.dumps({k: v for k, v in src.items() if k not in ('_file', 'note', 'mirror')},
                                  sort_keys=True).encode())
    for p in src.get('am', []) + src.get('apply', []):
        h.update((sha(os.path.join(REPO, p)) or 'missing').encode())
    return h.hexdigest()[:16]


def fetch_source(net, name, verbose=False):
    """Clone (from its mirror, a local repository, when one is configured in
    an overlay; else from its URL), check out its ref, apply its patches,
    make its targets.  Done again only when the recipe changed."""
    src = net.sources.get(name)
    if not src:
        die('no source %r in the network description' % name)
    d = os.path.join(net.ext, name)
    rid = recipe_id(src)
    stamp = os.path.join(d, '.arpa-recipe')
    if os.path.exists(stamp) and open(stamp).read().strip() == rid:
        return d
    os.makedirs(net.ext, exist_ok=True)
    url = src.get('mirror') or src['git']
    if src.get('mirror') and not url.startswith('/') and '://' not in url:
        url = os.path.join(os.path.dirname(src['_file']), url)
    if not os.path.isdir(os.path.join(d, '.git')):
        print('%s: cloning %s' % (name, url))
        git(['clone', '-q', '--no-checkout', url, d])
    else:
        git(['fetch', '-q', url], cwd=d, check=False)
    print('%s: %s, patches' % (name, src['ref']))
    # tracked files only: untracked ones (installed disk packs!) stay
    git(['reset', '-q', '--hard'], cwd=d)
    git(['checkout', '-q', '--detach', src['ref']], cwd=d)
    for p in src.get('am', []):
        git(['-c', 'user.name=arpa', '-c', 'user.email=arpa@localhost', 'am', '-q', '--keep-cr',
             os.path.join(REPO, p)], cwd=d)
    for p in src.get('apply', []):
        # files the patch creates may be left from an earlier round
        txt = open(os.path.join(REPO, p), encoding='latin-1').read()
        for m in re.finditer(r'^--- /dev/null\n\+\+\+ b/(\S+)', txt, re.M):
            f = os.path.join(d, m.group(1))
            if os.path.exists(f):
                os.unlink(f)
        git(['apply', os.path.join(REPO, p)], cwd=d)
    if src.get('make'):
        print('%s: make %s' % (name, ' '.join(src['make'])))
        for t in src['make']:
            b = os.path.join(d, 'BIN', t)
            if os.path.exists(b):
                os.unlink(b)
        r = subprocess.run(['make'] + src.get('makeargs', []) + src['make'], cwd=d,
                           capture_output=not verbose, text=True)
        log = os.path.join(net.ext, name + '-build.log')
        if not verbose:
            open(log, 'w').write(r.stdout + r.stderr)
        if r.returncode:
            die('%s: make failed (%s)' % (name, log))
    with open(stamp, 'w') as f:
        f.write(rid + '\n')
    return d


# ---------------------------------------------------------------------------
# The stamper: tmux pipe-pane output and followed log files, kept raw (for
# matching) and as time-stamped lines (for arpa log).

TELNET_IAC = re.compile(rb'\xff[\xfb-\xfe].|\xff[\xf0-\xfa]')


def clean_line(b):
    b = TELNET_IAC.sub(b'', b)
    s = b.decode('latin-1')
    s = re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', s)
    return ''.join(c for c in s if c == '\t' or ' ' <= c < '\177')


def stamp_stream(read, base, follow_file=None):
    raw = open(base + '.raw', 'ab', buffering=0)
    log = open(base + '.log', 'a', buffering=1)
    pending = b''
    while True:
        b = read()
        if b is None:
            time.sleep(0.5)
            continue
        if not b:
            break
        raw.write(b)
        pending += b
        while b'\n' in pending:
            l, pending = pending.split(b'\n', 1)
            t = clean_line(l).rstrip()
            if t.strip():
                log.write('%s\t%s\n' % (now(), t))
    if pending.strip():
        log.write('%s\t%s\n' % (now(), clean_line(pending)))


def cmd_stamp(base):
    stamp_stream(lambda: os.read(0, 4096), base)


def cmd_follow(path, base):
    pos = 0
    state = {'pos': 0}
    def read():
        try:
            s = os.path.getsize(path)
        except OSError:
            return None
        if s < state['pos']:
            state['pos'] = 0
        if s == state['pos']:
            return None
        with open(path, 'rb') as f:
            f.seek(state['pos'])
            b = f.read(65536)
        state['pos'] += len(b)
        return b
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    stamp_stream(read, base)
