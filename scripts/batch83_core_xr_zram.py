from __future__ import annotations

from abk_backport_engine import apply_steps

ZRAM = "drivers/block/zram/zram_drv.c"
HEADER = "drivers/block/zram/zram_drv.h"
KCONFIG = "drivers/block/zram/Kconfig"
LOOP = "drivers/block/loop.c"
LOOP_H = "drivers/block/loop.h"

_LOOP_API = '''#ifdef CONFIG_ZRAM_XR_GROUP
/* sailboat_xr_zram: pin the mapping, not just the device number. */
int sailboat_xr_loop_pin(struct block_device *bdev, unsigned long pages);
int sailboat_xr_loop_pin(struct block_device *bdev, unsigned long pages)
{
	struct loop_device *lo;
	struct inode *inode;
	int ret = 0;

	if (bdev_is_partition(bdev) || bdev->bd_disk->fops != &lo_fops)
		return -EINVAL;
	lo = bdev->bd_disk->private_data;
	mutex_lock(&lo->lo_mutex);
	if (!pages) {
		lo->sailboat_xr_pinned = false;
		goto out;
	}
	if (lo->lo_state != Lo_bound || lo->sailboat_xr_pinned ||
	    (lo->lo_flags & LO_FLAGS_READ_ONLY) || lo->lo_offset ||
	    lo->lo_sizelimit || lo->lo_encryption) {
		ret = -EINVAL;
		goto out;
	}
	inode = file_inode(lo->lo_backing_file);
	if (!S_ISREG(inode->i_mode) || inode->i_nlink || !uid_eq(inode->i_uid, GLOBAL_ROOT_UID) ||
	    !inode->i_sb->s_bdev || inode->i_sb->s_bdev->bd_disk->fops == &lo_fops ||
	    (inode->i_sb->s_magic != F2FS_SUPER_MAGIC && inode->i_sb->s_magic != EXT4_SUPER_MAGIC) ||
	    (inode->i_mode & 0077) || (i_size_read(inode) >> PAGE_SHIFT) != pages ||
	    (get_capacity(lo->lo_disk) >> (PAGE_SHIFT - 9)) != pages) {
		ret = -EINVAL;
		goto out;
	}
	lo->sailboat_xr_pinned = true;
out:
	mutex_unlock(&lo->lo_mutex);
	return ret;
}
#endif

'''

_ENABLE = '''#ifdef CONFIG_ZRAM_XR_GROUP
/* sailboat_xr_zram: report only a successfully pinned backing. */
static ssize_t zgroup_enable_show(struct device *dev,
		struct device_attribute *attr, char *buf)
{
	struct zram *zram = dev_to_zram(dev);
	bool enabled;

	down_read(&zram->init_lock);
	enabled = zram->sailboat_xr_enabled;
	up_read(&zram->init_lock);
	return sysfs_emit(buf, "%u\\n", enabled);
}

static ssize_t zgroup_enable_store(struct device *dev,
		struct device_attribute *attr, const char *buf, size_t len)
{
	struct zram *zram = dev_to_zram(dev);
	unsigned long long value;
	int ret;

	ret = kstrtoull(buf, 10, &value);
	if (ret)
		return ret;
	down_write(&zram->init_lock);
	if (init_done(zram))
		ret = -EBUSY;
	else if (value && cgroup_subsys_on_dfl(memory_cgrp_subsys))
		ret = -EOPNOTSUPP;
	else if (!!value != zram->sailboat_xr_enabled) {
		if (!zram->bdev)
			ret = -ENODEV;
		else
			ret = sailboat_xr_loop_pin(zram->bdev, value ? zram->nr_pages : 0);
		if (!ret)
			zram->sailboat_xr_enabled = !!value;
	}
	up_write(&zram->init_lock);
	return ret ? ret : len;
}
static DEVICE_ATTR_RW(zgroup_enable);
#endif

'''


