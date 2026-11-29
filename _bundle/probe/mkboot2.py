#!/usr/bin/env python3
"""mkboot2 —— 生成带 ramdisk / cmdline 的 boot 镜像（保留原厂 AVB 结构）。

比 mkboot.py 多的能力：
  * 可写入 ramdisk（initramfs），自动页对齐
  * 可设置 cmdline
  * 内核自动 gzip 压缩（LK 的解压器只认 gzip，见 findings.md §3.3）

用法：
    python mkboot2.py --stock newsys_boot.img --kernel Image --ramdisk initramfs.cpio.gz \
                      --cmdline "console=tty0 root=/dev/sda2" -o boot_b.img
"""
import argparse
import gzip
import hashlib
import struct
import sys

PAGE = 4096
HDR_CMDLINE_OFF = 44          # v3/v4 头里 cmdline 的偏移
CMDLINE_MAX = 1536            # BOOT_ARGS_SIZE(512) + BOOT_EXTRA_ARGS_SIZE(1024)


def align(n, a=PAGE):
    return (n + a - 1) // a * a


def read_header_fields(hdr):
    ks, rs = struct.unpack_from('<II', hdr, 8)
    hdr_size = struct.unpack_from('<I', hdr, 20)[0]
    hv = struct.unpack_from('<I', hdr, 40)[0]
    return ks, rs, hdr_size, hv


def build(stock_bytes, kernel, ramdisk=b'', cmdline=None, compress=True):
    b = bytearray(stock_bytes)
    ks_old, rs_old, hdr_size, hv = read_header_fields(b[:PAGE])
    assert b[:8] == b'ANDROID!', '不是 Android boot image'
    assert hv in (3, 4), '只支持 header v3/v4，当前 v%d' % hv

    if compress:
        kernel = gzip.compress(kernel, 9)
    assert kernel[:2] == b'\x1f\x8b', '内核必须是 gzip（LK 只认 gzip）'

    if cmdline is not None:
        raw = cmdline.encode()[:CMDLINE_MAX - 1]
        b[HDR_CMDLINE_OFF:HDR_CMDLINE_OFF + CMDLINE_MAX] = raw + b'\x00' * (CMDLINE_MAX - len(raw))

    # 旧 vbmeta 位置（footer 描述）
    footer = bytes(b[-64:])
    has_avb = footer[:4] == b'AVBf'
    if has_avb:
        _maj, _min_ = struct.unpack('>II', footer[4:12])
        ois, voff, vsz = struct.unpack('>QQQ', footer[12:36])
        assert voff + vsz <= len(b) - 64, 'vbmeta 越界'
        vbmeta = bytes(b[voff:voff + vsz])
        b[voff:voff + vsz] = b'\x00' * vsz

    # 布局：header | kernel | ramdisk | (pad) | vbmeta | footer
    k_off = PAGE
    k_end = k_off + len(kernel)
    r_off = align(k_end)
    r_end = r_off + len(ramdisk)
    new_voff = align(r_end)

    # 先清掉旧内核/ramdisk 覆盖区域，避免残留
    region_end = r_off + max(len(ramdisk), rs_old) if ramdisk else max(k_end, PAGE + max(ks_old, rs_old))
    if has_avb:
        region_end = max(region_end, new_voff)
    b[k_off:region_end] = b'\x00' * (region_end - k_off)

    b[k_off:k_end] = kernel
    if ramdisk:
        b[r_off:r_end] = ramdisk

    struct.pack_into('<I', b, 8, len(kernel))
    struct.pack_into('<I', b, 12, len(ramdisk))

    if has_avb:
        assert new_voff + vsz < len(b) - 64, 'vbmeta 搬到新位置后越界'
        b[new_voff:new_voff + vsz] = vbmeta
        nf = bytearray(footer)
        struct.pack_into('>Q', nf, 12, new_voff)   # original_image_size
        struct.pack_into('>Q', nf, 20, new_voff)   # vbmeta_offset
        b[-64:] = nf

    return bytes(b), dict(kernel_off=k_off, kernel_size=len(kernel),
                          ramdisk_off=r_off if ramdisk else 0, ramdisk_size=len(ramdisk),
                          vbmeta_off=new_voff if has_avb else 0)


def parse(img):
    ks, rs = struct.unpack_from('<II', img, 8)
    hv = struct.unpack_from('<I', img, 40)[0]
    out = {'magic': img[:8], 'kernel_size': ks, 'ramdisk_size': rs, 'header_version': hv}
    out['kernel_at'] = img[PAGE:PAGE + 4].hex()
    if rs:
        r_off = align(PAGE + ks)
        out['ramdisk_at'] = img[r_off:r_off + 4].hex()
    if img[-64:-60] == b'AVBf':
        ois, voff, vsz = struct.unpack('>QQQ', img[-64 + 12:-64 + 36])
        out['avb'] = dict(original_image_size=ois, vbmeta_offset=voff, vbmeta_size=vsz)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', required=True, help='原厂 boot 镜像（作模板/母本）')
    ap.add_argument('--kernel', required=True, help='裸 arm64 Image（会自动 gzip）')
    ap.add_argument('--ramdisk', help='initramfs（cpio.gz）')
    ap.add_argument('--cmdline', help='内核命令行（覆盖原厂）')
    ap.add_argument('--no-compress', action='store_true', help='内核已是 gzip 时使用')
    ap.add_argument('-o', '--out', required=True)
    a = ap.parse_args()

    stock = open(a.stock, 'rb').read()
    kernel = open(a.kernel, 'rb').read()
    ramdisk = open(a.ramdisk, 'rb').read() if a.ramdisk else b''
    img, info = build(stock, kernel, ramdisk, a.cmdline, compress=not a.no_compress)
    open(a.out, 'wb').write(img)
    print('wrote %s  (%d bytes)' % (a.out, len(img)))
    for k, v in info.items():
        print('  %-12s %s' % (k, hex(v) if isinstance(v, int) else v))
    p = parse(img)
    print('  校验: magic=%s kernel_size=%#x ramdisk_size=%#x hdr=v%d kernel@%s'
          % (p['magic'].decode('latin-1'), p['kernel_size'], p['ramdisk_size'],
             p['header_version'], p['kernel_at']))
    if 'avb' in p:
        print('  avb : %s' % p['avb'])
    print('  md5 : %s' % hashlib.md5(img).hexdigest())


if __name__ == '__main__':
    main()
