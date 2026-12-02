#!/usr/bin/env python3
"""Put another host table into ELF's elftbl.m11.

  elftbl.py elftbl.m11 hosts.m11

elftbl.m11 holds two lists: $HLIST, the hosts ELF may talk to ($DFH entries,
one per host, octal ARPANET address), and $HNDIR, the name directory
($DFDIR next,minimum,length,host,<'NAME'>, alphabetical).  hosts.m11 (as
`arpa gen` writes it: run/gen/elftbl-hosts.m11) has both, the $DFH lines
first, then "HCNT = ...", then the $DFDIR chain ending in "HEND = -2".  The
historical entries, from the first $DFH after "HEL = .-$HLIST-4" and its
.NLIST through "H39 = -2", are replaced by it; the file is rewritten in place.
"""
import sys

def main():
    path, gen = sys.argv[1], sys.argv[2]
    t = open(path, encoding='latin-1').read()
    g = open(gen, encoding='latin-1').read()
    try:
        i = t.index('HEL = .-$HLIST-4')
        i = t.index('\n', t.index('.NLIST', i)) + 1
        j = t.index('\n', t.index('H39\t= -2')) + 1
    except ValueError:
        sys.exit('%s: not the elftbl.m11 this tool knows (no HEL/.NLIST/H39 = -2)' % path)
    if 'HEND' not in g or '$DFH' not in g:
        sys.exit('%s: no $DFH/$DFDIR lists' % gen)
    open(path, 'w', encoding='latin-1').write(t[:i] + g + t[j:])

main()
