#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from batch84_core_xr_memcg_move import _REASSIGN

SHIM = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef uint64_t u64;
typedef unsigned int u32;
typedef int spinlock_t;
#define spin_lock_irqsave(lock, flags) ((void)(lock), (void)(flags))
#define spin_unlock_irqrestore(lock, flags) ((void)(lock), (void)(flags))
#define GFP_ATOMIC 0
#define __GFP_NOWARN 0
#define ZRAM_WB 1
#define ZRAM_SAME 2
#define PAGE_SIZE 4096
#define zram_slot_lock(zram, index) ((void)(zram), (void)(index))
#define zram_slot_unlock(zram, index) ((void)(zram), (void)(index))

struct list_head { struct list_head *next, *prev; };
#define INIT_LIST_HEAD(h) do { (h)->next = (h); (h)->prev = (h); } while (0)
static void list_add_tail(struct list_head *n, struct list_head *h)
{
    n->next = h; n->prev = h->prev; h->prev->next = n; h->prev = n;
}
static void list_del(struct list_head *n)
{
    n->prev->next = n->next; n->next->prev = n->prev;
}
struct xarray { void *slots[32]; };
static void *xa_load(struct xarray *xa, unsigned long index) { return xa->slots[index]; }
static void *xa_store(struct xarray *xa, unsigned long index, void *p, int gfp)
{
    (void)gfp; xa->slots[index] = p; return NULL;
}
static void *xa_erase(struct xarray *xa, unsigned long index)
{
    void *p = xa->slots[index]; xa->slots[index] = NULL; return p;
}
static int xa_err(void *p) { (void)p; return 0; }
static void *kzalloc(size_t size, int gfp) { (void)gfp; return calloc(1, size); }
static void kfree(void *p) { free(p); }

struct cgroup_subsys_state { unsigned long serial_nr; };
struct sailboat_xr_stats {
    int refs;
    u64 ram_pages, wb_pages, same_pages;
};
struct sailboat_xr_group {
    unsigned long serial;
    struct list_head slots[2];
    unsigned int count[2], same;
    struct sailboat_xr_stats *stats;
};
struct sailboat_xr_slot {
    struct list_head link;
    struct sailboat_xr_group *group;
    u64 generation;
};
struct zram {
    struct sailboat_xr_slot *sailboat_xr_slots;
    spinlock_t sailboat_xr_lock;
    struct xarray sailboat_xr_groups;
    unsigned long disksize;
    unsigned char flags[1];
};
static struct sailboat_xr_stats stats_a, stats_b, stats_c;
static struct cgroup_subsys_state css_b = { .serial_nr = 20 };
static struct cgroup_subsys_state css_c = { .serial_nr = 30 };
static struct sailboat_xr_stats *sailboat_xr_stats_get(struct cgroup_subsys_state *css)
{
    if (css == &css_b) { stats_b.refs++; return &stats_b; }
    if (css == &css_c) { stats_c.refs++; return &stats_c; }
    stats_a.refs++;
    return &stats_a;
}
static void sailboat_xr_stats_put(struct sailboat_xr_stats *stats) { stats->refs--; }
static void sailboat_xr_stat_same(struct sailboat_xr_stats *stats, int delta)
{
    stats->same_pages += delta;
}
static void sailboat_xr_stat_delta(struct sailboat_xr_stats *stats, int ram, int wb,
                                   bool fault)
{
    (void)fault; stats->ram_pages += ram; stats->wb_pages += wb;
}
static int zram_test_flag(struct zram *zram, u32 index, int flag)
{
    return zram->flags[index] & flag;
}
'''

TEST = r'''
int main(void)
{
    struct zram zram = {0};
    struct sailboat_xr_slot slot = {0};
    struct sailboat_xr_group *a = kzalloc(sizeof(*a), 0);
    struct sailboat_xr_group *b, *c;

    zram.disksize = PAGE_SIZE;
    zram.sailboat_xr_slots = &slot;
    stats_a.refs = 1; stats_a.ram_pages = 1;
    a->serial = 10; a->stats = &stats_a; a->count[0] = 1;
    INIT_LIST_HEAD(&a->slots[0]); INIT_LIST_HEAD(&a->slots[1]);
    list_add_tail(&slot.link, &a->slots[0]);
    slot.group = a;
    zram.sailboat_xr_groups.slots[10] = a;

    sailboat_xr_reassign_slot(&zram, 0, 10, &css_b);
    b = zram.sailboat_xr_groups.slots[20];
    assert(b && b != a && b->serial == 20);
    assert(slot.group == b && b->count[0] == 1);
    assert(zram.sailboat_xr_groups.slots[10] == NULL);
    assert(stats_a.ram_pages == 0 && stats_b.ram_pages == 1);
    assert(stats_b.refs == 1);
    assert(slot.generation == 1);

    sailboat_xr_reassign_slot(&zram, 0, 99, &css_b);
    assert(slot.group == b && b->count[0] == 1);
    assert(stats_b.ram_pages == 1);
    assert(slot.generation == 1);

    sailboat_xr_reassign_slot(&zram, 1, 10, &css_c);
    assert(slot.group == b && slot.generation == 1);

    zram.flags[0] = ZRAM_WB;
    b->count[0] = 0; b->count[1] = 1;
    list_del(&slot.link);
    list_add_tail(&slot.link, &b->slots[1]);
    stats_b.ram_pages = 0; stats_b.wb_pages = 1;
    sailboat_xr_reassign_slot(&zram, 0, 20, &css_c);
    c = zram.sailboat_xr_groups.slots[30];
    assert(c && c != b && slot.group == c);
    assert(c->count[1] == 1 && c->count[0] == 0);
    assert(stats_b.wb_pages == 0 && stats_c.wb_pages == 1);
    assert(stats_c.ram_pages == 0);

    puts("XR memcg move-charge group and stats transfer OK");
    return 0;
}
'''


def main():
    cc = shlex.split(os.environ.get("CC", "clang"))
    payload = SHIM + _REASSIGN.split("void sailboat_xr_swap_moved", 1)[0] + TEST
    with tempfile.TemporaryDirectory(prefix="xr-zram-move-") as tmp:
        prog = str(Path(tmp) / "xr-zram-move-test")
        subprocess.run([*cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-x", "c", "-", "-o", prog],
                       check=True, text=True, input=payload)
        subprocess.run([prog], check=True)


if __name__ == "__main__":
    main()
