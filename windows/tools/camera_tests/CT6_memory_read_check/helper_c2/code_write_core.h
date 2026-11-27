/* code_write_core.h: the guarded 64-byte-line read/modify/write algorithm, freestanding.
 *
 * One site is a byte span inside one 64-byte line of the coprocessor's memory. The
 * whole line is the guard: the run refuses unless every byte outside the site still
 * holds the pinned stock line, and it re-reads the line immediately before each write.
 * The transfer is always exactly one 64-byte line; only the site's bytes are replaced.
 *
 * The caller supplies u8/u32/u64/i64, the site table (struct cw_site, as the generated
 * expected_code_*.h header defines it) and two callbacks. The core never calls the
 * camera, never prints, and uses no libc: the helper's callbacks do the transfer, the
 * helper's event callback prints, and a host test can do both against fake memory.
 *
 * This file is included, not linked. Everything is static.
 */
#ifndef CODE_WRITE_CORE_H
#define CODE_WRITE_CORE_H

#define CW_LINE 64
#define CW_SITE_MAX 16

/* A site and the stock line it lies in. The generated header fills these in. */
struct cw_site {
    u64 address;                 /* the site's coprocessor address */
    u32 len;                     /* 1..CW_SITE_MAX */
    u32 line_off;                /* address & 63 */
    u8 stock[CW_SITE_MAX];       /* what the site holds before an apply */
    u8 changed[CW_SITE_MAX];     /* what it holds after */
    u8 line[CW_LINE];            /* the whole stock line: the guard */
};

/* 0 = success, as sen_dma_transfer returns. */
struct cw_io {
    int (*read_line)(void *ctx, u64 line_addr, u8 out[CW_LINE]);
#ifndef CW_READ_ONLY
    int (*write_line)(void *ctx, u64 line_addr, const u8 in[CW_LINE]);
#endif
    void *ctx;
};

enum cw_verdict {
    CW_DONE,                     /* every site now holds the wanted bytes */
    CW_NOTHING,                  /* every site already held them; nothing written */
    CW_REFUSED,                  /* a read, guard or first pass failed; nothing written */
    CW_UNDONE,                   /* a later step failed; every site this run wrote was put back */
    CW_UNDO_INCOMPLETE,          /* a site this run wrote could not be put back */
    CW_BAD_TABLE,                /* a site is malformed; no transfer was made */
    CW_INSPECTED                 /* cw_inspect read and classified every site; nothing written */
};

/* What the event callback is told, in the order the helper's report prints it. */
enum cw_event {
    CW_EV_GUARD = 1,             /* i = site index, code = CW_G_* */
    CW_EV_GUARDS_OK,
    CW_EV_BAD_TABLE,             /* i = offending site */
    CW_EV_PASS1,                 /* i, code = CW_ST_* */
    CW_EV_NOTHING,
    CW_EV_PASS2,
    CW_EV_SITE2,                 /* i, code = CW_W_* */
    CW_EV_PASS3,                 /* i = a site that does not hold the wanted bytes */
    CW_EV_DONE,
    CW_EV_UNDO_START,
    CW_EV_UNDO                   /* i, code = CW_U_* */
};
enum { CW_G_OK = 0, CW_G_READFAIL = 1, CW_G_DRIFT = 2 };
enum { CW_ST_STOCK = 0, CW_ST_CHANGED = 1, CW_ST_OTHER = 2, CW_ST_READFAIL = 3 };
enum { CW_W_OK = 0, CW_W_READFAIL = 1, CW_W_STALE = 2, CW_W_WRITEFAIL = 3, CW_W_READBACK = 4 };
enum { CW_U_OK = 0, CW_U_FAIL = 1 };

typedef void (*cw_event_fn)(void *ctx, int kind, u32 i, int code);

static int cw_same(const u8 *a, const u8 *b, u32 n)
{
    for (u32 i = 0; i < n; i++) if (a[i] != b[i]) return 0;
    return 1;
}

static u64 cw_line_base(const struct cw_site *s) { return s->address & ~(u64)(CW_LINE - 1); }

/* Every byte of the line outside this site and every other site in the same line
 * still matches the stock line. (One site per line is the usual design; this also
 * allows several, so that one site's write cannot look like guard drift to another.) */
