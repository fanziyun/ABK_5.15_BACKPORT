#!/usr/bin/env bash
# End-to-end smoke test for abk_5_15_backport.
#
# Builds a disposable KERNEL_ROOT from a source kernel tree (only the files
# the module touches), runs setup.sh for both children twice (idempotency),
# and asserts the reported statuses and in-tree markers.
#
# Usage:
#   bash tests/smoke.sh /path/to/android13-5.15-common-kernel-tree
#
# The source tree only needs the paths listed in SMOKE_FILES; a full checkout
# works as-is.

set -euo pipefail

MODULE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE_TREE="${1:-${SMOKE_SOURCE_TREE:-}}"

if [ -z "$SOURCE_TREE" ]; then
  echo "usage: bash tests/smoke.sh /path/to/kernel-common-tree" >&2
  echo "(or set SMOKE_SOURCE_TREE; a tree at ../linux-common-android13-5.15 is picked up automatically)" >&2
  exit 2
fi
if [ ! -d "$SOURCE_TREE" ]; then
  echo "source tree not found: $SOURCE_TREE" >&2
  exit 2
fi

SMOKE_FILES=(
  Makefile
  Documentation/admin-guide/kernel-parameters.txt
  Documentation/admin-guide/cgroup-v2.rst
  fs/file.c
  mm/page_alloc.c
  mm/compaction.c
  mm/internal.h
  kernel/rcu/Kconfig
  kernel/rcu/tree_nocb.h
  mm/oom_kill.c
  mm/vmscan.c
  # Batch 38: buddyinfo_nolock is the module's first mm/vmstat.c group.
  mm/vmstat.c
  mm/memcontrol.c
  # Batch 37 (MGLRU v4): the workingset and deactivation groups anchor here.
  mm/workingset.c
  mm/swap.c
  # Batch 49: the prefault placement group rewrites lru_gen_add_page()'s
  # generation formula in this header.
  include/linux/mm_inline.h
  include/linux/swap.h
  include/linux/cgroup-defs.h
  include/linux/cpuset.h
  include/linux/mmzone.h
  include/linux/memcontrol.h
  include/linux/randomize_kstack.h
  include/linux/sched.h
  include/linux/psi_types.h
  include/linux/psi.h
  include/trace/hooks/dtask.h
  include/trace/hooks/mm.h
  include/trace/hooks/vmscan.h
  include/trace/hooks/rwsem.h
  drivers/android/vendor_hooks.c
  kernel/cgroup/cgroup-internal.h
  kernel/cgroup/cgroup.c
  kernel/cgroup/cpuset.c
  kernel/sched/sched.h
  kernel/sched/core.c
  kernel/sched/fair.c
  kernel/sched/rt.c
  kernel/sched/features.h
  kernel/sched/stats.h
  kernel/sched/psi.c
  kernel/sched/cpufreq_schedutil.c
  kernel/fork.c
  kernel/locking/semaphore.c
  kernel/locking/mutex.c
  kernel/locking/rwsem.c
  init/main.c
  net/core/sock.c
  block/blk-mq.c
  drivers/block/loop.c
  drivers/block/loop.h
  drivers/block/zram/Kconfig
  drivers/block/zram/zram_drv.h
  drivers/block/zram/zram_drv.c
  mm/zsmalloc.c
  include/linux/zsmalloc.h
  arch/arm64/configs/gki_defconfig
  mm/Kconfig
  mm/readahead.c
  mm/filemap.c
  mm/khugepaged.c
  mm/madvise.c
  include/linux/huge_mm.h
  include/uapi/asm-generic/mman-common.h
  drivers/gpu/drm/drm_atomic_helper.c
  # Batch 15: ABK_ABI_PATCH_SUITE absorption.  The absorbed groups anchor in
  # these files; without them smoke's fixture reports blocked_by_shape for
  # pid_alloc_hotpath_phase2, slab_alloc_free_hotpath,
  # hugepage_fault_alloc_fastpath and every blk_mq_async_depth /
  # sched-refinement / EEVDF step.
  kernel/pid.c
  mm/slub.c
  mm/huge_memory.c
  mm/memory.c
  # The of/address.c ranges-parser overlay runs for every baseline and
  # requires the target file to exist before it reads its gate.
  drivers/of/address.c
  # The moon_kmsg payload appends its obj-y line to this Makefile, so the
  # fixture must carry the pristine file for the append and rollback checks.
  drivers/input/Makefile
  include/linux/blkdev.h
  block/blk-core.c
  block/blk-mq-sched.c
  block/blk-sysfs.c
  # Batch 20: the quiesced elevator switch renames the elevator_switch_mq()
  # declaration in blk.h; without this file the group degrades to
  # blocked_by_shape in smoke only (the reference trees do carry it).
  block/blk.h
  block/elevator.c
  block/mq-deadline.c
  block/bfq-iosched.c
  block/kyber-iosched.c
  include/linux/sched/nohz.h
  include/linux/tick.h
  kernel/time/tick-sched.c
  kernel/sched/idle.c
  # Batch 31: the arm64 pte_mkwrite() dirty guard (5.15.196).
  arch/arm64/include/asm/pgtable.h
  # Batch 35: the page-cache shadow sweeps (mm/truncate.c) and the
  # struct zap_details the MADV_DONTNEED page-table reclaim marks (mm.h).
  mm/truncate.c
  include/linux/mm.h
  # Batch 34: the non-return per-CPU atomics become load LSE atomics
  # (mainline 535fdfc5a228) -- the whole group is this header.
  arch/arm64/include/asm/percpu.h
  # Batch 35: the FUSE write-path prefault (faa794dd2e17).
  fs/fuse/file.c
  # Batch 37: the lru_add drain filter is the module's first mm/swap.c group.
  # mm/swap.c is already listed once above, so it is not repeated here.
  # Batch 38: swap_readahead_lru_add_drain is the first group to write
  # mm/swap_state.c, so the file has to be in the smoke fixture too.
  mm/swap_state.c
  # Batch 40: erofs_readahead_relaxed_gfp is the module's first fs/erofs/
  # group and spans five files -- the request struct, the two decompressors
  # that allocate the bounce pages, the pcluster header the mode bit rides on,
  # and zdata.c.  Missing any one of them degrades the whole group to
  # blocked_by_shape in smoke only (the reference trees do carry all five).
  fs/erofs/compress.h
  fs/erofs/decompressor.c
  fs/erofs/decompressor_lzma.c
  fs/erofs/zdata.c
  fs/erofs/zdata.h
  # Batch 41: vm_kcompressd_swapout appends its whole engine here, so smoke
  # needs the pristine file both to run the group over it and to compare the
  # rollback against.  Without it the group degrades to blocked_by_shape in
  # smoke only (the reference trees carry it).
  mm/page_io.c
  # Batch 70: smaps_migration_guard -- the module's first fs/proc group.
  # Without it the group degrades to blocked_by_shape in smoke only.
  fs/proc/task_mmu.c
)

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
KERNEL_ROOT="$WORK/root"
mkdir -p "$KERNEL_ROOT/common" "$KERNEL_ROOT/build/kernel"

dra_mode="${SAIL_515_DYNAMIC_READAHEAD:-y}"
case "$dra_mode" in
  m|y) SMOKE_FILES+=(mm/Makefile) ;;
esac

smart_cache_mode=n
if [[ "${SAIL_515_XR_ZRAM-1}" =~ ^[[:space:]]*1[[:space:]]*$ ]]; then
  smart_cache_mode=y
  SMOKE_FILES+=(mm/Kconfig mm/Makefile)
fi

case "${ABK_515_IORAP2:-y}" in
  m|y) SMOKE_FILES+=(drivers/misc/Kconfig drivers/misc/Makefile) ;;
esac

