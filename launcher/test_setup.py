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
        return backend

    def test_portable_sources(self):
        backend = self.portable()
        (self.assets / "update").mkdir()
        (self.assets / "update/default.xex").touch()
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

    def portable_install(self):
        backend = self.portable()
        (backend.HERE / "portable_build.py").touch()
        files = {"disc": self.files, "update": {"default.xex": self.files["default.xex"]}, "pc": {}}
        backend.manifest = lambda: files
        self.install(self.source)
        (self.assets / "update").mkdir()
        (self.assets / "update/default.xex").write_bytes(b"XEX2")
        for name in backend.GUI:
            target = self.assets / "pc/gui" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"menu")
        save = backend.BUILD / "hdd/test.sav"
        save.parent.mkdir(parents=True)
        save.write_bytes(b"save")
        for name in backend.RUNTIME:
            if name != "Bodycount.dll":
                (backend.BUILD / name).write_bytes(b"MZ" + backend.TU1.encode())
        marker = self.assets / backend.READY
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

    def test_fresh_setup_needs_no_distributed_shader_files(self):
        backend = self.portable()
        with patch.object(backend.subprocess, "run") as run:
            backend.warm_shaders(lambda *_: None)
            run.assert_not_called()

    def test_local_cache_is_preserved_on_warmup(self):
        backend = self.portable()
        cache = backend.BUILD / "cache/pipelines.bin"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"local")
        with patch.object(backend.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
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
        pc = self.assets / "pc/gui"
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

    def test_upgrade_requires_provenance_and_rechecks_before_replace(self):
        backend = self.portable()
        backend.GUI = ("one.xml",)
        pc = self.assets / "pc"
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
