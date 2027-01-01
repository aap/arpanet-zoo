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

import compat  # noqa: F401  (Python 3.6: subprocess's capture_output=, text=; lib/compat.py)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARPA = os.path.join(REPO, 'arpa')
# the console stamper and the log followers (one per node, as long as it runs):
# only this module, not all of arpa (on a Raspberry Pi 14 MB a node -> 8 MB)
HELPER = ['python3', '-c', 'import sys; sys.path.insert(0, %r); import arpazoo; arpazoo.helper(sys.argv[1:])'
          % os.path.dirname(os.path.abspath(__file__))]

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
    'bridge':      15000,   # UDP (loopback), the line bridge's end toward IMP n's line k ("via", lib/arpalink.py)
    'link':        16000,   # UDP, that bridge's outward socket (unless "via" gives "listen"/"port")
    'aux':         17000,   # UDP (loopback), a host's link between two of its own processes (cages/ncc: k+4 too)
}

STATES = ('planned', 'historical', 'offline', 'down', 'starting', 'up', 'halted', 'stopping', 'unknown', 'unreachable')
# what can be seen of a foreign segment's nodes from here (doc/design.md)
FOREIGN_STATES = ('seen', 'reachable', 'silent', 'no route', 'unknown')


def die(msg, code=1):
    print('arpa: ' + msg, file=sys.stderr)
    sys.exit(code)


def now():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


# ---------------------------------------------------------------------------
# What this machine must have (arpa build checks it first; arpa up and the
# others say the same when tmux is missing).  Program: (what, Debian/Ubuntu,
# Fedora, Void package).
PACKAGES = {
    'tmux':   ('tmux (every node runs in a window of arpa\'s own tmux server)', 'tmux', 'tmux', 'tmux'),
    'git':    ('git (arpa build clones the simulators and tools)', 'git', 'git', 'git'),
    'make':   ('make', 'make', 'make', 'make'),
    'cc':     ('a C compiler, as cc (the simulators, linux-ncp, macro11)', 'gcc', 'gcc', 'gcc'),
    'telnet': ('telnet (arpa tty: a host\'s terminal lines)', 'telnet', 'telnet', 'inetutils-telnet'),
    'curl':   ('curl', 'curl', 'curl', 'curl'),
    'unzip':  ('unzip', 'unzip', 'unzip', 'unzip'),
    'rsync':  ('rsync', 'rsync', 'rsync', 'rsync'),
    'ssh':    ('ssh', 'openssh-client', 'openssh-clients', 'openssh'),
    # (not a program: a library's headers, asked for by a cage's missing_packages)
    'uv.h':   ('libuv with its headers (the Multics simulator, DPS8M)', 'libuv1-dev', 'libuv-devel', 'libuv-devel'),
}
BASICS = ('tmux', 'git', 'make', 'cc')
PY_MIN = (3, 6)          # 3.6 with lib/compat.py (Ubuntu 18.04)


def packages_line(progs):
    """'install them: Debian/Ubuntu apt install ...; Fedora dnf install ...; Void xbps-install ...'"""
    ps = [PACKAGES[p] for p in progs]
    def uniq(i):
        out = []
        for p in ps:
            if p[i] not in out:
                out.append(p[i])
        return ' '.join(out)
    return 'Debian/Ubuntu: sudo apt install %s; Fedora: sudo dnf install %s; Void: sudo xbps-install %s' % (
        uniq(1), uniq(2), uniq(3))


def distro():
    """Which of packages_line's three package systems this machine has:
    1 (apt), 2 (dnf), 3 (xbps), or None."""
    ids = ''
    try:
        for ln in open('/etc/os-release'):
            if ln.startswith(('ID=', 'ID_LIKE=')):
                ids += ' ' + ln.split('=', 1)[1].strip().strip('"').lower()
    except OSError:
        pass
    ids = ids.split()
    for i, names in ((1, ('debian', 'ubuntu', 'raspbian')), (2, ('fedora', 'rhel', 'centos')), (3, ('void',))):
        if any(x in names for x in ids):
            return i
    return None


def install_line(keys):
    """One command that installs the packages of PACKAGES' KEYS on this
    machine; packages_line's three when the system is not one of them."""
    i = distro()
    if i is None:
        return packages_line(keys)
    pk = []
    for k in keys:
        if PACKAGES[k][i] not in pk:
            pk.append(PACKAGES[k][i])
    return '%s %s' % (('', 'sudo apt install', 'sudo dnf install', 'sudo xbps-install')[i], ' '.join(pk))


def missing_programs(progs):
    return [p for p in progs if not shutil.which(p)]


def basic_needs():
    """What every use of arpa needs and this machine lacks: [message], or []."""
    out = []
    if sys.version_info < PY_MIN:
        out.append('Python %d.%d or newer (this is %s)' % (PY_MIN + (sys.version.split()[0],)))
    try:
        import lzma          # noqa: F401  (arpa images: the release files are tar.xz)
    except ImportError:
        out.append('Python\'s lzma module (arpa images unpacks .tar.xz; a python3 built without liblzma lacks it: '
                   'Debian/Ubuntu python3 normally has it; Void python3 has it)')
    miss = missing_programs(BASICS)
    if miss:
        out.append('%s.  %s' % ('; '.join(PACKAGES[p][0] for p in miss), packages_line(miss)))
    return out


_HAVE_TMUX = []


def need_tmux():
    """Die with the message of arpa build's check when there is no tmux."""
    if _HAVE_TMUX:
        return                  # (once found: not a search of PATH before every tmux command)
    if shutil.which('tmux'):
        _HAVE_TMUX.append(True)
    else:
        die('tmux is not installed: arpa runs every node in a window of its own tmux server (screen will not do).  '
            'Install it: %s' % packages_line(['tmux']))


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

# ---------------------------------------------------------------------------
# Profiles: named lists of overlay files (profiles.json, profiles.local.json),
# one of them current (RUNTIME/profile), so that the CLI and the web server
# agree on the description without ARPA_NETWORK.

PROFILE_FILES = ('profiles.json', 'profiles.local.json')


def local_file():
    p = os.path.join(REPO, 'network.local.json')
    return p if os.path.exists(p) else None


def base_runtime():
    """The runtime directory where the current profile is recorded: ARPA_RUN,
    else the "runtime" of network.json and network.local.json (a profile's
    overlays do not move it)."""
    if os.environ.get('ARPA_RUN'):
        return os.path.realpath(os.path.join(REPO, os.path.expanduser(os.environ['ARPA_RUN'])))
    run = 'run'
    for f in (os.path.join(REPO, 'network.json'), local_file()):
        if f:
            try:
                run = json.load(open(f)).get('runtime', run)
            except (OSError, ValueError):
                pass
    return os.path.realpath(os.path.join(REPO, os.path.expanduser(run)))


def load_profiles(aliases=False):
    """{name: {"description", "overlays": [abs paths], "standalone", "file"}},
    and the default profile's name; with ALIASES also {old name: {"alias":
    name, "description"}}: names that profiles.json keeps for profiles that
    were merged into another (arpa use takes them, arpa profiles lists them
    apart)."""
    out, default, al = {}, None, {}
    for fn in PROFILE_FILES:
        p = os.path.join(REPO, fn)
        try:
            d = json.load(open(p))
        except FileNotFoundError:
            continue
        except ValueError as e:
            die('%s: %s' % (p, e))
        default = d.get('default', default)
        for name, pr in (d.get('profiles') or {}).items():
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,40}', name):
                die('%s: profile name %r: letters, digits, . _ -' % (p, name))
            pr = dict(pr)
            pr['file'] = p
            if pr.get('alias'):
                al[name] = pr
                out.pop(name, None)
                continue
            pr['overlays'] = [os.path.realpath(os.path.join(os.path.dirname(p), os.path.expanduser(f)))
                              for f in pr.get('overlays', [])]
            out[name] = pr
            al.pop(name, None)
    for name, a in al.items():
        if a['alias'] not in out:
            die('%s: profile %s is an alias of %r, which is no profile' % (a['file'], name, a['alias']))
    return (out, default, al) if aliases else (out, default)


def resolve_profile(name):
    """(the profile NAME stands for, the alias entry or None)."""
    _, _, al = load_profiles(aliases=True)
    if name in al:
        return al[name]['alias'], al[name]
    return name, None


def profile_pointer():
    return os.path.join(base_runtime(), 'profile')


def current_profile():
    """(name, how): the profile in RUNTIME/profile, else the default one."""
    profiles, default = load_profiles()
    try:
        name = open(profile_pointer()).read().strip()
    except OSError:
        name = None
    if name:
        real, al = resolve_profile(name)
        if al:
            return real, 'chosen (arpa use %s, an old name of %s)' % (name, real)
        return name, 'chosen (arpa use)'
    return default, 'the default'


def profile_files(name, profiles=None):
    """The description files of profile NAME: network.json (or, for a
    "standalone" profile, its first overlay), then network.local.json if it
    exists, then the (other) overlays."""
    if profiles is None:
        profiles, _ = load_profiles()
    if name not in profiles:
        die('no profile %r (arpa profiles)' % name)
    pr = profiles[name]
    ov = list(pr['overlays'])
    if pr.get('standalone'):
        if not ov:
            die('profile %s: "standalone" needs its description in "overlays"' % name)
        first, ov = ov[0], ov[1:]
    else:
        first = os.path.join(REPO, 'network.json')
    return [first] + ([local_file()] if local_file() else []) + ov


def default_files():
    env = os.environ.get('ARPA_NETWORK')
    if env:
        return [os.path.abspath(f) for f in env.split(':') if f]
    name, _ = current_profile()
    if name:
        profiles, _ = load_profiles()
        if name in profiles:
            return profile_files(name, profiles)
        print('arpa: warning: the current profile %r (%s) is not in profiles.json: network.json used' % (
            name, profile_pointer()), file=sys.stderr)
    files = [os.path.join(REPO, 'network.json')]
    if local_file():
        files.append(local_file())
    return files


def describe_source():
    """How the description was chosen: (profile name or None, words)."""
    if os.environ.get('ARPA_NETWORK'):
        return None, 'ARPA_NETWORK'
    name, how = current_profile()
    return name, how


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
        elif k in ('sources', 'settings', 'cages', 'machines', 'foreign') and isinstance(v, dict):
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


def inherit(d, data, fname):
    """"inherit": {"from": FILE, "keys": [KEY...]} in a description file:
    those top-level keys of FILE (relative to the file that says it) are
    merged first, as if FILE were an overlay that had only them.  The
    historical networks (networks/*.json) take "sources", "settings",
    "portoffset" and "runtime" from network.json this way, so that the
    pinned simulators and the runtime stay one."""
    inh = data.get('inherit')
    if not inh:
        return
    if not isinstance(inh, dict) or not inh.get('from') or not isinstance(inh.get('keys'), list):
        die('%s: "inherit" is {"from": FILE, "keys": [KEY...]}' % fname)
    src = os.path.realpath(os.path.join(os.path.dirname(fname), os.path.expanduser(inh['from'])))
    try:
        with open(src) as fh:
            base = json.load(fh)
    except (OSError, ValueError) as e:
        die('%s: "inherit" from %s: %s' % (fname, src, e))
    merge(d, {k: base[k] for k in inh['keys'] if k in base and k not in ('imps', 'hosts', 'lines')}, src)


def plan_live(d, imps, hosts):
    """Who runs what in a description (doc/historical.md, "Segments"):

    * "foreign": {NAME: {"file": ..., "imps": [N...]}}: the IMPs N are
      segment NAME's: placeholders (as {"number": N, "state": "foreign",
      "segment": NAME}), and so is every host on them, until NAME's export
      replaces them;
    * "live": {"imps": [N...], "machines": {MACHINE: [N...]}}: the IMPs N
      run here (active; on MACHINE if named there, with their hosts), every
      other IMP that is not foreign is dark ("historical": nobody runs it, its
      lines are down);
    * a host on a dark IMP is dark too (state "historical"), whatever it is.

    Returns {IMP number: segment} of the "foreign" lists.  Every host keeps
    its state of the files in "_state0" (its tier: Node.tier)."""
    for h in hosts:
        h.setdefault('_state0', h.get('state', 'active'))
    fimps = {}
    for name, sc in (d.get('foreign') or {}).items():
        if not isinstance(sc, dict):
            continue
        for n in sc.get('imps') or []:
            if not isinstance(n, int):
                die('foreign segment %s: "imps" are IMP numbers' % name)
            if n in fimps and fimps[n] != name:
                die('IMP %d is in the "imps" of segments %s and %s' % (n, fimps[n], name))
            fimps[n] = name
    live = d.get('live')
    numbers = {e['number'] for e in imps}
    for n in fimps:
        if n not in numbers:
            imps.append({'number': n, 'state': 'foreign', 'segment': fimps[n]})
    where = {}
    if live is not None:
        if not isinstance(live, dict) or not isinstance(live.get('imps'), list):
            die('"live" is {"imps": [IMP numbers], "machines": {MACHINE: [IMP numbers]}}')
        for n in live['imps']:
            if n not in numbers:
                die('"live": no IMP %r in the description' % (n,))
            if n in fimps:
                die('"live": IMP %d is also segment %s\'s ("foreign")' % (n, fimps[n]))
        for m, ns in (live.get('machines') or {}).items():
            for n in ns:
                if n not in live['imps']:
                    die('"live": machine %s runs IMP %d, which is not in "imps"' % (m, n))
                where[n] = m
    for e in imps:
        n = e['number']
        if n in fimps:
            if e.get('state') != 'foreign':
                e['state'], e['segment'] = 'foreign', fimps[n]
        elif live is not None and e.get('state') != 'foreign':
            e['state'] = 'active' if n in live['imps'] else 'historical'
            if n in where:
                e['machine'] = where[n]
    state = {e['number']: e for e in imps}
    for h in hosts:
        i = state.get(h.get('imp'))
        if i is None or h.get('state') == 'offline':
            continue
        if i['number'] in fimps:
            if h.get('state') != 'foreign':
                h['state'], h['segment'] = 'foreign', fimps[i['number']]
        elif i.get('state') == 'historical' and h.get('state', 'active') in ('active', 'planned'):
            h['state'] = 'historical'
        elif i['number'] in where and not h.get('machine'):
            h['machine'] = where[i['number']]
    return fimps


def _own_names():
    """This computer's names and addresses, lower case, without loopback."""
    import socket
    names = set()
    try:
        h = socket.gethostname().lower()
        names.update((h, h.split('.')[0], h.split('.')[0] + '.local'))
    except OSError:
        return names
    for fam, probe in ((socket.AF_INET, '192.0.2.1'), (socket.AF_INET6, '2001:db8::1')):
        try:                                   # the address a route out would use; sends nothing
            with socket.socket(fam, socket.SOCK_DGRAM) as k:
                k.connect((probe, 9))
                names.add(k.getsockname()[0].lower())
        except OSError:
            pass
    try:
        names.update(a[4][0].lower() for a in socket.getaddrinfo(socket.gethostname(), None))
    except OSError:
        pass
    return {n for n in names if n and n not in ('localhost', '::1') and not n.startswith('127.')}