_SLOTS = r'''#ifdef CONFIG_ZRAM_XR_GROUP
#define SAILBOAT_XR_BATCH 512

bool sailboat_xr_take_stop(bool writeback);
void sailboat_xr_stats_snapshot(struct cgroup_subsys_state *css, u64 *ram, u64 *wb, u64 *faults);
void sailboat_xr_stats_release(struct cgroup_subsys_state *css);

struct sailboat_xr_stats {
	spinlock_t lock;
	refcount_t refs;
	struct rcu_head rcu;
	u64 ram_pages, wb_pages, faults, daemon_faults, same_pages;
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

struct sailboat_xr_candidate {
	u32 index;
	u64 generation;
};

static DEFINE_MUTEX(sailboat_xr_mutex);
static u64 sailboat_xr_quota;
static bool sailboat_xr_umr;
static DECLARE_WAIT_QUEUE_HEAD(sailboat_xr_read_wait);
static DEFINE_XARRAY(sailboat_xr_css_stats);

static void sailboat_xr_stats_put(struct sailboat_xr_stats *stats)
{
	if (stats && refcount_dec_and_test(&stats->refs))
		kfree_rcu(stats, rcu);
}

/* sailboat_xr_mctrl: one reference belongs to the live CSS index. */
void sailboat_xr_stats_release(struct cgroup_subsys_state *css)
{
	sailboat_xr_stats_put(xa_erase_irq(&sailboat_xr_css_stats, css->serial_nr));
}

static struct sailboat_xr_stats *sailboat_xr_stats_get(struct cgroup_subsys_state *css)
{
	struct sailboat_xr_stats *stats, *new;
	unsigned long serial = css->serial_nr;

	stats = xa_load(&sailboat_xr_css_stats, serial);
	if (!stats) {
		new = kzalloc(sizeof(*new), GFP_ATOMIC | __GFP_NOWARN);
		if (!new)
			return NULL;
		spin_lock_init(&new->lock);
		refcount_set(&new->refs, 1);
		stats = xa_cmpxchg(&sailboat_xr_css_stats, serial, NULL, new,
				   GFP_ATOMIC | __GFP_NOWARN);
		if (stats)
			kfree(new);
		if (xa_is_err(stats))
			return NULL;
		if (!stats)
			stats = new;
	}
	refcount_inc(&stats->refs);
	return stats;
}

static void sailboat_xr_stat_delta(struct sailboat_xr_stats *stats,
				  int ram, int wb, bool fault)
{
	unsigned long flags;

	spin_lock_irqsave(&stats->lock, flags);
	stats->ram_pages += ram;
	stats->wb_pages += wb;
	stats->faults += fault;
	spin_unlock_irqrestore(&stats->lock, flags);
}

static void sailboat_xr_stat_same(struct sailboat_xr_stats *stats, int delta)
{
	unsigned long flags;

	spin_lock_irqsave(&stats->lock, flags);
	stats->same_pages += delta;
	spin_unlock_irqrestore(&stats->lock, flags);
}

static void sailboat_xr_read_one_stat(struct cgroup_subsys_state *css,
				     u64 *ram, u64 *wb, u64 *faults)
{
	struct sailboat_xr_stats *stats;
	unsigned long flags;

	stats = xa_load(&sailboat_xr_css_stats, css->serial_nr);
	if (!stats)
		return;
	spin_lock_irqsave(&stats->lock, flags);
	*ram += stats->ram_pages;
	*wb += stats->wb_pages;
	*faults += stats->faults;
	spin_unlock_irqrestore(&stats->lock, flags);
}

void sailboat_xr_stats_snapshot(struct cgroup_subsys_state *css,
				 u64 *ram, u64 *wb, u64 *faults)
{
	struct cgroup_subsys_state *child;

	*ram = *wb = *faults = 0;
	rcu_read_lock();
	sailboat_xr_read_one_stat(css, ram, wb, faults);
	css_for_each_child(child, css)
		sailboat_xr_read_one_stat(child, ram, wb, faults);
	rcu_read_unlock();
}

bool sailboat_xr_daemon_gate(struct cgroup_subsys_state *css, unsigned int budget)
{
	struct sailboat_xr_stats *stats;
	unsigned long flags;
	bool run = false;

	if (!budget)
		return false;
	rcu_read_lock();
	stats = xa_load(&sailboat_xr_css_stats, css->serial_nr);
	if (stats) {
		spin_lock_irqsave(&stats->lock, flags);
		if (stats->faults != stats->daemon_faults) {
			stats->daemon_faults = stats->faults;
		} else {
			run = stats->ram_pages - stats->same_pages >= budget;
		}
		spin_unlock_irqrestore(&stats->lock, flags);
	}
	rcu_read_unlock();
	return run;
}

/* sailboat_xr_zram: the slot lock precedes the group index lock. */
static void sailboat_xr_untrack(struct zram *zram, u32 index)
{
	struct sailboat_xr_slot *slot;
	struct sailboat_xr_group *group;
	unsigned long flags;
	bool disk;

	if (!zram->sailboat_xr_slots)
		return;
	slot = &zram->sailboat_xr_slots[index];
	spin_lock_irqsave(&zram->sailboat_xr_lock, flags);
	slot->generation++;
	group = slot->group;
	if (group) {
		disk = zram_test_flag(zram, index, ZRAM_WB);
		if (zram_test_flag(zram, index, ZRAM_SAME)) {
			group->same--;
			sailboat_xr_stat_same(group->stats, -1);
		} else {
			list_del(&slot->link);
			group->count[disk]--;
		}
		slot->group = NULL;
		sailboat_xr_stat_delta(group->stats, disk ? 0 : -1, disk ? -1 : 0, false);
		if (!group->same && !group->count[0] && !group->count[1]) {
			xa_erase(&zram->sailboat_xr_groups, group->serial);
			sailboat_xr_stats_put(group->stats);
			kfree(group);
		}
	}
	spin_unlock_irqrestore(&zram->sailboat_xr_lock, flags);
}

static void sailboat_xr_track(struct zram *zram, u32 index,
			      struct cgroup_subsys_state *css, bool same)
{
	struct sailboat_xr_slot *slot = &zram->sailboat_xr_slots[index];
	struct sailboat_xr_group *group;
	unsigned long flags, serial = css->serial_nr;

	spin_lock_irqsave(&zram->sailboat_xr_lock, flags);
	group = xa_load(&zram->sailboat_xr_groups, serial);
	if (!group) {
		group = kzalloc(sizeof(*group), GFP_ATOMIC | __GFP_NOWARN);
		if (!group)
			goto out;
		group->stats = sailboat_xr_stats_get(css);
		if (!group->stats) {
			kfree(group);
			goto out;
		}
		group->serial = serial;
		INIT_LIST_HEAD(&group->slots[0]);
		INIT_LIST_HEAD(&group->slots[1]);
		if (xa_err(xa_store(&zram->sailboat_xr_groups, serial, group,
				   GFP_ATOMIC | __GFP_NOWARN))) {
			sailboat_xr_stats_put(group->stats);
			kfree(group);
			goto out;
		}
	}
	slot->group = group;
	if (same) {
		group->same++;
		sailboat_xr_stat_same(group->stats, 1);
	} else {
		list_add_tail(&slot->link, &group->slots[0]);
		group->count[0]++;
	}
	sailboat_xr_stat_delta(group->stats, 1, 0, false);
out:
	spin_unlock_irqrestore(&zram->sailboat_xr_lock, flags);
}

static void sailboat_xr_move_slot(struct zram *zram, u32 index, bool to_disk)
{
	struct sailboat_xr_slot *slot;
	struct sailboat_xr_group *group;
	unsigned long flags;

	if (!zram->sailboat_xr_slots)
		return;
	slot = &zram->sailboat_xr_slots[index];
	spin_lock_irqsave(&zram->sailboat_xr_lock, flags);
	slot->generation++;
	group = slot->group;
	if (group) {
		group->count[!to_disk]--;
		group->count[to_disk]++;
		list_move_tail(&slot->link, &group->slots[to_disk]);
		sailboat_xr_stat_delta(group->stats, to_disk ? -1 : 1,
				       to_disk ? 1 : -1, false);
	}
	spin_unlock_irqrestore(&zram->sailboat_xr_lock, flags);
}

static struct cgroup_subsys_state *sailboat_xr_owner(struct zram *zram,
			struct bio_vec *bv, u32 index, struct bio *bio)
{
	struct page *page = bv->bv_page;
	struct mem_cgroup *memcg;
	struct cgroup_subsys_state *css = NULL;

	if (!zram->sailboat_xr_slots || bv->bv_len != PAGE_SIZE ||
	    bv->bv_offset || (bio && !(bio->bi_opf & REQ_SWAP)) ||
	    !PageWriteback(page) || !PageSwapCache(page) ||
	    page_swap_info(page)->bdev != zram->disk->part0 ||
	    swap_page_sector(page) != ((sector_t)index << SECTORS_PER_PAGE_SHIFT))
		return NULL;
	rcu_read_lock();
	memcg = page_memcg_rcu(page);
	if (memcg && css_tryget_online(&memcg->css))
		css = &memcg->css;
	rcu_read_unlock();
	return css;
}

static unsigned int sailboat_xr_snapshot(struct zram *zram, unsigned long serial,
		bool disk, unsigned int percent, struct sailboat_xr_candidate *vec,
		unsigned int limit)
{
	struct sailboat_xr_group *group;
	struct sailboat_xr_slot *slot;
	unsigned long flags;
	unsigned int nr = 0, goal;

	spin_lock_irqsave(&zram->sailboat_xr_lock, flags);
	group = xa_load(&zram->sailboat_xr_groups, serial);
	if (!group)
		goto out;
	goal = min_t(u64, limit, DIV_ROUND_UP_ULL((u64)group->count[disk] * percent, 100));
	list_for_each_entry(slot, &group->slots[disk], link) {
		if (nr == goal)
			break;
		vec[nr].index = slot - zram->sailboat_xr_slots;
		vec[nr++].generation = slot->generation;
	}
out:
	spin_unlock_irqrestore(&zram->sailboat_xr_lock, flags);
	return nr;
}
#endif

'''

