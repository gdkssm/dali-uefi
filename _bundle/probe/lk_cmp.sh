#!/system/bin/sh
OUT=/data/local/tmp/lkcmp
mkdir -p $OUT

echo "== 分区大小 =="
blockdev --getsize64 /dev/block/by-name/lk_a /dev/block/by-name/lk_b 2>/dev/null
ls -l /dev/block/by-name/lk_a /dev/block/by-name/lk_b

echo
echo "== dump =="
dd if=/dev/block/by-name/lk_a of=$OUT/lk_a.img bs=1M 2>/dev/null
dd if=/dev/block/by-name/lk_b of=$OUT/lk_b.img bs=1M 2>/dev/null
ls -l $OUT

echo
echo "== md5 =="
md5sum $OUT/lk_a.img $OUT/lk_b.img

echo
echo "== 头部 16 字节（MTK 头: magic 88 16 88 58 / size / hw id）=="
echo -n "lk_a: "; od -An -tx1 -N 16 $OUT/lk_a.img
echo -n "lk_b: "; od -An -tx1 -N 16 $OUT/lk_b.img

echo
echo "== 逐字节比较（前 20 处差异）=="
cmp -l $OUT/lk_a.img $OUT/lk_b.img 2>/dev/null | head -20
echo "-- 差异总数 --"
cmp -l $OUT/lk_a.img $OUT/lk_b.img 2>/dev/null | wc -l
