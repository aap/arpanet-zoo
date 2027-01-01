#!/usr/bin/env python3
"""arpa test --images: the image mechanism of lib/arpaimages.py offline (no
simulator, no network beyond loopback): the manifest's checks, archives
that are the same for the same files, sparse unpacking, members that may
not be unpacked, and downloads: whole, resumed after a cut connection
(HTTP Range and file://), from a server that cannot resume, with a wrong
SHA-256, from a missing file.  PASS/FAIL lines like arpa test."""

import http.server
import json
import os
import shutil
import sys
import tarfile
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
import arpaimages as I  # noqa: E402  (imports arpazoo)

RESULTS = []


def result(name, ok, why=''):
    RESULTS.append((name, ok))
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': ' + why), flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    """Serves the files of ROOT; Range when the server is told to; cuts
    a file's first transfer after CUT bytes when asked."""
    root, ranges, cut, cuts_done = None, True, None, set()

    def log_message(self, *a):
        pass

    def do_GET(self):
        p = os.path.join(self.root, os.path.basename(self.path))
        if not os.path.isfile(p):
            self.send_error(404)
            return
        data = open(p, 'rb').read()
        start = 0
        r = self.headers.get('Range')
        if r and self.ranges and r.startswith('bytes='):
            start = int(r[6:].split('-')[0])
            self.send_response(206)
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, len(data) - 1, len(data)))
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.cut and p not in Handler.cuts_done:
            Handler.cuts_done.add(p)
            self.wfile.write(body[:self.cut])
            self.wfile.flush()
            self.connection.shutdown(2)
            return
        self.wfile.write(body)


def server(root, ranges=True, cut=None):
    h = type('H', (Handler,), {'root': root, 'ranges': ranges, 'cut': cut})
    h.cuts_done = set()
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, 'http://127.0.0.1:%d/' % s.server_address[1]


def quiet(*a):
    pass


def main():
    t = tempfile.mkdtemp(prefix='arpa-images-test-', dir=os.environ.get('TMPDIR', '/var/tmp'))
    try:
        run(t)
    finally:
        shutil.rmtree(t, ignore_errors=True)
    n = sum(1 for _, ok in RESULTS if ok)
    print('%d/%d PASS' % (n, len(RESULTS)))
    return 0 if n == len(RESULTS) else 1


