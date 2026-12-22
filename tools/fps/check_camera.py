"""Compare player aim and rendered camera directions in the recorded TU1 sweeps."""
import argparse
import math
from pathlib import Path
import re

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("logs", nargs="+", type=Path)
args = parser.parse_args()
look = re.compile(r"\[\s*([\d.]+)\] look: (\S+) stick .*? angle (\S+) (\S+)")
camera = re.compile(r"camera: (\d+) xyz .*? forward (\S+) (\S+) (\S+)")

for path in args.logs:
    text = path.read_text(encoding="utf8", errors="replace")
    frames = camera.findall(text)
    elapsed = 0.
    yaw_errors, pitch_errors, opening_pitch = [], [], []
    headings, pitches = [], []
    for i, (timestamp, dt, pitch, yaw) in enumerate(look.findall(text)):
        elapsed += float(dt)
        if elapsed < 3:  # Initial camera transition before the first sweep
            continue
        # The GPU can drain several queued frames at once. Pair by sequence:
        # pitch is current, but the actor integrates yaw on the next tick.
        if i + 1 >= len(frames) or int(frames[i+1][0]) != int(frames[i][0]) + 1:
            raise SystemExit(f"{path}: missing camera frame at {timestamp} s")
        _, x, y, z = map(float, frames[i])
        _, nx, _, nz = map(float, frames[i+1])
        actual_pitch = math.atan2(-y, math.hypot(x, z))
        actual_yaw = math.atan2(nx, nz)
        pitches.append(float(pitch))
        headings.append(math.remainder(float(yaw), math.tau))
        # The opening mission camera kick settles independently of player
        # aim. Measure it separately, well before the first pitch input at 14 s.
        group = opening_pitch if elapsed < 5 else pitch_errors
        group.append((abs(actual_pitch - pitches[-1]), timestamp))
        yaw_errors.append((abs(math.remainder(actual_yaw - headings[-1], math.tau)), timestamp))
        if elapsed >= 26.5:  # Include the return to level, before movement tests
            break
    if elapsed < 26.5 or not headings:
        raise SystemExit(f"{path}: need at least 26.5 s of the yaw.test replay")

    crossings = sum(abs(a - b) > math.pi for a, b in zip(headings, headings[1:]))
    print(f"{path}: {len(headings)} samples, {crossings} yaw wraps, "
          f"pitch {min(pitches):.3f} to {max(pitches):.3f} rad")
    if opening_pitch:
        print(f"Opening pitch offset at 3–5 s peaked at {max(opening_pitch)[0]:.7f} rad")
    for axis, errors in (("yaw", yaw_errors), ("pitch", pitch_errors)):
        peak, stamp = max(errors)
        print(f"Peak {axis} error {peak:.7f} rad at {stamp} s")
    if any(not error <= 0.001 for error, _ in yaw_errors + pitch_errors):
        raise SystemExit("Camera deviates from player aim by over 0.001 rad")
    if crossings < 4 or min(pitches) > -1.2 or max(pitches) < 1.2:
        raise SystemExit("Missing repeated yaw wraps or full pitch sweep")
