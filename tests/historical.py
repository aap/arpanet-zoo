#!/usr/bin/env python3
"""tests/historical.py: the historical networks, offline (arpa test --historical).

networks/arpanet-1973.json and networks/arpanet-1975.json, alone and with
the overlays of examples/ made for them (every IMP with a system of ours;
every IMP; the three segments of doc/historical.md's worked example, with
their exports to each other), are built (arpazoo.Net, in a subprocess
with a temporary runtime) and checked: every line's IMPs exist, no IMP has
more than five lines, each IMP could run every line and every runnable
host at once (HOST34), no two ports are the same (every IMP live, at port
offsets 0 and 5000), every active host has a cage and every cage exists,
host names fit the systems' tables (TENEX 1.33/1.34 capacity), every
historical host says where it comes from, the default live set is one
island and joins SRI-AI, UTAH-20, the MIT hosts and BBN-TENEX, no running
host sits where the IMPs' status reports go, and arpa gen, list, status
and graph run.  PASS/FAIL lines like arpa test."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
import compat  # noqa: E402,F401  (Python 3.6: subprocess's capture_output=, text=)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []
YEARS = ('1973', '1975')


def check(name, ok, detail=''):
    RESULTS.append((name, bool(ok)))
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, ': ' + detail if detail else ''), flush=True)


PROBE = r'''
import json, os, sys
sys.path.insert(0, os.path.join(%(repo)r, 'lib'))
import arpazoo as Z
net = Z.Net(%(files)r)
out = {'imps': [], 'hosts': [], 'lines': [], 'warnings': net.warnings(), 'host34': {}, 'worst34': {}}
for i in net.imps:
    out['imps'].append({'number': i.number, 'state': i.cfgstate, 'type': i.get('type'), 'machine': i.machine,
                        'uncertain': i.get('uncertain'), 'pos': i.get('pos'), 'geo': i.get('geo')})
    if i.active:
        out['host34'][i.number] = Z.host34(net, i)[0]
    # worst case: every line of the IMP and every runnable host on it at once
    ks = [k for k, p, pk, ln in net.lines_of(i) if k is not None]
    hs = [h.index for h in net.hosts_on(i) if h.tier == 'runnable']
    mk, mh = max(ks or [0]), max(hs or [-1]) + 1
    out['worst34'][i.number] = [mk, mh, any(mk <= m and mh <= h for m, h in Z.HOST34.values())]
for h in net.hosts:
    out['hosts'].append({'name': h.name, 'imp': h.imp, 'host': h.index, 'state': h.cfgstate, 'tier': h.tier,
                         'cage': h.get('cage'), 'nicknames': h.get('nicknames', []),
                         'authenticity': h.get('authenticity'), 'history': h.get('history'),
                         'their_state': h.get('their_state'), 'segment': h.foreign})
for ln in net.lines:
    out['lines'].append({'a': ln['a'], 'b': ln['b'], 'ka': ln['ka'], 'kb': ln['kb'], 'state': ln['state'],
                         'border': ln['border'], 'far': ln['far'], 'foreign': ln['foreign'],
                         'active': net.line_active(ln)})
out['islands'] = Z.islands(net)
out['tenex'] = Z.tenex_table(net, '\n')
out['elf'] = Z.elf_table(net)
out['table'] = [h.name for h in net.table_hosts()]
print(json.dumps(out))
'''


def probe(files, run, env=None):
    e = dict(os.environ, ARPA_RUN=run)
    e.pop('ARPA_NETWORK', None)
    e.pop('ARPA_PORTOFFSET', None)
    e.update(env or {})
    r = subprocess.run([sys.executable, '-c', PROBE % {'repo': REPO, 'files': files}], env=e,
                       capture_output=True, text=True)
    if r.returncode:
        return None, (r.stderr or r.stdout).strip()[-400:]
    return json.loads(r.stdout), None


def arpa(args, files, run, env=None):
    # ARPA_LINKS: never the user's own links.local.json (their links would change what a line's far end is)
    e = dict(os.environ, ARPA_RUN=run, ARPA_NETWORK=':'.join(files), ARPA_LINKS=os.path.join(run, 'no-links.json'))
    e.update(env or {})
    return subprocess.run([os.path.join(REPO, 'arpa')] + args, env=e, capture_output=True, text=True,
                          cwd=REPO, timeout=120)


def all_ports(net, offsets=(0,)):
    """Every port a node would bind with every IMP live: [(class, port, what)]."""
    sys.path.insert(0, os.path.join(REPO, 'lib'))
    import arpazoo as Z
    out = []
    for off in offsets:
        cnt = {}
        for ln in net['lines']:
            for n in (ln['a'], ln['b']):
                cnt[n] = cnt.get(n, 0) + 1
                out.append(('udp', Z.PORTS['modem'] + 100 * cnt[n] + n + off, 'IMP %d line %d (+%d)' % (n, cnt[n], off)))
        for i in net['imps']:
            out.append(('tcp', Z.PORTS['imp-console'] + i['number'] + off, 'IMP %d console (+%d)' % (i['number'], off)))
        for h in net['hosts']:
            for c, proto in (('imp-host', 'udp'), ('host-imp', 'udp'), ('tty', 'tcp'), ('console', 'tcp')):
                out.append((proto, Z.PORTS[c] + 100 * h['host'] + h['imp'] + off, '%s %s (+%d)' % (h['name'], c, off)))
        out.append(('tcp', Z.PORTS['web'] + off, 'web (+%d)' % off))
    return out


def check_network(tag, d, files, run, expect_hosts=None):
    # lines: endpoints and counts (Net dies on a missing IMP or a sixth line: getting here is the check)
    imps = {i['number'] for i in d['imps']}
    check('%s-lines-have-imps' % tag, all(ln['a'] in imps and ln['b'] in imps for ln in d['lines']),
          '%d lines, %d IMPs' % (len(d['lines']), len(imps)))
    pairs = [tuple(sorted((ln['a'], ln['b']))) for ln in d['lines']]
    check('%s-lines-unique' % tag, len(pairs) == len(set(pairs)))
    per = {}
    for a, b in pairs:
        per[a] = per.get(a, 0) + 1
        per[b] = per.get(b, 0) + 1
    check('%s-five-lines-at-most' % tag, max(per.values()) <= 5,
          'most: IMP %d with %d' % max(((n, c) for n, c in per.items()), key=lambda x: x[1]))
    bad34 = {n: w for n, w in d['worst34'].items() if not w[2]}
    check('%s-host34-worst-case' % tag, not bad34,
          'every IMP can serve all its lines and runnable hosts at once' if not bad34 else
          'cannot: %s' % ', '.join('IMP %s (line %d, host %d)' % (n, w[0], w[1] - 1) for n, w in bad34.items()))
    addrs = [(h['imp'], h['host']) for h in d['hosts'] if h['state'] != 'offline']
    check('%s-addresses-unique' % tag, len(addrs) == len(set(addrs)))
    names = [h['name'] for h in d['hosts']]
    check('%s-names-unique' % tag, len(names) == len(set(names)))
    badn = [n for h in d['hosts'] for n in [h['name']] + h['nicknames']
            if not re.fullmatch(r'[A-Z][A-Z0-9-]{0,38}', n)]
    check('%s-names-fit-tables' % tag, not badn, ', '.join(badn))
    # ports, every IMP and host live, at offsets 0 and 5000
    ps = all_ports(d, (0, 5000))
    seen, dup = {}, []
    for proto, p, what in ps:
        if (proto, p) in seen:
            dup.append('%s %d: %s and %s' % (proto, p, seen[(proto, p)], what))
        seen[(proto, p)] = what
    check('%s-ports-distinct' % tag, not dup, '%d ports' % len(ps) if not dup else '; '.join(dup[:4]))
    check('%s-ports-in-range' % tag, all(1024 <= p < 65536 for _, p, _ in ps),
          '%d..%d' % (min(p for _, p, _ in ps), max(p for _, p, _ in ps)))
    # cages
    missing = [h['name'] for h in d['hosts'] if h['state'] == 'active' and not h['cage']]
    check('%s-active-hosts-have-cages' % tag, not missing, ', '.join(missing))
    nocage = sorted({h['cage'] for h in d['hosts'] if h['cage'] and not os.path.isdir(os.path.join(REPO, 'cages', h['cage']))})
    check('%s-cages-exist' % tag, not nocage, ', '.join(nocage))
    # history: every historical host says where it is from; authenticity values
    nohist = [h['name'] for h in d['hosts'] if h['tier'] == 'historical' and not h['history'] and not h['segment']]
    check('%s-historical-hosts-sourced' % tag, not nohist, ', '.join(nohist[:6]))
    badauth = [h['name'] for h in d['hosts'] if h['authenticity'] not in (None, 'real', 'earlier', 'later', 'stand-in', 'extra')]
    check('%s-authenticity-values' % tag, not badauth, ', '.join(badauth))
    noauth = [h['name'] for h in d['hosts'] if h['tier'] == 'runnable' and not h['authenticity'] and not h['segment']]
    check('%s-runnable-hosts-say-what-they-are' % tag, not noauth, ', '.join(noauth))
    nopos = [i['number'] for i in d['imps'] if i['state'] != 'foreign' and not (i['pos'] and i['geo'])]
    check('%s-imps-placed' % tag, not nopos, 'pos and geo for every IMP' if not nopos else 'none for %s' % nopos)
    # host tables: TENEX 1.34 (HOSTS.MAC: NHOSTS 400, NHSTN 600 octal) and 1.33 (NHSTN 1000 octal)
    tl = [l for l in d['tenex'].split('\n') if l]
    words = sum((len(l.split(',')[1]) + 1 + 4) // 5 for l in tl)
    check('%s-tenex-table-fits' % tag, len(tl) <= 0o400 and words <= 0o600,
          '%d names of 256, %d words of 384 (1.34)' % (len(tl), words))
    elfn = len([l for l in d['elf'].split('\n') if '$DFDIR' in l])
    check('%s-elf-table' % tag, elfn > 0, '%d hosts, %d names' % (d['elf'].count('$DFH'), elfn))
    # islands
    isl = d['islands']
    check('%s-one-island' % tag, len(isl['islands']) == 1,
          '%d island(s): %s' % (len(isl['islands']), '; '.join(' '.join(map(str, g['imps'])) for g in isl['islands'])))
    if expect_hosts:
        got = set(isl['islands'][0]['hosts']) if isl['islands'] else set()
        check('%s-island-joins' % tag, set(expect_hosts) <= got, ', '.join(sorted(set(expect_hosts) - got)) or
              ', '.join(expect_hosts))
    # the IMPs' status reports: with IMP 5 down they go to host 0 of the lowest live IMP(s)
    ncc = [w for w in d['warnings'] if 'status reports' in w]
    check('%s-status-reports-harmless' % tag, not ncc, '; '.join(ncc))
    # the commands at this size
    for c in (['gen'], ['list'], ['list', '--json'], ['status'], ['graph', '--static'], ['graph', '--dot', '--static'],
              ['hosts', '--help']):
        if c[0] == 'hosts':
            continue
        r = arpa(c, files, run)
        check('%s-arpa-%s' % (tag, '-'.join(x.strip('-') for x in c)), r.returncode == 0,
              (r.stderr or '').strip()[-200:] if r.returncode else '%d lines' % len(r.stdout.splitlines()))
        if c == ['list'] and '-' not in tag:
            n = len(r.stdout.splitlines())
            check('%s-list-short' % tag, n < 60, '%d lines (the dark ones left out)' % n)


def main():
    tmp = tempfile.mkdtemp(prefix='histtest-', dir='/var/tmp' if os.path.isdir('/var/tmp') else None)
    run = os.path.join(tmp, 'run')
    ours = ['SRI-AI', 'UTAH-20', 'MIT-DMS', 'MIT-AI', 'MIT-ML', 'MIT-MULTICS', 'BBN-TENEX', 'LINUX']
    try:
        for y in YEARS:
            base = os.path.join(REPO, 'networks', 'arpanet-%s.json' % y)
            raw = json.load(open(base))
            check('%s-loads' % y, True, '%d IMPs, %d lines, %d hosts' % (len(raw['imps']), len(raw['lines']), len(raw['hosts'])))
            for tag, extra, exp in (('', [], ours),
                                    ('-all', [os.path.join(REPO, 'examples', 'arpanet-%s-all.json' % y)],
                                     ours + ['SU-AI', 'ISI-SPEECH11']),
                                    ('-every-imp', [os.path.join(REPO, 'examples', 'arpanet-%s-every-imp.json' % y)],
                                     ours + ['SU-AI', 'ISI-SPEECH11'])):
                files = [base] + extra
                d, err = probe(files, run)
                check('%s%s-builds' % (y, tag), d is not None, err or '')
                if d is None:
                    continue
                check_network(y + tag, d, files, run, exp)
                if tag == '-every-imp':
                    wanted = {'4': 'a TIP', '6': 'four hosts'}
                    if y == '1975':
                        wanted['15'] = 'four lines'
                    for n, what in wanted.items():
                        p = os.path.join(run, 'gen', 'imp%s.simh' % n)
                        t = open(p).read() if os.path.exists(p) else ''
                        check('%s-imp%s-config (%s)' % (y + tag, n, what), 'go' in t and 'dep 1005' in t,
                              ' '.join(l for l in t.split('\n') if l.startswith('dep 1005')))
            # the private systems of fable-run: a local overlay turns them on (doc/historical.md)
            priv = os.path.join(tmp, 'private.json')
            json.dump({'cages': {'bbn129': {'path': os.path.join(REPO, 'tests', 'dummy-cage')}},
                       'hosts': [{'name': 'BBN-TENEXA', 'state': 'active', 'cage': 'bbn129'},
                                 {'name': 'BBN-TENEXB', 'state': 'active', 'cage': 'bbn129'}]}, open(priv, 'w'))
            d, err = probe([base, priv], run)
            check('%s-private-overlay' % y, d is not None and all(
                h['state'] == 'active' and h['imp'] == 5 for h in d['hosts'] if h['name'] in ('BBN-TENEXA', 'BBN-TENEXB')),
                err or 'BBN-TENEXA and BBN-TENEXB active on IMP 5')
        # the worked example: three segments of 1975, each with the others' exports
        seg = os.path.join(tmp, 'seg')
        os.makedirs(os.path.join(seg, 'peers'))
        names = ('aap', 'oscar', 'lars')
        files = {}
        for s in names:
            o = json.load(open(os.path.join(REPO, 'examples', 'arpanet-1975-segment-%s.json' % s)))
            for f in o.get('foreign', {}).values():
                f['file'] = os.path.join(seg, 'peers', os.path.basename(f['file']))
            p = os.path.join(seg, '%s.json' % s)
            json.dump(o, open(p, 'w'))
            files[s] = [os.path.join(REPO, 'networks', 'arpanet-1975.json'), p]
        for s in names:
            r = arpa(['export'], files[s], os.path.join(seg, 'run-' + s))
            check('segment-%s-export' % s, r.returncode == 0, (r.stderr or '').strip()[-200:])
            open(os.path.join(seg, 'peers', '%s.json' % s), 'w').write(r.stdout)
        for s in names:
            d, err = probe(files[s], os.path.join(seg, 'run-' + s))
            check('segment-%s-builds' % s, d is not None, err or '')
            if d is None:
                continue
            isl = d['islands']
            check('segment-%s-one-island' % s, len(isl['islands']) == 1,
                  ' / '.join(' '.join(map(str, g['imps'])) for g in isl['islands']))
            borders = [ln for ln in d['lines'] if ln['border'] and ln['active']]
            check('segment-%s-joined' % s, borders and all(ln['far'] for ln in borders),
                  ', '.join('%d-%d' % (ln['a'], ln['b']) for ln in borders))
            mine = [h['name'] for h in d['hosts'] if h['state'] == 'active']
            theirs = [h['name'] for h in d['hosts'] if h['segment'] and h['their_state'] == 'active']
            check('segment-%s-hosts' % s, 'LINUX' in mine or any(n.startswith('LINUX-') for n in mine),
                  'ours %s; theirs %s' % (', '.join(mine), ', '.join(theirs)))
            check('segment-%s-tables-agree' % s, d['table'] == probe(files['lars'], os.path.join(seg, 'run-lars'))[0]['table'],
                  '%d names' % len(d['table']))
        # the owner's literal example: aap 2, 34, 4; oscar 6, 44, 31: islands and what joins them
        lit = os.path.join(tmp, 'lit.json')
        json.dump({'name': 'aap', 'live': {'imps': [2, 34, 4]},
                   'foreign': {'oscar': {'file': os.path.join(tmp, 'none.json'), 'imps': [6, 44, 31]}}}, open(lit, 'w'))
        for y, light in (('1973', [[21], [12]]), ('1975', [[21], [12, 47]])):
            d, err = probe([os.path.join(REPO, 'networks', 'arpanet-%s.json' % y), lit], run)
            j = sorted(x['light'] for x in d['islands']['joins']) if d else None
            check('%s-islands-of-2-34-4-and-6-44-31' % y, d and len(d['islands']['islands']) == 3 and j == sorted(light),
                  err or 'joins: %s' % j)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n = sum(1 for _, ok in RESULTS if ok)
    print('%d/%d PASS' % (n, len(RESULTS)))
    return 0 if n == len(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
