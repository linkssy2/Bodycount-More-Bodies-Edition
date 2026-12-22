"""Read Bodycount TU1's Xenos shaders from the player's verified game files."""
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from menu.lzss import decompress

# Compressed NeFS ranges containing the shader libraries, in recipe index order.
LIBRARIES = {
    '000': ((0x82F2B, 0x9BEE7), (0x1B9204, 0x207A48), (0x2142DA, 0x214878)),
    '003': ((0x6137DA, 0x62FBAA),),
    '010': ((0x18058B, 0x194827),),
}


def _containers(data):
    # Matches ReadContainer in sdk/runtime/xdk/d3d9.cpp. The physical block
    # follows the virtual header and can contain constants before the code.
    for header in re.finditer(rb'\x10\x2a\x11[\x00\x01\x21]', data):
        start = header.start()
        if start + 28 > len(data):
            raise ValueError('Truncated Bodycount shader header')
        virtual, physical, info = struct.unpack_from('>II12xI', data, start + 4)
        block = start + virtual
        if info + 8 > virtual or block + physical > len(data):
            raise ValueError('Invalid Bodycount shader container')
        offset, size = struct.unpack_from('>II', data, start + info)
        if not size or size % 12 or offset + size > physical:
            raise ValueError('Invalid Bodycount shader code')
        words = struct.unpack_from(f'>{size // 4}I', data, block + offset)
        stage = 0 if data[start + 3] & 1 else 1  # gpu::ShaderStage
        yield stage, struct.pack(f'<{len(words)}I', *words)


def shader_inputs(assets: Path) -> list[tuple[int, bytes]]:
    """Return unique (stage, little-endian microcode) pairs in stable order."""
    shaders = {}
    for part, ranges in LIBRARIES.items():
        data = (assets / 'disc/data_x360/NeFS' / f'x360_000.{part}').read_bytes()
        for start, end in ranges:
            if len(data) < end:
                raise ValueError(f'Truncated shader library in x360_000.{part}')
            shaders.update(dict.fromkeys(_containers(decompress(data, start, end))))
    shaders.update(dict.fromkeys(_containers((assets / 'update/default.xex').read_bytes())))
    if len(shaders) != 1167:
        raise ValueError('Unexpected shader library for Bodycount TU1')
    return list(shaders)
