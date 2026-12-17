#!/usr/bin/env python3
"""在 EFI stub 里打"看得见"的标记：用 GOP Blt 画白色方块（S0..S5 从左往右排）。

为什么要 Blt 而不是直写 FrameBufferBase：直写可能被 cache 挡住，
且只能依赖固件页表映射；Blt 由固件自己搬运，一定能上屏。

点位（全部在 drivers/firmware/efi/libstub/ 下）：
  efi-stub-entry.c  efi_pe_entry 开头           -> S0
  efi-stub.c        efi_stub_common 入口        -> S1
  efi-stub.c        check_platform_features 后  -> S2
  efi-stub.c        setup_primary_display 后    -> S3
  efi-stub.c        install_memreserve_table 后 -> S4
  efi-stub.c        efi_boot_kernel 返回后      -> S5（正常启动不会出现）
"""
import sys, os

SRC = 'drivers/firmware/efi/libstub'

HELPER = r'''
/* ---- MINIS stub mark: GOP Blt white square ---- */
typedef efi_status_t (__efiapi *minis_blt_fn)(efi_graphics_output_protocol_t *,
	void *, int, unsigned long, unsigned long, unsigned long, unsigned long,
	unsigned long, unsigned long, unsigned long);

void minis_mark(int slot)
{
	static u32 minis_px[64 * 64];
	efi_graphics_output_protocol_t *gop;
	efi_graphics_output_mode_info_t *info;
	efi_status_t st;
	unsigned long x, y;
	int i;

	st = efi_bs_call(locate_protocol, &EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID,
			 NULL, (void **)&gop);
	if (st != EFI_SUCCESS || !gop || !gop->mode || !gop->blt)
		return;
	info = gop->mode->info;
	x = 40 + (unsigned long)slot * 100;
	y = 200;
	if (!info || x + 64 > info->horizontal_resolution ||
	    y + 64 > info->vertical_resolution)
		return;
	for (i = 0; i < 64 * 64; i++)
		minis_px[i] = 0x00ffffff;
	((minis_blt_fn)gop->blt)(gop, minis_px, 1 /*BufferToVideo*/,
				 0, 0, x, y, 64, 64, 64 * 4);
}

/* ---- MINIS stub fill: 整屏刷一种颜色（色块太小容易看漏） ---- */
void minis_fill(unsigned int color)
{
	static u32 minis_fp[64 * 64];
	efi_graphics_output_protocol_t *gop;
	efi_graphics_output_mode_info_t *info;
	unsigned long x, y, w, h;
	int i;

	if (efi_bs_call(locate_protocol, &EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID,
			NULL, (void **)&gop) != EFI_SUCCESS ||
	    !gop || !gop->mode || !gop->blt)
		return;
	info = gop->mode->info;
	if (!info)
		return;
	for (i = 0; i < 64 * 64; i++)
		minis_fp[i] = color;
	for (y = 0; y < info->vertical_resolution; y += 64) {
		h = info->vertical_resolution - y;
		if (h > 64)
			h = 64;
		for (x = 0; x < info->horizontal_resolution; x += 64) {
			w = info->horizontal_resolution - x;
			if (w > 64)
				w = 64;
			((minis_blt_fn)gop->blt)(gop, minis_fp, 1 /*BufferToVideo*/,
						 0, 0, x, y, w, h, 64 * 4);
		}
	}
}

/* ---- MINIS stub log: 把日志文本写到 boot_b 48 MiB 处（BlockIo 直写） ---- */
struct minis_bio_media {
	u32 media_id;
	u8 removable;
	u8 present;
	u8 logical;
	u8 pad;
	u64 last_block;
	u32 block_size;
	u32 io_align;
};

struct minis_bio {
	u64 revision;
	struct minis_bio_media *media;
	void *reset;
	efi_status_t (__efiapi *read)(struct minis_bio *, u32, u64,
				      unsigned long, void *);
	efi_status_t (__efiapi *write)(struct minis_bio *, u32, u64,
				       unsigned long, void *);
	void *flush;
};

#define MINIS_LOG_CAP		1024
#define MINIS_LOG_OFFSET	(48UL * 1024 * 1024)
#define MINIS_BOOTB_PART	71

static char minis_log_buf[MINIS_LOG_CAP];
static unsigned int minis_log_len;
static u8 minis_blk_buf[4096] __aligned(4096);

static const efi_guid_t minis_bio_guid = {
	0x964e5b21, 0x6459, 0x11d2,
	{ 0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b }
};
static const efi_guid_t minis_dp_guid = {
	0x09576e91, 0x6d6f, 0x11d2,
	{ 0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b }
};

static int minis_part_num(void *dp, int *out)
{
	u8 *q = dp;
	int i;

	if (!q)
		return 0;
	for (i = 0; i < 64; i++) {
		unsigned int l = q[2] | ((unsigned int)q[3] << 8);
		if (q[0] == 4 && q[1] == 1 && l >= 8) {
			u32 v;

			memcpy(&v, q + 4, 4);
			*out = (int)v;
			return 1;
		}
		if (q[0] == 0x7f && q[1] == 0xff)
			break;
		if (l < 4)
			break;
		q += l;
	}
	return 0;
}

void minis_log(const char *s)
{
	unsigned int i = 0;

	while (s[i] && minis_log_len < MINIS_LOG_CAP - 2)
		minis_log_buf[minis_log_len++] = s[i++];
	minis_log_buf[minis_log_len++] = '\n';
	minis_log_buf[minis_log_len] = 0;
}

void minis_log_flush(void)
{
	efi_handle_t *hs = NULL;
	unsigned long cnt = 0, i;
	efi_status_t st;
	unsigned int k;

	if (!minis_log_len)
		return;
	st = efi_bs_call(locate_handle_buffer, 2 /* ByProtocol */,
			 (efi_guid_t *)&minis_bio_guid, NULL, &cnt, &hs);
	if (st != EFI_SUCCESS || !hs)
		return;
	for (i = 0; i < cnt; i++) {
		struct minis_bio *bio = NULL;
		struct minis_bio_media *m;
		u8 *dp = NULL;
		unsigned long bs, lba;
		int pn = -1;

		if (efi_bs_call(handle_protocol, hs[i],
				(efi_guid_t *)&minis_bio_guid,
				(void **)&bio) != EFI_SUCCESS || !bio)
			continue;
		m = bio->media;
		if (!m || !m->present || !m->block_size ||
		    m->block_size > sizeof(minis_blk_buf))
			continue;
		/* 只认 boot_b：设备路径 HD 节点分区号 == 71，且头是 ANDROID! */
		if (efi_bs_call(handle_protocol, hs[i],
				(efi_guid_t *)&minis_dp_guid,
				(void **)&dp) != EFI_SUCCESS)
			continue;
		if (!minis_part_num(dp, &pn) || pn != MINIS_BOOTB_PART)
			continue;
		bs = m->block_size;
		if (bio->read(bio, m->media_id, 0, 1, minis_blk_buf) != EFI_SUCCESS)
			continue;
		if (memcmp(minis_blk_buf, "ANDROID!", 8))
			continue;
		lba = MINIS_LOG_OFFSET / bs;
		if (lba + 1 >= m->last_block)
			continue;
		memset(minis_blk_buf, 0, bs);
		for (k = 0; k < minis_log_len && k < bs - 1; k++)
			minis_blk_buf[k] = minis_log_buf[k];
		if (bio->write(bio, m->media_id, lba, 1,
			       minis_blk_buf) == EFI_SUCCESS) {
			if (bio->flush)
				((void (__efiapi *)(struct minis_bio *))bio->flush)(bio);
			break;
		}
	}
}
'''

