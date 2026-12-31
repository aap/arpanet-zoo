"""Read and write a Unix V6 file system in a disk image, from the host.

Written for the v6 cage (cages/v6): it reads the files of the image (to
compare two disks, to see what a node's disk says) and writes the few things
the cage sets on a node's disk before its first boot: /usr/net/hnames, the
/dev/net/NAME device nodes, /etc/passwd lines.  Small files and directories
only; the V6 layout as in V6's own sys/ino.h, filsys.h, inode.h:

  block 1      the super-block: s_isize (blocks of i-nodes), s_fsize,
               s_nfree, s_free[100], s_ninode, s_inode[100], flags, time
  blocks 2..   i-nodes, 32 bytes, number 1 first (the root directory)
  i-node       i_mode, i_nlink, i_uid, i_gid, i_size0, i_size1, i_addr[8],
               i_atime[2], i_mtime[2]; a "large" file (ILARG) has indirect
               blocks in i_addr, its i_addr[7] a double-indirect one
  free list    s_free[0] is the block that holds the next nfree and its
               100 block numbers (V6's alloc and free in alloc.c)

Python 3.6.  Usage as a tool:

  v6fs.py IMAGE ls [PATH]           a directory
  v6fs.py IMAGE cat PATH            a file to stdout
  v6fs.py IMAGE tree                every path with mode, links, uid, size
  v6fs.py IMAGE put PATH LOCALFILE  write (replace) a file
  v6fs.py IMAGE check               free list and blocks of files: what icheck says
"""
import struct
import sys
import time

BSIZE = 512
IFMT, IFDIR, IFCHR, IFBLK = 0o60000, 0o40000, 0o20000, 0o60000
IALLOC, ILARG = 0o100000, 0o10000


def v6time(t=None):
    """seconds since 1970 as V6's two words, high first"""
    t = int(time.time() if t is None else t) & 0xffffffff
    return (t >> 16, t & 0xffff)


def set_clock(path, t):
    """T (seconds since 1970) as the root file system's s_time, the time of
    its last update: both V6 kernels (stock V6's and NOSC's iinit, Ken's
    too) set the clock from it when they mount the root at the boot.  The
    four bytes at 412 of block 1 (after s_free, s_inode and the four flag
    bytes), the disk offline."""
    with open(path, 'r+b') as f:
        f.seek(BSIZE)
        sb = f.read(BSIZE)
        isize, fsize = struct.unpack('<2H', sb[:4])
        assert 0 < isize < fsize, '%s: no V6 super-block' % path
        f.seek(BSIZE + 412)
        f.write(struct.pack('<2H', *v6time(t)))


class Inode:
    def __init__(self, fs, ino, raw):
        self.fs, self.ino = fs, ino
        (self.mode, self.nlink, self.uid, self.gid, s0, s1) = struct.unpack('<HBBBBH', raw[:8])
        self.size = (s0 << 16) | s1
        self.addr = list(struct.unpack('<8H', raw[8:24]))
        self.atime = struct.unpack('<2H', raw[24:28])
        self.mtime = struct.unpack('<2H', raw[28:32])

    def pack(self):
        return struct.pack('<HBBBBH8H2H2H', self.mode, self.nlink, self.uid, self.gid,
                           (self.size >> 16) & 0xff, self.size & 0xffff, *(self.addr + list(self.atime)
                                                                         + list(self.mtime)))

    def write(self):
        self.fs.put_inode(self)

    @property
    def fmt(self):
        return self.mode & IFMT

    def isdir(self):
        return self.fmt == IFDIR

    def blocks(self):
        """the data blocks of the file, in order (zeros for holes)"""
        n = (self.size + BSIZE - 1) // BSIZE
        if self.fmt in (IFCHR, IFBLK):
            return []
        if not self.mode & ILARG:
            return self.addr[:n]
        out = []
        for i, a in enumerate(self.addr):
            if len(out) >= n:
                break
            if a == 0:
                out += [0] * min(256 if i < 7 else 65536, n - len(out))
                continue
            ind = self.fs.words(a)
            if i < 7:
                out += ind
            else:
                for b in ind:
                    out += self.fs.words(b) if b else [0] * 256
        return out[:n]

    def indirect(self):
        """the indirect blocks themselves (for the block check)"""
        if self.fmt in (IFCHR, IFBLK) or not self.mode & ILARG:
            return []
        out = [a for a in self.addr[:7] if a]
        if self.addr[7]:
            out.append(self.addr[7])
            out += [b for b in self.fs.words(self.addr[7]) if b]
        return out

    def read(self):
        data = b''.join(self.fs.block(b) if b else bytes(BSIZE) for b in self.blocks())
        return data[:self.size]


