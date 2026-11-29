#!/system/bin/sh

(
  old="$NVBASE/modules/$MODID/state/iorap2.preread-original"
  [ -f "$old" ] && [ ! -L "$old" ] || exit 0
  IFS= read -r saved < "$old" && [ "$saved" = false ] || exit 0
  umask 077
  mkdir -p "$MODPATH/state" && printf '%s\n' "$saved" > "$MODPATH/state/iorap2.preread-original"
) || abort 'Unable to preserve the iorap2 PrereadEnable rollback record'