def local_ipv4():
    """This computer's IPv4 addresses (`ip -4 -o addr`), or None when that
    cannot be told."""
    try:
        r = subprocess.run(['ip', '-4', '-o', 'addr', 'show'], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    out = set()
    for l in r.stdout.splitlines():
        w = l.split()
        if 'inet' in w and w.index('inet') + 1 < len(w):
            out.add(w[w.index('inet') + 1].split('/')[0])
    return out


def route_source(dest):
    """The source address this computer's route to DEST uses (what `ip -4
    route get DEST` says as "src"), None without a route.  Sends nothing."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as k:
            k.connect((dest, 9))
            return k.getsockname()[0]
    except (OSError, ValueError):
        return None


def udp_local_addresses():
    """{port: {local IPv4 address}} of this computer's UDP sockets
    (/proc/net/udp): a simulator's socket that was connected to its peer
    keeps the source address it got then."""
    out = {}
    try:
        lines = open('/proc/net/udp').read().splitlines()[1:]
    except OSError:
        return out
    for l in lines:
        w = l.split()
        if len(w) < 3 or ':' not in w[1]:
            continue
        a, p = w[1].split(':')
        try:
            ip = '.'.join(str(int(a[i:i + 2], 16)) for i in (6, 4, 2, 0))
            out.setdefault(int(p, 16), set()).add(ip)
        except ValueError:
            continue
    return out


def stale_sockets(config):
    """{'mi2': why} for the attach -u lines of a simulator's CONFIG (an
    IMP's started.simh) to another computer whose socket here sends from an
    address this computer no longer reaches that peer from (see the IMP
    cage's stale_sockets)."""
    socks = None
    out = {}
    for m in re.finditer(r'^\s*attach\s+-u\s+(\w+)\s+(\d+):([\d.]+):(\d+)', config, re.M | re.I):
        iface, lport, host = m.group(1).lower(), int(m.group(2)), m.group(3)
        if host.startswith('127.'):
            continue
        if socks is None:
            socks = udp_local_addresses()
        bound = [a for a in socks.get(lport, ()) if a != '0.0.0.0']
        now = route_source(host)
        if bound and now and now not in bound:
            out[iface] = 'to %s: its socket sends from %s, but this machine reaches %s from %s now ' \
                         '(its address changed since the IMP started): restart it' % (host, bound[0], host, now)
    return out


_NOTES = {}


def machine_notes(net, every=10):
    """address_notes of this machine (several machines only), looked at
    at most every EVERY s (an `ip` call)."""
    if len(net.machines) < 2:
        return []
    key = (id(net), net.here.name)
    t, notes = _NOTES.get(key, (0, None))
    if notes is None or time.time() - t > every:
        notes = address_notes(net, net.here, local_ipv4(), route_source)
        _NOTES.clear()
        _NOTES[key] = (time.time(), notes)
    return list(notes)


def address_notes(net, m, have, src):
    """What is wrong with the addresses written for machine M, as seen on M:
    HAVE, M's IPv4 addresses (None: not known); SRC(ip), the source address
    M's route to ip uses.  One line each, with the cure."""
    notes = []
    where = os.path.basename((m.cfg.get('_file') or '') if isinstance(m.cfg, dict) else '') or 'the description'
    for p in net.machines.values():
        if p is m:
            continue
        written = m.addresses.get(p.name)
        if written == 'auto':
            continue                          # (resolved from the route: right by itself)
        try:
            dest = net.addr(m, p)
        except SystemExit:
            continue
        if dest.startswith('127.'):
            continue
        now = src(dest)
        if written:
            if now and now != written:
                fix = ('"%s": "auto" there (or "%s")' % (p, now)) if m.control else ('"%s": "%s" there' % (p, now))
                notes.append('machine %s reaches %s from %s now, but the description has %s send to %s '
                             '("addresses": {"%s": "%s"} of %s in %s): lines from %s die silently.  Cure: '
                             '%s, arpa gen, then restart the IMPs that show RESTART'
                             % (m, p, now, p, written, p, written, m, where, p, fix))
        elif m.address and not m.address.startswith('127.') and have is not None and m.address not in have:
            notes.append('machine %s has no address %s (its "address" in %s), which %s sends to: lines and '
                         'links from %s die silently.  Cure: its address (one of %s)%s, then arpa gen and restart '
                         'the IMPs that show RESTART'
                         % (m, m.address, where, p, p, ', '.join(sorted(a for a in have if not a.startswith('127.')))
                            or 'none', ', or "addresses": {"%s": "auto"}' % p if m.control else ''))
    return notes


class Machine:
    """A computer that runs nodes of this network (doc/design.md, Machines).
    The control machine is where `arpa` and `arpa web` are used; the others
    are driven over ssh (lib/arparemote.py)."""

    def __init__(self, name, cfg, net):
        self.name, self.cfg = name, cfg
        self.control = bool(cfg.get('control'))
        self.ssh = cfg.get('ssh') or name                 # the ssh destination
        self.address = cfg.get('address')                 # how other machines reach it (IPv4)
        # per peer machine, when it reaches this one at another address (a LAN and a VPN): {peer: IPv4}
        self.addresses = dict(cfg.get('addresses') or {})
        self.runtime = cfg.get('runtime')                 # None: the same path as on the control
        self.repo = cfg.get('repo') or '~/arpanet-zoo'    # the deployed checkout there
        self.python = cfg.get('python') or 'python3'
        self._offset = cfg.get('portoffset')
        self.net = net

    @property
    def offset(self):
        return self.net.base_offset if self._offset is None else int(self._offset)

    def __repr__(self):
        return self.name


class Node:
    """An IMP or a host, with everything derived from the description.  A
    foreign node (cfgstate 'foreign') belongs to somebody else's segment: it
    is known from that segment's export only, and nothing here administers it."""

    def __init__(self, net, cfg, kind):
        self.net, self.cfg, self.kind = net, cfg, kind
        self.cfgstate = cfg.get('state', 'active')
        # what the host is to this description, whatever its state now (doc/historical.md): runnable
        # (a cage), described (no cage yet), historical (context only, nothing to run)
        self.tier = cfg.get('tier') or ('runnable' if cfg.get('cage') else
                                        'historical' if cfg.get('_state0', self.cfgstate) == 'historical'
                                        else 'described') if kind == 'host' else None
        self.local = any(f != net.files[0] for f in cfg.get('_files', [net.files[0]]))
        self.foreign = cfg.get('segment') if self.cfgstate == 'foreign' else None
        if self.cfgstate == 'foreign' and not self.foreign:
            self.foreign = '?'
        if kind == 'imp':
            self.number = cfg['number']
            self.name = cfg.get('name', 'IMP %d' % self.number)
            self.id = 'imp%d' % self.number
            self.names = {self.id, 'imp-%d' % self.number, self.name.lower()}
            # (a bare number is a weak name: "4" is IMP 4, and host 0 of IMP 4
            # is also 4 octal)
            self.weak = {str(self.number)}
        else:
            self.name = cfg['name'].upper()
            self.id = self.name.lower()
            self.imp, self.index = cfg['imp'], cfg['host']
            if not 0 <= self.index <= 3:
                die('%s: host index %d (0-3)' % (self.name, self.index))
            self.number = self.index * 64 + self.imp       # the ARPANET host number
            self.octal = '%o' % self.number
            self.names = {self.id} | {n.lower() for n in cfg.get('nicknames', [])} \
                | {n.lower() for n in cfg.get('aliases', [])}
            self.weak = {self.octal}
        # an external host (cage "external", doc/design.md "External hosts"): a real machine
        # elsewhere, not run by arpa; its IMP's host interface sends to its "link_address"
        self.external = kind == 'host' and not self.foreign and cfg.get('cage') == EXTERNAL_CAGE
        self.link_address = None if kind == 'imp' or self.foreign else link_address_of(self.name, cfg)
        if self.foreign:
            self.machine = None
        else:
            self.machine = cfg.get('machine') or net.control.name
            if self.external and self.imp in net.impnum and not net.impnum[self.imp].foreign:
                # judged (and its ports counted) where its IMP runs: that machine's agent
                # reads the IMP's ready line, and the ports are that machine's
                self.machine = net.impnum[self.imp].machine
            if self.machine not in net.machines:
                die('%s: no machine %r in "machines"' % (self.name, self.machine))
        # where its files are: its own runtime directory on the machine that
        # runs it; on the control, a mirror of a remote node's logs
        self.home = os.path.join(net.run, 'nodes', self.id)     # its directory where it runs
        if self.here or self.foreign:
            self.dir = self.home
        else:
            self.dir = os.path.join(net.run, 'machines', self.machine, 'nodes', self.id)

    @property
    def mach(self):
        return self.net.machines.get(self.machine) if self.machine else None

    @property
    def here(self):
        """Runs (if at all) on the machine this arpa runs on."""
        return self.machine is not None and self.machine == self.net.here.name

    def get(self, k, d=None):
        return self.cfg.get(k, d)

    @property
    def active(self):
        return self.cfgstate == 'active'

    def port(self, cls):
        """The port of class CLS on the machine that binds it: a host's
        'imp-host' port is its IMP's end (the IMP's machine), all others are
        on the host's own machine."""
        if self.kind == 'imp':
            return self.net.port(cls, self.number, 0, self.mach)
        m = self.mach
        if cls == 'imp-host' and self.imp in self.net.impnum and not self.net.impnum[self.imp].foreign:
            m = self.net.impnum[self.imp].mach
        return self.net.port(cls, self.imp, self.index, m)

    def label(self):
        if self.kind == 'imp':
            return self.name
        return '%s (%s)' % (self.name, self.octal)

    def __repr__(self):
        return self.id


EXTERNAL_CAGE = 'external'
EXTERNAL_REFUSAL = 'external host: it runs on its own machine'


def ipv4_literal(s):
    """S if it is an IPv4 address in dotted decimal (four numbers 0-255), else None."""
    if not isinstance(s, str) or not re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', s):
        return None
    return s if all(int(x) <= 255 and (x == '0' or not x.startswith('0')) for x in s.split('.')) else None


def link_address_of(name, cfg):
    """A host entry's "link_address": the IPv4 address its IMP's host
    interface sends to (an external host: the real machine).  "address" at
    host level is taken as the same (Oscar Vermeulen's arpatest overlays say
    so; ours say "link_address", because a host's address is its ARPANET
    address, IMP and host).  None when the entry has neither."""
    la, syn = cfg.get('link_address'), cfg.get('address')
    if syn is not None:
        if not isinstance(syn, str):
            die('%s: "address" in a host entry is its link address (an IPv4 literal, the same as "link_address"); '
                'its ARPANET address is "imp" and "host"' % name)
        if la is not None and la != syn:
            die('%s: "link_address" %s and "address" %s differ (they are one thing: give only "link_address")' % (
                name, la, syn))
        la = syn
    if la is None:
        return None
    if not ipv4_literal(la):
        die('%s: link address %r is not an IPv4 literal (such as 192.0.2.10)' % (name, la))
    return la


SEGMENT_FORMAT = 'arpanet-zoo-segment'


def load_segment(name, path):
    try:
        with open(path) as f:
            d = json.load(f)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as e:
        die('foreign segment %s: %s: %s' % (name, path, e))
    if isinstance(d, dict) and d.get('format') == 'arpanet-zoo-view':
        return d            # arpa export --full: a bundle of segments (lib/arpaview.py)
    if not isinstance(d, dict) or d.get('format') != SEGMENT_FORMAT:
        die('foreign segment %s: %s is not an arpa export ("format": "%s")' % (name, path, SEGMENT_FORMAT))
    return d


class Net:
    def __init__(self, files=None):
        self.profile, self.profile_how = describe_source() if not files else (None, 'explicit files')
        self.files = files or default_files()
        d = {}
        for k, f in enumerate(self.files):
            try:
                with open(f) as fh:
                    data = json.load(fh)
            except FileNotFoundError:
                die('no such network file: ' + f)
            except json.JSONDecodeError as e:
                die('%s: %s' % (f, e))
            if k == 0:
                # the cage each host has in the description itself: an external host's own system
                # (its "native" cage) when its overlay does not say ("native_cage")
                self.base_cages = {h['name'].upper(): h.get('cage') for h in data.get('hosts', [])
                                   if isinstance(h, dict) and h.get('name')}
            inherit(d, data, os.path.abspath(f))
            merge(d, data, os.path.abspath(f))
        self.d = d
        # a historical network (networks/*.json, doc/historical.md): dark nodes, tiers, islands
        self.historical = 'live' in d or 'history' in d
        self.name = d.get('name', 'arpanet')
        off = os.environ.get('ARPA_PORTOFFSET')
        self.base_offset = int(off) if off not in (None, '') else int(d.get('portoffset', 0))
        # machines; without a table, one implicit control machine
        self.machines = {}
        for name, c in (d.get('machines') or {}).items():
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,30}', name):
                die('machine name %r: letters, digits, . _ -' % name)
            self.machines[name] = Machine(name, c, self)
        ctl = [m for m in self.machines.values() if m.control]
        if len(ctl) > 1:
            die('more than one control machine: %s' % ', '.join(m.name for m in ctl))
        if not ctl:
            if 'local' in self.machines:
                die('machine "local" is the implicit control machine; mark one machine "control": true')
            self.machines['local'] = Machine('local', {'control': True, 'address': '127.0.0.1'}, self)
            ctl = [self.machines['local']]
        self.control = ctl[0]
        for m in self.machines.values():
            for peer, a in m.addresses.items():
                if peer not in self.machines or peer == m.name:
                    die('machine %s: "addresses" names %r, which is not another machine of "machines"' % (m, peer))
                if a == 'auto':
                    if not m.control:
                        die('machine %s: "addresses" of %s is "auto": only the control machine\'s may be (it is '
                            'resolved where arpa gen runs); write the address' % (m, peer))
                    continue
                if not ipv4_literal(a):
                    die('machine %s: "addresses" of %s is %r, not an IPv4 literal (or "auto")' % (m, peer, a))
        here = os.environ.get('ARPA_MACHINE') or self.control.name
        if here not in self.machines:
            die('ARPA_MACHINE=%s: no such machine in "machines"' % here)
        self.here = self.machines[here]
        self.wrong_side = None if os.environ.get('ARPA_MACHINE') else self._wrong_side()
        self.offset = self.here.offset
        run = os.environ.get('ARPA_RUN') or (self.here.runtime if not self.here.control and self.here.runtime
                                              else d.get('runtime', 'run'))
        self.run = os.path.realpath(os.path.join(REPO, os.path.expanduser(run)))
        self.ext = os.path.join(self.run, 'ext')
        self.gen = os.path.join(self.run, 'gen')
        self.sources = d.get('sources', {})
        self.settings = d.get('settings', {})
        self.segments = {}
        imps = list(d.get('imps', []))
        hosts = list(d.get('hosts', []))
        self.fimps = plan_live(d, imps, hosts)
        import arpalink
        import arpaview
        self.links = arpalink.load_links()
        self.import_segments(imps, hosts)
        # the segments our joining lines' bridges have learned (lib/arpaview.py): foreign as well
        arpaview.import_learned(self, imps, hosts, d.get('lines', []))
        self.imps = [Node(self, c, 'imp') for c in imps]
        self.impnum = {}
        for i in self.imps:
            if i.number in self.impnum:
                die('IMP %d twice' % i.number)
            self.impnum[i.number] = i
        self.hosts = [Node(self, c, 'host') for c in hosts]
        self.lines = []
        count = {}
        for c in d.get('lines', []):
            a, b = c['imps']
            for n in (a, b):
                if n not in self.impnum:
                    die('line %s: no IMP %d (a foreign IMP needs its segment imported, or a placeholder '
                        '{"number": %d, "state": "foreign"})' % (c['imps'], n, n))
            fa, fb = self.impnum[a].foreign, self.impnum[b].foreign
            if fa and fb and ('live' in d or a in self.fimps and b in self.fimps):
                # both IMPs are another segment's (named in "foreign": {"imps"}, or imported into a
                # historical description): their line, on our map only
                self.lines.append({'a': a, 'b': b, 'ka': None, 'kb': None, 'cfg': c, 'state': 'foreign',
                                   'border': False, 'foreign': fa if fa == fb else fa + '/' + fb, 'far': None,
                                   'local': True})
                continue
            if fa and fb:
                die('line %s: both IMPs are foreign: that line is in their description, not ours' % c['imps'])
            for n in (a, b):
                if self.impnum[n].foreign:
                    continue
                count[n] = count.get(n, 0) + 1
                if count[n] > 5:
                    die('IMP %d: more than five modem lines' % n)
            line = {'a': a, 'b': b, 'ka': None if fa else count[a], 'kb': None if fb else count[b], 'cfg': c,
                    'state': c.get('state', 'active'), 'border': bool(fa or fb), 'foreign': None, 'far': None,
                    'local': any(f != self.files[0] for f in c.get('_files', [self.files[0]])),
                    'via': self.line_via(c, a, b)}
            if line['border']:
                f, o = (a, b) if fa else (b, a)
                line['far'] = self.border_end(self.impnum[f], o)
            self.lines.append(line)
        # the foreign segments' own lines, for the map only (and the lines between two of them that a
        # learned segment declares as its border)
        pairs = {tuple(sorted((ln['a'], ln['b']))) for ln in self.lines}
        for seg in self.segments.values():
            for c in seg['data'].get('lines', []) + (seg['data'].get('border', []) if seg.get('learned') else []):
                a, b = (c.get('imps') or [None, None])[:2]
                if a in self.impnum and b in self.impnum and self.impnum[a].foreign and self.impnum[b].foreign \
                        and tuple(sorted((a, b))) not in pairs:
                    pairs.add(tuple(sorted((a, b))))
                    self.lines.append({'a': a, 'b': b, 'ka': None, 'kb': None, 'cfg': c, 'state': 'foreign',
                                       'border': False, 'foreign': seg['name'], 'far': None, 'local': True})
        self.check()
        self._cages = {}

    def line_via(self, c, a, b):
        """The "via" of the line between A and B (lib/arpalink.py): from the
        description, else from a link in links.local.json for that line.
        "via": false in the description: a plain line, whatever links.local.json
        has for it (a profile in which the line does not go through a bridge)."""
        import arpalink
        via = c.get('via')
        if via is False:
            return None
        where = 'line %d-%d' % (a, b)
        if via is None:
            for e in self.links.get('links', {}).values():
                if sorted(e.get('line') or []) == sorted([a, b]) and e.get('via'):
                    if via is not None:
                        die('%s: two links in %s (arpa link show; arpa link forget ID)' % (
                            where, arpalink.links_path()))
                    via = e['via']
        if via is None:
            return None
        arpalink.check_via(via, where)
        return {k: v for k, v in via.items() if not k.startswith('_')}

    # -- foreign segments
    def import_segments(self, imps, hosts):
        """Put the IMPs and hosts of every imported segment ("foreign":
        {NAME: {"file": ...}}) into IMPS and HOSTS, as foreign nodes.  A
        placeholder of ours ("state": "foreign") gives way to the import; any
        other entry of ours with the same IMP number, host name or address is
        a conflict between the two segments."""
        for name, sc in (self.d.get('foreign') or {}).items():
            if not isinstance(sc, dict) or not sc.get('file'):
                die('foreign segment %s: give "file" (an arpa export of that segment)' % name)
            path = os.path.join(os.path.dirname(sc.get('_file') or self.files[0]), os.path.expanduser(sc['file']))
            data = load_segment(name, path)
            bundle = None
            if data is not None and data.get('format') == 'arpanet-zoo-view':
                bundle, data = data, {}       # its segments are imported like learned ones (arpaview)
            self.segments[name] = {'name': name, 'file': path, 'data': data or {}, 'cfg': sc, 'missing': data is None,
                                   'bundle': bundle}
            data = data or {}
            def ours(lst, key, val):
                for e in lst:
                    if key(e) == val:
                        return e
                return None
            for e in data.get('imps', []):
                n = e['number']
                mine = ours(imps, lambda x: x['number'], n)
                if mine is not None:
                    # (an IMP of ours that is historical, dark, gives way like a placeholder)
                    if mine.get('state') not in ('foreign', 'historical') or \
                            (mine.get('state') == 'foreign' and mine.get('segment', name) != name):
                        die('IMP %d is ours (%s, %s) and also in segment %s (%s): two segments cannot both '
                            'have it' % (n, os.path.basename(mine.get('_file', '?')), mine.get('state', 'active'),
                                         name, path))
                    imps.remove(mine)
                imps.append({'number': n, 'name': e.get('name') or 'IMP %d' % n, 'site': e.get('site'),
                             'state': 'foreign', 'segment': name, 'their_state': e.get('state', 'active'),
                             'note': e.get('note'), '_file': path, '_files': [path]})
            for e in data.get('hosts', []):
                nm = e['name'].upper()
                mine = ours(hosts, lambda x: x['name'].upper(), nm)
                if mine is not None:
                    if mine.get('state') not in ('foreign', 'historical') or \
                            (mine.get('state') == 'foreign' and mine.get('segment', name) != name):
                        die('host %s is ours (%s) and also in segment %s (%s)' % (
                            nm, os.path.basename(mine.get('_file', '?')), name, path))
                    hosts.remove(mine)
                for h in [h for h in hosts if h.get('state') == 'historical' and (h['imp'], h['host']) ==
                          (e['imp'], e['host'])]:
                    hosts.remove(h)     # a historical host where their host is: theirs wins
                for h in hosts:
                    if h.get('state', 'active') not in ('offline', 'foreign') and \
                            (h['imp'], h['host']) == (e['imp'], e['host']):
                        die('address conflict: our %s and %s of segment %s are both host %d on IMP %d' % (
                            h['name'], nm, name, e['host'], e['imp']))
                c = {k: e.get(k) for k in ('nicknames', 'type', 'os', 'hardware', 'note')
                     if e.get(k) is not None}
                c.update({'name': nm, 'imp': e['imp'], 'host': e['host'], 'state': 'foreign', 'segment': name,
                          'their_state': e.get('state', 'active'), 'server': e.get('server', True),
                          'user': e.get('user', True), 'new': e.get('new', True), 'table': e.get('table', True),
                          '_file': path, '_files': [path]})
                hosts.append(c)

    def border_end(self, fimp, ours):
        """(address, port) of the far end of the line from our IMP OURS to
        the foreign IMP FIMP, from its segment's export; None if they have
        not declared it."""
        seg = self.segments.get(fimp.foreign)
        if not seg:
            return None
        for b in seg['data'].get('border', []):
            if b.get('imps') == [fimp.number, ours] and b.get('address') and b.get('port'):
                return (b['address'], int(b['port']))
        return None

    def border_decl(self, fimp, ours):
        """The foreign segment's border entry for the line FIMP-OURS, or None."""
        seg = self.segments.get(fimp.foreign)
        for b in (seg['data'].get('border', []) if seg else []):
            if b.get('imps') == [fimp.number, ours]:
                return b
        return None

    def check(self):
        seen = {}
        for n in self.imps + self.hosts:
            for nm in n.names:
                if nm in seen and seen[nm] is not n:
                    die('name %r used by %s and %s%s' % (nm, seen[nm], n,
                        ' (segment %s)' % (n.foreign or seen[nm].foreign) if n.foreign or seen[nm].foreign else ''))
                seen[nm] = n
        addr = {}
        for h in self.hosts:
            if h.cfgstate == 'offline':
                continue
            if (h.imp, h.index) in addr:
                die('%s and %s both at IMP %d host %d' % (addr[(h.imp, h.index)], h, h.imp, h.index))
            addr[(h.imp, h.index)] = h
            if h.foreign:
                if h.imp in self.impnum and not self.impnum[h.imp].foreign:
                    die('%s of segment %s is on our IMP %d' % (h, h.foreign, h.imp))
                continue
            if h.active and h.imp not in self.impnum:
                die('%s: no IMP %d in the network' % (h, h.imp))
            if h.active and not self.impnum[h.imp].active:
                die('%s is active but IMP %d is %s' % (h, h.imp, self.impnum[h.imp].cfgstate))
            if h.active and h.external and not h.link_address:
                die('%s is an external host (cage "external") without a link address: its IMP would not know '
                    'where to send (arpa external %s ADDRESS, or "link_address" in its entry)' % (h.name, h.id))
        # machines that talk to other machines need an address
        for ln in self.lines:
            if ln['foreign'] or not self.line_active(ln) or ln['border'] or ln.get('via'):
                continue
            ma, mb = self.impnum[ln['a']].mach, self.impnum[ln['b']].mach
            if ma is not mb:
                for m in (ma, mb):
                    if not m.address:
                        die('machine %s needs an "address" (line %d-%d crosses machines)' % (m, ln['a'], ln['b']))
        for h in self.hosts:
            if h.active and h.mach is not self.impnum[h.imp].mach:
                for m in (h.mach, self.impnum[h.imp].mach):
                    if not m.address:
                        die('machine %s needs an "address" (%s and its IMP are on different machines)' % (m, h))
        for ln in self.lines:
            if ln['border'] and self.line_active(ln) and not ln.get('via'):
                o = self.impnum[ln['a']] if not self.impnum[ln['a']].foreign else self.impnum[ln['b']]
                if not o.mach.address:
                    die('machine %s needs an "address": its IMP %d has a line to another segment' % (o.mach, o.number))
        # ports of the foreign segments that live on one of our computers
        mine = self.udp_ports()
        for seg in self.segments.values():
            if seg.get('learned'):
                continue        # (their "udp" is not passed on: arpaview.clean_export)
            for a, ports in (seg['data'].get('udp') or {}).items():
                for m, pm in mine.items():
                    if self.machines[m].address == a or (a == '127.0.0.1' and self.machines[m].address in (None, '127.0.0.1')):
                        both = sorted(set(pm) & set(ports))
                        if both:
                            die('port conflict with segment %s on %s: UDP %s are used by both (move one of '
                                'them with "portoffset")' % (seg['name'], a, ', '.join(map(str, both[:8]))))

    def udp_ports(self):
        """{machine: [UDP ports our nodes bind there]}"""
        out = {}
        for ln in self.lines:
            if ln['foreign'] or ln['state'] != 'active':
                continue
            for n, k in ((ln['a'], ln['ka']), (ln['b'], ln['kb'])):
                imp = self.impnum[n]
                if k is not None and imp.active:
                    out.setdefault(imp.machine, []).append(self.port('modem', n, k, imp.mach))
                    if ln.get('via'):
                        v = ln['via']
                        out[imp.machine].append(self.port('bridge', n, k, imp.mach))
                        out[imp.machine].append(v['listen'] if 'listen' in v else
                                                v.get('port') or self.port('link', n, k, imp.mach))
        for h in self.hosts:
            if h.active:
                out.setdefault(self.impnum[h.imp].machine, []).append(h.port('imp-host'))
                if not h.external:          # (an external host's end is on its own machine)
                    out.setdefault(h.machine, []).append(h.port('host-imp'))
        return out

    def warnings(self):
        w = []
        up = sorted(i.number for i in self.imps if i.active or i.foreign)
        for h in self.hosts:
            if not h.active or h.index != 0:
                continue
            # the IMPs' status reports (cages/imp, run/gen/impN.simh): to
            # host 0 of IMP 5 while it runs, else to host 0 of the lowest-
            # numbered other IMP that is up (the two lowest can get them)
            if 5 in up:
                if h.imp == 5 and not h.get('ncc'):
                    w.append('%s is host 0 of IMP 5: while IMP 5 runs, every IMP sends its status reports '
                             'there (the NCC\'s host; "ncc": true if that is what it is)' % h)
            elif h.imp in up[:2]:
                w.append('%s is host 0 of IMP %d: with IMP 5 down the IMPs send their status reports to host 0 '
                         'of the lowest-numbered IMP that is up (doc/design.md)' % (h, h.imp))
        import arpaview
        for c in self.view.get('conflicts', []):
            w.append('conflict: %s is claimed by segments %s: %s (arpa peers)' % (c['what'], ', '.join(c['segments']),
                                                                               c['action']))
        for r in self.view.get('rejected', []):
            if 'claims what is ours' in r['why']:
                w.append('segment %s (over line %s) not accepted: %s' % (r['segment'], r['line'], r['why']))
        for m in self.view.get('manual_wins', []):
            w.append('segment %s: the manual file %s wins over the description line %s brings (remove it to '
                     'follow the line)' % (m['name'], m['file'], m['line']))
        w += ['host tables: ' + x for x in arpaview.table_warnings(self)]
        for sg in self.segments.values():
            if sg['missing']:
                w.append('foreign segment %s: no file %s yet (their arpa export); its placeholders stand, '
                         'the lines to it stay off' % (sg['name'], sg['file']))
        for ln in self.lines:
            if ln.get('via') and ln['state'] == 'active' and not ln['foreign']:
                vid = ln['via']['id']
                if not (self.links.get('links', {}).get(vid) or {}).get('secret'):
                    w.append('line %d-%d: no secret for link %s in links.local.json (arpa link new / add): '
                             'its bridge cannot start' % (ln['a'], ln['b'], vid))
                if ln['border']:
                    f = ln['a'] if self.impnum[ln['a']].foreign else ln['b']
                    o = ln['b'] if f == ln['a'] else ln['a']
                    bd = self.border_decl(self.impnum[f], o)
                    if bd is not None and not bd.get('via'):
                        w.append('line %d-%d: we go through a bridge (link %s), segment %s connects its IMP '
                                 'directly: both ends must do the same' % (ln['a'], ln['b'], vid,
                                                                           self.impnum[f].foreign))
                    elif bd is not None and bd['via'].get('id') != vid:
                        w.append('line %d-%d: our link id %s, theirs %s: both ends must use the same' % (
                            ln['a'], ln['b'], vid, bd['via'].get('id')))
                continue
            if ln['border'] and ln['state'] == 'active' and ln['far'] is None and \
                    self.impnum[ln['b'] if self.impnum[ln['a']].foreign else ln['a']].active:
                f = ln['a'] if self.impnum[ln['a']].foreign else ln['b']
                w.append('line %d-%d: segment %s has not declared its end (their export has no border '
                         'line %d-%d yet): the line stays off' % (ln['a'], ln['b'], self.impnum[f].foreign,
                                                                f, ln['b'] if f == ln['a'] else ln['a']))
        return w

    def port(self, cls, n, k, machine=None):
        off = machine.offset if machine is not None else self.offset
        return PORTS[cls] + 100 * k + n + off

    def addr(self, frm, to):
        """The address machine FRM sends to, to reach machine TO (names or
        Machines): loopback on one machine, else TO's address for FRM
        ("addresses": {FRM: ...}, a machine that FRM reaches over another
        network than the rest), else TO's "address"."""
        frm = frm.name if isinstance(frm, Machine) else frm
        to = to.name if isinstance(to, Machine) else to
        if frm == to:
            return '127.0.0.1'
        a = self.machines[to].addresses.get(frm) or self.machines[to].address
        if a == 'auto':
            a = self.auto_address(to, frm)
        if not a:
            die('machine %s has no "address"' % to)
        return a

    def auto_address(self, m, peer):
        """The address machine M (the control) is reached at from PEER when
        its "addresses" say "auto": the source address of M's route to PEER
        (a VPN that renumbers M needs no edit; arpa gen gives PEER's IMPs the
        new one).  Resolved on M; on another machine it comes with the
        agent's request (ARPA_AUTO_ADDRESSES)."""
        cache = self.__dict__.setdefault('_auto', {})
        if (m, peer) in cache:
            return cache[(m, peer)]
        env = os.environ.get('ARPA_AUTO_ADDRESSES')
        a = None
        if env:
            try:
                a = json.loads(env).get(m, {}).get(peer)
            except ValueError:
                a = None
        if a is None and m == self.here.name:
            dest = self.addr(m, peer)
            a = route_source(dest)
            if a is None:
                die('machine %s: "addresses" of %s is "auto", but this machine has no route to %s (%s)'
                    % (m, peer, peer, dest))
        if a is None:
            die('machine %s: "addresses" of %s is "auto", which is resolved on %s (the control): run this '
                'through it' % (m, peer, m))
        cache[(m, peer)] = a
        return a

    def auto_addresses(self):
        """{machine: {peer: address}} of the "auto" addresses resolved here,
        for the agents' requests (the other machines must give their IMPs
        the same)."""
        out = {}
        for m in self.machines.values():
            for peer, a in m.addresses.items():
                if a == 'auto' and m is self.here:
                    try:
                        out.setdefault(m.name, {})[peer] = self.auto_address(m.name, peer)
                    except SystemExit:
                        pass
        return out

    def find(self, name):
        name = name.lower()
        for n in self.imps + self.hosts:
            if name in n.names:
                return n
        for n in self.imps + self.hosts:
            if name in n.weak:
                return n
        die('no node %r (arpa list)' % name)

    def select(self, names, default_all=True, include_inactive=False):
        if not names or names == ['all']:
            if not default_all and not names:
                die('which node? (or "all")')
            return [n for n in self.imps + self.hosts if include_inactive or n.active]
        out = []
        for name in names:
            if name.startswith('@'):
                # @MACHINE: the active nodes that run there (arpa down @soma)
                if name[1:] not in self.machines:
                    die('no machine %r (machines: %s)' % (name[1:], ', '.join(self.machines)))
                out += [n for n in self.imps + self.hosts if n.active and not n.foreign and n.machine == name[1:]
                        and n not in out]
            else:
                n = self.find(name)
                if n not in out:
                    out.append(n)
        return out

    def lines_of(self, imp):
        """(k, peer, peer's k or None, line) for IMP's modem lines (ours)."""
        out = []
        for ln in self.lines:
            if ln['foreign']:
                continue
            if ln['a'] == imp.number:
                out.append((ln['ka'], ln['b'], ln['kb'], ln))
            elif ln['b'] == imp.number:
                out.append((ln['kb'], ln['a'], ln['ka'], ln))
        return out

    def line_active(self, ln):
        if ln['foreign'] or ln['state'] != 'active':
            return False
        for n in (ln['a'], ln['b']):
            i = self.impnum[n]
            if i.foreign:
                # a line through bridges needs nothing from their export:
                # the bridges find each other (lib/arpalink.py)
                if ln['far'] is None and not ln.get('via'):
                    return False
            elif not i.active:
                return False
        return True

    def hosts_on(self, imp):
        return sorted([h for h in self.hosts if h.imp == imp.number and h.cfgstate != 'offline'],
                      key=lambda h: h.index)

    def table_hosts(self):
        """The hosts every system's table gets: ours (active or planned) and
        the foreign ones, in one order that does not depend on which segment
        or machine made the table (by host number)."""
        hs = [h for h in self.hosts if h.cfgstate in ('active', 'planned', 'foreign', 'historical')
              and h.get('table', True)]
        return sorted(hs, key=lambda h: (h.number, h.name))

    # -- cages
    def cage(self, node):
        if node.kind == 'imp':
            spec, base = 'imp', REPO
        else:
            spec = node.get('cage')
            base = os.path.dirname(node.get('_file') or self.files[0])
        return self.cage_spec(spec, base, node)

    def native_cage(self, node):
        """An external host's own cage (the system that runs on the real
        machine: where the zoo keeps its disks, how TELNET sends Return, its
        IMP interface's options): "native_cage" in its entry, else the cage
        the description itself gives it; None when neither says."""
        spec = node.get('native_cage') or self.base_cages.get(node.name)
        if not spec or spec == EXTERNAL_CAGE:
            return None
        try:
            return self.cage_spec(spec, os.path.dirname(self.files[0]), node)
        except SystemExit:
            return None

    def cage_spec(self, spec, base, node):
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

    def _wrong_side(self):
        """The machine of "machines" this computer is, when it is not the
        control: arpa is then being run by hand on a machine the description
        says the control drives, and would look for the control's nodes here
        and reach "the other machine", itself, over ssh.  None when all is
        well or nothing can be told (loopback names never count)."""
        others = [m for m in self.machines.values() if not m.control]
        if not others:
            return None
        own = _own_names()
        def ids(m):
            return {x.lower() for x in (m.ssh.split('@')[-1], m.address or '', m.name) + tuple(m.addresses.values())
                    if x}
        if ids(self.control) & own:
            return None
        for m in others:
            if ids(m) & own:
                return m
        return None

    def wrong_side_text(self):
        m = self.wrong_side
        return ('this computer is machine "%s" of this network, and the control is "%s": arpa and the web '
                'page belong on the control, which drives this machine over ssh.  Run here, arpa takes '
                "this computer for the control: it looks for the control's nodes here and shows them down."
                % (m.name, self.control.name))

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
        need_tmux()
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

    old = False         # a tmux before 3.0 (Ubuntu 18.04 has 2.6): no send-keys -H
    paste_s = True      # paste-buffer -S (newer tmux): control characters unchanged

    def send(self, name, data):
        hexes = ['%02x' % b for b in data]
        if not hexes:
            return
        if not Tmux.old:
            r = self.cmd('send-keys', '-t', self.target(name), '-H', *hexes)
            if r.returncode == 0 or 'unknown option' not in (r.stderr or ''):
                return
            Tmux.old = True
        # without -H: the bytes, unchanged, through a paste buffer of our own
        buf = 'arpa-keys-%d-%d' % (os.getpid(), threading.get_ident())
        r = subprocess.run(['tmux', '-S', self.sock, 'load-buffer', '-b', buf, '-'], input=bytes(data),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode == 0:
            # (-S: a newer tmux would show control characters as ^C, an old one lacks the option)
            if Tmux.paste_s:
                r = self.cmd('paste-buffer', '-d', '-r', '-S', '-b', buf, '-t', self.target(name))
                if r.returncode == 0 or 'unknown option' not in (r.stderr or ''):
                    return
                Tmux.paste_s = False
            self.cmd('paste-buffer', '-d', '-r', '-b', buf, '-t', self.target(name))

    def capture(self, name):
        return self.cmd('capture-pane', '-p', '-t', self.target(name)).stdout

    def kill_window(self, name):
        self.cmd('kill-window', '-t', self.target(name))

    def screen(self, name):
        """The window's screen: {'lines', 'cursor', 'width', 'height', 'dead',
        'cursor_visible'} (lines with SGR escapes), or None."""
        target = self.target(name)
        info = self.cmd('display-message', '-p', '-t', target,
                        '#{cursor_x} #{cursor_y} #{pane_width} #{pane_height} #{pane_dead} #{cursor_flag}')
        if info.returncode:
            return None
        w = (info.stdout.split() + ['0'] * 6)[:6]
        cap = self.cmd('capture-pane', '-p', '-e', '-t', target)
        if cap.returncode:
            return None
        lines = cap.stdout.split('\n')
        if lines and lines[-1] == '':
            lines.pop()
        h = int(w[3] or 0)
        lines = (lines + [''] * h)[:h] if h else lines
        return {'lines': lines, 'cursor': [int(w[0]), int(w[1])], 'width': int(w[2]),
                'height': h, 'dead': w[4] == '1', 'cursor_visible': w[5] == '1'}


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
        if self.at_sim():
            return True
        for _ in range(tries):
            m = self.mark()
            self.send(wru, 0)
            if self.wait(r'sim> ', 5, since=m):
                self.quiet(1, 5)
                return True
        return self.at_sim()

    def at_sim(self):
        """The simulator is at its sim> prompt already (it halted, or was
        left there): a WRU character typed at it is only echoed ("sim> ^E^E")
        and no new prompt comes.  Clears what was typed at the prompt."""
        if not re.search(r'sim> ?(\^[@-_])*$', self.tail(80).rstrip('\r\n')):
            return False
        self.send(b'\025', 0)
        return True


def _controlling_tty():
    """(in the child, after setsid) stdin, the pty, becomes the controlling
    terminal.  A simh built without SDL (no libsdl2-dev) makes its WRU
    character the terminal's VINTR and stops on the SIGINT that the line
    discipline sends to the terminal's foreground process group; without a
    controlling terminal there is none, the character is swallowed and the
    simulator never stops (arpa images fetch mit-ai's private boot on a
    machine without SDL: "no sim> prompt").  Built with SDL, simh reads the
    character itself and this changes nothing."""
    import fcntl
    import termios
    try:
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    except OSError:
        pass


class PtyConsole:
    """A simulator run on a pseudo-terminal, with the methods of Console that
    a cage's dialogues use, for a private boot before the node has a window
    (cages/its patch_telnet, cages/waits install)."""

    def __init__(self, argv, cwd, log):
        import pty
        import threading
        self.buf = b''
        self.lock = threading.Lock()
        self.logf = open(log, 'wb')
        self.master, slave = pty.openpty()
        self.p = subprocess.Popen(argv, cwd=cwd, stdin=slave, stdout=slave, stderr=slave,
                                  start_new_session=True, close_fds=True, preexec_fn=_controlling_tty)
        os.close(slave)
        self.pos = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                b = os.read(self.master, 4096)
            except OSError:
                return
            if not b:
                return
            with self.lock:
                self.buf += b
            self.logf.write(b)
            self.logf.flush()

    def _text(self, start):
        with self.lock:
            b = self.buf[start:] if start >= 0 else self.buf[start:]
        return b.decode('latin-1').replace('\0', '').replace('\177', '').replace('\007', '')

    def alive(self):
        return self.p.poll() is None

    def mark(self):
        with self.lock:
            self.pos = len(self.buf)
        return self.pos

    def text(self, since=None):
        return self._text(self.pos if since is None else since)

    def tail(self, n=300):
        return self._text(-n).replace('\r', '')

    def wait(self, pattern, timeout=30, since=None, flags=0):
        start = self.pos if since is None else since
        end = time.time() + timeout
        rx = re.compile(pattern, flags)
        while True:
            m = rx.search(self._text(start))
            if m:
                return m
            if time.time() > end or not self.alive():
                return None
            time.sleep(0.3)

    def quiet(self, secs=2, timeout=20):
        end = time.time() + timeout
        with self.lock:
            last = len(self.buf)
        t = time.time()
        while time.time() < end:
            time.sleep(0.3)
            with self.lock:
                n = len(self.buf)
            if n != last:
                last, t = n, time.time()
            elif time.time() - t >= secs:
                return True
        return False

    def send(self, text, delay=0.12):
        if isinstance(text, str):
            text = text.encode('latin-1')
        if delay <= 0:
            os.write(self.master, text)
            return
        for b in text:
            os.write(self.master, bytes([b]))
            time.sleep(delay)

    def simh_prompt(self, wru=b'\034', tries=2):
        for _ in range(tries):
            m = self.mark()
            self.send(wru, 0)
            if self.wait(r'sim> ', 5, since=m):
                self.quiet(1, 5)
                return True
        return False

    def close(self, timeout=20):
        try:
            self.p.wait(timeout)
        except subprocess.TimeoutExpired:
            pass

    def kill(self):
        if self.alive():
            self.p.kill()
            self.p.wait()
        try:
            os.close(self.master)
        except OSError:
            pass
        self.logf.close()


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

    def __init__(self, node, home=False):
        self.node = node
        self.file = os.path.join(node.home if home else node.dir, 'pid')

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
    tables = ()           # host-table formats this cage wants: 'tenex', 'tops20', 'elf', 'v6'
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

    def build_needs(self):
        """What build() needs and this machine lacks: messages naming the
        packages, or [] (asked before the cage's sources are fetched)."""
        return []

    def missing_packages(self):
        """Keys of PACKAGES for what build_needs() misses (arpa build's one
        install command at its start)."""
        return []

    # programs some commands of this cage call, not needed by build:
    # ((program, what for), ...); arpa build names the missing ones
    run_tools = ()

    def telnet_return(self, node):
        """How `arpa telnet` sends Return to a host of this cage over the new
        TELNET protocol: "crlf" (CR LF, ncp-telnet's own) or "crnul" (CR NUL).
        The host's "telnet_return" and `arpa telnet --crlf/--crnul` override."""
        return 'crlf'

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

    # -- ready-to-run images (arpa images; lib/arpaimages.py)
    image_kind = 'none'       # 'disk': installed disks to pack; 'seed': prebuilt in the repository; 'none'
    image_publish = False     # may a release carry them?  (settings.CAGE.publish_images overrides)
    image_why = 'this cage has no images'
    image_instead = ''        # how to install from scratch (instead of a fetch); default arpa install ID
    image_requires = ''       # for the manifest: what the image needs to run

    def image_policy(self, node):
        """{'kind', 'publish', 'why', 'instead', 'requires'} (lib/arpaimages.py)."""
        return {'kind': self.image_kind, 'publish': self.image_publish, 'why': self.image_why,
                'instead': (self.image_instead or 'arpa install {id}').replace('{id}', node.id),
                'requires': self.image_requires}

    image_node_files = ('installed-hosts', 'installed-hosts.txt')   # of the node's directory, packed along
    image_variant_key = None  # the host entry's key that chooses a variant of the disks (images.json "variant")

    def image_variant(self, node):
        """The variant of the node's disks its host entry asks for (images.json
        entries with that "variant"; cages/tenex128: "lds1"), or None."""
        return None

    def image_media(self, node):
        """The directory of the node's disks (default run/nodes/ID/media)."""
        return os.path.join(node.home, 'media')

    def image_pack(self, node, work):
        """([(member name, path)], {metadata for the manifest}) of the node's
        installed disks: members media/... and node/...; WORK is a scratch
        directory for copies that must be changed first.  Raises
        arpaimages.ImageError when it cannot.  Default: every file of
        image_media(node), and image_node_files."""
        m = self.image_media(node)
        out = [('media/' + f, os.path.join(m, f)) for f in sorted(os.listdir(m))
               if os.path.isfile(os.path.join(m, f)) and not os.path.islink(os.path.join(m, f))]
        out += [('node/' + f, os.path.join(node.home, f)) for f in self.image_node_files
                if os.path.isfile(os.path.join(node.home, f))]
        return out, {}

    def image_needs(self, node):
        """What the machine lacks before an image can be put in place (a
        message, e.g. "arpa build first"), or None."""
        return None

    def image_install(self, node, stage, entry):
        """Put the unpacked image (STAGE/media, STAGE/node) in place and mark
        the node installed; (ok, message).  Default: STAGE/media becomes
        image_media(node) (the old one goes), STAGE/node's files go to the
        node's directory."""
        m = self.image_media(node)
        old = m + '.old'
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(m):
            os.rename(m, old)
        os.rename(os.path.join(stage, 'media'), m)
        shutil.rmtree(old, ignore_errors=True)
        for f in os.listdir(os.path.join(stage, 'node')):
            os.replace(os.path.join(stage, 'node', f), os.path.join(node.home, f))
        mark_image(node, entry)
        return True, 'disks in %s' % m

    def image_seed(self, node):
        """kind 'seed': install the repository's prebuilt image; (ok, message)."""
        return False, 'no seed'

    def install_notes(self, node):
        """What arpa status says about the installed system (the setting
        asks for another installation, ...): [text]."""
        return []

    def image_origin(self, node):
        """How the installed system came: e.g. 'from image F', or ''."""
        try:
            return 'from image ' + open(os.path.join(node.home, 'installed-image')).read().split()[0]
        except (OSError, IndexError):
            return ''

    def not_installed(self, node):
        """Why the node cannot boot and what to type (arpa up, arpa status)."""
        hint = (self.image_instead or 'arpa install {id}').replace('{id}', node.id)
        try:
            import arpaimages
            if self.image_kind == 'disk' and arpaimages.policy(self.net, node)['publish'] and \
                    arpaimages.entry_for(arpaimages.load_manifest(), node):
                why = self.image_needs(node)
                hint = 'arpa images fetch %s (ready disks%s), or %s (from scratch)' % (
                    node.id, '; ' + why if why else '', hint)
        except Exception:
            pass
        return hint

    # -- arpa deploy (doc/cages.md): what a node of this cage needs on
    # another machine when the programs are built here and copied
    deploy_exclude = ()   # rsync exclude patterns for deploy_files

    def deploy_files(self):
        """Paths (under the runtime directory) of the programs and files a
        node of this cage needs to run, as built here."""
        return []

    def state_files(self, node):
        """Paths (under the runtime directory) of the node's own state: its
        disks, which move with it."""
        return []

    def submodule_sources(self):
        """{name: checkout} of further git sources the cage fetches itself
        (sent along by arpa deploy --sources as local mirrors)."""
        return {}


def mark_image(node, entry):
    """nodes/ID/installed-image: the image the node's disks came from (arpa
    install removes it)."""
    with open(os.path.join(node.home, 'installed-image'), 'w') as f:
        f.write('%s %s %s\n' % (entry['file'], entry['sha256'], entry.get('release') or ''))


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
         'ARPA_PORTOFFSET': n.mach.offset if n.mach else net.offset, 'ARPA_REPO': REPO,
         'ARPA_NETWORK': ':'.join(net.files), 'ARPA_MACHINE': n.machine or ''}
    if n.kind == 'imp':
        e.update({'ARPA_IMP': n.number, 'ARPA_CONSOLEPORT': n.port('imp-console')})
    else:
        imp = net.impnum.get(n.imp)
        imphost = net.addr(n.machine, imp.machine) if imp is not None and not imp.foreign and n.machine else '127.0.0.1'
        if n.external:
            # (nothing runs it here: what the real machine must be told, for whoever reads env.sh)
            imphost = imp_address(net, n)[0]
            e['ARPA_LINK_ADDRESS'] = n.link_address
        e.update({'ARPA_IMP': n.imp, 'ARPA_HOSTINDEX': n.index, 'ARPA_HOST': n.number,
                  'ARPA_HOSTOCT': n.octal,
                  'ARPA_IMPPORT': n.port('imp-host'), 'ARPA_HOSTPORT': n.port('host-imp'),
                  'ARPA_IMPHOST': imphost,
                  'ARPA_IMPLINK': '%d:%s:%d' % (n.port('host-imp'), imphost, n.port('imp-host')),
                  'ARPA_TTYPORT': n.port('tty'), 'ARPA_CONSOLEPORT': n.port('console'),
                  'ARPA_SYSTEM': n.get('system') or ''})
        for fmt in ('tenex', 'tops20', 'elf', 'v6'):
            e['ARPA_HOSTS_' + fmt.upper()] = os.path.join(net.gen, HOSTFILES[fmt])
    return e


# ---------------------------------------------------------------------------
# arpa gen: host tables, IMP configurations, node environments.

HOSTFILES = {'tenex': 'hosts-tenex.txt', 'tops20': 'hstnam-tops20.txt', 'elf': 'elftbl-hosts.m11',
             'v6': 'hnames-v6.txt'}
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
    # (a foreign name longer than ELF takes is left out: ELF reaches that host by number; arpaview
    # table_warnings says so; one of ours still stops gen)
    names = sorted({(n.upper(), h.octal) for h in hs for n in [h.name] + h.get('nicknames', [])
                    if not (h.foreign and len(n) > 12)})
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


V6_HNAMES_BYTES = 500     # what V6's hnconv/hnumcnv read of /usr/net/hnames (cages/v6)
V6_NAME_CHARS = 14        # a V6 file name: the /dev/net/NAME nodes


def v6_table_parts(net):
    """(lines, dropped): the lines of Unix V6's /usr/net/hnames, "NAME
    decimal-number", every host's name first (by number: number to name
    gives it), then the nicknames; nicknames left out (dropped) when the
    file would be longer than V6's programs read."""
    hs = [h for h in net.table_hosts() if h.number < 256 and len(h.name) <= V6_NAME_CHARS]
    first = ['%s %d' % (h.name.upper(), h.number) for h in hs]
    nicks = ['%s %d' % (n.upper(), h.number) for h in hs for n in h.get('nicknames', [])
             if len(n) <= V6_NAME_CHARS]
    size = sum(len(l) + 1 for l in first)
    keep, dropped = [], []
    for l in nicks:
        if size + len(l) + 1 <= V6_HNAMES_BYTES:
            keep.append(l)
            size += len(l) + 1
        else:
            dropped.append(l.split()[0])
    return first + keep, dropped


def v6_table(net):
    """Unix V6's /usr/net/hnames (cages/v6): the hosts' names with their
    decimal numbers; the v6 cage makes a /dev/net/NAME node for each."""
    return '\n'.join(v6_table_parts(net)[0]) + '\n'


HOST34 = {
    # IMP 3050's HOST34 word (location 1005): how its 7 interfaces are split
    # between modem lines and hosts.  0: 5 modems, 2 hosts; >0: 4 modems, 3
    # hosts; <0: 3 modems, 4 hosts.  (max modem line, max host interface + 1)
    '177774': (3, 4), '000004': (4, 3), '000000': (5, 2)}


def host34(net, imp):
    """The HOST34 value for IMP (its highest modem line and host interface in
    use); dies when no split fits."""
    ks = [k for k, peer, pk, ln in net.lines_of(imp) if k is not None and net.line_active(ln)]
    hs = [h.index for h in net.hosts_on(imp) if h.active]
    mk, mh = max(ks or [0]), max(hs or [-1]) + 1
    for v in ('177774', '000004', '000000'):
        m, h = HOST34[v]
        if mk <= m and mh <= h:
            return v, mk, mh
    die('IMP %d: modem line %d and host interface %d cannot both be served (IMP 3050: 5 modems + 2 hosts, '
        '4 + 3 or 3 + 4)' % (imp.number, mk, mh - 1))


IMP_DEPOSITS = """; HOST34 (1005): how the IMP's seven interfaces are split between modem
; lines and hosts: 0 = 5 modems/2 hosts, >0 = 4/3, <0 (177774) = 3/4.
; This IMP uses modem lines up to %(mk)d and host interfaces up to %(mh)d.
dep 1005 %(host34)s
; Two patches to the IMP program (IMP 3050 of Sep 1973; addresses from its
; listing, open-simh H316/tests/c-listing-ps.txt), as in tenex-zoo's net/imp.sh:
; 1. With the NCC's IMP (5) down, an IMP sends its reports to the discard
;    fake host, host 3, of an IMP that is up (BKWD1-BKWD3, the literal
;    DESTH+FORIMP at 3623): on an IMP with four real hosts that is a real
;    host (System C on IMP 49), and every report held up the traffic to it
;    for about 10 seconds.  The reports now go to host 0 of the lowest-
;    numbered other IMP that is up, which is not there and throws them away
;    at once.  So no real host may be host 0 of an IMP that gets them.
;    While IMP 5 runs (BBNIMP=5, BACKST: "1ST REPORT MUST GO TO NCC") the
;    reports go to real host 0 of IMP 5, the NCC's host, and this deposit
;    does not matter: keep host 0 of IMP 5 free unless it is an NCC.
dep 3623 000000
; 2. A priority message (TENEX sends its NCP control messages, link 0, as
;    priority) that overtakes a regular one waits on the destination's
;    message stack until its order number comes up (SRCSTK, 6512); here such
;    a message was never delivered, which lost RFCs and CLSs.  NOP at 6512
;    hands stacked priority messages on in message-number order, like the
;    regular ones.
dep 6512 101000
"""

# The IMP program's idle loop for SET CPU IDLE (patches/h316-idle.patch): IRS
# BACKX at 3360, executed once round the background loop.  Only if the code
# loaded is that program (impcode.simh deposits this word there).
IMP_IDLE_PC, IMP_IDLE_WORD = '03360', '025411'
IMP_IPS = 15000000          # settings.imp.ips: how fast the idling IMP runs (the 15% throttle gave ~15M here)
IMP_THROTTLE = '15%'        # settings.imp.throttle: without idling (as tenex-zoo's impconfig.simh)


def imp_speed(net, code_dir):
    """The lines of an IMP's configuration that set how the simulator spends
    the IMP's spare time: by default it idles in the background loop
    (settings.imp.idle), at settings.imp.ips instructions a second; else it
    runs throttled (settings.imp.throttle).  An H316 built before the idle
    patch rejects the two idle lines and keeps the throttle of impconfig.simh."""
    idle = net.setting('imp', 'idle', True)
    try:
        code = open(os.path.join(code_dir, 'impcode.simh')).read()
    except OSError:
        code = ''
    if idle and re.search(r'^de %s %s\s*$' % (IMP_IDLE_PC, IMP_IDLE_WORD), code, re.M):
        ips = int(net.setting('imp', 'ips', IMP_IPS))
        return ['; spare time: sleep in the background loop (IRS BACKX, %s) until an interrupt or a message;' %
                IMP_IDLE_PC,
                '; the machine runs at %d instructions a second, tied to the wall clock' % ips,
                'set cpu idle=%s' % IMP_IDLE_PC,
                'dep cpu idleips %d' % ips]
    thr = net.setting('imp', 'throttle', IMP_THROTTLE)
    return ['; spare time: %s' % ('throttled' if idle is False else
                                  'throttled (no idle address known for this IMP program)'),
            'set throttle %s' % thr]


def imp_config(net, imp, code_dir):
    h34, mk, mh = host34(net, imp)
    o = ['; IMP %d (%s), generated by arpa gen from the network description: do not edit' %
         (imp.number, imp.get('site', '')),
         'do %s' % os.path.join(code_dir, 'impconfig.simh'),
         'set imp num=%d' % imp.number,
         'do %s' % os.path.join(code_dir, 'impcode.simh'),
         IMP_DEPOSITS.rstrip('\n') % {'host34': h34, 'mk': mk, 'mh': mh - 1},
         'set hi1 disabled']
    for k, peer, pk, ln in net.lines_of(imp):
        p = net.impnum[peer]
        if not net.line_active(ln):
            why = ln['state'] if ln['state'] != 'active' else \
                ('segment %s has not declared its end' % p.foreign if p.foreign else 'IMP %d not active' % peer)
            o.append('; modem line %d to IMP %d: %s' % (k, peer, why))
            continue
        if ln.get('via'):
            import arpalink
            addr, port = '127.0.0.1', net.port('bridge', imp.number, k, imp.mach)
            o.append('; modem line %d to IMP %d%s through the line bridge on UDP %d (%s, link %s)' % (
                k, peer, ' of segment %s' % p.foreign if p.foreign else '', port,
                arpalink.describe(arpalink.bridge_config(net, imp, k, ln)), ln['via']['id']))
        elif p.foreign:
            addr, port = ln['far']
            o.append('; modem line %d to IMP %d of segment %s (its end %s:%d, from their export)' % (
                k, peer, p.foreign, addr, port))
        else:
            addr, port = net.addr(imp.machine, p.machine), net.port('modem', peer, pk, p.mach)
            o.append('; modem line %d to IMP %d (its line %d%s)' % (
                k, peer, pk, '' if p.machine == imp.machine else ', on machine %s' % p.machine))
        o.append('set mi%d enabled' % k)
        o.append('attach -u mi%d %d:%s:%d' % (k, net.port('modem', imp.number, k, imp.mach), addr, port))
    for h in net.hosts_on(imp):
        if not h.active:
            o.append('; host %d: %s (%s)' % (h.index, h.name, h.cfgstate))
            continue
        o.append('; host %d: %s, host %d = %s octal%s' % (h.index, h.name, h.number, h.octal,
                 ', an external host: a real machine at %s, not run by arpa' % h.link_address if h.external else
                 ', at its link address %s' % h.link_address if h.link_address else
                 '' if h.machine == imp.machine else ', on machine %s' % h.machine))
        o.append('set hi%d enabled' % (h.index + 1))
        for opt in host_imp_options(net, h):
            o.append('set hi%d %s' % (h.index + 1, opt))
        o.append('attach -u hi%d %d:%s:%d' % (h.index + 1, h.port('imp-host'),
                                              h.link_address or net.addr(imp.machine, h.machine), h.port('host-imp')))
    o.extend(imp_speed(net, code_dir))
    o.append('go')
    return '\n'.join(o) + '\n'


def host_imp_options(net, h):
    """simh options of the IMP's host interface for host H: the host entry's
    "imp_options", else its cage's imp_options(node) (ITS: "convert", the
    H316's conversion between the host's 96-bit and the IMP's 32-bit leaders)."""
    if h.get('imp_options') is not None:
        return list(h.get('imp_options'))
    try:
        c = net.cage(h)
    except SystemExit:
        return []
    f = getattr(c, 'imp_options', None)
    return list(f(h)) if f else []


def route_source(addr):
    """The address of this computer that the kernel's routing would send
    from towards ADDR (as `ip -4 route get ADDR` says it: a UDP socket
    connected there, nothing sent), or None."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as k:
            k.connect((addr, 9))
            return k.getsockname()[0]
    except OSError:
        return None


def imp_address(net, h, probe=True):
    """(address, how): the address the real machine of external host H
    sends to, to reach its IMP: the entry's "imp_address", else the address
    the IMP's machine routes from towards H's link address (with several
    interfaces, a LAN and a VPN, the one on the way to it), else that
    machine's "address".  An IMP on another machine of ours: PROBE asks it
    (`ip -4 route get` over ssh); without PROBE, its "address"."""
    if h.get('imp_address'):
        if not ipv4_literal(h.get('imp_address')):
            die('%s: "imp_address" %r is not an IPv4 literal' % (h.name, h.get('imp_address')))
        return h.get('imp_address'), 'its entry ("imp_address")'
    imp = net.impnum.get(h.imp)
    m = imp.mach if imp is not None else net.control
    la = h.link_address
    if la and la.startswith('127.'):
        return '127.0.0.1', 'loopback: the "real machine" is this one'
    if m is net.here:
        src = route_source(la) if la else None
        if src:
            return src, 'the route to %s from %s (ip -4 route get)' % (la, m.name if len(net.machines) > 1 else 'here')
    elif probe and la:
        try:
            import arparemote
            r = arparemote.Remote(net, m.name).shell('ip -4 route get %s' % shlex.quote(la), timeout=15)
            x = re.search(r'\bsrc\s+(\d+\.\d+\.\d+\.\d+)', r.stdout or '')
            if x:
                return x.group(1), 'the route to %s on %s (ip -4 route get)' % (la, m.name)
        except Exception:
            pass
    if m.address and m.address != '127.0.0.1':
        return m.address, 'machine %s\'s "address"' % m.name
    return (route_source('192.0.2.1') or '127.0.0.1'), 'the address of %s\'s default route' % m.name


def simh_imp_line(net, h, probe=True):
    """The line a PDP-10 simulator of the real machine needs to talk to
    external host H's IMP: its end (the host's port), the zoo's address, the
    IMP's port."""
    return 'at -u imp %d:%s:%d' % (h.port('host-imp'), imp_address(net, h, probe)[0], h.port('imp-host'))


