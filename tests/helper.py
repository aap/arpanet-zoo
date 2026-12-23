#!/usr/bin/env python3
"""tests/helper.py: the web page's helper on another machine, offline
(arpa test --helper).

The helper (lib/arparemote.py Helper and serve: one long-lived `arpa _serve`
per machine over one ssh connection) is run with the "ssh" replaced by a
local shell, in a copy of the program (tests/external.py's Sandbox) whose
description has a second machine, "far", with an IMP that does not run.
Checks: the helper starts and answers (ping, status, screen, keys, logs);
it is one process for many questions; a helper killed is started again by
the next question; a stopped one leaves no process behind; one idle longer
than ARPA_SERVE_IDLE ends by itself; a machine whose ssh fails or hangs is
Unreachable within the start timeout and not tried again before RETRY; a
connection that stops answering is given up after the call's timeout.
PASS/FAIL lines like arpa test."""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import external  # noqa: E402  (its Sandbox and check)

check = external.check
OFF = 4500


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def gone(pid, t):
    end = time.time() + t
    while time.time() < end:
        if not alive(pid):
            return True
        time.sleep(0.2)
    return not alive(pid)


def main():
    S = external.Sandbox()
    try:
        far_run = os.path.join(S.dir, 'far-run')
        mach = {'here': {'control': True, 'address': '127.0.0.1'},
                'far': {'ssh': 'far.invalid', 'address': '127.0.0.1', 'repo': S.repo, 'runtime': far_run,
                        'python': sys.executable}}
        S.write_local(dict(S.base_local, portoffset=OFF, machines=mach, imps=[{'number': 6, 'machine': 'far'}]))
        os.environ.pop('ARPA_NETWORK', None)
        os.environ['ARPA_MACHINE'] = 'here'
        os.environ['ARPA_RUN'] = S.run
        os.environ['ARPA_SERVE_IDLE'] = '4'
        os.environ['ARPA_LINKS'] = os.path.join(S.dir, 'no-links.json')
        sys.path.insert(0, os.path.join(S.repo, 'lib'))
        import arpazoo as Z
        import arparemote as R
        net = Z.Net()
        # the "ssh": the remote command run by a local shell (as ssh runs it there)
        launch = {'argv': None}
        R.Remote.ssh_argv = lambda self, cmd, tty=False: launch['argv'] or ['sh', '-c', cmd]
        R.enable_helpers()
        h = R.helper('far')

        try:
            p1 = h.call(net, 'ping')['pid']
            st = h.call(net, 'status', ids=['imp6'])
            ok = st and st[0]['id'] == 'imp6' and st[0]['state'] == 'down' and \
                any('no process' in e for e in st[0]['evidence'])
            check('helper-status', ok, str(st)[:300])
            sc = h.call(net, 'screen', window='imp6', known=None, wait=0)
            check('helper-screen', sc.get('missing') and sc.get('rhash'), str(sc)[:200])
            t0 = time.time()
            sc2 = h.call(net, 'screen', window='imp6', known=sc['rhash'], wait=1.5, timeout=10)
            check('helper-screen-longpoll', sc2['rhash'] == sc['rhash'] and time.time() - t0 >= 1.4, str(sc2)[:200])
            k = h.call(net, 'keys', window='imp6', hex='0d', delay=0)
            check('helper-keys', k == {'sent': 1}, str(k))
            # the log mirror: what grew, from the size the mirror has
            nd = os.path.join(far_run, 'nodes', 'imp6')
            os.makedirs(nd, exist_ok=True)
            with open(os.path.join(nd, 'console.log'), 'w') as f:
                f.write('line one\n')
            n6 = net.find('imp6')
            spec = R.logs_spec([n6], os.path.join(far_run, 'nodes'))
            R.logs_apply([n6], h.call(net, 'logs', spec=spec))
            with open(os.path.join(nd, 'console.log'), 'a') as f:
                f.write('line two\n')
            spec2 = R.logs_spec([n6], os.path.join(far_run, 'nodes'))
            got = h.call(net, 'logs', spec=spec2)
            R.logs_apply([n6], got)
            mirror = open(os.path.join(n6.dir, 'console.log')).read()
            check('helper-logs', mirror == 'line one\nline two\n' and
                  list(got.values())[0][0] == len('line one\n'), repr(mirror) + str(got)[:200])
            p2 = h.call(net, 'ping')['pid']
            check('helper-one-process', p1 == p2 and alive(p1), '%s %s' % (p1, p2))
            # killed (a dropped connection): the next question starts a new one
            h.p.kill()
            time.sleep(0.5)
            try:
                h.call(net, 'ping')
            except R.Unreachable:
                pass                 # (the question that found it dead may fail)
            time.sleep(2.2)
            p3 = h.call(net, 'ping')['pid']
            check('helper-restarted', p3 != p1 and alive(p3) and gone(p1, 5), '%s -> %s' % (p1, p3))
            # stopped: nothing left behind
            h.stop()
            check('helper-no-orphan', gone(p3, 5), 'pid %d still there' % p3)
            # idle: it ends by itself (the control's pings come every PING s, longer than 4 s)
            p4 = h.call(net, 'ping')['pid']
            check('helper-idle-ends', gone(p4, 12), 'pid %d still there after 12 s' % p4)
            h.stop()
        except R.Unreachable as e:
            check('helper-status', False, 'Unreachable: %s %s' % (e, list(h.stderr)))

        # a machine whose ssh fails, one that hangs, one that stops answering
        R.HELLO = 3
        h2 = R.Helper('far')
        launch['argv'] = ['sh', '-c', 'echo "ssh: connect to host far.invalid port 22: No route to host" >&2; exit 255']
        t0 = time.time()
        try:
            h2.call(net, 'ping')
            check('unreachable-fails', False, 'answered')
        except R.Unreachable as e:
            check('unreachable-fails', time.time() - t0 < 5 and 'No route to host' in str(e), str(e))
        t0 = time.time()
        try:
            h2.call(net, 'ping')
            check('unreachable-not-again', False, 'answered')
        except R.Unreachable as e:
            check('unreachable-not-again', time.time() - t0 < 0.5 and 'next try' in str(e), str(e))
        h3 = R.Helper('far')
        launch['argv'] = ['sh', '-c', 'sleep 30']
        t0 = time.time()
        try:
            h3.call(net, 'ping')
            check('unreachable-hangs', False, 'answered')
        except R.Unreachable as e:
            check('unreachable-hangs', 2.5 < time.time() - t0 < 6, '%.1f s: %s' % (time.time() - t0, e))
        h4 = R.Helper('far')
        launch['argv'] = ['sh', '-c', 'echo \'{"hello": 1}\'; exec sleep 30']
        try:
            h4.call(net, 'ping', timeout=2)
            check('stalled-given-up', False, 'answered')
        except R.Unreachable as e:
            time.sleep(0.5)
            check('stalled-given-up', 'no answer within 2 s' in str(e) and h4.p is not None and
                  h4.p.poll() is not None, '%s; process %s' % (e, h4.p and h4.p.poll()))
        for x in (h2, h3, h4):
            x.stop()
    finally:
        S.close()
    bad = sum(1 for _, ok in external.RESULTS if not ok)
    print('%d PASS, %d FAIL' % (len(external.RESULTS) - bad, bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
