#!/usr/bin/env python3
"""Minimal PDP-11 linker for RT-11/DOS format object modules (as written by
macro11 -rt11), standing in for DEC's LNKX11 in the ELF-I build
(olflin.run: OLF,OLF<VOIDIS,...,VOIRK/B:4000/U/E).

  link11.py -b 4000 -o out.lda [-m out.map] [-y out.sym] [-l LSTDIR] a.obj b.obj ...

Relocatable psects of the same name are concatenated in command-line order
(word aligned), starting at the -b address; absolute (. ABS.) text is loaded
where it says.  Handles GSD (module, csect/psect, global, xfer), TXT and RLD
types 1-6, 7, 10, 12, 14-17.  Writes absolute loader (LDA) format.

-m writes the link map: the modules with their addresses and lengths, the
globals by name (value, defining module, the modules that refer to it) and
by value.  -y writes a symbol file, one symbol per line, sorted by address:
"ADDRESS NAME MODULE KIND" (octal; KIND g = global, l = local label); the
local labels come from the macro11 listings (their "Symbol table", the
relocatable "R" entries plus the module's base) when -l names the directory
that holds X.lst for each X.obj.  tools/elfsym.py reads it.

Undefined or multiply defined globals are reported and make the exit status 1.
"""
import sys, argparse

