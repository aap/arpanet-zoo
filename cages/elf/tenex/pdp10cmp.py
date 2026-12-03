#!/usr/bin/env python3
"""LNKX11 built on TENEX against the 11-tools binaries (build-on-tenex.sh).
Every file is in the 5-bytes-per-word format of mini-dumper -x and of the
11-tools repository (cat36's "ascii").

  pdp10cmp.py rel MINE.REL THEIRS.REL
      word for word (trailing zero words ignored)
  pdp10cmp.py shr MINE.SAV LNKX11.SHR
      the high segment of a TENEX SSAVE file against a TOPS-10 .SHR
      (sharable high segment, from 400000): the words are aligned
      (difflib, addresses inside the high segment masked), then every
      matched word is checked again with its addresses moved by the
      insertions found.  Prints the insertions, deletions and changes;
      exit 0 when everything else is identical."""
import sys, difflib

def rd(name):
    b = open(name, 'rb').read()
    return [(b[i] & 0x7f) << 29 | (b[i+1] & 0x7f) << 22 | (b[i+2] & 0x7f) << 15 |
            (b[i+3] & 0x7f) << 8 | (b[i+4] & 0x7f) << 1 | (b[i+4] >> 7)
            for i in range(0, len(b) - 4, 5)]

def trim(w):
    while w and w[-1] == 0:
        w = w[:-1]
    return w

def rel(a, b):
    a, b = trim(rd(a)), trim(rd(b))
    d = [i for i in range(max(len(a), len(b))) if (a + [None] * len(b))[i] != (b + [None] * len(a))[i]]
    print('%d and %d words, %d differ' % (len(a), len(b), len(d)))
    for i in d[:20]:
        print('  %06o %s %s' % (i, '%012o' % a[i] if i < len(a) else '-', '%012o' % b[i] if i < len(b) else '-'))
    return not d

def ssave(name):
    """TENEX SSAVE: word 0 = 1000,,N; N map words access+page,,file page;
    data from file page 2 (see tenex-zoo lib/ssave2sav.py)"""
    w = rd(name)
    n = w[0] & 0o777777
    skew = (len(w) + 511) // 512 - (max(m & 0o777777 for m in w[1:1 + n]) + 1)
    core = {}
    for m in w[1:1 + n]:
        vp, fp = (m >> 18) & 0o777, m & 0o777777
        for i in range(512):
            k = (fp + skew) * 512 + i
            core[vp * 512 + i] = w[k] if k < len(w) else 0
    return core

def shr(a, b):
    core = ssave(a)
    theirs = rd(b)
    mine = [core.get(0o400000 + i, 0) for i in range(len(theirs) + 32)]
    H = lambda h: 0o400000 <= h < 0o410000
    def key(w):
        l, r = w >> 18, w & 0o777777
        if H(l) and (H(r) or r == 0):           # XWD addr,addr (dispatch tables)
            return ('XWD',)
        return (l, 'H' if H(r) else r)
    sm = difflib.SequenceMatcher(None, [key(x) for x in mine], [key(x) for x in theirs], autojunk=False)
    shifts = []                                  # (their address from which, shift)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            shifts.append((0o400000 + j1, i1 - j1))
            continue
        print('%-7s mine %06o-%06o  theirs %06o-%06o' % (op, 0o400000 + i1, 0o400000 + i2 - 1, 0o400000 + j1, 0o400000 + j2 - 1))
        for k in range(i1, min(i2, i1 + 4)):
            print('          mine   %06o %012o' % (0o400000 + k, mine[k]))
        for k in range(j1, min(j2, j1 + 4)):
            print('          theirs %06o %012o' % (0o400000 + k, theirs[k]))
    def mv(h):
        if not H(h):
            return h
        s = 0
        for at, d in shifts:
            if h >= at:
                s = d
        return h + s
    bad = 0
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            m, t = mine[blk.a + k], theirs[blk.b + k]
            if blk.b + k < 0o10:                 # the vestigial job data area
                continue
            if m not in (t, (t >> 18) << 18 | mv(t & 0o777777), mv(t >> 18) << 18 | mv(t & 0o777777)):
                bad += 1
                print('changed  %06o mine %012o theirs %012o' % (0o400000 + blk.b + k, m, t))
    print('matched %d of %d words; %d differ after moving their addresses' %
          (sum(x.size for x in sm.get_matching_blocks()), len(theirs), bad))
    return not bad

if __name__ == '__main__':
    ok = {'rel': rel, 'shr': shr}[sys.argv[1]](sys.argv[2], sys.argv[3])
    sys.exit(0 if ok else 1)
