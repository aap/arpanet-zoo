"""The ITS cage: an ITS system as Oscar Vermeulen's ARPANET reconstruction
(github.com/obsolescence/arpanet, directory mini/) has it, run on the KA10
simulator that arpa builds (ka10-simh: `set cpu its`, the MIT IMP interface
`set imp mit ncp`).

Oscar's project keeps one directory per host, `mini/hostNN` (NN the host
number, decimal): a simh script `mini-run`, `dskdmp.rim` and a subdirectory
with the four RP03 packs (`106/`, `134/` ...).  arpa never writes there:

* `install` copies the pristine packs, dskdmp.rim and mini-run into the
  node's directory (`run/nodes/ID/media/`, copy-on-write where the file
  system can); every start then runs on that copy, so a halt keeps what ITS
  wrote, and a new `arpa install` starts afresh (Oscar's hostNN.sh copy the
  packs at every start).
* `start` turns mini-run into `run/nodes/ID/its.do`: the same devices and
  DSKDMP dialogue, but this network's ports (the IMP link, the TK10 lines on
  the host's tty port), the packs from media/, and no `set throttle`
  (a percentage throttle calibrates itself against an idle DSKDMP and then
  runs ITS at about 0.4 MIPS, so slowly that console input is lost; with
  `set cpu idle` ITS needs a few per cent of a CPU when idle).
* `install` then boots the fresh packs once by themselves (no IMP, no
  terminal lines, the console on a pseudo-terminal) and patches the user
  TELNET, SYS;TS TELNET, with DDT, so that `:NCPTN host` works over NCP:
  patch_telnet() says what and why (patches/its-telnet-ncp.patch is the
  source form).  It checks the words it changes first and leaves another
  TELNET alone; `"settings": {"its": {"patch_telnet": false}}` skips it.
  The same boot patches the FTP server, SYSBIN;FTPS BIN, so that it works
  over NCP (PATCHES; patches/its-ftps-ncp.patch; doc/its-build.md),
  `"patch_ftps": false` skips that; `arpa images fetch` applies it to an
  image packed before it (another private boot, a minute or two).
* `stop` shuts ITS down the way its operators did: control-Z on the console
  (a DDT), `:LOCK`, `5KILL`, `Y`, an empty message (control-C), `Q`; ITS
  logs out its users, says SHUTDOWN COMPLETE and falls into DDT; then the
  simulator is left with control-\\ and `q`.  Takes a minute or two.

The host's address is assembled into ITS (the symbol IMPUS, which the
DSKDMP dialogue prints: `IMPUS=206` for MIT-AI, 134 = 206 octal).  The
description must give the same address; `arpa status` says when it does
not.  Moving an ITS host to another address needs a rebuilt ITS.

The installed packs are also published, with credit, as release images
(arpa images fetch mit-ai: the packs of an `arpa install` with the TELNET
patch, nothing else needed).  To install from Oscar's packs yourself
instead (settings in an overlay; his files are not in the repository):

    "settings": {"its": {"mini": "/path/to/arpanet/mini"}}

finds host N in mini/hostNN; or per system, overriding that:

    "settings": {"its": {"mit-ai": {"dir": "/path/to/host134"}}}

The host entry's "system" names the system ("mit-ai"); without it the host
number picks the directory.  The IMP needs `set hiN convert` for an ITS
host (its NCP uses the 96-bit leaders of the later IMP programs; the H316's
host interface converts them to the 32-bit leaders of IMP 3050): imp_options().
"""
import json
import os
import re
import shutil
import subprocess
import time

from arpazoo import CageBase, PtyConsole, imp_view