def disks_dir(net, h):
    """The directory of host H's disks here (its cage's media), or None."""
    try:
        c = net.cage(h)
        if c is None:
            return None
        if getattr(c, 'external', False):
            d = c.image_media(h)
        else:
            d = c.media(h) if hasattr(c, 'media') else c.image_media(h)
        return d if d and os.path.isdir(d) else None
    except (Exception, SystemExit):
        return None


def installed_here(net, h):
    """Whether the disks of host H are installed here (an external host:
    the zoo's copy for its real machine), or None when that cannot be told."""
    try:
        c = net.cage(h)
        if c is None:
            return None
        if getattr(c, 'external', False):
            return c.native_installed(h)
        return bool(c.installed(h))
    except (Exception, SystemExit):
        return None


def provenance(net, h):
    """Where the installed disks of host H came from (arpa list --json
    "installed_image"): {"file", "sha256", "release", "record"} from
    run/nodes/ID/installed-image, which `arpa images fetch` (and unpack)
    writes and `arpa install` removes; None when the disks were made by
    arpa install (from scratch), are not there, or H runs on another
    machine (its record is there)."""
    if not h.here or h.foreign:
        return None
    p = os.path.join(h.home, 'installed-image')
    try:
        w = open(p).read().split()
    except OSError:
        return None
    if len(w) < 2:
        return None
    return {'file': w[0], 'sha256': w[1], 'release': w[2] if len(w) > 2 else None, 'record': p}


