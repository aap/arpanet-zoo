"""The v6 cage: Unix V6 with the Illinois/NOSC NCP ("Network Unix", 1975-79)
on Open SIMH's pdp11 with the ACC LH-DH/11 IMP interface (patches/
pdp11-int64.patch, pdp11-imp.patch: John D. Bruner's device with Oscar
Vermeulen's fixes).  The system is Oscar Vermeulen's port
(github.com/obsolescence/ncp-unix-v6): its RL02 disk comes from his
repository at a pinned commit (images.json: the zip there, the member
v6-illinois.dsk, both checked by SHA-256), one disk for every V6 node.

What makes a disk a node's is written onto it from the host before the
simulator starts (v6fs.py, our own V6 file system writer): /usr/net/hnames
and a /dev/net/NAME node per host from the network description (the host
table: arpa gen's run/gen/hnames-v6.txt), the host's name in
/usr/sys/h/siteinfo.h and in the From: line of /bin/snd and /bin/sndmsg,
and the upper-case FTP login TENEX's FTP sends.  At each start the cage
writes it again if the network's table changed since (so `arpa hosts` only
restarts the node).

The boot is typed by the simulator itself (simh EXPECT/SEND in v6.ini):
`rlnew` at the boot loader's `!`, root at login:, then the NCP daemon, the
FTP server, both TELNET servers and the mailer.  The console stays logged
in as root.  V6 has no shutdown: `arpa down` takes the console back to the
root shell, types sync three times and leaves the simulator.  README.md in
this directory has the rest.

A node with "system": "v65" runs the cage's other V6, "Unix V6.5": Ken
Thompson's updated Sixth Edition kernel with the same NCP merged in and
2BSD (ex/vi, csh, Mail ...) on top, on one RP03 pack (SIMH's RR device),
with eight DC11 terminal lines on the node's tty port.  Its pack is a
prebuilt image (images.json), the daemons start from its own /etc/rc,
and the console shows login: when it is up.  Its stop is the same."""
import calendar
import os
import re
import shutil
import sys
import time

from arpazoo import CageBase, sha, imp_view, keep_table, mark_image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v6fs                                                 # noqa: E402

DISK = 'v6.dsk'
# the daemons, as Oscar Vermeulen's release starts them (release/README.md),
# with the mailer (30 s between passes; its log on the console)
DAEMONS = ('/usr/net/etc/smalldaemon &', '/usr/net/etc/ftpsvr &', '/usr/net/etc/svrtel &',
           '/usr/net/etc/srvrtelnet &', '/usr/net/etc/mailer 30 3 1 &')
NET_MAJOR = 128              # /dev/net/NAME: character major 0200, minor = the host number
# "system": "v65": its RP03 pack, and what its /etc/rc's NCP daemon prints
V65_DISK = 'rp03.dsk'
V65_UP = 'Unix NCP Initialization'
# root's prompt; V6.5's console puts fill characters (CR, DELs) before it
PROMPT = r'\n[\r\x7f]*# '
FTP_UPPER = 'FTP:zCBtgzBD:0:3::/:'     # the ftp login in upper case (password FOO): TENEX's FTP upcases
# the clock at the boot: the time it is now, in this year (the node's "year"
# overrides it: 1970-1999, V6's two-digit years); 1979 is the NOSC tape's
# and 2BSD's
YEAR = 1979


def is_v65(node):
    return node.get('system') == 'v65'


