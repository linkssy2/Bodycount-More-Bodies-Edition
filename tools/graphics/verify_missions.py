"""Verify TU1 Bodycount Mode's profile scan and mission row cutoff."""
from pathlib import Path
import struct
import tomllib

root = Path(__file__).resolve().parents[2]
game = tomllib.loads((root / "config/game.toml").read_text())
assert "mission_select.toml" in game["includes"]
hooks = tomllib.loads((root / "config/mission_select.toml").read_text())["hook"]
assert hooks == [{"at": 0x82D77310, "call": "BodycountMissionSelect", "regs": ["r6", "r22"]}]
with (root / "out/tu.bin").open("rb") as image:
    base, entry = struct.unpack("<II", image.read(8))
    assert (base, entry) == (0x82000000, 0x82304E28)
    for pc, opcode in (
        (0x82D7726C, 0x3AC0FFFF),  # r22 starts at -1
        (0x82D772E4, 0x896B0194),  # read profile completion byte
        (0x82D772FC, 0x7CD63378),  # record completed mission index
        (0x82D77300, 0x38C60001),  # advance r6
        (0x82D77308, 0x2F060011),  # scan up to 17 missions
        (0x82D77310, 0x3B000001),  # start populating rows
        (0x82D77374, 0x7D5EB010),  # compare row index against r22
        (0x82D77414, 0x2F1E0011),  # stop after 17 rows
    ):
        image.seek(8 + pc - base)
        assert struct.unpack(">I", image.read(4))[0] == opcode, f"Unexpected TU1 instruction at {pc:08X}"
print("Bodycount Mode mission list verified against TU1")