for rel in "${SMOKE_FILES[@]}"; do
  mkdir -p "$KERNEL_ROOT/common/$(dirname "$rel")"
  cp "$SOURCE_TREE/$rel" "$KERNEL_ROOT/common/$rel"
done

export KERNEL_ROOT
export DEFCONFIG="$KERNEL_ROOT/common/arch/arm64/configs/gki_defconfig"
export CUSTOM_EXTERNAL_MODULE_STAGE="after_patch"
unset ABK_MODULE_CHILD_ID || true

python_bin="$(command -v python3 || command -v python)"

# The engine gates on text anchors, so a group whose upstream commit the target
# baseline already carries correctly reports already_present.  Expected counts
# therefore come from tests/sublevel_matrix.py, keyed by the tree's SUBLEVEL.
SUB_LEVEL="${ABK_TEST_SUB_LEVEL:-$(awk '$1 == "SUBLEVEL" && $2 == "=" { print $3; exit }' "$SOURCE_TREE/Makefile")}"
if [ -z "$SUB_LEVEL" ]; then
  echo "could not determine SUBLEVEL from $SOURCE_TREE/Makefile; set ABK_TEST_SUB_LEVEL" >&2
  exit 2
fi

# Reject an unsupported baseline BEFORE pass 1 rewrites the tree.  Without this
# the graft runs, mutates every file, and only then dies inside the matrix
# lookup -- two wasted minutes and a dirty tree.  Batch 44 dropped the
# 5.15.167/.178/.194 release baselines, so only the rolling lts SUBLEVEL is
# valid.  The failure is deliberately loud: a rolled lts has to be re-keyed and
# re-proven, not silently audited against the old row.
if ! "$python_bin" - "$MODULE_DIR/tests" "$SUB_LEVEL" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sublevel_matrix
print("supported: " + ", ".join(sublevel_matrix.SUPPORTED))
sys.exit(0 if sys.argv[2] in sublevel_matrix.SUPPORTED else 1)
PY
then
  echo "unsupported baseline 5.15.$SUB_LEVEL; the lts row in tests/sublevel_matrix.py must be re-keyed and re-proven before this tree can be audited" >&2
  exit 2
fi
echo "== target baseline: 5.15.$SUB_LEVEL =="

echo "== pass 1: graft =="
bash "$MODULE_DIR/setup.sh" >"$WORK/pass1.log" 2>&1 || { cat "$WORK/pass1.log"; exit 1; }
tail -2 "$WORK/pass1.log"
cp -r "$KERNEL_ROOT/abk_5_15_backport_reports" "$WORK/pass1_reports"

echo "== pass 2: idempotency =="
bash "$MODULE_DIR/setup.sh" >"$WORK/pass2.log" 2>&1 || { cat "$WORK/pass2.log"; exit 1; }
tail -2 "$WORK/pass2.log"

echo "== assertions =="
fail() { echo "FAIL: $*" >&2; exit 1; }

iorap_mode="${ABK_515_IORAP2:-y}"
case "$iorap_mode" in
  m|y)
    grep -qx "CONFIG_SAILBOAT_IORAP2=$iorap_mode" "$DEFCONFIG" \
      || fail "IORAP2 does not match mode $iorap_mode"
    for rel in drivers/misc/iorap2.c drivers/misc/iorap2_v3.h; do
      cmp "$MODULE_DIR/files/$rel" "$KERNEL_ROOT/common/$rel"
    done
    ;;
  n)
    [ ! -e "$KERNEL_ROOT/common/drivers/misc/iorap2.c" ] \
      || fail "IORAP2 was installed despite opt-out"
    ;;
esac

# The per-child JSON assertions below are the authoritative degradation gate:
# they compare the exact status summaries against sublevel_matrix (whose
# KNOWN_DEBT table is empty since the .211 blockers were closed, so every group
# of every child must land on every baseline), so a blanket log grep here would
# wrongly fail a baseline that legitimately reports already_present.  Missing
# report files are guarded inside the loop itself.
for child in stable_backport_core stable_perf_backport stable_display_fix; do
  [ -f "$WORK/pass1_reports/$child/${child}_report.json" ] || fail "missing pass1 report for $child"
  [ -f "$KERNEL_ROOT/abk_5_15_backport_reports/$child/${child}_report.json" ] || fail "missing pass2 report for $child"
  "$python_bin" - "$WORK/pass1_reports/$child/${child}_report.json" \
      "$KERNEL_ROOT/abk_5_15_backport_reports/$child/${child}_report.json" \
      "$MODULE_DIR/tests" "$SUB_LEVEL" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[3])
import sublevel_matrix

p1 = json.load(open(sys.argv[1]))
p2 = json.load(open(sys.argv[2]))
sub_level = sys.argv[4]
child = p1["child"]
exp1 = sublevel_matrix.status_summary(sub_level, child)
exp2 = sublevel_matrix.idempotent_summary(sub_level, child)
assert p1["status_summary"] == exp1, (child, sub_level, "pass1", p1["status_summary"], exp1)
assert p2["status_summary"] == exp2, (child, sub_level, "pass2", p2["status_summary"], exp2)
debts = sublevel_matrix.debt(sub_level, child)
degraded = [g["key"] for g in p1["groups"]
            if g["status"] not in ("applied", "already_present")
            and debts.get(g["key"]) != g["status"]]
assert not degraded, (child, sub_level, "degraded groups", degraded)
print(f"  {child}: pass1={p1['status_summary']} pass2={p2['status_summary']}")
PY
done

# Markers that must be present on every supported baseline: either this module
# grafted them, or the baseline already carried the upstream commit.
grep -q "alloc_fdtable(unsigned int slots_wanted)" "$KERNEL_ROOT/common/fs/file.c" \
  || fail "fdtable conventions marker missing"
# The kstack KABI slot marker only exists where randomize_kstack_pertask really
# lands; on the .211 lts baseline it is a known debt (blocked_by_shape), so the
# marker is legitimately absent there.
if "$python_bin" - "$MODULE_DIR/tests" "$SUB_LEVEL" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sublevel_matrix
sub = sys.argv[2]
key = "randomize_kstack_pertask"
expected = (key not in sublevel_matrix.pre_applied(sub, "stable_perf_backport")
            and key not in sublevel_matrix.debt(sub, "stable_perf_backport"))
sys.exit(0 if expected else 1)
PY
then
  grep -q "ANDROID_KABI_USE(8" "$KERNEL_ROOT/common/include/linux/sched.h" \
    || fail "kstack KABI slot marker missing"
else
  echo "  kstack KABI slot marker not expected on 5.15.$SUB_LEVEL (known debt)"
fi
grep -q "cgroup_free_wq" "$KERNEL_ROOT/common/kernel/cgroup/cgroup.c" \
  || fail "cgroup wq split marker missing"
grep -q "__raise_softirq_irqoff(SCHED_SOFTIRQ);" "$KERNEL_ROOT/common/kernel/sched/core.c" \
  || fail "nohz core.c marker missing"
grep -q '"reclaim",' "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "memory.reclaim cft entry missing"
grep -q "psi_account_irqtime" "$KERNEL_ROOT/common/kernel/sched/psi.c" \
  || fail "PSI IRQ accounting missing"
grep -q "android_vh_resched_curr_lazy" "$KERNEL_ROOT/common/include/trace/hooks/dtask.h" \
  || fail "lazy preemption hook missing"
grep -q "android_vh_mutex_wakeup_patch" "$KERNEL_ROOT/common/kernel/locking/mutex.c" \
  || fail "mutex wakeup patch hook missing"
# blk_mq_quiesced_elevator_switch is an upstream-shape rewrite with no marker of
# its own, so the check is the rewritten call site itself: this module wrote it
# on 167/178/194 and the baseline already carried it on 216.
grep -q "elevator_switch(q, NULL);" "$KERNEL_ROOT/common/block/blk-mq.c" \
  || fail "quiesced elevator switch call site missing"
