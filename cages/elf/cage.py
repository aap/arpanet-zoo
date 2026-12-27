"""The ELF cage: ELF-I (ISI VOICE configuration, 1974) assembled from the
SAIL copies in github.com/pdp11/elf-operating-system with Rhialto's macro11 and
our linker (tools/link11.py), run on Open SIMH's pdp11 with the II device (the
ISI/ANTS IMP interface, patches/pdp11-ii.patch).  Findings 27 tells the story.

ELF's host table is in its source (elftbl.m11): `arpa install elf` assembles
it with the table arpa gen made (run/gen/elftbl-hosts.m11).  The console is
ELF's terminal; NUL (control-@) is ELF's escape from a connection back to
its `#`.  RETURN ends a line: while connected, ELF follows the CR with an
LF, the old TELNET protocol's end of line (elf-src.diff, edit 3).  README.md
in this directory has the rest."""
import os
import re
import shutil
import subprocess

from arpazoo import CageBase, sha, imp_view, keep_table

class Cage(CageBase):
    sources = ('open-simh', 'macro11', 'elf-operating-system')
    tables = ('elf',)
    wru = b'\005'
    # images (arpa images): the prebuilt ELF is in the repository (seed/,
    # built by build.sh with the default network's table): fetch copies it
    image_kind = 'seed'
    image_why = 'its prebuilt image is in the repository (cages/elf/seed); arpa install elf assembles it anew'

    def seed(self):
        return os.path.join(self.path, 'seed')

    def image_seed(self, node):
        """seed/elf.lda (and .map, .sym) as the node's build; its host table
        is seed/elftbl-hosts.m11, which arpa status compares as after an install."""
        b = os.path.join(node.dir, 'build')
        shutil.rmtree(b, ignore_errors=True)
        os.makedirs(b)
        for f in ('elf.lda', 'elf.map', 'elf.sym', 'MANIFEST'):
            shutil.copy(os.path.join(self.seed(), f), os.path.join(b, f))
        t = os.path.join(self.seed(), 'elftbl-hosts.m11')
        open(os.path.join(node.dir, 'installed-hosts'), 'w').write(sha(t) + '\n')
        keep_table(node, t)
        if os.path.exists(os.path.join(node.dir, 'installed-image')):
            os.unlink(os.path.join(node.dir, 'installed-image'))
        same = sha(t) == sha(self.env(node)['ARPA_HOSTS_ELF'])
        return True, 'installed from the repository\'s seed (cages/elf/seed)%s' % (
            '' if same else '; its host table is not this network\'s: arpa install elf (seconds) assembles '
            'one with it')

    def not_installed(self, node):
        return 'arpa images fetch elf (the prebuilt seed, at once) or arpa install elf (assembled, seconds)'

    def image_origin(self, node):
        try:
            if open(os.path.join(node.dir, 'build', 'elf.lda'), 'rb').read() == \
                    open(os.path.join(self.seed(), 'elf.lda'), 'rb').read():
                return 'the seed\'s'
        except OSError:
            pass
        return ''

    def pdp11(self):
        return os.path.join(self.net.ext, 'open-simh', 'BIN', 'pdp11')

    def macro11(self):
        return os.path.join(self.net.ext, 'macro11', 'macro11')

    def build(self, verbose=False):
        d = os.path.join(self.net.ext, 'macro11')
        if not os.access(self.macro11(), os.X_OK):
            r = subprocess.run(['make', 'macro11'], cwd=d, capture_output=True, text=True)
            if r.returncode:
                print(r.stdout + r.stderr)
                return False
        return True

    def lda(self, node):
        return os.path.join(node.dir, 'build', 'elf.lda')

    def installed(self, node):
        return os.path.exists(self.lda(node))

    def install(self, node):
        """Assemble and link ELF with the network's host table: build.sh, the
        same script that builds it without arpa (README.md)."""
        if not self.build():
            return False
        for x in ('src', 'src.pristine'):       # where earlier versions of this cage built
            shutil.rmtree(os.path.join(node.dir, x), ignore_errors=True)
        b = os.path.join(node.dir, 'build')
        shutil.rmtree(b, ignore_errors=True)
        table = self.env(node)['ARPA_HOSTS_ELF']
        r = subprocess.run(['sh', os.path.join(self.path, 'build.sh'),
                            '-s', os.path.join(self.net.ext, 'elf-operating-system'),
                            '-a', self.macro11(), '-t', table, '-o', b],
                           capture_output=True, text=True)
        print('%s: %s' % (node, (r.stdout + r.stderr).strip()[-400:]))
        if r.returncode or not os.path.exists(self.lda(node)):
            return False
        open(os.path.join(node.dir, 'installed-hosts'), 'w').write(sha(table) + '\n')
        keep_table(node, table)
        return True

    def command(self, node):
        ini = ['; ELF-I, ISI VOICE configuration, IMP %d host %d (%s octal); written by the elf cage'
               % (node.imp, node.index, node.octal),
               'set cpu 11/45', 'set cpu 64k',
               # ELF's idle process is a WAIT loop ($DUMMY in elfdis): with idle
               # detection simh sleeps there instead of burning a core
               'set cpu idle', 'set pclk enabled', 'set dli enabled', 'set dli lines=2',
               'set ii enabled',
               'attach ii %s' % self.env(node)['ARPA_IMPLINK'],
               'load %s' % self.lda(node), 'go']
        open(os.path.join(node.dir, 'elf.ini'), 'w').write('\n'.join(ini) + '\n')
        return 'exec %s elf.ini' % self.pdp11()

    def after_start(self, node, con):
        # the first character only wakes the logger, which then types the herald
        import time
        time.sleep(4)
        con.send('\r', 0)

    def status(self, node, con):
        txt = con.text(since=0)
        ev, st, netst = [], 'starting', None
        if 'ISI VOICE ELF SYSTEM' in txt:
            st = 'up'
            ev.append('herald "ISI VOICE ELF SYSTEM"')
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(60).rstrip()):
            st = 'halted'
            ev.append('at sim>')
        # no simh remote console here (its single commands can repeat for
        # ever after a disconnect): the IMP's view of the host ready line
        r = imp_view(self.net, node)
        if r is not None:
            netst = 'on' if r else 'off'
        try:
            if open(os.path.join(node.dir, 'installed-hosts')).read().strip() != sha(self.env(node)['ARPA_HOSTS_ELF']):
                ev.append('host table changed since the build: arpa install %s' % node.id)
        except OSError:
            pass
        return {'state': st, 'net': netst, 'evidence': ev}

    def stop(self, node, con):
        if not con.simh_prompt(self.wru):
            return False, 'no sim> prompt after control-E'
        con.send('q\r')
        return True, 'simulator left (ELF keeps nothing on disk here)'
