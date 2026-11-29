#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."

read -r ref sublevel < <(PYTHONPATH=tests python3 -c \
  'from sublevel_matrix import LTS_REFERENCE_REV, DEFAULT_SUB_LEVEL; print(LTS_REFERENCE_REV, DEFAULT_SUB_LEVEL)')
sublevel=${sublevel%$'\r'}
out="build/abk-trees/$sublevel"

for round in 1 2 3 4 5 6; do
  if bash tests/fetch_sublevel_tree.sh "$ref" "$out"; then
    actual="$(awk '$1 == "SUBLEVEL" && $2 == "=" { print $3; exit }' "$out/Makefile")"
    if [ "$actual" != "$sublevel" ]; then
      printf 'Reference SUBLEVEL %s does not match matrix %s. Fetch into a fresh directory.\n' \
        "$actual" "$sublevel" >&2
      exit 1
    fi
    exit 0
  fi
  [ "$round" -eq 6 ] || sleep 75
done
exit 1
