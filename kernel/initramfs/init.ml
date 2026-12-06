#!/bin/busybox sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
busybox mount -t proc proc /proc 2>/dev/null
busybox mount -t sysfs sys /sys 2>/dev/null
busybox mount -t devtmpfs dev /dev 2>/dev/null
[ -c /dev/kmsg ] || busybox mknod /dev/kmsg c 1 11
log() { busybox echo "DALI-ML: $*" > /dev/kmsg; }
log "init pid=$$ $(busybox cat /proc/version)"
log "cmdline $(busybox cat /proc/cmdline)"
log "ufs nodes: $(busybox ls -d /sys/bus/platform/devices/*ufs* 2>/dev/null | busybox tr '\n' ' ')"
log "dev: $(busybox ls /dev 2>/dev/null | busybox tr '\n' ' ')"
busybox dmesg 2>/dev/null | busybox tail -50 | while read -r l; do log "K $l"; done
busybox sleep 15
busybox reboot -f
while :; do busybox sleep 5; done
