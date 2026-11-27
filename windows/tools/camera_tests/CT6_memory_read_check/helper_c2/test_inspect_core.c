/* Host test for the read-only side of code_write_core.h (CW_READ_ONLY), against the
 * pinned burst15_c2_v1 line.
 *
 *   cc -O2 -Wall -Wextra -Werror -DCW_READ_ONLY -I. -I../helper test_inspect_core.c -o test_inspect_core
 *   ./test_inspect_core
 *
 * With CW_READ_ONLY the core has no write callback and no cw_run/cw_put at all, so
 * this file cannot write even if a check is wrong: the build has no write path. The
 * test checks that cw_inspect classifies a stock, a changed, a drifted and an
 * unreadable line, and that it only ever reads.
 */
#include <stdio.h>
#include <string.h>

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#define CW_READ_ONLY 1
#include "code_write_core.h"
#include "expected_code_burst15_c2_v1.h"

#define MEM_BASE 0x4a0300UL
#define MEM_LEN  256
#define SITE     (0x4a0340UL)

static int failures;

static void ok(int cond, const char *what)
{
    if (!cond) { printf("FAIL %s\n", what); failures++; }
    else printf("ok   %s\n", what);
}

struct fake {
    u8 mem[MEM_LEN];
    u64 base;
    int reads;
    int fail_read;
    int next_differs;       /* if nonzero, every read after the first changes a guard byte */
    int stray;
};

static int f_read(void *p, u64 addr, u8 out[CW_LINE])
{
    struct fake *f = p;
    f->reads++;
    if (f->fail_read) return 1;
    if (addr < f->base || addr + CW_LINE > f->base + MEM_LEN || (addr & 63)) { f->stray++; return 1; }
    memcpy(out, f->mem + (addr - f->base), CW_LINE);
    if (f->next_differs && f->reads > 1) out[10] ^= 0x5a;   /* a second read would fail the guard */
    return 0;
}

static void setup(struct fake *f)
{
    const struct cw_site *s = &code_sites[0];
    memset(f, 0, sizeof *f);
    f->base = MEM_BASE;
    memcpy(f->mem + (SITE & ~63UL) - f->base, s->line, CW_LINE);  /* the pinned stock line */
}

static void report_ignore(void *ctx, int kind, u32 i, int code) { (void)ctx; (void)kind; (void)i; (void)code; }

int main(void)
{
    const struct cw_site *s = &code_sites[0];
    struct fake f;
    struct cw_io io;
    int state[1];

    memset(&io, 0, sizeof io);
    io.read_line = f_read;

    /* stock */
    setup(&f); io.ctx = &f;
    ok(cw_inspect(&io, code_sites, 1, state, report_ignore, 0) == CW_INSPECTED, "a stock line is inspected");
    ok(state[0] == CW_ST_STOCK, "a stock line is classified stock");
    ok(f.reads == 1, "a stock inspect reads the line exactly once (guard and state share one sample)");
    ok(f.stray == 0, "every read was a 64-byte line inside the model");

    /* changed */
    setup(&f);
    memcpy(f.mem + (SITE & ~63UL) - f.base + s->line_off, s->changed, s->len);
    io.ctx = &f;
    ok(cw_inspect(&io, code_sites, 1, state, report_ignore, 0) == CW_INSPECTED, "a changed line is inspected");
    ok(state[0] == CW_ST_CHANGED, "a changed line is classified changed");

    /* drifted guard byte */
    setup(&f);
    f.mem[(SITE & ~63UL) - f.base + 10] ^= 0x5a;
    io.ctx = &f;
    ok(cw_inspect(&io, code_sites, 1, state, report_ignore, 0) == CW_REFUSED, "a drifted guard byte is refused");
    ok(f.reads == 1, "a drift is caught on the single read");

    /* foreign site bytes */
    setup(&f);
    f.mem[(SITE & ~63UL) - f.base + s->line_off] ^= 0xff;
    io.ctx = &f;
    ok(cw_inspect(&io, code_sites, 1, state, report_ignore, 0) == CW_INSPECTED, "a foreign site is still reported");
    ok(state[0] == CW_ST_OTHER, "a foreign site is classified other");

    /* split sample: a second read would return a different line; cw_inspect must not make one */
    setup(&f);
    f.next_differs = 1;                                  /* if read again, the guard bytes change */
    io.ctx = &f;
    ok(cw_inspect(&io, code_sites, 1, state, report_ignore, 0) == CW_INSPECTED, "a single sample is classified");
    ok(state[0] == CW_ST_STOCK, "the single sample is stock");
    ok(f.reads == 1, "no second sample is taken after the guard");

    /* read failure */
    setup(&f); f.fail_read = 1; io.ctx = &f;
    ok(cw_inspect(&io, code_sites, 1, state, report_ignore, 0) == CW_REFUSED, "a read failure is refused");

    /* malformed table */
    setup(&f); io.ctx = &f;
    {
        struct cw_site bad = code_sites[0];
        bad.line_off = 63;                                   /* a two-byte site would cross the line */
        ok(cw_inspect(&io, &bad, 1, state, report_ignore, 0) == CW_BAD_TABLE, "a crossing site is a bad table");
    }

    printf(failures ? "\n%d FAILED\n" : "\nALL PASS\n", failures);
    return failures ? 1 : 0;
}
