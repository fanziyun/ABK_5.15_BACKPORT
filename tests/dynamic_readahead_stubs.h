#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned int uid_t;
typedef unsigned long pgoff_t;
struct kernel_param;
struct kernel_param_ops {
    int (*set)(const char *, const struct kernel_param *);
    int (*get)(char *, const struct kernel_param *);
};
struct vm_fault;
struct file_ra_state { unsigned int ra_pages; };
struct readahead_control { struct file_ra_state *ra; };
struct kernfs_node { const char *name; };
struct cgroup { struct kernfs_node *kn; struct cgroup *parent; };
struct cgroup_subsys_state { struct cgroup *cgroup; };

#define PAGE_SIZE 4096
#define __read_mostly
#define DEFINE_MUTEX(lock) int lock
#define mutex_lock(lock) ((void)(lock))
#define mutex_unlock(lock) ((void)(lock))
#define DECLARE_BITMAP(name, size) bool name[size]
#define for_each_set_bit(bit, bitmap, size) \
    for ((bit) = 0; (bit) < (size); (bit)++) if ((bitmap)[bit])
#define test_bit(index, bitmap) ((bitmap)[index])
#define set_bit(index, bitmap) ((bitmap)[index] = true)
#define clear_bit(index, bitmap) ((bitmap)[index] = false)
#define rcu_read_lock() ((void)0)
#define rcu_read_unlock() ((void)0)
#define READ_ONCE(x) (x)
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p, value) (*(p) = (value))
#define __init
#define __exit
#define module_param_named(name, var, type, mode)
#define module_param_cb(name, ops, data, mode)
#define module_init(fn)
#define module_exit(fn)
#define MODULE_LICENSE(value)
#define MODULE_DESCRIPTION(value)
#define pr_err(...) (++fake_errors)
#define min_t(type, a, b) ((type)(a) < (type)(b) ? (type)(a) : (type)(b))
#define scnprintf snprintf
#define rt_task(task) fake_rt
#define from_kuid(ns, uid) (uid)
#define current_uid() fake_uid
#define task_css(task, id) (&fake_css)

static bool fake_rt, fake_lowmem;
static bool sail_dra_ready;
static int fake_fail_at, fake_errors, fake_syncs;
static int fake_hooks, fake_registers, fake_unregisters, fake_order[3];

static int fake_register(int hook)
{
    assert(!sail_dra_ready);
    assert(hook == fake_registers++);
    if (hook == fake_fail_at)
        return -ENOMEM;
    fake_hooks |= 1 << hook;
    return 0;
}

static void fake_unregister(int hook)
{
    assert(!sail_dra_ready);
    assert(fake_hooks & (1 << hook));
    assert(fake_unregisters < 3);
    fake_order[fake_unregisters++] = hook;
    fake_hooks &= ~(1 << hook);
}

static void tracepoint_synchronize_unregister(void)
{
    assert(!sail_dra_ready && fake_hooks == 0);
    fake_syncs++;
}

#define register_trace_android_vh_ra_tuning_max_page(cb, ctx) fake_register(0)
#define register_trace_android_vh_tune_mmap_readaround(cb, ctx) fake_register(1)
#define register_trace_android_vh_should_fault_around(cb, ctx) fake_register(2)
#define unregister_trace_android_vh_ra_tuning_max_page(cb, ctx) fake_unregister(0)
#define unregister_trace_android_vh_tune_mmap_readaround(cb, ctx) fake_unregister(1)
#define unregister_trace_android_vh_should_fault_around(cb, ctx) fake_unregister(2)

static uid_t fake_uid;
static struct kernfs_node fake_node, fake_parent_node;
static struct cgroup fake_parent = { &fake_parent_node, NULL };
static struct cgroup fake_group = { &fake_node, &fake_parent };
static struct cgroup_subsys_state fake_css = { &fake_group };

static struct cgroup *cgroup_parent(struct cgroup *cg)
{
    return cg->parent;
}

static int kernfs_path_from_node(struct kernfs_node *node, struct kernfs_node *parent,
                                char *buf, size_t len)
{
    assert(parent == &fake_parent_node);
    return snprintf(buf, len, "/%s", node->name);
}

bool sail_dra_is_lowmem(void)
{
    return fake_lowmem;
}

static int kstrtouint(const char *value, unsigned int base, unsigned int *uid)
{
    char *end;
    unsigned long n;

    if (*value == '-')
        return -EINVAL;
    errno = 0;
    n = strtoul(value, &end, base);
    if (end == value || (*end != '\0' && strcmp(end, "\n") != 0))
        return -EINVAL;
    if (errno || n > UINT_MAX)
        return -ERANGE;
    *uid = (unsigned int)n;
    return 0;
}
