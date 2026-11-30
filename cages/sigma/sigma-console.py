#!/usr/bin/env python3
"""Console side of the Sigma cage: boot CP-V and then relay the console.

SIMH is started with `set console telnet=127.0.0.1:PORT`; it waits for this
connection before it boots.  We answer the CP-V boot questions, enable online
users, start the batch queue, write the ready file, and then become a small
console relay so `arpa console` still works.
"""

import argparse
import datetime
import os
import re
import select
import signal
import socket
import sys
import time


class Console:
    def __init__(self, port, log):
        self.sock = None
        self.log = open(log, 'wb') if log else None
        self.buf = b''
        self.running = True
        for _ in range(300):
            try:
                self.sock = socket.create_connection(('127.0.0.1', port), 1)
                break
            except OSError:
                time.sleep(0.1)
        if self.sock is None:
            raise RuntimeError('no console telnet listener on 127.0.0.1:%d' % port)
        self.sock.setblocking(False)

    def read(self, timeout=0.2):
        if self.sock is None:
            return b''
        r, _, _ = select.select([self.sock], [], [], timeout)
        if self.sock not in r:
            return b''
        try:
            data = self.sock.recv(4096)
        except BlockingIOError:
            return b''
        if not data:
            self.running = False
            return b''
        self.buf += data
        if self.log:
            self.log.write(data)
            self.log.flush()
        os.write(1, data)
        return data

    def wait(self, pattern, timeout):
        rx = re.compile(pattern, re.I | re.S)
        end = time.time() + timeout
        while time.time() < end:
            if rx.search(self.buf.decode('latin-1', 'replace')):
                return True
            self.read(0.2)
            if not self.running:
                return False
        return False

    def match(self, patterns, timeout):
        """Wait for one of PATTERNS; consume through the match and return it."""
        rx = re.compile('|'.join(patterns), re.I | re.S)
        end = time.time() + timeout
        while time.time() < end:
            text = self.buf.decode('latin-1', 'replace')
            m = rx.search(text)
            if m:
                self.buf = self.buf[m.end():]
                return m.group(0)
            self.read(0.2)
            if not self.running:
                return None
        return None

    def send(self, data):
        if self.sock is None:
            return
        if isinstance(data, str):
            data = data.encode('latin-1')
        self.sock.sendall(data)

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if self.log:
            self.log.close()
            self.log = None


def boot(con, date):
    if not con.wait(r'DATE\(MM/DD/YY\)=', 30):
        raise RuntimeError('no DATE prompt')
    con.send(date + '\r')
    if not con.wait(r'TIME\(HH:MM\)=', 20):
        raise RuntimeError('no TIME prompt')
    con.send(datetime.datetime.now().strftime('%H:%M') + '\r')
    if not con.wait(r'DO YOU WANT DELTA \(Y/N\)', 20):
        raise RuntimeError('no DELTA prompt')
    con.send('N\r')
    if not con.wait(r'DO YOU WANT HGP RECONSTRUCTION\(Y/N\)\?', 20):
        raise RuntimeError('no HGP prompt')
    con.send('N\r')
    # The batch-recovery and data-dual questions come in either order and
    # may be skipped on a clean boot.  Answer whichever appears until FILL.
    while True:
        hit = con.match([
            r'ATTEMPT BATCH QUEUE RECOVERY\(Y/N\)\?',
            r'DO YOU WANT ALLOCAT DATA DUAL\(Y/N\)\?',
            r'FILL GHOST INITIATED'], 30)
        if hit is None:
            raise RuntimeError('no FILL ghost prompt')
        if 'FILL' in hit.upper():
            break
        if 'ATTEMPT' in hit.upper():
            con.send('N\r')
        else:
            con.send('Y\r')
    # CP-V operator console: enable timesharing users, start CONTROL and
    # the batch queue.  The prompts are fiddly; the fixed gaps match the
    # tested Sigma boot sequence.
    con.send('\020')
    time.sleep(0.8)
    con.send('ON 107\r')
    time.sleep(0.8)
    con.send('\020')
    time.sleep(0.5)
    con.send('GJOB CONTROL\r')
    time.sleep(0.8)
    con.send('BUM=1\r')
    time.sleep(0.3)
    con.send('END\r')
    time.sleep(0.8)
    con.send('\020')
    time.sleep(0.5)
    con.send('GJOB RBBAT\r')
    if not con.wait(r'GHOST AWAKENED', 40):
        raise RuntimeError('CP-V did not reach GHOST AWAKENED')


def relay(con, control, simh_pid):
    os.set_blocking(0, False)
    ctl = None
    if control:
        try:
            os.unlink(control)
        except FileNotFoundError:
            pass
        ctl = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        ctl.bind(control)
        ctl.listen(5)
    stdin_open = True
    try:
        while con.running:
            fds = [con.sock] + ([0] if stdin_open else []) + ([ctl] if ctl else [])
            r, _, _ = select.select(fds, [], [], 0.5)
            if ctl in r:
                conn, _ = ctl.accept()
                try:
                    cmd = conn.recv(64).strip().lower()
                    if cmd.startswith(b'zap'):
                        con.send('\020ZAP\r')
                    elif cmd.startswith(b'quit'):
                        if simh_pid:
                            try:
                                os.kill(simh_pid, signal.SIGINT)
                            except OSError:
                                pass
                        else:
                            con.send('\005q\r')
                    conn.sendall(b'ok\n')
                except OSError:
                    pass
                finally:
                    conn.close()
            if con.sock in r:
                con.read(0)
            if stdin_open and 0 in r:
                try:
                    data = os.read(0, 4096)
                except BlockingIOError:
                    data = b''
                if not data:
                    stdin_open = False
                else:
                    con.send(data)
    finally:
        if ctl:
            ctl.close()
            try:
                os.unlink(control)
            except OSError:
                pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', type=int, required=True)
    p.add_argument('--ready', required=True)
    p.add_argument('--log')
    p.add_argument('--control')
    p.add_argument('--simh-pid', type=int)
    p.add_argument('--date', default='06/13/86')
    args = p.parse_args()

    con = Console(args.port, args.log)
    try:
        boot(con, args.date)
        open(args.ready, 'w').write('ready\n')
        relay(con, args.control, args.simh_pid)
    except Exception as e:
        print('sigma-console: %s' % e, file=sys.stderr)
        return 1
    finally:
        con.close()
    return 0


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    sys.exit(main())
