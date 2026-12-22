"""Measure Bodycount's walking and sprint bob from camera.trace logs."""
import argparse
from collections import defaultdict
from itertools import pairwise
import math
from pathlib import Path
import re

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("logs", type=Path, nargs="+")
args = parser.parse_args()
pattern = re.compile(r"\[\s*([\d.]+)\] bob: cap (\d+) speed (\S+) step (\S+) mul (\S+) phase (\S+) dt (\S+) aimdt (\S+)")


def samples(path):
    with path.open(encoding="utf8", errors="replace") as log:
        for line in log:
            if "bob: " not in line:
                continue
            match = pattern.search(line)
            if not match:
                raise SystemExit(f"{path}: malformed bob trace: {line.strip()}")
            row = tuple(map(float, match.groups()))
            if not all(map(math.isfinite, row)) or min(row[2:5]) < 0 or row[6] < 0:
                raise SystemExit(f"{path}: invalid bob data: {line.strip()}")
            yield row


groups = defaultdict(list)
for path in args.logs:
    for row, following in pairwise(samples(path)):
        t, cap, speed, step, mul, phase, dt, aimdt = row
        wall = following[0] - t
        if wall > .25 or following[1] != cap or speed < .1 or not dt:
            continue  # pause, cap transition or stationary
        # 82B7E514 receives the phase BEFORE advancing it. The following
        # sample includes the increment and may have wrapped past 2 pi.
        actual = math.remainder(following[5] - phase, math.tau)
        expected = 30 * dt * step * mul
        band = "<5" if speed < 5 else "5+"  # sprint roll starts at 82B7DD94
        groups[int(cap), band].append((actual, expected, dt, wall, speed, mul, aimdt))

errors = []
rates = []
for (cap, band), rows in sorted(groups.items()):
    actual, expected, dt, wall, speed, mul, aimdt = zip(*rows)
    seconds, elapsed = sum(dt), sum(wall)
    peak = max(abs(a - b) for a, b in zip(actual, expected))
    rate = sum(actual) / seconds
    distance = sum(d * s * m for d, s, m in zip(dt, speed, mul))
    normalized = sum(actual) / distance if distance else 0
    # Absolute sine at 82B7DD98 produces two vertical peaks per revolution.
    print(f"cap {cap or 'Unlimited'} speed {band} ({min(speed):.2f}..{max(speed):.2f}) "
          f"{len(rows)} ticks, dt {seconds:.4f}s / wall {elapsed:.4f}s / aim {sum(aimdt):.4f}s, "
          f"mul {min(mul):.3f}..{max(mul):.3f}, {rate:.4f} rad/s ({rate / math.pi:.3f} peaks/s), "
          f"expected {sum(expected) / seconds:.4f} rad/s, max error {peak:.6f} rad, "
          f"normalized {normalized:.5f} rad per unit of travel at mul 1")
    if peak > .00003:  # six-decimal logging of dt, phase and both factors
        errors.append("phase increment does not follow the 30 Hz stride rate")
    if seconds >= .5:
        if abs(elapsed / seconds - 1) > .1:
            errors.append("gameplay time differs from elapsed time by over 10%")
        rates.append(normalized)
if not rates or min(rates) <= 0:
    errors.append("need at least half a second of moving footage with advancing phase")
elif max(rates) / min(rates) > 1.02:
    errors.append("cadence per unit of speed and stance multiplier varies by over 2%")
if errors:
    raise SystemExit(", ".join(dict.fromkeys(errors)))
