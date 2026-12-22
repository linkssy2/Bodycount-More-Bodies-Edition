"""Offline Bodycount TU1 switch and pointer-table checks. Run after codegen."""
from bisect import bisect_right
from pathlib import Path
import re
import struct
import tomllib

if not __debug__:
    raise SystemExit("Run without -O to enable checks")
root = Path(__file__).resolve().parents[1]
image = (root / "out/tu.bin").read_bytes()
base, entry = struct.unpack_from("<II", image)
assert (base, entry) == (0x82000000, 0x82304E28)
image = memoryview(image)[8:]
config = tomllib.loads((root / "config/game.toml").read_text())
switches = {s["at"]: s["targets"] for s in config["switch"]}
assert len(config["switch"]) == len(switches) == 4
mapping = (root / "generated/game/ppc_func_mapping.cpp").read_text()
mapped = {int(x, 16) for x in re.findall(r"\{0x([0-9A-F]{8})u, sub_\1, __imp__sub_\1\}", mapping)}
starts = sorted(mapped)


def word(pc):
    return struct.unpack_from(">I", image, pc - base)[0]


def check(pc, *ops):
    for op in ops:
        assert word(pc) == op, f"{pc:08X} expected {op:08X}, got {word(pc):08X}"
        pc += 4


def address(hi, lo):
    # lis followed by addi with signed low half
    assert word(hi) >> 26 == 15 and word(lo) >> 26 == 14
    return ((word(hi) & 65535) << 16) + struct.unpack_from(">h", image, lo + 2 - base)[0]


def verify_switch(pc, table, origin, count, unit="H", scale=1):
    check(pc - 8, 0x7D8C0214, 0x7D8903A6, 0x4E800420)  # add, mtctr, bctr
    offsets = struct.unpack_from(f">{count}{unit}", image, table - base)
    targets = {origin + x * scale for x in offsets}
    assert sorted(switches.pop(pc)) == sorted(targets), f"{pc:08X} targets differ from {table:08X}"
    # Switch targets are local labels inside the mapped function.
    i = bisect_right(starts, pc)
    for target in targets:
        assert starts[i - 1] <= target < starts[i] and target % 4 == 0 and word(target), f"{target:08X}"
    print(f"{pc:08X} table {table:08X} base {origin:08X}, {count} entries, {len(targets)} local targets")


# The unsigned compare and branch guard each index before the halfword load.
for pc, guard, reg, branch, op in (
    (0x828482DC, 0x82848254, 9, 0x8284825C, 0x419900BC),
    (0x828EAEFC, 0x828EABC4, 29, 0x828EABC8, 0x41990078),
    (0x82981C00, 0x82981BD0, 11, 0x82981BD4, 0x40990008),
):
    assert word(guard) >> 16 == 0x2B00 | reg
    check(branch, op)
    check(pc - 32, 0x5400083C | (reg << 21))  # slwi r0, index, 1
    check(pc - 24, 0x7C0C022E)  # lhzx r0, r12, r0
    verify_switch(pc, address(pc - 36, pc - 28), address(pc - 20, pc - 16), (word(guard) & 65535) + 1)

# Command-buffer producer emits tags 0..8. The six-bit mask alone is not a bound.
tags = {word(p) & 65535 for p in range(0x822E8004, 0x822E8094, 4) if word(p) >> 16 == 0x3880}
assert tags == set(range(9))
check(0x822E5BFC, 0x554906BE, 0x2B09003E, 0x41980050)  # 62, 63 handled before dispatch
check(0x822E81D0, 0x552A06BE)
check(0x822E81DC, 0x7C0C50AE, 0x5400103A)  # lbzx, slwi by 2
table = address(0x822E81D4, 0x822E81D8)
following = address(0x82301634, 0x8230163C)
check(0x82301640, 0x7C0C022E)
assert following == table + 16 and not any(image[table + 9 - base:following - base])
verify_switch(0x822E81F8, table, address(0x822E81E4, 0x822E81EC), 10, "B", 4)
print("  Producer tags 0..8 plus zero-offset fallback. Separate halfword table at 82108D10.")
print("  No local range check proves every incoming patch uses a producer tag.")


