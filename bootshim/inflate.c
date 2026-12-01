/* 极简 gzip/deflate 解码器 —— freestanding，无 libc 依赖。
 * 逐位读取（够用：35MB 内核在本机约数秒），支持 stored/fixed/dynamic。 */
#include "inflate.h"

typedef struct {
    const uint8_t *p;
    const uint8_t *end;
    uint32_t buf;
    int cnt;
} bs_t;

static int gb(bs_t *s)
{
    if (!s->cnt) {
        if (s->p >= s->end) return -1;
        s->buf = *s->p++;
        s->cnt = 8;
    }
    s->cnt--;
    {
        int b = (int)(s->buf & 1u);
        s->buf >>= 1;
        return b;
    }
}

static long gbits(bs_t *s, int n)
{
    long v = 0;
    for (int i = 0; i < n; i++) {
        int b = gb(s);
        if (b < 0) return -1;
        v |= (long)b << i;
    }
    return v;
}

typedef struct {
    uint16_t count[16];
    uint16_t sym[288];
} huff_t;

static int hbuild(huff_t *h, const uint8_t *lens, int n)
{
    for (int i = 0; i < 16; i++) h->count[i] = 0;
    for (int i = 0; i < n; i++) h->count[lens[i]]++;
    if (h->count[0] == n) return 0;
    int left = 1;
    for (int len = 1; len < 16; len++) {
        left <<= 1;
        left -= h->count[len];
        if (left < 0) return -1;
    }
    uint16_t offs[16];
    offs[1] = 0;
    for (int len = 1; len < 15; len++) offs[len + 1] = offs[len] + h->count[len];
    for (int i = 0; i < n; i++)
        if (lens[i]) h->sym[offs[lens[i]]++] = (uint16_t)i;
    return left;
}

static int hdecode(bs_t *s, const huff_t *h)
{
    int code = 0, first = 0, index = 0;
    for (int len = 1; len < 16; len++) {
        int b = gb(s);
        if (b < 0) return -1;
        code |= b;
        int count = h->count[len];
        if (code - count < first) return h->sym[index + (code - first)];
        index += count;
        first += count;
        first <<= 1;
        code <<= 1;
    }
    return -1;
}

static const uint16_t len_base[29] = {3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,
                                     35,43,51,59,67,83,99,115,131,163,195,227,258};
static const uint8_t len_extra[29] = {0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,
                                      3,3,3,3,4,4,4,4,5,5,5,5,0};
static const uint16_t dist_base[30] = {1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,
                                       257,385,513,769,1025,1537,2049,3073,4097,
                                       6145,8193,12289,16385,24577};
static const uint8_t dist_extra[30] = {0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,
                                       7,7,8,8,9,9,10,10,11,11,12,12,13,13};

static const uint8_t ordr[19] = {16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15};

