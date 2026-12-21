#!/usr/bin/env python3
"""Make networks/arpanet-1973.json and networks/arpanet-1975.json, the two
historical ARPANET descriptions (doc/historical.md), from the dated tables of
arpanet_history (github: aap's ~/fun/arpanet_history, read-only here):

    python3 tools/historical.py [HISTDIR]     # HISTDIR: arpanet_history/data

Written once and committed; this script records how they were made and
every decision taken on the way (the tables below).  Run it again only to
remake them from scratch: hand edits to the JSON files would be lost.

* topology: the IMPs and lines of one logical map (data/network.json
  "snapshots", transcribed in data/topology.txt; satellite circuits from
  its "sat:" lines);
* IMPs: site, place, latitude/longitude from data/imps.tsv; for the map
  nodes whose number the 1974-77 maps do not print, arpanet_history's
  number from the 1982 map (uncertain) or, for the four without any,
  a free number of ours (made up: NUMBERLESS);
* hosts: 1973 from RFC 597 (10 Dec 1973, data/hosts-597.tsv); 1975 from
  RFC 597 overlaid with the TELNET surveys of 1974-75 (RFC 701, 702, 669,
  679, 703: data/telnet-surveys.tsv), as the UI mock-ups of
  wip/ui/fullnet did it (tools/build.py there, hosts1975);
* logical-map positions ("pos") from the mock-ups (read off the March 1977
  logical map; LOGICAL), geographic ones ("geo") from data/imps.tsv;
* our runnable hosts (cages) on their historical addresses (ZOO), with
  what each one is compared with the historical system ("authenticity").
"""
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HIST = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/fun/arpanet_history/data')


def tsv(p):
    return list(csv.DictReader(open(os.path.join(HIST, p)), delimiter='\t'))


H = json.load(open(os.path.join(HIST, 'network.json')))
SNAP = {s['id']: s for s in H['snapshots']}
IMPDIR = H['imps']
HOSTRANGE = H['hosts']

# --------------------------------------------------------------------------- decisions
# The two dates.
SNAPSHOTS = {
    '1973': {'map': 'm1973-09', 'hosts': 'RFC 597 (10 Dec 1973)'},
    '1975': {'map': 'm1975-10', 'hosts': 'RFC 597 (Dec 1973) and the TELNET surveys RFC 701, 702, 669, 679, 703 '
                                         '(Aug 1974 - Jul 1975), the latest name per address'},
}

# Map nodes without a number on any map: a free IMP number of ours (none of these is used by
# another IMP or host in either source, nor by the 1982 map's sites of 1975).  MADE UP.
NUMBERLESS = {'PURDUE': 38, 'SCRL': 39, 'PENTAGON': 54, 'SDAC2': 60}

# Positions on the logical map (BBN's style), as the mock-ups had them: read by eye off the
# March 1977 logical map (1000 px wide); nodes gone by 1977 placed where their 1975 lines put
# them (guesses: UCSB, SDC, UCSD, RML, PURDUE, ETAC, SDAC2, NSA).  Scaled here by 0.06 to the
# 60-wide coordinates of network.json's "pos" (Oscar's map); y grows downwards as there.
LOGICAL = {
    '45': (113, 128), '34': (283, 128), '4': (390, 128), '12': (470, 128), '47': (565, 128), '6': (660, 128),
    '31': (742, 128), '5': (835, 128), '50': (905, 128), '44': (660, 197), '10': (660, 268), '18': (583, 268),
    '49': (835, 200), '40': (835, 262), '30': (785, 262), '9': (835, 325), '58': (835, 370), '46': (835, 413),
    '29': (745, 413), '41': (905, 440), '42': (905, 490), '19': (835, 500), 'PENTAGON': (835, 588),
    '28': (765, 530), '17': (690, 530), '57': (785, 470), '26': (680, 455), 'SDAC2': (720, 485),
    '27': (640, 413), '20': (905, 540), '21': (283, 165), '2': (283, 205), '51': (225, 215), '16': (170, 215),
    '15': (113, 205), '36': (40, 205), '32': (283, 255), '43': (283, 320), '56': (200, 320), '11': (113, 322),
    '33': (283, 372), 'SCRL': (283, 420), '3': (210, 420), '1': (283, 465), '8': (360, 465), '23': (430, 465),
    '35': (225, 500), '7': (185, 530), '52': (150, 555), '22': (113, 588), '48': (300, 588), '13': (470, 588),
    '53': (600, 588), '37': (720, 588), '55': (430, 270), '14': (520, 270), 'PURDUE': (475, 200),
    '59': (520, 345), '24': (430, 372), '25': (430, 415),
}
# 1973: the same places, except CASE (IMP 13 was CASE then, GUNTER in 1975): between GWC, RADC
# and CMU, where its 1973 lines put it (a guess of ours).
LOGICAL_1973 = {'13': (520, 345)}
GUESSED_POS = {'3', '8', '35', '37', 'PURDUE', '20', 'SDAC2', '57'}

