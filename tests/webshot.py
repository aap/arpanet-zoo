"""webshot: drive headless Chromium over --remote-debugging-pipe (standard
library only) to look at arpa web: screenshots after the page has really
loaded its data, JavaScript evaluated in the page, console messages and
exceptions collected.

    python3 tests/webshot.py URL OUT.png [--size 1600x1000] [--wait 6]
            [--js 'expression' ...] [--keys 'text\\r' ...] [--after 2]

Each --js is evaluated in order (awaiting promises), with --after seconds
between them and before the shot.  Prints the console errors it saw and
exits 1 when there were any.  Also usable as a module (Browser).
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time


class Browser:
    def __init__(self, width=1600, height=1000, profile=None):
        self.profile = profile or tempfile.mkdtemp(prefix='webshot-', dir=os.environ.get('WEBSHOT_TMP'))
        self.own_profile = profile is None
        r_out, w_out = os.pipe()      # chromium -> us   (its fd 4)
        r_in, w_in = os.pipe()        # us -> chromium   (its fd 3)
        # out of the way of 3 and 4, so that the shell's redirections cannot clash
        import fcntl
        hi = [fcntl.fcntl(fd, fcntl.F_DUPFD, 20) for fd in (r_in, w_out)]
        os.close(r_in)
        os.close(w_out)
        r_in, w_out = hi
        exe = shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
        if not exe:
            raise RuntimeError('no chromium')
        # the pipe must be the browser's fds 3 (in) and 4 (out): a small exec wrapper sets that up
        argv = [exe, '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
                '--remote-debugging-pipe', '--user-data-dir=' + self.profile, '--no-first-run',
                '--window-size=%d,%d' % (width, height), 'about:blank']
        self.proc = subprocess.Popen(
            [sys.executable, '-c', 'import os, sys; a, b = int(sys.argv[1]), int(sys.argv[2]); '
             'os.dup2(a, 3); os.dup2(b, 4); os.close(a); os.close(b); os.execvp(sys.argv[3], sys.argv[3:])',
             str(r_in), str(w_out)] + argv,
            pass_fds=(r_in, w_out), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r_in)
        os.close(w_out)
        self.wf = os.fdopen(w_in, 'wb', buffering=0)
        self.rf = os.fdopen(r_out, 'rb', buffering=0)
        self.n = 0
        self.lock = threading.Lock()
        self.replies = {}
        self.events = []
        self.cond = threading.Condition()
        threading.Thread(target=self._reader, daemon=True).start()
        self.width, self.height = width, height
        self.session = None

    def _reader(self):
        buf = b''
        while True:
            b = self.rf.read(65536)
            if not b:
                with self.cond:
                    self.cond.notify_all()
                return
            buf += b
            while b'\0' in buf:
                msg, buf = buf.split(b'\0', 1)
                m = json.loads(msg)
                with self.cond:
                    if 'id' in m:
                        self.replies[m['id']] = m
                    else:
                        self.events.append(m)
                    self.cond.notify_all()

    def send(self, method, params=None, session=True, timeout=60):
        with self.lock:
            self.n += 1
            i = self.n
        m = {'id': i, 'method': method, 'params': params or {}}
        if session and self.session:
            m['sessionId'] = self.session
        self.wf.write(json.dumps(m).encode() + b'\0')
        end = time.time() + timeout
        with self.cond:
            while i not in self.replies:
                if time.time() > end or self.proc.poll() is not None:
                    raise RuntimeError('no reply to %s' % method)
                self.cond.wait(0.5)
            r = self.replies.pop(i)
        if 'error' in r:
            raise RuntimeError('%s: %s' % (method, r['error']))
        return r.get('result', {})

    def open(self, url):
        t = self.send('Target.createTarget', {'url': 'about:blank'}, session=False)
        a = self.send('Target.attachToTarget', {'targetId': t['targetId'], 'flatten': True}, session=False)
        self.session = a['sessionId']
        self.send('Page.enable')
        self.send('Runtime.enable')
        self.send('Log.enable')
        self.send('Emulation.setDeviceMetricsOverride', {'width': self.width, 'height': self.height,
                                                          'deviceScaleFactor': 1, 'mobile': False})
        self.send('Page.navigate', {'url': url})

    def eval(self, expr, timeout=60):
        r = self.send('Runtime.evaluate', {'expression': expr, 'awaitPromise': True, 'returnByValue': True},
                      timeout=timeout)
        if 'exceptionDetails' in r:
            raise RuntimeError('page: %s' % json.dumps(r['exceptionDetails'])[:500])
        return r.get('result', {}).get('value')

    def keys(self, text, delay=0.05):
        """Type TEXT as key presses into the focused element (\r = RETURN,
        \x1b = ESC, other control characters as control-letter)."""
        special = {'\r': ('Enter', 13), '\x1b': ('Escape', 27), '\t': ('Tab', 9), '\x7f': ('Backspace', 8)}
        for ch in text:
            if ch in special:
                k, code = special[ch]
                ev = {'key': k, 'code': k, 'windowsVirtualKeyCode': code}
                if ch == '\r':
                    ev['text'] = '\r'          # so that RETURN also submits a form
            elif ord(ch) < 32:
                k = chr(ord(ch) + 96)
                ev = {'key': k, 'code': 'Key' + k.upper(), 'windowsVirtualKeyCode': ord(k.upper()), 'modifiers': 2}
            else:
                ev = {'key': ch, 'text': ch}
            self.send('Input.dispatchKeyEvent', dict(ev, type='keyDown'))
            self.send('Input.dispatchKeyEvent', dict(ev, type='keyUp'))
            time.sleep(delay)

    def shot(self, path):
        r = self.send('Page.captureScreenshot', {'format': 'png'})
        with open(path, 'wb') as f:
            f.write(base64.b64decode(r['data']))

    def errors(self):
        out = []
        with self.cond:
            ev = list(self.events)
        for e in ev:
            if e.get('method') == 'Runtime.exceptionThrown':
                d = e['params']['exceptionDetails']
                out.append('exception: %s %s' % (d.get('text'), (d.get('exception') or {}).get('description', '')))
            elif e.get('method') == 'Runtime.consoleAPICalled' and e['params']['type'] in ('error', 'assert'):
                out.append('console.%s: %s' % (e['params']['type'], ' '.join(
                    str(a.get('value', a.get('description', ''))) for a in e['params']['args'])))
            elif e.get('method') == 'Log.entryAdded' and e['params']['entry']['level'] == 'error':
                en = e['params']['entry']
                out.append('log: %s %s' % (en.get('text'), en.get('url', '')))
        return out

    def close(self):
        try:
            self.send('Browser.close', session=False, timeout=5)
        except Exception:
            pass
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(10)
        if self.own_profile:
            shutil.rmtree(self.profile, ignore_errors=True)


def main(argv):
    args = list(argv)
    size, wait, after, js = '1600x1000', 6.0, 2.0, []
    pos = []
    it = iter(args)
    for a in it:
        if a == '--size':
            size = next(it)
        elif a == '--wait':
            wait = float(next(it))
        elif a == '--after':
            after = float(next(it))
        elif a == '--js':
            js.append(next(it))
        elif a == '--keys':
            js.append(('keys', next(it).encode('latin-1').decode('unicode_escape')))
        else:
            pos.append(a)
    url, out = pos
    w, h = map(int, size.split('x'))
    b = Browser(w, h)
    try:
        b.open(url)
        time.sleep(wait)
        for e in js:
            if isinstance(e, tuple):
                b.keys(e[1])
                time.sleep(after)
                continue
            v = b.eval(e)
            if v is not None:
                print('js: %s' % json.dumps(v)[:300])
            time.sleep(after)
        b.shot(out)
        errs = b.errors()
    finally:
        b.close()
    for e in errs:
        print(e)
    print('%s: %d console error(s)' % (out, len(errs)))
    return 1 if errs else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
