"""arpaimages: ready-to-run disk images (arpa images).

A new user need not install every system from scratch (TENEX from its
seeds, Multics from the QuickStart in seven minutes): the owner packs the
installed disks into release files (`arpa images pack`), uploads them as
assets of a GitHub release, and `images.json` in the repository says what
each file is (node, size, SHA-256, where it comes from, what it was built
from).  `arpa images fetch` downloads them (resuming, retrying), checks
size and SHA-256 before anything is unpacked, unpacks them sparse into a
staging directory of the node and lets the cage put them in place, so that
the node counts as installed only when that has worked (MIT-MULTICS:
after its packed throw-away passwords have been changed).

What a cage can publish is the cage's business (`image_policy`):

    kind     'disk'  installed disks that can be packed
             'seed'  a prebuilt image is in the repository already (ELF)
             'none'  nothing to install (the Linux host: arpa build makes it)
    publish  True: pack puts it into a release (every cage of ours now:
             TENEX, Multics, TOPS-20, ITS, WAITS); False: pack skips it
             unless --private (a directory of your own, never a release),
             fetch says what to do instead.  settings.CAGE.publish_images
             overrides the cage's default.

The archive format: tar (ustar, sorted, owner 0, fixed time, mode 644)
compressed with xz preset 6, one per node; member names start with
`media/` (the node's disks, where the cage keeps them) or `node/` (files
of the node's directory run/nodes/ID).  Standard library only.
"""

import hashlib
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request

import arpazoo as Z

MANIFEST = os.path.join(Z.REPO, 'images.json')
FORMAT = 'arpanet-zoo images 1'
DEFAULT_BASE = 'https://github.com/aap/arpanet-zoo/releases/download/{release}/'
MTIME = 946684800             # 2000-01-01: the members' time, so that the same disks give the same file
CHUNK = 1 << 20


class ImageError(Exception):
    pass


# ---------------------------------------------------------------------------
# The manifest.

def load_manifest(path=None):
    path = path or MANIFEST
    try:
        with open(path) as f:
            m = json.load(f)
    except FileNotFoundError:
        return {'format': FORMAT, 'images': [], '_file': path}
    except ValueError as e:
        raise ImageError('%s: %s' % (path, e))
    if m.get('format') != FORMAT:
        raise ImageError('%s: not a manifest of arpa images ("format": "%s")' % (path, FORMAT))
    for e in m.get('images', []):
        for k in ('node', 'file', 'size', 'sha256'):
            if k not in e:
                raise ImageError('%s: an image without "%s": %s' % (path, k, e))
        if os.path.basename(e['file']) != e['file'] or e['file'].startswith('.'):
            raise ImageError('%s: file name %r: a plain name' % (path, e['file']))
    m['_file'] = path
    return m


def variant_of(node):
    """The variant of NODE's disks its cage wants (image_variant: UTAH-10
    with "display": "lds1" has "lds1"), or None for the plain ones.  An
    entry with "variant" is for that variant only."""
    try:
        return node.net.cage(node).image_variant(node)
    except AttributeError:
        return None


def entry_for(man, node):
    """NODE's entry: the one that names it (and its variant), else one for
    any node of its cage ("any_of_cage": the same disk for every node, as
    for Unix V6, whose cage writes each node's identity onto it) and
    system."""
    v = variant_of(node)
    for e in man.get('images', []):
        if e['node'].upper() == node.name.upper() and e.get('variant') == v:
            return e
    for e in man.get('images', []):
        # (and of its system: cages/v6's "v65" nodes have a pack of their own)
        if e.get('any_of_cage') and e['any_of_cage'] == node.get('cage') and \
                e.get('system') == node.get('system'):
            return e
    return None


def base_url(net, man):
    """Where the files are: ARPA_IMAGES_URL, else settings.images.base_url of
    the description, else the manifest's; "{release}" is the release (tag)."""
    return os.environ.get('ARPA_IMAGES_URL') or net.setting('images', 'base_url') or \
        man.get('base_url') or DEFAULT_BASE


