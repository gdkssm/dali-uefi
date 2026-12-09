// daliprobe: 最小 out-of-tree 模块，只做一件事——
// 把 0x8bc00000 (debug_met_res_ram) 的若干字节读出来，写到 /data/local/tmp/probe.bin
// 编译：clang -target aarch64-linux-gnu -O2 -c
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/io.h>
#include <linux/fs.h>
#include <linux/uaccess.h>
#include <linux/init.h>

#define PROBE_PA   0x8bc00000UL
#define PROBE_LEN  0x1000UL
#define OUTPATH    "/data/local/tmp/probe.bin"

static int __init daliprobe_init(void)
{
	void __iomem *va;
	struct file *f;
	loff_t pos = 0;
	ssize_t w;

	va = ioremap(PROBE_PA, PROBE_LEN);
	if (!va)
		return -ENOMEM;

	f = filp_open(OUTPATH, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if (IS_ERR(f)) {
		iounmap(va);
		return PTR_ERR(f);
	}
	w = kernel_write(f, (const void __force *)va, PROBE_LEN, &pos);
	filp_close(f, NULL);
	iounmap(va);
	pr_info("daliprobe: wrote %zd bytes from %lx\n", w, (unsigned long)PROBE_PA);
	return 0;
}

static void __exit daliprobe_exit(void) {}

module_init(daliprobe_init);
module_exit(daliprobe_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("dali probe reader");