class FS:
    def __init__(self, path, write=False):
        self.path = path
        self.f = open(path, 'r+b' if write else 'rb')
        self.write_ok = write
        sb = self.block(1)
        (self.isize, self.fsize, self.nfree) = struct.unpack('<3H', sb[:6])
        self.free = list(struct.unpack('<100H', sb[6:206]))
        (self.ninode,) = struct.unpack('<H', sb[206:208])
        self.inode_cache = list(struct.unpack('<100H', sb[208:408]))
        self.sbrest = sb[408:]
        self.ninodes = self.isize * 16

    # blocks
    def block(self, n):
        self.f.seek(n * BSIZE)
        b = self.f.read(BSIZE)
        return b + bytes(BSIZE - len(b))

    def put_block(self, n, data):
        assert self.write_ok and 0 < n < self.fsize and len(data) <= BSIZE
        self.f.seek(n * BSIZE)
        self.f.write(data + bytes(BSIZE - len(data)))

    def words(self, n):
        return list(struct.unpack('<256H', self.block(n)))

    def put_super(self):
        sb = struct.pack('<3H100HH100H', self.isize, self.fsize, self.nfree, *(self.free + [self.ninode]
                                                                               + self.inode_cache))
        # s_flock, s_ilock, s_fmod 0 (as V6 leaves them on disk), s_ronly, s_time kept
        rest = bytearray(self.sbrest)
        rest[0:3] = b'\0\0\0'
        self.put_block(1, sb + bytes(rest))

    # i-nodes
    def inode(self, ino):
        assert 1 <= ino <= self.ninodes
        b = self.block(2 + (ino - 1) // 16)
        off = ((ino - 1) % 16) * 32
        return Inode(self, ino, b[off:off + 32])

    def put_inode(self, ip):
        n = 2 + (ip.ino - 1) // 16
        b = bytearray(self.block(n))
        off = ((ip.ino - 1) % 16) * 32
        b[off:off + 32] = ip.pack()
        self.put_block(n, bytes(b))

    def ialloc(self):
        """a free i-node (mode 0), not taken from the super-block's cache:
        the cache is emptied (V6's ialloc then scans the i-list again; it
        checks the mode of a cached one anyway)"""
        for ino in range(1, self.ninodes + 1):
            ip = self.inode(ino)
            if ip.mode == 0 and ino > 1:
                self.ninode = 0
                self.inode_cache = [0] * 100
                return ip
        raise IOError('no free i-node')

    # the free list (V6 alloc.c: alloc and free)
    def alloc(self):
        while True:
            if self.nfree <= 0:
                raise IOError('no free block')
            self.nfree -= 1
            bno = self.free[self.nfree]
            if bno == 0:
                raise IOError('no free block')
            if self.nfree <= 0:
                w = self.words(bno)
                self.nfree = w[0]
                self.free = w[1:101]
            if self.isize + 2 <= bno < self.fsize:
                self.put_block(bno, b'')
                return bno
            raise IOError('bad block %d on the free list' % bno)

    def bfree(self, bno):
        if self.nfree <= 0:
            self.nfree = 1
            self.free[0] = 0
        if self.nfree >= 100:
            self.put_block(bno, struct.pack('<101H', self.nfree, *self.free))
            self.nfree = 0
        self.free[self.nfree] = bno
        self.nfree += 1

    # names
    def dirents(self, ip):
        d = ip.read()
        out = []
        for i in range(0, len(d) - 15, 16):
            ino = struct.unpack('<H', d[i:i + 2])[0]
            name = d[i + 2:i + 16].split(b'\0')[0].decode('latin-1')
            out.append((ino, name, i))
        return out

    def namei(self, path):
        ip = self.inode(1)
        for part in [p for p in path.split('/') if p]:
            if not ip.isdir():
                return None
            for ino, name, _ in self.dirents(ip):
                if ino and name == part:
                    ip = self.inode(ino)
                    break
            else:
                return None
        return ip

    def walk(self, path='/', ip=None, seen=None):
        """(path, inode) of everything under PATH, directories first"""
        ip = ip or self.namei(path)
        seen = seen if seen is not None else set()
        yield path, ip
        if not ip.isdir() or ip.ino in seen:
            return
        seen.add(ip.ino)
        for ino, name, _ in sorted(self.dirents(ip), key=lambda e: e[1]):
            if ino and name not in ('.', '..'):
                p = path.rstrip('/') + '/' + name
                for x in self.walk(p, self.inode(ino), seen):
                    yield x

    # writing small files (at most 8 blocks: not large)
    def set_data(self, ip, data):
        assert len(data) <= 8 * BSIZE, 'v6fs writes small files only (4 KB)'
        old = ip.blocks() + ip.indirect()
        need = (len(data) + BSIZE - 1) // BSIZE
        for b in old:
            if b:
                self.bfree(b)
        ip.addr = [0] * 8
        ip.mode &= ~ILARG
        for i in range(need):
            b = self.alloc()
            self.put_block(b, data[i * BSIZE:(i + 1) * BSIZE])
            ip.addr[i] = b
        ip.size = len(data)
        ip.mtime = v6time()
        ip.write()

    def rewrite(self, ip, data):
        """new contents of the same length, in the file's own blocks (any
        size: a patched program)"""
        assert len(data) == ip.size, 'rewrite keeps the length'
        for i, b in enumerate(ip.blocks()):
            chunk = data[i * BSIZE:(i + 1) * BSIZE]
            if b == 0:
                assert chunk == bytes(len(chunk)), 'rewrite cannot fill a hole'
                continue
            if chunk != self.block(b)[:len(chunk)]:
                self.put_block(b, chunk + self.block(b)[len(chunk):])
        ip.mtime = v6time()
        ip.write()

    def link(self, dirpath, name, ino):
        dp = self.namei(dirpath)
        assert dp is not None and dp.isdir(), dirpath
        assert len(name.encode('latin-1')) <= 14, name
        d = bytearray(dp.read())
        ent = struct.pack('<H', ino) + name.encode('latin-1').ljust(14, b'\0')
        for e_ino, e_name, off in self.dirents(dp):
            if e_ino == 0:
                d[off:off + 16] = ent
                break
        else:
            d += ent
        self.set_data(dp, bytes(d))

    def unlink(self, path):
        """remove a name; the i-node is freed when it has no more links"""
        dirpath, name = path.rstrip('/').rsplit('/', 1)
        dp = self.namei(dirpath or '/')
        d = bytearray(dp.read())
        for e_ino, e_name, off in self.dirents(dp):
            if e_ino and e_name == name:
                d[off:off + 2] = b'\0\0'
                self.set_data(dp, bytes(d))
                ip = self.inode(e_ino)
                ip.nlink -= 1
                if ip.nlink <= 0:
                    for b in ip.blocks() + ip.indirect():
                        if b:
                            self.bfree(b)
                    ip.mode, ip.size, ip.addr, ip.nlink = 0, 0, [0] * 8, 0
                ip.write()
                return True
        return False

    def put_file(self, path, data, mode=0o644, uid=0, gid=0):
        ip = self.namei(path)
        if ip is None:
            dirpath, name = path.rsplit('/', 1)
            ip = self.ialloc()
            ip.mode, ip.nlink, ip.uid, ip.gid = IALLOC | mode, 1, uid, gid
            ip.size, ip.addr, ip.atime = 0, [0] * 8, v6time()
            ip.write()
            self.link(dirpath or '/', name, ip.ino)
        self.set_data(ip, data)
        return ip

    def mknod(self, path, major, minor, mode=0o666, uid=0, gid=0):
        """a character device node (V6 mknod: the device in i_addr[0])"""
        if self.namei(path) is not None:
            self.unlink(path)
        dirpath, name = path.rsplit('/', 1)
        ip = self.ialloc()
        ip.mode, ip.nlink, ip.uid, ip.gid = IALLOC | IFCHR | mode, 1, uid, gid
        ip.size, ip.addr = 0, [(major << 8) | minor] + [0] * 7
        ip.atime = ip.mtime = v6time()
        ip.write()
        self.link(dirpath, name, ip.ino)
        return ip

    def close(self):
        if self.write_ok:
            self.put_super()
        self.f.close()

    # what icheck says
    def check(self):
        """(problems, free count): blocks claimed twice, blocks neither in a
        file nor free ('missing'), bad numbers"""
        used, probs = {}, []
        for ino in range(1, self.ninodes + 1):
            ip = self.inode(ino)
            if not ip.mode & IALLOC:
                continue
            for b in ip.blocks() + ip.indirect():
                if b == 0:
                    continue
                if not self.isize + 2 <= b < self.fsize:
                    probs.append('bad block %d in i-node %d' % (b, ino))
                elif b in used:
                    probs.append('block %d in i-nodes %d and %d' % (b, used[b], ino))
                else:
                    used[b] = ino
        free, nfree, fl, seen = set(), self.nfree, list(self.free), 0
        while nfree > 0:
            nxt = fl[0]
            for b in fl[1:nfree]:
                if b in used:
                    probs.append('free block %d in i-node %d' % (b, used[b]))
                if b in free:
                    probs.append('block %d free twice' % b)
                free.add(b)
            if nxt == 0:
                break
            if nxt in free or nxt in used:
                probs.append('free-list block %d in use' % nxt)
            free.add(nxt)
            w = self.words(nxt)
            nfree, fl = w[0], w[1:101]
            seen += 1
            if seen > self.fsize:
                probs.append('free list loops')
                break
        missing = (self.fsize - self.isize - 2) - len(used) - len(free)
        if missing:
            probs.append('missing %d' % missing)
        return probs, len(free)


def modestr(ip):
    t = {IFDIR: 'd', IFCHR: 'c', IFBLK: 'b'}.get(ip.fmt, '-')
    return '%s%04o' % (t, ip.mode & 0o7777)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    img, cmd, rest = argv[0], argv[1], argv[2:]
    fs = FS(img, write=cmd == 'put')
    if cmd == 'ls':
        ip = fs.namei(rest[0] if rest else '/')
        for ino, name, _ in fs.dirents(ip):
            if ino:
                c = fs.inode(ino)
                print('%5d %s %2d %3d %7d %s' % (ino, modestr(c), c.nlink, c.uid, c.size, name))
    elif cmd == 'cat':
        sys.stdout.buffer.write(fs.namei(rest[0]).read())
    elif cmd == 'tree':
        for p, ip in fs.walk('/'):
            dev = ' %d,%d' % (ip.addr[0] >> 8, ip.addr[0] & 0xff) if ip.fmt in (IFCHR, IFBLK) else ''
            print('%s %2d %3d %7d %s%s' % (modestr(ip), ip.nlink, ip.uid, ip.size, p, dev))
    elif cmd == 'put':
        fs.put_file(rest[0], open(rest[1], 'rb').read())
    elif cmd == 'check':
        probs, nfree = fs.check()
        for p in probs:
            print(p)
        print('%d free' % nfree)
    else:
        print(__doc__)
        return 2
    fs.close()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
