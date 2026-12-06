// 极简 init: 不依赖 libc，直接 syscall。目标 < 16 KB。
// 流程: 打标记 -> sleep 100s -> 重启(linux_ok)。能在 105s 左右回到 Android 即打通。

typedef unsigned long u64;
typedef long s64;

static inline s64 sc(int n, s64 a, s64 b, s64 c) {
    register s64 x8 __asm__("x8") = n;
    register s64 x0 __asm__("x0") = a;
    register s64 x1 __asm__("x1") = b;
    register s64 x2 __asm__("x2") = c;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory");
    return x0;
}
static inline s64 sc4(int n, s64 a, s64 b, s64 c, s64 d, s64 e) {
    register s64 x8 __asm__("x8") = n;
    register s64 x0 __asm__("x0") = a;
    register s64 x1 __asm__("x1") = b;
    register s64 x2 __asm__("x2") = c;
    register s64 x3 __asm__("x3") = d;
    register s64 x4 __asm__("x4") = e;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4) : "memory");
    return x0;
}

#define SYS_write 64
#define SYS_openat 56
#define SYS_mount 40
#define SYS_nanosleep 101
#define SYS_reboot 142
#define SYS_setsid 157

static u64 slen(const char *s) { const char *p = s; while (*p) p++; return p - s; }

static void say(const char *s) { sc(SYS_write, 1, (s64)s, slen(s)); }

static void mkfile(const char *path, const char *body) {
    s64 fd = sc4(SYS_openat, -100, (s64)path, 0x241, 0644, 0);
    if (fd >= 0) { sc(SYS_write, fd, (s64)body, slen(body)); sc(57, fd, 0, 0); }
}

void _start(void) {
    sc(SYS_setsid, 0, 0, 0);

    // 1) 先落一个标记，证明 init 真的执行了
    mkfile("/dali_init_mark", "init ran: p30\n");

    // 2) 挂载基本文件系统
    sc4(SYS_mount, (s64)"proc", (s64)"/proc", (s64)"proc", 0, 0);
    sc4(SYS_mount, (s64)"sysfs", (s64)"/sys", (s64)"sysfs", 0, 0);
    sc4(SYS_mount, (s64)"devtmpfs", (s64)"/dev", (s64)"devtmpfs", 0, 0);
    mkfile("/dev/dali_init", "p27\n");

    say("DALI: init reached userspace\n");

    // 3) sleep 100s —— 用 105s 判活的关键
    {
        struct { long sec, nsec; } ts = { 20, 0 };
        sc(SYS_nanosleep, (s64)&ts, 0, 0);
    }

    // 4) 以 linux_ok 重启，Android 里可读 ro.boot.bootreason 验证
    say("DALI: sleeping done, rebooting\n");
    // RESTART2 + 自定义 reason，重启后 bootreason = reboot,dalip30
    sc4(SYS_reboot, 0xfee1dead, 672274793, 0xa1b2c3d4,
        (s64)"dalip30", 0);

    for (;;) sc(SYS_nanosleep, 0, 0, 0);
}