# Same shape for sched_steal_time_excess_drop: markerless upstream rewrite, so
# the rewritten accumulator store is the assertion (grafted on 167/178, already
# upstream on 194/216).
grep -q "rq->prev_steal_time_rq = prev_steal;" \
  "$KERNEL_ROOT/common/kernel/sched/core.c" \
  || fail "excess steal time drop missing"
# The smart-freq payload's load-bearing markers.  The group is inert by *default*
# (the knob ships off), so nothing in the pass-1 status proves the gated form is
# the one in the tree -- and an older payload mixed into this file would be a
# duplicate-definition compile failure, not a status the report could show.
if "$python_bin" - "$MODULE_DIR/tests" "$SUB_LEVEL" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sublevel_matrix
sub = sys.argv[2]
key = "schedutil_smart_policy"
expected = (key not in sublevel_matrix.pre_applied(sub, "stable_perf_backport")
            and key not in sublevel_matrix.debt(sub, "stable_perf_backport"))
sys.exit(0 if expected else 1)
PY
then
  grep -q "static bool abk_sf_dvfs_owned(struct cpufreq_policy \*policy)" \
    "$KERNEL_ROOT/common/kernel/sched/cpufreq_schedutil.c" \
    || fail "smart-freq DVFS-ownership gate missing"
  grep -q "static bool abk_sf_enable = false;" \
    "$KERNEL_ROOT/common/kernel/sched/cpufreq_schedutil.c" \
    || fail "smart-freq policy is not the default-off payload"
  grep -q "module_param_cb(abk_sf_boosting" \
    "$KERNEL_ROOT/common/kernel/sched/cpufreq_schedutil.c" \
    || fail "smart-freq reason state is not observable"
else
  echo "  smart-freq markers not expected on 5.15.$SUB_LEVEL (known debt)"
fi
grep -q "struct psi_trigger_ext" "$KERNEL_ROOT/common/include/linux/psi_types.h" \
  || fail "kernfs polling trigger wrapper missing"
# psi_cgroup_pressure_switch: the knob, the flag it drives, and the KMI promise
# that neither struct grew (a "bool enabled" in psi_group, or a psi_group
# pointer plus psi_files[] in struct cgroup, is the ACK 6.1 shape that cannot be
# ported onto a 5.15 psi_group embedded in struct cgroup).
grep -q 'name = "cgroup.pressure"' "$KERNEL_ROOT/common/kernel/cgroup/cgroup.c" \
  || fail "cgroup.pressure file missing"
grep -q "CGRP_PSI_DISABLED" "$KERNEL_ROOT/common/include/linux/cgroup-defs.h" \
  || fail "cgroup PSI accounting flag missing"
grep -q "psi_group_enabled" "$KERNEL_ROOT/common/kernel/sched/psi.c" \
  || fail "per-cgroup PSI accounting query missing"
grep -q "static ssize_t pressure_write(struct kernfs_open_file \*of, char \*buf," \
  "$KERNEL_ROOT/common/kernel/cgroup/cgroup.c" \
  || fail "trigger writer did not yield the cgroup_pressure_write name"
if grep -q "struct psi_group \*psi;" "$KERNEL_ROOT/common/include/linux/cgroup-defs.h" \
   || grep -q "psi_files\[" "$KERNEL_ROOT/common/include/linux/cgroup-defs.h"; then
  fail "the ACK 6.1 struct cgroup growth leaked into the port"
fi
grep -q "calculate_zspage_chain_size" "$KERNEL_ROOT/common/mm/zsmalloc.c" \
  || fail "zsmalloc chain sizing missing"
# zsmalloc_free_zspage_out_of_lock: a dead zspage's pages must go back to the
# buddy allocator after class->lock is dropped.  Both halves matter -- a renamed
# helper that nothing calls would leave the old locked free exactly where it was.
grep -q "__free_zspage_lockless(struct zs_pool \*pool," "$KERNEL_ROOT/common/mm/zsmalloc.c" \
  || fail "zsmalloc zs_free() page-return was not split out of __free_zspage()"
# [^_] keeps this off __free_zspage(pool, class, zspage);, which contains the
# same call text and still stands in free_zspage().
if grep -q "[^_]free_zspage(pool, class, zspage);" "$KERNEL_ROOT/common/mm/zsmalloc.c"; then
  fail "zs_free() kept the class->lock-held free_zspage() call"
fi
# arm64_lse_percpu_load_atomics (535fdfc5a228): a markerless upstream-shape
# rewrite, so the load-form instruction and the flipped instantiations are the
# assertions -- and the store forms must be gone entirely, since a half-flip
# compiles and quietly keeps one far-executing op.
PERCPU_H="$KERNEL_ROOT/common/arch/arm64/include/asm/percpu.h"
grep -qF '#op_lse "\t%" #w "[val], %" #w "[tmp], %[ptr]\n"' "$PERCPU_H" \
  || fail "LSE per-CPU macro did not gain the load-form [tmp] destination"
grep -q "PERCPU_OP(add, add, ldadd)" "$PERCPU_H" \
  || fail "PERCPU_OP(add) was not flipped to ldadd"
grep -q "PERCPU_OP(andnot, bic, ldclr)" "$PERCPU_H" \
  || fail "PERCPU_OP(andnot) was not flipped to ldclr"
grep -q "PERCPU_OP(or, orr, ldset)" "$PERCPU_H" \
  || fail "PERCPU_OP(or) was not flipped to ldset"
grep -q "PERCPU_RET_OP(add, add, ldadd)" "$PERCPU_H" \
  || fail "PERCPU_RET_OP(add) lost its original ldadd"
if grep -qE "PERCPU_OP\((add, add, stadd|andnot, bic, stclr|or, orr, stset)\)" "$PERCPU_H"; then
  fail "a store-form PERCPU_OP instantiation survived the LSE load flip"
fi
grep -q "config RCU_NOCB_CPU_DEFAULT_ALL" \
  "$KERNEL_ROOT/common/kernel/rcu/Kconfig" \
  || fail "RCU default-all Kconfig option missing"
grep -q "cpumask_setall(rcu_nocb_mask)" \
  "$KERNEL_ROOT/common/kernel/rcu/tree_nocb.h" \
  || fail "RCU default-all mask setup missing"
grep -q "MADV_COLLAPSE" "$KERNEL_ROOT/common/include/uapi/asm-generic/mman-common.h" \
  || fail "MADV_COLLAPSE UAPI missing"
grep -q "madvise_collapse" "$KERNEL_ROOT/common/mm/khugepaged.c" \
  || fail "madvise_collapse implementation missing"
# Both khugepaged_scan_file() definitions (CONFIG_SHMEM on and off) must carry
# the new out-parameter.  A single one left at four parameters still greps as
# "madvise_collapse present" but does not compile -- that is exactly what the
# stub/signature step collision produced.
if grep -q "struct file \*file, pgoff_t start, struct page \*\*hpage)$" \
     "$KERNEL_ROOT/common/mm/khugepaged.c"; then
  fail "a 4-parameter khugepaged_scan_file() definition survived the graft"
fi
scan_file_defs="$(grep -c "^static void khugepaged_scan_file" "$KERNEL_ROOT/common/mm/khugepaged.c")"
[ "$scan_file_defs" = "2" ] \
  || fail "expected 2 khugepaged_scan_file() definitions, found $scan_file_defs"
grep -qE "^CONFIG_ZRAM_MULTI_COMP=y" "$KERNEL_ROOT/common/arch/arm64/configs/gki_defconfig" \
  || fail "defconfig lane did not enable ZRAM_MULTI_COMP"
grep -q 'trace_android_vh_ra_tuning_max_page' \
  "$KERNEL_ROOT/common/mm/readahead.c" \
  || fail "stock readahead max-page hook missing"
