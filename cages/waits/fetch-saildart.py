#!/usr/bin/env python3
"""fetch-saildart.py DIR [--required] [--pause SECS] [--base URL]

Fetch WAITS's ARPANET programs of [NET,SYS] (saildart.tsv, next to this
script) from SAILDART into DIR, politely: one request at a time, a pause of
PAUSE seconds (default 10) after each, a User-Agent that says who asks, and a
stop at the first error.  Files already in DIR with the right sha256 are not
fetched again; each new one is checked against saildart.tsv before it is
kept.  --required: only the three servers the cage cannot do without.
--base: another server with the same paths (for a test, or a mirror).

SAILDART is one person's service: run this once, not in a loop, and keep the
files (settings.waits.saildart points the cage at DIR).
"""
import hashlib
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = 'arpanet-zoo-waits-cage/1 (fetch-saildart.py: one file at a time, a pause between, for a WAITS emulation)'


def manifest():
    out = []
    for l in open(os.path.join(HERE, 'saildart.tsv')):
        if l.startswith('#') or not l.strip():
            continue
        f = l.rstrip('\n').split('\t')
        out.append(dict(zip(('file', 'name', 'rev', 'date', 'kind', 'need', 'words', 'bytes', 'sha256', 'url'), f)))
    return out


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def main(argv):
    args, opts, i = [], {'pause': 10.0, 'base': None, 'required': False}, 0
    while i < len(argv):
        a = argv[i]
        if a == '--required':
            opts['required'] = True
        elif a in ('--pause', '--base') and i + 1 < len(argv):
            opts[a[2:]] = float(argv[i + 1]) if a == '--pause' else argv[i + 1]
            i += 1
        elif a.startswith('-'):
            print(__doc__)
            return 2
        else:
            args.append(a)
        i += 1
    if len(args) != 1:
        print(__doc__)
        return 2
    d = args[0]
    os.makedirs(d, exist_ok=True)
    pause = max(opts['pause'], 3.0)
    todo = []
    for e in manifest():
        if opts['required'] and e['need'] != 'required':
            continue
        p = os.path.join(d, e['file'])
        if os.path.exists(p):
            if sha(p) == e['sha256']:
                print('have   %s' % e['file'])
                continue
            print('%s is there but differs from saildart.tsv: move it away first (not overwritten)' % p)
            return 1
        todo.append(e)
    for n, e in enumerate(todo):
        url = e['url']
        if opts['base']:
            u = urllib.parse.urlsplit(url)
            url = opts['base'].rstrip('/') + u.path
        # SAILDART's paths have [ , ]: sent as they are (as a browser shows them)
        url = urllib.parse.quote(url, safe=':/[],._-')
        print('fetch  %s  <- %s' % (e['file'], url), flush=True)
        req = urllib.request.Request(url, headers={'User-Agent': AGENT})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
        except (urllib.error.URLError, OSError) as x:
            print('stopped at the first error: %s: %s' % (url, x))
            return 1
        if hashlib.sha256(data).hexdigest() != e['sha256']:
            print('stopped: %s is not the file of saildart.tsv (%d bytes, sha256 %s; want %s bytes)' % (
                url, len(data), hashlib.sha256(data).hexdigest(), e['bytes']))
            return 1
        tmp = os.path.join(d, '.' + e['file'] + '.part')
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, os.path.join(d, e['file']))
        print('got    %s (%d bytes, sha256 ok)' % (e['file'], len(data)), flush=True)
        if n + 1 < len(todo):
            time.sleep(pause)
    print('all files there: %s' % d)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
