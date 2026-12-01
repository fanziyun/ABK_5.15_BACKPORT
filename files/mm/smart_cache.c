// SPDX-License-Identifier: GPL-2.0-only
/* sailboat_smart_cache */
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/init.h>
#include <linux/jiffies.h>
#include <linux/kobject.h>
#include <linux/kstrtox.h>
#include <linux/limits.h>
#include <linux/list.h>
#include <linux/mm.h>
#include <linux/mmzone.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/pagemap.h>
#include <linux/printk.h>
#include <linux/rcupdate.h>
#include <linux/slab.h>
#include <linux/spinlock.h>
#include <linux/string.h>
#include <linux/sysfs.h>
#include <linux/vmstat.h>
#include <linux/xarray.h>
#include <trace/hooks/mm.h>
#include <trace/hooks/vmscan.h>

#ifdef CONFIG_ZRAM_XR_GROUP
extern u64 sailboat_xr_policy_level(struct mem_cgroup *memcg);
#endif

#define SAIL_SC_MAX_LEVEL		3U
#define SAIL_SC_MAX_REQUESTS		(PAGE_SIZE / 4 + 1)

struct sail_sc_inode_entry {
	struct list_head retired;
	struct inode *inode;
	u8 level;
};

struct sail_sc_request {
	unsigned int fd;
	struct inode *inode;
	struct sail_sc_inode_entry *new;
	struct sail_sc_inode_entry *old;
	u8 level;
};

static DEFINE_XARRAY(sail_sc_pages);
static DEFINE_XARRAY(sail_sc_inodes);
static DEFINE_MUTEX(sail_sc_policy_lock);
static bool sail_sc_enable __read_mostly;
static bool sail_sc_debug_log_enable __read_mostly;
static unsigned int sail_sc_ratio __read_mostly;
static unsigned int sail_sc_refault_distance __read_mostly;
static struct kobject *sail_sc_kobj;

static void sail_sc_should_reclaim(void *data, struct page *page, bool *skip)
{
	struct address_space *mapping;
	struct sail_sc_inode_entry *inode_entry;
	void *page_entry;

	if (*skip || !READ_ONCE(sail_sc_enable))
		return;
	mapping = page_mapping(page);
	if (!mapping || !mapping->host)
		return;
	rcu_read_lock();
	if (!READ_ONCE(sail_sc_enable))
		goto out;
	inode_entry = xa_load(&sail_sc_inodes, (unsigned long)mapping->host);
	if (!inode_entry)
		goto out;
	page_entry = xa_load(&sail_sc_pages, (unsigned long)page);
	if (!page_entry || !xa_is_value(page_entry) ||
	    xa_to_value(page_entry) != inode_entry->level)
		xa_store(&sail_sc_pages, (unsigned long)page,
			 xa_mk_value(inode_entry->level), GFP_NOWAIT);
	*skip = true;
out:
	rcu_read_unlock();
	if (*skip && READ_ONCE(sail_sc_debug_log_enable))
		pr_info_ratelimited("smart_cache: protect page=%px\n", page);
}

#ifdef CONFIG_ZRAM_XR_GROUP
static bool sail_sc_below_high_wmark(void)
{
	static DEFINE_SPINLOCK(lock);
	static unsigned long threshold, last_refresh;
	unsigned long now = jiffies;
	unsigned long stamp = READ_ONCE(last_refresh);

	if ((!stamp || time_after_eq(now, stamp + HZ)) && spin_trylock(&lock)) {
		struct zone *zone;
		unsigned long pages = 0;

		stamp = last_refresh;
		if (!stamp || time_after_eq(now, stamp + HZ)) {
			for_each_zone(zone)
				pages += high_wmark_pages(zone);
			WRITE_ONCE(threshold, pages);
			WRITE_ONCE(last_refresh, now);
		}
		spin_unlock(&lock);
	}
	return global_zone_page_state(NR_FREE_PAGES) < READ_ONCE(threshold);
}

static void sail_sc_shrink_node_memcgs(void *data, struct mem_cgroup *memcg,
				       bool *skip)
{
	u64 level;

	if (*skip || !READ_ONCE(sail_sc_enable))
		return;
	level = sailboat_xr_policy_level(memcg);
	if (level < SAIL_SC_MAX_LEVEL &&
	    !(level == 2 && sail_sc_below_high_wmark()))
		return;
	*skip = true;
	if (READ_ONCE(sail_sc_debug_log_enable))
		pr_info_ratelimited("smart_cache: skip memcg level=%llu\n",
				    (unsigned long long)level);
}
#endif