# Our runnable systems and the described ones, per year: where they go, what they are there.
# "authenticity": real (that system, within about a year of the date) | earlier | later (the same
# site's system, of another date) | stand-in (another system in its place) | extra (no
# historical host at that address: ours only).
SYSC = dict(nicknames=['BBN-SYSTEM-C', 'BBNC'], aliases=['system-c', 'c'], cage='tenex', system='system-c',
            type='TENEX', server=True, user=True, new=True,
            os='BBN TENEX 1.34.0, BBN-SYSTEM-C (Dec 1975)',
            hardware='KA10 with BBN pager, 256K, SA-10 with five 3330-1 packs, DC10, BBN clock (pdp10-ka)')
SRIAI = dict(aliases=['sri'], cage='tenex', system='sri-ai', type='TENEX', server=True, user=True, new=True,
             os='SRI-AIC TENEX 1.33.23 (May 1975)',
             hardware='KA10 with BBN pager, RP10 with eight RP02 packs, DC10 (pdp10-ka)')
UTAH20 = dict(aliases=['utah', 'tops-20'], cage='tops-20', type='TOPS20', server=True, user=True, new=True,
              os='TOPS-20AN Release 4, Monitor 4(3247) (1980)',
              hardware='KL10 model B, 1 MW, RP06, TU45, AN20 IMP interface (pdp10-kl)',
              needs='the RP06: arpa images fetch utah-20 (the release\'s image), or arpa install utah-20 from DEC\'s '
                    'installation tape (cages/tops-20/files/tapes-README.md)')
ELF = dict(aliases=['elf', 'elf-i'], cage='elf', type='ELF', server=False, user=True, new=True,
           os='ELF-I, ISI VOICE configuration (1974)',
           hardware='PDP-11/45, 64K, KW11-P, ISI IMP interface (Open SIMH pdp11 + II)')
LINUX = dict(aliases=['linux-ncp'], cage='linux', server=True, user=True, new=True,
             os='this Linux machine: linux-ncp\'s ncpd, ncp-telnet, ncp-ftp, ncp-mailsrv',
             hardware='the host computer (UDP to the IMP)')
MULTICS = dict(cage='multics', type='MULTICS', server=True, user=True, new=True,
               os='Multics MR12.8 (2023) standing in for MIT\'s Multics, behind a Linux NCP front end',
               hardware='DPS8M (Honeywell DPS-8/M); linux-ncp\'s ncpd is the ARPANET host, its front end carries '
                        'TELNET to Multics\'s terminal lines',
               needs='DPS8M (libuv\'s development package to build it) and the disk: arpa images fetch mit-multics, '
                     'or arpa install mit-multics (cages/multics/README.md)')

NCC = dict(aliases=['ncc', 'ncc52'], ncc=True, cage='ncc', type='NCC', server=False, user=False, new=False,
           os='NCC 52 (BBN, 5 Nov 1971), the ARPA Network Control Center\'s program: Oscar Vermeulen\'s '
              'reconstruction (cages/ncc)',
           hardware='Honeywell 316, 12K, the NCC\'s lamp panel and log Teletype (Open SIMH h316 with '
                    'patches/h316-ncc.patch)')


def its(name, nick, mini):
    return dict(nicknames=nick, cage='its', system=name.lower(), type='ITS', server=True, user=True, new=True,
                os='ITS (from Oscar Vermeulen\'s ARPANET reconstruction)',
                hardware='KA10, 1 MW, four RP03 (pdp10-ka, set cpu its)',
                needs='the packs: arpa images fetch %s, or arpa install %s from the ITS packs of '
                      'github.com/obsolescence/arpanet mini/%s (settings.its.mini)' % (name.lower(), name.lower(), mini))


