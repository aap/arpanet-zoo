"""webfixture: a made-up status for the page (ARPA_WEB_FIXTURE, doc/web.md),
for looking at states that need several machines or other people's
segments without running them: the description's own (arpa list --json,
nothing judged, no ssh), every node in the state its place makes likely.

    ARPA_NETWORK=networks/arpanet-1975.json:examples/arpanet-1975-segment-aap.json \\
        python3 tests/webfixture.py OUT.json [--booting NAME] [--down NAME] [--silent NAME]
    ARPA_WEB_FIXTURE=OUT.json ./arpa web --port 18401

The states: our active nodes on this machine UP (IMPs with every line
receiving, hosts on the net and ready at their IMP), on another machine
UNREACHABLE (that machine does not answer); other segments' IMPs and hosts
SEEN; dark ones historical; --booting/--down/--silent NAME change one node
(a host BOOTING, one of ours DOWN -- an external host: its IMP sees it not
ready --, a foreign host SILENT); an external host (cages/external) is UP
with no process, judged by its IMP; --ncc gives a
running BBN-NCC its own view (lamps of the running IMPs 1-31 but the highest,
which it calls DN, and its alarm).  Lines: up between
two that run, unreachable to a machine that does not answer, up from ours to
another segment's (our end receives), dark (inactive) to a dark IMP.
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv):
    out, mods = None, {}
    it = iter(argv)
    for a in it:
        if a in ('--booting', '--down', '--silent'):
            mods[next(it).upper()] = a[2:]
        elif a == '--ncc':
            mods['--ncc'] = True
        else:
            out = a
    if not out:
        print(__doc__)
        return 2
    d = json.loads(subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), 'arpa'), 'list', '--json'],
                                  capture_output=True, text=True, check=True).stdout)
    here = {m['name']: m['here'] for m in d['machines']}
    now = time.strftime('%Y-%m-%dT%H:%M:%S')
    st = {}
    pid = [30000]

    def base(n, kind):
        r = {'id': n['id'], 'name': n['name'], 'kind': kind, 'config': n['config'], 'state': n['config'],
             'net': None, 'pid': None, 'evidence': ['fixture (tests/webfixture.py)'], 'since': None,
             'machine': n.get('machine')}
        if kind == 'host':
            r['address'] = n['address']
        c = n['config']
        if c == 'active':
            if here.get(n.get('machine'), True):
                pid[0] += 1
                r.update(state='up', pid=pid[0], since=now)
                if kind == 'host':
                    r.update(net='on', imp_sees_ready=True)
                if n.get('external'):
                    # a real machine elsewhere (cages/external): no process here, judged by its IMP
                    r.update(pid=None, since=None, external=True, link_address=n.get('link_address'),
                             evidence=['external host at %s: a real machine, not run by arpa' % n.get('link_address'),
                                       'IMP %d hi%d sees the host interface ready (fixture)' % (n['address']['imp'],
                                                                             n['address']['host'] + 1)])
                    pid[0] -= 1
            else:
                r.update(state='unreachable', evidence=['machine %s does not answer (fixture)' % n.get('machine')])
        elif c == 'foreign':
            r.update(state='seen', segment=n.get('segment'),
                     evidence=['segment %s (fixture): our IMPs see it' % n.get('segment')])
        m = mods.get(n['name'].upper())
        if m == 'booting':
            r.update(state='starting', net=None, imp_sees_ready=False)
        elif m == 'down' and n.get('external'):
            r.update(state='down', net=None, imp_sees_ready=False,
                     evidence=r['evidence'][:1] + ['IMP %d hi%d sees the host interface not ready (fixture)' % (
                         n['address']['imp'], n['address']['host'] + 1)])
        elif m == 'down':
            r.update(state='down', pid=None, since=None, net=None, imp_sees_ready=None, installed=True)
        elif m == 'silent':
            r.update(state='silent', evidence=['our IMP hears nothing from it (fixture)'])
        return r

    for i in d['imps']:
        st[i['id']] = base(i, 'imp')
    for h in d['hosts']:
        st[h['id']] = base(h, 'host')
    imp = {i['number']: st[i['id']] for i in d['imps']}
    lines = []
    for ln in d['lines']:
        a, b = (imp[x] for x in ln['imps'])
        e = {'imps': ln['imps'], 'state': ln['config'], 'evidence': ['fixture']}
        sa, sb = a['state'], b['state']
        if ln['config'] in ('inactive', 'planned'):
            e['state'] = ln['config']
        elif 'unreachable' in (sa, sb):
            e['state'] = 'unreachable'
        elif ln['border']:
            e['segment'] = ln['segment']
            e['state'] = 'up' if 'up' in (sa, sb) else 'down'
        elif sa == 'up' and sb == 'up':
            e['state'] = 'up'
        elif ln['config'] == 'active':
            e['state'] = 'down'
        # the IMPs' own view of their lines (per direction)
        for x, k in ((a, ln['mi'][0]), (b, ln['mi'][1])):
            if k is not None and x.get('pid'):
                x.setdefault('lines', {})[str(k)] = 'receiving (40 words in 2 s)' if e['state'] == 'up' else 'silent (rx 0)'
        lines.append(e)
    live = [i['number'] for i in d['imps'] if imp[i['number']].get('pid')]
    for i in d['imps']:
        if imp[i['number']].get('pid'):
            imp[i['number']]['routes'] = {str(n): 0 for n in live}
    if mods.get('--ncc'):
        # BBN-NCC (cages/ncc) running: its lamps lit for the running IMPs 1-31 but the highest,
        # which it has declared DN (so one lamp differs from our status), its alarm on
        for h in d['hosts']:
            x = st[h['id']]
            if h.get('cage') == 'ncc' and x.get('pid'):
                run = sorted(n for n in live if n <= 31)
                lit, dn = run[:-1], run[-1:]
                lamps = 0
                for n in lit:
                    lamps |= 1 << ((16 - n) if n <= 16 else 16 + (32 - n))
                x['ncc'] = {'panel': {'age': 0.4, 'lamps': lamps, 'imps': lit, 'alarm': True, 'switches': 0o177777,
                                      'scans': 1000},
                            'log': dict({str(n): 'UP' for n in lit}, **{str(n): 'DN' for n in dn}),
                            'up': lit, 'down': dn, 'printed': True,
                            'converter': {'imp_ready': True, 'counts': {'reports': 40}, 'imps': live, 'time': 0}}
                x['evidence'] = ['NCC believes %d IMPs up (fixture)' % len(lit)]
    machines = {m: {'reachable': h, 'error': None if h else 'fixture: does not answer', 'took': 0.1}
                for m, h in here.items()}
    status = {'network': d['name'], 'time': now, 'portoffset': d['portoffset'], 'runtime': d['runtime'],
              'machine': [m for m, h in here.items() if h][0] if any(here.values()) else 'local',
              'tmux': os.path.join(d['runtime'], 'tmux.sock'), 'machines': machines,
              'imps': [st[i['id']] for i in d['imps']], 'hosts': [st[h['id']] for h in d['hosts']], 'lines': lines}
    with open(out, 'w') as f:
        json.dump(status, f, indent=1)
    print('%s: %d IMPs, %d hosts, %d lines' % (out, len(d['imps']), len(d['hosts']), len(lines)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