long gunzip(void *dst, unsigned long cap, const void *src, unsigned long len,
            void (*kick)(void))
{
    const uint8_t *in = (const uint8_t *)src;
    if (len < 18) return -1;
    if (in[0] != 0x1f || in[1] != 0x8b) return -1;
    uint8_t flg = in[3];
    unsigned long pos = 10;
    if (flg & 4) { /* FEXTRA */
        if (pos + 2 > len) return -1;
        pos += 2 + (unsigned long)in[pos] + ((unsigned long)in[pos + 1] << 8);
    }
    if (flg & 8)  { while (pos < len && in[pos++]) {} }
    if (flg & 16) { while (pos < len && in[pos++]) {} }
    if (flg & 2)  pos += 2;
    if (pos + 8 > len) return -1;

    bs_t s;
    s.p = in + pos;
    s.end = in + len - 8;
    s.buf = 0; s.cnt = 0;

    uint8_t *out = (uint8_t *)dst;
    uint8_t *oend = out + cap;
    uint8_t *ostart = out;
    unsigned long lastk = 0;

    for (;;) {
        long bfinal = gbits(&s, 1);
        long btype = gbits(&s, 2);
        if (bfinal < 0 || btype < 0) return -1;

        if (btype == 0) {
            s.cnt = 0;
            if (s.p + 4 > s.end) return -1;
            unsigned n = (unsigned)s.p[0] | ((unsigned)s.p[1] << 8);
            s.p += 4;
            if ((unsigned long)(s.end - s.p) < n) return -1;
            if (out + n > oend) return -1;
            for (unsigned i = 0; i < n; i++) out[i] = s.p[i];
            out += n;
            s.p += n;
        } else if (btype == 1 || btype == 2) {
            huff_t lit, dist;
            if (btype == 1) {
                uint8_t l[288];
                for (int i = 0; i < 144; i++) l[i] = 8;
                for (int i = 144; i < 256; i++) l[i] = 9;
                for (int i = 256; i < 280; i++) l[i] = 7;
                for (int i = 280; i < 288; i++) l[i] = 8;
                if (hbuild(&lit, l, 288) < 0) return -1;
                for (int i = 0; i < 30; i++) l[i] = 5;
                if (hbuild(&dist, l, 30) < 0) return -1;
            } else {
                long nlen = gbits(&s, 5), ndist = gbits(&s, 5);
                long ncode = gbits(&s, 4);
                if (nlen < 0 || ndist < 0 || ncode < 0) return -1;
                int nlit = (int)nlen + 257, nd = (int)ndist + 1, nc = (int)ncode + 4;
                if (nlit > 286 || nd > 30) return -1;
                uint8_t cl[19];
                for (int i = 0; i < 19; i++) cl[i] = 0;
                for (int i = 0; i < nc; i++) {
                    long v = gbits(&s, 3);
                    if (v < 0) return -1;
                    cl[ordr[i]] = (uint8_t)v;
                }
                huff_t ch;
                if (hbuild(&ch, cl, 19) < 0) return -1;
                uint8_t lens[320];
                int i = 0;
                while (i < nlit + nd) {
                    int sym = hdecode(&s, &ch);
                    if (sym < 0) return -1;
                    if (sym < 16) {
                        lens[i++] = (uint8_t)sym;
                    } else {
                        int rep = 0, val = 0;
                        if (sym == 16) {
                            if (i == 0) return -1;
                            val = lens[i - 1];
                            long e = gbits(&s, 2);
                            if (e < 0) return -1;
                            rep = 3 + (int)e;
                        } else if (sym == 17) {
                            long e = gbits(&s, 3);
                            if (e < 0) return -1;
                            rep = 3 + (int)e;
                        } else {
                            long e = gbits(&s, 7);
                            if (e < 0) return -1;
                            rep = 11 + (int)e;
                        }
                        if (i + rep > nlit + nd) return -1;
                        while (rep--) lens[i++] = (uint8_t)val;
                    }
                }
                if (lens[256] == 0) return -1;
                if (hbuild(&lit, lens, nlit) < 0) return -1;
                if (hbuild(&dist, lens + nlit, nd) < 0) return -1;
            }

            for (;;) {
                int sym = hdecode(&s, &lit);
                if (sym < 0) return -1;
                if (sym < 256) {
                    if (out >= oend) return -1;
                    *out++ = (uint8_t)sym;
                } else if (sym == 256) {
                    break;
                } else {
                    sym -= 257;
                    if (sym >= 29) return -1;
                    long e = gbits(&s, len_extra[sym]);
                    if (e < 0) return -1;
                    unsigned l = len_base[sym] + (unsigned)e;
                    int ds = hdecode(&s, &dist);
                    if (ds < 0 || ds >= 30) return -1;
                    long de = gbits(&s, dist_extra[ds]);
                    if (de < 0) return -1;
                    unsigned d = dist_base[ds] + (unsigned)de;
                    if ((unsigned long)(out - ostart) < d) return -1;
                    if (out + l > oend) return -1;
                    uint8_t *q = out - d;
                    for (unsigned i = 0; i < l; i++) out[i] = q[i];
                    out += l;
                }
                if (kick && ((unsigned long)(out - ostart) >> 20) != lastk) {
                    lastk = (unsigned long)(out - ostart) >> 20;
                    kick();
                }
            }
        } else {
            return -1;
        }
        if (bfinal) break;
    }
    return (long)(out - ostart);
}