def pointers(pc, table, count, stride, offset, nulls):
    values = [word(table + n * stride + offset) for n in range(count)]
    assert [i for i, x in enumerate(values) if not x] == nulls, f"{pc:08X} unexpected NULL slots"
    targets = set(values) - {0}
    missing = targets - mapped
    assert not missing, f"{pc:08X} unmapped " + " ".join(f"{x:08X}" for x in sorted(missing))
    print(f"{pc:08X} bctr table {table:08X}, {count} rows stride {stride} +{offset}, NULL slots {nulls}")
    if targets:
        print(f"  {len(targets)} distinct mapped functions", *(f"{x:08X}" for x in sorted(targets)))


# The three tail dispatches load full pointers, not offsets to local switch labels.
assert {0x8273DEC8, 0x829EB070, 0x82C086D0} <= mapped
check(0x8273DE90, 0x3D608326, 0x38A00040, 0x386BDB80, 0x38800000, 0x4BBC5581)
check(0x8273DEC8, 0x546B063E, 0x3D008326, 0x312BFFFF, 0x38C8DB80, 0x7CE95910,
      0x7D485378, 0x54EB1838, 0x7CA32B78, 0x7C8B2214, 0x548B103A, 0x7D4B302E, 0x7D4903A6, 0x4E800420)
table = address(0x8273DECC, 0x8273DED4)
assert table == address(0x8273DE90, 0x8273DE98)
pointers(0x8273DEF8, table, 16, 4, 0, list(range(16)))
print("  Clear of 64 bytes at 8273DE90. Index = 8 * bool(r3 & 255) + r4.")
print("  r4 must be 0..7 within each bank. Runtime writes and caller bounds unverified.")

check(0x829EB070, 0x3D60820C, 0x1D44000C, 0x396B22B0, 0x396B0008, 0x7D6A582E, 0x7D6903A6, 0x4E800420)
table = address(0x829EB070, 0x829EB078)
end = address(0x829FC4A8, 0x829FC4C4)
assert end - table == 48 * 12 and image[end - base:end - base + 4] == b"e:\\x"
assert word(word(table + 4 * 12)) == 0x45490000  # EI
pointers(0x829EB088, table, 48, 12, 8, [4])
print("  48 inferred from the following path at 820C24F0. No local bound or NULL guard for r4 (EI = 4).")

check(0x82C086D0, 0x3D60820F, 0x81430000, 0x396BC938, 0x1D2A003C, 0x390B0028, 0x7CE9402E, 0x7CE903A6, 0x4E800420)
table = address(0x82C086D0, 0x82C086D8)
assert address(0x82C086F0, 0x82C086F8) == table
check(0x82C086FC, 0x39690034)
check(0x82C0870C, 0x396B003C, 0x3909073C, 0x394A0001, 0x7F0B4000, 0x4099FFE4)
assert all(word(table + 60 * n) == n for n in range(31))
pointers(0x82C086EC, table, 31, 60, 40, [])
print("  Adjacent scan at 82C08700 uses +52..+1852 inclusive, step 60. IDs 0..30, no local guard on *(r3).")

# Match the TU1 save hooks to the allocation, size output, and XEnumerate call.
hooks = {h["at"]: h for h in config["hook"]}
for pc, alloc, offset, part, func in [
    (0x8241D8EC, 0x8241D88C, 88, 24, "BodycountSaveListSize"),
    (0x8243991C, 0x824398A4, 292, 25, "BodycountSaveLookupSize"),
]:
    check(alloc, 0x1C8B0134)  # mulli r4,r11,308
    check(pc - 36, 0x39010000 | offset)  # addi r8,r1,offset
    check(pc, 0x38A00004)
    check(pc + 8, 0x48000001 | (0x827FE7A0 - pc - 8))
    h = hooks[pc]
    assert h["call"] == func and h["after"] and h["regs"] == ["r1", "r5"]
    code = (root / f"generated/game/ppc_recomp.{part}.cpp").read_text()
    site = code.index(f"// {pc:08X} ")
    assert f"{func}(ctx, base); r1 = ctx.r[1]; r5 = ctx.r[5];" in code[site:site+220]
    print(f"{pc:08X} {func} uses the enumerator size at stack +{offset}")