def keep_table(node, path):
    """A copy of the host table a system got (nodes/ID/installed-hosts.txt), beside its hash in
    installed-hosts: arpa status names the hosts that changed since (lib/arpaview.py)."""
    try:
        shutil.copyfile(path, os.path.join(node.dir, 'installed-hosts.txt'))
    except OSError:
        pass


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
    w(os.path.join(net.gen, HOSTFILES['v6']), v6_table(net))
    impc = net.cage(net.imps[0]) if net.imps else None
    for imp in net.imps:
        if imp.active:
            w(os.path.join(net.gen, 'imp%d.simh' % imp.number), imp_config(net, imp, impc.code_dir()))
    for n in net.imps + net.hosts:
        if n.foreign:
            continue
        e = node_env(net, n)
        w(os.path.join(n.dir, 'env.sh'), ''.join('%s=%s; export %s\n' % (k, shlex.quote(str(v)), k)
                                                  for k, v in sorted(e.items())))
    w(os.path.join(net.gen, 'network.json'), json.dumps(resolved(net), indent=1) + '\n')
    if net.view.get('sources'):
        import arpaview
        arpaview.write_out(net)         # what our bridges publish (lib/arpaview.py)
    if not quiet:
        for c in changed:
            print('wrote run/' + c)
        if not changed:
            print('arpa gen: everything up to date (%s)' % net.gen)
        for x in net.warnings():
            print('warning: ' + x)
    return changed


