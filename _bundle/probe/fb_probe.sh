#!/system/bin/sh
# 读取 LK 传给内核的 videolfb atag 与 fb 保留内存布局
for f in atag,videolfb-fb_base_h atag,videolfb-fb_base_l atag,videolfb-vramSize atag,videolfb; do
  echo "== $f"
  od -An -tx1 -v "/proc/device-tree/chosen/$f"
done
echo "== mblock-15-framebuffer/reg"
od -An -tx1 -v /proc/device-tree/reserved-memory/mblock-15-framebuffer/reg
echo "== videolfb 可读部分"
tr -c '[:print:]' '.' < "/proc/device-tree/chosen/atag,videolfb"
echo
echo "== /sys/fs/pstore"
ls -l /sys/fs/pstore 2>&1
echo "== /proc/last_kmsg"
ls -l /proc/last_kmsg 2>&1