SUAI = dict(nicknames=['SAIL'], aliases=['waits', 'suai'], cage='waits', type='WAITS', server=True, user=True,
            new=True, os='WAITS 6.17/K (Stanford, 16 Aug 1974), its own NCP (IMPSER) and LOGGER/LISTNR/FTPS from '
                         'SAILDART',
            hardware='KA10 with WAITS\'s two-segment mapping, three IBM 3330-2 packs, IMP interface at device 400 '
                     '(pdp10-ka, set cpu waits)',
            needs='the packs: arpa images fetch su-ai, or arpa install su-ai from the WAITS image of Oscar Vermeulen\'s '
                  'reconstruction and SAILDART\'s [NET,SYS] files (cages/waits/files-README.md)')
PRIVATE = dict(cage=None, type='TENEX', server=True, user=True, new=True, hardware='KA10, Telefile disk')

ZOO = {
    '1973': [
        dict(SYSC, name='BBN-TENEX', imp=49, host=3, state='active', authenticity='extra', hist=False,
             note='anachronism: System C is assembled as host 241 (IMP 49/3, its address from 1975), and IMP 49 '
                  'is not on the September 1973 map: here it hangs on IMP 5 as in network.json.  BBN\'s TENEX of '
                  '1973 is BBN-TENEXA (RFC 597: BBN-TENEX, host 69)'),
        dict(SRIAI, name='SRI-AI', imp=2, host=1, state='active', authenticity='later',
             note='the system of May 1975 on its 1973 address (RFC 597: SRI-AI, PDP-10, TENEX, limited server)'),
        dict(UTAH20, name='UTAH-20', imp=4, host=3, state='active', authenticity='extra',
             note='no host 4/3 in 1973 (UTAH-20 is a name of the 1980s): DEC\'s TENEX descendant beside UTAH-10'),
        dict(ELF, name='ISI-SPEECH11', imp=22, host=0, state='active', authenticity='real', uncertain=True,
             note='RFC 597: ISI-SPEECH11, PDP-11/45, user host from 1/74.  ELF-I in its ISI VOICE configuration: '
                  'that this host ran ELF is our inference from that configuration\'s name'),
        dict(LINUX, name='LINUX', imp=49, host=2, state='active', authenticity='extra',
             note='not historical: the way in from this machine (ncp-telnet, ncp-ftp), on our extra IMP 49'),
        dict(MULTICS, name='MIT-MULTICS', imp=6, host=0, state='active', authenticity='later',
             note='RFC 597: MIT-MULTICS, H-6180, server on IMP 6 until 17 Dec 1973, then on IMP 44 (host 44)'),
        dict(its('MIT-DMS', ['MIT-DM', 'DMS'], 'host70'), name='MIT-DMS', imp=6, host=1, state='active',
             authenticity='later'),
        dict(its('MIT-AI', ['AI'], 'host134'), name='MIT-AI', imp=6, host=2, state='active', authenticity='later'),
        dict(its('MIT-ML', ['ML'], 'host198'), name='MIT-ML', imp=6, host=3, state='active', authenticity='later'),
        dict(SUAI, name='SU-AI', imp=11, host=0, state='active', authenticity='later',
             note='WAITS of Aug 1974 on host 11 (RFC 597: SU-AI, PDP-10, SAIL, server)'),
        dict(PRIVATE, name='BBN-TENEXA', aliases=['system-a', 'a'], imp=5, host=1, state='planned', authenticity='earlier',
             os='BBN TENEX 1.29 (1972), System A',
             note='RFC 597 calls host 69 BBN-TENEX; BBN-TENEXA here, because our BBN-TENEX is System C (and the name '
                  'of 1975).  Private tape (fable-run): a local overlay turns it on (doc/historical.md)'),
        dict(PRIVATE, name='BBN-TENEXB', aliases=['system-b', 'b'], imp=5, host=2, state='planned', authenticity='earlier',
             os='BBN TENEX 1.29 (1972), System B',
             note='RFC 597: BBN-TENEXB, limited server.  Private tape (fable-run): a local overlay turns it on'),
        dict(name='UTAH-10', imp=4, host=0, state='planned', cage=None, type='TENEX', server=True, user=True, new=True,
             os='UTAH TENEX 1.28.03 (1972), from the 1.28 sources', authenticity=None,
             note='described, no cage yet (network.json has it the same way)'),
        dict(NCC, name='BBN-NCC', imp=5, host=0, state='active', authenticity='earlier',
             note='the NCC program of November 1971 on host 0 of IMP 5, where the IMP program of September 1973 '
                  'sends every IMP\'s reports (BBNIMP); RFC 597 (December 1973) has BBN-NCC on IMP 40 (not on the '
                  'September map) and BBN-11X here "for #69, 12/73".  It runs where IMP 5 runs (examples/no-ncc.json '
                  'turns it off)'),
    ],
    '1975': [
        dict(SYSC, name='BBN-TENEX', imp=49, host=3, state='active', authenticity='real',
             note='the BBN-TENEX of the July 1975 survey (RFC 703: host 241); our monitor is the release of Dec 1975'),
        dict(SRIAI, name='SRI-AI', imp=2, host=1, state='active', authenticity='real'),
        dict(UTAH20, name='UTAH-20', imp=4, host=3, state='active', authenticity='extra',
             note='no host 4/3 in 1975 (UTAH-20 is a name of the 1980s): DEC\'s TENEX descendant beside UTAH-10'),
        dict(ELF, name='ISI-SPEECH11', imp=22, host=0, state='active', authenticity='real', uncertain=True,
             note='RFC 597 (Dec 1973): ISI-SPEECH11, PDP-11/45, user host from 1/74 (user hosts are not in the '
                  'surveys of 1974-75; host 22 has that name in the 1983 table too).  ELF-I in its ISI VOICE '
                  'configuration: that this host ran ELF is our inference from that configuration\'s name'),
        dict(LINUX, name='LINUX', imp=49, host=2, state='active', authenticity='extra',
             note='not historical: the way in from this machine (ncp-telnet, ncp-ftp), on a free port of IMP 49'),
        dict(MULTICS, name='MIT-MULTICS', imp=44, host=0, state='active', authenticity='later',
             note='RFC 703 (Jul 1975): MIT-MULTICS, host 44'),
        dict(its('MIT-DMS', ['MIT-DM', 'DMS'], 'host70'), name='MIT-DMS', imp=6, host=1, state='active',
             authenticity='later'),
        dict(its('MIT-AI', ['AI'], 'host134'), name='MIT-AI', imp=6, host=2, state='active', authenticity='later'),
        dict(its('MIT-ML', ['ML'], 'host198'), name='MIT-ML', imp=6, host=3, state='active', authenticity='later'),
        dict(SUAI, name='SU-AI', imp=11, host=0, state='active', authenticity='earlier',
             note='WAITS of Aug 1974 on host 11 (RFC 703: SU-AI)'),
        dict(PRIVATE, name='BBN-TENEXA', aliases=['system-a', 'a'], imp=5, host=1, state='planned', authenticity='earlier',
             os='BBN TENEX 1.29 (1972), System A', uncertain=True,
             note='in 1975 BBN-TENEXA is host 197 (IMP 5/3, RFC 703); here on 5/1 (69), where its 1972 monitor '
                  'believes it is.  Private tape (fable-run): a local overlay turns it on'),
        dict(PRIVATE, name='BBN-TENEXB', aliases=['system-b', 'b'], imp=5, host=2, state='planned', authenticity='earlier',
             os='BBN TENEX 1.29 (1972), System B', uncertain=True,
             note='in 1975 BBN-TENEXB is host 49 (IMP 49/0, RFC 703); here on 5/2 (133), where its 1972 monitor '
                  'believes it is.  Private tape (fable-run): a local overlay turns it on'),
        dict(name='UTAH-10', imp=4, host=0, state='planned', cage=None, type='TENEX', server=True, user=True, new=True,
             os='UTAH TENEX 1.28.03 (1972), from the 1.28 sources', authenticity=None,
             note='described, no cage yet (network.json has it the same way)'),
        dict(name='SUMEX-AIM', imp=56, host=0, state='planned', cage=None, type='TENEX', server=True, user=True,
             new=True, os='SUMEX-AIM TENEX 1.31.82 (1977)', authenticity=None,
             hardware='KI10, 512K, RP10 with seven RP03, two RES-10 drums (pdp10-ki)',
             note='described: tenex-zoo runs it (sumex/run.sh) without the network; RFC 703: SUMEX-AIM, host 56'),
        dict(NCC, name='BBN-NCC', imp=5, host=0, state='active', authenticity='earlier',
             note='the NCC program of November 1971 on host 0 of IMP 5, where the IMP program sends every IMP\'s '
                  'reports (BBNIMP); in 1975 BBN-NCC was host 0 of IMP 40 (history.address), and host 0 of IMP 5 '
                  'BBN-11X.  It runs where IMP 5 runs (examples/no-ncc.json turns it off)'),
    ],
}

