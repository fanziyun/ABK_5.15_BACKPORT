// SPDX-License-Identifier: GPL-2.0-only
/* Copyright (c) 2020-2022 Oplus. */
/* sailboat_dynamic_readahead */
#include <linux/bitmap.h>
#include <linux/cgroup.h>
#include <linux/cred.h>
#include <linux/fs.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/pagemap.h>
#include <linux/sched/rt.h>
#include <trace/hooks/mm.h>

#define SAIL_DRA_UID_BASE	10000U
#define SAIL_DRA_UID_BITS	512U

bool sail_dra_is_lowmem(void);

static bool sail_dra_enable __read_mostly = true;
static bool sail_dra_ready;
static DECLARE_BITMAP(sail_dra_fault_bitmap, SAIL_DRA_UID_BITS);
static DEFINE_MUTEX(sail_dra_fault_lock);

static bool sail_dra_is_background(void)
{
	char name[sizeof("/background")];
	struct cgroup *cgrp, *parent;
	bool background = false;

	if (rt_task(current))
		return false;
	rcu_read_lock();
	cgrp = task_css(current, cpuset_cgrp_id)->cgroup;
	parent = cgroup_parent(cgrp);
	if (parent && kernfs_path_from_node(cgrp->kn, parent->kn,
					    name, sizeof(name)) == sizeof(name) - 1)
		background = !strcmp(name, "/background");
	rcu_read_unlock();
	return background;
}

static bool sail_dra_should_shrink(void)
{
	return smp_load_acquire(&sail_dra_ready) && READ_ONCE(sail_dra_enable) &&
	       sail_dra_is_lowmem() && sail_dra_is_background();
}

static void sail_dra_adjust_readahead(void *data, struct readahead_control *ractl,
				      unsigned long *max_pages)
{
	if (sail_dra_should_shrink())
		*max_pages = min_t(unsigned long, *max_pages, ractl->ra->ra_pages / 2);
}

static void sail_dra_adjust_readaround(void *data, unsigned int ra_pages,
				       pgoff_t pgoff, pgoff_t *start,
				       unsigned int *size, unsigned int *async_size)
{
	unsigned int window;

	if (!sail_dra_should_shrink())
		return;
	window = ra_pages / 2;
	*start = pgoff - min_t(pgoff_t, pgoff, window / 2);
	*size = window;
	*async_size = window / 4;
}

static void sail_dra_adjust_fault_around(void *data, struct vm_fault *vmf,
					 bool *should_around)
{
	unsigned int index;
	uid_t uid;

	if (!*should_around || !smp_load_acquire(&sail_dra_ready))
		return;
	uid = from_kuid(&init_user_ns, current_uid());
	if (uid == (uid_t)-1)
		return;
	index = uid % SAIL_DRA_UID_BASE;
	if (uid < SAIL_DRA_UID_BASE ||
	    (index < SAIL_DRA_UID_BITS && test_bit(index, sail_dra_fault_bitmap)))
		*should_around = false;
}

static int sail_dra_fault_set(const char *value, const struct kernel_param *kp)
{
	unsigned int uid, index;
	unsigned long bit;
	int ret;

	if (!smp_load_acquire(&sail_dra_ready))
		return -ENODEV;
	ret = kstrtouint(value, 10, &uid);
	if (ret)
		return ret;
	index = uid % SAIL_DRA_UID_BASE;
	if (uid && uid < SAIL_DRA_UID_BASE)
		return -EINVAL;
	if (index >= SAIL_DRA_UID_BITS)
		return -ENOSPC;

	mutex_lock(&sail_dra_fault_lock);
	if (uid)
		set_bit(index, sail_dra_fault_bitmap);
	else
		for_each_set_bit(bit, sail_dra_fault_bitmap, SAIL_DRA_UID_BITS)
			clear_bit(bit, sail_dra_fault_bitmap);
	mutex_unlock(&sail_dra_fault_lock);
	return 0;
}

static int sail_dra_fault_get(char *buf, const struct kernel_param *kp)
{
	unsigned long bit;
	int len = 0;

	if (!smp_load_acquire(&sail_dra_ready))
		return -ENODEV;
	mutex_lock(&sail_dra_fault_lock);
	for_each_set_bit(bit, sail_dra_fault_bitmap, SAIL_DRA_UID_BITS)
		len += scnprintf(buf + len, PAGE_SIZE - len, "%u\n",
				 SAIL_DRA_UID_BASE + (unsigned int)bit);
	mutex_unlock(&sail_dra_fault_lock);
	return len;
}

static const struct kernel_param_ops sail_dra_fault_ops = {
	.set = sail_dra_fault_set,
	.get = sail_dra_fault_get,
};

module_param_named(enable, sail_dra_enable, bool, 0600);
module_param_cb(fault_around, &sail_dra_fault_ops, NULL, 0660);

static int __init sail_dra_init(void)
{
	int ret;

	ret = register_trace_android_vh_ra_tuning_max_page(sail_dra_adjust_readahead, NULL);
	if (ret)
		goto fail;
	ret = register_trace_android_vh_tune_mmap_readaround(sail_dra_adjust_readaround, NULL);
	if (ret)
		goto unregister_readahead;
	ret = register_trace_android_vh_should_fault_around(sail_dra_adjust_fault_around, NULL);
	if (ret)
		goto unregister_readaround;

	smp_store_release(&sail_dra_ready, true);
	return 0;

unregister_readaround:
	unregister_trace_android_vh_tune_mmap_readaround(sail_dra_adjust_readaround, NULL);
unregister_readahead:
	unregister_trace_android_vh_ra_tuning_max_page(sail_dra_adjust_readahead, NULL);
	tracepoint_synchronize_unregister();
fail:
	pr_err("dynamic_readahead: hook registration failed: %d\n", ret);
	return ret;
}

static void __exit sail_dra_exit(void)
{
	smp_store_release(&sail_dra_ready, false);
	unregister_trace_android_vh_should_fault_around(sail_dra_adjust_fault_around, NULL);
	unregister_trace_android_vh_tune_mmap_readaround(sail_dra_adjust_readaround, NULL);
	unregister_trace_android_vh_ra_tuning_max_page(sail_dra_adjust_readahead, NULL);
	tracepoint_synchronize_unregister();
}

module_init(sail_dra_init);
module_exit(sail_dra_exit);
MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("Sailboat HyperOS dynamic readahead");
