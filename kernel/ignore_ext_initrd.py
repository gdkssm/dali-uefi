#!/usr/bin/env python3
"""让内核忽略 LK 传入的外部 initrd (Android vendor ramdisk)。

MTK LK 总会把 vendor_boot + init_boot 的 ramdisk 拼好传给内核，
内核会把外部 initrd 解包到 rootfs，从而覆盖 CONFIG_INITRAMFS_SOURCE
内建的那份，我们自己的 init 永远跑不到。

在 init/initramfs.c 的 populate_rootfs() 里把 initrd_start 清零，
内核就只用内建 initramfs。仅在内建 initramfs 构建时调用。
"""
import sys, pathlib

root = pathlib.Path(sys.argv[1])
f = root / "init" / "initramfs.c"
s = f.read_text()

anchor = "\tif (initrd_start) {"
patch = ("\t/* dali: 忽略 LK 传入的外部 initrd，只用内建 initramfs */\n"
         "\tinitrd_start = 0;\n"
         "\tif (initrd_start) {")

if "dali: 忽略 LK 传入的外部 initrd" in s:
    print("already patched")
    sys.exit(0)

if anchor not in s:
    print("::error::init/initramfs.c 未找到 populate_rootfs 锚点", file=sys.stderr)
    sys.exit(1)

f.write_text(s.replace(anchor, patch, 1))
print("patched:", f)
