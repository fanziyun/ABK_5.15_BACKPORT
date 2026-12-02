#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from batch83_core_xr_zram import _MEMCG, _SLOTS
from batch84_core_xr_mctrl import _ACCESSORS, _WRAPPERS
import batch84_core_xr_mctrl as mctrl
from abk_backport_engine import GraftContext

SHIM = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdbool.h>

typedef uint64_t u64;
typedef _Atomic unsigned int atomic_t;
#define ATOMIC_INIT(v) (v)
#define atomic_read(p) atomic_load(p)
#define atomic_set(p, v) atomic_store(p, v)
#define atomic_fetch_andnot(mask, p) atomic_fetch_and(p, ~(mask))
struct cgroup_subsys_state { unsigned long serial_nr; };
typedef int spinlock_t;
#define spin_lock_irqsave(lock, flags) ((void)(lock), (void)(flags))
#define spin_unlock_irqrestore(lock, flags) ((void)(lock), (void)(flags))
#define rcu_read_lock() ((void)0)
#define rcu_read_unlock() ((void)0)
struct sailboat_xr_stats {
    spinlock_t lock;
    u64 ram_pages, wb_pages, faults, daemon_faults, same_pages;
    u64 level, max, score, comp_ratio, wb_ratio;
    char name[64];
};
static struct sailboat_xr_stats daemon_stats;
static int sailboat_xr_css_stats;
static void *xa_load(void *xa, unsigned long serial)
{
    (void)xa; (void)serial;
    return &daemon_stats;
}
static struct sailboat_xr_stats *sailboat_xr_stats_get(struct cgroup_subsys_state *css)
{
    (void)css;
    return &daemon_stats;
}
static void sailboat_xr_stats_put(struct sailboat_xr_stats *stats)
{
    (void)stats;
}
struct cftype { int private; };
struct mem_cgroup { struct cgroup_subsys_state css; };
struct kernfs_open_file { struct cgroup_subsys_state *css; };
static struct cgroup_subsys_state *of_css(struct kernfs_open_file *of)
{
    return of->css;
}
static char *strim(char *s)
{
    char *end;
    while (isspace((unsigned char)*s)) ++s;
    end = s + strlen(s);
    while (end > s && isspace((unsigned char)end[-1])) --end;
    *end = 0;
    return s;
}
static int strscpy(char *dst, const char *src, size_t size)
{
    size_t len = strlen(src);
    if (len >= size) return -1;
    memcpy(dst, src, len + 1);
    return 0;
}
enum { NR_ACTIVE_ANON, NR_INACTIVE_ANON, NR_ACTIVE_FILE, NR_INACTIVE_FILE,
       WORKINGSET_REFAULT_FILE };
struct seq_file { char text[512]; size_t len; };
static unsigned long pages[WORKINGSET_REFAULT_FILE + 1];
static u64 xr_ram, xr_wb, xr_faults;
static struct mem_cgroup *mem_cgroup_from_css(struct cgroup_subsys_state *css)
{
    return (struct mem_cgroup *)css;
}
static void mem_cgroup_flush_stats_ratelimited(void) {}
static unsigned long memcg_page_state(struct mem_cgroup *memcg, int item)
{
    return (void)memcg, pages[item];
}
static struct mem_cgroup root_memcg;
static struct cgroup_subsys_state *seq_css(struct seq_file *m)
{
    (void)m;
    return &root_memcg.css;
}
static void sailboat_xr_stats_snapshot(struct cgroup_subsys_state *css,
                                       u64 *ram, u64 *wb, u64 *faults)
{
    *ram = xr_ram; *wb = xr_wb; *faults = xr_faults;
}
static int seq_printf(struct seq_file *m, const char *fmt, ...)
{
    va_list ap;
    int ret;
    va_start(ap, fmt);
    ret = vsnprintf(m->text + m->len, sizeof(m->text) - m->len, fmt, ap);
    va_end(ap);
    if (ret < 0 || (size_t)ret >= sizeof(m->text) - m->len) return -EINVAL;
    m->len += ret;
    return ret;
}

static char *skip_spaces(char *s)
{
    while (isspace((unsigned char)*s)) ++s;
    return s;
}

