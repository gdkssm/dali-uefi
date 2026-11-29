#ifndef FDT_H
#define FDT_H
#include <stdint.h>

#define FDT_MAGIC   0xd00dfeed
#define FDT_BEGIN_NODE 1
#define FDT_END_NODE   2
#define FDT_PROP       3
#define FDT_NOP        4
#define FDT_END        9

struct fdt_header {
    uint32_t magic, totalsize, off_dt_struct, off_dt_strings, off_mem_rsvmap;
    uint32_t version, last_comp_version, boot_cpuid_phys, size_dt_strings, size_dt_struct;
};

/* 在 path（如 "/chosen"）节点内设置 32 位属性；不存在则插入。
 * 返回 0 成功。fdt 缓冲区需有 ≥ 1MB 余量。 */
int fdt_set_u32(void *fdt, const char *path, const char *prop, uint32_t val);
/* 设置字符串属性（值长度不超过原有则原地改，否则拒绝返回 -2） */
int fdt_set_str(void *fdt, const char *path, const char *prop, const char *val);
int fdt_ok(const void *fdt);
#endif
