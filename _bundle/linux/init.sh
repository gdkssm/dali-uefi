#!/bin/sh
# dali B 槽最小 init —— 证明内核启动 + USB host 是否可用
export PATH=/sbin:/bin:/usr/sbin:/usr/bin
mount -t proc proc /proc 2>/dev/null
mount -t sysfs sys /sys 2>/dev/null
mount -t devtmpfs dev /dev 2>/dev/null

K=$(uname -r)
MODDIR=/lib/modules/$K
say() { echo "DALI-INIT: $*" > /dev/kmsg 2>/dev/null; }

say "start kernel=$K"
[ -f "$MODDIR/modules.dep" ] && { depmod -b / "$K" 2>/dev/null; say "depmod done"; }

for m in phy-mtk-xsphy phy-mtk-mt6379-eusb2-repeater extcon-mtk-usb typec_acc usb_meta mtu3 xhci-mtk-hcd-v2; do
  if modprobe "$m" 2>/dev/null; then say "modprobe $m ok"; else say "modprobe $m FAIL"; fi
done

i=0
while [ $i -lt 40 ]; do
  for d in /dev/sda1 /dev/sdb1 /dev/sda; do
    [ -b "$d" ] && break 2
  done
  sleep 1
  i=$((i+1))
done

mkdir -p /mnt
DEV=""
for d in /dev/sda1 /dev/sdb1; do
  [ -b "$d" ] && { DEV="$d"; break; }
done

if [ -n "$DEV" ]; then
  if mount -t exfat "$DEV" /mnt 2>/dev/null || mount -t vfat "$DEV" /mnt 2>/dev/null || mount -t ext4 "$DEV" /mnt 2>/dev/null; then
    say "mounted $DEV"
    {
      echo "DALI LINUX BOOT OK"
      uname -a
      echo "--- /proc/version ---"
      cat /proc/version
      echo "--- usb devices ---"
      ls /sys/bus/usb/devices 2>/dev/null
      echo "--- block ---"
      ls /dev/sd* 2>/dev/null
      echo "--- modules ---"
      grep -E 'mtu3|xhci|typec|extcon' /proc/modules 2>/dev/null
    } > /mnt/DALI_LINUX_PROOF.txt
    sync
    say "proof written to $DEV"
  else
    say "mount $DEV FAIL"
  fi
else
  say "no usb block device found"
fi

say "sleep 120 then reboot"
sleep 120
sync
reboot -f
