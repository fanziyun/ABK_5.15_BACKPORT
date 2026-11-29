from __future__ import annotations

import sys
from pathlib import Path

from abk_backport_engine import GraftContext


KCONFIG = """# sailboat_iorap2: native HyperOS V3 page collection
config SAILBOAT_IORAP2
	tristate "Sailboat HyperOS iorap2 V3 launch recorder"
	depends on ARM64_4K_PAGES && !CPU_BIG_ENDIAN && ANDROID_VENDOR_HOOKS && PROC_FS
"""
KBUILD = "obj-$(CONFIG_SAILBOAT_IORAP2) += iorap2.o # sailboat_iorap2"
SENTINEL = "sailboat_iorap2: new file created by the module; delete on rollback\n"
SOURCES = ("drivers/misc/iorap2.c", "drivers/misc/iorap2_v3.h")


def overlay(common_dir, defconfig, mode):
    if mode not in ("m", "y"):
        raise ValueError("ABK_515_IORAP2 must be m or y")
    root = Path(common_dir).resolve(strict=True)
    config_path = Path(defconfig).absolute()
    if config_path.is_symlink() or not config_path.is_file():
        raise ValueError("iorap2 requires a regular defconfig")
    config_path = config_path.resolve(strict=True)
    cfg = str(config_path.relative_to(root))
    kconfig = "drivers/misc/Kconfig"
    kbuild = "drivers/misc/Makefile"
    paths = (cfg, kconfig, kbuild, *SOURCES)
    for rel in paths:
        target = root / rel
        backup = target.with_name(target.name + ".abk-orig")
        if target.resolve() != target or backup.resolve() != backup:
            raise ValueError(f"iorap2 refuses redirected paths: {rel}")
        if not target.parent.is_dir() or (backup.exists() and not backup.is_file()):
            raise ValueError(f"iorap2 requires a regular target directory: {rel}")
    payloads = {}
    for rel in SOURCES:
        target = root / rel
        data = (Path(__file__).resolve().parents[1] / "files" / rel).read_bytes()
        if target.exists() and target.read_bytes() != data:
            backup = target.with_name(target.name + ".abk-orig")
            if not backup.is_file() or backup.read_text(encoding="utf-8") != SENTINEL:
                raise ValueError(f"iorap2 refuses to overwrite an existing driver: {rel}")
        payloads[target] = data
    ctx = GraftContext(root, "", "android13-5.15", config_path)
    for rel, block, token in ((kconfig, KCONFIG, "config SAILBOAT_IORAP2"),
                              (kbuild, KBUILD, "CONFIG_SAILBOAT_IORAP2")):
        text = ctx.read(rel)
        if token in text and block not in text:
            raise ValueError(f"iorap2 found a conflicting anchor: {rel}")
    for target, data in payloads.items():
        if not target.exists():
            backup = target.with_name(target.name + ".abk-orig")
            if not backup.exists():
                backup.write_text(SENTINEL, encoding="utf-8", newline="\n")
            target.write_bytes(data)
        elif target.read_bytes() != data:
            target.write_bytes(data)
    for rel, block in ((kconfig, KCONFIG), (kbuild, KBUILD)):
        text = ctx.read(rel)
        if block not in text:
            ctx.write(rel, text.rstrip("\n") + "\n\n" + block.rstrip("\n") + "\n")
    ctx.enable_configs([("SAILBOAT_IORAP2", mode)])


if __name__ == "__main__":
    try:
        overlay(*sys.argv[1:])
    except (OSError, ValueError) as exc:
        sys.exit(f"iorap2 overlay: {exc}")
