#!/usr/bin/env python3
"""tests/external.py: external hosts, offline (arpa test --external).

A real machine as a host (cages/external; README, "A real machine as a
host"): `arpa external` and what it writes, the description's
"link_address" and its synonym "address", the IMP configuration, the
JSON of arpa list and arpa status, the refusals of the admin commands; and
for two machines of ours, a machine's "addresses" by peer (a LAN and a VPN)
and a line kept plain with "via": false.  No
simulator runs: the IMP of an external host is down here, so its state is
"unknown".

`arpa external` edits network.local.json at the repository root, so the
checks run in a copy of the program (arpa, lib/, network.json,
profiles.json; cages/ and examples/ linked) in a temporary directory, with
a runtime and a port offset of its own.  PASS/FAIL lines like arpa test."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
import compat  # noqa: E402,F401  (Python 3.6: subprocess's capture_output=, text=)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []
OFF = 4300


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok)))
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, ': ' + detail if detail and not ok else ''), flush=True)


class Sandbox:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix='exttest-', dir='/var/tmp' if os.path.isdir('/var/tmp') else None)
        self.repo = os.path.join(self.dir, 'repo')
        os.makedirs(self.repo)
        shutil.copy(os.path.join(REPO, 'arpa'), self.repo)
        shutil.copytree(os.path.join(REPO, 'lib'), os.path.join(self.repo, 'lib'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        for f in ('network.json', 'profiles.json', 'images.json'):
            shutil.copy(os.path.join(REPO, f), self.repo)
        for d in ('cages', 'examples', 'networks', 'web', 'patches', 'tools', 'tests'):
            os.symlink(os.path.join(REPO, d), os.path.join(self.repo, d))
        self.run = os.path.join(self.dir, 'run')
        self.local = os.path.join(self.repo, 'network.local.json')
        self.base_local = {'runtime': self.run, 'portoffset': OFF}
        self.write_local(self.base_local)

    def write_local(self, d):
        if d is None:
            if os.path.exists(self.local):
                os.unlink(self.local)
            return
        with open(self.local, 'w') as f:
            json.dump(d, f, indent=1)

    def read_local(self):
        try:
            return json.load(open(self.local))
        except OSError:
            return None

    def arpa(self, *args, env=None):
        e = dict(os.environ, ARPA_LINKS=os.path.join(self.dir, 'no-links.json'))
        for k in ('ARPA_NETWORK', 'ARPA_RUN', 'ARPA_PORTOFFSET', 'ARPA_MACHINE'):
            e.pop(k, None)
        e.update(env or {})
        r = subprocess.run([sys.executable, os.path.join(self.repo, 'arpa')] + list(args), env=e,
                           capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout + r.stderr

    def json(self, *args):
        rc, out = self.arpa(*args)
        try:
            return json.loads(out)
        except ValueError:
            return {'_error': out[-500:]}

    def host(self, lst, name):
        for h in lst.get('hosts', []):
            if h['name'] == name:
                return h
        return {}

    def entry(self, name):
        for e in (self.read_local() or {}).get('hosts', []):
            if e.get('name', '').upper() == name:
                return e
        return None

    def gen(self, name):
        try:
            return open(os.path.join(self.run, 'gen', name)).read()
        except OSError:
            return ''

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def main():
    S = Sandbox()
    try:
        tests(S)
        tests_machines(S)
        tests_addresses(S)
    finally:
        S.close()
    bad = [n for n, ok in RESULTS if not ok]
    print('%d/%d PASS%s' % (len(RESULTS) - len(bad), len(RESULTS), '; FAILED: ' + ', '.join(bad) if bad else ''))
    return 1 if bad else 0


def tests(S):
    # MIT-AI: host 2 on IMP 6 = 0206; hi3; ports at our offset
    hp, ip = 21000 + 200 + 6 + OFF, 20000 + 200 + 6 + OFF

    rc, out = S.arpa('external', '--help')
    check('help', rc == 0 and 'arpa external HOST ADDRESS' in out and '--remove' in out, out[:200])
    rc, out = S.arpa('external')
    check('list-none', rc == 0 and 'no external hosts' in out, out)

    before = open(S.local).read()
    rc, out = S.arpa('external', 'MIT-AI', '192.0.2.10', '--old-telnet')
    line = 'MIT-AI (0206) external at 192.0.2.10: IMP 6 hi3; host port %d, IMP port %d' % (hp, ip)
    check('add', rc == 0 and line in out, out)
    e = S.entry('MIT-AI') or {}
    check('add-entry', e.get('cage') == 'external' and e.get('link_address') == '192.0.2.10'
          and e.get('imp_options') == ['convert'] and e.get('old_telnet') is True and e.get('native_cage') == 'its'
          and 'address' not in e, json.dumps(e))
    d = S.read_local()
    check('add-keeps-rest', d.get('runtime') == S.run and d.get('portoffset') == OFF, json.dumps(d)[:200])
    check('add-gen', 'attach -u hi3 %d:192.0.2.10:%d' % (ip, hp) in S.gen('imp6.simh')
          and 'set hi3 convert' in S.gen('imp6.simh'), S.gen('imp6.simh')[-600:])
    check('add-simh-line', 'at -u imp %d:' % hp in out and (':%d' % ip) in out, out)
    snap = open(S.local).read()
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.10', '--old-telnet')
    check('idempotent', rc == 0 and 'unchanged' in out and open(S.local).read() == snap, out)

    lst = S.json('list', '--json')
    h = S.host(lst, 'MIT-AI')
    il = h.get('imp_link') or {}
    check('list-json', h.get('external') is True and h.get('link_address') == '192.0.2.10'
          and h.get('ports', {}).get('host') == hp and h.get('ports', {}).get('imp') == ip
          and il.get('host_port') == hp and il.get('imp_port') == ip and il.get('hi') == 3
          and il.get('simh', '').startswith('at -u imp %d:' % hp) and h.get('native_cage') == 'its',
          json.dumps(h)[:600])
    other = S.host(lst, 'MIT-ML')
    check('list-json-others', other.get('external') is False and other.get('link_address') is None, json.dumps(other)[:300])
    st = S.json('status', '--json', 'mit-ai')
    s = (st.get('hosts') or [{}])[0]
    check('status-json', s.get('external') is True and s.get('state') == 'unknown' and s.get('pid') is None
          and s.get('link_address') == '192.0.2.10' and 'imp_sees_ready' in s
          and any('external host at 192.0.2.10' in x for x in s.get('evidence', []))
          and any('IMP 6 is not running' in x for x in s.get('evidence', [])), json.dumps(s)[:500])
    rc, out = S.arpa('list')
    check('list-text', any('MIT-AI' in l and 'EXTERNAL at 192.0.2.10' in l and 'external' in l for l in out.splitlines()),
          out[:300])

    for cmd in (['up', 'mit-ai'], ['down', 'mit-ai'], ['console', 'mit-ai'], ['tty', 'mit-ai'],
                ['install', 'mit-ai'], ['hosts', 'mit-ai'], ['up', 'imp6', 'mit-ai']):
        rc, out = S.arpa(*cmd)
        check('refuse-' + '-'.join(cmd), rc == 2 and 'external host' in out and 'its own machine' in out, out)
    rc, out = S.arpa('down', 'all')
    check('down-all-skips', rc == 0 and 'external' not in out, out)
    rc, out = S.arpa('down', '@local')
    check('down-machine-skips', rc == 0 and 'external' not in out, out)

    for args, want in ((['nosuch', '192.0.2.1'], 'no node'), (['imp6', '192.0.2.1'], 'only a host'),
                       (['mit-ml', '192.0.2.300'], 'not an IPv4'), (['mit-ml', 'pi.local'], 'not an IPv4'),
                       (['mit-ml', '192.0.2.01'], 'not an IPv4'), (['bbn-tenexa', '192.0.2.1'], 'must be active'),
                       (['mit-ml'], 'usage')):
        rc, out = S.arpa('external', *args)
        check('refuse-external-%s' % '-'.join(args).replace('.', '_'), rc != 0 and want in out, out)

    # several external hosts at one address: the ports tell them apart
    rc, out = S.arpa('external', 'MIT-ML', '192.0.2.10')
    hp3 = 21000 + 300 + 6 + OFF
    check('same-address', rc == 0 and 'host port %d' % hp3 in out and
          'attach -u hi4 %d:192.0.2.10:%d' % (20000 + 306 + OFF, hp3) in S.gen('imp6.simh'), out)
    rc, out = S.arpa('external')
    check('list-two', rc == 0 and out.count('external at 192.0.2.10') == 2, out)
    lj = S.json('external', '--json')
    check('list-json-two', sorted(x['host'] for x in lj.get('external', [])) == ['MIT-AI', 'MIT-ML'], json.dumps(lj)[:300])

    # a TENEX: Return as CR NUL, from its own cage
    rc, out = S.arpa('external', 'bbn-tenex', '192.0.2.20')
    e = S.entry('BBN-TENEX') or {}
    check('tenex-entry', rc == 0 and e.get('telnet_return') == 'crnul' and e.get('imp_options') == []
          and e.get('native_cage') == 'tenex', json.dumps(e))
    probe = ('import sys; sys.path.insert(0, %r); import arpazoo as Z; n = Z.Net(); '
             'c = n.cage(n.find("linux")); t = n.find("bbn-tenex"); print(c.return_of(t)); '
             'print(" ".join(c.client(n.find("linux"), "ncp-telnet", t, [])[1:]))' % os.path.join(S.repo, 'lib'))
    r = subprocess.run([sys.executable, '-c', probe], capture_output=True, text=True, cwd=S.repo,
                       env=dict(os.environ, ARPA_LINKS=os.path.join(S.dir, 'no-links.json')))
    check('tenex-telnet-crnul', r.stdout.split('\n')[0] == 'crnul' and '-z' in r.stdout, r.stdout + r.stderr)

    # --imp-address: what the real machine sends to, given
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.10', '--old-telnet', '--imp-address', '192.0.2.99')
    check('imp-address', rc == 0 and 'at -u imp %d:192.0.2.99:%d' % (hp, ip) in out
          and (S.entry('MIT-AI') or {}).get('imp_address') == '192.0.2.99', out)
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.11', '--old-telnet', '--imp-address', '192.0.2.99')
    check('change-address', rc == 0 and 'external at 192.0.2.11' in out and
          'attach -u hi3 %d:192.0.2.11:%d' % (ip, hp) in S.gen('imp6.simh'), out)

    # --remove: the file as it was
    for nm in ('mit-ai', 'mit-ml', 'bbn-tenex'):
        rc, out = S.arpa('external', nm, '--remove')
        check('remove-' + nm, rc == 0 and 'ours again' in out, out)
    check('remove-restores', json.load(open(S.local)) == json.loads(before), open(S.local).read()[:300])
    check('remove-gen', 'attach -u hi3 %d:127.0.0.1:%d' % (ip, hp) in S.gen('imp6.simh'), S.gen('imp6.simh')[-300:])
    rc, out = S.arpa('external', 'mit-ai', '--remove')
    check('remove-again', rc != 0 and 'no external override' in out, out)

    # an entry that was there before keeps what it had
    S.write_local(dict(S.base_local, hosts=[{'name': 'MIT-AI', 'note': 'mine', 'old_telnet': False}]))
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.12', '--old-telnet')
    e = S.entry('MIT-AI') or {}
    check('existing-entry', rc == 0 and e.get('note') == 'mine' and e.get('old_telnet') is True
          and (e.get('before_external') or {}).get('old_telnet') is False, json.dumps(e))
    rc, out = S.arpa('external', 'mit-ai', '--remove')
    check('existing-entry-restored', rc == 0 and S.entry('MIT-AI') == {'name': 'MIT-AI', 'note': 'mine',
                                                                     'old_telnet': False}, json.dumps(S.entry('MIT-AI')))

    # no network.local.json at all: made, and removed again with the override
    S.write_local(None)
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.13')
    check('no-local-file', rc == 0 and (S.entry('MIT-AI') or {}).get('link_address') == '192.0.2.13', out)
    rc, out = S.arpa('external', 'mit-ai', '--remove')
    check('no-local-file-removed', rc == 0 and not os.path.exists(S.local), out)
    S.write_local(S.base_local)

    # the synonym "address" (Oscar Vermeulen's arpatest overlays), written by hand
    S.write_local(dict(S.base_local, hosts=[{'name': 'MIT-AI', 'cage': 'external', 'address': '192.0.2.14',
                                             'imp_options': ['convert']}]))
    h = S.host(S.json('list', '--json'), 'MIT-AI')
    check('synonym-address', h.get('external') is True and h.get('link_address') == '192.0.2.14'
          and 'attach -u hi3 %d:192.0.2.14:%d' % (ip, hp) in (S.arpa('gen') and S.gen('imp6.simh')), json.dumps(h)[:300])
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.14')
    e = S.entry('MIT-AI') or {}
    check('synonym-one-name', rc == 0 and e.get('link_address') == '192.0.2.14' and 'address' not in e, json.dumps(e))
    S.write_local(dict(S.base_local, hosts=[{'name': 'MIT-AI', 'cage': 'external', 'address': '192.0.2.14',
                                             'link_address': '192.0.2.15'}]))
    rc, out = S.arpa('list')
    check('synonym-conflict', rc != 0 and 'differ' in out, out)
    S.write_local(dict(S.base_local, hosts=[{'name': 'MIT-AI', 'cage': 'external'}]))
    rc, out = S.arpa('list')
    check('no-address', rc != 0 and 'without a link address' in out, out)
    S.write_local(dict(S.base_local, hosts=[{'name': 'MIT-AI', 'link_address': 'pi.local'}]))
    rc, out = S.arpa('list')
    check('bad-link-address', rc != 0 and 'not an IPv4 literal' in out, out)
    S.write_local(dict(S.base_local, hosts=[{'name': 'MIT-AI', 'cage': 'external', 'link_address': '192.0.2.16'}]))
    st = S.json('status', '--json', 'mit-ai')
    lst = S.json('list', '--json')
    check('hand-written-native', S.host(lst, 'MIT-AI').get('native_cage') == 'its'
          and 'set hi3 convert' in (S.arpa('gen') and S.gen('imp6.simh')), json.dumps(S.host(lst, 'MIT-AI'))[:300])

    # an IMP on another machine of ours: the real machine sends there
    S.write_local(dict(S.base_local, machines={'ctl': {'control': True, 'address': '192.0.2.1'},
                                              'far': {'ssh': 'far.invalid', 'address': '192.0.2.50',
                                                      'portoffset': OFF + 100}},
                       imps=[{'number': 6, 'machine': 'far'}, {'number': 12, 'machine': 'far'},
                             {'number': 31, 'machine': 'far'}],
                       hosts=[{'name': h, 'machine': 'far'} for h in ('MIT-MULTICS', 'MIT-DMS', 'MIT-ML')]))
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.10', env={'ARPA_MACHINE': 'ctl'})
    hp2, ip2 = hp + 100, ip + 100
    check('imp-elsewhere', rc == 0 and 'at -u imp %d:192.0.2.50:%d' % (hp2, ip2) in out, out)
    h = S.host(S.json('list', '--json'), 'MIT-AI')
    check('imp-elsewhere-json', h.get('machine') == 'far' and (h.get('imp_link') or {}).get('imp_address') == '192.0.2.50'
          and 'attach -u hi3 %d:192.0.2.10:%d' % (ip2, hp2) in S.gen('imp6.simh'), json.dumps(h)[:400])
    S.write_local(S.base_local)

    # somebody else's host: refused (their description says where it runs)
    seg = os.path.join(S.dir, 'them.json')
    json.dump({'format': 'arpanet-zoo-segment', 'segment': 'them', 'exported': '2026-12-22T12:00:00',
               'imps': [{'number': 11, 'name': 'IMP 11', 'state': 'active'}],
               'hosts': [{'name': 'SU-AI', 'imp': 11, 'host': 0, 'state': 'active'}], 'lines': [], 'border': []},
              open(seg, 'w'))
    S.write_local(dict(S.base_local, foreign={'them': {'file': seg, 'imps': [11]}}))
    rc, out = S.arpa('external', 'su-ai', '192.0.2.1')
    check('refuse-foreign', rc != 0 and 'belongs to segment them' in out, out)
    S.write_local(S.base_local)

    # loopback: a "real machine" on this computer (tests/nettest.py external-fake)
    rc, out = S.arpa('external', 'sri-ai', '127.0.0.1')
    check('loopback', rc == 0 and 'at -u imp %d:127.0.0.1:%d' % (21000 + 102 + OFF, 20000 + 102 + OFF) in out, out)
    S.arpa('external', 'sri-ai', '--remove')

    # another overlay of the profile overrides network.local.json: refused, file unchanged
    prof = os.path.join(S.repo, 'profiles.local.json')
    ov = os.path.join(S.dir, 'its-again.json')
    json.dump({'hosts': [{'name': 'MIT-AI', 'cage': 'its'}]}, open(ov, 'w'))
    json.dump({'profiles': {'its-again': {'description': 'test', 'overlays': [ov]}}}, open(prof, 'w'))
    S.arpa('use', 'its-again')
    snap = open(S.local).read()
    rc, out = S.arpa('external', 'mit-ai', '192.0.2.10')
    check('overridden', rc != 0 and 'another overlay' in out and open(S.local).read() == snap, out)
    S.arpa('use', 'single')
    os.unlink(prof)



def tests_machines(S):
    """Two machines of ours that reach each other over two networks (a LAN
    and a VPN): a machine's "addresses" by peer, and a line kept plain with
    "via": false while links.local.json has a bridged link for it."""
    m6, m12 = 11000 + 100 * 1 + 6 + OFF, 11000 + 100 * 2 + 12 + OFF      # IMP 6 mi1, IMP 12 mi2 (line 12-6)
    mach = {'here': {'control': True, 'address': '192.0.2.1', 'addresses': {'east': '198.51.100.1'}},
            'east': {'ssh': 'east.invalid', 'address': '192.0.2.2', 'portoffset': OFF}}
    S.write_local(dict(S.base_local, machines=mach, imps=[{'number': 6, 'machine': 'east'}]))
    rc, out = S.arpa('gen')
    g12, g6 = S.gen('imp12.simh'), S.gen('imp6.simh')
    check('addresses-gen', rc == 0 and 'attach -u mi2 %d:192.0.2.2:%d' % (m12, m6) in g12 and
          'attach -u mi1 %d:198.51.100.1:%d' % (m6, m12) in g6, out + g12[-300:] + g6[-300:])
    lst = S.json('list', '--json')
    me = [m for m in lst.get('machines', []) if m.get('name') == 'here']
    check('addresses-json', me and me[0].get('addresses') == {'east': '198.51.100.1'}, str(me))
    for bad, why in (({'nowhere': '198.51.100.1'}, 'not another machine'), ({'east': 'vpn.example'}, 'not an IPv4')):
        m2 = json.loads(json.dumps(mach))
        m2['here']['addresses'] = bad
        S.write_local(dict(S.base_local, machines=m2, imps=[{'number': 6, 'machine': 'east'}]))
        rc, out = S.arpa('list')
        check('addresses-refused-%s' % why.split()[-1].lower(), rc != 0 and why in out, out[-300:])
    # "via": false: the line stays plain although links.local.json has a link for it
    links = os.path.join(S.dir, 'links.json')
    json.dump({'links': {'line-6-12-test': {'id': 'line-6-12-test', 'line': [6, 12], 'secret': '00' * 32,
                                            'via': {'id': 'line-6-12-test', 'rendezvous': 'rv.example:4004'}}}},
              open(links, 'w'))
    def line126(extra):
        S.write_local(dict(S.base_local, machines=mach, imps=[{'number': 6, 'machine': 'east'}], **extra))
        rc, out = S.arpa('list', '--json', env={'ARPA_LINKS': links})
        try:
            d = json.loads(out)
        except ValueError:
            return {'_error': out[-300:]}
        return ([l for l in d['lines'] if sorted(l['imps']) == [6, 12]] or [{}])[0]
    ln = line126({})
    check('via-from-links', (ln.get('via') or {}).get('rendezvous') == 'rv.example:4004', str(ln))
    ln = line126({'lines': [{'imps': [12, 6], 'via': False}]})
    check('via-false', '_error' not in ln and ln.get('via') is None and ln.get('ports') == [m12, m6], str(ln))
    S.write_local(S.base_local)


# the stale-socket check in a network namespace of our own (no root): a socket
# connected from 10.9.0.2, then the address renumbered to 10.9.0.3
STALE_PY = r"""
import socket, subprocess, sys
sys.path.insert(0, sys.argv[1])
import arpazoo as Z
def sh(c):
    subprocess.run(c, shell=True, check=True, capture_output=True)