def resolved_addresses(net, m):
    """M's "addresses" with "auto" resolved (as the IMPs get them); one
    that cannot be resolved here stays "auto"."""
    out = {}
    for peer, a in m.addresses.items():
        if a == 'auto':
            try:
                a = net.auto_address(m.name, peer)
            except SystemExit:
                pass
        out[peer] = a
    return out


def resolved(net):
    """The merged network with everything derived (also arpa list --json)."""
    imps, hosts, lines = [], [], []
    for i in net.imps:
        imps.append({'name': i.name, 'id': i.id, 'number': i.number, 'site': i.get('site'),
                     'config': i.cfgstate, 'local': i.local, 'note': i.get('note'),
                     'machine': i.machine, 'segment': i.foreign,
                     'ports': {'console': i.port('imp-console')} if i.active else {}})
        if i.get('learned'):
            imps[-1]['learned'] = learned_public(i.get('learned'), False)
        for k in HIST_IMP_KEYS:         # (only when the description has them: doc/historical.md)
            if i.get(k) is not None:
                imps[-1][k] = i.get(k)
    for h in net.hosts:
        hosts.append({'name': h.name, 'id': h.id, 'nicknames': h.get('nicknames', []),
                      'aliases': h.get('aliases', []),
                      'address': {'imp': h.imp, 'host': h.index, 'number': h.number, 'octal': h.octal},
                      'config': h.cfgstate, 'local': h.local, 'cage': h.get('cage'),
                      'type': h.get('type'), 'os': h.get('os'), 'hardware': h.get('hardware'),
                      'machine': h.machine, 'segment': h.foreign,
                      'server': h.get('server', True), 'user': h.get('user', True),
                      'new': h.get('new', True), 'table': h.get('table', True), 'note': h.get('note'),
                      'ports': {'imp': h.port('imp-host'), 'host': h.port('host-imp'),
                                'tty': h.port('tty'), 'console': h.port('console')}
                      if h.cfgstate not in ('offline', 'foreign') else {}})
        if h.get('learned'):
            hosts[-1]['learned'] = learned_public(h.get('learned'), False)
        if not h.foreign:
            # the host's network end (an external host: its real machine) and the zoo's
            # copy of its disks with their provenance (README, "A real machine as a host")
            x = hosts[-1]
            x['external'] = h.external
            x['link_address'] = h.link_address
            if h.external:
                nc = net.native_cage(h)
                x['native_cage'] = nc.spec if nc else None
                if h.active:
                    ia, how = imp_address(net, h, probe=False)
                    x['imp_link'] = {'imp_address': ia, 'imp_address_from': how,
                                     'imp': h.imp, 'hi': h.index + 1,
                                     'host_port': h.port('host-imp'), 'imp_port': h.port('imp-host'),
                                     'simh': 'at -u imp %d:%s:%d' % (h.port('host-imp'), ia, h.port('imp-host'))}
            if h.active and h.here:
                x['media'] = disks_dir(net, h)
                x['installed_image'] = provenance(net, h)
                x['installed'] = installed_here(net, h)
        if net.historical:
            hosts[-1]['tier'] = h.tier
        for k in HIST_HOST_KEYS:
            if h.get(k) is not None:
                hosts[-1][k] = h.get(k)
    for ln in net.lines:
        a, b = net.impnum[ln['a']], net.impnum[ln['b']]
        ports = [None if ln['ka'] is None else net.port('modem', ln['a'], ln['ka'], a.mach),
                 None if ln['kb'] is None else net.port('modem', ln['b'], ln['kb'], b.mach)]
        if ln['border'] and ln['far']:
            ports[0 if a.foreign else 1] = ln['far'][1]
        if ln['foreign']:
            cfg = 'foreign'
        elif ln['border'] and ln['state'] == 'active' and ln['far'] is None and not ln.get('via') and \
                (b if a.foreign else a).active:
            cfg = 'unjoined'
        else:
            cfg = ln['state'] if net.line_active(ln) or ln['state'] != 'active' else 'inactive'
        lines.append({'imps': [ln['a'], ln['b']], 'mi': [ln['ka'], ln['kb']], 'ports': ports,
                      'config': cfg, 'border': ln['border'], 'segment': ln['foreign'] or
                      (a.foreign or b.foreign if ln['border'] else None),
                      'machines': [a.machine, b.machine],
                      'far': list(ln['far']) if ln['far'] else None,
                      'via': ln.get('via'),
                      'local': ln['local'], 'note': ln['cfg'].get('note')})
        for k in ('satellite', 'extra', 'uncertain'):
            if ln['cfg'].get(k) is not None:
                lines[-1][k] = ln['cfg'].get(k)
    machines = [{'name': m.name, 'control': m.control, 'ssh': m.ssh if not m.control else None,
                 'address': m.address, 'addresses': resolved_addresses(net, m), 'portoffset': m.offset,
                 'here': m is net.here,
                 'runtime': m.runtime or net.run if not m.control else net.run,
                 'nodes': [n.id for n in net.imps + net.hosts if n.machine == m.name and n.cfgstate != 'offline']}
                for m in net.machines.values()]
    segments = [{'name': s['name'], 'file': s['file'], 'segment': s['data'].get('segment'),
                 'exported': s['data'].get('exported'), 'contact': s['data'].get('contact'),
                 'imps': [e['number'] for e in s['data'].get('imps', [])],
                 'hosts': [e['name'].upper() for e in s['data'].get('hosts', [])]}
                for s in net.segments.values()]
    for e, s in zip(segments, net.segments.values()):
        if s.get('learned'):
            e['learned'] = learned_public(s['learned'], False)
        if net.view.get('sources') or net.view.get('conflicts') or s.get('learned') is not None:
            e['source'] = 'line' if (s.get('learned') or {}).get('kind') == 'line' else 'file'
    r = {'name': net.name, 'description': net.d.get('description'), 'portoffset': net.offset,
         'runtime': net.run, 'files': net.files, 'machines': machines, 'here': net.here.name,
         'control': net.control.name, 'segments': segments,
         'imps': imps, 'hosts': hosts, 'lines': lines}
    if net.view.get('sources') or net.view.get('conflicts'):
        r['view'] = view_summary(net, False)
    if net.historical:
        r['history'] = net.d.get('history')
        r['live'] = net.d.get('live')
        r['islands'] = islands(net)
    return r


