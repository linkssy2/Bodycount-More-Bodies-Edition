"""Verify TU1's autoload contract and, optionally, a saveio trace from a restart."""
import argparse
from pathlib import Path
import re
import struct

if not __debug__:
    raise SystemExit("Run without -O to enable checks")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--log', type=Path, help='Restart log with saveio instrumentation')
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
image = (root / 'out/tu.bin').read_bytes()
base, entry = struct.unpack_from('<II', image)
assert (base, entry) == (0x82000000, 0x82304E28)


def check(pc, *expected):
    actual = struct.unpack_from(f'>{len(expected)}I', image, 8 + pc - base)
    assert actual == expected, f'Unexpected TU1 instructions at {pc:08X}'


# XContentCreate returns ERROR_IO_PENDING. XGetOverlappedResult copies
# InternalHigh to the caller's output word and returns InternalLow.
check(0x82439F84, 0x483C5695, 0x2B0303E5, 0x409A0014)
check(0x82304104, 0x817F0004, 0x917E0000, 0x807F0000)
# Call with &overlapped, &disposition, FALSE. Either nonzero status or
# disposition != 2 branches to error 5 before the file read loop.
check(0x8243A00C, 0x38A00000, 0x91610050, 0x38810050, 0x386100D0, 0x4BECA075,
      0x2B030000, 0x409A0120, 0x81610050, 0x2B0B0002, 0x409A0114)
check(0x8243A144, 0x3BA00005)
sdk = root / 'sdk/runtime/xam'
content = (sdk / 'content.cpp').read_text()
xam = (sdk / 'xam.cpp').read_text()
assert 'kOpened = 2;' in content and 'reported = exists ? kOpened : kCreated;' in content
assert 'if (a[4]) W32(a[4], reported);' in content
assert 'return Complete(overlapped, kErrorSuccess, reported);' in content
assert 'kLength = 0x4;' in xam and 'W32(overlapped + kLength, length);' in xam
print('TU1 8243A02C requires disposition 2. SDK supplies it to both outputs.')

if args.log:
    trace = args.log.read_text(encoding='utf-8', errors='replace')
    # Stop at the first write so a later read of newly-created saves cannot pass.
    trace = re.split(r'saveio: \S+ write ', trace, maxsplit=1)[0]
    pre, link, post = trace.partition('AUTOLOAD: ->')
    assert link and 'status 00000000 disposition 2' in pre, 'Missing existing AUTOLOAD mount'
    for section, filename, size in ((pre, 'SAVE:\\SystemFile', 4108),
                                    (post, 'AUTOLOAD:\\SystemFile', 4108),
                                    (post, 'AUTOLOAD:\\PROFILE', 4108),
                                    (post, 'AUTOLOAD:\\GAMESAVE', 287008)):
        reads = re.findall(r'saveio: ' + re.escape(filename) + r' read pos (\d+) len (\d+) n (\d+) ', section)
        total = 0
        for pos, length, n in reads:
            assert int(pos) == total and int(n) == int(length), f'Short or nonsequential read of {filename}'
            total += int(n)
            if total >= size:
                break
        assert total == size, f'{filename} read {total} of {size} bytes'
        print(f'{filename} read {total} bytes before any writes')
