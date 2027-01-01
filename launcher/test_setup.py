"""Offline tests for launcher setup. No installed files or saves are written."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import setup_backend as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.assets = self.root / "assets"
        self.assets.mkdir()
        self.disc = self.assets / "disc"
        self.source = self.root / "Disc copy"
        self.files = {}
        for name, data in (("default.xex", b"XEX2"), ("data/part", b"1234")):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            self.files[name] = (len(data), hashlib.sha256(data).hexdigest())
        self.enterContext(patch.object(setup, "ASSETS", self.assets))

    def install(self, source, progress=lambda *_: None):
        setup.disc(source, self.files, True, progress)

    def test_import_and_reuse(self):
        self.install(self.source)
        xex = self.disc / "default.xex"
        before = xex.stat().st_mtime_ns
        self.install(None)
        self.install(self.source)
        self.assertEqual(xex.stat().st_mtime_ns, before)
        self.assertEqual((self.disc / "data/part").read_bytes(), b"1234")

    def test_bad_source_does_not_publish_partial_disc(self):
        (self.source / "data/part").write_bytes(b"4567")
        with self.assertRaisesRegex(ValueError, "damaged"):
            self.install(self.source)
        self.assertEqual(list(self.assets.iterdir()), [])

    def test_existing_files_preserved(self):
        self.disc.mkdir()
        existing = self.disc / "default.xex"
        existing.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "Preserving"):
            self.install(self.source)
        self.assertEqual(existing.read_bytes(), b"keep")
        self.assertFalse((self.disc / "data/part").exists())

    def test_cancel_unpublished_import(self):
        def cancel(percent, message):
            if percent > 5:
                raise InterruptedError
        with self.assertRaises(InterruptedError):
            self.install(self.source, cancel)
        self.assertEqual(list(self.assets.iterdir()), [])

    def test_cancel_cli(self):
        marker = self.root / "cancel"
        marker.touch()
        for action in ("prepare", "verify"):
            result = subprocess.run([sys.executable, "-B", setup.__file__, action, "--cancel-file", marker],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stdout.strip(), "Cancelled.")
            self.assertTrue(marker.exists())

    def test_update_package(self):
        data = setup.tu.read_package()
        raw = self.root / "raw update"
        raw.write_bytes(data)
        self.assertEqual(setup.tu.read_package(raw), data)
        archive = self.root / "renamed.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("folder/update", data)
        self.assertEqual(setup.tu.read_package(archive), data)
        raw.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "TU1"):
            setup.tu.read_package(raw)

    def portable(self):
        here = self.root / "support/payload"
        here.mkdir(parents=True)
        path = here / "setup_backend.py"
        shutil.copyfile(setup.__file__, path)
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        spec = importlib.util.spec_from_file_location("portable_setup", path)
        backend = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(backend)
        self.assertTrue(backend.PORTABLE)
        self.assertEqual(sys.path[:2], [str(here), str(here / "tools")])
        self.assertEqual(backend.BUILD, self.root / "game")
        self.assertEqual(backend.SOURCES, self.assets)
        self.assertEqual(backend.ASSETS, self.assets / "installed")
        return backend

    def test_portable_sources(self):
        backend = self.portable()
        (self.assets / "update").mkdir()
        (self.assets / "update/default.xex").touch()
        backend.ASSETS.mkdir()
        (backend.ASSETS / "default.xex").touch()
        iso = self.assets / "Disc copy.iso"
        iso.touch()
        package = self.assets / "TU 1.zip"
        package.touch()
        self.assertEqual(backend.default_source(True), iso)
        self.assertEqual(backend.default_source(False), package)
        iso.unlink()
        folder = self.assets / "Extracted"
        folder.mkdir()
        (folder / "default.xex").touch()
        self.assertEqual(backend.default_source(True), folder)
        package.unlink()
        raw = self.assets / "Raw TU1"
        raw.write_bytes(bytes(setup.tu.PACKAGE_SIZE))
        self.assertEqual(backend.default_source(False), raw)

    def test_detect_verifies_contents_without_installing(self):
        backend = self.portable()
        backend.manifest = lambda: {"disc": self.files}
        self.assertTrue(all(path is None for path, _ in backend.detect_sources().values()))
        # Known filenames must never override a valid renamed source.
        (self.assets / setup.ISO.name).write_bytes(b"wrong disc")
        (self.assets / setup.tu.ARCHIVE.name).write_bytes(b"incorrect update")
        for path, message in backend.detect_sources().values():
            self.assertIsNone(path)
            self.assertIn("failed", message)
        iso = self.assets / "Local game.ISO"
        iso.write_bytes(b"XEX21234")
        update = self.assets / "Version one.ZIP"
        shutil.copyfile(setup.tu.ARCHIVE, update)
        entries = [{"path": name, "directory": False, "offset": i * 4, "size": 4}
                   for i, name in enumerate(self.files)]
        inventory = backend.dvd.inventory
        def read_image(image, size):
            return {"entries": entries} if size == 8 else inventory(image, size)
        with patch.object(backend.dvd, "inventory", side_effect=read_image):
            self.assertEqual(backend.detect_sources(),
                             {"game": (iso, "Disc verified"), "update": (update, "TU1 verified")})
            self.assertEqual(backend.default_source(True), iso)
            self.assertEqual(backend.default_source(False), update)
            self.assertFalse(self.disc.exists())
            self.assertFalse((self.assets / "update").exists())
            self.assertFalse((self.assets / backend.READY).exists())
            self.assertFalse(backend.ASSETS.exists())
            # A same-sized change to the last file must invalidate the ISO.
            iso.write_bytes(b"XEX21230")
            self.assertIsNone(backend.detect_sources()["game"][0])
            backend.ASSETS.mkdir()
            with self.assertRaises(backend.WrongInput):
                backend.disc(iso, self.files, True, lambda *_: None)
            self.assertEqual(list(backend.ASSETS.iterdir()), [])

    def test_duplicate_verified_sources_need_a_choice(self):
        backend = self.portable()
        backend.manifest = lambda: {"disc": self.files}
        for name in ("First", "Second"):
            shutil.copytree(self.source, self.assets / name)
        raw = self.assets / "Title update"
        raw.write_bytes(setup.tu.read_package())
        self.assertEqual(backend.detect_sources()["update"][0], raw)
        shutil.copyfile(setup.tu.ARCHIVE, self.assets / "Backup.zip")
        for path, message in backend.detect_sources().values():
            self.assertIsNone(path)
            self.assertIn("Choose one", message)
        steps = []
        choice = self.assets / "First"
        selected = backend.detect_sources(choice, raw, lambda n, text: steps.append((n, text)))
        self.assertEqual(selected, {"game": (choice, "Disc verified"), "update": (raw, "TU1 verified")})
        self.assertIn((80, "Game files verified"), steps)
        self.assertEqual(steps[-1], (85, "Checking Title Update 1"))
        self.assertIsNone(backend.detect_sources(choice, choice / "default.xex")["update"][0])
        self.assertFalse(self.disc.exists())
        for game in (True, False):
            with self.assertRaises(backend.WrongInput):
                backend.default_source(game)

    def test_legacy_install_moves_only_on_prepare(self):
        backend = self.portable()
        data = {"disc/default.xex": b"XEX2", "update/default.xexp": b"TU1",
                "pc/platform/config_platform.dat": b"PC"}
        files = {}
        for name, content in data.items():
            path = self.assets / name
            path.parent.mkdir(parents=True)
            path.write_bytes(content)
            group, item = name.split("/", 1)
            files[group] = {item: (len(content), backend.digest(path))}
        backend.manifest = lambda: files
        marker = self.assets / backend.READY
        marker.write_bytes(b"previous")
        before = self.disc.stat().st_ino
        self.assertFalse(backend.source_candidates(True))
        with self.assertRaisesRegex(ValueError, "Choose Prepare game"):
            backend.setup(SimpleNamespace(action="verify"), lambda *_: None)
        self.assertTrue(marker.exists())
        self.assertFalse(backend.ASSETS.exists())
        for name in ("game.ISO", "update.zip", "SETUP.txt"):
            (self.assets / name).write_bytes(b"keep")
        # Conflicts must be detected before any rename.
        conflict = backend.ASSETS / "pc"
        conflict.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "both copies"):
            backend.migrate_installed()
        self.assertTrue(self.disc.is_dir())
        conflict.rmdir()
        backend.migrate_installed()
        backend.migrate_installed()
        self.assertEqual((backend.ASSETS / "disc").stat().st_ino, before)
        self.assertEqual((backend.ASSETS / backend.READY).read_bytes(), b"previous")
        for name, content in data.items():
            self.assertEqual((backend.ASSETS / name).read_bytes(), content)
        self.assertEqual({p.name for p in self.assets.iterdir()}, {"game.ISO", "update.zip", "SETUP.txt", "installed"})

    def portable_install(self):
        backend = self.portable()
        (backend.HERE / "portable_build.py").touch()
        files = {"disc": self.files, "update": {"default.xex": self.files["default.xex"]}, "pc": {}}
        backend.manifest = lambda: files
        backend.ASSETS.mkdir()
        backend.disc(self.source, self.files, True, lambda *_: None)
        (backend.ASSETS / "update").mkdir()
        (backend.ASSETS / "update/default.xex").write_bytes(b"XEX2")
        for name in backend.GUI:
            target = backend.ASSETS / "pc/gui" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"menu")
        save = backend.BUILD / "hdd/test.sav"
        save.parent.mkdir(parents=True)
        save.write_bytes(b"save")
        for name in backend.RUNTIME:
            if name != "Bodycount.dll":
                (backend.BUILD / name).write_bytes(b"MZ" + backend.TU1.encode())
        marker = backend.ASSETS / backend.READY
        marker.write_bytes(b"previous")
        calls = []

        def ensure_game(root, progress, prepare):
            calls.append((root, prepare))
            if prepare:
                self.assertFalse(marker.exists())
                (backend.BUILD / "Bodycount.dll").write_bytes(b"MZBodycount.exe\0")

        stub = SimpleNamespace(ensure_game=ensure_game)
        self.enterContext(patch.dict(sys.modules, portable_build=stub))
        self.enterContext(patch.object(backend, "warm_shaders"))
        return backend, marker, save, calls

    def test_fresh_setup_prepares_shaders_before_play(self):
        backend = self.portable()
        cache = backend.BUILD / "cache"
        self.assertFalse(cache.exists())
        def prepare(*args, **kwargs):
            cache.mkdir(parents=True)
            for name in ("shaders.bin", "shaders_dxbc.bin", "shaders_spirv.bin", "pipelines.bin"):
                (cache / name).write_bytes(b"local shader cache")
            return SimpleNamespace(returncode=0)
        with patch.object(backend, "prepare_shader_inputs") as inputs, \
                patch.object(backend.subprocess, "run", side_effect=prepare) as run:
            backend.warm_shaders(lambda *_: None)
            inputs.assert_called_once()
            self.assertIn("--prepare-shaders", run.call_args.args[0])
        (cache / "shaders.bin").write_bytes(b"DXIL")
        with patch.object(backend, "prepare_shader_inputs"), \
                patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
            with self.assertRaisesRegex(ValueError, "no shaders.bin"):
                backend.warm_shaders(lambda *_: None)

    def test_local_cache_is_preserved_on_warmup(self):
        backend = self.portable()
        cache = backend.BUILD / "cache/pipelines.bin"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"local")
        for name in ("shaders.bin", "shaders_dxbc.bin", "shaders_spirv.bin"):
            (cache.parent / name).write_bytes(b"local shader cache")
        with patch.object(backend, "prepare_shader_inputs"), \
                patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=2)) as run:
            backend.warm_shaders(lambda *_: None)
            self.assertIn("--prepare-shaders", run.call_args.args[0])
        self.assertEqual(cache.read_bytes(), b"local")

    def test_portable_setup_and_marker(self):
        backend, marker, save, calls = self.portable_install()
        backend.OVERLAYS.write_text(json.dumps({f"gui/{name}": hashlib.sha256(b"menu").hexdigest()
                                               for name in backend.GUI}))
        with patch.object(backend, "run") as run:
            for action in ("prepare", "verify"):
                args = SimpleNamespace(action=action, game=None, update=None)
                backend.setup(args, lambda *_: None)
                self.assertIn(backend.TU1.encode(), marker.read_bytes())
            self.assertEqual(calls, [(self.root, True), (self.root, False)])
            backend.warm_shaders.assert_called_once()
            args.action = "prepare"
            backend.warm_shaders.side_effect = ValueError("Shader preparation failed")
            with self.assertRaisesRegex(ValueError, "Shader preparation failed"):
                backend.setup(args, lambda *_: None)
            self.assertFalse(marker.exists())
            args.update = self.root / "missing.zip"
            with self.assertRaises(backend.WrongInput):
                backend.setup(args, lambda *_: None)
            self.assertFalse(marker.exists())
            self.assertEqual(save.read_bytes(), b"save")
            run.assert_not_called()

    def test_portable_upgrade(self):
        backend, marker, save, calls = self.portable_install()
        backend.GUI = ("one.xml", "two.xml")
        pc = backend.ASSETS / "pc/gui"
        version = b"first"

        def generate(*command, cwd):
            target = Path(cwd) / "pc/gui"
            target.mkdir(parents=True, exist_ok=True)
            for name in backend.GUI:
                (target / name).write_bytes(version)

        backend.run = generate
        args = SimpleNamespace(action="prepare", game=None, update=None)
        progress = lambda *_: None
        backend.setup(args, progress)
        old = backend.OVERLAYS.read_bytes()
        self.assertEqual(json.loads(old), {f"gui/{name}": hashlib.sha256(version).hexdigest()
                                          for name in backend.GUI})
        self.assertNotIn(b"one.xml", marker.read_bytes())
        (pc / "two.xml").write_bytes(b"mod")
        backend.setup(args, progress)
        self.assertEqual(backend.OVERLAYS.read_bytes(), old)  # Never adopt a mod on reuse.
        backend.PENDING.touch()
        marker.unlink()
        args.action = "verify"
        with self.assertRaisesRegex(ValueError, "Prepare game"):
            backend.setup(args, progress)
        self.assertEqual(len(calls), 2)
        version = b"second"
        args.action = "prepare"
        with self.assertRaisesRegex(ValueError, "Local changes"):
            backend.setup(args, progress)
        self.assertEqual((pc / "two.xml").read_bytes(), b"mod")
        self.assertEqual((pc / "one.xml").read_bytes(), b"first")
        self.assertTrue(backend.PENDING.exists())
        self.assertFalse(marker.exists())
        (pc / "two.xml").write_bytes(b"first")

        def cancel(percent, message):
            if percent == 99:
                raise InterruptedError
        with self.assertRaises(InterruptedError):
            backend.setup(args, cancel)
        self.assertTrue(backend.PENDING.exists())
        self.assertFalse(marker.exists())
        self.assertEqual(backend.OVERLAYS.read_bytes(), old)
        backend.setup(args, progress)  # Newly generated files also match after a cancelled update.
        self.assertTrue(marker.exists())
        self.assertFalse(backend.PENDING.exists())
        self.assertEqual(save.read_bytes(), b"save")
        for name in backend.GUI:
            self.assertEqual((pc / name).read_bytes(), version)
            self.assertEqual(json.loads(backend.OVERLAYS.read_bytes())[f"gui/{name}"],
                             hashlib.sha256(version).hexdigest())

    def test_manual_upgrade_refreshes_only_unmodified_blood_hud(self):
        self.check_manual_upgrade("composite_groups/hud/hud_hit_indicators.xml", "HUD_011")

    def test_manual_upgrade_refreshes_only_unmodified_controls(self):
        self.check_manual_upgrade("composite_groups/screens/front_end/pc_controls.xml", "CONTROLS_014")

    def check_manual_upgrade(self, name, previous):
        backend, marker, save, _ = self.portable_install()
        backend.GUI = (name,)
        installed = backend.ASSETS / "pc/gui" / name
        digest = backend.digest(installed)
        setattr(backend, previous, digest)
        backend.OVERLAYS.write_text(json.dumps({"gui/" + name: digest}))

        def generate(*command, cwd):
            target = Path(cwd) / "pc/gui" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"fitted")

        backend.run = generate
        args = SimpleNamespace(action="verify", game=None, update=None)
        with self.assertRaisesRegex(ValueError, "Prepare game"):
            backend.setup(args, lambda *_: None)
        args.action = "prepare"
        installed.write_bytes(b"mod")
        with self.assertRaisesRegex(ValueError, "Local changes"):
            backend.setup(args, lambda *_: None)
        self.assertEqual(installed.read_bytes(), b"mod")
        installed.write_bytes(b"menu")
        backend.setup(args, lambda *_: None)
        self.assertEqual(installed.read_bytes(), b"fitted")
        self.assertEqual(backend.overlay_record()["gui/" + name], backend.digest(installed))
        self.assertTrue(marker.exists())
        self.assertEqual(save.read_bytes(), b"save")

    def test_upgrade_requires_provenance_and_rechecks_before_replace(self):
        backend = self.portable()
        backend.GUI = ("one.xml",)
        pc = backend.ASSETS / "pc"
        path = pc / "gui/one.xml"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"old")

        def generate(*command, cwd):
            staged = Path(cwd) / "pc/gui/one.xml"
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(b"new")
        backend.run = generate
        with self.assertRaisesRegex(ValueError, "Local changes"):
            backend.prepare_pc(pc, {}, lambda *_: None, upgrading=True)
        self.assertEqual(path.read_bytes(), b"old")
        backend.OVERLAYS.write_text(json.dumps({"gui/one.xml": backend.digest(path)}))

        def edit(percent, message):
            if percent == 89:
                path.write_bytes(b"mod")
        with self.assertRaisesRegex(ValueError, "changed during setup"):
            backend.prepare_pc(pc, {}, edit, upgrading=True)
        self.assertEqual(path.read_bytes(), b"mod")


if __name__ == "__main__":
    unittest.main()
