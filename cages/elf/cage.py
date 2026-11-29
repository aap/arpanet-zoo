"""The ELF cage: ELF-I (ISI VOICE configuration, 1974) assembled from the
SAIL copies in github.com/pdp11/elf-operating-system with Rhialto's macro11 and
our linker (tools/link11.py), run on Open SIMH's pdp11 with the II device (the
ISI/ANTS IMP interface, patches/pdp11-ii.patch).  Findings 27 tells the story.

ELF's host table is in its source (elftbl.m11): `arpa install elf` assembles
it with the table arpa gen made (run/gen/elftbl-hosts.m11).  The console is
ELF's terminal; NUL (control-@) is ELF's escape from a connection back to
its `#`; ELF sends a bare CR at the end of a line, which TENEX takes only
with the next character: type control-J after RETURN."""
import os
import re
import shutil
import subprocess

from arpazoo import CageBase, sha

# module <- the SAIL file chosen (findings/27 section 1.3 says why)
SOURCES = """voimac voimac.m11[tmp,tvr]114
elfdis elfdis.o11[tmp,tvr]119
elfdm1 elfdm1.o11[tmp,tvr]119
elfdm2 elfdm2.o11[tmp,tvr]119
voiclk voiclk.o11[tmp,tvr]114
elfftp elfftp.o11[tmp,tvr]119
elflp  elflp.o11[tmp,tvr]119
elfmdv elfmdv.o11[tmp,tvr]119
elfnio elfnio.o11[tmp,tvr]114
elfncp elfncp.o11[tmp,tvr]118
elfnp0 elfnp0.o11[tmp,tvr]119
elfnp1 elfnp1.o11[tmp,tvr]119
elfnp2 elfnp2.o11[tmp,tvr]118
elfsa  elfsa.o11[tmp,tvr]119
elftbl elftbl.o11[tmp,tvr]119
elftc  elftc.o11[tmp,tvr]114
elfwd  elfwd.o11[tmp,tvr]119
voiioc voiioc.o11[tmp,tvr]114
elfrk  elfrk.o11[tmp,tvr]119"""
OBJS = ('voidis:elfdis voidm1:elfdm1 voidm2:elfdm2 voiclk:voiclk voiftp:elfftp voilp:elflp '
        'voimdv:elfmdv voinio:elfnio voincp:elfncp voinp0:elfnp0 voinp1:elfnp1 voinp2:elfnp2 '
        'voisa:elfsa voitbl:elftbl voitc:elftc voiwd:elfwd voiioc:voiioc').split()


