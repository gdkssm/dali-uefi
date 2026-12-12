# UEFI 首次实机跑通记录（2026-12-12）

## 结论

dali（REDMI K80 Ultra / MT6991）上 **UEFI（UEFI-Dali / Silicium）成功启动**，停在 UniXNU Boot Menu，帧缓冲与音量键输入都正常，未落 31 s/33.5 s 复位。

```
UniXNU / REDMI K80 Ultra   version 0.1.0
config: \EFI\UniXNU\unixnu.toml
1  UEFI payload test
2  Return to firmware diagnostics
drivers 1 loaded / 0 failed | kits 0 | acpi 0
```

截图：`images/uefi_menu_20261212.jpg`

## 产物

| 文件 | 大小 | md5 |
|---|---|---|
| `images/uefi_boot_p8_lz4.img` | 577,536 B | `b545f36066ad2efc4e2f0cf80b31c283` |

内部结构（`uefi/pack_boot.py` 产出）：

```
Android boot header v4（4096 B，取自原厂 boot_b）
   kernel_size = 571828, ramdisk_size = 0, off_1580 旧 GKI 签名已清零
Image = 4096 B DaliShim + 64 MiB SILICIUM_UEFI.fd = 67,112,960 B
   Image[56:60] == "ARM\x64", Image[16:24] == Image 长度
lz4 -l 压缩 → 571,828 B（legacy LZ4，magic 02214c18）
4 KiB 对齐补齐
```

校验过的点：`ANDROID!`+v4、`02214c18`、`lz4 -d` 解回与 `Image` 逐字节一致、`shim+fd == Image`、总长 577 KiB ≪ 64 MiB 分区。

## 构建链（CI）

`.github/workflows/build-uefi.yml`，pin：

- `UEFI-Dali 7fd1759281f285050c860ac996f385a8150a3cf1`
- `Mu_Basecore 3c9c7b2`
- `UniXNU eeb1a1f24cd0f2133b45eb831cfbac1e0091edc7`

八次迭代踩的坑（全部已修）：

1. `set -euo pipefail` + `git submodule ... | head` → SIGPIPE 141；
2. 缺 payload 三步（`make_payload.py` 等），`dali.dsc` 引用 `out/payload.img`；
3. `make_payload.py` 需要 `mtools`（`mformat`/`mcopy`），`setup_env.sh` 不装；
4. 缓存恢复的 `Build/` 让 `prepare_uefi_environment()` 直接 return，跳过 `--setup/--update` → `mu_nasm`/`Mu-Basetools`/`onecrypto-bin` 未装；
5. artifact glob 写成 `uefi/Mu-dali*.img`，实际产物是 `.bin` → 上传只有 2.7 KB；
6. 打包：官方 `tools/dali/package.py` 需要离线备份（manifest.json + 原厂 boot_b + runtime.dtb），CI 里凑不齐，改为等价实现 `uefi/pack_boot.py`。

成功 run：`48979309985`（第 8 次）。

## 刷写与回退

```sh
# 写 B 槽 boot
su -c 'dd if=/sdcard/Documents/Minis/TMP/uefi_boot.img of=/dev/block/by-name/boot_b bs=4M conv=fsync && sync'
# 槽位指向 B（misc offset 2048 处 5f 62 00 00 42 43 41 42）
su -c 'dd if=.../misc_b_v2.img of=/dev/block/by-name/misc bs=4k conv=fsync && sync'
```

回退 Android：把 misc 写回 `_a`（offset 2048 处 `5f 61 00 00`），或直接刷回原厂 boot_b。**lk_a/lk_b 从不写**。

## 与 Linux 主线的关系

UEFI 走的正是 LK 的 kernel handoff（LK → boot v4 → DaliShim → FV），它跑通说明 **LK 加载/跳转链路没问题**；主线 Linux 的 33.5 s RGU 复位因此是内核内部卡住，不是 bootloader。

两者路线对比：

- **UEFI payload / handoff**：不建块设备与 ACPI 栈，rootfs 走 initramfs 或 `root=`；Linux arm64 自带 EFI stub 可被 `LoadImage/StartImage` 直接执行。
- **标准 UEFI 引导**：需要 UFS 控制器驱动（MT6991 在 EDK2 侧从零写，最大的坑）、SimpleFileSystem、以及完整 ACPI 表集合，当前 `kits 0 / acpi 0` 离得很远。

## 脚本

- `uefi/pack_boot.py` — DaliShim 编译 + FD 拼接 + legacy LZ4 + boot v4 头，含全部结构校验
- `uefi/boot_v4_header.bin` — 原厂 boot_b 前 4096 B 头模板
