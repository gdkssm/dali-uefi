#!/usr/bin/env python3
"""把裸 stub 包成合法 arm64 Image（64B 头 + 代码），用于验证 LK 是否跳进 kernel 入口。"""
import struct, sys
code = open(sys.argv[1], 'rb').read()
hdr = bytearray(64)
# code0: b <offset 0x40>  ; code1: nop
struct.pack_into('<I', hdr, 0, 0x14000000 | ((0x40 - 0) // 4))
struct.pack_into('<I', hdr, 4, 0xD503201F)
struct.pack_into('<Q', hdr, 8, 0)                    # text_offset
struct.pack_into('<Q', hdr, 16, 0x1000)              # image_size (宽松)
struct.pack_into('<Q', hdr, 24, 0)                   # flags
hdr[0x38:0x3C] = b'ARM\x64'
img = bytes(hdr) + code
img += bytes((-len(img)) % 16)
open(sys.argv[2], 'wb').write(img)
print('Image %d bytes, magic %r' % (len(img), img[0x38:0x3C]))
