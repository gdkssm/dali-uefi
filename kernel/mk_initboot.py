#!/usr/bin/env python3
"""把 busybox rootfs 打进 init_boot_b（B 槽 initrd，改动秒级，不必重编内核）。"""
import gzip, io, os, struct, sys

BASE = '/var/minis/mounts/Minis/dali-k80-uefi/images/init_boot_b_orig.img'
SRC = '/var/minis/workspace/dali-k80-uefi/src/repo/kernel/initramfs'
OUT = sys.argv[1] if len(sys.argv) > 1 else '/tmp/init_boot_b.img'

b = bytearray(open(BASE, 'rb').read())
assert b[:8] == b'ANDROID!', 'base 不是 boot image'
ks, rs = struct.unpack_from('<II', b, 8)
print('base ks/rs', ks, rs, 'size', len(b))

# 按 cpio newc 规范打包（不用 shell，避免路径/权限差异）
entries = []
for root, dirs, files in os.walk(SRC):
    dirs.sort()
    for name in sorted(dirs) + sorted(files):
        p = os.path.join(root, name)
        rel = os.path.relpath(p, SRC)
        st = os.lstat(p)
        entries.append((rel, st))
# 目录先于其内容（os.walk 顺序已保证）
ino = 1
buf = bytearray()
def w(s):
    buf.extend(s if isinstance(s, bytes) else s.encode())

def mk(mode, ino, name, data=b''):
    w('070701')                      # magic
    w('%08X' % ino)                  # ino
    w('%08X' % mode)                 # mode
    w('%08X' % 0)                    # uid
    w('%08X' % 0)                    # gid
    w('%08X' % 1)                    # nlink
    w('%08X' % 0)                    # mtime
    w('%08X' % len(data))            # filesize
    w('%08X' % 0)                    # devmajor
    w('%08X' % 0)                    # devminor
    w('%08X' % 0)                    # rdevmajor
    w('%08X' % 0)                    # rdevminor
    w('%08X' % (len(name) + 1))
    w('%08X' % 0)                    # check
    w(name + '\0')
    pad = (-(len(buf)) % 4)
    buf.extend(b'\0' * pad)
    buf.extend(data)
    buf.extend(b'\0' * (-len(buf) % 4))

for rel, st in entries:
    ino += 1
    name = './' + rel
    if os.path.isdir(os.path.join(SRC, rel)):
        mk(0o040755, ino, name)
    elif os.path.islink(os.path.join(SRC, rel)):
        mk(0o120777, ino, name, os.readlink(os.path.join(SRC, rel)).encode())
    else:
        data = open(os.path.join(SRC, rel), 'rb').read()
        mk(0o100755, ino, name, data)
# trailer
mk(0, 0, 'TRAILER!!!')

rd = gzip.compress(bytes(buf), 9)
print('ramdisk', len(rd))
assert len(rd) < 0x1000 * 0x1000, '太大'

out = bytearray(b)
out[0x1000:0x1000 + len(rd)] = rd
struct.pack_into('<I', out, 0x0c, len(rd))   # ramdisk_size
open(OUT, 'wb').write(out)
print('wrote', OUT, len(out))
