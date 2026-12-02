#!/usr/bin/env python3
"""Convert a SAIL text file (as in elf-operating-system/files) to plain Unix text.
Removes NUL padding, SOS line-number words (4 digits + digit|0x80 + TAB),
SOS page marks, and turns CRLF into LF.  Usage: sailtext.py in out"""
import sys, re
d = open(sys.argv[1], 'rb').read()
d = d.replace(b'\0', b'')
# SOS page mark: 5 spaces (last with bit 35 set) followed by CR CR FF (or similar)
d = re.sub(rb'    \xa0\r\r?\x0c', b'\x0c', d)
d = re.sub(rb'(^|\n|\x0c)\d{4}[\xb0-\xb9]\t', rb'\1', d)
d = d.replace(b'\r\n', b'\n')
# RUBOUT (DEL) characters are ignored by MACRO-11/MACN11 on input; elfdis has 1000 of them after TABs
d = d.replace(b'\x7f', b'')
hi = sorted(set(c for c in d if c >= 0x80 or (c < 32 and c not in (9, 10, 12, 13))))
if hi:
    sys.stderr.write('%s: odd bytes left: %s\n' % (sys.argv[1], ' '.join('%02x' % c for c in hi)))
open(sys.argv[2], 'wb').write(d)