# The mmap read-around shrink is only reachable if the baseline carries the
# vendor-hook call site in mm/filemap.c; pin it so a hook-less baseline fails
# loudly instead of silently no-opping.
grep -q "trace_android_vh_tune_mmap_readaround" \
  "$KERNEL_ROOT/common/mm/filemap.c" \
  || fail "mmap read-around vendor-hook call site missing in mm/filemap.c"
# Batch 30: the mmap_miss decrement in do_async_mmap_readahead() is behind the
# page-lock test (e338d8353154, v6.18).  This module writes it on every
# baseline -- no Cc: stable, so no 5.15 tree can arrive with it -- and the
# grep is on the guarded form, so a run that silently dropped the hunk (or
# landed it unguarded) fails here instead of compiling a no-op.
grep -q "if (likely(!PageLocked(page))) {" \
  "$KERNEL_ROOT/common/mm/filemap.c" \
  || fail "mmap_miss concurrent-fault guard missing in mm/filemap.c"
# Batch 10-3: cached freeze reclaim accounting reaches memory.stat.  The
# freezer side reuses the upstream cgroup notify_frozen trace event, so there
# is nothing extra to assert there.
grep -q "cfr_reclaim_reclaimed" "$KERNEL_ROOT/common/mm/vmscan.c" \
  || fail "cached freeze reclaim accounting missing"
grep -q "abk_cfr_reclaim_reclaimed" "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "cached freeze reclaim memory.stat report missing"
# Batch 10-4: the secondary compressor must be registered at device creation
# (otherwise ZRAM_MULTI_COMP recompression is a silent no-op on every
# baseline), and the cgroup-v1 reclaim surface must exist for devices whose
# memory controller is mounted v1 rather than under /sys/fs/cgroup.
grep -q 'DEVICE_ATTR_RO(comp_size_stats)' "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "HyperOS compression-size stats missing"
grep -q 'static DEVICE_ATTR_RW(zgroup_enable)' "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "XR zram group enable attribute missing"
grep -q '"xswapd.swapout"' "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "XR memcg v1 writeback control missing"
grep -q 'sailboat_xr_loop_pin' "$KERNEL_ROOT/common/drivers/block/loop.c" \
  || fail "XR zram loop pin missing"
grep -q 'abk_recomp_algo' "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "zram secondary compressor registration missing"
# The secondary algorithm is zstd and its parameter is read-only (0444): a
# writable lz4hc default is what let the ROM's userspace daemon lock the
# primary onto the dominated algorithm on a 5.15.215 device.
grep -q 'abk_zram_recomp_algo\[CRYPTO_MAX_ALG_NAME\] = "zstd"' \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "zram secondary compressor is not the fixed zstd default"
grep -q 'sizeof(abk_zram_recomp_algo), 0444);' \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "zram secondary compressor parameter is writable"
# Batch 17: the batched writeback sweep, the two fixes it ships with (the
# wb_ctl UAF and the reserved-block leak) and the compressed-writeback halves.
grep -q "zram_writeback_endio" \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "zram writeback bio batching missing"
grep -q "kfree_rcu(wb_ctl, rcu)" \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "wb_ctl use-after-free fix (kfree_rcu) missing"
grep -q "zram_read_from_zspool_raw" \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "zram compressed writeback raw-object read missing"
grep -q "dev_attr_writeback_batch_size.attr" \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "writeback_batch_size attribute missing"
grep -q "dev_attr_compressed_writeback.attr" \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "compressed_writeback attribute missing"
# Negative side: the one-page synchronous submit has to be gone, and the 6.x
# zsmalloc mapping API the upstream patch uses must not have been copied in.
# Both needles carry their call shape: the new read path legitimately waits for
# its own read bio, and the comments name the upstream API.
if grep -q "err = submit_bio_wait(&bio);" \
     "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c"; then
  fail "zram writeback sweep still submits one page synchronously"
fi
# The needle carries its call shape: the new helper block *documents* the 6.x
# API by name in a comment, so a bare symbol needle would match that comment and
# fail the assertion it exists to protect.
if grep -q "zs_obj_read_begin(zram->mem_pool" \
     "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c"; then
  fail "zram compressed writeback copied the 6.x zsmalloc mapping API"
fi
# Batch 32: the release of a written-back slot, on both sides of the
# accounting.  The completion must free the object in place and keep the flags
# and attributes the read path needs, and the final release must not decrement
# ->huge_pages a second time -- so the save/restore dance the batching group
# generated has to be *gone*, not merely bypassed.
grep -q "ABK stable_515_backport: b0377ee80429" \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "zram written-back slot release (b0377ee80429) missing"
grep -q "if (!zram_test_flag(zram, index, ZRAM_WB))" \
  "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c" \
  || fail "zram_free_page() huge-page decrement is not guarded on ZRAM_WB"
# The needle is the dance's restore of the saved object size: it exists only in
# that block (the recompression path legitimately writes obj_size and priority
# after its own zram_free_page(), so those two are ambiguous here -- the
# function-scoped assertions in implementation_audit.py pin all three).
if grep -q "zram_set_obj_size(zram, index, size);" \
     "$KERNEL_ROOT/common/drivers/block/zram/zram_drv.c"; then
  fail "zram writeback still saves slot metadata to restore it after a free"
fi
grep -q 'cfr_reclaim_attempts %ld' "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "cgroup-v1 cfr_reclaim counters missing"
grep -q '.write = memory_reclaim,' "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "cgroup-v1 memory.reclaim entry missing"

# Batch 37: the memory-reclaim chain.  Three of its six groups rewrite the
# memory_reclaim() handler this module generates and the rest of the chain
# hangs off those, so what has to hold is the *end state*.  Group statuses
# cannot show it: each superseded group stops on a probe of its successor, so a
# run that silently lost the middle group would still report six applied
# groups.  The negative below is the regression the 0388536ac291/287d5fedb377
# pair exists to prevent -- the fixed 32-page cap without its follow-up.
grep -q "unsigned long batch_size = (nr_to_reclaim - nr_reclaimed) / 4;" \
  "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "proactive reclaim does not use a decaying batch"
if grep -q "min(nr_to_reclaim - nr_reclaimed, SWAP_CLUSTER_MAX)" \
     "$KERNEL_ROOT/common/mm/memcontrol.c"; then
  fail "proactive reclaim kept the fixed SWAP_CLUSTER_MAX cap (287d5fedb377 missing)"
fi
grep -q '"swappiness=%d"' "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "memory.reclaim does not parse the swappiness= key"
grep -q "swappiness == -1 ? NULL : &swappiness" \
  "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "the swappiness= value never reaches try_to_free_mem_cgroup_pages()"
grep -q "sc_swappiness(sc, memcg)" "$KERNEL_ROOT/common/mm/vmscan.c" \
  || fail "the scan balance does not read scan_control's swappiness"
grep -q "if (unlikely(sc->proactive && signal_pending(current)))" \
  "$KERNEL_ROOT/common/mm/vmscan.c" \
  || fail "the MGLRU scan does not abort for a pending signal"
grep -q "return -ERESTARTSYS;" "$KERNEL_ROOT/common/mm/memcontrol.c" \
  || fail "memory.reclaim still turns the freezer's signal into -EINTR"
grep -Fq 'sailboat_unfairmem: HyperOS mi_mem_engine proc ABI' \
  "$KERNEL_ROOT/common/mm/vmscan.c" || fail "the UnfairMemory graft is missing"
grep -Fq 'late_initcall(sailboat_unfairmem_init);' \
  "$KERNEL_ROOT/common/mm/vmscan.c" || fail "the UnfairMemory proc ABI has no initcall"

# The lru_add filter and its consumer's NULL tolerance are one change: the
# filter without the guard dereferences a vacated pagevec slot.
grep -q "if (page_ref_freeze(page, 1)) {" "$KERNEL_ROOT/common/mm/swap.c" \
  || fail "the lru_add drain does not filter a dead page"
