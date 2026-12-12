# 刷写 Runbook（Phase 0）—— 单次实验，一次即回滚

策略：**无论成功失败，只跑一次，观测完立刻回滚原厂。**

## 0. 备份（已完成）
```
boot_b  6c7640b978282acde08ab63907bc603f  backup/boot_b_orig_20261129.img
misc    bde14390e4d79369fdd4acdd6e0a7a16  backup/misc_orig_20261129.img
```

## 1. 写入（一次）
```
fastboot flash misc  artifacts\misc_slotb_try1.img     # b: prio15 tries1 ; a: prio14 tries1 succ
fastboot flash boot_b artifacts\boot_b_p0.img
fastboot reboot
```
misc_try1 md5 = 0fc826b5aa2633a000a2466abceff922

## 2. 观测（只记录时间，不做别的）
- 开机 → 屏幕/震动 → 再次出现 fastboot 或黑屏的时间点
- **>110 s** → shim 执行成功
- **≈31 s** → 载荷未执行或崩溃
- **≈25 s** → 直接复位（未到内核）

## 3. 立即回滚（不看重试）
```
fastboot flash boot_b backup\boot_b_orig_20261129.img
fastboot flash misc   backup\misc_orig_20261129.img
fastboot reboot
```
回滚后校验：
```
adb shell "su -c 'dd if=/dev/block/by-name/boot_b bs=1M | md5sum'"
# 期望 6c7640b978282acde08ab63907bc603f
```

## 说明
- `tries=1` 是这次改的：LK 最多尝试 B 槽一次，失败即回退 A，不会连环重试。
- 若 B 槽被再次标 unbootable，回滚 misc 后即恢复原状。
- 全程不碰 `boot_a` / `lk_*` / `vbmeta`。
