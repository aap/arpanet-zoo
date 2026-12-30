"""arpa test --pdp11-imp: the ACC LH-DH/11 device test (cages/v6/
pdp11_imp_test.ini: John D. Bruner's, 8 checks, registers, program-driven and
DMA loopback, bus-back, the UDP back end) on our pdp11, offline: two free
UDP ports of this machine in place of the file's fixed ones."""
import os
import re
import socket
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, 'lib'))
import compat                       # noqa: E402,F401  (capture_output= and text= on Python 3.6)


def free_udp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main(pdp11):
    if not os.access(pdp11, os.X_OK):
        print('FAIL pdp11-imp  (no %s: arpa build)' % pdp11)
        return 1
    ini = open(os.path.join(REPO, 'cages', 'v6', 'pdp11_imp_test.ini')).read()
    ini = ini.replace('att imp 12345:localhost:54321', 'att imp %d:localhost:%d' % (free_udp(), free_udp()))
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'imp.ini')
        open(p, 'w').write(ini + '\nexit\n')
        r = subprocess.run([pdp11, p], cwd=d, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=120)
    out = r.stdout + r.stderr
    n = len(re.findall(r'\*\* PASSED', out))
    bad = re.findall(r'Assertion failed[^\n]*', out)
    ok = n == 8 and not bad
    print('%s pdp11-imp  (%d of 8 PASSED%s)' % ('PASS' if ok else 'FAIL', n, '; ' + bad[0] if bad else ''))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
