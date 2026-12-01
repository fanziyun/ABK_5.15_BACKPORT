#!/system/bin/sh

abk_xr_extm_log() {
  printf '%s\n' "XR ExtM: $*" >&2
}

abk_xr_extm_property() (
  tool=$1
  name=$2
  expected=$3
  live=$(getprop "$name" 2>/dev/null) || exit 1
  saved=$("$tool" -P "$name" 2>/dev/null) || saved=
  if [ "$live" = "$expected" ] && [ "$saved" = "$expected" ]; then
    exit 0
  fi
  "$tool" -n -p "$name" "$expected" || exit 1
  [ "$(getprop "$name" 2>/dev/null)" = "$expected" ] &&
    [ "$("$tool" -P "$name" 2>/dev/null)" = "$expected" ]
)

abk_xr_extm_properties() (
  [ -n "$(getprop ro.mi.os.version.name 2>/dev/null)" ] || exit 0
  prop_tool="${NVBASE:-/data/adb}/ksu/bin/resetprop"
  if [ ! -x "$prop_tool" ]; then
    prop_tool=$(command -v resetprop) || {
      abk_xr_extm_log 'resetprop unavailable; could not verify persistent properties'
      exit 1
    }
  fi

  result=0
  settings='persist.sys.xring_extm.enable=true persist.sys.umms=true persist.sys.umms.v2=true persist.miui.extm.enable=1'
  if [ -e "${ABK_SYS_ROOT:-/sys}/kernel/smart_cache/enable" ]; then
    settings="$settings persist.sys.stability.MultiCacheEnable=true persist.sys.stability.SmartCacheEnable=true"
  fi
  for setting in $settings; do
    if ! abk_xr_extm_property "$prop_tool" "${setting%%=*}" "${setting#*=}"; then
      abk_xr_extm_log "could not persist or verify $setting"
      result=1
    fi
  done
  exit "$result"
)
