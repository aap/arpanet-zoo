"""What tools/its-build and tools/tenex-build share: 36-bit words in the
file formats of Linux and on the net, the TELNET session (linux-ncp's
ncp-telnet in a pty, as `arpa telnet`) and FTP (ncp-ftp, as `arpa ftp`).
doc/its-build.md and doc/tenex-build.md."""

import os
import pty
import re
import select
import signal
import subprocess
import sys
import time

import compat  # noqa: F401  (Python 3.6, lib/compat.py)

HERE = os.path.dirname(os.path.realpath(__file__))
ARPA = os.path.join(os.path.dirname(HERE), 'arpa')
M36 = 0o777777777777


class Failure(Exception):
    pass


# ---------------------------------------------------------------------------
# Word formats.  read_wits/write_wits are _tools/pdp6common.c's readwits and
# writewits of the nts repository, octet for octet: the same words give the
# same file as the owner's tools write.

def read_wits(b):
    """Evacuate-format octets -> 36-bit words (a final partial word is
    padded as readwits pads it, with 0177)."""
    words = []
    i, n = 0, len(b)
    eof = False
    leftover = None
    while not eof:
        w, bits = 0, 0
        if leftover is not None:
            w, bits, leftover = leftover, 7, None
        while bits < 36:
            if i < n:
                o = b[i]
                i += 1
            else:
                o = -1
                eof = True
                if bits == 0:
                    return words
            seq = ()
            if o == 0o12:
                seq = (0o15, 0o12)
            elif o == 0o15:
                seq = (0o12,)
            elif o <= 0o176:
                seq = (o & 0o177,)
            elif o == 0o177:
                seq = (0o177, 7)
            elif o == 0o207:
                seq = (0o177, 0o177)
            elif o == 0o212:
                seq = (0o177, 0o15)
            elif o == 0o215:
                seq = (0o177, 0o12)
            elif o <= 0o355:
                seq = (0o177, o - 0o200)
            elif o == 0o356:
                seq = (0o15,)
            elif o == 0o357:
                seq = (0o177,)
            else:
                if bits:
                    raise ValueError('not a 36-bit file (evacuate format): octet %d' % (i - 1))
                w = o & 0o17
                for k in range(4):
                    w = (w << 8) | (b[i + k] if i + k < n else 0)
                i += 4
                bits = 36
            for x in seq:
                w = (w << 7) | x
                bits += 7
            if bits == 35:
                w <<= 1
                bits += 1
            elif bits == 42:
                leftover = w & 0o177
                w = (w >> 7) << 1
        words.append(w & M36)
    return words


def write_wits(words, text=False):
    """36-bit words -> evacuate-format octets (writewits).  TEXT: the
    padding of the last word (rubouts, as readwits pads, or ^C or ^@ as ITS
    pads) is left out, so that a text file comes back as it went."""
    items = []
    for w in words:
        if w & 1:
            items.append(('w', w))
        else:
            items += [('c', (w >> sh) & 0o177) for sh in (29, 22, 15, 8, 1)]
    if text and words and not words[-1] & 1:
        n = 0
        while n < 5 and items and items[-1][0] == 'c' and items[-1][1] in (0o177, 0o3, 0):
            items.pop()
            n += 1
    out = bytearray()
    prev = -1

    def flush():
        nonlocal prev
        if prev == 0o15:
            out.append(0o356)
        elif prev == 0o177:
            out.append(0o357)
        prev = -1

    for kind, v in items:
        if kind == 'w':
            flush()
            out += bytes([0o360 | (v >> 32) & 0o17, (v >> 24) & 0o377, (v >> 16) & 0o377,
                          (v >> 8) & 0o377, v & 0o377])
            continue
        b = v
        while True:
            if prev == 0o15:
                prev = -1
                if b == 0o12:
                    out.append(0o12)
                else:
                    out.append(0o356)
                    continue
            elif prev == 0o177:
                prev = -1
                if b == 7:
                    out.append(0o177)
                elif b == 0o12:
                    out.append(0o215)
                elif b == 0o15:
                    out.append(0o212)
                elif b == 0o177:
                    out.append(0o207)
                elif b <= 0o155:
                    out.append(b + 0o200)
                else:
                    out.append(0o357)
                    continue
            elif b in (0o15, 0o177):
                prev = b
            elif b == 0o12:
                out.append(0o15)
            else:
                out.append(b)
            break
    flush()
    return bytes(out)


def words_to_net(words):
    """36-bit words -> the octets of a BYTE 36 transfer: nine for two words,
    an odd last word in five (its last four bits zero)."""
    out = bytearray()
    for k in range(0, len(words), 2):
        if k + 1 < len(words):
            out += ((words[k] << 36) | words[k + 1]).to_bytes(9, 'big')
        else:
            out += (words[k] << 4).to_bytes(5, 'big')
    return bytes(out)


def net_to_words(b):
    words = []
    for k in range(0, len(b) - len(b) % 9, 9):
        v = int.from_bytes(b[k:k + 9], 'big')
        words += [v >> 36, v & M36]
    if len(b) % 9 >= 5:
        words.append(int.from_bytes(b[len(b) - len(b) % 9:][:5], 'big') >> 4)
    return words


def read_a5(b):
    """Five octets a word, 7+7+7+7+8 bits (the low bit of the word in the
    top bit of the fifth): TENEX's own files as DUMPER, tenex-zoo's
    mini-dumper and cat36 -Wascii have them, and run10 loads.  A short last
    word is filled with zeros."""
    b = bytes(b) + b'\0' * (-len(b) % 5)
    return [(b[i] & 0o177) << 29 | (b[i + 1] & 0o177) << 22 | (b[i + 2] & 0o177) << 15 |
            (b[i + 3] & 0o177) << 8 | (b[i + 4] & 0o177) << 1 | (b[i + 4] >> 7)
            for i in range(0, len(b), 5)]