_XR_READ = r'''#ifdef CONFIG_ZRAM_XR_GROUP
struct sailboat_xr_read {
	struct work_struct work;
	struct zram *zram;
	struct bio *parent;
	struct page *page;
	unsigned long block;
	unsigned int size, prio;
};

static void sailboat_xr_read_finish(struct sailboat_xr_read *req, blk_status_t status)
{
	if (status)
		req->parent->bi_status = status;
	if (atomic_dec_and_test(&req->zram->sailboat_xr_reads))
		wake_up(&sailboat_xr_read_wait);
	bio_endio(req->parent);
	kfree(req);
}

static void sailboat_xr_read_done(struct work_struct *work)
{
	struct sailboat_xr_read *req = container_of(work, struct sailboat_xr_read, work);
	struct zcomp *comp = req->zram->comps[req->prio];
	struct zcomp_strm *stream = zcomp_stream_get(comp);
	void *addr = kmap_local_page(req->page);
	int ret;

	ret = zcomp_decompress(stream, addr, req->size, stream->buffer);
	if (!ret)
		memcpy(addr, stream->buffer, PAGE_SIZE);
	kunmap_local(addr);
	zcomp_stream_put(comp);
	flush_dcache_page(req->page);
	sailboat_xr_read_finish(req, errno_to_blk_status(ret));
}

static void sailboat_xr_read_endio(struct bio *bio)
{
	struct sailboat_xr_read *req = bio->bi_private;
	blk_status_t status = bio->bi_status;

	free_block_bdev(req->zram, req->block);
	bio_put(bio);
	if (!status && req->size < PAGE_SIZE)
		queue_work(system_highpri_wq, &req->work);
	else {
		flush_dcache_page(req->page);
		sailboat_xr_read_finish(req, status);
	}
}

/* sailboat_xr_zram: snapshot the codec and pin the extent under the slot lock. */
static int sailboat_xr_bvec_read(struct zram *zram, struct page *page,
			       u32 index, struct bio *parent, bool partial)
{
	struct sailboat_xr_read *req;
	struct bio *bio;
	int ret;

	if (partial || !parent)
		return -EOPNOTSUPP;
	zram_slot_lock(zram, index);
	if (zram->sailboat_xr_slots[index].group)
		sailboat_xr_stat_delta(zram->sailboat_xr_slots[index].group->stats, 0, 0, true);
	if (!zram_test_flag(zram, index, ZRAM_WB)) {
		ret = zram_read_from_zspool(zram, page, index);
		zram_slot_unlock(zram, index);
		return ret;
	}
	req = kmalloc(sizeof(*req), GFP_ATOMIC | __GFP_NOWARN);
	if (!req) {
		zram_slot_unlock(zram, index);
		return -ENOMEM;
	}
	req->zram = zram;
	req->parent = parent;
	req->page = page;
	req->block = zram_get_element(zram, index);
	req->size = zram_get_obj_size(zram, index);
	req->prio = zram_get_priority(zram, index);
	refcount_inc(&zram->sailboat_xr_refs[req->block]);
	atomic_inc(&zram->sailboat_xr_reads);
	zram_slot_unlock(zram, index);

	bio = bio_alloc(GFP_NOIO, 1);
	if (!bio) {
		free_block_bdev(zram, req->block);
		if (atomic_dec_and_test(&zram->sailboat_xr_reads))
			wake_up(&sailboat_xr_read_wait);
		kfree(req);
		return -ENOMEM;
	}
	INIT_WORK(&req->work, sailboat_xr_read_done);
	bio_set_dev(bio, zram->bdev);
	bio->bi_iter.bi_sector = req->block * SECTORS_PER_PAGE;
	bio->bi_opf = parent->bi_opf;
	bio->bi_private = req;
	bio->bi_end_io = sailboat_xr_read_endio;
	__bio_add_page(bio, page, PAGE_SIZE, 0);
	atomic64_inc(&zram->stats.bd_reads);
	bio_inc_remaining(parent);
	submit_bio(bio);
	return 1;
}
#endif

'''


