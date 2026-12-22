"""Compare TU1 Xbox kernel call thunks and address imports against host sources."""
from pathlib import Path
from collections import Counter
import argparse
import re
import struct

ROOT = Path(__file__).resolve().parents[2]


def imports():
    data = (ROOT / 'assets/update/default.xex').read_bytes()
    word = lambda offset: struct.unpack_from('>I', data, offset)[0]
    headers = dict(struct.iter_unpack('>II', data[24:24 + 8 * word(20)]))
    assert word(headers[0x3FF] + 4) == 0, "Expected normalized Bodycount XEX"
    base = headers[0x10201]
    table = headers[0x103FF]
    cursor = table + 12 + word(table + 4)
    names = [s for s in data[table + 12:cursor].split(b'\0') if s]
    for _ in range(word(table + 8)):
        count = struct.unpack_from('>H', data, cursor + 0x26)[0]
        if names[data[cursor + 0x25]] == b'xboxkrnl.exe':
            for offset in range(cursor + 0x28, cursor + 0x28 + count * 4, 4):
                address = word(offset)
                value = word(word(8) + address - base)
                yield address, value >> 24, value & 0xFFFF
        cursor += word(cursor)


def exports(root):
    for folder in ('sdk/runtime', 'src/common'):
        for path in (root / folder).rglob('*.cpp'):
            for kind, number, name in re.findall(r'^KERNEL_(DATA|EXPORT)\(\s*(\w+)\s*,\s*(\w+)',
                                                  path.read_text(encoding='utf-8'), re.M):
                yield int(number, 0), (kind, name, path.relative_to(root))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', type=Path, help='Check the matching build against its startup log')
    args = parser.parse_args()
    log = args.log.read_text(encoding='utf-8', errors='replace') if args.log else ''
    mapped = re.findall(r'\{"xboxkrnl.exe", (\d+)\}', (ROOT / 'generated/game/ppc_func_mapping.cpp').read_text())
    records = list(imports())
    thunks = [n for _, kind, n in records if kind == 1]
    assert len(thunks) == 177 and Counter(map(int, mapped)) == Counter(thunks)
    host = dict(exports(ROOT))
    for kind, label in [(1, 'function thunks'), (0, 'address imports')]:
        selected = [(address, number) for address, typ, number in records if typ == kind]
        missing = [(a, n) for a, n in selected if n not in host or (kind and host[n][0] != 'EXPORT')]
        print(f'{len(selected)} kernel {label}, {len(missing)} unbound')
        for a, n in missing:
            print(f'  0x{a:08X} ordinal 0x{n:X}')
        if args.log:
            suffix = 'is not implemented' if kind else 'has no export for its variable'
            logged = re.findall(r'imports: xboxkrnl\.exe 0x([0-9A-F]+) ' + suffix, log)
            assert 'imports: variables bound' in log
            assert Counter(int(n, 16) for n in logged) == Counter(n for a, n in missing), label
    variables = [(a, n) for a, k, n in records if k == 0 and n not in thunks]
    print('Kernel data imports')
    assert len(variables) == 15 and (0x820009AC, 0x1BF) in variables
    for a, n in variables:
        assert n in host and host[n][0] == 'DATA', f'Unbound kernel variable 0x{n:X}'
        print(f'  0x{a:08X} ordinal 0x{n:X} {host[n][1]}')
