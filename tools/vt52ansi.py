#!/usr/bin/env python3
"""Run a command (by default `arpa telnet bbn-tenex`) in a pty and translate
what it prints from the VT52 escape sequences of EMACS's TECO (its VT100
type uses the VT100's VT52 mode, and ANSI only for scroll regions) into
ANSI ones, for terminals without a VT52 mode (tmux, GNOME Terminal, ...).
xterm needs none of this: it has a VT52 mode, and TECO switches it in.

    vt52ansi.py [COMMAND ARGS...]

The translation (all TECO 886 sends to a VT52 or VT100):
    ESC Y r c   cursor to row r-32, column c-32  -> CSI r;c H
    ESC A B C D up, down, right, left            -> CSI A B C D
    ESC H       home                             -> CSI H
    ESC J, K    erase to end of screen, of line  -> CSI J, CSI K
    ESC I       reverse line feed                -> ESC M
    ESC <       VT52 -> ANSI mode                -> (dropped)
    CSI ? 2 l   ANSI -> VT52 mode                -> (dropped)
    ESC 7, ESC 8, CSI r;r r, CSI n H, ESC D, ESC M  (ANSI, in ANSI mode) pass
"""
import os, pty, select, sys, termios, tty

def translate():
    """a generator-based translator: send bytes in, get bytes out"""
    out = bytearray()
    mode52 = True
    state = 0          # 0 text, 1 after ESC, 2 ESC Y, 3 ESC Y r, 4 in CSI
    row = 0
    csi = bytearray()
    while True:
        b = yield bytes(out)
        out = bytearray()
        for c in b:
            if state == 0:
                if c == 0x1b: state = 1
                else: out.append(c)
            elif state == 1:
                state = 0
                if c == ord('['): state = 4; csi = bytearray()
                elif c == ord('<'): mode52 = False
                elif c == ord('Y') and mode52: state = 2
                elif mode52 and c in b'ABCDHJK':
                    out += b'\x1b[' + bytes([c])
                elif mode52 and c == ord('I'): out += b'\x1bM'
                else: out += bytes([0x1b, c])          # ESC 7, 8, D, M, ...
            elif state == 2:
                row = c - 31; state = 3
            elif state == 3:
                out += b'\x1b[%d;%dH' % (row, c - 31); state = 0
            elif state == 4:
                csi.append(c)
                if 0x40 <= c <= 0x7e:
                    state = 0
                    if bytes(csi) == b'?2l': mode52 = True
                    else: out += b'\x1b[' + csi

def main():
    cmd = sys.argv[1:] or ['arpa', 'telnet', 'bbn-tenex']
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(cmd[0], cmd)
    tr = translate(); next(tr)
    old = termios.tcgetattr(0) if os.isatty(0) else None
    if old: tty.setraw(0)
    try:
        while True:
            r, _, _ = select.select([0, fd], [], [])
            if fd in r:
                try: b = os.read(fd, 4096)
                except OSError: break
                if not b: break
                os.write(1, tr.send(b))
            if 0 in r:
                b = os.read(0, 1024)
                if not b: break
                os.write(fd, b)
    finally:
        if old: termios.tcsetattr(0, termios.TCSADRAIN, old)

if __name__ == '__main__':
    main()