def url_of(net, man, e, base=None):
    """Where E's file is: base_url + file; an entry with its own "url" (a
    file somebody else publishes, at a pinned commit) is fetched from there
    unless ARPA_IMAGES_URL, settings.images.base_url or BASE say otherwise."""
    if e.get('url') and not (base or os.environ.get('ARPA_IMAGES_URL') or net.setting('images', 'base_url')):
        return e['url']
    b = base or base_url(net, man)
    rel = e.get('release') or man.get('release') or ''
    b = b.replace('{release}', rel)
    if '://' not in b:                          # a plain directory
        b = 'file://' + os.path.abspath(os.path.expanduser(b))
    if not b.endswith('/'):
        b += '/'
    return b + urllib.parse.quote(e['file'])


def not_uploaded(net, man, e, base=None):
    """Why E's file cannot be fetched yet, or None: an entry with
    "uploaded": false names a file the owner has made but not yet put into
    its release; from the manifest's own base_url (GitHub) a fetch would
    end in a 404, so it is refused with this message instead.  With
    ARPA_IMAGES_URL, settings.images.base_url or BASE (a directory that
    has the file) it goes ahead."""
    if e.get('uploaded', True) or base or os.environ.get('ARPA_IMAGES_URL') or \
            net.setting('images', 'base_url'):
        return None
    return '%s is not in release %s yet (images.json: "uploaded": false); ARPA_IMAGES_URL=DIR (a directory ' \
        'or URL that has it) fetches it from elsewhere' % (e['file'], e.get('release') or man.get('release') or '-')


def policy(net, node):
    """The cage's image policy for NODE, with settings.CAGE.publish_images."""
    c = net.cage(node)
    if c is None:
        return {'kind': 'none', 'publish': False, 'why': 'no cage', 'instead': ''}
    p = c.image_policy(node)
    o = net.setting(c.spec, 'publish_images')
    if o is not None and p['kind'] == 'disk':
        p = dict(p, publish=bool(o), why=p.get('why', '') + ('; published by settings.%s.publish_images' % c.spec
                                                              if o else ''))
    return p


def profiles_with(node, variant=False):
    """Names of the profiles in which NODE is active (for a node that is
    not active in the current one: arpa use NAME turns it on); only the
    default profile if it is one of them.  For a cage with variants of its
    disks (image_variant_key): those in which the host entry asks for
    VARIANT (default: NODE's own)."""
    try:
        profiles, default = Z.load_profiles()
    except SystemExit:
        return []
    try:
        key = node.net.cage(node).image_variant_key
    except AttributeError:
        key = None
    if variant is False:
        variant = variant_of(node)
    out = []
    base = os.path.join(Z.REPO, 'network.json')
    for name, pr in profiles.items():
        on, var = None, None
        # network.json first (where a host without "state" is active), unless
        # the profile is standalone (its first overlay is its base)
        files = ([] if pr.get('standalone') else [base]) + pr.get('overlays', [])
        for i, f in enumerate(files):
            try:
                d = json.load(open(f))
            except (OSError, ValueError):
                continue
            for h in d.get('hosts', []):
                if str(h.get('name', '')).upper() != node.name.upper():
                    continue
                if h.get('state'):
                    on = h['state'] == 'active'
                elif i == 0:
                    on = True
                if key and key in h:
                    var = h[key]
        if on and (not key or var == variant):
            out.append(name)
    return [default] if default in out else out


def inactive_note(net, node):
    """What to say about NODE when it is not active in this profile."""
    ps = profiles_with(node)
    return '%s is %s in profile %s: %s' % (
        node.name, node.cfgstate or 'not active', net.profile or '-',
        'arpa use %s turns it on' % ' or '.join(ps) if ps else 'an overlay with "state": "active" turns it on')


def cache_dir(net):
    return os.path.join(net.run, 'images')


# ---------------------------------------------------------------------------
# Files: SHA-256, download with resume and retries, verification.

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(CHUNK), b''):
            h.update(b)
    return h.hexdigest()


def verify(path, size, sha):
    """None when PATH has SIZE bytes and SHA-256 SHA, else what is wrong."""
    n = Z.fsize(path) if os.path.exists(path) else -1
    if n != size:
        return 'size %d, expected %d' % (n, size)
    got = sha256_file(path)
    if got != sha:
        return 'SHA-256 %s, expected %s' % (got, sha)
    return None


def _mb(n):
    return '%.1f MB' % (n / 1e6)


