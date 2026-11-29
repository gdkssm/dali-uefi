#include <stdint.h>
#include "fdt.h"

#define WDT_BASE     0x1C010000UL
#define WDT_MAGIC    0x1971
#define KERNEL_DST   0xA0000000UL      /* 2 MB 对齐 */
#define INITRD_DST   0xA4000000UL
#define FDT_DST      0xB0000000UL
#define FDT_MAX      0x100000UL

extern const uint8_t _binary_kernel_bin_start[];
extern const uint8_t _binary_kernel_bin_end[];
extern const uint8_t _binary_initrd_bin_start[];
extern const uint8_t _binary_initrd_bin_end[];
uintptr_t __slide;  /* start.S 写入 */

#define RUNTIME(p) ((const uint8_t *)((uintptr_t)(p) + __slide))

static inline void wdt_kick(uint32_t ms)
{
    volatile uint32_t *reg = (volatile uint32_t *)WDT_BASE;
    reg[2] = WDT_MAGIC;
    reg[0] = ms;
}

static inline uint64_t rd_cntpct(void)
{
    uint64_t v; __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(v)); return v;
}
static inline uint64_t rd_cntfrq(void)
{
    uint64_t v; __asm__ volatile("isb; mrs %0, cntfrq_el0" : "=r"(v)); return v;
}

static void delay_ms(uint32_t ms)
{
    uint64_t frq = rd_cntfrq();
    if (!frq || frq > 1000000000ULL) frq = 1000000ULL;   /* 异常值兜底：1 MHz */
    uint64_t ticks = frq / 1000ULL * ms;
    uint64_t t0 = rd_cntpct();
    uint32_t guard = 0;
    while (rd_cntpct() - t0 < ticks) {
        if ((++guard & 0xFFFFF) == 0) wdt_kick(0x4000);  /* 保持不喂超时 */
    }
}

static void mem_copy(uint8_t *d, const uint8_t *s, uint64_t n)
{
    while (n--) *d++ = *s++;
}

static uint32_t fdt_len(const void *f)
{
    return ((const uint32_t *)f)[1] ? __builtin_bswap32(((const uint32_t *)f)[1]) : 0;
}

static void jump_kernel(uint64_t entry, void *dtb)
{
    __asm__ volatile(
        "mov x0, %0\n"
        "mov x1, #0\n"
        "mov x2, #0\n"
        "mov x3, #0\n"
        "br  %1\n"
        :: "r"((uint64_t)dtb), "r"(entry) : "x0", "x1", "x2", "x3", "memory");
}

/* 由 start.S 调用；返回则复位 */
void shim_main(uint64_t dtb, uint64_t el)
{
    const uint8_t *k = RUNTIME(_binary_kernel_bin_start);
    const uint8_t *ird = RUNTIME(_binary_initrd_bin_start);
    uint64_t ksz = (uint64_t)(_binary_kernel_bin_end - _binary_kernel_bin_start);
    uint64_t isz = (uint64_t)(_binary_initrd_bin_end - _binary_initrd_bin_start);

    wdt_kick(0x8000);

    /* 1. 校验 DTB */
    if (!dtb || !fdt_ok((const void *)dtb)) {
        /* 无有效 DTB：按 EL 编码驻留后复位，便于观测 */
        for (uint32_t i = 0; i < 2 + el; i++) { wdt_kick(0x8000); delay_ms(5000); }
        return;
    }
    uint32_t flen = fdt_len((const void *)dtb);
    if (flen < 0x100 || flen > 0x200000) flen = 0x20000;

    /* 2. 搬内核与 initrd */
    mem_copy((uint8_t *)KERNEL_DST, k, ksz);
    mem_copy((uint8_t *)INITRD_DST, ird, isz);

    /* 3. 复制并修补 FDT */
    mem_copy((uint8_t *)FDT_DST, (const uint8_t *)dtb, flen);
    void *f = (void *)FDT_DST;

    fdt_set_str(f, "/chosen", "bootargs",
                "console=ttyAMA0 earlycon keep_bootcon ignore_loglevel panic=5");
    fdt_set_u32(f, "/chosen", "linux,initrd-start", (uint32_t)INITRD_DST);
    fdt_set_u32(f, "/chosen", "linux,initrd-end", (uint32_t)(INITRD_DST + isz));

    /* 4. 跳转：Image 入口 = 载入地址 + text_offset(0x140000) */
    uint64_t entry = KERNEL_DST + 0x140000ULL;
    wdt_kick(0x8000);
    jump_kernel(entry, f);
}
