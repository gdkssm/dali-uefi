# 主线 7.3 早期启动排查（2026-12-19，k68/k69/k70）

## 链路背景
UniXNU → EFI stub（`Image` PE 头）→ `head.S primary_entry` → `__cpu_setup`（proc.S）→
`__primary_switch` → `__enable_mmu`。所有打点经 fbtext helper `dali_fb_digit`
写帧缓冲 `0xFC990000`（stride `0x1400`，SCALE 24，行 y=16 与 y=2500，列 `x=8+138*(digit-1)`）。
helper 在 `arch/arm64/kernel/head.S` 末尾追加（`kernel/patch-fbtext.py`），字体 5x7、
每字 7 字节，共 10 个数字。helper 常量：`FB=0xFC990000`、`LEFT=8`、`STEPX=138`、
`TOP=16`、`TOP2=2500`、`STEP_OFFSET=3`（step N → 数字 N+3）。

## k68 → k69 的实测结论（真机）
- k69（commit `477462ab`）把三处一直不出现的标记 digit 从 7 改成 2（白 2 @x=850
  `__primary_switch`；红 2 @x=650 y=1200/2500 `__cpu_setup` 返回；绿 2 @x=650 y=1900
  `__enable_mmu` 后），并加 stub 侧橙 7（x=650 y=2300）。
- 结果（照片 `images/uefi_k69_fbtext.jpg`）：底部白 4/5/6、黄 8、品红 9 正常，stub 橙 7
  出现；**三处数字 2 仍未出现，全屏无绿色**。
- ⇒ 排除“数字 7 画不出来”；执行确实止于 `__cpu_setup` step6 标记（品红 9）之后、
  head.S 红标记之前。中间只有 `mov x30,x17; b minis_cpu_setup_ret` 两条指令，
  反汇编核对无误。
- 未解异常：底部槽 1 小号 2、槽 2 重叠字形（k62 起、与 FONT 表不匹配）；内核所有
  y=16 顶行标记从不见，而 stub 的 y=16 可见。

## 离线 QEMU 复现（kernel/qemu_earlyboot_debug.py）
- 设备上 `/dev/kvm` 在应用沙箱被 SELinux 拒绝（Shizuku root 下可见 0666），且 KVM
  拿不到 `-d in_asm,int,guest_errors` 指令/异常级跟踪；TCG 一秒内跑到 C 代码，
  速度不是问题 → **用 TCG**。
- 步骤：`-M virt -cpu max -m 2G -smp 1 -kernel Image_nofb -dtb mt6991-xiaomi-dali.dtb
  -append "console=ttyAMA0 earlycon=pl011,0x9000000" -d int,guest_errors,in_asm`。
- 坑 1：virt 机的 `0xFC990000` 不是 RAM，直接跑在第一条 fb 标记写处
  Data Abort（随后 Undefined Instruction 连环）；因此把 helper 里 7 处
  `str w16,[x9],#4`（文件字节 `30 45 00 b8`）改成 NOP 得到 `Image_nofb`，
  标记变空操作但控制流不变。
- 坑 2：`str w16,[x9],#4` 的**文件字节序不要写反**（`304500b8` 而不是 `b8004530`）。
- 结果：**同一个 k69 Image 在 QEMU 里顺利走完** step6 → 红标记 → `__primary_switch`
  → 开 MMU → 进入 C 代码（`0xffffffc080031b0c` 附近，最后栽在 virt PSCI `smc #0`
  未接，和本题无关）。
  ⇒ 设备上“停在品红 9 之后”**不是内核代码逻辑错误**，而是设备环境（EL/SCTLR/TCR/
  缓存状态或异常）相关。

## k70（commit `aa1a9d61`，build-mainline run 50491129956）
`kernel/patch-fbtext.py` 增加：
1. **异常向量表捕获**：`primary_entry` 入口写 `VBAR_EL1`（若当前 EL2 同时写 `VBAR_EL2`），
   向量表 `minis_exc_vectors` 2KB 对齐、16 槽 ×128B；每个异常槽直接画标记到 framebuffer
   再死循环：
   - 颜色区分类型（slot%4）：sync=红 `0xFFFF0000`、irq=绿 `0xFF00FF00`、fiq=蓝
     `0xFF0000FF`、serror=黄 `0xFFFFFF00`；
   - 数字区分来源组（slot//4）：1=EL1t(SP0)、2=EL1h(SPx)、3=lower EL AArch64、
     4=lower EL AArch32；
   - 画在 x=8，y=1600 与 y=2500 两处。
2. **`__cpu_setup` step6 尾部内联标记**：品红 9 之后、`mov x30,x17` 之前直接画
   cyan 3（`0xFF00FFFF`）@ x=8,y=600 —— 区分“那两条返回指令没执行”vs“红标记 call 失败”。

判读：出现异常标记 → 按颜色+数字查异常类型/来源；只出现 cyan3 → 代码过了返回点但卡在红标记/之后；
什么都不出现 → CPU 在品红 9 写入后立刻 halted。

## 关键哈希/版本（k69）
- mainline Image md5 `4a46633408f0931785d68233c689a23f`
- boot.img md5 `b4ab3d3f0d0c2a3ffebd9a983dd5e3f8`（9,097,216 B），已刷 boot_b 并写 misc
  `misc_b_v2.img`（offset 2048 = `5f62000042434142`）
- 备份：`boot_b_before_k69.img`（= k68）
