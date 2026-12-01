from __future__ import annotations

from abk_backport_engine import apply_steps

ZRAM_C = "drivers/block/zram/zram_drv.c"
MEMCG_C = "mm/memcontrol.c"

T = True

_STATS_ANCHOR = "\tu64 ram_pages, wb_pages, faults, daemon_faults, same_pages;\n};\n"
_STATS_NEW = ("\tu64 ram_pages, wb_pages, faults, daemon_faults, same_pages;\n"
              "\t/* sailboat_xr_mctrl_policy: private per-CSS policy state. */\n"
              "\tu64 level, max, score, comp_ratio, wb_ratio;\n"
              "\tchar name[64];\n};\n")

_ACCESSOR_ANCHOR = "bool sailboat_xr_daemon_gate(struct cgroup_subsys_state *css, unsigned int budget)\n"
_ACCESSORS = r'''/* sailboat_xr_mctrl_policy: accessors keep the stats type private to zram. */
u64 sailboat_xr_policy_get(struct cgroup_subsys_state *css, unsigned int field)
{
	struct sailboat_xr_stats *stats;
	unsigned long flags;
	u64 value = 0;

	rcu_read_lock();
	stats = xa_load(&sailboat_xr_css_stats, css->serial_nr);
	if (stats) {
		spin_lock_irqsave(&stats->lock, flags);
		switch (field) {
		case 5:
			value = stats->level;
			break;
		case 6:
			value = stats->max;
			break;
		case 7:
			value = stats->score;
			break;
		case 8:
			value = stats->comp_ratio;
			break;
		case 9:
			value = stats->wb_ratio;
			break;
		}
		spin_unlock_irqrestore(&stats->lock, flags);
	}
	rcu_read_unlock();
	return value;
}

int sailboat_xr_policy_set(struct cgroup_subsys_state *css, unsigned int field,
			   u64 value)
{
	struct sailboat_xr_stats *stats;
	unsigned long flags;

	stats = sailboat_xr_stats_get(css);
	if (!stats)
		return -ENOMEM;
	spin_lock_irqsave(&stats->lock, flags);
	switch (field) {
	case 5:
		stats->level = value;
		break;
	case 6:
		stats->max = value;
		break;
	case 7:
		stats->score = value;
		break;
	case 8:
		stats->comp_ratio = value;
		break;
	case 9:
		stats->wb_ratio = value;
		break;
	default:
		spin_unlock_irqrestore(&stats->lock, flags);
		sailboat_xr_stats_put(stats);
		return -EINVAL;
	}
	spin_unlock_irqrestore(&stats->lock, flags);
	sailboat_xr_stats_put(stats);
	return 0;
}

u64 sailboat_xr_policy_level(struct mem_cgroup *memcg)
{
	return memcg ? sailboat_xr_policy_get(&memcg->css, 5) : 0;
}

int sailboat_xr_name_get(struct cgroup_subsys_state *css, char *buf, size_t size)
{
	struct sailboat_xr_stats *stats;
	unsigned long flags;

	if (!buf || !size)
		return -EINVAL;
	buf[0] = '\0';
	rcu_read_lock();
	stats = xa_load(&sailboat_xr_css_stats, css->serial_nr);
	if (stats) {
		spin_lock_irqsave(&stats->lock, flags);
		strscpy(buf, stats->name, size);
		spin_unlock_irqrestore(&stats->lock, flags);
	}
	rcu_read_unlock();
	return 0;
}

int sailboat_xr_name_set(struct cgroup_subsys_state *css, const char *name,
			 size_t nbytes)
{
	struct sailboat_xr_stats *stats;
	unsigned long flags;

	if (!name || !*name)
		return -EINVAL;
	stats = sailboat_xr_stats_get(css);
	if (!stats)
		return -ENOMEM;
	if (nbytes >= sizeof(stats->name)) {
		sailboat_xr_stats_put(stats);
		return -EINVAL;
	}
	spin_lock_irqsave(&stats->lock, flags);
	strscpy(stats->name, name, sizeof(stats->name));
	spin_unlock_irqrestore(&stats->lock, flags);
	sailboat_xr_stats_put(stats);
	return 0;
}

'''

_DECL_ANCHOR = ("int sailboat_xr_memcg_io(struct cgroup_subsys_state *css, bool in,\n"
                "\t\t\tbool sync, unsigned int percent);\n"
                "int sailboat_xr_control(bool quota, bool set, u64 *value);\n")
