"""Check a D3D12 F3 capture of the river, drain, Pirate Bay or Weapons Facility."""
import argparse
from pathlib import Path
import re

import numpy as np
from PIL import Image


def check(root, baseline, dry_area_planes=0):
    draws = (root / 'draws.txt').read_text().splitlines()
    records = [i for i, line in enumerate(draws) if line[:1].isdigit()]
    # The interactive river samples the pre-water depth at t1 and the stencil alias at t3.
    # The drain uses the same pixel shader with an 8x8 grid instead of 32x32.
    water = next(i for i in records if ('count 5766 ' in draws[i] or
                 ('count 294 ' in draws[i] and 'ps 9fa29d2d3b2322e1' in draws[i]))
                 and any('tex 3 at ' in line and 'format 6 ' in line
                         for line in draws[i:i + 60]))
    end = next(i for i in records if i > water)
    draw = draws[water:end]
    constants = {int(k[1:]): list(map(float, v))
                 for stage, k, *v in map(str.split, draw) if stage == 'ps'}
    assert np.allclose(constants[255][:3], [255 / 2**n for n in (24, 8, 16)])

    def depth(slot):
        address = next(line.split()[3] for line in draw if f'tex {slot} at ' in line)
        source = next(draws[i] for i in reversed(records) if i < water and
                      'resolve depth' in draws[i] and f'to {address} format 22' in draws[i])
        step = int(source.split()[0])
        path = next(root.glob(f'{step}_raw_{int(address, 16)}_*.raw'))
        w, h, fmt = map(int, re.search(r'_(\d+)x(\d+)_(\d+)\.raw$', path.name).groups())
        assert fmt == (41 if baseline else 16), path
        print(source, path.name)
        return np.fromfile(path, '<f4').reshape(h, w, -1)

    print(root, draws[water])
    bed, surface = depth(1), depth(3)
    mask = surface[:, :, 0] < bed[:, :, 0]
    if dry_area_planes:
        # TU1 submits both ocean passes here. Pirate Bay enables one boundary and
        # the Weapons Facility uses two. A missing ocean mesh must not pass this test.
        for shader in ('0987b9cc4aaa8919', '9fa29d2d3b2322e1'):
            i = next(i for i in records if f'ps {shader}' in draws[i])
            assert any(f'clip {0x80000 | dry_area_planes:08X}' in line
                       for line in draws[i + 1:i + 5]), draws[i]
        print('Water pixels on dry ground', mask.sum())
        assert not mask.any(), 'Ocean visible on dry ground. Check that open water is out of frame.'
        return
    assert mask.sum() >= 5000, 'Aim at a larger portion of the river'
    if not baseline:
        ids = np.rint(surface[:, :, 1][mask] * 255)
        print('Water stencil coverage', np.mean(ids == 1))
        assert np.mean(ids == 1) > 0.99
    # Guest shader camera-to-world Y from scene depth, before refraction offsets.
    h, w = mask.shape
    uv = (np.where(mask)[0] + 0.5) / h
    ray = constants[4][1] * (1 - 2 * uv) * constants[2][1] - constants[5][1]
    z = bed[:, :, 0][mask]
    legacy = z * (255 / 256) + 255 / 2**24
    for label, d in [('Previous', legacy), ('Corrected', z * (1 - 2**-24))]:
        y = constants[6][1] + ray * constants[2][3] / (-constants[2][2] - d)
        amount = np.clip((constants[14][0] - y) * constants[15][0], 0, 1)
        print(label, 'bed height min/median/max', np.quantile(y, [0, 0.5, 1]),
              'mean depth term', amount.mean())
    # First colour resolve after the river, before the fog, UI and postprocessing.
    resolve = next(draws[i] for i in records if i > water and 'resolve colour' in draws[i])
    image = next(root.glob(resolve.split()[0] + '_resolve_*.bmp'))
    rgb = np.asarray(Image.open(image))[:h, :w][mask]
    colors, counts = np.unique(rgb, return_counts=True, axis=0)
    share = counts.max() / len(rgb)
    print(image.name, len(rgb), 'water pixels. Most common RGB', colors[counts.argmax()],
          'fraction', share, 'standard deviation', rgb.std(axis=0))
    assert share > 0.90 if baseline else share < 0.50


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('frame', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--baseline', action='store_true', help='Original single-channel river depth capture')
    mode.add_argument('--dry-dock', dest='dry_area_planes', action='store_const', const=0x01,
                      help='Mission 6 bridge facing the grounded boat and containers, harbor out of view')
    mode.add_argument('--shipyard', dest='dry_area_planes', action='store_const', const=0x03,
                      help='Mission 15 starting shipyard, looking down at the hull supports or stairs')
    args = parser.parse_args()
    check(args.frame, args.baseline, args.dry_area_planes)
