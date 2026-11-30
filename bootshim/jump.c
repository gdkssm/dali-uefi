/* 内存与 cache 辅助 —— 跳转 arm64 Linux 前必须做 */
#include <stdint.h>

void clean_dcache(uint64_t start, uint64_t end)
{
    uint64_t v = start & ~63ULL;
    for (; v < end; v += 64) __asm__ volatile("dc civac, %0" :: "r"(v) : "memory");
}

/* 关 MMU / D-cache / I-cache，屏蔽中断，然后跳转 */
__attribute__((noreturn, noinline)) void jump_kernel_final(uint64_t entry, void *dtb)
{
    __asm__ volatile(
        "msr daifset, #0xf\n"
        "dsb sy\n"
        "isb\n"
        "ic iallu\n"                   /* 丢弃可能过期的指令 cache */
        "dsb sy\n"
        "isb\n"
        "mov  x10, #1\n"
        "mrs  x9, sctlr_el1\n"
        "bic  x9, x9, x10\n"           /* M  : MMU off */
        "lsl  x10, x10, #2\n"
        "bic  x9, x9, x10\n"           /* C  : D-cache off */
        "lsl  x10, x10, #10\n"         /* 1<<12 */
        "bic  x9, x9, x10\n"           /* I  : I-cache off */
        "tlbi vmalle1\n"
        "dsb sy\n"
        "isb\n"
        "msr sctlr_el1, x9\n"
        "isb\n"
        ::: "x9", "x10", "memory");

    __asm__ volatile(
        "mov x0, %0\n"
        "mov x1, #0\n"
        "mov x2, #0\n"
        "mov x3, #0\n"
        "br  %1\n"
        :: "r"((uint64_t)dtb), "r"(entry) : "x0", "x1", "x2", "x3", "memory");
    __builtin_unreachable();
}
