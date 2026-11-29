#!/usr/bin/env python3
"""Decode an II debug log (set ii debug=PKT;DAT) into 1822 / host-host messages."""
import sys, re
msgs = []; cur = None
for line in open(sys.argv[1], errors='replace'):
    m = re.search(r'DBG\((\d+)\)> II PKT: (to IMP|from IMP): (\d+) words', line)
    if m:
        cur = [int(m.group(1)), m.group(2), []]; msgs.append(cur); continue
    m = re.search(r'II DAT: (?:in  \d+: |out )(\d+)', line)
    if m and cur: cur[2].append(int(m.group(1), 8))
T = {0:'REG',1:'ERRLDR',2:'IMPDN',4:'NOP',5:'RFNM',6:'HSTDEAD',7:'DSTDEAD',8:'ERRDAT',9:'INCOMP',10:'RESET'}
OPS = {0:('NOP',0),1:('RTS',9),2:('STR',9),3:('CLS',8),4:('ALL',7),5:('GVB',3),6:('RET',7),7:('INR',1),8:('INS',1),9:('ECO',1),10:('ERP',1),11:('ERR',11),12:('RST',0),13:('RRP',0)}
for t, d, w in msgs:
    if len(w) < 2: continue
    b = []
    for x in w: b += [x >> 8, x & 255]
    typ, host, link = b[0] & 15, b[1], b[2]
    s = '%12d %-8s %-7s host %03o link %03o' % (t, d, T.get(typ, str(typ)), host, link)
    if typ == 0 and len(b) >= 9:
        bs, cnt = b[5], b[6] << 8 | b[7]
        data = b[9:9 + cnt * bs // 8]
        if link == 0:
            ops = []; i = 0
            while i < len(data):
                op = data[i]; n, ln = OPS.get(op, ('?%d' % op, 0))
                ops.append(n + (' ' + ' '.join('%03o' % x for x in data[i+1:i+1+ln]) if ln else '')); i += 1 + ln
            s += '  ctl: ' + '; '.join(ops)
        else:
            s += '  data bs=%d n=%d %r' % (bs, cnt, bytes(x & 127 for x in data).decode('latin1'))
    print(s)
