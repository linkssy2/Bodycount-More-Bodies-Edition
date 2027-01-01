"""Generate Bodycount's native PC lists and locale tables from the user's TU1 and disc."""
from pathlib import Path
from copy import deepcopy
import re
import struct
import sys
from xml.etree import ElementTree as ET

# Embedded Python in the launcher omits the script directory from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract import ASSETS, TOOLS, LOCAL, PC, LANGUAGE, entries
from reticles import reticles

sys.path.insert(0, str(TOOLS))
from fps.hud import patch as timing_label
from prompts.hud import osb_hud, reload_hud

OUT = PC / "gui"
SCREENS = Path("composite_groups/screens")
# The menu records contain fixed 16-byte names. Match options.cpp in display order.
DETAIL_LEVELS = ["ORIGINAL", "HIGH", "FULL"]
VIDEO = [
    ("pcCap", "FRAME LIMIT", ["30 FPS", "60 FPS", "90 FPS", "120 FPS", "144 FPS", "UNLIMITED"]),
    ("pcVsync", "V-SYNC", ["OFF", "ON"]),
    ("pcTiming", "FPS / FRAME TIME", ["OFF", "ON"]),
    ("pcRenderer", "GRAPHICS API", ["DIRECT3D 12", "DIRECT3D 11", "VULKAN"] if sys.platform == "win32" else ["VULKAN"]),
    ("pcWindow", "DISPLAY MODE", ["WINDOWED", "BORDERLESS", "FULLSCREEN"]),
    ("pcResolution", "RESOLUTION", ["DESKTOP", "1024 x 768", "1280 x 720", "1280 x 800", "1366 x 768",
                                    "1600 x 900", "1680 x 720", "1680 x 1050", "1920 x 800", "1920 x 1080",
                                    "1920 x 1200", "2560 x 800", "2560 x 1080", "2560 x 1440", "2560 x 1600",
                                    "3200 x 900", "3440 x 1440", "3840 x 1080", "3840 x 1200", "3840 x 1600",
                                    "3840 x 2160", "5120 x 1440", "5120 x 1600", "5120 x 2160", "7680 x 2160"]),
    ("pcAspect", "ASPECT RATIO", ["MATCH DISPLAY", "ORIGINAL 16:9", "16:10", "4:3", "21:9", "32:9", "24:10", "32:10"]),
    ("pcScale", "RENDER SCALE", ["75%", "100%", "125%", "150%", "200%"]),
    ("pcMsaa", "MSAA", ["OFF", "2X", "4X"]),
    ("pcFilter", "TEXTURE FILTERING", ["GAME", "2X", "4X", "8X", "16X"]),
    ("pcFov", "FIELD OF VIEW", [f"{i}°" for i in range(60, 121)]),
    ("pcLod", "LEVEL OF DETAIL", DETAIL_LEVELS),
    ("pcDistance", "VIEW DISTANCE", [f"{i}%" for i in (100, 125, 150, 175, 200, 250, 300, 350, 400)]),
    ("pcShadows", "SHADOW DISTANCE", DETAIL_LEVELS),
    ("pcShadowRes", "SHADOW RESOLUTION", [f"{n} x {n}" for n in (1024, 1536, 2048, 3072, 4096, 6144, 8192)]),
]
AUDIO = [
    ("pcMaster", "MASTER VOLUME", [f"{i}%" for i in range(0, 101, 10)]),
    ("pcOutput", "SPEAKER OUTPUT", ["AUTO", "STEREO", "5.1", "7.1", "MONO"]),
]
# Each binding reuses the same two native list entries. The capture handler
# changes the first entry's tag in place, keeping the GUI heap independent
# of the number of keys supported.
BINDINGS = {
    "pcSprint": ("SPRINT", 16),
    "pcCrouch": ("CROUCH", 86),
    "pcForward": ("FORWARD", 87),
    "pcLeft": ("STRAFE LEFT", 65),
    "pcBackward": ("BACKWARD", 83),
    "pcRight": ("STRAFE RIGHT", 68),
    "pcJump": ("JUMP", 32),
    "pcMelee": ("MELEE", 4),
    "pcFire": ("FIRE", 1),
    "pcAim": ("AIM", 2),
    "pcReload": ("RELOAD", 82),
    "pcActivate": ("ACTIVATE", 69),
    "pcSwitch": ("SWITCH WEAPON", 81),
    "pcGrenade": ("GRENADE", 71),
    "pcMine": ("PLANT MINE", 90),
    "pcAdrenaline": ("ADRENALINE", 49),
    "pcExplosive": ("EXPLOSIVE ROUNDS", 50),
    "pcAirstrike": ("WMD AIRSTRIKE", 51),
    "pcPulse": ("TPW PULSE", 52),
}
CONTROLS = [
    ("pcMouse", "MOUSE SENSITIVITY", [f"{i}%" for i in range(25, 301, 25)]),
    ("pcInvert", "INVERT MOUSE Y", ["OFF", "ON"]),
    ("pcWheel", "WHEEL SWAP", ["ON", "OFF"]),
    ("pcReticle", "RETICLE SIZE", [f"{i}%" for i in range(50, 151)]),
    ("pcReticlePos", "RETICLE POSITION", ["ORIGINAL", "CENTERED"]),
    *((name, caption, [f"PCKEY{vk}", "PCKEYWAIT"]) for name, (caption, vk) in BINDINGS.items()),
]
KEYS = {
    1: "LMB", 2: "RMB", 4: "MMB", 5: "MOUSE 4", 6: "MOUSE 5",
    8: "BACKSPACE", 9: "TAB", 13: "ENTER", 16: "SHIFT", 17: "CTRL", 18: "ALT",
    20: "CAPS LOCK", 32: "SPACE", 33: "PAGE UP", 34: "PAGE DOWN", 35: "END",
    36: "HOME", 37: "LEFT", 38: "UP", 39: "RIGHT", 40: "DOWN", 45: "INSERT", 46: "DELETE",
    **{n: chr(n) for n in range(48, 58)},
    **{n: chr(n) for n in range(65, 91)},
    **{n: f"NUM {n-96}" for n in range(96, 106)},
    106: "NUM *", 107: "NUM +", 108: "NUM ,", 109: "NUM -", 110: "NUM .", 111: "NUM /",
    **{n: f"F{n-111}" for n in range(112, 124)},
    186: ";", 187: "=", 188: ",", 189: "-", 190: ".", 191: "/", 192: chr(96),
    219: "[", 220: "\\", 221: "]", 222: "'", 226: "OEM 102", 256: "WHEEL UP", 257: "WHEEL DOWN",
}
# As in BUTTON_S_EXIT_TO_GAME, U+00BD selects the Start sprite in the native
# prompt atlas. The player's current input device determines its artwork.
START = {
    "english": "Press ½ to start",
    "french": "Appuyez sur ½ pour jouer",
    "german": "Zum Starten ½ drücken",
    "italian": "Premi ½ per iniziare",
    "spanish": "Pulsa ½ para empezar",
}
# The meter displays the current binding. Do not bake a default key into
# these tutorial lines or the upgrade descriptions on the Network tablet.
OSB = {
    "english": ("USING OSB UPGRADES", "Activate Adrenaline above the Intel meter for temporary armour and invulnerability."),
    "french": ("AMÉLIORATIONS DU BSA", "Activez l'adrénaline au-dessus de la jauge d'infos pour obtenir une armure et une invincibilité temporaires."),
    "german": ("UFA-UPGRADES", "Aktiviere Adrenalin über der Interna-Anzeige für kurzzeitige Panzerung und Unverwundbarkeit."),
    "italian": ("MIGLIORAMENTI PSA", "Attiva l'adrenalina sopra l'indicatore informazioni per ottenere corazza e invulnerabilità temporanee."),
    "spanish": ("MEJORAS DEL BAM", "Activa la adrenalina sobre el medidor de datos para obtener blindaje e invulnerabilidad temporales."),
}
SAVE_WARNING = {
    "english": "When the spinner appears, please don't\nturn off your PC.",
    "french": "\n\nVeuillez ne pas éteindre votre PC\nlorsque ce symbole est affiché.",
    "german": "Bitte schalte deinen PC nicht aus,\nwährend das Speichersymbol angezeigt wird.",
    "italian": "Quando appare la girandola\nnon spegnere il PC.",
    "spanish": "\n\nNo apagues el PC\ncuando se muestre el indicador.",
}
SAVING = {
    "english": "Saving content. Please don't turn off your PC.",
    "french": "Sauvegarde du contenu. N'éteignez pas votre PC.",
    "german": "Inhalt wird gespeichert. Bitte den PC nicht ausschalten.",
    "italian": "Salvataggio del contenuto. Non spegnere il PC.",
    "spanish": "Guardando contenido. No apagues tu PC.",
}
TRANSLATIONS = {
    "french": {
        "GRAPHICS API": "API GRAPHIQUE",
        "QUIT TO DESKTOP": "RETOUR AU BUREAU",
        "RETICLE SIZE": "TAILLE DU RÉTICULE",
        "RETICLE POSITION": "POSITION DU RÉTICULE", "CENTERED": "CENTRÉ",
        "FIELD OF VIEW": "CHAMP DE VISION", "VIEW DISTANCE": "DISTANCE DE VUE",
        "LEVEL OF DETAIL": "NIVEAU DE DÉTAIL", "ORIGINAL": "D'ORIGINE", "HIGH": "ÉLEVÉ", "FULL": "COMPLET",
        "SHADOW DISTANCE": "PORTÉE DES OMBRES", "SHADOW RESOLUTION": "RÉSOLUTION OMBRES",
        "RESOLUTION": "RÉSOLUTION", "DESKTOP": "BUREAU", "ASPECT RATIO": "FORMAT", "FULLSCREEN": "PLEIN ÉCRAN",
        "MATCH DISPLAY": "SELON ÉCRAN", "ORIGINAL 16:9": "16:9 D'ORIGINE",
        "FRAME LIMIT": "LIMITE FPS", "UNLIMITED": "ILLIMITÉ",
        "RENDER SCALE": "ÉCHELLE DE RENDU", "FPS / FRAME TIME": "FPS / MS PAR IMAGE",
        "TEXTURE FILTERING": "FILTRE TEXTURES", "GAME": "JEU",
        "DISPLAY MODE": "AFFICHAGE", "WINDOWED": "FENÊTRÉ", "BORDERLESS": "SANS BORD",
        "MASTER VOLUME": "VOLUME GÉNÉRAL", "SPEAKER OUTPUT": "SORTIE AUDIO",
        "KEYBOARD & MOUSE": "CLAVIER ET SOURIS", "WHEEL SWAP": "MOLETTE ARME",
        "FORWARD": "AVANCER", "BACKWARD": "RECULER", "STRAFE LEFT": "PAS À GAUCHE", "STRAFE RIGHT": "PAS À DROITE",
        "JUMP": "SAUTER", "FIRE": "TIRER", "AIM": "VISER", "ACTIVATE": "ACTIVER",
        "ADRENALINE": "ADRÉNALINE", "EXPLOSIVE ROUNDS": "BALLES EXPLOSIVES",
        "WMD AIRSTRIKE": "FRAPPE AÉRIENNE", "TPW PULSE": "IMPULSION TPW",
        "PRESS A KEY": "TAPEZ UNE TOUCHE", "TRY ANOTHER KEY": "AUTRE TOUCHE",
        "LMB": "CLIC GAUCHE", "RMB": "CLIC DROIT", "MMB": "CLIC MOLETTE", "MOUSE 4": "SOURIS 4", "MOUSE 5": "SOURIS 5",
        "LEFT": "GAUCHE", "RIGHT": "DROITE", "UP": "HAUT", "DOWN": "BAS", "WHEEL UP": "MOLETTE HAUT", "WHEEL DOWN": "MOLETTE BAS",
        "BACKSPACE": "RETOUR", "ENTER": "ENTRÉE", "SHIFT": "MAJ", "CAPS LOCK": "VERR MAJ", "SPACE": "ESPACE",
        "PAGE UP": "PAGE HAUT", "PAGE DOWN": "PAGE BAS", "HOME": "DÉBUT", "END": "FIN", "INSERT": "INSER", "DELETE": "SUPPR",
        "GAME MIX": "MIXAGE DU JEU", "CONTROLLER": "MANETTE",
        "CROUCH": "S'ACCROUPIR", "MELEE": "CORPS À CORPS",
        "RELOAD": "RECHARGER", "SWITCH WEAPON": "CHANGER D'ARME", "PLANT MINE": "POSER UNE MINE",
        "MOUSE SENSITIVITY": "SENSIBILITÉ SOURIS", "INVERT MOUSE Y": "INVERSER Y SOURIS",
    },
    "german": {
        "GRAPHICS API": "GRAFIK-API",
        "QUIT TO DESKTOP": "SPIEL BEENDEN",
        "RETICLE SIZE": "FADENKREUZGRÖSSE",
        "RETICLE POSITION": "FADENKREUZPOSITION", "CENTERED": "ZENTRIERT",
        "FIELD OF VIEW": "SICHTFELD", "VIEW DISTANCE": "SICHTWEITE",
        "LEVEL OF DETAIL": "DETAILGRAD", "HIGH": "HOCH", "FULL": "VOLL",
        "SHADOW DISTANCE": "SCHATTENREICHWEITE", "SHADOW RESOLUTION": "SCHATTENAUFLÖSUNG",
        "RESOLUTION": "AUFLÖSUNG", "ASPECT RATIO": "BILDFORMAT", "FULLSCREEN": "VOLLBILD",
        "MATCH DISPLAY": "WIE BILDSCHIRM",
        "FRAME LIMIT": "FPS-LIMIT", "UNLIMITED": "UNBEGRENZT",
        "RENDER SCALE": "RENDERSKALA", "FPS / FRAME TIME": "FPS / BILDZEIT",
        "TEXTURE FILTERING": "TEXTURFILTER", "GAME": "SPIEL",
        "DISPLAY MODE": "ANZEIGEMODUS", "WINDOWED": "FENSTER", "BORDERLESS": "RANDLOS",
        "MASTER VOLUME": "LAUTSTÄRKE GESAMT", "SPEAKER OUTPUT": "AUDIOAUSGABE",
        "KEYBOARD & MOUSE": "TASTATUR & MAUS", "WHEEL SWAP": "MAUSRADWECHSEL", "SPRINT": "SPRINTEN",
        "FORWARD": "VORWÄRTS", "BACKWARD": "RÜCKWÄRTS", "STRAFE LEFT": "NACH LINKS", "STRAFE RIGHT": "NACH RECHTS",
        "JUMP": "SPRINGEN", "FIRE": "FEUERN", "AIM": "ZIELEN", "ACTIVATE": "AKTIVIEREN",
        "ADRENALINE": "ADRENALIN", "EXPLOSIVE ROUNDS": "EXPLOSIVMUNITION",
        "WMD AIRSTRIKE": "LUFTSCHLAG", "TPW PULSE": "TPW-IMPULS",
        "PRESS A KEY": "TASTE DRÜCKEN", "TRY ANOTHER KEY": "ANDERE TASTE",
        "LMB": "LINKE MAUSTASTE", "RMB": "RECHTE MAUSTASTE", "MMB": "MAUSRADKLICK", "MOUSE 4": "MAUS 4", "MOUSE 5": "MAUS 5",
        "LEFT": "LINKS", "RIGHT": "RECHTS", "UP": "OBEN", "DOWN": "UNTEN", "WHEEL UP": "MAUSRAD HOCH", "WHEEL DOWN": "MAUSRAD RUNTER",
        "BACKSPACE": "RÜCKTASTE", "ENTER": "EINGABE", "SHIFT": "UMSCHALT", "CTRL": "STRG", "CAPS LOCK": "FESTSTELL", "SPACE": "LEERTASTE",
        "PAGE UP": "BILD AUF", "PAGE DOWN": "BILD AB", "HOME": "POS 1", "END": "ENDE", "INSERT": "EINFG", "DELETE": "ENTF",
        "GAME MIX": "SPIELMIX", "CONTROLLER": "CONTROLLER",
        "CROUCH": "DUCKEN", "MELEE": "NAHKAMPF",
        "RELOAD": "NACHLADEN", "SWITCH WEAPON": "WAFFE WECHSELN", "PLANT MINE": "MINE LEGEN", "GRENADE": "GRANATE",
        "MOUSE SENSITIVITY": "MAUSTEMPO", "INVERT MOUSE Y": "MAUS-Y UMKEHREN",
    },
    "italian": {
        "GRAPHICS API": "API GRAFICA",
        "QUIT TO DESKTOP": "TORNA AL DESKTOP",
        "RETICLE SIZE": "DIMENSIONE MIRINO",
        "RETICLE POSITION": "POSIZIONE MIRINO", "CENTERED": "CENTRATO",
        "FIELD OF VIEW": "CAMPO VISIVO", "VIEW DISTANCE": "DISTANZA VISIVA",
        "LEVEL OF DETAIL": "LIVELLO DETTAGLIO", "ORIGINAL": "ORIGINALE", "HIGH": "ALTO", "FULL": "COMPLETO",
        "SHADOW DISTANCE": "DISTANZA OMBRE", "SHADOW RESOLUTION": "RISOLUZIONE OMBRE",
        "RESOLUTION": "RISOLUZIONE", "ASPECT RATIO": "FORMATO", "FULLSCREEN": "SCHERMO INTERO",
        "MATCH DISPLAY": "COME SCHERMO", "ORIGINAL 16:9": "16:9 ORIGINALE",
        "FRAME LIMIT": "LIMITE FPS", "UNLIMITED": "ILLIMITATO",
        "RENDER SCALE": "SCALA DI RENDER", "FPS / FRAME TIME": "FPS / MS PER FRAME",
        "TEXTURE FILTERING": "FILTRO TEXTURE", "GAME": "GIOCO",
        "DISPLAY MODE": "SCHERMO", "WINDOWED": "FINESTRA", "BORDERLESS": "SENZA BORDI",
        "MASTER VOLUME": "VOLUME GENERALE", "SPEAKER OUTPUT": "USCITA AUDIO",
        "KEYBOARD & MOUSE": "TASTIERA E MOUSE", "WHEEL SWAP": "ROTELLA ARMI", "SPRINT": "SCATTO",
        "FORWARD": "AVANTI", "BACKWARD": "INDIETRO", "STRAFE LEFT": "A SINISTRA", "STRAFE RIGHT": "A DESTRA",
        "JUMP": "SALTA", "FIRE": "SPARA", "AIM": "MIRA", "ACTIVATE": "ATTIVA",
        "ADRENALINE": "ADRENALINA", "EXPLOSIVE ROUNDS": "COLPI ESPLOSIVI",
        "WMD AIRSTRIKE": "ATTACCO AEREO", "TPW PULSE": "IMPULSO TPW",
        "PRESS A KEY": "PREMI UN TASTO", "TRY ANOTHER KEY": "ALTRO TASTO",
        "LMB": "MOUSE SINISTRO", "RMB": "MOUSE DESTRO", "MMB": "TASTO CENTRALE",
        "LEFT": "SINISTRA", "RIGHT": "DESTRA", "UP": "SU", "DOWN": "GIÙ", "WHEEL UP": "ROTELLA SU", "WHEEL DOWN": "ROTELLA GIÙ",
        "BACKSPACE": "INDIETRO", "ENTER": "INVIO", "SHIFT": "MAIUSC", "CAPS LOCK": "BLOC MAIUSC", "SPACE": "SPAZIO",
        "PAGE UP": "PAG SU", "PAGE DOWN": "PAG GIÙ", "HOME": "INIZIO", "END": "FINE", "INSERT": "INS", "DELETE": "CANC",
        "GAME MIX": "MIX DI GIOCO", "CONTROLLER": "CONTROLLER",
        "CROUCH": "ABBASSATI", "MELEE": "CORPO A CORPO",
        "RELOAD": "RICARICA", "SWITCH WEAPON": "CAMBIA ARMA", "PLANT MINE": "PIAZZA MINA", "GRENADE": "GRANATA",
        "MOUSE SENSITIVITY": "SENSIBILITÀ MOUSE", "INVERT MOUSE Y": "INVERTI Y MOUSE",
    },
    "spanish": {
        "GRAPHICS API": "API GRÁFICA",
        "ADRENALINE": "ADRENALINA", "EXPLOSIVE ROUNDS": "BALAS EXPLOSIVAS",
        "WMD AIRSTRIKE": "ATAQUE AÉREO", "TPW PULSE": "PULSO TPW",
        "QUIT TO DESKTOP": "SALIR AL ESCRITORIO",
        "RETICLE SIZE": "TAMAÑO DE MIRA",
        "RETICLE POSITION": "POSICIÓN DE MIRA", "CENTERED": "CENTRADA",
        "FIELD OF VIEW": "CAMPO DE VISIÓN", "VIEW DISTANCE": "DISTANCIA DE VISIÓN",
        "LEVEL OF DETAIL": "NIVEL DE DETALLE", "HIGH": "ALTO", "FULL": "COMPLETO",
        "SHADOW DISTANCE": "ALCANCE DE SOMBRAS", "SHADOW RESOLUTION": "RESOLUCIÓN SOMBRAS",
        "RESOLUTION": "RESOLUCIÓN", "DESKTOP": "ESCRITORIO", "ASPECT RATIO": "FORMATO", "FULLSCREEN": "PANTALLA COMPLETA",
        "MATCH DISPLAY": "SEGÚN PANTALLA",
        "FRAME LIMIT": "LÍMITE DE FPS", "UNLIMITED": "SIN LÍMITE",
        "RENDER SCALE": "ESCALA DE RENDER", "FPS / FRAME TIME": "FPS / MS POR FRAME",
        "TEXTURE FILTERING": "FILTRO TEXTURAS", "GAME": "JUEGO",
        "DISPLAY MODE": "MODO DE PANTALLA", "WINDOWED": "VENTANA", "BORDERLESS": "SIN BORDES",
        "MASTER VOLUME": "VOLUMEN GENERAL", "SPEAKER OUTPUT": "SALIDA DE AUDIO",
        "KEYBOARD & MOUSE": "TECLADO Y RATÓN", "WHEEL SWAP": "RUEDA DE ARMAS", "SPRINT": "CORRER",
        "FORWARD": "AVANZAR", "BACKWARD": "RETROCEDER", "STRAFE LEFT": "A LA IZQUIERDA", "STRAFE RIGHT": "A LA DERECHA",
        "JUMP": "SALTAR", "FIRE": "DISPARAR", "AIM": "APUNTAR", "ACTIVATE": "ACTIVAR",
        "PRESS A KEY": "PULSA UNA TECLA", "TRY ANOTHER KEY": "OTRA TECLA",
        "LMB": "CLIC IZQUIERDO", "RMB": "CLIC DERECHO", "MMB": "BOTÓN CENTRAL", "MOUSE 4": "RATÓN 4", "MOUSE 5": "RATÓN 5",
        "LEFT": "IZQUIERDA", "RIGHT": "DERECHA", "UP": "ARRIBA", "DOWN": "ABAJO", "WHEEL UP": "RUEDA ARRIBA", "WHEEL DOWN": "RUEDA ABAJO",
        "BACKSPACE": "RETROCESO", "ENTER": "INTRO", "SHIFT": "MAYÚS", "CAPS LOCK": "BLOQ MAYÚS", "SPACE": "ESPACIO",
        "PAGE UP": "RE PÁG", "PAGE DOWN": "AV PÁG", "HOME": "INICIO", "END": "FIN", "INSERT": "INS", "DELETE": "SUPR",
        "GAME MIX": "MEZCLA DE JUEGO", "CONTROLLER": "MANDO",
        "CROUCH": "AGACHARSE", "MELEE": "CUERPO A CUERPO",
        "RELOAD": "RECARGAR", "SWITCH WEAPON": "CAMBIAR ARMA", "PLANT MINE": "PONER MINA", "GRENADE": "GRANADA",
        "MOUSE SENSITIVITY": "SENSIBILIDAD RATÓN", "INVERT MOUSE Y": "INVERTIR Y RATÓN",
    },
}