grep -q "A drained add batch may have freed this slot already." \
  "$KERNEL_ROOT/common/mm/swap.c" \
  || fail "release_pages() does not tolerate a filtered pagevec slot"
# The new nested key has to be in the kernel's own manual, which is the half of
# 68cd9050d871 that no status can show.
grep -q "Swappiness value to reclaim with" \
  "$KERNEL_ROOT/common/Documentation/admin-guide/cgroup-v2.rst" \
  || fail "the memory.reclaim swappiness= key is undocumented"

# Batch 49: the MGLRU v7.2 reclaim-loop rework (0491e9f75c15 series).  The
# loop half is pinned on the shapes that replace the old aging/sizing
# coupling, and the dirty half on the per-batch flusher wake that replaces
# the once-per-loop one -- the negative below is the regression f37d3708b676
# exists to prevent (a wake that rarely fired while dirty pages kept
# reappearing at the LRU tail).  Superseded-group statuses cannot show any
# of this: every superseded group stops on its own probe.
grep -q "nr_batch = min_t(unsigned long, nr_to_scan, MIN_LRU_BATCH);" \
  "$KERNEL_ROOT/common/mm/vmscan.c" \
  || fail "the MGLRU reclaim loop does not clamp batches to MIN_LRU_BATCH"
grep -q "nr_to_scan = get_nr_to_scan(lruvec, sc, memcg, swappiness);" \
  "$KERNEL_ROOT/common/mm/vmscan.c" \
  || fail "the MGLRU scan budget is not computed once at loop entry"
if grep -q "\*need_aging = should_run_aging" "$KERNEL_ROOT/common/mm/vmscan.c"; then
  fail "should_run_aging() still computes nr_to_scan (163bc3d68c9f missing)"
fi
grep -q "if (stat.nr_unqueued_dirty == isolated) {" \
  "$KERNEL_ROOT/common/mm/vmscan.c" \
  || fail "the MGLRU eviction does not wake flushers per batch"
if grep -q "sc->nr.unqueued_dirty && sc->nr.unqueued_dirty == sc->nr.file_taken" \
     "$KERNEL_ROOT/common/mm/vmscan.c"; then
  fail "the once-per-loop flusher wake survived (f37d3708b676 missing)"
fi
grep -q "page_inc_gen(lruvec, page);" "$KERNEL_ROOT/common/mm/vmscan.c" \
  || fail "page_inc_gen() did not lose its reclaiming argument"
if grep -q "page_inc_gen(lruvec, page, true)" "$KERNEL_ROOT/common/mm/vmscan.c"; then
  fail "sort_page() still diverts dirty/writeback pages (75d4c3f5fb98 missing)"
fi
grep -q "else if (PageReferenced(page))" \
  "$KERNEL_ROOT/common/include/linux/mm_inline.h" \
  || fail "prefaulted file pages are not placed a generation up (6cbdd9726fb5 missing)"
grep -q "mark_page_accessed(page);" "$KERNEL_ROOT/common/mm/swap.c" \
  || fail "lru_cache_add() does not mark prefaulted file pages accessed"

# Batch 35: the write source buffer is prefaulted where the copy made no
# progress, not at the head of every retry (faa794dd2e17, v6.16).  Both halves
# are load-bearing and neither is visible in a pass-1 status: without the first
# the common path keeps its extra userspace touch (the whole point of the
# commit), and without the second the loop loses its forward-progress guarantee
# while still reading as a faithful port.  No ABK marker by design -- this is an
# upstream-shape rewrite -- so the call site itself is the assertion.
grep -q "while not holding the page lock:" "$KERNEL_ROOT/common/fs/fuse/file.c" \
  || fail "fuse write prefault did not move into the no-progress retry path"
if ! "$python_bin" - "$KERNEL_ROOT/common/fs/fuse/file.c" <<'PY'
import sys
text = open(sys.argv[1]).read()
sys.exit(1 if " again:\n\t\terr = -EFAULT;\n" in text else 0)
PY
then
  fail "fuse_fill_write_pages() still prefaults its source buffer on every retry"
fi

# Batch 13: the customize_alloc_gfp hook (declare/call/export) must be in the
# tree and the ABK fast-fail policy must really register on it.  The hook
# lines carry no ABK marker by design (upstream-shape), so assert the exact
# upstream text here instead.
grep -q "DECLARE_HOOK(android_vh_customize_alloc_gfp" \
  "$KERNEL_ROOT/common/include/trace/hooks/mm.h" \
  || fail "customize_alloc_gfp hook declaration missing"
grep -q "trace_android_vh_customize_alloc_gfp(&alloc_gfp, order);" \
  "$KERNEL_ROOT/common/mm/page_alloc.c" \
  || fail "customize_alloc_gfp slowpath call site missing"
grep -q "EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_customize_alloc_gfp);" \
  "$KERNEL_ROOT/common/drivers/android/vendor_hooks.c" \
  || fail "customize_alloc_gfp tracepoint export missing"
grep -q "register_trace_android_vh_customize_alloc_gfp(" \
  "$KERNEL_ROOT/common/mm/page_alloc.c" \
  || fail "gfp fast-fail policy does not register on the hook"
grep -q "abk_gfp_fastfail" "$KERNEL_ROOT/common/mm/page_alloc.c" \
  || fail "gfp fast-fail knobs missing"

# Batch 15: the absorbed ABK_ABI_PATCH_SUITE features.  Two of them are
# load-bearing enough to assert here and not only in the audits:
#   * sched_eevdf_core_fields takes ownership of the sched_entity KABI slots
#     1-4.  It is an anti-drift gate -- if the fair.c logic did not land the
#     group refuses and the slots stay ANDROID_KABI_RESERVE -- so the claim is
#     only expected where the group really applies.
#   * blk_mq_async_depth must carry the CONVERTED bfq/kyber assignments.  The
#     suite's raw form writes a request count into a per-word bit cap, which on
#     any realistic queue depth is >= one word, i.e. a throttle that never
#     throttles.  Asserting the conversion is what keeps that from regressing.
if "$python_bin" - "$MODULE_DIR/tests" "$SUB_LEVEL" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sublevel_matrix
sys.exit(0 if sublevel_matrix.applies(sys.argv[2], "stable_perf_backport",
                                      "sched_eevdf_core_fields") else 1)
PY
then
  grep -q "ANDROID_KABI_USE(1, u64 deadline);" \
    "$KERNEL_ROOT/common/include/linux/sched.h" \
    || fail "EEVDF did not claim sched_entity slot 1"
  grep -q "ANDROID_KABI_USE(3, s64 vlag);" \
    "$KERNEL_ROOT/common/include/linux/sched.h" \
    || fail "EEVDF did not claim sched_entity slot 3"
  # Batch 16 released slot 4 because the suite's u64 slice was written once and
  # read nowhere.  Batch 28 re-claimed it, because the rebuilt payload really
  # does read se->slice (update_deadline, the yield forfeit, PREEMPT_SHORT).
  grep -q "ANDROID_KABI_USE(4, u64 slice);" \
    "$KERNEL_ROOT/common/include/linux/sched.h" \
    || fail "EEVDF did not re-claim sched_entity slot 4 as u64 slice"
  grep -q "se = abk_pick_eevdf(cfs_rq, curr);" \
    "$KERNEL_ROOT/common/kernel/sched/fair.c" \
    || fail "EEVDF selector is not wired into pick_next_entity"
  # The Batch 28 rebuild: accumulators in, quadratic scans out.
  grep -q "abk_avg_vruntime_add(cfs_rq, se);" \
    "$KERNEL_ROOT/common/kernel/sched/fair.c" \
    || fail "EEVDF tree insert does not maintain the cfs_rq accumulators"
  grep -q "abk_eevdf_refresh_deadline(cfs_rq, curr);" \
    "$KERNEL_ROOT/common/kernel/sched/fair.c" \
    || fail "update_curr() does not own the EEVDF deadline refresh"
  grep -q "s64			avg_vruntime;" \
    "$KERNEL_ROOT/common/kernel/sched/sched.h" \
    || fail "struct cfs_rq has no EEVDF accumulator"
  grep -q "SCHED_FEAT(RUN_TO_PARITY, true)" \
    "$KERNEL_ROOT/common/kernel/sched/features.h" \
    || fail "RUN_TO_PARITY is not declared"
  grep -q "se = curr && curr->on_rq ? curr : __pick_first_entity(cfs_rq);" \
    "$KERNEL_ROOT/common/kernel/sched/fair.c" \
    || fail "EEVDF branch can hand pick_next_task_fair() a NULL entity"
