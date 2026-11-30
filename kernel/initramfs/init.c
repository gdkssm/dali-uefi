#include <unistd.h>
#include <sys/reboot.h>
#include <sys/mount.h>

int main(void)
{
	mount("proc", "/proc", "proc", 0, 0);
	mount("sysfs", "/sys", "sysfs", 0, 0);
	mount("devtmpfs", "/dev", "devtmpfs", 0, 0);
	/* 刻意停 100 秒：回到 Android 用时若 ~105s 即证明本内核跑到了用户态 */
	sleep(100);
	sync();
	reboot(RB_AUTOBOOT);
	for (;;)
		pause();
}