def download(url, dest, size, sha, tries=6, say=print, pause=2.0):
    """Fetch URL to DEST (DEST.part while incomplete, resumed from where it
    stopped: HTTP Range, or seek for file://), with up to TRIES attempts;
    then check size and SHA-256.  True, or raises ImageError."""
    if os.path.exists(dest) and verify(dest, size, sha) is None:
        say('  %s: already here, verified (%s)' % (os.path.basename(dest), dest))
        return True
    part = dest + '.part'
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    last = None
    for attempt in range(1, tries + 1):
        have = Z.fsize(part) if os.path.exists(part) else 0
        if have > size:
            os.unlink(part)
            have = 0
        if have == size:
            break
        try:
            _fetch_into(url, part, have, size, say)
        except (OSError, urllib.error.URLError, ValueError, ImageError) as e:
            last = e
            got = Z.fsize(part) if os.path.exists(part) else 0
            if isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410):
                raise ImageError('%s: %s (is the release there, and does images.json name it?)' % (url, e))
            say('  attempt %d of %d: %s (%s of %s here)%s' % (
                attempt, tries, e, _mb(got), _mb(size), '; again' if attempt < tries else ''))
            if attempt < tries:
                time.sleep(min(pause * attempt, 30))
            continue
        if Z.fsize(part) == size:
            break
    if not os.path.exists(part) or Z.fsize(part) != size:
        raise ImageError('%s: incomplete after %d attempts (%s); arpa images fetch again resumes' % (
            url, tries, last))
    bad = verify(part, size, sha)
    if bad:
        os.unlink(part)
        raise ImageError('%s: %s: deleted.  The file is not the one images.json describes '
                         '(a damaged download, or a release that does not match this checkout)' % (url, bad))
    os.replace(part, dest)
    return True


def _fetch_into(url, part, have, size, say):
    u = urllib.parse.urlparse(url)
    if u.scheme == 'file':
        src = urllib.request.url2pathname(u.path)
        with open(src, 'rb') as fi, open(part, 'ab') as fo:
            fi.seek(have)
            _copy(fi, fo, have, size, say)
        return
    req = urllib.request.Request(url, headers={'User-Agent': 'arpanet-zoo-arpa'})
    if have:
        req.add_header('Range', 'bytes=%d-' % have)
    with urllib.request.urlopen(req, timeout=60) as r:
        code = r.status
        if have and code == 206:
            cr = r.headers.get('Content-Range', '')
            if not cr.startswith('bytes %d-' % have):
                raise ImageError('the server resumed elsewhere (%s)' % cr)
            mode = 'ab'
        elif code == 200:
            if have:
                say('  (the server does not resume: from the start)')
            have, mode = 0, 'wb'
        else:
            raise ImageError('HTTP %d' % code)
        with open(part, mode) as fo:
            _copy(r, fo, have, size, say)


