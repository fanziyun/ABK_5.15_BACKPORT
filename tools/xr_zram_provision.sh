#!/system/bin/sh
set -eu
umask 077

fail() { printf 'XR provisioning: %s\n' "$*" >&2; exit 1; }
[ "$#" -eq 3 ] || fail 'expected zramN /data/extm/configured_file size_mib'
[ "$(id -u)" = 0 ] || fail 'requires the ROM provisioning domain'
case "$1" in zram[0-9]*) ;; *) fail 'invalid zram device';; esac
case "${1#zram}" in *[!0-9]*) fail 'invalid zram device';; esac
case "$2" in /data/extm/*) ;; *) fail 'backing directory must be /data/extm';; esac
base=${2##*/}
case "$base" in ''|.*|*[!a-zA-Z0-9_-]*) fail 'invalid configured basename';; esac
[ "$2" = "/data/extm/$base" ] || fail 'invalid backing path'
case "$3" in ''|0*|*[!0-9]*) fail 'invalid size';; esac
[ "${#3}" -le 4 ] && [ "$3" -le 8192 ] || fail 'size exceeds 8192 MiB'
sys=/sys/block/$1
[ -w "$sys/zgroup_enable" ] && [ -w "$sys/backing_dev" ] || fail 'XR kernel unavailable'
[ "$(cat "$sys/disksize")" = 0 ] && [ "$(cat "$sys/backing_dev")" = none ] || fail 'zram already configured'
private=/data/vendor/sailboat_xr_extm
[ ! -L /data/vendor ] && [ "$(stat -c '%u:%g' /data/vendor)" = 0:0 ] || fail 'untrusted /data/vendor'
[ -d "$private" ] && [ ! -L "$private" ] || fail 'missing init-created XR directory'
[ "$(stat -c '%u:%g:%a' "$private")" = 0:0:700 ] || fail 'XR directory must be root:root 0700'
owner=$private/owner
owner_tmp=$private/.owner.$$
boot_id=$(cat /proc/sys/kernel/random/boot_id) || fail 'cannot read boot id'
case "$boot_id" in ''|*[!0-9a-f-]*) fail 'invalid boot id';; esac
write_owner() {
    printf '%s %s\n' "$boot_id" "$1" > "$owner_tmp" &&
        mv -f -- "$owner_tmp" "$owner"
}

owner_ready=1
file=
loop=
bound=0
attached=0
cleanup() {
    status=$?
    if [ "$attached" = 1 ]; then
        if printf '1\n' > "$sys/reset" && [ "$(cat "$sys/backing_dev")" = none ] &&
            [ "$(cat "$sys/zgroup_enable")" = 0 ]; then
            attached=0
        else
            printf 'XR provisioning: reset incomplete; do not start RAM-only fallback\n' >&2
            status=2
        fi
    fi
    if [ "$attached" = 0 ] && [ "$bound" = 1 ]; then
        if losetup -d "$loop"; then bound=0; else status=2; fi
    fi
    if [ "$owner_ready" = 1 ] && [ "$attached" = 0 ] && [ "$bound" = 0 ]; then
        write_owner fallback || status=2
    fi
    rm -f -- "$owner_tmp"
    if [ -n "$file" ]; then
        rm -f -- "$file" || status=2
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
file=$(mktemp "$private/.$base.xr.XXXXXX")
case "$(ls -Zd "$file")" in
    u:object_r:extm_data_file:s0\ *) ;;
    *) fail 'new backing file is missing its ExtM label';;
esac
fallocate -l "$(( $3 * 1048576 ))" "$file" || fail 'cannot preallocate backing'
loop=$(losetup -f) || fail 'no free loop'
loop=/dev/block/${loop##*/}
case "${loop#/dev/block/}" in loop[0-9]*) ;; *) fail 'not a loop device';; esac
case "${loop#/dev/block/loop}" in *[!0-9]*) fail 'not a loop device';; esac
losetup "$loop" "$file" || fail 'cannot bind file'
bound=1
rm -- "$file" || fail 'cannot remove backing pathname'
file=
printf '%s\n' "$loop" > "$sys/backing_dev" || fail 'cannot attach loop to zram'
attached=1
printf '1\n' > "$sys/zgroup_enable" || fail 'kernel rejected loop for XR'
[ "$(cat "$sys/zgroup_enable")" = 1 ] || fail 'XR group did not enable'
write_owner xr || fail 'cannot publish XR ownership'
losetup -d "$loop" || fail 'cannot set loop autoclear'
trap - EXIT HUP INT TERM
