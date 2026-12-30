"""arpa test: the checks of Unix V6 hosts (cages/v6), for tests/nettest.py.

Ported from Oscar Vermeulen's acceptance test of his V6 port,
development/tests/v6nettest.py of github.com/obsolescence/ncp-unix-v6
(twelve checks of TELNET, FTP and mail through the hosts' own programs):
the same dialogues, on the zoo's sessions (a V6 console, a TENEX terminal
line, the Linux host's ncp-telnet), with our names and addresses.

  linux-telnet-V6           ncp-telnet from the Linux host: guest/guest, ls, logout
  telnet-V6-TENEX           the V6's /usr/bin/telnet: LOGIN GUEST, SYSTAT, LOGOUT, ^bye
  telnet-TENEX-V6           TENEX's TELNET to the V6 (by number, socket 27 octal): login guest, ls
  ftp-V6-TENEX              the V6's /usr/bin/ftp: guest/secret/1, put a file, get it back
  ftp-TENEX-V6              TENEX's FTP: CONNECT, LOGIN FTP FOO, GET, SEND
  mail-V6-TENEX             sndmsg guest@TENEX, the mailer's 256, MESSAGE.TXT by ncp-ftp
  mail-TENEX-V6             TENEX's SNDMSG root@V6, the V6's /.mail
  telnet-V6-ITS             the V6's /usr/bin/telnet to an ITS: :LOGIN, :LOGOUT
  telnet-V6-V6, ftp-, mail- between two V6 hosts, when there are two
  linux-ftp-V6              ncp-ftp put and get (data sockets: patches/linux-ncp-icp8.patch)
  v6-restart-V6             arpa down (sync, sync, sync) and up; icheck and dcheck clean
"""
import os
import re
import subprocess
import time

import arpazoo as Z

TAG = time.strftime('%H%M%S')


