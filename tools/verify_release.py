"""Audit the final Windows and Linux downloads without launching or extracting them."""
import hashlib
from pathlib import Path, PurePosixPath
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "out/release"
BASE = "Bodycount-More-Bodies-Edition-"
SUMS = "support/SHA256SUMS"
LINUX = {"Bodycount", "Bodycount.sh", "lib/title-ffmpeg", "compiler/xex_recomp", "compiler/clang++",
         "compiler/ld.lld", "linux/recomplauncher.sh", "support/payload/apply-title-update"}
WINDOWS = {"game/Bodycount.exe", "Bodycount Launcher.exe", "Bodycount Setup.exe", "support/payload/title-ffmpeg.exe"}
BLOCK = {"cache", "captures", "logs", "hdd", "saves", "diagnostics", "__pycache__", ".git", "evidence",
         "settings.toml", "launcher.json", "preferences.ini", "bodycount.so", "bodycount.dll", "game.stubs"}
EXTENSIONS = {".xex", ".iso", ".bik", ".mp4", ".wmv", ".nfs", ".bin", ".zip", ".pdb", ".dbg", ".dmp",
              ".log", ".obj", ".pyc", ".spv", ".dxbc", ".dxil", ".trace", ".cache", ".stfs", ".sav"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def entries(path):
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
    sidecar = path.with_name(path.name + ".sha256")
    if sidecar.read_text("ascii").strip() != f"{digest(path)}  {path.name}":
        raise ValueError(f"Invalid archive checksum for {path}")
    artwork = ROOT / "assets/disc/avatar_64.png"
    markers = [s.encode(enc) for enc in ("utf-8", "utf-16-le")
               for s in ("MoreBodies.Title", "BODYCOUNT_LOOK_TRACE", "BODYCOUNT_FPS_TRACE", "BODYCOUNT_VERIFY_SYNC",
                         "XEX_CAPTURE_DIR", "draws.txt", str(ROOT), ROOT.as_posix(), "/mnt/" + ROOT.drive[:1].lower() + "/" + ROOT.parent.name + "/")]
    if artwork.is_file():
        markers.append(artwork.read_bytes())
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
        if name == SUMS:
            manifest = data
        else:
            records.append(f"{sha}  {name}\n")
    required = programs | {"recomplauncher.json", "assets/SETUP.txt", "support/payload/title_art.py"}
    if not all(name.casefold() in seen for name in required) or manifest != "".join(records).encode():
        raise ValueError(f"Missing files or checksum mismatch in {path}")
    print(f"{path.name} passed. {len(seen)} entries, manifest and SHA-256 verified.")


if __name__ == "__main__":
    private = {row.split()[0] for row in (ROOT / "launcher/files.sha256").read_text().splitlines()}
    for source in [*(ROOT / "assets/pc").rglob("*"), ROOT / "out/launcher/title.png", ROOT / "out/launcher/title.mp4"]:
        if source.is_file():
            private.add(digest(source))
    print(f"Checking against {len(private)} private file hashes.")
    for suffix in ("Windows.zip", "Linux-x86_64.tar.gz"):
        verify(RELEASE / (BASE + suffix), private)