static int cw_guard_ok(const struct cw_site *s, const struct cw_site *sites, u32 n, const u8 *line)
{
    u64 base = cw_line_base(s);
    for (u32 i = 0; i < CW_LINE; i++) {
        int is_site = 0;
        for (u32 j = 0; j < n; j++)
            if (cw_line_base(&sites[j]) == base && i >= sites[j].line_off && i < sites[j].line_off + sites[j].len)
                is_site = 1;
        if (!is_site && line[i] != s->line[i]) return 0;
    }
    return 1;
}

/* What the site holds: stock, changed, something else, or the read failed. */
static int cw_state_line(const struct cw_site *s, const u8 *line)
{
    const u8 *p = line + s->line_off;
    if (cw_same(p, s->stock, s->len)) return CW_ST_STOCK;
    if (cw_same(p, s->changed, s->len)) return CW_ST_CHANGED;
    return CW_ST_OTHER;
}

#ifndef CW_READ_ONLY
static int cw_state(const struct cw_io *io, const struct cw_site *s, u8 line[CW_LINE])
{
    if (io->read_line(io->ctx, cw_line_base(s), line)) return CW_ST_READFAIL;
    return cw_state_line(s, line);
}
#endif

#ifdef CW_READ_ONLY
/* Read every site once and classify it from the same sample. There is deliberately
 * no second read: the guard and the classification must describe one observation,
 * or a change between two reads could pass the guard on one and report the other.
 * This function exists only in a read-only build, where there is no write callback
 * and no cw_run/cw_put at all. */
static enum cw_verdict cw_inspect(const struct cw_io *io, const struct cw_site *sites, u32 n,
                                  int *state, cw_event_fn ev, void *ctx)
{
    u8 line[CW_LINE];

    if (!io || !io->read_line || !sites || !n || !state) return CW_BAD_TABLE;
    for (u32 i = 0; i < n; i++) {
        const struct cw_site *s = &sites[i];
        if (!s->len || s->len > CW_SITE_MAX || s->line_off >= CW_LINE || s->line_off + s->len > CW_LINE
            || (s->address & (CW_LINE - 1)) != s->line_off) {
            if (ev) ev(ctx, CW_EV_BAD_TABLE, i, 0);
            return CW_BAD_TABLE;
        }
    }

    for (u32 i = 0; i < n; i++) {
        const struct cw_site *s = &sites[i];
        if (io->read_line(io->ctx, cw_line_base(s), line)) {
            if (ev) ev(ctx, CW_EV_GUARD, i, CW_G_READFAIL);
            return CW_REFUSED;
        }
        if (!cw_guard_ok(s, sites, n, line)) {
            if (ev) ev(ctx, CW_EV_GUARD, i, CW_G_DRIFT);
            return CW_REFUSED;
        }
        if (ev) ev(ctx, CW_EV_GUARD, i, CW_G_OK);
        state[i] = cw_state_line(s, line);
        if (ev) ev(ctx, CW_EV_PASS1, i, state[i]);
    }
    if (ev) ev(ctx, CW_EV_GUARDS_OK, 0, 0);
    return CW_INSPECTED;
}
#endif /* CW_READ_ONLY */

#ifndef CW_READ_ONLY
/* Read the line, require the guard, replace the site with `bytes`, write it back. 0 = written. */
static int cw_put(const struct cw_io *io, const struct cw_site *s, const struct cw_site *sites, u32 n,
                  const u8 *bytes, u8 line[CW_LINE])
{
    if (io->read_line(io->ctx, cw_line_base(s), line)) return 1;
    if (!cw_guard_ok(s, sites, n, line)) return 2;
    for (u32 i = 0; i < s->len; i++) line[s->line_off + i] = bytes[i];
    return io->write_line(io->ctx, cw_line_base(s), line) ? 3 : 0;
}

/* direction 0: apply, from the stock bytes to the changed bytes. 1: put the stock bytes back.
 * touched[] must have n bytes; it is cleared, then set for every site this run wrote. */
