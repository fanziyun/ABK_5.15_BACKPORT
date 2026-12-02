#!/system/bin/sh
set -eu
umask 077

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
[ "$#" -ge 1 ] && [ "$#" -le 2 ] && [ -x "$1" ] || fail 'pass the executable worker [--bench|--umms]'
worker=$1
mode=${2:-}
case "$mode" in ''|--bench|--umms) ;; *) fail 'invalid mode';; esac
[ "$(id -u)" = 0 ] || fail 'root required'
[ "$(getconf PAGESIZE)" = 4096 ] || fail 'requires 4 KiB pages'
case "$(uname -r)" in *-xr8[3-9]) ;; *) fail 'requires an XR83 or newer test kernel';; esac
if [ "$mode" = --umms ]; then
    case "$(uname -r)" in *-xr8[4-9]) ;; *) fail 'UMMS tests require XR84 or newer';; esac
fi
[ "$(getprop sys.boot_completed)" = 1 ] || fail 'wait for Android boot to complete'
[ "$(stat -c '%u:%g' /data/vendor)" = 0:0 ] || fail 'untrusted backing directory'

cg=/dev/memcg
zctl=/sys/class/zram-control
quota=$cg/memory.xswapd.quota
umr=$cg/memory.xswapd.umrenable
[ -w "$quota" ] && [ -w "$umr" ] || fail 'legacy XR controls not writable'
old_quota=$(cat "$quota")
[ "$(cat "$umr")" = 0 ] || fail 'UMMS is already active; do not take over a live ROM'
daemon=$cg/memory.xswapd.enable
interval=$cg/memory.xswapd.interval
budget=$cg/memory.xswapd.budget
stop=$cg/memory.xswapd.stop_swap
old_daemon= old_interval= old_budget= old_stop= daemon_controls=0
if [ "$mode" = --umms ]; then
    [ -w "$daemon" ] && [ -w "$interval" ] && [ -w "$budget" ] && [ -w "$stop" ] ||
        fail 'UMMS daemon controls not writable'
    old_daemon=$(cat "$daemon")
    old_interval=$(cat "$interval")
    old_budget=$(cat "$budget")
    old_stop=$(cat "$stop")
    [ "$old_daemon" = 0 ] && [ "$old_stop" = 0 ] || fail 'XR daemon or stop state is already active'
    daemon_controls=1
fi
for path in /sys/block/zram*/zgroup_enable; do
    [ "$(cat "$path")" = 0 ] || fail 'an existing device is already running XR'
done
awk '$1 ~ /\/zram0$/ {ok = 1} END {exit !ok}' /proc/swaps || fail 'production zram0 inactive'

id= sys= dev= loop= bound=0 swap=0 controls=0 pa= pb= ag= bg= label=
work=$(mktemp -d /data/vendor/sailboat-xr-test.XXXXXX)
cleanup() {
    result=$?
    set +e
    trap - EXIT HUP INT TERM
    [ -z "$pa" ] || { kill "$pa" 2>/dev/null; wait "$pa" 2>/dev/null; }
    [ -z "$pb" ] || { kill "$pb" 2>/dev/null; wait "$pb" 2>/dev/null; }
    if [ "$daemon_controls" = 1 ]; then
        printf '0\n' > "$daemon" || result=1
        printf '%s\n' "$old_stop" > "$stop" || result=1
        printf '%s\n' "$old_interval" > "$interval" || result=1
        printf '%s\n' "$old_budget" > "$budget" || result=1
        printf '%s\n' "$old_daemon" > "$daemon" || result=1
    fi
    if [ "$controls" = 1 ]; then
        printf '0\n' > "$umr" || result=1
        printf '%s\n' "$old_quota" > "$quota" || result=1
    fi
    if [ "$swap" = 1 ] && ! swapoff "$dev"; then
        printf 'FAIL: %s remains active; its backing was not detached\n' "$dev" >&2
        result=1
    elif [ -n "$id" ]; then
        printf '1\n' > "$sys/reset" || result=1
        printf '%s\n' "$id" > "$zctl/hot_remove" || result=1
    fi
    if [ "$bound" = 1 ]; then
        losetup -d "$loop" || result=1
    fi
    [ -z "$ag" ] || rmdir -- "$ag" || result=1
    [ -z "$bg" ] || rmdir -- "$bg" || result=1
    rm -f -- "$work/a.in" "$work/b.in" "$work/a.log" "$work/b.log" "$work/backing"
    rmdir -- "$work" || result=1
    if [ "$result" = 0 ]; then
        printf 'PASS: isolated XR swapout/swapin, byte checks and cleanup\n'
    else
        printf 'Test failed or cleanup was incomplete (status %s)\n' "$result" >&2
    fi
    exit "$result"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

id=$(cat "$zctl/hot_add")
case "$id" in ''|0|*[!0-9]*) id=; fail 'refusing a non-test zram id';; esac
sys=/sys/block/zram$id
dev=/dev/block/zram$id
printf 'test_device=%s\n' "$dev"
for round in 1 2 3 4 5; do
    [ ! -b "$dev" ] || break
    sleep 1
