#!/system/bin/sh
set -eu
umask 077

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
[ "$#" -eq 3 ] && [ -x "$1" ] || fail 'pass the executable worker, off|on, and target disksize'
worker=$1
mode=$2
target_disksize=$3
case "$mode" in off|on) ;; *) fail 'mode must be off or on';; esac
case "$target_disksize" in ''|*[!0-9]*) fail 'target disksize must be decimal';; esac
[ "$(id -u)" = 0 ] || fail 'root required'
[ "$(getconf PAGESIZE)" = 4096 ] || fail 'requires 4 KiB pages'
case "$(uname -r)" in *-xr8[3-9]) ;; *) fail 'requires an XR83 or newer test kernel';; esac
[ "$(getprop sys.boot_completed)" = 1 ] || fail 'wait for Android boot to complete'
[ "$(stat -c '%u:%g' /data/vendor)" = 0:0 ] || fail 'untrusted backing directory'

cg=/dev/memcg
zctl=/sys/class/zram-control
quota=$cg/memory.xswapd.quota
umr=$cg/memory.xswapd.umrenable
daemon=$cg/memory.xswapd.enable
stop=$cg/memory.xswapd.stop_swap
[ -w "$quota" ] && [ -w "$umr" ] || fail 'XR controls not writable'
old_quota=$(cat "$quota")
[ "$(cat "$umr")"  = 0 ] || fail 'UMMS is already active'
[ "$(cat "$daemon")" = 0 ] || fail 'XR daemon is already active'
[ "$(cat "$stop")" = 0 ] || fail 'XR stop state is already active'
for path in /sys/block/zram*/zgroup_enable; do
    [ "$(cat "$path")" = 0 ] || fail 'an existing device is already running XR'
done
awk '$1 ~ /\/zram0$/ {ok = 1} END {exit !ok}' /proc/swaps || fail 'production zram0 inactive'
mem_avail_kb=$(awk '/^MemAvailable:/ {print $2; found = 1; exit} END {if (!found) exit 1}' /proc/meminfo)
[ "$mem_avail_kb" -ge 1048576 ] || fail "insufficient MemAvailable for isolated test: ${mem_avail_kb} kB"
zram0_used_before=$(awk '$1 ~ /\/zram0$/ {print $4; found = 1; exit} END {if (!found) exit 1}' /proc/swaps)
printf 'mem_available_kb=%s zram0_used_before_kb=%s\n' "$mem_avail_kb" "$zram0_used_before"

