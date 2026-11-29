/* dali / MT6991 BootShim —— Phase 0
 * LK 把 boot_b 内容当 Linux Image 解压并跳转到这里（EL1，x0 = DTB 物理地址）。
 * 本阶段只验证：载荷被执行 + 喂狗有效 + EL + DTB magic。
 */

    .section .text.head, "ax"
    .global _start

    /* ---- arm64 Image header (64 B) ---- */
    b       _start              /* code0 */
    .word   0                   /* code1 */
    .quad   0                   /* text_offset */
    .quad   0x100000            /* image_size (LK 报 kernel_sz=1 MiB) */
    .quad   0xa                 /* flags: LE, 4K, phys-place=2 */
    .quad   0
    .quad   0
    .quad   0
    .ascii  "ARM\x64"           /* +0x38 magic */
    .word   0                   /* +0x3c PE header offset */

_start:
    /* 保存原始参数 */
    mov     x19, x0             /* x19 = DTB */
    mrs     x20, CurrentEL
    lsr     x20, x20, #2        /* 1/2/3 */

    /* 立刻喂狗：0x1C010008 <- 0x1971 */
    mov     w2, #0x1971
    mov     x3, #0x1C010000
    str     w2, [x3, #8]

    /* 建栈 */
    adrp    x1, __stack_top
    add     x1, x1, :lo12:__stack_top
    mov     sp, x1

    /* DTB magic 校验 -> x2 = 1/0 */
    mov     x2, #0
    cbz     x19, 1f
    ldr     w4, [x19]
    movz    w5, #0xFEED
    movk    w5, #0xD00D, lsl #16
    cmp     w4, w5
    b.ne    1f
    mov     x2, #1
1:
    mov     x0, x19             /* arg1 = dtb */
    mov     x1, x20             /* arg2 = el */
    mov     x2, x2              /* arg3 = dtb_ok */
    bl      shim_main

    /* 不应返回；兜底 PSCI SYSTEM_RESET */
2:  mov     w0, #0x80000000
    movk    w0, #0x8400, lsl #16
    hvc     #0
    b       2b
