#!/system/bin/sh
set -eu
umask 077

fail() { printf 'XR controller: %s\n' "$*" >&2; exit 1; }
[ "$#" -eq 4 ] || fail 'expected zramN /data/extm/configured_file backing_mib zram_mib'
zram=$1
conf=$2
backing_mib=$3
zram_mib=$4
case "$zram" in zram[0-9]*) ;; *) fail 'invalid zram device';; esac
case "${zram#zram}" in *[!0-9]*) fail 'invalid zram device';; esac
case "$backing_mib" in ''|*[!0-9]*) fail 'invalid backing size';; esac
case "$zram_mib" in ''|*[!0-9]*) fail 'invalid zram size';; esac
[ "$backing_mib" -gt 0 ] && [ "$zram_mib" -gt 0 ] || fail 'sizes must be positive'
[ "$(id -u)" = 0 ] || fail 'requires the ROM provisioning domain'
sys=/sys/block/$zram
dev=/dev/block/$zram
helper=$(dirname "$0")/xr_zram_provision.sh
[ -x "$helper" ] || fail 'provisioning helper is not executable'
[ -b "$dev" ] || fail 'zram block device is missing'

"$helper" "$zram" "$conf" "$backing_mib"
swap=0
loop=$(cat "$sys/backing_dev" 2>/dev/null || true)

cleanup_failure() {
    status=$?
    set +e
    if [ "$swap" = 1 ]; then
        swapoff "$dev" || status=2
    fi
    if [ "$status" -ne 2 ]; then
        printf '1\n' > "$sys/reset" || status=2
        # The helper already armed loop autoclear before returning success.
        if [ "$(cat "$sys/backing_dev")" != none ] ||
           [ "$(cat "$sys/zgroup_enable")" != 0 ]; then
            status=2
        fi
    fi
    if [ "$status" -ne 2 ]; then
        boot_id=$(cat /proc/sys/kernel/random/boot_id) || status=2
        if [ "$status" -ne 2 ]; then
            printf '%s fallback\n' "$boot_id" > /data/vendor/sailboat_xr_extm/owner || status=2
        fi
    fi
    if [ "$status" = 2 ]; then
        printf 'XR controller: reset incomplete; do not start RAM-only fallback\n' >&2
    fi
    exit "$status"
}
trap cleanup_failure EXIT
trap 'exit 1' HUP INT TERM

[ "$(cat "$sys/zgroup_enable")" = 1 ] || fail 'XR group did not enable'
case "$loop" in /dev/block/loop[0-9]*) ;; *) fail 'unexpected backing device';; esac

printf '%s\n' "$((zram_mib * 1048576))" > "$sys/disksize"
[ "$(cat "$sys/disksize")" = "$((zram_mib * 1048576))" ] || fail 'unexpected zram disksize'
mkswap "$dev"
swapon -p 32767 "$dev"
swap=1
printf '1\n' > /dev/memcg/memory.xswapd.umrenable
[ "$(cat /dev/memcg/memory.xswapd.umrenable)" = 1 ] || fail 'UMMS did not enable'
trap - EXIT HUP INT TERM
