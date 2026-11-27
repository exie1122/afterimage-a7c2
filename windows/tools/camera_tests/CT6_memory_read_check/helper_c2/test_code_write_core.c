/* Host test for code_write_core.h against the pinned burst15_c2_v1 line.
 *
 *   cc -O2 -Wall -Wextra -Werror -I. -I../helper test_code_write_core.c -o test_code_write_core
 *   ./test_code_write_core
 *
 * Fake memory stands in for the coprocessor line; the test checks that the
 * algorithm changes exactly the two site bytes, refuses on any drift, puts
 * everything back on a later failure, and never transfers anything but the
 * whole 64-byte line it was given.
 */
#include <stdio.h>
#include <string.h>

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;
typedef long i64;

#include "code_write_core.h"
#include "expected_code_burst15_c2_v1.h"

#define MEM_BASE 0x4a0300UL
#define MEM_LEN  256
#define LINE     (0x4a0340UL)
#define SITE     (0x4a0340UL)
#define SITE_OFF 0u

static int failures;

static void ok(int cond, const char *what)
{
    if (!cond) { printf("FAIL %s\n", what); failures++; }
    else printf("ok   %s\n", what);
}

struct fake {
    u8 mem[MEM_LEN];
    u64 base;
    int reads, writes;
    int fail_read;          /* nonzero: every read fails */
    int fail_write;         /* nonzero: every write fails */
    int drop_write;         /* nonzero: write returns 0 but changes nothing */
    u64 drop_at;            /* if nonzero, only writes to this line are dropped */
    int stray;              /* transfers not on a 64-byte line inside mem */
    u64 last_write;
};

static int f_read(void *p, u64 addr, u8 out[CW_LINE])
{
    struct fake *f = p;
    f->reads++;
    if (f->fail_read) return 1;
    if (addr < f->base || addr + CW_LINE > f->base + MEM_LEN || (addr & 63)) { f->stray++; return 1; }
    memcpy(out, f->mem + (addr - f->base), CW_LINE);
    return 0;
}

static int f_write(void *p, u64 addr, const u8 in[CW_LINE])
{
    struct fake *f = p;
    f->writes++;
    f->last_write = addr;
    if (f->fail_write) return 1;
    if (addr < f->base || addr + CW_LINE > f->base + MEM_LEN || (addr & 63)) { f->stray++; return 1; }
    if (f->drop_write) return 0;
    if (f->drop_at && addr == f->drop_at) return 0;
    memcpy(f->mem + (addr - f->base), in, CW_LINE);
    return 0;
}

static void fake_init(struct fake *f)
{
    memset(f, 0, sizeof *f);
    f->base = MEM_BASE;
    memcpy(f->mem + (LINE - MEM_BASE), code_sites[0].line, CW_LINE);
}

static struct cw_io io_of(struct fake *f)
{
    struct cw_io io = { f_read, f_write, f };
    return io;
}

static int site_is(const struct fake *f, const u8 *bytes)
{
    return memcmp(f->mem + (SITE - MEM_BASE), bytes, 2) == 0;
}

/* the whole line, with only the site changed */
static int only_site_changed(const struct fake *f, const u8 *bytes)
{
    for (u32 i = 0; i < CW_LINE; i++) {
        u8 want = (i < SITE_OFF + 2) ? bytes[i - SITE_OFF] : code_sites[0].line[i];
        if (f->mem[(LINE - MEM_BASE) + i] != want) return 0;
    }
    return 1;
}

static void test_apply(void)
{
    struct fake f; fake_init(&f);
    struct cw_io io = io_of(&f);
    u8 touched[1];
    enum cw_verdict v = cw_run(&io, code_sites, 1, 0, touched, 0, 0);
    ok(v == CW_DONE, "apply on stock: DONE");
    ok(f.writes == 1, "apply on stock: one write");
    ok(touched[0] == 1, "apply on stock: site counted as touched");
    ok(site_is(&f, code_sites[0].changed), "apply on stock: site holds 0f21");
    ok(only_site_changed(&f, code_sites[0].changed), "apply on stock: only the two site bytes changed");
    ok(f.stray == 0 && f.last_write == LINE, "apply on stock: the write was the 64-byte line");
}

static void test_apply_again(void)
{
    struct fake f; fake_init(&f);
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_DONE, "apply once: DONE");
    int w = f.writes;
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_NOTHING, "apply again: NOTHING TO DO");
    ok(f.writes == w, "apply again: no write");
    ok(touched[0] == 0, "apply again: nothing touched");
}

static void test_undo(void)
{
    struct fake f; fake_init(&f);
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_DONE, "undo: apply first");
    ok(cw_run(&io, code_sites, 1, 1, touched, 0, 0) == CW_DONE, "undo: put back: DONE");
    ok(site_is(&f, code_sites[0].stock), "undo: site holds 0978 again");
    ok(memcmp(f.mem + (LINE - MEM_BASE), code_sites[0].line, CW_LINE) == 0, "undo: line is byte-for-byte stock");
}

static void test_undo_on_stock(void)
{
    struct fake f; fake_init(&f);
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 1, touched, 0, 0) == CW_NOTHING, "undo on stock: NOTHING TO DO");
    ok(f.writes == 0, "undo on stock: no write");
}

static void test_guard_drift(void)
{
    struct fake f; fake_init(&f);
    f.mem[(LINE - MEM_BASE) + 10] ^= 0xff;
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_REFUSED, "guard drift: REFUSED");
    ok(f.writes == 0, "guard drift: no write");
    ok(f.mem[(LINE - MEM_BASE) + 10] == (u8)(code_sites[0].line[10] ^ 0xff), "guard drift: memory untouched");
}

