# UniXNU/EFI 启动排查进度（2026-12-18）

## 诊断补丁（vendor/patches 0001–0014）
- 0001：ADT 发布 GOP 为 simple-framebuffer（内核读屏必需）。
- 0002：UniXNUUiBootLine/UniXNUUiBootBanner 屏幕分行打点 + minis-trace.txt。
- 0003：LoadImage/StartImage 失败留屏停住。
- 0004：去 gBS->Stall，banner 打 `H base size`。
- 0005/0012/0013：Mu 固件异常处理器打 ELR/FAR/ESR 并直写帧缓冲 0xFC990000 + D-cache 清理。
- 0006/0007：探测 stub `__efistub_efi_system_table` 槽位与 efi_printk 缓冲地址。
- 0008–0011：Boot.c 分步打点（R ok / F begin / F result / L2 begin/done/ok / P1 ok / P2 ok / T begin）。
- 0014：UniXNUReadFile 内四行打点（V open ok / V info ok / V alloc ok / V read done）。
- 内核侧 kernel/patch-stubmark.py：efi_stub 阶段返回码打点（retstep/retstep2 等）。

## k46 实机结果（补丁 0014）
屏幕自上而下 8 行：
- R ok (7)
- F begin (8)
- F … (9, ReadFile 返回)
- L2 begin (10)
- V open ok / V info ok / V alloc ok / V read done (17–20)

结论：UniXNUReadFile 四步全部完成（File->Read 成功返回），卡点在
gBS->LoadImage 内部（L2 begin 已打，L2 done 未打）。
k45 只显示 R ok / F begin 是因为当时无 V 打点。

## 下一步
在固件 LoadImage 路径打点：CoreLoadImageCommon → 安全校验
（DxeImageVerificationLib）→ CoreLoadPeImage（分配/重定位）。
本地无 Mu 源码树，需从 build-uefi 的 uefi_commit 仓库拉取后做 0015。
