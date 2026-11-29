import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from abk_iorap2_overlay import SENTINEL, overlay


class Iorap2OverlayTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.misc = self.root / "drivers/misc"
        self.misc.mkdir(parents=True)
        self.kconfig = self.misc / "Kconfig"
        self.kconfig.write_text('menu "Misc devices"\nendmenu\n', encoding="utf-8")
        self.kbuild = self.misc / "Makefile"
        self.kbuild.write_text("obj-y += dummy.o\n", encoding="utf-8")
        self.cfg = self.root / "gki_defconfig"
        self.cfg.write_text("CONFIG_PROC_FS=y\n", encoding="utf-8")

    def test_modes_and_idempotency(self):
        for mode in ("m", "m", "y", "y"):
            overlay(self.root, self.cfg, mode)
            text = self.cfg.read_text(encoding="utf-8")
            self.assertEqual(text.count("CONFIG_SAILBOAT_IORAP2="), 1)
            self.assertIn(f"CONFIG_SAILBOAT_IORAP2={mode}\n", text)
            self.assertEqual(self.kbuild.read_text(encoding="utf-8").count("iorap2.o"), 1)
            self.assertEqual(self.kconfig.read_text(encoding="utf-8").count("config SAILBOAT_IORAP2"), 1)
        for name in ("iorap2.c", "iorap2_v3.h"):
            self.assertEqual((self.misc / f"{name}.abk-orig").read_bytes(),
                             SENTINEL.encode("utf-8"))
        self.assertEqual((self.root / "gki_defconfig.abk-orig").read_text(encoding="utf-8"),
                         "CONFIG_PROC_FS=y\n")

    def test_conflict_is_read_only(self):
        self.kconfig.write_text("config SAILBOAT_IORAP2\n\tbool\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflicting anchor"):
            overlay(self.root, self.cfg, "m")
        self.assertFalse((self.misc / "iorap2.c").exists())
        self.assertFalse(list(self.root.rglob("*.abk-orig")))

    def test_outside_defconfig_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = Path(temp) / "gki_defconfig"
            cfg.write_text("CONFIG_PROC_FS=y\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                overlay(self.root, cfg, "m")
            self.assertFalse((self.misc / "iorap2.c").exists())


if __name__ == "__main__":
    unittest.main()