static enum cw_verdict cw_run(const struct cw_io *io, const struct cw_site *sites, u32 n,
                              int direction, u8 *touched, cw_event_fn ev, void *ctx)
{
    u8 line[CW_LINE];
    const int want = direction ? CW_ST_STOCK : CW_ST_CHANGED;   /* what a done site holds */
    const int have = direction ? CW_ST_CHANGED : CW_ST_STOCK;  /* what it holds before */
    u32 todo = 0;

    if (!io || !io->read_line || !io->write_line || !sites || !n || !touched) return CW_BAD_TABLE;
    for (u32 i = 0; i < n; i++) {
        const struct cw_site *s = &sites[i];
        if (!s->len || s->len > CW_SITE_MAX || s->line_off >= CW_LINE || s->line_off + s->len > CW_LINE
            || (s->address & (CW_LINE - 1)) != s->line_off) {
            if (ev) ev(ctx, CW_EV_BAD_TABLE, i, 0);
            return CW_BAD_TABLE;
        }
        if (touched) touched[i] = 0;
    }

    /* The guard: the whole stock line, outside the site, before anything is written. */
    for (u32 i = 0; i < n; i++) {
        const struct cw_site *s = &sites[i];
        if (io->read_line(io->ctx, cw_line_base(s), line)) {
            if (ev) ev(ctx, CW_EV_GUARD, i, CW_G_READFAIL);
            return CW_REFUSED;
        }
        if (!cw_guard_ok(s, sites, n, line)) {
            if (ev) ev(ctx, CW_EV_GUARD, i, CW_G_DRIFT);
            return CW_REFUSED;
        }
        if (ev) ev(ctx, CW_EV_GUARD, i, CW_G_OK);
    }
    if (ev) ev(ctx, CW_EV_GUARDS_OK, 0, 0);

    /* Pass 1: read every site; nothing is written unless all are in a known state. */
    for (u32 i = 0; i < n; i++) {
        int st = cw_state(io, &sites[i], line);
        if (ev) ev(ctx, CW_EV_PASS1, i, st);
        if (st == CW_ST_READFAIL || st == CW_ST_OTHER) return CW_REFUSED;
        if (st == have) todo++;
    }
    if (!todo) {
        if (ev) ev(ctx, CW_EV_NOTHING, 0, 0);
        return CW_NOTHING;
    }

    /* Pass 2: write, and read each site back. */
    if (ev) ev(ctx, CW_EV_PASS2, 0, 0);
    int failed = 0;
    for (u32 i = 0; i < n && !failed; i++) {
        const struct cw_site *s = &sites[i];
        const u8 *want_bytes = direction ? s->stock : s->changed;
        int st = cw_state(io, s, line);
        if (st == want) continue;                           /* was already there in pass 1 */
        if (st == CW_ST_READFAIL) { if (ev) ev(ctx, CW_EV_SITE2, i, CW_W_READFAIL); failed = 1; break; }
        if (st != have) { if (ev) ev(ctx, CW_EV_SITE2, i, CW_W_STALE); failed = 1; break; }
        if (touched) touched[i] = 1;                        /* from here on it counts as touched */
        int r = cw_put(io, s, sites, n, want_bytes, line);
        if (r) { if (ev) ev(ctx, CW_EV_SITE2, i, r == 2 ? CW_W_STALE : CW_W_WRITEFAIL); failed = 1; break; }
        if (cw_state(io, s, line) != want) { if (ev) ev(ctx, CW_EV_SITE2, i, CW_W_READBACK); failed = 1; break; }
        if (ev) ev(ctx, CW_EV_SITE2, i, CW_W_OK);
    }

    /* Pass 3: read every site once more. */
    if (!failed) {
        for (u32 i = 0; i < n; i++)
            if (cw_state(io, &sites[i], line) != want) { if (ev) ev(ctx, CW_EV_PASS3, i, 0); failed = 1; }
    }
    if (!failed) { if (ev) ev(ctx, CW_EV_DONE, 0, 0); return CW_DONE; }

    /* Undo: every site this run touched gets its earlier bytes back. */
    if (ev) ev(ctx, CW_EV_UNDO_START, 0, 0);
    int left = 0;
    for (u32 i = 0; i < n; i++) {
        if (touched && !touched[i]) continue;
        const struct cw_site *s = &sites[i];
        const u8 *back = direction ? s->changed : s->stock;
        int ok;
        if (cw_state(io, s, line) == have) ok = 1;        /* a write that never landed needs no undo */
        else ok = cw_put(io, s, sites, n, back, line) == 0 && cw_state(io, s, line) == have;
        if (ev) ev(ctx, CW_EV_UNDO, i, ok ? CW_U_OK : CW_U_FAIL);
        if (!ok) left++;
    }
    return left ? CW_UNDO_INCOMPLETE : CW_UNDONE;
}
#endif /* !CW_READ_ONLY */

#endif
