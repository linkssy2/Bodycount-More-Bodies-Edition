"""Check or prepare a local Bodycount TU1 installation for the portable launchers."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile
from zlib import error as ZlibError

HERE = Path(__file__).resolve().parent
PORTABLE = HERE.name == "payload" and HERE.parent.name == "support"
ROOT = HERE.parents[1] if PORTABLE else HERE.parent
if PORTABLE and sys.platform == "linux" and os.environ.get("BODYCOUNT_DATA"):
    ROOT = Path(os.environ["BODYCOUNT_DATA"]).resolve()
TOOLS = (HERE if PORTABLE else ROOT) / "tools"
# The embedded interpreter runs isolated and omits the script's directory.
sys.path[:0] = [str(HERE), str(TOOLS)]
import extract_xdvdfs as dvd
from title_files import TU1, digest
from title_update import prepare as tu

SOURCES = ROOT / "assets"
ASSETS = SOURCES / "installed" if PORTABLE else SOURCES
READY = ".bodycount-ready-v1.json"
PENDING = ROOT / "support/.prepare-required"
OVERLAYS = ROOT / "support/.bodycount-overlays-v1.json"
# Older generators wrote these same filenames before viewport fitting and reticle position.
HUD_011 = "24c43f3578df79331eea70dfb660511b09d3893d9eb25b75ab8bf1e62614999d"
CONTROLS_014 = "c02c84f39812018a91166d5eda687689a8bf4d3800277c53fb76f94814e80158"
BUILD = ROOT / ("game" if PORTABLE else "out/build/release")
ISO = ROOT / "Bodycount (USA, Europe) (En,Fr,De,Es,It).iso"
RUNTIME = ("Bodycount.exe", "Bodycount.dll", "avcodec-62.dll", "avutil-60.dll",
           "swresample-6.dll", "dxcompiler.dll", "dxil.dll")
GUI = ("gui_composite_groups.xml", "menus/in_game/pc_menus.xml", "menus/front_end/front_end_menus.xml",
       "composite_groups/hud/hud_prompts.xml", "composite_groups/hud/pc_osb.xml",
       "composite_groups/hud/hud_lower_right.xml", "composite_groups/hud/hud_hit_indicators.xml",
       "composite_groups/screens/front_end/pc_main.xml",
       "composite_groups/screens/in_game/combat_console/combat_console.xml",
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


def migrate_installed():
    """Under the setup lock, move only recognized legacy data. A retry can resume each rename."""
    if not PORTABLE or not local(SOURCES).is_dir():
        return
    layout = {"disc": ("default.xex",), "update": ("default.xexp", "default.xex"),
              "pc": ("platform/config_platform.dat", "mission/x360_000.040")}
    if not any((SOURCES / group).is_dir() for group in layout):
        return
    files = manifest()
    moves = []
    for group, probes in layout.items():
        old = local(SOURCES / group)
        if not old.is_dir():
            continue
        probe = next((name for name in probes if local(old / name).is_file()), None)
        if probe is None:
            continue
        checked(old / probe, files[group][probe])
        moves.append(group)
    if not moves:
        return
    if local(SOURCES / READY).is_file():
        moves.insert(0, READY)
    for name in moves:
        if local(ASSETS / name).exists():
            raise ValueError(f"Found both copies of {name}. Preserve one outside assets before preparing.")
    local(ASSETS).mkdir(exist_ok=True)
    for name in moves:
        (SOURCES / name).rename(ASSETS / name)


def source_candidates(game):
    if not local(SOURCES).is_dir():
        return []
    if game:
        candidates = [SOURCES] if (SOURCES / "default.xex").is_file() else []
        candidates += [p for p in SOURCES.iterdir()
                       if (p.is_file() and p.suffix.lower() == ".iso")
                       or (p.is_dir() and p.name.lower() not in ("installed", "update", "disc", "pc")
                           and (p / "default.xex").is_file())]
    else:
        candidates = [p for p in SOURCES.iterdir()
                      if p.is_file() and (p.suffix.lower() == ".zip" or p.stat().st_size == tu.PACKAGE_SIZE)]
        if (SOURCES / tu.MEMBER).is_file():
            candidates.append(SOURCES / tu.MEMBER)
    return candidates


def detect_source(game, candidates, progress=None):
    label = "Disc" if game else "TU1"
    if not candidates:
        return None, "Add an ISO to assets" if game else "Add TU1 to assets"
    files = manifest()["disc"] if game else None
    match = None
    for path in candidates:
        try:
            local(path)
            if game:
                disc(path, files, False, progress or (lambda *_: None), probe=True)
            else:
                tu.read_package(path)
        except (OSError, ValueError, BadZipFile, RuntimeError, EOFError, struct.error, ZlibError):
            continue
        if match is not None:
            return None, "Choose one of the matching discs" if game else "Choose one of the matching updates"
        match = path
    return match, label + (" verified" if match else " verification failed")


def detect_sources(game_path=None, update_path=None, progress=None):
    """Read-only launcher check. Installation rechecks the sources when copying them."""
    game = detect_source(True, [game_path] if game_path else source_candidates(True), progress)
    if progress:
        progress(85, "Checking Title Update 1")
    update = detect_source(False, [update_path] if update_path else source_candidates(False))
    return {"game": game, "update": update}


def default_source(game):
    original = ISO if game else tu.ARCHIVE
    if not PORTABLE:
        return original
    candidates = source_candidates(game)
    if len(candidates) <= 1:
        return candidates[0] if candidates else SOURCES / original.name
    source, message = detect_source(game, candidates)
    if not source:
        raise WrongInput("game" if game else "update", message)
    return source


def disc(source, files, prepare, progress, *, probe=False):
    target = local(ASSETS / "disc")
    if PORTABLE and source == SOURCES / "disc" and not source.exists() and target.is_dir():
        source = target
    needed = [] if probe else missing(target, files)
    if prepare and needed:
        source = source or default_source(True)
    if source and not source.exists():
        raise WrongInput("game", "Choose the Bodycount ISO or extracted folder containing default.xex")
    if not probe and source and source.resolve() == target:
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
            if not probe and name not in needed:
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


def overlay_record():
    record = json.loads(OVERLAYS.read_bytes()) if local(OVERLAYS).is_file() else {}
    if not isinstance(record, dict):
        raise ValueError(f"Invalid PC file record. Check {OVERLAYS}")
    return record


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
        previous = overlay_record() if upgrading else {}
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
    except (ValueError, BadZipFile, RuntimeError, EOFError, ZlibError) as error:
        raise WrongInput("update", str(error)) from error
    if prepare:
        local(ASSETS).mkdir(parents=True, exist_ok=True)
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
            run(helper, "disc/default.xex", "update/default.xexp", "update/default.xex", cwd=ASSETS)
    for name, expected in files["update"].items():
        checked(update / name, expected)

    progress(86, "Checking PC menus and mission data")
    pc = local(ASSETS / "pc")
    missing_pc = missing(pc, files["pc"])
    # Manual ZIP upgrades have no pending flag. Check the last generated hash
    # so retries work and prepare_pc still protects any local edits.
    if PORTABLE and not upgrading:
        previous = overlay_record()
        upgrading = (previous.get("gui/composite_groups/hud/hud_hit_indicators.xml") == HUD_011 or
                     previous.get("gui/composite_groups/screens/front_end/pc_controls.xml") == CONTROLS_014)
        if upgrading and not prepare:
            raise ValueError("Choose Prepare game to refresh the PC menus and HUD.")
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


def prepare_shader_inputs():
    """Build the TU1 shader library from the same verified local sources as the game."""
    from graphics.shader_inputs import shader_inputs
    expected = "f3512af0ba3a88c1ce9f9b0df10455fb59029ed5ce5026338c0269ebd661414b"
    path = local(ASSETS / "pc/shader-inputs.dat")
    if path.is_file() and digest(path) == expected:
        return
    with TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        with staged.open("wb") as stream:
            for stage, code in shader_inputs(ASSETS):
                stream.write(struct.pack("<II", stage, len(code)))
                stream.write(code)
        if digest(staged) != expected:
            raise ValueError("Shader library does not match the supported disc and Title Update 1.")
        staged.replace(path)


def warm_shaders(progress):
    progress(97, "Reading shaders from the verified game files")
    prepare_shader_inputs()
    shaders = [local(BUILD / "cache" / name) for name in
               ("shaders.bin", "shaders_dxbc.bin", "shaders_spirv.bin")]
    pipelines = local(BUILD / "cache/pipelines.bin")
    local(BUILD / "logs/shader-preparation.log")
    progress(98, "Preparing Direct3D 12, Direct3D 11 and Vulkan shaders and Direct3D 12 pipelines")
    # Run before loading the guest, profile, window or audio. The host merges existing caches.
    result = subprocess.run([BUILD / "Bodycount.exe", "--prepare-shaders"], cwd=BUILD,
                            stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode not in (0, 2):
        raise ValueError(f"Shader preparation failed ({result.returncode}). See game/logs/shader-preparation.log.")
    if result.returncode == 2:
        progress(98, "Shaders ready. This device will build remaining Direct3D 12 pipelines during play")
    else:
        shaders.append(pipelines)
    for path in shaders:
        if not path.is_file() or path.stat().st_size <= 8:
            raise ValueError(f"Preparation produced no {path.name}. Check that the installation is writable.")


def setup(args, progress):
    upgrading = PORTABLE and local(PENDING).exists()
    if args.action != "prepare":
        if upgrading:
            raise ValueError("Bodycount was updated. Choose Prepare game before verifying or playing.")
        if PORTABLE and not (ASSETS / "disc/default.xex").is_file() and (SOURCES / "disc/default.xex").is_file():
            raise ValueError("Choose Prepare game to move the existing installation into assets/installed.")
        prepare_files(args, progress)
        progress(100, "Bodycount TU1 ready")
        return
    # RecompLauncher looks for this file even after a cancelled setup. Invalidate
    # it before writing game data and publish it atomically after all checks.
    migrate_installed()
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
    parser.add_argument("action", choices=("verify", "prepare", "detect"))
    parser.add_argument("--game", type=lambda path: Path(path) if path else None)
    parser.add_argument("--update", type=lambda path: Path(path) if path else None)
    parser.add_argument("--cancel-file", type=Path)
    args = parser.parse_args()
    managed = args.action != "detect" and os.environ.get("RECOMPLAUNCHER") == "1"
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
        if args.action == "detect":
            # Windows paths cannot contain tabs or line breaks. No installation lock or writes.
            for role, (path, message) in detect_sources(args.game, args.update, progress).items():
                print(f"{role}\t{path or ''}\t{message}")
            return 0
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
