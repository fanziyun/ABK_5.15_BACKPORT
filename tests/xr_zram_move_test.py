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
#include <errno.h>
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
#define CONFIG_MEMCG_SWAP 1
#define U32_MAX UINT32_MAX
#define S_ISBLK(mode) ((mode) == 1)
typedef struct { unsigned long val; } swp_entry_t;
static unsigned long swp_offset(swp_entry_t e) { return e.val - 1; }
static int fail_group, fail_stats, fail_xarray;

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
    (void)gfp;
    if (fail_xarray) return (void *)(intptr_t)-ENOMEM;
    xa->slots[index] = p;
    return NULL;
}
static void *xa_erase(struct xarray *xa, unsigned long index)
{
    void *p = xa->slots[index]; xa->slots[index] = NULL; return p;
}
static int xa_err(void *p) { return p == (void *)(intptr_t)-ENOMEM ? -ENOMEM : 0; }
static void *kzalloc(size_t size, int gfp) { (void)gfp; return fail_group ? NULL : calloc(1, size); }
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
struct inode { int i_mode; };
struct file { struct inode *inode; };
struct gendisk { const int *fops; void *private_data; };
struct block_device { struct gendisk *bd_disk; bool partition; };
struct swap_info_struct { struct block_device *bdev; struct file *swap_file; };
static const int zram_wb_devops, other_devops;
static struct inode swap_inode = { 1 };
static struct file swap_file = { &swap_inode };
static struct gendisk disk = { .fops = &zram_wb_devops };
static struct block_device bdev = { .bd_disk = &disk };
static struct swap_info_struct swap_info = { &bdev, &swap_file };
static bool swap_live = true, slot_locked;
static int swap_refs;
static unsigned short charge;
static struct inode *file_inode(struct file *file) { return file->inode; }
static bool bdev_is_partition(struct block_device *bdev) { return bdev->partition; }
static struct swap_info_struct *get_swap_device(swp_entry_t entry)
{
    if (!swap_live) return NULL;
    swap_refs++;
    return &swap_info;
}
static void put_swap_device(struct swap_info_struct *si)
{
    assert(si == &swap_info && swap_refs == 1 && !slot_locked);
    swap_refs--;
}
static void zram_slot_lock(struct zram *zram, unsigned int index)
{
    assert(swap_refs == 1 && !index && !slot_locked);
    slot_locked = true;
}
static void zram_slot_unlock(struct zram *zram, unsigned int index)
{
    assert(slot_locked);
    slot_locked = false;
}
static unsigned short swap_cgroup_cmpxchg(swp_entry_t entry, unsigned short old_id,
                                          unsigned short new_id)
{
    assert(swap_refs == 1);
    if (charge != old_id) return 0;
    charge = new_id;
    return old_id;
}
static struct cgroup_subsys_state css_b = { .serial_nr = 20 };
static struct cgroup_subsys_state css_c = { .serial_nr = 30 };
static struct sailboat_xr_stats *sailboat_xr_stats_get(struct cgroup_subsys_state *css)
{
    if (fail_stats) return NULL;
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
    swp_entry_t entry = {1}, outside = {2};

    disk.private_data = &zram;
    charge = 1;
    zram.disksize = PAGE_SIZE;
    zram.sailboat_xr_slots = &slot;
    stats_a.refs = 1; stats_a.ram_pages = 1;
    a->serial = 10; a->stats = &stats_a; a->count[0] = 1;
    INIT_LIST_HEAD(&a->slots[0]); INIT_LIST_HEAD(&a->slots[1]);
    list_add_tail(&slot.link, &a->slots[0]);
    slot.group = a;
    zram.sailboat_xr_groups.slots[10] = a;

    fail_group = 1;
    assert(sailboat_xr_move_swap_charge(entry, 1, 2, &css_b) == -ENOMEM);
    fail_group = 0;
    fail_stats = 1;
    assert(sailboat_xr_move_swap_charge(entry, 1, 2, &css_b) == -ENOMEM);
    fail_stats = 0;
    fail_xarray = 1;
    assert(sailboat_xr_move_swap_charge(entry, 1, 2, &css_b) == -ENOMEM);
    fail_xarray = 0;
    assert(sailboat_xr_move_swap_charge(entry, 9, 2, &css_b) == -EINVAL);
    assert(charge == 1 && slot.group == a && !slot.generation);
    assert(stats_a.ram_pages == 1 && !stats_b.refs && !stats_b.ram_pages);
    assert(zram.sailboat_xr_groups.slots[20] == NULL && !swap_refs);

    assert(!sailboat_xr_move_swap_charge(entry, 1, 2, &css_b));
    assert(charge == 2);
    b = zram.sailboat_xr_groups.slots[20];
    assert(b && b != a && b->serial == 20);
    assert(slot.group == b && b->count[0] == 1);
    assert(zram.sailboat_xr_groups.slots[10] == NULL);
    assert(stats_a.ram_pages == 0 && stats_b.ram_pages == 1);
    assert(stats_b.refs == 1);
    assert(slot.generation == 1);

    assert(sailboat_xr_move_swap_charge(entry, 99, 2, &css_b) == -EINVAL);
    assert(slot.group == b && b->count[0] == 1);
    assert(stats_b.ram_pages == 1);
    assert(slot.generation == 1);

    assert(!sailboat_xr_move_swap_charge(outside, 2, 2, &css_c));
    swap_live = false;
    assert(sailboat_xr_move_swap_charge(entry, 2, 3, &css_c) == -EINVAL);
    swap_live = true;
    disk.fops = &other_devops;
    assert(!sailboat_xr_move_swap_charge(entry, 2, 2, &css_c));
    disk.fops = &zram_wb_devops;
    swap_inode.i_mode = 0;
    assert(!sailboat_xr_move_swap_charge(entry, 2, 2, &css_c));
    swap_inode.i_mode = 1;
    assert(slot.group == b && slot.generation == 1);

    zram.flags[0] = ZRAM_WB;
    b->count[0] = 0; b->count[1] = 1;
    list_del(&slot.link);
    list_add_tail(&slot.link, &b->slots[1]);
    stats_b.ram_pages = 0; stats_b.wb_pages = 1;
    assert(!sailboat_xr_move_swap_charge(entry, 2, 3, &css_c));
    assert(charge == 3 && slot.generation == 2 && !swap_refs);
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
    payload = SHIM + _REASSIGN + TEST
    with tempfile.TemporaryDirectory(prefix="xr-zram-move-") as tmp:
        prog = str(Path(tmp) / "xr-zram-move-test")
        subprocess.run([*cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-x", "c", "-", "-o", prog],
                       check=True, text=True, input=payload)
        subprocess.run([prog], check=True)


if __name__ == "__main__":
    main()