def write_a5(words):
    out = bytearray()
    for w in words:
        out += bytes([(w >> 29) & 0o177, (w >> 22) & 0o177, (w >> 15) & 0o177,
                      (w >> 8) & 0o177, ((w >> 1) & 0o177) | ((w & 1) << 7)])
    return bytes(out)


def write_oct(words):
    return ''.join('%012o\n' % w for w in words).encode()


def read_oct(b):
    return [int(x, 8) for x in b.decode('ascii').split()]


def text_to_words(b):
    """Plain 7-bit text -> words as TENEX keeps a text file: five characters
    a word, the low bit zero, lines ending in CR LF (a LF without a CR
    before it gets one), the last word filled with NULs."""
    b = re.sub(rb'(?<!\r)\n', b'\r\n', bytes(b))
    b += b'\0' * (-len(b) % 5)
    return [((b[i] << 29) | (b[i + 1] << 22) | (b[i + 2] << 15) | (b[i + 3] << 8) | (b[i + 4] << 1))
            for i in range(0, len(b), 5)]


FORMATS = {
    'its': ('evacuate format of the nts tools and its-build (cat36 -Wits)', write_wits, read_wits),
    'a5': ('five octets a word, 7-7-7-7-8 (cat36 -Wascii, DUMPER, run10)', write_a5, read_a5),
    'oct': ('one word a line, twelve octal digits', write_oct, read_oct),
    'net': ('as FTP BYTE 36 leaves it: nine octets for two words', words_to_net, net_to_words),
}


# ---------------------------------------------------------------------------
# The TELNET session

class Telnet:
    """ncp-telnet (arpa telnet HOST) in a pty: what the host prints is kept in
    buf (and the log); typed text goes a character at a time.  PEER names
    the host's kind in messages."""

    def __init__(self, host, log, verbose=False, peer='the host'):
        self.log = open(log, 'w')
        self.host = host
        self.peer = peer
        self.verbose = verbose
        self.buf = ''
        self.mark = 0
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execv(ARPA, [ARPA, 'telnet', host])

    def pump(self, t=0.2):
        r, _, _ = select.select([self.fd], [], [], t)
        if not r:
            return ''
        try:
            b = os.read(self.fd, 4096)
        except OSError:
            b = b''
        if not b:
            last = [l for l in self.buf.replace('\r', '').split('\n') if l.strip()][-1:]
            raise Failure('the TELNET connection has closed%s (is %s up and on the net? arpa status)' % (
                ': ' + last[0].strip() if last else '', self.host))
        s = re.sub(rb'\xff[\xfb-\xfe].|\xff[\xf0-\xfa]', b'', b).decode('latin-1')
        s = s.replace('\0', '').replace('\177', '')
        self.buf += s
        self.log.write(s.replace('\r', ''))
        self.log.flush()
        if self.verbose:
            sys.stdout.write(s.replace('\r', ''))
            sys.stdout.flush()
        return s

    def expect(self, rx, timeout, what=None):
        r = re.compile(rx)
        end = time.time() + timeout
        while True:
            m = r.search(self.buf, self.mark)
            if m:
                self.mark = m.end()
                return m
            if time.time() > end:
                raise Failure('no %s from %s within %d s (log: %s)' % (what or repr(rx), self.peer, timeout,
                                                                       self.log.name))
            self.pump(0.5)

    def quiet(self, secs=1.0, limit=10):
        end = time.time() + limit
        last = time.time()
        while time.time() < end and time.time() - last < secs:
            if self.pump(0.2):
                last = time.time()

    def type(self, text, stop=None):
        """Type TEXT ($ is altmode) as a person would, a character at a time.
        STOP: a function of what the host printed since the typing began;
        when it says so, the rest is not typed (-> False)."""
        start = len(self.buf)
        for c in text.replace('$', '\x1b'):
            os.write(self.fd, c.encode('latin-1'))
            time.sleep(0.04)
            self.pump(0)
            if stop and stop(self.buf[start:]):
                return False
        return True

    def close(self):
        try:
            os.write(self.fd, b'\x1d')          # ^]: ncp-telnet closes the connection
        except OSError:
            pass
        end = time.time() + 15
        while time.time() < end:
            try:
                pid, _ = os.waitpid(self.pid, os.WNOHANG)
            except ChildProcessError:
                break
            if pid:
                break
            try:
                self.pump(0.3)
            except Failure:
                pass
        else:
            os.kill(self.pid, signal.SIGTERM)
            os.waitpid(self.pid, 0)
        self.log.close()


# ---------------------------------------------------------------------------
# FTP

def ftp(host, login, commands, workdir, timeout=600):
    """Run ncp-ftp in WORKDIR: the LOGIN lines (['user NTS'], or ['login
    GUEST SECRET 1']), TYPE I and BYTE 36, then COMMANDS; -> (ok, transcript)."""
    script = '\n'.join(list(login) + ['type i', 'byte 36'] + list(commands)) + '\nbye\n'
    try:
        r = subprocess.run([ARPA, 'ftp', '-t', str(timeout), host], input=script, cwd=workdir,
                           capture_output=True, text=True, timeout=timeout * 4)
    except subprocess.TimeoutExpired:
        return False, 'ncp-ftp did not end'
    txt = r.stdout + r.stderr
    return r.returncode == 0, txt
