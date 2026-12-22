"""Report mixer queue health and periodic clicks in a local mix.trace capture."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np


RATE = 48000
PASS = 256
CHANNELS = 6
BLOCK = 1920  # Bink decodes 2048 samples with a 128-sample crossfade.
OVERLAP = 128


def capture(path):
    csv = (path / "mix.csv").read_text().splitlines(keepends=True)
    rows = [tuple(map(int, line.split(","))) for line in csv if line.endswith("\n")]
    samples = np.fromfile(path / "mix.f32", dtype="<f4", count=len(rows) * PASS * CHANNELS)
    count = samples.size // (PASS * CHANNELS)
    if count < 2:
        raise ValueError("Capture needs at least two complete submissions")
    tick, queued, played = np.array(rows[:count]).T
    print(f"{count} passes, {count * PASS / RATE:.3f} s, "
          f"queue empty after startup {(queued[1:] == 0).sum()}, "
          f"max gap {np.diff(tick).max()} ms, last sample {played[-1]}")
    return samples[:count * PASS * CHANNELS].reshape(-1, CHANNELS)


def report(pcm, step):
    if not np.isfinite(pcm).all():
        raise ValueError("Non-finite PCM")
    print("Start(s)  End(s)   Peak    RMS   MaxJump  Jumps>0.3   Most jumps in 128 frames mod 1920")
    for start in range(0, len(pcm), step):
        part = pcm[start:start + step, :2]
        jumps = np.max(abs(np.diff(part, axis=0)), axis=1)
        idx = np.flatnonzero(jumps > 0.3) + start + 1
        hist = np.bincount(idx % BLOCK, minlength=BLOCK)
        counts = np.convolve(np.r_[hist, hist[:OVERLAP - 1]], np.ones(OVERLAP, dtype=int), "valid")
        phase = counts.argmax()
        print(f"{start/RATE:8.2f} {(start+len(part))/RATE:7.2f}  {abs(part).max():5.3f}  "
              f"{np.sqrt(np.mean(part**2)):5.3f}  {jumps.max():7.3f}   {len(idx):8d}   "
              f"{counts[phase]:8d} at {phase}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--seconds", type=int, default=5, help="Reporting interval")
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("--seconds must be positive")
    report(capture(args.run), RATE * args.seconds)
