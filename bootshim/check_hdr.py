#!/usr/bin/env python3
"""校验 arm64 Image 头（P1：载荷含内核+initrd）"""
import struct, sys

p = sys.argv[1]
d = open(p, 'rb').read()
assert d[0x38:0x3C] == b'ARM\x64', 'bad magic %r' % d[0x38:0x3C]
text_off = struct.unpack_from('<Q', d, 0x08)[0]
img_size = struct.unpack_from('<Q', d, 0x10)[0]
flags = struct.unpack_from('<Q', d, 0x18)[0]
print('file      = 0x%x (%d bytes)' % (len(d), len(d)))
print('text_off  = 0x%x' % text_off)
print('image_size= 0x%x' % img_size)
print('flags     = 0x%x' % flags)
assert text_off == 0, 'text_offset 必须为 0（P0 实测 LK 跳到 base+0x40）'
assert img_size >= len(d), 'image_size(0x%x) 小于文件(0x%x)' % (img_size, len(d))
assert img_size % 0x200000 == 0, 'image_size 需 2MB 对齐'
print('OK')
