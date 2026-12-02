#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
worker=${1:?pass the compiled A/B worker path}
disksize=${2:?pass the target zram disksize in bytes}
log=${3:?pass the output log path}
case "$disksize" in ''|*[!0-9]*) printf 'disksize must be decimal\n' >&2; exit 2;; esac

adb_cmd=${ADB:-adb}
device_dir=/data/local/tmp/xr-zram-ab
script=$device_dir/xr_zram_ab_trial.sh
device_worker=$device_dir/xr-zram-ab-worker
cleanup() {
    MSYS2_ARG_CONV_EXCL='*' "$adb_cmd" shell "rm -rf $device_dir" >/dev/null 2>&1 || true
}
trap cleanup EXIT

mkdir -p "$(dirname "$log")"
"$adb_cmd" shell "rm -rf $device_dir; mkdir -p $device_dir"
MSYS2_ARG_CONV_EXCL='*' "$adb_cmd" push "$root/tests/xr_zram_ab_trial.sh" "$script"
MSYS2_ARG_CONV_EXCL='*' "$adb_cmd" push "$worker" "$device_worker"
MSYS2_ARG_CONV_EXCL='*' "$adb_cmd" shell "chmod 755 $script $device_worker"

: > "$log"
run_one() {
    local label=$1 mode=$2
    printf '=== %s %s ===\n' "$label" "$mode" | tee -a "$log"
    MSYS2_ARG_CONV_EXCL='*' "$adb_cmd" shell "$script $device_worker $mode $disksize" 2>&1 | tee -a "$log"
}

run_one warmup-off off
run_one warmup-on on
for pair in $(seq 1 12); do
    if (( pair % 2 == 1 )); then
        modes=(off on)
    else
        modes=(on off)
    fi
    for mode in "${modes[@]}"; do
        run_one "pair-$pair" "$mode"
    done
done