class V6Checks:
    def __init__(self, t, session_class):
        self.t = t
        self.net = t.net
        self.Console = session_class

    # -- a V6 console at root's shell
    def shell(self, node, name):
        s = self.Console(self.net, node, self.t.log(name))
        s.settle(1)
        for _ in range(3):
            s.send('\r')
            if s.expect(r'\n# ', 6):
                s.settle(0.5)
                return s
            s.send('\177')                 # interrupt what runs in front
            if s.expect(r'\n# ', 4):
                s.settle(0.5)
                return s
            s.send('^bye\r')               # the V6 telnet client
            if s.expect(r'\n# ', 4):
                s.settle(0.5)
                return s
            s.send('bye\r')                # the V6 ftp client
            if s.expect(r'\n# ', 4):
                s.settle(0.5)
                return s
        s.close()
        return None

    def mailer_running(self, node):
        """The cage starts the mailer; a console that shows its banner since the boot"""
        return 'Mailer: Sleep time' in Z.readtext(os.path.join(node.dir, 'console.raw'))

    # -- from the Linux host
    def v6_login(self, s):
        """At the V6's login: over TELNET: guest/guest, ls, logout."""
        if not s.expect(r'login: ?', 60):
            return 'no login: (one session at a time: the pty frees about 10 s after the last)'
        s.settle(1)
        s.send('guest\r')
        if not s.expect(r'assword', 30):
            return 'no Password:'
        s.send('guest\r')
        if not s.expect(r'% ', 30):
            return 'no % prompt'
        s.settle(1)
        s.send('ls /usr/net/etc\r')
        if not s.expect(r'smalldaemon', 30):
            return 'no ls'
        s.expect(r'% ', 10)
        s.settle(1)
        s.send('\004')
        s.settle(2)
        return None

    def t_linux_ftp(self, dst):
        name = 'linux-ftp-' + dst.id
        t = self.t
        d = os.path.join(t.out, name)
        os.makedirs(d, exist_ok=True)
        tag = 'LINUXFTP-%s' % TAG
        open(os.path.join(d, 'up.txt'), 'w').write(tag + '\n')
        for f in ('back.txt',):
            if os.path.exists(os.path.join(d, f)):
                os.unlink(os.path.join(d, f))
        c = self.net.cage(t.linux)
        argv = c.client(t.linux, 'ncp-ftp', dst, ['-v', '-t', '60'])
        r = subprocess.run(argv, input='user ftp\npass foo\nput up.txt /tmp/lx%s.txt\nbye\n' % TAG, cwd=d,
                           capture_output=True, text=True, timeout=300, env=dict(os.environ, NCP=c.socket(t.linux)))
        out = r.stdout + r.stderr
        why = None
        if '252' not in out:
            why = 'put: no 252'
        else:
            # the file is there: on the V6's console
            s = self.shell(dst, name + '-check')
            if s is None:
                why = 'no shell on the console'
            else:
                s.send('cat /tmp/lx%s.txt\r' % TAG)
                if not s.expect(re.escape(tag), 20):
                    why = 'the file did not arrive'
                s.expect(r'\n# ', 10)
                s.send('rm /tmp/lx%s.txt\r' % TAG)
                s.expect(r'\n# ', 10)
                s.close()
        open(t.log(name), 'w').write(out)
        t.result(name, not why, why)

    # -- the V6's own programs to a TENEX
    def t_telnet_v6_tenex(self, src, dst):
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.shell(src, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt on %s' % src.name)
        why = None
        try:
            s.send('/usr/bin/telnet %s\r' % dst.name)
            if not s.expect(r'Connection open', 60):
                why = 'no "Connection open"'
            elif not s.expect(r'EXEC 1\.5\d', 60):
                why = 'no TENEX EXEC herald'
            else:
                s.settle(2)
                s.send('LOGIN GUEST SECRET 1\r')
                if not s.expect(r'JOB \d+ ON TTY', 60):
                    why = 'no login'
                else:
                    s.settle(2)
                    s.send('SYSTAT\r')
                    why = None if s.expect(r'LOAD AV', 60) else 'no SYSTAT'
                    s.settle(2)
                    s.send('LOGOUT\r')
                    why = why or (None if s.expect(r'KILLED JOB|LOGOUT JOB', 60) else 'no logout')
            s.settle(2)
            s.send('^bye\r')
            if not s.expect(r'\n# ', 30) and not why:
                why = 'no V6 prompt after ^bye'
        finally:
            s.close()
        self.t.result(name, not why, why)

    def t_ftp_v6_tenex(self, src, dst):
        name = 'ftp-%s-%s' % (src.id, dst.id)
        s = self.shell(src, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt on %s' % src.name)
        why = None
        try:
            s.send('echo V6FTP-%s > pu%s.txt\r' % (TAG, TAG))
            s.expect(r'\n# ', 20)
            s.settle(1)
            s.send('/usr/bin/ftp %s\r' % dst.name)
            steps = [(None, r'300 '), ('user guest', r'330'), ('pass secret', r'331'), ('acct 1', r'230'),
                     ('put', r'Local File Name:'), ('pu%s.txt' % TAG, r'Foreign File Name:'),
                     ('V6PT%s.TXT' % TAG, r'252'),
                     ('get', r'Local File Name:'), ('gb%s.txt' % TAG, r'Foreign File Name:'),
                     ('V6PT%s.TXT' % TAG, r'252'), ('bye', r'\n# ')]
            for cmd, rx in steps:
                if cmd is not None:
                    s.settle(1)
                    s.send(cmd + '\r')
                if not s.expect(rx, 90):
                    why = 'no %r after %r' % (rx, cmd)
                    break
            s.settle(2)          # (the ftp client's child prints its last lines after the prompt)
            if not why:
                s.send('cat gb%s.txt\r' % TAG)
                if not s.expect(r'V6FTP-%s' % TAG, 30):
                    why = 'the file did not come back as it went'
                s.expect(r'\n# ', 10)
            s.settle(1)
            s.send('rm -f gb%s.txt pu%s.txt\r' % (TAG, TAG))
            s.expect(r'\n# ', 20)
            if why:
                s.send('bye\r')
        finally:
            s.close()
        self.t.result(name, not why, why)

    def t_mail_v6(self, src, dst, user):
        """sndmsg on SRC to USER@DST; the mailer's 256 on SRC's console."""
        name = 'mail-%s-%s' % (src.id, dst.id)
        subj = 'V6 MAIL %s' % TAG
        s = self.shell(src, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt on %s' % src.name), None
        why = None
        try:
            if not self.mailer_running(src):
                s.send('/usr/net/etc/mailer 30 3 1 &\r')
                s.expect(r'Mailer: Sleep time', 20)
            s.settle(1)
            s.send('/bin/sndmsg\r')
            for cmd, rx in ((None, r'To: '), ('%s@%s' % (user, dst.name), r'cc: '), ('', r'Subject: '),
                            (subj, r'Type letter:')):
                if cmd is not None:
                    s.send(cmd + '\r')
                if not s.expect(rx, 30):
                    why = 'sndmsg: no %r' % rx
                    break
            if not why:
                s.send('from %s %s\r' % (src.name, TAG))
                s.send('\004')
                if not s.expect(r'queued', 30):
                    why = 'not queued'
                elif not s.expect(r'256 Mail (completed successfully|Delivered)', 240):
                    why = 'no delivery (256) from the mailer'
        finally:
            s.close()
        return why, subj

    def t_mail_v6_tenex(self, src, dst):
        name = 'mail-%s-%s' % (src.id, dst.id)
        why, subj = self.t_mail_v6(src, dst, 'guest')
        if why is None and subj is None:
            return
        if not why and self.t.linux:
            d = os.path.join(self.t.out, name)
            os.makedirs(d, exist_ok=True)
            c = self.net.cage(self.t.linux)
            argv = c.client(self.t.linux, 'ncp-ftp', dst, ['-t', '120'])
            r = subprocess.run(argv, input='login GUEST SECRET 1\nget MESSAGE.TXT message.txt\nbye\n', cwd=d,
                               capture_output=True, text=True, timeout=600,
                               env=dict(os.environ, NCP=c.socket(self.t.linux)))
            open(self.t.log(name), 'a').write('\n---- mailbox by FTP\n' + r.stdout + r.stderr)
            p = os.path.join(d, 'message.txt')
            mb = open(p, errors='replace').read() if os.path.exists(p) else ''
            if subj not in mb:
                why = 'delivered, but not in <GUEST>MESSAGE.TXT on %s' % dst.name
        self.t.result(name, not why, why)

    # -- a TENEX to the V6
    def tenex_session(self, src, name):
        s = self.t.tty(src, name)
        s.settle(1)
        if not self.t.tenex_fresh(s):
            s.close()
            return None, 'no EXEC on the terminal line'
        s.send('LOGIN GUEST SECRET 1\r')
        if not s.expect(r'JOB \d+ ON TTY', 60):
            s.close()
            return None, 'no login on %s' % src.name
        s.settle(2)
        return s, None

    def tenex_logout(self, s):
        s.settle(1)
        s.send('LOGOUT\r')
        s.expect(r'KILLED JOB|LOGOUT JOB', 30)
        s.close()

    def t_telnet_tenex_v6(self, src, dst):
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s, why = self.tenex_session(src, name)
        if s is None:
            return self.t.result(name, False, why)
        try:
            for attempt in range(3):
                s.send('TELNET\r')
                s.expect(r'#', 30)
                s.settle(1)
                # by number and the new TELNET socket (23 = 27 octal), as Oscar's test does
                s.send('CONN %s 27\r' % dst.octal)
                if s.expect(r'login:', 90):
                    break
                s.send(b'\x1a')
                s.expect(r'#', 10)
                s.send('DISCONNECT\r')
                s.settle(2)
                s.send('QUIT\r')
                s.expect(r'@', 20)
                time.sleep(15)      # (the V6's one pty frees about 10 s after a session)
            else:
                return self.t.result(name, False, 'no V6 login:')
            s.send('GUEST\r')
            # (TENEX TELNET sends upper case: V6 login maps an all-upper-case
            # name to lower case and sets the terminal to upper case)
            if s.expect(r'assword', 30):
                s.send('GUEST\r')
            if not s.expect(r'\n[%#] ?', 30):
                why = 'no V6 shell prompt'
            else:
                s.settle(1)
                s.send('LS /USR/NET/ETC\r')
                why = None if s.expect(r'SMALLDAEMON|smalldaemon', 30) else 'no ls'
                s.settle(1)
                s.send('\004')
                s.settle(2)
            s.send(b'\x1a')
            s.expect(r'#', 10)
            s.send('DISCONNECT\r')
            s.settle(2)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            self.tenex_logout(s)
        except Exception:
            s.close()
            raise
        self.t.result(name, not why, why)

    def t_ftp_tenex_v6(self, src, dst):
        name = 'ftp-%s-%s' % (src.id, dst.id)
        h = self.shell(dst, name + '-v6')
        if h is None:
            return self.t.result(name, False, 'no shell prompt on %s' % dst.name)
        h.send('cat /etc/passwd > PASSC.TXT\r')
        h.expect(r'\n# ', 20)
        h.close()
        s, why = self.tenex_session(src, name)
        if s is None:
            return self.t.result(name, False, why)
        try:
            s.send('FTP\r')
            steps = [(None, r'FTP User process'), ('CONNECT %s' % dst.octal, r'Connection opened'),
                     ('LOGIN FTP FOO', r'User Logged in'), ('GET PASSC.TXT', r'to local-file'),
                     ('G%s.TXT' % TAG, r'New (file|version)'), ('', r'Transfer completed'),
                     (None, r'\*'), ('SEND G%s.TXT' % TAG, r'Confirm'), ('', r'to remote-file'),
                     ('U%s.TXT' % TAG, r'Transfer completed'), (None, r'\*')]
            for cmd, rx in steps:
                if cmd is not None:
                    s.send(cmd + '\r')
                if not s.expect(rx, 90):
                    why = 'no %r after %r' % (rx, cmd)
                    break
            s.send('BYE\r')
            s.settle(2)
            s.send('QUIT\r')
            s.expect(r'@', 20)
            s.send('DELETE G%s.TXT\r' % TAG)
            s.settle(2)
            self.tenex_logout(s)
        except Exception:
            s.close()
            raise
        h = self.shell(dst, name + '-v6')
        if h is not None:
            if not why:
                h.send('cat U%s.TXT\r' % TAG)
                if not h.expect(r'root::0:3', 30):
                    why = 'the file SEND sent did not arrive on %s' % dst.name
                h.expect(r'\n# ', 10)
            h.send('rm -f U%s.TXT PASSC.TXT\r' % TAG)
            h.expect(r'\n# ', 20)
            h.close()
        self.t.result(name, not why, why)

    def t_mail_tenex_v6(self, src, dst):
        name = 'mail-%s-%s' % (src.id, dst.id)
        subj = 'TENEX MAIL %s' % TAG
        s, why = self.tenex_session(src, name)
        if s is None:
            return self.t.result(name, False, why)
        try:
            s.send('SNDMSG\r')
            for cmd, rx in ((None, r'To \('), ('root@%s' % dst.name, r'cc \('), ('', r'Subject:'),
                            (subj, r'Message \(')):
                if cmd is not None:
                    s.send(cmd + '\r')
                if not s.expect(rx, 30):
                    why = 'SNDMSG: no %r' % rx
                    break
            if not why:
                s.send('from tenex %s\r' % TAG)
                s.send(b'\x1a')
                s.expect(r'carriage-return', 30)
                s.send('\r')
                m = s.expect(r'at %s -- ([^\r\n]*)[\r\n]' % re.escape(dst.name), 300)
                if not m or not m.group(1).lower().startswith('ok'):
                    why = 'SNDMSG did not deliver (%s)' % (m.group(1) if m else 'no answer')
            self.tenex_logout(s)
        except Exception:
            s.close()
            raise
        if not why:
            h = self.shell(dst, name + '-v6')
            if h is None:
                why = 'no shell prompt on %s' % dst.name
            else:
                h.send('cat /.mail\r')
                if not h.expect(re.escape(subj), 30):
                    why = 'not in /.mail on %s' % dst.name
                h.expect(r'\n# ', 10)
                h.close()
        self.t.result(name, not why, why)

    # -- V6 to an ITS
    def t_telnet_v6_its(self, src, dst):
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.shell(src, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt on %s' % src.name)
        why = None
        try:
            s.send('/usr/bin/telnet %s\r' % dst.name)
            if not s.expect(r'Connection open', 60):
                why = 'no "Connection open"'
            elif not s.expect(r'ITS', 120):
                why = 'no ITS herald'
            else:
                s.settle(3)
                s.send(':LOGIN V6\r')
                s.settle(3)
                s.send(':USERS\r')
                why = None if s.expect(r'V6', 60) else 'no :USERS'
                s.settle(2)
                s.send(':LOGOUT\r')
                s.expect(r'Console \d+ Free|LOGOUT|logout', 60)
            s.settle(2)
            s.send('^bye\r')
            s.expect(r'\n# ', 30)
        finally:
            s.close()
        self.t.result(name, not why, why)

    # -- V6 to V6
    def t_telnet_v6_v6(self, src, dst):
        name = 'telnet-%s-%s' % (src.id, dst.id)
        s = self.shell(src, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt on %s' % src.name)
        why = None
        try:
            s.send('/usr/bin/telnet %s\r' % dst.name)
            if not s.expect(r'Connection open', 60):
                why = 'no "Connection open"'
            elif not s.expect(r'login: ', 60):
                why = 'no login:'
            else:
                s.send('guest\r')
                s.expect(r'assword', 30)
                s.send('guest\r')
                if not s.expect(r'% ', 30):
                    why = 'no % prompt'
                else:
                    s.send('echo V6TNET-%s\r' % TAG)
                    why = None if s.expect(r'\nV6TNET-%s' % TAG, 30) else 'no echo'
                    s.settle(1)
                    s.send('\004')
                    s.settle(2)
            s.send('^bye\r')
            s.expect(r'\n# ', 30)
        finally:
            s.close()
        self.t.result(name, not why, why)

    def t_ftp_v6_v6(self, src, dst):
        name = 'ftp-%s-%s' % (src.id, dst.id)
        s = self.shell(src, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt on %s' % src.name)
        why = None
        try:
            s.send('echo V6FTP-%s > up%s.txt\r' % (TAG, TAG))
            s.expect(r'\n# ', 20)
            s.settle(1)
            s.send('/usr/bin/ftp %s\r' % dst.name)
            steps = [(None, r'300 '), ('user ftp', r'330'), ('pass foo', r'230'),
                     ('put', r'Local File Name:'), ('up%s.txt' % TAG, r'Foreign File Name:'),
                     ('/tmp/v6%s.txt' % TAG, r'252'),
                     ('get', r'Local File Name:'), ('gf%s.txt' % TAG, r'Foreign File Name:'),
                     ('/tmp/v6%s.txt' % TAG, r'252'), ('bye', r'\n# ')]
            for cmd, rx in steps:
                if cmd is not None:
                    s.settle(1)
                    s.send(cmd + '\r')
                if not s.expect(rx, 90):
                    why = 'no %r after %r' % (rx, cmd)
                    break
            s.settle(2)
            if not why:
                s.send('cat gf%s.txt\r' % TAG)
                if not s.expect(r'V6FTP-%s' % TAG, 30):
                    why = 'the file did not come back as it went'
                s.expect(r'\n# ', 10)
            s.send('rm -f gf%s.txt up%s.txt\r' % (TAG, TAG))
            s.expect(r'\n# ', 20)
        finally:
            s.close()
        self.t.result(name, not why, why)

    def t_mail_v6_v6(self, src, dst):
        name = 'mail-%s-%s' % (src.id, dst.id)
        why, subj = self.t_mail_v6(src, dst, 'root')
        if why is None and subj is None:
            return
        if not why:
            h = self.shell(dst, name + '-dst')
            if h is None:
                why = 'no shell prompt on %s' % dst.name
            else:
                h.send('cat /.mail\r')
                if not h.expect(re.escape(subj), 30):
                    why = 'not in /.mail on %s' % dst.name
                h.expect(r'\n# ', 10)
                h.close()
        self.t.result(name, not why, why)

    # -- a stop and a boot, then the file system
    def t_restart(self, node):
        """arpa down (sync three times, leave the simulator), arpa up; then
        icheck and dcheck of the root file system: no output but icheck's
        summary (no "missing", "dup", "bad"), dcheck silent."""
        name = 'v6-restart-' + node.id
        ok, msg = Z.stop_node(self.net, node)
        if not ok:
            return self.t.result(name, False, 'arpa down: %s' % msg)
        ok, msg = Z.start_node(self.net, node)
        if not ok:
            return self.t.result(name, False, 'arpa up: %s' % msg)
        con = Z.Console(self.net, node)
        if not con.wait(re.escape('mailer 30 3 1 &') + r'\s*\r?\n(\d+\s*\r?\n)?# ', 120, since=0):
            return self.t.result(name, False, 'no root shell after the boot')
        time.sleep(5)
        s = self.shell(node, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt')
        why = None
        try:
            s.send('icheck /dev/rrl0\r')
            m = s.expect(r'\n# ', 120)
            out = s.buf[:m.start()] if m else s.buf
            low = out.lower()
            if not m:
                why = 'icheck did not finish'
            elif any(w in low for w in ('missing', 'dup', 'bad', 'excessive')):
                why = 'icheck: %s' % ' '.join(out.split()[-20:])
            pos = s.pos
            s.send('dcheck /dev/rrl0\r')
            m = s.expect(r'\n# ', 180)
            out2 = s.buf[pos:m.start()] if m else ''
            lines = [l for l in out2.replace('\r', '').split('\n')[1:]
                     if l.strip() and not l.strip().endswith(':')]      # (dcheck names the device)
            if not m:
                why = why or 'dcheck did not finish'
            elif lines:
                why = why or 'dcheck: %s' % '; '.join(lines[:4])
        finally:
            s.close()
        self.t.result(name, not why, why)


def checks(t, H, its, session_class, args):
    """[(name, fn)] of the V6 checks for the active hosts H (nettest.main)."""
    v = V6Checks(t, session_class)
    v6 = [x for x in H.values() if x.get('cage') == 'v6' and x.here and x.active]
    out = []
    tenex = H.get('bbn-tenex')
    for x in v6:
        if t.linux and t.linux.here:
            out.append(('linux-telnet-' + x.id, lambda x=x: t.t_linux_telnet(x)))
            out.append(('linux-ftp-' + x.id, lambda x=x: v.t_linux_ftp(x)))
        if tenex:
            out.append(('telnet-%s-%s' % (x.id, tenex.id), lambda x=x: v.t_telnet_v6_tenex(x, tenex)))
            out.append(('telnet-%s-%s' % (tenex.id, x.id), lambda x=x: v.t_telnet_tenex_v6(tenex, x)))
            out.append(('ftp-%s-%s' % (x.id, tenex.id), lambda x=x: v.t_ftp_v6_tenex(x, tenex)))
            out.append(('ftp-%s-%s' % (tenex.id, x.id), lambda x=x: v.t_ftp_tenex_v6(tenex, x)))
            out.append(('mail-%s-%s' % (x.id, tenex.id), lambda x=x: v.t_mail_v6_tenex(x, tenex)))
            out.append(('mail-%s-%s' % (tenex.id, x.id), lambda x=x: v.t_mail_tenex_v6(tenex, x)))
        if its:
            out.append(('telnet-%s-%s' % (x.id, its[-1].id), lambda x=x: v.t_telnet_v6_its(x, its[-1])))
    for a in v6:
        for b in v6:
            if a is not b:
                out.append(('telnet-%s-%s' % (a.id, b.id), lambda a=a, b=b: v.t_telnet_v6_v6(a, b)))
                out.append(('ftp-%s-%s' % (a.id, b.id), lambda a=a, b=b: v.t_ftp_v6_v6(a, b)))
                out.append(('mail-%s-%s' % (a.id, b.id), lambda a=a, b=b: v.t_mail_v6_v6(a, b)))
    for x in v6:
        out.append(('v6-restart-' + x.id, lambda x=x: v.t_restart(x)))
    return out