static void sail_sc_page_free(void *data, struct page *page)
{
	rcu_read_lock();
	if (READ_ONCE(sail_sc_enable))
		xa_erase(&sail_sc_pages, (unsigned long)page);
	rcu_read_unlock();
}

static void sail_sc_page_add(void *data, struct address_space *mapping,
			     struct page *page, pgoff_t offset)
{
	struct sail_sc_inode_entry *entry;
	unsigned long key;

	rcu_read_lock();
	if (!READ_ONCE(sail_sc_enable) || !mapping || !mapping->host)
		goto out;
	key = (unsigned long)mapping->host;
	entry = xa_load(&sail_sc_inodes, key);
	if (entry)
		xa_store(&sail_sc_pages, (unsigned long)page,
			 xa_mk_value(entry->level), GFP_NOWAIT);
	else
		xa_erase(&sail_sc_pages, (unsigned long)page);
out:
	rcu_read_unlock();
}

static void sail_sc_release_retired(struct list_head *retired)
{
	struct sail_sc_inode_entry *entry, *next;

	if (list_empty(retired))
		return;
	synchronize_rcu();
	list_for_each_entry_safe(entry, next, retired, retired) {
		iput(entry->inode);
		kfree(entry);
	}
}

static void sail_sc_clear_locked(struct list_head *retired)
{
	struct sail_sc_inode_entry *entry;
	unsigned long index;

	WRITE_ONCE(sail_sc_enable, false);
	synchronize_rcu();
	xa_for_each(&sail_sc_inodes, index, entry) {
		xa_erase(&sail_sc_inodes, index);
		list_add_tail(&entry->retired, retired);
	}
	xa_destroy(&sail_sc_pages);
}

static int sail_sc_parse_uint(const char **text, unsigned int *value)
{
	const char *p = *text;
	unsigned int result = 0;

	if (*p < '0' || *p > '9')
		return -EINVAL;
	do {
		unsigned int digit = *p - '0';

		if (result > (UINT_MAX - digit) / 10)
			return -EINVAL;
		result = result * 10 + digit;
		p++;
	} while (*p >= '0' && *p <= '9');
	*text = p;
	*value = result;
	return 0;
}

static bool sail_sc_space(char ch)
{
	return ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' ||
	       ch == '\f' || ch == '\v';
}

static int sail_sc_parse_requests(const char *buf,
				  struct sail_sc_request *requests,
				  unsigned int *nr_requests)
{
	const char *p = buf;
	unsigned int nr = 0;

	while (*p) {
		unsigned int fd, level;

		while (sail_sc_space(*p))
			p++;
		if (!*p)
			break;
		if (*p == ',' || sail_sc_parse_uint(&p, &fd) || *p != '-')
			return -EINVAL;
		p++;
		if (sail_sc_parse_uint(&p, &level) || !level ||
		    level > SAIL_SC_MAX_LEVEL || fd > INT_MAX)
			return -EINVAL;
		if (nr >= SAIL_SC_MAX_REQUESTS)
			return -EINVAL;
		requests[nr].fd = fd;
		requests[nr].inode = NULL;
		requests[nr].new = NULL;
		requests[nr].old = NULL;
		requests[nr].level = level;
		nr++;

		while (sail_sc_space(*p))
			p++;
		if (*p == ',') {
			p++;
			while (sail_sc_space(*p))
				p++;
			if (!*p || *p == ',')
				return -EINVAL;
		} else if (*p && (*p < '0' || *p > '9')) {
			return -EINVAL;
		}
	}
	if (!nr)
		return -EINVAL;
	*nr_requests = nr;
	return 0;
}

static void sail_sc_free_requests(struct sail_sc_request *requests,
				  unsigned int nr)
{
	unsigned int i;

	for (i = 0; i < nr; i++) {
		kfree(requests[i].new);
		if (requests[i].inode)
			iput(requests[i].inode);
	}
	kfree(requests);
}

