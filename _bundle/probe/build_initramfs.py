#!/usr/bin/env python3
"""把目录打成 cpio(newc) + gzip 的 initramfs（纯 Python，不依赖 cpio 命令）。

用法: python build_initramfs.py <src_dir> <out.cpio.gz>
"""
import gzip
import os
import stat
import sys


def _pad4(b):
    return b + b'\x00' * ((4 - len(b) % 4) % 4)


def entry(name, mode, data, ino):
    name_b = name.encode() + b'\x00'
    hdr = b'070701'
    hdr += b'%08X' % ino
    hdr += b'%08X' % mode
    hdr += b'%08X' % 0
    hdr += b'%08X' % 0
    hdr += b'%08X' % 1
    hdr += b'%08X' % 0
    hdr += b'%08X' % len(data)
    hdr += b'%08X' % 0
    hdr += b'%08X' % 0
    hdr += b'%08X' % 0
    hdr += b'%08X' % 0
    hdr += b'%08X' % len(name_b)
    hdr += b'%08X' % 0
    # newc: (110 + namesize) 必须是 4 的倍数；数据区按 4 对齐
    name_pad = b'\x00' * ((4 - (110 + len(name_b)) % 4) % 4)
    data_pad = b'\x00' * ((4 - len(data) % 4) % 4)
    return hdr + name_b + name_pad + data + data_pad


def build(src, out):
    dirs, files, links = [], [], []
    ino = 1
    for root, dnames, fnames in os.walk(src):
        dnames.sort()
        rel_root = os.path.relpath(root, src)
        rel_root = '' if rel_root == '.' else rel_root.replace('\\', '/')
        for d in dnames:
            dirs.append((os.path.join(rel_root, d) if rel_root else d).replace('\\', '/'))
        for f in sorted(fnames):
            full = os.path.join(root, f)
            rel = (os.path.join(rel_root, f) if rel_root else f).replace('\\', '/')
            st = os.lstat(full)
            if stat.S_ISLNK(st.st_mode):
                links.append((rel, os.readlink(full).encode()))
            elif stat.S_ISREG(st.st_mode):
                files.append((rel, stat.S_IMODE(st.st_mode) or 0o644, open(full, 'rb').read()))

    blob = bytearray()
    for d in sorted(dirs):
        blob += entry(d, stat.S_IFDIR | 0o755, b'', ino); ino += 1
    for name, target in sorted(links):
        blob += entry(name, stat.S_IFLNK | 0o777, target, ino); ino += 1
    for name, mode, data in files:
        blob += entry(name, stat.S_IFREG | mode, data, ino); ino += 1
    blob += entry('TRAILER!!!', 0, b'', 0)

    raw = bytes(blob)
    with gzip.open(out, 'wb', compresslevel=6) as f:
        f.write(raw)
    print('initramfs: %d 目录 + %d 文件 + %d 链接, cpio %d 字节, gzip %d 字节'
          % (len(dirs), len(files), len(links), len(raw), os.path.getsize(out)))


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
