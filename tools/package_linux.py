"""Package the native Linux host and compiler without a game module, disc, update or caches."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_windows import PAYLOAD, ROOT, TOOLS, notices
from title_files import TU1

NAME = "Bodycount-More-Bodies-Edition-Linux-x86_64"
BUILD = ROOT / "out/build/linux-native"
DEPS = ROOT.parent / "Crackdown/.deps/native-linux"
LIB = Path("/usr/lib/x86_64-linux-gnu")
CONFIG = ("graphics.toml", "audio.toml", "look.toml", "fps.toml", "speed.toml", "particles.toml",
          "ragdoll.toml", "mission_select.toml")
PROGRAMS = {"Bodycount", "lib/title-ffmpeg", "compiler/xex_recomp", "compiler/clang++", "compiler/ld.lld",
            f"{PAYLOAD}/apply-title-update"}
SCRIPTS = {"Bodycount.sh", "linux/recomplauncher.sh"}
SUMS = "support/SHA256SUMS"


def relocated(path, stage, rpath):
    # Only edit a private copy. DT_RPATH also covers indirect LLVM dependencies.
    target = stage / path.name
    shutil.copyfile(path, target)
    subprocess.run(["patchelf", "--force-rpath", "--set-rpath", rpath, target], check=True)
    return target


def libraries(stage):
    yield "compiler/clang++", relocated(Path("/usr/bin/clang++-22"), stage, "$ORIGIN/../lib")
    yield "compiler/ld.lld", relocated(Path("/usr/bin/ld.lld-22"), stage, "$ORIGIN/../lib")
    yield f"{PAYLOAD}/apply-title-update", relocated(BUILD / PAYLOAD / "apply-title-update", stage,
                                                   "$ORIGIN/../../lib")
    for name in ("libavcodec.so.62", "libavutil.so.60", "libdxcompiler.so", "libFAudio.so.0",
                 "libstb.so.0", "libSDL2-2.0.so.0"):
        yield "lib/" + name, BUILD / "lib" / name
    # The LLVM 22, PNG, crypto and atomic libraries from the Ubuntu 22.04 build environment.
    for name in ("libclang-cpp.so.22.1", "libLLVM.so.22.1", "libffi.so.8", "libedit.so.2", "libz3.so.4",
                 "libz.so.1", "libzstd.so.1", "libxml2.so.2", "libtinfo.so.6", "libbsd.so.0", "libicuuc.so.70",
                 "liblzma.so.5", "libmd.so.0", "libicudata.so.70", "libcrypto.so.3", "libpng16.so.16", "libatomic.so.1"):
        yield "lib/" + name, (LIB / name).resolve()


def licenses():
    for name, path in notices():
        if name.startswith(("XEXRecomp/", "Xenia/", "Title-FFmpeg/", "RexLiveless/", "imgui-src/", "sdl3-src/", "vulkan_headers-src/")):
            yield "licenses/" + name, path
    yield "licenses/tomlplusplus/LICENSE", ROOT.parent / "Crackdown/out/build/release/_deps/tomlplusplus-src/LICENSE"
    yield "licenses/SDL2/LICENSE.txt", Path("/usr/local/share/licenses/SDL2/LICENSE.txt")
    for name in ("LICENSE-LLVM.txt", "LICENSE-MS.txt"):
        yield "licenses/DXC/" + name, DEPS / "dxc-1.8.2505.1" / name
    for name in ("COPYING.LGPLv2.1", "LICENSE.md"):
        yield "licenses/FFmpeg/" + name, DEPS / "ffmpeg" / name
    for package in ("clang-22", "lld-22", "libclang-cpp22", "libllvm22", "libffi8", "libedit2", "libz3-4",
                    "zlib1g", "libzstd1", "libxml2", "libtinfo6", "libbsd0", "libicu70", "liblzma5", "libmd0",
                    "libssl3", "libpng16-16", "libatomic1", "libfaudio0", "libstb0"):
        yield f"licenses/native/{package}.copyright", (Path("/usr/share/doc") / package / "copyright").resolve()


def inputs(stage):
    yield "Bodycount", BUILD / "Bodycount"
    yield "Bodycount.sh", ROOT / "linux/Bodycount.sh"
    yield "README.md", ROOT / "docs/LINUX.md"
    yield "recomplauncher.json", ROOT / "linux/recomplauncher.json"
    yield "linux/Bodycount.png", ROOT / "out/launcher/Bodycount.png"
    for name in ("frontend.py", "setup.py", "build_guest.py", "recomplauncher.sh"):
        yield "linux/" + name, ROOT / "linux" / name
    yield "assets/SETUP.txt", (b"Place the Bodycount ISO and Title Update 1 ZIP or raw update here.\n"
                               b"Launch Bodycount.sh and choose Install to verify both files.\n"
                               b"When both pass, choose Install again to begin setup.\n"
                               b"Setup puts the game files in assets/installed and shaders in cache.\n"
                               b"Use Game files to choose sources elsewhere. See README.md for details.\n")
    yield "lib/title-ffmpeg", ROOT / "out/launcher/title-ffmpeg-linux"
    for name in ("setup_backend.py", "title_art.py", "files.sha256"):
        yield f"{PAYLOAD}/{name}", ROOT / "launcher" / name
    for name in TOOLS:
        yield f"{PAYLOAD}/tools/{name}", ROOT / "tools" / name
    yield "compiler/xex_recomp", BUILD / "compiler/xex_recomp"
    yield "compiler/include/exports.h", ROOT / "linux/guest/exports.h"
    for name in ("ppc_context.h", "ppc_ops.h", "ppc_vmx.h"):
        yield "compiler/include/cpu/" + name, ROOT / "sdk/runtime/cpu" / name
    for name in ("cmath", "csetjmp", "cstdint", "cstring", "limits", "type_traits"):
        base = "linux/guest" if name == "csetjmp" else "sdk/runtime/cpu"
        yield "compiler/include/freestanding/" + name, ROOT / base / "freestanding" / name
    yield "compiler/xdk/20764/layout.toml", ROOT / "sdk/xdk/20764/layout.toml"
    config = ROOT / "config"
    includes = re.search(r"^includes = (\[.*\])$", (config / "game.toml").read_text(), re.MULTILINE)
    if not includes or tuple(json.loads(includes[1])) != CONFIG:
        raise ValueError("Review the Linux compiler configuration before packaging.")
    for name in ("game.toml", *CONFIG):
        yield "compiler/config/" + name, config / name
    # Only host override addresses are needed. No translated code or guest stub table.
    overrides = (ROOT / "generated/game/overrides.txt").read_bytes()
    if not re.fullmatch(rb"(?:[0-9a-f]{8}\r?\n)+", overrides):
        raise ValueError("Unexpected host overrides.")
    yield "compiler/config/game.overrides", overrides
    yield from libraries(stage)
    yield from licenses()


def package(output):
    symbols = subprocess.check_output(["nm", "-D", "--defined-only", BUILD / "Bodycount"])
    if b" SDL_" in symbols:
        raise ValueError("Exported SDL3 functions conflict with FAudio's SDL2 runtime")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp, TemporaryDirectory(dir=output.parent) as staging:
        archive = Path(staging) / output.name
        hashes = {}
        seen = {SUMS.casefold()}
        with archive.open("wb") as file, gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0,
                                                       compresslevel=3) as gz, tarfile.open(mode="w", fileobj=gz) as tar:
            def add(name, data):
                entry = tarfile.TarInfo(f"{NAME}/{name}")
                entry.mode = 0o755 if name in PROGRAMS or name in SCRIPTS else 0o644
                entry.size = len(data)
                entry.mtime = 1609459200
                tar.addfile(entry, io.BytesIO(data))

            for name, source in inputs(Path(temp)):
                if name.startswith("assets/") and name != "assets/SETUP.txt":
                    raise ValueError(f"Game assets are local to each installation: {name}")
                if (name.casefold() in seen or "\\" in name or ":" in name or
                        any(part in ("", ".", "..") for part in name.split("/"))):
                    raise ValueError(f"Duplicate or invalid path {name}")
                seen.add(name.casefold())
                if isinstance(source, Path) and source.is_symlink():
                    raise ValueError(f"Refusing linked input {source}")
                data = source if isinstance(source, bytes) else source.read_bytes()
                if not data:
                    raise ValueError(f"Empty input {name}")
                if name in SCRIPTS:
                    data = data.replace(b"\r\n", b"\n")
                if name in PROGRAMS or name.startswith("lib/"):
                    if not data.startswith(b"\x7fELF\x02\x01") or data[18:20] != b"\x3e\0":
                        raise ValueError(f"Invalid x86-64 ELF file {name}")
                if name == "Bodycount" and (b"Bodycount.so\0" not in data or TU1.encode() not in data
                                             or b"--prepare-shaders\0" not in data):
                    raise ValueError("Rebuild the shipping Linux TU1 host before packaging.")
                if name in ("Bodycount", "linux/frontend.py", "linux/Bodycount.png"):
                    if any(token in data for token in (b"BODYCOUNT_LOOK_TRACE", b"BODYCOUNT_FPS_TRACE",
                            b"BODYCOUNT_VERIFY_SYNC", b"XEX_CAPTURE_DIR", b"draws.txt", str(ROOT).encode())):
                        raise ValueError(f"Non-shipping content in {name}")
                    avatar = ROOT / "assets/disc/avatar_64.png"
                    if avatar.is_file() and avatar.read_bytes() in data:
                        raise ValueError(f"Embedded disc artwork in {name}")
                hashes[name] = hashlib.sha256(data).hexdigest()
                add(name, data)
            manifest = "".join(f"{value}  {name}\n" for name, value in hashes.items()).encode()
            add(SUMS, manifest)
        hashes[SUMS] = hashlib.sha256(manifest).hexdigest()
        with tarfile.open(archive, "r|gz") as tar:
            for entry in tar:
                root, _, name = entry.name.partition("/")
                if (root != NAME or not entry.isfile() or
                        hashlib.sha256(tar.extractfile(entry).read()).hexdigest() != hashes.pop(name, None)):
                    raise ValueError(f"Archive verification failed at {entry.name}")
        if hashes:
            raise ValueError("Incomplete Linux archive")
        sha = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.replace(output)
        output.with_name(output.name + ".sha256").write_text(f"{sha}  {output.name}\n", "ascii")
        print(f"{output} ({len(seen)} files, {output.stat().st_size} bytes)\nSHA256 {sha}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "out/release" / (NAME + ".tar.gz"))
    package(parser.parse_args().output.absolute())
