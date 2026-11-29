/* dali 最小静态 init：无 libc，直接 aarch64 系统调用
 * 行为：挂 devtmpfs -> 写 kmsg 标记 -> 睡 600 秒（不重启，用于判定 init 是否运行）
 */
typedef long i64;

static i64 sys6(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f) {
    register i64 x8 __asm__("x8") = n;
    register i64 x0 __asm__("x0") = a;
    register i64 x1 __asm__("x1") = b;
    register i64 x2 __asm__("x2") = c;
    register i64 x3 __asm__("x3") = d;
    register i64 x4 __asm__("x4") = e;
    register i64 x5 __asm__("x5") = f;
    __asm__ volatile("svc #0"
                     : "+r"(x0)
                     : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5)
                     : "memory");
    return x0;
}

#define SYS_mount 40
#define SYS_openat 56
#define SYS_write 64
#define SYS_nanosleep 101
#define SYS_reboot 142
#define AT_FDCWD -100
#define O_WRONLY 1
#define O_CREAT 0100

static unsigned long slen(const char *s) {
    unsigned long n = 0;
    while (s[n]) n++;
    return n;
}

static void emit(const char *path, const char *msg) {
    i64 fd = sys6(SYS_openat, AT_FDCWD, (i64)path, O_WRONLY | O_CREAT, 0644, 0, 0);
    if (fd >= 0) sys6(SYS_write, fd, (i64)msg, slen(msg), 0, 0, 0);
}

void _start(void) {
    /* 先挂 devtmpfs，否则 /dev/kmsg 不存在 */
    sys6(SYS_mount, (i64)"devtmpfs", (i64)"/dev", (i64)"devtmpfs", 0, 0, 0);

    emit("/dev/kmsg", "DALI-INIT: static init alive\n");
    emit("/dev/pmsg0", "DALI_INIT_ALIVE\n");

    struct { i64 sec; i64 nsec; } ts;
    ts.sec = 600;
    ts.nsec = 0;
    sys6(SYS_nanosleep, (i64)&ts, 0, 0, 0, 0, 0);

    emit("/dev/kmsg", "DALI-INIT: 600s up, rebooting\n");
    sys6(SYS_reboot, 0xfee1dead, 672274793, 0xA1B2C3D4, (i64)"dali-init-done", 0, 0);
    for (;;) {}
}