id= sys= dev= loop= bound=0 swap=0 controls=0 pa= pb= ag= bg=
work=$(mktemp -d /data/vendor/sailboat-xr-ab.XXXXXX)
cleanup() {
    result=$?
    set +e
    trap - EXIT HUP INT TERM
    [ -z "$pa" ] || { kill "$pa" 2>/dev/null; wait "$pa" 2>/dev/null; }
    [ -z "$pb" ] || { kill "$pb" 2>/dev/null; wait "$pb" 2>/dev/null; }
    if [ "$controls" = 1 ]; then
        printf '0\n' > "$umr" || result=1
        printf '%s\n' "$old_quota" > "$quota" || result=1
    fi
    if [ "$swap" = 1 ]; then
        if swapoff "$dev"; then
            swap=0
        else
            printf 'FAIL: %s remains active; keeping its backing attached\n' "$dev" >&2
            result=1
        fi
    fi
    if [ "$swap" = 0 ] && [ -n "$id" ]; then
        if printf '1\n' > "$sys/reset" && printf '%s\n' "$id" > "$zctl/hot_remove"; then
            id=
        else
            printf 'FAIL: could not remove %s; keeping its backing attached\n' "$dev" >&2
            result=1
        fi
    fi
    if [ -z "$id" ] && [ "$bound" = 1 ]; then
        losetup -d "$loop" || result=1
        bound=0
    fi
    [ -z "$ag" ] || rmdir -- "$ag" || result=1
    [ -z "$bg" ] || rmdir -- "$bg" || result=1
    rm -f -- "$work/a.in" "$work/b.in" "$work/a.log" "$work/b.log" "$work/backing"
    rmdir -- "$work" || result=1
    if [ "$result" = 0 ]; then
        printf 'PASS: XR A/B trial cleanup\n'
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
printf 'ab_device=%s mode=%s disksize=%s\n' "$dev" "$mode" "$target_disksize"
for round in 1 2 3 4 5; do
    [ ! -b "$dev" ] || break
    sleep 1
done
[ -b "$dev" ] && [ "$(cat "$sys/disksize")" = 0 ] || fail 'new zram was not blank'
printf 'lz4kd\n' > "$sys/comp_algorithm"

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
if [ "$mode" = on ]; then
    printf '1\n' > "$sys/zgroup_enable"
else
    printf '0\n' > "$sys/zgroup_enable"
fi
[ "$(cat "$sys/zgroup_enable")" = "$([ "$mode" = on ] && printf 1 || printf 0)" ] || fail 'zgroup mode did not stick'
printf '%s\n' "$target_disksize" > "$sys/disksize"
actual_disksize=$(cat "$sys/disksize")
[ "$actual_disksize" = "$target_disksize" ] || fail "test zram disksize $actual_disksize, expected $target_disksize"
[ ! -e "$sys/mem_limit" ] || printf '16777216\n' > "$sys/mem_limit"
mkswap "$dev"
swapon -p 32767 "$dev"
swap=1
controls=1
printf '8388608\n' > "$quota"
if [ "$mode" = on ]; then
    printf '1\n' > "$umr"
fi

label=${work##*/}
mkdir -- "$cg/$label-a"
ag=$cg/$label-a
mkdir -- "$cg/$label-b"
bg=$cg/$label-b
mkfifo "$work/a.in" "$work/b.in"
exec 3<> "$work/a.in"
exec 4<> "$work/b.in"
/system/bin/sh -c 'printf "%s\n" "$$" > "$1/tasks" && exec "$2" A' sh "$ag" "$worker" < "$work/a.in" > "$work/a.log" 3>&- 4>&- &
pa=$!
/system/bin/sh -c 'printf "%s\n" "$$" > "$1/tasks" && exec "$2" B' sh "$bg" "$worker" < "$work/b.in" > "$work/b.log" 3>&- 4>&- &
pb=$!

await() {
    for round in 1 2 3 4 5; do
        grep -Fxq "$2" "$work/$1.log" && return 0
        sleep 1
    done
    cat "$work/$1.log" >&2
    fail "worker $1 did not report $2"
}
await a ready
await b ready

printf 'P' >&3
await a 'pageout ok'
printf 'P' >&4
await b 'pageout ok'
usage() { awk '$1 == "swap" {print $2; found = 1; exit} END {if (!found) exit 1}' "$1/memory.stat"; }
a_swap=$(usage "$ag")
b_swap=$(usage "$bg")
[ "$a_swap" -ge 2080768 ] && [ "$a_swap" -le 2097152 ] || fail "group A pageout outside 508-512 pages: $a_swap"
[ "$b_swap" -ge 2080768 ] && [ "$b_swap" -le 2097152 ] || fail "group B pageout outside 508-512 pages: $b_swap"
printf 'pageout_bytes_a=%s pageout_bytes_b=%s\n' "$a_swap" "$b_swap"
zram0_used_pageout=$(awk '$1 ~ /\/zram0$/ {print $4; found = 1; exit} END {if (!found) exit 1}' /proc/swaps)
zram1_used_pageout=$(awk '$1 ~ /\/zram1$/ {print $4; found = 1; exit} END {if (!found) exit 1}' /proc/swaps)
zram0_delta=$(awk -v a="$zram0_used_before" -v b="$zram0_used_pageout" 'BEGIN {d=a-b; if (d<0) d=-d; printf "%.0f\n", d}')
[ "$zram0_delta" -le 4096 ] || fail "production zram0 changed during pageout: ${zram0_delta} KiB"
[ "$zram1_used_pageout" -ge 3072 ] && [ "$zram1_used_pageout" -le 6144 ] || fail "unexpected test swap usage: ${zram1_used_pageout} KiB"
printf 'isolation_pageout_zram0_delta_kb=%s zram1_used_kb=%s\n' "$zram0_delta" "$zram1_used_pageout"

if [ "$mode" = off ]; then
    printf '0\n' > "$umr"
fi
sync
printf '3\n' > /proc/sys/vm/drop_caches

read -r count rd wr rest < "$sys/bd_stat"
[ "$count" -eq 0 ] || fail 'new backing already contains data'
before_wr=$wr
t0=$("$worker" --clock)
if [ "$mode" = off ]; then
    printf 'all\n' > "$sys/idle"
    printf 'idle\n' > "$sys/writeback"
else
    printf '100 1\n' > "$ag/memory.xswapd.swapout"
    printf '100 1\n' > "$bg/memory.xswapd.swapout"
fi
t1=$("$worker" --clock)
read -r count rd wr rest < "$sys/bd_stat"
written=$((wr - before_wr))
[ "$count" -ge 1024 ] && [ "$count" -le 1025 ] || fail "writeback left outside 1024-1025 backing pages: $count"
[ "$written" -ge 1024 ] && [ "$written" -le 1025 ] || fail "writeback submitted outside 1024-1025 pages: $written"
[ "$count" -eq "$written" ] || fail "backing count and written count differ: $count vs $written"
writeback_ns=$(awk -v a="$t0" -v b="$t1" 'BEGIN {if (b <= a) exit 1; printf "%.0f\n", b-a}') || fail 'nonmonotonic writeback clock'
printf 'writeback_pages=%s writeback_ns=%s\n' "$written" "$writeback_ns"

sync
printf '3\n' > /proc/sys/vm/drop_caches
before_rd=$rd
printf 'V' >&3
await a 'verified 2097152 bytes'
a_ns=$(awk '/^[0-9]+$/ {print; exit}' "$work/a.log")
printf 'V' >&4
await b 'verified 2097152 bytes'
b_ns=$(awk '/^[0-9]+$/ {print; exit}' "$work/b.log")
t2=$("$worker" --clock)
read -r count rd wr rest < "$sys/bd_stat"
access_reads=$((rd - before_rd))
total_ns=$(awk -v a="$writeback_ns" -v b="$a_ns" -v c="$b_ns" 'BEGIN {printf "%.0f\n", a+b+c}')
case "$a_ns" in ''|*[!0-9]*) fail 'invalid worker A timing';; esac
case "$b_ns" in ''|*[!0-9]*) fail 'invalid worker B timing';; esac
[ "$access_reads" -ge 1023 ] && [ "$access_reads" -le 1024 ] || fail "demand access read outside 1023-1024 backing pages: $access_reads"
[ "$((written - access_reads))" -le 1 ] || fail "more than one written page was not read back: $written vs $access_reads"
zram0_used_after=$(awk '$1 ~ /\/zram0$/ {print $4; found = 1; exit} END {if (!found) exit 1}' /proc/swaps)
zram1_used_after=$(awk '$1 ~ /\/zram1$/ {print $4; found = 1; exit} END {if (!found) exit 1}' /proc/swaps)
zram0_delta_after=$(awk -v a="$zram0_used_before" -v b="$zram0_used_after" 'BEGIN {d=a-b; if (d<0) d=-d; printf "%.0f\n", d}')
[ "$zram0_delta_after" -le 8192 ] || fail "production zram0 changed during trial: ${zram0_delta_after} KiB"
[ "$zram1_used_after" -le 8192 ] || fail "non-test pages remained in zram1: ${zram1_used_after} KiB"
printf 'isolation_final_zram0_delta_kb=%s zram1_used_kb=%s\n' "$zram0_delta_after" "$zram1_used_after"
printf 'AB %s %s %s %s %s %s %s %s\n' "$mode" "$written" "$writeback_ns" "$a_ns" "$b_ns" "$access_reads" "$total_ns" "$count"

printf 'Q' >&3
printf 'Q' >&4
wait "$pa"; pa=
wait "$pb"; pb=
