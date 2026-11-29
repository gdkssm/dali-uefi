#!/system/bin/sh
echo "== 内核版本 =="
uname -r
echo
echo "== /proc/config.gz =="
ls -l /proc/config.gz 2>&1
echo
echo "== 模块目录 =="
for d in /vendor/lib/modules /vendor_dlkm/lib/modules /odm/lib/modules /lib/modules /system/lib/modules; do
  if [ -d "$d" ]; then
    echo "-- $d  ($(ls "$d" 2>/dev/null | wc -l) 个文件)"
  fi
done
echo
echo "== modules.builtin 里的关键项 =="
K=$(uname -r)
for f in /lib/modules/$K/modules.builtin /vendor/lib/modules/modules.builtin; do
  if [ -f "$f" ]; then
    echo "-- $f"
    grep -i -E 'usb-storage|uas|ext4|f2fs|fbcon|simpledrm|simple-framebuffer|drm_mtk|panel' "$f" | head -20
  fi
done
echo
echo "== 磁盘上的 .ko（关键字）=="
for m in usb-storage uas ext4 f2fs fbcon drm_mtk mtk_drm panel typec extcon xhci dwc3 udc; do
  hits=$(find /vendor/lib/modules /vendor_dlkm/lib/modules /odm/lib/modules -iname "*${m}*" 2>/dev/null | head -3)
  [ -n "$hits" ] && { echo "-- $m"; echo "$hits"; }
done
echo
echo "== 已加载模块（相关）=="
grep -i -E 'usb|storage|uas|ext4|f2fs|drm|panel|typec|extcon|xhci|dwc3|udc|gadget' /proc/modules | awk '{print $1, $2, $3}' | head -30
echo
echo "== dmesg: USB / DRM / 面板 =="
dmesg | grep -i -E 'dwc3|xhci|usb[0-9]|typec|extcon|mediatek-drm|mtk-dsi|panel' | head -30
echo
echo "== typec / extcon 类 =="
ls /sys/class/typec 2>/dev/null || echo "(no typec class)"
ls /sys/class/extcon 2>/dev/null || echo "(no extcon class)"
echo
echo "== USB 控制器状态 =="
ls /sys/bus/platform/drivers/ 2>/dev/null | grep -i -E 'dwc3|xhci|musb|mtu3' | head