_OPERATIONS = r'''#ifdef CONFIG_ZRAM_XR_GROUP
static int abk_zram_read_bdev_page_sync(struct zram *zram, struct page *page,
				       unsigned long blk_idx);

static bool sailboat_xr_matches(struct zram *zram, const struct sailboat_xr_candidate *cand,
				unsigned long serial)
{
	struct sailboat_xr_slot *slot = &zram->sailboat_xr_slots[cand->index];

	return slot->generation == cand->generation && slot->group &&
	       slot->group->serial == serial;
}

/* sailboat_xr_zram: share the WB request pool and commit path. */
static int sailboat_xr_swapout(struct zram *zram, unsigned long serial,
		struct sailboat_xr_candidate *vec, unsigned int nr, bool sync,
		u64 *budget, unsigned int *left)
{
	struct zram_wb_ctl *ctl;
	struct zram_wb_req *req = NULL;
	unsigned int i;
	int ret = 0, err;

	ctl = init_wb_ctl(sync ? 1 : zram->wb_batch_size);
	if (!ctl)
		return -ENOMEM;
	for (i = 0; i < nr; i++) {
		u32 index = vec[i].index;
		unsigned long block;
		bool exhausted;

		if (sailboat_xr_take_stop(true)) {
			*left = 0;
			break;
		}
		spin_lock(&zram->wb_limit_lock);
		exhausted = zram->wb_limit_enable && !zram->bd_wb_limit;
		spin_unlock(&zram->wb_limit_lock);
		if (*budget < PAGE_SIZE || exhausted)
			break;
		while (!req) {
			req = zram_select_idle_req(ctl);
			if (req)
				break;
			wait_event(ctl->done_wait, !list_empty(&ctl->done_reqs));
			err = zram_complete_done_reqs(zram, ctl);
			if (err)
				ret = err;
		}
		if (sailboat_xr_take_stop(true)) {
			*left = 0;
			break;
		}
		block = alloc_block_bdev(zram);
		if (!block) {
			ret = -ENOSPC;
			break;
		}
		zram_slot_lock(zram, index);
		if (!sailboat_xr_matches(zram, &vec[i], serial) ||
		    zram_test_flag(zram, index, ZRAM_WB) ||
		    zram_test_flag(zram, index, ZRAM_SAME) ||
		    zram_test_flag(zram, index, ZRAM_UNDER_WB) ||
		    zram_read_from_zspool_raw(zram, req->page, index)) {
			zram_slot_unlock(zram, index);
			free_block_bdev(zram, block);
			continue;
		}
		zram_set_flag(zram, index, ZRAM_UNDER_WB);
		zram_set_flag(zram, index, ZRAM_IDLE);
		zram_slot_unlock(zram, index);

		req->index = index;
		req->blk_idx = block;
		bio_init(&req->bio, &req->bio_vec, 1);
		bio_set_dev(&req->bio, zram->bdev);
		req->bio.bi_iter.bi_sector = block * SECTORS_PER_PAGE;
		req->bio.bi_opf = REQ_OP_WRITE;
		req->bio.bi_end_io = zram_writeback_endio;
		__bio_add_page(&req->bio, req->page, PAGE_SIZE, 0);
		*budget -= PAGE_SIZE;
		zram_submit_wb_request(zram, ctl, req);
		req = NULL;
		cond_resched();
	}
	if (req)
		release_wb_req(req);
	while (atomic_read(&ctl->num_inflight) > 0) {
		wait_event(ctl->done_wait, !list_empty(&ctl->done_reqs));
		err = zram_complete_done_reqs(zram, ctl);
		if (err)
			ret = err;
	}
	release_wb_ctl(ctl);
	return ret;
}

static int sailboat_xr_swapin_slot(struct zram *zram, unsigned long serial,
				   const struct sailboat_xr_candidate *cand,
				   struct page *page)
{
	u32 index = cand->index;
	unsigned long block, handle, used;
	unsigned int size;
	void *dst;
	int ret;

	zram_slot_lock(zram, index);
	if (!sailboat_xr_matches(zram, cand, serial) ||
	    !zram_test_flag(zram, index, ZRAM_WB)) {
		zram_slot_unlock(zram, index);
		return 0;
	}
	block = zram_get_element(zram, index);
	size = zram_get_obj_size(zram, index);
	refcount_inc(&zram->sailboat_xr_refs[block]);
	zram_slot_unlock(zram, index);

	atomic64_inc(&zram->stats.bd_reads);
	ret = abk_zram_read_bdev_page_sync(zram, page, block);
	if (ret)
		goto put;
	handle = zs_malloc(zram->mem_pool, size, GFP_NOIO | __GFP_NOWARN | __GFP_MOVABLE);
	if (!handle) {
		ret = -ENOMEM;
		goto put;
	}
	used = zs_get_total_pages(zram->mem_pool);
	if (zram->limit_pages && used > zram->limit_pages) {
		ret = -ENOMEM;
		goto free;
	}
	dst = zs_map_object(zram->mem_pool, handle, ZS_MM_WO);
	memcpy_from_page(dst, page, 0, size);
	zs_unmap_object(zram->mem_pool, handle);

	zram_slot_lock(zram, index);
	if (!sailboat_xr_matches(zram, cand, serial) ||
	    !zram_test_flag(zram, index, ZRAM_WB) ||
	    zram_get_element(zram, index) != block) {
		zram_slot_unlock(zram, index);
		goto free;
	}
	sailboat_xr_move_slot(zram, index, false);
	zram_clear_flag(zram, index, ZRAM_WB);
	zram_set_handle(zram, index, handle);
	atomic64_add(size, &zram->stats.compr_data_size);
	if (zram_test_flag(zram, index, ZRAM_HUGE))
		atomic64_inc(&zram->stats.huge_pages);
	update_used_max(zram, used);
	zram_slot_unlock(zram, index);
	free_block_bdev(zram, block);
	goto put;
free:
	zs_free(zram->mem_pool, handle);
put:
	free_block_bdev(zram, block);
	return ret;
}

static bool sailboat_xr_ready(void)
{
	struct zram *zram;
	bool ready = false;
	int id;

	mutex_lock(&zram_index_mutex);
	idr_for_each_entry(&zram_index_idr, zram, id) {
		down_read(&zram->init_lock);
		ready = zram->sailboat_xr_enabled && init_done(zram);
		up_read(&zram->init_lock);
		if (ready)
			break;
	}
	mutex_unlock(&zram_index_mutex);
	return ready;
}

bool sailboat_xr_daemon_ready(void)
{
	return sailboat_xr_ready();
}

static int sailboat_xr_on_device(struct zram *zram, unsigned long serial,
		bool in, bool sync, unsigned int percent, struct page *page,
		struct sailboat_xr_candidate *vec, unsigned int *left, u64 *budget)
{
	unsigned int nr, i;
	int ret = 0, err;

	nr = sailboat_xr_snapshot(zram, serial, in, percent, vec, *left);
	*left -= nr;
	if (!nr)
		return 0;
	if (!in)
		return sailboat_xr_swapout(zram, serial, vec, nr, sync, budget, left);
	for (i = 0; i < nr; i++) {
		err = sailboat_xr_swapin_slot(zram, serial, &vec[i], page);
		if (err)
			ret = err;
		if (err == -ENOMEM)
			break;
		cond_resched();
	}
	return ret;
}

static int sailboat_xr_group_io(struct cgroup_subsys_state *css, bool in,
		bool sync, unsigned int percent, struct page *page,
		struct sailboat_xr_candidate *vec, unsigned int *left, u64 *budget)
{
	struct zram *zram;
	int id, ret = 0, err;

	mutex_lock(&zram_index_mutex);
	idr_for_each_entry(&zram_index_idr, zram, id) {
		if (!*left || (!in && *budget < PAGE_SIZE))
			break;
		down_read(&zram->init_lock);
		if (zram->sailboat_xr_enabled && init_done(zram)) {
			err = sailboat_xr_on_device(zram, css->serial_nr, in, sync,
						    percent, page, vec, left, budget);
			if (err)
				ret = err;
		}
		up_read(&zram->init_lock);
	}
	mutex_unlock(&zram_index_mutex);
	return ret;
}

static int sailboat_xr_memcg_io_internal(struct cgroup_subsys_state *css, bool in,
		bool sync, unsigned int percent, unsigned int limit, bool require_umr)
{
	struct sailboat_xr_candidate *vec;
	struct cgroup_subsys_state *child = NULL, *prev = NULL;
	struct page *page = NULL;
	unsigned int left = limit;
	u64 budget;
	int ret, err;

	if (!percent)
		return 0;
	if (!limit || limit > SAILBOAT_XR_BATCH)
		return -EINVAL;
	vec = kvmalloc_array(left, sizeof(*vec), GFP_NOIO);
	if (!vec)
		return -ENOMEM;
	if (in) {
		page = alloc_page(GFP_NOIO);
		if (!page) {
			kvfree(vec);
			return -ENOMEM;
		}
	}
	mutex_lock(&sailboat_xr_mutex);
	budget = sailboat_xr_quota;
	if ((require_umr && !sailboat_xr_umr) || !sailboat_xr_ready()) {
		ret = -ENODEV;
		goto out;
	}
	if (!in && budget < PAGE_SIZE) {
		ret = -EDQUOT;
		goto out;
	}
	if (!in && sailboat_xr_take_stop(true)) {
		ret = 0;
		goto out;
	}
	ret = sailboat_xr_group_io(css, in, sync, percent, page, vec, &left, &budget);
	while (left && (in || budget >= PAGE_SIZE)) {
		rcu_read_lock();
		child = css_next_child(prev, css);
		while (child && !css_tryget_online(child))
			child = css_next_child(child, css);
		rcu_read_unlock();
		if (prev)
			css_put(prev);
		prev = child;
		if (!child)
			break;
		err = sailboat_xr_group_io(child, in, sync, percent, page, vec, &left, &budget);
		if (err)
			ret = err;
		cond_resched();
	}
	if (prev)
		css_put(prev);
out:
	mutex_unlock(&sailboat_xr_mutex);
	if (page)
		__free_page(page);
	kvfree(vec);
	return ret;
}

int sailboat_xr_memcg_io(struct cgroup_subsys_state *css, bool in,
			bool sync, unsigned int percent)
{
	return sailboat_xr_memcg_io_internal(css, in, sync, percent,
					    SAILBOAT_XR_BATCH, true);
}

int sailboat_xr_daemon_io(struct cgroup_subsys_state *css, unsigned int limit)
{
	return sailboat_xr_memcg_io_internal(css, false, true, 100, limit, false);
}

int sailboat_xr_control(bool quota, bool set, u64 *value)
{
	int ret = 0;

	mutex_lock(&sailboat_xr_mutex);
	if (quota) {
		if (set)
			sailboat_xr_quota = *value;
		else
			*value = sailboat_xr_quota;
	} else if (set) {
		if (*value > 1)
			ret = -EINVAL;
		else if (*value && !sailboat_xr_ready())
			ret = -ENODEV;
		else
			sailboat_xr_umr = *value;
	} else {
		*value = sailboat_xr_umr && sailboat_xr_ready();
	}
	mutex_unlock(&sailboat_xr_mutex);
	return ret;
}
#endif

'''


