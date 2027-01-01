"""The TENEX cage: the systems of tenex-zoo (github.com/aap/tenex-zoo), driven
from outside through the environment its run.sh takes (patches/tenex-zoo.diff:
DCPORT, IMPLINK, HOSTS, PDP10KA).  A host entry names the system by its
directory there: "system": "system-c" | "sri-ai" | "sumex".

The packs live in the tenex-zoo checkout (run/ext/tenex-zoo/SYSTEM/media); the
host table is on the packs (installed from the userland tape), so a changed
table needs `arpa install NODE`."""
import os
import re
import subprocess
import time

from arpazoo import CageBase, sha, keep_table, mark_image


class Cage(CageBase):
    sources = ('ka10-simh', 'tenex-zoo')
    tables = ('tenex',)
    wru = b'\034'

    def telnet_return(self, node):
        # TENEX hands a program in display (binary) mode the LF of a CR LF as
        # a character of its own (EMACS: an extra Linefeed command); CR NUL it
        # hands over as CR and a NUL.  The EXEC takes both.  arpa test telnet-return.
        return 'crnul'

    def zoo(self):
        return os.path.join(self.net.ext, 'tenex-zoo')

    def sim(self, node):
        return os.path.join(self.net.ext, 'ka10-simh', 'BIN',
                            'pdp10-ki' if node.get('system') == 'sumex' else 'pdp10-ka')

    def workdir(self, node):
        return os.path.join(self.zoo(), node.get('system'))

    def env(self, node):
        e = super().env(node)
        e.update({'PDP10KA': self.sim(node), 'PDP10KI': self.sim(node),
                  'DCPORT': node.port('tty'), 'IMPLINK': e['ARPA_IMPLINK'],
                  'HOSTS': e['ARPA_HOSTS_TENEX']})
        # System C is installed with the stuffed userland (tenex-zoo
        # userland/stuffed: run.sh install STUFFED=1; it needs the
        # simulator's patch 0008), unless settings.tenex.stuffed is false.
        # run.sh reads it only when it installs.
        if self.wants_stuffed(node):
            e['STUFFED'] = '1'
        return e

    def wants_stuffed(self, node):
        """System C with the stuffed userland: the default; settings.tenex.stuffed
        false gives the plain one.  (SRI-AI, TENEX 1.33: tenex-zoo has no
        stuffed install for it; SUMEX is not networked.)"""
        return node.get('system') == 'system-c' and self.net.setting('tenex', 'stuffed', True) is not False

    def has_stuffed(self, node):
        """The installed packs have the stuffed userland (run.sh install
        writes media/installed-stuffed; an image carries it)."""
        return os.path.exists(os.path.join(self.media(node), 'installed-stuffed'))

    def install_notes(self, node):
        if node.get('system') != 'system-c' or not self.installed(node):
            return []
        want, have = self.wants_stuffed(node), self.has_stuffed(node)
        if want and not have:
            return ['installed with the plain userland; the stuffed one (EMACS, TENEX BASIC, ...) is '
                    'System C\'s default now: arpa images fetch --force %s (ready disks) or arpa install %s '
                    '(what is on the packs now is lost); settings.tenex.stuffed false keeps the plain one '
                    'and ends this note' % (node.id, node.id)]
        if have and not want:
            return ['installed with the stuffed userland, settings.tenex.stuffed is false: '
                    'arpa install %s for the plain one' % node.id]
        return []

    def build(self, verbose=False):
        z = self.zoo()
        e = dict(os.environ, PDP10KA=os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ka'),
                 PDP10KI=os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-ki'),
                 H316=os.path.join(self.net.ext, 'open-simh', 'BIN', 'h316'),
                 GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='protocol.file.allow', GIT_CONFIG_VALUE_0='always')
        # local mirrors of tenex-zoo's submodules (settings.tenex.submodule-mirrors)
        mirrors = self.net.setting('tenex', 'submodule-mirrors') or {}
        # copies of submodules that arpa deploy put here (no .git): the
        # checkout takes their place
        import shutil
        for sub in ('tenex', 'imsss', 'build-tenex', 'tools'):
            p = os.path.join(z, 'ext', sub)
            if os.path.isdir(p) and not os.path.exists(os.path.join(p, '.git')):
                shutil.rmtree(p)
        for sub, url in mirrors.items():
            subprocess.run(['git', 'submodule', 'init', 'ext/' + sub], cwd=z, capture_output=True)
            subprocess.run(['git', 'config', 'submodule.ext/%s.url' % sub, url], cwd=z)
        r = subprocess.run(['./setup.sh'], cwd=z, env=e, capture_output=not verbose, text=True)
        if r.returncode:
            print((r.stdout or '') + (r.stderr or ''))
        # images.sh (pack/unpack of installed packs, for tenex-zoo by itself) is not in tenex-zoo yet;
        # arpa images packs and fetches per node (image_pack, image_install below)
        src = os.path.join(self.path, 'images.sh')
        if not os.path.exists(os.path.join(z, 'images.sh')) and os.path.exists(src):
            subprocess.run(['cp', src, os.path.join(z, 'images.sh')])
        return r.returncode == 0

    # arpa deploy: the simulators, and tenex-zoo without the sources of the
    # monitors (ext/tenex: only for rebuilding them) and without the disks
    # (state_files: those of the node that goes there)
    # (state_files: those of the node that goes there); of build-tenex and
    # the IMSSS tape only what the tapes are made of (mkmedia.sh, mktape.sh)
    deploy_exclude = ('/ext/tenex-zoo/ext/tenex/', '/ext/tenex-zoo/ext/ka10-simh/', '/ext/tenex-zoo/ext/open-simh/',
                      '/ext/tenex-zoo/*/media/', '.git', '/ext/tenex-zoo/ext/build-tenex/media/',
                      '/ext/tenex-zoo/ext/build-tenex/t20v3/', '/ext/tenex-zoo/ext/imsss/*.tap',
                      '/ext/tenex-zoo/ext/imsss/*.jpg')

    def deploy_files(self):
        b = os.path.join(self.net.ext, 'ka10-simh', 'BIN')
        return [os.path.join(b, 'pdp10-ka'), os.path.join(b, 'pdp10-ki'), self.zoo()]

    def state_files(self, node):
        return [self.media(node), os.path.join(node.home, 'installed-hosts')]

    def submodule_sources(self):
        return {s: os.path.join(self.zoo(), 'ext', s) for s in ('tenex', 'imsss', 'build-tenex', 'tools')}

    def media(self, node):
        return os.path.join(self.workdir(node), 'media')

    def installed(self, node):
        last = {'system-c': 'pack4.3330', 'sri-ai': 'pack7.rp02', 'sumex': 'pack6.rp03'}[node.get('system')]
        p = os.path.join(self.media(node), last)
        return os.path.exists(p) and os.path.getsize(p) > 0 and \
            os.path.exists(os.path.join(self.media(node), 'installed-mon'))

    def command(self, node):
        self.seed_here(node)
        return 'exec ./run.sh net'

    def seed_here(self, node):
        """media/installed-mon names the monitor the packs were installed
        from by its absolute path; packs that arpa deploy copied from a
        machine with another runtime name the seed there, which run.sh does not
        find here: the same seed of this checkout then."""
        p = os.path.join(self.media(node), 'installed-mon')
        try:
            mon = open(p).read().strip()
        except OSError:
            return
        here = self.seed(node)
        if mon and not os.path.isdir(mon) and os.path.isdir(here) and \
                mon.rstrip('/').endswith(os.path.join('ext', 'tenex-zoo', 'seed', os.path.basename(here))):
            open(p, 'w').write(here + '\n')

    def install_command(self, node):
        return 'exec ./run.sh install'

    def install(self, node):
        from arpazoo import start_node, Console, stop_node, Proc
        if node.get('system') == 'sumex':
            print('%s: sumex is not networked here; install it in tenex-zoo (sumex/run.sh install)' % node)
            return False
        ok, msg = start_node(self.net, node, mode='install')
        print('%s: %s' % (node, msg))
        if not ok:
            return False
        con = Console(self.net, node)
        # run.sh install ends at ! as OPERATOR, after DAYTIME
        m = con.wait(r'!DAYTIME\r?\n[^\n]*\d\d:\d\d:\d\d[^\n]*\n!', 600, since=0)
        if not m:
            print('%s: install did not reach its end (console: arpa console %s)' % (node, node.id))
            return False
        ok, msg = stop_node(self.net, node)
        print('%s: %s' % (node, msg))
        if ok:
            open(os.path.join(node.dir, 'installed-hosts'), 'w').write(
                (sha(self.env(node)['HOSTS']) or '') + '\n')
            keep_table(node, self.env(node)['HOSTS'])
        return bool(ok)

    def oplogs(self, node):
        return [('oplog', os.path.join(self.workdir(node), 'line0.log'))]

    def tty(self, node):
        return node.port('tty')

    # -- judging the state from the console and the operator's log
    def status(self, node, con):
        txt = con.text(since=0)
        op = ''
        try:
            op = open(os.path.join(self.workdir(node), 'line0.log'), 'rb').read().decode('latin-1')
        except OSError:
            pass
        ev, st, netst = [], 'starting', None
        if 'TENEX IN OPERATION' in txt or 'SYSJOB STARTED' in op or 'TENEX IN OPERATION' in op:
            st = 'up'
            ev.append('"TENEX IN OPERATION"')
        if 'HALT TENEX' in txt:
            st = 'halted'
            ev.append('"HALT TENEX" on the console')
        tail = con.tail(80).rstrip()
        if re.search(r'sim> ?(\^[@-_])*$', tail):
            st = 'halted' if st == 'halted' else 'stopped'
            ev.append('at sim>')
        # (another job's line may come into the middle of it: "NETWORK ON, IMP O" "RUN <SUBSYS>MAILER"
        # "N 200130 ..." after a restart)
        m = list(re.finditer(r'NETWORK (ON|OFF), IMP O(N|FF|[^\n]*\n(N|FF))', op))
        if m:
            last = m[-1]
            imp = last.group(3) or last.group(2)
            netst = 'on' if last.group(1) == 'ON' and imp == 'N' else 'off'
            ev.append('oplog: "NETWORK %s, IMP O%s"' % (last.group(1), imp))
        elif st == 'up':
            netst = 'off'
            ev.append('no NETWORK ON yet')
        if st == 'stopped':
            st = 'halted'
        h = sha(self.env(node)['HOSTS'])
        try:
            if open(os.path.join(node.dir, 'installed-hosts')).read().strip() != h:
                ev.append('host table changed since the install: arpa install %s' % node.id)
        except OSError:
            pass
        return {'state': st, 'net': netst, 'evidence': ev}

    def operator(self, node, con):
        """Bring the console to an enabled OPERATOR's "!" (from the EXEC, a
        running program, or a job of somebody else); (ok, message)."""
        def at(rx, n=120):
            return re.search(rx, con.tail(n).rstrip(' \n'))
        if not at(r'\n!$'):
            got = False
            for i in range(4):
                m = con.mark()
                con.send(b'\003', 0)
                if con.wait(r'@$', 6, since=m) or at(r'@$'):
                    got = True
                    break
                con.quiet(2, 8)
                if at(r'@$'):
                    got = True
                    break
            if not got:
                return False, 'no EXEC prompt after control-C (the console: arpa console %s)' % node.id
            con.quiet(1.5, 6)
            m = con.mark()
            con.send('LOGIN OPERATOR OPERATOR 1\r')
            # (a login can take half a minute: SRI-AI after its net had been cut)
            r = con.wait(r'JOB \d+ ON TTY|\?|ALREADY|NOT|INCORRECT', 60, since=m)
            if not r or 'JOB' not in r.group(0):
                # logged in already (as somebody): log out, then in again
                con.quiet(1.5, 6)
                m = con.mark()
                con.send('LOGOUT\r')
                con.wait(r'KILLED JOB|USED', 20, since=m)
                con.quiet(2, 10)
                m = con.mark()
                con.send(b'\003', 0)
                if not con.wait(r'@$', 10, since=m):
                    con.quiet(2, 6)
                m = con.mark()
                con.send('LOGIN OPERATOR OPERATOR 1\r')
                if not con.wait(r'JOB \d+ ON TTY', 60, since=m):
                    return False, 'could not log in as OPERATOR'
            con.quiet(1.5, 8)
            m = con.mark()
            con.send('ENABLE OPERATOR\r')
            if not con.wait(r'\n!$', 10, since=m) and not at(r'!$'):
                return False, 'ENABLE OPERATOR gave no !'
        return True, 'at ! as OPERATOR'

    # -- the host table in place (arpa hosts NODE): a DUMPER tape with the
    # generated table, loaded and renamed as the install does it
    # (userland/install.do); the monitor reads it at its next start
    def hosts_tape(self, node):
        z = self.zoo()
        tools = os.path.join(z, 'ext', 'tools')
        w = os.path.join(node.dir, 'hosts-tape')
        subprocess.run(['rm', '-rf', w])
        os.makedirs(os.path.join(w, 'system'))
        import shutil
        shutil.copy(self.env(node)['HOSTS'], os.path.join(w, 'system', 'HOSTS.TXT'))
        r = subprocess.run([os.path.join(tools, 'mini-dumper'), '-c0f', '../hosts.dmp', 'system/HOSTS.TXT'],
                           cwd=w, capture_output=True, text=True)
        if r.returncode:
            return None, 'mini-dumper: %s' % (r.stderr or r.stdout).strip()
        tap = os.path.join(node.dir, 'hosts.tap')
        with open(tap, 'wb') as f:
            r = subprocess.run([os.path.join(tools, 'cat36'), '-Wtape', '-Xtape7', os.path.join(node.dir, 'hosts.dmp')],
                               stdout=f, stdin=subprocess.DEVNULL)
        if r.returncode:
            return None, 'cat36 failed'
        return tap, None

    def update_hosts(self, node, con):
        """With the system up: load the generated host table into
        <SYSTEM>HOST-NAME/DESCRIPTOR-FILE.TXT (a new version) from a magtape;
        (ok, message).  The caller restarts the system."""
        tap, why = self.hosts_tape(node)
        if not tap:
            return False, why
        ok, msg = self.operator(node, con)
        if not ok:
            return False, msg
        con.quiet(1, 5)
        if not con.simh_prompt(self.wru):
            return False, 'no sim> prompt'
        m = con.mark()
        con.send('attach -r mta0 %s\r' % tap)
        con.wait(r'sim> ', 5, since=m)
        con.send('c\r')
        con.quiet(1, 5)
        steps = [('DUMPER\r', r'DUMP, LOAD, CHECK, OR SINGLE\?'), ('L', r'SPECIFIC USERS\?'),
                 ('N', r'INTO SAME DIRECTORY\(S\)\?'), ('Y', r'TYPE MAG TAPE UNIT NUMBER:'),
                 ('0', r'TYPE N IF NO MORE:'), ('N', r'\n!$'),
                 ('RENAME <SYSTEM>HOSTS.TXT <SYSTEM>HOST-NAME\026/DESCRIPTOR-FILE.TXT\r', r'DESCRIPTOR-FILE.TXT \['),
                 ('\r', r'\n!$')]
        for keys, rx in steps:
            m = con.mark()
            con.send(keys)
            if not con.wait(rx, 60, since=m):
                return False, 'no %r after %r (arpa console %s)' % (rx, keys, node.id)
            con.quiet(1, 5)
        m = con.mark()
        con.send('LOGOUT\r')
        con.wait(r'KILLED JOB|USED', 20, since=m)
        con.quiet(1, 5)
        if con.simh_prompt(self.wru):
            con.send('detach mta0\r')
            con.quiet(1, 3)
            con.send('c\r')
        open(os.path.join(node.dir, 'installed-hosts'), 'w').write((sha(self.env(node)['HOSTS']) or '') + '\n')
        keep_table(node, self.env(node)['HOSTS'])
        return True, 'host table loaded into <SYSTEM>HOST-NAME/DESCRIPTOR-FILE.TXT'

    # -- halting TENEX properly from whatever the console is doing
    def stop(self, node, con):
        def at(rx, n=120):
            return re.search(rx, con.tail(n).rstrip(' \n'))
        def quit_simh(why):
            if not con.simh_prompt(self.wru):
                return False, why + '; no sim> prompt'
            con.send('q\r')
            return True, why
        if at(r'sim> ?(\^[@-_])*$'):
            con.send('\025q\r')
            return True, 'was at sim>; simulator left'
        if 'HALT TENEX' in con.text(since=0) and at(r'\n\.$'):
            return quit_simh('TENEX was halted')
        ok, msg = self.operator(node, con)
        if not ok:
            return False, msg
        con.quiet(1, 5)
        m = con.mark()
        con.send('QUIT\r')
        if not con.wait(r'QUIT\r?\n[\r\177]*\.', 15, since=m):
            return False, 'QUIT gave no mini-exec prompt'
        time.sleep(1)
        m = con.mark()
        con.send('H.', 0.3)
        if not con.wait(r'HALT TENEX\.', 20, since=m):
            return False, 'no HALT TENEX'
        con.wait(r'\n\.\s*$', 40, since=m)
        con.quiet(2, 20)
        return quit_simh('HALT TENEX')

    # -- ready-to-run images (arpa images, lib/arpaimages.py): the packs of
    # a system installed from tenex-zoo's seed, with the host table that is on
    # them; the boot tape is made again at the first start (run.sh)
    image_kind = 'disk'
    image_publish = True
    image_why = 'TENEX from tenex-zoo\'s seeds (public)'
    image_requires = 'arpa build (ka10-simh, the tenex-zoo checkout, into whose SYSTEM/media the packs go)'
    PACKS = {'system-c': 'pack%d.3330', 'sri-ai': 'pack%d.rp02', 'sumex': 'pack%d.rp03'}

    def seed(self, node):
        return os.path.join(self.zoo(), 'seed', node.get('system'))

    def image_pack(self, node, work):
        from arpaimages import ImageError
        m = self.media(node)
        try:
            mon = open(os.path.join(m, 'installed-mon')).read().strip()
        except OSError:
            mon = ''
        if os.path.realpath(mon) != os.path.realpath(self.seed(node)):
            raise ImageError('installed from %s, not from the seed %s: only a seed install is packed' % (
                mon or '?', self.seed(node)))
        files = sorted(f for f in os.listdir(m) if f.startswith(('pack', 'drum')) or f == 'tenex-end')
        members = [('media/' + f, os.path.join(m, f)) for f in files]
        t = os.path.join(node.home, 'installed-hosts.txt')
        if not os.path.exists(t):
            raise ImageError('no %s (the host table on the packs): install it again' % t)
        members.append(('node/installed-hosts.txt', t))
        if os.path.exists(os.path.join(m, 'installed-stuffed')):
            # the mark that the stuffed userland is on the packs (status, a repack)
            members.append(('media/installed-stuffed', os.path.join(m, 'installed-stuffed')))
        r = subprocess.run(['git', 'rev-parse', '--short=12', 'HEAD'], cwd=self.zoo(), capture_output=True, text=True)
        built = {'tenex-zoo': r.stdout.strip() + ' + patches/tenex-zoo.diff',
                 'monitor': 'seed/%s' % node.get('system'),
                 'host_table_sha256': sha(t)}
        meta = {'built_from': built}
        if os.path.exists(os.path.join(m, 'installed-stuffed')):
            built['userland'] = 'stuffed (userland/stuffed/MANIFEST, seed/userland-stuffed)'
            meta['note'] = 'stuffed userland: System C with 47 more programs built from source on it ' \
                           '(EMACS, TENEX BASIC, TECO 1.30, RUNOFF 10, ...: <DOC>STUFFED.INDEX)'
        return members, meta

    def image_needs(self, node):
        if not os.path.isdir(os.path.join(self.zoo(), '.git')) or not os.path.isdir(self.seed(node)):
            return 'the tenex-zoo checkout is not there: arpa build first'
        return None

    def image_install(self, node, stage, entry):
        sm = os.path.join(stage, 'media')
        packs = sorted(f for f in os.listdir(sm))
        last = self.PACKS[node.get('system')] % (4 if node.get('system') == 'system-c' else 7 if
                                                   node.get('system') == 'sri-ai' else 6)
        if last not in packs:
            return False, 'the image has no %s: not one of %s' % (last, node.get('system'))
        m = self.media(node)
        os.makedirs(m, exist_ok=True)
        # the old packs go first: a half-replaced set must not look installed
        for f in ('installed-mon', 'boot-mon', 'installed-stuffed'):
            if os.path.exists(os.path.join(m, f)):
                os.unlink(os.path.join(m, f))
        for f in os.listdir(m):
            if f.startswith(('pack', 'drum')) or f == 'tenex-end':
                os.unlink(os.path.join(m, f))
        for f in packs:
            os.replace(os.path.join(sm, f), os.path.join(m, f))
        t = os.path.join(stage, 'node', 'installed-hosts.txt')
        os.makedirs(node.home, exist_ok=True)
        if os.path.exists(t):
            os.replace(t, os.path.join(node.home, 'installed-hosts.txt'))
            open(os.path.join(node.home, 'installed-hosts'), 'w').write(
                (sha(os.path.join(node.home, 'installed-hosts.txt')) or '') + '\n')
        mark_image(node, entry)
        # the packs hold the seed's monitor; the boot tape is made again (run.sh: boot-mon)
        open(os.path.join(m, 'installed-mon'), 'w').write(self.seed(node) + '\n')
        stale = ''
        if sha(self.env(node)['HOSTS']) != sha(os.path.join(node.home, 'installed-hosts.txt')):
            stale = '; its host table differs from this network\'s: arpa up %s, then arpa hosts %s' % (
                node.id, node.id)
        n = len([f for f in packs if f != 'installed-stuffed'])
        return True, '%d files (packs%s) in %s%s' % (n, ', stuffed userland' if 'installed-stuffed' in packs else '',
                                                     m, stale)

