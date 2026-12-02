#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "xr_zram_controller.sh"

MOCK = r'''#!/bin/sh
set -eu
cmd=${0##*/}
case "$cmd" in
id) printf '0\n';;
cat)
    name=${1##*/}
    case "$name" in
    boot_id) printf '11111111-2222-3333-4444-555555555555\n';;
    *) /usr/bin/cat "$1";;
    esac;;
mkswap)
    [ "$MOCK_MKSWAP_FAIL" = 0 ] || exit 1
    printf 'mkswap\n' >> "$MOCK_STATE/log";;
swapon)
    printf 'swapon\n' >> "$MOCK_STATE/log"
    : > "$MOCK_STATE/swap";;
swapoff)
    [ -f "$MOCK_STATE/swap" ] || exit 1
    rm "$MOCK_STATE/swap"
    printf 'swapoff\n' >> "$MOCK_STATE/log";;
losetup)
    printf 'detach\n' >> "$MOCK_STATE/log"
    [ "$1" = -d ] && [ -f "$MOCK_STATE/bound" ] || exit 1
    rm "$MOCK_STATE/bound";;
mock_reset)
    [ "$MOCK_RESET_FAIL" = 0 ] || exit 1
    printf 'none\n' > "$1/backing_dev"
    printf '0\n' > "$1/zgroup_enable"
    rm "$MOCK_STATE/bound"
    printf 'reset\n' >> "$MOCK_STATE/log";;
esac
'''
MOCK = MOCK.replace('cmd=${0##*/}', 'cmd=${0##*/}\ncat_actual=/usr/bin/cat')


def run_case(base: Path, name: str, *, mkswap_fail=False, reset_fail=False,
             zgroup_fail=False):
    case = base / name
    case.mkdir()
    data = case / "data"
    private = data / "vendor" / "sailboat_xr_extm"
    private.mkdir(parents=True, mode=0o700)
    sys = case / "sys" / "block" / "zram1"
    sys.mkdir(parents=True)
    dev = case / "dev" / "block" / "zram1"
    dev.parent.mkdir(parents=True)
    dev.write_text("")
    state = case / "state"
    state.mkdir()
    (state / "log").write_text("")
    (private / "owner").write_text("boot xr\n")
    (sys / "disksize").write_text("0\n")
    (sys / "backing_dev").write_text("none\n")
    (sys / "zgroup_enable").write_text("0\n")
    umr = data / "memcg" / "memory.xswapd.umrenable"
    umr.parent.mkdir()
    umr.write_text("0\n")

    helper = case / "xr_zram_provision.sh"
    helper.write_text(r'''#!/bin/sh
set -eu
printf '/dev/block/loop7\n' > "$MOCK_SYS/backing_dev"
printf '%s\n' "${MOCK_ZGROUP_VALUE:-1}" > "$MOCK_SYS/zgroup_enable"
: > "$MOCK_STATE/bound"
printf 'bind\n' >> "$MOCK_STATE/log"
''')
    helper.chmod(0o755)

    source = TOOL.read_text()
    source = source.replace("/data/", str(data) + "/")
    source = source.replace("/sys/", str(case / "sys") + "/")
    source = source.replace("/dev/memcg/", str(data / "memcg") + "/")
    source = source.replace("dev=/dev/block/$zram", f"dev={dev}")
    source = source.replace('[ -b "$dev" ]', '[ -e "$dev" ]')
    source = source.replace("printf '1\\n' > \"$sys/reset\" || status=2",
                            "mock_reset \"$sys\" || status=2")
    tool = case / "controller.sh"
    tool.write_text(source)
    tool.chmod(0o755)

    bindir = case / "bin"
    bindir.mkdir()
    for command in ("id", "cat", "mkswap", "swapon", "swapoff", "losetup", "mock_reset"):
        path = bindir / command
        path.write_text(MOCK)
        path.chmod(0o755)

    env = dict(os.environ)
    env.update(PATH=str(bindir) + os.pathsep + env["PATH"],
               MOCK_STATE=str(state), MOCK_SYS=str(sys),
               MOCK_MKSWAP_FAIL="1" if mkswap_fail else "0",
               MOCK_RESET_FAIL="1" if reset_fail else "0",
               MOCK_ZGROUP_VALUE="0" if zgroup_fail else "1")
    result = subprocess.run([shutil.which("sh"), str(tool), "zram1",
                             str(data / "extm" / "extm_file"), "16", "48"],
                            env=env, text=True, capture_output=True)
    return result, state, private, sys, umr


def main():
    sh = shutil.which("sh")
    if not sh or not Path("/bin/sh").exists():
        raise SystemExit("requires a POSIX host shell")
    with tempfile.TemporaryDirectory(prefix="xr-controller-") as tmp:
        base = Path(tmp)
        result, state, private, sys, umr = run_case(base, "success")
        assert result.returncode == 0, (result.returncode, result.stderr)
        assert (sys / "disksize").read_text().strip() == str(48 * 1048576)
        assert umr.read_text().strip() == "1"
        assert (private / "owner").read_text().split()[1] == "xr"
        assert (state / "log").read_text().splitlines()[-2:] == ["mkswap", "swapon"]

        result, state, private, sys, umr = run_case(base, "mkswap", mkswap_fail=True)
        assert result.returncode == 1, (result.returncode, result.stderr)
        assert (sys / "backing_dev").read_text().strip() == "none"
        assert (sys / "zgroup_enable").read_text().strip() == "0"
        assert not (state / "bound").exists()
        assert (private / "owner").read_text().split()[1] == "fallback"
        assert (state / "log").read_text().splitlines() == ["bind", "reset"]

        result, state, private, sys, umr = run_case(base, "zgroup", zgroup_fail=True)
        assert result.returncode == 1, (result.returncode, result.stderr)
        assert (sys / "backing_dev").read_text().strip() == "none"
        assert (sys / "zgroup_enable").read_text().strip() == "0"
        assert not (state / "bound").exists()
        assert (private / "owner").read_text().split()[1] == "fallback"
        assert (state / "log").read_text().splitlines() == ["bind", "reset"]

        result, state, private, sys, umr = run_case(base, "reset", mkswap_fail=True,
                                                     reset_fail=True)
        assert result.returncode == 2, (result.returncode, result.stderr)
        assert (state / "bound").exists()
        assert "detach" not in (state / "log").read_text()
        assert (private / "owner").read_text().split()[1] == "xr"
    print("XR controller ordering and rollback OK")


if __name__ == "__main__":
    main()
