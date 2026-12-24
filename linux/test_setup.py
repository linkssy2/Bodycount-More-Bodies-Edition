"""Run with python3 -I -B linux/test_setup.py on Linux. No title data required."""
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "linux"), str(ROOT / "launcher")]
import setup
import setup_backend as backend
import build_guest
import frontend


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class LinuxSources(unittest.TestCase):
    def test_assets_changes_and_installed_directories(self):
        with TemporaryDirectory() as temp, patch.object(frontend, "ROOT", Path(temp)):
            assets = frontend.ROOT / "assets"
            self.assertEqual(frontend.source_stamp(), ())
            for folder in ("disc", "update", "pc", "installed", "installed/disc"):
                put(assets / folder / "default.xex", b"installed")
            put(assets / backend.READY, b"legacy")
            put(assets / "installed" / backend.READY, b"current")
            self.assertEqual(frontend.source_stamp(), ())
            iso = put(assets / "My Disc.ISO", b"partial")
            start = frontend.source_stamp()
            self.assertTrue(start)
            iso.write_bytes(b"finished")
            complete = frontend.source_stamp()
            self.assertNotEqual(complete, start)
            update = put(assets / "Patch.ZIP", b"update")
            self.assertNotEqual(frontend.source_stamp(), complete)
            update.unlink()
            self.assertEqual(frontend.source_stamp(), complete)
            put(assets / "My disc" / "default.xex", b"source")
            self.assertNotEqual(frontend.source_stamp(), complete)