# Notes on single IMPs (sources that disagree)
IMP_NOTES = {
    ('1973', 44): 'MIT-IPC: on the September 1973 map, although the Q3 1973 quarterly says it would be installed in Q4 '
                  '(followed: the map)',
    ('1975', 45): 'the map\'s MOFFETT, numbered 45 as on the 1982 map; arpanet_history\'s imps.tsv calls 45 SCI (Palo '
                  'Alto) and RFC 703 lists host 45 SCI-TENEX: SCI-TENEX is on it, as RFC 703 says (followed: the map)',
    ('1975', 40): 'the NCC\'s IMP (BBN-NCC, host 40); the IMP program here sends the status reports to IMP 5 '
                  '(BBNIMP), not here: our BBN-NCC (cages/ncc) is host 0 of IMP 5',
}

# Hosts of the sources that are left out, and why (doc/historical.md lists them).
DROP_1973 = {
    (44, 0): 'MIT-MULTICS: RFC 597 lists it twice, on IMP 6 "till 12/17/73" and on IMP 44 "Server 12/17/73": '
             'in September 1973 it is on IMP 6',
    (15, 1): 'I4-TENEX: RFC 597 lists the name twice, host 79 is "Peripheral processor for #15" (a PDP-11): one '
             'name cannot have two addresses; host 15 keeps it',
}
# names of the sources that are not host names our tables take (letters, digits, -)
FIXNAME = {'UCLA-CCn': 'UCLA-CCN'}

