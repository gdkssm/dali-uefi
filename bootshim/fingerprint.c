/* 时间指纹：PSCI SYSTEM_RESET 主动复位，把"执行到哪一步"编码成秒数。
 * 周期内持续喂狗，确保复位时间由我们决定，而不是看门狗 30s 决定。 */
#include <stdint.h>

#define WDT_BASE     0x1C010000UL
#define WDT_MAGIC    0x1971

static inline void wdt_poke(uint32_t ms)
{
    volatile uint32_t *reg = (volatile uint32_t *)WDT_BASE;
    reg[2] = WDT_MAGIC;
    reg[0] = ms;
}

static inline uint64_t cntfrq(void)
{
    uint64_t f;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(f));
    return f;
}

static inline uint64_t cntpct(void)
{
    uint64_t c;
    __asm__ volatile("isb; mrs %0, cntpct_el0" : "=r"(c) :: "memory");
    return c;
}

__attribute__((noreturn)) void fp_mark(unsigned seconds)
{
    uint64_t f = cntfrq();
    if (!f || f > 100000000UL) f = 24000000UL;   /* 兜底 24 MHz */
    uint64_t end = cntpct() + f * (uint64_t)seconds;

    /* 每 1 秒喂一次狗，保证 10 秒窗口内绝不会被看门狗抢走 */
    while (cntpct() < end) {
        wdt_poke(10000);
        uint64_t slice = cntpct() + f;
        while (cntpct() < slice && cntpct() < end) __asm__ volatile("yield");
    }

    uint64_t x0 = 0x84000009UL;                  /* PSCI SYSTEM_RESET */
    __asm__ volatile("smc #0" : "+r"(x0) :: "memory");
    for (;;) __asm__ volatile("wfi");
}
