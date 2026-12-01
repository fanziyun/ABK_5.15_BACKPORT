#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "xr_zram_provision.sh"

MOCK = r'''#!/bin/sh
set -eu
cmd=${0##*/}
case "$cmd" in
id) printf '0\n';;
ls) printf '%s %s\n' "$MOCK_LABEL" "$1";;
stat)
    case "$3" in
    */vendor) printf '0:0\n';;
    */sailboat_xr_extm) printf '0:0:%s\n' "$MOCK_PRIVATE_MODE";;
    *) /usr/bin/stat "$@";;
    esac;;
fallocate) truncate -s "$2" "$3";;
losetup)
    case "$1" in
    -f) printf '/dev/loop7\n';;
    -d)
        [ -f "$MOCK_STATE/bound" ] || exit 1
        rm "$MOCK_STATE/bound"
        printf 'detach\n' >> "$MOCK_STATE/log";;
    *)
        : > "$MOCK_STATE/bound"
        printf 'bind %s\n' "$2" >> "$MOCK_STATE/log";;
    esac;;
cat)
    name=${1##*/}
    if [ -f "$MOCK_SYS/reset" ] && [ "$("$cat_actual" "$MOCK_SYS/reset")" = 1 ]; then
        printf 'reset\n' >> "$MOCK_STATE/log"
        if [ "$MOCK_RESET_FAIL" = 0 ]; then
            printf 'none\n' > "$MOCK_STATE/backing"
            printf '0\n' > "$MOCK_STATE/zgroup"
            if [ -f "$MOCK_SYS/zgroup_enable" ]; then
                printf '0\n' > "$MOCK_SYS/zgroup_enable"
            fi
        fi
    fi
    case "$name" in
    disksize) printf '0\n';;
    backing_dev) "$cat_actual" "$MOCK_STATE/backing";;
    zgroup_enable)
        if [ -f "$MOCK_SYS/zgroup_enable" ]; then
            "$cat_actual" "$MOCK_SYS/zgroup_enable"
        else
            if [ "$MOCK_RESET_FAIL" = 1 ]; then printf '1\n'; else "$cat_actual" "$MOCK_STATE/zgroup"; fi
        fi;;
    *) "$cat_actual" "$1";;
    esac;;
esac
'''
# The mock uses the real cat for its own state files, without recursively calling itself.
MOCK = MOCK.replace('cmd=${0##*/}', 'cmd=${0##*/}\ncat_actual=/usr/bin/cat')


def run_case(base: Path, name: str, *, private=True, label=None, reject=False,
             reset_fail=False, mode="700"):
    case = base / name
    case.mkdir()
    data = case / "data"
    private_dir = data / "vendor" / "sailboat_xr_extm"
    sys = case / "sys" / "block" / "zram1"
    sys.mkdir(parents=True)
    if private:
        private_dir.mkdir(parents=True, mode=0o700)
        private_dir.chmod(0o700)
    else:
        (data / "vendor").mkdir(parents=True, mode=0o700)
    (sys / "disksize").write_text("0\n")
    (sys / "backing_dev").write_text("none\n")
    if reject:
        (sys / "zgroup_enable").mkdir()
    else:
        (sys / "zgroup_enable").write_text("0\n")
    state = case / "state"
    state.mkdir()
    (state / "backing").write_text("none\n")
    (state / "zgroup").write_text("0\n")
    bindir = case / "bin"
    bindir.mkdir()
    for command in ("id", "ls", "stat", "fallocate", "losetup", "cat"):
        path = bindir / command
        path.write_text(MOCK)
        path.chmod(0o755)
    tool = case / "provision.sh"
    source = TOOL.read_text()
    source = source.replace("/data/", str(data) + "/")
    source = source.replace("sys=/sys/block/$1", f"sys={case / 'sys' / 'block' / '$1'}")
    tool.write_text(source)
    env = dict(os.environ)
    env.update(PATH=str(bindir) + os.pathsep + env["PATH"],
               MOCK_STATE=str(state), MOCK_SYS=str(sys),
               MOCK_LABEL=label or "u:object_r:extm_data_file:s0",
               MOCK_PRIVATE_MODE=mode,
               MOCK_RESET_FAIL="1" if reset_fail else "0")
    result = subprocess.run([shutil.which("sh"), str(tool), "zram1",
                             str(data / "extm" / "extm_file"), "16"],
                            env=env, text=True, capture_output=True)
    return result, state, private_dir


def main():
    sh = shutil.which("sh")
    if not sh or not Path("/bin/sh").exists():
        raise SystemExit("requires a POSIX host shell")
    with tempfile.TemporaryDirectory(prefix="xr-provision-") as tmp:
        base = Path(tmp)
        result, state, _ = run_case(base, "missing", private=False)
        assert result.returncode == 1 and "missing init-created" in result.stderr, (result.returncode, result.stderr)
        assert not (state / "bound").exists()

        result, state, _ = run_case(base, "mode", mode="2770")
        assert result.returncode == 1 and "root:root 0700" in result.stderr
        assert not (state / "bound").exists()

        result, state, private = run_case(base, "label", label="u:object_r:vendor_data_file:s0")
        assert result.returncode == 1 and "missing its ExtM label" in result.stderr, (result.returncode, result.stderr)
        assert not (state / "bound").exists()
        assert (private / "owner").read_text().split()[1] == "fallback"

        result, state, private = run_case(base, "success")
        assert result.returncode == 0, (result.returncode, result.stderr)
        assert not list(private.glob(".*.xr.*"))
        assert (private / "owner").read_text().split()[1] == "xr"
        assert (base / "success" / "sys" / "block" / "zram1" /
                "zgroup_enable").read_text() == "1\n"
        assert not (state / "bound").exists()
        log = (state / "log").read_text().splitlines()
        assert len(log) == 2 and log[0].startswith("bind ") and log[1] == "detach", log

        result, state, private = run_case(base, "reject", reject=True)
        assert result.returncode == 1 and "kernel rejected loop" in result.stderr
        assert not list(private.glob(".*.xr.*"))
        assert (private / "owner").read_text().split()[1] == "fallback"
        assert (state / "zgroup").read_text() == "0\n"
        assert not (state / "bound").exists()
        assert (state / "log").read_text().splitlines()[-2:] == ["reset", "detach"], (state / "log").read_text()

        result, state, private = run_case(base, "incomplete", reject=True, reset_fail=True)
        assert result.returncode == 2 and "do not start RAM-only fallback" in result.stderr
        assert (state / "bound").exists()
        assert "detach" not in (state / "log").read_text()
        assert not (private / "owner").exists()
    print("XR provisioning directory, label and rollback OK")


if __name__ == "__main__":
    main()