def build_steps():
    guard = "#ifdef CONFIG_ZRAM_XR_GROUP\n"
    lo_status = "\tif (lo->lo_offset != info->lo_offset ||\n"
    lo_clear = "\tlo->lo_state = Lo_rundown;\n\tmutex_unlock(&lo->lo_mutex);\n\n\treturn __loop_clr_fd(lo, false);"
    lo_simple = "\tswitch (cmd) {\n\tcase LOOP_SET_CAPACITY:\n\t\terr = loop_set_capacity(lo);"
    loop_guard = ("#ifdef CONFIG_ZRAM_XR_GROUP\n"
                  "\tif (lo->sailboat_xr_pinned) {\n"
                  "\t\tmutex_unlock(&lo->lo_mutex);\n"
                  "\t\treturn -EBUSY;\n\t}\n#endif\n")
    return [
        (KCONFIG, "config ZRAM_MEMORY_TRACKING\n",
         "# sailboat_xr_zram\nconfig ZRAM_XR_GROUP\n"
         '\tbool "HyperOS zram group writeback"\n'
         "\tdepends on ZRAM=y && ZRAM_WRITEBACK && BLK_DEV_LOOP=y\n"
         "\tdepends on ARM64_4K_PAGES && MEMCG && SWAP\n\n"
         "config ZRAM_MEMORY_TRACKING\n", True),
        (LOOP, "#include <linux/statfs.h>\n", "#include <linux/statfs.h>\n"
         "#ifdef CONFIG_ZRAM_XR_GROUP\n#include <linux/magic.h>\n#endif\n", True),
        (LOOP_H, "\tbool\t\t\tidr_visible;\n",
         "\tbool\t\t\tidr_visible;\n#ifdef CONFIG_ZRAM_XR_GROUP\n"
         "\tbool sailboat_xr_pinned;\n#endif\n", True),
        (LOOP, lo_status, "#ifdef CONFIG_ZRAM_XR_GROUP\n"
         "\tif (lo->sailboat_xr_pinned) {\n\t\terr = -EBUSY;\n"
         "\t\tgoto out_unlock;\n\t}\n#endif\n" + lo_status, True),
        (LOOP, lo_clear, loop_guard + lo_clear, True),
        (LOOP, lo_simple, loop_guard + lo_simple, True),
        (LOOP, "/*\n * And now the modules code and kernel interface.\n",
         _LOOP_API + "/*\n * And now the modules code and kernel interface.\n", True),
        (HEADER, "\tstruct file *backing_dev;\n",
         "#ifdef CONFIG_ZRAM_XR_GROUP\n\tbool sailboat_xr_enabled;\n#endif\n"
         "\tstruct file *backing_dev;\n", True),
        (ZRAM, "static ssize_t backing_dev_show(struct device *dev,\n",
         _SLOTS + _ENABLE + "static ssize_t backing_dev_show(struct device *dev,\n", True),
        (ZRAM, "\tbdev = zram->bdev;\n\tblkdev_put(bdev, FMODE_READ|FMODE_WRITE|FMODE_EXCL);",
         "\tbdev = zram->bdev;\n#ifdef CONFIG_ZRAM_XR_GROUP\n"
         "\tif (zram->sailboat_xr_enabled) {\n"
         "\t\tsailboat_xr_loop_pin(bdev, false);\n"
         "\t\tzram->sailboat_xr_enabled = false;\n\t}\n#endif\n"
         "\tblkdev_put(bdev, FMODE_READ|FMODE_WRITE|FMODE_EXCL);", True),
        (ZRAM, "\t&dev_attr_backing_dev.attr,\n",
         "\t&dev_attr_backing_dev.attr,\n#ifdef CONFIG_ZRAM_XR_GROUP\n"
         "\t&dev_attr_zgroup_enable.attr,\n#endif\n", True),
        (ZRAM, "\tif (threshold >= huge_class_size)\n\t\treturn -EINVAL;\n\n"
         "\tdown_read(&zram->init_lock);",
         "\tif (threshold >= huge_class_size)\n\t\treturn -EINVAL;\n\n"
         + guard + "\tif (READ_ONCE(zram->sailboat_xr_enabled))\n\t\treturn -EOPNOTSUPP;\n#endif\n"
         "\tdown_read(&zram->init_lock);", True),
        (ZRAM, "\tu64 num_recomp_pages = ULLONG_MAX;\n"
         "\tu32 mode = 0, threshold = 0;\n\tunsigned long index;\n\tssize_t ret;\n\n"
         "\targs = skip_spaces(buf);\n\twhile (*args) {\n\t\targs = next_arg(args, &param, &val);\n\n"
         "\t\tif (!val || !*val)\n\t\t\treturn -EINVAL;\n\n"
         "\t\tif (!strcmp(param, \"type\")) {\n"
         "\t\t\tif (!strcmp(val, \"idle\"))\n\t\t\t\tmode = RECOMPRESS_IDLE;\n"
         "\t\t\tif (!strcmp(val, \"huge\"))\n\t\t\t\tmode = RECOMPRESS_HUGE;\n"
         "\t\t\tif (!strcmp(val, \"huge_idle\"))\n"
         "\t\t\t\tmode = RECOMPRESS_IDLE | RECOMPRESS_HUGE;\n"
         "\t\t\tif (!mode)\n\t\t\t\treturn -EINVAL;\n\t\t\tcontinue;\n\t\t}\n\n"
         "\t\t/*\n\t\t * ABK stable_515_backport: 34efe1c3b688.  Same cap as the\n"
         "\t\t * synchronous node; here it bounds the number of queued jobs, which\n"
         "\t\t * is one job per attempted page.\n\t\t */\n"
         "\t\tif (!strcmp(param, \"max_pages\")) {\n"
         "\t\t\tret = kstrtoull(val, 10, &num_recomp_pages);\n"
         "\t\t\tif (ret)\n\t\t\t\treturn ret;\n\t\t\tcontinue;\n\t\t}\n\n"
         "\t\tif (!strcmp(param, \"threshold\")) {\n"
         "\t\t\tret = kstrtouint(val, 10, &threshold);\n"
         "\t\t\tif (ret)\n\t\t\t\treturn ret;\n\t\t\tcontinue;\n\t\t}\n\n"
         "\t\tif (!strcmp(param, \"algo\")) {\n\t\t\talgo = val;\n\t\t\tcontinue;\n\t\t}\n\t}\n\n"
         "\tif (threshold >= huge_class_size)\n\t\treturn -EINVAL;\n\n"
         "\tdown_read(&zram->init_lock);",
         "\tu64 num_recomp_pages = ULLONG_MAX;\n"
         "\tu32 mode = 0, threshold = 0;\n\tunsigned long index;\n\tssize_t ret;\n\n"
         "\targs = skip_spaces(buf);\n\twhile (*args) {\n\t\targs = next_arg(args, &param, &val);\n\n"
         "\t\tif (!val || !*val)\n\t\t\treturn -EINVAL;\n\n"
         "\t\tif (!strcmp(param, \"type\")) {\n"
         "\t\t\tif (!strcmp(val, \"idle\"))\n\t\t\t\tmode = RECOMPRESS_IDLE;\n"
         "\t\t\tif (!strcmp(val, \"huge\"))\n\t\t\t\tmode = RECOMPRESS_HUGE;\n"
         "\t\t\tif (!strcmp(val, \"huge_idle\"))\n"
         "\t\t\t\tmode = RECOMPRESS_IDLE | RECOMPRESS_HUGE;\n"
         "\t\t\tif (!mode)\n\t\t\t\treturn -EINVAL;\n\t\t\tcontinue;\n\t\t}\n\n"
         "\t\t/*\n\t\t * ABK stable_515_backport: 34efe1c3b688.  Same cap as the\n"
         "\t\t * synchronous node; here it bounds the number of queued jobs, which\n"
         "\t\t * is one job per attempted page.\n\t\t */\n"
         "\t\tif (!strcmp(param, \"max_pages\")) {\n"
         "\t\t\tret = kstrtoull(val, 10, &num_recomp_pages);\n"
         "\t\t\tif (ret)\n\t\t\t\treturn ret;\n\t\t\tcontinue;\n\t\t}\n\n"
         "\t\tif (!strcmp(param, \"threshold\")) {\n"
         "\t\t\tret = kstrtouint(val, 10, &threshold);\n"
         "\t\t\tif (ret)\n\t\t\t\treturn ret;\n\t\t\tcontinue;\n\t\t}\n\n"
         "\t\tif (!strcmp(param, \"algo\")) {\n\t\t\talgo = val;\n\t\t\tcontinue;\n\t\t}\n\t}\n\n"
         "\tif (threshold >= huge_class_size)\n\t\treturn -EINVAL;\n\n"
         + guard + "\tif (READ_ONCE(zram->sailboat_xr_enabled))\n\t\treturn -EOPNOTSUPP;\n#endif\n"
         "\tdown_read(&zram->init_lock);", True),
        (ZRAM, "\tint ret;\n\n\thandle_old = zram_get_handle(zram, index);",
         "\tint ret;\n\n" + guard
         + "\tif (READ_ONCE(zram->sailboat_xr_enabled))\n\t\treturn -EOPNOTSUPP;\n#endif\n"
         "\thandle_old = zram_get_handle(zram, index);", True),
    ] + slot_steps() + control_steps()


