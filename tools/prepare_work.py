"""Seed Bodycount's local compiler work directory from a completed CMake build."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import tempfile

from title_files import TU1, digest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ".bodycount-work.json"


def mtime(path):
    return path.stat().st_mtime_ns


def check_object(obj, source, shared, linked):
    if not max(shared, mtime(source)) < mtime(obj) <= linked:
        raise ValueError(f"Rebuild Bodycount.dll before preparing {obj}")
    # Clang's x64 COFF objects name their source and end in a sized string table.
    data = obj.read_bytes()
    machine, sections, _, table, count = struct.unpack_from("<HHIII", data)
    strings = table + count * 18
    if (machine != 0x8664 or not sections or not count or table < 20 + sections * 40
            or strings + 4 > len(data) or strings + struct.unpack_from("<I", data, strings)[0] != len(data)
            or data.find(source.name.encode(), table, strings) < 0):
        raise ValueError(f"Invalid or mismatched object {obj}")


def inputs(build):
    import tomllib  # Only the Windows developer build needs to read its TOML files.

    gen = ROOT / "generated/game"
    objects = build / "CMakeFiles/Bodycount_code.dir/generated/game"
    compiler = build / "compiler"
    config = tomllib.loads((compiler / "config/game.toml").read_text())["xex"]
    if (config["library"] != "Bodycount.dll" or config["partitions"] != 128
            or config["path"] != "assets/update/default.xex" or config["title"] != 0x434D0839):
        raise ValueError("Unexpected Bodycount compiler configuration")
    xex = ROOT / "assets/update/default.xex"
    exe, dll = build / "Bodycount.exe", build / "Bodycount.dll"
    sha = hashlib.sha1(xex.read_bytes()).hexdigest()
    if (sha != TU1 or f'"{sha}"' not in (gen / "image_sha1.cpp").read_text()
            or sha.encode() not in exe.read_bytes()):
        raise ValueError("TU1 XEX, generated image and Bodycount.exe must match")
    linked = mtime(dll)
    if linked <= mtime(exe) or b"Bodycount.exe\0" not in dll.read_bytes():
        raise ValueError("Bodycount.dll must be linked against the current Bodycount.exe")

    # Mirror game_code.cpp SharedInputsTime and AddJobs, including subdirectories.
    includes = list((compiler / "include").rglob("*"))
    shared = max(mtime(gen / "ppc_recomp_shared.h"), mtime(compiler / "clang.exe"), max(map(mtime, includes)))
    names = ["exports.def", "imports.def", "hook_exports.h", "host_bodies.cpp", "image_sha1.cpp",
             "image_symbols.h", "overrides.txt", "stubs.txt", "ppc_recomp_shared.h", "ppc_recomp_stats.txt"]
    files = {name: gen / name for name in names}
    files.update({"default.xex": xex, "code.lib": build / "Bodycount.lib"})
    for name in ["ppc_func_mapping", *(f"ppc_recomp.{i}" for i in range(config["partitions"]))]:
        source = gen / f"{name}.cpp"
        obj = objects / f"{name}.cpp.obj"
        check_object(obj, source, shared, linked)
        files[source.name] = source
        files[f"{name}.obj"] = obj
    # StampFor uses Windows FILETIME ticks. The XEX already contains TU1.
    info = exe.stat()
    ticks = info.st_mtime_ns // 100 + 116444736000000000
    files["built.txt"] = f"{info.st_size} {ticks} {sha}\r\n".encode()
    return files


def prepare(work, files):
    if work.resolve() != work:
        raise ValueError(f"Refusing redirected work directory {work}")
    work.mkdir(parents=True, exist_ok=True)
    manifest = work / MANIFEST
    if manifest.is_symlink():
        raise ValueError(f"Refusing linked manifest {manifest}")
    previous = json.loads(manifest.read_bytes())["Bodycount TU1"] if manifest.exists() else {}
    if not isinstance(previous, dict):
        raise ValueError(f"Invalid compiler work manifest {manifest}")
    hashes = {name: digest(src) for name, src in files.items()}
    with tempfile.TemporaryDirectory(dir=work) as temp:
        pending = []
        for name, src in files.items():
            dest = work / name
            if dest.is_symlink():
                raise ValueError(f"Refusing linked file {dest}")
            if dest.exists():
                current = digest(dest)
                if current == hashes[name]:
                    if isinstance(src, bytes) or mtime(dest) == mtime(src):
                        continue
                elif current != previous.get(name):
                    raise ValueError(f"Preserving unrecognized file {dest}")
            staged = Path(temp) / name
            if isinstance(src, bytes):
                staged.write_bytes(src)
            else:
                shutil.copy2(src, staged)
            if digest(staged) != hashes[name]:
                raise ValueError(f"Copy failed or input changed while preparing {name}")
            pending.append(staged)
        # Publish the stamp last. The SDK removes it whenever it links a new DLL.
        if hashes != previous:
            staged = Path(temp) / MANIFEST
            staged.write_text(json.dumps({"Bodycount TU1": hashes}, sort_keys=True))
            pending.append(staged)
        for staged in sorted(pending, key=lambda p: p.name == "built.txt"):
            staged.replace(work / staged.name)
    print(f"Bodycount TU1 work: {len(files)} files, 129 objects, {len(pending)} updates in {work}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, nargs="?", default=ROOT / "out/build/release")
    build = parser.parse_args().build.resolve()
    try:
        prepare(build / "compiler/work/Bodycount", inputs(build))
    except (OSError, ValueError, KeyError, TypeError, struct.error) as error:
        raise SystemExit(f"Preparing Bodycount work failed: {error}")
