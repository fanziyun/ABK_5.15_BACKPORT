#!/system/bin/sh

abk_fault_around_apply_rules() {
  for _fa_ksud in /data/adb/ksud /data/adb/ksu/bin/ksud; do
    [ -x "$_fa_ksud" ] || continue
    "$_fa_ksud" sepolicy apply "$MODDIR/fault-around.rule"
    return $?
  done
  return 1
}

abk_fault_around_access() (
  [ "$(abk_cfg readahead.fault_around_permissions 1)" = 1 ] || return 0
  [ -n "$(abk_getprop ro.mi.os.version.name)" ] || return 0
  zcat "${ABK_PROC_CONFIG:-/proc/config.gz}" 2>/dev/null | grep -qx 'CONFIG_SAIL_DYNAMIC_READAHEAD=y' || return 0

  _fa_node="$ABK_SYS_ROOT/module/dynamic_readahead/parameters/fault_around"
  [ -f "$_fa_node" ] && [ ! -L "$_fa_node" ] || return 0
  [ "$(readlink -f "$_fa_node")" = "$_fa_node" ] || return 0
  _fa_stat=$(stat -c '%u:%g:%a' "$_fa_node") || return 1
  case "$_fa_stat" in 0:0:660|0:1000:660) ;; *) return 0;; esac
  _fa_label=$(ls -Zd "$_fa_node" | awk '{print $1}')
  _fa_target=u:object_r:sailboat_sysfs_fault_around:s0
  case "$_fa_label" in u:object_r:sysfs:s0|"$_fa_target") ;; *) return 0;; esac
  if [ "$_fa_label" != "$_fa_target" ]; then
    abk_fault_around_apply_rules || { abk_warn 'fault_around: dedicated SELinux rule not applied'; return 1; }
    chcon "$_fa_target" "$_fa_node" || { abk_warn 'fault_around: dedicated label not applied'; return 1; }
    [ "$(ls -Zd "$_fa_node" | awk '{print $1}')" = "$_fa_target" ] || return 1
  fi
  if [ "$_fa_stat" != 0:1000:660 ]; then
    if ! chown 0:1000 "$_fa_node" || [ "$(stat -c '%u:%g:%a' "$_fa_node")" != 0:1000:660 ]; then
      if [ "$(stat -c '%u:%g:%a' "$_fa_node")" != "$_fa_stat" ]; then
        chown "${_fa_stat%:*}" "$_fa_node" && [ "$(stat -c '%u:%g:%a' "$_fa_node")" = "$_fa_stat" ] ||
          abk_warn 'fault_around: original ownership not restored'
      fi
      if [ "$_fa_label" != "$_fa_target" ]; then
        chcon "$_fa_label" "$_fa_node" && [ "$(ls -Zd "$_fa_node" | awk '{print $1}')" = "$_fa_label" ] ||
          abk_warn 'fault_around: original label not restored'
      fi
      abk_warn 'fault_around: group ownership not applied'
      return 1
    fi
  fi
  abk_log 'fault_around: dedicated label and root:system 0660 verified'
)
