from __future__ import annotations

import gzip
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import abk_dynamic_readahead_overlay as dra

DEFCONFIG = "arch/arm64/configs/gki_defconfig"
CC = shutil.which("cc")
BASH = shutil.which("bash")


def populate(root):
    files = {
        DEFCONFIG: "CONFIG_MODULES=y\n",
        "mm/Kconfig": 'menu "mm"\nendmenu\n',
        "mm/Makefile": "obj-y += readahead.o\n",
        "mm/page_alloc.c": dra.WM_ANCHOR,
        "include/trace/hooks/mm.h": "".join(f"DECLARE_HOOK({k},\n" for k in dra.HOOKS),
        "drivers/android/vendor_hooks.c": "".join(f"EXPORT_TRACEPOINT_SYMBOL_GPL({k});\n" for k in dra.HOOKS),
        **{path: f"\ttrace_{hook}(args);\n" for hook, path in dra.HOOKS.items()},
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())
    return files


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class OverlayTest(unittest.TestCase):
    def run_fixture(self, callback):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            populate(root)
            callback(root, root / DEFCONFIG)

    def test_modes_and_idempotency(self):
        def check(root, cfg):
            pristine = snapshot(root)
            self.assertEqual(dra.overlay(root, cfg, "n"), "disabled")
            self.assertEqual(dra.overlay(root, cfg, "m", preflight=True), "ready")
            self.assertEqual(snapshot(root), pristine)
            for mode in ("m", "y", "n", "m"):
                self.assertEqual(dra.overlay(root, cfg, mode), mode)
                after = snapshot(root)
                self.assertEqual(dra.overlay(root, cfg, mode), mode)
                self.assertEqual(snapshot(root), after)
                self.assertIn(f"CONFIG_{dra.CONFIG}={mode}\n".encode(), after[DEFCONFIG])
                for caller in dra.HOOKS.values():
                    self.assertEqual(after[caller], pristine[caller])
            self.assertEqual(after[dra.SOURCE + ".abk-orig"], dra.SENTINEL.encode())
        self.run_fixture(check)

    def test_refusals_leave_tree_unchanged(self):
        for rel, suffix, mode, err in (
                ("mm/readahead.c", "abk_dra_init", "n", "legacy"),
                ("mm/memory.c", "abk_fa_adjust(", "m", "legacy"),
                ("mm/Makefile", "obj-m += dynamic_readahead.o", "m", "conflicting"),
                ("mm/Kconfig", dra.KCONFIG, "m", "partially"),
                (dra.SOURCE, "foreign source", "y", "foreign"),
                ("drivers/android/vendor_hooks.c", "", "m", "missing or ambiguous")):
            with self.subTest(rel=rel):
                def check(root, cfg):
                    path = root / rel
                    if rel.startswith("drivers/"):
                        path.write_bytes(b"")
                    else:
                        with path.open("ab") as out:
                            out.write(suffix.encode())
                    before = snapshot(root)
                    with self.assertRaisesRegex(ValueError, err):
                        dra.overlay(root, cfg, mode)
                    self.assertEqual(snapshot(root), before)
                self.run_fixture(check)

    def test_preflight_validates_driver(self):
        def check(root, cfg):
            with patch.object(dra, "PAYLOAD", root / "test-payload.c"):
                before = snapshot(root)
                with self.assertRaises(FileNotFoundError):
                    dra.overlay(root, cfg, "y", preflight=True)
                self.assertEqual(snapshot(root), before)
                dra.PAYLOAD.write_bytes(b"/* unrelated file */")
                before = snapshot(root)
                with self.assertRaisesRegex(ValueError, "invalid dynamic_readahead payload"):
                    dra.overlay(root, cfg, "y", preflight=True)
                self.assertEqual(snapshot(root), before)
        self.run_fixture(check)

    @unittest.skipUnless(BASH, "needs bash")
    def test_upgrade_preserves_permission_setting(self):
        script = ROOT / "ksu/abk_runtime_tunables/customize.sh"
        for saved, expected in ((None, "1"), (" 0 ", "0"), ("1", "1"), ("invalid", "1")):
            with self.subTest(saved=saved), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                modid = "abk_runtime_tunables"
                previous = base / "modules" / modid
                staged = base / "modules_update" / modid
                previous.mkdir(parents=True)
                staged.mkdir(parents=True)
                if saved is not None:
                    (previous / "tunables.conf").write_text(
                        f"  readahead.fault_around_permissions = {saved}\n", encoding="utf-8")
                conf = staged / "tunables.conf"
                conf.write_bytes(b"readahead.dynamic_readahead=1\nreadahead.fault_around_permissions=1\n")
                env = {**os.environ, "NVBASE": base.as_posix(), "MODID": modid, "MODPATH": staged.as_posix()}
                subprocess.run([BASH, "-c", 'abort() { exit 1; }; . "$1"', "bash", script.as_posix()],
                               check=True, env=env, timeout=15)
                self.assertEqual(conf.read_text(encoding="utf-8").splitlines(),
                                 ["readahead.dynamic_readahead=1", f"readahead.fault_around_permissions={expected}"])

    @unittest.skipUnless(BASH, "needs bash")
    def test_companion_leaves_uid_list_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            stock = temp / "sys/module/dynamic_readahead/parameters"
            legacy = temp / "sys/module/memory/parameters"
            stock.mkdir(parents=True)
            legacy.mkdir(parents=True)
            uid = stock / "fault_around"
            stale = legacy / "fault_around_app"
            uid.write_bytes(b"10123\n")
            stale.write_bytes(b"10234\n")
            conf = temp / "tunables.conf"
            conf.write_bytes(b"zram.recomp.enable=0\nfault_around.app_uids=12345\n")
            config = temp / "config.gz"
            config.write_bytes(gzip.compress(b"CONFIG_SAIL_DYNAMIC_READAHEAD=m\n"))
            script = r'''
set -eu
MODDIR="$1"
. "$MODDIR/common.sh"
abk_log() { :; }
abk_readahead_supported
abk_apply_early_knobs
[ ! -e "$2/enable" ]
printf 'N\n' > "$2/enable"
abk_pid_write() { :; }
sleep() { exit 0; }
abk_readahead_supervisor_main
'''
            shell_path = str(ROOT / "ksu/abk_runtime_tunables").replace("\\", "/")
            env = {**os.environ, "ABK_SYS_ROOT": (temp / "sys").as_posix(),
                   "ABK_CONF": conf.as_posix(), "ABK_STATE_DIR": temp.as_posix(),
                   "ABK_RUN_DIR": temp.as_posix(), "ABK_GETPROP": "false",
                   "ABK_PROC_CONFIG": config.as_posix()}
            subprocess.run([BASH, "-c", script, "bash", shell_path, stock.as_posix()],
                           env=env, check=True, timeout=15)
            self.assertEqual((stock / "enable").read_bytes(), b"Y\n")
            self.assertEqual(uid.read_bytes(), b"10123\n")
            self.assertEqual(stale.read_bytes(), b"10234\n")

    @unittest.skipUnless(BASH, "needs bash")
    def test_companion_fault_around_access_guards(self):
        companion = (ROOT / "ksu/abk_runtime_tunables").as_posix()
        original = "u:object_r:sysfs:s0"
        target = "u:object_r:sailboat_sysfs_fault_around:s0"
        script = r'''
set -eu
MODDIR="$1"
. "$MODDIR/common.sh"
. "$MODDIR/fault-around-access.sh"
ABK_SYS_ROOT=$(readlink -f "$2/sys")
node="$ABK_SYS_ROOT/module/dynamic_readahead/parameters/fault_around"
root="$2"
abk_getprop() { test "$1" = ro.mi.os.version.name; printf '%s' "$ROM"; }
abk_log() { :; }
abk_warn() { :; }
abk_fault_around_apply_rules() { printf 'policy\n' >> "$root/calls"; [ "$FAIL_AT" != policy ]; }
stat() {
  [ "$3" = "$node" ] || exit 10
  if [ -f "$root/stat-error" ]; then rm "$root/stat-error"; return 1; fi
  cat "$root/stat"
}
ls() { [ "$2" = "$node" ] || exit 11; printf '%s %s\n' "$(cat "$root/label")" "$node"; }
chcon() {
  [ "$2" = "$node" ] || exit 12
  printf 'label:%s\n' "$1" >> "$root/calls"
  [ "$FAIL_AT" != label ] || return 1
  printf '%s' "$1" > "$root/label"
}
chown() {
  [ "$2" = "$node" ] || exit 13
  case "$1" in
    0:1000)
      printf 'owner\n' >> "$root/calls"
      [ "$FAIL_AT" != owner ] || return 1
      printf '0:1000:660' > "$root/stat"
      if [ "$FAIL_AT" = readback ]; then : > "$root/stat-error"; fi
      ;;
    0:0) printf 'owner:restore\n' >> "$root/calls"; printf '0:0:660' > "$root/stat" ;;
    *) exit 13 ;;
  esac
}
rc=0
abk_fault_around_access || rc=$?
[ "$rc" = "$EXPECT_RC" ]
'''
        for name, opt, rom, mode, meta, label, failure, calls, result, rc in (
            ("default on", "", "OS4.0", "y", "0:0:660", original, "", ["policy", "label:" + target, "owner"], target, 0),
            ("explicit opt-out", "0", "OS4.0", "y", "0:0:660", original, "", [], original, 0),
            ("not HyperOS", "1", "", "y", "0:0:660", original, "", [], original, 0),
            ("not built-in", "1", "OS4.0", "m", "0:0:660", original, "", [], original, 0),
            ("unknown mode", "1", "OS4.0", "y", "0:0:666", original, "", [], original, 0),
            ("ROM label", "1", "OS4.0", "y", "0:1000:660", "u:object_r:sysfs_vendor:s0", "", [], "u:object_r:sysfs_vendor:s0", 0),
            ("already ready", "1", "OS4.0", "y", "0:1000:660", target, "", [], target, 0),
            ("policy rejected", "1", "OS4.0", "y", "0:0:660", original, "policy", ["policy"], original, 1),
            ("relabel rejected", "1", "OS4.0", "y", "0:0:660", original, "label", ["policy", "label:" + target], original, 1),
            ("group rejected", "1", "OS4.0", "y", "0:0:660", original, "owner", ["policy", "label:" + target, "owner", "label:" + original], original, 1),
            ("group read-back fails", "1", "OS4.0", "y", "0:0:660", original, "readback", ["policy", "label:" + target, "owner", "owner:restore", "label:" + original], original, 1),
            ("configured", "1", "OS4.0", "y", "0:0:660", original, "", ["policy", "label:" + target, "owner"], target, 0),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                temp = Path(tmp)
                node = temp / "sys/module/dynamic_readahead/parameters/fault_around"
                node.parent.mkdir(parents=True)
                node.write_bytes(b"10123\n")
                (node.parent / "enable").write_bytes(b"Y\n")
                (temp / "stat").write_text(meta, encoding="utf-8")
                (temp / "label").write_text(label, encoding="utf-8")
                (temp / "calls").touch()
                conf = temp / "tunables.conf"
                conf.write_text(f"readahead.fault_around_permissions={opt}\n", encoding="utf-8")
                config = temp / "config.gz"
                config.write_bytes(gzip.compress(f"CONFIG_SAIL_DYNAMIC_READAHEAD={mode}\n".encode()))
                env = {**os.environ, "ABK_CONF": conf.as_posix(), "ABK_PROC_CONFIG": config.as_posix(),
                       "ABK_STATE_DIR": temp.as_posix(), "ABK_RUN_DIR": temp.as_posix(),
                       "ROM": rom, "FAIL_AT": failure, "EXPECT_RC": str(rc)}
                subprocess.run([BASH, "-c", script, "bash", companion, temp.as_posix()],
                               env=env, check=True, timeout=15)
                self.assertEqual((temp / "calls").read_text().splitlines(), calls)
                self.assertEqual((temp / "label").read_text(), result)
                self.assertEqual((temp / "stat").read_text(), "0:1000:660" if name in {"configured", "default on"} else meta)
                self.assertEqual(node.read_bytes(), b"10123\n")
                self.assertEqual((node.parent / "enable").read_bytes(), b"Y\n")

    def run_c_fixture(self, source):
        with tempfile.TemporaryDirectory() as tmp:
            test = Path(tmp) / "dra_test.c"
            exe = Path(tmp) / "dra_test"
            test.write_text(source, encoding="utf-8")
            subprocess.run([CC, "-std=c11", "-o", str(exe), str(test)], check=True, timeout=30)
            subprocess.run([exe], check=True, timeout=10)

    @unittest.skipUnless(CC, "needs a host C compiler")
    def test_callbacks_against_host_stubs(self):
        source = (ROOT / "files" / dra.SOURCE).read_text(encoding="utf-8")
        start = source.index("#define SAIL_DRA_UID_BASE")
        stubs = (ROOT / "tests/dynamic_readahead_stubs.h").read_text(encoding="utf-8")
        self.run_c_fixture(stubs + source[start:] + CALLBACK_TESTS)

    @unittest.skipUnless(CC, "needs a host C compiler")
    def test_watermark_refresh_and_wrap(self):
        self.run_c_fixture(WATERMARK_STUBS + dra.WM_BLOCK + WATERMARK_TESTS)


CALLBACK_TESTS = r'''
static void test_registration(void)
{
    char out[PAGE_SIZE];

    for (int fail = 0; fail < 3; fail++) {
        fake_fail_at = fail;
        fake_registers = fake_unregisters = fake_syncs = fake_errors = 0;
        assert(sail_dra_init() == -ENOMEM);
        assert(!sail_dra_ready && fake_hooks == 0);
        assert(fake_registers == fail + 1);
        assert(fake_unregisters == fail && fake_syncs == (fail != 0));
        for (int i = 0; i < fail; i++)
            assert(fake_order[i] == fail - 1 - i);
        assert(fake_errors == 1);
        assert(sail_dra_fault_get(out, NULL) == -ENODEV);
    }
    fake_fail_at = -1;
    fake_registers = fake_unregisters = fake_syncs = fake_errors = 0;
    assert(sail_dra_init() == 0);
    assert(sail_dra_ready && fake_hooks == 7 && fake_registers == 3);
    sail_dra_exit();
    assert(!sail_dra_ready && fake_hooks == 0);
    assert(fake_unregisters == 3 && fake_syncs == 1 && fake_errors == 0);
    for (int i = 0; i < 3; i++)
        assert(fake_order[i] == 2 - i);
    assert(sail_dra_fault_get(out, NULL) == -ENODEV);
}

int main(void)
{
    char out[PAGE_SIZE];
    bool fault = true;
    unsigned long limit = 96, start = 99;
    unsigned int size = 99, async_size = 99;
    struct file_ra_state file_ra = { 128 };
    struct readahead_control ra = { &file_ra };

    test_registration();
    assert(sail_dra_fault_set("10000", NULL) == -ENODEV);
    assert(sail_dra_fault_get(out, NULL) == -ENODEV);
    fake_registers = fake_unregisters = fake_syncs = 0;
    assert(sail_dra_init() == 0);
    assert(sail_dra_fault_set("0", NULL) == 0);
    assert(sail_dra_fault_get(out, NULL) == 0);
    assert(sail_dra_fault_set("invalid", NULL) == -EINVAL);
    assert(sail_dra_fault_set("9999", NULL) == -EINVAL);
    assert(sail_dra_fault_set("10512", NULL) == -ENOSPC);
    assert(sail_dra_fault_set("10000", NULL) == 0);
    assert(sail_dra_fault_set("110511", NULL) == 0);
    assert(sail_dra_fault_get(out, NULL) == 12);
    assert(strcmp(out, "10000\n10511\n") == 0);
    sail_dra_enable = false;
    fake_uid = 1000;
    sail_dra_adjust_fault_around(NULL, NULL, &fault);
    assert(!fault);
    fake_uid = 110511;
    fault = true;
    sail_dra_adjust_fault_around(NULL, NULL, &fault);
    assert(!fault);
    fake_uid = 10512;
    fault = true;
    sail_dra_adjust_fault_around(NULL, NULL, &fault);
    assert(fault);
    fault = false;
    sail_dra_adjust_fault_around(NULL, NULL, &fault);
    assert(!fault);
    assert(sail_dra_fault_set("0", NULL) == 0);
    assert(sail_dra_fault_get(out, NULL) == 0);

    sail_dra_adjust_readahead(NULL, &ra, &limit);
    assert(limit == 96);
    sail_dra_enable = true;
    sail_dra_adjust_readahead(NULL, &ra, &limit);
    assert(limit == 96);
    fake_lowmem = true;
    fake_node.name = "background_extra";
    sail_dra_adjust_readahead(NULL, &ra, &limit);
    assert(limit == 96);
    fake_node.name = "background";
    fake_rt = true;
    sail_dra_adjust_readahead(NULL, &ra, &limit);
    assert(limit == 96);
    fake_rt = false;
    sail_dra_adjust_readahead(NULL, &ra, &limit);
    assert(limit == 64);
    limit = 16;
    sail_dra_adjust_readahead(NULL, &ra, &limit);
    assert(limit == 16);
    sail_dra_adjust_readaround(NULL, 128, 3, &start, &size, &async_size);
    assert(start == 0 && size == 64 && async_size == 16);
    sail_dra_adjust_readaround(NULL, 128, 100, &start, &size, &async_size);
    assert(start == 68 && size == 64 && async_size == 16);
    for (unsigned int idx = 0; idx < 512; idx++) {
        snprintf(out, sizeof(out), "%u\n", 10000 + idx);
        assert(sail_dra_fault_set(out, NULL) == 0);
    }
    assert(sail_dra_fault_get(out, NULL) == 512 * 6);
    assert(strcmp(out + 511 * 6, "10511\n") == 0);
    assert(sail_dra_fault_set("0", NULL) == 0);
    assert(sail_dra_fault_get(out, NULL) == 0);
    sail_dra_exit();
    assert(sail_dra_fault_get(out, NULL) == -ENODEV);
    return 0;
}
'''

WATERMARK_STUBS = r'''
#include <assert.h>
#include <limits.h>
#include <stdbool.h>

#define HZ 100UL
#define NR_FREE_PAGES 0
#define IS_ENABLED(config) 1
#define IS_MODULE(config) 0
#define READ_ONCE(val) (val)
#define WRITE_ONCE(dest, val) ((dest) = (val))
#define DEFINE_SPINLOCK(lock) int lock
#define spin_trylock(lock) lock_available
#define spin_unlock(lock) ((void)0)
#define time_after_eq(a, b) ((long)((a) - (b)) >= 0)
#define for_each_zone(zone) for ((zone) = zones; (zone) < zones + 2; (zone)++)
#define high_wmark_pages(zone) ((zone)->high)
#define global_zone_page_state(stat) free_pages

struct zone { unsigned long high; };
static struct zone zones[] = {{ 30 }, { 20 }};
static unsigned long jiffies, free_pages;
static bool lock_available = true;
'''

WATERMARK_TESTS = r'''
int main(void)
{
    jiffies = ULONG_MAX - 50;
    free_pages = 50;
    assert(!sail_dra_is_lowmem());
    free_pages = 49;
    assert(sail_dra_is_lowmem());
    zones[1].high = 40;
    free_pages = 50;
    jiffies += HZ - 1;
    assert(!sail_dra_is_lowmem());
    jiffies++;
    lock_available = false;
    assert(!sail_dra_is_lowmem());
    lock_available = true;
    assert(sail_dra_is_lowmem());
    free_pages = 70;
    assert(!sail_dra_is_lowmem());
    return 0;
}
'''


if __name__ == "__main__":
    unittest.main()
