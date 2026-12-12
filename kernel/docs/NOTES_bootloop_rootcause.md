# 卡 logo 根因判定（2026-11-21，实验证据链）

## 已排除（用实测排除，不是推测）

| 假设 | 实验 | 结果 |
|---|---|---|
| 打包/压缩流程有问题 | 把 stock `kernel.bin` 用 lz4 重新压缩（长度少 68KB）塞回原厂 boot → dd 刷 | **正常开机** |
| bootloader 校验镜像完整性 | 内核不动，只在 kernel 后的 padding 改 1 字节 → 刷 | **正常开机** |
| AVB / vbmeta 校验 | `verifiedbootstate=orange`，BL 已解锁 | 排除 |
| tar/lz4 帧格式不对 | stock 与自编都是 legacy frame `0x184C2102` | 一致 |
| 缺 MTK 私有 UFS config | CyberKernel(6.6.142, 纯 GKI) 同样没有 `BLOCK_HYBRID_UFS` 等，仍卡 logo | 不是主因 |
| 我们构建流程特有 bug | CyberKernel 第三方成品镜像同样卡 logo | 不是我们的锅 |

## 真正的根因（符号级证据）

1. boot 里 `ramdisk_size=0`，系统启动靠 **vendor_boot 的 ramdisk**（122MB cpio，含 **276 个 .ko**）。
2. 抽 276 个 `.ko` 的未定义符号 = 2991 个；排除模块之间互相提供后，**2076 个必须由内核提供**。
3. 拿这 2076 个去比 `/proc/kallsyms`（stock 内核）→ 只缺 2 个（字符串扫描误差）。
4. 拿这 2076 个去比我们的 ACK 内核（`cae3af8`）→ **缺 7 个**：

```
__tracepoint_android_vh_filemap_get_folio_end
__tracepoint_android_vh_page_cache_ra_order_bypass
__tracepoint_android_vh_put_super
__tracepoint_android_vh_remove_mapping
__tracepoint_android_vh_remove_mapping_failed
mtk_drm_gateic_set_backlight        ← 由 leds-mtk-disp.ko 依赖
up                                  ← 信号量，扫描误差可能
```

`mtk_drm_gateic_set_backlight` 是 **MTK 显示驱动内建在核心里导出的符号**（不在任何 .ko 中），
`leds-mtk-disp.ko` 依赖它 → 纯 ACK 内核下该模块加载失败 → **背光/显示初始化失败 → 卡 logo**（不是黑屏，是 logo 停住）。

另外 5 个 `android_vh_*` 是 MTK 在 GKI vendor hooks 表里**新增的钩子**，ACK 6.6.118 尚未包含，
`node_cache.ko` 等依赖它们，同样加载失败。

## 结论

纯 AOSP ACK 内核**不可能**在这台机子上启动，差距不在 config 开关，而在
**MTK 往核心里加的内建驱动导出符号 + 新增 vendor hook 声明**。
补 config 无用；需要在 MTK BSP 源码上构建。

## 下一步可选路线

1. 拿 `MiCode/Xiaomi_Kernel_OpenSource` 分支 `bsp-dali-v-oss`（6.6.56，2025-09 提交）构建，
   版本比 stock 6.6.118 低，但那是唯一含 MTK 内建驱动与 hook 的公开源码。
2. 或在 ACK 树上手工补：
   - `include/trace/hooks/` 增 5 个 `android_vh_*` 声明（需同步 vendor_hooks.c 表）；
   - 从 BSP 树移植 MTK DRM 的 `mtk_drm_gateic_set_backlight` 导出。
   工作量大且必须逐符号对齐，不如路线 1。
3. 放弃自编内核，改用 init_boot LKM（现状）+ 已有 root 方案。

## 复现用命令

```sh
# 校验当前 boot_a 是否原厂
su -c 'sha256sum /dev/block/by-name/boot_a'   # 8f9183e7...
# 回滚
su -c 'dd if=/data/media/0/Documents/Minis/newsys/newsys_boot.img of=/dev/block/by-name/boot_a'
```
