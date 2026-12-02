#!/system/bin/sh

(
  old="$NVBASE/modules/$MODID/state/iorap2.preread-original"
  [ -f "$old" ] && [ ! -L "$old" ] || exit 0
  IFS= read -r saved < "$old" && [ "$saved" = false ] || exit 0
  umask 077
  mkdir -p "$MODPATH/state" && printf '%s\n' "$saved" > "$MODPATH/state/iorap2.preread-original"
) || abort 'Unable to preserve the iorap2 PrereadEnable rollback record'

(
  old="$NVBASE/modules/$MODID/tunables.conf"
  [ -f "$old" ] && [ ! -L "$old" ] || exit 0
  saved=$(awk '/^[[:space:]]*readahead\.fault_around_permissions[[:space:]]*=/ {
      sub(/^[^=]*=[[:space:]]*/, ""); sub(/[[:space:]]*$/, ""); print; exit
    }' "$old") || exit 1
  case "$saved" in 0|1) ;; *) exit 0;; esac
  conf="$MODPATH/tunables.conf"
  [ -f "$conf" ] && [ ! -L "$conf" ] || exit 1
  staged=$(mktemp "$MODPATH/.tunables.XXXXXX") || exit 1
  trap 'rm -f "$staged"' EXIT
  awk -v value="$saved" '
    /^readahead\.fault_around_permissions=/ { $0="readahead.fault_around_permissions=" value; matched++ }
    { print }
    END { if (matched != 1) exit 1 }
  ' "$conf" > "$staged" && chmod 0644 "$staged" && mv -f "$staged" "$conf"
) || abort 'Unable to preserve the fault_around permission setting'

. "$MODPATH/xr-extm-props.sh"
abk_xr_extm_properties || ui_print 'XR ExtM properties will be retried on early boot'