def slot_steps():
    guard = "#ifdef CONFIG_ZRAM_XR_GROUP\n"
    refs = '''	if (zram->sailboat_xr_refs &&
	    !refcount_dec_and_test(&zram->sailboat_xr_refs[blk_idx]))
		return;
'''
    alloc = '''	if (zram->sailboat_xr_enabled) {
		zram->sailboat_xr_slots = vzalloc(array_size(num_pages,
						 sizeof(*zram->sailboat_xr_slots)));
		zram->sailboat_xr_refs = kvcalloc(zram->nr_pages,
						 sizeof(*zram->sailboat_xr_refs), GFP_KERNEL);
		if (!zram->sailboat_xr_slots || !zram->sailboat_xr_refs) {
			vfree(zram->sailboat_xr_slots);
			kvfree(zram->sailboat_xr_refs);
			zram->sailboat_xr_slots = NULL;
			zram->sailboat_xr_refs = NULL;
			zs_destroy_pool(zram->mem_pool);
			vfree(zram->table);
			zram->table = NULL;
			return false;
		}
	}
'''
    free = '''	vfree(zram->sailboat_xr_slots);
	zram->sailboat_xr_slots = NULL;
	kvfree(zram->sailboat_xr_refs);
	zram->sailboat_xr_refs = NULL;
	xa_destroy(&zram->sailboat_xr_groups);
'''
    done = "\tzram_set_element(zram, index, req->blk_idx);\nout:\n"
    free_sig = "static void zram_free_page(struct zram *zram, size_t index)\n"
    free_end = "\n/*\n * Reads (decompresses if needed) a page from zspool (zsmalloc)."
    recomp = "\tzram_free_page(zram, index);\n\tzram_set_handle(zram, index, handle_new);"
    written = "\t\tzram_set_obj_size(zram, index, comp_len);\n\t}\n\tzram_slot_unlock(zram, index);"
    read_decl = "static int abk_zram_bvec_read(struct zram *zram, struct page *page,"
    read_dispatch = "\tif (!zram->wb_compressed)\n\t\treturn __zram_bvec_read(zram, page, index, bio, partial_io);"
    reset_branch = "\tzram->limit_pages = 0;\n\n\tif (!init_done(zram)) {\n"
    reset_unlocked = "\tup_write(&zram->init_lock);\n\t/* I/O operation under all of CPU are done so let's free */"
    reset_locked = '''	if (zram->sailboat_xr_enabled) {
		wait_event(sailboat_xr_read_wait, !atomic_read(&zram->sailboat_xr_reads));
		zram_meta_free(zram, disksize);
		memset(&zram->stats, 0, sizeof(zram->stats));
		zram_destroy_comps(zram);
		reset_bdev(zram);
		up_write(&zram->init_lock);
		return;
	}
'''
    return [
        (ZRAM, '#include "zram_drv.h"\n', guard + '#include <linux/memcontrol.h>\n'
         '#include <linux/refcount.h>\n#include <linux/swap.h>\n'
         'int sailboat_xr_loop_pin(struct block_device *bdev, unsigned long pages);\n'
         '#endif\n\n#include "zram_drv.h"\n', True),
        (HEADER, "\tbool sailboat_xr_enabled;\n", "\tbool sailboat_xr_enabled;\n"
         "\tbool sailboat_xr_prev_compressed;\n\tstruct xarray sailboat_xr_groups;\n"
         "\tspinlock_t sailboat_xr_lock;\n\tatomic_t sailboat_xr_reads;\n"
         "\tstruct sailboat_xr_slot *sailboat_xr_slots;\n\trefcount_t *sailboat_xr_refs;\n", True),
        (ZRAM, "\t\tif (!ret)\n\t\t\tzram->sailboat_xr_enabled = !!value;\n",
         "\t\tif (!ret) {\n\t\t\tif (value) {\n"
         "\t\t\t\tzram->sailboat_xr_prev_compressed = zram->wb_compressed;\n"
         "\t\t\t\tzram->wb_compressed = true;\n\t\t\t} else {\n"
         "\t\t\t\tzram->wb_compressed = zram->sailboat_xr_prev_compressed;\n"
         "\t\t\t}\n\t\t\tzram->sailboat_xr_enabled = !!value;\n\t\t}\n", True),
        (ZRAM, "\t\tzram->sailboat_xr_enabled = false;\n",
         "\t\tzram->sailboat_xr_enabled = false;\n"
         "\t\tzram->wb_compressed = zram->sailboat_xr_prev_compressed;\n", True),
        (ZRAM, "\tzram->wb_compressed = val;\n", guard
         + "\tif (zram->sailboat_xr_enabled) {\n\t\tup_write(&zram->init_lock);\n"
         "\t\treturn -EBUSY;\n\t}\n#endif\n\tzram->wb_compressed = val;\n", True),
        (ZRAM, "\tatomic64_inc(&zram->stats.bd_count);\n\treturn blk_idx;", guard
         + "\tif (zram->sailboat_xr_refs)\n\t\trefcount_set(&zram->sailboat_xr_refs[blk_idx], 1);\n#endif\n"
         "\tatomic64_inc(&zram->stats.bd_count);\n\treturn blk_idx;", True),
        (ZRAM, "\twas_set = test_and_clear_bit(blk_idx, zram->bitmap);", guard + refs
         + "#endif\n\twas_set = test_and_clear_bit(blk_idx, zram->bitmap);", True),
        (ZRAM, "\tzs_destroy_pool(zram->mem_pool);\n\tvfree(zram->table);",
         guard + free + "#endif\n\tzs_destroy_pool(zram->mem_pool);\n\tvfree(zram->table);", True),
        (ZRAM, "\tif (!huge_class_size)\n\t\thuge_class_size = zs_huge_class_size(zram->mem_pool);",
         guard + alloc + "#endif\n\tif (!huge_class_size)\n\t\thuge_class_size = zs_huge_class_size(zram->mem_pool);", True),
        (ZRAM, free_sig + "{\n\tunsigned long handle;\n",
         guard + "static void sailboat_xr_free_page(struct zram *zram, size_t index, bool keep_group)\n"
         "#else\n" + free_sig + "#endif\n{\n\tunsigned long handle;\n\n"
         + guard + "\tif (!keep_group)\n\t\tsailboat_xr_untrack(zram, index);\n#endif\n", True),
        (ZRAM, free_end, "\n" + guard + free_sig
         + "{\n\tsailboat_xr_free_page(zram, index, false);\n}\n#endif\n" + free_end, True),
        (ZRAM, recomp, guard + "\tsailboat_xr_free_page(zram, index, true);\n#else\n"
         "\tzram_free_page(zram, index);\n#endif\n\tzram_set_handle(zram, index, handle_new);", True),
        (ZRAM, written, "\t\tzram_set_obj_size(zram, index, comp_len);\n\t}\n" + guard
         + "\tif (zram->sailboat_xr_slots) {\n"
         "\t\tstruct cgroup_subsys_state *css = sailboat_xr_owner(zram, bvec, index, bio);\n\n"
         "\t\tif (css) {\n\t\t\tsailboat_xr_track(zram, index, css, flags == ZRAM_SAME);\n"
         "\t\t\tcss_put(css);\n\t\t}\n\t}\n#endif\n\tzram_slot_unlock(zram, index);", True),
        (ZRAM, done, "\tzram_set_element(zram, index, req->blk_idx);\n" + guard
         + "\tsailboat_xr_move_slot(zram, index, true);\n#endif\nout:\n", True),
        (ZRAM, read_decl, _XR_READ + read_decl, True),
        (ZRAM, read_dispatch, guard + "\tif (zram->sailboat_xr_slots)\n"
         "\t\treturn sailboat_xr_bvec_read(zram, page, index, bio, partial_io);\n#endif\n" + read_dispatch, True),
        (ZRAM, "\tvec = *bvec;\n\tif (is_partial_io(bvec)) {", guard
         + "\tif (zram->sailboat_xr_slots && is_partial_io(bvec))\n\t\treturn -EOPNOTSUPP;\n#endif\n"
         "\tvec = *bvec;\n\tif (is_partial_io(bvec)) {", True),
        (ZRAM, "static struct zram_wb_ctl *init_wb_ctl(struct zram *zram)\n",
         "static struct zram_wb_ctl *init_wb_ctl(unsigned int batch_size)\n", True),
        (ZRAM, "\tfor (i = 0; i < zram->wb_batch_size; i++) {\n",
         "\tfor (i = 0; i < batch_size; i++) {\n", True),
        (ZRAM, "\twb_ctl = init_wb_ctl(zram);\n", guard
         + "\tif (zram->sailboat_xr_enabled) {\n\t\tret = -EBUSY;\n"
         "\t\tgoto release_init_lock;\n\t}\n#endif\n\twb_ctl = init_wb_ctl(zram->wb_batch_size);\n", True),
        (ZRAM, reset_branch, reset_branch + guard
         + "\t\treset_bdev(zram);\n#endif\n", True),
        (ZRAM, reset_unlocked, guard + reset_locked + "#endif\n" + reset_unlocked, True),
        (ZRAM, "\tif (abk_zram_disksize_1to1) {\n", "\tif (abk_zram_disksize_1to1\n"
         + guard + "\t    && !READ_ONCE(zram->sailboat_xr_enabled) /* sailboat_xr_preserve_disksize */\n#endif\n\t) {\n", True),
        (ZRAM, "\tret = idr_alloc(&zram_index_idr, zram, 0, 0, GFP_KERNEL);\n", guard
         + "\txa_init(&zram->sailboat_xr_groups);\n\tspin_lock_init(&zram->sailboat_xr_lock);\n"
         "\tatomic_set(&zram->sailboat_xr_reads, 0);\n#endif\n"
         "\tret = idr_alloc(&zram_index_idr, zram, 0, 0, GFP_KERNEL);\n", True),
        (ZRAM, "struct zram_work {\n", _OPERATIONS + "struct zram_work {\n", True),
    ]


