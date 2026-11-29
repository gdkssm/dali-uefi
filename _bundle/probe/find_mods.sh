#!/system/bin/sh
for p in /vendor/lib/modules /system/lib/modules /lib/modules /odm/lib/modules /vendor_dlkm/lib/modules; do
  [ -d "$p" ] || continue
  echo "== $p ($(ls "$p" | wc -l) files)"
  ls "$p" | grep -i -E 'mtu3|xhci|typec|extcon|usb|dwc|phy' | head -20
done
echo
echo "== 搜 mtu3 / xhci 文件 =="
find /vendor /vendor_dlkm /system /odm -name 'mtu3*' -o -name 'xhci*' -o -name '*dwc3*' 2>/dev/null | head -10
echo
echo "== /proc/modules 里 mtu3 行 =="
grep -E '^mtu3|^xhci' /proc/modules
echo
echo "== /sys/module/mtu3 是否存在 =="
ls -d /sys/module/mtu3 /sys/module/xhci_mtk_hcd_v2 2>/dev/null
