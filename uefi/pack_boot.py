#!/usr/bin/env python3
"""dali UEFI 引导镜像打包（等价于 tools/dali/package.py 的核心逻辑，但不需要离线备份）。

流程:
  DaliShim.S (clang -DFD_BASE/-DFD_SIZE) -> ld.lld -> llvm-objcopy -> shim(4096B)
  raw = shim + SILICIUM_UEFI.fd (64MiB)
  lz4 -l (legacy 格式, LK 认这个)
  header 用 boot_v4_header.bin(4096B, 原厂 boot_b 头) 打补丁: kernel_size / ramdisk 0 / 清 1580 处签名
  4K 对齐, 不超过 boot_b 分区大小
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess

FD_BASE = 0xC1000000
FD_SIZE = 0x4000000


def run(cmd, stdin=None):
    return subprocess.run(cmd, check=True, input=stdin,
                          stdout=subprocess.PIPE).stdout


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--uefi', type=Path, required=True)
    p.add_argument('--header', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--limit', type=int, default=64 * 1024 * 1024)
    a = p.parse_args()
    uefi = a.uefi.resolve()
    a.out.mkdir(parents=True, exist_ok=True)

    fv = uefi / 'Build/daliPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd'
    if not fv.is_file():
        alt = uefi / 'Mu-dali.bin'
        print('FV 缺失，退回 %s' % alt)
        fv = alt
    fd = fv.read_bytes()
    print('FD %s %d bytes' % (fv, len(fd)))
    if len(fd) != FD_SIZE:
        raise SystemExit('FD 大小不是 64MiB: %d' % len(fd))

    shim_obj, shim_elf, shim = a.out / 'DaliShim.o', a.out / 'DaliShim.elf', a.out / 'DaliShim.bin'
    run(['clang', '--target=aarch64-none-elf', '-c', str(uefi / 'BootShim/DaliShim.S'),
         '-o', str(shim_obj), '-DFD_BASE=%#x' % FD_BASE, '-DFD_SIZE=%#x' % FD_SIZE])
    run(['ld.lld', '-m', 'aarch64elf', '--image-base=0', '-Ttext=0', '-e', '_start',
         str(shim_obj), '-o', str(shim_elf)])
    run(['llvm-objcopy', '-O', 'binary', str(shim_elf), str(shim)])
    shim_data = shim.read_bytes()
    print('shim %d bytes' % len(shim_data))
    if len(shim_data) != 4096:
        raise SystemExit('shim 不是 4096 字节')

    raw = shim_data + fd
    if raw[56:60] != b'ARM\x64':
        raise SystemExit('ARM64 Image header magic 不对: %r' % raw[56:60])
    if struct.unpack_from('<Q', raw, 16)[0] != len(raw):
        raise SystemExit('Image header text_offset/size 字段不对')
    (a.out / 'Image').write_bytes(raw)

    comp = run(['lz4', '-l', '-c'], stdin=raw)
    back = run(['lz4', '-d', '-c'], stdin=comp)
    if back != raw:
        raise SystemExit('lz4 往返校验失败')
    print('lz4 legacy %d -> %d bytes' % (len(raw), len(comp)))

    header = bytearray(a.header.read_bytes())
    if len(header) != 4096 or header[:8] != b'ANDROID!' or struct.unpack_from('<I', header, 40)[0] != 4:
        raise SystemExit('header 模板不是 boot v4')
    struct.pack_into('<I', header, 8, len(comp))
    struct.pack_into('<I', header, 12, 0)
    struct.pack_into('<I', header, 1580, 0)
    image = bytes(header) + comp
    image += bytes((-len(image)) % 4096)
    if len(image) > a.limit:
        raise SystemExit('镜像 %d 超过分区上限 %d' % (len(image), a.limit))
    target = a.out / 'UniXNU-dali-uefi-boot.img'
    target.write_bytes(image)
    print(json.dumps({'image': str(target), 'bytes': len(image),
                      'sha256': hashlib.sha256(image).hexdigest(),
                      'fd_sha256': hashlib.sha256(fd).hexdigest()}, indent=2))


if __name__ == '__main__':
    main()