fi
if "$python_bin" - "$MODULE_DIR/tests" "$SUB_LEVEL" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sublevel_matrix
sys.exit(0 if sublevel_matrix.applies(sys.argv[2], "stable_perf_backport",
                                      "blk_mq_async_depth") else 1)
PY
then
  grep -q "async_depth << shift" "$KERNEL_ROOT/common/block/kyber-iosched.c" \
    || fail "kyber async_depth is not unit-converted (throttle never fires)"
  grep -q "async_depth << bt->sb.shift" \
    "$KERNEL_ROOT/common/block/bfq-iosched.c" \
    || fail "bfq async_depth is not unit-converted (throttle never fires)"
fi

# The drm valid-clones revert must leave no trace of the 5.15.185 check on
# any baseline: 167/178 never carried it, 194/lts had it removed by the graft.
if grep -q "drm_atomic_check_valid_clones" \
     "$KERNEL_ROOT/common/drivers/gpu/drm/drm_atomic_helper.c"; then
  fail "drm valid clones check survived the graft"
fi

# The fs/file.c module marker only exists where this module rewrote the file;
# from 5.15.191 the baseline is already in the upstream shape and the fdtable
# conventions group correctly reports already_present without touching it.
if "$python_bin" - "$MODULE_DIR/tests" "$SUB_LEVEL" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import sublevel_matrix
sys.exit(0 if sublevel_matrix.applies(sys.argv[2], "stable_backport_core",
                                      "fdtable_alloc_conventions") else 1)
PY
then
  grep -q "ABK stable_515_backport" "$KERNEL_ROOT/common/fs/file.c" \
    || fail "module marker missing in fs/file.c"
else
  echo "  fs/file.c marker not expected on 5.15.$SUB_LEVEL (baseline already upstream)"
fi

# Batch 35: the page-cache shadow sweeps and the MADV_DONTNEED page-table pair.
# None of the four commits has a Cc: stable and no baseline carries its
# substrate (no page_cache_ra_order(), no folio_batched filemap_map_pages(),
# per-entry clear_shadow_entry()), so all four apply everywhere and the
# assertions are unconditional.  Each pair is pinned on the *end state* of both
# commits, not just the first: a run that landed 61c663e020d2 but not
# d3db2c042591 would still take the i_pages lock once per pagevec while walking
# the tree once per entry, which is the half the soft-lockup report is about.
grep -qF "clear_shadow_entries(mapping, indices[0], indices[nr-1]);" \
  "$KERNEL_ROOT/common/mm/truncate.c" \
  || fail "shadow-entry sweep (d3db2c042591) missing in mm/truncate.c"
# The needle carries the definition, not the bare name: the replacement blocks
# *document* the deleted wrappers by name in a comment, so a bare symbol needle
# would match that comment and fail the assertion it exists to protect.
if grep -q "static int invalidate_exceptional_entry" \
     "$KERNEL_ROOT/common/mm/truncate.c"; then
  fail "per-entry shadow helpers survived in mm/truncate.c"
fi
# The four MADV_DONTNEED page-table assertions that used to live here
# (reclaim_pt_is_enabled / try_to_free_pte / zap_details.reclaim_pt /
# madvise_batch_tlb_flush) were removed with their groups in v0.42.0:
# madvise_pt_reclaim (6375e95f381e) and madvise_batch_tlb_flush (43c4cfde7e37)
# freed empty PTE pages under mmap_read_lock and raced the smaps/reclaim
# page-table walkers on 5.15, panicking in smaps_pte_range on vermeer.  Only
# truncate_shadow_batch and truncate_shadow_batch_sweep survive from that batch
# (asserted above), so nothing in this module writes any of those four symbols
# any more and the assertions could only ever fail.

# Batch 41: kcompressd moves kswapd's swap-out compression to a per-node thread.
# The group is one whole engine appended to mm/page_io.c, and a pass-1 "applied"
# says nothing about whether it is alive: there is no knob on the baseline, and
# an engine that compiled but dequeued nothing would read exactly the same.  So
# the thread name, the admission gate that restricts it to kswapd, and the
# reference that keeps the swap slot valid while the page sits in the FIFO are
# all pinned here.  The group applies on every baseline (there is no upstream
# 5.15 patch, so nothing can pre-apply) and its only per-baseline variance --
# the android_vh_shrink_page_lock_owner_clear() replica -- is asserted
# conditionally below, because a call to a vendor hook the tree does not
# declare would not compile on 167/178/194.
PAGE_IO="$KERNEL_ROOT/common/mm/page_io.c"
grep -q '"Sail_kcompd%d", nid);' "$PAGE_IO" \
  || fail "the drain thread is not named Sail_kcompd per node"
grep -q "static void abk_kcompressd_do_swapout(struct page \*page)" "$PAGE_IO" \
  || fail "do_swapout() is missing, so nothing drains the queue"
grep -q "static bool abk_kcompressd_enqueue(struct abk_kcompressd_node \*kcd," "$PAGE_IO" \
  || fail "abk_kcompressd_enqueue() is missing"
grep -q 'register_sysctl("vm", abk_kcompressd_sysctl_table);' "$PAGE_IO" \
  || fail "vm.kcompressd is not registered"
grep -q "if (!current_is_kswapd())" "$PAGE_IO" \
  || fail "the kswapd-only gate is missing (direct reclaim would OOM)"
grep -q "get_page(page);" "$PAGE_IO" \
  || fail "the FIFO reference is missing, so the swap slot can be freed early"
grep -q "unlikely(!kfifo_out(&kcd->fifo, &head, sizeof(page)))" "$PAGE_IO" \
  || fail "the head-drain that keeps completion order is missing"
grep -q "if (!abk_kcompressd_threshold || unlikely(!kcd->task))" "$PAGE_IO" \
  || fail "the off/ disable check is missing, so vm.kcompressd=0 would not work"
# The early return has to hand the page lock back, because it skipped the
# __swap_writepage() that normally does it.  Without this, pageout() takes the
# 0 as PAGE_SUCCESS, its trylock_page() fails (shrink_page_list() still holds
# the lock), `keep:` comes after keep_locked:'s unlock_page() so it unlocks
# nothing, move_pages_to_lru() never unlocks either, and do_swapout()'s
# lock_page() sleeps forever with the whole FIFO pinned behind it.  This is a
# measured deadlock on vermeer, not a theoretical one.
#
# The check is scoped to the offload block, because page_io.c's pristine text
# already calls unlock_page() four times -- an unscoped grep for it would pass
# with the fix removed, which is exactly a test with no discriminating power.
sed -n '/if (abk_kcompressd_store(page)) {/,/^	}$/p' "$PAGE_IO" \
  | grep -q "unlock_page(page);" \
  || fail "the offload does not release the page lock, so do_swapout() deadlocks"
