"""Check or prepare a local Bodycount TU1 installation for the portable launchers."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
PORTABLE = HERE.name == "payload" and HERE.parent.name == "support"
ROOT = HERE.parents[1] if PORTABLE else HERE.parent
TOOLS = (HERE if PORTABLE else ROOT) / "tools"
# The embedded interpreter runs isolated and omits the script's directory.
sys.path[:0] = [str(HERE), str(TOOLS)]
import extract_xdvdfs as dvd
from title_files import TU1, digest
from title_update import prepare as tu

ASSETS = ROOT / "assets"
READY = ".bodycount-ready-v1.json"
PENDING = ROOT / "support/.prepare-required"
OVERLAYS = ROOT / "support/.bodycount-overlays-v1.json"
BUILD = ROOT / ("game" if PORTABLE else "out/build/release")
ISO = ROOT / "Bodycount (USA, Europe) (En,Fr,De,Es,It).iso"
RUNTIME = ("Bodycount.exe", "Bodycount.dll", "avcodec-62.dll", "avutil-60.dll",
           "swresample-6.dll", "dxcompiler.dll", "dxil.dll")
GUI = ("gui_composite_groups.xml", "menus/in_game/pc_menus.xml", "menus/front_end/front_end_menus.xml",
       "composite_groups/hud/hud_prompts.xml", "composite_groups/hud/pc_osb.xml",
       "composite_groups/hud/hud_lower_right.xml", "composite_groups/screens/front_end/pc_main.xml",
       *(f"composite_groups/hud/crosshairs/{name}Xhair.xml" for name in ("generic", "shotgun", "target")),
       *(f"localisation/database/xbox360/language/language_{lang}.lng"
         for lang in ("english", "french", "german", "italian", "spanish")),
       *(f"composite_groups/screens/front_end/multiplayer/pc_{mode}_lobby.xml"
         for mode in ("party", "private", "coop_public", "dm_public", "tdm_public")),
       *(f"composite_groups/screens/{page}/pc_{menu}.xml"
         for page in ("front_end", "in_game") for menu in ("audio", "controls", "video", "options")))


class WrongInput(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def manifest():
    # Immutable runtime files only. Skip dashboard artwork and console system updates.
    files = {"disc": {}, "update": {}, "pc": {}}
    for row in Path(__file__).with_name("files.sha256").read_text("utf-8").splitlines():
        sha, size, path = row.split(" ", 2)
        group, name = path.split("/", 1)
        dvd.destination(ASSETS, path)
        files[group][name] = (int(size), sha)
    if tuple(map(len, files.values())) != (478, 5, 3):
        raise ValueError("Incomplete Bodycount file list")
    return files


def local(path):
    if path.resolve() != path:
        raise ValueError(f"Refusing a redirected installation path {path}")
    return path


def checked(path, expected):
    size, sha = expected
    if not path.is_file():
        raise ValueError(f"Missing {path}")
    if path.stat().st_size != size or digest(path) != sha:
        raise ValueError(f"File does not match Bodycount TU1. Preserving {path}")


def missing(folder, files):
    return [name for name in files if not local(folder / name).is_file()]


def default_source(game):
    original = ISO if game else tu.ARCHIVE
    if not PORTABLE:
        return original
    expected = ASSETS / original.name
    if expected.is_file() or not ASSETS.is_dir():
        return expected
    if game:
        if (ASSETS / "default.xex").is_file():
            return ASSETS
        candidates = [p for p in ASSETS.iterdir()
                      if (p.is_file() and p.suffix.lower() == ".iso")
                      or (p.is_dir() and p.name.lower() not in ("update", "disc", "pc")
                          and (p / "default.xex").is_file())]
    else:
        if (ASSETS / tu.MEMBER).is_file():
            return ASSETS / tu.MEMBER
        candidates = [p for p in ASSETS.iterdir() if p.is_file()
                      and (p.suffix.lower() == ".zip" or p.stat().st_size == tu.PACKAGE_SIZE)]
    # Let the launcher ask for the specific file when more than one is present.
    return candidates[0] if len(candidates) == 1 else expected


def disc(source, files, prepare, progress):
    target = local(ASSETS / "disc")
    needed = missing(target, files)
    if prepare and needed:
        source = source or default_source(True)
    if source and not source.exists():
        raise WrongInput("game", "Choose the Bodycount ISO or extracted folder containing default.xex")
    if source and source.resolve() == target:
        source = None
    if needed and (not prepare or not source):
        raise ValueError(f"Missing disc/{needed[0]}. Choose a complete disc and prepare game files.")

    # Stage only missing files. Nothing enters the installed disc until every hash passes.
    stage = TemporaryDirectory(dir=ASSETS, prefix=".disc-") if needed else nullcontext()
    iso = source and not source.is_dir()
    total = sum(size for size, _ in files.values())
    done = 0
    with stage as tmp, source.open("rb") if iso else nullcontext() as image:
        if image:
            try:
                entries = dvd.inventory(image, source.stat().st_size)["entries"]
            except ValueError as error:
                raise WrongInput("game", f"Invalid Bodycount ISO. {error}") from error
            by_name = {item["path"].casefold(): item for item in entries if not item["directory"]}
        for name, expected in files.items():
            progress(5 + 75 * done // total, "Checking game files" if not needed else "Preparing game files")
            size, sha = expected
            if name not in needed:
                checked(target / name, expected)
            if source:
                if image:
                    entry = by_name.get(name.casefold())
                    if not entry or entry["size"] != size:
                        raise WrongInput("game", f"Wrong or incomplete Bodycount ISO. Check {name}")
                else:
                    path = dvd.destination(source, name)
                    if not path.is_file() or path.stat().st_size != size:
                        raise WrongInput("game", f"Wrong or incomplete disc folder. Check {name}")
                    entry = {"path": name, "offset": 0, "size": size}
                with nullcontext(image) if image else path.open("rb") as stream:
                    if name in needed:
                        actual = dvd.extract_file(stream, entry, Path(tmp) / name)
                    else:
                        stream.seek(entry["offset"])
                        h = hashlib.sha256()
                        remaining = size
                        while remaining:
                            data = stream.read(min(remaining, dvd.CHUNK))
                            if not data:
                                raise WrongInput("game", f"Truncated disc file {name}")
                            h.update(data)
                            remaining -= len(data)
                        actual = h.hexdigest()
                    if actual != sha:
                        raise WrongInput("game", f"Unsupported or damaged Bodycount disc file {name}")
            done += size
        progress(80, "Game files verified")
        for name in needed:
            dest = local(target / name)
            dest.parent.mkdir(exist_ok=True, parents=True)
            dvd.publish_noreplace(Path(tmp) / name, dest)


def run(*command, cwd=ROOT):
    result = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            encoding="utf-8", errors="replace")
    if result.returncode:
        print(result.stdout, flush=True)
        raise ValueError(f"{command[0]} failed with exit code {result.returncode}")


def prepare_pc(pc, files, progress, upgrading=False):
    # Portable setup keeps extracted inputs private. Only an upgrade may
    # replace files, and only if they still match our last generated output.
    stage = TemporaryDirectory(dir=ASSETS, prefix=".pc-") if PORTABLE else nullcontext(ROOT)
    with stage as temp:
        for tool in ("mission/prepare.py", "menu/extract.py", "menu/pc.py"):
            progress(88, "Preparing PC menus and mission data")
            run(sys.executable, "-I", "-B", "-X", "utf8", TOOLS / tool, cwd=temp)
        if not PORTABLE:
            return
        output = Path(temp) / "pc"
        for name, expected in files.items():
            checked(output / name, expected)
        previous = json.loads(OVERLAYS.read_bytes()) if upgrading and local(OVERLAYS).is_file() else {}
        if not isinstance(previous, dict):
            raise ValueError(f"Invalid PC file record. Check {OVERLAYS}")
        generated = {}
        pending = []
        for name in (*files, *(f"gui/{name}" for name in GUI)):
            source, dest = output / name, local(pc / name)
            if not source.stat().st_size:
                raise ValueError(f"Empty generated PC file {name}")
            generated[name] = digest(source)
            current = digest(dest) if dest.exists() else None
            if current == generated[name]:
                continue
            if current is not None and current != previous.get(name):
                raise ValueError(f"Local changes at {dest}. Move the file aside before running Prepare game.")
            pending.append((source, dest, current))
        progress(89, "Installing PC menus and mission data")
        for source, dest, current in pending:
            local(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if current is None:
                dvd.publish_noreplace(source, dest)
            elif digest(dest) == current:
                source.replace(dest)
            else:
                raise ValueError(f"File changed during setup. Preserving {dest}")
        return generated


def prepare_assets(args, progress, upgrading=False):
    prepare = args.action == "prepare"
    files = manifest()
    update = local(ASSETS / "update")
    need_update = missing(update, files["update"])
    package = args.update
    if prepare and any(name != "default.xex" for name in need_update):
        package = package or default_source(False)
    if package and not package.is_file():
        raise WrongInput("update", "Choose the Bodycount TU1 ZIP or raw update for media 41DAC51E")
    progress(2, "Checking title update 1")
    try:
        data = tu.read_package(package) if package else None
    except (ValueError, BadZipFile, RuntimeError) as error:
        raise WrongInput("update", str(error)) from error
    if prepare:
        local(ASSETS).mkdir(exist_ok=True)
    disc(args.game, files["disc"], prepare, progress)
    progress(82, "Checking the updated game image")
    if prepare and need_update:
        if data:
            tu.extract(data, update)
        if "default.xex" in need_update:
            checked(update / "default.xexp", files["update"]["default.xexp"])
            helper = HERE / ("apply-title-update.exe" if os.name == "nt" else "apply-title-update") if PORTABLE else tu.EXE
            if not helper.is_file():
                if PORTABLE:
                    raise ValueError(f"Missing {helper.name}. Restore the launcher support files.")
                run(TOOLS / "title_update/build.cmd")
            # Keep non-ASCII installation paths out of the patcher's narrow argv.
            run(helper, "assets/disc/default.xex", "assets/update/default.xexp", "assets/update/default.xex")
    for name, expected in files["update"].items():
        checked(update / name, expected)

    progress(86, "Checking PC menus and mission data")
    pc = local(ASSETS / "pc")
    missing_pc = missing(pc, files["pc"])
    generated = None
    if prepare and (upgrading or missing_pc or missing(pc / "gui", GUI)
                    or PORTABLE and not local(OVERLAYS).is_file()):
        generated = prepare_pc(pc, files["pc"], progress, upgrading)
    for name, expected in files["pc"].items():
        checked(pc / name, expected)
    for name in GUI:
        path = local(pc / "gui" / name)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing PC menu {name}")

    return generated


def prepare_files(args, progress, upgrading=False):
    generated = prepare_assets(args, progress, upgrading)
    prepare = args.action == "prepare"
    if PORTABLE:
        if not (HERE / "portable_build.py").is_file():
            raise ValueError("Missing portable_build.py. Restore the launcher support files.")
        from portable_build import ensure_game
        ensure_game(ROOT, progress, prepare)
    elif prepare and missing(BUILD, RUNTIME):
        progress(92, "Building the Windows release")
        run(ROOT / "build.cmd")
    progress(96, "Checking the Windows release")
    remedy = "Restore the game files and run Prepare." if PORTABLE else "Run build.cmd."
    for name in RUNTIME:
        with local(BUILD / name).open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise ValueError(f"Invalid {name}. {remedy}")
    if (TU1.encode() not in (BUILD / "Bodycount.exe").read_bytes()
            or b"Bodycount.exe\0" not in (BUILD / "Bodycount.dll").read_bytes()):
        raise ValueError(f"Bodycount.exe and Bodycount.dll must match TU1. {remedy}")
    return generated


def warm_shaders(progress):
    # The host takes this path before loading the guest, profile, window or audio.
    if not local(BUILD / "cache/pipelines.bin").is_file():
        progress(97, "Shaders will be compiled on this PC during play")
        return
    for name in ("shaders.bin", "pipelines.bin", "shaders_dxbc.bin", "shaders_spirv.bin"):
        local(BUILD / "cache" / name)
    progress(98, "Preparing previously cached Direct3D 12 pipelines")
    result = subprocess.run([BUILD / "Bodycount.exe", "--prepare-shaders"], cwd=BUILD,
                            stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode == 2:
        progress(98, "Shaders ready. Remaining pipelines will be built on demand")
    elif result.returncode:
        raise ValueError(f"Shader preparation failed ({result.returncode}). See game/logs/shader-preparation.log.")


def setup(args, progress):
    upgrading = PORTABLE and local(PENDING).exists()
    if args.action != "prepare":
        if upgrading:
            raise ValueError("Bodycount was updated. Choose Prepare game before verifying or playing.")
        prepare_files(args, progress)
        progress(100, "Bodycount TU1 ready")
        return
    # RecompLauncher looks for this file even after a cancelled setup. Invalidate
    # it before writing game data and publish it atomically after all checks.
    marker = local(ASSETS / READY)
    previous = marker.read_bytes() if marker.is_file() else None
    marker.unlink(missing_ok=True)
    generated = prepare_files(args, progress, upgrading)
    if PORTABLE:
        warm_shaders(progress)
    ready = json.dumps({"format": 1, "title": "434D0839", "image_sha1": TU1,
                        "exe": digest(BUILD / "Bodycount.exe"),
                        "dll": digest(BUILD / "Bodycount.dll")}, sort_keys=True).encode()
    progress(99, "Finalizing Bodycount")
    with TemporaryDirectory(dir=ASSETS, prefix=".ready-") as temp:
        if generated is not None:
            record = Path(temp) / OVERLAYS.name
            record.write_text(json.dumps(generated, sort_keys=True), encoding="utf-8")
            record.replace(local(OVERLAYS))
        staged = Path(temp) / READY
        staged.write_bytes(ready)
        staged.replace(marker)
    if upgrading:
        try:
            PENDING.unlink()
        except OSError:
            marker.unlink(missing_ok=True)
            raise
    progress(100, "Already built" if previous == ready else "Bodycount TU1 ready")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "prepare"))
    parser.add_argument("--game", type=lambda path: Path(path) if path else None)
    parser.add_argument("--update", type=lambda path: Path(path) if path else None)
    parser.add_argument("--cancel-file", type=Path)
    args = parser.parse_args()
    managed = os.environ.get("RECOMPLAUNCHER") == "1"
    last = None

    def progress(percent, message):
        nonlocal last
        if percent < 100 and args.cancel_file and args.cancel_file.exists():
            raise InterruptedError
        if last != (percent, message):
            prefix = f"progress {percent / 100:g}" if managed else f"PROGRESS {percent}"
            print(f"{prefix} {message}", flush=True)
            last = percent, message

    try:
        progress(0, "Checking installation")
        if PORTABLE:
            from install_update import exclusive
            with exclusive(ROOT):
                setup(args, progress)
        else:
            setup(args, progress)
    except InterruptedError:
        print("Cancelled.")
        return 2
    except WrongInput as error:
        prefix = f"wrong-input {error.field} " if managed else ""
        print(prefix + str(error))
        return 1
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, BadZipFile) as error:
        print(str(error))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