R50 = ' ABCDEFGHIJKLMNOPQRSTUVWXYZ$.%0123456789'
def r50(w):
    return R50[w // 1600] + R50[(w // 40) % 40] + R50[w % 40]
def sym(b, i):
    return (r50(b[i] | b[i+1] << 8) + r50(b[i+2] | b[i+3] << 8)).rstrip()

def records(data, fn):
    i = 0
    while i < len(data):
        if data[i] == 0:
            i += 1; continue
        if data[i] != 1 or data[i+1] != 0:
            raise SystemExit('%s: bad record header at %o' % (fn, i))
        n = data[i+2] | data[i+3] << 8
        rec = data[i+4:i+n]
        if (sum(data[i:i+n+1]) & 0xff) != 0:
            raise SystemExit('%s: checksum error at %o' % (fn, i))
        yield rec
        i += n + 1

class Mod:
    pass

def w16(b, i):
    return b[i] | b[i+1] << 8

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-b', default='4000', help='bottom address (octal)')
    ap.add_argument('-o', required=True)
    ap.add_argument('-m')
    ap.add_argument('-y', help='symbol file')
    ap.add_argument('-l', help='directory of the macro11 listings (local symbols for -y)')
    ap.add_argument('objs', nargs='+')
    a = ap.parse_args()
    base = int(a.b, 8)
    mods = []
    for fn in a.objs:
        m = Mod(); m.fn = fn; m.recs = list(records(open(fn, 'rb').read(), fn))
        m.name = None; m.psects = []  # (name, flags, length)
        m.globs = []                  # (name, flags, value, psect)
        m.xfer = None
        cur = None
        for r in m.recs:
            t = w16(r, 0)
            if t == 1:
                for i in range(2, len(r), 8):
                    s = sym(r, i); fl = r[i+4]; ty = r[i+5]; v = w16(r, i+6)
                    if ty == 0: m.name = s
                    elif ty in (1, 5):
                        if ty == 1:   # old CSECT: blank = relocatable, ". ABS." absolute
                            fl = 0 if s == '. ABS.' else 0o40
                        m.psects.append((s, fl, v)); cur = s
                    elif ty == 4: m.globs.append((s, fl, v, cur))
                    elif ty == 3: m.xfer = (s, v)
                    elif ty in (2, 6): pass
                    else: raise SystemExit('%s: GSD type %d' % (fn, ty))
        mods.append(m)
    # allocate relocatable psects: psect order = first appearance, modules in order
    order = []; contrib = {}
    for m in mods:
        for (s, fl, ln) in m.psects:
            if not fl & 0o40: continue
            if s not in contrib: order.append(s); contrib[s] = []
            contrib[s].append((m, ln, fl))
    loc = base; m_base = {}   # (module, psect) -> base
    psinfo = {}
    for s in order:
        start = loc
        ovr = any(fl & 4 for (_, _, fl) in contrib[s])
        mx = 0
        for (m, ln, fl) in contrib[s]:
            if ovr:
                m_base[(id(m), s)] = start; mx = max(mx, ln)
            else:
                loc = (loc + 1) & ~1
                m_base[(id(m), s)] = loc; loc += ln
        if ovr: loc = start + mx
        loc = (loc + 1) & ~1
        psinfo[s] = (start, loc - start)
    for m in mods:
        m_base[(id(m), '. ABS.')] = 0
    # globals
    gdef = {}; err = 0
    for m in mods:
        for (s, fl, v, ps) in m.globs:
            if fl & 0o10:
                val = v + (m_base[(id(m), ps)] if fl & 0o40 else 0)
                if s in gdef and gdef[s][0] != val:
                    print('multiply defined global %s: %s %06o and %s %06o' % (s, gdef[s][1], gdef[s][0], m.name, val)); err = 1
                gdef.setdefault(s, (val & 0xffff, m.name))
    undef = {}
    for m in mods:
        for (s, fl, v, ps) in m.globs:
            if not fl & 0o10 and s not in gdef:
                undef.setdefault(s, []).append(m.name)
    for s in sorted(undef):
        print('undefined global %-6s referenced by %s' % (s, ' '.join(undef[s])))
    def G(s):
        return gdef[s][0] if s in gdef else 0
    # load text, apply RLD
    mem = {}
    start = None
    for m in mods:
        cur = None; cbase = 0; last = None   # last = (absolute addr of TXT data, bytes)
        def PB(s):
            return m_base[(id(m), s)]
        for r in m.recs:
            t = w16(r, 0)
            if t == 3:
                off = w16(r, 2); d = r[4:]
                addr = (cbase + off) & 0xffff
                for k, b in enumerate(d): mem[addr + k] = b
                last = addr
            elif t == 4:
                i = 2
                while i < len(r):
                    cmd = r[i] & 0o177; byte = r[i] & 0o200; disp = r[i+1]; i += 2
                    at = (last + disp - 4) if last is not None else None
                    def put(val):
                        val &= 0xffff
                        if byte: mem[at] = val & 0xff
                        else: mem[at] = val & 0xff; mem[at+1] = val >> 8
                    def dsp(val): return val - (at + 2)
                    if cmd == 1: c = w16(r, i); i += 2; put(c + cbase)
                    elif cmd == 2: s = sym(r, i); i += 4; put(G(s))
                    # internal displaced: an ABSOLUTE address seen from relocatable code
                    # (MOV #-1,@DSPLY with DSPLY=177570, in elfrk): constant - (loc+2), no base
                    elif cmd == 3: c = w16(r, i); i += 2; put(dsp(c))
                    elif cmd == 4: s = sym(r, i); i += 4; put(dsp(G(s)))
                    elif cmd == 5: s = sym(r, i); c = w16(r, i+4); i += 6; put(G(s) + c)
                    elif cmd == 6: s = sym(r, i); c = w16(r, i+4); i += 6; put(dsp(G(s) + c))
                    elif cmd == 7:
                        s = sym(r, i); c = w16(r, i+4); i += 6; cur = s; cbase = PB(s)
                    elif cmd == 0o10: c = w16(r, i); i += 2
                    elif cmd == 0o12: s = sym(r, i); i += 4; put(PB(s))
                    elif cmd == 0o14: s = sym(r, i); i += 4; put(dsp(PB(s)))
                    elif cmd == 0o15: s = sym(r, i); c = w16(r, i+4); i += 6; put(PB(s) + c)
                    elif cmd == 0o16: s = sym(r, i); c = w16(r, i+4); i += 6; put(dsp(PB(s) + c))
                    elif cmd == 0o17:
                        st = []
                        while True:
                            op = r[i]; i += 1
                            if op == 0: continue
                            if op == 1: b_ = st.pop(); st.append(st.pop() + b_)
                            elif op == 2: b_ = st.pop(); st.append(st.pop() - b_)
                            elif op == 3: b_ = st.pop(); st.append(st.pop() * b_)
                            elif op == 4: b_ = st.pop(); st.append(st.pop() // b_ if b_ else 0)
                            elif op == 5: b_ = st.pop(); st.append(st.pop() & b_)
                            elif op == 6: b_ = st.pop(); st.append(st.pop() | b_)
                            elif op == 7: b_ = st.pop(); st.append(st.pop() ^ b_)
                            elif op == 0o10: st.append(-st.pop())
                            elif op == 0o11: st.append(~st.pop())
                            elif op == 0o12: put(st.pop()); break
                            elif op == 0o13: put(dsp(st.pop())); break
                            elif op == 0o16: st.append(G(sym(r, i))); i += 4
                            elif op == 0o17:
                                sec = r[i]; off = w16(r, i+1); i += 3
                                ps = [p for p in m.psects][sec]
                                st.append(PB(ps[0]) + off)
                            elif op == 0o20: st.append(w16(r, i)); i += 2
                            else: raise SystemExit('%s: complex op %o' % (m.fn, op))
                    else:
                        raise SystemExit('%s: RLD type %o' % (m.fn, cmd))
        if m.xfer and not (m.xfer[1] & 1):
            ps, v = m.xfer
            start = v + PB(ps if ps in [p[0] for p in m.psects] else '')
    # write LDA
    out = bytearray()
    def blk(addr, data):
        n = len(data) + 6
        b = bytes([1, 0, n & 0xff, n >> 8, addr & 0xff, addr >> 8]) + bytes(data)
        out.extend(b + bytes([(-sum(b)) & 0xff]))
    addrs = sorted(mem)
    i = 0
    while i < len(addrs):
        j = i
        while j + 1 < len(addrs) and addrs[j+1] == addrs[j] + 1 and j - i < 255: j += 1
        blk(addrs[i], [mem[x] for x in addrs[i:j+1]]); i = j + 1
    blk(start if start is not None else 1, [])
    open(a.o, 'wb').write(out)
    refs = {}
    for m in mods:
        for (s_, fl, v, ps) in m.globs:
            if not fl & 0o10:
                refs.setdefault(s_, [])
                if m.name not in refs[s_]:
                    refs[s_].append(m.name)
    def mrange(m):
        for (s_, fl, ln) in m.psects:
            if fl & 0o40:
                b_ = m_base[(id(m), s_)]
                yield s_, b_, ln
    def obj(m):
        return m.fn.split('/')[-1]
    def startname():
        names = [n for n, (v, _) in gdef.items() if v == start]
        return ' (%s)' % names[0] if names else ''
    if a.m:
        with open(a.m, 'w') as f:
            f.write('link11.py map: %d modules, bottom %06o, top %06o, start %s%s\n\n'
                    % (len(mods), base, loc, '%06o' % start if start is not None else 'none',
                       startname() if start is not None else ''))
            f.write('Modules (in load order)\n\nmodule object                   psect   from   to      length  globals\n')
            for m in mods:
                ndef = sum(1 for g in m.globs if g[1] & 0o10)
                for (s_, b_, ln) in mrange(m):
                    f.write('%-6s %-24s %-7s %06o-%06o %06o  %d\n' % (m.name, obj(m), s_ or '<blank>', b_, b_ + ln, ln, ndef))
            f.write('\nGlobals by name (value, defined in, referred to by)\n\n')
            for s_ in sorted(gdef):
                v, mn = gdef[s_]
                f.write('%-6s %06o %-6s %s\n' % (s_, v, mn, ' '.join(refs.get(s_, [])) or '-'))
            f.write('\nGlobals by value\n\n')
            for s_, (v, mn) in sorted(gdef.items(), key=lambda x: (x[1][0], x[0])):
                f.write('%06o %-6s %s\n' % (v, s_, mn))
            if undef:
                f.write('\nUndefined\n\n')
                for s_ in sorted(undef): f.write('%-6s %s\n' % (s_, ' '.join(undef[s_])))
    if a.y:
        import os, re
        syms = {}
        for s_, (v, mn) in gdef.items():
            syms[(v, s_)] = (mn, 'g')
        if a.l:
            for m in mods:
                rel = [(s_, b_) for (s_, b_, ln) in mrange(m)]
                if len(rel) != 1:
                    continue        # several relocatable sections: the listing cannot say which
                mb = rel[0][1]
                lst = os.path.join(a.l, os.path.splitext(obj(m))[0] + '.lst')
                if not os.path.exists(lst):
                    continue
                t = open(lst, encoding='latin-1').read()
                k = t.rfind('\nSymbol table\n')
                e = t.find('\nProgram sections', k)
                if k < 0:
                    continue
                for mm in re.finditer(r'(?<!\S)([A-Z0-9$.]{1,6})\s+(?:=\s*)?([0-7]{6})R(G?)', t[k:e if e > 0 else None]):
                    v = (int(mm.group(2), 8) + mb) & 0xffff
                    if mm.group(3) and (v, mm.group(1)) in syms:
                        continue
                    syms.setdefault((v, mm.group(1)), (m.name, 'g' if mm.group(3) else 'l'))
        with open(a.y, 'w') as f:
            f.write('; ELF symbols: address name module kind (g global, l local label), octal\n')
            for (v, s_), (mn, k) in sorted(syms.items()):
                f.write('%06o %-6s %-6s %s\n' % (v, s_, mn, k))
    print('linked %d modules, %06o-%06o, start %s' % (len(mods), base, loc, '%06o' % start if start is not None else 'none'))
    sys.exit(1 if (undef or err) else 0)

main()
