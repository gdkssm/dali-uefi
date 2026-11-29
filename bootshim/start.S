/* BootShim 入口：arm64 Image 头 + EL1 引导
 * 由 LK 以 gzip 载荷解压后跳转到本镜像起始 + 0x40 */
    .section .text.head, "ax"
    .global _start
    .balign 8
_start:
    b       _start_entry        /* code0 */
    .word   0                   /* code1 */
    .quad   0                   /* text_offset：P0 实测 LK 跳到 base+0x40 */
    .quad   __payload_size      /* image_size：整个载荷大小 */
    .quad   0x0A                /* flags: LE, 4K pages, phys place 2 */
    .quad   0                   /* res2 */
    .quad   0                   /* res3 */
    .quad   0                   /* res4 */
    .ascii  "ARM\x64"           /* magic @ 0x38 */
    .word   0                   /* res5 (PE offset) */

_start_entry:
    /* x0 = DTB 物理地址 */
    mov     x19, x0
    mrs     x20, CurrentEL
    lsr     x20, x20, #2

    /* slide：载荷未必加载到链接地址 0，_start 在链接地址 0x40 */
    adr     x9, _start_entry
    mov     x10, #0x40
    sub     x9, x9, x10
    adrp    x10, __slide
    add     x10, x10, :lo12:__slide
    str     x9, [x10]

    adrp    x1, __stack_top
    add     x1, x1, :lo12:__stack_top
    mov     sp, x1

    /* 立即喂狗（否则 31 s 后被 WDT 复位） */
    mov     w2, #0x1971
    mov     x3, #0x1C010000
    str     w2, [x3, #8]
    mov     w2, #0x8000
    str     w2, [x3, #0]

    /* shim_main(x0=dtb, x1=el) */
    mov     x0, x19
    mov     x1, x20
    bl      shim_main

    /* 返回：PSCI SYSTEM_RESET（0x84000009） */
    mov     w0, #0x0009
    movk    w0, #0x8400, lsl #16
    hvc     #0
1:  wfi
    b       1b
