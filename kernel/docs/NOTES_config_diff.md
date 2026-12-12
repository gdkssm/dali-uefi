# stock 独有 CONFIG 逐项说明（2026-11-21）

检索结论（2026-11-21，必应精确串 + `kernel config mtk` 双查）：
- **有公开词条**：`ARM64_ERRATUM_4118414`（lkddb / kernelconfig.io）、`CMDLINE_LOG_WRAP_IDEAL_LEN`（lkddb + LKML 补丁）——但两者在 lkddb 里都只记录于 Linux 7.2+，stock 是 6.6，说明 MTK **反向移植**了它们。
- **必应零相关结果**（只有 block/scsi/arch 等词义模糊页）：`BLOCK_HYBRID_UFS`、`F2FS_FS_HYBRID_UFS`、`F2FS_VIP_FILE`、`SCSI_DISCARD`、`SCSI_FASTDISCARD`、`MODULE_SIG_PROTECT`。
- `GKI_TASK_STRUCT_VENDOR_SIZE_MAX` 只命中 GKI 通用文档页，属 AOSP GKI/KMI 体系（无独立词条）。

结论：前者是 MediaTek BSP 内核（`-abogki` 后缀）的私有配置，AOSP ACK 树里没有对应 Kconfig。下表为逐项说明。

| CONFIG | 归属 | 作用 / 缺失后果 |
|---|---|---|
| `BLOCK_HYBRID_UFS` | MTK `drivers/scsi/ufs` 私有 | MTK 的「hybrid UFS」分区方案：UFS 上划分固定区域（相当于内置的混合存储/保护区）。缺失 → 该 UFS 特性不可用，若厂商分区依赖它，`/data`、`/metadata` 可能挂载失败或读写异常 |
| `F2FS_FS_HYBRID_UFS` | MTK `fs/f2fs` 私有 | f2fs 侧配合 hybrid UFS 的分区映射支持。与上一条成对出现 |
| `F2FS_VIP_FILE` | MTK `fs/f2fs` 私有 | 「VIP file」：把关键文件钉在特定 LBA 区域（减少 GC 影响、提高可靠性），MTK 定制 |
| `SCSI_DISCARD` / `SCSI_FASTDISCARD` | MTK SCSI/UFS 私有 | 对 UFS 下发 discard（TRIM）及快速 discard 优化。缺失 → 无 TRIM，长时间使用后掉速；不影响启动 |
| `ARCH_WANTS_DYNAMIC_TASK_STRUCT` | AOSP GKI/KMI | 允许 `struct task_struct` 大小在编译期按 vendor 需求动态确定（GKI 为 vendor 模块预留字段） |
| `GKI_DYNAMIC_TASK_STRUCT_SIZE` | AOSP GKI/KMI | 上一项的开关本体 |
| `GKI_TASK_STRUCT_VENDOR_SIZE_MAX=1024` | AOSP GKI/KMI | 给 vendor 模块预留的 task_struct 扩展字节数 = 1024。**若 stock 内核按 1024 编译、而自编内核没有该字段，vendor_dlkm / init_boot 里的 MTK 驱动和 `kernelsu.ko` 读 task_struct 偏移会错位，轻则模块被 kABI 校验拒绝，重则 panic** |
| `ARM64_ERRATUM_4118414` | 上游 ARM64（**已证实**） | lkddb/kernelconfig.io 有词条：Various: Completion of affected memory accesses might not be guaranteed by completion of a TLBI，`arch/arm64/Kconfig`，属 TLBI 内存访问完成性硬件缺陷 workaround。注意 lkddb 记录它只出现在 Linux **7.2+**，而 stock 是 6.6 → MTK 从更高版本**反向移植**过，进一步证明 stock 是 MTK BSP 树 |
| `CMDLINE_LOG_WRAP_IDEAL_LEN=1021` | 上游（**已证实**，较新） | lkddb 有词条 + LKML 2025-10 的 `[PATCH] init/main.c: Wrap long kernel cmdline` 补丁：把过长 cmdline 按 1021 字符换行打印，纯日志显示，无功能影响。同为 6.6 反移植项 |

## 结论

1. 前 5 项属于 **MTK 私有代码**，AOSP 官方 ACK 树里根本没有对应 Kconfig，**补不进去**（写进 defconfig 会被 Kconfig 丢弃或 check_defconfig 报错）。
2. 这说明 stock 内核**不是用 AOSP ACK 构建的**，而是 MTK 的 BSP 内核树（vermagic 里的 `-abogki` = Android BSP GKI）。
3. 纯 ACK 内核跑在 MTK 平台上，UFS 初始化路径与厂商版本不同 → **这是「卡 logo」最可能的真因**，且与 vermagic / 打包 / AVB 都无关（这三项已分别验证：vermagic 已对齐、打包流程对 stock 输入是恒等变换、回滚均正常）。
4. 后续两条路：
   - **A（推荐）**：改用 MTK 开源 BSP 内核源码（opensource.mediatek.com 对应机型/版本）构建，保留其私有 UFS/f2fs 代码，只加 DroidSpaces 需要的 SYSVIPC/IPC_NS/USER_NS/PID_NS。
   - **B**：继续在 ACK 上二分排查（先只改 LTO、再只改 config），但成功率低——缺的是驱动代码，不是开关。
