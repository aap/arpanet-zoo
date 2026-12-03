# compare LNKX11's load map with link11.py's: module bases/sizes, global values and defining modules
import sys, re
def lnkx(p):
    mods, glob, cur = [], {}, None
    for l in open(p, errors='replace'):
        l = l.rstrip('\r\n')
        m = re.match(r'MODULE\t(\S+)', l)
        if m: cur = m.group(1); continue
        m = re.match(r'<(......)>\t(\d{6})\t(\d{6})', l)
        if m and m.group(1) != '. ABS.': mods.append((cur, int(m.group(2), 8), int(m.group(3), 8))); continue
        m = re.match(r'\t(\S+) *\t(\d{6})$', l)
        if m: glob[m.group(1)] = (int(m.group(2), 8), cur)
    return mods, glob
def l11(p):
    mods, glob, sect = [], {}, None
    for l in open(p):
        if l.startswith('Modules'): sect = 'm'; continue
        if l.startswith('Globals by name'): sect = 'g'; continue
        if l.startswith('Globals by value'): sect = None; continue
        f = l.split()
        if sect == 'm' and len(f) >= 6 and re.match(r'\d{6}-\d{6}', f[3]):
            mods.append((f[0], int(f[3][:6], 8), int(f[4], 8)))
        elif sect == 'g' and len(f) >= 3 and re.match(r'\d{6}$', f[1]):
            glob[f[0]] = (int(f[1], 8), f[2])
    return mods, glob
a, ga = lnkx(sys.argv[1]); b, gb = l11(sys.argv[2])
bad = 0
print('modules: LNKX11 %d, link11.py %d' % (len(a), len(b)))
for x, y in zip(a, b):
    if x != y: bad += 1; print('  module differs: LNKX11 %s %06o %06o  link11 %s %06o %06o' % (x + y))
print('globals: LNKX11 %d, link11.py %d' % (len(ga), len(gb)))
for s in sorted(set(ga) | set(gb)):
    if ga.get(s) != gb.get(s): bad += 1; print('  global %s: LNKX11 %s link11 %s' % (s, ga.get(s), gb.get(s)))
print('identical' if not bad and len(a) == len(b) else '%d differences' % bad)
sys.exit(1 if bad or len(a) != len(b) else 0)
