#!/usr/bin/env python3
"""装配 B 槽 Linux 的 initramfs：Alpine minirootfs + 内核模块 + 自定义 init。"""
import os
import shutil
import subprocess
import sys
import tarfile

ROOT = r'C:\Users\Administrator\Documents\ls\_bundle\linux'
STAGE = os.path.join(ROOT, 'initramfs')
MODSRC = os.path.join(ROOT, 'vendor_ramdisk')
KVER = '6.6.118-android15-8-gf72a02f47f4b-abogki551678766-4k'
PROBE = r'C:\Users\Administrator\Documents\ls\_bundle\probe'

INIT = '''#!/bin/sh
# dali B 槽最小 init —— 目标：证明内核起来了、USB host 通了
export PATH=/sbin:/bin:/usr/sbin:/usr/bin
mount -t proc proc /proc 2>/dev/null
mount -t sysfs sys /sys 2>/dev/null
mount -t devtmpfs dev /dev 2>/dev/null

K=$(uname -r)
MODDIR=/lib/modules/$K
LOG=/dev/kmsg
say() { echo "DALI-INIT: $*" > $LOG 2>/dev/null; }

say "start kernel=$K"
if [ -f $MODDIR/modules.dep ]; then
  depmod -b / $K 2>/dev/null || true
  say "depmod done"
fi

for m in phy-mtk-xsphy phy-mtk-mt6379-eusb2-repeater extcon-mtk-usb typec_acc usb_meta mtu3 xhci-mtk-hcd-v2; do
  if modprobe "$m" 2>/dev/null; then say "modprobe $m ok"; else say "modprobe $m FAIL"; fi
done

# 等 U 盘出现（最多 40 秒）
i=0
while [ $i -lt 40 ]; do
  for d in /dev/sda1 /dev/sdb1 /dev/sda; do
    [ -b "$d" ] && { say "found $d"; break 2; }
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
  if mount -t exfat "$DEV" /mnt 2>/dev/null || mount -t vfat "$DEV" /mnt 2>/dev/null || \
     mount -t ext4 "$DEV" /mnt 2>/dev/null; then
    say "mounted $DEV"
    {
      echo "DALI LINUX BOOT OK  $(date 2>/dev/null)"
      uname -a
      echo "--- /proc/version ---"
      cat /proc/version
      echo "--- lsusb-ish: /sys/bus/usb/devices ---"
      ls /sys/bus/usb/devices 2>/dev/null
      echo "--- block devices ---"
      ls /dev/sd* 2>/dev/null
      echo "--- modules loaded ---"
      grep -E 'mtu3|xhci|typec|extcon' /proc/modules
    } > /mnt/DALI_LINUX_PROOF.txt
    sync
    say "proof written"
  else
    say "mount $DEV FAIL"
  fi
else
  say "no usb block device"
fi

say "sleep 120 then reboot"
sleep 120
sync
reboot -f
'''

MODULES = ['mtu3.ko', 'xhci-mtk-hcd-v2.ko', 'extcon-mtk-usb.ko', 'phy-mtk-xsphy.ko',
           'phy-mtk-mt6379-eusb2-repeater.ko', 'usb_boost.ko', 'usb_dp_selector.ko',
           'usb_meta.ko', 'typec_acc.ko', 'usb_offload.ko']


def main():
    alpine = os.path.join(ROOT, 'alpine-minirootfs.tar.gz')
    if os.path.exists(STAGE):
        shutil.rmtree(STAGE)
    os.makedirs(STAGE)
    print('解压 Alpine minirootfs ...')
    with tarfile.open(alpine, 'r:gz') as t:
        t.extractall(STAGE)

    moddir = os.path.join(STAGE, 'lib', 'modules', KVER)
    os.makedirs(moddir, exist_ok=True)
    copied = 0
    for name in os.listdir(MODSRC):
        src = os.path.join(MODSRC, name)
        if name.endswith('.ko') or name.startswith('modules.'):
            shutil.copy2(src, moddir)
            copied += 1
    for extra in MODULES:
        p = os.path.join(MODSRC, extra)
        if os.path.exists(p) and not os.path.exists(os.path.join(moddir, extra)):
            shutil.copy2(p, moddir)
            copied += 1
    print('模块复制: %d 个' % copied)

    init_p = os.path.join(STAGE, 'init')
    open(init_p, 'w', newline='\n').write(INIT)
    os.chmod(init_p, 0o755)

    out = os.path.join(ROOT, 'initramfs.cpio.gz')
    subprocess.run([sys.executable, os.path.join(PROBE, 'build_initramfs.py'), STAGE, out], check=True)


if __name__ == '__main__':
    main()
