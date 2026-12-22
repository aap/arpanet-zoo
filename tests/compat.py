#!/usr/bin/env python3
"""arpa test --compat: what a small, older machine needs (Ubuntu 18.04 on an
ARM board: Python 3.6, tmux 2.6, simh built without SDL), offline:

* lib/compat.py: subprocess's capture_output= and text=,
  http.server.ThreadingHTTPServer (on 3.7 and later Python's own);
* Tmux.send without tmux's send-keys -H (before tmux 3.0): every byte
  reaches the window unchanged, through a paste buffer;
* PtyConsole (the ITS and WAITS cages' private boots): the WRU character
  stops a simulator that takes it as a signal (simh without SDL makes it
  the terminal's VINTR), which needs the pty as its controlling terminal.

PASS/FAIL lines like arpa test."""

import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
import arpazoo as Z  # noqa: E402  (imports compat)
import compat  # noqa: E402

RESULTS = []


def result(name, ok, why=''):
    RESULTS.append((name, ok))
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': ' + why), flush=True)


def subprocess_keywords():
    r = subprocess.run([sys.executable, '-c', 'import sys; print("out"); print("err", file=sys.stderr)'],
                       capture_output=True, text=True)
    result('subprocess-capture-output-text', r.stdout == 'out\n' and r.stderr == 'err\n',
           repr((r.stdout, r.stderr)))
    r = subprocess.run(['cat'], input=b'\x00\xff', capture_output=True)
    result('subprocess-capture-output-bytes', r.stdout == b'\x00\xff', repr(r.stdout))
    p = subprocess.Popen(['echo', 'x'], stdout=subprocess.PIPE, text=True)
    out = p.communicate()[0]
    result('popen-text', out == 'x\n', repr(out))
    import http.server
    result('threading-http-server', hasattr(http.server, 'ThreadingHTTPServer'))
    sys.stdout = compat.line_buffered(sys.stdout)     # (as tools/its-build does)
    result('line-buffered-stdout', sys.stdout.line_buffering, repr(sys.stdout))


def tmux_send(t):
    if not shutil.which('tmux'):
        result('tmux-send-without-H', False, 'no tmux here')
        return
    sock = os.path.join(t, 'tmux.sock')
    tm = Z.Tmux(sock)
    out = os.path.join(t, 'keys.out')
    try:
        tm.ensure()
        # a window that records every byte typed into it, raw
        tm.new_window('rec', t, 'stty raw -echo; exec dd bs=1 of=%s 2>/dev/null' % out)
        time.sleep(1)
        data = bytes([3, 0o34, 5, 13, 10, 27, 127, 9]) + b'LOGIN GUEST SECRET 1\r' + b'"$; |\\'
        Z.Tmux.old = True              # as with tmux 2.6, whatever this one is
        for b in data:
            tm.send('rec', bytes([b]))
        tm.send('rec', b'END')
        end = time.time() + 10
        got = b''
        while time.time() < end:
            got = open(out, 'rb').read() if os.path.exists(out) else b''
            if got.endswith(b'END'):
                break
            time.sleep(0.2)
        result('tmux-send-without-H', got == data + b'END', repr(got))
        r = tm.cmd('list-buffers')
        result('tmux-send-leaves-no-buffers', 'arpa-keys' not in r.stdout, r.stdout)
    finally:
        Z.Tmux.old = False
        subprocess.run(['tmux', '-S', sock, 'kill-server'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)


# a "simulator" as simh is on Unix when built without SDL: the WRU character
# is the terminal's VINTR (signals on), and it stops on SIGINT
FAKE_SIMH = r'''
import os, signal, sys, termios, time
a = termios.tcgetattr(0)
a[3] = (a[3] & ~(termios.ECHO | termios.ICANON)) | termios.ISIG
a[6][termios.VINTR] = b'\x1c'
termios.tcsetattr(0, termios.TCSANOW, a)
def stop(*_):
    os.write(1, b'\r\nSimulation stopped\r\nsim> ')
    time.sleep(2)
    sys.exit(0)
signal.signal(signal.SIGINT, stop)
os.write(1, b'running\r\n')
time.sleep(30)
'''


def pty_wru(t):
    fake = os.path.join(t, 'fake-simh.py')
    open(fake, 'w').write(FAKE_SIMH)
    con = Z.PtyConsole([sys.executable, fake], t, os.path.join(t, 'fake-simh.log'))
    try:
        ok = con.wait('running', 10) and con.simh_prompt(b'\034')
        result('pty-console-wru-stops-simh', bool(ok), repr(con.text(since=0)[-200:]))
    finally:
        con.kill()


def main():
    t = tempfile.mkdtemp(prefix='arpa-compat-test-', dir=os.environ.get('TMPDIR', '/var/tmp'))
    try:
        print('Python %s, %s' % (sys.version.split()[0], subprocess.run(
            ['tmux', '-V'], capture_output=True, text=True).stdout.strip() if shutil.which('tmux') else 'no tmux'))
        subprocess_keywords()
        tmux_send(t)
        pty_wru(t)
    finally:
        shutil.rmtree(t, ignore_errors=True)
    n = sum(1 for _, ok in RESULTS if ok)
    print('%d/%d PASS' % (n, len(RESULTS)))
    return 0 if n == len(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