class Cage(CageBase):
    sources = ('open-simh', 'macro11', 'elf-operating-system')
    tables = ('elf',)
    wru = b'\005'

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
        return os.path.join(node.dir, 'build', 'olf.lda')

    def installed(self, node):
        return os.path.exists(self.lda(node))

    def install(self, node):
        """Assemble and link ELF with the network's host table."""
        if not self.build():
            return False
        files = os.path.join(self.net.ext, 'elf-operating-system', 'files')
        tools = os.path.join(self.path, 'tools')
        src, b = os.path.join(node.dir, 'src'), os.path.join(node.dir, 'build')
        for x in (src, b):
            shutil.rmtree(x, ignore_errors=True)
        os.makedirs(os.path.join(node.dir, 'src.pristine'), exist_ok=True)
        os.makedirs(src)
        os.makedirs(b)
        for l in SOURCES.splitlines():
            mod, f = l.split()
            subprocess.run(['python3', os.path.join(tools, 'sailtext.py'), os.path.join(files, f),
                            os.path.join(node.dir, 'src.pristine', mod + '.m11')], check=True)
            shutil.copy(os.path.join(node.dir, 'src.pristine', mod + '.m11'), src)
        r = subprocess.run(['patch', '-s', '-p0', '-i', os.path.join(self.path, 'elf-src.diff')],
                           cwd=node.dir, capture_output=True, text=True)
        if r.returncode:
            print('elf-src.diff: ' + r.stdout + r.stderr)
            return False
        # the host table: the generated entries in place of the historical ones
        p = os.path.join(src, 'elftbl.m11')
        t = open(p, encoding='latin-1').read()
        gen = open(self.env(node)['ARPA_HOSTS_ELF'], encoding='latin-1').read()
        i = t.index('HEL = .-$HLIST-4')
        i = t.index('\n', t.index('.NLIST', i)) + 1
        j = t.index('\n', t.index('H39\t= -2')) + 1
        t = t[:i] + gen + t[j:]
        open(p, 'w', encoding='latin-1').write(t)
        msgs = 0
        def asm(o, *fs):
            nonlocal msgs
            r = subprocess.run([self.macro11(), '-rt11', '-e', 'LC', '-o', os.path.join(b, o + '.obj'),
                                '-l', os.path.join(b, o + '.lst')] + list(fs), cwd=src,
                               capture_output=True, text=True)
            err = (r.stdout + r.stderr).strip()
            if err:
                msgs += len(err.splitlines())
                print('%s: %s' % (o, err[:400]))
        for pr in OBJS:
            o, m = pr.split(':')
            asm(o, 'voimac.m11', m + '.m11')
        asm('voirk', 'elfrk.m11')
        objs = [os.path.join(b, pr.split(':')[0] + '.obj') for pr in OBJS] + [os.path.join(b, 'voirk.obj')]
        r = subprocess.run(['python3', os.path.join(tools, 'link11.py'), '-b', '4000', '-o', 'olf.lda',
                            '-m', 'olf.map'] + objs, cwd=b, capture_output=True, text=True)
        print('%s: assembled, %d messages; link: %s' % (node, msgs, (r.stdout + r.stderr).strip()[-200:]))
        if r.returncode or not os.path.exists(self.lda(node)):
            return False
        open(os.path.join(node.dir, 'installed-hosts'), 'w').write(sha(self.env(node)['ARPA_HOSTS_ELF']) + '\n')
        return True

    def command(self, node):
        ini = ['; ELF-I, ISI VOICE configuration, IMP %d host %d (%s octal); written by the elf cage'
               % (node.imp, node.index, node.octal),
               'set cpu 11/45', 'set cpu 64k', 'set pclk enabled', 'set dli enabled', 'set dli lines=2',
               'set ii enabled',
               'set remote telnet=%d' % node.port('console'),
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
        if re.search(r'sim> ?$', con.tail(60).rstrip()):
            st = 'halted'
            ev.append('at sim>')
        a = self.ask(node, 'examine ii imprdy')
        if a is not None:
            m = re.search(r'IMPRDY:\s*(\d+)', a)
            if m:
                netst = 'on' if m.group(1) != '0' else 'off'
                ev.append('II IMPRDY %s (IMP ready line)' % m.group(1))
        try:
            if open(os.path.join(node.dir, 'installed-hosts')).read().strip() != sha(self.env(node)['ARPA_HOSTS_ELF']):
                ev.append('host table changed since the build: arpa install %s' % node.id)
        except OSError:
            pass
        return {'state': st, 'net': netst, 'evidence': ev}

    def ask(self, node, cmd):
        import socket, time
        try:
            s = socket.create_connection(('127.0.0.1', node.port('console')), timeout=2)
        except OSError:
            return None
        s.settimeout(0.4)
        buf = b''
        end = time.time() + 2
        while time.time() < end and b'Running...' not in buf:
            try:
                buf += s.recv(4096)
            except socket.timeout:
                pass
        buf = b''
        s.sendall(cmd.encode() + b'\r')
        end = time.time() + 2
        while time.time() < end and b'\nsim> ' not in buf.split(cmd.encode(), 1)[-1]:
            try:
                d = s.recv(4096)
                if not d:
                    break
                buf += d
            except socket.timeout:
                pass
        s.close()
        return buf.decode('latin-1')

    def stop(self, node, con):
        if not con.simh_prompt(self.wru):
            return False, 'no sim> prompt after control-E'
        con.send('q\r')
        return True, 'simulator left (ELF keeps nothing on disk here)'