_DECL_NEW = ("int sailboat_xr_memcg_io(struct cgroup_subsys_state *css, bool in,\n"
             "\t\t\tbool sync, unsigned int percent);\n"
             "/* sailboat_xr_mctrl_policy */\n"
             "u64 sailboat_xr_policy_level(struct mem_cgroup *memcg);\n"
             "u64 sailboat_xr_policy_get(struct cgroup_subsys_state *css, unsigned int field);\n"
             "int sailboat_xr_policy_set(struct cgroup_subsys_state *css, unsigned int field, u64 value);\n"
             "int sailboat_xr_name_get(struct cgroup_subsys_state *css, char *buf, size_t size);\n"
             "int sailboat_xr_name_set(struct cgroup_subsys_state *css, const char *name, size_t nbytes);\n"
             "int sailboat_xr_control(bool quota, bool set, u64 *value);\n")

_WRAPPER_ANCHOR = ("\tWRITE_ONCE(sailboat_xr_daemon_budget, value);\n"
                   "\treturn 0;\n}\n#endif\n")
_WRAPPERS = r'''/* sailboat_xr_mctrl_policy: v1 cftype wrappers. */
static u64 sailboat_xr_policy_read(struct cgroup_subsys_state *css,
				   struct cftype *cft)
{
	return sailboat_xr_policy_get(css, cft->private);
}

static int sailboat_xr_policy_write(struct cgroup_subsys_state *css,
				    struct cftype *cft, u64 value)
{
	return sailboat_xr_policy_set(css, cft->private, value);
}

static int sailboat_xr_name_show(struct seq_file *m, void *v)
{
	char name[64];
	int ret;

	ret = sailboat_xr_name_get(seq_css(m), name, sizeof(name));
	if (!ret && name[0])
		seq_printf(m, "%s\n", name);
	return ret;
}

static ssize_t sailboat_xr_name_write(struct kernfs_open_file *of, char *buf,
				      size_t nbytes, loff_t off)
{
	char *name = strim(buf);
	int ret;

	if (!*name || nbytes >= 64)
		return -EINVAL;
	ret = sailboat_xr_name_set(of_css(of), name, nbytes);
	return ret ? ret : nbytes;
}
'''
_WRAPPER_NEW = ("\tWRITE_ONCE(sailboat_xr_daemon_budget, value);\n"
                "\treturn 0;\n}\n" + _WRAPPERS + "#endif\n")

_CFTYPES_ANCHOR = ('\t{ .name = "mctrl.stat", .seq_show = sailboat_xr_mctrl_show },\n'
                   '\t{ .name = "xswapd.stop_swap", .flags = CFTYPE_ONLY_ON_ROOT,\n')
_CFTYPES_NEW = ('\t{ .name = "mctrl.stat", .seq_show = sailboat_xr_mctrl_show },\n'
                '\t/* sailboat_xr_mctrl_policy */\n'
                '\t{ .name = "mctrl.level", .private = 5,\n'
                '\t  .read_u64 = sailboat_xr_policy_read, .write_u64 = sailboat_xr_policy_write },\n'
                '\t{ .name = "mctrl.max", .private = 6,\n'
                '\t  .read_u64 = sailboat_xr_policy_read, .write_u64 = sailboat_xr_policy_write },\n'
                '\t{ .name = "mctrl.score", .private = 7,\n'
                '\t  .read_u64 = sailboat_xr_policy_read, .write_u64 = sailboat_xr_policy_write },\n'
                '\t{ .name = "mctrl.comp_ratio", .private = 8,\n'
                '\t  .read_u64 = sailboat_xr_policy_read, .write_u64 = sailboat_xr_policy_write },\n'
                '\t{ .name = "mctrl.wb_ratio", .private = 9,\n'
                '\t  .read_u64 = sailboat_xr_policy_read, .write_u64 = sailboat_xr_policy_write },\n'
                '\t{ .name = "mctrl.name", .seq_show = sailboat_xr_name_show,\n'
                '\t  .write = sailboat_xr_name_write },\n'
                '\t{ .name = "xswapd.stop_swap", .flags = CFTYPE_ONLY_ON_ROOT,\n')


def build_steps():
    return [
        (ZRAM_C, _STATS_ANCHOR, _STATS_NEW, T),
        (ZRAM_C, _ACCESSOR_ANCHOR, _ACCESSORS + _ACCESSOR_ANCHOR, T),
        (MEMCG_C, _DECL_ANCHOR, _DECL_NEW, T),
        (MEMCG_C, _WRAPPER_ANCHOR, _WRAPPER_NEW, T),
        (MEMCG_C, _CFTYPES_ANCHOR, _CFTYPES_NEW, T),
    ]


def build_groups(patch_group):
    return [
        patch_group(
            "xr_mctrl_policy",
            "HyperOS memcg v1 mctrl policy and package-name ABI",
            ["sailboat_xr_mctrl_policy"],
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
        return "blocked_by_shape", "XR mctrl source file absent"
    if ("u64 sailboat_xr_policy_get(" in zram
            and "static u64 sailboat_xr_policy_read(" in memcg
            and '"mctrl.level"' in memcg):
        return "already_present", "XR mctrl policy graft already applied"
    status, _, detail = apply_steps(ctx, build_steps())
    return status or "blocked_by_shape", detail