def put(rel, data, root=OUT):
    filename = root / rel
    filename.parent.mkdir(parents=True, exist_ok=True)
    raw = data if isinstance(data, bytes) else data.encode()
    if not filename.exists() or filename.read_bytes() != raw:
        tmp = filename.with_suffix(filename.suffix + ".tmp")
        tmp.write_bytes(raw)
        tmp.replace(filename)
    print(rel, len(raw))


def language(data, lang="english"):
    # Keep every original bucket and pair. New keys use the hash parameters in HSHS.
    def integer(n):
        return struct.pack(">I", n)

    def chunk(tag, payload, skip=0):
        return tag + integer(len(payload) - skip) + payload

    count, seed, scale = struct.unpack_from(">III", data, 16)
    if count not in (1011, 1013, 1027) or (seed, scale) != (5381, 33):
        raise ValueError("Unknown language hash layout")
    sida = data.index(b"SIDA")
    sidb = data.index(b"SIDB", sida)
    lngb = data.index(b"LNGB", sidb)
    keys = bytearray(data[sidb+8:lngb])
    strings = bytearray(data[lngb+8:])
    table = bytearray(data[sida+12:sidb])
    original = {key: (text, pos) for key, text, pos in entries(data)}
    # Change only the existing entry's value offset. The old string may be shared.
    replacements = {
        "FE_PRESS_START": START[lang],
        "TUTORIAL_OSB_DESC": OSB[lang][0],
        "TUTORIAL_USE_OSB": OSB[lang][0],
        "TUTORIAL_USE_OSB_2": OSB[lang][1],
        "BC_COMMON_SAVEWARN1": SAVE_WARNING[lang],
        "BC_SAVELOAD_X360_LONG_SAVING_MESSAGE": SAVING[lang],
        "BC_SAVELOAD_WIN_LONG_SAVING_MESSAGE": SAVING[lang],
    }
    # TU1 82D67D98 distinguishes stick movement (AA/BA) from pressing
    # the stick (BE/B1). Keep each locale's text and native pad artwork.
    for key, move, press in (("BUTTON_L3_INVITE", "\xaa", "\xbe"), ("BUTTON_R3_XBOX_PARTY", "\xba", "\xb1")):
        text = original[key][0]
        if not text.startswith(move):
            raise ValueError(f"Unexpected lobby prompt in {lang} {key}")
        replacements[key] = press + text[1:]
    for number in (1, 2, 4, 5, 6, 7, 8, 10):
        key = f"NEW_OSB_DESCRIPTION_{number}"
        body, separator, instruction = original[key][0].rpartition(r"\n")
        if not body or not separator or not instruction:
            raise ValueError(f"Missing upgrade instructions in {lang} {key}")
        replacements[key] = body
    for key, text in replacements.items():
        _, pos = original[key]
        struct.pack_into(">I", table, pos - sida - 12, len(strings))
        strings.extend(text.encode() + b"\0")
    buckets = [bytearray(table[start*8:(start+n)*8])
               for start, n in struct.iter_unpack(">II", data[36:sida])]
    translated = TRANSLATIONS.get(lang, {}).copy()
    for tag in ("OFF", "ON", "STEREO"):
        translated[tag] = original["MENUS_" + tag][0]
    caption = translated.get("KEYBOARD & MOUSE", "KEYBOARD & MOUSE")
    # The narrow heading font lacks the ampersand available on buttons.
    labels = {"PCKEYS": caption, "PCKEYSTITLE": caption.replace("&", "UND" if lang == "german" else "AND"),
              "PCQUIT": translated.get("QUIT TO DESKTOP", "QUIT TO DESKTOP"),
              "PCPAD": translated.get("CONTROLLER", "CONTROLLER"), "PCMIX": translated.get("GAME MIX", "GAME MIX"),
              "PCKEYWAIT": translated.get("PRESS A KEY", "PRESS A KEY"),
              "PCKEYINVALID": translated.get("TRY ANOTHER KEY", "TRY ANOTHER KEY")}
    labels.update({f"PCKEY{vk}": translated.get(text, text) for vk, text in KEYS.items()})
    for name, label, choices in VIDEO + AUDIO + CONTROLS:
        labels[name.upper()] = translated.get(label, label)
        if name in BINDINGS:
            if not all(tag in labels for tag in choices):
                raise ValueError(f"Missing binding label for {name}")
            continue
        for i, choice in enumerate(choices):
            labels[f"{name.upper()}_{i}"] = translated.get(choice, choice)
    for key, text in labels.items():
        h = seed
        for c in key.encode():
            h = (h * scale + c) & 0xffffffff
        buckets[h % count] += integer(len(keys)) + integer(len(strings))
        keys.extend(key.encode() + b"\0")
        strings.extend(text.encode() + b"\0")
    index = bytearray()
    pairs = bytearray()
    for bucket in buckets:
        index += integer(len(pairs)//8 if bucket else 0) + integer(len(bucket)//8)
        pairs += bucket
    payload = (data[8:28] + chunk(b"HSHT", index) +
               chunk(b"SIDA", integer(len(pairs)//8) + pairs, 4) +
               chunk(b"SIDB", keys) + chunk(b"LNGB", strings))
    result = b"LNGT" + integer(len(payload)+8) + payload
    actual = {key: text for key, text, _ in entries(result)}
    if any(actual.get(key) != text for key, text in (replacements | labels).items()):
        raise ValueError("Generated labels did not round-trip")
    return result


def native_list(name, tags):
    cells = "".join(f'<entry textTag="{tag}" meta="{i}"/>' for i, tag in enumerate(tags))
    return f'<list name="{name}" composite="{name}" horizontal="true" audio="LIChange">{cells}</list>\n'


def desktop_exit(menu, groups):
    source = "screens/front_end/main_menu.xml"
    dest = "screens/front_end/pc_main.xml"
    if groups.count(source) != 1:
        raise ValueError(source)
    buttons = ET.parse(LOCAL / "gui/composite_groups" / source).getroot()
    layer = buttons.find("./DrawLayer/*[@shortName='optionsBtn']/..")
    options = layer.find("./*[@shortName='optionsBtn']")
    entry = deepcopy(options)
    entry.set("shortName", "pcQuitBtn")
    entry.set("position", "284, 514")
    entry.find("./*[@shortName='label']").set("textTag", "PCQUIT")
    layer.insert(list(layer).index(options) + 1, entry)
    put(Path("composite_groups") / dest, ET.tostring(buttons, encoding="unicode"))
    anchor = menu.index("/>", menu.index('<element name="optionsBtn"', menu.index('<menu name="mainMenu"'))) + 2
    menu = menu[:anchor] + '\n    <element name="pcQuitBtn" composite="pcQuitBtn" />' + menu[anchor:]
    return menu, groups.replace(source, dest)


def keyboard_page(menu, xml, pause, folder, prefix):
    """Use the game's Options button, title bar, back action and list navigation."""
    page = "pauseKeysMenu" if pause else "pcKeysMenu"
    parent = "pauseOptsMenu" if pause else "optionsMenu"
    button = "pauseCtrlsBtn" if pause else "controlsBtn"
    title = "pauseCtrlsBG" if pause else "controlsTitle"
    bar = "pauseCtrlBtnBar" if pause else "ctrlControls"
    buttons = ET.parse(LOCAL / "gui" / SCREENS / folder / f"{prefix}options.xml").getroot()
    layer = buttons.find(f"./DrawLayer/*[@shortName='{button}']/..")
    base = layer.find(f"./*[@shortName='{button}']")
    entry = deepcopy(base)
    entry.set("shortName", "pcKeysBtn")
    entry.set("position", "284, 393" if pause else "284, 467")
    label = entry.find("./*[@textTag]")
    label.set("textTag", "PCKEYS")
    label.set("fontHeight", "22")
    base.find("./*[@textTag]").set("textTag", "PCPAD")
    if not pause:
        layer.find("./*[@shortName='creditsBtn']").set("position", "284, 513")
    layer.insert(list(layer).index(base) + 1, entry)
    put(SCREENS / folder / "pc_options.xml", ET.tostring(buttons, encoding="unicode"))

    bg = ET.fromstring(xml).find(f"./DrawLayer/*[@shortName='{title}']")
    bg.set("shortName", "pcKeysTitle")
    # Leave room for all six rows below the circular title decoration.
    if pause:
        bg.find("./*[@shortName='candyCane']").set("position", "0, -279")
        bg.find("./*[@shortName='title']").set("position", "290, 113")
    else:
        bg.find("./*[@shortName='mainbar']").set("position", "0, -279")
    bg.find(".//*[@shortName='title']").set("textTag", "PCKEYSTITLE")
    xml = xml.replace('textTag="IG_OPTIONS_CONTROLS_TITLE"', 'textTag="PCPAD"').replace(
        'textTag="FE_OPTIONS_CONTROLS_TITLE"', 'textTag="PCPAD"')
    anchor = xml.rindex("</DrawLayer>")
    xml = xml[:anchor] + ET.tostring(bg, encoding="unicode") + xml[anchor:]
    anchor = menu.index("/>", menu.index(f'<element name="{button}"')) + 2
    menu = menu[:anchor] + f'\n    <element name="pcKeysBtn" composite="pcKeysBtn" onSelect="{page}" />' + menu[anchor:]
    start = ' start="clearStack"' if pause else ""
    sub = f'<menu name="{page}" parent="{parent}" allowedToBackOut="true"{start}>\n'
    sub += '<audio><event name="SelectionChange" value="MouseOver"/><event name="Close" value="Back"/></audio>\n'
    for name in (["pcKeysTitle", bar] if pause else ["mainMenuVideo", "pcKeysTitle", bar]):
        sub += f'<element name="{name}" composite="{name}" highlightable="false" />\n'
    anchor = menu.index("</menu>", menu.index(f'<menu name="{parent}"')) + len("</menu>")
    return menu[:anchor] + "\n" + sub + "</menu>\n" + menu[anchor:], xml, page


def slider(widget, section, first, last, *, pause=False):
    # The 175-unit track is the same client area used for dragging in
    # menu_mouse.cpp. The game moves the thumb for all input devices.
    def part(name, position, size, tint):
        # Keep the track and thumb on the same texture as the controls.
        if section == "pcControls":
            texture = "hud.effects" if pause else "frontend.main_menu"
            return ET.SubElement(widget, "AgcComposite", shortName=name, texture=texture,
                                 textureRegion="61, 558, 2, 2" if name == "sliderTrack" else "160, 990, 6, 12",
                                 position=position, origin="-0.5, -0.5", size=size, tintColour=tint, drawDepth="-20")
        return ET.SubElement(widget, "AgcComposite", shortName=name, texture="kitparts",
                             textureSize="512, 256", textureRegion="15, 15, 1, 1",
                             position=position, origin="-0.5, -0.5", size=size,
                             tintColour=tint, drawDepth="-20")
    part("sliderTrack", "27, 64", "175, 2", "36, 123, 214, 255")
    thumb = part("sliderThumb", "25, 62", "5, 5", "255, 185, 25, 255")
    clip = ET.SubElement(thumb, "AnimationClip", type="mutable", sectionID=section, entryID=widget.get("shortName"))
    ET.SubElement(clip, "Keyframe", time=str(first), position="25, 62")
    ET.SubElement(clip, "Keyframe", time=str(last), position="200, 62")


def platform_config():
    # Scenery and skinned meshes share both render queues. Allow one visible
    # entry per registered instance and keep TU1's 716800 / 2048 byte ratio.
    capacity = 5120

    def prop(name, value):
        record = b"\0\0\0\2property\0name\0" + name + b"\0value\0" + str(value).encode("ascii") + b"\0"
        return struct.pack(">H", len(record)) + record + b"\0\4\5\0\0\0"

    data = (ASSETS / "disc/data_x360/config_platform.dat").read_bytes()
    rendering = b"configset\0name\0Rendering\0"
    vram = prop(b"VRAMAllocation", 160432128)
    if data.count(rendering + vram) != 1 or b"VisibleInstanceCapacity\0" in data or b"ParameterPoolCapacity\0" in data:
        raise ValueError("Unexpected Rendering properties in config_platform.dat")
    queues = prop(b"VisibleInstanceCapacity", capacity) + prop(b"ParameterPoolCapacity", capacity * 350)
    return data.replace(rendering + vram, rendering + queues + vram)


def lobby_legends(groups, disc, tu):
    # The original two legends crossfade at the same coordinates. Give each
    # action a stable hit area (see MultiplayerButton), retaining the native
    # locale strings, controller glyphs and player/party visibility clips.
    for name in ("party", "private", "coop_public", "dm_public", "tdm_public"):
        path = f"screens/front_end/multiplayer/mp_{name}_lobby.xml"
        dest = path.replace("/mp_", "/pc_")
        root = disc if name in ("dm_public", "tdm_public") else tu
        xml = ET.parse(root / "composite_groups" / path)
        first = xml.find(".//*[@shortName='MP_Ctrl_Lgnd_01']")
        second = xml.find(".//*[@shortName='MP_Ctrl_Lgnd_02']")
        if groups.count(path) != 1 or first is None or second is None:
            raise ValueError(f"Unexpected multiplayer legend in {path}")
        # French uses the first row's copy. Put all locales on the second.
        labels = first.find("./*[@shortName='MP_Lgnd_ENG']")
        labels.remove(labels.find("./*[@shortName='MP_Lgnd_L3_ENG']"))
        ends = {"Y": 545, "X": 765, "A": 965, "B": 1135, "L3": 440, "R3": 740, "L1": 1170}
        for group, y in ((first, 658), (second, 693)):
            group.remove(group.find("AnimationClip[@type='active']"))
            for item in group.iter("CompositeText"):
                item.remove(item.find("AnimationClip[@entryID='locale']"))
                item.set("position", f"{ends[item.attrib['shortName']]}, {y}")
        # Roster legends also move when Mute or Kick becomes unavailable.
        # Keep visibility and the off-canvas locale selectors, remove only
        # the positioning clips and crossfade between player actions and tabs.
        roster, = (c for c in xml.iter("AgcComposite") if c.get("shortName", "").lower().endswith("_lgnd_alt"))
        for node in roster.iter("AgcComposite"):
            for clip in node.findall("AnimationClip"):
                heights = [int(k.get("position").split(",")[1]) for k in clip if k.get("position")]
                if clip.get("type") == "active" or (heights and max(heights) < 720):
                    node.remove(clip)
        # Reserve the full German unmute label before the Kick region.
        ends.update(X=665, Y=445)
        for item in roster.iter("CompositeText"):
            key = item.attrib["shortName"]
            item.set("position", "1170, 693" if key == "R1" else f"{ends[key]}, 658")
        put(Path("composite_groups") / dest, ET.tostring(xml.getroot(), encoding="unicode"))
        groups = groups.replace(path, dest)
    return groups


def low_health(data):
    # DeathVin follows missing health. Keep the first half of the curve intact.
    # TU1 divides alpha by 255 as a float, with a peak of 295 on disc.
    hud = ET.fromstring(data)
    border = hud.find("./DrawLayer/AgcComposite[@shortName='DeathVin']")
    if border is None:
        raise ValueError("Missing Bodycount low-health border")
    clip = border.find("./AnimationClip[@type='mutable'][@sectionID='player0'][@entryID='DeathVin']")
    if clip is None or [key.get("time") for key in clip] != ["0.1", "0.3", "0.5", "0.8", "1.0"]:
        raise ValueError("Unexpected Bodycount low-health animation")
    clip[3].attrib.update(scale="1.04, 1.04", alpha="285")
    clip[4].set("alpha", "350")

    # Keep health on the parent. Fit just the four corners to the gameplay viewport.
    corners = border.findall("./AgcComposite[@texture='hud.blood_effects']")
    if len(corners) != 4:
        raise ValueError("Unexpected Bodycount low-health artwork")
    fit = ET.SubElement(border, "AgcComposite", shortName="pcBloodFit")
    aspect = ET.SubElement(fit, "AnimationClip", type="mutable", sectionID="pcVideo", entryID="pcBloodFit")
    for time, scale in (("0", "1, 5"), ("4", "1, 1"), ("8", "5, 1")):
        ET.SubElement(aspect, "Keyframe", time=time, scale=scale)
    for corner in corners:
        # Skip the clear notch in the last three rows and keep the mirrored
        # join one texel inside the atlas region to avoid filter bleed.
        x, y, width, height = map(int, corner.attrib["textureRegion"].split(","))
        if (x, width) not in ((0, 540), (540, -540)) or (y, height) not in ((2, 268), (270, -268)):
            raise ValueError("Unexpected Bodycount blood texture bounds")
        x, width = (0, 539) if width > 0 else (539, -539)
        y, height = (2, 265) if height > 0 else (267, -265)
        corner.set("textureRegion", f"{x}, {y}, {width}, {height}")
        border.remove(corner)
        fit.append(corner)
    return ET.tostring(hud)


def combat_console(data):
    screen = ET.fromstring(data)

    def sprite(name):
        node = screen.find(f".//AgcComposite[@shortName='{name}']")
        if node is None or node.get("texture") != "hud.med_top_down_03":
            raise ValueError(f"Unexpected Bodycount tablet sprite {name}")
        return node

    # The glove crosses two tiles. Keep each vertical join half a texel
    # inside its artwork so filtering cannot pick up the transparent gutter.
    sprite("left_border").set("textureRegion", "2, 170, 287.5, 720")
    sprite("top_border").set("textureRegion", "2.5, 2, 791, 133")
    sprite("right_border").set("textureRegion", "298.5, 146, 115.5, 596")
    sprite("bottom_border").set("textureRegion", "130.5, 2, 791, 52")

    # The blue reflection was cut off at U=628. Spread just the texture's
    # final fade across the fingertip, keeping both pieces on the same pulse.
    glow = sprite("handGlow")
    texture = glow.attrib.pop("texture")
    origin = glow.attrib.pop("origin")
    del glow.attrib["textureRegion"], glow.attrib["size"]
    for name, x, width, u, span in (("hand", 0, 242, 464, 162), ("tip", 242, 16, 626, 5)):
        ET.SubElement(glow, "AgcComposite", shortName=name, position=f"{x}, 0",
                      size=f"{width}, 540", origin=origin, texture=texture,
                      textureRegion=f"{u}, 492, {span}, 358")
    return ET.tostring(screen, encoding="utf-8")


def main():
    put("config_platform.dat", platform_config(), OUT.parent / "platform")

    # The expanded PC menus and HUD share a heap with the objective ring.
    # Include the ultrawide lists and the first mission's animated HUD.
    # Changing the reserve also moves LEVEL (see BodycountSavedAmmo).
    name = "memory_map_update.dat"
    memory = (ASSETS / "disc/data/system" / name).read_bytes()
    gui = b"heap\0name\0GUI\0size\0"
    original = gui + b"4006076\0"
    if memory.count(original) != 1:
        raise ValueError("Unexpected GUI heap entry in " + name)
    put(name, memory.replace(original, gui + b"5054652\0"), OUT.parent / "system")

    disc = LOCAL / "gui"
    tu = LOCAL / "tu/gui"
    groups = (disc / "gui_composite_groups.xml").read_text()
    groups = lobby_legends(groups, disc, tu)
    groups = groups.replace("hud/hud_osb.xml", "hud/pc_osb.xml")
    bars = ET.parse(tu / "composite_groups/templates/buttons.xml")
    for pause in (False, True):
        folder = "in_game" if pause else "front_end"
        prefix = "pause_" if pause else ""
        path = Path("menus") / folder / f"{folder}_menus.xml"
        menu = ((tu if pause else disc) / path).read_text()
        if not pause:
            menu, groups = desktop_exit(menu, groups)
        video = (tu / SCREENS / folder / f"{prefix}options_video.xml").read_text()
        row_name = "pauseBrightnessList" if pause else "brightnessList"
        begin = video.index(f'<CompositeMenuElement shortName="{row_name}"')
        end = video.index("</CompositeMenuElement>", video.index("lensFlares", begin))
        template = ET.fromstring(video[begin:end+len("</CompositeMenuElement>")])
        origin = 255 if pause else 329
        for kind, screen, rows, positions in [
            # Keep all four columns below the rotating title emblem.
            ("video", "pauseVideoMenu" if pause else "videoMenu", VIDEO,
             [(x, 310 + 66*i) for x in (137, 410, 683, 956) for i in range(4)][1:]),
            ("audio", "pauseAudioMenu" if pause else "audioMenu", AUDIO,
             [(732, origin), (732, origin+66)]),
            # Six rows between the scrolling header and the Back prompts.
            ("controls", "pauseCtrlsMenu" if pause else "controlsMenu", CONTROLS,
             [(x, 214 + 66*i) for x in (137, 410, 683, 956) for i in range(6)])
        ]:
            source = f"screens/{folder}/{prefix}options_{kind}.xml"
            dest = f"screens/{folder}/pc_{kind}.xml"
            if groups.count(source) != 1:
                raise ValueError(source)
            groups = groups.replace(source, dest)
            xml = (tu / "composite_groups" / source).read_text()
            if kind == "controls":
                menu, xml, screen = keyboard_page(menu, xml, pause, folder, prefix)
                groups = groups.replace(f"screens/{folder}/{prefix}options.xml", f"screens/{folder}/pc_options.xml")
            if kind == "audio":
                # The original list controls the game's mix upstream of XAudio2.
                xml = xml.replace('textTag="FE_OPTIONS_AUDIO_SURROUND"', 'textTag="PCMIX"')
            if kind == "video":
                # Center the original 300x27 brightness ramp in the empty
                # header stripe, above the scrolling stats and all lists.
                xml = xml.replace('size="376, 120"', 'size="376, 30"')
                if pause:
                    xml = xml.replace('position="0, -170"', 'position="0, -220"')
                    xml = xml.replace('position="885, 318"', 'position="818, 156"')
                else:
                    xml = xml.replace('position="0, -96"', 'position="0, -220"')
                    xml = xml.replace('position="864, 430"', 'position="818, 156"').replace('position="-864, -480"', 'position="-818, -206"')
                brightness = "pauseBrightnessList" if pause else "brightnessList"
                xml = xml.replace(f'shortName="{brightness}" position="284, {255 if pause else 384}"',
                                  f'shortName="{brightness}" position="137, 310"')
            widgets, lists = [], []
            for (name, label, choices), (x, y) in zip(rows, positions, strict=True):
                model = deepcopy(template)
                model.set("shortName", name)
                model.set("position", f"{x}, {y}")
                caption = model.find("./*[@shortName='label']")
                caption.set("textTag", name.upper())
                value = model.find("./*[@shortName='listItemWrapper']")
                tags = choices if name in BINDINGS else [f"{name.upper()}_{i}" for i in range(len(choices))]
                value.set("textTag", tags[0])
                if name in BINDINGS:
                    value.set("fontHeight", "23")
                if name in BINDINGS or len(choices) == 1:
                    # Only cycling lists need arrows.
                    bar = model.find("./*[@shortName='selectListBar']")
                    source_bar = bars.find(f".//*[@shortName='{bar.attrib.pop('template')}']")
                    bar.extend(deepcopy(part) for part in source_bar
                               if not part.get("shortName", "").startswith("arrowBar"))
                if kind in ("controls", "audio", "video"):
                    for frame in caption.findall("./AnimationClip[@type='unhighlighted']/Keyframe"):
                        frame.set("tintColour", "97, 169, 255, 255")
                    for frame in value.findall("./AnimationClip[@type='unhighlighted']/Keyframe"):
                        frame.set("tintColour", "125, 200, 255, 255")
                if kind in ("controls", "video"):
                    # Keep both text draws together on dense pages. Switching
                    # between font and button textures can drop an entire page.
                    blue = model.find("./*[@shortName='blueButton']")
                    model.remove(blue)
                    model.insert(list(model).index(value), blue)
                if name == "pcFov":
                    slider(model, "pcVideo", 60, 120)
                elif name == "pcReticle":
                    slider(model, "pcControls", 50, 150, pause=pause)
                widgets.append(ET.tostring(model, encoding="unicode"))
                lists.append(native_list(name, tags))
            anchor = xml.rindex("</DrawLayer>")
            xml = xml[:anchor] + "\n".join(widgets) + xml[anchor:]
            anchor = menu.index("</menu>", menu.index(f'<menu name="{screen}"'))
            menu = menu[:anchor] + "".join(lists) + menu[anchor:]
            put(Path("composite_groups") / dest, xml)
        put(path.with_name("pc_menus.xml") if pause else path, menu)
    put("gui_composite_groups.xml", groups)
    hud = Path("composite_groups/hud/hud_lower_right.xml")
    put(hud, timing_label((disc / hud).read_bytes()))
    hits = Path("composite_groups/hud/hud_hit_indicators.xml")
    put(hits, low_health((disc / hits).read_bytes()))
    tablet = SCREENS / "in_game/combat_console/combat_console.xml"
    put(tablet, combat_console((disc / tablet).read_bytes()))
    put("composite_groups/hud/hud_prompts.xml", reload_hud())
    put("composite_groups/hud/pc_osb.xml", osb_hud())
    for name, data in reticles():
        put(name, data)
    for lang in START:
        file = Path(LANGUAGE) / f"language_{lang}.lng"
        put(file, language((disc / file).read_bytes(), lang))


if __name__ == "__main__":
    main()
