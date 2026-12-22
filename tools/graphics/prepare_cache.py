"""Build Bodycount TU1's starter files from completed local runs.

From the project root, run
    python tools/graphics/prepare_cache.py evidence/run68/cache evidence/run43/cache
Pass additional Bodycount cache directories to merge more captured variants.
Only DXIL and pipeline descriptions are retained. Driver blobs stay local.
After regenerating, update SetD3D12Preload in game_info.cpp with the two
hash64 values in shader-preparation.json (shaders first, then pipelines).

For D3D11 and Vulkan only, pass --shader-only and the individual instance
cache directories. Use the printed hashes for SetShaderPreload in game_info.cpp.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

OUT = Path(__file__).resolve().parents[2] / "assets/pc/d3d12"
IMAGE = "21ca201478b7f1bc7701ce59c2d5b299fca2545c"
SHADER = struct.Struct("<QQII")  # HLSL key, independent source check, size, checksum
PIPELINE = struct.Struct("<96sIIII")  # key, VS, PS, driver blob sizes, reserved
SAMPLES = 36  # PipelineKey::samples follows VS, PS, four RT formats and the DS format
SHADER_HEADER = struct.pack("<4sI", b"DXIL", 2)
TARGETS = {"Dxbc": ("D3D11", b"DXBC"), "Spirv": ("Vulkan", b"SPRV")}
PIPELINE_HEADER = struct.pack("<4sI", b"XSP2", PIPELINE.size)


def hash64(data):
    """gpu::Hash64 with seed 0, matching sdk/runtime/gpu/compiler.cpp."""
    mul, mask = 0x9E3779B97F4A7C15, (1 << 64) - 1
    h = len(data) * mul & mask
    end = len(data) & ~7
    for word, in struct.iter_unpack("<Q", data[:end]):
        h = (h ^ word) * mul & mask
        h ^= h >> 29
    h = (h ^ int.from_bytes(data[end:], "little")) * mul & mask
    return h ^ (h >> 32)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def shader_stage(code, target="Dxil"):
    if target == "Spirv":
        require(len(code) >= 20 and len(code) % 4 == 0, "Invalid SPIR-V size")
        magic, version, _, bound, schema = struct.unpack_from("<5I", code)
        require(magic == 0x07230203 and version == 0x10600 and bound and not schema, "Invalid SPIR-V header")
        at, stage = 20, None
        while at < len(code):
            op, words = struct.unpack_from("<HH", code, at)
            require(words and at + 4*words <= len(code), "Invalid SPIR-V instruction")
            if op == 15:  # OpEntryPoint
                require(stage is None and words >= 4, "Invalid SPIR-V entry point")
                stage, entry = struct.unpack_from("<II", code, at + 4)
                require(stage in (0, 4) and 0 < entry < bound, "Expected vertex or fragment shader")
            at += 4*words
        require(stage is not None, "Missing SPIR-V entry point")
        return stage
    require(len(code) >= 32 and code[:4] == b"DXBC", "Invalid shader container")
    version, size, count = struct.unpack_from("<III", code, 20)
    require(version == 1 and size == len(code) and 32 + 4*count <= size, "Invalid DXBC size")
    stage = None
    for offset, in struct.iter_unpack("<I", code[32:32 + 4*count]):
        require(32 + 4*count <= offset <= size - 8, "Invalid DXBC chunk offset")
        tag, length = struct.unpack_from("<4sI", code, offset)
        require(offset + 8 + length <= size, "Truncated DXBC chunk")
        if tag == b"DXIL":
            require(target == "Dxil" and stage is None and length >= 24, "Invalid DXIL program")
            model, stage = struct.unpack_from("<HH", code, offset + 8)
            require(model == 0x60 and stage in (0, 1), "Expected a PS or VS 6.0 program")
        if tag in (b"SHEX", b"SHDR"):
            require(target == "Dxbc" and stage is None and length >= 8, "Invalid DXBC program")
            model, stage, words = struct.unpack_from("<HHI", code, offset + 8)
            require(model == 0x50 and stage in (0, 1) and 4*words == length, "Expected a PS or VS 5.0 program")
    require(stage is not None, "Missing shader program")
    return stage


def collect(folder, shaders, pipelines):
    log = (folder.parent / "logs/bodycount.log").read_text(errors="replace")
    require(any("Bodycount TU1:" in line and IMAGE in line for line in log.splitlines())
            and "D3D12 adapter:" in log, f"Expected a Bodycount TU1 D3D12 run in {folder.parent}")
    read_records(folder, shaders, pipelines)


def read_shaders(raw, shaders, target="Dxil"):
    header = SHADER_HEADER if target == "Dxil" else struct.pack("<4sI", TARGETS[target][1], 2)
    require(raw.startswith(header), "Incompatible shader cache")
    at = len(SHADER_HEADER)
    dxil = {}
    while at < len(raw):
        require(at + SHADER.size <= len(raw), "Truncated shader record")
        key, check, size, checksum = SHADER.unpack_from(raw, at)
        end = at + SHADER.size + size
        require(end <= len(raw), "Truncated shader")
        code = raw[at + SHADER.size:end]
        identity = hash64(code)
        require(identity & 0xFFFFFFFF == checksum, "Shader checksum mismatch")
        record = raw[at:end]
        require(shaders.setdefault(key, record) == record, f"Conflicting HLSL key {key:016x}")
        entry = (shader_stage(code, target), code)
        require(dxil.setdefault(identity, entry) == entry, "Conflicting shader identity")
        at = end
    require(dxil, "Empty shader cache")
    return dxil


def read_records(folder, shaders, pipelines):
    dxil = read_shaders((folder / "shaders.bin").read_bytes(), shaders)

    raw = (folder / "pipelines.bin").read_bytes()
    require(raw.startswith(PIPELINE_HEADER), "Incompatible pipeline cache")
    at = len(PIPELINE_HEADER)
    while at < len(raw):
        require(at + PIPELINE.size <= len(raw), "Truncated pipeline record")
        key, vs, ps, blob, reserved = PIPELINE.unpack_from(raw, at)
        at += PIPELINE.size
        end = at + vs + ps
        require(end + blob <= len(raw) and not reserved and not any(key[-4:]), "Invalid pipeline record")
        vertex, pixel = struct.unpack_from("<QQ", key)
        require(dxil.get(vertex) == (1, raw[at:at+vs]), "Vertex shader mismatch")
        require((not pixel and not ps) or dxil.get(pixel) == (0, raw[at+vs:end]), "Pixel shader mismatch")
        record = PIPELINE.pack(key, vs, ps, 0, 0) + raw[at:end]
        require(pipelines.setdefault(key, record) == record, "Conflicting pipeline")
        at = end + blob


def complete_msaa(pipelines):
    # BindTargets changes only the sample count for the same scene draw.
    # Single-sample-only passes (including the HUD) stay single-sample.
    for key, record in list(pipelines.items()):
        if struct.unpack_from("<I", key, SAMPLES)[0] not in (2, 4):
            continue
        for count in (1, 2, 4):
            other = key[:SAMPLES] + struct.pack("<I", count) + key[SAMPLES + 4:]
            if other not in pipelines:
                pipelines[other] = other + record[len(key):]


def write_cache(path, data, count):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return {"records": count, "bytes": len(data), "hash64": f"0x{hash64(data):016x}",
            "sha256": hashlib.sha256(data).hexdigest()}


def shader_only(folders):
    merged = {}
    for folder in folders:
        instance = folder.parent
        slot = instance.name.removeprefix("p")
        require(slot.isdigit(), f"Expected an instance cache in {folder}")
        log = (instance / f"logs/bodycount-{slot}.log").read_text(errors="replace")
        require(any("Bodycount TU1:" in line and IMAGE in line for line in log.splitlines())
                and "Exit (0)" in log, f"Expected a completed TU1 run in {instance}")
        targets = [t for t, (backend, _) in TARGETS.items() if f"{backend} adapter:" in log]
        require(len(targets) == 1 and "D3D12 adapter:" not in log, f"Ambiguous renderer in {instance}")
        target, = targets
        name = f"shaders_{target.lower()}.bin"
        raw = (folder / name).read_bytes()
        header, records = merged.setdefault(name, (raw[:8], {}))
        read_shaders(raw, records, target)
    report = {"image_sha1": IMAGE, "driver_bytes": 0}
    for name, (header, records) in sorted(merged.items()):
        data = header + b"".join(records[key] for key in sorted(records))
        report[name] = write_cache(OUT.parent / name, data, len(records))
    print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shader-only", action="store_true")
    parser.add_argument("cache", type=Path, nargs="+")
    args = parser.parse_args()
    if args.shader_only:
        return shader_only(args.cache)
    shaders, pipelines = {}, {}
    for folder in args.cache:
        collect(folder, shaders, pipelines)
    require(shaders and pipelines, "Empty D3D12 cache")
    complete_msaa(pipelines)
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"image_sha1": IMAGE, "driver_bytes": 0}
    for name, header, records in (("shaders.bin", SHADER_HEADER, shaders),
                                  ("pipelines.bin", PIPELINE_HEADER, pipelines)):
        data = header + b"".join(records[key] for key in sorted(records))
        report[name] = write_cache(OUT / name, data, len(records))
    text = json.dumps(report, indent=2)
    (OUT / "shader-preparation.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
