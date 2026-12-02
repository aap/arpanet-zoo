#!/usr/bin/env python3
"""Compare two PDP-11 absolute loader (LDA) images word by word.

  ldadiff.py a.lda b.lda [a.sym]

Prints nothing and exits 0 when both load the same words at the same
addresses and have the same start address; otherwise lists each differing
word (address, a, b; with a.sym: the nearest symbol of a) and exits 1.
"""
import bisect, sys

def load(path):
    d = open(path, 'rb').read()
    mem, start, i = {}, None, 0
    while i < len(d):
        if d[i] != 1:
            i += 1
            continue
        if d[i + 1] != 0:
            sys.exit('%s: bad block at byte %d' % (path, i))
        n = d[i + 2] | d[i + 3] << 8
        a = d[i + 4] | d[i + 5] << 8
        if sum(d[i:i + n + 1]) & 0xff:
            sys.exit('%s: checksum error at byte %d' % (path, i))
        if n == 6:
            start = a
            break
        for k, b in enumerate(d[i + 6:i + n]):
            mem[a + k] = b
        i += n + 1
    return mem, start

def main():
    a, sa = load(sys.argv[1])
    b, sb = load(sys.argv[2])
    syms = []
    if len(sys.argv) > 3:
        for l in open(sys.argv[3]):
            if l.strip() and not l.startswith(';'):
                f = l.split()
                syms.append((int(f[0], 8), f[1]))
        syms.sort()
    keys = [s[0] for s in syms]
    def near(x):
        i = bisect.bisect_right(keys, x) - 1
        if i < 0:
            return ''
        off = x - syms[i][0]
        return ' %s%s' % (syms[i][1], '+%o' % off if off else '')
    diff = 0
    if sa != sb:
        print('start: %s %s' % (sa if sa is None else '%06o' % sa, sb if sb is None else '%06o' % sb))
        diff += 1
    words = sorted({x & ~1 for x in list(a) + list(b)})
    for w in words:
        va = [a.get(w), a.get(w + 1)]
        vb = [b.get(w), b.get(w + 1)]
        if va != vb:
            f = lambda v: '------' if v[0] is None and v[1] is None else '%06o' % ((v[0] or 0) | (v[1] or 0) << 8)
            print('%06o %s %s%s' % (w, f(va), f(vb), near(w)))
            diff += 1
    if diff:
        print('%d differences (%d words loaded in the first image)' % (diff, len(words)))
    sys.exit(1 if diff else 0)

main()
