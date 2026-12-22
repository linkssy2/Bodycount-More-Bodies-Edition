"""Bind native HUD prompts to spare regions of the kitparts texture."""

from extract import DISC, decompress, segment


def _hud(start, end):
    data = segment(DISC / "x360_000.034", "7d62e32f92b92d580676536268c847bedfc545f0cece6075d31ce7fcc9363047")
    return decompress(data, start, end)


def reload_hud():
    hud = _hud(0x759126, 0x75A615)
    # The guest accepts duplicate XML attributes. Preserve them and the pickup quad.
    start = hud.index(b'<CompositeExclusive shortName="reloadingPrompt"')
    end = hud.index(b'</CompositeExclusive>', start)
    region = b'textureRegion="416, 208, 48, 48"'
    if hud.count(region, start, end) != 1 or hud.count(region, end) != 1:
        raise ValueError("Unexpected Bodycount reload and pickup glyphs")
    return hud[:start] + hud[start:end].replace(region, b'textureRegion="112, 112, 48, 48"') + hud[end:]


def osb_hud():
    hud = _hud(0x7567E5, 0x7584E8)
    # Each chunk already fades in when its upgrade unlocks. Place its keycap
    # just outside the intel ring, relative to that chunk's own origin.
    for perk, position, x, y in (
        ("adren", "0, -49", 98, 26),
        ("ammo", "54, 0", 130, 26),
        ("air", "0, 66", 98, 58),
        ("emp", "-56, 4", 130, 58),
    ):
        marker = f'<AgcComposite shortName="{perk}CantPay"'.encode()
        if hud.count(marker) != 1:
            raise ValueError(f"Unexpected Bodycount {perk} upgrade HUD")
        key = (f'<AgcComposite shortName="{perk}Key" texture="kitparts" position="{position}" '
               f'size="22, 22" textureRegion="{x}, {y}, 32, 32" textureSize="512, 256" drawDepth="-38"/>\r\n')
        hud = hud.replace(marker, key.encode() + marker)
    return hud