def _copy(fi, fo, have, size, say):
    step = max(size // 10, 4 * CHUNK)
    nxt = (have // step + 1) * step
    while True:
        b = fi.read(1 << 16)            # (small pieces, written at once: an interrupted download keeps them)
        if not b:
            break
        fo.write(b)
        fo.flush()
        have += len(b)
        if have > size:
            raise ImageError('more than the %d bytes images.json says' % size)
        if size > 8 * CHUNK and have >= nxt:
            say('  %3d%%  %s of %s' % (100 * have // size, _mb(have), _mb(size)), )
            nxt += step
    if have < size:
        raise ImageError('the connection ended after %s of %s' % (_mb(have), _mb(size)))


# ---------------------------------------------------------------------------
# Packing and unpacking.

def write_archive(members, out):
    """MEMBERS [(name, path)] into OUT (tar, xz): sorted, owner 0, fixed time,
    so that the same files give the same archive."""
    tmp = out + '.tmp'
    with tarfile.open(tmp, 'w:xz', preset=6, format=tarfile.USTAR_FORMAT) as t:
        for name, path in sorted(members):
            ti = t.gettarinfo(path, arcname=name)
            if not ti.isfile():
                raise ImageError('%s: not a regular file' % path)
            ti.mtime = MTIME
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ''
            ti.mode = 0o644
            with open(path, 'rb') as f:
                t.addfile(ti, f)
    os.replace(tmp, out)


def member_target(name, roots):
    """Where member NAME goes: ROOTS {'media': dir, 'node': dir}; refuses
    anything else (absolute names, .., other tops)."""
    if name.startswith('/') or '\\' in name:
        raise ImageError('member %r: not a relative name' % name)
    parts = name.split('/')
    if any(p in ('', '.', '..') for p in parts) or len(parts) < 2 or parts[0] not in roots:
        raise ImageError('member %r: not media/... or node/...' % name)
    return os.path.join(roots[parts[0]], *parts[1:])


def write_sparse(fi, path, size):
    """Copy SIZE bytes from FI to PATH, leaving holes where whole blocks are
    zero (the disk packs are mostly empty)."""
    blk = 1 << 16
    zero = bytes(blk)
    n = 0
    with open(path, 'wb') as fo:
        while n < size:
            b = fi.read(min(CHUNK, size - n))
            if not b:
                raise ImageError('%s: the archive ends early' % path)
            for i in range(0, len(b), blk):
                x = b[i:i + blk]
                if x == zero[:len(x)]:
                    fo.seek(len(x), 1)
                else:
                    fo.write(x)
            n += len(b)
        fo.truncate(size)


def unpack_zip_member(archive, e, roots):
    """An entry with "zip_member": that member of the zip ARCHIVE becomes
    the file "as" (media/... or node/...), checked against "member_sha256";
    the list of files written."""
    import zipfile
    p = member_target(e.get('as') or 'media/' + e['zip_member'], roots)
    try:
        with zipfile.ZipFile(archive) as z:
            info = z.getinfo(e['zip_member'])
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with z.open(info) as fi:
                write_sparse(fi, p, info.file_size)
    except (zipfile.BadZipFile, KeyError) as x:
        raise ImageError('%s: %s' % (os.path.basename(archive), x))
    if e.get('member_sha256') and sha256_file(p) != e['member_sha256']:
        os.unlink(p)
        raise ImageError('%s in %s: SHA-256 is not the one images.json says' % (e['zip_member'], e['file']))
    os.chmod(p, 0o644)
    return [p]


def unpack_archive(archive, roots, e=None):
    """Unpack ARCHIVE (tar.xz; a zip member when the entry E says
    "zip_member") into ROOTS (see member_target), sparse; the list of files
    written."""
    if e and e.get('zip_member'):
        return unpack_zip_member(archive, e, roots)
    out = []
    with tarfile.open(archive, 'r|xz') as t:
        for m in t:
            p = member_target(m.name, roots)
            if m.isdir():
                os.makedirs(p, exist_ok=True)
                continue
            if not m.isfile():
                raise ImageError('member %r: only files and directories' % m.name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            write_sparse(t.extractfile(m), p, m.size)
            os.chmod(p, 0o644)
            out.append(p)
    return out


def repo_commit():
    r = subprocess.run(['git', 'describe', '--always', '--dirty', '--abbrev=12'], cwd=Z.REPO,
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else 'unknown'


def image_name(node):
    v = variant_of(node)
    return '%s%s.tar.xz' % (node.id, '-' + v if v else '')


def release_name(man, node, release, sha):
    """The file name of NODE's new image with SHA-256 SHA in RELEASE.  A
    file name of a release is never used for other content: a checkout with
    the older images.json would fetch the new file and fail its checksum.
    So the same content keeps its name; other content for the same release
    gets the next free name, NODE-2.tar.xz, NODE-3.tar.xz, ... (the older
    file stays in the release for the older checkouts); a new release
    starts again from NODE.tar.xz."""
    base = image_name(node)
    old = entry_for(man, node)
    if old is None:
        return base
    if old['sha256'] == sha:
        return old['file']
    if (old.get('release') or man.get('release')) != release:
        return base
    stem = base[:-len('.tar.xz')]
    m = re.match(r'^%s(?:-(\d+))?\.tar\.xz$' % re.escape(stem), old['file'])
    return '%s-%d.tar.xz' % (stem, int(m.group(1) or 1) + 1 if m else 2)


def pack(net, outdir, names=None, private=False, release=None, manifest=False, say=print):
    """Pack the installed disks of the nodes (default: every active host of
    ours here) into OUTDIR: one NODE.tar.xz each, OUTDIR/images.json (the
    manifest entries) and OUTDIR/SHA256SUMS.  With MANIFEST the repository's
    images.json gets the entries too.  (ok, [entries])."""
    nodes = [n for n in (net.select(names) if names else net.hosts)
             if n.kind == 'host' and not n.foreign and n.here and (names or n.active)]
    man = load_manifest()
    release = release or man.get('release')
    if not release:
        raise ImageError('which release (tag)?  --release TAG (images.json has none yet)')
    os.makedirs(outdir, exist_ok=True)
    work = os.path.join(net.run, 'images-work')
    entries, ok = [], True
    commit = repo_commit()
    for n in nodes:
        pol = policy(net, n)
        c = net.cage(n)
        if pol['kind'] == 'none':
            if names:
                say('%-12s nothing to pack: %s' % (n.name, pol['why']))
            continue
        if pol['kind'] == 'seed':
            if names:
                say('%-12s nothing to pack: %s' % (n.name, pol['why']))
            continue
        if not pol['publish'] and not private:
            say('%-12s not packed: %s (--private packs it for yourself, never for a release)' % (n.name, pol['why']))
            continue
        e0 = entry_for(man, n)
        if e0 and e0.get('url'):
            say('%-12s not packed: its image is fetched from %s' % (n.name, e0['url']))
            continue
        if not c.installed(n):
            say('%-12s not installed: nothing to pack' % n.name)
            if names:
                ok = False
            continue
        if Z.Proc(n).alive():
            say('%-12s is running: arpa down %s first (a running system\'s disks are not consistent)' % (n.name, n.id))
            ok = False
            continue
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        t0 = time.time()
        try:
            members, meta = c.image_pack(n, work)
        except ImageError as e:
            say('%-12s NOT packed: %s' % (n.name, e))
            ok = False
            continue
        tmp = os.path.join(outdir, '.%s.new' % image_name(n))
        say('%-12s packing %d files (%s of data)' % (
            n.name, len(members), _mb(sum(Z.fsize(p) for _, p in members))))
        write_archive(members, tmp)
        f = release_name(man, n, release, sha256_file(tmp))
        out = os.path.join(outdir, f)
        os.replace(tmp, out)
        unpacked = sum(Z.fsize(p) for _, p in members)
        shutil.rmtree(work, ignore_errors=True)
        e = {'node': n.name, 'cage': c.spec, 'system': n.get('system') or None, 'variant': variant_of(n), 'file': f,
             'size': Z.fsize(out), 'sha256': sha256_file(out),
             'unpacked': unpacked,
             'publish': bool(pol['publish']),
             'built_from': dict({'arpanet-zoo': commit, 'date': time.strftime('%Y-%m-%d')}, **meta.pop('built_from', {})),
             'requires': pol.get('requires', '')}
        e.update(meta)
        for k in ('system', 'variant'):
            if e[k] is None:
                del e[k]
        entries.append(e)
        say('%-12s %s: %s, sha256 %s (%d s)' % (n.name, f, _mb(e['size']), e['sha256'][:16], time.time() - t0))
    if not entries:
        say('nothing packed')
        return ok, entries
    # the directory's manifest: what is there now (entries of earlier runs kept)
    dm_path = os.path.join(outdir, 'images.json')
    try:
        dm = load_manifest(dm_path) if os.path.exists(dm_path) else None
    except ImageError:
        dm = None
    if not dm or dm.get('release') != release:
        dm = {'format': FORMAT, 'release': release, 'images': []}
    dm['images'] = merge_entries(dm.get('images', []), entries)
    dm['images'] = [x for x in dm['images'] if os.path.exists(os.path.join(outdir, x['file']))]
    write_manifest(dm, dm_path, release)
    with open(os.path.join(outdir, 'SHA256SUMS'), 'w') as fh:
        for x in sorted(dm['images'], key=lambda x: x['file']):
            fh.write('%s  %s\n' % (x['sha256'], x['file']))
    priv = [x['file'] for x in dm['images'] if not x.get('publish', True)]
    if priv:
        open(os.path.join(outdir, 'NOT-FOR-RELEASE.txt'), 'w').write(
            'These files hold material that may not be published (images.json: "publish": false):\n' +
            ''.join('  %s\n' % p for p in priv) + 'Keep this directory to yourself.\n')
        say('WARNING: %s are private (--private): this directory is not for a release' % ', '.join(priv))
    say('%s: images.json and SHA256SUMS written' % outdir)
    if manifest:
        if priv:
            say('the repository\'s images.json is NOT changed: the directory holds private images')
        else:
            man = load_manifest()
            man['release'] = man.get('release') or release
            for x in entries:
                if x.get('release') is None and release != man['release']:
                    x['release'] = release
            man['images'] = merge_entries(man.get('images', []), entries)
            write_manifest(man, MANIFEST, man['release'])
            say('%s: %d entries written' % (MANIFEST, len(entries)))
    return ok, entries


def merge_entries(old, new):
    names = {(e['node'].upper(), e.get('variant')) for e in new}
    return sorted([e for e in old if (e['node'].upper(), e.get('variant')) not in names] + list(new),
                  key=lambda e: (e['node'], e.get('variant') or ''))


def write_manifest(m, path, release):
    out = {'format': FORMAT,
           'note': m.get('note') or ('Ready-to-run disk images (arpa images fetch; README, "Prebuilt images").  '
                                     'Files: base_url with {release} replaced, + file; ARPA_IMAGES_URL or '
                                     'settings.images.base_url overrides base_url.'),
           'release': m.get('release') or release,
           'base_url': m.get('base_url') or DEFAULT_BASE,
           'images': [{k: v for k, v in e.items() if not k.startswith('_')} for e in m.get('images', [])]}
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(out, f, indent=1)
        f.write('\n')
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Fetching.

def fetch(net, names=None, force=False, keep=False, explicit=None, say=print, man=None, base=None, own=False):
    """Fetch and install the images of NAMES (default: every active host of
    ours here that has one and is not installed).  0 when all went well.
    MAN and BASE: another manifest and where its files are (arpa images
    unpack DIR); OWN: they are the user's own, private ones too."""
    man = man or load_manifest()
    explicit = bool(names) if explicit is None else explicit
    nodes = [n for n in (net.select(names) if names else net.hosts) if n.kind == 'host' and not n.foreign]
    if not names:
        nodes = [n for n in nodes if n.active and n.here]
    bad = 0
    did = 0
    for n in nodes:
        c = net.cage(n)
        if c is None:
            say('%-12s no cage: nothing to fetch' % n.name)
            continue
        pol = policy(net, n)
        if not n.here:
            if pol['kind'] != 'disk':
                say('%-12s runs on machine %s: fetch there (arpa remote %s images fetch %s)' % (
                    n.name, n.machine, n.machine, n.id))
                continue
            # a disk image is installed here, where the image files and the
            # full checkouts are; arpa deploy copies the disks to its machine
            say('%-12s runs on machine %s: installed here, then copied there by arpa deploy %s%s' % (
                n.name, n.machine, n.machine, ' --disks' if force else ''))
        installed = c.installed(n)
        if pol['kind'] == 'none':
            say('%-12s nothing to fetch: %s' % (n.name, pol['why']))
            continue
        if pol['kind'] == 'seed':
            if installed and not force:
                if explicit:
                    say('%-12s installed (%s)' % (n.name, pol['why']))
                continue
            ok, msg = c.image_seed(n)
            say('%-12s %s' % (n.name, msg))
            bad += 0 if ok else 1
            continue
        e = entry_for(man, n)
        if e is None or not pol['publish'] and not own:
            if installed and not explicit:
                continue
            if not pol['publish']:
                say('%-12s no image to fetch: %s.  %s' % (n.name, pol['why'], pol.get('instead', '')))
            else:
                say('%-12s no image in %s (release %s): arpa install %s' % (
                    n.name, os.path.relpath(man['_file'], Z.REPO), man.get('release') or '-', n.id))
            bad += 1 if explicit else 0
            continue
        if Z.Proc(n).alive():
            say('%-12s is running: arpa down %s first' % (n.name, n.id))
            bad += 1
            continue
        if installed and not force:
            if explicit:
                say('%-12s is installed already: --force replaces its disks with the image (what is on them '
                    'now is lost)' % n.name)
                bad += 1
            continue
        why = c.image_needs(n)
        if why:
            say('%-12s cannot be set up here yet: %s' % (n.name, why))
            bad += 1 if explicit else 0
            continue
        e = dict(e, release=e.get('release') or man.get('release') or '')
        why = not_uploaded(net, man, e, base)
        if why:
            say('%-12s cannot be fetched yet: %s' % (n.name, why))
            bad += 1 if explicit else 0
            continue
        url = url_of(net, man, e, base)
        dest = os.path.join(cache_dir(net), e['file'])
        if own and url.startswith('file://'):
            dest = urllib.request.url2pathname(urllib.parse.urlparse(url).path)     # used where it is
        say('%-12s %s (%s)' % (n.name, url, _mb(e['size'])))
        t0 = time.time()
        try:
            download(url, dest, e['size'], e['sha256'], say=say)
        except ImageError as x:
            say('%-12s download FAILED: %s' % (n.name, x))
            bad += 1
            continue
        say('%-12s verified: %s bytes, sha256 %s (%d s)' % (n.name, e['size'], e['sha256'][:16], time.time() - t0))
        stage = os.path.join(n.home, '.image-new')
        shutil.rmtree(stage, ignore_errors=True)
        os.makedirs(os.path.join(stage, 'media'))
        os.makedirs(os.path.join(stage, 'node'))
        try:
            unpack_archive(dest, {'media': os.path.join(stage, 'media'), 'node': os.path.join(stage, 'node')}, e)
            ok, msg = c.image_install(n, stage, e)
        except (ImageError, OSError, tarfile.TarError, lzma.LZMAError) as x:
            ok, msg = False, 'unpack failed: %s' % x
        shutil.rmtree(stage, ignore_errors=True)
        if not ok:
            say('%-12s FAILED: %s%s' % (n.name, msg, '' if own else ' (the download is kept: %s)' % dest))
            bad += 1
            continue
        if not keep and not own:
            os.unlink(dest)
        did += 1
        say('%-12s installed from %s in %d s: %s' % (n.name, e['file'], time.time() - t0, msg))
        if not n.active:
            say('%-12s note: %s' % (n.name, inactive_note(net, n)))
    if not nodes:
        say('no such nodes here')
    elif not did and not bad and not names:
        say('nothing fetched: no node of profile %s here lacks an image that images.json has (arpa images list)' %
            (net.profile or '-'))
    return 1 if bad else 0


def listing(net):
    """[(node, kind, image, state)] for arpa images list."""
    man = load_manifest()
    out = []
    seen = set()
    for n in net.hosts:
        if n.foreign or not n.active:
            continue
        seen.add((n.name.upper(), variant_of(n)))
        c = net.cage(n)
        if c is None:
            continue
        pol = policy(net, n)
        e = entry_for(man, n)
        inst = c.installed(n)
        if pol['kind'] == 'none':
            out.append((n, '-', '-', 'nothing to install: %s' % pol['why']))
            continue
        if pol['kind'] == 'seed':
            out.append((n, 'seed', '-', ('installed' if inst else 'not installed: arpa images fetch %s' % n.id)
                        + ' (%s)' % pol['why']))
            continue
        if not pol['publish']:
            out.append((n, 'private', '-', ('installed' if inst else 'not installed') +
                        '; no image: %s' % pol['why']))
            continue
        if e is None:
            out.append((n, 'disk', '-', ('installed' if inst else 'not installed') + '; no image in images.json'))
            continue
        cached = os.path.exists(os.path.join(cache_dir(net), e['file']))
        part = os.path.exists(os.path.join(cache_dir(net), e['file'] + '.part'))
        img = '%s %s' % (e['file'], _mb(e['size']))
        if not inst and not_uploaded(net, man, e):
            out.append((n, 'disk', img, 'not uploaded yet (release %s): ARPA_IMAGES_URL=DIR arpa images fetch %s'
                        % (e.get('release') or man.get('release') or '-', n.id)))
            continue
        st = 'installed' + (' (%s)' % c.image_origin(n) if c.image_origin(n) else '') if inst else \
            'available' + (', downloaded' if cached else ', partly downloaded' if part else '') + \
            (': ' + c.image_needs(n) if c.image_needs(n) else ': arpa images fetch %s' % n.id)
        out.append((n, 'disk', img, st))
    for e in man.get('images', []):
        if (e['node'].upper(), e.get('variant')) not in seen:
            st = 'not an active node of profile %s' % (net.profile or '-')
            here = [v for x, v in seen if x == e['node'].upper()]
            if here:
                # the node is active, as another variant of its disks
                st = '%s; profile %s runs %s' % ('variant ' + e['variant'] if e.get('variant') else 'the plain one',
                                                 net.profile or '-',
                                                 'variant ' + here[0] if here[0] else 'the plain one')
            try:
                n = net.find(e['node'])
            except SystemExit:
                n = None
            if n is not None and not n.foreign:
                ps = profiles_with(n, e.get('variant'))
                if ps:
                    st += ' (arpa use %s)' % ' or '.join(ps)
            out.append((None, e['node'] + (' (%s)' % e['variant'] if e.get('variant') else ''),
                        '%s %s' % (e['file'], _mb(e['size'])), st))
    return out, man