TYPES = [('TENEX', 'TENEX'), ('ITS', 'ITS'), ('MULTICS', 'MULTICS'), ('ANTS', 'ANTS'), ('SAIL', None)]


HOSTKEYS = ['name', 'nicknames', 'aliases', 'imp', 'host', 'ncc', 'state', 'authenticity', 'uncertain', 'cage', 'system',
            'type', 'server', 'user', 'new', 'os', 'hardware', 'needs', 'note', 'history']


def addr_split(a):
    a = int(a)
    return a & 63, a >> 6


# --------------------------------------------------------------------------- IMPs and lines
def sat_pairs(mid):
    sat, cur = set(), None
    for l in open(os.path.join(HIST, 'topology.txt')):
        if l.startswith('@'):
            cur = l[1:].split('|')[0].strip()
        elif cur == mid and l.startswith('sat:'):
            sat.update(l[4:].split())
    return sat


def mapnet(mid, year):
    s = SNAP[mid]
    imps, key2num = [], {}
    for k, alias in s['mapnodes'].items():
        site = s['msite'].get(k)
        row = IMPDIR.get(site) if site else (IMPDIR.get(k) or IMPDIR.get(alias))
        if k.isdigit():
            num = int(k)
        else:
            num = NUMBERLESS[k]
        key2num[k] = num
        e = {'number': num, 'site': row['name'], 'place': row['place'], 'geo': [float(row['lat']), float(row['lon'])],
             'key': k, 'alias': alias}
        uncertain = []
        if site and k.isdigit():
            uncertain.append('number: the 1974-77 maps print none; %s keeps its number of the 1982 map '
                             '(arpanet_history\'s assumption)' % row['name'])
        if not k.isdigit():
            uncertain.append('number: no map prints one; %d is a free number of ours, made up' % num)
        p = (LOGICAL_1973 if year == '1973' else {}).get(k) or LOGICAL.get(k)
        if p:
            e['pos'] = [round(p[0] * 0.06, 1), round(p[1] * 0.06, 1)]
            if k in GUESSED_POS or (year == '1973' and k in LOGICAL_1973):
                uncertain.append('pos: placed by us where its lines put it')
        if uncertain:
            e['uncertain'] = uncertain
        if (year, num) in IMP_NOTES:
            e['note'] = IMP_NOTES[(year, num)]
        imps.append(e)
    sat = sat_pairs(mid)
    alias2k = {v: k for k, v in s['mapnodes'].items()}
    satk = set()
    for p in sat:
        x, y = p.split('-')
        satk.add(frozenset((alias2k.get(x, x), alias2k.get(y, y))))
    lines = []
    for a, b, t in s['links']:
        ln = {'imps': [key2num[a], key2num[b]]}
        if t == 'sat' or frozenset((a, b)) in satk:
            ln['satellite'] = True
        lines.append(ln)
    return s, imps, lines, key2num


