File payloads overlaid into the kernel tree by `scripts/stable_backport.sh`.

Most of this module is a Python graft registry (no file payloads). Whole files
are overlaid when a new translation unit or a full revert requires it:

- `mm/dynamic_readahead.c` — the native-name HyperOS module. Kbuild must retain
  `dynamic_readahead.o` so both the module and built-in modes expose the stock
  sysfs namespace. `scripts/abk_dynamic_readahead_overlay.py` installs the file,
  Kconfig/Kbuild/defconfig and the narrow watermark helper. The rollback
  sentinel deletes the new file; the modified originals are restored.

- `mm/smart_cache.c` — the XR-tier HyperOS SmartCache compatibility payload.
  `scripts/abk_smart_cache_overlay.py` installs the file, Kconfig/Kbuild/defconfig,
  the reclaim vendor hook and the missing memcg-hook declaration. The payload is
  hash-pinned and all anchors are checked before any write. Its `.abk-orig`
  sentinel deletes the new file on rollback; every modified original is restored.

- `drivers/misc/iorap2.c` and `iorap2_v3.h` — the native HyperOS collector
  and its V3 and legacy preread ABIs. `scripts/abk_iorap2_overlay.py` installs
  both files and updates `drivers/misc/Kconfig`, `drivers/misc/Makefile`, and
  the in-tree defconfig. `ABK_515_IORAP2` defaults to built-in (`y`); `m` builds
  a matching-kernel test module and `n` opts out. The rollback sentinel
  deletes the two new files and restores the existing files.

- `drivers/input/moon_kmsg.c` — the power-key kernel-log dump handler.  It is a
  new driver file (`abk_stable_backport_overlay_moon_kmsg()`), so the function
  also appends `obj-y += moon_kmsg.o` to `drivers/input/Makefile`.  A new file
  cannot be snapshotted, so its `.abk-orig` sidecar carries a sentinel that
  `scripts/abk_rollback.sh` turns into a delete; the Makefile gets a normal
  snapshot and restores byte-identically.

- `drivers/of/address.c` — the pre-rework devicetree `ranges`
  flags parser, carrying 5.15.216's unrelated `__of_get_dma_parent`
  `of_node_get()` refcount fix.  `abk_stable_backport_overlay_of_address()`
  copies it over the tree only when the target still carries the 5.15.213
  ranges rework (`flag_cells` / `"default-flags"` markers), so it is a no-op on
  any tree already in the pre-rework form.  It reverts the window-split
  that left the Qualcomm SM8550 PCIe WLAN endpoint's BAR0 unplaceable (dead
  `wlan0` on 5.15.216/lts).  The original is snapshotted to
  `drivers/of/address.c.abk-orig`; `scripts/abk_rollback.sh` restores it.