static int sail_sc_apply_requests(struct sail_sc_request *requests,
				  unsigned int nr)
{
	struct list_head retired = LIST_HEAD_INIT(retired);
	unsigned int i;
	int ret = 0;

	for (i = 0; i < nr; i++) {
		requests[i].new = kzalloc(sizeof(*requests[i].new), GFP_KERNEL);
		if (!requests[i].new) {
			ret = -ENOMEM;
			goto free_requests;
		}
		requests[i].new->inode = requests[i].inode;
		requests[i].new->level = requests[i].level;
	}

	mutex_lock(&sail_sc_policy_lock);
	for (i = 0; i < nr; i++) {
		requests[i].old = xa_store(&sail_sc_inodes,
					  (unsigned long)requests[i].inode,
					  requests[i].new, GFP_KERNEL);
		if (xa_is_err(requests[i].old)) {
			unsigned int j;

			ret = xa_err(requests[i].old);
			for (j = i; j > 0; j--) {
				unsigned long key =
					(unsigned long)requests[j - 1].inode;
				void *restored;

				if (requests[j - 1].old)
					restored = xa_store(&sail_sc_inodes, key,
							    requests[j - 1].old,
							    GFP_KERNEL);
				else
					restored = xa_erase(&sail_sc_inodes, key);
				WARN_ON_ONCE(xa_is_err(restored));
			}
			mutex_unlock(&sail_sc_policy_lock);
			synchronize_rcu();
			goto free_requests;
		}
	}
	mutex_unlock(&sail_sc_policy_lock);

	for (i = 0; i < nr; i++) {
		if (requests[i].old)
			list_add_tail(&requests[i].old->retired, &retired);
	}
	kfree(requests);
	sail_sc_release_retired(&retired);
	return 0;

free_requests:
	sail_sc_free_requests(requests, nr);
	return ret;
}

static ssize_t sail_sc_file_store(struct kobject *kobj,
				  struct kobj_attribute *attr, const char *buf,
				  size_t count)
{
	struct sail_sc_request *requests;
	char *copy;
	unsigned int i, nr = 0;
	int ret;

	if (!count)
		return -EINVAL;
	if (count > PAGE_SIZE)
		return -E2BIG;
	copy = kmalloc(count + 1, GFP_KERNEL);
	if (!copy)
		return -ENOMEM;
	memcpy(copy, buf, count);
	copy[count] = '\0';
	if (memchr(copy, '\0', count)) {
		kfree(copy);
		return -EINVAL;
	}
	requests = kcalloc(SAIL_SC_MAX_REQUESTS, sizeof(*requests), GFP_KERNEL);
	if (!requests) {
		kfree(copy);
		return -ENOMEM;
	}
	ret = sail_sc_parse_requests(copy, requests, &nr);
	kfree(copy);
	if (ret)
		goto free_requests;

	for (i = 0; i < nr; i++) {
		struct fd fd = fdget(requests[i].fd);
		struct inode *inode;

		if (!fd.file)
			goto invalid;
		inode = file_inode(fd.file);
		if (!S_ISREG(inode->i_mode)) {
			fdput(fd);
			ret = -EINVAL;
			goto free_requests;
		}
		requests[i].inode = igrab(inode);
		if (!requests[i].inode) {
			fdput(fd);
			ret = -ENOENT;
			goto free_requests;
		}
		fdput(fd);
	}
	return sail_sc_apply_requests(requests, nr);

invalid:
	ret = -EINVAL;
free_requests:
	sail_sc_free_requests(requests, nr);
	return ret;
}

static ssize_t sail_sc_enable_show(struct kobject *kobj,
				   struct kobj_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%d\n", READ_ONCE(sail_sc_enable));
}

static ssize_t sail_sc_enable_store(struct kobject *kobj,
				    struct kobj_attribute *attr, const char *buf,
				    size_t count)
{
	struct list_head retired = LIST_HEAD_INIT(retired);
	bool enable;
	int ret;

	ret = kstrtobool(buf, &enable);
	if (ret)
		return ret;
	mutex_lock(&sail_sc_policy_lock);
	if (enable) {
		WRITE_ONCE(sail_sc_enable, true);
	} else {
		sail_sc_clear_locked(&retired);
	}
	mutex_unlock(&sail_sc_policy_lock);
	sail_sc_release_retired(&retired);
	return count;
}

static ssize_t sail_sc_ratio_show(struct kobject *kobj,
				  struct kobj_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%u\n", READ_ONCE(sail_sc_ratio));
}

static ssize_t sail_sc_ratio_store(struct kobject *kobj,
				   struct kobj_attribute *attr, const char *buf,
				   size_t count)
{
	unsigned int value;
	int ret = kstrtouint(buf, 0, &value);

	if (ret)
		return ret;
	WRITE_ONCE(sail_sc_ratio, value);
	return count;
}

