#!/usr/bin/env python3
"""解析 vendor_boot 分区，解开 vendor ramdisk（cpio.gz），导出内核模块。

vendor_boot header v3/v4 布局（小端）：
    0x00 magic[8] = "VNDRBOOT"
    0x08 header_version
    0x0C page_size
    0x10 kernel_addr
    0x14 ramdisk_addr
    0x18 vendor_ramdisk_size
    0x1C cmdline[2048]
    0x81C tags_addr
    0x820 name[16]
    0x830 header_size
    0x834 dtb_size
    0x838 dtb_addr(u64)
    v4 追加: 0x840 vendor_ramdisk_table_size / entry_num / entry_size / bootconfig_size
vendor ramdisk 紧跟在 page_size 之后。
"""
import gzip
import io
import os
import struct
import sys


def parse(path):
    d = open(path, 'rb').read()
    assert d[:8] == b'VNDRBOOT', '不是 vendor_boot 镜像: %r' % d[:8]
    ver, page = struct.unpack_from('<II', d, 8)
    kaddr, raddr = struct.unpack_from('<II', d, 0x10)
    vrsize = struct.unpack_from('<I', d, 0x18)[0]
    cmdline = d[0x1C:0x1C + 2048].split(b'\x00')[0]
    hdr_size = struct.unpack_from('<I', d, 0x830)[0]
    dtb_size = struct.unpack_from('<I', d, 0x834)[0]
    info = dict(version=ver, page=page, vendor_ramdisk_size=vrsize,
                header_size=hdr_size, dtb_size=dtb_size,
                cmdline=cmdline.decode('utf-8', 'replace'))
    if ver >= 4:
        info['ramdisk_table_size'] = struct.unpack_from('<I', d, 0x840)[0]
        info['ramdisk_entry_num'] = struct.unpack_from('<I', d, 0x844)[0]
        info['ramdisk_entry_size'] = struct.unpack_from('<I', d, 0x848)[0]
        info['bootconfig_size'] = struct.unpack_from('<I', d, 0x84C)[0]
    off = page
    info['ramdisk_off'] = off
    info['ramdisk_magic'] = d[off:off + 4].hex()
    return d, info


def cpio_extract(blob, out_dir, only=None):
    """解析 newc cpio，按需导出文件。"""
    pos = 0
    n = 0
    extracted = []
    while True:
        if blob[pos:pos + 6] not in (b'070701', b'070702'):
            break
        fields = [int(blob[pos + 6 + i * 8: pos + 14 + i * 8], 16) for i in range(13)]
        mode, fsize, namesize = fields[1], fields[6], fields[11]
        name_off = pos + 110
        name = blob[name_off:name_off + namesize - 1].decode('utf-8', 'replace')
        data_off = (name_off + namesize + 3) // 4 * 4
        data = blob[data_off:data_off + fsize]
        n += 1
        if name == 'TRAILER!!!':
            break
        if only is None or os.path.basename(name) in only:
            target = os.path.join(out_dir, os.path.basename(name))
            os.makedirs(out_dir, exist_ok=True)
            with open(target, 'wb') as f:
                f.write(data)
            extracted.append((os.path.basename(name), fsize))
        pos = (data_off + fsize + 3) // 4 * 4
    return n, extracted


if __name__ == '__main__':
    src, out_dir = sys.argv[1], sys.argv[2]
    d, info = parse(src)
    print('header:', {k: (hex(v) if isinstance(v, int) else v) for k, v in info.items()})
    start = info['ramdisk_off']
    blob = d[start:start + info['vendor_ramdisk_size']]
    if blob[:2] == b'\x1f\x8b':
        print('ramdisk: gzip，解压中...')
        blob = gzip.decompress(blob)
    elif blob[:4] == bytes.fromhex('02214c18'):
        print('ramdisk: lz4 legacy')
        import lz4.block
        pos = 4
        out = bytearray()
        while pos < len(blob):
            sz = struct.unpack_from('<I', blob, pos)[0]
            if sz == 0 or pos + 4 + sz > len(blob):
                break
            out += lz4.block.decompress(blob[pos + 4:pos + 4 + sz], uncompressed_size=16 << 20)
            pos += 4 + sz
        blob = bytes(out)
    print('cpio 大小:', len(blob), 'magic:', blob[:6])
    only = set(sys.argv[3:]) or None
    n, extracted = cpio_extract(blob, out_dir, only)
    print('cpio 条目:', n, ' 导出:', len(extracted))
    for name, size in extracted[:40]:
        print('   %-40s %d' % (name, size))
