# images/ — 镜像存档

所有镜像都是 **解压后的原始分区镜像**，用 `xz -dk *.xz` 解压后 `dd` 写入对应分区。
`MD5SUMS` 记录的是**解压后**的 md5（`md5sum` 校验前需先解压）。

## 分区对应

| 文件名前缀 | 分区 | 说明 |
|---|---|---|
| `boot_b_*` | `boot_b` | 内核 + ramdisk（设备 B 槽） |
| `init_boot_b_*` | `init_boot_b` | 通用 ramdisk / init（B 槽） |
| `misc_*` | `misc` | 启动槽位标记；`misc_b_try1` 强制下次从 B 启动 |

## 演进顺序

| 镜像 | 阶段 |
|---|---|
| `init_boot_b_orig.img` | 原厂 init_boot，用于回滚对照 |
| `init_boot_b_p37/50/54/55/56/57` | 早期 ramdisk 实验（打包格式、busybox init） |
| `init_boot_b_p130/131/142/143/150/151` | rootfs 阶段；**p142 起 UFS 可挂载** |
| `boot_b_p35`、`boot_b_p58` | 早期内核（未过早期启动） |
| `boot_b_p144_ml73` | **主线 7.3 首个能进内核的版本** |
| `boot_b_p154_16k` | 16K 页构建实验（结论：方向废弃） |
| `boot_b_p179`、`boot_b_p181` | 7.3 + 面包屑/异常向量探针 |

> 各轮的具体改动、失败点与结论见 `notes_*.md`。

## 注意

- 这些都是**私有调试用**镜像，只适用于 Redmi K80 Ultra（dali / mt6991）。
- 刷写前务必确认目标分区；`init_boot` 与 `boot` 不能混用。
- 仓库里没有备份 `lk`、`vbmeta`、`super` 等关键分区。
| `boot_b_p304_mpidr.img.xz` | `40269648370de30bffc1c861e154fa2a` | boot_b | 7.3 + CPU MPIDR 修为真机 4+3+1（DTB 已验证）；待实测 |