HIST_IMP_KEYS = ('type', 'place', 'geo', 'extra', 'uncertain', 'map_name')
HIST_HOST_KEYS = ('authenticity', 'uncertain', 'history')


def islands(net):
    """The live IMPs (ours that run, and other segments') in connected
    groups, by the lines of the description (a joining line counts once
    declared); and for each group but the largest, the shortest way to
    another group through dark IMPs (those to light).  doc/historical.md.

    {"islands": [{"imps": [...], "ours": [...], "foreign": [...], "hosts": [names of active hosts]}],
     "joins": [{"from": island index, "to": island index, "light": [IMPs], "path": [IMPs]}]}"""
    live = {i.number for i in net.imps if i.active or i.foreign}
    adj = {i.number: set() for i in net.imps}
    ladj = {n: set() for n in live}
    for ln in net.lines:
        a, b = ln['a'], ln['b']
        if ln['state'] not in ('active', 'foreign'):
            continue
        adj[a].add(b)
        adj[b].add(a)
        if a in live and b in live:
            ladj[a].add(b)
            ladj[b].add(a)
    comp, groups = {}, []
    for n in sorted(live):
        if n in comp:
            continue
        stack, g = [n], []
        comp[n] = len(groups)
        while stack:
            x = stack.pop()
            g.append(x)
            for y in ladj[x]:
                if y not in comp:
                    comp[y] = len(groups)
                    stack.append(y)
        groups.append(sorted(g))
    out = []
    for g in groups:
        out.append({'imps': g, 'ours': [n for n in g if net.impnum[n].active],
                    'foreign': [n for n in g if net.impnum[n].foreign],
                    'hosts': [h.name for h in net.hosts if h.imp in g and
                              (h.active or h.foreign and h.get('their_state') == 'active')]})
    joins = []
    if len(groups) > 1:
        # grow from the largest group: each time the nearest other group, through dark IMPs only
        big = max(range(len(groups)), key=lambda k: (len(groups[k]), -k))
        have = {big}
        while len(have) < len(groups):
            start = [n for k in sorted(have) for n in groups[k]]
            prev = {n: None for n in start}
            q, found = list(start), None
            while q and found is None:
                nq = []
                for x in q:
                    for y in sorted(adj[x]):
                        if y in prev:
                            continue
                        prev[y] = x
                        if y in live and comp[y] not in have:
                            found = y
                            break
                        if y not in live:
                            nq.append(y)
                    if found is not None:
                        break
                q = nq
            if found is None:
                for k in range(len(groups)):
                    if k not in have:
                        joins.append({'from': k, 'to': None, 'light': None, 'path': None})
                break
            path = [found]
            while prev[path[-1]] is not None:
                path.append(prev[path[-1]])
            joins.append({'from': comp[found], 'to': comp[path[-1]], 'light': [n for n in path if n not in live],
                          'path': path})
            have.add(comp[found])
    return {'islands': out, 'joins': joins}


def islands_text(net, isl):
    o = []
    n = len(isl['islands'])
    o.append('%d island%s of live IMPs (ours running, other segments\'):' % (n, '' if n == 1 else 's'))
    for k, g in enumerate(isl['islands']):
        o.append('  %d: IMP %s%s' % (k + 1, ' '.join(str(x) + ('*' if x in g['foreign'] else '') for x in g['imps']),
                                     (' with ' + ', '.join(g['hosts'])) if g['hosts'] else ''))
    for j in isl['joins']:
        if j['to'] is None:
            o.append('  island %d cannot be joined to any other by the lines of the map' % (j['from'] + 1))
        else:
            o.append('  island %d joins island %d if IMP %s run%s (path %s)' % (
                j['from'] + 1, j['to'] + 1, ', '.join(map(str, j['light'])), 's' if len(j['light']) == 1 else '',
                '-'.join(map(str, j['path']))))
    if any(g['foreign'] for g in isl['islands']):
        o.append('  (* another segment\'s IMP)')
    return '\n'.join(o)


def learned_public(lr, live=True):
    """Where a learned foreign node or segment comes from (arpa list/status --json; LIVE: with its age)."""
    import arpaview
    x = {k: lr.get(k) for k in ('origin', 'path', 'hops', 'via', 'line', 'received', 'version', 'exported',
                                'signed_by_origin')}
    if live:
        x['age'] = round(time.time() - lr['received'], 1) if lr.get('received') else None
        x['text'] = arpaview.origin_text(lr)
    return x


def view_summary(net, live=True):
    """The shared view (lib/arpaview.py) for arpa peers, list/status --json: our joining lines through
    bridges with what came over each, the settings, what was refused, the conflicts."""
    import arpaview
    now = time.time()
    peers = []
    for s in net.view.get('sources', []):
        segs = [n for n, sg in net.segments.items() if (sg.get('learned') or {}).get('line') == s['line']
                and s['kind'] == 'line']
        direct = [n for n in segs if net.segments[n]['learned']['hops'] == 1]
        p = {'line': s['line'], 'id': s.get('id'), 'kind': s['kind'], 'file': s['file'], 'from': s.get('from'),
             'segment': direct[0] if direct else s.get('far_segment'),
             'version': s.get('version'), 'received': s.get('received'),
             'age': round(now - s['received'], 1) if s.get('received') and live else None,
             'made': s.get('made'), 'accept': s['accept'], 'publish': s.get('publish', True),
             'segments_direct': direct, 'segments_via': [n for n in segs if n not in direct],
             'imps': {'direct': 0, 'via': 0}, 'hosts': {'direct': 0, 'via': 0}}
        for n in segs:
            k = 'direct' if n in direct else 'via'
            p['imps'][k] += len(net.segments[n]['data'].get('imps', []))
            p['hosts'][k] += len(net.segments[n]['data'].get('hosts', []))
        peers.append(p)
    return {'settings': net.view['settings'], 'peers': peers,
            'segments': {n: learned_public(lr, live) for n, lr in net.view.get('segments', {}).items()},
            'rejected': net.view.get('rejected', []), 'conflicts': net.view.get('conflicts', []),
            'manual_wins': net.view.get('manual_wins', []), 'warnings': net.view.get('warnings', [])}


# ---------------------------------------------------------------------------
# Status.

def imp_hi(net, h):
    """The IMP's host interface of host H as its status file says
    (patches/h316-status.patch): {'attached': '1', 'ready': '0', ...,
    'age': seconds}, or None when the IMP does not run here or its file is
    older than a minute (a stopped simulation)."""
    imp = net.impnum.get(h.imp)
    if imp is None or not Proc(imp).alive():
        return None
    p = os.path.join(imp.dir, 'status')
    try:
        age = time.time() - os.path.getmtime(p)
        if age > 60:
            return None
        for l in open(p):
            w = l.split()
            if w and w[0] == 'hi%d' % (h.index + 1):
                return dict(zip(w[1::2], w[2::2]), age=round(age, 1))
    except OSError:
        return None
    return None


def old_binary(net, pid):
    """The process PID, or one below it, runs a program from the runtime's
    ext/ that has been built again since it started (arpa build after a
    pull): the program's name, or None.  The running process keeps the old
    build until its node is restarted."""
    kids = {}
    for d in os.listdir('/proc'):
        if d.isdigit():
            try:
                st = open('/proc/%s/stat' % d).read()
                kids.setdefault(int(st[st.rindex(')') + 2:].split()[1]), []).append(int(d))
            except (OSError, ValueError):
                pass
    todo, ext = [pid], os.path.join(net.ext, '')
    while todo:
        q = todo.pop()
        todo += kids.get(q, [])
        try:
            exe = os.readlink('/proc/%d/exe' % q)
            gone = exe.endswith(' (deleted)')
            if gone:
                exe = exe[:-len(' (deleted)')]
            if not exe.startswith(ext):
                continue
            if gone or os.path.getmtime(exe) > os.stat('/proc/%d' % q).st_mtime + 2:
                return os.path.basename(exe)
        except OSError:
            pass
    return None


