# B 槽真 rootfs：第一次落地尝试（2026-12-04 夜，p143–p151）

## 结论速览

| 项 | 结果 |
|---|---|
| UFS 驱动 | ✅ 已通（p142，`/dev/sdc` 492GB、96 分区） |
| 32MB ext4 rootfs | ✅ 已生成并写入 `boot_b@16MB`，前 16MB 内核区未被破坏 |
| B 槽执行 init | ✅ 已证实（`console-ramoops` 有 `Booting Linux` → `Run /init`） |
| 持久日志通道 | ✅ `boot_b@60MB` 可靠；`pmsg-ramoops-0` 会被 Android 刷掉，只作辅助 |
| 自动回 A 槽 | ✅ init 末尾把 `misc_a.gz` 写回 `misc`，测试完自动回 Android |
| **ext4 挂载** | ❌ `losetup rc=0` 但 `mount -t ext4 -o ro /dev/loop0 /newroot` → **rc=255**，原因待查 |

## p150 的实测日志（`boot_b@60MB`）

```
P150 bootb=/dev/sdc71 misc=/dev/sdc1
sb_magic=0000          <- 当时的镜像已被 p35 刷回覆盖，属误读
losetup rc=0
mount rc=255
misc restored
```

重写 rootfs 后再次确认：`boot_b@16MB` 与 `rootfs.img` 逐字节一致，
ext4 超级块魔数 `53 ef` 在 `+1080` 处，内核 `CONFIG_EXT4_FS=y`、`/proc/filesystems` 有 ext4。
所以问题不在镜像与内核支持，而在 loop 设备或 mount 参数（p151 就是为抓这个而做）。

## 踩过的三个坑（都值得记住）

1. **init 脚本不能带 UTF-8 BOM**。用 PowerShell `Set-Content -Encoding UTF8` 写过两版，
   内核报 `Failed to execute /init (error -8)` 直接 `Attempted to kill init` panic——
   表现和“B 槽没起来”一模一样，浪费了很久。
2. **`/dev/kmsg` 单次写入 >1KB 会被丢弃**，长列表（deferred、模块清单）必须切片写。
3. **持久日志要写在 Android 不会动的地方**：`console-ramoops` 会被 Android 的 console 冲掉，
   `boot_b@60MB`（rootfs 只到 48MB）才是可靠通道；`pmsg-ramoops-0` 容量小、也会被覆盖。

## 刷写规约（用户要求，后续必须遵守）

- **所有要改的分区在同一条命令里 `dd` 完再重启**，不要分步。
- **不用 fastboot**，全部走 `adb shell su -c 'dd ...'`。
- 规则确认：`misc` 被改回原厂不是 Android 关机流程干的，按上面的规矩写即可。

## 复现步骤

```sh
# A 槽（Android）:
su -c 'dd if=/data/local/tmp/init_boot_b_p150.img of=/dev/block/by-name/init_boot_b bs=1M'
su -c 'dd if=/data/local/tmp/misc_b_try1.img      of=/dev/block/by-name/misc bs=1M'
su -c 'sync; reboot -f'
# 约 75s 后设备自动回 A 槽，读:
su -c 'dd if=/dev/block/by-name/boot_b bs=256 skip=245760 count=40 2>/dev/null'
```

## 下一步

1. 抓 `mount` 的 stderr 与 `dmesg`（p151 已实现，等一次成功的 B 槽运行）。
2. 若 loop 正常但 ext4 报错 → 试 `-o ro,noload`、换 erofs、或 `mount -t ext2`。
3. 挂上之后再做 `switch_root`（p144 直接 switch_root 会挂死，必须先验证挂载）。
