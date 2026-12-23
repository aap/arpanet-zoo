"""Python 3.6 support: what arpa uses of 3.7 and later, given to 3.6.

Imported for its effect by arpazoo and netbuild before anything else uses
subprocess.  On 3.7 and later it does nothing.  On 3.6 (Ubuntu 18.04, the
small ARM boards that come with it) it gives

* subprocess.run / Popen / check_output the keywords capture_output= and
  text= (3.7): capture_output=True is stdout=stderr=PIPE, text= is
  universal_newlines=;
* http.server.ThreadingHTTPServer (3.7);
* utf8_locale(): a UTF-8 locale instead of C/POSIX, as 3.7 does (PEP 538);
* line_buffered(stream): sys.stdout.reconfigure(line_buffering=True) (3.7)
  where there is one, else the same stream wrapped anew.

Everything else arpa needs is in 3.6 (f-strings, dicts in insertion order).
"""

import http.server
import io
import os
import socketserver
import subprocess
import sys

OLD = sys.version_info < (3, 7)


def _fix(kw):
    if kw.pop('capture_output', False):
        if kw.get('stdout') is not None or kw.get('stderr') is not None:
            raise ValueError('stdout and stderr arguments may not be used with capture_output.')
        kw['stdout'] = subprocess.PIPE
        kw['stderr'] = subprocess.PIPE
    elif 'capture_output' in kw:
        del kw['capture_output']
    if 'text' in kw:
        t = kw.pop('text')
        if t is not None:
            kw['universal_newlines'] = t
    return kw


if OLD:
    _Popen = subprocess.Popen

    class Popen(_Popen):
        def __init__(self, *args, **kw):
            _Popen.__init__(self, *args, **_fix(kw))

    _run = subprocess.run

    def run(*args, **kw):
        return _run(*args, **_fix(kw))

    _check_output = subprocess.check_output

    def check_output(*args, **kw):
        return _check_output(*args, **_fix(kw))

    subprocess.Popen = Popen
    subprocess.run = run
    subprocess.check_output = check_output

    if not hasattr(http.server, 'ThreadingHTTPServer'):
        class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
        http.server.ThreadingHTTPServer = ThreadingHTTPServer


def utf8_locale_env():
    """What utf8_locale sets: {'LC_CTYPE': 'C.UTF-8', ...} on 3.6 in an ASCII
    locale (the locale is also set for this process), else {}.  For a
    program that starts another arpa and wants to spare it the second start
    (the remote agent)."""
    if not OLD or os.environ.get('ARPA_LOCALE_COERCED'):
        return {}
    import codecs
    import locale
    try:
        if codecs.lookup(locale.getpreferredencoding(False)).name != 'ascii':
            return {}
    except LookupError:
        return {}
    for loc in ('C.UTF-8', 'C.utf8', 'en_US.UTF-8'):
        try:
            locale.setlocale(locale.LC_CTYPE, loc)
        except locale.Error:
            continue
        env = {'LC_CTYPE': loc, 'ARPA_LOCALE_COERCED': '1'}
        if os.environ.get('LC_ALL'):
            env['LC_ALL'] = loc
        return env
    return {}


def utf8_locale():
    """Python 3.7 and later run in a UTF-8 locale when the locale is C or
    POSIX (PEP 538: an ssh session or cron job without LANG); 3.6 does not,
    and then reads and writes text files as ASCII, which the description
    and the logs are not.  On 3.6 with an ASCII locale this sets LC_CTYPE
    (and LC_ALL, if set) to C.UTF-8 and runs the same program again; the
    child processes (cages, helpers, tmux) inherit it.  Call it at the start
    of a program, before anything is read."""
    env = utf8_locale_env()
    if env:
        os.environ.update(env)
        sys.stdout.flush()
        sys.stderr.flush()
        os.execv(sys.executable, [sys.executable] + sys.argv)


def line_buffered(stream):
    """The stream, line-buffered: sys.stdout = line_buffered(sys.stdout)."""
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(line_buffering=True)
        return stream
    try:
        return io.TextIOWrapper(stream.detach(), encoding=stream.encoding, errors=stream.errors,
                                line_buffering=True)
    except (AttributeError, ValueError, io.UnsupportedOperation):
        return stream