# Node lifecycle: the teardown is what stops every memory-hotplug removal from
# leaking a kthread, a ring and a task_struct, and the stop-aware predicate is
# what stops kthread_stop() from blocking forever on a thread nothing wakes
# (which would hold mem_hotplug_lock in write mode and wedge every other
# hotplug operation).  Neither is visible in a pass-1 status.
grep -q "static void abk_kcompressd_add_node(int nid)" "$PAGE_IO" \
  || fail "there is no way to bring a hot-plugged node's thread up"
grep -q "static void abk_kcompressd_del_node(int nid)" "$PAGE_IO" \
  || fail "the node teardown is missing, so hotplug removal leaks a kthread"
grep -q "register_memory_notifier(&abk_kcompressd_memory_nb);" "$PAGE_IO" \
  || fail "the memory notifier is not registered, so hotplug is never seen"
grep -q "case MEM_OFFLINE:" "$PAGE_IO" \
  || fail "the notifier does not handle MEM_OFFLINE"
grep -q "if (arg->status_change_nid < 0)" "$PAGE_IO" \
  || fail "the teardown is not gated on the node becoming memoryless"
grep -q "kthread_should_stop());" "$PAGE_IO" \
  || fail "the wait predicate is not stop-aware, so kthread_stop() can hang"
grep -q "wake_up_interruptible(&kcd->wait);" "$PAGE_IO" \
  || fail "the teardown does not wake the thread before kthread_stop()"
grep -q "kfifo_free(&kcd->fifo);" "$PAGE_IO" \
  || fail "the teardown does not free the ring"
grep -q "if (unlikely(!kcd->task)) {" "$PAGE_IO" \
  || fail "the enqueue can touch a ring whose node was off-lined"
# Tracepoint ownership: on the baseline that carries AOSP's
# android_vh_shrink_page_lock_owner_clear(), mm/page_io.c is the translation
# unit that *defines* its tracepoints (swap_writepage() already calls it there),
# and the engine must not define them a second time or link a second set of
# __tracepoint_ symbols.  On 167/178/194 there is no hook at all.  The tree's
# own pristine page_io.c is the probe -- the same one the group applies.
if grep -q "trace_android_vh_shrink_page_lock_owner_clear(page);" \
     "$SOURCE_TREE/mm/page_io.c"; then
  grep -q "trace_android_vh_shrink_page_lock_owner_clear(page);" "$PAGE_IO" \
    || fail "the vendor hook replica is missing on this baseline"
  [ "$(grep -c '^#define CREATE_TRACE_POINTS' "$PAGE_IO")" = "0" ] \
    || fail "the engine redefined CREATE_TRACE_POINTS"
else
  if grep -q "trace_android_vh_shrink_page_lock_owner_clear" "$PAGE_IO"; then
    fail "the graft called a vendor hook this baseline does not declare"
  fi
fi

# Batch 70: smaps_migration_guard is the module's first fs/proc write.  The
# helper plus all five guarded callers must be present: a helper without a
# caller still panics on that path, and the unguarded direct calls that
# remain are the device-private / device-exclusive cases only.
TASK_MMU="$KERNEL_ROOT/common/fs/proc/task_mmu.c"
grep -q "sailboat_smaps_migration_guard" "$TASK_MMU" \
  || fail "the smaps migration guard helper is missing"
grep -q "static struct page \*abk_smaps_migration_page(" "$TASK_MMU" \
  || fail "abk_smaps_migration_page() is missing"
[ "$(grep -c "abk_smaps_migration_page(swpent);" "$TASK_MMU")" = "2" ] \
  || fail "the smaps PTE + hugetlb callers are not both guarded"
[ "$(grep -c "abk_smaps_migration_page(entry);" "$TASK_MMU")" = "3" ] \
  || fail "the smaps PMD + pagemap callers are not all guarded"

# Batch 71: kcompressd_writeback_pin rewrites Batch 41's generated text so the
# deferred swap-out keeps the page under PG_writeback across the FIFO:
# set_page_writeback at enqueue, end_page_writeback once the drain holds the
# lock, and end_page_writeback again on the drain's !PageSwapCache drop path
# (which returns above the drain's own end).  All three edits carry the
# sailboat_kcompressd_wb_pin marker.  Bare set_page_writeback/end_page_writeback
# already exist in a pristine tree (__swap_writepage/end_swap_bio_write and
# Batch 41's body), so the load-bearing checks are the marker count and the
# edit-specific sequences, not a bare presence grep.  The superseded trylock-skip
# must be gone.
grep -q "sailboat_kcompressd_wb_pin" "$PAGE_IO" \
  || fail "the kcompressd writeback pin is missing"
[ "$(grep -c "sailboat_kcompressd_wb_pin" "$PAGE_IO")" = "3" ] \
  || fail "the writeback pin marker is not on all three edits (enqueue, drain, drop)"
# Enqueue edit: set_page_writeback immediately followed by unlock + return 0.
grep -A2 "set_page_writeback(page);" "$PAGE_IO" | grep -q "return 0;" \
  || fail "the enqueue writeback set is not in the offload branch"
# Drop-path edit: end_page_writeback immediately followed by put_page.
grep -A1 "end_page_writeback(page);" "$PAGE_IO" | grep -q "put_page(page);" \
  || fail "the drop-path writeback end is missing"

VMSCAN="$KERNEL_ROOT/common/mm/vmscan.c"
grep -qF "sailboat_kcompressd_swapcache_drop" "$VMSCAN" \
  || fail "the kcompressd swap-cache drop marker is missing in mm/vmscan.c"
grep -qF "list_splice_tail(&wb_retry_pages, page_list);" "$VMSCAN" \
  || fail "the one-shot swap-cache re-scan is missing in mm/vmscan.c"
grep -qF "wait_on_page_writeback(page);" "$VMSCAN" \
  || fail "the still-writeback wait is missing in mm/vmscan.c"
grep -qF "PF_KSWAPD" "$VMSCAN" \
  || fail "the drain-context fallback is missing in mm/vmscan.c"

grep -qF "sailboat_swapin_readahead_window" "$KERNEL_ROOT/common/mm/readahead.c" \
  || fail "swapin readahead window marker missing in mm/readahead.c"
grep -qF "sailboat_swapin_readahead_window" "$KERNEL_ROOT/common/mm/swap_state.c" \
  || fail "swapin readahead window marker missing in mm/swap_state.c"
grep -qF "sailboat_swapin_readahead_window" "$KERNEL_ROOT/common/mm/internal.h" \
  || fail "swapin readahead window marker missing in mm/internal.h"

grep -qF 'trace_android_vh_should_fault_around(vmf, &should_around);' \
  "$KERNEL_ROOT/common/mm/memory.c" || fail "stock fault-around hook missing"
if grep -qE 'abk_dra_|abk_fa_adjust\(' "$KERNEL_ROOT/common/mm/"{readahead,memory}.c; then
  fail "legacy dynamic readahead policy survived"
fi
case "$dra_mode" in
  m|y)
    grep -qx "CONFIG_SAIL_DYNAMIC_READAHEAD=$dra_mode" "$DEFCONFIG"
    cmp "$MODULE_DIR/files/mm/dynamic_readahead.c" "$KERNEL_ROOT/common/mm/dynamic_readahead.c"
    [ "$(grep -c '+= dynamic_readahead.o' "$KERNEL_ROOT/common/mm/Makefile")" = 1 ]
    [ "$(grep -c '^bool sail_dra_is_lowmem(void)$' "$KERNEL_ROOT/common/mm/page_alloc.c")" = 1 ]
    ;;
  n) [ ! -e "$KERNEL_ROOT/common/mm/dynamic_readahead.c" ] ;;
