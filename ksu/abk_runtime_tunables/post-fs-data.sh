#!/system/bin/sh
set -u

MODDIR="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
. "$MODDIR/common.sh"
. "$MODDIR/iorap-native.sh"
. "$MODDIR/fault-around-access.sh"
. "$MODDIR/xr-extm-props.sh"

mkdir -p "$ABK_STATE_DIR" "$ABK_RUN_DIR" 2>/dev/null || true

abk_log "post-fs-data: kernel $(uname -r 2>/dev/null)"
abk_xr_extm_properties >> "$(abk_log_file)" 2>&1 || abk_warn "XR ExtM properties not verified"
abk_cfg_lint
abk_fault_around_access || abk_warn "fault_around: ROM access not verified"
abk_iorap2_prepare || abk_warn "iorap2: early device preparation deferred"
abk_apply_early_knobs
abk_selinux_apply_rules
abk_log "post-fs-data: done"