# --------------------------------------------------------------------------- hosts
def classify(name, computer, system, status):
    """type, server, user from the source's words."""
    t = None
    for w, ty in TYPES:
        if w in (system or '').upper() or (w == 'MULTICS' and 'MULTICS' in name):
            t = ty
            break
    if name.endswith('TIP') or computer == 'TIP':
        return 'TIP', False, True
    st = (status or '').lower()
    server = 'server' in st or not st          # (a host without a status is a survey's: a server)
    return t, server, True


def hosts1973(numbers):
    out, dropped = [], []
    for r in tsv('hosts-597.tsv'):
        if not r['addr'] or r['scheduled_later'] == '1':
            continue
        imp, h = addr_split(r['addr'])
        name = FIXNAME.get(r['name'], r['name']).upper()
        if (imp, h) in DROP_1973:
            dropped.append({'name': name, 'imp': imp, 'host': h, 'why': DROP_1973[(imp, h)]})
            continue
        if imp not in numbers:
            dropped.append({'name': name, 'imp': imp, 'host': h,
                            'why': 'IMP %d is not on the September 1973 map' % imp})
            continue
        t, srv, usr = classify(name, r['computer'], r['system'], r['status'])
        hist = {'name': name, 'computer': r['computer'], 'source': 'RFC 597 line %s' % r['line']}
        if r['system']:
            hist['system'] = r['system']
        if r['status']:
            hist['status'] = r['status']
        out.append({'name': name, 'imp': imp, 'host': h, 'type': t, 'server': srv, 'user': usr, 'history': hist})
    return out, dropped


def hosts1975(numbers, s):
    rows = []
    for r in tsv('hosts-597.tsv'):
        if r['addr'] and r['scheduled_later'] != '1':
            rows.append(('1973-12', int(r['addr']), r['name'], r['computer'], r['system'], r['status'],
                         'RFC 597 line %s' % r['line']))
    for r in sorted(tsv('telnet-surveys.tsv'), key=lambda r: r['date']):
        rows.append((r['date'], int(r['addr']), r['name'], '', '', 'server (TELNET survey)',
                     'RFC %s line %s (%s)' % (r['rfc'], r['line'], r['date'])))
    by = {}
    for date, a, name, comp, sysn, status, src in rows:
        old = by.get(a, {})
        by[a] = dict(a=a, name=FIXNAME.get(name, name).upper(), comp=comp or old.get('comp', ''),
                     sys=sysn or old.get('sys', ''), status=status if date >= '1974' else (status or old.get('status')),
                     date=date, src=src, first=old.get('first', src))
    latest = {}
    for e in by.values():
        if e['name'] not in latest or e['date'] > latest[e['name']]['date']:
            latest[e['name']] = e
    msite = s['msite']
    out, dropped = [], []
    for e in sorted(by.values(), key=lambda e: e['a']):
        imp, h = addr_split(e['a'])
        if latest[e['name']] is not e:
            dropped.append({'name': e['name'], 'imp': imp, 'host': h,
                            'why': 'the name moved to host %d by %s' % (latest[e['name']]['a'], latest[e['name']]['date'])})
            continue
        if imp not in numbers:
            dropped.append({'name': e['name'], 'imp': imp, 'host': h,
                            'why': 'IMP %d is not on the October 1975 map' % imp})
            continue
        if str(imp) in msite and not e['date'].startswith('1975'):
            dropped.append({'name': e['name'], 'imp': imp, 'host': h,
                            'why': 'IMP %d is another site in 1975 (%s); this listing is of %s' % (
                                imp, msite[str(imp)], e['date'])})
            continue
        rng = HOSTRANGE.get('%d.%d' % (imp, h))
        if rng and rng['last'] < '1975-07-01' and not e['name'].endswith('TIP'):
            dropped.append({'name': e['name'], 'imp': imp, 'host': h,
                            'why': 'last listed %s (arpanet_history: no later source has the address)' % rng['last']})
            continue
        t, srv, usr = classify(e['name'], e['comp'], e['sys'], e['status'])
        hist = {'name': e['name'], 'source': e['src']}
        if e['first'] != e['src']:
            hist['first'] = e['first']
        if e['comp']:
            hist['computer'] = e['comp']
        if e['sys']:
            hist['system'] = e['sys']
        if e['status']:
            hist['status'] = e['status']
        out.append({'name': e['name'], 'imp': imp, 'host': h, 'type': t, 'server': srv, 'user': usr, 'history': hist})
    return out, dropped


