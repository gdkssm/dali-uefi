#!/usr/bin/env python3
"""用模板 init_boot 镜像 + 新 ramdisk.gz 打出 init_boot_b 镜像。
用法: mkinitsboot.py <模板.img> <ramdisk.gz> <out.img>
模板取当前/原厂 init_boot（kernel_size=0，ramdisk 位于 0x1000）。"""
import struct, sys

PG = 4096

def main():
    tmpl, ram, out = sys.argv[1:4]
    d = bytearray(open(tmpl, 'rb').read())
    r = open(ram, 'rb').read()
    assert d[:8] == b'ANDROID!', 'not an android boot image'
    ks, = struct.unpack('<I', d[8:12])
    rs, = struct.unpack('<I', d[12:16])
    assert ks == 0, 'template must have kernel_size=0 (init_boot)'
    # 旧 ramdisk 区域清零（按页向上取整）
    old = (rs + PG - 1) // PG * PG
    d[PG:PG + old] = b'\x00' * old
    d[PG:PG + len(r)] = r
    struct.pack_into('<I', d, 12, len(r))
    open(out, 'wb').write(d)
    print(f'OK ramdisk {len(r)} (old {rs}) -> {out} size {len(d)}')

if __name__ == '__main__':
    main()
