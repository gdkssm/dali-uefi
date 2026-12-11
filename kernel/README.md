# kernel/ — B 槽自编内核

从 `yo-www/dali-kernel` 迁移进来，今后统一在**本仓库**构建，那边保持原样不动。

## 产物
`Actions → build-kernel-b (B 槽自编内核) → Run workflow`
- `initramfs=off`（默认）：普通内核，和以前在 dali-kernel 里跑的完全一样
- `initramfs=on`：内建最小 initramfs + 打补丁**忽略 LK 传入的外部 initrd**

## 为什么必须忽略外部 initrd
MTK LK 总把 boot 里的 Android ramdisk（65 MB）传给内核，内核会把它解包覆盖内建 initramfs，
于是跑起来的是 Android 的 init，不是我们的。补丁把 `initrd_start` 清零，内建 initramfs 才生效。

## 判活
`kernel/initramfs/init.c` = 静态 init：挂 proc/sys/dev → `sleep(100)` → reboot。
启动后 **约 105 秒** 回到 Android 即说明内核进了用户态。

## 打包
```sh
python3 kernel/mkboot.py --stock boot_b_orig.img --kernel Image -o boot_b_new.img
```
它会自动把 vbmeta 抬到内核之后，避免内核 >17.3 MB 时压掉 vbmeta 导致 LK 不启动内核。

## 参考
- `docs/NOTES_bootloop_rootcause.md.enc` — vbmeta 覆盖 / 符号 CRC 两个坑
- `docs/bringup-notes.md.enc` — 上游打通过程
