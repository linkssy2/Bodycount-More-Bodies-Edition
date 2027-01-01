"""Check Bodycount TU1 graphics hooks, starter cache and native menus after preparation and codegen."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import tomllib
from xml.etree import ElementTree as ET

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "tools/menu"))
from extract import LANGUAGE, entries
import prepare_cache

config = tomllib.loads((root / "config/graphics.toml").read_text())
generated = root / "generated/game"
header = (generated / "image_symbols.h").read_text().splitlines()
overrides = set((generated / "overrides.txt").read_text().splitlines())
dispatch = (generated / "ppc_func_mapping.cpp").read_text()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("image", type=Path, nargs="?", default=root / "out/tu.bin")
parser.add_argument("--assets", type=Path, default=root / "assets")
args = parser.parse_args()
image = args.image.read_bytes()
base, entry = struct.unpack_from("<II", image)
assert (base, entry) == (0x82000000, 0x82304E28)
image = memoryview(image)[8:]

# Starter files are optional. If installed, check the same bytes TU1 loads.
host = (root / "src/common/game_info.cpp").read_text()
for target, (backend, _) in prepare_cache.TARGETS.items():
    path = args.assets / f"pc/shaders_{target.lower()}.bin"
    if not path.exists():
        continue
    data = path.read_bytes()
    records = {}
    prepare_cache.read_shaders(data, records, target)
    assert data[8:] == b"".join(records[key] for key in sorted(records)), path
    digest = f"0x{prepare_cache.hash64(data):016x}ULL"
    assert f'SetShaderPreload(gpu::ShaderTarget::{target}, assets / "pc", {digest})' in host, path
    print(f"{backend} starter verified: {len(records)} shaders, SHA-256 {hashlib.sha256(data).hexdigest()}")

cache = args.assets / "pc/d3d12"
if cache.exists():
    manifest = json.loads((cache / "shader-preparation.json").read_text())
    assert manifest["image_sha1"] == prepare_cache.IMAGE and manifest["driver_bytes"] == 0
    shaders, pipelines = {}, {}
    prepare_cache.read_records(cache, shaders, pipelines)
    prepare_cache.complete_msaa(pipelines)
    hashes = []
    for name, cache_header, records in (("shaders.bin", prepare_cache.SHADER_HEADER, shaders),
                                        ("pipelines.bin", prepare_cache.PIPELINE_HEADER, pipelines)):
        data = (cache / name).read_bytes()
        # Repacking also excludes driver blobs, duplicates and incomplete MSAA sets.
        assert records and data == cache_header + b"".join(records[k] for k in sorted(records)), name
        digest = f"0x{prepare_cache.hash64(data):016x}"
        assert manifest[name] == {"records": len(records), "bytes": len(data), "hash64": digest,
                                  "sha256": hashlib.sha256(data).hexdigest()}, name
        hashes.append(digest + "ULL")
    assert 'SetD3D12Preload(assets / "pc/d3d12", ' + ", ".join(hashes) + ')' in host
    print(f"D3D12 starter verified: {len(shaders)} shaders and {len(pipelines)} pipelines")


def word(pc):
    return struct.unpack_from(">I", image, pc - base)[0]


def call(pc):
    op = word(pc)
    assert op & 0xFC000003 == 0x48000001, f"{pc:08X} expected bl, got {op:08X}"
    return pc + ((op & 0x03FFFFFC) ^ 0x02000000) - 0x02000000


# TU1 scenery and skinned models submit to the same visible-instance allocator.
assert call(0x82DC6640) == call(0x82DCED20) == 0x82699B30
assert call(0x82B9831C) == call(0x82B98334) == 0x82414B78
assert word(0x82B982A4) == 0x39601400 and word(0x82B982A8) == 0x39400800  # 5120 registered, 2048 visible
assert word(0x82B9829C) == 0x3CE0000A and word(0x82B982B0) == 0x60E7F000  # 716800 parameter bytes
platform = (args.assets / "pc/platform/config_platform.dat").read_bytes()
assert platform.count(b"property\0name\0VisibleInstanceCapacity\0value\0" + b"5120\0") == 1
assert platform.count(b"property\0name\0ParameterPoolCapacity\0value\0" + b"1792000\0") == 1

# One independent direct call per mapped function, including the recording and playback paths.
targets = {name: call(pc) for name, pc in {
    "D3D_CreateHardwareThreads": 0x822F3570,
    "D3D_MakeSpace": 0x822C56B8,
    "D3D_WaitForGpu": 0x822E3E04,
    "D3DDevice_BeginCommandBuffer": 0x824AC1C0,
    "D3DDevice_QueryBufferSpace": 0x824AC41C,
    "D3DDevice_RunCommandBuffer": 0x824ABA60,
    "D3DDevice_BeginTiling": 0x824BC188,
    "D3DDevice_BeginVertices": 0x824ACD2C,
    "D3DDevice_BeginIndexedVertices": 0x822DF14C,
    "D3DDevice_ClearF": 0x824BC27C,
    "D3DDevice_DrawIndexedVertices": 0x824BE978,
    "D3DDevice_DrawVertices": 0x82497198,
    "D3DDevice_EndTiling": 0x824ACAF8,
    "D3DDevice_Resolve": 0x821E8990,
    "D3DDevice_SetPredication": 0x824AC8D0,
    "D3DDevice_SetViewport": 0x824AC234,
    "D3DDevice_Swap": 0x826C8278,
    "D3DQuery_GetData": 0x82DE86C0,
    "D3DQuery_Issue": 0x82DE8914,
}.items()}
assert call(0x824ACA7C) == 0x822D13B8 and call(0x822D13D8) == targets["D3DDevice_Resolve"]
assert word(call(0x822F33B0)) == 0x010001D5  # VdSetGraphicsInterruptCallback
assert word(0x822F33A0) == 0x3D40822E and word(0x822F33AC) == 0x386A4150
targets["D3D_InterruptHandler"] = 0x822E4150
# The indexed UP wrapper supplies index and vertex out pointers to BeginIndexedVertices.
assert word(0x822DF12C) == 0x39410064 and word(0x822DF134) == 0x91610054
targets["D3DDevice_DrawIndexedVerticesUP"] = 0x822DF108
# The non-indexed wrapper has a different ABI. Leave its recompiled body intact.
assert word(0x822DEB80) == 0x38C00018 and word(0x822DEB84) == 0x3880000D
assert call(0x822DEB8C) == targets["D3DDevice_BeginVertices"]
assert config["symbols"]["D3DDevice_DrawVerticesUP"] == 0
assert set(name for name, va in config["symbols"].items() if va) == set(targets)
for name, va in targets.items():
    assert config["symbols"][name] == va, f"{name} expected {va:08X}"
    assert word(va) == 0x7D8802A6, name
    assert f"#define SUB_{name} sub_{va:08X}" in header, name
    assert f"{va:08x}" in overrides, name
    assert f"{{0x{va:08X}u, sub_{va:08X}, __imp__sub_{va:08X}}}" in dispatch, name
    print(f"{name} {va:08X}")

# Low immediates in TU1 device accesses. The aligned tile copy starts at base + 4.
fields = {
    "ClipPlanes": 0x82DBA728,
    "VertexDeclaration": 0x822F1D50, "IndexBuffer": 0x822DF828,
    "RenderTargets": 0x822DE510, "DepthStencil": 0x822DE520,
    "StreamStrides": 0x822DE6C0, "PixelShader": 0x822F1D54, "VertexShader": 0x822F1D4C,
    "VerticesEnd": 0x822DEB50, "CommandBuffer": 0x822E68BC,
    "RingBase": 0x822E47F8, "RingEnd": 0x822E47E4, "RingSegment": 0x822E4808,
    "RingSegmentStart": 0x822E4804, "VblankCallback": 0x822E0A08,
    "VblankCount": 0x822E095C, "Swaps": 0x822E09AC, "FlipQueue": 0x822E09A0,
    "VblankLock": 0x822E094C, "CreateFlags": 0x822ED034,
    "TileCount": 0x822FCFDC, "TileRects": 0x822FD380, "TileRectsAligned": 0x822FD000,
    "TilingTargets": 0x822FD204, "TilingExtent": 0x822FD08C,
}
# SetClipPlane and GetClipPlane index the same float4 array as the ocean renderer.
assert word(0x822CEEB0) == word(0x822CEF00) == 0x39640282
assert word(0x822CEEBC) == word(0x822CEF04) == 0x556B2036
assert (word(0x822CEEB0) & 0xFFFF) * 16 == config["layout"]["Device_ClipPlanes"]
assert word(0x822E712C) == 0x933F35E0  # EndCommandBuffer clears the recording.
assert word(0x822FD058) == 0x91280004
for name, pc in fields.items():
    offset = (word(pc) & 0xFFFF) + (4 if name == "TileRectsAligned" else 0)
    assert config["layout"]["Device_" + name] == offset, name
    assert f"#define XDK_Device_{name} 0x{offset:X}" in header, name
assert "#define XDK_Device_VblankEvent 0xFFFFFFFF" in header
print(f"{len(targets)} mapped functions, {len(fields)} device offsets, no vblank event")

containers = list(re.finditer(rb"\x10\x2A\x11[\x00\x01]", image))
assert len(containers) == 17
for match in containers:
    address = base + match.start()
    info = address + word(address + 24)
    assert word(info) + word(info + 4) == word(address + 8)
    count = word(info + 20) >> 5 & 31
    if word(address) & 1:
        assert word(info + 32) == count
        end = info + 36 + 4 * (word(info + 24) + word(info + 28) + count)
    else:
        end = info + 32 + 4 * count
    assert end <= address + word(address + 4), f"{address:08X}"
print(f"{len(containers)} embedded shader containers checked for size and semantic bounds")

# TU1 copies the camera's +768 vector to descriptor +384, sets its mask and returns r31 in r3.
assert word(0x8268C454) == 0x38E00300 and word(0x8268C45C) == 0x38C00180
assert word(0x8268C480) == 0x137E38C7 and word(0x8268C484) == 0x137F31C7
assert word(0x8268C494) == 0x93BF01B0 and word(0x8268C49C) == 0x7FE3FB78
# A scripted track selects camera slot 2. Direct culling uses the region count
# in r25 and worker culling stops at the first negative index in the list.
assert word(0x82B936E0) == 0x914B001C and word(0x82B936E4) == 0x992B0028
assert word(0x82B936E8) == 0x806B000C and word(0x82B93070) == 0x917F0488
assert call(0x8269E780) == call(0x8269E844) == 0x826792E0
assert call(0x8268C2F4) == 0x82679200 and word(0x82679210) == 0x4198004C
# Both callers save projected size before selecting detail. Verify the
# static hysteresis comparisons and the skinned part comparison read f1.
assert word(0x82DC6558) == 0xD3DF0064 and call(0x82DC6574) == 0x82DC0500
assert word(0x82DC05A4) == 0xFF016000 and word(0x82DC05C0) == 0xFF010000
assert word(0x82DCEC48) == 0xD0230064 and call(0x82DCEC6C) == 0x82DBDEB0
assert word(0x82DBDF94) == 0xFF010000 and word(0x82DBDFB8) == 0x91490464
# The reticle offset in f0 is complete just before the store to stack +80.
assert word(0x82B89FB4) == 0xEC000372 and call(0x82B89FC8) == 0x821AD6A8
# Lens flare query result, history constant and blend just before writeback.
assert word(0x82DB48D8) == 0x7D6B402E and word(0x82108ED4) == 0x3F666666
assert word(0x82DB4BE0) == 0x13E0B0C7 and word(0x82DB4C48) == 0xD00B0000
assert call(0x82DA2594) == 0x82DA0B80
assert call(0x82C58684) == 0x82B1F540
# TU1 Select passes event 4, the menu in r3 and the current row's name in r5.
assert word(0x82D72E64) == 0x38800004 and word(0x82D72E68) == 0x7FE3FB78
assert word(0x82D72E70) == 0x38AB0020 and call(0x82D72E74) == 0x82D6F1F0
# DropInteractor retains the intel, ammo and health vector addresses through the final override.
assert word(0x82AD9B7C) == 0x3B9E0060 and word(0x82AD9B90) == 0x3B7E0070 and word(0x82AD9B94) == 0x3B5E0080
# TU1 registers gameplay actions in the input table.
for pc, slot, tag in [(0x82D08928, 2, b"Reload"), (0x82D089F8, 15, b"PickUp"), (0x82D08A28, 18, b"Reload_PickUp"),
                      (0x82D08998, 9, b"OsbUp"), (0x82D089A8, 10, b"OsbDown"),
                      (0x82D089B8, 11, b"OsbLeft"), (0x82D089C8, 12, b"OsbRight")]:
    assert word(pc) == 0x907F0000 + 4 * slot and call(pc - 4) == 0x82D062D8
    offset = ((word(pc - 12) & 0xffff) << 16) + struct.unpack_from(">h", image, pc - 6 - base)[0] - base
    assert image[offset:offset + len(tag) + 1] == tag + b"\0"
assert word(0x82D295AC) == 0x897F06F1 and call(0x82D295C8) == 0x82D09380
# The weapon cache uses the HUD scrollbox and native slot assignment.
assert word(0x82D3CDD4) == 0x807F19E8 and word(0x82D3CDE0) == 0x897F19EC  # HUD weapon cache
assert call(0x82D3CDEC) == 0x82D3C3F8 and word(0x82D3C470) == 0x817B0004
assert word(0x82D3C480) == 0x814B0450 and call(0x82D3C4C0) == 0x82D3C278
assert call(0x82D6B8F8) == 0x82D5F030 and call(0x82D3C460) == 0x82D1FF98
# Box and cylinder interactions read press, hold and release directly.
assert call(0x821B7A80) == call(0x82DE99DC) == 0x82D1FF98
assert call(0x821B7AC0) == call(0x82DE9A20) == 0x82D1FEB0
assert call(0x821B7B04) == call(0x82DE9A84) == 0x82D1FDD0
hooks = tomllib.loads((root / "config/look.toml").read_text())["hook"]
hooks += tomllib.loads((root / "config/game.toml").read_text())["hook"]
for pc, op, name, regs in ((0x8268C4A4, 0x38210080, "BodycountViewDistance", ["r3"]),
                           (0x8269E744, 0x81760004, "BodycountScriptedZones", ["r25"]),
                           (0x8269E93C, 0x817E0000, "BodycountScriptedZoneList", ["r30"]),
                           (0x82AD9C88, 0x38600000, "BodycountPickupTargets", ["r28", "r27", "r26"]),
                           (0x82D295A0, 0x5528063E, "BodycountKeyboardAction", ["r9", "r27", "r31"]),
                           (0x82D6B71C, 0x576B063E, "BodycountListHover", ["r31", "r27", "r26"]),
                           (0x82D6DCF8, 0x5469063E, "BodycountMissionClick", ["r31", "r3"]),
                           (0x82D3C464, 0x546B063E, "BodycountCachePrimary", ["r27", "r30", "r3"]),
                           (0x82D5F164, 0xFD20501E, "BodycountListScroll", ["r31", "f31", "f11", "f10"]),
                           (0x82D5F19C, 0xFD20501E, "BodycountListScroll", ["r31", "f31", "f11", "f10"]),
                           (0x82D72E74, 0x4BFFC37D, "BodycountQuitDesktop", ["r3", "r5"]),
                           (0x82DA2594, 0x4BFFE5ED, "BodycountShadowDistance", ["r28", "r8", "f2", "f3"]),
                           (0x82C58684, 0x4BEC6EBD, "BodycountMuzzleSource", ["r31", "r5"]),
                           (0x82B37404, 0x111F49C7, "BodycountMuzzleSprite", ["r8", "v40"]),
                           (0x82B329EC, 0x11ABC0C3, "BodycountMuzzleMesh", ["r11", "v0"]),
                           (0x82DC0594, 0x554B063E, "BodycountMeshDetail", ["f1"]),
                           (0x82DBDF18, 0x81630094, "BodycountMeshDetail", ["f1"]),
                           (0x82DB4914, 0xD1810060, "BodycountFlareCoverage", ["r1", "f12"]),
                           (0x82DB4BE4, 0x17B9FC75, "BodycountFlareHistory", ["v63"]),
                           (0x82B34180, 0x817E0670, "BodycountAimPitch", ["r30", "f12", "f13"]),
                           (0x82B89CC4, 0x80780100, "BodycountAimZoom", ["r24", "f31"]),
                           (0x82B89FB8, 0xD0010050, "BodycountReticleOffset", ["f0"]),
                           (0x82D55D08, 0x1A01CF31, "BodycountHudRotationIn", ["v59"]),
                           (0x82D55E98, 0x18E15F34, "BodycountHudRotationOut", ["v40"]),
                           (0x82D5624C, 0x1A60AF35, "BodycountHudRotationIn", ["v59"]),
                           (0x82D563C8, 0x1AE0FF35, "BodycountHudChildRotationOut", ["v43"])):
    assert word(pc) == op, f"{pc:08X} expected {op:08X}, got {word(pc):08X}"
    matches = [h for h in hooks if h["at"] == pc]
    assert len(matches) == 1 and matches[0]["call"] == name, name
    assert matches[0]["regs"] == regs and not matches[0].get("after"), name
    print(f"{pc:08X} {name} uses {', '.join(regs)}")

# The full resolution list and first mission's objective ring share the GUI heap.
memory_map = (args.assets / "pc/system/memory_map_update.dat").read_bytes()
assert memory_map.count(b"heap\0name\0GUI\0size\0" + b"5054652\0") == 1, "Rebuild the PC menu memory map"

# Front end and pause must publish the same choice indices as options.cpp.
gui = args.assets / "pc/gui"
groups = (gui / "gui_composite_groups.xml").read_text()
assert groups.count('pathAndFilename="hud/hud_hit_indicators.xml"') == 1
hits = ET.parse(gui / "composite_groups/hud/hud_hit_indicators.xml")
border = hits.find("./DrawLayer/AgcComposite[@shortName='DeathVin']")
fit = border.find("./AgcComposite[@shortName='pcBloodFit']")
corners = fit.findall("./AgcComposite[@texture='hud.blood_effects']")
assert [(q.get("shortName"), q.get("textureRegion")) for q in corners] == [
    ("lowerLeft", "0, 2, 539, 265"), ("upperLeft", "0, 267, 539, -265"),
    ("upperRight", "539, 267, -539, -265"), ("lowerRight", "539, 2, -539, 265")]
assert all(q.get("size") == "640, 360" for q in corners)
aspect_clip = fit.find("./AnimationClip[@type='mutable'][@sectionID='pcVideo'][@entryID='pcBloodFit']")
assert [(k.get("time"), k.get("scale")) for k in aspect_clip] == [
    ("0", "1, 5"), ("4", "1, 1"), ("8", "5, 1")]
warning = border.find("./AnimationClip[@type='mutable'][@sectionID='player0'][@entryID='DeathVin']")
assert [(k.get("time"), k.get("scale"), k.get("alpha")) for k in warning] == [
    ("0.1", "1.4, 1.4", "0"), ("0.3", "1.3, 1.3", "90"), ("0.5", "1.2, 1.2", "180"),
    ("0.8", "1.04, 1.04", "285"), ("1.0", "1.0, 1.0", "350")]
tablet = ET.parse(gui / "composite_groups/screens/in_game/combat_console/combat_console.xml")
for name, region in (("left_border", "2, 170, 287.5, 720"), ("top_border", "2.5, 2, 791, 133"),
                     ("right_border", "298.5, 146, 115.5, 596"), ("bottom_border", "130.5, 2, 791, 52")):
    assert tablet.find(f".//AgcComposite[@shortName='{name}']").get("textureRegion") == region
glow = tablet.find(".//AgcComposite[@shortName='handGlow']")
assert glow.get("texture") is None and glow.get("position") == "145, 20"
assert [(k.get("time"), k.get("alpha")) for k in glow.find("./AnimationClip[@loop='true']")] == [
    ("0.0", "150"), ("0.05", "200"), ("0.1", "150")]
assert [(q.get("position"), q.get("size"), q.get("textureRegion")) for q in
        glow.findall("./AgcComposite[@texture='hud.med_top_down_03']")] == [
    ("0, 0", "242, 540", "464, 492, 162, 358"), ("242, 0", "16, 540", "626, 492, 5, 358")]
assert groups.count('pathAndFilename="hud/pc_osb.xml"') == 1
meter = ET.parse(gui / "composite_groups/hud/pc_osb.xml")
for perk, level, region in (("adren", "body", "98, 26"), ("ammo", "belt", "130, 26"),
                            ("air", "headset", "98, 58"), ("emp", "pda", "130, 58")):
    chunk = meter.find(f".//*[@shortName='{perk}Chunk']")
    assert chunk.find(f"./AnimationClip[@entryID='{level}PowerLevel']") is not None
    keycap = chunk.find(f"./AgcComposite[@shortName='{perk}Key']")
    assert keycap.get("texture") == "kitparts" and keycap.get("textureRegion") == region + ", 32, 32"
options = (root / "src/common/options.cpp").read_text()
mode_table = re.search(r"app::Mode modes\[\]\s*=\s*\{([^;]+)\};", options)[1]
modes = [(int(w), int(h)) for w, h in re.findall(r"\{(\d+),\s*(\d+)\}", mode_table)]
assert modes == sorted(set(modes)) and modes[0] == (0, 0)
assert {(2560, 1080), (3440, 1440), (3840, 1080), (3840, 1200), (3840, 1600),
        (5120, 1440), (5120, 1600), (5120, 2160), (7680, 2160)} <= set(modes)
ratios = ("16:10", "4:3", "21:9", "32:9", "24:10", "32:10")
look = (root / "src/common/look.cpp").read_text()
camera = re.search(r"kAspects\{([^}]+)\}", look)[1]
assert [part.strip() for part in camera.split(",")] == [
    "0.f", "kNativeAspect", *(ratio.replace(":", ".f / ") for ratio in ratios)]
aspect_ids = [int(v) for v in re.search(r"uint32_t aspects\[\]\s*=\s*\{([^}]+)\}", options)[1].split(",")]
assert aspect_ids == list(range(2 + len(ratios)))
choices = re.search(r"uint32_t distances\[\]\s*=\s*\{([^}]+)\}", options)
assert choices and '{"pcDistance", distances,' in options
distances = [int(v) for v in choices[1].split(",")]
assert distances == [100, 125, 150, 175, 200, 250, 300, 350, 400]
assert 'lod_levels[] = {0, 1, 2}' in options and '{"pcLod", lod_levels,' in options
assert '{"pcShadows", lod_levels,' in options
assert '{"pcShadowRes", shadow_sizes,' in options
shadow_sizes = tuple(map(int, re.search(r"shadow_sizes\[\]\s*=\s*\{([^}]+)\}", options)[1].split(",")))
assert shadow_sizes == (1024, 1536, 2048, 3072, 4096, 6144, 8192)
lods = ("ORIGINAL", "HIGH", "FULL")
assert 'reticle_sizes = SliderValues<50, 150>()' in options and '{"pcReticle", reticle_sizes,' in options
assert '{"pcReticlePos", toggle,' in options and '{"centered_reticle", &centered_reticle, nullptr}' in options
sizes = range(50, 151)
positions = ("ORIGINAL", "CENTERED")


def check_row(page, menu, name, values):
    screen = menu.get("name")
    rows = menu.findall(f"list[@name='{name}']")
    assert len(rows) == 1, f"{screen} requires {name}, regenerate with tools/menu/pc.py"
    row = rows[0]
    assert row.get("composite") == name and row.get("horizontal") == "true"
    expected = [(f"{name.upper()}_{i}", str(i)) for i in range(len(values))]
    assert [(e.get("textTag"), e.get("meta")) for e in row] == expected, screen
    widget = page.find(f".//*[@shortName='{name}']")
    assert widget.find("./*[@shortName='label']").get("textTag") == name.upper()
    assert widget.find("./*[@shortName='listItemWrapper']").get("textTag") == expected[0][0]
    x, y = map(int, widget.get("position").split(","))
    # Keep the full menu_mouse.cpp hit area clear of other lists and Select/Back.
    assert 8 <= x <= 1280 - 265 and 0 <= y <= 720 - 66 and (x + 265 <= 850 or y + 66 <= 615)
    for other in menu.findall("list"):
        if other is row:
            continue
        node = page.find(f".//*[@shortName='{other.get('composite')}']")
        u, v = map(int, node.get("position").split(","))
        assert abs(x - u) >= 273 or abs(y - v) >= 66, other.get("name")
    return widget


def check_text_order(widget):
    children = [child.get("shortName") for child in widget]
    assert children.index("label") == children.index("listItemWrapper") + 1, widget.get("shortName")


for folder, file, video, keys in (("front_end", "front_end_menus.xml", "videoMenu", "pcKeysMenu"),
                                  ("in_game", "pc_menus.xml", "pauseVideoMenu", "pauseKeysMenu")):
    raw = (gui / "menus" / folder / file).read_bytes()
    screens = ET.fromstring(b"<root>" + raw + b"</root>")
    pause = folder == "in_game"
    texture = "hud.effects" if pause else "frontend.main_menu"
    pages = gui / "composite_groups/screens" / folder
    assert len(screens.findall(".//element[@name='pcQuitBtn']")) == (0 if pause else 1)
    if not pause:
        main = screens.find("menu[@name='mainMenu']")
        buttons = [e for e in main.findall("element") if e.get("highlightable") != "false"]
        assert [e.get("name") for e in buttons] == [
            "campaignBtn", "multiplayerBtn", "arcadeBtn", "optionsBtn", "pcQuitBtn"]
        assert buttons[-1].get("composite") == "pcQuitBtn" and not buttons[-1].get("onSelect")
        assert 'pathAndFilename="screens/front_end/pc_main.xml"' in (gui / "gui_composite_groups.xml").read_text()
        page = ET.parse(pages / "pc_main.xml")
        quit_button = page.find("./DrawLayer/*[@shortName='pcQuitBtn']")
        assert quit_button.get("position") == "284, 514"
        assert quit_button.find("./*[@shortName='label']").get("textTag") == "PCQUIT"
    graphics = ET.fromstring((pages / "pc_video.xml").read_bytes())
    menu = screens.find(f"menu[@name='{video}']")
    check_row(graphics, menu, "pcDistance", distances)
    for name, values in (("pcLod", lods), ("pcShadows", lods), ("pcShadowRes", shadow_sizes)):
        widget = check_row(graphics, menu, name, values)
        assert widget.find("./*[@shortName='sliderThumb']") is None
        bar = widget.find("./*[@shortName='selectListBar']")
        assert bar.get("template") == ("selectListBarIG" if pause else "selectListBar")
    check_row(graphics, menu, "pcRenderer", ["DIRECT3D 12", "DIRECT3D 11", "VULKAN"])
    check_row(graphics, menu, "pcResolution", modes)
    check_row(graphics, menu, "pcAspect", aspect_ids)
    # Keyboard traversal follows the four columns, including Brightness.
    rows = menu.findall("list")
    assert [row.get("name") for row in rows[1:]] == [
        "pcCap", "pcVsync", "pcTiming",
        "pcRenderer", "pcWindow", "pcResolution", "pcAspect",
        "pcScale", "pcMsaa", "pcFilter", "pcFov",
        "pcLod", "pcDistance", "pcShadows", "pcShadowRes"]
    for i, row in enumerate(rows):
        node = graphics.find(f".//*[@shortName='{row.get('composite')}']")
        x, y = map(int, node.get("position").split(","))
        assert (x, y) == (137 + 273 * (i // 4), 310 + 66 * (i % 4)) and y + 66 <= 615, row.get("name")
        if i:  # Brightness is the original TU1 row.
            check_text_order(node)
    # Keep the full brightness ramp inside the title stripe, clear of the stats ticker.
    header = graphics.find(".//*[@template='candyCaneIG']" if pause else ".//*[@template='FECandyCane']")
    assert header.get("position") == "0, -220"
    gradient = graphics.find(".//*[@shortName='gradientBG']/..")
    gx, gy = map(int, gradient.get("position").split(","))
    w, h = map(int, gradient.find("./*[@shortName='gradientBG']").get("size").split(","))
    assert gradient.find("./*[@shortName='gradientPic']").get("size") == "300, 27"
    assert w >= 300 and 518 <= gx - w/2 and gx + w/2 <= 1118
    assert h >= 27 and 141 <= gy - h/2 and gy + h/2 <= 171
    if not pause:
        dx, dy = map(int, gradient.find("./*[@shortName='FULLBG']").get("position").split(","))
        assert (gx + dx, gy + dy) == (0, -50)
    controls = ET.fromstring((pages / "pc_controls.xml").read_bytes())
    menu = screens.find(f"menu[@name='{keys}']")
    reticle = check_row(controls, menu, "pcReticle", sizes)
    position = check_row(controls, menu, "pcReticlePos", positions)
    assert position.find("./*[@shortName='sliderThumb']") is None
    assert position.find("./*[@shortName='selectListBar']").get("template") == ("selectListBarIG" if pause else "selectListBar")
    for part in ("sliderTrack", "sliderThumb"):
        assert reticle.find(f"./*[@shortName='{part}']").get("texture") == texture
    rows = menu.findall("list")
    assert len(rows) == 24
    assert [row.get("name") for row in rows[3:5]] == ["pcReticle", "pcReticlePos"]
    for i, row in enumerate(rows):
        widget = controls.find(f".//*[@shortName='{row.get('composite')}']")
        check_text_order(widget)
        x, y = map(int, widget.get("position").split(","))
        assert (x, y) == (137 + 273*(i // 6), 214 + 66*(i % 6)) and y + 66 <= 615
    for name, key in (("pcReload", "R"), ("pcActivate", "E"), ("pcGrenade", "G"),
                      ("pcAdrenaline", "1"), ("pcExplosive", "2"), ("pcAirstrike", "3"), ("pcPulse", "4")):
        row = menu.find(f"list[@name='{name}']")
        assert row.get("composite") == name
        assert [e.get("textTag") for e in row] == [f"PCKEY{ord(key)}", "PCKEYWAIT"]
    thumb = reticle.find(".//AnimationClip[@type='mutable'][@entryID='pcReticle']")
    assert thumb.get("sectionID") == "pcControls"
    assert [(k.get("time"), k.get("position")) for k in thumb] == [("50", "25, 62"), ("150", "200, 62")]
for lang in ("english", "french", "german", "italian", "spanish"):
    table = (gui / LANGUAGE / f"language_{lang}.lng").read_bytes()
    labels = {key: text for key, text, _ in entries(table)}
    assert labels["PCRESOLUTION_0"] and labels["PCASPECT_0"] and "16:9" in labels["PCASPECT_1"]
    assert (labels["PCASPECT_0"] == "MATCH DISPLAY") == (lang == "english"), lang
    assert tuple(labels[f"PCASPECT_{i}"] for i in aspect_ids[2:]) == ratios, lang
    for i, (width, height) in enumerate(modes[1:], 1):
        assert labels[f"PCRESOLUTION_{i}"] == f"{width} x {height}", (lang, width, height)
    assert labels["PCACTIVATE"] and (labels["PCACTIVATE"] == "ACTIVATE") == (lang == "english"), lang
    assert all(labels[key] for key in ("PCADRENALINE", "PCEXPLOSIVE", "PCAIRSTRIKE", "PCPULSE"))
    if lang == "english":
        assert "D-PAD" not in (labels["TUTORIAL_OSB_DESC"] + labels["TUTORIAL_USE_OSB_2"]).upper()
    assert labels["PCQUIT"] and (labels["PCQUIT"] == "QUIT TO DESKTOP") == (lang == "english"), lang
    for key, values in (("PCDISTANCE", distances), ("PCRETICLE", sizes)):
        assert labels[key] and all(labels[f"{key}_{i}"] == f"{v}%" for i, v in enumerate(values)), (key, lang)
    levels = tuple(labels[f"PCLOD_{i}"] for i in range(len(lods)))
    assert labels["PCRETICLEPOS_0"] == levels[0], lang
    for key, text in (("PCRETICLEPOS", "RETICLE POSITION"), ("PCRETICLEPOS_1", positions[1])):
        assert labels[key] and (labels[key] == text) == (lang == "english"), lang
    assert labels["PCRENDERER"] and tuple(labels[f"PCRENDERER_{i}"] for i in range(3)) == (
        "DIRECT3D 12", "DIRECT3D 11", "VULKAN"), lang
    assert labels["PCLOD"] and all(levels) and len(set(levels)) == len(lods), lang
    assert tuple(labels[f"PCSHADOWS_{i}"] for i in range(3)) == levels, lang
    for i, side in enumerate(shadow_sizes):
        assert labels[f"PCSHADOWRES_{i}"] == f"{side} x {side}", (lang, side)
    for key, caption in (("PCSHADOWS", "SHADOW DISTANCE"), ("PCSHADOWRES", "SHADOW RESOLUTION")):
        assert labels[key] and (labels[key] == caption) == (lang == "english"), (key, lang)
    if lang == "english":
        assert labels["PCLOD"] == "LEVEL OF DETAIL" and levels == lods
    else:
        assert labels["PCLOD"] != "LEVEL OF DETAIL" and levels[1:] != lods[1:], lang
# CompositeKeyed reads its value through a separate lookup on the starting weapon.
assert call(0x82D6A330) == 0x821DDA38 and word(0x82D6A334) == 0x546B063E
fps_hooks = tomllib.loads((root / "config/fps.toml").read_text())["hook"]
keyed = [h for h in fps_hooks if h["at"] == 0x82D6A334]
assert len(keyed) == 1 and keyed[0]["call"] == "BodycountKeyedReticle"
assert keyed[0]["regs"] == ["r1", "r3", "r31"] and not keyed[0].get("after")

# Scaling must be below the projected aim point, so resizing cannot move it.
for name in ("genericXhair", "targetXhair", "shotgunXhair"):
    xml = ET.fromstring((gui / "composite_groups/hud/crosshairs" / f"{name}.xml").read_bytes())
    if name == "shotgunXhair":
        aim = xml.find("./CompositeKeyed[@shortName='shotgunXhair'][@entryID='verticalOffset']")
        group = aim.find("./Children/CompositeKeyed[@sectionID='pcControls'][@entryID='pcReticle']")
        clip = group.find("./AnimationClip[@type='mutable']")
        arcs = group.findall(".//CompositeKeyed[@entryID='visualInaccuracy']")
        assert {a.get("shortName") for a in arcs} == {"leftBroken", "rightBroken"}
    else:
        aim = xml.find(f"./AgcComposite[@shortName='{name}']")
        assert aim.find("./AnimationClip[@entryID='verticalOffset']") is not None
        group = aim.find("./AgcComposite[@shortName='pcReticleScale']")
        assert group.find("./AgcComposite[@shortName='curvesUnitAlpha']") is not None
        clip = group.find("./AnimationClip[@sectionID='pcControls'][@entryID='pcReticle']")
    assert [(k.get("time"), k.get("scale")) for k in clip] == [("50", "0.5, 0.5"), ("150", "1.5, 1.5")]
print("Renderer, distance, detail, shadow and reticle options checked in front end, pause, five languages and all three HUD reticles")
