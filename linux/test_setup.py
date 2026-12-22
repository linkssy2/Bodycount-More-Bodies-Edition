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


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class LinuxSetup(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="bodycount test ")
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name)
        payload = root / "support/payload"
        put(payload / "setup_backend.py", b"")
        self.menu = put(root / "assets/pc/gui/screen.xml", b"<menu/>")
        self.marker = root / "assets" / backend.READY
        self.pending = root / "support/.prepare-required"
        self.overlay = root / "support/.bodycount-overlays-v1.json"
        self.args = SimpleNamespace(action="prepare")
        for patches in (patch.multiple(setup, ROOT=root, PAYLOAD=payload),
                        patch.multiple(backend, PENDING=self.pending, OVERLAYS=self.overlay, GUI=("screen.xml",))):
            patches.start()
            self.addCleanup(patches.stop)

    def test_ready_check_lock_and_changed_overlay(self):
        record = {"gui/screen.xml": backend.digest(self.menu)}
        self.pending.touch()
        with patch.object(backend, "prepare_assets", side_effect=[record, None, None]), \
                patch.object(build_guest, "ensure_guest", return_value={"module": "test"}):
            with (self.root / ".launcher.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                with self.assertRaisesRegex(ValueError, "Close Bodycount"):
                    setup.setup(self.args, print)
            setup.setup(self.args, print)
            self.assertFalse(self.pending.exists())
            self.assertEqual(json.loads(self.overlay.read_bytes()), record)
            self.assertTrue(self.marker.is_file())
            self.args.action = "verify"
            setup.setup(self.args, print)
            self.menu.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "PC menu changed"):
                setup.setup(self.args, print)
            self.assertEqual(self.menu.read_bytes(), b"edited")
            self.pending.touch()
            with self.assertRaisesRegex(ValueError, "Prepare game"):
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
        image = put(self.root / "assets/update/default.xex", b"fixture")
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
                return build_guest.ensure_guest(self.root, record, prepare, lambda *_: None)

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
