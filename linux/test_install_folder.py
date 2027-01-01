"""Linux AppImage location tests. No disc, launcher state or display needed."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "linux"), str(ROOT / "tools")]
import install_folder as location


class InstallFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, {"HOME": str(self.home)}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.card = self.home / "Carte mémoire"
        self.card.mkdir()

    def test_xdg_selection_and_reset(self):
        self.assertEqual(location.selected(), self.home / ".local/share" / location.NAME)
        os.environ["XDG_CONFIG_HOME"] = str(self.home / "configuration")
        os.environ["XDG_DATA_HOME"] = str(self.home / "data")
        choice = location.destination(self.card)
        self.assertEqual(choice, self.card / location.NAME)
        location.remember(choice)
        self.assertEqual(location.destination(choice), choice)
        self.assertEqual(location.selected(), choice)
        self.assertTrue(location.preference().is_file())
        location.remember(None)
        self.assertFalse(location.preference().exists())
        self.assertEqual(location.selected(), self.home / "data" / location.NAME)
        self.assertTrue((choice / location.MARK).is_file())

    def test_previous_install_and_manager_precedence(self):
        (self.card / "Bodycount.sh").touch()
        self.assertEqual(location.destination(self.card), self.card)
        location.remember(self.card)
        os.environ["RECOMPLAUNCHER"] = "1"
        self.assertEqual(location.selected(), location.default())
        os.environ["BODYCOUNT_DATA"] = str(self.home / "custom")
        self.assertEqual(location.selected(), self.home / "custom")
        os.environ["RECOMPLAUNCHER_DATA"] = str(self.home / "managed")
        self.assertEqual(location.selected(), self.home / "managed")
        with patch.object(os, "execv") as execute, patch.object(sys, "argv", ["AppRun", "launch"]):
            location.main()
        self.assertEqual(execute.call_args.args[1][-1], "--play")
        self.assertEqual(os.environ["BODYCOUNT_DATA"], str(self.home / "managed"))
        self.assertEqual(os.environ["BODYCOUNT_LOCATION_PICKER"], "0")
        self.assertFalse((self.home / "custom").exists())

    def test_wrong_card_and_reconnect(self):
        choice = location.destination(self.card)
        location.remember(choice)
        offline = self.card.rename(self.home / "unmounted")
        with self.assertRaisesRegex(ValueError, "Reconnect"):
            location.selected()
        self.assertFalse(self.card.exists())
        choice.mkdir(parents=True)
        (choice / location.MARK).write_text("1" * 32, "ascii")
        with self.assertRaisesRegex(ValueError, "Reconnect"):
            location.selected()
        self.card.rename(self.home / "wrong")
        offline.rename(self.card)
        self.assertEqual(location.selected(), choice)

    def test_invalid_target_and_interrupted_preference_write(self):
        location.remember(self.card)
        with self.assertRaises(ValueError):
            location.probe(Path("relative"))
        link = self.home / "redirect"
        link.symlink_to(self.card, target_is_directory=True)
        with self.assertRaises(ValueError):
            location.probe(link)
        with patch.object(os, "statvfs", return_value=SimpleNamespace(f_flag=os.ST_NOEXEC)), \
                self.assertRaisesRegex(ValueError, "blocks executable"):
            location.probe(self.card)
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            location.remember(self.home / "other")
        self.assertEqual(location.selected(), self.card)


if __name__ == "__main__":
    unittest.main()