def stale_builds(net):
    """Sources that the active nodes here need and that were built from
    another recipe than the description's now (a pull brought new patches;
    arpa build has not been run since): [name]."""
    out = []
    for n in net.imps + net.hosts:
        if not (n.active and n.here) or n.external:
            continue
        c = net.cage(n)
        for name in (c.sources if c else ()):
            src = net.sources.get(name)
            if not src or name in out:
                continue
            try:
                old = open(os.path.join(net.ext, name, '.arpa-recipe')).read().strip()
            except OSError:
                continue            # never built here: a node that needs it says "not installed"
            if old != recipe_id(src):
                out.append(name)
    return out


def console_quiet(con):
    """Seconds since the node's console last printed anything, or None."""
    try:
        return max(0, time.time() - os.path.getmtime(con.raw))
    except (OSError, AttributeError):
        return None


def notes_of(cage, n):
    try:
        return list(cage.install_notes(n))
    except Exception as e:      # must not break status
        return ['install notes failed: %r' % e]


def imp_view(net, h):
    """The host's ready line as its IMP sees it (the IMP's status file,
    patches/h316-status.patch): True, False, or None when not known."""
    x = imp_hi(net, h)
    return None if x is None else x.get('ready') == '1'


def external_status(net, n, r):
    """An external host (cages/external): nothing of it runs here, so it is
    judged by its IMP's host interface alone.  The host's ready line up:
    'up' (and on the net); attached but not ready: 'down' (the real machine
    is off, halted, or its system has not brought the interface up yet); the
    IMP not running or its status not fresh: 'unknown'."""
    imp = net.impnum[n.imp]
    hi = 'IMP %d hi%d' % (n.imp, n.index + 1)
    r['external'] = True
    r['link_address'] = n.link_address
    r['evidence'].append('external host at %s: a real machine, not run by arpa' % n.link_address)
    x = imp_hi(net, n)
    r['imp_sees_ready'] = None if x is None else x.get('ready') == '1'
    if not Proc(imp).alive():
        r['state'] = 'unknown'
        r['evidence'].append('IMP %d is not running: nothing to see the host by' % n.imp)
    elif x is None:
        r['state'] = 'unknown'
        r['evidence'].append('%s: no fresh status from the IMP' % hi)
    elif x.get('attached') != '1':
        r['state'] = 'unknown'
        r['evidence'].append('%s: not attached' % hi)
    elif x.get('ready') == '1':
        r['state'], r['net'] = 'up', 'on'
        r['evidence'].append('%s: host ready' % hi)
    else:
        r['state'] = 'down'
        r['evidence'].append('%s: host not ready (the machine at %s is off or halted, or its system has not '
                             'come up on the net)' % (hi, n.link_address))
    if x is not None and x.get('rx') is not None:
        r['evidence'].append('%s: %s messages from the host, %s to it' % (hi, x.get('rx'), x.get('tx')))
    return r


def node_status(net, n):
    r = {'id': n.id, 'name': n.name, 'kind': n.kind, 'config': n.cfgstate,
         'state': n.cfgstate if n.cfgstate in ('planned', 'offline', 'historical') else 'down',
         'net': None, 'pid': None, 'evidence': [], 'since': None}
    if n.kind == 'host':
        r['address'] = {'imp': n.imp, 'host': n.index, 'number': n.number, 'octal': n.octal}
    if not n.active:
        r['evidence'].append('configured %s in %s' % (n.cfgstate, os.path.basename(n.get('_file', ''))))
        return r
    if n.external:
        return external_status(net, n, r)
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
            r['evidence'].append('not installed: %s' % cage.not_installed(n))
        else:
            r['evidence'] += notes_of(cage, n)
        return r
    r['pid'] = pid
    try:
        r['since'] = datetime.datetime.fromtimestamp(os.path.getmtime(proc.file)).isoformat(timespec='seconds')
    except OSError:
        pass
    r['evidence'].append('pid %d alive, cwd %s' % (pid, cage.workdir(n)))
    con = Console(net, n)
    try:
        s = cage.status(n, con)
    except Exception as e:      # a cage's judgement must not break status
        s = {'state': 'unknown', 'evidence': ['cage status failed: %r' % e]}
    r['state'] = s.get('state', 'unknown')
    r['net'] = s.get('net')
    r['evidence'] += s.get('evidence', [])
    r['evidence'] += notes_of(cage, n)
    if n.kind == 'host':
        v = imp_view(net, n)
        r['imp_sees_ready'] = v
        if r['state'] == 'starting':
            # (the IMP's ready line is the interface, not the system: it is up long before the
            # system is; a boot that prints nothing any more is stuck, not slow)
            q = console_quiet(con)
            if q is not None and q > 120:
                last = [x for x in con.tail(400).split('\n') if x.strip()]
                r['stuck'] = int(q)
                r['evidence'].insert(1, 'BOOT STUCK? the console has printed nothing for %d min%s: '
                                     'arpa console %s to look, arpa down %s; arpa up %s to boot again' % (
                                         q // 60, ' (last: "%s")' % last[-1].strip()[:40] if last else '',
                                         n.id, n.id, n.id))
        if v is not None:
            r['evidence'].append('IMP %d hi%d sees the host interface %sready%s' % (
                n.imp, n.index + 1, '' if v else 'not ',
                ' (the system itself is not up yet)' if v and r['state'] == 'starting' else ''))
    ob = old_binary(net, pid)
    if ob:
        r['old_binary'] = ob
        r['evidence'].insert(1, 'OLD BUILD: %s was built again since this started: arpa down %s; arpa up %s '
                             'runs the new one' % (ob, n.id, n.id))
    for k in ('lines', 'interfaces', 'notes', 'routes', 'ncc', 'restart', 'stale_sockets'):
        if k in s:
            r[k] = s[k]
    if n.kind == 'imp':
        import arpalink
        b = arpalink.bridge_status(net, n)
        if b:
            r['bridges'] = b
            for k, x in sorted(b.items()):
                r['evidence'].append('bridge mi%d: %s' % (k, x.get('state')))
    return r


def network_status(net, nodes=None):
    """The state of NODES (default all) and of every line.  Nodes of this
    machine are judged here; those of another machine by its agent (one ssh
    call per machine, in parallel); foreign nodes from what our IMPs see of
    them."""
    nodes = nodes or (net.imps + net.hosts)
    want = {n.id for n in nodes}
    if any(n.foreign for n in nodes):
        # a foreign node is judged from our IMPs (their lines, their routing tables): look at those too
        nodes = list(nodes) + [i for i in net.imps if not i.foreign and i.active and i.id not in want]
    st = {}
    machines = {}
    threads = []
    def one(n):
        st[n.id] = node_status(net, n)
        st[n.id]['machine'] = n.machine
    remote = {}
    for n in nodes:
        if n.foreign:
            continue
        if not n.active:
            one(n)              # (nothing to look at: no thread for the many of a historical network)
        elif n.here:
            threads.append(threading.Thread(target=one, args=(n,)))
        else:
            remote.setdefault(n.machine, []).append(n)
    def far(m, ns):
        import arparemote
        t0 = time.time()
        res, err = arparemote.remote_status(net, m, ns)
        st.update(res)
        machines[m] = {'reachable': err is None, 'error': err, 'took': round(time.time() - t0, 1)}
        h = (arparemote.HELPERS or {}).get(m)
        if h is not None and err is None:
            # through the web page's helper: judged there at most every few seconds, this long ago
            machines[m]['age'] = h.age([n.id for n in ns])
    for m, ns in remote.items():
        threads.append(threading.Thread(target=far, args=(m, ns)))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # addresses written for this machine that it does not have (a VPN that renumbered it), and
    # those the other machines found about theirs (their agent's answer carries them)
    notes = machine_notes(net)
    for x in st.values():
        for t in x.pop('machine_notes', None) or []:
            if t not in notes:
                notes.append(t)
    lines = []
    for ln in net.lines:
        a, b = net.impnum[ln['a']], net.impnum[ln['b']]
        e = {'imps': [ln['a'], ln['b']], 'state': ln['state'] if ln['state'] != 'active' else 'down',
             'evidence': []}
        if ln['border']:
            e['segment'] = a.foreign or b.foreign
        if ln['foreign']:
            e.update({'state': 'foreign', 'segment': ln['foreign'],
                      'evidence': ['a line of segment %s: not seen from here' % ln['foreign']]})
        elif net.line_active(ln):
            ends = []
            for imp, k in ((a, ln['ka']), (b, ln['kb'])):
                if imp.foreign:
                    continue
                s = st.get(imp.id, {})
                li = (s.get('lines') or {}).get(k)
                ends.append(li)
                if li is not None:
                    e['evidence'].append('IMP %d mi%d: %s' % (imp.number, k, li))
            for imp, k in ((a, ln['ka']), (b, ln['kb'])):
                stale = (st.get(imp.id, {}).get('stale_sockets') or {}).get('mi%d' % k)
                if stale and not imp.foreign:
                    e['evidence'].append('IMP %d mi%d: %s' % (imp.number, k, stale))
            got = [x for x in ends if x is not None]
            recv = [x for x in got if x.startswith('receiving')]
            if ln.get('via'):
                import arpalink
                e['via'] = arpalink.via_public(ln['via'])
                e['bridges'] = {}
                for imp, k in ((a, ln['ka']), (b, ln['kb'])):
                    if imp.foreign:
                        continue
                    bs = (st.get(imp.id, {}).get('bridges') or {}).get(k) or \
                        (st.get(imp.id, {}).get('bridges') or {}).get(str(k))
                    if bs:
                        e['bridges'][str(imp.number)] = bs
                        e['evidence'].append('bridge IMP %d mi%d %s' % (imp.number, k,
                                                                         arpalink.bridge_line_text(bs)))
                    elif st.get(imp.id, {}).get('pid'):
                        e['evidence'].append('bridge IMP %d mi%d: not running' % (imp.number, k))
            if ln['border']:
                # only our end can be seen: it receives, or it does not
                if recv:
                    e['state'] = 'up'
                    e['evidence'].append('our end receives from segment %s' % e['segment'])
                elif any(st.get(i.id, {}).get('state') == 'unreachable' for i in (a, b) if not i.foreign):
                    e['state'] = 'unreachable'
                else:
                    e['state'] = 'down'
            elif len(got) == 2 and len(recv) == 2:
                e['state'] = 'up'
            elif any(st.get(i.id, {}).get('state') == 'unreachable' for i in (a, b)):
                # one end cannot be looked at: say so, not 'half'
                e['state'] = 'unreachable'
            elif recv:
                e['state'] = 'half'
            elif any(st.get(i.id, {}).get('state') == 'up' for i in (a, b)):
                e['state'] = 'down'
            if ln.get('via') and e['state'] in ('up', 'half') and any(st.get(i.id, {}).get('pid') for i in (a, b)):
                # through bridges: only as good as they are (the IMP's counter
                # may still grow from the last seconds before a bridge died)
                bst = [x.get('state') for x in e['bridges'].values()]
                n_ours = sum(1 for i in (a, b) if not i.foreign and st.get(i.id, {}).get('pid'))
                if len(bst) < n_ours or any(x not in ('direct', 'relayed') for x in bst):
                    e['state'] = 'down'
                    e['evidence'].append('a bridge is not through (%s)' % ', '.join(map(str, bst)) if bst else
                                         'no bridge running')
            if e.get('bridges'):
                paths = {x.get('path') for x in e['bridges'].values()}
                e['path'] = 'relayed' if 'relay' in paths else ('direct' if paths == {'direct'} else None)
                fams = {x.get('family') for x in e['bridges'].values() if x.get('path') == 'direct'}
                e['family'] = fams.pop() if e['path'] == 'direct' and len(fams) == 1 else None
        elif ln['border'] and ln['state'] == 'active' and ln['far'] is None and \
                any(i.active for i in (a, b) if not i.foreign):
            e['state'] = 'unjoined'
            e['evidence'].append('segment %s has not declared its end of this line' % e['segment'])
        elif ln['state'] == 'active':
            e['state'] = 'inactive'
            dk = [i.number for i in (a, b) if i.cfgstate == 'historical']
            if dk:
                e['evidence'].append('dark: IMP %s (nobody runs it)' % ' and '.join(map(str, dk)))
        lines.append(e)
    # foreign nodes: what our IMPs see of them (their lines to them, their routing tables)
    import arpaview
    reach = arpaview.reach(net, st) if any(n.foreign for n in net.imps) else None
    for n in net.imps + net.hosts:
        if not n.foreign or n.id not in want:
            continue
        st[n.id] = foreign_status(net, n, lines, reach)
    r = {'network': net.name, 'time': datetime.datetime.now().isoformat(timespec='seconds'),
         'portoffset': net.offset, 'runtime': net.run, 'machine': net.here.name,
         'tmux': os.path.join(net.run, 'tmux.sock'), 'machines': machines, 'address_notes': notes,
         'imps': [st[i.id] for i in net.imps if i.id in st and i.id in want],
         'hosts': [st[h.id] for h in net.hosts if h.id in st and h.id in want],
         'lines': lines}
    if net.view.get('sources') or net.view.get('conflicts'):
        r['view'] = view_summary(net)
        for p in r['view']['peers']:
            # the bridges' side of it: does the peer speak descriptions, has it ours
            for imp in (net.impnum.get(int(x)) for x in p['line'].split('-')) if p.get('line') else ():
                if imp is None or imp.foreign:
                    continue
                for k, b in ((st.get(imp.id) or {}).get('bridges') or {}).items():
                    if b.get('line') == p['line'] or '%s-%s' % (b.get('imp'), b.get('peer_imp')) == p['line'] \
                            or '%s-%s' % (b.get('peer_imp'), b.get('imp')) == p['line']:
                        p['bridge'] = {'state': b.get('state'), 'view': b.get('view')}
    sb = stale_builds(net)
    if sb:
        r['stale_builds'] = sb
    if want == {n.id for n in net.imps + net.hosts}:
        tr = arpaview.table_report(net, st)
        if any(t['state'] == 'stale' for t in tr) or net.view.get('sources'):
            r['host_tables'] = tr
    return r