MEMCG = "mm/memcontrol.c"

_MEMCG = r'''#ifdef CONFIG_ZRAM_XR_GROUP
int sailboat_xr_memcg_io(struct cgroup_subsys_state *css, bool in,
			bool sync, unsigned int percent);
int sailboat_xr_control(bool quota, bool set, u64 *value);
void sailboat_xr_stats_snapshot(struct cgroup_subsys_state *css, u64 *ram, u64 *wb, u64 *faults);
void sailboat_xr_stats_release(struct cgroup_subsys_state *css);
bool sailboat_xr_take_stop(bool writeback);
bool sailboat_xr_daemon_gate(struct cgroup_subsys_state *css, unsigned int budget);
bool sailboat_xr_daemon_ready(void);
int sailboat_xr_daemon_io(struct cgroup_subsys_state *css, unsigned int limit);
static void sailboat_xr_daemon_tick(struct work_struct *work);

/* sailboat_xr_mctrl: stop writes do not take the writeback mutex. */
static atomic_t sailboat_xr_stop_mask = ATOMIC_INIT(0);

bool sailboat_xr_take_stop(bool writeback)
{
	unsigned int bit = writeback ? 2 : 1;

	return atomic_fetch_andnot(bit, &sailboat_xr_stop_mask) & bit;
}

static u64 sailboat_xr_stop_read(struct cgroup_subsys_state *css, struct cftype *cft)
{
	return atomic_read(&sailboat_xr_stop_mask);
}

static int sailboat_xr_stop_write(struct cgroup_subsys_state *css,
				  struct cftype *cft, u64 value)
{
	if (value > 3)
		return -EINVAL;
	atomic_set(&sailboat_xr_stop_mask, value);
	return 0;
}

static int sailboat_xr_mctrl_show(struct seq_file *m, void *v)
{
	struct cgroup_subsys_state *css = seq_css(m);
	struct mem_cgroup *memcg = mem_cgroup_from_css(css);
	u64 comp, wb, faults;
	unsigned long anon, file, refault;

	mem_cgroup_flush_stats_ratelimited();
	anon = memcg_page_state(memcg, NR_ACTIVE_ANON) +
	       memcg_page_state(memcg, NR_INACTIVE_ANON);
	file = memcg_page_state(memcg, NR_ACTIVE_FILE) +
	       memcg_page_state(memcg, NR_INACTIVE_FILE);
	refault = memcg_page_state(memcg, WORKINGSET_REFAULT_FILE);
	sailboat_xr_stats_snapshot(css, &comp, &wb, &faults);
	seq_printf(m, "nr_anon: %lu\nnr_file: %lu\nfile_refault: %lu\n", anon, file, refault);
	seq_printf(m, "comp_pages: %llu\ncomp_fault: %llu\nwb_pages: %llu\n", comp, faults, wb);
	return 0;
}

/* sailboat_xr_zram: legacy UMMS v2 controls on the v1 memory hierarchy. */
static int sailboat_xr_parse(char *buf, unsigned int *values, unsigned int nr)
{
	unsigned int i;

	for (i = 0; i < nr; i++) {
		char *word;

		buf = skip_spaces(buf);
		word = strsep(&buf, " \t\r\n");
		if (kstrtouint(word, 10, &values[i]) || (!buf && i + 1 != nr))
			return -EINVAL;
	}
	return buf && *skip_spaces(buf) ? -EINVAL : 0;
}

static ssize_t sailboat_xr_reclaim(struct kernfs_open_file *of, char *buf,
				   size_t nbytes, loff_t off)
{
	struct mem_cgroup *memcg = mem_cgroup_from_css(of_css(of));
	unsigned int options = MEMCG_RECLAIM_PROACTIVE;
	unsigned long wanted, batch, reclaimed;
	unsigned int values[3], mode, mib, batch_mib;
	int swappiness = 200;
	u64 enabled;

	if (sailboat_xr_parse(buf, values, ARRAY_SIZE(values)))
		return -EINVAL;
	mode = values[0];
	mib = values[1];
	batch_mib = values[2];
	if (mode > 3 || batch_mib > mib || mib > 1024)
		return -EINVAL;
	sailboat_xr_control(false, false, &enabled);
	if (!enabled || css_is_dying(&memcg->css))
		return -ENODEV;
	if (mode < 2)
		options |= MEMCG_RECLAIM_MAY_SWAP;
	wanted = (unsigned long)mib << (20 - PAGE_SHIFT);
	batch = (unsigned long)(batch_mib ? batch_mib : 4) << (20 - PAGE_SHIFT);
	while (wanted && !signal_pending(current) && !sailboat_xr_take_stop(false)) {
		reclaimed = try_to_free_mem_cgroup_pages(memcg, min(wanted, batch),
				 GFP_KERNEL, options, &swappiness);
		if (!reclaimed)
			break;
		wanted -= min(wanted, reclaimed);
		cond_resched();
	}
	return nbytes;
}

static ssize_t sailboat_xr_swapout_write(struct kernfs_open_file *of, char *buf,
					 size_t nbytes, loff_t off)
{
	unsigned int values[2];
	int ret;

	if (sailboat_xr_parse(buf, values, ARRAY_SIZE(values)) || values[0] > 100 || values[1] > 1)
		return -EINVAL;
	ret = sailboat_xr_memcg_io(of_css(of), false, values[1], values[0]);
	return ret ? ret : nbytes;
}

static int sailboat_xr_swapin_write(struct cgroup_subsys_state *css,
				    struct cftype *cft, u64 value)
{
	if (value > 100)
		return -EINVAL;
	return sailboat_xr_memcg_io(css, true, false, value);
}

static u64 sailboat_xr_control_read(struct cgroup_subsys_state *css, struct cftype *cft)
{
	u64 value;

	sailboat_xr_control(cft->private, false, &value);
	return value;
}

static int sailboat_xr_control_write(struct cgroup_subsys_state *css,
				     struct cftype *cft, u64 value)
{
	return sailboat_xr_control(cft->private, true, &value);
}

/* sailboat_xr_daemon: opt-in, bounded and skipped while native reclaim is pressured. */
#define SAILBOAT_XR_DAEMON_MAX 512
static DEFINE_SPINLOCK(sailboat_xr_daemon_lock);
static bool sailboat_xr_daemon_enabled;
static u32 sailboat_xr_daemon_interval = 5000;
static u32 sailboat_xr_daemon_budget = 128;
static DECLARE_DELAYED_WORK(sailboat_xr_daemon_work, sailboat_xr_daemon_tick);

static void sailboat_xr_daemon_tick(struct work_struct *work)
{
	struct mem_cgroup *memcg;
	struct zone *zone;
	unsigned int budget = READ_ONCE(sailboat_xr_daemon_budget);
	u64 quota;
	int swappiness = 200;
	unsigned long flags;
	bool enabled;

	if (!READ_ONCE(sailboat_xr_daemon_enabled))
		return;
	if (sailboat_xr_take_stop(false) || sailboat_xr_take_stop(true))
		goto out;
	for_each_zone(zone) {
		if (zone_page_state(zone, NR_FREE_PAGES) < low_wmark_pages(zone))
			goto out;
	}
	if (!sailboat_xr_daemon_ready())
		goto out;
	sailboat_xr_control(true, false, &quota);
	if (quota < PAGE_SIZE)
		goto out;
	for_each_mem_cgroup_tree(memcg, root_mem_cgroup) {
		if (!READ_ONCE(sailboat_xr_daemon_enabled))
			continue;
		if (sailboat_xr_take_stop(false) || sailboat_xr_take_stop(true))
			continue;
		if (memcg == root_mem_cgroup || css_is_dying(&memcg->css))
			continue;
		mem_cgroup_flush_stats_ratelimited();
		if (!sailboat_xr_daemon_gate(&memcg->css, budget))
			continue;
		if (try_to_free_mem_cgroup_pages(memcg, budget, GFP_KERNEL,
				MEMCG_RECLAIM_PROACTIVE | MEMCG_RECLAIM_MAY_SWAP,
				&swappiness))
			sailboat_xr_daemon_io(&memcg->css, budget);
		cond_resched();
	}
out:
	spin_lock_irqsave(&sailboat_xr_daemon_lock, flags);
	enabled = READ_ONCE(sailboat_xr_daemon_enabled);
	if (enabled)
		mod_delayed_work(system_unbound_wq, &sailboat_xr_daemon_work,
				 msecs_to_jiffies(READ_ONCE(sailboat_xr_daemon_interval)));
	spin_unlock_irqrestore(&sailboat_xr_daemon_lock, flags);
}

static u64 sailboat_xr_daemon_read(struct cgroup_subsys_state *css, struct cftype *cft)
{
	switch (cft->private) {
	case 2:
		return READ_ONCE(sailboat_xr_daemon_enabled);
	case 3:
		return READ_ONCE(sailboat_xr_daemon_interval);
	default:
		return READ_ONCE(sailboat_xr_daemon_budget);
	}
}

static int sailboat_xr_daemon_write(struct cgroup_subsys_state *css,
				    struct cftype *cft, u64 value)
{
	unsigned long flags;
	bool old;

	if (cft->private == 2) {
		if (value > 1)
			return -EINVAL;
		if (value && !sailboat_xr_daemon_ready())
			return -ENODEV;
		spin_lock_irqsave(&sailboat_xr_daemon_lock, flags);
		old = sailboat_xr_daemon_enabled;
		WRITE_ONCE(sailboat_xr_daemon_enabled, value);
		if (value && !old)
			queue_delayed_work(system_unbound_wq, &sailboat_xr_daemon_work, 0);
		spin_unlock_irqrestore(&sailboat_xr_daemon_lock, flags);
		if (old && !value)
			cancel_delayed_work_sync(&sailboat_xr_daemon_work);
		return 0;
	}
	if (cft->private == 3) {
		if (value < 100 || value > 60000)
			return -EINVAL;
		spin_lock_irqsave(&sailboat_xr_daemon_lock, flags);
		WRITE_ONCE(sailboat_xr_daemon_interval, value);
		if (sailboat_xr_daemon_enabled)
			mod_delayed_work(system_unbound_wq, &sailboat_xr_daemon_work,
					 msecs_to_jiffies(value));
		spin_unlock_irqrestore(&sailboat_xr_daemon_lock, flags);
		return 0;
	}
	if (value < 1 || value > SAILBOAT_XR_DAEMON_MAX)
		return -EINVAL;
	WRITE_ONCE(sailboat_xr_daemon_budget, value);
	return 0;
}
#endif

'''

