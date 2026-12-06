#!/bin/busybox sh
# 主线内核最小 init：证明内核跑到用户态，并把证据写进 boot_b 分区尾部（持久、可回读）。
export PATH=/bin:/sbin:/usr/bin
BB=/bin/busybox

$BB mount -t proc proc /proc 2>/dev/null
$BB mount -t sysfs sys /sys 2>/dev/null
$BB mkdir -p /dev
$BB mount -t devtmpfs dev /dev 2>/dev/null
[ -c /dev/kmsg ] || $BB mknod /dev/kmsg c 1 11 2>/dev/null

LOG=/dali.log
: > $LOG

log() { $BB echo "DALI-ML: $*" >> $LOG; $BB echo "DALI-ML: $*" > /dev/kmsg 2>/dev/null; }

log "alive :: $($BB cat /proc/version)"
log "cmdline :: $($BB cat /proc/cmdline)"
log "devs :: $($BB ls /dev | $BB tr '\n' ' ')"
log "sysblk :: $($BB ls /sys/block 2>/dev/null | $BB tr '\n' ' ')"

# 找 boot_b 分区号
PART=""
for u in /sys/class/block/*/uevent; do
    [ -f "$u" ] || continue
    if $BB grep -q 'PARTNAME=boot_b' "$u"; then
        MAJ=$($BB sed -n 's/^MAJOR=//p' "$u")
        MIN=$($BB sed -n 's/^MINOR=//p' "$u")
        PART=$($BB sed -n 's/^DEVNAME=//p' "$u")
        break
    fi
done
log "boot_b part :: ${PART:-none} $MAJ:$MIN"

if [ -n "$PART" ]; then
    $BB mknod /dev/bb b "$MAJ" "$MIN" 2>/dev/null
    log "bb node :: $($BB ls -l /dev/bb 2>/dev/null | $BB tr -s ' ')"
    $BB dmesg >> $LOG 2>/dev/null
    $BB echo "=== DALI-ML end ===" >> $LOG
    # 写到 boot_b 第 16MB 处（镜像只占前 ~15MB，不影响启动）
    $BB dd if=$LOG of=/dev/bb bs=4096 seek=4096 conv=notrunc 2>>$LOG
    $BB sync
    $BB echo "DALI-ML: written to boot_b@16M" > /dev/kmsg 2>/dev/null
fi

# 无限挂起，不重启、不 panic
while :; do $BB sleep 3600; done
