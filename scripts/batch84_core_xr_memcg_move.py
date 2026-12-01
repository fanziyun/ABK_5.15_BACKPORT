from __future__ import annotations

from abk_backport_engine import apply_steps

ZRAM_C = "drivers/block/zram/zram_drv.c"
MEMCG_C = "mm/memcontrol.c"

T = True

_OWNER_ANCHOR = "static struct cgroup_subsys_state *sailboat_xr_owner(struct zram *zram,\n"

_REASSIGN = r'''/* sailboat_xr_memcg_move: keep slot ownership with the swap charge. */
static void sailboat_xr_reassign_slot(struct zram *zram, u32 index,
				      unsigned long from_serial,
				      struct cgroup_subsys_state *to_css)
{
	struct sailboat_xr_slot *slot;
	struct sailboat_xr_group *old, *new;
	unsigned long flags, to_serial = to_css->serial_nr;
	bool disk, same;

	if (!zram->sailboat_xr_slots || index >= zram->disksize / PAGE_SIZE)
		return;
	slot = &zram->sailboat_xr_slots[index];
	spin_lock_irqsave(&zram->sailboat_xr_lock, flags);
	old = slot->group;
	if (!old || old->serial != from_serial || old->serial == to_serial)
		goto out;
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
out:
	spin_unlock_irqrestore(&zram->sailboat_xr_lock, flags);
}

void sailboat_xr_swap_moved(swp_entry_t entry,
			    struct cgroup_subsys_state *from_css,
			    struct cgroup_subsys_state *to_css)
{
	struct zram *zram;
	unsigned long index = swp_offset(entry);
	int type = swp_type(entry);
	int id, zram_type;

	if (!from_css || !to_css)
		return;
	mutex_lock(&zram_index_mutex);
	idr_for_each_entry(&zram_index_idr, zram, id) {
		if (!zram->sailboat_xr_enabled)
			continue;
		down_read(&zram->init_lock);
		if (init_done(zram) && zram->disk && zram->disk->part0 &&
		    index < zram->disksize / PAGE_SIZE &&
		    (zram_type = swap_type_of(zram->disk->part0->bd_dev, 0)) == type) {
			zram_slot_lock(zram, index);
			sailboat_xr_reassign_slot(zram, index,
						  from_css->serial_nr, to_css);
			zram_slot_unlock(zram, index);
		}
		up_read(&zram->init_lock);
	}
	mutex_unlock(&zram_index_mutex);
}

'''

_DECL_ANCHOR = ("#ifdef CONFIG_MEMCG_SWAP\n/**\n"
                " * mem_cgroup_move_swap_account - move swap charge and swap_cgroup's record.\n")
_DECL_NEW = ("/* sailboat_xr_memcg_move */\n"
             "#ifdef CONFIG_ZRAM_XR_GROUP\n"
             "void sailboat_xr_swap_moved(swp_entry_t entry,\n"
             "\t\t\t    struct cgroup_subsys_state *from_css,\n"
             "\t\t\t    struct cgroup_subsys_state *to_css);\n"
             "#endif\n\n" + _DECL_ANCHOR)

_MOVE_OLD = ("\tif (swap_cgroup_cmpxchg(entry, old_id, new_id) == old_id) {\n"
             "\t\tmod_memcg_state(from, MEMCG_SWAP, -1);\n"
             "\t\tmod_memcg_state(to, MEMCG_SWAP, 1);\n"
             "\t\treturn 0;\n"
             "\t}\n")
_MOVE_NEW = ("\tif (swap_cgroup_cmpxchg(entry, old_id, new_id) == old_id) {\n"
             "\t\tmod_memcg_state(from, MEMCG_SWAP, -1);\n"
             "\t\tmod_memcg_state(to, MEMCG_SWAP, 1);\n"
             "#ifdef CONFIG_ZRAM_XR_GROUP\n"
             "\t\t/* sailboat_xr_memcg_move */\n"
             "\t\tsailboat_xr_swap_moved(entry, &from->css, &to->css);\n"
             "#endif\n"
             "\t\treturn 0;\n"
             "\t}\n")


def build_steps():
    return [
        (ZRAM_C, "#include <linux/swap.h>\n",
         "#include <linux/swap.h>\n#include <linux/swapops.h>\n", T),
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
    except FileNotFoundError:
        return "blocked_by_shape", f"{ZRAM_C}: file absent"
    if ("void sailboat_xr_swap_moved(swp_entry_t entry," in zram
            and "#include <linux/swapops.h>" in zram):
        return "already_present", "XR memcg move-charge graft already applied"
    status, _, detail = apply_steps(ctx, build_steps())
    return status or "blocked_by_shape", detail
