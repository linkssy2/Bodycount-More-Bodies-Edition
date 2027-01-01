"""Assemble the Windows portable ZIP from allowlisted release files. Never package generated guest code."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
from check_updates import PACKAGE, release_info
from install_update import REQUIRED, owned

BUILD = ROOT / "out/build/shipping"
LAUNCHER = ROOT / "out/launcher"
NAME = PACKAGE.removesuffix(".zip")
PROGRAMS = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
REDIST = PROGRAMS / "Microsoft Visual Studio/2022/BuildTools/VC/Redist/MSVC/14.44.35112/x64/Microsoft.VC143.CRT"
CRT = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
PAYLOAD = "support/payload"
TOOLS = ("extract_xdvdfs.py", "title_files.py", "title_update/prepare.py", "mission/prepare.py",
         "menu/extract.py", "menu/lzss.py", "menu/pc.py", "menu/reticles.py", "fps/hud.py", "prompts/hud.py",
         "graphics/shader_inputs.py")


def python_files():
    base = LAUNCHER / "python"
    for name in ("LICENSE.txt", "python.exe", "python3.dll", "python312.dll", "python312._pth",
                 "vcruntime140.dll", "vcruntime140_1.dll"):
        yield name, base / name
    for name in ("_bz2.pyd", "_ctypes.pyd", "_hashlib.pyd", "_lzma.pyd", "_socket.pyd", "_ssl.pyd",
                 "libcrypto-3.dll", "libffi-8.dll", "libssl-3.dll", "zlib1.dll", "pyexpat.pyd", "select.pyd",
                 "unicodedata.pyd"):
        yield "DLLs/" + name, base / "DLLs" / name
    if (base / "python312._pth").read_text("ascii").splitlines() != ["DLLs", "Lib", "."]:
        raise ValueError("Expected the isolated staged Python runtime")
    for path in sorted((base / "Lib").rglob("*.py")):
        name = path.relative_to(base)
        # Keep the isolated setup interpreter. Omit developer tools, demos,
        # standalone servers and modules that require excluded extensions.
        if name.stem in {"antigravity", "this", "turtle", "cProfile", "doctest", "pdb", "pstats", "bdb",
                         "profile", "pyclbr", "pydoc", "trace", "tracemalloc", "timeit", "tabnanny",
                         "modulefinder", "idle", "cgi", "cgitb", "server", "socketserver", "smtplib",
                         "imaplib", "ftplib", "poplib", "nntplib", "telnetlib", "webbrowser", "compileall",
                         "aifc", "sunau", "sndhdr", "wave", "mailbox", "mailcap", "zipapp", "rlcompleter"}:
            continue
        if len(name.parts) == 2 or name.parts[1] in (
                "collections", "concurrent", "ctypes", "email", "encodings", "html", "http",
                "importlib", "json", "logging", "re", "tomllib", "urllib", "xml", "zipfile"):
            yield name.as_posix(), path


def notices():
    yield "Title-FFmpeg/build.sh", ROOT / "tools/build_title_ffmpeg.sh"
    yield "Title-FFmpeg/COPYING.LGPLv2.1", ROOT.parent / "Crackdown/.deps/native-linux/ffmpeg/COPYING.LGPLv2.1"
    yield "Title-FFmpeg/README.md", ROOT / "docs/TITLE-FFMPEG.md"
    yield "Xenia/LICENSE", ROOT / "tools/title_update/LICENSE.Xenia"
    for name in ("LICENSE", "THIRD_PARTY.txt"):
        yield "XEXRecomp/" + name, ROOT / "sdk" / name
    for name in ("assets/fonts/OFL.txt", "assets/gamerpics/README.md", "assets/keys/LICENSE.txt",
                 "third_party/stb/LICENSE.txt", "third_party/nlohmann/LICENSE.MIT"):
        yield "RexLiveless/" + name, ROOT / "third_party/rexliveless" / name
    for name in ("imgui-src/LICENSE.txt", "sdl3-src/LICENSE.txt", "vulkan_headers-src/LICENSE.md",
                 "vulkan_headers-src/LICENSES/Apache-2.0.txt", "vulkan_headers-src/LICENSES/MIT.txt"):
        yield name, ROOT.parent / "Crackdown/out/build/release/_deps" / name
    shared = ROOT.parent / "Condemned 2"
    yield "tomlplusplus/LICENSE", shared / ".deps/tomlplusplus/LICENSE"
    for name in ("LICENSE-LLVM.txt", "LICENSE-MIT.txt", "LICENSE-MS.txt"):
        yield "DXC/" + name, shared / ".deps/dxc-1.8.2505.1" / name
    for name in ("sdk_license.rtf", "sdk_third_party_notices.rtf"):
        yield "Windows-SDK/" + name, PROGRAMS / "Windows Kits/10/Licenses/10.0.26100.0" / name
    yield "FFmpeg-LICENSE.txt", BUILD / "FFmpeg-LICENSE.txt"


def inputs():
    import tomllib

    for name in ("Bodycount Launcher.exe", "bodycount.exe"):
        yield name, LAUNCHER / "portable" / name
    manifest = (ROOT / "recomplauncher.json").read_text("utf-8")
    manifest = manifest.replace("{install}/out/build/release/", "{install}/game/")
    manifest = manifest.replace("{install}/assets/", "{install}/assets/installed/")
    commands = json.loads(manifest)
    if "out/build" in manifest or any(commands[key]["program"] != ["bodycount.exe", "linux/recomplauncher.sh"] for key in ("start", "prepare")):
        raise ValueError("Unexpected RecompLauncher layout")
    yield "recomplauncher.json", manifest.encode()
    yield "assets/SETUP.txt", ROOT / "launcher/SETUP.txt"
    yield "support/Read me.md", ROOT / "docs/PORTABLE.md"
    release_info(ROOT / "launcher/release.json")  # Both fields must be configured or explicitly disabled.
    yield f"{PAYLOAD}/title-ffmpeg.exe", LAUNCHER / "title-ffmpeg.exe"
    for name in ("setup_backend.py", "title_art.py", "files.sha256", "check_updates.py", "portable_build.py",
                 "install_update.py", "release.json"):
        yield f"{PAYLOAD}/{name}", ROOT / "launcher" / name
    for name in TOOLS:
        yield f"{PAYLOAD}/tools/{name}", ROOT / "tools" / name
    for name, path in python_files():
        yield f"{PAYLOAD}/python/{name}", path
    yield f"{PAYLOAD}/apply-title-update.exe", ROOT / "out/update/apply-title-update.exe"
    for name, path in notices():
        yield "support/licenses/" + name, path
    for name in ("Bodycount.exe", "avcodec-62.dll", "avutil-60.dll", "swresample-6.dll",
                 "dxcompiler.dll", "dxil.dll"):
        yield "game/" + name, BUILD / name
    for name in (*CRT, "msvcp140_atomic_wait.dll"):
        yield "game/" + name, REDIST / name
    for name in CRT:
        yield "game/compiler/" + name, REDIST / name
    kit = BUILD / "compiler"
    for name in ("Bodycount.lib", "clang.exe", "lld-link.exe", "xex_recomp.exe", "LLVM-LICENSE.txt",
                 "xdk/20764/layout.toml", "include/cpu/ppc_context.h", "include/cpu/ppc_vmx.h",
                 "include/cpu/ppc_ops.h"):
        yield "game/compiler/" + name, kit / name
    for name in ("cmath", "csetjmp", "cstdint", "cstring", "limits", "type_traits"):
        yield "game/compiler/include/freestanding/" + name, kit / "include/freestanding" / name
    config = tomllib.loads((ROOT / "config/game.toml").read_text("utf-8"))
    for name in ("game.toml", *config["includes"], "game.overrides"):
        reference = ROOT / "config" / name
        if name == "game.overrides":
            reference = ROOT / "generated/game" / (name[5:] + ".txt")
        path = kit / "config" / name
        if path.read_bytes() != reference.read_bytes():
            raise ValueError(f"Rebuild the compiler kit before packaging {name}")
        yield "game/compiler/config/" + name, path


def package(target):
    cache = (BUILD / "CMakeCache.txt").read_text()
    if "BODYCOUNT_SHIPPING:BOOL=ON" not in cache or "CMAKE_BUILD_TYPE:STRING=Release" not in cache:
        raise ValueError("Configure a Release build with -DBODYCOUNT_SHIPPING=ON")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / target.name
        hashes = {}
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
            for name, source in inputs():
                if name.startswith("assets/") and name != "assets/SETUP.txt":
                    raise ValueError(f"Game assets are local to each installation: {name}")
                if name.casefold() in hashes or not owned(name):
                    raise ValueError(f"Duplicate or invalid package path {name}")
                data = source if isinstance(source, bytes) else source.read_bytes()
                if name == "game/Bodycount.exe" and "--prepare-shaders".encode("utf-16-le") not in data:
                    raise ValueError("Rebuild Bodycount with install-time shader preparation")
                if name in ("Bodycount Launcher.exe", "bodycount.exe", "game/Bodycount.exe"):
                    for forbidden in ("MoreBodies.Title", "BODYCOUNT_LOOK_TRACE", "BODYCOUNT_FPS_TRACE",
                                      "BODYCOUNT_VERIFY_SYNC", "XEX_CAPTURE_DIR", "draws.txt",
                                      str(ROOT), ROOT.as_posix()):
                        if any(forbidden.encode(codec) in data for codec in ("utf8", "utf-16-le")):
                            raise ValueError(f"Non-shipping content in {name}: {forbidden}")
                    avatar = ROOT / "assets/disc/avatar_64.png"
                    if avatar.is_file() and avatar.read_bytes() in data:
                        raise ValueError(f"Embedded disc artwork in {name}")
                if name.endswith((".exe", ".dll", ".pyd")) and data[:2] != b"MZ":
                    raise ValueError(f"Invalid binary {name}")
                hashes[name.casefold()] = hashlib.sha256(data).hexdigest() + "  " + name + "\n"
                archive.writestr(f"{NAME}/{name}", data)
            if any(name.casefold() not in hashes for name in REQUIRED):
                raise ValueError("Missing required standalone update files")
            archive.writestr(f"{NAME}/support/SHA256SUMS", "".join(hashes.values()))
        with zipfile.ZipFile(staged) as check:
            if check.testzip() or len(check.namelist()) != len(hashes) + 1:
                raise ValueError("Corrupt Windows archive")
        with staged.open("rb") as stream:
            sha = hashlib.file_digest(stream, "sha256").hexdigest()
        staged.replace(target)
        target.with_suffix(".zip.sha256").write_text(f"{sha}  {target.name}\n", "ascii")
        print(f"{target} ({len(hashes)+1} files, {target.stat().st_size} bytes)\nSHA256 {sha}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "out/release" / (NAME + ".zip"))
    parser.add_argument("--build-dir", type=Path, default=BUILD)
    args = parser.parse_args()
    BUILD = args.build_dir.resolve()
    package(args.output.resolve())

