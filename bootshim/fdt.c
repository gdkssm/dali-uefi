#include "fdt.h"

static uint32_t be2u(const void *p)
{
    const uint8_t *b = p;
    return ((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | ((uint32_t)b[2] << 8) | b[3];
}
static void u2be(void *p, uint32_t v)
{
    uint8_t *b = p;
    b[0] = v >> 24; b[1] = v >> 16; b[2] = v >> 8; b[3] = v;
}
static void *memcpy_(void *d, const void *s, unsigned long n)
{
    uint8_t *a = d; const uint8_t *b = s;
    while (n--) *a++ = *b++;
    return d;
}
static int streq(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}

int fdt_ok(const void *fdt)
{
    return be2u(fdt) == FDT_MAGIC;
}

/* 遍历找节点，返回该节点 FDT_BEGIN_NODE 的偏移；失败 0 */
static uint32_t find_node(struct fdt_header *h, const char *path)
{
    uint8_t *base = (uint8_t *)h;
    uint32_t off = be2u(&h->off_dt_struct);
    uint32_t end = off + be2u(&h->size_dt_struct);
    int depth = 0;
    const char *want = path + 1; /* 跳过前导 / */
    uint32_t target = 0;
    int cursor_depth = 0;

    while (off < end) {
        uint32_t tag = be2u(base + off);
        if (tag == FDT_BEGIN_NODE) {
            const char *nm = (const char *)(base + off + 4);
            cursor_depth++;
            if (cursor_depth == 1 && streq(nm, want)) target = off;
            off += 4;
            while (base[off]) off++;
            off = (off + 4) & ~3u;
        } else if (tag == FDT_END_NODE) {
            cursor_depth--;
            off += 4;
            if (target && cursor_depth == 0) return target;
        } else if (tag == FDT_PROP) {
            off += 4;
            uint32_t len = be2u(base + off);
            off = (off + 8 + len + 3) & ~3u;
        } else if (tag == FDT_NOP) {
            off += 4;
        } else if (tag == FDT_END) {
            break;
        } else return 0;
    }
    return target;
}

/* 在节点内查找属性，返回属性 tag 偏移；0 未找到 */
static uint32_t find_prop(struct fdt_header *h, uint32_t node, const char *prop)
{
    uint8_t *base = (uint8_t *)h;
    uint32_t off = node + 4;
    while (base[off]) off++;
    off = (off + 4) & ~3u;
    while (off < be2u(&h->totalsize)) {
        uint32_t tag = be2u(base + off);
        if (tag == FDT_END_NODE || tag == FDT_END) return 0;
        if (tag == FDT_PROP) {
            uint32_t len = be2u(base + off + 4);
            uint32_t noff = be2u(base + off + 8);
            const char *nm = (const char *)(base + be2u(&h->off_dt_strings) + noff);
            if (streq(nm, prop)) return off;
            off = (off + 12 + len + 3) & ~3u;
        } else if (tag == FDT_NOP) off += 4;
        else return 0;
    }
    return 0;
}

/* 在字符串块末尾追加名字，返回新偏移（big-endian 值） */
static int add_string(struct fdt_header *h, const char *s, uint32_t *out)
{
    uint8_t *base = (uint8_t *)h;
    uint32_t total = be2u(&h->totalsize);
    uint32_t soff = be2u(&h->off_dt_strings);
    uint32_t ssz = be2u(&h->size_dt_strings);
    uint32_t n = 0;
    while (s[n]) n++;
    n++;
    if (total + n > total + 0x100000) return -1;
    if (soff + ssz != total) return -1; /* 仅在字符串块位于末尾时支持 */
    memcpy_(base + total, s, n);
    u2be(&h->size_dt_strings, ssz + n);
    u2be(&h->totalsize, total + n);
    *out = ssz;
    return 0;
}

int fdt_set_u32(void *fdtp, const char *path, const char *prop, uint32_t val)
{
    struct fdt_header *h = fdtp;
    uint8_t *base = fdtp;
    uint32_t node = find_node(h, path);
    if (!node) return -1;

    uint32_t p = find_prop(h, node, prop);
    if (p) {
        uint32_t len = be2u(base + p + 4);
        if (len == 4) { u2be(base + p + 12, val); return 0; }
        if (len == 8) { u2be(base + p + 12, 0); u2be(base + p + 16, val); return 0; }
        return -3;
    }

    uint32_t noff;
    if (add_string(h, prop, &noff)) return -4;
    base = fdtp; /* totalsize 变了，数据未动 */

    /* 插入点：node 内最后一个属性的末尾 */
    uint32_t off = node + 4;
    while (base[off]) off++;
    off = (off + 4) & ~3u;
    uint32_t ins = off;
    while (off < be2u(&h->totalsize)) {
        uint32_t tag = be2u(base + off);
        if (tag != FDT_PROP) break;
        uint32_t len = be2u(base + off + 4);
        off = (off + 12 + len + 3) & ~3u;
        ins = off;
    }

    uint32_t total = be2u(&h->totalsize);
    uint32_t need = 16; /* tag+len+nameoff+value(4) */
    memcpy_(base + ins + need, base + ins, total - ins);
    u2be(base + ins + 0, FDT_PROP);
    u2be(base + ins + 4, 4);
    u2be(base + ins + 8, noff);
    u2be(base + ins + 12, val);

    u2be(&h->totalsize, total + need);
    u2be(&h->size_dt_struct, be2u(&h->size_dt_struct) + need);
    uint32_t so = be2u(&h->off_dt_strings);
    if (so >= ins) u2be(&h->off_dt_strings, so + need);
    return 0;
}

static uint32_t str_len(const char *s) { uint32_t n = 0; while (s[n]) n++; return n; }

int fdt_set_str(void *fdtp, const char *path, const char *prop, const char *val)
{
    struct fdt_header *h = fdtp;
    uint8_t *base = fdtp;
    uint32_t node = find_node(h, path);
    if (!node) return -1;
    uint32_t p = find_prop(h, node, prop);
    uint32_t n = str_len(val) + 1;
    if (!p) {
        /* 只支持已存在的字符串属性 */
        return -2;
    }
    uint32_t len = be2u(base + p + 4);
    if (n > len) return -2;
    memcpy_(base + p + 12, val, n);
    for (uint32_t i = n; i < len; i++) base[p + 12 + i] = 0;
    return 0;
}
