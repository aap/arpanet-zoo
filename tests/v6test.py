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
  msg-V6                    guest writes himself a letter with sndmsg, msg lists it and shows its
                            text line by line, deletes it (V6.5: on a DC11 line; V6: ncp-telnet)
  v6-restart-V6             arpa down (sync, sync, sync) and up; icheck and dcheck clean
and for a V6.5 host ("system": "v65": csh, 2BSD, eight ptys):
  linux-telnet2-V6          two TELNET sessions at once from the Linux host: guest on both, tty differs
  vi-V6                     2BSD's vi over the ARPANET: TERM vt52, VT52 cursor addressing, a line written
  soak-V6                   (asked by name or --soak) 30 minutes idle, then about 300 KB to the other
                            V6 and back by the V6.5's own ftp, sum the same, icheck clean
"""
import os
import re
import subprocess
import time

import arpazoo as Z

TAG = time.strftime('%H%M%S')
# root's prompt; V6.5's console puts fill characters (CR, DELs) before it
PR = r'\n[\r\x7f]*# '
# dcheck's lines a node's file system had before anything of ours (V6.5: the
# owner's pack has inode 362 with a link count and no name, README of v6ken)
KNOWN_DCHECK = {'v65': ('362',)}


def is_v65(node):
    return node.get('system') == 'v65'


def ftp_home(node):
    """where FTP's relative names go: V6.5's ftp login is uid 9 in /usr/ftp,
    the stock V6's is root in /"""
    return '/usr/ftp/' if is_v65(node) else ''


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
            if is_v65(node):
                # a getty on the console: root (no password), or "root: not found"
                # in a shell; then the terminal out of upper case if it was put there
                s.send('root\r')
                if s.expect(PR, 10):
                    s.settle(0.5)
                    s.send('stty -lcase\r')
                    s.expect(PR, 10)
                    s.settle(0.5)
                    return s
            s.send('\r')
            if s.expect(PR, 6):
                s.settle(0.5)
                return s
            s.send('\177')                 # interrupt what runs in front
            if s.expect(PR, 4):
                s.settle(0.5)
                return s
            s.send('^bye\r')               # the V6 telnet client
            if s.expect(PR, 4):
                s.settle(0.5)
                return s
            s.send('bye\r')                # the V6 ftp client
            if s.expect(PR, 4):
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
                s.expect(PR, 10)
                s.send('rm /tmp/lx%s.txt\r' % TAG)
                s.expect(PR, 10)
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
            if not s.expect(PR, 30) and not why:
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
            s.expect(PR, 20)
            s.settle(1)
            s.send('/usr/bin/ftp %s\r' % dst.name)
            steps = [(None, r'300 '), ('user guest', r'330'), ('pass secret', r'331'), ('acct 1', r'230'),
                     ('put', r'Local File Name:'), ('pu%s.txt' % TAG, r'Foreign File Name:'),
                     ('V6PT%s.TXT' % TAG, r'252'),
                     ('get', r'Local File Name:'), ('gb%s.txt' % TAG, r'Foreign File Name:'),
                     ('V6PT%s.TXT' % TAG, r'252'), ('bye', PR)]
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
                s.expect(PR, 10)
            s.settle(1)
            s.send('rm -f gb%s.txt pu%s.txt\r' % (TAG, TAG))
            s.expect(PR, 20)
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
        fh = ftp_home(dst)
        h.send('cat /etc/passwd > %sPASSC.TXT\r' % fh)
        h.expect(PR, 20)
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
                h.send('cat %sU%s.TXT\r' % (fh, TAG))
                if not h.expect(r'root::0:3', 30):
                    why = 'the file SEND sent did not arrive on %s' % dst.name
                h.expect(PR, 10)
            h.send('rm -f %sU%s.TXT %sPASSC.TXT\r' % (fh, TAG, fh))
            h.expect(PR, 20)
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
                h.expect(PR, 10)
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
            s.expect(PR, 30)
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
            s.expect(PR, 30)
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
            s.expect(PR, 20)
            s.settle(1)
            s.send('/usr/bin/ftp %s\r' % dst.name)
            steps = [(None, r'300 '), ('user ftp', r'330'), ('pass foo', r'230'),
                     ('put', r'Local File Name:'), ('up%s.txt' % TAG, r'Foreign File Name:'),
                     ('/tmp/v6%s.txt' % TAG, r'252'),
                     ('get', r'Local File Name:'), ('gf%s.txt' % TAG, r'Foreign File Name:'),
                     ('/tmp/v6%s.txt' % TAG, r'252'), ('bye', PR)]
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
                s.expect(PR, 10)
            s.send('rm -f gf%s.txt up%s.txt\r' % (TAG, TAG))
            s.expect(PR, 20)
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
                h.expect(PR, 10)
                h.close()
        self.t.result(name, not why, why)

    # -- mail read with msg
    def t_msg(self, node):
        """As guest on a terminal (V6.5: a DC11 line, whose input has simh's
        even parity; the stock V6: ncp-telnet from the Linux host): sndmsg
        to guest, a letter of two lines; msg: h a lists it, t N shows the two
        lines each on its own (a RETURN typed must end the command and each
        line of the letter), d N and o take it out again, q."""
        name = 'msg-' + node.id
        t = self.t
        subj = 'MSG TEST %s' % TAG
        if not is_v65(node) and not (t.linux and t.linux.here):
            return t.result(name, False, 'no Linux host (the stock V6 has no terminal line)')
        for attempt in range(2):
            if attempt:
                s.close()
                time.sleep(15)          # (the stock V6's one pty frees about 10 s after a session)
            if is_v65(node):
                s = t.tty(node, name)
                s.settle(1)
                s.send('\r')
            else:
                s = t.ncp('ncp-telnet', node, t.log(name))
            why = None
            if not s.expect(r'(login|Name): ?', 60):
                why = 'no login:'
                continue
            s.settle(1)
            s.send('guest\r')
            if s.expect(r'assword', 30):
                s.settle(1)             # (login's stty -echo flushes what comes before it)
                s.send('guest\r')
            if s.expect(r'% ', 30):
                break
            why = 'no % prompt for guest'
        try:
            if not why:
                s.settle(1)
                s.send('sndmsg\r')
                for cmd, rx in ((None, r'To: '), ('guest', r'cc: '), ('', r'Subject: '),
                                (subj, r'Type letter:')):
                    if cmd is not None:
                        s.send(cmd + '\r')
                    if not s.expect(rx, 30):
                        why = 'sndmsg: no %r' % rx
                        break
            if not why:
                s.settle(2)             # (sndmsg's stty to raw mode flushes what comes before it)
                s.send('first line %s\rsecond line %s\r' % (TAG, TAG))
                s.send('\004')
                if not s.expect(r'guest -- ok', 30):
                    why = 'sndmsg did not deliver to guest'
                s.expect(r'% ', 10)
            if not why:
                s.settle(1)
                s.send('msg\r')
                m = s.expect(r'(\d+) messages?', 30)
                if not m or not s.expect(r'<- ', 10):
                    why = 'msg: no count of messages and prompt'
            if not why:
                n = int(m.group(1))
                s.settle(0.5)
                s.send('ha')
                if not s.expect(r'%d\s.*%s' % (n, subj), 30):
                    why = 'msg: h a does not list the letter as message %d' % n
                s.expect(r'<- ', 10)
            if not why:
                s.settle(0.5)
                s.send('t%d\r' % n)
                if not s.expect(r'\(Message %d,' % n, 30):
                    why = 'msg: t %d does not show the message (the RETURN did not end the command?)' % n
                elif not s.expect(r'\nfirst line %s *\r*\n\r*second line %s *\r*\n' % (TAG, TAG), 30):
                    why = 'msg: the letter\'s two lines are not shown one under the other'
                s.expect(r'<- ', 10)
            if not why:
                s.settle(0.5)
                s.send('d%d\r' % n)
                s.expect(r'<- ', 10)
                s.settle(0.5)
                s.send('o')
                if s.expect(r'confirm', 10):
                    s.send('y')
                s.expect(r'<- ', 20)
            s.settle(0.5)
            s.send('q')
            s.expect(r'% ', 10)
            s.settle(0.5)
        finally:
            s.send('logout\r' if is_v65(node) else '\004')
            s.settle(2)
            s.close()
        t.result(name, not why, why)

    # -- V6.5: two sessions, vi, a long run
    def guest(self, s, wait_login=60):
        """At login: over TELNET: guest/guest, csh's % prompt; None or why not."""
        if not s.expect(r'login: ?', wait_login):
            return 'no login:'
        s.settle(1)
        s.send('guest\r')
        if not s.expect(r'assword', 30):
            return 'no Password:'
        s.send('guest\r')
        if not s.expect(r'% ', 30):
            return 'no % prompt (csh)'
        s.settle(1)
        return None

    def t_linux_telnet2(self, dst):
        """Two ncp-telnet sessions into DST at the same time: guest on both,
        each on its own pty (ttyA, ttyB, ...), csh's echo in each, logout."""
        name = 'linux-telnet2-' + dst.id
        t = self.t
        if not t.linux:
            return t.result(name, False, 'no Linux host')
        a = t.ncp('ncp-telnet', dst, t.log(name + '-a'))
        why = self.guest(a)
        b = None
        if not why:
            b = t.ncp('ncp-telnet', dst, t.log(name + '-b'))
            why = self.guest(b)
        ttys = []
        try:
            for s in (a, b):
                if why or s is None:
                    break
                s.send('tty\r')
                m = s.expect(r'\btty(\w)\b', 30)
                if not m:
                    why = 'no tty'
                    break
                ttys.append(m.group(1))
                s.expect(r'% ', 10)
                s.settle(0.5)
                s.send('echo TWO-%s-%s\r' % (m.group(1), TAG))
                if not s.expect(r'\nTWO-%s-%s' % (m.group(1), TAG), 30):
                    why = 'no echo on tty%s' % m.group(1)
            if not why and len(set(ttys)) != 2:
                why = 'both on the same tty: %s' % ttys
        finally:
            for s in (a, b):
                if s is not None:
                    s.settle(0.5)
                    s.send('logout\r')
                    s.settle(2)
                    s.send(b'\x1d')
                    s.close()
        t.result(name, not why, why and why + (' (ttys %s)' % ttys if ttys else ''))

    def t_vi(self, dst):
        """2BSD's vi on DST over an ARPANET TELNET connection, as a VT52
        (TERM is vt52 by guest's .login): the screen is drawn with VT52
        cursor addressing (ESC Y), a line is inserted and written, cat shows
        it.  (arpa telnet --vt52 shows it on an ANSI terminal.)"""
        name = 'vi-' + dst.id
        t = self.t
        if not t.linux:
            return t.result(name, False, 'no Linux host')
        s = t.ncp('ncp-telnet', dst, t.log(name))
        why = self.guest(s)
        f = '/tmp/vi%s' % TAG
        try:
            if not why:
                s.send('printenv TERM\r')
                if not s.expect(r'vt52', 20):
                    why = 'TERM is not vt52'
                s.expect(r'% ', 10)
                s.settle(1)
            if not why:
                s.send('echo first line > %s\r' % f)
                s.expect(r'% ', 10)
                s.settle(1)
                s.send('vi %s\r' % f)
                if not s.expect(r'\x1bY', 60):
                    why = 'no VT52 cursor addressing from vi'
                elif not s.expect(r'first line', 30):
                    why = 'vi did not show the file'
                else:
                    s.settle(2)
                    # (2BSD vi of April 1979: no j/k/l yet; o opens a line below)
                    s.send('oover the ARPANET %s' % TAG)
                    s.send(b'\x1b')
                    s.settle(2)
                    s.send(':wq\r')
                    if not s.expect(r'% ', 60):
                        why = 'no shell after :wq'
                    else:
                        s.settle(1)
                        s.send('cat %s\r' % f)
                        if not s.expect(r'first line\s+over the ARPANET %s' % TAG, 30):
                            why = 'the file has not got the line'
                        s.expect(r'% ', 10)
            s.settle(1)
            s.send('rm -f %s\r' % f)
            s.expect(r'% ', 10)
        finally:
            s.settle(0.5)
            s.send('logout\r')
            s.settle(2)
            s.send(b'\x1d')
            s.close()
        t.result(name, not why, why)

    def t_soak(self, node, other, idle=1800):
        """IDLE seconds of nothing (the node must stay up and on the net),
        then about 300 KB from NODE to OTHER (a V6) and back by NODE's own
        ftp; sum on both copies the same; icheck clean."""
        name = 'soak-' + node.id
        t = self.t
        con = Z.Console(self.net, node)
        end = time.time() + idle
        while time.time() < end:
            time.sleep(min(60, max(1, end - time.time())))
            if not Z.Proc(node).alive():
                return t.result(name, False, '%s died while idle' % node.name)
        st = self.net.cage(node).status(node, con)
        if st.get('state') != 'up' or st.get('net') == 'off':
            return t.result(name, False, 'after %d s idle: %s net %s' % (idle, st.get('state'), st.get('net')))
        s = self.shell(node, name)
        if s is None:
            return t.result(name, False, 'no shell prompt on %s' % node.name)
        why = None
        big, back, there = '/tmp/sk%s' % TAG, '/tmp/sb%s' % TAG, '/tmp/so%s.txt' % TAG
        try:
            # about 330 KB of text: od of the kernel, twice over (V6's sh has no
            # room for the arguments of a bigger glob)
            s.send('od /unix > %s.1; cat %s.1 %s.1 > %s; rm %s.1; ls -l %s; sum %s\r' % (
                big, big, big, big, big, big, big))
            sz = s.expect(r'\s(\d+) \w+ +\d+ +[\d:]+ +%s' % big, 180)
            m = s.expect(r'\n(\d+)\s+(\d+)\s*\r?(?=\n)', 120)
            s.expect(PR, 30)
            if not m or not sz or int(sz.group(1)) < 200000:
                why = 'no file of 200 KB or more to send (%s)' % (sz.group(1) if sz else '?')
            else:
                want = m.group(1)
                s.settle(1)
                s.send('/usr/bin/ftp %s\r' % other.name)
                steps = [(None, r'300 '), ('user ftp', r'330'), ('pass foo', r'230'),
                         ('put', r'Local File Name:'), (big, r'Foreign File Name:'), (there, r'252'),
                         ('get', r'Local File Name:'), (back, r'Foreign File Name:'), (there, r'252'),
                         ('bye', PR)]
                for cmd, rx in steps:
                    if cmd is not None:
                        s.settle(1)
                        s.send(cmd + '\r')
                    if not s.expect(rx, 900):
                        why = 'ftp: no %r after %r' % (rx, cmd)
                        break
                s.settle(3)
                if not why:
                    s.send('sum %s\r' % back)
                    m = s.expect(r'\n(\d+)\s+(\d+)\s*\r?(?=\n)', 120)
                    s.expect(PR, 30)
                    if not m:
                        why = 'no sum of the copy that came back'
                    elif m.group(1) != want:
                        why = 'the copy that came back differs (sum %s, sent %s)' % (m.group(1), want)
            s.settle(1)
            s.send('rm -f %s %s\r' % (big, back))
            s.expect(PR, 30)
            if not why:
                s.send('icheck /dev/rrp0\r')
                m = s.expect(PR, 180)
                low = s.buf[-2000:].lower()
                if not m:
                    why = 'icheck did not finish'
                elif any(w in low for w in ('missing', ' dup', 'bad ', 'excessive')):
                    why = 'icheck after the transfers'
        finally:
            s.close()
        o = self.shell(other, name + '-other')
        if o is not None:
            o.send('rm -f %s\r' % there)
            o.expect(PR, 20)
            o.close()
        t.result(name, not why, why)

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
        if is_v65(node):
            # its /etc/rc starts the daemons; then the console's getty
            up = con.wait(r'Unix NCP Initialization', 150, since=0) and con.wait(r'login: ', 60, since=0)
            if not up:
                return self.t.result(name, False, 'no NCP daemon and login: after the boot')
        elif not con.wait(re.escape('mailer 30 3 1 &') + r'\s*\r?\n(\d+\s*\r?\n)?# ', 120, since=0):
            return self.t.result(name, False, 'no root shell after the boot')
        time.sleep(5)
        s = self.shell(node, name)
        if s is None:
            return self.t.result(name, False, 'no shell prompt')
        why = None
        try:
            dev = '/dev/rrp0' if is_v65(node) else '/dev/rrl0'
            s.send('icheck %s\r' % dev)
            m = s.expect(PR, 120)
            out = s.buf[:m.start()] if m else s.buf
            low = out.lower()
            if not m:
                why = 'icheck did not finish'
            elif any(w in low for w in ('missing', 'dup', 'bad', 'excessive')):
                why = 'icheck: %s' % ' '.join(out.split()[-20:])
            pos = s.pos
            s.send('dcheck %s\r' % dev)
            m = s.expect(PR, 180)
            out2 = s.buf[pos:m.start()] if m else ''
            known = KNOWN_DCHECK.get(node.get('system'), ())
            lines = [l for l in out2.replace('\r', '').replace('\x7f', '').split('\n')[1:]
                     if l.strip() and not l.strip().endswith(':')      # (dcheck names the device)
                     and not l.startswith('entries') and l.split()[0] not in known]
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
        out.append(('msg-' + x.id, lambda x=x: v.t_msg(x)))
    for x in v6:
        if is_v65(x):
            if t.linux and t.linux.here:
                out.append(('linux-telnet2-' + x.id, lambda x=x: v.t_linux_telnet2(x)))
                out.append(('vi-' + x.id, lambda x=x: v.t_vi(x)))
            others = [o for o in v6 if o is not x]
            if others and ('--soak' in args or 'soak-' + x.id in args):
                # (--soak-idle=SECS: another idle time than half an hour)
                idle = [int(a.split('=', 1)[1]) for a in args if a.startswith('--soak-idle=')]
                out.append(('soak-' + x.id, lambda x=x, o=others[0], i=(idle or [1800])[0]: v.t_soak(x, o, i)))
    for x in v6:
        out.append(('v6-restart-' + x.id, lambda x=x: v.t_restart(x)))
    return out
