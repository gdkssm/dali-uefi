# 镜像存档（xz 压缩，解压：`xz -dk *.xz`）

全部为设备分区原始镜像，可直接 `dd` 写回对应分区。

| 文件 | md5（原镜像） | 分区 | 说明 |
|---|---|---|---|
| `boot_b_p35.img.xz` | `060fe15f256fe9a5938e5324750489d7` | boot_b | 自编 gzip 内核（无内建 initramfs），上一版在用 |
| `boot_b_p58.img.xz` | `59817394c3f40c8f30f1c765d87a905d` | boot_b | run 9 (`ce50cae`)：`ufshcd_core_init` 改名绕黑名单；待刷写验证 UFS probe |
| `init_boot_b_orig.img.xz` | `120e7d3e1ca84348531ad015dbe1c71a` | init_boot_b | 原厂，回滚用 |
| `init_boot_b_p37.img.xz` | `844355cdd6a61255ed9e49e1a7387492` | init_boot_b | 首个跑通 busybox rootfs 的版本 |
| `init_boot_b_p50.img.xz` | `ba98c8c8e1a8e1fd225abd6bd60f82af` | init_boot_b | depmod 顺序加载模块 |
| `init_boot_b_p54.img.xz` | `e4176754326ba0ea644382e0efa35464` | init_boot_b | 首次全套 UFS/ISE 模块加载（顺序有误，4 个失败） |
| `init_boot_b_p55.img.xz` | `c4990bb4afffb4bae196f51c0012c9fa` | init_boot_b | 多遍加载，仍缺 `mtk-ise-mailbox` |
| `init_boot_b_p56.img.xz` | `aa2e77a5a4cf1be66822505e85b1099a` | init_boot_b | 模块全部加载成功，UFS 未绑定 |
| `init_boot_b_p57.img.xz` | `f4fd22bd34d1f4adc89a016fcf42ce18` | init_boot_b | 现状版；证明卡点是 `ufshcd_core_init` 被 LK 黑名单跳过 |
| `misc_b_try1.img.xz` | `0fc826b5aa2633a000a2466abceff922` | misc | B 槽一次尝试（prio 15, retry 1），测 B 槽前必写 |

原厂 `boot_b`（`6c7640b978282acde08ab63907bc603f`）与 `vendor_boot_b`（`872d75bb280ce6c96f42878d6cb184b1`）体积大（60MB+），未入库；boot_b 可通过 p35 镜像 + `kernel/mkboot.py` 再生。

校验：`md5sum -c MD5SUMS`（针对解压后的 .img）。
