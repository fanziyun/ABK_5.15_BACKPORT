from __future__ import annotations

import re
import sys
from pathlib import Path

from abk_backport_engine import GraftContext

CONFIG = "SAIL_DYNAMIC_READAHEAD"
SOURCE = "mm/dynamic_readahead.c"
PAYLOAD = Path(__file__).resolve().parents[1] / "files" / SOURCE
MARKER = b"/* sailboat_dynamic_readahead */"
SENTINEL = "sailboat_dynamic_readahead: new file created by the module; delete on rollback\n"
KCONFIG = """# sailboat_dynamic_readahead
config SAIL_DYNAMIC_READAHEAD
	tristate "Sailboat HyperOS dynamic readahead"
	depends on ANDROID_VENDOR_HOOKS && TRACEPOINTS && CPUSETS && SYSFS
"""
KBUILD = "obj-$(CONFIG_SAIL_DYNAMIC_READAHEAD) += dynamic_readahead.o # sailboat_dynamic_readahead\n"
WM_ANCHOR = "EXPORT_SYMBOL_GPL(si_mem_available);\n"
WM_BLOCK = """
/* sailboat_dynamic_readahead */
#if IS_ENABLED(CONFIG_SAIL_DYNAMIC_READAHEAD)
bool sail_dra_is_lowmem(void);
bool sail_dra_is_lowmem(void)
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
#if IS_MODULE(CONFIG_SAIL_DYNAMIC_READAHEAD)
EXPORT_SYMBOL_GPL(sail_dra_is_lowmem);
#endif
#endif
"""
HOOKS = {
    "android_vh_ra_tuning_max_page": "mm/readahead.c",
    "android_vh_tune_mmap_readaround": "mm/filemap.c",
    "android_vh_should_fault_around": "mm/memory.c",
}
LEGACY = {
    "mm/readahead.c": ("abk_dra_init", "abk_dra_is_background_task()"),
    "mm/memory.c": ("sailboat_fault_around_app_policy", "abk_fa_adjust("),
    "mm/Kconfig": ("config ABK_DYNAMIC_READAHEAD",),
}


def _path(root, rel):
    p = root / rel
    backup = p.with_name(p.name + ".abk-orig")
    for target in (p, backup):
        if target.resolve() != target or (target.exists() and not target.is_file()):
            raise ValueError(f"redirected or non-regular target: {target}")
    return p


def overlay(common_dir, defconfig, mode, *, preflight=False):
    if mode not in ("n", "m", "y"):
        raise ValueError("SAIL_515_DYNAMIC_READAHEAD must be n, m or y")
    root = Path(common_dir).absolute()
    if root.resolve(strict=True) != root:
        raise ValueError("redirected common directory")
    for rel, tokens in LEGACY.items():
        path = _path(root, rel)
        if path.is_file():
            text = path.read_bytes()
            if any(token.encode() in text for token in tokens):
                raise ValueError(f"legacy dynamic readahead graft in {rel}; start from a clean tree")

    target = _path(root, SOURCE)
    backup = target.with_name(target.name + ".abk-orig")
    kbuild = _path(root, "mm/Makefile")
    if mode == "n" and not target.exists() and not backup.exists():
        if kbuild.is_file() and b"dynamic_readahead.o" in kbuild.read_bytes():
            raise ValueError("conflicting dynamic_readahead Kbuild entry")
        return "disabled"

    cfg_path = Path(defconfig).absolute()
    cfg = cfg_path.relative_to(root).as_posix()
    if not _path(root, cfg).is_file():
        raise ValueError("a regular defconfig under common is required")
    ctx = GraftContext(root, "", "android13-5.15", cfg_path)
    config_text = ctx.read("mm/Kconfig")
    build_text = ctx.read("mm/Makefile")
    wm_text = ctx.read("mm/page_alloc.c")
    parts = (KCONFIG in config_text, KBUILD in build_text,
             WM_ANCHOR + WM_BLOCK in wm_text, target.exists(), backup.exists())
    if any(parts) and not all(parts):
        raise ValueError("foreign or partially installed dynamic_readahead")
    installed = all(parts)
    if (len(re.findall(r"^config SAIL_DYNAMIC_READAHEAD\b", config_text, re.M)) != int(installed)
            or build_text.count("dynamic_readahead.o") != int(installed)
            or wm_text.count("bool sail_dra_is_lowmem(void)\n{") != int(installed)
            or wm_text.count(WM_ANCHOR) != 1):
        raise ValueError("conflicting dynamic_readahead anchors")
    original_payload = target.read_bytes() if installed else b""
    if installed and (backup.read_bytes() != SENTINEL.encode()
                      or MARKER not in original_payload):
        raise ValueError("foreign dynamic_readahead source")
    for rel in ("mm/Kconfig", "mm/page_alloc.c"):
        _path(root, rel)
    header = ctx.read("include/trace/hooks/mm.h")
    exports = ctx.read("drivers/android/vendor_hooks.c")
    for hook, caller in HOOKS.items():
        if (f"DECLARE_HOOK({hook}," not in header
                or f"EXPORT_TRACEPOINT_SYMBOL_GPL({hook});" not in exports
                or ctx.read(caller).count(f"trace_{hook}(") != 1):
            raise ValueError(f"missing or ambiguous hook: {hook}")
    payload = PAYLOAD.read_bytes()
    if MARKER not in payload:
        raise ValueError("invalid dynamic_readahead payload")
    if preflight:
        return "ready"

    if not installed:
        backup.write_bytes(SENTINEL.encode())
        target.write_bytes(payload)
        ctx.write("mm/Kconfig", config_text.rstrip("\n") + "\n\n" + KCONFIG)
        ctx.write("mm/Makefile", build_text.rstrip("\n") + "\n\n" + KBUILD)
        ctx.write("mm/page_alloc.c", wm_text.replace(WM_ANCHOR, WM_ANCHOR + WM_BLOCK, 1))
    elif original_payload != payload:
        target.write_bytes(payload)
    ctx.enable_configs([(CONFIG, mode)])
    return mode


if __name__ == "__main__":
    try:
        phase, *args = sys.argv[1:]
        if phase not in ("check", "apply"):
            raise ValueError("expected check or apply")
        result = overlay(*args, preflight=phase == "check")
        if phase == "apply":
            print(f"[Sailboat] dynamic_readahead: {result}")
    except (OSError, ValueError) as exc:
        sys.exit(f"dynamic_readahead overlay: {exc}")
