"""Exercise the portable RecompLauncher contract without launching the game."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
import setup_backend as backend

MANIFEST = json.loads((ROOT / "recomplauncher.json").read_text("utf-8"))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class RecompLauncherTests(unittest.TestCase):
    def test_contract(self):
        prepare = MANIFEST["prepare"]
        self.assertEqual(prepare["program"], ["bodycount.exe", "linux/recomplauncher.sh"])
        self.assertEqual(prepare["args"], ["prepare", "--game={input:game}", "--update={input:update}"])
        self.assertTrue(prepare["keeps_copy"])
        self.assertEqual(MANIFEST["start"], {"program": prepare["program"], "args": ["launch"], "opens": "game"})
        self.assertEqual([row["id"] for row in MANIFEST["inputs"]], ["game", "update"])
        self.assertEqual(MANIFEST["inputs"][0]["check"]["ids"], ["434D0839"])
        release = "{install}/out/build/release"
        self.assertEqual(MANIFEST["config"][0]["file"][0]["path"], release + "/settings.toml")
        self.assertEqual(MANIFEST["folders"]["game"], [{"path": "{install}/assets/disc",
                                                         "if": "{install}/assets/update/default.xex"}])
        linux = json.loads((ROOT / "linux/recomplauncher.json").read_bytes())
        programs = ["Bodycount-More-Bodies-Edition-Linux-x86_64.AppImage", "linux/recomplauncher.sh"]
        for profile in (MANIFEST, linux):
            self.assertNotIn("repo", profile)
            self.assertEqual(profile["inputs"], MANIFEST["inputs"])
            self.assertEqual(profile["prepare"]["args"], prepare["args"])
            self.assertTrue(profile["prepare"]["keeps_copy"])
        self.assertEqual(linux["start"], dict(MANIFEST["start"], program=programs))
        self.assertEqual(linux["prepare"]["program"], programs)
        self.assertEqual(linux["config"][0]["file"][0]["path"], "{data}/settings.toml")
        self.assertEqual(linux["folders"]["game"][0]["path"], "{data}/assets/installed/disc")
        self.assertTrue(all(path.startswith("{data}/") for path in linux["prepare"]["done"]))
        self.assertEqual(linux["settings"], MANIFEST["settings"])
        self.assertEqual(linux["saves"], [name.replace(release, "{data}") for name in MANIFEST["saves"]])
        self.assertEqual(MANIFEST["folders"]["logs"][0]["path"], release + "/logs")
        # Never put the Guide's account directory or the entire HDD in cloud saves.
        self.assertEqual(MANIFEST["saves"], [
            release + "/hdd/hdd/Content/E000000000000001/434D0839/00000001",
            release + "/hdd/profile.bin", release + "/hdd/achievements.bin", release + "/settings.toml"])
        settings = {row["id"]: [tomllib.loads(f'value={choice["set"][row["id"]]}')["value"]
                                for choice in row["choices"]] for row in MANIFEST["settings"]}
        self.assertEqual(settings, {"fps_cap": [30, 60, 90, 120, 144, 0], "vsync": [False, True], "msaa": [0, 2, 4]})

    def test_portable_menu_stage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            app, data = root / "AppDir", root / "player data"
            menu = app / "support/payload/tools/menu"
            menu.mkdir(parents=True)
            for name in ("extract.py", "lzss.py"):
                shutil.copyfile(ROOT / "tools/menu" / name, menu / name)
            # AppImage input lives outside the read-only application. Keep the
            # private working-directory check for both layouts.
            script = "import runpy, sys; sys.platform = sys.argv[1]; runpy.run_path(sys.argv[2])"
            for platform, home, wrong in (("linux", data, app), ("win32", app, data)):
                for parent in (home, wrong):
                    stage = parent / "assets/installed/.pc-test"
                    stage.mkdir(parents=True, exist_ok=True)
                    result = subprocess.run([sys.executable, "-I", "-B", "-c", script, platform, menu / "extract.py"],
                                            cwd=stage, env=dict(os.environ, BODYCOUNT_DATA=str(data)),
                                            text=True, capture_output=True, timeout=15)
                    if parent == home:
                        self.assertEqual(result.returncode, 0, result.stderr)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("Use the Bodycount launcher", result.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows helper")
    def test_prepare(self):
        with tempfile.TemporaryDirectory(prefix="Bodycount setup é ") as temp:
            root = Path(temp).resolve()
            helper = MANIFEST["prepare"]["program"][0]
            for name in (helper, "launcher/setup_backend.py", "tools/extract_xdvdfs.py",
                         "tools/title_files.py", "tools/title_update/prepare.py"):
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, dest)

            # Tiny synthetic files keep the real manifest layout and every hash check.
            source, assets = root / "Disc folder", root / "assets"
            rows = []
            for group, files in backend.manifest().items():
                for name in files:
                    data = name.encode()
                    write((source if group == "disc" else assets / group) / name, data)
                    rows.append(f"{hashlib.sha256(data).hexdigest()} {len(data)} {group}/{name}")
            (root / "launcher/files.sha256").write_text("\n".join(rows), encoding="utf-8")
            for name in backend.GUI:
                write(assets / "pc/gui" / name, b"<fixture/>")
            release = root / "out/build/release"
            for name in backend.RUNTIME:
                write(release / name, b"MZBodycount.exe\0" + backend.TU1.encode())
            marker = assets / backend.READY
            env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
            env.pop("RECOMPLAUNCHER", None)

            def prepare(*args, code=0):
                result = subprocess.run([root / helper, "prepare", *args], env=env, capture_output=True,
                                        encoding="utf-8", timeout=60)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                lines = result.stdout.splitlines()
                steps = [float(line.split()[1]) for line in lines if line.startswith("progress ")]
                self.assertTrue(steps, result.stdout + result.stderr)
                self.assertEqual(steps, sorted(steps))
                self.assertEqual(steps[0], 0)
                self.assertEqual(marker.is_file(), code == 0)
                if code:
                    self.assertLess(steps[-1], 1)
                else:
                    self.assertEqual(steps[-1], 1)
                    for item in MANIFEST["prepare"]["done"]:
                        self.assertTrue((root / item.removeprefix("{install}/")).is_file(), item)
                return lines[-1]

            bad = root / "bad.iso"
            bad.write_bytes(b"wrong")
            self.assertTrue(prepare(f"--update={bad}", code=1).startswith("wrong-input update "))
            self.assertTrue(prepare(f"--game={bad}", code=1).startswith("wrong-input game "))
            self.assertTrue(prepare(f"--game={source}", "--update=").startswith("progress 1 "))
            self.assertEqual(json.loads(marker.read_bytes())["image_sha1"], backend.TU1)
            # The helper must carry the real release hashes even when setup sees
            # a synthetic manifest. Reject the fixture before starting a game.
            start = subprocess.run([root / helper, "launch"], env=env, capture_output=True,
                                   encoding="utf-8", timeout=10)
            self.assertEqual(start.returncode, 1)
            self.assertIn("Unexpected disc/default.xex", start.stderr)
            installed = assets / "disc/default.xex"
            timestamp = installed.stat().st_mtime_ns
            self.assertEqual(prepare(), "progress 1 Already built")
            self.assertEqual(installed.stat().st_mtime_ns, timestamp)
            installed.write_bytes(b"damaged")
            self.assertIn("Preserving", prepare(code=1))
            self.assertEqual(installed.read_bytes(), b"damaged")


if __name__ == "__main__":
    unittest.main()
