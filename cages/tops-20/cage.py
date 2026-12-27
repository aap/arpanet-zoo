"""The TOPS-20 cage: TOPS-20AN Release 4 on the KL10 (pdp10-kl with the AN20).
The ready RP06 comes from a release (arpa images fetch utah-20: DEC's
TOPS-20AN V4 as `arpa install` leaves it, with BOOT's boot.exb), or is
installed from DEC's own tape, which the user supplies (settings."tops-20":
tape, mtboot, boot in a local overlay; never in the repository).  The scripts
(files/) are the TOPS-20 bring-up's prototype (findings/28), taking the ports,
the host table and the own address from the environment.  A node's working
directory is run/nodes/ID: files/ is copied there, the RP06 is media/ps.rp06."""
import os
import re
import shutil
import socket
import subprocess
import time

from arpazoo import CageBase, sha, die, keep_table, mark_image


class Cage(CageBase):
    sources = ('ka10-simh',)
    tables = ('tops20',)
    wru = b'\034'

    def files(self):
        return os.path.join(self.path, 'files')

    def sync(self, node):
        """files/ into the node's directory (media/ stays); the tapes as links."""
        d = node.dir
        os.makedirs(d, exist_ok=True)
        for root, dirs, fs in os.walk(self.files()):
            rel = os.path.relpath(root, self.files())
            os.makedirs(os.path.join(d, rel), exist_ok=True)
            for f in fs:
                shutil.copy2(os.path.join(root, f), os.path.join(d, rel, f))
        t = os.path.join(d, 'tapes')
        os.makedirs(t, exist_ok=True)
        for key, name in (('tape', 'BB-5254D-BM.tap'), ('mtboot', 'mtboot.exb'), ('boot', 'boot.exb')):
            src = self.net.setting('tops-20', key)
            dst = os.path.join(t, name)
            if src and os.path.exists(src):
                if os.path.islink(dst) or os.path.exists(dst):
                    os.unlink(dst)
                os.symlink(src, dst)

    def env(self, node):
        e = super().env(node)
        e.update({'SIM': os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-kl'),
                  'TAPES': os.path.join(node.dir, 'tapes'), 'TTYPORT': node.port('tty'),
                  'ANLINK': e['ARPA_IMPLINK'], 'HSTNAM': e['ARPA_HOSTS_TOPS20'],
                  'HOSTNUM': node.octal})
        return e

    def installed(self, node):
        return os.path.exists(os.path.join(node.dir, 'media', 'installed'))

    def command(self, node):
        self.sync(node)
        return 'exec ./run.sh net'

    def install_command(self, node):
        self.sync(node)
        return 'exec ./run.sh install'

    def install(self, node):
        from arpazoo import start_node, Console, Proc
        for key in ('tape', 'mtboot', 'boot'):
            p = self.net.setting('tops-20', key)
            if not p or not os.path.exists(p):
                print('%s: DEC file "%s" not configured or missing (%s): set settings."tops-20".%s '
                      'in network.local.json (cages/tops-20/files/tapes-README.md); or take the ready '
                      'disk: arpa images fetch %s' % (node, key, p, key, node.id))
                return False
        m = os.path.join(node.dir, 'media', 'installed')
        if os.path.exists(m):
            os.unlink(m)
        ok, msg = start_node(self.net, node, mode='install')
        print('%s: %s; DEC\'s install takes a few minutes' % (node, msg))
        end = time.time() + 1800
        while Proc(node).alive() and time.time() < end:
            time.sleep(5)
        if Proc(node).alive():
            print('%s: install still running after 30 minutes (arpa console %s)' % (node, node.id))
            return False
        ok = os.path.exists(m)
        if ok:
            open(os.path.join(node.dir, 'installed-hosts'), 'w').write(sha(self.env(node)['HSTNAM']) + '\n')
            keep_table(node, self.env(node)['HSTNAM'])
            self.net.tmux.kill_window(node.id)
        return ok

    def tty(self, node):
        return node.port('tty')

    def status(self, node, con):
        txt = con.text(since=0)
        ev, st, netst = [], 'starting', None
        if re.search(r'SYSTEM IN OPERATION|SYSJOB \S+ STARTED', txt):
            st = 'up'
            ev.append('"SYSJOB STARTED"/"SYSTEM IN OPERATION"')
        if 'Shutdown complete' in txt:
            st = 'halted'
            ev.append('"Shutdown complete"')
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(60).rstrip()):
            ev.append('at sim>')
            if st != 'up':
                st = 'halted'
        m = list(re.finditer(r'\[Network (on|off), IMP (on|off)', txt, re.I))
        if m:
            netst = 'on' if m[-1].group(1).lower() == 'on' and m[-1].group(2).lower() == 'on' else 'off'
            ev.append('console: "%s"' % m[-1].group(0)[1:])
        elif st == 'up':
            netst = 'off'
        try:
            if open(os.path.join(node.dir, 'installed-hosts')).read().strip() != sha(self.env(node)['HSTNAM']):
                ev.append('host table changed since the install: arpa hosts %s' % node.id)
        except OSError:
            pass
        return {'state': st, 'net': netst, 'evidence': ev}

    def shutdown_via_tty(self, node):
        """files/shutdown.py's way: OPERATOR on a terminal line, ENABLE, ^ECEASE."""
        r = subprocess.run(['python3', os.path.join(node.dir, 'shutdown.py'), str(node.port('tty'))],
                           capture_output=True, text=True, timeout=120)
        return r.stdout.strip() + r.stderr.strip()

    def stop(self, node, con):
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(60).rstrip()):
            con.send('\025quit\r')
            return True, 'was at sim>'
        m = con.mark()
        if 'Shutdown complete' not in con.text(since=0):
            try:
                said = self.shutdown_via_tty(node)
            except Exception as e:
                said = repr(e)
            if not con.wait(r'Shutdown complete', 120, since=m):
                return False, 'no "Shutdown complete" (shutdown.py: %s)' % said
        con.quiet(2, 10)
        if not con.simh_prompt(self.wru):
            return False, 'shut down, but no sim> prompt'
        con.send('quit\r')
        return True, 'Shutdown complete'

    # -- the host table into a running system (arpa hosts)
    def update_hosts(self, node, con):
        """With the system up: the generated table as a new generation of
        <SYSTEM>HSTNAM.TXT, typed in with COPY TTY: on a terminal line as
        OPERATOR (as the install does on the console); (ok, message).  The
        monitor reads it at its next start: the caller restarts it."""
        path = self.env(node)['HSTNAM']
        try:
            lines = open(path, encoding='latin-1').read().replace('\r', '').splitlines()
        except OSError as e:
            return False, 'no generated table: %s' % e
        try:
            s = socket.create_connection(('127.0.0.1', node.port('tty')), timeout=10)
        except OSError as e:
            return False, 'terminal line %s: %s' % (node.port('tty'), e)
        got = [b'']

        def say(text, rx, secs):
            if text:
                s.sendall(text.encode('latin-1'))
            end = time.time() + secs
            s.settimeout(0.5)
            while time.time() < end:
                if rx and re.search(rx, got[0].decode('latin-1')):
                    return True
                try:
                    d = s.recv(4096)
                    if not d:
                        break
                    got[0] += d
                except socket.timeout:
                    pass
            return not rx

        try:
            say('\r', None, 2)
            say('\003', r'@\s*$', 8)
            got[0] = b''
            if not say('LOGIN OPERATOR OPERATOR\r', r'Job \d+|\n@', 20):
                return False, 'no login as OPERATOR: %r' % got[0][-200:]
            say('ENABLE\r', r'\$\s*$', 10)
            got[0] = b''
            if not say('COPY TTY: PS:<SYSTEM>HSTNAM.TXT\r', r'=> .*HSTNAM\.TXT', 20):
                return False, 'no COPY TTY:: %r' % got[0][-200:]
            time.sleep(1)
            for l in lines:
                got[0] = b''
                # line by line, each echoed before the next (the input buffer is small)
                if not say(l + '\r', r'\n', 20):
                    return False, 'line %r not echoed' % l
            got[0] = b''
            if not say('\032', r'\n\$\s*$', 30):
                return False, 'no prompt after ^Z: %r' % got[0][-200:]
            say('LOGOUT\r', r'Killed|KILLED|Logged out|Used', 15)
        finally:
            s.close()
        open(os.path.join(node.dir, 'installed-hosts'), 'w').write(sha(path) + '\n')
        keep_table(node, path)
        return True, 'host table typed into <SYSTEM>HSTNAM.TXT (%d lines); read at the next start' % len(lines)

    # -- images (arpa images): the installed RP06 as `arpa install` leaves
    # it (DEC's TOPS-20AN V4, freely available: bitsavers), with BOOT's
    # boot.exb (DEC's front-end loader), so that a fetched system boots
    # without the tapes; the host table on it is the default network's
    image_kind = 'disk'
    image_publish = True
    image_why = 'DEC\'s TOPS-20AN V4 (tape BB-5254D-BM, as on bitsavers), installed by arpa install'
    image_instead = 'arpa install utah-20 with DEC\'s tapes, which you supply (cages/tops-20/files/tapes-README.md)'
    image_requires = 'arpa build (pdp10-kl)'
    BOOT_MD5 = 'b5362bf71c0671cc998a7dfc0a4eb408'

    def boot_exb(self, node):
        for p in (os.path.join(node.dir, 'tapes', 'boot.exb'), self.net.setting('tops-20', 'boot'),
                  os.path.join(node.dir, 'media', 'boot.exb')):
            if p and os.path.isfile(p):
                return os.path.realpath(p)      # (tapes/ holds links to the user's files)
        return None

    def image_pack(self, node, work):
        import hashlib
        from arpaimages import ImageError
        m = os.path.join(node.dir, 'media')
        b = self.boot_exb(node)
        if not b:
            raise ImageError('no boot.exb (settings."tops-20".boot): the image must boot without the tapes')
        if hashlib.md5(open(b, 'rb').read()).hexdigest() != self.BOOT_MD5:
            raise ImageError('%s is not the BOOT of tapes-README.md (MD5 differs)' % b)
        t = os.path.join(node.dir, 'installed-hosts.txt')
        if not os.path.exists(t):
            raise ImageError('no %s (the host table on the RP06): install it again' % t)
        members = [('media/ps.rp06', os.path.join(m, 'ps.rp06')), ('media/installed', os.path.join(m, 'installed')),
                   ('media/boot.exb', b), ('node/installed-hosts.txt', t)]
        return members, {'built_from': {'tape': 'BB-5254D-BM (TOPS-20AN V4, md5 29e8957099e78758474ebd5219d4a650)',
                                        'boot': 'boot.exb md5 ' + self.BOOT_MD5,
                                        'host_table_sha256': sha(t)},
                         'passwords': {'OPERATOR': 'OPERATOR', 'GUEST': 'SECRET',
                                       'note': 'the defaults of the install (cages/tops-20/files/README.md)'}}

    def image_needs(self, node):
        if not os.access(os.path.join(self.net.ext, 'ka10-simh', 'BIN', 'pdp10-kl'), os.X_OK):
            return 'pdp10-kl is not built: arpa build first'
        return None

    def image_install(self, node, stage, entry):
        sm = os.path.join(stage, 'media')
        for f in ('ps.rp06', 'installed', 'boot.exb'):
            if not os.path.exists(os.path.join(sm, f)):
                return False, 'the image has no media/%s' % f
        m = os.path.join(node.dir, 'media')
        old = m + '.old'
        shutil.rmtree(old, ignore_errors=True)
        if os.path.exists(m):
            os.rename(m, old)
        os.makedirs(node.dir, exist_ok=True)
        os.rename(sm, m)
        shutil.rmtree(old, ignore_errors=True)
        t = os.path.join(stage, 'node', 'installed-hosts.txt')
        if os.path.exists(t):
            os.replace(t, os.path.join(node.dir, 'installed-hosts.txt'))
            open(os.path.join(node.dir, 'installed-hosts'), 'w').write(
                (sha(os.path.join(node.dir, 'installed-hosts.txt')) or '') + '\n')
        mark_image(node, entry)
        stale = ''
        if sha(self.env(node)['HSTNAM']) != sha(os.path.join(node.dir, 'installed-hosts.txt')):
            stale = ('; its host table (the default network\'s) differs from this profile\'s: '
                     'arpa up %s, then arpa hosts %s' % (node.id, node.id))
        return True, 'RP06 in %s%s' % (m, stale)
