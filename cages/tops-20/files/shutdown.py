#!/usr/bin/env python3
# shutdown.py [PORT]: shut UTAH-20 down through one of its terminal lines
# (telnet port 12349+PORTOFFSET): log in as OPERATOR, ENABLE, ^ECEASE +0:0:1.
# The simulator itself stays; its do-file leaves it at "Shutdown complete".
import os, socket, sys, time
port = int(sys.argv[1]) if len(sys.argv) > 1 else 12349 + int(os.environ.get('PORTOFFSET', '0'))
s = socket.create_connection(('127.0.0.1', port), timeout=10)
def say(text, wait):
    for c in text:
        s.sendall(c.encode('latin1')); time.sleep(0.05)
    end = time.time() + wait; got = b''
    s.settimeout(1)
    while time.time() < end:
        try:
            d = s.recv(4096)
            if not d: break
            got += d
        except socket.timeout:
            pass
    return got.decode('latin1', 'replace')
say('\r', 3)
say('\x03', 4)
say('LOGIN OPERATOR OPERATOR\r', 10)
say('ENABLE\r', 4)
out = say('\x05CEASE +0:0:1\r', 15)
print('[System down]' in out and 'shutdown requested' or 'no "[System down]" seen: ' + repr(out[-200:]))
s.close()