done
[ -b "$dev" ] && [ "$(cat "$sys/disksize")" = 0 ] || fail 'new zram was not blank'

setup_swap() {
    fallocate -l 16777216 "$work/backing"
    chcon u:object_r:extm_data_file:s0 "$work/backing"
    loop=$(losetup -f)
    loop=/dev/block/${loop##*/}
    case "$loop" in /dev/block/loop[0-9]*) ;; *) fail 'no valid loop found';; esac
    case "${loop#/dev/block/loop}" in *[!0-9]*) fail 'invalid loop id';; esac
    losetup "$loop" "$work/backing"
    bound=1
    rm -- "$work/backing"
    printf '%s\n' "$loop" > "$sys/backing_dev"
    printf '1\n' > "$sys/zgroup_enable"
    [ "$(cat "$sys/zgroup_enable")" = 1 ] || fail 'no XR-backed zram'
    printf '50331648\n' > "$sys/disksize"
    [ "$(cat "$sys/disksize")" = 50331648 ] || fail 'test zram exceeded 48 MiB'
    mkswap "$dev"
    swapon -p 32767 "$dev"
    swap=1
    controls=1
    printf '2097152\n' > "$quota"
    printf '1\n' > "$umr"
    [ "$(cat "$umr")" = 1 ] || fail 'XR controls never became ready'
}
renew_swap() {
    swapoff "$dev"
    swap=0
    printf '1\n' > "$sys/reset"
    losetup -d "$loop"
    bound=0
    setup_swap
}
setup_swap

