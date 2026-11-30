#include <stdint.h>
#include "fdt.h"

#define WDT_BASE     0x1C010000UL
#define WDT_MAGIC    0x1971
#define ADDR_A       0x80000000UL      /* 2 MB 对齐候选区 */
#define ADDR_B       0xA0000000UL
#define INITRD_OFF   0x04000000UL      /* 相对落点的 initrd 偏移 */
#define FDT_OFF      0x08000000UL      /* 相对落点的 FDT 偏移 */
#define FDT_MAX      0x100000UL

extern const uint8_t __kernel_start[], __kernel_end[];
extern const uint8_t __initrd_start[], __initrd_end[];
uintptr_t __slide __attribute__((section(".data"))) = 0;  /* start.S 写入 */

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
    const uint8_t *k = RUNTIME(__kernel_start);
    const uint8_t *ird = RUNTIME(__initrd_start);
    uint64_t ksz = (uint64_t)(__kernel_end - __kernel_start);
    uint64_t isz = (uint64_t)(__initrd_end - __initrd_start);

    wdt_kick(0x8000);

    /* 1. 校验 DTB */
    if (!dtb || !fdt_ok((const void *)dtb)) {
        /* 无有效 DTB：按 EL 编码驻留后复位，便于观测 */
        for (uint32_t i = 0; i < 2 + el; i++) { wdt_kick(0x8000); delay_ms(5000); }
        return;
    }
    uint32_t flen = fdt_len((const void *)dtb);
    if (flen < 0x100 || flen > 0x200000) flen = 0x20000;

    /* 2. 选一个不与自身重叠的落点 */
    uint64_t self     = (uint64_t)k - 0x200000ULL;          /* 自身镜像基址 */
    uint64_t self_end = (uint64_t)ird + isz;                /* 载荷末尾 */
    uint64_t dst = ADDR_A;
    if (dst < self_end && dst + 0x10000000ULL > self) dst = ADDR_B;
    if (dst < self_end && dst + 0x10000000ULL > self) dst = 0x60000000UL;

    uint64_t initrd_dst = dst + INITRD_OFF;
    uint64_t fdt_dst    = dst + FDT_OFF;

    /* 3. 搬内核与 initrd */
    mem_copy((uint8_t *)dst, k, ksz);
    mem_copy((uint8_t *)initrd_dst, ird, isz);

    /* 4. 复制并修补 FDT */
    mem_copy((uint8_t *)fdt_dst, (const uint8_t *)dtb, flen);
    void *f = (void *)fdt_dst;

    fdt_set_u32(f, "/chosen", "linux,initrd-start", (uint32_t)initrd_dst);
    fdt_set_u32(f, "/chosen", "linux,initrd-end", (uint32_t)(initrd_dst + isz));

    /* 5. 跳转：text_offset = 0，入口即载入地址 */
    uint64_t entry = dst;
    wdt_kick(0xFFFFFFFFUL);   /* 之后不再喂狗：内核起不来则长时间挂住 */
    jump_kernel(entry, f);
}
