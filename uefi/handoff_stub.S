/* DALI handoff stub: 唯一目的 = 证明 LK 是否真的跳进了 kernel 入口。
 * 写 "ALDSSTUB" 到 pmsg zone(0xaee00000) 并 flush，然后原地 WFI。 */
    .text
    .globl _start
_start:
    movz    x9, #0x0
    movk    x9, #0xaee0, lsl #16
    movz    w10, #0x4c41            /* "AL" */
    movk    w10, #0x5344, lsl #16   /* "DS" */
    str     w10, [x9]
    movz    w10, #0x5354            /* "ST" */
    movk    w10, #0x4255, lsl #16   /* "UB" */
    str     w10, [x9, #4]
    dsb     sy
    dc      civac, x9
    /* 备份一份到 console zone 的 0xaec20800（唯一验证过跨启动存活的地址） */
    movz    x11, #0x800
    movk    x11, #0xaec2, lsl #16
    str     w10, [x11]
    dsb     sy
    dc      civac, x11
    dsb     sy
1:  wfi
    b       1b