label=${work##*/}
mkdir -- "$cg/$label-a"
ag=$cg/$label-a
mkdir -- "$cg/$label-b"
bg=$cg/$label-b
mkfifo "$work/a.in" "$work/b.in"
exec 3<> "$work/a.in"
exec 4<> "$work/b.in"
start_workers() {
    /system/bin/sh -c 'printf "%s\n" "$$" > "$1/tasks" && exec "$2" A' sh "$ag" "$worker" < "$work/a.in" > "$work/a.log" 3>&- 4>&- &
    pa=$!
    /system/bin/sh -c 'printf "%s\n" "$$" > "$1/tasks" && exec "$2" B' sh "$bg" "$worker" < "$work/b.in" > "$work/b.log" 3>&- 4>&- &
    pb=$!
    await a ready
    await b ready
}
stop_workers() {
    printf 'Q' >&3
    printf 'Q' >&4
    wait "$pa"; pa=
    wait "$pb"; pb=
}

await() {
    for round in 1 2 3 4 5; do
        grep -Fxq "$2" "$work/$1.log" && return 0
        sleep 1
    done
    cat "$work/$1.log" >&2
    fail "worker $1 did not report $2"
}
usage() { awk '$1 == "swap" {print $2; found = 1; exit} END {if (!found) exit 1}' "$1/memory.stat"; }
stats() {
    read -r count rd wr rest < "$sys/bd_stat"
    printf '%s: backing_pages=%s read_pages=%s written_pages=%s\n' "$1" "$count" "$rd" "$wr"
}
pageout_if_needed() {
    if [ "$(usage "$2")" -eq 0 ]; then
        printf 'P' >&"$3"
        await "$1" 'pageout ok'
    fi
    [ "$(usage "$2")" -gt 0 ] || fail "worker $1 did not swap out"
}

mctrl_value() {
    awk -v key="$1" '$1 == key ":" {print $2; found = 1; exit} END {if (!found) exit 1}' "$2"
}
check_mctrl() {
    file=$1
    [ "$(wc -l < "$file")" -eq 6 ] || fail "unexpected mctrl field count: $file"
    for key in nr_anon nr_file comp_pages wb_pages comp_fault file_refault; do
        grep -Eq "^$key: [0-9]+$" "$file" || fail "missing mctrl field $key: $file"
    done
}
run_umms() {
    start_workers
    printf '0 4 1\n' > "$ag/memory.xswapd.reclaim"
    printf '0 4 1\n' > "$bg/memory.xswapd.reclaim"
    pageout_if_needed a "$ag" 3
    pageout_if_needed b "$bg" 4
    check_mctrl "$cg/memory.mctrl.stat"
    check_mctrl "$ag/memory.mctrl.stat"
    check_mctrl "$bg/memory.mctrl.stat"
    a_ram=$(mctrl_value comp_pages "$ag/memory.mctrl.stat")
    b_ram=$(mctrl_value comp_pages "$bg/memory.mctrl.stat")
    [ "$a_ram" -ge 512 ] && [ "$b_ram" -ge 512 ] || fail 'reclaim did not populate both groups'
    [ "$(mctrl_value wb_pages "$ag/memory.mctrl.stat")" = 0 ] || fail 'group A started with backing pages'
    stats umms_initial

    if ( printf '4\n' > "$stop" ) 2>/dev/null; then fail 'stop_swap accepted value 4'; fi
    printf '1\n' > "$stop"
    [ "$(cat "$stop")" = 1 ] || fail 'stop_swap reclaim bit not published'
    printf '0 1 1\n' > "$ag/memory.xswapd.reclaim"
    [ "$(cat "$stop")" = 0 ] || fail 'reclaim did not consume stop bit 1'
    printf '2\n' > "$stop"
    before=$wr
    printf '100 0\n' > "$ag/memory.xswapd.swapout"
    [ "$wr" -eq "$before" ] && [ "$(cat "$stop")" = 0 ] || fail 'stop bit 2 did not cancel writeback'
    printf '3\n' > "$stop"
    before=$wr
    printf '0 1 1\n' > "$ag/memory.xswapd.reclaim"
    printf '100 0\n' > "$ag/memory.xswapd.swapout"
    [ "$wr" -eq "$before" ] && [ "$(cat "$stop")" = 0 ] || fail 'stop bits 1+2 did not cancel both paths'

    printf '0\n' > "$umr"
    printf '2097152\n' > "$quota"
    printf '100\n' > "$interval"
    printf '128\n' > "$budget"
    printf '1\n' > "$daemon"
    [ "$(cat "$daemon")" = 1 ] || fail 'daemon did not enable independently of umrenable'
    a_wb=0 b_wb=0
    for round in $(seq 1 50); do
        a_wb=$(mctrl_value wb_pages "$ag/memory.mctrl.stat")
        b_wb=$(mctrl_value wb_pages "$bg/memory.mctrl.stat")
        [ "$((a_wb + b_wb))" -gt 0 ] && break
        sleep 0.2
    done
    printf '0\n' > "$daemon"
    [ "$(cat "$daemon")" = 0 ] || fail 'daemon did not stop'
    [ "$((a_wb + b_wb))" -gt 0 ] || fail 'daemon did not write a group within 10 seconds'

    if [ "$a_wb" -gt 0 ]; then target=a target_cg=$ag target_fd=3; else target=b target_cg=$bg target_fd=4; fi
    printf '1\n' > "$umr"
    fault_before=$(mctrl_value comp_fault "$target_cg/memory.mctrl.stat")
    printf '100\n' > "$target_cg/memory.xswapd.swapin"
    [ "$(mctrl_value comp_fault "$target_cg/memory.mctrl.stat")" = "$fault_before" ] || fail 'prefetch counted as demand fault'
    printf '100 1\n' > "$target_cg/memory.xswapd.swapout"
    fault_before=$(mctrl_value comp_fault "$target_cg/memory.mctrl.stat")
    printf 'V' >&"$target_fd"
    await "$target" 'verified 4194304 bytes'
    fault_after=$(mctrl_value comp_fault "$target_cg/memory.mctrl.stat")
    [ "$fault_after" -gt "$fault_before" ] || fail 'demand read did not increase comp_fault'

    [ -e "$sys/recompress" ] && [ -e "$sys/recompress_async" ] || fail 'recompression nodes missing'
    if ( printf 'type=idle\n' > "$sys/recompress" ) 2>/dev/null; then
        fail 'XR device accepted synchronous recompression'
    fi
    if ( printf 'type=idle\n' > "$sys/recompress_async" ) 2>/dev/null; then
        fail 'XR device accepted asynchronous recompression'
    fi
    printf 'umms_daemon_written_pages=%s\n' "$((a_wb + b_wb))"
    printf 'umms_demand_fault_delta=%s\n' "$((fault_after - fault_before))"
    stop_workers
}

bench_verify() {
    before=$rd
    printf 'V' >&"$2"
    await "$1" 'verified 4194304 bytes'
    stats "bench_$1_verified"
    reads=$((rd - before))
    if [ "$3" = 0 ]; then
        [ "$reads" -eq 0 ] || fail 'prefetched worker submitted backing reads'
    else
        # A reclaimed worker also has control pages outside its tested mapping.
        [ "$reads" -ge 500 ] && [ "$reads" -le 512 ] || fail 'demand sample read a different working set'
    fi
    access_ns=$(awk '/^[0-9]+$/ {print; exit}' "$work/$1.log")
    case "$access_ns" in ''|*[!0-9]*) fail 'invalid worker timing';; esac
}
run_bench() {
    for trial in 1 2 3 4 5 6 7 8 9 10 11 12; do
        start_workers
        printf '0 4 1\n' > "$ag/memory.xswapd.reclaim"
        printf '0 4 1\n' > "$bg/memory.xswapd.reclaim"
        pageout_if_needed a "$ag" 3
        pageout_if_needed b "$bg" 4
        stats bench_empty
        [ "$count" -eq 0 ] || fail 'previous trial left backing pages'
        before=$wr
        printf '100 0\n' > "$ag/memory.xswapd.swapout"
        stats bench_a_on_disk
        [ "$count" -eq 512 ] && [ "$((wr - before))" -eq 512 ] || fail 'group A is not a 512-page sample'
        before=$wr
        printf '100 0\n' > "$bg/memory.xswapd.swapout"
        stats bench_b_on_disk
        [ "$count" -eq 1024 ] && [ "$((wr - before))" -eq 512 ] || fail 'group B is not a 512-page sample'
        if [ "$((trial % 2))" -eq 1 ]; then
            pre=a pre_fd=3 pre_cg=$ag demand=b demand_fd=4
        else
            pre=b pre_fd=4 pre_cg=$bg demand=a demand_fd=3
        fi
        before=$rd
        t0=$("$worker" --clock)
        printf '100\n' > "$pre_cg/memory.xswapd.swapin"
        t1=$("$worker" --clock)
        stats bench_prefetched
        [ "$count" -eq 512 ] && [ "$((rd - before))" -eq 512 ] || fail 'prefetch did not restore exactly 512 pages'
        prefetch_ns=$(awk -v a="$t0" -v b="$t1" 'BEGIN {if (b <= a) exit 1; printf "%.0f\n", b-a}') || fail 'nonmonotonic clock'
        if [ "$((trial % 4))" -lt 2 ]; then
            bench_verify "$pre" "$pre_fd" 0; pre_ns=$access_ns
            bench_verify "$demand" "$demand_fd" 512; demand_ns=$access_ns
        else
            bench_verify "$demand" "$demand_fd" 512; demand_ns=$access_ns
            bench_verify "$pre" "$pre_fd" 0; pre_ns=$access_ns
        fi
        printf 'BENCH %s %s %s %s\n' "$trial" "$prefetch_ns" "$pre_ns" "$demand_ns"
        stop_workers
        if [ "$trial" -lt 12 ]; then renew_swap; fi
    done
}