_XR_CFTYPES = '''#ifdef CONFIG_ZRAM_XR_GROUP
	{ .name = "mctrl.stat", .seq_show = sailboat_xr_mctrl_show },
	{ .name = "xswapd.stop_swap", .flags = CFTYPE_ONLY_ON_ROOT,
	  .read_u64 = sailboat_xr_stop_read, .write_u64 = sailboat_xr_stop_write },
	{ .name = "xswapd.reclaim", .write = sailboat_xr_reclaim },
	{ .name = "xswapd.swapout", .write = sailboat_xr_swapout_write },
	{ .name = "xswapd.swapin", .write_u64 = sailboat_xr_swapin_write },
	{ .name = "xswapd.quota", .private = 1,
	  .read_u64 = sailboat_xr_control_read, .write_u64 = sailboat_xr_control_write },
	{ .name = "xswapd.umrenable",
	  .read_u64 = sailboat_xr_control_read, .write_u64 = sailboat_xr_control_write },
	{ .name = "xswapd.enable", .flags = CFTYPE_ONLY_ON_ROOT, .private = 2,
	  .read_u64 = sailboat_xr_daemon_read, .write_u64 = sailboat_xr_daemon_write },
	{ .name = "xswapd.interval", .flags = CFTYPE_ONLY_ON_ROOT, .private = 3,
	  .read_u64 = sailboat_xr_daemon_read, .write_u64 = sailboat_xr_daemon_write },
	{ .name = "xswapd.budget", .flags = CFTYPE_ONLY_ON_ROOT, .private = 4,
	  .read_u64 = sailboat_xr_daemon_read, .write_u64 = sailboat_xr_daemon_write },
#endif
'''


def control_steps():
    legacy = "static struct cftype mem_cgroup_legacy_files[] = {\n"
    decl = "/* ABK stable_515_backport: Batch 10-4 cgroup-v1 proactive reclaim.\n"
    free = ("static void mem_cgroup_css_free(struct cgroup_subsys_state *css)\n"
            "{\n\tstruct mem_cgroup *memcg = mem_cgroup_from_css(css);\n"
            "\tint __maybe_unused i;\n")
    return [(MEMCG, "#include <linux/memcontrol.h>\n", "#include <linux/memcontrol.h>\n"
             "#ifdef CONFIG_ZRAM_XR_GROUP\n#include <linux/workqueue.h>\n"
             "#include <linux/vmstat.h>\n#endif\n", True),
            (MEMCG, decl, _MEMCG + decl, True),
            (MEMCG, legacy + "\t{\n", legacy + _XR_CFTYPES + "\t{\n", True),
            (MEMCG, free, free + "\n#ifdef CONFIG_ZRAM_XR_GROUP\n"
             "\tsailboat_xr_stats_release(css);\n#endif\n", True)]


def _apply(ctx):
    try:
        zram = ctx.read(ZRAM)
    except FileNotFoundError:
        return "blocked_by_shape", f"{ZRAM}: file absent"
    if "static int sailboat_xr_swapin_slot(" in zram:
        return "already_present", "XR group writeback graft already applied"
    status, _, detail = apply_steps(ctx, build_steps())
    return status or "blocked_by_shape", detail


def build_groups(group):
    return [group("xr_zram_group_writeback", "HyperOS memcg v1 group writeback and readback",
                  ["HyperOS zgroup_enable and xswapd ABIs"],
                  [ZRAM, HEADER, KCONFIG, LOOP, LOOP_H, MEMCG], _apply)]
