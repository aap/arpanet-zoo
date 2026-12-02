#!/usr/bin/env python3
"""Look up ELF's symbols (elf.sym, written by build.sh / link11.py -y).

  elfsym.py elf.sym 012345 ...     address (octal) -> NAME+offset (module)
  elfsym.py elf.sym NETINI ...     name -> address
  elfsym.py elf.sym -              filter: every 6-digit octal number in the
                                   text on standard input gets <NAME+off> after it
                                   (for simh traces: "PC: 012345 ...")
"""
import bisect, re, sys

def load(path):
    syms = []
    for l in open(path):
        if l.startswith(';') or not l.strip():
            continue
        a, n, m, k = l.split()
        syms.append((int(a, 8), n, m, k))
    syms.sort()
    return syms

def where(syms, keys, a):
    i = bisect.bisect_right(keys, a) - 1
    if i < 0:
        return None
    # prefer a global among several symbols at the same address
    v = syms[i][0]
    same = [s for s in syms[:i + 1] if s[0] == v]
    s = sorted(same, key=lambda s: s[3] != 'g')[0]
    off = a - v
    if off > 0o10000:
        return None
    return '%s%s' % (s[1], '+%o' % off if off else ''), s[2]

def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    syms = load(sys.argv[1])
    keys = [s[0] for s in syms]
    if sys.argv[2] == '-':
        def sub(m):
            w = where(syms, keys, int(m.group(0), 8))
            return m.group(0) + ('<%s>' % w[0] if w else '')
        for l in sys.stdin:
            sys.stdout.write(re.sub(r'(?<![0-7])[0-7]{6}(?![0-7])', sub, l))
        return
    for x in sys.argv[2:]:
        if re.fullmatch(r'[0-7]+', x):
            w = where(syms, keys, int(x, 8))
            print('%06o %s' % (int(x, 8), '%s (%s)' % w if w else '?'))
        else:
            hits = [s for s in syms if s[1] == x.upper()]
            for a, n, m, k in hits:
                print('%06o %s (%s, %s)' % (a, n, m, 'global' if k == 'g' else 'local'))
            if not hits:
                print('%s ?' % x)

main()
