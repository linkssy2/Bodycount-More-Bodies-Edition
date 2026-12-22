"""Compile this installation's verified TU1 image using only the portable toolchain."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from title_files import TU1, digest


def ensure_game(root, progress, prepare):
    game = root / "game"
    kit = game / "compiler"
    state = kit / "work/Bodycount"
    host = game / "Bodycount.exe"
    module = game / "Bodycount.dll"
    image = root / "assets/installed/update/default.xex"
    record = state / "build.json"
    stamp = state / "built.txt"
    log = game / "logs/compile.log"
    for path in (kit, host, module, record, stamp, log, image):
        if path.resolve() != path:
            raise ValueError(f"Refusing a redirected game path at {path}")
    if hashlib.sha1(image.read_bytes()).hexdigest() != TU1:
        raise ValueError("Expected the verified Bodycount Title Update 1 image.")
    # Changes to the host, generator, overrides, headers or compiler invalidate the module.
    recipe = hashlib.sha256(Path(__file__).read_bytes())
    files = [host, kit / "Bodycount.lib", kit / "xex_recomp.exe", kit / "clang.exe", kit / "lld-link.exe"]
    for name in ("config", "include", "xdk"):
        files.extend(sorted(p for p in (kit / name).rglob("*") if p.is_file()))
    for path in files:
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Restore {path.name} from the Windows ZIP and try again.")
        recipe.update(path.relative_to(game).as_posix().encode() + b"\0" + bytes.fromhex(digest(path)))
    info = host.stat()
    # Same Windows FILETIME and image stamp as the SDK's StampFor.
    expected = f"{info.st_size} {info.st_mtime_ns // 100 + 116444736000000000} {TU1}"
    if module.is_file() and record.is_file() and stamp.is_file():
        try:
            previous = json.loads(record.read_bytes())
            if (isinstance(previous, dict) and previous.get("recipe") == recipe.hexdigest()
                    and previous.get("module") == digest(module)
                    and stamp.read_text("ascii").strip() == expected):
                progress(95, "Reusing verified game code")
                return
        except (ValueError, UnicodeError):
            pass
    if not prepare:
        raise ValueError("Game code is missing or outdated. Choose Prepare game.")
    state.mkdir(parents=True, exist_ok=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=game, prefix=".compile-") as temp, log.open("wb") as output:
        work = Path(temp)

        def run(label, args):
            result = subprocess.run(args, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            output.write(f"{label} exited {result.returncode}\n".encode() + result.stdout)
            output.flush()
            if result.returncode:
                raise ValueError(f"{label} failed ({result.returncode}). See game/logs/compile.log.")

        progress(91, "Translating Bodycount Title Update 1")
        run("XEXRecomp", [kit / "xex_recomp.exe", kit / "config/game.toml", image, work, "--xdk", kit / "xdk"])
        if (TU1 not in (work / "image_sha1.cpp").read_text("utf-8")
                or b"PPCEntryPoint = 0x82304E28u;" not in (work / "ppc_func_mapping.cpp").read_bytes()):
            raise ValueError("Unexpected game code. Check the Windows release and update.")
        include = kit / "include"
        cc = [kit / "clang.exe", "-target", "x86_64-pc-windows-msvc", "-fms-compatibility-version=19.40",
              "-std=c++20", "-O2", "-march=x86-64-v2", "-ffp-contract=off", "-fno-math-errno",
              "-mno-stack-arg-probe", "-fno-strict-aliasing", "-DNDEBUG", "-DPPC_GAME_CODE",
              "-nostdinc", "-nostdinc++", "-w", "-mllvm", "-inline-threshold=500",
              "-isystem", include / "freestanding", "-I", include]
        (work / "build.h").write_text('#include "ppc_recomp_shared.h"\n', encoding="ascii")
        run("Compiler setup", [*cc, "-x", "c++-header", "build.h", "-o", "build.pch"])
        units = ["ppc_func_mapping", *(f"ppc_recomp.{n}" for n in range(128))]

        def compile_unit(name):
            run(name, [*cc, "-include-pch", "build.pch", "-c", name + ".cpp", "-o", name + ".obj"])

        pool = ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1))
        try:
            jobs = [pool.submit(compile_unit, name) for name in units]
            for n, task in enumerate(as_completed(jobs), 1):
                task.result()
                progress(92 + 3 * n // len(units), f"Building game code ({n}/{len(units)})")
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        progress(95, "Linking Bodycount")
        run("Link", [kit / "lld-link.exe", "/dll", "/noentry", "/nodefaultlib", "/machine:x64", "/opt:noicf",
                     "/def:exports.def", "/implib:code.lib", "/out:Bodycount.dll", kit / "Bodycount.lib",
                     *(unit + ".obj" for unit in units)])
        built = work / module.name
        if b"Bodycount.exe\0" not in built.read_bytes():
            raise ValueError("The generated module does not match the Bodycount runtime.")
        (work / record.name).write_text(json.dumps({"recipe": recipe.hexdigest(), "module": digest(built)}), "ascii")
        (work / stamp.name).write_text(expected + "\n", "ascii")
        built.replace(module)
        (work / stamp.name).replace(stamp)
        (work / record.name).replace(record)