static ssize_t sail_sc_refault_distance_show(struct kobject *kobj,
					     struct kobj_attribute *attr,
					     char *buf)
{
	return sysfs_emit(buf, "%u\n", READ_ONCE(sail_sc_refault_distance));
}

static ssize_t sail_sc_refault_distance_store(struct kobject *kobj,
					      struct kobj_attribute *attr,
					      const char *buf, size_t count)
{
	unsigned int value;
	int ret = kstrtouint(buf, 0, &value);

	if (ret)
		return ret;
	WRITE_ONCE(sail_sc_refault_distance, value);
	return count;
}

static ssize_t sail_sc_debug_log_enable_show(struct kobject *kobj,
					     struct kobj_attribute *attr,
					     char *buf)
{
	return sysfs_emit(buf, "%d\n", READ_ONCE(sail_sc_debug_log_enable));
}

static ssize_t sail_sc_debug_log_enable_store(struct kobject *kobj,
					      struct kobj_attribute *attr,
					      const char *buf, size_t count)
{
	bool enable;
	int ret = kstrtobool(buf, &enable);

	if (ret)
		return ret;
	WRITE_ONCE(sail_sc_debug_log_enable, enable);
	return count;
}

static struct kobj_attribute sail_sc_enable_attr =
	__ATTR(enable, 0644, sail_sc_enable_show, sail_sc_enable_store);
static struct kobj_attribute sail_sc_file_attr =
	__ATTR(file, 0200, NULL, sail_sc_file_store);
static struct kobj_attribute sail_sc_ratio_attr =
	__ATTR(ratio, 0644, sail_sc_ratio_show, sail_sc_ratio_store);
static struct kobj_attribute sail_sc_refault_distance_attr =
	__ATTR(refault_distance, 0644, sail_sc_refault_distance_show,
	       sail_sc_refault_distance_store);
static struct kobj_attribute sail_sc_debug_log_enable_attr =
	__ATTR(debug_log_enable, 0644, sail_sc_debug_log_enable_show,
	       sail_sc_debug_log_enable_store);

static struct attribute *sail_sc_attrs[] = {
	&sail_sc_enable_attr.attr,
	&sail_sc_file_attr.attr,
	&sail_sc_ratio_attr.attr,
	&sail_sc_refault_distance_attr.attr,
	&sail_sc_debug_log_enable_attr.attr,
	NULL,
};

static const struct attribute_group sail_sc_attr_group = {
	.attrs = sail_sc_attrs,
};

static int __init sail_sc_init(void)
{
	int ret;

	ret = register_trace_android_vh_filemap_add_to_page_cache(
		sail_sc_page_add, NULL);
	if (ret)
		goto fail;
	ret = register_trace_android_vh_mm_free_page(sail_sc_page_free, NULL);
	if (ret)
		goto unregister_filemap;
	ret = register_trace_android_vh_smart_cache_should_reclaim(
		sail_sc_should_reclaim, NULL);
	if (ret)
		goto unregister_free;
#ifdef CONFIG_ZRAM_XR_GROUP
	ret = register_trace_android_vh_shrink_node_memcgs(
		sail_sc_shrink_node_memcgs, NULL);
	if (ret)
		goto unregister_should_reclaim;
#endif

	sail_sc_kobj = kobject_create_and_add("smart_cache", kernel_kobj);
	if (!sail_sc_kobj) {
		ret = -ENOMEM;
#ifdef CONFIG_ZRAM_XR_GROUP
		goto unregister_memcg;
#else
		goto unregister_should_reclaim;
#endif
	}
	ret = sysfs_create_group(sail_sc_kobj, &sail_sc_attr_group);
	if (ret)
		goto put_kobj;
	return 0;

put_kobj:
	kobject_put(sail_sc_kobj);
#ifdef CONFIG_ZRAM_XR_GROUP
unregister_memcg:
	unregister_trace_android_vh_shrink_node_memcgs(
		sail_sc_shrink_node_memcgs, NULL);
#endif
unregister_should_reclaim:
	unregister_trace_android_vh_smart_cache_should_reclaim(
		sail_sc_should_reclaim, NULL);
unregister_free:
	unregister_trace_android_vh_mm_free_page(sail_sc_page_free, NULL);
unregister_filemap:
	unregister_trace_android_vh_filemap_add_to_page_cache(sail_sc_page_add, NULL);
	tracepoint_synchronize_unregister();
fail:
	return ret;
}

module_init(sail_sc_init);
MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("Sailboat HyperOS SmartCache page protection");