if [ "$mode" = --umms ]; then
    run_umms
    exit 0
fi

if [ "$mode" = --bench ]; then
    run_bench
    exit 0
fi

start_workers
printf '0 4 1\n' > "$ag/memory.xswapd.reclaim"
printf 'memcg_reclaim_a_swap_bytes=%s\n' "$(usage "$ag")"
pageout_if_needed a "$ag" 3
[ "$(usage "$bg")" -eq 0 ] || fail 'untargeted group B has swap before its own reclaim'
printf '0 4 1\n' > "$bg/memory.xswapd.reclaim"
printf 'memcg_reclaim_b_swap_bytes=%s\n' "$(usage "$bg")"
pageout_if_needed b "$bg" 4

stats initial
[ "$count" -eq 0 ] || fail 'new backing already contains data'
printf '0\n' > "$quota"
if ( printf '100 0\n' > "$ag/memory.xswapd.swapout" ) 2> /dev/null; then
    fail 'zero quota accepted a writeback request'
fi
printf '4096\n' > "$quota"
printf '100 0\n' > "$ag/memory.xswapd.swapout"
stats a_quota_4k
[ "$count" -eq 1 ] && [ "$wr" -eq 1 ] || fail '4 KiB quota did not write exactly one page for A'
printf '2097152\n' > "$quota"
printf '100 0\n' > "$ag/memory.xswapd.swapout"
stats a_writeback
[ "$wr" -gt 1 ] && [ "$count" -gt 1 ] || fail 'group A did not reach backing'
a_count=$count
before=$rd
printf '100\n' > "$bg/memory.xswapd.swapin"
stats b_isolation
[ "$rd" -eq "$before" ] && [ "$count" -eq "$a_count" ] || fail 'group B swapin consumed A backing'
printf '100\n' > "$ag/memory.xswapd.swapin"
stats a_prefetch
[ "$rd" -gt "$before" ] && [ "$count" -lt "$a_count" ] || fail 'group A swapin did not restore RAM objects'
if [ "$count" -gt 0 ]; then
    printf '100\n' > "$ag/memory.xswapd.swapin"
    stats a_prefetch_remainder
fi
[ "$count" -eq 0 ] || fail 'group A backing was not released'
before=$wr
printf '100 1\n' > "$bg/memory.xswapd.swapout"
stats b_sync_writeback
[ "$wr" -gt "$before" ] && [ "$count" -gt 0 ] || fail 'group B sync writeback did not submit pages'
before=$rd
printf 'V' >&3
await a 'verified 4194304 bytes'
stats a_data_verified
[ "$rd" -eq "$before" ] || fail 'prefetched A issued backing reads'
printf 'V' >&4
await b 'verified 4194304 bytes'
stats b_data_verified
[ "$rd" -gt "$before" ] || fail 'group B demand faults did not read backing'
stop_workers
