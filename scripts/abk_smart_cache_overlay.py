from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

from abk_backport_engine import GraftContext

CONFIG = "SMART_CACHE"
SOURCE = "mm/smart_cache.c"
VMSCAN_HEADER = "include/trace/hooks/vmscan.h"
PAYLOAD = Path(__file__).resolve().parents[1] / "files" / SOURCE
PAYLOAD_SHA256 = "a3d35f8439c6908480b778c2bb9557ddb33670b211b1fef873e7974588f633a4"
MARKER = b"/* sailboat_smart_cache */"
SENTINEL = "sailboat_smart_cache: new file created by the module; delete on rollback\n"
KCONFIG_ANCHOR = "\nendmenu\n"
KCONFIG = """# sailboat_smart_cache
config SMART_CACHE
\tbool "HyperOS SmartCache page protection"
\tdepends on ANDROID_VENDOR_HOOKS && SYSFS && MEMCG
\tdefault n
"""
KBUILD_ANCHOR = "obj-$(CONFIG_GENERIC_IOREMAP) += ioremap.o\n"
KBUILD = "obj-$(CONFIG_SMART_CACHE) += smart_cache.o # sailboat_smart_cache\n"
HOOK_DECL_ANCHOR = """DECLARE_HOOK(android_vh_mm_free_page,
\tTP_PROTO(struct page *page),
\tTP_ARGS(page));
"""
HOOK_DECL_BLOCK = """
/* sailboat_smart_cache */
DECLARE_HOOK(android_vh_smart_cache_should_reclaim,
\tTP_PROTO(struct page *page, bool *skip),
\tTP_ARGS(page, skip));
"""
MEMCG_DECL_ANCHOR = """DECLARE_HOOK(android_vh_mem_cgroup_charge,
\tTP_PROTO(struct page *page, struct mem_cgroup **memcg),
\tTP_ARGS(page, memcg));
"""
MEMCG_DECL = """DECLARE_HOOK(android_vh_shrink_node_memcgs,
\tTP_PROTO(struct mem_cgroup *memcg, bool *skip),
\tTP_ARGS(memcg, skip));
"""
MEMCG_DECL_BLOCK = "\n/* sailboat_smart_cache: missing memcg hook declaration */\n" + MEMCG_DECL
MEMCG_HOOK_DECL = "DECLARE_HOOK(android_vh_shrink_node_memcgs,"
MEMCG_HOOK_EXPORT = "EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_shrink_node_memcgs);"
MEMCG_HOOK_CALL = "trace_android_vh_shrink_node_memcgs("
HOOK_EXPORT_ANCHOR = "EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_mm_free_page);\n"
HOOK_EXPORT_BLOCK = """/* sailboat_smart_cache */
EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_smart_cache_should_reclaim);
"""
HOOK_CALL_ANCHOR = """\t\ttrace_android_vh_shrink_page_lock_owner_set(page);

\t\tVM_BUG_ON_PAGE(PageActive(page), page);

\t\tnr_pages = compound_nr(page);
"""
HOOK_CALL_BLOCK = """\t\ttrace_android_vh_shrink_page_lock_owner_set(page);

\t\tVM_BUG_ON_PAGE(PageActive(page), page);

\t\t{
\t\t\tbool skip = false;

\t\t\t/* sailboat_smart_cache: page locked; current inode policy before references/unmap/pageout. */
\t\t\ttrace_android_vh_smart_cache_should_reclaim(page, &skip);
\t\t\tif (skip)
\t\t\t\tgoto keep_locked;
\t\t}

\t\tnr_pages = compound_nr(page);
"""
FILEMAP_DECL = """DECLARE_HOOK(android_vh_filemap_add_to_page_cache,
\tTP_PROTO(struct address_space *mapping, struct page *page,
\t\tpgoff_t offset),
\tTP_ARGS(mapping, page, offset));
"""
FILEMAP_EXPORT = "EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_filemap_add_to_page_cache);\n"
FILEMAP_CALL = "trace_android_vh_filemap_add_to_page_cache(mapping, page, offset);"
NEW_HOOK_DECL = "DECLARE_HOOK(android_vh_smart_cache_should_reclaim,"
NEW_HOOK_EXPORT = "EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_smart_cache_should_reclaim);"
NEW_HOOK_CALL = "trace_android_vh_smart_cache_should_reclaim("