class LinuxSetup(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="bodycount test ")
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name)
        payload = root / "support/payload"
        put(payload / "setup_backend.py", b"")
        self.sources = root / "assets"
        self.installed = self.sources / "installed"
        self.menu = put(self.installed / "pc/gui/screen.xml", b"<menu/>")
        self.marker = self.installed / backend.READY
        self.pending = root / "support/.prepare-required"
        self.overlay = root / "support/.bodycount-overlays-v1.json"
        self.args = SimpleNamespace(action="prepare")
        for patches in (patch.multiple(setup, ROOT=root, PAYLOAD=payload),
                        patch.multiple(frontend, ROOT=root, INSTALLED=self.installed, MARKER=self.marker,
                                       HOST=root / "Bodycount", MODULE=root / "Bodycount.so"),
                        patch.multiple(backend, ROOT=root, PORTABLE=True, ASSETS=self.installed, SOURCES=self.sources,
                                       PENDING=self.pending, OVERLAYS=self.overlay, GUI=("screen.xml",))):
            patches.start()
            self.addCleanup(patches.stop)

    def test_game_language_selection(self):
        path = self.root / "settings.toml"
        self.assertEqual(frontend.language_setting()[2], 0)
        self.assertFalse(path.exists())
        frontend.save_language(4)
        self.assertEqual(path.read_bytes(), b"language = 4\n")
        original = b"vsync = true\r\n  language = 4  # persisted\r\n[profile]\r\nlanguage = 1\r\n"
        path.write_bytes(original)
        for value, name in ((1, "English"), (4, "Français"), (3, "Deutsch"), (5, "Español"),
                            (6, "Italiano"), (0, "Auto")):
            self.assertEqual(frontend.LANGUAGES[value], name)
            frontend.save_language(value)
            self.assertEqual(frontend.language_setting()[2], value)
            self.assertEqual(path.read_bytes(), original.replace(b"4", str(value).encode()))
        path.write_bytes(b"fps_cap = 120\n[profile]\nlanguage = 3\n")
        frontend.save_language(4)
        self.assertEqual(path.read_bytes(), b"language = 4\nfps_cap = 120\n[profile]\nlanguage = 3\n")

    def test_language_write_preserves_settings_on_error(self):
        original = b"language = 6\n"
        path = put(self.root / "settings.toml", original)
        with frontend.launcher_lock(), self.assertRaisesRegex(ValueError, "already running"):
            frontend.save_language(0)
        with self.assertRaises(ValueError):
            frontend.save_language(2)
        with patch.object(Path, "replace", side_effect=OSError()), self.assertRaises(OSError):
            frontend.save_language(3)
        self.assertEqual(path.read_bytes(), original)
        for invalid in (b"language = 'bad'\n", b"language = 1\nlanguage = 3\n"):
            path.write_bytes(invalid)
            with self.assertRaises(ValueError):
                frontend.save_language(0)
            self.assertEqual(path.read_bytes(), invalid)
        other = path.rename(self.root / "other.toml")
        path.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "regular file"):
            frontend.save_language(0)
        self.assertTrue(path.is_symlink())

    def test_legacy_files_offer_prepare_without_source_media(self):
        identity = {"format": 1, "title": "434D0839", "image_sha1": backend.TU1}
        old = put(self.sources / backend.READY, json.dumps(identity).encode())
        put(frontend.HOST, b"host")
        put(frontend.MODULE, b"module")
        disc = put(self.sources / "disc/default.xex", b"disc")
        update = put(self.sources / "update/default.xex", b"update")
        put(self.installed / "pc/gui/menus/in_game/pc_menus.xml", b"<menu/>")
        (self.installed / "pc").rename(self.sources / "pc")
        config = put(self.sources / "pc/platform/config_platform.dat", b"pc")
        self.assertTrue(frontend.existing_files())
        self.assertFalse(frontend.ready())
        with self.assertRaisesRegex(ValueError, "existing installation"):
            frontend.launch()
        self.args.action = "verify"
        with patch.object(backend, "migrate_installed") as migrate:
            with self.assertRaisesRegex(ValueError, "Prepare game"):
                setup.setup(self.args, print)
            migrate.assert_not_called()
        self.assertEqual(old.read_bytes(), json.dumps(identity).encode())
        # Resume after only the first directory was moved.
        disc.parent.rename(self.installed / "disc")
        self.assertTrue(frontend.existing_files())
        self.assertFalse(frontend.ready())
        self.args.action = "prepare"
        files = {"update": {"default.xex": (6, backend.digest(update))},
                 "pc": {"platform/config_platform.dat": (2, backend.digest(config))}}
        put(self.root / "cache/shaders_spirv.bin", b"SPRV\x02\0\0\0compiled")
        with patch.object(backend, "manifest", return_value=files), \
                patch.object(backend, "prepare_assets", return_value={}), \
                patch.object(build_guest, "ensure_guest", return_value=identity) as guest, \
                patch.object(setup, "prepare_shaders"):
            setup.setup(self.args, print)
            guest.assert_called_once_with(self.root, self.installed, identity, True, print)
        self.assertFalse(old.exists())
        self.assertFalse(update.exists())
        self.assertTrue(self.menu.exists())
        self.assertFalse(frontend.ready())
        put(self.installed / "pc/gui/composite_groups/hud/hud_hit_indicators.xml", b"<xml/>")
        self.assertFalse(frontend.ready())
        put(self.installed / "pc/gui/composite_groups/screens/in_game/combat_console/combat_console.xml", b"<xml/>")
        self.assertEqual(frontend.ready(), identity)
        self.pending.touch()
        self.assertFalse(frontend.ready())

    def test_ready_check_lock_and_changed_overlay(self):
        record = {"gui/screen.xml": backend.digest(self.menu)}
        self.pending.touch()
        put(self.root / "cache/shaders_spirv.bin", b"SPRV\x02\0\0\0compiled")
        with patch.object(backend, "migrate_installed") as migrate, \
                patch.object(backend, "prepare_assets", side_effect=[record, None, None]), \
                patch.object(setup, "prepare_shaders") as shaders, \
                patch.object(build_guest, "ensure_guest", return_value={"module": "test"}):
            with (self.root / ".launcher.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                with self.assertRaisesRegex(ValueError, "Close Bodycount"):
                    setup.setup(self.args, print)
                migrate.assert_not_called()
            setup.setup(self.args, print)
            migrate.assert_called_once_with()
            self.assertFalse(self.pending.exists())
            self.assertEqual(json.loads(self.overlay.read_bytes()), record)
            self.assertTrue(self.marker.is_file())
            self.args.action = "verify"
            setup.setup(self.args, print)
            migrate.assert_called_once_with()
            shaders.assert_called_once_with(backend, print)
            self.menu.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "PC menu changed"):
                setup.setup(self.args, print)
            self.assertEqual(self.menu.read_bytes(), b"edited")
            self.pending.touch()
            with self.assertRaisesRegex(ValueError, "Prepare game"):
                setup.setup(self.args, print)

    def test_shader_cache_required_before_ready(self):
        cache = self.root / "cache/shaders_spirv.bin"
        with patch.object(backend, "prepare_assets", return_value={}), \
                patch.object(build_guest, "ensure_guest", return_value={"module": "test"}), \
                patch.object(backend, "prepare_shader_inputs") as extract, \
                patch.object(setup.subprocess, "run", return_value=SimpleNamespace(returncode=7, stdout="")) as run:
            with self.assertRaisesRegex(ValueError, "shader preparation failed"):
                setup.setup(self.args, print)
            extract.assert_called_once_with()
            self.assertEqual(run.call_args.args[0], [self.root / "Bodycount", "--prepare-shaders"])
            self.assertFalse(self.marker.exists())
            run.return_value.returncode = 0
            with self.assertRaisesRegex(ValueError, "Missing Vulkan shader cache"):
                setup.setup(self.args, print)
            self.assertFalse(self.marker.exists())
            put(cache, b"SPRV\x02\0\0\0compiled")
            setup.setup(self.args, print)
            self.assertTrue(self.marker.is_file())
            self.assertEqual(cache.read_bytes(), b"SPRV\x02\0\0\0compiled")
            self.args.action = "verify"
            cache.unlink()
            with self.assertRaisesRegex(ValueError, "Missing Vulkan shader cache"):
                setup.setup(self.args, print)

    def test_failed_prepare_invalidates_only_marker(self):
        self.marker.write_text('{"module":"old"}')
        saved = put(self.root / "hdd/save", b"saved")
        with patch.object(backend, "prepare_assets", side_effect=ValueError("wrong disc")):
            with self.assertRaisesRegex(ValueError, "wrong disc"):
                setup.setup(self.args, print)
        self.assertFalse(self.marker.exists())
        self.assertEqual(saved.read_bytes(), b"saved")

    def test_real_clang_guest_reuse_and_rollback(self):
        kit = self.root / "compiler"
        try:
            build_guest.compiler_tools(kit)
        except ValueError as error:
            self.skipTest(str(error))
        shutil.copy("/bin/true", self.root / "Bodycount")
        image = put(self.installed / "update/default.xex", b"fixture")
        put(self.sources / "update/default.xex", b"wrong legacy image")
        (kit / "xdk").mkdir(parents=True)
        config = put(kit / "config/game.toml", b"test")
        inc = kit / "include"
        for name in ("ppc_context.h", "ppc_vmx.h", "ppc_ops.h"):
            put(inc / "cpu" / name, (ROOT / "sdk/runtime/cpu" / name).read_bytes())
        shutil.copytree(ROOT / "sdk/runtime/cpu/freestanding", inc / "freestanding")
        shutil.copyfile(ROOT / "linux/guest/freestanding/csetjmp", inc / "freestanding/csetjmp")
        shutil.copyfile(ROOT / "linux/guest/exports.h", inc / "exports.h")
        translator = put(kit / "xex_recomp", b"""#!/usr/bin/env python3
import hashlib, sys
from pathlib import Path
assert sys.argv[4] == "--xdk" and Path(sys.argv[3]) == Path.cwd()
Path("image_sha1.cpp").write_text(hashlib.sha1(Path(sys.argv[2]).read_bytes()).hexdigest())
Path("ppc_recomp_shared.h").write_text("#pragma once")
Path("ppc_func_mapping.cpp").write_text('const uint32_t PPCEntryPoint = 0x82304E28u; const char PPCUpdate[] = "";')
for i in range(128):
    Path(f"ppc_recomp.{i}.cpp").write_text(f"PPC_FUNC(__imp__f{i}) {{}} PPC_WEAK_FUNC(f{i}, __imp__f{i})")
""")
        translator.chmod(0o755)
        module = self.root / "Bodycount.so"
        with patch.object(build_guest, "TU1", hashlib.sha1(image.read_bytes()).hexdigest()):
            def build(record, prepare):
                return build_guest.ensure_guest(self.root, self.installed, record, prepare, lambda *_: None)

            record = build({}, True)
            self.assertEqual(backend.digest(module), record["module"])
            self.assertIs(build(record, False), record)
            self.assertIs(build(record, True), record)
            config.write_bytes(b"updated")
            with self.assertRaisesRegex(ValueError, "outdated"):
                build(record, False)
            translator.write_bytes(b"#!/bin/sh\nexit 7\n")
            with self.assertRaisesRegex(ValueError, "XEXRecomp failed"):
                build(record, True)
            self.assertEqual(backend.digest(module), record["module"])
            self.assertFalse(list(self.root.glob(".compile-*")))


if __name__ == "__main__":
    unittest.main()
