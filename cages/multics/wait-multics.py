#!/usr/bin/env python3
"""Wait until DPS8M's HSLA port gives the Multics salutation."""
import socket
import sys
import time

port = int(sys.argv[1])
timeout = int(sys.argv[2]) if len(sys.argv) > 2 else 180
deadline = time.time() + timeout
while time.time() < deadline:
    try:
        s = socket.create_connection(('127.0.0.1', port), 2)
        s.settimeout(2)
        time.sleep(0.2)
        try:
            s.recv(65536)
        except socket.timeout:
            pass
        s.sendall(b'\r')
        out = b''
        end = time.time() + 4
        while time.time() < end:
            try:
                b = s.recv(65536)
                if not b:
                    break
                out += b
            except socket.timeout:
                break
        s.close()
        if b'Multics MR12.8' in out:
            sys.exit(0)
    except OSError:
        pass
    time.sleep(1)
sys.exit(1)