class Cage(CageBase):
    sources = ('ka10-simh',)
    tables = ()          # ITS's host table is on its disks (SYSBIN;), not ours: see doc/for-oscar.md
    # images (arpa images): the packs of an install (Oscar Vermeulen's ITS systems, with the TELNET
    # patch), published with credit to his reconstruction; or arpa install from his packs
    image_kind = 'disk'
    image_publish = True
    image_why = ('ITS 1652 from Oscar Vermeulen\'s ARPANET reconstruction (github.com/obsolescence/arpanet), '
                 'as arpa install leaves it')
    image_instead = 'arpa install {id} from Oscar Vermeulen\'s ITS packs (settings.its.mini: README, "What each cage needs": its)'
    image_requires = 'arpa build (pdp10-ka)'
    PACK_FILES = ('rp03.0', 'rp03.1', 'rp03.2', 'rp03.3', 'dskdmp.rim', 'mini-run')
    wru = b'\034'

    # -- where the system comes from
    def source_dir(self, node):
        s = self.net.setting('its', node.get('system') or node.id)
        if isinstance(s, dict) and s.get('dir'):
            return self._path(s['dir'], s)
        if isinstance(s, str):
            return self._path(s, self.net.settings.get('its', {}))
        mini = self.net.setting('its', 'mini')
        if mini:
            return os.path.join(self._path(mini, self.net.settings.get('its', {})), 'host%02d' % node.number)
        return None

    def _path(self, p, d):
        p = os.path.expanduser(p)
        if not os.path.isabs(p) and d.get('_file'):
            p = os.path.join(os.path.dirname(d['_file']), p)
        return os.path.realpath(p)

    def packs_dir(self, src):
        """The subdirectory of SRC with the packs (106/, 134/ ...), or SRC."""
        cand = [d for d in sorted(os.listdir(src)) if os.path.isfile(os.path.join(src, d, 'rp03.0'))]
        if os.path.isfile(os.path.join(src, 'rp03.0')) and not cand:
            return src
        if len(cand) != 1:
            raise RuntimeError('%s: %s subdirectories with an rp03.0 (want one)' % (src, len(cand) or 'no'))
        return os.path.join(src, cand[0])

    def sim(self):
        return os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ka')

    def media(self, node):
        return os.path.join(node.home, 'media')

    # -- arpa deploy
    def deploy_files(self):
        return [self.sim()]

    def state_files(self, node):
        return [self.media(node)]

    # -- the IMP's side (cages/imp, lib/arpazoo.py imp_config)
    def imp_options(self, node):
        return ['convert']

    # -- install
    def installed(self, node):
        m = self.media(node)
        return os.access(self.sim(), os.X_OK) and all(
            os.path.exists(os.path.join(m, f)) for f in ('rp03.0', 'rp03.1', 'rp03.2', 'rp03.3', 'dskdmp.rim',
                                                       'mini-run', 'installed.json'))

    def install(self, node):
        src = self.source_dir(node)
        if not src or not os.path.isdir(src):
            print('%s: no ITS system to install: tell arpa where Oscar\'s mini/ is, in an overlay:\n'
                  '    "settings": {"its": {"mini": "/path/to/arpanet/mini"}}\n'
                  '(or {"its": {"%s": {"dir": "/path/to/host%02d"}}})%s;\n'
                  'or take the ready packs: arpa images fetch %s' % (
                      node, node.get('system') or node.id, node.number,
                      '; %s does not exist' % src if src else '', node.id))
            return False
        try:
            pk = self.packs_dir(src)
        except (OSError, RuntimeError) as e:
            print('%s: %s' % (node, e))
            return False
        run = os.path.join(src, 'mini-run')
        rim = os.path.join(src, 'dskdmp.rim')
        if not os.path.exists(rim):
            rim = os.path.join(pk, 'dskdmp.rim')
        for f in (run, rim):
            if not os.path.exists(f):
                print('%s: %s missing' % (node, f))
                return False
        m = self.media(node)
        tmp = m + '.new'
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        t0 = time.time()
        for f in ('rp03.0', 'rp03.1', 'rp03.2', 'rp03.3'):
            r = subprocess.run(['cp', '--reflink=auto', '--sparse=always', os.path.join(pk, f), os.path.join(tmp, f)])
            if r.returncode:
                print('%s: copying %s failed' % (node, f))
                return False
        shutil.copy(rim, os.path.join(tmp, 'dskdmp.rim'))
        shutil.copy(run, os.path.join(tmp, 'mini-run'))
        info = {'source': src, 'packs': pk, 'time': time.strftime('%Y-%m-%d %H:%M:%S')}
        json.dump(info, open(os.path.join(tmp, 'installed.json'), 'w'), indent=1)
        which = [w for w in ('telnet', 'ftps') if self.net.setting('its', 'patch_' + w) is not False]
        if which:
            res = self.patch_programs(node, tmp, which)
            for w in which:
                ok, why = res[w]
                print('%s: %s: %s' % (node, self.PATCHES[w]['what'], why))
                if not ok:
                    return False
                info[w] = why
            json.dump(info, open(os.path.join(tmp, 'installed.json'), 'w'), indent=1)
        shutil.rmtree(m, ignore_errors=True)
        os.rename(tmp, m)
        print('%s: packs from %s copied to %s (%.0f s)' % (node, pk, m, time.time() - t0))
        return True

    # -- images: the packs, dskdmp.rim and mini-run of an install, and its
    # installed.json without this machine's paths
    def image_pack(self, node, work):
        from arpaimages import ImageError
        m = self.media(node)
        if not self.installed(node):
            raise ImageError('not installed')
        info = json.load(open(os.path.join(m, 'installed.json')))
        src = info.get('source', '')
        if not info.get('telnet'):
            raise ImageError('installed without the TELNET patch (settings.its.patch_telnet): not for a release')
        out = {'source': 'image (arpa images pack)',
               'origin': 'Oscar Vermeulen\'s ARPANET reconstruction, github.com/obsolescence/arpanet, mini/%s' %
                         os.path.basename(src.rstrip('/')),
               'telnet': re.sub(r' \(\d+ s; dialogue in .*\)$', '', info['telnet']),
               'time': info.get('time')}
        if info.get('ftps'):
            out['ftps'] = re.sub(r' \(\d+ s; dialogue in .*\)$', '', info['ftps'])
        j = os.path.join(work, 'installed.json')
        json.dump(out, open(j, 'w'), indent=1)
        members = [('media/' + f, os.path.join(m, f)) for f in self.PACK_FILES] + [('media/installed.json', j)]
        return members, {'built_from': {k: out[k] for k in ('origin', 'telnet', 'ftps') if k in out}}

    def image_needs(self, node):
        if not os.access(self.sim(), os.X_OK):
            return 'pdp10-ka is not built: arpa build first'
        return None

    def image_install(self, node, stage, entry):
        sm = os.path.join(stage, 'media')
        for f in self.PACK_FILES + ('installed.json',):
            if not os.path.exists(os.path.join(sm, f)):
                return False, 'the image has no media/%s' % f
        # an image packed before the FTP server patch gets it here
        j = os.path.join(sm, 'installed.json')
        info = json.load(open(j))
        if not info.get('ftps') and self.net.setting('its', 'patch_ftps') is not False:
            ok, why = self.patch_programs(node, sm, ['ftps'])['ftps']
            print('%s: %s: %s' % (node, self.PATCHES['ftps']['what'], why))
            if not ok:
                return False, 'patching the FTP server failed: ' + why
            info['ftps'] = why
            json.dump(info, open(j, 'w'), indent=1)
        return CageBase.image_install(self, node, stage, entry)

    # -- the user TELNET's NCP input (doc/cages.md, ITS)
    # SYSNET;TELNET 753 (and 751, 752) reads the net with a SIOT for a whole
    # buffer, 800 bytes, and the "don't hang" control bit, since the line
    # that limited the count to the bytes available is commented out
    # ("Always try for max, don't hang").  ITS's TCP code honours that bit;
    # its NCP (NETI, and the system's SIOT loop) does not, so over NCP the
    # SIOT waits until 800 bytes have come and :NCPTN shows nothing.  The
    # patch puts the old limit back, in the patch area:
    #     NTIC2:  JRST PAT          (was MOVEI J,4*NTIBFL)
    #     PAT:    CAILE J,1440      ; J = bytes available (WHYINT)
    #             MOVEI J,1440
    #             JRST NTIC2+1
    # applied to SYS;TS TELNET (NCPTN, TN ... are links to it) with DDT,
    # on a private boot of the fresh packs, which then shuts ITS down.
    # Source form: patches/its-telnet-ncp.patch.
    TELNET_PATCH = [('PAT', 'CAILE J,1440'), ('PAT+1', 'MOVEI J,1440'), ('PAT+2', 'JRST NTIC2+1'),
                    ('NTIC2', 'JRST PAT')]

    # -- the FTP server over NCP (doc/its-build.md)
    # SYSBIN;FTPS BIN (SYSNET;FTPS 336, KLH's FTP server of the 1980s, as
    # the its repository builds it; DEVICE;LBSIGN RFC003 links to it) has
    # two faults that only show over NCP, where these packs' ITS still
    # starts it by NETRFC; the system's ICP would otherwise time out and
    # each data connection fail:
    #   1. GO: started by NETRFC, the server finds its socket in its SNAME
    #      ('RFC003), but the literal that reads the SNAME into A jumps to
    #      GO2, whose first instruction, MOVE A,C, puts back AC 0 (the
    #      start instruction NETRFC left there): it listens on socket 516
    #      octal, not 3.  Fix: that JRST GO2 becomes JRST GO2+1.
    #   2. DATCNO: the foreign host of a data connection goes through
    #      TLZ A,777000 ("cretinous bug in old ITS"), which in ITS 1652's
    #      host numbers (net 10 in bits 4.1-4.8) leaves net 2: the OPEN
    #      fails, "454 Can't connect to your socket".  Fix: JFCL.
    # Both with DDT, as for TELNET; the old file stays as SYSBIN;FTPS OBIN.
    PATCHES = {
        'telnet': {'what': 'user TELNET', 'file': 'SYS;TS TELNET', 'job': 'TPATCH',
                   'patch': TELNET_PATCH,
                   'old': {'NTIC2': 'MOVEI J,1440', 'PAT': '0', 'PAT+1': '0', 'PAT+2': '0'},
                   'done': 'SYS;TS TELNET patched (NCP input no longer waits for 800 bytes)'},
        'ftps': {'what': 'FTP server', 'file': 'SYSBIN;FTPS BIN', 'job': 'FPATCH', 'keep': 'SYSBIN;FTPS OBIN',
                 'patch': [('ARGSTR+46', 'JRST GO2+1'), ('DATCNI+26', 'JFCL')],
                 'old': {'ARGSTR+46': 'JRST GO2', 'DATCNI+26': 'TLZ A,-1000'},
                 'also': {'JFCL': ('NOP',)},
                 'done': 'SYSBIN;FTPS BIN patched (NCP: listens on socket 3; data connections to '
                         'the right host)'},
    }

    def patch_telnet(self, node, media):
        """Patch SYS;TS TELNET on the packs in MEDIA; (ok, what happened)."""
        return self.patch_programs(node, media, ['telnet'])['telnet']

    def patch_programs(self, node, media, which):
        """Patch the programs WHICH ('telnet', 'ftps') on the packs in MEDIA,
        on a private boot; {name: (ok, what happened)}."""
        do = os.path.join(media, 'patch-telnet.do')
        open(do, 'w').write(self.do_file(node, media=media, net=False))
        log = os.path.join(media, 'patch-telnet.log')
        con = PtyConsole([self.sim(), do], media, log)
        t0 = time.time()
        res = {}
        try:
            res = self._patch_boot(node, con, which)
            if con.alive():
                sok, swhy = self.stop(node, con)
                if not sok:
                    res = {w: (False, '%s; shutdown: %s' % (res.get(w, (0, '?'))[1], swhy)) for w in which}
            con.close(20)
        except Exception as e:
            res = {w: (False, 'patch dialogue failed: %r' % e) for w in which}
        finally:
            con.kill()
        os.unlink(do)
        for w in which:
            ok, why = res.get(w, (False, 'not tried'))
            res[w] = (ok, '%s (%.0f s; dialogue in %s)' % (why, time.time() - t0,
                                                          os.path.join(self.media(node), 'patch-telnet.log')))
        return res

    def _patch_boot(self, node, con, which):
        if not con.wait(r'IN OPERATION', 300):
            return {w: (False, 'ITS did not come up') for w in which}
        con.quiet(3, 30)
        def ask(keys, rx, secs=20):
            m = con.mark()
            con.send(keys, 0.15)
            r = con.wait(rx, secs, since=m) if rx else True
            con.quiet(1, 5)
            return r
        def look(loc):
            m = ask(loc + '/', r'/\S*?[ \t]+(\S.*?)[ \t]{2,}')   # (DDT may add 'TELNET$:)
            con.send('\r', 0.15)
            con.quiet(1, 5)
            return m.group(1).strip() if m else None
        if not ask(b'\032', r'\*|Fair share|DDT'):
            return {w: (False, 'no DDT on the console') for w in which}
        ask(':LOGIN ARPA\r', None)       # (DDT says nothing more after a :LOGIN)
        res = {}
        try:
            for w in which:
                res[w] = self._patch_ddt(con, ask, look, self.PATCHES[w])
                ask(':KILL\r', None)
        finally:
            ask(':KILL\r', None)
            ask(':LOGOUT\r', r'Free|LOGOUT|Culpa|\d+:\d+:\d+', 20)
            con.quiet(3, 15)
        return res

    def _patch_ddt(self, con, ask, look, p):
        f = p['file']
        ask(':JOB %s\r' % p['job'], r'\*')
        if not ask(':LOAD %s\r' % f, r'\*'):
            return False, ':LOAD %s failed' % f
        want = dict(p['patch'])
        same = lambda loc, v: v == want[loc] or v in p.get('also', {}).get(want[loc], ())
        now = {loc: look(loc) for loc in want}
        if all(same(loc, now[loc]) for loc in want):
            return True, '%s was patched already' % f
        if not all(now[loc] == p['old'][loc] for loc in p['old']):
            return True, 'not the program this patch is for (%s): left alone' % ', '.join(
                '%s/ %s' % (loc, now[loc]) for loc in want)
        for loc, ins in p['patch']:
            ask(loc + '/', r'/\S*?[ \t]+\S.*?[ \t]{2,}')
            ask(ins + '\r', r'\r?\n')
        now = {loc: look(loc) for loc in want}
        if not all(same(loc, now[loc]) for loc in want):
            return False, 'the patch did not take: %s' % now
        if p.get('keep'):
            ask(':COPY %s,%s\r' % (f, p['keep']), r'\*', 60)
        if not ask(':PDUMP %s\r' % f, r'\*', 60):
            return False, ':PDUMP %s failed' % f
        return True, p['done']

    # -- the do-file, from Oscar's mini-run
    def do_file(self, node, media=None, net=True):
        """The do-file; MEDIA another directory with the packs, NET=False
        without the IMP and the terminal lines (patch_telnet's private boot)."""
        e = self.env(node)
        m = media or self.media(node)
        src = open(os.path.join(m, 'mini-run'), encoding='latin-1').read().splitlines()
        info = json.load(open(os.path.join(m, 'installed.json')))
        out = ['; %s: generated by arpa (cages/its) from %s/mini-run, do not edit' % (
            node.name, info.get('origin') or info.get('source', '?'))]
        for l in src:
            s = l.strip()
            low = s.lower()
            w = low.split()
            if not w or s.startswith('#') or s.startswith(';'):
                out.append(l)
                continue
            if w[0] == 'expect':
                # only the DSKDMP dialogue (it loads ITS, prints IMPUS and
                # starts it); the shutdown is done by stop()
                out.append(l if 'DSKDMP' in s else '; (arpa) ' + l)
                continue
            if w[0] == 'cd':
                out.append('; (arpa) ' + l)
                continue
            if w[0] == 'set' and len(w) > 1 and w[1] == 'throttle':
                out.append('; (arpa) %s -- no percentage throttle: it calibrates on an idle DSKDMP '
                           'and makes ITS lose console input; set cpu idle keeps it light' % l)
                continue
            if w[0] in ('at', 'attach'):
                dev = w[2] if len(w) > 2 and w[1].startswith('-') else w[1]
                rest = s.split()
                if dev == 'imp':
                    out.append('at -u imp %s' % e['ARPA_IMPLINK'] if net else '; (arpa) no IMP: ' + l)
                    continue
                if dev in ('tk', 'dpk', 'mty'):
                    if dev == 'tk' and 'line=' not in low and net:
                        # (mini-run has speed=300: authentic, and too slow to
                        # work on; settings.its.tty_speed)
                        out.append('at -u tk %d speed=%s' % (e['ARPA_TTYPORT'],
                                                             self.net.setting('its', 'tty_speed') or '9600'))
                    else:
                        out.append('; (arpa) %s -- only the TK10 lines, on the host\'s tty port' % l)
                    continue
                if dev == 'ptr' or dev.startswith('dpa'):
                    f = os.path.basename(rest[-1])
                    out.append('%s %s %s' % (rest[0], dev.upper(), os.path.join(m, f)))
                    continue
                if dev in ('ten11', 'auxcpu', 'ch'):
                    out.append('; (arpa) ' + l)
                    continue
            out.append(l)
        return '\n'.join(out) + '\n'

    def patch_missing(self, node):
        """Packs installed before one of the PATCHES existed get it at the
        next start (a private boot of about two minutes first): otherwise an
        ITS installed in November has no FTP server on the net, and only a
        new install would give it one.  installed.json records what was done."""
        j = os.path.join(self.media(node), 'installed.json')
        try:
            info = json.load(open(j))
        except (OSError, ValueError):
            return
        which = [w for w in self.PATCHES
                 if not info.get(w) and self.net.setting('its', 'patch_' + w) is not False]
        if not which:
            return
        print('%s: its packs are from before the patch of the %s: patching them now, on a private boot '
              '(about two minutes)' % (node, ' and the '.join(self.PATCHES[w]['what'] for w in which)), flush=True)
        res = self.patch_programs(node, self.media(node), which)
        for w in which:
            ok, why = res[w]
            print('%s: %s: %s' % (node, self.PATCHES[w]['what'], why), flush=True)
            if ok:
                info[w] = why
        json.dump(info, open(j, 'w'), indent=1)

    def command(self, node):
        self.patch_missing(node)
        p = os.path.join(node.dir, 'its.do')
        open(p, 'w').write(self.do_file(node))
        return 'exec %s %s' % (self.sim(), p)

    def tty(self, node):
        return node.port('tty')

    # -- state
    def status(self, node, con):
        txt = con.text(since=0).replace('\007', '')      # ITS rings the bell in its herald
        ev, st = [], 'starting'
        m = re.search(r'IMPUS=(\d+)', txt)
        if m:
            if m.group(1) == node.octal:
                ev.append('IMPUS=%s: ITS is host %s octal, as described' % (m.group(1), node.octal))
            else:
                ev.append('ADDRESS MISMATCH: ITS says IMPUS=%s (host %d), the description says %s (%d); '
                          'the address is assembled into ITS' % (m.group(1), int(m.group(1), 8), node.octal,
                                                                 node.number))
        ops = list(re.finditer(r'(\w+ ITS \d+) (NOT IN OPERATION|IN OPERATION)', txt))
        if ops:
            st = 'up' if ops[-1].group(2) == 'IN OPERATION' else 'stopping'
            ev.append('"%s %s"' % (ops[-1].group(1), ops[-1].group(2)))
        after = txt[ops[-1].end():] if ops else txt
        if 'SHUTDOWN COMPLETE' in after:
            st = 'halted'
            ev.append('"SHUTDOWN COMPLETE"')
        elif ops and re.search(r'BUGDDT|YOU ARE NOW IN DDT', after):
            st = 'halted'
            ev.append('ITS fell into DDT (BUGDDT): crashed or halted')
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(80).rstrip()):
            st = 'halted'
            ev.append('at sim>')
        netst = None
        if st == 'up':
            v = imp_view(self.net, node)
            if v is not None:
                netst = 'on' if v else 'off'
        return {'state': st, 'net': netst, 'evidence': ev}

    # -- stopping ITS
    def stop(self, node, con):
        def at(rx, n=200):
            return re.search(rx, con.tail(n).rstrip(' \r\n'))
        def quit_simh(why):
            if not con.simh_prompt(self.wru):
                return False, why + '; no sim> prompt'
            con.send('q\r')
            return True, why
        if at(r'sim> ?(\^[@-_])*$'):
            con.send('\025q\r')
            return True, 'was at sim>; simulator left'
        txt = con.text(since=0).replace('\007', '')
        last = txt.rfind('IN OPERATION')
        if not txt.strip():
            # no record of the console at all: nothing says ITS is down, and
            # leaving the simulator under a running ITS damages its packs
            return False, 'the console record (%s) is empty or unreadable: not leaving the simulator; ' \
                          'look at arpa console %s' % (con.raw, node.id)
        if 'SHUTDOWN COMPLETE' in txt[last:] or 'IN OPERATION' not in txt:
            # down already (or never up: DSKDMP or DDT)
            return quit_simh('ITS was not running')
        steps = [(b'\032', r'\*|Please Log In|DDT|Fair share', 20),       # control-Z: a DDT on the console
                 (':LOCK\r', r'LOCK\.\d+\s*\r?\n?_', 30),
                 ('5KILL', r'GO DOWN\?', 20),
                 ('Y', r'BRIEF MESSAGE|\^C', 20),
                 (b'\003', r'_\s*$|CULPRIT|going down', 20),
                 ('Q', None, 0)]
        m0 = con.mark()
        for keys, rx, secs in steps:
            m = con.mark()
            con.send(keys, 0.15)
            if rx and not con.wait(rx, secs, since=m) and keys == b'\032':
                # a DDT logged in on the console answers control-Z with ??
                # (a program there, such as TELNET, gets it as input):
                # log it out, then again
                con.send(':LOGOUT\r', 0.15)
                con.wait(r'Free|LOGOUT', 30, since=m)
                con.quiet(2, 10)
                m = con.mark()
                con.send(keys, 0.15)
            if rx and not con.wait(rx, secs, since=m):
                return False, 'no %r after %r (arpa console %s)' % (rx, keys, node.id)
            con.quiet(1, 5)
        # 5KILL is five minutes of ITS's time; on a slow or loaded machine (a Pi)
        # that is more of ours.  The simulator is only left once ITS has said
        # SHUTDOWN COMPLETE *and* fallen into DDT (the BUGPC/ line): leaving
        # it earlier, or with SIGTERM (arpa down --force), can leave the
        # packs inconsistent (reported by Oscar Vermeulen, Dec 2026).
        unsafe = ('ITS is still shutting down: do not use arpa down --force (the packs could be left '
                  'inconsistent); watch arpa console %s and run arpa down %s again when it says '
                  'SHUTDOWN COMPLETE' % (node.id, node.id))
        if not con.wait(r'SHUTDOWN COMPLETE', 900, since=m0):
            return False, 'no SHUTDOWN COMPLETE within 900 s after LOCK 5KILL; ' + unsafe
        if not con.wait(r'BUGPC/', 120, since=m0):
            return False, 'SHUTDOWN COMPLETE, but no DDT (BUGPC/) after 120 s; ' + unsafe
        con.quiet(3, 20)
        return quit_simh('SHUTDOWN COMPLETE')

