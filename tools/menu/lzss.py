"""Decode compressed NeFS chunks for the local PC overlays and shader compiler."""
import struct


def decompress(data, start, end, *, language=False):
    """NeFS LZSS restarts its 4096-byte dictionary every 128 KiB of output."""
    result = bytearray()
    target = None
    while start < end:
        ring = bytearray(b' ' * 4096)
        cursor = 0xFEE
        boundary = len(result) + 0x20000
        while start < end and len(result) < boundary:
            flags = data[start]
            start += 1
            for bit in range(8):
                if start == end:
                    break
                if flags & (1 << bit):
                    value = data[start]
                    start += 1
                    result.append(value)
                    ring[cursor] = value
                    cursor = (cursor + 1) & 4095
                else:
                    if start + 2 > end:
                        raise ValueError('Truncated LZSS token')
                    offset = data[start] | ((data[start + 1] & 240) << 4)
                    length = (data[start + 1] & 15) + 3
                    start += 2
                    for i in range(length):
                        value = ring[(offset + i) & 4095]
                        result.append(value)
                        ring[cursor] = value
                        cursor = (cursor + 1) & 4095
                if language and target is None and len(result) >= 8:
                    target = struct.unpack_from('>I', result, 4)[0]
                if len(result) == target or len(result) == boundary:
                    break
            if len(result) == target:
                if start != end:
                    raise ValueError('Unexpected trailing language data')
                return bytes(result)
    if language:
        raise ValueError('Incomplete language file')
    return bytes(result)
