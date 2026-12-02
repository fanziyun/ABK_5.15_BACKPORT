ZRAM_C = "drivers/block/zram/zram_drv.c"
ZRAM_H = "drivers/block/zram/zram_drv.h"

_STATS = "\tatomic64_t compr_data_size;\t/* compressed size of pages stored */\n"
_SHOW = """#ifdef CONFIG_ARM64_4K_PAGES
/* sailboat_zram_comp_size_stats: match the HyperOS diagnostic ABI. */
static ssize_t comp_size_stats_show(struct device *dev,
\t\t\t\t    struct device_attribute *attr, char *buf)
{
\tstruct zram *zram = dev_to_disk(dev)->private_data;
\tu64 n[4];
\tint i;

\tdown_read(&zram->init_lock);
\tfor (i = 0; i < ARRAY_SIZE(n); i++)
\t\tn[i] = atomic64_read(&zram->stats.comp_size_stats[i]);
\tup_read(&zram->init_lock);

\treturn sysfs_emit(buf,
\t\t\t  "pages_exact_4k: %llu\\npages_3k_to_4k: %llu\\n"
\t\t\t  "pages_2k_to_3k: %llu\\npages_below_2k: %llu\\ntotal: %llu\\n",
\t\t\t  n[0], n[1], n[2], n[3], n[0] + n[1] + n[2] + n[3]);
}

static DEVICE_ATTR_RO(comp_size_stats);
#endif
"""

_COUNT = """#ifdef CONFIG_ARM64_4K_PAGES
\tif (comp_len == 4096)
\t\tatomic64_inc(&zram->stats.comp_size_stats[0]);
\telse if (comp_len >= 3072)
\t\tatomic64_inc(&zram->stats.comp_size_stats[1]);
\telse if (comp_len >= 2048)
\t\tatomic64_inc(&zram->stats.comp_size_stats[2]);
\telse
\t\tatomic64_inc(&zram->stats.comp_size_stats[3]);
#endif

"""
_THRESHOLD = "\tif (comp_len >= huge_class_size)\n\t\tcomp_len = PAGE_SIZE;\n"
_SHOW_ANCHOR = "static DEVICE_ATTR_RO(io_stat);\nstatic DEVICE_ATTR_RO(mm_stat);\n"
_ATTR_ANCHOR = "\t&dev_attr_io_stat.attr,\n\t&dev_attr_mm_stat.attr,\n"


def build_steps():
    return [
        (ZRAM_H, _STATS, _STATS + "#ifdef CONFIG_ARM64_4K_PAGES\n"
         "\tatomic64_t comp_size_stats[4];\n#endif\n", True),
        (ZRAM_C, _SHOW_ANCHOR, _SHOW + "\n" + _SHOW_ANCHOR, True),
        (ZRAM_C, _THRESHOLD, _COUNT + _THRESHOLD, True),
        (ZRAM_C, _ATTR_ANCHOR, _ATTR_ANCHOR + "#ifdef CONFIG_ARM64_4K_PAGES\n"
         "\t&dev_attr_comp_size_stats.attr,\n#endif\n", True),
    ]
