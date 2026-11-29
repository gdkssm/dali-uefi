#!/system/bin/sh
echo "== dm 映射 =="
ls -l /dev/block/mapper 2>/dev/null
echo
echo "== 已挂载 =="
mount | grep -E 'dm-|erofs' | head -12
echo
echo "== 逐个尝试挂 system =="
mkdir -p /tmp/sys
for n in 0 1 2 3 4 5 6 7 8 9; do
  d=/dev/block/dm-$n
  [ -b "$d" ] || continue
  if mount -t erofs -o ro "$d" /tmp/sys 2>/dev/null; then
    if [ -e /tmp/sys/bin/netbpfload ]; then
      echo "dm-$n: 有 /system/bin/netbpfload ✓"
    else
      echo "dm-$n: 挂上了但没有 netbpfload（根目录: $(ls /tmp/sys 2>/dev/null | head -5 | tr '\n' ' ')）"
    fi
    umount /tmp/sys
  fi
done
echo
echo "== super 大小与分区表 =="
blockdev --getsize64 /dev/block/by-name/super 2>/dev/null
