#!/usr/bin/env python3
"""把静态 /init 追加进 init_boot 的原厂 LZ4-legacy ramdisk，保持格式一致。

用法: python build_init_boot.py <stock_init_boot.img> <init_binary> <out.img>
"""
import struct
import sys

import lz4.block

MAGIC = bytes.fromhex('02214c18')
PAGE = 4096


def lz4_legacy_decompress(b):
    assert b[:4] == MAGIC, b[:4].hex()
    pos, out = 4, bytearray()
    while pos + 4 <= len(b):
        sz = struct.unpack_from('<I', b, pos)[0]
        if sz == 0 or pos + 4 + sz > len(b):
            break
        out += lz4.block.decompress(b[pos + 4:pos + 4 + sz], uncompressed_size=16 << 20)
        pos += 4 + sz
    return bytes(out)


def lz4_legacy_compress(data, chunk=8 << 20):
    out = bytearray(MAGIC)
    for i in range(0, len(data), chunk):
        blk = data[i:i + chunk]
        c = lz4.block.compress(blk, store_size=False)
        out += struct.pack('<I', len(c)) + c
    return bytes(out)


def cpio_entry(name, mode, data, ino=1):
    name_b = name.encode() + b'\x00'
    hdr = b'070701'
    for v in (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name_b), 0):
        hdr += b'%08X' % v
    name_pad = b'\x00' * ((4 - (110 + len(name_b)) % 4) % 4)
    data_pad = b'\x00' * ((4 - len(data) % 4) % 4)
    return hdr + name_b + name_pad + data + data_pad


def main():
    stock, init_bin, out = sys.argv[1], sys.argv[2], sys.argv[3]
    d = bytearray(open(stock, 'rb').read())
    assert d[:8] == b'ANDROID!'
    rs = struct.unpack_from('<I', d, 12)[0]
    ram = bytes(d[PAGE:PAGE + rs])
    print('stock ramdisk: %d 字节, magic=%s' % (rs, ram[:4].hex()))

    raw = lz4_legacy_decompress(ram)
    print('解压后 cpio: %d 字节, magic=%s' % (len(raw), raw[:6]))

    # 往返自检
    rt = lz4_legacy_decompress(lz4_legacy_compress(raw))
    print('LZ4 往返自检:', 'OK' if rt == raw else '不一致!')
    if rt != raw:
        return 1

    tp = raw.rfind(b'TRAILER!!!') - 110
    assert raw[tp:tp + 6] == b'070701', '找不到 trailer'
    tail = raw[tp:]

    init_data = open(init_bin, 'rb').read()
    our = cpio_entry('init', 0o100755, init_data, ino=9999)
    print('追加 /init: %d 字节 (cpio 条目 %d 字节)' % (len(init_data), len(our)))

    combined = raw[:tp] + our + tail
    print('合并后 cpio:', len(combined))

    comp = lz4_legacy_compress(combined)
    print('压缩后 ramdisk:', len(comp), '字节 (原 %d)' % rs)
    if len(comp) > len(d) - PAGE:
        print('超出分区容量!')
        return 1

    struct.pack_into('<I', d, 12, len(comp))
    d[PAGE:] = b'\x00' * (len(d) - PAGE)
    d[PAGE:PAGE + len(comp)] = comp
    open(out, 'wb').write(bytes(d))
    print('写出', out, len(d), '字节')
    return 0


if __name__ == '__main__':
    sys.exit(main())
