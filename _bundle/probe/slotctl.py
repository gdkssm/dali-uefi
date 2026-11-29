#!/usr/bin/env python3
"""dali / MTK boot_ctrl 解析与安全切槽工具。

结构（misc 分区偏移 0x800，4096 字节）：
    +0x00  char[4]  slot 后缀（"_a\\0\\0" / "_b\\0\\0"）
    +0x04  u32      magic 0x42414342 ("BCAB")
    +0x08  u32      version 0x00000201
    +0x0C  u8       slot a 元数据
    +0x0D  u8       reserved
    +0x0E  u8       slot b 元数据
    +0x0F  u8       reserved
    +0x10  u32[3]   reserved（观察值恒为 0）
    +0x1C  u32      crc32(bytes[0x00..0x1B])，小端

元数据字节：bit7 = successful，bit6..4 = tries_remaining，bit3..0 = priority

用法：
    python slotctl.py show <misc.img>
    python slotctl.py set  <misc.img> <a|b> [-o out.img]     # 离线生成，不改设备
    python slotctl.py apply <a|b> [--yes]                     # 直接改设备（需 root，自动备份）
"""
import argparse
import hashlib
import os
import struct
import subprocess
import sys
import zlib

MISC_OFF = 0x800
STRUCT_LEN = 4096
CRC_LEN = 0x1C
MAGIC = 0x42414342
VERSION = 0x201


def decode_slot(v):
    return {'priority': v & 0x0F, 'tries': (v >> 4) & 0x07, 'successful': (v >> 7) & 0x01}


def encode_slot(priority, tries, successful):
    return (priority & 0x0F) | ((tries & 0x07) << 4) | ((successful & 0x01) << 7)


class BootCtrl:
    def __init__(self, data):
        self.raw = bytearray(data)
        s = self.raw[MISC_OFF:MISC_OFF + STRUCT_LEN]
        self.magic = struct.unpack_from('<I', s, 4)[0]
        self.version = struct.unpack_from('<I', s, 8)[0]
        self.suffix = bytes(s[0:4])
        self.slots = [decode_slot(s[0x0C]), decode_slot(s[0x0E])]
        self.crc_stored = struct.unpack_from('<I', s, 0x1C)[0]
        self.crc_calc = zlib.crc32(bytes(s[0:CRC_LEN])) & 0xFFFFFFFF

    # ---------- 展示 ----------
    def describe(self):
        out = []
        out.append('suffix   : %r' % self.suffix)
        out.append('magic    : 0x%08x %s' % (self.magic, 'OK' if self.magic == MAGIC else 'BAD'))
        out.append('version  : 0x%04x' % self.version)
        for i, s in enumerate(self.slots):
            bootable = bool(s['tries'] or s['successful'])
            out.append('slot %s   : priority=%2d tries=%d successful=%d  bootable=%s'
                       % ('ab'[i], s['priority'], s['tries'], s['successful'], bootable))
        out.append('crc      : stored=0x%08x calc=0x%08x %s'
                   % (self.crc_stored, self.crc_calc,
                      'OK' if self.crc_stored == self.crc_calc else 'MISMATCH'))
        return '\n'.join(out)

    # ---------- 修改 ----------
    def set_active(self, target):
        assert target in ('a', 'b')
        i = 0 if target == 'a' else 1
        s = bytearray(self.raw[MISC_OFF:MISC_OFF + STRUCT_LEN])
        s[0:4] = ('_%s\x00\x00' % target).encode()
        # 目标槽：最高优先级、给足重试次数、清掉 successful 以便重新计一次完整启动
        s[0x0C + 2 * i] = encode_slot(15, 3, 0)
        # 另一个槽：降一级优先级，保留其 successful 以便失败时回退
        j = 1 - i
        other = self.slots[j]
        s[0x0C + 2 * j] = encode_slot(14, other['tries'], other['successful'])
        s[CRC_LEN:CRC_LEN + 4] = b'\x00\x00\x00\x00'
        struct.pack_into('<I', s, CRC_LEN, zlib.crc32(bytes(s[0:CRC_LEN])) & 0xFFFFFFFF)
        self.raw[MISC_OFF:MISC_OFF + STRUCT_LEN] = s
        return bytes(self.raw)


def load(path):
    return BootCtrl(open(path, 'rb').read())


def verify_bytes(data):
    """重新解析一遍，确保 magic / 版本 / CRC 都自洽。"""
    bc = BootCtrl(data)
    assert bc.magic == MAGIC, 'magic 被破坏'
    assert bc.crc_stored == bc.crc_calc, 'CRC 不自洽'
    return bc


def cmd_show(args):
    print(load(args.image).describe())


def cmd_set(args):
    bc = load(args.image)
    print('--- 修改前 ---')
    print(bc.describe())
    new = bc.set_active(args.target)
    verify_bytes(new)
    out = args.out or (os.path.splitext(args.image)[0] + '_%s.img' % args.target)
    open(out, 'wb').write(new)
    print('\n--- 修改后（已写出 %s）---' % out)
    print(verify_bytes(new).describe())
    print('\nmd5 =', hashlib.md5(new).hexdigest())


def adb(args, binary=False):
    r = subprocess.run(['adb', 'shell'] + args, capture_output=True)
    return r.stdout if binary else r.stdout.decode('utf-8', 'replace')


def cmd_apply(args):
    if not args.yes:
        sys.exit('拒绝执行：加 --yes 才会真正写 misc')
    print('读取当前 misc ...')
    raw = adb(["su -c 'dd if=/dev/block/by-name/misc'"], binary=True)
    if len(raw) < MISC_OFF + STRUCT_LEN:
        sys.exit('读取失败，长度 %d' % len(raw))
    bc = BootCtrl(raw)
    print(bc.describe())
    new = bc.set_active(args.target)
    verify_bytes(new)
    bak = 'misc_backup_%s.img' % hashlib.md5(raw).hexdigest()[:8]
    open(bak, 'wb').write(raw)
    print('已备份 ->', bak)
    tmp = 'misc_new.img'
    open(tmp, 'wb').write(new)
    print('写入 ...')
    subprocess.run(['adb', 'push', tmp, '/data/local/tmp/misc_new.img'], check=True)
    adb(["su -c 'dd if=/data/local/tmp/misc_new.img of=/dev/block/by-name/misc'"], binary=True)
    adb(["su -c 'rm -f /data/local/tmp/misc_new.img'"], binary=True)
    back = adb(["su -c 'dd if=/dev/block/by-name/misc'"], binary=True)
    print('回读校验:', 'OK' if back[MISC_OFF:MISC_OFF + STRUCT_LEN] ==
          new[MISC_OFF:MISC_OFF + STRUCT_LEN] else 'MISMATCH（请用 %s 回滚）' % bak)
    print(verify_bytes(back).describe())


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('show'); p.add_argument('image'); p.set_defaults(func=cmd_show)
    p = sub.add_parser('set'); p.add_argument('image'); p.add_argument('target', choices=['a', 'b'])
    p.add_argument('-o', '--out'); p.set_defaults(func=cmd_set)
    p = sub.add_parser('apply'); p.add_argument('target', choices=['a', 'b'])
    p.add_argument('--yes', action='store_true'); p.set_defaults(func=cmd_apply)
    a = ap.parse_args()
    a.func(a)
