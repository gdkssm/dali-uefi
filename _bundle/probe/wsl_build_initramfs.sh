#!/bin/bash
# 在 WSL 里装配 initramfs（Linux 下符号链接才正常）
set -e
BASE=/mnt/c/Users/Administrator/Documents/ls/_bundle
LIN=$BASE/linux
KVER=6.6.118-android15-8-gf72a02f47f4b-abogki551678766-4k
DEST=$(mktemp -d /tmp/dali-initramfs.XXXXXX)

echo "== 解压 Alpine =="
tar -xzf "$LIN/alpine-minirootfs.tar.gz" -C "$DEST"

echo "== 放模块 =="
mkdir -p "$DEST/lib/modules/$KVER"
cp "$LIN"/vendor_ramdisk/*.ko "$DEST/lib/modules/$KVER"/ 2>/dev/null || true
cp "$LIN"/vendor_ramdisk/modules.* "$DEST/lib/modules/$KVER"/ 2>/dev/null || true
ls "$DEST/lib/modules/$KVER" | wc -l

echo "== 放 init =="
cp "$LIN/init.sh" "$DEST/init"
chmod 755 "$DEST/init"

echo "== 打包 =="
python3 "$BASE/probe/build_initramfs.py" "$DEST" "$LIN/initramfs.cpio.gz"
ls -l "$LIN/initramfs.cpio.gz"
rm -rf "$DEST"
