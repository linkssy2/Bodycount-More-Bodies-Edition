"""Audit release packages without executing any shipped code. AppImages need unsquashfs."""
import argparse
import hashlib
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path, PurePosixPath
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "out/release"
BASE = "Bodycount-More-Bodies-Edition-"
SUMS = "support/SHA256SUMS"
LINUX = {"Bodycount", "Bodycount.sh", "lib/title-ffmpeg", "compiler/xex_recomp", "compiler/clang++",
         "compiler/ld.lld", "linux/recomplauncher.sh", "support/payload/apply-title-update"}
WINDOWS = {"game/Bodycount.exe", "Bodycount Launcher.exe", "bodycount.exe", "support/payload/title-ffmpeg.exe"}
BLOCK = {"cache", "captures", "logs", "hdd", "saves", "diagnostics", "__pycache__", ".git", "evidence",
         "settings.toml", "launcher.json", "preferences.ini", "bodycount.so", "bodycount.dll", "game.stubs"}
EXTENSIONS = {".xex", ".iso", ".bik", ".mp4", ".wmv", ".nfs", ".bin", ".zip", ".pdb", ".dbg", ".dmp",
              ".log", ".obj", ".pyc", ".spv", ".dxbc", ".dxil", ".trace", ".cache", ".stfs", ".sav"}


def digest(path):
    with path.open("rb") as stream:
        value = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
        return value.hexdigest()


def appimage_entries(path):
    # Use the pinned runtime identity from the builder, never run an image to find its offset.
    sys.path.insert(0, str(ROOT / "tools"))
    from package_linux import RUNTIME

    size = 944632
    with path.open("rb") as stream:
        if hashlib.sha256(stream.read(size)).hexdigest() != RUNTIME or stream.read(4) != b"hsqs":
            raise ValueError("Unexpected AppImage runtime or filesystem")
    with TemporaryDirectory() as temp:
        directory = Path(temp) / "payload"
        subprocess.run(["unsquashfs", "-no-progress", "-processors", "3", "-offset", str(size),
                        "-dest", directory, path.resolve()], check=True)
        for item in directory.rglob("*"):
            if item.is_symlink() or not (item.is_dir() or item.is_file()):
                raise ValueError(f"Invalid AppImage file {item}")
            if item.is_file():
                name = item.relative_to(directory).as_posix()
                mode = item.stat().st_mode & 0o7777
                if mode not in (0o644, 0o755):
                    raise ValueError(f"Invalid permissions on {name}")
                yield f"{path.stem}/{name}", item.read_bytes(), mode == 0o755


def entries(path):
    if path.suffix == ".AppImage":
        yield from appimage_entries(path)
        return
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if info.is_dir() or (info.external_attr >> 28) == 10:
                    raise ValueError(info.filename)
                yield info.filename, archive.read(info), False
    else:
        with tarfile.open(path, "r|gz") as archive:
            for info in archive:
                if not info.isfile():
                    raise ValueError(info.name)
                yield info.name, archive.extractfile(info).read(), bool(info.mode & 0o111)


def verify(path, private):
    windows = path.suffix == ".zip"
    programs = WINDOWS if windows else LINUX
    folder = path.name.removesuffix(".zip" if windows else ".tar.gz")
    image = path.suffix == ".AppImage"
    if image:
        folder = path.stem
        programs = LINUX | {"AppRun"}
    sidecar = path.with_name(path.name + ".sha256")
    if sidecar.read_text("ascii").strip() != f"{digest(path)}  {path.name}":
        raise ValueError(f"Invalid archive checksum for {path}")
    artwork = ROOT / "assets/disc/avatar_64.png"
    markers = [s.encode(enc) for enc in ("utf-8", "utf-16-le")
               for s in ("MoreBodies.Title", "BODYCOUNT_LOOK_TRACE", "BODYCOUNT_FPS_TRACE", "BODYCOUNT_VERIFY_SYNC",
                         "XEX_CAPTURE_DIR", "draws.txt", str(ROOT), ROOT.as_posix(), "/mnt/" + ROOT.drive[:1].lower() + "/" + ROOT.parent.name + "/")]
    if artwork.is_file():
        markers.append(artwork.read_bytes())
    payload = {f"support/payload/{name}": ROOT / "launcher" / name
               for name in ("release.json", "check_updates.py", "setup_backend.py")}
    payload["support/payload/tools/menu/extract.py"] = ROOT / "tools/menu/extract.py"
    seen, records, manifest = set(), [], None
    for full, data, executable in entries(path):
        parent, _, name = full.partition("/")
        lower = name.casefold()
        posix = PurePosixPath(lower)
        if (parent != folder or not name or lower in seen or "\\" in name or ":" in name
                or any(part in ("", ".", "..") or part in BLOCK for part in lower.split("/"))
                or posix.suffix in EXTENSIONS or (lower.startswith("assets/") and name != "assets/SETUP.txt")
                or (not windows and executable != (name in programs))):
            raise ValueError(f"Unexpected release entry {full}")
        seen.add(lower)
        sha = hashlib.sha256(data).hexdigest()
        if sha in private or (name in programs and any(marker in data for marker in markers)):
            raise ValueError(f"Local data, game media or diagnostics detected in {name}")
        if name in payload and data != payload[name].read_bytes():
            raise ValueError(f"Stale launcher payload {name} in {path}")
        if name == "recomplauncher.json":
            profile = json.loads(data)
            if ("repo" in profile or profile["start"].get("opens") != "game" or len(profile["saves"]) != 4
                    or not profile["settings"] or not profile["inputs"]):
                raise ValueError(f"Incomplete RecompLauncher support in {path}")
            if image and any(path.name not in profile[key]["program"] for key in ("start", "prepare")):
                raise ValueError("AppImage name differs from the launcher profile")
        if name == SUMS:
            manifest = data
        else:
            records.append(f"{sha}  {name}\n")
    required = programs | set(payload) | {"recomplauncher.json", "assets/SETUP.txt", "support/payload/title_art.py"}
    if image:
        required.update({"bodycount.desktop", "bodycount.png", ".DirIcon", "licenses/AppImage.txt"})
        # SquashFS walks directories in a different order from the builder.
        records.sort()
        if manifest:
            manifest = b"".join(sorted(manifest.splitlines(keepends=True)))
    if not all(name.casefold() in seen for name in required) or manifest != "".join(records).encode():
        raise ValueError(f"Missing files or checksum mismatch in {path}")
    print(f"{path.name} passed. {len(seen)} entries, manifest and SHA-256 verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", type=Path, default=RELEASE)
    args = parser.parse_args()
    private = {row.split()[0] for row in (ROOT / "launcher/files.sha256").read_text().splitlines()}
    for source in [*(ROOT / "assets/pc").rglob("*"), ROOT / "out/launcher/title.png", ROOT / "out/launcher/title.mp4"]:
        if source.is_file():
            private.add(digest(source))
    print(f"Checking against {len(private)} private file hashes.")
    for suffix in ("Windows.zip", "Linux-x86_64.AppImage"):
        verify(args.release_dir / (BASE + suffix), private)