def _path(root, rel):
    p = root / rel
    backup = p.with_name(p.name + ".abk-orig")
    for target in (p, backup):
        if target.resolve() != target or (target.exists() and not target.is_file()):
            raise ValueError(f"redirected or non-regular target: {target}")
    return p


def _exactly(text, token, expected, description):
    count = text.count(token)
    if count != expected:
        raise ValueError(f"{description}: expected {expected}, found {count}")


def overlay(common_dir, defconfig, mode, *, preflight=False):
    if mode not in ("n", "y"):
        raise ValueError("SMART_CACHE must be n or y")
    root = Path(common_dir).absolute()
    if root.resolve(strict=True) != root:
        raise ValueError("redirected common directory")

    cfg_path = Path(defconfig).absolute()
    cfg = cfg_path.relative_to(root).as_posix()
    paths = {
        "mm/Kconfig": _path(root, "mm/Kconfig"),
        "mm/Makefile": _path(root, "mm/Makefile"),
        "include/trace/hooks/mm.h": _path(root, "include/trace/hooks/mm.h"),
        VMSCAN_HEADER: _path(root, VMSCAN_HEADER),
        "drivers/android/vendor_hooks.c": _path(root, "drivers/android/vendor_hooks.c"),
        "mm/vmscan.c": _path(root, "mm/vmscan.c"),
        "mm/filemap.c": _path(root, "mm/filemap.c"),
        "mm/page_alloc.c": _path(root, "mm/page_alloc.c"),
        SOURCE: _path(root, SOURCE),
        cfg: _path(root, cfg),
    }
    if not paths[cfg].is_file():
        raise ValueError("a regular defconfig under common is required")

    ctx = GraftContext(root, "", "android13-5.15", cfg_path)
    config_text = ctx.read("mm/Kconfig")
    build_text = ctx.read("mm/Makefile")
    header = ctx.read("include/trace/hooks/mm.h")
    vmscan_header = ctx.read(VMSCAN_HEADER)
    exports = ctx.read("drivers/android/vendor_hooks.c")
    vmscan = ctx.read("mm/vmscan.c")
    filemap = ctx.read("mm/filemap.c")
    page_alloc = ctx.read("mm/page_alloc.c")

    _exactly(config_text, KCONFIG_ANCHOR, 1, "missing or ambiguous mm/Kconfig anchor")
    _exactly(build_text, KBUILD_ANCHOR, 1, "missing or ambiguous mm/Makefile anchor")
    _exactly(header, HOOK_DECL_ANCHOR, 1, "missing or ambiguous hook declaration anchor")
    _exactly(exports, HOOK_EXPORT_ANCHOR, 1, "missing or ambiguous hook export anchor")
    _exactly(exports, MEMCG_HOOK_EXPORT, 1, "missing or ambiguous memcg hook export")
    _exactly(vmscan, MEMCG_HOOK_CALL, 1, "missing or ambiguous memcg hook call")
    _exactly(header, FILEMAP_DECL, 1, "missing or ambiguous filemap hook declaration")
    _exactly(exports, FILEMAP_EXPORT, 1, "missing or ambiguous filemap hook export")
    _exactly(filemap, FILEMAP_CALL, 1, "missing or ambiguous filemap hook call")
    _exactly(page_alloc, "trace_android_vh_mm_free_page(", 2,
             "missing or ambiguous page-free hook calls")

    target = paths[SOURCE]
    backup = target.with_name(target.name + ".abk-orig")
    parts = (
        KCONFIG in config_text,
        KBUILD in build_text,
        HOOK_DECL_BLOCK in header,
        HOOK_EXPORT_BLOCK in exports,
        HOOK_CALL_BLOCK in vmscan,
        target.exists(),
        backup.exists(),
    )
    if any(parts) and not all(parts):
        raise ValueError("foreign or partially installed SmartCache")
    installed = all(parts)
    if not installed and MEMCG_DECL_BLOCK in header:
        raise ValueError("foreign or partially installed SmartCache memcg hook")
    memcg_decl_count = header.count(MEMCG_HOOK_DECL) + \
        vmscan_header.count(MEMCG_HOOK_DECL)
    if memcg_decl_count > 1 or (memcg_decl_count == 1 and
                                MEMCG_DECL not in header and
                                MEMCG_DECL not in vmscan_header):
        raise ValueError("conflicting memcg hook declaration")
    if installed and memcg_decl_count != 1:
        raise ValueError("partially installed SmartCache memcg hook declaration")
    if not installed and memcg_decl_count == 0:
        _exactly(header, MEMCG_DECL_ANCHOR, 1,
                 "missing or ambiguous memcg hook anchor")
    if installed:
        _exactly(vmscan, HOOK_CALL_BLOCK, 1, "conflicting SmartCache hook call block")
    else:
        _exactly(vmscan, HOOK_CALL_ANCHOR, 1,
                 "missing or ambiguous shrink_page_list anchor")
    expected = int(installed)
    _exactly(header, NEW_HOOK_DECL, expected, "conflicting SmartCache hook declaration")
    _exactly(exports, NEW_HOOK_EXPORT, expected, "conflicting SmartCache hook export")
    _exactly(vmscan, NEW_HOOK_CALL, expected, "conflicting SmartCache hook call")
    if len(re.findall(r"^config SMART_CACHE\b", config_text, re.M)) != expected:
        raise ValueError("conflicting SmartCache Kconfig entry")
    if build_text.count("smart_cache.o") != expected:
        raise ValueError("conflicting SmartCache Kbuild entry")

    original_payload = target.read_bytes() if installed else b""
    if installed and (backup.read_bytes() != SENTINEL.encode()
                      or original_payload.count(MARKER) != 1):
        raise ValueError("foreign SmartCache source")
    if not installed and mode == "n":
        return "disabled"

    payload = PAYLOAD.read_bytes()
    if payload.count(MARKER) != 1:
        raise ValueError("invalid SmartCache payload marker")
    if hashlib.sha256(payload).hexdigest() != PAYLOAD_SHA256:
        raise ValueError("SmartCache payload hash mismatch")
    if preflight:
        return "ready"

    if not installed:
        new_config = config_text.replace(KCONFIG_ANCHOR, "\n" + KCONFIG + "endmenu\n", 1)
        new_build = build_text.replace(KBUILD_ANCHOR, KBUILD_ANCHOR + KBUILD, 1)
        new_header = header.replace(HOOK_DECL_ANCHOR, HOOK_DECL_ANCHOR + HOOK_DECL_BLOCK, 1)
        if memcg_decl_count == 0:
            new_header = new_header.replace(MEMCG_DECL_ANCHOR,
                                            MEMCG_DECL_ANCHOR + MEMCG_DECL_BLOCK, 1)
        new_exports = exports.replace(HOOK_EXPORT_ANCHOR,
                                      HOOK_EXPORT_ANCHOR + HOOK_EXPORT_BLOCK, 1)
        new_vmscan = vmscan.replace(HOOK_CALL_ANCHOR, HOOK_CALL_BLOCK, 1)
        backup.write_bytes(SENTINEL.encode())
        target.write_bytes(payload)
        ctx.write("mm/Kconfig", new_config)
        ctx.write("mm/Makefile", new_build)
        ctx.write("include/trace/hooks/mm.h", new_header)
        ctx.write("drivers/android/vendor_hooks.c", new_exports)
        ctx.write("mm/vmscan.c", new_vmscan)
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
            print(f"[Sailboat] smart_cache: {result}")
    except (OSError, ValueError) as exc:
        sys.exit(f"smart_cache overlay: {exc}")
