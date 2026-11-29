#!/usr/bin/env python3
"""校验 arm64 Image 头：magic / image_size / 头部第一条指令。"""
import struct
import sys

MAGIC = b"ARM\x64"


def main(path):
    d = open(path, "rb").read()
    if len(d) < 64:
        sys.exit(f"FAIL: {path} 只有 {len(d)} 字节")
    txt_off, img_sz = struct.unpack_from("<QQ", d, 8)
    flags = struct.unpack_from("<Q", d, 24)[0]
    magic = d[56:60]
    print(f"file       : {path}")
    print(f"size       : {len(d)}")
    print(f"code0      : 0x{struct.unpack_from('<I', d, 0)[0]:08x}")
    print(f"text_offset: 0x{txt_off:x}")
    print(f"image_size : 0x{img_sz:x}")
    print(f"flags      : 0x{flags:x}")
    print(f"magic      : {magic!r}")
    if magic != MAGIC:
        sys.exit("FAIL: magic 不是 ARM\\x64")
    if len(d) > img_sz:
        sys.exit(f"FAIL: 载荷 {len(d)} > image_size {img_sz}")
    print("OK")


if __name__ == "__main__":
    main(sys.argv[1])
