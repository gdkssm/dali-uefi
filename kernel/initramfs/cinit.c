// 最小静态 init：完全不用 shell/busybox，只做三件事
// 1) 把证据写到 boot_b 分区第 16MB 处（持久、可回读）
// 2) 同时打到 /dev/kmsg
// 3) 无限挂起，不重启不 panic
#define _GNU_SOURCE
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <dirent.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/syscall.h>
#include <linux/reboot.h>

static char buf[65536];
static size_t blen;

static void add(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf + blen, sizeof(buf) - blen, fmt, ap);
    va_end(ap);
    if (n > 0) blen += (size_t)n;
    if (blen > sizeof(buf) - 256) blen = sizeof(buf) - 256;
}

static char *slurp(const char *path, int max) {
    static char tmp[8192];
    int fd = open(path, O_RDONLY);
    if (fd < 0) return NULL;
    int n = read(fd, tmp, max < (int)sizeof(tmp) - 1 ? max : (int)sizeof(tmp) - 1);
    close(fd);
    if (n <= 0) return NULL;
    tmp[n] = 0;
    return tmp;
}

// 在 /sys/class/block/*/uevent 里找 PARTNAME=boot_b
static int find_part(const char *name, unsigned *maj, unsigned *min, char *dev, size_t devlen) {
    DIR *d = opendir("/sys/class/block");
    if (!d) return -1;
    struct dirent *e;
    char path[512], line[512];
    while ((e = readdir(d))) {
        if (e->d_name[0] == '.') continue;
        snprintf(path, sizeof(path), "/sys/class/block/%s/uevent", e->d_name);
        FILE *f = fopen(path, "r");
        if (!f) continue;
        int found = 0;
        *maj = *min = 0;
        dev[0] = 0;
        while (fgets(line, sizeof(line), f)) {
            if (!strncmp(line, "PARTNAME=", 9)) {
                char *v = line + 9;
                v[strcspn(v, "\r\n")] = 0;
                if (!strcmp(v, name)) found = 1;
            } else if (!strncmp(line, "MAJOR=", 6)) {
                *maj = (unsigned)atoi(line + 6);
            } else if (!strncmp(line, "MINOR=", 6)) {
                *min = (unsigned)atoi(line + 6);
            } else if (!strncmp(line, "DEVNAME=", 8)) {
                char *v = line + 8;
                v[strcspn(v, "\r\n")] = 0;
                snprintf(dev, devlen, "%s", v);
            }
        }
        fclose(f);
        if (found) { closedir(d); return 0; }
    }
    closedir(d);
    return -1;
}

int main(void) {
    mkdir("/proc", 0555);
    mkdir("/sys", 0555);
    mkdir("/dev", 0755);
    mount("proc", "/proc", "proc", 0, NULL);
    mount("sysfs", "/sys", "sysfs", 0, NULL);
    mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);

    add("DALI-CINIT alive\n");
    char *v = slurp("/proc/version", 400);
    if (v) add("version: %s", v);
    char *c = slurp("/proc/cmdline", 2000);
    if (c) add("cmdline: %s\n", c);

    unsigned maj = 0, min = 0;
    char dev[128] = "";
    int r = find_part("boot_b", &maj, &min, dev, sizeof(dev));
    add("boot_b: %s %u:%u (r=%d)\n", dev[0] ? dev : "none", maj, min, r);

    // 列一下 /sys/class/block，方便诊断
    DIR *d = opendir("/sys/class/block");
    if (d) {
        struct dirent *e;
        add("sysblk:");
        while ((e = readdir(d))) if (e->d_name[0] != '.') add(" %s", e->d_name);
        add("\n");
        closedir(d);
    }

    if (r == 0 && (maj || min)) {
        mkdir("/dev/bb", 0);
        unlink("/dev/bb");
        if (mknod("/dev/bb", S_IFBLK | 0600, makedev(maj, min)) == 0) {
            int fd = open("/dev/bb", O_WRONLY);
            if (fd >= 0) {
                off_t off = 16L * 1024 * 1024;
                if (lseek(fd, off, SEEK_SET) == off) {
                    ssize_t w = write(fd, buf, blen);
                    fsync(fd);
                    add("write: %ld bytes\n", (long)w);
                } else {
                    add("lseek failed\n");
                }
                close(fd);
            } else {
                add("open /dev/bb failed\n");
            }
        } else {
            add("mknod failed\n");
        }
    }

    // kmsg 副本
    int k = open("/dev/kmsg", O_WRONLY);
    if (k >= 0) { write(k, "DALI-CINIT: done\n", 18); close(k); }

    // 重写一次持久日志（带上写结果）
    if (r == 0) {
        int fd = open("/dev/bb", O_WRONLY);
        if (fd >= 0) { lseek(fd, 16L * 1024 * 1024, SEEK_SET); write(fd, buf, blen); fsync(fd); close(fd); }
    }

    // 决定性观测：断电。设备彻底关机 => /init 确实跑到了
    sync();
    syscall(SYS_reboot, 0xfee1dead, 672274793, 0x4321fedc, NULL); // LINUX_REBOOT_CMD_POWER_OFF
    for (;;) pause();
    return 0;
}