def run(t):
    src = os.path.join(t, 'src')
    os.makedirs(os.path.join(src, 'media'))
    # a "disk": 8 MB, mostly zero, a little data in the middle and at the end
    disk = os.path.join(src, 'media', 'pack0.dsk')
    with open(disk, 'wb') as f:
        f.truncate(8 << 20)
        f.seek(3 << 20)
        f.write(os.urandom(5000))
        f.seek((8 << 20) - 10)
        f.write(b'0123456789')
    open(os.path.join(src, 'table.txt'), 'w').write('hosts\n')
    members = [('media/pack0.dsk', disk), ('node/installed-hosts.txt', os.path.join(src, 'table.txt'))]

    # 1. the same files give the same archive
    a1, a2 = os.path.join(t, 'a1.tar.xz'), os.path.join(t, 'a2.tar.xz')
    I.write_archive(members, a1)
    os.utime(disk, (1, 1))                      # another time on disk: the archive does not care
    I.write_archive(list(reversed(members)), a2)
    result('archive-deterministic', I.sha256_file(a1) == I.sha256_file(a2), 'two packs of the same files differ')

    # 2. unpacked sparse, the same bytes
    out = os.path.join(t, 'out')
    I.unpack_archive(a1, {'media': os.path.join(out, 'media'), 'node': os.path.join(out, 'node')})
    got = os.path.join(out, 'media', 'pack0.dsk')
    same = open(got, 'rb').read() == open(disk, 'rb').read()
    st = os.stat(got)
    result('unpack-same-bytes', same and os.path.exists(os.path.join(out, 'node', 'installed-hosts.txt')))
    result('unpack-sparse', st.st_blocks * 512 < 1 << 20,
           '%d bytes allocated for 8 MB with 5 KB of data' % (st.st_blocks * 512))

    # 2b. a member of a zip (an entry with "zip_member": Unix V6's disk in
    # its author's zip), checked by its own SHA-256; and "any_of_cage"
    import zipfile
    zp = os.path.join(t, 'disks.zip')
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('a.dsk', open(disk, 'rb').read())
        z.writestr('b.dsk', b'other')
    e = {'node': 'X', 'file': 'disks.zip', 'zip_member': 'a.dsk', 'as': 'media/v6.dsk',
         'member_sha256': I.sha256_file(disk)}
    zout = os.path.join(t, 'zout')
    I.unpack_archive(zp, {'media': os.path.join(zout, 'media'), 'node': os.path.join(zout, 'node')}, e)
    zgot = os.path.join(zout, 'media', 'v6.dsk')
    zok = open(zgot, 'rb').read() == open(disk, 'rb').read() and os.stat(zgot).st_blocks * 512 < 1 << 20
    try:
        I.unpack_archive(zp, {'media': os.path.join(zout, 'm2'), 'node': os.path.join(zout, 'n2')},
                         dict(e, member_sha256='0' * 64))
        zok = False
        print('   a zip member with the wrong SHA-256 was kept')
    except I.ImageError:
        pass

    class FakeNode(dict):
        name = 'ILL-UNIX'
    anyc = I.entry_for({'images': [dict(e, node='ILLINOIS', any_of_cage='v6')]}, FakeNode(cage='v6'))
    none = I.entry_for({'images': [dict(e, node='ILLINOIS', any_of_cage='v6')]}, FakeNode(cage='elf'))
    # (not for a node of the cage's other system: cages/v6's "v65" has a pack of its own)
    other = I.entry_for({'images': [dict(e, node='ILLINOIS', any_of_cage='v6')]}, FakeNode(cage='v6', system='v65'))
    result('zip-member-and-any-of-cage', zok and anyc is not None and none is None and other is None)

    # 3. members that must not be unpacked
    bad_ok = True
    for name in ('../evil', '/etc/evil', 'media/../../evil', 'other/x', 'media', 'node/./x'):
        try:
            I.member_target(name, {'media': '/m', 'node': '/n'})
            bad_ok = False
            print('   accepted %r' % name)
        except I.ImageError:
            pass
    evil = os.path.join(t, 'evil.tar.xz')
    with tarfile.open(evil, 'w:xz') as tf:
        ti = tarfile.TarInfo('media/link')
        ti.type = tarfile.SYMTYPE
        ti.linkname = '/etc/passwd'
        tf.addfile(ti)
    try:
        I.unpack_archive(evil, {'media': os.path.join(t, 'evil-m'), 'node': os.path.join(t, 'evil-n')})
        bad_ok = False
        print('   a symbolic link was unpacked')
    except I.ImageError:
        pass
    result('unpack-refuses-bad-members', bad_ok)

    # 4. the manifest's checks
    def man(d):
        p = os.path.join(t, 'm.json')
        json.dump(d, open(p, 'w'))
        try:
            I.load_manifest(p)
            return True
        except I.ImageError:
            return False
    good = {'format': I.FORMAT, 'release': 'r1', 'images': [
        {'node': 'X', 'file': 'x.tar.xz', 'size': 1, 'sha256': '0' * 64}]}
    ok = man(good) and not man(dict(good, format='other')) and \
        not man(dict(good, images=[{'node': 'X', 'file': '../x', 'size': 1, 'sha256': '0'}])) and \
        not man(dict(good, images=[{'node': 'X', 'file': 'x'}]))
    result('manifest-checks', ok)
    # the repository's own manifest is valid, every entry (node and variant) named once, published entries only
    try:
        m = I.load_manifest()
        names = [(e['node'].upper(), e.get('variant')) for e in m['images']]
        ok = len(names) == len(set(names)) and all(e.get('publish', True) for e in m['images']) and \
            all(len(e['sha256']) == 64 for e in m['images'])
        result('manifest-of-the-repository', ok, 'duplicate, private or malformed entries')
    except I.ImageError as e:
        result('manifest-of-the-repository', False, str(e))
    # a file name of a release never gets other content (I.release_name)
    class Nd:
        id, name = 'bbn-tenex', 'BBN-TENEX'
    mf = {'release': 'r1', 'images': [{'node': 'BBN-TENEX', 'file': 'bbn-tenex.tar.xz', 'sha256': 'a' * 64}]}
    mf2 = {'release': 'r1', 'images': [{'node': 'BBN-TENEX', 'file': 'bbn-tenex-2.tar.xz', 'sha256': 'b' * 64}]}
    got = (I.release_name(mf, Nd, 'r1', 'a' * 64), I.release_name(mf, Nd, 'r1', 'b' * 64),
           I.release_name(mf2, Nd, 'r1', 'c' * 64), I.release_name(mf2, Nd, 'r2', 'c' * 64),
           I.release_name({'images': []}, Nd, 'r1', 'c' * 64))
    result('release-file-names', got == ('bbn-tenex.tar.xz', 'bbn-tenex-2.tar.xz', 'bbn-tenex-3.tar.xz',
                                         'bbn-tenex.tar.xz', 'bbn-tenex.tar.xz'), str(got))

    class Net:
        def __init__(self, s=None):
            self.s = s or {}

        def setting(self, cage, key, default=None):
            return self.s.get(cage, {}).get(key, default)
    e = {'node': 'X', 'file': 'a b.tar.xz', 'size': 1, 'sha256': '0'}
    old = os.environ.pop('ARPA_IMAGES_URL', None)
    try:
        u1 = I.url_of(Net(), {'release': 'r1'}, e)
        u2 = I.url_of(Net({'images': {'base_url': 'http://h/x/{release}'}}), {'release': 'r1'}, e)
        os.environ['ARPA_IMAGES_URL'] = '/srv/imgs'
        u3 = I.url_of(Net({'images': {'base_url': 'http://h/'}}), {'release': 'r1'}, dict(e, release='r2'))
    finally:
        os.environ.pop('ARPA_IMAGES_URL', None)
        if old is not None:
            os.environ['ARPA_IMAGES_URL'] = old
    result('base-url', u1 == 'https://github.com/aap/arpanet-zoo/releases/download/r1/a%20b.tar.xz' and
           u2 == 'http://h/x/r1/a%20b.tar.xz' and u3 == 'file:///srv/imgs/a%20b.tar.xz', '%s %s %s' % (u1, u2, u3))

    # an image not yet in its release ("uploaded": false): refused from the
    # manifest's base, fetched from a directory given instead
    old = os.environ.pop('ARPA_IMAGES_URL', None)
    try:
        nu = dict(e, uploaded=False)
        w1 = I.not_uploaded(Net(), {'release': 'r1'}, nu)
        w2 = I.not_uploaded(Net(), {'release': 'r1'}, nu, base='/srv/imgs')
        w3 = I.not_uploaded(Net({'images': {'base_url': 'http://h/'}}), {'release': 'r1'}, nu)
        os.environ['ARPA_IMAGES_URL'] = '/srv/imgs'
        w4 = I.not_uploaded(Net(), {'release': 'r1'}, nu)
        w5 = I.not_uploaded(Net(), {'release': 'r1'}, e)
    finally:
        os.environ.pop('ARPA_IMAGES_URL', None)
        if old is not None:
            os.environ['ARPA_IMAGES_URL'] = old
    result('not-uploaded-yet', w1 and 'r1' in w1 and 'ARPA_IMAGES_URL' in w1 and not (w2 or w3 or w4 or w5),
           '%r %r %r %r %r' % (w1, w2, w3, w4, w5))

    # 5. downloads
    srv = os.path.join(t, 'srv')
    os.makedirs(srv)
    shutil.copy(a1, os.path.join(srv, 'a.tar.xz'))
    size, sha = os.path.getsize(a1), I.sha256_file(a1)
    cache = os.path.join(t, 'cache')

    def dl(url, name, sha_=sha, tries=3):
        dest = os.path.join(cache, name)
        try:
            I.download(url, dest, size, sha_, tries=tries, say=quiet, pause=0.01)
            return I.sha256_file(dest) == sha
        except I.ImageError as x:
            return x

    s, base = server(srv)
    result('download-http', dl(base + 'a.tar.xz', 'h1') is True)
    # a truncated download (a .part from before) is resumed with Range
    part = os.path.join(cache, 'h2.part')
    open(part, 'wb').write(open(a1, 'rb').read()[:size // 3])
    result('download-resume-http', dl(base + 'a.tar.xz', 'h2') is True)
    s.shutdown()
    # a connection cut in the middle: the next attempt resumes
    s, base = server(srv, cut=size // 2)
    result('download-cut-then-resumed', dl(base + 'a.tar.xz', 'h3') is True)
    s.shutdown()
    # a server that does not resume (200 to a Range): from the start, still right
    s, base = server(srv, ranges=False)
    open(os.path.join(cache, 'h4.part'), 'wb').write(b'garbage that must not stay')
    result('download-no-range-server', dl(base + 'a.tar.xz', 'h4') is True)
    # wrong SHA-256: refused, the file deleted
    r = dl(base + 'a.tar.xz', 'h5', sha_='f' * 64)
    result('download-wrong-sha256', isinstance(r, I.ImageError) and 'SHA-256' in str(r) and
           not os.path.exists(os.path.join(cache, 'h5')) and not os.path.exists(os.path.join(cache, 'h5.part')),
           repr(r))
    # missing file: an error at once, no retries
    r = dl(base + 'missing.tar.xz', 'h6')
    result('download-missing', isinstance(r, I.ImageError) and '404' in str(r), repr(r))
    s.shutdown()
    # file://, resumed
    open(os.path.join(cache, 'f1.part'), 'wb').write(open(a1, 'rb').read()[:1000])
    result('download-file-resume', dl('file://' + os.path.join(srv, 'a.tar.xz'), 'f1') is True)
    # a file shorter than images.json says: incomplete, kept for a resume
    shutil.copy(a1, os.path.join(srv, 'short.tar.xz'))
    with open(os.path.join(srv, 'short.tar.xz'), 'r+b') as f:
        f.truncate(size - 100)
    r = dl('file://' + os.path.join(srv, 'short.tar.xz'), 'f2', tries=2)
    result('download-short-file', isinstance(r, I.ImageError) and 'incomplete' in str(r) and
           os.path.getsize(os.path.join(cache, 'f2.part')) == size - 100, repr(r))

    # 6. the description's side, with a runtime of its own
    cages(t)


def cages(t):
    """The cages' image hooks against the real description (profile single):
    every node with a publishable disk has an entry in images.json; SU-AI,
    turned off by examples/no-su-ai.json, names the default profile, which
    has it on; UTAH-10, planned in every profile, names none; an ITS image
    carries no path of the packing machine; a TOPS-20 image is refused
    without DEC's real boot.exb."""
    import arpazoo as Z
    run = os.path.join(t, 'run')
    os.environ['ARPA_RUN'] = run
    profiles, _ = Z.load_profiles()
    net = Z.Net(Z.profile_files('single', profiles))
    man = I.load_manifest()
    missing = []
    for n in net.hosts:
        if n.foreign or not n.active:
            continue
        pol = I.policy(net, n)
        if pol['kind'] == 'disk' and pol['publish'] and I.entry_for(man, n) is None:
            missing.append(n.name)
    result('manifest-covers-every-disk-node', not missing, 'no image for %s' % ', '.join(missing))
    off = Z.Net([os.path.join(Z.REPO, 'network.json'), os.path.join(Z.REPO, 'examples', 'no-su-ai.json')])
    su = off.find('su-ai')
    note = I.inactive_note(off, su)
    result('inactive-node-names-its-profile', not su.active and 'arpa use single turns it on' in note, note)
    u10 = off.find('utah-10')
    note = I.inactive_note(off, u10)
    result('planned-node-names-its-profile', not u10.active and 'arpa use utah-10 turns it on' in note, note)
    # a variant of a node's disks: UTAH-10 with "display": "lds1" (cages/tenex128) has entries
    # and file names of its own, and a profile of its own
    ex = os.path.join(Z.REPO, 'examples')
    plain = Z.Net([os.path.join(Z.REPO, 'network.json'), os.path.join(ex, 'utah-10.json')]).find('utah-10')
    lds = Z.Net([os.path.join(Z.REPO, 'network.json'), os.path.join(ex, 'utah-10.json'),
                 os.path.join(ex, 'utah-10-lds1.json')]).find('utah-10')
    ve = {'size': 1, 'sha256': '0' * 64}
    vm = {'images': [dict(ve, node='UTAH-10', variant='lds1', file='utah-10-lds1.tar.xz'),
                     dict(ve, node='UTAH-10', file='utah-10-2.tar.xz')]}
    got = (I.variant_of(plain), I.variant_of(lds), (I.entry_for(vm, plain) or {}).get('file'),
           (I.entry_for(vm, lds) or {}).get('file'), I.image_name(plain), I.image_name(lds),
           len(I.merge_entries(vm['images'], [dict(ve, node='UTAH-10', variant='lds1', file='new')])),
           I.profiles_with(plain), I.profiles_with(lds))
    result('variant-of-a-node', got == (None, 'lds1', 'utah-10-2.tar.xz', 'utah-10-lds1.tar.xz', 'utah-10.tar.xz',
                                         'utah-10-lds1.tar.xz', 2, ['utah-10'], ['utah-10-lds1']), repr(got))
    bd = off.find('bbn-tenexd')
    note = I.inactive_note(off, bd)
    result('planned-node-names-no-profile', not bd.active and 'arpa use' not in note and 'overlay' in note, note)

    # a disk node of another machine (SRI-AI on soma), named: fetched here,
    # where the image files and the full checkouts are (arpa deploy copies it)
    two = Z.Net(Z.profile_files('two-machines', profiles))
    said = []
    I.fetch(two, ['sri-ai'], say=said.append, man={'images': [], 'release': 'test',
                                                   '_file': os.path.join(Z.REPO, 'images.json')})
    txt = ' | '.join(said)
    result('remote-node-fetched-here', not two.find('sri-ai').here and 'installed here' in txt and
           'arpa deploy soma' in txt and 'fetch there' not in txt, txt)

    # ITS: installed.json in the image without this machine's paths
    n = net.find('mit-ai')
    c = net.cage(n)
    sim = c.sim()
    os.makedirs(os.path.dirname(sim), exist_ok=True)
    open(sim, 'w').write('#!/bin/sh\n')
    os.chmod(sim, 0o755)
    m = c.media(n)
    os.makedirs(m)
    for f in c.PACK_FILES:
        open(os.path.join(m, f), 'w').write(f)
    secret = '/home/somebody/private/arpanet/mini/host134'
    json.dump({'source': secret, 'packs': secret + '/134', 'time': '2026-12-04 00:00:00',
               'telnet': 'SYS;TS TELNET patched (NCP input no longer waits for 800 bytes) (95 s; dialogue in %s/x.log)'
               % run}, open(os.path.join(m, 'installed.json'), 'w'))
    work = os.path.join(t, 'work')
    os.makedirs(work)
    members, meta = c.image_pack(n, work)
    blob = open(dict(members)['media/installed.json']).read() + json.dumps(meta)
    result('its-image-no-local-paths', '/home/somebody' not in blob and run not in blob and
           'host134' in blob and 'patched' in blob, blob)

    # TOPS-20: not packed without DEC's own boot.exb
    n = net.find('utah-20')
    c = net.cage(n)
    os.makedirs(os.path.join(n.dir, 'media'))
    os.makedirs(os.path.join(n.dir, 'tapes'))
    for f in ('media/ps.rp06', 'media/installed', 'installed-hosts.txt', 'tapes/boot.exb'):
        open(os.path.join(n.dir, f), 'w').write('x')
    try:
        c.image_pack(n, work)
        r = 'packed'
    except I.ImageError as e:
        r = str(e)
    result('tops20-image-needs-decs-boot', 'MD5' in r, r)


if __name__ == '__main__':
    sys.exit(main())