sh('ip link set lo up; ip link add d0 type dummy; ip link set d0 up; ip addr add 10.9.0.2/24 dev d0')
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(('', 11612))
s.connect(('10.9.0.9', 11706))
cfg = 'attach -u mi2 11612:10.9.0.9:11706\nattach -u mi1 11512:127.0.0.1:11604\n'
before = Z.stale_sockets(cfg)
sh('ip addr del 10.9.0.2/24 dev d0; ip addr add 10.9.0.3/24 dev d0')
after = Z.stale_sockets(cfg)
try:
    s.send(b'x')
    sent = 'ok'
except OSError as e:
    sent = str(e)
print(repr((before, after, sent)))
"""


def tests_addresses(S):
    """A per-peer address "auto" (the source of the route to that peer,
    resolved where arpa gen runs), the notes on an address this machine
    does not have, and an IMP's socket that still sends from an old one."""
    m6, m12 = 11000 + 100 * 1 + 6 + OFF, 11000 + 100 * 2 + 12 + OFF
    sys.path.insert(0, os.path.join(S.repo, 'lib'))
    import arpazoo as Z
    peer = '192.0.2.2'
    src = Z.route_source(peer)
    mach = {'here': {'control': True, 'address': '192.0.2.1', 'addresses': {'east': 'auto'}},
            'east': {'ssh': 'east.invalid', 'address': peer, 'portoffset': OFF}}
    S.write_local(dict(S.base_local, machines=mach, imps=[{'number': 6, 'machine': 'east'}]))
    rc, out = S.arpa('gen')
    g6 = S.gen('imp6.simh')
    if src is None:
        check('addresses-auto-gen', rc != 0 and 'no route' in out, out[-300:])
    else:
        check('addresses-auto-gen', rc == 0 and 'attach -u mi1 %d:%s:%d' % (m6, src, m12) in g6, out + g6[-300:])
        lst = S.json('list', '--json')
        me = [m for m in lst.get('machines', []) if m.get('name') == 'here']
        check('addresses-auto-json', me and me[0].get('addresses') == {'east': src}, str(me))
    # the agent gives the other machine the control's value
    rc, out = S.arpa('gen', env={'ARPA_MACHINE': 'east', 'ARPA_AUTO_ADDRESSES': json.dumps({'here': {'east': '203.0.113.7'}})})
    check('addresses-auto-agent', 'attach -u mi1 %d:203.0.113.7:%d' % (m6, m12) in S.gen('imp6.simh'),
          out[-300:] + S.gen('imp6.simh')[-300:])
    m2 = json.loads(json.dumps(mach))
    m2['east']['addresses'] = {'here': 'auto'}
    S.write_local(dict(S.base_local, machines=m2, imps=[{'number': 6, 'machine': 'east'}]))
    rc, out = S.arpa('list')
    check('addresses-auto-control-only', rc != 0 and 'only the control machine' in out, out[-300:])
    # notes: a written address that is not the source of the route to the peer
    if src is not None:
        m3 = json.loads(json.dumps(mach))
        wrong = '198.51.100.1' if src != '198.51.100.1' else '198.51.100.2'
        m3['here']['addresses'] = {'east': wrong}
        S.write_local(dict(S.base_local, machines=m3, imps=[{'number': 6, 'machine': 'east'}]))
        rc, out = S.arpa('status', '--json')
        try:
            notes = json.loads(out).get('address_notes')
        except ValueError:
            notes = out[-300:]
        check('addresses-note-wrong', isinstance(notes, list) and len(notes) == 1 and
              'reaches east from %s now' % src in notes[0] and '"east": "auto"' in notes[0], str(notes))
        m3['here']['addresses'] = {'east': src}
        S.write_local(dict(S.base_local, machines=m3, imps=[{'number': 6, 'machine': 'east'}]))
        rc, out = S.arpa('status', '--json')
        try:
            notes = json.loads(out).get('address_notes')
        except ValueError:
            notes = out[-300:]
        check('addresses-note-right', notes == [], str(notes))
        # a machine without its "address" (and no per-peer one): said, with the addresses it has
        n2 = _two(Z, S, {'here': {'control': True, 'address': '192.0.2.250'},
                         'east': {'ssh': 'east.invalid', 'address': peer}})
        notes = Z.address_notes(n2, n2.machines['here'], {'192.0.2.1', '127.0.0.1'}, lambda ip: src)
        check('addresses-note-missing', len(notes) == 1 and 'has no address 192.0.2.250' in notes[0] and
              '192.0.2.1' in notes[0] and '127.0.0.1' not in notes[0], str(notes))
    S.write_local(S.base_local)
    # the IMP's socket that keeps the old source address (a user and network namespace; no root)
    r = subprocess.run(['unshare', '-rn', sys.executable, '-c', STALE_PY, os.path.join(S.repo, 'lib')],
                       capture_output=True, text=True, timeout=60)
    if r.returncode or not r.stdout.strip():
        print('SKIP addresses-stale-socket: no network namespace here (%s)' % (r.stderr.strip()[-200:]))
        return
    before, after, sent = eval(r.stdout.strip())
    check('addresses-stale-socket', before == {} and set(after) == {'mi2'} and 'sends from 10.9.0.2' in after['mi2']
          and 'from 10.9.0.3 now' in after['mi2'] and sent != 'ok', r.stdout)


def _two(Z, S, machines):
    """A Net of the sandbox with MACHINES, and its machine "here"."""
    S.write_local(dict(S.base_local, machines=machines))
    old = dict(os.environ)
    try:
        for k in ('ARPA_NETWORK', 'ARPA_RUN', 'ARPA_MACHINE'):
            os.environ.pop(k, None)
        net = Z.Net()
    finally:
        os.environ.clear()
        os.environ.update(old)
    return net


if __name__ == '__main__':
    sys.exit(main())
