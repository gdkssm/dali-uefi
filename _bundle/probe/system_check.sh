#!/system/bin/sh
echo "== /system 挂载 =="
mount | grep -E ' /system| /vendor| /product' | head
echo
echo "== netbpfload 是否存在 =="
ls -l /system/bin/netbpfload /system/etc/bpf 2>/dev/null | head -20
echo
echo "== super 里的逻辑分区 =="
ls -l /dev/block/by-name/super
dmctl list 2>/dev/null | head -20
echo
echo "== init 相关属性 =="
getprop ro.boot.slot_suffix
getprop ro.boot.verifiedbootstate
getprop sys.boot.reason 2>/dev/null
