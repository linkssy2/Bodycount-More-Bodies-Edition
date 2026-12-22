"""Extract selected original menu assets from the local Bodycount disc and TU1."""
from hashlib import sha256
from pathlib import Path
import struct
from xml.etree import ElementTree

TOOLS = Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
if ROOT.name == 'payload' and ROOT.parent.name == 'support':
    # The portable launcher runs all three overlay tools in one private stage.
    ROOT = ROOT.parents[1]
    stage = Path.cwd()
    if stage.parent != ROOT / 'assets' or not stage.name.startswith('.pc-'):
        raise ValueError('Use the Bodycount launcher to prepare PC files')
    LOCAL, PC = stage / 'local', stage / 'pc'
else:
    LOCAL, PC = TOOLS / 'menu/local', ROOT / 'assets/pc'
DISC = ROOT / 'assets/disc/data_x360/NeFS'
TU = ROOT / 'assets/update/nefs'
LANGUAGE = 'localisation/database/xbox360/language'


def segment(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f'Unsupported NeFS data in {path}')
    return data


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


def entries(data):
    """Yield original language tag, UTF-8 translation and offset of its SIDA value field."""
    if data[:4] != b'LNGT' or struct.unpack_from('>I', data, 4)[0] != len(data):
        raise ValueError('Invalid LNGT header')
    chunks = {}
    offset = 8
    for tag in (b'HSHS', b'HSHT', b'SIDA', b'SIDB', b'LNGB'):
        name, size = struct.unpack_from('>4sI', data, offset)
        if tag != name:
            raise ValueError(f'Expected chunk {tag}')
        chunks[tag] = offset + 8
        offset += 8 + size
        if tag == b'SIDA':
            offset += 4  # SIDA payload size excludes its entry count.
    source, strings, labels = chunks[b'SIDA'], chunks[b'SIDB'], chunks[b'LNGB']
    count = struct.unpack_from('>I', data, source)[0]
    if offset != len(data) or source + 4 + count * 8 != strings - 8:
        raise ValueError('Invalid language table size')
    for index in range(count):
        pos = source + 4 + index * 8
        key, value = struct.unpack_from('>II', data, pos)
        key += strings
        value += labels
        yield (data[key:data.index(0, key, labels - 8)].decode(),
               data[value:data.index(0, value)].decode(), pos + 4)


def extract(data, items, output):
    for start, end, name in items:
        path = output / 'gui' / name
        language = name.endswith('.lng')
        body = decompress(data, start, end, language=language)
        if language:
            labels = {key: value for key, value, _ in entries(body)}
            if not labels or ('blackboard' not in name and 'FE_VIDEO_BRIGHTNESS' not in labels):
                raise ValueError(f'Invalid translations in {name}')
        else:
            # The game's menu and style files contain multiple top-level elements.
            xml = ElementTree.fromstring(b'<container>' + body + b'</container>')
            if not len(xml):
                raise ValueError(f'Empty XML in {name}')
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != body:
                raise FileExistsError(f'Refusing to overwrite different contents in {path}')
        else:
            with path.open('xb') as stream:
                stream.write(body)
        print(f'{len(body):7} {path.relative_to(ROOT)}')


if __name__ == '__main__':
    front = 'composite_groups/screens/front_end'
    pause = 'composite_groups/screens/in_game'
    extract(segment(DISC / 'x360_000.000', '46bee2931b3ab7429c72dccbfb28b4cac79da676c1e636b3cd340f205a9d2f90'), [
        (0x1DBB, 0x3A1A, 'fonts/style_sheet.xml'),
        (0x3A1A, 0x3C7E, 'composite_groups/templates/all_templates_dictionary.xml'),
        (0x3C7E, 0x485E, 'gui_composite_groups.xml'),
        (0x485E, 0x5916, 'menus/front_end/front_end_menus.xml'),
        (0x5916, 0x7A0F, 'menus/front_end/front_end_multiplayer_menus.xml'),
        (0x7A0F, 0x833D, 'menus/in_game/in_game_menus.xml'),
        (0x833D, 0x894C, 'menus/in_game/in_game_multiplayer_menus.xml'),
        (0x252E4, 0x35B4C, f'{LANGUAGE}/language_english.lng'),
        (0x463B4, 0x47140, f'{LANGUAGE}/language_blackboard.lng'),
    ], LOCAL)
    extract(segment(DISC / 'x360_000.034', '7d62e32f92b92d580676536268c847bedfc545f0cece6075d31ce7fcc9363047'), [
        (0x753E08, 0x754B18, 'composite_groups/hud/hud_lower_right.xml'),
        (0x76E87A, 0x76EF30, f'{front}/first_time_setup.xml'),
        (0x76EF30, 0x76FACB, f'{front}/main_menu.xml'),
        (0x76FACB, 0x77026F, f'{front}/options.xml'),
        (0x770AC1, 0x77122E, f'{front}/options_controller_configuration.xml'),
        (0x775BBE, 0x7789DE, f'{front}/multiplayer/mp_dm_public_lobby.xml'),
        (0x7801CC, 0x78319F, f'{front}/multiplayer/mp_tdm_public_lobby.xml'),
        (0x78FEB1, 0x7905A0, f'{pause}/pause_menu.xml'),
        (0x7905A0, 0x790BCB, f'{pause}/pause_options.xml'),
    ], LOCAL)
    extract(segment(DISC / 'x360_000.035', '70281a3b0bca62477cd1eb654d19ba54fec8820430427eb8096fa8a82ff58280'), [
        (0x12D296, 0x13E73D, f'{LANGUAGE}/language_french.lng'),
        (0x13E73D, 0x14FB83, f'{LANGUAGE}/language_german.lng'),
        (0x14FB83, 0x161229, f'{LANGUAGE}/language_italian.lng'),
        (0x161229, 0x172AC3, f'{LANGUAGE}/language_spanish.lng'),
    ], LOCAL)
    extract(segment(TU / 'x360_000.000', '9114b7564f18fcd6f92082755ae72a6a9ba43b58400aa9a905cb40f85c383cb8'), [
        (0xE750, 0xEFA1, f'{front}/options_audio.xml'),
        (0xEFA1, 0xFA54, f'{front}/options_controls.xml'),
        (0xFA54, 0x100A8, f'{front}/options_video.xml'),
        (0x100A8, 0x11FDF, f'{front}/multiplayer/mp_coop_public_lobby.xml'),
        (0x135C5, 0x16703, f'{front}/multiplayer/mp_party_lobby.xml'),
        (0x16703, 0x18AC1, f'{front}/multiplayer/mp_private_lobby.xml'),
        (0x18AC1, 0x19490, f'{pause}/pause_options_audio.xml'),
        (0x19490, 0x1A12F, f'{pause}/pause_options_controls.xml'),
        (0x1A12F, 0x1A925, f'{pause}/pause_options_video.xml'),
        (0x1A925, 0x1BB27, 'composite_groups/templates/buttons.xml'),
        (0x1BB27, 0x1C46F, 'menus/in_game/in_game_menus.xml'),
    ], LOCAL / 'tu')