esac
case "$smart_cache_mode" in
  y)
    cmp "$MODULE_DIR/files/mm/smart_cache.c" "$KERNEL_ROOT/common/mm/smart_cache.c"
    [ "$(head -n 1 "$KERNEL_ROOT/common/mm/smart_cache.c.abk-orig")" = \
      "sailboat_smart_cache: new file created by the module; delete on rollback" ]
    grep -qx "CONFIG_SMART_CACHE=y" "$DEFCONFIG"
    grep -qx "CONFIG_ZRAM_XR_GROUP=y" "$DEFCONFIG"
    [ "$(grep -c '^config SMART_CACHE$' "$KERNEL_ROOT/common/mm/Kconfig")" = 1 ]
    [ "$(grep -c '+= smart_cache.o' "$KERNEL_ROOT/common/mm/Makefile")" = 1 ]
    [ "$(grep -c 'DECLARE_HOOK(android_vh_smart_cache_should_reclaim,' \
      "$KERNEL_ROOT/common/include/trace/hooks/mm.h")" = 1 ]
    [ "$(grep -c 'EXPORT_TRACEPOINT_SYMBOL_GPL(android_vh_smart_cache_should_reclaim);' \
      "$KERNEL_ROOT/common/drivers/android/vendor_hooks.c")" = 1 ]
    [ "$(grep -c 'trace_android_vh_smart_cache_should_reclaim(' \
      "$KERNEL_ROOT/common/mm/vmscan.c")" = 1 ]
    [ "$(( $(grep -c 'DECLARE_HOOK(android_vh_shrink_node_memcgs,' \
      "$KERNEL_ROOT/common/include/trace/hooks/mm.h") + \
      $(grep -c 'DECLARE_HOOK(android_vh_shrink_node_memcgs,' \
      "$KERNEL_ROOT/common/include/trace/hooks/vmscan.h") ))" = 1 ]
    ;;
  n)
    [ ! -e "$KERNEL_ROOT/common/mm/smart_cache.c" ]
    ! grep -qx "CONFIG_ZRAM_XR_GROUP=y" "$DEFCONFIG" || fail "XR config enabled despite opt-out"
    ;;
esac
if grep -q "if (!trylock_page(page)) {" "$PAGE_IO"; then
  fail "the superseded trylock-skip survived in the drain"
fi

# The moon_kmsg payload installs a new driver file and appends its obj-y line.
[ -f "$KERNEL_ROOT/common/drivers/input/moon_kmsg.c" ] \
  || fail "moon_kmsg payload file missing"
grep -qF "obj-y += moon_kmsg.o" "$KERNEL_ROOT/common/drivers/input/Makefile" \
  || fail "moon_kmsg Makefile line missing"

# rollback must restore the pristine tree
bash "$MODULE_DIR/scripts/abk_rollback.sh" "$KERNEL_ROOT/common" --list >/dev/null
bash "$MODULE_DIR/scripts/abk_rollback.sh" "$KERNEL_ROOT/common" --apply >/dev/null
[ -z "$(find "$KERNEL_ROOT/common" -name '*.abk-orig')" ] || fail "rollback left .abk-orig files behind"
if grep -qE "^CONFIG_ZRAM_MULTI_COMP=y" "$KERNEL_ROOT/common/arch/arm64/configs/gki_defconfig"; then
  fail "rollback left the defconfig lane's config enablement behind"
fi
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/fs/file.c" "$KERNEL_ROOT/common/fs/file.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for fs/file.c"
fi
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/drivers/gpu/drm/drm_atomic_helper.c" \
        "$KERNEL_ROOT/common/drivers/gpu/drm/drm_atomic_helper.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for drivers/gpu/drm/drm_atomic_helper.c"
fi
# Batch 30 is the first group to write mm/filemap.c; rollback has to restore it
# like any other target (the file is otherwise pristine on every baseline).
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/mm/filemap.c" \
        "$KERNEL_ROOT/common/mm/filemap.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for mm/filemap.c"
fi
# Batch 37's lru_add filter is the module's first mm/swap.c write.
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/mm/swap.c" \
        "$KERNEL_ROOT/common/mm/swap.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for mm/swap.c"
fi
# Batch 41 is the module's first mm/page_io.c write: the whole kcompressd engine
# is appended there, so the file has to come back byte-identical too.
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/mm/page_io.c" \
        "$KERNEL_ROOT/common/mm/page_io.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for mm/page_io.c"
fi
# Batch 49 is the module's first include/linux/mm_inline.h write, and the loop
# rework rewrites the MGLRU core of mm/vmscan.c: both have to roll back too.
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/include/linux/mm_inline.h" \
        "$KERNEL_ROOT/common/include/linux/mm_inline.h" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for include/linux/mm_inline.h"
fi
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/mm/vmscan.c" \
        "$KERNEL_ROOT/common/mm/vmscan.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for mm/vmscan.c"
fi
# Batch 35 is the first group to write mm/truncate.c and the first to touch
# include/linux/mm.h; both have to come back byte-identical too.
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/mm/truncate.c" \
        "$KERNEL_ROOT/common/mm/truncate.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for mm/truncate.c"
fi
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/include/linux/mm.h" \
        "$KERNEL_ROOT/common/include/linux/mm.h" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for include/linux/mm.h"
fi
# Batch 40 is the module's first fs/erofs/ write (three steps in zdata.c) and
# Batch 46 adds a fourth; both are marker-free upstream-shape rewrites, so the
# applied file carries no trace of the graft and rollback has to be asserted.
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/fs/erofs/zdata.c" \
        "$KERNEL_ROOT/common/fs/erofs/zdata.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for fs/erofs/zdata.c"
fi
# Batch 70 is the module's first fs/proc/ write; rollback has to restore it
# like any other target.
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/fs/proc/task_mmu.c" \
        "$KERNEL_ROOT/common/fs/proc/task_mmu.c" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for fs/proc/task_mmu.c"
fi
# The moon_kmsg payload is a module-created file: rollback has to delete it and
# restore the Makefile it appended to.
[ ! -e "$KERNEL_ROOT/common/drivers/input/moon_kmsg.c" ] \
  || fail "rollback left the module-created moon_kmsg.c behind"
if git -C "$SOURCE_TREE" rev-parse >/dev/null 2>&1 \
   && diff -q "$SOURCE_TREE/drivers/input/Makefile" \
        "$KERNEL_ROOT/common/drivers/input/Makefile" >/dev/null 2>&1; then
  echo "rollback verified byte-identical for drivers/input/Makefile"
fi

case "${ABK_515_IORAP2:-y}" in
  m|y)
    for rel in drivers/misc/iorap2.c drivers/misc/iorap2_v3.h; do
      if [ -e "$KERNEL_ROOT/common/$rel" ]; then
        printf 'rollback left module-created %s\n' "$rel" >&2
        exit 1
      fi
    done
    for rel in drivers/misc/Kconfig drivers/misc/Makefile; do
      cmp "$SOURCE_TREE/$rel" "$KERNEL_ROOT/common/$rel"
    done
    ;;
esac

case "$dra_mode" in
  m|y)
    [ ! -e "$KERNEL_ROOT/common/mm/dynamic_readahead.c" ] || fail "rollback left dynamic_readahead.c"
    for rel in mm/Kconfig mm/Makefile mm/page_alloc.c arch/arm64/configs/gki_defconfig; do
      cmp "$SOURCE_TREE/$rel" "$KERNEL_ROOT/common/$rel"
    done
    ;;
esac

case "$smart_cache_mode" in
  y)
    [ ! -e "$KERNEL_ROOT/common/mm/smart_cache.c" ] || fail "rollback left smart_cache.c"
    for rel in mm/Kconfig mm/Makefile include/trace/hooks/mm.h \
      drivers/android/vendor_hooks.c mm/vmscan.c mm/filemap.c mm/page_alloc.c \
      arch/arm64/configs/gki_defconfig; do
      cmp "$SOURCE_TREE/$rel" "$KERNEL_ROOT/common/$rel"
    done
    ;;
esac

echo "SMOKE OK"