# --------------------------------------------------------------------------- one network
def build(year):
    cfg = SNAPSHOTS[year]
    s, imps, lines, key2num = mapnet(cfg['map'], year)
    numbers = {i['number'] for i in imps}
    extra_imps, extra_lines = [], []
    if year == '1973':
        # our extra IMP 49 for System C (host 241), hung on IMP 5 as in network.json
        row = IMPDIR['49']
        extra_imps.append({'number': 49, 'site': 'RCC', 'place': row['place'], 'geo': [float(row['lat']), float(row['lon'])],
                           'pos': [round(835 * 0.06, 1), round(200 * 0.06, 1)], 'extra': True,
                           'note': 'not on the September 1973 map (installed in 1974): ours, for BBN-TENEX (System C, '
                                   'host 241) and LINUX'})
        extra_lines.append({'imps': [5, 49], 'extra': True, 'note': 'ours: IMP 49 hung on IMP 5, as in network.json'})
    nums = numbers | {e['number'] for e in extra_imps}
    hist, dropped = hosts1975(nums, s) if year == '1975' else hosts1973(nums)
    ours = ZOO[year]
    byaddr = {(h['imp'], h['host']): h for h in hist}
    byname = {h['name']: h for h in hist}
    hosts, displaced = [], []
    used = set()
    for z in ours:
        z = {k: v for k, v in z.items() if v is not None or k == 'cage'}
        hz = byaddr.get((z['imp'], z['host']))
        hn = byname.get(z['name']) if z.pop('hist', True) else None
        h = None
        if hz is not None and (hz['name'] == z['name'] or z['name'] in ('BBN-TENEXA', 'ISI-SPEECH11')):
            h = hz
        elif hn is not None:
            h = hn
        if hz is not None and hz is not h:
            displaced.append({'name': hz['name'], 'imp': hz['imp'], 'host': hz['host'],
                              'why': 'its address is taken by our %s' % z['name']})
            used.add(id(hz))
        if h is not None:
            used.add(id(h))
            z['history'] = h['history']
            if (h['imp'], h['host']) != (z['imp'], z['host']):
                z['history'] = dict(h['history'], address='%d/%d (host %d)' % (h['imp'], h['host'], h['imp'] + 64 * h['host']))
        hosts.append(z)
    for h in hist:
        if id(h) in used:
            continue
        e = {'name': h['name'], 'imp': h['imp'], 'host': h['host'], 'state': 'historical'}
        if h['type']:
            e['type'] = h['type']
        e['server'], e['user'], e['new'] = h['server'], h['user'], True
        hc = h['history']
        if hc.get('computer') or hc.get('system'):
            e['hardware'] = hc.get('computer') or None
            e['os'] = hc.get('system') or None
            e = {k: v for k, v in e.items() if v is not None}
        e['history'] = hc
        hosts.append(e)
    hosts.sort(key=lambda h: (h['imp'], h['host']))
    hosts = [{k: h[k] for k in sorted(h, key=lambda k: HOSTKEYS.index(k))} for h in hosts]
    # TIPs: an IMP with a host named ...-TIP (the TIP's own "host" is interface 2 or 3); Pluribus by the map note
    tips = {h['imp'] for h in hosts if h['name'].endswith('TIP')}
    for i in imps + extra_imps:
        i['type'] = 'TIP' if i['number'] in tips else 'IMP'
        if i.get('key') == 'SDAC2' and year == '1975':
            i['type'] = 'Pluribus'
            i.setdefault('uncertain', []).append('type: Pluribus by the map\'s note ("SDAC2 here is the Pluribus IMP")')
        elif i['type'] == 'IMP' and not i.get('extra'):
            i.setdefault('uncertain', []).append('type: IMP because no host of the sources is named ...-TIP')
    out_imps = []
    for i in sorted(imps + extra_imps, key=lambda i: i['number']):
        e = {'number': i['number'], 'site': i['site'], 'type': i['type']}
        for k in ('place', 'geo', 'pos', 'extra', 'note', 'uncertain'):
            if i.get(k) is not None:
                e[k] = i[k]
        if i.get('key') and not i['key'].isdigit():
            e['map_name'] = i['key']
        out_imps.append(e)
    # every host of ours on an IMP that runs by default (live): see "live" below
    title = s['title']
    src = s.get('src') or s.get('source')
    net = {
        'name': 'arpanet-%s' % year,
        'description': 'the ARPANET of %s: every IMP and line of the %s (%s), every host of %s; our systems on '
                       'their historical addresses (doc/historical.md)' % (
                           'September 1973' if year == '1973' else 'October 1975', title, src, cfg['hosts']),
        'inherit': {'from': '../network.json', 'keys': ['sources', 'settings', 'portoffset', 'runtime']},
        'history': {'date': s['frm'], 'map': {'id': cfg['map'], 'title': title, 'source': src,
                                              'note': s.get('note', '')},
                    'hosts': cfg['hosts'],
                    'data': 'arpanet_history (data/network.json, topology.txt, hosts-597.tsv, telnet-surveys.tsv, '
                            'imps.tsv), made into this file by tools/historical.py',
                    'imp_types': 'IMP, TIP and Pluribus are all run by the same H316 simulator with the IMP 3050 '
                                 'program (no TIP terminal handler, no Pluribus): "type" is what the site was',
                    'dropped': dropped + displaced},
        'live': LIVE[year],
        'imps': out_imps,
        'lines': lines + extra_lines,
        'hosts': hosts,
    }
    return net