def foreign_status(net, n, lines, reach=None):
    """A foreign node: 'seen' when one of our IMPs receives on its line to
    the node's IMP; 'reachable' when the routing table of one of our IMPs
    has a path to it; 'silent' when our IMP on its line runs and hears
    nothing, 'no route' when our IMPs' tables have none; else 'unknown'.  A
    host is judged by its IMP: whether the host itself answers is not
    looked at, except by `arpa ping` (doc/design.md)."""
    imp = n.number if n.kind == 'imp' else n.imp
    r = {'id': n.id, 'name': n.name, 'kind': n.kind, 'config': 'foreign', 'segment': n.foreign,
         'state': 'unknown', 'net': None, 'pid': None, 'since': None, 'machine': None, 'evidence': []}
    if n.kind == 'host':
        r['address'] = {'imp': n.imp, 'host': n.index, 'number': n.number, 'octal': n.octal}
    seg = net.segments.get(n.foreign)
    lr = n.get('learned')
    if lr:
        import arpaview
        r['origin'] = learned_public(lr)
        r['evidence'].append('segment %s, %s' % (n.foreign, arpaview.origin_text(lr)))
    else:
        r['evidence'].append('segment %s%s' % (n.foreign, ' (%s)' % os.path.basename(seg['file']) if seg else
                                               ': not imported'))
    for ln, e in zip(net.lines, lines):
        if not ln['border'] or imp not in (ln['a'], ln['b']):
            continue
        ours = ln['b'] if ln['a'] == imp else ln['a']
        if e['state'] == 'up':
            r['state'] = 'seen'
            r['evidence'].append('IMP %d receives on its line from IMP %d' % (ours, imp))
        elif e['state'] == 'down' and e['evidence'] and r['state'] != 'seen':
            # (our IMP runs: its counter is the evidence)
            r['state'] = 'silent'
            r['evidence'].append('IMP %d hears nothing on its line from IMP %d' % (ours, imp))
        elif r['state'] == 'unknown':
            r['evidence'].append('line %d-%d %s' % (ln['a'], ln['b'], e['state']))
    neighbour = len(r['evidence']) > 1
    if r['state'] == 'unknown' and len(r['evidence']) == 1:
        r['evidence'].append('no line of ours to IMP %d' % imp)
    # the routing tables of our IMPs (IMP 3050's RUT): reachable is not "up", only that a path is there
    if reach is not None:
        by, tables = reach
        r['reach'] = None
        if tables:
            via = by.get(imp, [])
            r['reach'] = {'reachable': bool(via), 'imp': imp, 'tables': tables,
                          'by': [{'imp': m, 'line': k, 'next': p} for m, k, p in via]}
            if via:
                m, k, p = via[0]
                if p == imp:
                    txt = 'IMP %d is reachable on our IMP %d\'s line %d to it (its routing table)' % (imp, m, k)
                else:
                    txt = 'IMP %d is reachable through IMP %d (routing table of our IMP %d: line %d%s)' % (
                        imp, p if p is not None else m, m, k, ', to IMP %d' % p if p is not None else '')
                if r['state'] in ('unknown', 'silent'):
                    r['state'] = 'reachable'
                r['evidence'].append(txt)
            else:
                r['evidence'].append('no route to IMP %d in the routing tables of our %d running IMP%s' % (
                    imp, tables, 's' if tables > 1 else ''))
                if r['state'] == 'unknown' and not neighbour:
                    r['state'] = 'no route'
    if n.get('their_state', 'active') != 'active':
        # planned in their description: nothing of it to be seen
        r['state'] = 'unknown'
        r['evidence'].insert(1, '%s in their description' % n.get('their_state'))
    if n.kind == 'host':
        if r['state'] in ('seen', 'reachable'):
            r['evidence'].append('judged by its IMP: the host itself is not probed (arpa ping %s)' % n.id)
        else:
            r['evidence'].append('the host itself is not probed')
        import arpaview
        p = arpaview.last_ping(net, n)
        if p:
            r['ping'] = p
            r['evidence'].append('arpa ping %s: %s' % (
                arpaview.ago(p.get('time')), '%d replies (%s ms)' % (p['replies'], ', '.join(map(str, p['ms'])))
                if p.get('ok') else 'no reply: %s' % (p.get('output') or '').splitlines()[-1:]))
    return r


# ---------------------------------------------------------------------------
# Starting and stopping.

def start_node(net, n, mode=None):
    """Start node N in its window; mode is None (run) or 'install' (the cage's
    install command, for cages that install in a window)."""
    if n.external:
        return False, EXTERNAL_REFUSAL
    cage = net.cage(n)
    if Proc(n).alive():
        if n.kind == 'imp':
            import arpalink
            m = arpalink.start_bridges(net, n)      # a bridge that died is started again
            if m:
                return False, 'already running; ' + '; '.join(m)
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
    # (TZ: on another machine the control's, from the agent: one clock for the merged logs)
    tz = 'env TZ=%s ' % shlex.quote(os.environ['TZ']) if os.environ.get('TZ') else ''
    net.tmux.pipe(n.id, 'exec %s%s _stamp %s' % (tz, ' '.join(shlex.quote(x) for x in HELPER),
                                                 shlex.quote(os.path.join(n.dir, 'console'))))
    time.sleep(0.3)
    Proc(n).write(pid, wd)
    open(go, 'w').close()
    for label, path in cage.oplogs(n):
        start_follower(net, n, label, path)
    extra = ''
    if n.kind == 'imp':
        import arpalink
        m = arpalink.start_bridges(net, n)
        extra = ''.join('; ' + x for x in m)
    try:
        cage.after_start(n, Console(net, n))
    except Exception as e:
        print('%s: after start: %r' % (n, e))
    return True, 'started (pid %d, window %s)%s' % (pid, n.id, extra)


def start_follower(net, n, label, path):
    pf = os.path.join(n.dir, 'follow-%s.pid' % label)
    stop_follower(pf)
    p = subprocess.Popen([sys.executable] + HELPER[1:] + ['_follow', path, os.path.join(n.dir, label)],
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
    if n.external:
        return False, EXTERNAL_REFUSAL
    proc = Proc(n)
    pid = proc.alive()
    if not pid:
        stop_followers(n)
        if n.kind == 'imp':
            import arpalink
            arpalink.stop_bridges(n)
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
        if n.kind == 'imp':
            import arpalink
            arpalink.stop_bridges(n)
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


ELF_MACHINE = {'x86_64': 62, 'aarch64': 183, 'armv7l': 40, 'armv6l': 40, 'i686': 3, 'riscv64': 243, 'ppc64le': 21}


def runs_here(path):
    """PATH is there and, if it is an ELF program, one for this processor
    (not one copied from another kind of machine)."""
    try:
        with open(path, 'rb') as f:
            head = f.read(20)
    except OSError:
        return False
    want = ELF_MACHINE.get(os.uname().machine)
    if head[:4] != b'\x7fELF' or want is None or len(head) < 20:
        return True
    return int.from_bytes(head[18:20], 'little' if head[5] == 1 else 'big') == want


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
    if os.path.exists(stamp) and open(stamp).read().strip() == rid and os.path.isdir(os.path.join(d, '.git')) \
            and all(runs_here(os.path.join(d, 'BIN', t)) for t in src.get('make', [])):
        return d
    os.makedirs(net.ext, exist_ok=True)
    url = src.get('mirror') or src['git']
    if src.get('mirror') and not url.startswith('/') and '://' not in url:
        url = os.path.join(os.path.dirname(src['_file']), url)
    if not os.path.isdir(os.path.join(d, '.git')):
        print('%s: cloning %s' % (name, url))
        if os.path.isdir(d) and os.listdir(d):
            # programs copied here by arpa deploy: a repository around them
            git(['init', '-q', d])
            git(['fetch', '-q', '--tags', url, '+refs/heads/*:refs/remotes/origin/*'], cwd=d)
        else:
            git(['clone', '-q', '--no-checkout', url, d])
    else:
        git(['fetch', '-q', '--tags', url, '+refs/heads/*:refs/remotes/origin/*'], cwd=d, check=False)
    print('%s: %s, patches' % (name, src['ref']))
    # tracked files only: untracked ones (installed disk packs!) stay
    git(['reset', '-q', '--hard'], cwd=d, check=False)
    git(['checkout', '-q', '-f', '--detach', src['ref']], cwd=d)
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


def helper(a):
    """arpa _stamp BASE / arpa _follow PATH BASE, without the rest of arpa (HELPER)."""
    if a[0] == '_stamp':
        return cmd_stamp(a[1])
    if a[0] == '_follow':
        return cmd_follow(a[1], a[2])
    die('helper: %r' % a[:1])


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


# ---------------------------------------------------------------------------
# arpa use: switching profiles, with a guard for what runs.

def node_signature(net, n):
    """What a running node was started with and depends on: its machine, its
    cage and system, its environment (ports, addresses, files), for an IMP
    its whole configuration.  Equal signatures in two descriptions mean the
    node can go on running across a switch."""
    e = {k: str(v) for k, v in node_env(net, n).items()
         if k not in ('ARPA_NETWORK', 'ARPA_NETWORK_NAME', 'ARPA_MACHINE')}
    # (the control machine is the same computer whatever a description calls it)
    mach = None if n.mach is not None and n.mach.control else n.machine
    sig = {'kind': n.kind, 'machine': mach, 'cage': n.get('cage'), 'system': n.get('system'), 'env': e}
    if n.kind == 'imp':
        c = net.cage(n)
        sig['config'] = imp_config(net, n, c.code_dir()).splitlines()[1:]
    return sig


def running_nodes(net):
    """Our nodes with a live process: here by their pid files, on other
    machines by their agents."""
    ours = [n for n in net.imps + net.hosts if not n.foreign and n.active]
    out = [n for n in ours if n.here and Proc(n).alive()]
    far = [n for n in ours if not n.here]
    if far:
        st = network_status(net, far)
        alive = {x['id'] for x in st['imps'] + st['hosts'] if x.get('pid')}
        out += [n for n in far if n.id in alive]
    return out


def profile_conflicts(old, new, newname):
    """[(node, why)] for the nodes that run now and would not be the same
    node in NEW."""
    out = []
    by = {n.id: n for n in new.imps + new.hosts if not n.foreign and n.active}
    for n in running_nodes(old):
        m = by.get(n.id)
        if m is None:
            out.append((n, 'not an active node of ours in profile %s' % newname))
            continue
        a, b = node_signature(old, n), node_signature(new, m)
        if a != b:
            what = [k for k in ('machine', 'cage', 'system') if a[k] != b[k]]
            what += sorted(k for k in set(a['env']) | set(b['env']) if a['env'].get(k) != b['env'].get(k))
            if a.get('config') != b.get('config') and not what:
                what = ['its IMP configuration (lines, hosts)']
            elif a.get('config') != b.get('config'):
                what.append('its IMP configuration')
            out.append((n, 'configured differently in profile %s: %s' % (newname, ', '.join(what))))
    return out


def use_profile(name, down=False, dry=False):
    """Make NAME the current profile (RUNTIME/profile).  Refused while a node
    runs that the new profile does not have, or has configured differently;
    with DOWN those are halted first.  (ok, [messages], [(node id, why)])."""
    profiles, default = load_profiles()
    msgs = []
    real, al = resolve_profile(name)
    if al:
        msgs.append('%s is an old name of profile %s: %s' % (name, real, al.get('description') or ''))
        name = real
    if name not in profiles:
        return False, ['no profile %r (arpa profiles: %s)' % (name, ', '.join(sorted(profiles)))], []
    files = profile_files(name, profiles)
    for f in files:
        if not os.path.exists(f):
            return False, ['profile %s: no file %s' % (name, f)], []
    new = Net(files)
    base = base_runtime()
    if new.run != base:
        return False, ['profile %s puts the runtime in %s, the current one is %s: a profile cannot move it '
                       '(use ARPA_RUN for another runtime)' % (name, new.run, base)], []
    old = Net()
    conf = profile_conflicts(old, new, name)
    if conf and not down:
        return False, msgs + ['%s runs and %s' % (n.name, why) for n, why in conf] + [
            'halt them first (arpa down %s), or arpa use %s --down' % (' '.join(n.id for n, _ in conf), name)], \
            [(n.id, why) for n, why in conf]
    if dry:
        return True, msgs + ['would switch to %s' % name], []
    if conf:
        ids = [n.id for n, _ in conf]
        msgs.append('halting %s (profile %s does not have them as they run)' % (', '.join(ids), name))
        r = subprocess.run([sys.executable, ARPA, 'down'] + ids, env=dict(os.environ, ARPA_NETWORK=':'.join(old.files)),
                           capture_output=True, text=True)
        msgs += [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        if r.returncode:
            return False, msgs + ['not switched: the halt failed'], [(n.id, why) for n, why in conf]
    os.makedirs(base, exist_ok=True)
    with open(profile_pointer() + '.tmp', 'w') as f:
        f.write(name + '\n')
    os.replace(profile_pointer() + '.tmp', profile_pointer())
    gen(new, quiet=True)
    keep = [n.id for n in running_nodes(new)] if not conf else []
    msgs.append('profile %s is current (%s)%s' % (name, ', '.join(os.path.relpath(f, REPO) for f in files),
                                                   '; still running: %s' % ', '.join(keep) if keep else ''))
    if os.environ.get('ARPA_NETWORK'):
        msgs.append('note: ARPA_NETWORK is set in this environment and overrides the profile')
    return True, msgs, []


# ---------------------------------------------------------------------------
# arpa probe: UDP datagrams both ways on the ports of the links that cross
# between two machines.

def udp_probe(peer, spec, secs):
    """Bind each LOCAL port of SPEC ("local:remote,..."), send a datagram to
    PEER:remote every 0.3 s for SECS seconds and count what arrives."""
    import select as _select
    socks, out = {}, {}
    for pr in spec.split(','):
        lp, rp = (int(x) for x in pr.split(':'))
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(('0.0.0.0', lp))
        except OSError as e:
            out[str(lp)] = {'error': 'port %d: %s' % (lp, e.strerror)}
            s.close()
            continue
        s.setblocking(False)
        socks[s] = (lp, rp)
        out[str(lp)] = {'received': 0, 'from': []}
    end = time.time() + secs
    nxt = 0
    while time.time() < end:
        if time.time() >= nxt:
            for s, (lp, rp) in socks.items():
                try:
                    s.sendto(b'arpa-probe %s %d' % (socket.gethostname().encode(), lp), (peer, rp))
                except OSError:
                    pass
            nxt = time.time() + 0.3
        r, _, _ = _select.select(list(socks), [], [], 0.1)
        for s in r:
            try:
                b, a = s.recvfrom(2048)
            except OSError:
                continue
            if b.startswith(b'arpa-probe'):
                e = out[str(socks[s][0])]
                e['received'] += 1
                if '%s:%d' % a not in e['from']:
                    e['from'].append('%s:%d' % a)
    for s in socks:
        s.close()
    out['clock'] = time.time()
    return out


# ---------------------------------------------------------------------------
# arpa export: this segment, as another segment imports it ("foreign").

def export(net, contact=None):
    """What a peer needs to know of this segment: its IMPs and hosts (the
    host-table facts), its own lines (for their map), the far ends of the
    lines that join it to other segments (address and UDP port of our end:
    the peer's IMP sends there), and the UDP ports it binds per address (so
    that the peer can detect a clash).  Nothing about how to administer it."""
    ours = lambda n: not n.foreign and n.cfgstate in ('active', 'planned')
    imps = [{'number': i.number, 'name': i.name, 'site': i.get('site'), 'state': i.cfgstate}
            for i in net.imps if ours(i)]
    hosts = []
    for h in net.hosts:
        if not ours(h) or not h.get('table', True):
            continue
        e = {'name': h.name, 'imp': h.imp, 'host': h.index, 'state': h.cfgstate}
        for k in ('nicknames', 'type', 'os', 'hardware'):
            if h.get(k):
                e[k] = h.get(k)
        for k in ('server', 'user', 'new'):
            e[k] = h.get(k, True)
        hosts.append(e)
    lines, border = [], []
    for ln in net.lines:
        if ln['foreign']:
            continue
        a, b = net.impnum[ln['a']], net.impnum[ln['b']]
        if not ln['border']:
            if ours(a) and ours(b):
                lines.append({'imps': [a.number, b.number], 'state': ln['state']})
            continue
        o, k = (b, ln['kb']) if a.foreign else (a, ln['ka'])
        f = a if a.foreign else b
        if ln['state'] != 'active' or not o.active:
            continue
        if ln.get('via'):
            # through bridges: the way and the link's name, never its secret
            import arpalink
            e = {'imps': [o.number, f.number], 'mi': k, 'via': arpalink.via_public(ln['via'])}
            for x in ('bind', 'local_address', 'port'):
                e['via'].pop(x, None)
            border.append(e)
            continue
        if not o.mach.address:
            die('machine %s has no "address": a peer could not reach IMP %d' % (o.mach, o.number))
        border.append({'imps': [o.number, f.number], 'address': o.mach.address,
                       'port': net.port('modem', o.number, k, o.mach), 'mi': k})
    udp = {}
    for m, ports in net.udp_ports().items():
        a = net.machines[m].address or '127.0.0.1'
        udp.setdefault(a, []).extend(sorted(set(ports)))
    return {'format': SEGMENT_FORMAT, 'segment': net.name, 'description': net.d.get('description'),
            'contact': contact, 'exported': datetime.datetime.now().isoformat(timespec='seconds'),
            'imps': imps, 'hosts': hosts, 'lines': lines, 'border': border, 'udp': udp}
