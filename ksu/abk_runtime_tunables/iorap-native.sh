#!/system/bin/sh

ABK_IORAP_PROP=persist.sys.stability.PrereadEnable

abk_iorap2_ready() {
  [ "$("$ABK_GETPROP" ro.product.device 2>/dev/null)" = vermeer ] \
    && [ -c /dev/iorap_dev ] \
    && [ -r /sys/class/misc/iorap_dev/dev ] \
    && [ "$(head -n 1 /proc/iorap_node/collect 2>/dev/null)" = 'iorap version: 3.0.0' ] \
    && grep -q '^sailboat_iorap2 ' /proc/iorap_node/collect 2>/dev/null
}

abk_iorap2_prepare() {
  [ "$(abk_cfg iorap.native.enable 1)" = 1 ] || return 0
  abk_iorap2_ready || return 1
  case "$(ls -Zd /dev/iorap_dev 2>/dev/null)" in
    *'u:object_r:lb_device:s0 '*) ;;
    *) abk_warn 'iorap2: ROM device label missing'; return 1 ;;
  esac
  # The stock daemon runs as system:root, not as a member of group system.
  if [ "$(stat -c '%u:%g:%a' /dev/iorap_dev 2>/dev/null)" != '1000:0:600' ]; then
    chown 1000:0 /dev/iorap_dev && chmod 0600 /dev/iorap_dev || return 1
  fi
  [ "$(stat -c '%u:%g:%a' /dev/iorap_dev 2>/dev/null)" = '1000:0:600' ]
}

abk_iorap2_restore() {
  _io_state="$ABK_STATE_DIR/iorap2.preread-original"
  [ -f "$_io_state" ] || return 0
  [ ! -L "$_io_state" ] && [ "$(abk_read "$_io_state")" = false ] || return 1
  setprop "$ABK_IORAP_PROP" false || return 1
  [ "$("$ABK_GETPROP" "$ABK_IORAP_PROP")" = false ] || return 1
  rm -f "$_io_state"
  abk_log 'iorap2: restored original PrereadEnable=false'
}

abk_iorap2_apply() {
  if [ "$(abk_cfg iorap.native.enable 1)" != 1 ]; then
    abk_iorap2_restore
    return $?
  fi
  if ! abk_iorap2_prepare; then
    [ "${1:-}" != early ] || return 1
    abk_warn 'iorap2: native V3 device not ready; not enabling PrereadEnable'
    abk_iorap2_restore
    return 1
  fi
  case "$("$ABK_GETPROP" "$ABK_IORAP_PROP" 2>/dev/null)" in
    true) return 0 ;;
    false) ;;
    *) abk_warn 'iorap2: unknown original PrereadEnable; leaving it untouched'; return 1 ;;
  esac
  _io_state="$ABK_STATE_DIR/iorap2.preread-original"
  if [ ! -e "$_io_state" ]; then
    (umask 077; set -C; printf '%s\n' false > "$_io_state") || return 1
  fi
  [ ! -L "$_io_state" ] && [ "$(abk_read "$_io_state")" = false ] || return 1
  setprop "$ABK_IORAP_PROP" true || return 1
  [ "$("$ABK_GETPROP" "$ABK_IORAP_PROP")" = true ] || return 1
  abk_log 'iorap2: enabled original init switch; framework startup must be checked after reboot'
}
