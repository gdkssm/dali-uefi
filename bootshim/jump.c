/* 内存与 cache 辅助 —— 跳转 arm64 Linux 前必须做 */
#include <stdint.h>

void clean_dcache(uint64_t start, uint64_t end)
{
    uint64_t v = start & ~63ULL;
    for (; v < end; v += 64) __asm__ volatile("dc civac, %0" :: "r"(v) : "memory");
}

uint64_t cur_el(void)
{
    uint64_t v;
    __asm__ volatile("mrs %0, CurrentEL" : "=r"(v));
    return (v >> 2) & 3;
}

/* 关 MMU / D-cache / I-cache，屏蔽中断 */
static inline void drop_el1_mmu(void)
{
    __asm__ volatile(
        "msr daifset, #0xf\n"
        "dsb sy\n"
        "isb\n"
        "ic iallu\n"
        "dsb sy\n"
        "isb\n"
        "mov  x10, #1\n"
        "mrs  x9, sctlr_el1\n"
        "bic  x9, x9, x10\n"           /* M : MMU off */
        "lsl  x10, x10, #2\n"
        "bic  x9, x9, x10\n"           /* C : D-cache off */
        "lsl  x10, x10, #10\n"         /* 1<<12 */
        "bic  x9, x9, x10\n"           /* I : I-cache off */
        "tlbi vmalle1\n"
        "dsb sy\n"
        "isb\n"
        "msr sctlr_el1, x9\n"
        "isb\n"
        ::: "x9", "x10", "memory");
}

/* 从 EL2 下降到 EL1：清掉 EL2 的虚拟化与 trap 设置 */
static inline void el2_to_el1(void)
{
    __asm__ volatile(
        "msr hcr_el2, xzr\n"           /* 关虚拟化 */
        "msr vttbr_el2, xzr\n"
        "msr cptr_el2, xzr\n"
        "msr cnthctl_el2, xzr\n"
        "msr mdcr_el2, xzr\n"
        "mov x9, #0x3c5\n"             /* EL1h, DAIF 全屏蔽 */
        "msr spsr_el2, x9\n"
        "msr elr_el2, %0\n"
        "mov x9, %1\n"
        "msr sp_el1, x9\n"
        "isb\n"
        "eret\n"
        :: "r"(0), "r"(0) : "x9", "memory");
}

/* entry: 内核入口；dtb: FDT；sp: 给 EL1 用的栈顶（可为 0） */
__attribute__((noreturn, noinline))
void jump_kernel_final2(uint64_t entry, void *dtb, uint64_t sp)
{
    uint64_t el = cur_el();
    drop_el1_mmu();

    if (el == 2) {
        /* 在 EL2：设置好 EL1 环境后 eret 下降，x0=FDT */
        __asm__ volatile(
            "msr hcr_el2, xzr\n"
            "msr vttbr_el2, xzr\n"
            "msr cptr_el2, xzr\n"
            "msr cnthctl_el2, xzr\n"
            "msr mdcr_el2, xzr\n"
            "mov x9, #0x3c5\n"
            "msr spsr_el2, x9\n"
            "msr elr_el2, %0\n"
            "msr sp_el1, %2\n"
            "mov x0, %1\n"
            "mov x1, #0\n"
            "mov x2, #0\n"
            "mov x3, #0\n"
            "isb\n"
            "eret\n"
            :: "r"(entry), "r"((uint64_t)dtb), "r"(sp)
            : "x0", "x1", "x2", "x3", "x9", "memory");
    } else {
        __asm__ volatile(
            "mov x0, %0\n"
            "mov x1, #0\n"
            "mov x2, #0\n"
            "mov x3, #0\n"
            "br  %1\n"
            :: "r"((uint64_t)dtb), "r"(entry)
            : "x0", "x1", "x2", "x3", "memory");
    }
    __builtin_unreachable();
}

__attribute__((noreturn, noinline))
void jump_kernel_final(uint64_t entry, void *dtb)
{
    /* SP=0 是地雷：C 代码一压栈就写地址 0。给 EL1 一个合法栈顶。 */
    jump_kernel_final2(entry, dtb, 0x8E000000UL);
}