static void test_foreign_site(void)
{
    struct fake f; fake_init(&f);
    f.mem[SITE - MEM_BASE] = 0xaa;
    f.mem[SITE - MEM_BASE + 1] = 0xbb;
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_REFUSED, "foreign site bytes: REFUSED");
    ok(f.writes == 0, "foreign site bytes: no write");
}

static void test_read_fail(void)
{
    struct fake f; fake_init(&f);
    f.fail_read = 1;
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_REFUSED, "read failure: REFUSED");
    ok(f.writes == 0, "read failure: no write");
}

static void test_write_fail(void)
{
    struct fake f; fake_init(&f);
    f.fail_write = 1;
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_UNDONE, "write failure: UNDONE");
    ok(memcmp(f.mem + (LINE - MEM_BASE), code_sites[0].line, CW_LINE) == 0, "write failure: line still stock");
}

static void test_dropped_write(void)
{
    struct fake f; fake_init(&f);
    f.drop_write = 1;                       /* returns success but nothing lands */
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ok(cw_run(&io, code_sites, 1, 0, touched, 0, 0) == CW_UNDONE, "dropped write: read-back catches it, UNDONE");
    ok(memcmp(f.mem + (LINE - MEM_BASE), code_sites[0].line, CW_LINE) == 0, "dropped write: line still stock");
}

static void test_bad_table(void)
{
    struct fake f; fake_init(&f);
    struct cw_io io = io_of(&f);
    struct cw_site bad = code_sites[0];
    u8 touched[1];

    bad.line_off = 63;                      /* 2 bytes would cross the line */
    ok(cw_run(&io, &bad, 1, 0, touched, 0, 0) == CW_BAD_TABLE, "site crossing its line: BAD TABLE");
    bad = code_sites[0];
    bad.line_off = 1;                       /* does not match address & 63 */
    ok(cw_run(&io, &bad, 1, 0, touched, 0, 0) == CW_BAD_TABLE, "line_off not address & 63: BAD TABLE");
    bad = code_sites[0];
    bad.len = 0;
    ok(cw_run(&io, &bad, 1, 0, touched, 0, 0) == CW_BAD_TABLE, "empty site: BAD TABLE");
    ok(f.reads == 0 && f.writes == 0, "bad table: no transfer");
}

static void test_two_sites(void)
{
    struct fake f; fake_init(&f);
    memcpy(f.mem + (LINE + 64 - MEM_BASE), code_sites[0].line, CW_LINE);
    struct cw_io io = io_of(&f);
    u8 touched[2];
    /* a second site in the next line, built from the same table */
    struct cw_site two[2];
    two[0] = code_sites[0];
    two[1] = code_sites[0];
    two[1].address = LINE + 64;
    two[1].line_off = 0;

    ok(cw_run(&io, two, 2, 0, touched, 0, 0) == CW_DONE, "two sites: DONE");
    ok(touched[0] == 1 && touched[1] == 1, "two sites: both touched");
    ok(memcmp(f.mem + (LINE + 64 - MEM_BASE), code_sites[0].changed, 2) == 0, "two sites: second site changed");

    /* the same two sites, but the second line's guard is wrong: nothing is written */
    fake_init(&f);
    memcpy(f.mem + (LINE + 64 - MEM_BASE), code_sites[0].line, CW_LINE);
    f.mem[(LINE + 64 - MEM_BASE) + 0x22] ^= 0x01;
    io = io_of(&f);
    ok(cw_run(&io, two, 2, 0, touched, 0, 0) == CW_REFUSED, "two sites, guard drift: REFUSED before any write");
    ok(memcmp(f.mem + (LINE - MEM_BASE), code_sites[0].line, CW_LINE) == 0, "two sites, guard drift: first line still stock");
    ok(f.writes == 0, "two sites, guard drift: no write");

    /* a failure in pass 2 after the first site was written puts the first site back */
    fake_init(&f);
    memcpy(f.mem + (LINE + 64 - MEM_BASE), code_sites[0].line, CW_LINE);
    io = io_of(&f);
    f.drop_at = LINE + 64;                    /* the second site's write does not land */
    ok(cw_run(&io, two, 2, 0, touched, 0, 0) == CW_UNDONE, "second site's write lost: UNDONE");
    ok(memcmp(f.mem + (LINE - MEM_BASE), code_sites[0].line, CW_LINE) == 0, "second site's write lost: first site put back");
}

static int ev_kinds[64];
static int ev_n;

static void record(void *p, int kind, u32 i, int code)
{
    (void)p; (void)i; (void)code;
    if (ev_n < 64) ev_kinds[ev_n++] = kind;
}

static void test_events(void)
{
    struct fake f; fake_init(&f);
    struct cw_io io = io_of(&f);
    u8 touched[1];
    ev_n = 0;
    ok(cw_run(&io, code_sites, 1, 0, touched, record, 0) == CW_DONE, "event callback: same result");
    ok(ev_n >= 4 && ev_kinds[0] == CW_EV_GUARD && ev_kinds[1] == CW_EV_GUARDS_OK
       && ev_kinds[2] == CW_EV_PASS1 && ev_kinds[ev_n - 1] == CW_EV_DONE,
       "event callback: guard, guards ok, pass 1, ..., done");
}

int main(void)
{
    test_apply();
    test_apply_again();
    test_undo();
    test_undo_on_stock();
    test_guard_drift();
    test_foreign_site();
    test_read_fail();
    test_write_fail();
    test_dropped_write();
    test_bad_table();
    test_two_sites();
    test_events();
    if (failures) { printf("\n%d FAILED\n", failures); return 1; }
    printf("\nALL PASS\n");
    return 0;
}
