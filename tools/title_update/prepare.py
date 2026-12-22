"""Prepare Bodycount TU1 from a ZIP or raw package without changing the disc XEX.

STFS layout reference: Xenia's stfs_xbox.h and stfs_container_device.cc.
Only read-only STFS packages are supported; unsupported layouts fail closed.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
from zipfile import ZipFile, is_zipfile

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "assets/disc/default.xex"
ARCHIVE = ROOT / "Bodycount (World) (v1).zip"
MEMBER = "41DAC51E/TU_11KQ21P_0000008000000.0000000000082"
OUTPUT = ROOT / "assets/update"
EXE = ROOT / "out/update/apply-title-update.exe"
EXPECTED = "88542253d5e3d2b9e37aa6a0883f9caec13e18ffa36332bc637b7bc67854676e"
PACKAGE_SIZE = 1708032
BLOCK = 4096
END = 0xFFFFFF


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def read_package(path: Path = ARCHIVE) -> bytes:
    if is_zipfile(path):
        with ZipFile(path) as archive:
            for entry in archive.infolist():
                if not entry.is_dir() and entry.file_size == PACKAGE_SIZE:
                    data = archive.read(entry)
                    if hashlib.sha256(data).hexdigest() == EXPECTED:
                        return data
        raise ValueError("ZIP does not contain Bodycount TU1 for media 41DAC51E")
    with path.open("rb") as stream:
        data = stream.read(PACKAGE_SIZE + 1)
    require(hashlib.sha256(data).hexdigest() == EXPECTED, "Expected Bodycount TU1 for media 41DAC51E")
    return data


def extract(data: bytes, output: Path) -> dict:
    digest = hashlib.sha256(data).hexdigest()
    require(digest == EXPECTED, "Unsupported title update SHA256")
    require(data[:4] == b"LIVE", "Expected LIVE title update")
    u32 = lambda offset: struct.unpack_from(">I", data, offset)[0]
    u24 = lambda offset: int.from_bytes(data[offset:offset + 3], "little")
    require(u32(0x344) == 0xB0000 and u32(0x3A9) == 0, "Expected STFS title update")
    require(u32(0x354) == 0x41DAC51E and u32(0x360) == 0x434D0839, "Unexpected media or title ID")
    require(data[0x379] == 0x24 and data[0x37B] & 1, "Only read-only STFS is supported")
    first = (u32(0x340) + BLOCK - 1) & -BLOCK
    count = u32(0x395)
    require(count <= 170 * 170, "STFS level 2 is unsupported")

    def block_offset(index: int) -> int:
        require(0 <= index < count, "STFS block index outside volume")
        physical = index + (index + 170) // 170
        if index >= 170:
            physical += (index + 170 * 170) // (170 * 170)
        return first + physical * BLOCK

    def read_block(index: int) -> tuple[bytes, int]:
        offset = block_offset(index)
        raw = data[offset:offset + BLOCK]
        require(len(raw) == BLOCK, "Truncated STFS block")
        hash_block = 0 if index < 170 else index // 170 * 171 + 1
        record = first + hash_block * BLOCK + index % 170 * 24
        require(record + 24 <= len(data), "Truncated STFS hash record")
        require(hashlib.sha1(raw).digest() == data[record:record + 20],
                f"STFS block {index} SHA1 mismatch")
        return raw, int.from_bytes(data[record + 21:record + 24], "big")

    entries = []
    directories = {0xFFFF: Path()}
    table_count = struct.unpack_from("<H", data, 0x37C)[0]
    table = u24(0x37E)
    visited = set()
    for page in range(table_count):
        require(table not in visited, "STFS file table cycle")
        visited.add(table)
        raw, table = read_block(table)
        for offset in range(0, BLOCK, 64):
            row = raw[offset:offset + 64]
            if not row[0]:
                break
            flags = row[40]
            name = row[:flags & 63].decode("ascii")
            require(re.fullmatch(r"[A-Za-z0-9_.-]+", name) is not None
                    and name not in (".", ".."), "Unsafe filename")
            parent = int.from_bytes(row[50:52], "big")
            require(parent in directories, "Unknown STFS parent")
            name = (directories[parent] / name).as_posix()
            start = int.from_bytes(row[47:50], "little")
            length = int.from_bytes(row[52:56], "big")
            allocated = int.from_bytes(row[44:47], "little")
            if flags & 128:
                require(not allocated and not length, "Invalid STFS directory")
                directories[page * (BLOCK // 64) + offset // 64] = Path(name)
                continue
            chunks, seen = [], set()
            index = start
            while index != END:
                require(index not in seen and len(seen) < allocated, "Invalid STFS file chain")
                seen.add(index)
                chunk, index = read_block(index)
                chunks.append(chunk)
            require(len(seen) == allocated and allocated == (length + BLOCK - 1) // BLOCK,
                    "STFS file block count mismatch")
            content = b"".join(chunks)[:length]
            target = output / name
            require(target.resolve().is_relative_to(output.resolve()), "Invalid overlay path")
            require(not target.exists() or target.read_bytes() == content,
                    f"Refusing to overwrite different file: {target}")
            entries.append((target, content, {"name": name, "size": length,
                            "sha256": hashlib.sha256(content).hexdigest(), "blocks": allocated}))
    require(table == END, "STFS file table has an unexpected continuation")
    require([entry[2]["name"] for entry in entries] == [
        "default.xexp", "nefs/x360_000.000", "nefs/x360_000.nfs", "system/memory_map_application.dat"
    ], "Unexpected TU contents")
    for target, content, _ in entries:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            stream = target.open("xb")
            try:
                with stream:
                    stream.write(content)
            except OSError:
                target.unlink(missing_ok=True)
                raise
    return {"package": MEMBER, "package_sha256": digest,
            "media_id": f"{u32(0x354):08X}",
            "title_id": f"{u32(0x360):08X}", "version": f"{u32(0x358):08X}",
            "verified_data_block_hashes": True, "files": [entry[2] for entry in entries]}


if __name__ == "__main__":
    result = extract(read_package(), OUTPUT)
    subprocess.run([str(Path(__file__).with_name("build.cmd").resolve())], cwd=ROOT, check=True)
    updated = OUTPUT / "default.xex"
    subprocess.run([EXE, BASE, OUTPUT / "default.xexp", updated], cwd=ROOT, check=True)
    result["disc_xex_sha256"] = hashlib.sha256(BASE.read_bytes()).hexdigest()
    result["normalized_xex_sha256"] = hashlib.sha256(updated.read_bytes()).hexdigest()
    manifest = ROOT / "evidence/update/extraction.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
