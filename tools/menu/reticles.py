"""Scale TU1 reticles around their projected aim point."""
from pathlib import Path
from xml.etree import ElementTree as ET

from extract import DISC, decompress, segment


def reticles():
    data = segment(DISC / "x360_000.034", "7d62e32f92b92d580676536268c847bedfc545f0cece6075d31ce7fcc9363047")
    for name, start, end in (("genericXhair", 0x764D00, 0x7653A3), ("shotgunXhair", 0x7653A3, 0x765965),
                             ("targetXhair", 0x765965, 0x765F6E)):
        # The disc's targetXhair omits a space between origin and size.
        source = decompress(data, start, end).replace(b'"size=', b'" size=')
        xml = ET.fromstring(source)
        root = xml.find(f"./*[@shortName='{name}']")
        if root is None or root.find("./AnimationClip") is None:
            raise ValueError(f"Unexpected reticle root in {name}")

        # Keep the FOV-adjusted position on the parent and the game's spread
        # and hit-colour animations on the children.
        keyed = root.tag == "CompositeKeyed"
        parent = root.find("Children") if keyed else root
        artwork = parent.find("./CompositeKeyed[@entryID='visualInaccuracy']" if keyed
                              else "./AgcComposite[@shortName='curvesUnitAlpha']")
        if artwork is None:
            raise ValueError(f"Missing reticle artwork in {name}")
        if keyed:
            # CompositeKeyed uses a fixed hierarchy. Reuse its constant-scale
            # group. The two arcs animate their own dispersion independently.
            clip = artwork.find("AnimationClip")
            if len(clip) != 3 or any(k.get("scale") != "1.0, 1.0" or k.get("alpha") != "255" for k in clip):
                raise ValueError("Unexpected curved reticle scale")
            clip[:] = []
            artwork.attrib.update(sectionID="pcControls", entryID="pcReticle")
        else:
            parent.remove(artwork)
            group = ET.SubElement(parent, root.tag, shortName="pcReticleScale")
            clip = ET.SubElement(group, "AnimationClip", type="mutable", sectionID="pcControls", entryID="pcReticle")
            group.append(artwork)
        ET.SubElement(clip, "Keyframe", time="50", scale="0.5, 0.5")
        ET.SubElement(clip, "Keyframe", time="150", scale="1.5, 1.5")
        yield Path("composite_groups/hud/crosshairs") / f"{name}.xml", ET.tostring(xml)
