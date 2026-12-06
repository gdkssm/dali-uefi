#!/usr/bin/env python3
"""让内核忽略 bootloader 传进来的外部 initrd，只用 CONFIG_INITRAMFS_SOURCE 内建的 initramfs。

做法：把 init/initramfs.c 里
    err = unpack_to_rootfs((char *)initrd_start,
改成
    err = 0 && unpack_to_rootfs((char *)initrd_start,
即整段外部 ramdisk 解包被短路，err 仍为 0，不会 panic。
"""
import re
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
f = root / "init" / "initramfs.c"


def die(msg):
    print(f"::error::{msg}")
    sys.exit(1)


if not f.is_file():
    die(f"找不到 {f}")

src = f.read_text()
pat = re.compile(r"err = unpack_to_rootfs\(\(char \*\)initrd_start")
src, n = pat.subn("if (0) err = unpack_to_rootfs((char *)initrd_start", src)
if not n:
    ctx = [l for l in src.splitlines() if "initrd_start" in l][:8]
    print("::error::未找到 initrd_start 解包锚点，候选行：")
    for l in ctx:
        print("   ", l.strip())
    sys.exit(1)

f.write_text(src)
print(f"补丁完成：短路了 {n} 处外部 initrd 解包（{f}）")
