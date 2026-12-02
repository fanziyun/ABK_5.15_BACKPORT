from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import abk_smart_cache_overlay as smart_cache

DEFCONFIG = "arch/arm64/configs/gki_defconfig"
CC = shutil.which("cc")


def populate(root):
    files = {
        DEFCONFIG: "CONFIG_MODULES=y\n",
        "mm/Kconfig": 'menu "mm"\n\nendmenu\n',
        "mm/Makefile": smart_cache.KBUILD_ANCHOR,
        "include/trace/hooks/mm.h": (
            smart_cache.HOOK_DECL_ANCHOR +
            smart_cache.MEMCG_DECL_ANCHOR
        ),
        smart_cache.VMSCAN_HEADER: smart_cache.MEMCG_DECL,
        "drivers/android/vendor_hooks.c": (
            smart_cache.HOOK_EXPORT_ANCHOR +
            smart_cache.MEMCG_HOOK_EXPORT + "\n"
        ),
        "mm/vmscan.c": (
            smart_cache.HOOK_CALL_ANCHOR +
            smart_cache.MEMCG_HOOK_CALL + "(memcg, &skip);\n"
        ),
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
    return files


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


class SmartCacheOverlayTest(unittest.TestCase):
    def run_fixture(self, callback):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            populate(root)
            callback(root, root / DEFCONFIG)

    def test_modes_and_idempotency(self):
        def check(root, cfg):
            pristine = snapshot(root)
            self.assertEqual(smart_cache.overlay(root, cfg, "n"), "disabled")
            self.assertEqual(snapshot(root), pristine)
            self.assertEqual(smart_cache.overlay(root, cfg, "y", preflight=True), "ready")
            self.assertEqual(snapshot(root), pristine)

            self.assertEqual(smart_cache.overlay(root, cfg, "y"), "y")
            installed = snapshot(root)
            self.assertEqual(installed[smart_cache.SOURCE], smart_cache.PAYLOAD.read_bytes())
            self.assertEqual(installed[smart_cache.SOURCE + ".abk-orig"],
                             smart_cache.SENTINEL.encode())
            self.assertIn(b"CONFIG_SMART_CACHE=y\n", installed[DEFCONFIG])
            self.assertEqual(installed["mm/Kconfig"].count(b"config SMART_CACHE"), 1)
            self.assertEqual(installed["mm/Makefile"].count(b"smart_cache.o"), 1)
            self.assertEqual(installed["include/trace/hooks/mm.h"].count(
                smart_cache.NEW_HOOK_DECL.encode()), 1)
            self.assertEqual(installed["drivers/android/vendor_hooks.c"].count(
                smart_cache.NEW_HOOK_EXPORT.encode()), 1)
            self.assertEqual(installed["mm/vmscan.c"].count(
                smart_cache.NEW_HOOK_CALL.encode()), 1)
            self.assertEqual(installed["drivers/android/vendor_hooks.c"].count(
                smart_cache.MEMCG_HOOK_EXPORT.encode()), 1)
            self.assertEqual(installed["mm/vmscan.c"].count(
                smart_cache.MEMCG_HOOK_CALL.encode()), 1)
            self.assertEqual(installed["include/trace/hooks/mm.h"].count(
                smart_cache.MEMCG_HOOK_DECL.encode()), 0)
            self.assertEqual(installed[smart_cache.VMSCAN_HEADER].count(
                smart_cache.MEMCG_HOOK_DECL.encode()), 1)
            self.assertNotIn(smart_cache.MEMCG_DECL_BLOCK.encode(),
                             installed["include/trace/hooks/mm.h"])
            self.assertLess(installed["mm/vmscan.c"].index(
                b"trace_android_vh_shrink_page_lock_owner_set(page);"),
                installed["mm/vmscan.c"].index(smart_cache.NEW_HOOK_CALL.encode()))
            self.assertLess(installed["mm/vmscan.c"].index(
                smart_cache.NEW_HOOK_CALL.encode()),
                installed["mm/vmscan.c"].index(b"nr_pages = compound_nr(page);"))
            self.assertIn(b"goto keep_locked;", installed["mm/vmscan.c"])

            self.assertEqual(smart_cache.overlay(root, cfg, "y"), "y")
            self.assertEqual(snapshot(root), installed)

            target = root / smart_cache.SOURCE
            target.write_bytes(installed[smart_cache.SOURCE] + b"\n")
            previous = snapshot(root)
            self.assertEqual(smart_cache.overlay(root, cfg, "y", preflight=True), "ready")
            self.assertEqual(snapshot(root), previous)
            self.assertEqual(smart_cache.overlay(root, cfg, "y"), "y")
            self.assertEqual(snapshot(root), installed)

            self.assertEqual(smart_cache.overlay(root, cfg, "n"), "n")
            disabled = snapshot(root)
            self.assertIn(b"CONFIG_SMART_CACHE=n\n", disabled[DEFCONFIG])
            self.assertEqual(disabled[smart_cache.SOURCE], installed[smart_cache.SOURCE])
            self.assertEqual(smart_cache.overlay(root, cfg, "n"), "n")
            self.assertEqual(snapshot(root), disabled)
        self.run_fixture(check)

    def test_disabled_does_not_require_optional_anchors(self):
        def check(root, cfg):
            (root / "mm/Makefile").unlink()
            (root / smart_cache.VMSCAN_HEADER).unlink()
            before = snapshot(root)
            for preflight in (False, True):
                self.assertEqual(smart_cache.overlay(root, cfg, "n", preflight=preflight),
                                 "disabled")
            self.assertEqual(snapshot(root), before)
        self.run_fixture(check)

    def test_missing_or_ambiguous_anchors_are_read_only(self):
        cases = (
            ("mm/Kconfig", smart_cache.KCONFIG_ANCHOR, ""),
            ("mm/Makefile", smart_cache.KBUILD_ANCHOR, ""),
            ("include/trace/hooks/mm.h", smart_cache.HOOK_DECL_ANCHOR, ""),
            ("drivers/android/vendor_hooks.c", smart_cache.HOOK_EXPORT_ANCHOR, ""),
            ("drivers/android/vendor_hooks.c", smart_cache.MEMCG_HOOK_EXPORT, ""),
            ("mm/vmscan.c", smart_cache.HOOK_CALL_ANCHOR, ""),
            ("mm/vmscan.c", smart_cache.MEMCG_HOOK_CALL, ""),
        )
        for rel, old, new in cases:
            with self.subTest(rel=rel):
                def check(root, cfg):
                    path = root / rel
                    path.write_bytes(path.read_bytes().replace(old.encode(), new.encode(), 1))
                    before = snapshot(root)
                    with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
                        smart_cache.overlay(root, cfg, "y")
                    self.assertEqual(snapshot(root), before)
                self.run_fixture(check)

    def test_partial_and_foreign_install_are_read_only(self):
        def partial(root, cfg):
            path = root / "mm/Kconfig"
            path.write_bytes(path.read_bytes().replace(
                smart_cache.KCONFIG_ANCHOR.encode(),
                ("\n" + smart_cache.KCONFIG + "endmenu\n").encode(), 1))
            before = snapshot(root)
            with self.assertRaisesRegex(ValueError, "partially installed"):
                smart_cache.overlay(root, cfg, "y")
            self.assertEqual(snapshot(root), before)
        self.run_fixture(partial)

        def partial_memcg(root, cfg):
            path = root / smart_cache.VMSCAN_HEADER
            path.write_bytes(b"")
            path = root / "include/trace/hooks/mm.h"
            path.write_bytes(path.read_bytes().replace(
                smart_cache.MEMCG_DECL_ANCHOR.encode(),
                (smart_cache.MEMCG_DECL_ANCHOR + smart_cache.MEMCG_DECL_BLOCK).encode(),
                1))
            before = snapshot(root)
            with self.assertRaisesRegex(ValueError, "partially installed SmartCache memcg hook"):
                smart_cache.overlay(root, cfg, "y")
            self.assertEqual(snapshot(root), before)
        self.run_fixture(partial_memcg)

        def foreign_source(root, cfg):
            path = root / smart_cache.SOURCE
            path.write_bytes(b"/* foreign source */\n")
            before = snapshot(root)
            with self.assertRaisesRegex(ValueError, "partially installed"):
                smart_cache.overlay(root, cfg, "y")
            self.assertEqual(snapshot(root), before)
        self.run_fixture(foreign_source)

        def foreign_sentinel(root, cfg):
            smart_cache.overlay(root, cfg, "y")
            path = root / (smart_cache.SOURCE + ".abk-orig")
            path.write_bytes(b"foreign sentinel\n")
            before = snapshot(root)
            with self.assertRaisesRegex(ValueError, "foreign SmartCache source"):
                smart_cache.overlay(root, cfg, "y")
            self.assertEqual(snapshot(root), before)
        self.run_fixture(foreign_sentinel)

    def test_duplicate_hooks_are_read_only(self):
        cases = (
            ("include/trace/hooks/mm.h", smart_cache.NEW_HOOK_DECL,
             "conflicting SmartCache hook"),
            ("drivers/android/vendor_hooks.c", smart_cache.NEW_HOOK_EXPORT,
             "conflicting SmartCache hook"),
            ("mm/vmscan.c", smart_cache.NEW_HOOK_CALL,
             "conflicting SmartCache hook"),
            ("include/trace/hooks/mm.h", smart_cache.MEMCG_HOOK_DECL,
             "conflicting memcg hook"),
            (smart_cache.VMSCAN_HEADER, smart_cache.MEMCG_HOOK_DECL,
             "conflicting memcg hook"),
            ("drivers/android/vendor_hooks.c", smart_cache.MEMCG_HOOK_EXPORT,
             "memcg hook export"),
            ("mm/vmscan.c", smart_cache.MEMCG_HOOK_CALL,
             "memcg hook call"),
        )
        for rel, token, error in cases:
            with self.subTest(rel=rel, token=token):
                def check(root, cfg):
                    smart_cache.overlay(root, cfg, "y")
                    path = root / rel
                    with path.open("ab") as out:
                        out.write((token + "\n").encode())
                    before = snapshot(root)
                    with self.assertRaisesRegex(ValueError, error):
                        smart_cache.overlay(root, cfg, "y")
                    self.assertEqual(snapshot(root), before)
                self.run_fixture(check)

    def test_existing_memcg_declaration_is_not_duplicated(self):
        def check(root, cfg):
            self.assertEqual(smart_cache.overlay(root, cfg, "y"), "y")
            installed = (root / "include/trace/hooks/mm.h").read_bytes()
            self.assertEqual(installed.count(smart_cache.MEMCG_HOOK_DECL.encode()), 0)
            self.assertNotIn(smart_cache.MEMCG_DECL_BLOCK.encode(), installed)
            self.assertEqual((root / smart_cache.VMSCAN_HEADER).read_bytes(),
                             smart_cache.MEMCG_DECL.encode())
            self.assertEqual(smart_cache.overlay(root, cfg, "y"), "y")
            self.assertEqual((root / "include/trace/hooks/mm.h").read_bytes(), installed)
        self.run_fixture(check)

    def test_missing_memcg_declaration_is_added_once(self):
        def check(root, cfg):
            (root / smart_cache.VMSCAN_HEADER).write_bytes(b"")
            self.assertEqual(smart_cache.overlay(root, cfg, "y"), "y")
            installed = (root / "include/trace/hooks/mm.h").read_bytes()
            self.assertEqual(installed.count(smart_cache.MEMCG_HOOK_DECL.encode()), 1)
            self.assertIn(smart_cache.MEMCG_DECL_BLOCK.encode(), installed)
            self.assertEqual(smart_cache.overlay(root, cfg, "y"), "y")
            self.assertEqual((root / "include/trace/hooks/mm.h").read_bytes(), installed)
        self.run_fixture(check)

    def test_missing_memcg_anchor_without_declaration_is_read_only(self):
        def check(root, cfg):
            (root / smart_cache.VMSCAN_HEADER).write_bytes(b"")
            path = root / "include/trace/hooks/mm.h"
            path.write_bytes(path.read_bytes().replace(
                smart_cache.MEMCG_DECL_ANCHOR.encode(), b"", 1))
            before = snapshot(root)
            with self.assertRaisesRegex(ValueError, "missing or ambiguous memcg hook anchor"):
                smart_cache.overlay(root, cfg, "y")
            self.assertEqual(snapshot(root), before)
        self.run_fixture(check)

    def test_payload_validation_is_read_only(self):
        def check(root, cfg):
            before = snapshot(root)
            with tempfile.TemporaryDirectory() as tmp:
                payload = Path(tmp) / "smart_cache.c"
                payload.write_bytes(b"/* unrelated file */\n")
                with patch.object(smart_cache, "PAYLOAD", payload):
                    with self.assertRaisesRegex(ValueError, "payload marker"):
                        smart_cache.overlay(root, cfg, "y", preflight=True)
                    self.assertEqual(snapshot(root), before)
                    payload.write_bytes(b"/* sailboat_smart_cache */\n")
                    with patch.object(smart_cache, "PAYLOAD_SHA256", "0" * 64):
                        with self.assertRaisesRegex(ValueError, "hash mismatch"):
                            smart_cache.overlay(root, cfg, "y", preflight=True)
                    self.assertEqual(snapshot(root), before)
        self.run_fixture(check)

    def test_outside_defconfig_and_invalid_mode_are_refused(self):
        def check(root, cfg):
            before = snapshot(root)
            with self.assertRaisesRegex(ValueError, "must be n or y"):
                smart_cache.overlay(root, cfg, "m")
            with tempfile.TemporaryDirectory() as tmp:
                outside = Path(tmp) / "gki_defconfig"
                outside.write_bytes(b"CONFIG_MODULES=y\n")
                with self.assertRaises(ValueError):
                    smart_cache.overlay(root, outside, "y")
            self.assertEqual(snapshot(root), before)
        self.run_fixture(check)

    def test_packaged_payload_hash(self):
        payload = smart_cache.PAYLOAD.read_bytes()
        self.assertEqual(hashlib.sha256(payload).hexdigest(), smart_cache.PAYLOAD_SHA256)
        self.assertEqual(payload.count(smart_cache.MARKER), 1)

    def test_payload_resource_management_invariants(self):
        source = smart_cache.PAYLOAD.read_text(encoding="utf-8")
        self.assertIn("get_file(fd.file)", source)
        self.assertEqual(source.count("fdput(fd);"), 2)
        self.assertNotIn("igrab(", source)
        self.assertNotIn("sail_sc_pages", source)
        self.assertNotIn("register_trace_android_vh_mm_free_page", source)
        self.assertNotIn("register_trace_android_vh_filemap_add_to_page_cache", source)
        apply = source[source.index("static int sail_sc_apply_requests"):
                       source.index("static ssize_t sail_sc_file_store")]
        self.assertIn("kvfree(requests);", apply)
        self.assertLess(apply.index("kvfree(requests);"),
                        apply.index("sail_sc_release_retired(&retired);"))
        self.assertIn("sail_sc_free_requests(requests, nr);", apply)
        reclaim = source[source.index("static void sail_sc_should_reclaim"):
                         source.index("static void sail_sc_release_retired")]
        self.assertIn("page_mapping(page)", reclaim)
        self.assertIn("mapping->host", reclaim)
        self.assertIn("xa_load(&sail_sc_inodes", reclaim)
        self.assertLess(reclaim.index("rcu_read_lock();"),
                        reclaim.index("xa_load(&sail_sc_inodes"))
        init = source[source.index("static int __init sail_sc_init"):]
        for hook in (
            "android_vh_smart_cache_should_reclaim",
            "android_vh_shrink_node_memcgs",
        ):
            self.assertIn(f"unregister_trace_{hook}", init)
        self.assertIn("tracepoint_synchronize_unregister();", init)

    @unittest.skipUnless(CC, "needs a host C compiler")
    def test_reclaim_revalidates_current_inode_policy(self):
        source = smart_cache.PAYLOAD.read_text(encoding="utf-8")
        reclaim = source[source.index("static void sail_sc_should_reclaim"):
                         source.index("static void sail_sc_release_retired")]
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef uint8_t u8;
struct inode { int unused; };
struct address_space { struct inode *host; };
struct page { struct address_space *mapping; };
struct sail_sc_inode_entry { u8 level; };
struct xarray { unsigned long key; void *slot; bool used; };
#define READ_ONCE(value) (value)
static bool sail_sc_enable = true;
static bool sail_sc_debug_log_enable;
static struct xarray sail_sc_inodes;
static void rcu_read_lock(void) {}
static void rcu_read_unlock(void) {}
static void *xa_load(struct xarray *array, unsigned long key)
{
    return array->used && array->key == key ? array->slot : NULL;
}
static struct address_space *page_mapping(struct page *page)
{
    return page->mapping;
}
static void pr_info_ratelimited(const char *fmt, ...)
{
    (void)fmt;
}
'''
        tests = r'''
int main(void)
{
    struct inode protected_inode = { 0 }, other_inode = { 0 };
    struct address_space mapping = { &protected_inode };
    struct page page = { &mapping };
    struct sail_sc_inode_entry entry = { .level = 2 };
    bool skip = false;

    sail_sc_inodes.key = (unsigned long)&protected_inode;
    sail_sc_inodes.slot = &entry;
    sail_sc_inodes.used = true;
    sail_sc_should_reclaim(NULL, &page, &skip);
    assert(skip);

    skip = false;
    sail_sc_inodes.slot = NULL;
    sail_sc_should_reclaim(NULL, &page, &skip);
    assert(!skip);

    sail_sc_inodes.slot = &entry;
    mapping.host = &other_inode;
    skip = false;
    sail_sc_should_reclaim(NULL, &page, &skip);
    assert(!skip);

    mapping.host = &protected_inode;
    entry.level = 3;
    skip = false;
    sail_sc_should_reclaim(NULL, &page, &skip);
    assert(skip);

    sail_sc_enable = false;
    skip = false;
    sail_sc_should_reclaim(NULL, &page, &skip);
    assert(!skip);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reclaim_test.c"
            exe = Path(tmp) / "reclaim_test"
            path.write_text(prefix + reclaim + tests, encoding="utf-8")
            subprocess.run([CC, "-std=c11", "-Wall", "-Werror", "-o", str(exe), str(path)],
                           check=True, timeout=30)
            subprocess.run([str(exe)], check=True, timeout=10)

    @unittest.skipUnless(CC, "needs a host C compiler")
    def test_request_apply_refcounts_and_rollback(self):
        source = smart_cache.PAYLOAD.read_text(encoding="utf-8")
        structs = source[source.index("#define SAIL_SC_MAX_LEVEL"):
                         source.index("\n\nstatic DEFINE_XARRAY")]
        release = source[source.index("static void sail_sc_release_retired"):
                         source.index("static void sail_sc_clear_locked")]
        parser_and_store = source[source.index("static int sail_sc_parse_uint"):
                                  source.index("static ssize_t sail_sc_enable_show")]
        prefix = r'''
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#define PAGE_SIZE 4096
#define S_ISREG(mode) ((mode) == 1)
typedef uint8_t u8;
struct kobject;
struct kobj_attribute;
struct inode { int i_mode; };
struct file { struct inode *inode; int refs; };
struct fd { struct file *file; };
static struct file *fd_files[10];
static void fput(struct file *file);
static struct file *get_file(struct file *file) { file->refs++; return file; }
static struct fd fdget(unsigned int fd)
{
    struct file *file = fd < sizeof(fd_files) / sizeof(fd_files[0]) ? fd_files[fd] : NULL;

    return (struct fd){ .file = file ? get_file(file) : NULL };
}
static void fdput(struct fd fd) { fput(fd.file); }
static struct inode *file_inode(struct file *file) { return file->inode; }
struct list_head { struct list_head *next, *prev; };
struct xarray { unsigned long keys[8]; void *values[8]; int count; };
#define GFP_KERNEL 0
#define LIST_HEAD_INIT(name) { &(name), &(name) }
#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
#define list_entry(ptr, type, member) container_of(ptr, type, member)
#define list_empty(head) ((head)->next == (head))
#define list_add_tail(new, head) do { \
    (new)->prev = (head)->prev; \
    (new)->next = (head); \
    (head)->prev->next = (new); \
    (head)->prev = (new); \
} while (0)
#define list_for_each_entry_safe(pos, n, head, member) \
    for ((pos) = list_entry((head)->next, __typeof__(*(pos)), member), \
         (n) = list_entry((pos)->member.next, __typeof__(*(pos)), member); \
         &(pos)->member != (head); \
         (pos) = (n), \
         (n) = list_entry((n)->member.next, __typeof__(*(n)), member))
#define WARN_ON_ONCE(value) assert(!(value))
static struct xarray sail_sc_inodes;
static int sail_sc_policy_lock;
static void *watched_requests;
static bool requests_freed;
static int live_allocations, store_calls, fail_at;
static size_t request_capacity;
static void mutex_lock(int *lock) { (void)lock; }
static void mutex_unlock(int *lock) { (void)lock; }
static void synchronize_rcu(void) {}
static void *kzalloc(size_t size, int gfp)
{
    void *ptr;
    (void)gfp;
    ptr = calloc(1, size);
    assert(ptr);
    live_allocations++;
    return ptr;
}
static void *kmalloc(size_t size, int gfp) { return kzalloc(size, gfp); }
static void *kvcalloc(size_t count, size_t size, int gfp)
{
    request_capacity = count;
    return kzalloc(count * size, gfp);
}
static void kfree(void *ptr)
{
    if (!ptr)
        return;
    if (ptr == watched_requests) {
        requests_freed = true;
        free(ptr);
        return;
    }
    live_allocations--;
    free(ptr);
}
static void kvfree(void *ptr) { kfree(ptr); }
static void fput(struct file *file)
{
    assert(file->refs > 0);
    file->refs--;
}
static void *xa_store(struct xarray *array, unsigned long key, void *value, int gfp)
{
    int i;
    void *old = NULL;
    (void)gfp;
    if (++store_calls == fail_at)
        return (void *)(long)-ENOMEM;
    for (i = 0; i < array->count; i++) {
        if (array->keys[i] == key) {
            old = array->values[i];
            array->values[i] = value;
            return old;
        }
    }
    assert(array->count < 8);
    array->keys[array->count] = key;
    array->values[array->count] = value;
    array->count++;
    return old;
}
static void *xa_erase(struct xarray *array, unsigned long key)
{
    int i;
    for (i = 0; i < array->count; i++) {
        if (array->keys[i] == key) {
            void *old = array->values[i];
            array->count--;
            array->keys[i] = array->keys[array->count];
            array->values[i] = array->values[array->count];
            return old;
        }
    }
    return NULL;
}
static bool xa_is_err(void *entry)
{
    return entry == (void *)(long)-ENOMEM;
}
static int xa_err(void *entry)
{
    (void)entry;
    return -ENOMEM;
}
'''
        tests = r'''
static void reset(void)
{
    int i;
    watched_requests = NULL;
    requests_freed = false;
    store_calls = fail_at = 0;
    for (i = 0; i < sail_sc_inodes.count; i++) {
        struct sail_sc_inode_entry *entry = sail_sc_inodes.values[i];
        fput(entry->file);
        kfree(entry);
    }
    sail_sc_inodes.count = 0;
    assert(live_allocations == 0);
}

int main(void)
{
    struct inode inode = {0};
    struct file file = { &inode, 0 }, next = { &inode, 0 };
    struct sail_sc_request *requests;

    reset();
    requests = calloc(2, sizeof(*requests));
    assert(requests);
    watched_requests = requests;
    requests[0].file = &file;
    requests[0].level = 1;
    file.refs++;
    assert(sail_sc_apply_requests(requests, 1) == 0);
    assert(requests_freed && file.refs == 1);
    assert(live_allocations == 1 && sail_sc_inodes.count == 1);

    reset();
    assert(!file.refs);
    requests = calloc(2, sizeof(*requests));
    assert(requests);
    watched_requests = requests;
    requests[0].file = &file;
    requests[0].level = 1;
    requests[1].file = &next;
    requests[1].level = 2;
    file.refs++;
    next.refs++;
    assert(sail_sc_apply_requests(requests, 2) == 0);
    assert(requests_freed && !file.refs && next.refs == 1);
    assert(live_allocations == 1 && sail_sc_inodes.count == 1);
    assert(((struct sail_sc_inode_entry *)sail_sc_inodes.values[0])->level == 2);

    reset();
    {
        struct inode i1 = {0}, i2 = {0};
        struct file first = { &i1, 0 }, second = { &i2, 0 };
        requests = calloc(2, sizeof(*requests));
        assert(requests);
        watched_requests = requests;
        requests[0].file = &first;
        requests[0].level = 1;
        requests[1].file = &second;
        requests[1].level = 2;
        first.refs++;
        second.refs++;
        fail_at = 2;
        assert(sail_sc_apply_requests(requests, 2) == -ENOMEM);
        assert(requests_freed && first.refs == 0 && second.refs == 0);
        assert(live_allocations == 0 && sail_sc_inodes.count == 0);
    }
    reset();
    {
        struct file duplicate = { &inode, 0 };
        int i;
        requests = calloc(3, sizeof(*requests));
        assert(requests);
        watched_requests = requests;
        for (i = 0; i < 3; i++) {
            requests[i].file = &duplicate;
            requests[i].level = i + 1;
            duplicate.refs++;
        }
        fail_at = 3;
        assert(sail_sc_apply_requests(requests, 3) == -ENOMEM);
        assert(requests_freed && duplicate.refs == 0);
        assert(live_allocations == 0 && sail_sc_inodes.count == 0);
    }
    reset();
    {
        const char single[] = "7-2\n";
        const char batch[] = "7-1,8-3";
        const char invalid[] = "7-2,10-1\n";
        const char nonregular[] = "9-1";
        struct inode second_inode = { .i_mode = 1 }, other_inode = {0};
        struct file second = { &second_inode, 0 }, other = { &other_inode, 0 };
        struct sail_sc_inode_entry *entry;

        inode.i_mode = 1;
        fd_files[7] = &file;
        fd_files[8] = &second;
        fd_files[9] = &other;
        fail_at = 1;
        assert(sail_sc_file_store(NULL, NULL, single, sizeof(single) - 1) == -ENOMEM);
        assert(!file.refs && !sail_sc_inodes.count && !live_allocations);
        fail_at = 0;
        assert(sail_sc_file_store(NULL, NULL, single, sizeof(single) - 1) == sizeof(single) - 1);
        assert(request_capacity == 1 && file.refs == 1 && sail_sc_inodes.count == 1);
        entry = sail_sc_inodes.values[0];
        assert(entry->file == &file && entry->level == 2);
        assert(sail_sc_file_store(NULL, NULL, batch, sizeof(batch) - 1) == sizeof(batch) - 1);
        assert(request_capacity == 2);
        assert(sail_sc_file_store(NULL, NULL, invalid, sizeof(invalid) - 1) == -EINVAL);
        assert(sail_sc_file_store(NULL, NULL, nonregular, sizeof(nonregular) - 1) == -EINVAL);
        assert(!other.refs && file.refs == 1 && second.refs == 1);
        assert(sail_sc_inodes.count == 2 && live_allocations == 2);
        entry = sail_sc_inodes.values[0];
        assert(entry->file == &file && entry->level == 1);
        entry = sail_sc_inodes.values[1];
        assert(entry->file == &second && entry->level == 3);
        reset();
        assert(!file.refs && !second.refs);
    }
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "request_test.c"
            exe = Path(tmp) / "request_test"
            path.write_text(prefix + structs + "\n" + release + parser_and_store + tests,
                            encoding="utf-8")
            subprocess.run([CC, "-std=c11", "-Wall", "-Werror", "-o", str(exe), str(path)],
                           check=True, timeout=30)
            subprocess.run([str(exe)], check=True, timeout=10)

    @unittest.skipUnless(CC, "needs a host C compiler")
    def test_hook_registration_failure_rollback(self):
        source = smart_cache.PAYLOAD.read_text(encoding="utf-8")
        init = source[source.index("static int __init sail_sc_init"):
                      source.index("module_init(sail_sc_init);")]
        prefix = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#define __init
#define CONFIG_ZRAM_XR_GROUP 1
typedef unsigned long pgoff_t;
struct page;
struct address_space;
struct mem_cgroup;
struct kobject { int unused; };
struct attribute_group { int unused; };
static struct kobject test_kobj;
static struct kobject *kernel_kobj = &test_kobj;
static struct kobject *sail_sc_kobj;
static const struct attribute_group sail_sc_attr_group = { 0 };
static void sail_sc_should_reclaim(void *data, struct page *page, bool *skip)
{
    (void)data; (void)page; (void)skip;
}
static void sail_sc_shrink_node_memcgs(void *data, struct mem_cgroup *memcg, bool *skip)
{
    (void)data; (void)memcg; (void)skip;
}
static int fail_register_at, register_calls, unregister_calls, sync_calls, put_calls;
static int unregister_order[8];
static bool fail_kobject, fail_sysfs;
static int register_hook(int id)
{
    register_calls++;
    return register_calls == fail_register_at ? -ENOMEM : 0;
}
static int register_trace_android_vh_smart_cache_should_reclaim(
    void (*fn)(void *, struct page *, bool *), void *data)
{
    (void)fn; (void)data; return register_hook(1);
}
static int register_trace_android_vh_shrink_node_memcgs(
    void (*fn)(void *, struct mem_cgroup *, bool *), void *data)
{
    (void)fn; (void)data; return register_hook(2);
}
static void record_unregister(int id)
{
    unregister_order[unregister_calls++] = id;
}
static void unregister_trace_android_vh_smart_cache_should_reclaim(
    void (*fn)(void *, struct page *, bool *), void *data)
{
    (void)fn; (void)data; record_unregister(1);
}
static void unregister_trace_android_vh_shrink_node_memcgs(
    void (*fn)(void *, struct mem_cgroup *, bool *), void *data)
{
    (void)fn; (void)data; record_unregister(2);
}
static void tracepoint_synchronize_unregister(void) { sync_calls++; }
static struct kobject *kobject_create_and_add(const char *name, struct kobject *parent)
{
    (void)name; (void)parent;
    return fail_kobject ? NULL : &test_kobj;
}
static int sysfs_create_group(struct kobject *kobj, const struct attribute_group *group)
{
    (void)kobj; (void)group;
    return fail_sysfs ? -ENOMEM : 0;
}
static void kobject_put(struct kobject *kobj) { (void)kobj; put_calls++; }
static void reset(void)
{
    int i;
    fail_register_at = register_calls = unregister_calls = sync_calls = put_calls = 0;
    fail_kobject = fail_sysfs = false;
    sail_sc_kobj = NULL;
    for (i = 0; i < 8; i++)
        unregister_order[i] = 0;
}
'''
        tests = r'''
int main(void)
{
    int fail, i;
    for (fail = 1; fail <= 2; fail++) {
        reset();
        fail_register_at = fail;
        assert(sail_sc_init() == -ENOMEM);
        assert(register_calls == fail);
        assert(unregister_calls == fail - 1);
        assert(sync_calls == (fail > 1));
        for (i = 0; i < fail - 1; i++)
            assert(unregister_order[i] == fail - 1 - i);
    }
    reset();
    fail_kobject = true;
    assert(sail_sc_init() == -ENOMEM);
    assert(register_calls == 2 && unregister_calls == 2 && sync_calls == 1);
    assert(unregister_order[0] == 2 && unregister_order[1] == 1);
    reset();
    fail_sysfs = true;
    assert(sail_sc_init() == -ENOMEM);
    assert(register_calls == 2 && unregister_calls == 2 && sync_calls == 1);
    assert(put_calls == 1);
    reset();
    assert(sail_sc_init() == 0);
    assert(register_calls == 2 && unregister_calls == 0 && sync_calls == 0);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "init_test.c"
            exe = Path(tmp) / "init_test"
            path.write_text(prefix + init + tests, encoding="utf-8")
            subprocess.run([CC, "-std=c11", "-Wall", "-Werror", "-o", str(exe), str(path)],
                           check=True, timeout=30)
            subprocess.run([str(exe)], check=True, timeout=10)

    @unittest.skipUnless(CC, "needs a host C compiler")
    def test_file_parser_against_host_stubs(self):
        source = smart_cache.PAYLOAD.read_text(encoding="utf-8")
        request = source[source.index("struct sail_sc_request {"):
                         source.index("\n\nstatic DEFINE_XARRAY")]
        limits = source[source.index("#define SAIL_SC_MAX_LEVEL"):
                        source.index("struct sail_sc_inode_entry {")]
        parser = source[source.index("static int sail_sc_parse_uint"):
                        source.index("static void sail_sc_free_requests")]
        prefix = r'''
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef uint8_t u8;
struct inode { int unused; };
struct sail_sc_inode_entry;
'''
        tests = r'''
int main(void)
{
    struct sail_sc_request requests[8];
    unsigned int nr;

    assert(sail_sc_parse_requests("3-1", requests, 8, &nr) == 0);
    assert(nr == 1 && requests[0].fd == 3 && requests[0].level == 1);
    assert(sail_sc_parse_requests("3-1,4-2\n", requests, 8, &nr) == 0);
    assert(nr == 2 && requests[1].fd == 4 && requests[1].level == 2);
    assert(sail_sc_parse_requests("3-1,4-2", requests, 1, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("3-1 4-2\t5-3", requests, 8, &nr) == 0);
    assert(nr == 3 && requests[2].fd == 5 && requests[2].level == 3);
    assert(sail_sc_parse_requests(" 3-1 , 4-2 ", requests, 8, &nr) == 0 && nr == 2);
    assert(sail_sc_parse_requests("", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("3-0", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("3-4", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("x-1", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("3-1,", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests(",3-1", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("3-1,,4-2", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("-1-1", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("2147483648-1", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("3-1x", requests, 8, &nr) == -EINVAL);
    assert(sail_sc_parse_requests("3-1-2", requests, 8, &nr) == -EINVAL);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "parser_test.c"
            exe = Path(tmp) / "parser_test"
            path.write_text(prefix + limits + request + "\n" + parser + tests, encoding="utf-8")
            subprocess.run([CC, "-std=c11", "-Wall", "-Werror", "-o", str(exe), str(path)],
                           check=True, timeout=30)
            subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
