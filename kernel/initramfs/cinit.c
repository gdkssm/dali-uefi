// 主线内核最小静态 init（p261）：完全不用 shell/busybox。
// 目的：证明 B 槽内核是否能跑到用户态，并把证据写到 boot_b 分区的尾部空洞区，
//       该区域内核只读(rodata/initrd/head)，不会被改写，回 A 槽用 dd 精确读回。
// 写点：boot_b 分区偏移 0x3800000（56MB），避开 0x4000000(64MB) 之后的 magic 区。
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
#include <sys/reboot.h>
#include <sys/syscall.h>

#define MAGIC "DALIINIT"
#define OFFSET (56L * 1024 * 1024)
#define MAXLEN 60000

static char buf[MAXLEN];
static size_t blen;

static void add(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf + blen, sizeof(buf) - blen, fmt, ap);
    va_end(ap);
    if (n > 0) blen += (size_t)n;
    if (blen > sizeof(buf) - 512) blen = sizeof(buf) - 512;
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

static int write_evidence(int fd) {
    if (lseek(fd, OFFSET, SEEK_SET) != OFFSET) return -1;
    ssize_t w = write(fd, buf, blen);
    fsync(fd);
    return (int)w;
}

int main(void) {
    mkdir("/proc", 0555);
    mkdir("/sys", 0555);
    mkdir("/dev", 0755);
    mount("proc", "/proc", "proc", 0, NULL);
    mount("sysfs", "/sys", "sysfs", 0, NULL);
    mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);

    add(MAGIC " p261 alive\n");
    char *v = slurp("/proc/version", 400);
    if (v) add("version: %s", v);
    char *c = slurp("/proc/cmdline", 2000);
    if (c) add("cmdline: %s\n", c);
    char *m = slurp("/proc/meminfo", 4000);
    if (m) add("meminfo: %s\n", m);

    DIR *d = opendir("/sys/class/block");
    if (d) {
        struct dirent *e;
        add("sysblk:");
        while ((e = readdir(d))) if (e->d_name[0] != '.') add(" %s", e->d_name);
        add("\n");
        closedir(d);
    }

    unsigned maj = 0, min = 0;
    char dev[128] = "";
    int r = find_part("boot_b", &maj, &min, dev, sizeof(dev));
    add("boot_b: %s %u:%u (r=%d)\n", dev[0] ? dev : "none", maj, min, r);

    int ok = 0;
    if (r == 0 && (maj || min)) {
        unlink("/dev/bb");
        if (mknod("/dev/bb", S_IFBLK | 0600, makedev(maj, min)) == 0) {
            int fd = open("/dev/bb", O_RDWR);
            if (fd >= 0) {
                int w = write_evidence(fd);
                add("write: %d bytes at off %ld\n", w, (long)OFFSET);
                ok = (w > 0);
                close(fd);
            } else add("open /dev/bb failed\n");
        } else add("mknod failed\n");
    }

    // kmsg 副本（进 ramoops console，可能被覆盖，但聊胜于无）
    int k = open("/dev/kmsg", O_WRONLY);
    if (k >= 0) { write(k, buf, blen); close(k); }

    // 重写一次，带上写结果
    if (ok) {
        int fd = open("/dev/bb", O_WRONLY);
        if (fd >= 0) { write_evidence(fd); close(fd); }
    }

    sync();
    // 证据落盘后主动 panic：让 pstore dmesg-ramoops 留下一条 record（.enc.z）
    syscall(SYS_reboot, 0xfee1dead, 672274793, 0x4321fedc, NULL); // POWER_OFF
    for (;;) pause();
    return 0;
}
