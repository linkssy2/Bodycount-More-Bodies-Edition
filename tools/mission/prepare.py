"""Prepare Bodycount TU1's local Africa mission 1 overlay from the original disc."""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from menu.extract import DISC, ROOT, PC, decompress, segment

NAME = "x360_000.040"
SOURCE = "3531fcb472a0c8ab32d814d4d30a453f94917aa24177b946c309b0532ad7068d"
OUTPUT = "b64b375b87739993c6a1739831403da54f08838e46b69240bc939fcc690694bb"
# Third independent 128 KiB LZSS block in the mission fragment at 3410338.
START, END = 3462035, 3489182


def move_cleanup(block):
    def actions(proxy):
        entity = b'<i name="Tr_Proxy_M01_' + proxy + b'" template="trigger_proxy">'
        begin = block.index(entity)
        end = block.index(b"</i>", begin)
        tag = b'<v name="onTriggered" type="dstring">'
        start = block.index(tag, begin, end) + len(tag)
        return start, block.index(b"</v>", start, end)

    # All three city gates call the first proxy. Keep the airstrike sequence,
    # other pier groups and the grenade tutorial's own death events intact.
    city, city_end = actions(b"CityStreetsStart")
    pier, pier_end = actions(b"KillPierAI")
    moved = [b"Spwn_M01_PierConflictFighting_Militia2" + suffix + b":kill"
             for suffix in (b"", b"_1", b"_5", b"_6")]
    keep = block[pier:pier_end].split(b",")
    for action in moved:
        if keep.count(action) != 1 or action in block[city:city_end]:
            raise ValueError("Unexpected pier or city cleanup actions")
        keep.remove(action)
    return block[:city] + b",".join(moved) + b"," + block[city:pier] + b",".join(keep) + block[pier_end:]


def shift_airstrike(data):
    # The stock barrage can kill every defender on a retry. Move its path
    # four metres left without changing the five charges or their timing.
    start, end = 3815083, 3841368
    block = decompress(data, start, end)
    begin = block.index(b'<i name="Airstrike_M01_EnterCity1_2" template="airstrike">')
    stop = block.index(b"</i>", begin)
    strike = block[begin:stop]
    if strike.count(b"-14.70819,23.76448,46.26876,1") != 2:
        raise ValueError("Unexpected pier airstrike transforms")
    expected = block[:begin] + strike.replace(b"-14.70819", b"-18.70819") + block[stop:]

    # One LZSS literal supplies the X digit in both world and local transforms.
    literal = 3826621
    result = data[:literal] + b"8" + data[literal + 1:]
    if decompress(result, start, end) != expected:
        raise ValueError("Unexpected changes in the airstrike block")
    return result


def pack(block):
    def match(pos):
        # Allow a match to overlap the bytes being copied, as the ring buffer does.
        for length in range(min(18, len(block) - pos), 2, -1):
            src = block.rfind(block[pos:pos + length], max(0, pos - 4096), pos + length - 1)
            if src >= 0:
                return length, src
        return 1, 0

    result = bytearray()
    pos = 0
    # Greedy coding overflows this specific NeFS slot by two bytes. The first
    # three longer matches one byte ahead bring it to exactly the original size.
    lookaheads = 3
    while pos < len(block):
        flags = len(result)
        result.append(0)
        for bit in range(8):
            if pos == len(block):
                break
            length, src = match(pos)
            if lookaheads and 2 < length < 17 and match(pos + 1)[0] > length + 1:
                length = 1
                lookaheads -= 1
            if length == 1:
                result[flags] |= 1 << bit
                result.append(block[pos])
            else:
                offset = (src + 0xFEE) & 4095
                result.extend((offset & 255, (offset >> 4 & 240) | (length - 3)))
            pos += length
    return result


def main():
    data = segment(DISC / NAME, SOURCE)
    block = move_cleanup(decompress(data, START, END))
    packed = pack(block)
    if len(block) != 0x20000 or len(packed) != END - START or decompress(packed, 0, len(packed)) != block:
        raise ValueError("Mission block did not round-trip at its original size")
    cleanup_only = data[:START] + packed + data[END:]
    result = shift_airstrike(cleanup_only)
    if sha256(result).hexdigest() != OUTPUT:
        raise ValueError("Unexpected mission overlay contents")
    path = PC / "mission" / NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(result)
    elif path.read_bytes() != result:
        # Only upgrade the exact previous overlay generated from this disc.
        with TemporaryDirectory(dir=path.parent) as temp:
            staged = Path(temp) / NAME
            staged.write_bytes(result)
            if path.read_bytes() != cleanup_only:
                raise FileExistsError(f"Refusing to overwrite different contents in {path}")
            staged.replace(path)
    print(f"{len(result):7} {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