static int kstrtouint(const char *s, unsigned int base, unsigned int *out)
{
    char *end;
    unsigned long value;

    if (*s == '+') ++s;
    if (!isdigit((unsigned char)*s)) return -EINVAL;
    errno = 0;
    value = strtoul(s, &end, base);
    if (errno || *end || value > UINT_MAX) return -EINVAL;
    *out = value;
    return 0;
}
'''

TEST = r'''
int main(void)
{
    unsigned int vals[3];
    char valid[] = "\t 1  256\t4\r\n";
    char zero[] = "0 0";
    char missing[] = "1";
    char extra[] = "1 256 4 extra";
    char negative[] = "-1 2";
    char wrapped[] = "4294967297 1";
    char empty[] = " \n";
    char malformed[] = "1 2.5 3";
    struct seq_file out;

    assert(!sailboat_xr_parse(valid, vals, 3));
    assert(vals[0] == 1 && vals[1] == 256 && vals[2] == 4);
    assert(!sailboat_xr_parse(zero, vals, 2));
    assert(vals[0] == 0 && vals[1] == 0);
    assert(sailboat_xr_parse(missing, vals, 2) == -EINVAL);
    assert(sailboat_xr_parse(extra, vals, 3) == -EINVAL);
    assert(sailboat_xr_parse(negative, vals, 2) == -EINVAL);
    assert(sailboat_xr_parse(wrapped, vals, 2) == -EINVAL);
    assert(sailboat_xr_parse(empty, vals, 2) == -EINVAL);
    assert(sailboat_xr_parse(malformed, vals, 3) == -EINVAL);

    assert(!sailboat_xr_stop_write(NULL, NULL, 0));
    assert(!sailboat_xr_take_stop(false));
    assert(!sailboat_xr_stop_write(NULL, NULL, 1));
    assert(sailboat_xr_take_stop(true) == false);
    assert(sailboat_xr_take_stop(false) == true);
    assert(sailboat_xr_take_stop(false) == false);
    assert(!sailboat_xr_stop_write(NULL, NULL, 2));
    assert(sailboat_xr_take_stop(false) == false);
    assert(sailboat_xr_take_stop(true) == true);
    assert(!sailboat_xr_stop_write(NULL, NULL, 3));
    assert(sailboat_xr_take_stop(false) == true);
    assert(sailboat_xr_take_stop(true) == true);
    assert(sailboat_xr_stop_write(NULL, NULL, 4) == -EINVAL);
    assert(sailboat_xr_stop_write(NULL, NULL, UINT64_MAX) == -EINVAL);
    assert(sailboat_xr_stop_read(NULL, NULL) == 0);
    assert(!sailboat_xr_stop_write(NULL, NULL, 1));
    assert(!sailboat_xr_stop_write(NULL, NULL, 3));
    assert(sailboat_xr_take_stop(false) == true);
    assert(sailboat_xr_take_stop(false) == false);
    assert(sailboat_xr_stop_write(NULL, NULL, 0) == 0);
    assert(sailboat_xr_take_stop(true) == false);
    assert(sailboat_xr_stop_read(NULL, NULL) == 0);

    pages[NR_ACTIVE_ANON] = 11;
    pages[NR_INACTIVE_ANON] = 13;
    pages[NR_ACTIVE_FILE] = 17;
    pages[NR_INACTIVE_FILE] = 19;
    pages[WORKINGSET_REFAULT_FILE] = 23;
    xr_ram = 29; xr_wb = 31; xr_faults = 37;
    memset(&out, 0, sizeof(out));
    assert(!sailboat_xr_mctrl_show(&out, NULL));
    assert(!strcmp(out.text,
        "nr_anon: 24\nnr_file: 36\nfile_refault: 23\n"
        "comp_pages: 29\ncomp_fault: 37\nwb_pages: 31\n"));

    memset(&daemon_stats, 0, sizeof(daemon_stats));
    struct cftype policy = { .private = 5 };
    assert(!sailboat_xr_policy_write(&root_memcg.css, &policy, 3));
    assert(sailboat_xr_policy_read(&root_memcg.css, &policy) == 3);
    policy.private = 6;
    assert(!sailboat_xr_policy_write(&root_memcg.css, &policy, 4096));
    assert(sailboat_xr_policy_read(&root_memcg.css, &policy) == 4096);
    policy.private = 7;
    assert(!sailboat_xr_policy_write(&root_memcg.css, &policy, 77));
    assert(sailboat_xr_policy_read(&root_memcg.css, &policy) == 77);
    policy.private = 8;
    assert(!sailboat_xr_policy_write(&root_memcg.css, &policy, 88));
    assert(sailboat_xr_policy_read(&root_memcg.css, &policy) == 88);
    policy.private = 9;
    assert(!sailboat_xr_policy_write(&root_memcg.css, &policy, 99));
    assert(sailboat_xr_policy_read(&root_memcg.css, &policy) == 99);

    struct kernfs_open_file of = { .css = &root_memcg.css };
    char name[] = "com.example.app\n";
    assert(sailboat_xr_name_write(&of, name, sizeof(name) - 1, 0) == sizeof(name) - 1);
    memset(&out, 0, sizeof(out));
    assert(!sailboat_xr_name_show(&out, NULL));
    assert(!strcmp(out.text, "com.example.app\n"));

    memset(&daemon_stats, 0, sizeof(daemon_stats));
    assert(!sailboat_xr_daemon_gate(&root_memcg.css, 0));
    daemon_stats.ram_pages = 127;
    assert(!sailboat_xr_daemon_gate(&root_memcg.css, 128));
    daemon_stats.ram_pages = 227;
    daemon_stats.same_pages = 100;
    assert(!sailboat_xr_daemon_gate(&root_memcg.css, 128));
    daemon_stats.same_pages = 0;
    assert(sailboat_xr_daemon_gate(&root_memcg.css, 128));
    daemon_stats.faults = 1;
    assert(!sailboat_xr_daemon_gate(&root_memcg.css, 128));
    assert(daemon_stats.daemon_faults == 1);
    assert(sailboat_xr_daemon_gate(&root_memcg.css, 128));
    puts("XR memcg tuple, stop bitmap, UMMS stats and daemon gate OK");
}
'''


def main():
    with tempfile.TemporaryDirectory(prefix="xr-mctrl-steps-") as tmp:
        root = Path(tmp)
        files = {
            "drivers/block/zram/zram_drv.c": mctrl._STATS_ANCHOR + mctrl._ACCESSOR_ANCHOR,
            "mm/memcontrol.c": (mctrl._DECL_ANCHOR + mctrl._WRAPPER_ANCHOR +
                                mctrl._CFTYPES_ANCHOR),
            "defconfig": "CONFIG_ZRAM_XR_GROUP=y\n",
        }
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        ctx = GraftContext(root, "226", "android13-5.15",
                           defconfig=str(root / "defconfig"))
        status, detail = mctrl._apply(ctx)
        assert status == "applied", (status, detail)
        applied = {rel: (root / rel).read_bytes() for rel in files}
        status, detail = mctrl._apply(ctx)
        assert status == "already_present", (status, detail)
        assert all((root / rel).read_bytes() == blob
                   for rel, blob in applied.items())

    start = _MEMCG.index("static int sailboat_xr_parse(")
    end = _MEMCG.index("static ssize_t sailboat_xr_reclaim(", start)
    cc = shlex.split(os.environ.get("CC", "clang"))
    stop_start = _MEMCG.index("static u64 sailboat_xr_stop_read(")
    show_start = _MEMCG.index("static int sailboat_xr_mctrl_show(")
    show_end = _MEMCG.index("/* sailboat_xr_zram:", show_start)
    mask_start = _MEMCG.index("static atomic_t sailboat_xr_stop_mask")
    gate_start = _SLOTS.index("bool sailboat_xr_daemon_gate(struct cgroup_subsys_state *css,")
    gate_end = _SLOTS.index("/* sailboat_xr_zram: the slot lock", gate_start)
    payload = (SHIM + _MEMCG[mask_start:show_start] + _MEMCG[show_start:show_end]
               + _ACCESSORS + _SLOTS[gate_start:gate_end]
               + _MEMCG[start:end] + _WRAPPERS + TEST)
    with tempfile.TemporaryDirectory(prefix="xr-zram-policy-") as tmp:
        prog = str(Path(tmp) / "xr-zram-test")
        subprocess.run([*cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter",
                        "-fsanitize=address,undefined", "-x", "c", "-", "-o", prog],
                       check=True, text=True, input=payload)
        subprocess.run([prog], check=True)


if __name__ == "__main__":
    main()
