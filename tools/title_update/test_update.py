"""Focused source-integrity and non-overwrite checks for local update tooling."""
from pathlib import Path
import hashlib
import struct
import subprocess
import tempfile
import unittest

from prepare import BASE, EXE, OUTPUT, ROOT, extract, read_package

PATCH = OUTPUT / "default.xexp"


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "out/update")
        self.directory = Path(self.temp.name)
        self.output = self.directory / "output.xex"

    def tearDown(self):
        self.temp.cleanup()

    def rejected(self, base=BASE, patch=PATCH, expected=""):
        result = subprocess.run([str(EXE), str(base), str(patch), str(self.output)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(expected, result.stderr)
        self.assertFalse(self.output.exists())

    def test_verified_output_matches_supported_image(self):
        for _ in range(2):
            result = subprocess.run([EXE, BASE, PATCH, self.output], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(hashlib.sha256(self.output.read_bytes()).hexdigest(),
                             "00e05d787d0d41034a23eaf3ecbc898bb8c669aba6cf313fb1387743691a0273")

    def test_source_signature_mismatch(self):
        data = bytearray(BASE.read_bytes())
        security = struct.unpack_from(">I", data, 16)[0]
        data[security + 8] ^= 1
        source = self.directory / "wrong-source.xex"
        source.write_bytes(data)
        self.rejected(base=source, expected="Disc XEX SHA256 mismatch")

    def test_encrypted_patch_corruption(self):
        data = bytearray(PATCH.read_bytes())
        payload = struct.unpack_from(">I", data, 8)[0]
        data[payload + 128] ^= 1
        patch = self.directory / "bad-payload.xexp"
        patch.write_bytes(data)
        self.rejected(patch=patch, expected="TU1 patch SHA256 mismatch")

    def test_truncated_patch(self):
        patch = self.directory / "truncated.xexp"
        patch.write_bytes(PATCH.read_bytes()[:64])
        self.rejected(patch=patch, expected="TU1 patch SHA256 mismatch")

    def test_existing_output_preserved(self):
        self.output.write_bytes(b"preserve this file")
        result = subprocess.run([str(EXE), str(BASE), str(PATCH), str(self.output)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to overwrite", result.stderr)
        self.assertEqual(self.output.read_bytes(), b"preserve this file")

    def test_package_extraction_idempotent(self):
        package = read_package()
        first = extract(package, self.directory)
        self.assertEqual(first, extract(package, self.directory))
        for entry in first["files"]:
            name = entry["name"]
            self.assertEqual((self.directory / name).read_bytes(), (OUTPUT / name).read_bytes())

    def test_existing_overlay_preserved(self):
        overlay = self.directory / "system/memory_map_application.dat"
        overlay.parent.mkdir()
        overlay.write_bytes(b"preserve this file")
        with self.assertRaisesRegex(ValueError, "Refusing to overwrite"):
            extract(read_package(), self.directory)
        self.assertEqual(overlay.read_bytes(), b"preserve this file")
        self.assertFalse((self.directory / "default.xexp").exists())

    def test_changed_package_rejected(self):
        data = bytearray(read_package())
        data[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "SHA256"):
            extract(data, self.directory / "untrusted")
        self.assertFalse((self.directory / "untrusted").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
