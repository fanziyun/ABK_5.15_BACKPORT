from __future__ import annotations

from abk_backport_engine import apply_steps

ZRAM_C = "drivers/block/zram/zram_drv.c"
MEMCG_C = "mm/memcontrol.c"

T = True

_OWNER_ANCHOR = "static struct cgroup_subsys_state *sailboat_xr_owner(struct zram *zram,\n"

_REASSIGN = r'''#ifdef CONFIG_MEMCG_SWAP
/* sailboat_xr_memcg_move: prepare the destination before committing the charge. */
static int sailboat_xr_reassign_slot(struct zram *zram, u32 index,
				     swp_entry_t entry, unsigned short old_id,
				     unsigned short new_id,
				     struct cgroup_subsys_state *to_css)
{
	struct sailboat_xr_slot *slot = &zram->sailboat_xr_slots[index];
	struct sailboat_xr_group *old, *new;
	unsigned long flags, to_serial = to_css->serial_nr;
	int ret = -ENOMEM;
	bool created = false, disk, same;

	spin_lock_irqsave(&zram->sailboat_xr_lock, flags);
	old = slot->group;
	if (!old || old->serial == to_serial) {
		ret = swap_cgroup_cmpxchg(entry, old_id, new_id) == old_id ? 0 : -EINVAL;
		goto out;
	}
	new = xa_load(&zram->sailboat_xr_groups, to_serial);
	if (!new) {
		new = kzalloc(sizeof(*new), GFP_ATOMIC | __GFP_NOWARN);
		if (!new)
			goto out;
		new->stats = sailboat_xr_stats_get(to_css);
		if (!new->stats) {
			kfree(new);
			goto out;
		}
		new->serial = to_serial;
		INIT_LIST_HEAD(&new->slots[0]);
		INIT_LIST_HEAD(&new->slots[1]);
		if (xa_err(xa_store(&zram->sailboat_xr_groups, to_serial, new,
				   GFP_ATOMIC | __GFP_NOWARN))) {
			sailboat_xr_stats_put(new->stats);
			kfree(new);
			goto out;
		}
		created = true;
	}
	if (swap_cgroup_cmpxchg(entry, old_id, new_id) != old_id) {
		if (created) {
			xa_erase(&zram->sailboat_xr_groups, to_serial);
			sailboat_xr_stats_put(new->stats);
			kfree(new);
		}
		ret = -EINVAL;
		goto out;
	}
	disk = zram_test_flag(zram, index, ZRAM_WB);
	same = zram_test_flag(zram, index, ZRAM_SAME);
	slot->generation++;
	if (same) {
		old->same--;
		new->same++;
		sailboat_xr_stat_same(old->stats, -1);
		sailboat_xr_stat_same(new->stats, 1);
	} else {
		list_del(&slot->link);
		old->count[disk]--;
		list_add_tail(&slot->link, &new->slots[disk]);
		new->count[disk]++;
	}
	sailboat_xr_stat_delta(old->stats, disk ? 0 : -1, disk ? -1 : 0, false);
	sailboat_xr_stat_delta(new->stats, disk ? 0 : 1, disk ? 1 : 0, false);
	slot->group = new;
	if (!old->same && !old->count[0] && !old->count[1]) {
		xa_erase(&zram->sailboat_xr_groups, old->serial);
		sailboat_xr_stats_put(old->stats);
		kfree(old);
	}
	ret = 0;
out:
	spin_unlock_irqrestore(&zram->sailboat_xr_lock, flags);
	return ret;
}

int sailboat_xr_move_swap_charge(swp_entry_t entry, unsigned short old_id,
				unsigned short new_id,
				struct cgroup_subsys_state *to_css)
{
	struct swap_info_struct *si;
	unsigned long index = swp_offset(entry);
	struct block_device *bdev;
	struct zram *zram;
	int ret;

	/* The PTE is locked; the live swap reference pins the zram opener. */
	si = get_swap_device(entry);
	if (!si)
		return -EINVAL;
	bdev = si->bdev;
	if (bdev && S_ISBLK(file_inode(si->swap_file)->i_mode) &&
	    !bdev_is_partition(bdev) && bdev->bd_disk->fops == &zram_wb_devops) {
		zram = bdev->bd_disk->private_data;
		if (zram->sailboat_xr_slots && index <= U32_MAX &&
		    index < zram->disksize / PAGE_SIZE) {
			zram_slot_lock(zram, index);
			ret = sailboat_xr_reassign_slot(zram, index, entry,
						       old_id, new_id, to_css);
			zram_slot_unlock(zram, index);
			goto out;
		}
	}
	ret = swap_cgroup_cmpxchg(entry, old_id, new_id) == old_id ? 0 : -EINVAL;
out:
	put_swap_device(si);
	return ret;
}
#endif

'''

