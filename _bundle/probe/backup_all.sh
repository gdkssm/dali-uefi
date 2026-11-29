#!/system/bin/sh
# 备份关键分区与 /metadata 密钥目录到 /data/local/tmp/dalibak/
OUT=/data/local/tmp/dalibak
rm -rf $OUT
mkdir -p $OUT

echo "== 可用空间 =="
df -h /data | tail -1

echo
echo "== 分区 dump =="
for p in boot_a boot_b init_boot_a init_boot_b vendor_boot_a dtbo_a vbmeta_a misc metadata boot_para; do
  if [ -e /dev/block/by-name/$p ]; then
    dd if=/dev/block/by-name/$p of=$OUT/$p.img bs=1M 2>/dev/null
    sz=$(stat -c %s $OUT/$p.img 2>/dev/null)
    echo "$p  $sz"
  else
    echo "$p  (不存在)"
  fi
done

echo
echo "== /metadata/vold 打包 =="
tar cf $OUT/metadata_vold.tar -C /metadata vold 2>/dev/null && echo "metadata_vold.tar ok"
ls -l $OUT/metadata_vold.tar 2>/dev/null

echo
echo "== md5 =="
md5sum $OUT/*.img $OUT/*.tar 2>/dev/null
