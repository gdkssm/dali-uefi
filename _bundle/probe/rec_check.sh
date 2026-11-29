#!/system/bin/sh
echo "== id =="; id
echo "== userdata 只读挂载 =="
mkdir -p /tmp/m
mount -t f2fs -o ro /dev/block/by-name/userdata /tmp/m
echo "mount rc=$?"
ls /tmp/m 2>/dev/null | head -8
umount /tmp/m 2>/dev/null
echo "== metadata =="
mkdir -p /tmp/mm
mount -t ext4 -o ro /dev/block/by-name/metadata /tmp/mm
echo "metadata mount rc=$?"
ls /tmp/mm 2>/dev/null | head -8
umount /tmp/mm 2>/dev/null
echo "== fsck 工具 =="
ls /sbin /system/bin 2>/dev/null | grep -i fsck
echo "== dmesg 过滤 =="
dmesg | grep -i -E 'f2fs|EXT4-fs|userdata|metadata' | tail -25
