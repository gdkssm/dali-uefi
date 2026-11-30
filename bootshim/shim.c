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
    /* memmove 语义：区间重叠且 d>s 时反向复制 */
    if (d > s && d < s + n) { d += n; s += n; while (n--) *--d = *--s; }
    else                    { while (n--) *d++ = *s++; }
}

static uint32_t fdt_len(const void *f)
{
    return ((const uint32_t *)f)[1] ? __builtin_bswap32(((const uint32_t *)f)[1]) : 0;
}

extern void clean_dcache(uint64_t start, uint64_t end);
extern __attribute__((noreturn)) void jump_kernel_final(uint64_t entry, void *dtb);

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

    /* 2. 内核原地运行（LK 已解压好），initrd 必须避开内核 bss：
     *    内核启动会清零 [k+filesize, k+image_size)，所以放到 image_size 之后。 */
    uint64_t kernel_dst = (uint64_t)k;
    uint64_t img_size   = *(const volatile uint64_t *)(k + 16);
    if (img_size < ksz) img_size = ksz;
    uint64_t initrd_dst = (kernel_dst + ((img_size + 0x1FFFFFULL) & ~0x1FFFFFULL));
    uint64_t fdt_dst    = (initrd_dst + isz + 0xFFFULL) & ~0xFFFULL;

    /* 3. 搬入 initrd，复制并修补 FDT */
    mem_copy((uint8_t *)initrd_dst, ird, isz);
    mem_copy((uint8_t *)fdt_dst, (const uint8_t *)dtb, flen);
    void *f = (void *)fdt_dst;

    fdt_set_u32(f, "/chosen", "linux,initrd-start", (uint32_t)initrd_dst);
    fdt_set_u32(f, "/chosen", "linux,initrd-end", (uint32_t)(initrd_dst + isz));

    /* 5. 追加 bootargs：禁 KASLR，避免内核自行重定位失败 */
    fdt_set_str(f, "/chosen", "bootargs", "nokaslr");

    /* 6. 刷 cache 到 PoC，再关 MMU/cache 跳转 */
    clean_dcache(kernel_dst, kernel_dst + ksz);
    clean_dcache(initrd_dst, initrd_dst + isz);
    clean_dcache(fdt_dst, fdt_dst + flen);

    wdt_kick(0xFFFFFFFFUL);
    jump_kernel_final(kernel_dst, f);
}