# the IMPs that run by default: the smallest set that joins SRI, UTAH, MIT and BBN (doc/historical.md)
LIVE = {
    '1973': {'imps': [2, 21, 34, 4, 12, 6, 31, 5, 49],
             'note': 'SRI (2) - LLL (21) - LBL (34) - UTAH (4) - ILLINOIS (12) - MIT (6) - CCA (31) - BBN (5), and '
                     'our IMP 49: the smallest set of the September 1973 map that joins SRI-AI, UTAH-20, the MIT hosts '
                     'and BBN-TENEX (examples/hist-*.json for others)'},
    '1975': {'imps': [2, 21, 34, 4, 12, 47, 6, 44, 31, 5, 49],
             'note': 'SRI (2) - LLL (21) - LBL (34) - UTAH (4) - ILLINOIS (12) - WPAFB (47) - MIT (6) - CCA (31) - '
                     'BBN (5) - RCC (49), and MIT-44 (44) for MIT-MULTICS: the smallest set of the October 1975 map that '
                     'joins SRI-AI, UTAH-20, the MIT hosts and BBN-TENEX (examples/hist-*.json for others)'},
}


def dump(net):
    """network.json's style: one entry per line."""
    o = ['{']
    keys = list(net)
    for n, k in enumerate(keys):
        v = net[k]
        comma = ',' if n < len(keys) - 1 else ''
        if isinstance(v, list):
            o.append('  %s: [' % json.dumps(k))
            for m, e in enumerate(v):
                o.append('    %s%s' % (json.dumps(e, ensure_ascii=False), ',' if m < len(v) - 1 else ''))
            o.append('  ]' + comma)
        elif isinstance(v, dict) and k == 'history':
            o.append('  "history": {')
            hk = list(v)
            for m, kk in enumerate(hk):
                vv = v[kk]
                c2 = ',' if m < len(hk) - 1 else ''
                if isinstance(vv, list):
                    o.append('    %s: [' % json.dumps(kk))
                    for j, e in enumerate(vv):
                        o.append('      %s%s' % (json.dumps(e, ensure_ascii=False), ',' if j < len(vv) - 1 else ''))
                    o.append('    ]' + c2)
                else:
                    o.append('    %s: %s%s' % (json.dumps(kk), json.dumps(vv, ensure_ascii=False), c2))
            o.append('  }' + comma)
        else:
            o.append('  %s: %s%s' % (json.dumps(k), json.dumps(v, ensure_ascii=False), comma))
    o.append('}')
    return '\n'.join(o) + '\n'


def main():
    os.makedirs(os.path.join(HERE, 'networks'), exist_ok=True)
    for year in ('1973', '1975'):
        net = build(year)
        p = os.path.join(HERE, 'networks', 'arpanet-%s.json' % year)
        open(p, 'w').write(dump(net))
        print('%s: %d IMPs, %d lines (%d satellite), %d hosts (%d ours), %d left out' % (
            p, len(net['imps']), len(net['lines']), sum(1 for l in net['lines'] if l.get('satellite')),
            len(net['hosts']), sum(1 for h in net['hosts'] if h['state'] != 'historical'),
            len(net['history']['dropped'])))


if __name__ == '__main__':
    main()
