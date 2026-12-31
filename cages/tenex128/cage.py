"""The TENEX 1.28 cage: a variant of the TENEX cage (cages/tenex) for
tenex-zoo's utah-10 (TENEX 1.28 of 1971, BBN's monitor from the MIT tape,
configured as UTAH-10; github.com/aap/tenex-zoo, utah-10/README.md).  A host
entry names it as "cage": "tenex128", "system": "utah-10".

What differs from the other TENEXes:
  - its host names are assembled into its monitor (1971: NETAC1's HOSTAB and
    HOSTN, the GETAB tables the EXEC and TELNET read), so there is no host
    table to load (tables empty, hosts_note); hosts not in it are reached by
    their octal number (NET:361-1, TELNET's "361");
  - it speaks only the old TELNET protocol (its entry: "old_telnet": true)
    and the old NCP (no NEW flag);
  - utah-10/run.sh takes DCPORT, IMPLINK and PDP10KA itself (no patch);
  - no clock with the date (run.sh types it), no "TENEX IN OPERATION": it is
    up when its EXEC has the date; on the net when its IMP sees its ready
    line (NETSER, started by job 1 at boot, serves logins from then on, and
    starts the FTP server, FTPSRV 1.43 made for 1.28);
  - a halt writes only pages that are out of every working set: stop logs
    the operator's job out first (utah-10/simh/halt.do says why)."""
import importlib.util
import os
import re
import time

from arpazoo import CageBase, mark_image, imp_view, sha

_base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tenex', 'cage.py')
_spec = importlib.util.spec_from_file_location('cage_tenex_for_tenex128', _base)
_tenex = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tenex)


class Cage(_tenex.Cage):
    tables = ()
    hosts_note = ('host names assembled into its monitor (1971, tenex-zoo utah-10/src/hosts.txt); '
                  'other hosts by their octal number')

    def telnet_return(self, node):
        return 'crlf'

    def workdir(self, node):
        return os.path.join(self.zoo(), node.get('system') or 'utah-10')

    def env(self, node):
        e = CageBase.env(self, node)
        e.update({'PDP10KA': self.sim(node), 'DCPORT': node.port('tty'), 'IMPLINK': e['ARPA_IMPLINK']})
        return e

    def installed(self, node):
        p = os.path.join(self.media(node), 'pack0.rp02')
        return os.path.exists(p) and os.path.getsize(p) > 0 and \
            os.path.exists(os.path.join(self.media(node), 'installed-mon'))

    def install(self, node):
        from arpazoo import start_node, Console, stop_node
        ok, msg = start_node(self.net, node, mode='install')
        print('%s: %s' % (node, msg))
        if not ok:
            return False
        con = Console(self.net, node)
        # run.sh install ends at ! as OPERATOR, after DAYTIME
        if not con.wait(r'!DAYTIME\r?\n[^\n]*\d:\d\d:\d\d[^\n]*\n!', 600, since=0):
            print('%s: install did not reach its end (console: arpa console %s)' % (node, node.id))
            return False
        ok, msg = stop_node(self.net, node)
        print('%s: %s' % (node, msg))
        return bool(ok)

    def oplogs(self, node):
        return [('oplog', os.path.join(self.workdir(node), 'line0.log'))]

    def status(self, node, con):
        txt = con.text(since=0)
        ev, st, netst = [], 'starting', None
        # the EXEC asks the date at every start; up once it has it
        if re.search(r'EXEC 1\.54 FOR TENEX 1\.28.*?\n@', txt, re.S) and 'MM/DD/YY HH:MM --' in txt:
            st = 'up'
            ev.append('the EXEC has the date')
        if 'HALT TENEX' in txt:
            st = 'halted'
            ev.append('"HALT TENEX" on the console')
        tail = con.tail(80).rstrip()
        if re.search(r'sim> ?(\^[@-_])*$', tail):
            st = 'halted'
            ev.append('at sim>')
        if st == 'up':
            r = imp_view(self.net, node)
            if r is True:
                netst = 'on'
                ev.append('its IMP sees the ready line')
            elif r is False:
                netst = 'off'
                ev.append('its IMP does not see the ready line')
        return {'state': st, 'net': netst, 'evidence': ev}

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
        if 'HALT TENEX' in con.text(since=0):
            return quit_simh('TENEX was halted')
        ok, msg = self.operator(node, con)
        if not ok:
            return False, msg
        # log the operator's job out and in again: its pages are then out of
        # every working set and written by the halt (utah-10/simh/halt.do)
        con.quiet(1, 5)
        m = con.mark()
        con.send('LOGOUT\r')
        con.wait(r'KILLED JOB', 20, since=m)
        con.quiet(2, 10)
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
        # the mini-exec waits for DDMP, stops the scheduler and prints no more
        time.sleep(10)
        return quit_simh('HALT TENEX')

    # -- images: the packs of a seed install (no host table on them)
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
        files = sorted(f for f in os.listdir(m) if f.startswith('pack') or f == 'tenex-end')
        members = [('media/' + f, os.path.join(m, f)) for f in files]
        import subprocess
        r = subprocess.run(['git', 'rev-parse', '--short=12', 'HEAD'], cwd=self.zoo(), capture_output=True, text=True)
        return members, {'built_from': {'tenex-zoo': r.stdout.strip(), 'monitor': 'seed/%s' % node.get('system'),
                                        'host_table': 'assembled into the monitor (utah-10/src/hosts.txt)'}}

    def image_install(self, node, stage, entry):
        sm = os.path.join(stage, 'media')
        packs = sorted(os.listdir(sm))
        if 'pack0.rp02' not in packs or 'pack1.rp02' not in packs:
            return False, 'the image has no pack0.rp02 and pack1.rp02: not one of utah-10'
        m = self.media(node)
        os.makedirs(m, exist_ok=True)
        for f in ('installed-mon', 'boot-mon'):
            if os.path.exists(os.path.join(m, f)):
                os.unlink(os.path.join(m, f))
        for f in os.listdir(m):
            if f.startswith('pack') or f == 'tenex-end':
                os.unlink(os.path.join(m, f))
        for f in packs:
            os.replace(os.path.join(sm, f), os.path.join(m, f))
        mark_image(node, entry)
        open(os.path.join(m, 'installed-mon'), 'w').write(self.seed(node) + '\n')
        return True, '%d files (packs) in %s' % (len(packs), m)
