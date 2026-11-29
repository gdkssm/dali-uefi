#!/bin/bash
# 构建 dali B 槽用的精简 initramfs（< 8MB）
set -e
BASE=/mnt/c/Users/Administrator/Documents/ls/_bundle
ALPINE=/tmp/alpine-root
DEST=/tmp/mini-root
LIN=$BASE/linux

rm -rf "$ALPINE" "$DEST"
mkdir -p "$ALPINE" "$DEST"/{bin,lib,proc,sys,dev,mnt,tmp,usr/bin}

echo "== 解压 Alpine =="
tar -xzf "$LIN/alpine-minirootfs.tar.gz" -C "$ALPINE"

echo "== 关键文件大小 =="
ls -l "$ALPINE/bin/busybox" "$ALPINE/lib/ld-musl-aarch64.so.1" 2>/dev/null

echo "== 组装最小树 =="
cp "$ALPINE/bin/busybox" "$DEST/bin/busybox"
ln -sf busybox "$DEST/bin/sh"
cp "$ALPINE/lib/ld-musl-aarch64.so.1" "$DEST/lib/ld-musl-aarch64.so.1"
ln -sf ld-musl-aarch64.so.1 "$DEST/lib/libc.musl-aarch64.so.1"

echo "== 写 init =="
cat > "$DEST/init" <<'EOF'
#!/bin/sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t proc proc /proc 2>/dev/null
mount -t sysfs sys /sys 2>/dev/null
mount -t devtmpfs dev /dev 2>/dev/null
K=$(uname -r)
echo "DALI-INIT: start, kernel=$K" > /dev/kmsg 2>/dev/null
echo "DALI-INIT: cmdline=$(cat /proc/cmdline)" > /dev/kmsg 2>/dev/null

if [ -d "/lib/modules/$K" ]; then
  echo "DALI-INIT: modules dir found" > /dev/kmsg 2>/dev/null
  depmod -b / "$K" 2>/dev/null
  for m in phy-mtk-xsphy phy-mtk-mt6379-eusb2-repeater extcon-mtk-usb typec_acc usb_meta mtu3 xhci-mtk-hcd-v2; do
    modprobe "$m" 2>/dev/null && echo "DALI-INIT: modprobe $m ok" > /dev/kmsg 2>/dev/null
  done
else
  echo "DALI-INIT: no modules dir (vendor ramdisk not merged?)" > /dev/kmsg 2>/dev/null
fi

i=0
while [ $i -lt 20 ]; do
  [ -b /dev/sda1 ] || [ -b /dev/sda ] || [ -b /dev/sdb1 ] && break
  sleep 1; i=$((i+1))
done

mkdir -p /mnt
DEV=""
for d in /dev/sda1 /dev/sdb1 /dev/sda; do [ -b "$d" ] && { DEV="$d"; break; }; done

if [ -n "$DEV" ]; then
  for fs in exfat vfat ext4; do
    mount -t $fs "$DEV" /mnt 2>/dev/null && break
  done
  if mountpoint -q /mnt; then
    {
      echo "DALI LINUX BOOT OK"
      uname -a
      cat /proc/version
      echo "--- usb ---"; ls /sys/bus/usb/devices 2>/dev/null
      echo "--- block ---"; ls /dev/sd* 2>/dev/null
      echo "--- modules ---"; grep -E 'mtu3|xhci|typec|extcon' /proc/modules 2>/dev/null
      echo "--- cmdline ---"; cat /proc/cmdline
    } > /mnt/DALI_LINUX_PROOF.txt 2>/dev/null
    sync
    echo "DALI-INIT: proof written to $DEV" > /dev/kmsg 2>/dev/null
  fi
fi

echo "DALI-INIT: sleep 30 then reboot" > /dev/kmsg 2>/dev/null
sleep 30
sync
reboot -f
EOF
chmod 755 "$DEST/init"

echo "== 树大小 =="
du -sh "$DEST"
find "$DEST" -type f | wc -l

echo "== 打包 =="
python3 "$BASE/probe/build_initramfs.py" "$DEST" "$LIN/initramfs_mini.cpio.gz"
ls -l "$LIN/initramfs_mini.cpio.gz"
