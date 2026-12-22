"""Add the PC timing gauge to the native lower-right HUD composite."""

from xml.etree import ElementTree as ET

CYAN = "32, 203, 252, 255"
WHITE = "245, 255, 255, 255"
AMBER = "255, 160, 52, 255"


def clip(parent, entry, *keys):
    anim = ET.SubElement(parent, "AnimationClip", type="mutable", sectionID="pcTiming", entryID=entry)
    for time, params in keys:
        ET.SubElement(anim, "Keyframe", time=str(time), **params)


def panel():
    # LowerRightHUD sits at (1120, 595). Keep the same right safe edge as
    # the ammunition dial and let its intro/outro affect the entire gauge.
    root = ET.Element("AgcComposite", shortName="pcTiming", position="-140, -555")
    clip(root, "visible", (0, dict(alpha="0")), (1, dict(alpha="255")))

    def rect(name, x, y, w, h, color, depth, alpha=255, parent=root):
        # Opaque texel used by the game's popUpSafeFrame. The ammo rail
        # itself has a vertical alpha fade that washes out the footer.
        return ET.SubElement(parent, "AgcComposite", shortName=name, texture="kitparts",
                             textureSize="512, 256", textureRegion="17, 206, 1, 1", origin="-0.5, -0.5",
                             position=f"{x}, {y}", size=f"{w}, {h}", tintColour=color,
                             alpha=str(alpha), drawDepth=str(depth))

    def label(name, x, y, height, color, align="right"):
        ET.SubElement(root, "CompositeText", shortName=name, sectionID="player0", entryID=name,
                      formatString="BC_" + name, position=f"{x}, {y}", alignment=align,
                      fontHeight=str(height), fontStyle="world_icon_text", tintColour=color,
                      alpha="255", drawDepth="-94")

    # Cyan corner brackets echo the tutorial boxes. The graph uses the
    # segmented fill and white leading edge of the ammunition dial.
    rect("back", 0, 0, 204, 94, "4, 22, 42, 255", -10, 216)
    rect("header", 0, 0, 204, 32, "0, 93, 139, 255", -11, 84)
    for y in (0, 93):
        rect(f"rail{y}", 1, y, 202, 1, CYAN, -12, 145)
    for x in (0, 202):
        for y in (0, 92):
            corner = f"c{x}_{y}"
            rect(corner + "H", 2 if x == 0 else 184, y, 18, 2, CYAN, -13)
            rect(corner + "V", x, 2 if y == 0 else 82, 2, 10, CYAN, -13)
    rect("divider", 101, 9, 1, 18, CYAN, -12, 145)
    label("RATE", 64, 29, 31, WHITE)
    label("FPS_UNIT", 69, 28, 20, CYAN, "left")
    label("MS", 167, 29, 31, WHITE)
    label("MS_UNIT", 172, 28, 20, CYAN, "left")
    label("RANGE", 12, 88, 20, "183, 233, 246, 255", "left")
    label("TARGET", 192, 88, 20, AMBER)

    rect("graph", 11, 33, 182, 38, "0, 8, 12, 255", -14, 195)
    for x in range(11, 192, 30):
        rect(f"gridX{x}", x, 33, 1, 38, CYAN, -16, 58)
    for y in range(33, 71, 12):
        rect(f"gridY{y}", 11, y, 182, 1, CYAN, -16, 75)

    # Mutable key times are milliseconds. Reserve 51 for over-range samples.
    for i in range(60):
        name = f"bar{i:02}"
        bar = rect(name, 12 + 3 * i, 70, 2, 36, CYAN, -18)
        bar.set("origin", "-0.5, 0.5")
        ink = WHITE if i == 59 else CYAN
        clip(bar, name, (0, dict(size="2, 0", tintColour=ink)),
             (50, dict(size="2, 36", tintColour=ink)), (51, dict(size="2, 36", tintColour=AMBER)))

    guide = ET.SubElement(root, "AgcComposite", shortName="target")
    clip(guide, "target", (0, dict(position="0, 70", alpha="0")),
         (1, dict(position="0, 69", alpha="255")), (50, dict(position="0, 34", alpha="255")))
    for x in range(12, 192, 10):
        rect(f"tick{x}", x, -1, 5, 1, AMBER, -20, parent=guide)
    return ET.tostring(root, encoding="ascii", xml_declaration=False)


def patch(data: bytes) -> bytes:
    anchor = b'<AgcComposite shortName="lowerRightHUD_Grp"'
    if data.count(anchor) != 1 or b'BC_FRAME_TIME' in data or b'pcTiming' in data:
        raise ValueError("Unexpected Bodycount hud_lower_right.xml")
    return data.replace(anchor, panel() + b'\r\n\t\t' + anchor)
