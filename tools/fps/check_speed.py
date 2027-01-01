"""Check the TU1 time source and optionally compare live player time with elapsed time."""
import argparse
from pathlib import Path
import re
import struct
import tomllib

if not __debug__:
    raise SystemExit("Run without -O to enable checks")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("logs", nargs="*", type=Path, help="Archived player timing logs from an instrumented run")
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
image = (root / "out/tu.bin").read_bytes()
base, entry = struct.unpack_from("<II", image)
assert (base, entry) == (0x82000000, 0x82304E28)


def check(pc, *words):
    assert struct.unpack_from(f">{len(words)}I", image, 8 + pc - base) == words, f"TU1 mismatch at {pc:08X}"


check(0x82B9528C, 0xC82A0118, 0x4BBDBA11, 0x38800003, 0x807D0A2C, 0x4BBDBA15)
assert struct.unpack_from(">d", image, 8 + 0x108E88)[0] == 1 / 30
check(0x82772E44, 0x2F0B0001, 0x419A006C)  # mode 1 -> elapsed time
check(0x82772EC0, 0x4BA780A1, 0xFC0107F2)  # timer and time scale
check(0x82772EE4, 0xD81F0028)  # store capped value
hooks = {
    "speed": [
        (0x82B95298, 0x807D0A2C, "BodycountRealtime"),
        (0x825FFFF4, 0xFF006000, "BodycountPhysicsRate"),
        (0x82D99650, 0xD0040000, "BodycountRadarLoop"),
        (0x82AECCAC, 0x817F0004, "BodycountMissingRadarMarker"),
        (0x82AECEB0, 0xEF20CB7A, "BodycountRadarSweep"),
        (0x82DB6AD0, 0x10006B2E, "BodycountCloudStep"),
        (0x82B9329C, 0xD11F0484, "BodycountCameraProgress"),
    ],
    "look": [
        (0x8268C4A4, 0x38210080, "BodycountViewDistance"),
        (0x8269E744, 0x81760004, "BodycountScriptedZones"),
        (0x8269E93C, 0x817E0000, "BodycountScriptedZoneList"),
        (0x82DC0594, 0x554B063E, "BodycountMeshDetail"),
        (0x82DBDF18, 0x81630094, "BodycountMeshDetail"),
        (0x82DB4914, 0xD1810060, "BodycountFlareCoverage"),
        (0x82DA2594, 0x4BFFE5ED, "BodycountShadowDistance"),
        (0x82DB4BE4, 0x17B9FC75, "BodycountFlareHistory"),
        (0x82D2FF04, 0x817C0100, "BodycountLookInput"),
        (0x82B7D21C, 0x4BFE8745, "BodycountLookAngles"),
        (0x82CB4AF8, 0xED6CF824, "BodycountYawDelta"),
        (0x82624DCC, 0xEC2D0072, "BodycountYawStep"),
        (0x82B7E514, 0xEC095ABA, "BodycountBobStep"),
        (0x82B686EC, 0x4BB7EFED, "BodycountFieldOfView"),
        (0x82C58684, 0x4BEC6EBD, "BodycountMuzzleSource"),
        (0x82B37404, 0x111F49C7, "BodycountMuzzleSprite"),
        (0x82B329EC, 0x11ABC0C3, "BodycountMuzzleMesh"),
        (0x82B34180, 0x817E0670, "BodycountAimPitch"),
        (0x82B89CC4, 0x80780100, "BodycountAimZoom"),
        (0x82B89FB8, 0xD0010050, "BodycountReticleOffset"),
        (0x82D55D08, 0x1A01CF31, "BodycountHudRotationIn"),
        (0x82D55E98, 0x18E15F34, "BodycountHudRotationOut"),
        (0x82D5624C, 0x1A60AF35, "BodycountHudRotationIn"),
        (0x82D563C8, 0x1AE0FF35, "BodycountHudChildRotationOut"),
    ],
    "particles": [
        (0x8229AD84, 0x10014AEE, "BodycountParticleJob"),
        (0x8229A74C, 0x14149931, "BodycountParticleInline"),
    ],
    "ragdoll": [
        (0x82BABFE0, 0x19A0EE71, "BodycountRootMotionLength"),
        (0x82C68268, 0x15AECA75, "BodycountDirectionCosine"),
        (0x82B4AA90, 0x7D8802A6, "BodycountRagdollTime"),
        (0x82B39778, 0x2B0B000A, "BodycountRagdollSample"),
        (0x82B397AC, 0x917F04F8, "BodycountRagdollMotion"),
        (0x82B4A32C, 0x917F0504, "BodycountRagdollLifetime"),
        (0x82B4A46C, 0x917F04FC, "BodycountRagdollDelay"),
    ],
    "audio": [
        (0x82B557D8, 0x4BBE5789, "BodycountWakeMixer"),
        (0x82B74364, 0x2F030000, "BodycountStreamDrain"),
        (0x82B743FC, 0x2F030000, "BodycountStreamDrain"),
        (0x82B52ECC, 0x817F0154, "BodycountStreamSubmit"),
    ],
}
includes = tomllib.loads((root / "config/game.toml").read_text())["includes"]
for name, entries in hooks.items():
    assert f"{name}.toml" in includes
    cfg = tomllib.loads((root / f"config/{name}.toml").read_text())
    assert [(x["at"], x["call"]) for x in cfg["hook"]] == [(pc, call) for pc, _, call in entries], name
    for pc, word, _ in entries:
        check(pc, word)
print("TU1 mode 3 sets a fixed 1/30 s. Mode 1 uses the scaled, capped guest timer.")

pattern = re.compile(r"speed: (\d+) player ticks, ([0-9.]+) simulated / ([0-9.]+) elapsed")
for path in args.logs:
    windows = pattern.findall(path.read_text(encoding="utf8", errors="replace"))
    if len(windows) < 3:
        raise SystemExit(f"{path}: need at least three full seconds of active play")
    totals = {}
    for ticks, sim, elapsed in windows:
        rate = int(ticks) / float(elapsed)
        band = "under 45" if rate < 45 else "45-75" if rate <= 75 else "76-500" if rate <= 500 else "over 500"
        row = totals.setdefault(band, [0, 0., 0.])
        row[0] += int(ticks)
        row[1] += float(sim)
        row[2] += float(elapsed)
    for band, (ticks, sim, elapsed) in totals.items():
        print(f"{path} {band} ticks/s: {ticks / elapsed:.2f} Hz, {sim:.4f} s / {elapsed:.4f} s = {sim / elapsed:.4f}x")
        if abs(sim / elapsed - 1) > 0.05:
            raise SystemExit("Player time differs from elapsed time by over 5%")