_DECL_ANCHOR = ("#ifdef CONFIG_MEMCG_SWAP\n/**\n"
                " * mem_cgroup_move_swap_account - move swap charge and swap_cgroup's record.\n")
_DECL_NEW = ("/* sailboat_xr_memcg_move */\n"
             "#if defined(CONFIG_ZRAM_XR_GROUP) && defined(CONFIG_MEMCG_SWAP)\n"
             "int sailboat_xr_move_swap_charge(swp_entry_t entry, unsigned short old_id,\n"
             "\t\t\t\tunsigned short new_id,\n"
             "\t\t\t\tstruct cgroup_subsys_state *to_css);\n"
             "#endif\n\n" + _DECL_ANCHOR)

_MOVE_OLD = ("\tif (swap_cgroup_cmpxchg(entry, old_id, new_id) == old_id) {\n"
             "\t\tmod_memcg_state(from, MEMCG_SWAP, -1);\n"
             "\t\tmod_memcg_state(to, MEMCG_SWAP, 1);\n"
             "\t\treturn 0;\n"
             "\t}\n")
_MOVE_NEW = ("\tif (\n"
             "#ifdef CONFIG_ZRAM_XR_GROUP\n"
             "\t    !sailboat_xr_move_swap_charge(entry, old_id, new_id, &to->css)\n"
             "#else\n"
             "\t    swap_cgroup_cmpxchg(entry, old_id, new_id) == old_id\n"
             "#endif\n"
             "\t) {\n"
             "\t\tmod_memcg_state(from, MEMCG_SWAP, -1);\n"
             "\t\tmod_memcg_state(to, MEMCG_SWAP, 1);\n"
             "\t\treturn 0;\n"
             "\t}\n")


def build_steps():
    return [
        (ZRAM_C, "#include <linux/swap.h>\n",
         "#include <linux/swap.h>\n#include <linux/swapops.h>\n"
         "#include <linux/swap_cgroup.h>\n", T),
        (ZRAM_C, _OWNER_ANCHOR, _REASSIGN + _OWNER_ANCHOR, T),
        (MEMCG_C, _DECL_ANCHOR, _DECL_NEW, T),
        (MEMCG_C, _MOVE_OLD, _MOVE_NEW, T),
    ]


def build_groups(patch_group):
    return [
        patch_group(
            "xr_memcg_move_charge",
            "move XR zram group ownership with memcg v1 swap charges",
            ["sailboat_xr_memcg_move"],
            [ZRAM_C, MEMCG_C],
            _apply,
            hard=True,
        )
    ]


def _apply(ctx):
    try:
        zram = ctx.read(ZRAM_C)
        memcg = ctx.read(MEMCG_C)
    except FileNotFoundError:
        return "blocked_by_shape", "XR memcg move-charge source file absent"
    if "sailboat_xr_swap_moved(" in zram or "sailboat_xr_swap_moved(" in memcg:
        return "blocked_by_shape", "roll back the old XR memcg move-charge graft first"
    status, _, detail = apply_steps(ctx, build_steps())
    return status or "blocked_by_shape", detail
