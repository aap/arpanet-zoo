"""The WAITS cage: SU-AI, the Stanford AI Lab's WAITS (6.17/K of 16 Aug
1974), on the KA10 simulator that arpa builds (ka10-simh: `set cpu waits`,
the WAITS IMP interface `set imp waits ncp`, patches 0005-0007), with its own
NCP (IMPSER) and its own servers (LOGGER, LISTNR, FTPS) from SAILDART.

The installed packs are published, with credit, as a release image (arpa
images fetch su-ai: nothing else needed).  To install from scratch instead,
two things come from the user (files-README.md):

    "settings": {"waits": {"dir": "/path/with/the/WAITS/image",
                           "saildart": "/path/with/the/SAILDART/files"}}

* `dir`: the unpacked waits.zip of Oscar Vermeulen's ARPANET reconstruction
  (github.com/obsolescence/arpanet, mini/host11.sh): the three IBM 3330-2
  packs SYS000-002.ckd and the monitor SYSTEM.DMP.K17.
* `saildart`: WAITS's network programs of [NET,SYS], which the packs lack,
  as SAILDART has them (saildart.tsv; fetch-saildart.py fetches them, one
  at a time).

`install` copies the packs and the monitor into run/nodes/ID/media/
(copy-on-write where the file system can), writes the SAILDART files on a
DART tape (pdp10-its-disassembler's dart and cat36), boots WAITS once by
itself (no IMP, the CTY on a pseudo-terminal), creates [NET,SYS], restores
the tape with DART, checks `DIR [NET,SYS]`, logs out and halts.  About three
minutes.

`start` writes run/nodes/ID/waits.do (the devices of Oscar's waits.ini, the
packs from media/, the IMP on the node's link, `set throttle`) and runs it;
the CTY is the node's console.  WAITS cannot idle in the simulator (the
3330 model rotates for ever), so it always runs throttled: 1000 instructions
a millisecond (settings.waits.throttle), about 3% of a core.

The host number comes from the IMP port, so any address works; but WAITS's
host names (NAMES[NET,SYS]) are assembled into LOGGER, LISTNR and the user
programs (T, FTP, MAIL), so there is no table of ours to load: hosts_note.
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import time

from arpazoo import CageBase, PtyConsole, Proc, imp_view

HERE = os.path.dirname(os.path.abspath(__file__))

# waits.zip as mini/host11.sh fetches it (Dec 2025): the files the cage uses
IMAGE = {
    'SYS000.ckd': (206136832, '5c27de0163344ae30090b3fdab15a5939762ed168aed9ab7c2b3ea7d7ac37206'),
    'SYS001.ckd': (206136832, 'b1efac4917a5170cb543c4dec625e8f4ad8e0a9fae83e0796773b6a971cca93d'),
    'SYS002.ckd': (206136832, '5329d7cb32764864e7cacbcf59f4e6f7f5809d8b52219325036088e2254380a8'),
    'SYSTEM.DMP.K17': (1011092, '7ccf225c5484805b4d1f6f27f002928d80f7522a0689e7f84e668d95f1cae1ed'),
}
PACKS = ('SYS000.ckd', 'SYS001.ckd', 'SYS002.ckd')
MONITOR = 'SYSTEM.DMP.K17'

# the hardware of Oscar's waits.ini (III display off: headless)
DEVICES = """set console wru=034
set cr disable
set cp disable
set dpa disable
set dpb disable
set rpa disable
set rpb disable
set tua disable
set fha disable
set dt disable
set dc disable
set mta disable
set pmp enable
set mtc enable
set dtc enable
set dcs enable
set dct enable
set dkb enable
set iii disable
set pclk enable
set cpu waits maoff
set mtc dct=02
set dtc dct=01
set pmp0 dev=60
set pmp0 type=3330-2
set pmp1 type=3330-2
set pmp2 type=3330-2
"""


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def manifest():
    """The SAILDART files (saildart.tsv), as dicts."""
    out = []
    for l in open(os.path.join(HERE, 'saildart.tsv')):
        if l.startswith('#') or not l.strip():
            continue
        f = l.rstrip('\n').split('\t')
        out.append(dict(zip(('file', 'name', 'rev', 'date', 'kind', 'need', 'words', 'bytes', 'sha256', 'url'), f)))
    return out


def sail_page_text(path):
    """The text of a SAILDART page of a text file (its <pre id="u8lump">)."""
    s = open(path, encoding='utf-8').read()
    m = re.search(r'<pre id="u8lump">(.*)</pre>', s, re.S)
    if not m:
        raise ValueError('%s: not a SAILDART text page (no <pre id="u8lump">)' % path)
    return html.unescape(re.sub(r'<[^>]+>', '', m.group(1)))


class Cage(CageBase):
    sources = ('ka10-simh', 'pdp10-its-disassembler')
    tables = ()
    # images (arpa images): the packs and monitor of an install (the WAITS image of Oscar Vermeulen's
    # reconstruction with [NET,SYS] from SAILDART restored), published with credit to both
    image_kind = 'disk'
    image_publish = True
    image_why = ('WAITS 6.17/K: the image of Oscar Vermeulen\'s ARPANET reconstruction (github.com/obsolescence/'
                 'arpanet) with [NET,SYS] from SAILDART (saildart.org), as arpa install leaves it')
    image_instead = ('arpa install su-ai from the WAITS image and SAILDART\'s files (cages/waits/files-README.md; '
                     'README, "What each cage needs": waits)')
    image_requires = 'arpa build (pdp10-ka, dart)'
    hosts_note = ('WAITS\'s host names (NAMES[NET,SYS], 7 Jun 1974) are assembled into LOGGER, LISTNR and the '
                  'user programs T, FTP and MAIL: arpa has no table to load.  Of our hosts it knows SRI-AI (66), '
                  'MIT-DMS (70), MIT-AI (134), MIT-ML (198), UTAH-10 (4), BBN-TENEX (69, which is BBN-TENEXA '
                  'here) and BBN-TENEXB (133), SU-AI (11); the others (BBN-SYSTEM-C 241, LINUX 177, UTAH-20 196, '
                  'ELF 113) are reached by number: T, Site: 241.')
    wru = b'\034'

    # -- where things are
    def _setting_path(self, key):
        p = self.net.setting('waits', key)
        if not p:
            return None
        p = os.path.expanduser(p)
        d = self.net.settings.get('waits', {})
        if not os.path.isabs(p) and d.get('_file'):
            p = os.path.join(os.path.dirname(d['_file']), p)
        return os.path.realpath(p)

    def image_dir(self):
        return self._setting_path('dir')

    def saildart_dir(self):
        # the files come with the repository (cages/waits/saildart); a setting
        # names another directory, e.g. one filled by fetch-saildart.py
        return self._setting_path('saildart') or os.path.join(HERE, 'saildart')

    def sim(self):
        return os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ka')

    def tool(self, name):
        return os.path.join(self.net.ext, 'pdp10-its-disassembler', name)

    def media(self, node):
        return os.path.join(node.home, 'media')

    def deploy_files(self):
        return [self.sim()]

    def state_files(self, node):
        return [self.media(node)]

    # -- install
    def installed(self, node):
        m = self.media(node)
        return os.access(self.sim(), os.X_OK) and all(
            os.path.exists(os.path.join(m, f)) for f in PACKS + (MONITOR, 'installed.json'))

    def check_files(self, node):
        """(ok, [messages]) about the user's files."""
        msg, ok = [], True
        d, sd = self.image_dir(), self.saildart_dir()
        if not d or not os.path.isdir(d):
            return False, ['%s: no WAITS image: say where it is, in network.local.json:\n'
                           '    "settings": {"waits": {"dir": "/path/to/waits", "saildart": "/path/to/saildart"}}\n'
                           '(cages/waits/files-README.md)%s;\nor take the ready packs: arpa images fetch %s' % (
                               node, '; %s does not exist' % d if d else '', node.id)]
        for f, (size, want) in IMAGE.items():
            p = os.path.join(d, f)
            if not os.path.exists(p):
                ok = False
                msg.append('%s: %s missing (the unpacked waits.zip: cages/waits/files-README.md)' % (node, p))
            elif os.path.getsize(p) != size or sha256(p) != want:
                msg.append('%s: warning: %s is not the file of waits.zip (Dec 2025) this cage was tested with' % (
                    node, p))
        if not sd or not os.path.isdir(sd):
            return False, msg + ['%s: no SAILDART files: settings.waits.saildart (a directory; '
                                 'cages/waits/fetch-saildart.py DIR fills it)%s' % (node, '; %s does not exist' % sd
                                                                                  if sd else '')]
        for e in manifest():
            p = os.path.join(sd, e['file'])
            if not os.path.exists(p):
                if e['need'] == 'required':
                    ok = False
                    msg.append('%s: %s missing (%s; cages/waits/fetch-saildart.py %s)' % (node, p, e['url'], sd))
                continue
            if sha256(p) != e['sha256']:
                if e['need'] == 'required':
                    ok = False
                    msg.append('%s: %s is not the file of saildart.tsv (sha256 differs)' % (node, p))
                else:
                    msg.append('%s: warning: %s differs from saildart.tsv (used all the same)' % (node, p))
        if not os.access(self.sim(), os.X_OK):
            ok = False
            msg.append('%s: no %s: arpa build' % (node, self.sim()))
        for t in ('dart', 'cat36'):
            if not os.access(self.tool(t), os.X_OK):
                ok = False
                msg.append('%s: no %s: arpa build pdp10-its-disassembler' % (node, self.tool(t)))
        return ok, msg

    def make_tape(self, node, out, work):
        """The DART tape with the SAILDART files for [NET,SYS]; their WAITS names."""
        sd = self.saildart_dir()
        st = os.path.join(work, 'SYS', 'NET')
        shutil.rmtree(os.path.join(work, 'SYS'), ignore_errors=True)
        os.makedirs(st)
        names = []
        for e in manifest():
            src = os.path.join(sd, e['file'])
            if not os.path.exists(src):
                continue
            dst = os.path.join(st, e['name'])
            if e['kind'] == 'dmp' and e['name'] == 'LOGGER.DMP' and self.net.setting('waits', 'patch_logger') is not False:
                words = open(src).read().split()
                words, why = self.patch_logger(words)
                print('%s: LOGGER.DMP: %s' % (node, why))
                open(dst, 'w').write('\n'.join(words) + '\n')
            elif e['kind'] == 'dmp':
                shutil.copy(src, dst)
            else:
                # UTF-8 text to SAIL's 7-bit code, CRLF, as octal words for dart -Woct
                u8 = os.path.join(work, 'u8')
                open(u8, 'w', encoding='utf-8').write(sail_page_text(src))
                with open(dst, 'wb') as f:
                    subprocess.run([self.tool('cat36'), '-Wsail', '-Xoct', u8], stdout=f, check=True)
                os.unlink(u8)
            date = e['date'] if e['date'] != '-' else '1974-08-07T00:00'
            t = time.mktime(time.strptime(date, '%Y-%m-%dT%H:%M'))
            os.utime(dst, (t, t))
            names.append(e['name'])
        r = subprocess.run([self.tool('dart'), '-c', '-9', '-Woct', '-f', out] +
                           ['SYS/NET/' + n for n in names], cwd=work, capture_output=True, text=True)
        if r.returncode or not os.path.exists(out):
            raise RuntimeError('dart failed: %s' % (r.stderr or r.stdout).strip())
        shutil.rmtree(os.path.join(work, 'SYS'), ignore_errors=True)
        return names

    # LOGGER's first data sockets collide with its own IMSSS listener.  LOGGER
    # (r10 source, r14 binary) listens on sockets 1, 3, 27 (23.) and 101
    # (LSSOC, octal) and hands each caller the next "shiny new socket" pair
    # S, S+1 from NSNS, which starts at 20*74 and grows by 20*4 (the socket
    # is NSNS/20).  The first pair after LOGGER starts is 100, 101: the
    # caller's RTS for S+1 = 101 meets LOGGER's MISTNR listener, which
    # answers it with STR 101 byte size 32 (its listen block's size), LOGGER
    # takes that for a new ICP, and the real server (LISTNR) is handed the
    # wrong sockets.  So the first TELNET to SU-AI after every boot failed
    # (TENEX refuses the 32; Linux takes it but gets no herald); later ones
    # (104/105 ...) worked.  The patch starts NSNS at 20*100: first pair
    # 104, 105.  Checked: the LSSOC words before it and the old value.
    NSNS_AT, LSSOC = 120, ['000000000001', '000000000003', '000000000027', '000000000101']

    def patch_logger(self, words):
        i = self.NSNS_AT
        if words[i - 4:i] != self.LSSOC:
            return words, 'not the LOGGER.DMP r14 this patch is for: left alone'
        if words[i] == '000000002000':
            return words, 'NSNS starts at 104 already'
        if words[i] != '000000001700':
            return words, 'NSNS is %s, not 1700: left alone' % words[i]
        words = list(words)
        words[i] = '000000002000'
        return words, 'NSNS starts at 20*100 (first data sockets 104/105, not 100/101 = the IMSSS listener)'

    def install(self, node):
        ok, msg = self.check_files(node)
        for m in msg:
            print(m)
        if not ok:
            return False
        m = self.media(node)
        tmp = m + '.new'
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        t0 = time.time()
        for f in PACKS + (MONITOR,):
            r = subprocess.run(['cp', '--reflink=auto', os.path.join(self.image_dir(), f), os.path.join(tmp, f)])
            if r.returncode:
                print('%s: copying %s failed' % (node, f))
                return False
        tape = os.path.join(tmp, 'netsys.tap')
        try:
            names = self.make_tape(node, tape, tmp)
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as e:
            print('%s: the [NET,SYS] tape: %s' % (node, e))
            return False
        print('%s: tape with %s' % (node, ' '.join(names)))
        ok, why = self.restore_netsys(node, tmp, tape, names)
        print('%s: %s (%.0f s; dialogue in %s)' % (node, why, time.time() - t0,
                                                   os.path.join(m if ok else tmp, 'install.log')))
        if not ok:
            print('%s: install failed; the half-made packs stay in %s' % (node, tmp))
            return False
        info = {'image': self.image_dir(), 'saildart': self.saildart_dir(), 'netsys': names,
                'time': time.strftime('%Y-%m-%d %H:%M:%S')}
        json.dump(info, open(os.path.join(tmp, 'installed.json'), 'w'), indent=1)
        shutil.rmtree(m, ignore_errors=True)
        os.rename(tmp, m)
        print('%s: WAITS installed in %s' % (node, m))
        return True

    # -- images: the packs and the monitor of an install, its DIR [NET,SYS]
    # and installed.json without this machine's paths
    def image_pack(self, node, work):
        from arpaimages import ImageError
        m = self.media(node)
        if not self.installed(node):
            raise ImageError('not installed')
        info = json.load(open(os.path.join(m, 'installed.json')))
        if sha256(os.path.join(m, MONITOR)) != IMAGE[MONITOR][1]:
            raise ImageError('%s is not the monitor of waits.zip (files-README.md)' % MONITOR)
        out = {'source': 'image (arpa images pack)',
               'origin': ('the WAITS image (waits.zip) of Oscar Vermeulen\'s ARPANET reconstruction, '
                          'github.com/obsolescence/arpanet (mini/host11.sh); [NET,SYS] from SAILDART '
                          '(cages/waits/saildart.tsv)'),
               'netsys': info.get('netsys'), 'time': info.get('time')}
        j = os.path.join(work, 'installed.json')
        json.dump(out, open(j, 'w'), indent=1)
        members = [('media/' + f, os.path.join(m, f)) for f in PACKS + (MONITOR,)] + [('media/installed.json', j)]
        d = os.path.join(m, 'netsys-dir.txt')
        if os.path.exists(d):
            members.append(('media/netsys-dir.txt', d))
        return members, {'built_from': {'origin': out['origin'], 'netsys': ' '.join(info.get('netsys') or [])}}

    def image_needs(self, node):
        if not os.access(self.sim(), os.X_OK):
            return 'pdp10-ka is not built: arpa build first'
        return None

    def image_install(self, node, stage, entry):
        sm = os.path.join(stage, 'media')
        for f in PACKS + (MONITOR, 'installed.json'):
            if not os.path.exists(os.path.join(sm, f)):
                return False, 'the image has no media/%s' % f
        return CageBase.image_install(self, node, stage, entry)

    def do_file(self, node, media, net=True, tape=None):
        """The do-file: NET=False without the IMP (install), TAPE on mtc0."""
        e = self.env(node)
        o = ['; %s: WAITS 6.17/K, generated by arpa (cages/waits), do not edit' % node.name,
             DEVICES.rstrip('\n'),
             'set throttle %s' % (self.net.setting('waits', 'throttle') or '1000/1'),
             'set lpt waits',
             'attach lpt -n %s' % os.path.join(media if not net else node.dir, 'printer.txt')]
        for i, f in enumerate(PACKS):
            o.append('attach pmp%d %s' % (i, os.path.join(media, f)))
        if net and self.net.setting('waits', 'tty'):
            # the DCS lines stall while the IMP device is enabled (README):
            # only for experiments
            o.append('attach dcs -U %s' % e['ARPA_TTYPORT'])
        if tape:
            o.append('attach -r mtc0 %s' % tape)
        if net:
            o += ['set imp enable', 'set imp waits', 'set imp ncp']
            if self.net.setting('waits', 'imp_debug'):
                # every word to and from the IMP (large): for tracing the NCP
                o += ['set debug -n %s' % os.path.join(node.dir, 'imp.dbg'), 'set imp debug=CONO;DATAIO;DETAIL']
            o.append('attach imp %s' % e['ARPA_IMPLINK'])
        o += ['load -d %s' % os.path.join(media, MONITOR), 'go 200']
        return '\n'.join(o) + '\n'

    def restore_netsys(self, node, media, tape, names):
        do = os.path.join(media, 'install.do')
        open(do, 'w').write(self.do_file(node, media, net=False, tape=tape))
        con = PtyConsole([self.sim(), do], media, os.path.join(media, 'install.log'))
        try:
            ok, why = self._restore(con, names)
            if con.alive():
                sok, swhy = self.stop(node, con, packs=media)
                if not sok:
                    ok, why = False, '%s; halt: %s' % (why, swhy)
            con.close(30)
        except Exception as e:
            ok, why = False, 'install dialogue failed: %r' % e
        finally:
            con.kill()
        return ok, why

    def _restore(self, con, names):
        def say(keys, rx, secs):
            m = con.mark()
            con.send(keys, 0.1)
            con.send('\r', 0.1)
            return con.wait(rx, secs, since=m) if rx else True
        if not con.wait(r'DDT STARTS AT', 180):
            return False, 'WAITS did not come up (no "DDT STARTS AT")'
        con.quiet(5, 30)
        # (fresh packs: [NET,SYS] does not exist, LOGIN asks, Y makes the UFD)
        r = say('LOGIN NET,SYS', r'ARE YOU SURE\?|PASSWORD|EXIT', 60)
        if not r:
            return False, 'no answer to LOGIN NET,SYS'
        if 'PASSWORD' in r.group(0):
            return False, 'LOGIN NET,SYS asks for a password: [NET,SYS] exists on these packs already'
        if 'SURE' in r.group(0):
            if not say('Y', r'EXIT|\n\.', 60):
                return False, 'LOGIN NET,SYS: no UFD made'
        con.quiet(3, 20)
        if not say('R DART', r'\*', 60):
            return False, 'no DART'
        say('REWIND', None, 0)
        con.quiet(3, 20)
        if not say('RESTORE *.*[NET,SYS]', r'TAPE TRAILER', 400):
            return False, 'DART RESTORE: no "TAPE TRAILER"'
        # after the trailer DART loops on "MT READ ERROR. MT STATUS = 200610": ^C^C
        con.quiet(3, 10)
        con.send(b'\003', 0)
        time.sleep(1)
        con.send(b'\003', 0)
        con.quiet(3, 20)
        m0 = con.mark()
        if not say('DIR [NET,SYS]', r'TOTAL=', 300):
            return False, 'no DIR [NET,SYS] listing'
        listing = con.text(since=m0)
        con.quiet(3, 20)
        miss = []
        for n in names:
            b, _, x = n.partition('.')
            if not re.search(r'(?m)^%s +%s' % (re.escape(b), re.escape(x) + ' ' if x else r'\s'), listing):
                miss.append(n)
        dirl = '\n'.join(l.rstrip() for l in listing.replace('\r', '').splitlines()
                         if re.match(r'\s*(\[NET,SYS\]|[A-Z]+ +|TOTAL)', l))
        open(os.path.join(os.path.dirname(con.logf.name), 'netsys-dir.txt'), 'w').write(dirl + '\n')
        if miss:
            return False, 'DIR [NET,SYS] lacks %s' % ' '.join(miss)
        return True, '[NET,SYS] restored: %d files (DIR [NET,SYS] in media/netsys-dir.txt)' % len(names)

    def command(self, node):
        p = os.path.join(node.dir, 'waits.do')
        open(p, 'w').write(self.do_file(node, self.media(node)))
        for f in ('systat-asked',):
            try:
                os.unlink(os.path.join(node.dir, f))
            except OSError:
                pass
        return 'exec %s %s' % (self.sim(), p)

    def tty(self, node):
        return node.port('tty') if self.net.setting('waits', 'tty') else None

    # -- state
    def _started(self, pid):
        """A process's start time (seconds since boot), or None."""
        try:
            return int(open('/proc/%s/stat' % pid).read().rsplit(')', 1)[1].split()[19]) / os.sysconf('SC_CLK_TCK')
        except (OSError, IndexError, ValueError):
            return None

    def status(self, node, con):
        txt = con.text(since=0)
        ev, st, netst = [], 'starting', None
        m = re.search(r'Stanford \d\.\d+/\w \d\d-\d\d-\d\d', txt)
        if m:
            ev.append('"%s"' % m.group(0))
        up = txt.rfind('DDT STARTS AT')
        if up >= 0:
            st = 'up'
            ev.append('"DDT STARTS AT"')
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(80).rstrip()):
            st = 'halted'
            ev.append('at sim>')
        if st == 'up':
            v = imp_view(self.net, node)
            if v is not None:
                netst = 'on' if v else 'off'
                ev.append('IMP %d hi%d: host %s' % (node.imp, node.index + 1, 'ready' if v else 'not ready'))
            imp = self.net.impnum.get(node.imp)
            ipid, wpid = (Proc(imp).alive() if imp is not None else None), Proc(node).alive()
            ti, tw = self._started(ipid) if ipid else None, self._started(wpid) if wpid else None
            if ti and tw and ti > tw + 5:
                netst = 'off'
                ev.append('IMP %d was restarted after WAITS booted: WAITS does not recover from that '
                          '(arpa down %s; arpa up %s)' % (node.imp, node.id, node.id))
            lg = self._logger(node, con, txt, up)
            if lg is not None:
                ev.append(lg[1])
                if netst == 'on' and not lg[0]:
                    netst = 'off'
            elif netst == 'on':
                netst = None
                ev.append('LOGGER not checked yet')
        return {'state': st, 'net': netst, 'evidence': ev}

    def _logger(self, node, con, txt, up):
        """(running, evidence) from the last SYSTAT on the console since the
        boot; None if there is none.  Once per boot, when nobody has typed on
        the CTY and WAITS has been up for 20 s, types SYSTAT itself."""
        after = txt[up:]
        k = after.rfind('JOB QUEUE')
        if k >= 0:
            s = after[k:]
            if 'UPTIME' not in s and 'TOTAL SLEVEL' not in s and len(s) < 2000:
                return None                             # SYSTAT still printing
            m = re.search(r'(?m)^(\d+) +\S+ +NETSYS +DET +LOGGER', s)
            return (True, 'SYSTAT: LOGGER is job %s' % m.group(1)) if m else \
                (False, 'SYSTAT: no LOGGER job (no servers: TELNET and FTP to SU-AI are refused)')
        flag = os.path.join(node.dir, 'systat-asked')
        if os.path.exists(flag):
            return None
        rest = after[len('DDT STARTS AT'):]
        if re.sub(r'[\s\d.]', '', rest):
            return None                                 # somebody uses the CTY: leave it alone
        try:
            t_up = self._up_time(node)
        except OSError:
            return None
        if t_up is None or time.time() - t_up < 20:
            return None
        open(flag, 'w').write('%s\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
        con.send('SYSTAT\r', 0.1)
        return None

    def _up_time(self, node):
        """When the console said DDT STARTS AT (console.log's time stamps)."""
        t = None
        for l in open(os.path.join(node.dir, 'console.log'), errors='replace'):
            if 'DDT STARTS AT' in l:
                t = l.split('\t', 1)[0]
        if not t:
            return None
        for fmt in ('%Y-%m-%d %H:%M:%S', '%H:%M:%S'):
            try:
                tm = time.strptime(t, fmt)
            except ValueError:
                continue
            if fmt == '%H:%M:%S':
                lt = time.localtime()
                tm = time.struct_time((lt.tm_year, lt.tm_mon, lt.tm_mday) + tm[3:6] + lt[6:])
            return time.mktime(tm)
        return None

    # -- stopping WAITS
    def stop(self, node, con, packs=None):
        """There is no shutdown command in WAITS 6.17 (only a "Why Reload the
        System?" checklist): log out the CTY's job (after ^C^C, which also
        leaves a program such as T), wait until the packs have not been
        written for 10 s, then leave the simulator."""
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(80).rstrip()):
            con.send('\025q\r')
            return True, 'was at sim>; simulator left'
        txt = con.text(since=0)
        notes = []
        if 'DDT STARTS AT' in txt:
            con.send(b'\003', 0)
            time.sleep(1)
            con.send(b'\003', 0)
            con.quiet(2, 10)
            m = con.mark()
            con.send('KJOB\r', 0.1)
            r = con.wait(r'LOGGED OFF|LOGIN|\?|\n\.', 60, since=m)
            if r and 'LOGGED OFF' in r.group(0):
                notes.append('CTY job logged out')
            con.quiet(3, 30)
        else:
            notes.append('WAITS was not up')
        d = packs or self.media(node)
        quiet = self._disks_quiet(d, 10, 120)
        notes.append('packs quiet for 10 s' if quiet else 'packs still written after 120 s')
        if not con.simh_prompt(self.wru):
            return False, '; '.join(notes) + '; no sim> prompt'
        con.send('q\r')
        return True, '; '.join(notes) + '; simulator left'

    def _disks_quiet(self, d, secs, timeout):
        def mt():
            return tuple(os.stat(os.path.join(d, f)).st_mtime_ns for f in PACKS if os.path.exists(os.path.join(d, f)))
        end = time.time() + timeout
        last, t = mt(), time.time()
        while time.time() < end:
            time.sleep(1)
            now = mt()
            if now != last:
                last, t = now, time.time()
            elif time.time() - t >= secs:
                return True
        return False
