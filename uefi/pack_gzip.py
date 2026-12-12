#!/usr/bin/env python3
"""把已有 raw Image(shim+FV) 用 gzip 重新打 boot v4，用于验证 LK 的 gzip 解压路径。"""
import gzip, hashlib, struct, sys
from pathlib import Path

raw = Path(sys.argv[1]).read_bytes()
hdr = bytearray(Path(sys.argv[2]).read_bytes())
comp = gzip.compress(raw, 9)
assert gzip.decompress(comp) == raw
print('gzip %d -> %d' % (len(raw), len(comp)))
assert len(hdr) == 4096 and hdr[:8] == b'ANDROID!' and struct.unpack_from('<I', hdr, 40)[0] == 4
struct.pack_into('<I', hdr, 8, len(comp))
struct.pack_into('<I', hdr, 12, 0)
struct.pack_into('<I', hdr, 1580, 0)
img = bytes(hdr) + comp
img += bytes((-len(img)) % 4096)
Path(sys.argv[3]).write_bytes(img)
print('out %d bytes md5 %s' % (len(img), hashlib.md5(img).hexdigest()))