class Cage(CageBase):
    sources = ('open-simh',)
    tables = ('v6',)
    wru = b'\005'

    # -- where things are
    def pdp11(self):
        return os.path.join(self.net.ext, 'open-simh', 'BIN', 'pdp11')

    def media(self, node):
        return os.path.join(node.home, 'media')

    def disk(self, node):
        return os.path.join(self.media(node), V65_DISK if is_v65(node) else DISK)

    def table(self, node):
        return self.env(node)['ARPA_HOSTS_V6']

    def installed(self, node):
        return os.path.exists(self.disk(node))

    def not_installed(self, node):
        if is_v65(node):
            return 'arpa images fetch %s (the release\'s RP03 pack of Unix V6.5 with 2BSD and the NCP; ' \
                   'arpa install %s does the same)' % (node.id, node.id)
        return 'arpa images fetch %s (Oscar Vermeulen\'s V6 disk from github.com/obsolescence/ncp-unix-v6, ' \
               '5 MB; arpa install %s does the same)' % (node.id, node.id)

    def tty(self, node):
        """V6.5's eight DC11 lines: arpa tty telnets to the port (a login: on each)"""
        return node.port('tty') if is_v65(node) else None

    # -- arpa deploy (another machine): the simulator, and the node's disk
    def deploy_files(self):
        return [self.pdp11()]

    def state_files(self, node):
        return [self.media(node)]

    # -- the node's identity and host table on its disk (offline)
    def customise(self, node):
        """Write the node's host table and identity onto its disk (the
        simulator must not be running); a list of notes."""
        notes = []
        v65 = is_v65(node)
        lines = [l for l in open(self.table(node), encoding='latin-1').read().splitlines() if l.strip()]
        if v65:
            # V6.5's programs read all of /usr/net/hnames (arpa gen leaves the
            # nicknames out beyond 500 bytes, for the stock V6's): all of them
            have = {l.split()[0] for l in lines}
            for h in self.net.table_hosts():
                for nm in h.get('nicknames', []):
                    if h.number < 256 and nm.upper() not in have:
                        lines.append('%s %d' % (nm.upper(), h.number))
                        have.add(nm.upper())
        fs = v6fs.FS(self.disk(node), write=True)
        try:
            fs.put_file('/usr/net/hnames', ('\n'.join(lines) + '\n').encode('latin-1'), 0o644, 0, 3)
            want = {}
            for l in lines:
                nm, num = l.split()
                want[nm] = int(num)
            # every name and nickname gets its node, also those hnames has no room for
            for h in self.net.table_hosts():
                for nm in [h.name] + list(h.get('nicknames', [])):
                    if h.number < 256 and len(nm) <= 14:
                        want.setdefault(nm.upper(), h.number)
            if v65:
                # and in lower case too: csh's users type that (telnet bbn-tenex)
                for nm, num in list(want.items()):
                    want.setdefault(nm.lower(), num)
            have = {name: fs.inode(ino) for ino, name, _ in fs.dirents(fs.namei('/dev/net'))
                    if ino and name not in ('.', '..')}
            for name, ip in have.items():
                if name != 'anyhost' and (name not in want or ip.addr[0] != (NET_MAJOR << 8 | want[name])):
                    fs.unlink('/dev/net/' + name)
            for name, num in sorted(want.items()):
                if name not in have or have[name].addr[0] != (NET_MAJOR << 8 | num):
                    fs.mknod('/dev/net/' + name, NET_MAJOR, num, 0o666)
            # the identity: siteinfo.h (for a rebuild on the V6), snd/sndmsg's From: line
            if not v65:
                fs.put_file('/usr/sys/h/siteinfo.h', ('#define HOSTNAME "%s"\n#define NETNUMBER %d\n' % (
                    node.name.upper(), node.number)).encode('latin-1'), 0o644, 0, 3)
            for prog in ('/bin/snd', '/bin/sndmsg'):
                ip = fs.namei(prog)
                if ip is None:
                    continue
                data = ip.read()
                m = re.search(rb'\nFrom: \0 at \0([A-Z0-9-]*)(\0+)', data)
                if not m:
                    notes.append('%s: no "From: ... at HOST" in it: left as it is' % prog)
                    continue
                room = len(m.group(1)) + len(m.group(2)) - 1
                new = node.name.upper().encode('latin-1')
                if len(new) > room:
                    notes.append('%s says "at %s" (a name of at most %d characters fits; rebuild it on the V6 '
                                 'with /usr/sys/h/siteinfo.h)' % (prog, m.group(1).decode(), room))
                    continue
                slot = new + bytes(room + 1 - len(new))
                data = data[:m.start(1)] + slot + data[m.end(2):]
                fs.rewrite(ip, data)
            pw = fs.namei('/etc/passwd').read().decode('latin-1')
            if not v65 and not re.search(r'^FTP:', pw, re.M):
                lines_pw = pw.rstrip('\n').split('\n')
                k = next((i + 1 for i, l in enumerate(lines_pw) if l.startswith('ken:')), len(lines_pw))
                lines_pw.insert(k, FTP_UPPER)
                fs.put_file('/etc/passwd', ('\n'.join(lines_pw) + '\n').encode('latin-1'), 0o644, 0, 3)
        finally:
            fs.close()
        t = self.table(node)
        open(os.path.join(node.home, 'installed-hosts'), 'w').write(sha(t) + '\n')
        keep_table(node, t)
        open(os.path.join(node.home, 'installed-identity'), 'w').write('%s %d\n' % (node.name.upper(), node.number))
        return notes

    def identity_current(self, node):
        try:
            return open(os.path.join(node.home, 'installed-identity')).read().split() == \
                [node.name.upper(), str(node.number)]
        except OSError:
            return False

    def table_current(self, node):
        try:
            return open(os.path.join(node.home, 'installed-hosts')).read().strip() == sha(self.table(node))
        except OSError:
            return False

    # -- the clock: V6 has no time-of-day clock; the kernel takes the time
    # from the root's super-block (s_time, the last update) at the boot
    def clock(self, node):
        """Write the time it is now in the node's year into the root
        super-block, so that it boots with that date (V6 keeps GMT; both
        systems' ctime shows it as EST, as Bell's V6 does); the time written
        (seconds since 1970)."""
        try:
            y = int(node.get('year') or YEAR)
        except (TypeError, ValueError):
            y = YEAR
        if not 1970 < y < 2000:
            y = YEAR
        now = time.gmtime()
        day = 28 if (now.tm_mon, now.tm_mday) == (2, 29) and not calendar.isleap(y) else now.tm_mday
        t = calendar.timegm((y, now.tm_mon, day, now.tm_hour, now.tm_min, now.tm_sec, 0, 0, 0))
        v6fs.set_clock(self.disk(node), t)
        return t

    # -- install: the image (there is no install from scratch)
    def install(self, node):
        import arpaimages
        return arpaimages.fetch(self.net, [node.id], force=True) == 0

    # -- images (arpa images): Oscar Vermeulen's disk, fetched from his
    # repository at a pinned commit (images.json "url", "zip_member"); one
    # entry for every node of this cage ("any_of_cage")
    image_kind = 'disk'
    image_publish = True
    image_why = 'Oscar Vermeulen\'s Unix V6 disk (github.com/obsolescence/ncp-unix-v6), fetched from there'
    image_instead = 'arpa images fetch {id} (there is no install from scratch: the disk is Oscar Vermeulen\'s)'
    image_requires = 'arpa build (open-simh: pdp11 with pdp11-int64.patch and pdp11-imp.patch)'

    def image_policy(self, node):
        p = CageBase.image_policy(self, node)
        if is_v65(node):
            p.update(why='Unix V6.5 (Ken Thompson\'s kernel, 2BSD, the NCP): the release\'s RP03 pack',
                     instead='arpa images fetch %s (there is no install from scratch: the pack is built '
                     'from material that is not public)' % node.id)
        return p

    def image_needs(self, node):
        return None

    def image_install(self, node, stage, entry):
        name = os.path.basename(self.disk(node))
        src = os.path.join(stage, 'media', name)
        if not os.path.exists(src):
            return False, 'the image has no media/%s' % name
        m = self.media(node)
        os.makedirs(m, exist_ok=True)
        os.replace(src, self.disk(node))
        try:
            notes = self.customise(node)
        except (OSError, IOError, AssertionError) as e:
            os.unlink(self.disk(node))
            return False, 'writing the host table and identity onto the disk failed: %s' % e
        mark_image(node, entry)
        return True, '%s in %s, with this network\'s host table and the name %s%s' % (
            'RP03' if is_v65(node) else 'RL02', self.disk(node), node.name, ''.join('; ' + n for n in notes))

    def image_pack(self, node, work):
        from arpaimages import ImageError
        if not is_v65(node):
            raise ImageError('the V6 disk is not packed: images.json takes it from Oscar Vermeulen\'s repository')
        if not self.installed(node):
            raise ImageError('%s is not installed' % node.id)
        return [('media/' + V65_DISK, self.disk(node))], {
            'built_from': {'origin': 'aap\'s v6ken RP03 pack (Ken Thompson\'s updated V6 kernel, 2BSD, Lisp-11, '
                           'B) with the Illinois/NOSC NCP built in (kernel, programs, /etc)'},
            'note': 'Unix V6.5 with the NCP: accounts root (no password), guest/guest (csh), ftp/foo; the cage '
                    'writes the node\'s host table and name onto it'}

    # -- running
    def command(self, node):
        say = ''
        if self.installed(node) and not (self.table_current(node) and self.identity_current(node)):
            notes = self.customise(node)
            say = 'echo %s; ' % shell_quote('v6 cage: host table and name %s written onto the disk%s' % (
                node.name, ''.join('; ' + n for n in notes)))
        if self.installed(node):
            self.clock(node)
        e = self.env(node)
        if is_v65(node):
            return say + self.command_v65(node, e)
        ini = ['; Unix V6 with the Illinois/NOSC NCP, IMP %d host %d (%d = %s octal); written by the v6 cage'
               % (node.imp, node.index, node.number, node.octal),
               'set cpu 11/45',
               # V6's idle loop is a WAIT (idle() in m45.s): simh sleeps there
               'set cpu idle',
               'set rl0 rl02', 'attach rl0 %s' % os.path.join('media', DISK),
               'set imp enabled', 'attach imp %s' % e['ARPA_IMPLINK'],
               'd sr 1',
               # the boot dialogue, typed by the simulator: each EXPECT stops it
               # at its text, the SEND after it types the answer
               'expect "!"', 'boot rl0',
               'send "rlnew\\r"', 'expect "login: "', 'go',
               'send "root\\r"', 'expect "# "', 'go']
        for d in DAEMONS:
            ini += ['send "%s\\r"' % d, 'expect "# "', 'go']
        ini += ['go']
        open(os.path.join(node.dir, 'v6.ini'), 'w').write('\n'.join(ini) + '\n')
        return '%sexec %s v6.ini' % (say, self.pdp11())

    def command_v65(self, node, e):
        """V6.5: the RP03 (SIMH's RR; the Massbus RP is off, the two share
        vector 254), 11/45, the IMP, the eight DC11 lines on the tty port;
        "unix" at the boot loader's @, the rest is the system's /etc/rc"""
        ini = ['; Unix V6.5 (Ken Thompson\'s kernel, 2BSD) with the Illinois/NOSC NCP, IMP %d host %d '
               '(%d = %s octal); written by the v6 cage' % (node.imp, node.index, node.number, node.octal),
               'set cpu 11/45',
               # V6's idle loop is a WAIT (idle() in m45.s): simh sleeps there
               'set cpu idle',
               'set tto 7b',
               'set rp disabled', 'set rr enabled',
               'attach rr0 %s' % os.path.join('media', V65_DISK),
               'set imp enabled', 'attach imp %s' % e['ARPA_IMPLINK'],
               'set dci enabled', 'set dci lines=8', 'set dco 7b',
               'attach dci %d' % node.port('tty'),
               'd sr 1',
               'expect "@"', 'boot rr0',
               'send "unix\\r"', 'go']
        open(os.path.join(node.dir, 'v65.ini'), 'w').write('\n'.join(ini) + '\n')
        return 'exec %s v65.ini' % self.pdp11()

    def workdir(self, node):
        return node.dir

    def status(self, node, con):
        txt = con.text(since=0)
        ev, st, netst = [], 'starting', None
        if 'login: ' in txt:
            ev.append('"login:"')
        if is_v65(node):
            if V65_UP in txt and 'login: ' in txt:
                st = 'up'
                ev.append('login: and the NCP daemon (/etc/rc)')
            if 'IMP:Init' in txt:
                ev.append('"IMP:Init"')
        elif re.search(re.escape(DAEMONS[-1]) + r'\s*\r?\n(\d+\s*\r?\n)?# ', txt):
            st = 'up'
            ev.append('root shell after the daemons')
        if 'Unix NCP Initialization' in txt:
            ev.append('NCP daemon: "Unix NCP Initialization"')
        m = re.search(r'panic: ?([^\r\n]*)', txt)
        if m:
            ev.append('"panic: %s"' % m.group(1).strip())
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(80).rstrip()):
            st = 'halted'
            ev.append('at sim>')
        r = imp_view(self.net, node)
        if r is not None:
            netst = 'on' if r else 'off'
        if not self.table_current(node):
            ev.append('host table changed since it was written onto the disk: arpa hosts %s (a restart writes it)'
                      % node.id)
        return {'state': st, 'net': netst, 'evidence': ev}

    def update_hosts(self, node, con):
        """The table goes onto the disk from the host, before the boot
        (command()): nothing to type into the running system; arpa hosts
        then stops it (sync) and starts it again."""
        return True, 'the table is written onto the disk at the restart, before the boot'

    def at_prompt(self, con, tries=3):
        """Bring the console to root's shell prompt; True when it is there."""
        for _ in range(tries):
            m = con.mark()
            tail = con.tail(200)
            if re.search(r'login: ?$', tail.rstrip() + ' '):
                con.send('root\r', 0.05)
            else:
                con.send('\177', 0.05)          # V6's interrupt: ends what runs in front
                time.sleep(0.5)
                con.send('\r', 0.05)
            if con.wait(PROMPT, 6, since=m):
                return True
            m = con.mark()
            con.send('^bye\r', 0.05)            # out of the V6 telnet client
            if con.wait(PROMPT, 6, since=m):
                return True
            m = con.mark()
            con.send('bye\r', 0.05)             # out of the V6 ftp client
            if con.wait(PROMPT, 6, since=m):
                return True
        return False

    def at_prompt_v65(self, con, tries=4):
        """V6.5's console has a getty on it, no one logged in: "root" (no
        password) at its login: or login's Name:, or a harmless "root: not
        found" when a shell is there already; DEL interrupts a program in
        front.  (The console's getty table is the Teletype's: what is typed
        in upper case puts the terminal in upper case, which the waits
        below allow.)  True when root's prompt is there."""
        for _ in range(tries):
            m = con.mark()
            con.send('root\r', 0.05)
            if con.wait(PROMPT, 10, since=m):
                return True
            con.send('\177', 0.05)              # V6's interrupt: ends what runs in front
            time.sleep(1)
        return False

    def stop(self, node, con):
        """V6 has no shutdown: at root's shell sync three times (V6's own
        way: the buffer cache and the super-block to the disk), then leave
        the simulator.  The daemons are not stopped: with nothing written
        after the syncs the disk is clean (icheck/dcheck at the next boot)."""
        if re.search(r'sim> ?(\^[@-_])*$', con.tail(80).rstrip()):
            con.send('q\r')
            return True, 'was at sim>'
        if not (self.at_prompt_v65(con) if is_v65(node) else self.at_prompt(con)):
            return False, 'no root shell prompt on the console (arpa console %s): not halted' % node.id
        for i in range(3):
            m = con.mark()
            con.send('sync\r', 0.05)
            if not con.wait(r'(?i)sync\s*\r?' + PROMPT, 15, since=m):
                return False, 'no prompt after sync %d' % (i + 1)
        con.quiet(1.5, 10)
        if not con.simh_prompt(self.wru):
            return False, 'synced, but no sim> prompt after control-E'
        con.send('q\r')
        return True, 'synced three times, simulator left'

    def telnet_return(self, node):
        return 'crlf'


def shell_quote(s):
    return "'" + s.replace("'", "'\\''") + "'"