KHEAD = r'''
	/* MINIS kmark: 内核 head 第一句就把白带写进物理帧缓冲 0xfc990000
	 * 此时 MMU 关闭，按物理地址直写，不依赖 GOP/Blt 是否可用。
	 */
	movz	x9, #0x9900, lsl #16
	movk	x9, #0xfc99, lsl #32
	mov	x10, #400
	mov	x11, #5120
	madd	x9, x10, x11, x9
	mov	x12, #64
	mov	x13, #64
	movz	w14, #0xffff
	movk	w14, #0xffff, lsl #16
1:	mov	x15, x9
	mov	x16, x13
2:	str	w14, [x15], #4
	subs	x16, x16, #1
	b.ne	2b
	add	x9, x9, x11
	subs	x12, x12, #1
	b.ne	1b
'''


def p(*a):
    print(*a)


def rd(path):
    with open(path) as f:
        return f.read()


def wr(path, s):
    with open(path, 'w') as f:
        f.write(s)


def ins(path, anchor, text, tag, after=True):
    """在 anchor 前/后插入 text；已插入过则跳过。"""
    s = rd(path)
    if 'minis_mark(%d)' % tag in s:
        p('  skip %s S%d' % (os.path.basename(path), tag))
        return
    if anchor not in s:
        p('  !! 锚点缺失 %s: %r' % (os.path.basename(path), anchor[:40]))
        sys.exit(1)
    call = '\tminis_mark(%d);\n' % tag
    if after:
        s = s.replace(anchor, anchor + call, 1)
    else:
        s = s.replace(anchor, call + anchor, 1)
    wr(path, s)
    p('  ok   %s S%d' % (os.path.basename(path), tag))


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else '.'
    os.chdir(root)
    p('patch-stubmark: %s' % os.getcwd())

    gop = os.path.join(SRC, 'gop.c')
    s = rd(gop)
    if 'minis_mark(int slot)' not in s:
        anchor = 'static struct {\n'
        if anchor not in s:
            anchor = 'enum efi_cmdline_option {\n'
        s = s.replace(anchor, HELPER + '\n' + anchor, 1)
        wr(gop, s)
        p('  注入 helper -> gop.c')

    hdr = os.path.join(SRC, 'efistub.h')
    s = rd(hdr)
    proto = ''
    if 'void minis_mark(int slot);' not in s:
        proto += 'void minis_mark(int slot);\n'
    if 'void minis_fill(unsigned int color);' not in s:
        proto += 'void minis_fill(unsigned int color);\n'
    if 'void minis_log(const char *s);' not in s:
        proto += 'void minis_log(const char *s);\n'
    if 'void minis_log_flush(void);' not in s:
        proto += 'void minis_log_flush(void);\n'
    if proto:
        anchor = '\n#endif'
        i = s.rfind(anchor)
        if i < 0:
            p('!! efistub.h 找不到 #endif'); sys.exit(1)
        s = s[:i] + '\n' + proto + s[i:]
        wr(hdr, s)
        p('  注入原型 -> efistub.h')

    if os.environ.get('STUBMARK_MODE') == 'slotprobe':
        #
        # slotprobe：用 efi_printk 在各关键步骤前后打印 efi_system_table 槽位值。
        # 所有打印都经 ConOut 走 GOP 直刷屏（不依赖 Blt），与之前的 minis_mark 方块不同。
        #
        def slot_print(tag):
            fmt = 'P%02d %%lx\\n' % tag
            return ('\t/* MINIS slotprobe */\n'
                    '\t{ extern unsigned long minis_slot_read(void); '
                    'efi_printk("%s", minis_slot_read()); }\n'
                    % fmt)

        helper = (
            '/* ---- MINIS slot probe ---- */\n'
            'unsigned long minis_slot_read(void);\n'
            'unsigned long minis_slot_read(void)\n'
            '{\n'
            '\treturn (unsigned long)efi_system_table;\n'
            '}\n'
        )
        gop = os.path.join(SRC, 'gop.c')
        g = rd(gop)
        if 'MINIS slot probe' not in g:
            a = '/* ---- MINIS stub mark: GOP Blt white square ---- */'
            if a not in g:
                p('!! slotprobe 找不到 HELPER 锚点'); sys.exit(1)
            g = g.replace(a, helper + '\n' + a, 1)
            wr(gop, g); p('  ok   slotprobe helper -> gop.c')

        stub = os.path.join(SRC, 'efi-stub.c')
        s = rd(stub)
        if 'MINIS slotprobe' in s:
            p('  skip slotprobe (stub)')
        else:
            a_entry = ('\t\t\t     char *cmdline_ptr)\n{\n'.replace('\\t', '\t'))
            a_entry = (a_entry.replace('\\n', '\n').replace('\\t', '\t'))
            if a_entry not in s:
                p('!! slotprobe 入口锚点缺失'); sys.exit(1)
            s = s.replace(a_entry, a_entry + slot_print(1), 1)

            a2 = '\tif (status != EFI_SUCCESS)\n\t\treturn status;\n'
            i = s.find('\tstatus = check_platform_features();')
            if i < 0: p('!! 找不到 check_platform_features'); sys.exit(1)
            j = s.find(a2, i)
            if j < 0: p('!! 找不到 S2 锚点'); sys.exit(1)
            k = j + len(a2)
            s = s[:k] + slot_print(2) + s[k:]

            for tag, a in ((3, '\tdpy = setup_primary_display();\n'),
                           (4, '\tinstall_memreserve_table();\n')):
                if a not in s:
                    p('!! slotprobe 锚点缺失: %r' % a); sys.exit(1)
                s = s.replace(a, a + slot_print(tag), 1)

            a5 = '\tstatus = efi_boot_kernel(handle, image, image_addr, cmdline_ptr);\n'
            if a5 not in s:
                p('!! 找不到 efi_boot_kernel 调用'); sys.exit(1)
            s = s.replace(a5, slot_print(5) + a5, 1)
            wr(stub, s); p('  ok   slotprobe -> efi-stub.c')

        fdt = os.path.join(SRC, 'fdt.c')
        f = rd(fdt)
        if 'MINIS slotprobe' not in f:
            a = ('efi_status_t efi_boot_kernel(void *handle, efi_loaded_image_t *image,\n'
                 '\t\t\t     unsigned long kernel_addr, char *cmdline_ptr)\n{\n'
                 '\tunsigned long fdt_addr;\n'
                 '\tefi_status_t status;\n\n')
            if a not in f:
                p('!! slotprobe fdt.c 入口锚点缺失'); sys.exit(1)
            f = f.replace(a, a + slot_print(6), 1)
            a2 = ('\tunsigned long fdt_size = 0;\n\n')
            if f.count(a2) < 1:
                p('!! slotprobe fdt.c novamap 锚点缺失'); sys.exit(1)
            f = f.replace(a2, a2 + slot_print(7), 1)
            wr(fdt, f); p('  ok   slotprobe -> fdt.c')
        else:
            p('  skip slotprobe (fdt.c)')
        p('done (slotprobe)')
        return

    if os.environ.get('STUBMARK_MODE') == 'kmark':
        #
        # kmark：一次启动同时回答两个问题
        #   1) 全屏蓝 = 刚进 efi_boot_kernel；全屏绿 = 它返回了（说明卡在内核里）
        #      颜色完全不变 = GOP Blt 在这套固件上根本无效（之前的方块都不能当证据）
        #   2) head.S 第一句按物理地址直写白带 = 内核 head 真的开始执行了
        #
        stub = os.path.join(SRC, 'efi-stub.c')
        s = rd(stub)
        a5 = '\tstatus = efi_boot_kernel(handle, image, image_addr, cmdline_ptr);\n'
        if 'MINIS kmark' in s:
            p('  skip kmark (stub)')
        elif a5 not in s:
            p('!! kmark 锚点缺失（stub）'); sys.exit(1)
        else:
            s = s.replace(
                a5,
                '\t/* MINIS kmark: 全屏蓝 = 即将进入 efi_boot_kernel */\n'
                '\tminis_fill(0x000000ff);\n'
                + a5
                + '\t/* MINIS kmark: 全屏绿 = efi_boot_kernel 返回 */\n'
                  '\tminis_fill(0x0000ff00);\n',
                1)
            wr(stub, s)
            p('  ok   kmark: 全屏蓝/绿 卡点标记')

        head = 'arch/arm64/kernel/head.S'
        h = rd(head)
        if 'MINIS kmark' in h:
            p('  skip kmark (head.S)')
        elif 'SYM_CODE_START(primary_entry)\n' not in h:
            p('!! kmark 锚点缺失（head.S）'); sys.exit(1)
        else:
            h = h.replace('SYM_CODE_START(primary_entry)\n',
                          'SYM_CODE_START(primary_entry)\n' + KHEAD, 1)
            wr(head, h)
            p('  ok   kmark: head.S 入口直写帧缓冲白带')
        p('done (kmark)')
        return

    entry = os.path.join(SRC, 'efi-stub-entry.c')
    if os.environ.get('STUBMARK_MODE') == 'retstep':
        #
        # retstep：分步用返回码回答"efi_system_table 槽位何时被覆盖"。
        #   固件把 StartImage 返回值画成文字，所以返回码就是读数：
        #     Aborted       -> WRITE_ONCE 之后立刻读，槽位已经不对
        #     Device Error  -> handle_kernel_image 之后不对（重定位/分配过程中被踩）
        #     Unsupported   -> 进入 efi_stub_common 之前一直完好，问题在 stub 内部
        s = rd(entry)
        anchor = '\tWRITE_ONCE(efi_system_table, systab);\n'
        a_after_img = '\tkernel_image_offset = image_addr - (unsigned long)image->image_base;\n'
        a_call = '\tstatus = efi_stub_common(handle, image, image_addr, cmdline_ptr);\n'
        if 'MINIS retstep' in s:
            p('  skip retstep')
        elif anchor not in s or a_after_img not in s or a_call not in s:
            p('!! retstep 锚点缺失'); sys.exit(1)
        else:
            s = s.replace(
                anchor,
                anchor
                + '\t/* MINIS retstep 1: right after publish */\n'
                + '\tif (READ_ONCE(efi_system_table) != systab)\n'
                + '\t\treturn EFI_ABORTED;\n',
                1)
            s = s.replace(
                a_after_img,
                a_after_img
                + '\t/* MINIS retstep 2: after handle_kernel_image */\n'
                + '\tif (READ_ONCE(efi_system_table) != systab)\n'
                + '\t\treturn EFI_DEVICE_ERROR;\n'
                + '\t/* MINIS retstep 3: healthy before efi_stub_common */\n'
                + '\treturn EFI_UNSUPPORTED;\n',
                1)
            wr(entry, s)
            p('  ok   retstep: 分步返回码检查 efi_system_table 槽位')
        p('done (retstep)')
        return

    if os.environ.get('STUBMARK_MODE') == 'retstep2':
        #
        # retstep2：efi_stub_common 内部每个阶段后检查 efi_system_table 是否变脏，
        # 返回码（屏幕 KERNEL RETURNED 下的文字）定位被踩阶段：
        #   Aborted=check_platform_features  Load Error=setup_primary_display
        #   Invalid Parameter=efi_retrieve_eventlog  Unsupported=reset_attack_mitigation
        #   Device Error=efi_load_initrd  Out of Resources=efi_random_get_seed
        #   Access Denied=get_supported_rt_services  Not Found=install_memreserve_table
        #   全部通过 -> 正常进 efi_boot_kernel（若进程内被踩会像 k40 那样崩）
        stub_p = os.path.join(SRC, 'efi-stub.c')
        s = rd(stub_p)
        start = s.find('efi_status_t efi_stub_common(')
        if 'MINIS retstep2' in s:
            p('  skip retstep2')
        elif start < 0:
            p('!! retstep2 找不到 efi_stub_common'); sys.exit(1)
        else:
            end = s.find('\n}\n', start)
            body = s[start:end]
            decl = '\tefi_status_t status;\n'
            if decl not in body:
                p('!! retstep2 声明锚点缺失'); sys.exit(1)
            body = body.replace(
                decl,
                decl + '\t/* MINIS retstep2 */\n'
                '\tconst efi_system_table_t *minis_st0 = READ_ONCE(efi_system_table);\n',
                1)
            steps = [
                ('\tstatus = check_platform_features();\n\tif (status != EFI_SUCCESS)\n\t\treturn status;\n',
                 'EFI_ABORTED', 'platform'),
                ('\tdpy = setup_primary_display();\n', 'EFI_LOAD_ERROR', 'display'),
                ('\tefi_retrieve_eventlog();\n', 'EFI_INVALID_PARAMETER', 'eventlog'),
                ('\tefi_enable_reset_attack_mitigation();\n', 'EFI_UNSUPPORTED', 'resetmit'),
                ('\t\t\tNULL);\n', 'EFI_DEVICE_ERROR', 'initrd'),
                ('\tefi_random_get_seed();\n', 'EFI_OUT_OF_RESOURCES', 'seed'),
                ('\t\t\t EFI_RT_SUPPORTED_SET_VIRTUAL_ADDRESS_MAP);\n', 'EFI_ACCESS_DENIED', 'rtsvc'),
                ('\tinstall_memreserve_table();\n', 'EFI_NOT_FOUND', 'memres'),
            ]
            blklog = os.environ.get('STUBMARK_BLKLOG') == 'on'
            for i, (a, code, name) in enumerate(steps, 1):
                if a not in body:
                    p('!! retstep2 锚点缺失: %r' % a[:50]); sys.exit(1)
                tag = 'S%d %s' % (i, name)
                if blklog:
                    extra = (
                        '\tif (READ_ONCE(efi_system_table) != minis_st0) {\n'
                        '\t\tminis_log("%s BAD");\n' % tag
                        + '\t\tminis_log_flush();\n'
                        + '\t\treturn %s;\n' % code
                        + '\t}\n'
                        + '\tminis_log("%s ok");\n' % tag
                        + '\tminis_log_flush();\n')
                else:
                    extra = ('\tif (READ_ONCE(efi_system_table) != minis_st0)\n'
                             '\t\treturn %s;\n' % code)
                body = body.replace(a, a + '\t/* MINIS retstep2 */\n' + extra, 1)
            boot_call = '\tstatus = efi_boot_kernel(handle, image, image_addr, cmdline_ptr);\n'
            if blklog and boot_call in body:
                body = body.replace(
                    boot_call,
                    '\tminis_log("S9 all ok -> efi_boot_kernel");\n'
                    '\tminis_log_flush();\n' + boot_call,
                    1)
            s = s[:start] + body + s[end:]
            # 入口两侧也记日志（崩在 efi_stub_common 之前时也能看到走到哪）
            entry_p = os.path.join(SRC, 'efi-stub-entry.c')
            e = rd(entry_p)
            e_anchor = '\tWRITE_ONCE(efi_system_table, systab);\n'
            e_img = '\tkernel_image_offset = image_addr - (unsigned long)image->image_base;\n'
            if not blklog:
                p('  skip retstep2 (entry log off)')
            elif 'MINIS elog' in e:
                p('  skip retstep2 (entry)')
            elif e_anchor not in e or e_img not in e:
                p('!! retstep2 entry 锚点缺失'); sys.exit(1)
            else:
                e = e.replace(
                    e_anchor,
                    e_anchor
                    + '\t/* MINIS elog */\n'
                    + '\tminis_log("E0 pe_entry enter");\n\tminis_log_flush();\n',
                    1)
                e = e.replace(
                    e_img,
                    e_img
                    + '\t/* MINIS elog */\n'
                    + '\tminis_log("E1 handle_kernel_image ok");\n\tminis_log_flush();\n',
                    1)
                wr(entry_p, e)
                p('  ok   retstep2: entry 日志')
            wr(stub_p, s)
            p('  ok   retstep2: efi_stub_common 分阶段检查')
        p('done (retstep2)')
        return

    if os.environ.get('STUBMARK_MODE') == 'ret0':
        #
        # ret0：在 PE 入口先画 S0，然后立刻 return EFI_SUCCESS。
        # 目的是验证 "固件 StartImage 真的跳进了这个 PE 入口" —— 判据在 UniXNU 侧：
        # 屏幕上出现 KERNEL RETURNED + Success 就是被调用过；一直停在 HANDOFF 就是没进去。
        #
        s = rd(entry)
        anchor = '\tWRITE_ONCE(efi_system_table, systab);\n'
        if 'MINIS ret0' in s:
            p('  skip ret0')
        elif anchor not in s:
            p('!! ret0 锚点缺失'); sys.exit(1)
        else:
            s = s.replace(
                anchor,
                anchor
                + '\tminis_mark(0);\n'
                + '\t/* MINIS ret0: prove the PE entry runs, then hand back */\n'
                + '\treturn EFI_SUCCESS;\n',
                1)
            wr(entry, s)
            p('  ok   ret0: efi_pe_entry 画 S0 后立即 return EFI_SUCCESS')
        p('done (ret0)')
        return

    if os.environ.get('STUBMARK_MODE') == 'preboot':
        #
        # preboot：在 efi_boot_kernel（退出 Boot Services + 跳内核）之前返回 EFI_ABORTED。
        # 返回 Aborted 说明 stub 前半段全部通过，卡点在 efi_boot_kernel 或内核最早代码。
        #
        stub = os.path.join(SRC, 'efi-stub.c')
        s = rd(stub)
        a5 = '\tstatus = efi_boot_kernel(handle, image, image_addr, cmdline_ptr);\n'
        if 'MINIS preboot' in s:
            p('  skip preboot')
        elif a5 not in s:
            p('!! preboot 锚点缺失'); sys.exit(1)
        else:
            s = s.replace(a5, '\tminis_mark(3);\n\t/* MINIS preboot */\n\treturn EFI_ABORTED;\n' + a5, 1)
            wr(stub, s)
            p('  ok   preboot: efi_boot_kernel 之前 return EFI_ABORTED')
        p('done (preboot)')
        return

    ins(entry, '\tWRITE_ONCE(efi_system_table, systab);\n', '', 0)

    stub = os.path.join(SRC, 'efi-stub.c')
    ins(stub, '\t\t\t     char *cmdline_ptr)\n{\n', '', 1)
    # S2：check_platform_features 成功之后
    a2 = '\tif (status != EFI_SUCCESS)\n\t\treturn status;\n'
    s = rd(stub)
    if 'minis_mark(2)' not in s:
        i = s.find('\tstatus = check_platform_features();')
        if i < 0:
            p('!! 找不到 check_platform_features'); sys.exit(1)
        j = s.find(a2, i)
        if j < 0:
            p('!! 找不到 S2 锚点'); sys.exit(1)
        k = j + len(a2)
        s = s[:k] + '\tminis_mark(2);\n' + s[k:]
        wr(stub, s); p('  ok   efi-stub.c S2')

    ins(stub, '\tdpy = setup_primary_display();\n', '', 3)
    ins(stub, '\tinstall_memreserve_table();\n', '', 4)
    s = rd(stub)
    if 'minis_mark(5)' not in s:
        a5 = '\tstatus = efi_boot_kernel(handle, image, image_addr, cmdline_ptr);\n'
        if a5 not in s:
            p('!! 找不到 efi_boot_kernel 调用'); sys.exit(1)
        s = s.replace(a5, a5 + '\tminis_mark(5);\n', 1)
        wr(stub, s); p('  ok   efi-stub.c S5')

    p('done')


if __name__ == '__main__':
    main()
