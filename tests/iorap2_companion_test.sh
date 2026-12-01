#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ABK_STATE_DIR="$(mktemp -d)"
trap 'rm -rf -- "$ABK_STATE_DIR"' EXIT
ABK_GETPROP=getprop
want=0
ready=1
value=false
writes=0

abk_cfg() { printf '%s\n' "${want:-$2}"; }
abk_read() { local text; IFS= read -r text < "$1" || :; printf '%s\n' "$text"; }
abk_log() { :; }
abk_warn() { :; }
getprop() { printf '%s\n' "$value"; }
setprop() {
  [ "$1" = "$ABK_IORAP_PROP" ] || return 2
  value="$2"
  writes=$((writes + 1))
}
policy="$ROOT/ksu/abk_runtime_tunables/iorap-native.sh"
[[ $(<"$policy") == *'chown 1000:0 /dev/iorap_dev && chmod 0600 /dev/iorap_dev'* ]]
. "$policy"
abk_iorap2_prepare() { [ "$ready" = 1 ]; }
state="$ABK_STATE_DIR/iorap2.preread-original"

abk_iorap2_apply
[ "$writes" = 0 ]
[ ! -e "$state" ]
want=1
ready=0
if abk_iorap2_apply; then exit 1; fi
[ "$writes" = 0 ]
[ ! -e "$state" ]
ready=1
value=unknown
if abk_iorap2_apply; then exit 1; fi
[ "$writes" = 0 ]
[ ! -e "$state" ]
grep -qx 'iorap.native.enable=1' "$ROOT/ksu/abk_runtime_tunables/tunables.conf"
value=false
unset want
abk_iorap2_apply early
[ "$writes" = 1 ]
[ "$value" = true ]
[ "$(abk_read "$state")" = false ]
abk_iorap2_apply
[ "$writes" = 1 ]
ready=0
if abk_iorap2_apply early; then exit 1; fi
[ "$writes" = 1 ]
[ "$value" = true ]
[ "$(abk_read "$state")" = false ]
if abk_iorap2_apply; then exit 1; fi
[ "$writes" = 2 ]
[ "$value" = false ]
[ ! -e "$state" ]
ready=1
abk_iorap2_apply
want=0
abk_iorap2_apply
[ "$writes" = 4 ]
[ "$value" = false ]
[ ! -e "$state" ]
want=1
value=true
abk_iorap2_apply
want=0
abk_iorap2_apply
[ "$writes" = 4 ]
[ "$value" = true ]
[ ! -e "$state" ]

(
  NVBASE=$ABK_STATE_DIR
  MODID=abk_runtime_tunables
  MODPATH="$NVBASE/modules_update/$MODID"
  ABK_STATE_DIR="$NVBASE/modules/$MODID/state"
  mkdir -p "$ABK_STATE_DIR" "$MODPATH"
  want=1
  value=false
  abk_iorap2_apply
  [ "$value" = true ]
  abort() { printf '%s\n' "$*" >&2; exit 1; }
  . "$ROOT/ksu/abk_runtime_tunables/customize.sh"
  ABK_STATE_DIR="$MODPATH/state"
  [ "$(abk_read "$ABK_STATE_DIR/iorap2.preread-original")" = false ]
  want=0
  abk_iorap2_apply
  [ "$value" = false ]
  [ ! -e "$ABK_STATE_DIR/iorap2.preread-original" ]
)
printf '%s\n' 'Native stock-switch policy OK (mock only)'
