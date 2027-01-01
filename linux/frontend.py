#!/usr/bin/env python3
"""Launch the native Vulkan port or prepare Bodycount and Title Update 1."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import ctypes
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import threading
import time

TITLE = "Bodycount: More Bodies Edition"
HERE = Path(__file__).resolve().parent
BUNDLE = HERE.parent
ROOT = Path(os.getenv("BODYCOUNT_DATA") or BUNDLE)
SETUP = [sys.executable, "-I", "-B", str(HERE / "setup.py")]
PREFS = ROOT / "launcher.json"
INSTALLED = ROOT / "assets/installed"
MARKER = INSTALLED / ".bodycount-ready-v1.json"
HOST = BUNDLE / "Bodycount"
MODULE = ROOT / "Bodycount.so"
LANGUAGES = {0: "Auto", 1: "English", 4: "Français", 3: "Deutsch", 5: "Español", 6: "Italiano"}


def read_json(path):
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def ready():
    if MARKER.resolve() != MARKER:
        return None
    record = read_json(MARKER)
    if (record.get("format") != 1 or record.get("title") != "434D0839"
            or record.get("image_sha1") != "21ca201478b7f1bc7701ce59c2d5b299fca2545c"
            or (ROOT / "support/.prepare-required").exists()):
        return None
    for path in (HOST, MODULE, INSTALLED / "disc/default.xex", INSTALLED / "update/default.xex",
                 INSTALLED / "pc/gui/menus/in_game/pc_menus.xml",
                 INSTALLED / "pc/gui/composite_groups/hud/hud_hit_indicators.xml",
                 INSTALLED / "pc/gui/composite_groups/screens/in_game/combat_console/combat_console.xml"):
        if not path.is_file() or path.resolve() != path:
            return None
    return record


def existing_files():
    # A legacy or interrupted installation can be prepared without its ISO and TU1 package.
    return all(any((base / kind / "default.xex").is_file() for base in (INSTALLED, INSTALLED.parent))
               for kind in ("disc", "update"))


def source_stamp(manual=()):
    # Watch files as they finish copying, including changes inside a disc folder.
    assets = ROOT / "assets"
    paths = set(manual)
    if assets.is_dir():
        paths.update(p for p in assets.iterdir()
                     if p.name.lower() not in ("installed", "disc", "update", "pc", MARKER.name))
    entries = []
    for path in paths:
        if path.is_symlink():
            continue
        if path.is_dir():
            path = path / "default.xex"
        if path.is_file():
            stat = path.stat()
            entries.append((path, stat.st_ino, stat.st_size, stat.st_mtime_ns))
    return tuple(sorted(entries))


@contextmanager
def launcher_lock():
    with os.fdopen(os.open(ROOT / ".launcher.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Bodycount or setup is already running.") from None
        yield lock


def language_setting():
    path = ROOT / "settings.toml"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("settings.toml must be a regular file.")
    try:
        data = path.read_bytes().decode("utf-8-sig")
    except FileNotFoundError:
        data = ""
    # The game writes flat TOML. Limit edits to the top level and preserve comments and line endings.
    root = re.split(r"(?m)^[ \t]*\[", data, maxsplit=1)[0]
    matches = list(re.finditer(r"""(?m)^[ \t]*(?:language|'language'|"language")[ \t]*=[ \t]*([^#\r\n]*)""", root))
    if len(matches) > 1 or (matches and not re.fullmatch(r"[+-]?[0-9]+[ \t]*", matches[0][1])):
        raise ValueError("Check the language entry in settings.toml.")
    match = matches[0] if matches else None
    return data, match, int(match[1]) if match else 0


def save_language(value):
    if value not in LANGUAGES:
        raise ValueError("Unsupported game language.")
    with launcher_lock():
        data, match, _ = language_setting()
        if match:
            start = match.start(1)
            data = data[:start] + str(value) + data[start + len(match[1].rstrip()):]
        else:
            newline = "\r\n" if "\r\n" in data else "\n"
            data = f"language = {value}" + newline + data
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            tmp = Path(directory) / "settings.toml"
            tmp.write_text(data, encoding="utf-8")
            tmp.replace(ROOT / tmp.name)


def launch():
    # Hold the same lock as setup for the game's lifetime, even if the GUI exits.
    with launcher_lock() as lock:
        record = ready()
        if not record:
            if existing_files():
                raise ValueError("Select Prepare game in the launcher to refresh this installation.")
            raise ValueError("Prepare the game first using --prepare --game PATH --update PATH.")
        for key, path in (("host", HOST), ("module", MODULE)):
            digest = hashlib.sha256()
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
            if digest.hexdigest() != record.get(key):
                raise ValueError(f"{path.name} changed. Run Prepare game again.")
        env = os.environ.copy()
        if read_json(PREFS).get("skip_intro") is True:
            env["BODYCOUNT_SKIP_INTRO"] = "1"
        else:
            env.pop("BODYCOUNT_SKIP_INTRO", None)
        return subprocess.Popen([HOST], cwd=ROOT, env=env, pass_fds=(lock.fileno(),))


def backdrop():
    # Render the launcher artwork once. GTK animates a crop of this texture.
    rng = random.Random(371)
    svg = ['''<svg xmlns="http://www.w3.org/2000/svg" width="960" height="312">
        <defs><radialGradient id="flash" r="63%">
        <stop stop-color="#fff"/><stop offset=".49" stop-color="#dffcff"/>
        <stop offset=".64" stop-color="#5fc6dc"/><stop offset=".83" stop-color="#0a3a52"/>
        <stop offset="1" stop-color="#02101e"/></radialGradient></defs>
        <rect width="960" height="312" fill="url(#flash)"/>''']
    for i in range(400):
        a, r = rng.random() * math.tau, rng.uniform(.94, 2.15)
        x, y = math.cos(a), math.sin(a)
        u, v = 480 + r * 385 * x, 156 + r * 77 * y
        length, width = rng.uniform(35, 235), rng.uniform(2, 19) * (r - .6)
        color = rng.choice(("#001423", "#083345", "#052131", "#467f91", "#041724"))
        if i >= 355:
            length, width, color = length * .2, 3, "#ffbc39"
        svg.append(f'<path fill="{color}" d="M{u:.1f} {v:.1f} l{-y*width:.1f} {x*width:.1f}'
                   f' {x*length:.1f} {y*length*.42:.1f} Z"/>')
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(("".join(svg) + "</svg>").encode("ascii"))
    loader.close()
    return loader.get_pixbuf()


class TitleMovie:
    """Probe local media and read one silent frame at a time off the GTK thread."""
    def __init__(self):
        payload = BUNDLE / "support/payload"
        sys.path.insert(0, str(payload if payload.is_dir() else BUNDLE / "launcher"))
        self.decoder = BUNDLE / "lib/title-ffmpeg"
        if not payload.is_dir() and not self.decoder.exists():
            self.decoder = "ffmpeg"
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.probe = self.source = self.path = self.process = self.read = self.frame = None

    def search(self, source=None):
        def locate():
            from title_art import movie
            return movie(ROOT, source)

        if self.probe:
            if self.source == source and not self.probe.done():
                return
            self.probe.cancel()
        self.source = source
        self.probe = self.pool.submit(locate)

    def stop(self):
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process.stdout.close()
        self.path = self.process = self.read = self.frame = None

    def close(self):
        self.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def tick(self, active, moving):
        try:
            if self.probe and self.probe.done():
                probe, self.probe = self.probe, None
                path = probe.result()
                if path != self.path:
                    self.stop()
                    self.path = path
            # Pausing reads stops the decoder at its pipe, retaining the displayed frame.
            if not active or not self.path or (self.frame and not moving):
                return self.frame
            if not self.process:
                self.process = subprocess.Popen(
                    [self.decoder, "-loglevel", "error", "-nostdin", "-stream_loop", "-1", "-i", self.path,
                     "-an", "-vf", "scale=880:495,crop=880:264:0:116", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            size = 880 * 264 * 3
            if self.read and self.read.done():
                data = self.read.result()
                if len(data) != size:
                    self.stop()
                    return None
                self.frame = GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8, 880, 264, 880 * 3)
                self.read = None
            if self.read is None and (moving or self.frame is None):
                self.read = self.pool.submit(self.process.stdout.read, size)
        except (ImportError, OSError, RuntimeError, ValueError, GLib.Error):
            self.stop()
        return self.frame


def gamepad(window, pages, navigate, restore_cursor):
    """Use FAudio's bundled SDL2 for controllers only. GTK owns the window."""
    controllers = 0x2000  # SDL_INIT_GAMECONTROLLER
    try:
        sdl = ctypes.CDLL(str(BUNDLE / "lib/libSDL2-2.0.so.0"))
        sdl.SDL_GameControllerOpen.restype = ctypes.c_void_p
        sdl.SDL_GameControllerGetButton.restype = ctypes.c_uint8
        sdl.SDL_GameControllerGetAxis.restype = ctypes.c_int16
        if sdl.SDL_InitSubSystem(controllers) != 0:
            return
    except (OSError, AttributeError):
        return
    sdl.SDL_GameControllerEventState(0)
    sdl.SDL_JoystickEventState(0)
    # SDL_CONTROLLER_BUTTON_A, B, DPAD_UP, DOWN, LEFT, RIGHT
    actions = ((0, Gdk.KEY_Return), (1, Gdk.KEY_Escape))
    directions = ((11, Gdk.KEY_Up), (12, Gdk.KEY_Down), (13, Gdk.KEY_Left), (14, Gdk.KEY_Right))
    pad, timer, previous = None, 0, None

    def read(buttons):
        return next((key for button, key in buttons if sdl.SDL_GameControllerGetButton(pad, button)), 0)

    def release():
        nonlocal pad
        if pad:
            sdl.SDL_GameControllerClose(pad)
            pad = None
            restore_cursor()

    def poll():
        nonlocal pad, timer, previous
        sdl.SDL_GameControllerUpdate()
        if pad and not sdl.SDL_GameControllerGetAttached(pad):
            release()
        if not pad:
            previous = None
            for index in range(sdl.SDL_NumJoysticks()):
                if sdl.SDL_IsGameController(index):
                    pad = ctypes.c_void_p(sdl.SDL_GameControllerOpen(index))
                    if pad:
                        break
        timer = GLib.timeout_add(25 if pad else 500, poll)
        if pad:
            action, direction = read(actions), read(directions)
            if not direction:
                x, y = (sdl.SDL_GameControllerGetAxis(pad, axis) for axis in (0, 1))
                if max(abs(x), abs(y)) > (10000 if previous and previous[1] else 18000):
                    if abs(y) >= abs(x):
                        direction = Gdk.KEY_Down if y > 0 else Gdk.KEY_Up
                    else:
                        direction = Gdk.KEY_Right if x > 0 else Gdk.KEY_Left
            # A/B work while steering. Releasing them must not repeat the held direction.
            old = previous
            previous = action, direction
            if old and action and not old[0]:
                navigate(action, True)
            elif old and not action and direction and not old[1]:
                navigate(direction, True)
        return False

    def stop(*_):
        nonlocal timer
        if timer:
            GLib.source_remove(timer)
            timer = 0
        release()

    def sync(*_):
        stop()
        if window.has_toplevel_focus() and pages.is_sensitive():
            poll()

    window.connect("notify::has-toplevel-focus", sync)
    pages.connect("notify::sensitive", sync)
    window.connect("destroy", stop)
    window.connect("destroy", lambda *_: sdl.SDL_QuitSubSystem(controllers))
    sync()


CSS = b"""
window.bodycount, #body { background: #031324; }
.bodycount label { color: #e5f6ff; font: 15px Sans; }
#scene { background: radial-gradient(ellipse at center, #efffff, #69cbe5 52%, #021125); }
#wordmark { color: #03142a; font: italic 900 76px 'DejaVu Sans',sans-serif; letter-spacing: -3px; }
#edition { color: #ffca38; background: #051933; border: 1px solid #55efff; padding: 7px 24px;
           font: bold 15px Sans; letter-spacing: 4px; }
#heading { color: #79e3ff; font: bold 23px Sans; }
#hint { color: #bad6e7; font-size: 14px; }
#preference { background: #0a2848; border: 1px solid #18446d; padding: 11px 16px; }
#footer { background: #071e37; border-top: 1px solid #25648b; padding: 10px 22px; }
.bodycount button, #body.keys button { background: linear-gradient(#103d78, #07244f); color: #e4f6ff; border-color: #337bbc; }
.bodycount button { border-style: solid; border-width: 1px;
         border-radius: 3px; padding: 8px 17px; text-shadow: none; box-shadow: none; }
.bodycount button label { color: inherit; font-weight: bold; }
#home button { border-radius: 3px 26px 26px 3px; padding: 12px 27px; }
#home button label { font: bold 18px Sans; }
button#primary, .bodycount button:hover, #body.keys button:focus { background: linear-gradient(#ffcf40, #ffa40e);
         color: #472000; border-color: #ffe294; }
.bodycount button:focus, .bodycount checkbutton:focus { outline: 2px solid #a2f2ff; outline-offset: 3px; }
.bodycount button:disabled { opacity: .45; }
.bodycount progressbar text { color: #c2f3ff; }
.bodycount progressbar trough { background: #092545; min-height: 6px; }
.bodycount progressbar progress { background: #31ddff; min-height: 6px; }
"""


def show(window):
    style = Gtk.CssProvider()
    style.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(window.get_screen(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    window.get_style_context().add_class("bodycount")
    window.set_title(TITLE)
    window.set_resizable(False)
    if (HERE / "Bodycount.png").is_file():
        try:
            window.set_icon_from_file(str(HERE / "Bodycount.png"))
        except GLib.Error:
            pass

    def box(vertical=False, space=10):
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=space)

    pointer = window.get_display().get_default_seat().get_pointer()
    position = pointer.get_position()[1:] if pointer else None
    blank = Gdk.Cursor.new_for_display(window.get_display(), Gdk.CursorType.BLANK_CURSOR)
    hidden = False

    def controller_cursor(hide=False):
        nonlocal hidden
        if hidden != hide and window.get_window():
            window.get_window().set_cursor(blank if hide else None)
            hidden = hide

    def point(widget, event):
        nonlocal position
        # GTK may send a crossing or motion event under a stationary pointer.
        location = event.x_root, event.y_root
        if location == position and event.type not in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.SCROLL):
            return
        position = location
        controller_cursor()
        layout.get_style_context().remove_class("keys")
        window.set_focus_visible(False)
        if isinstance(widget, Gtk.Button) and widget != window.get_focus():
            widget.grab_focus()

    def follow_pointer(widget):
        widget.add_events(Gdk.EventMask.POINTER_MOTION_MASK)
        widget.connect("enter-notify-event", point)
        widget.connect("motion-notify-event", point)
        widget.connect("button-press-event", point)

    def button(title, callback, primary=False):
        widget = Gtk.Button(label=title)
        follow_pointer(widget)
        if primary:
            widget.set_name("primary")
        widget.connect("clicked", lambda _: callback())
        return widget

    def label(text, name):
        widget = Gtk.Label(label=text)
        widget.set_name(name)
        return widget

    layout = box(True, 0)
    layout.set_name("body")
    window.add(layout)
    pages = Gtk.Stack()
    pages.set_size_request(880, 414)
    layout.add(pages)
    footer = box()
    footer.set_name("footer")
    status = Gtk.Label(xalign=0)
    status.set_max_width_chars(85)
    status.set_ellipsize(Pango.EllipsizeMode.END)
    footer.pack_start(status, True, True, 0)
    layout.add(footer)
    prefs = read_json(PREFS)
    movie = TitleMovie()
    selected = {}
    detected = {}
    checking = False
    monitor = None
    checked_stamp = None
    job = None
    cancel = None
    closing = False

    def message(text):
        status.set_text(text)
        status.set_tooltip_text(text)

    def source(kind):
        return selected.get(kind) or (detected[kind][0] if kind in detected else None)

    def verified():
        return all(kind in detected and detected[kind][0] for kind in sources)

    def refresh():
        prepared = bool(ready())
        existing = existing_files()
        play.set_label("PLAY" if prepared else "PREPARE" if existing else "INSTALL")
        if pages.get_visible_child_name() != "files":
            if prepared:
                message("Ready to play    /    Vulkan")
            elif existing:
                message("Select Prepare to update your existing game files.")
            else:
                message("Select Install to verify the game and Title Update 1.")
            return
        note.set_text("Setup keeps the installed game in assets/installed and builds Vulkan shaders locally."
                      if existing else "Place the disc and update in assets for automatic verification. "
                      "Setup builds Vulkan shaders locally.")
        prepare.set_label("Prepare game" if existing else "Install")
        prepare.set_visible(not checking and (existing or verified()))
        verify.set_visible(prepared)
        if existing:
            headline.set_text("GAME FILES")
            message("Verify your installation or prepare the game again." if prepared else
                    "Prepare the installed game files to continue.")
        elif checking:
            headline.set_text("VERIFYING GAME AND TITLE UPDATE 1")
            message("Checking the Bodycount disc and Title Update 1…")
        elif verified():
            headline.set_text("READY TO INSTALL")
            message("Game and Title Update 1 verified. Select Install to continue.")
        else:
            headline.set_text("GAME FILES")
            message("    /    ".join(text for _, text in detected.values()))

    def stop_scan():
        nonlocal monitor, checking
        if monitor:
            monitor.set()
            monitor = None
        checking = False

    def switch(name):
        stop_scan()
        pages.set_visible_child_name(name)
        if name == "home":
            refresh()
            play.grab_focus()
        elif name == "settings":
            try:
                _, _, value = language_setting()
                show_language(value)
            except (OSError, ValueError) as error:
                language.set_label("Unavailable")
                message(f"Could not read game language. {error}")
        elif name == "files":
            verify_sources()

    def finish(code, error):
        nonlocal job, cancel
        if cancel:
            cancel.cleanup()
            cancel = None
        job = None
        pages.set_sensitive(True)
        stop.hide()
        if closing:
            window.destroy()
            return
        window.deiconify()
        refresh()
        if error:
            message(error)
        elif code:
            message(f"Bodycount exited with code {code}.")
        elif pages.get_visible_child_name() == "files":
            progress.set_fraction(1)
            detected.clear()
            selected.clear()
            movie.search()
            switch("home")
            message("Ready to play. The game files passed verification.")

    def start():
        nonlocal job
        if not ready():
            switch("files")
            return
        try:
            job = launch()
        except (OSError, ValueError) as error:
            message(str(error))
            return
        pages.set_sensitive(False)
        message("Playing Bodycount")
        if prefs.get("minimize", True):
            window.iconify()

        def watch():
            code = job.poll()
            if code is None:
                return True
            finish(code, None)
            return False
        GLib.timeout_add(450, watch)

    home = box(True, 0)
    pages.add_named(home, "home")
    scene = Gtk.Overlay()
    scene.set_name("scene")
    background = Gtk.Image()
    background.set_size_request(880, 264)
    scene.add(background)
    home.add(scene)
    title = box(True, 0)
    title.set_halign(Gtk.Align.CENTER)
    title.set_valign(Gtk.Align.CENTER)
    wordmark = label("BODYCOUNT", "wordmark")
    title.add(wordmark)
    edition = label("MORE BODIES EDITION", "edition")
    edition.set_halign(Gtk.Align.CENTER)
    title.add(edition)
    scene.add_overlay(title)
    actions = box(False, 15)
    actions.set_name("home")
    actions.set_halign(Gtk.Align.CENTER)
    play = button("PLAY", start, True)
    actions.add(play)
    actions.add(button("GAME FILES", lambda: switch("files")))
    actions.add(button("SETTINGS", lambda: switch("settings")))
    home.pack_start(actions, True, True, 0)
    actions.set_valign(Gtk.Align.CENTER)

    def panel(name, heading):
        group = box(True, 14)
        group.set_border_width(27)
        header = box()
        heading_label = label(heading, "heading")
        header.add(heading_label)
        header.pack_end(button("Back", lambda: switch("home")), False, False, 0)
        group.add(header)
        pages.add_named(group, name)
        return group, heading_label

    settings, _ = panel("settings", "LAUNCHER SETTINGS")
    def show_download(result):
        text, _, page = result.rpartition(" manually from ")
        dialog = Gtk.MessageDialog(transient_for=window, modal=True, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CLOSE, text="Manual update")
        dialog.format_secondary_text(text + ". Back up saves and settings before replacing the package.")
        dialog.get_content_area().add(Gtk.LinkButton.new_with_label(page, "Open release page"))
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def check_updates():
        updates.set_sensitive(False)
        message("Checking GitHub and GitLab…")

        def finished(result):
            if closing:
                return
            updates.set_sensitive(True)
            message(result)
            if " manually from https://" in result:
                show_download(result)

        def worker():
            try:
                result = subprocess.run([sys.executable, "-I", "-B", str(checker)], cwd=ROOT,
                                        capture_output=True, encoding="utf-8", timeout=50)
                text = result.stdout.strip() if result.returncode == 0 else ""
            except (OSError, subprocess.TimeoutExpired):
                text = ""
            GLib.idle_add(finished, text or "Check unavailable. Try again.")

        threading.Thread(target=worker, daemon=True).start()

    checker = BUNDLE / "support/payload/check_updates.py"
    if not checker.is_file():
        checker = BUNDLE / "launcher/check_updates.py"
    if os.environ.get("RECOMPLAUNCHER") != "1" and checker.is_file():
        updates = button("Check for updates", check_updates)
        settings.get_children()[0].pack_end(updates, False, False, 0)

    def changed(toggle, key):
        prefs[key] = toggle.get_active()
        try:
            with tempfile.TemporaryDirectory(dir=ROOT) as directory:
                path = Path(directory) / PREFS.name
                path.write_text(json.dumps(prefs), encoding="utf-8")
                path.replace(PREFS)
        except OSError as error:
            message(f"Could not save launcher settings. {error}")
        paint(True)

    for key, caption, hint in (
        ("reduce_motion", "Reduce motion", "Keep the launcher artwork still."),
        ("minimize", "Minimize on play", "Bring the launcher back when you exit Bodycount."),
        ("skip_intro", "Skip intro", "Skip the opening logo and Press Start. Story cutscenes still play."),
    ):
        toggle = Gtk.CheckButton(label=caption)
        follow_pointer(toggle)
        toggle.set_active(prefs.get(key, key == "minimize") is True)
        toggle.connect("toggled", changed, key)
        row = box(True, 4)
        row.set_name("preference")
        row.add(toggle)
        info = label(hint, "hint")
        info.set_xalign(0)
        info.set_margin_start(24)
        row.add(info)
        settings.add(row)

    current = 0

    def show_language(value):
        nonlocal current
        current = value if value in LANGUAGES else 1
        language.set_label(LANGUAGES[current])
        language.get_accessible().set_name(f"Game language, {LANGUAGES[current]}")

    def step_language(direction):
        language.grab_focus()
        codes = list(LANGUAGES)
        value = codes[(codes.index(current) + direction) % len(codes)]
        try:
            save_language(value)
        except (OSError, ValueError) as error:
            message(f"Could not save game language. {error}")
            return
        show_language(value)
        message("Game language saved. It applies the next time you start Bodycount.")

    row = box()
    row.set_name("preference")
    description = box(True, 4)
    description.set_halign(Gtk.Align.START)
    for text, style_name in (("Game language", "language"),
                             ("Auto uses your system language when available, otherwise English.", "hint")):
        line = label(text, style_name)
        line.set_xalign(0)
        description.add(line)
    row.pack_start(description, True, True, 0)
    previous_language = button("‹", lambda: step_language(-1))
    next_language = button("›", lambda: step_language(1))
    previous_language.set_can_focus(False)
    next_language.set_can_focus(False)
    previous_language.get_accessible().set_name("Previous game language")
    next_language.get_accessible().set_name("Next game language")
    language = button("Auto", lambda: step_language(1))
    language.set_size_request(136, -1)
    row.add(previous_language)
    row.add(language)
    row.add(next_language)
    settings.add(row)

    files, headline = panel("files", "GAME FILES")
    if os.getenv("BODYCOUNT_LOCATION_PICKER") == "1":
        def pick_install():
            try:
                sys.path.insert(0, str(HERE))
                from install_folder import choose
                if choose(Gtk, window, ROOT):
                    stop_scan()
                    movie.close()
                    env = os.environ.copy()
                    env.pop("BODYCOUNT_DATA", None)
                    os.execve(sys.executable, [sys.executable, "-I", "-B", str(HERE / "install_folder.py")], env)
            except (ValueError, OSError) as error:
                message(str(error))

        row = box()
        directory = Gtk.Label(label=str(ROOT), xalign=0)
        directory.set_tooltip_text(str(ROOT))
        directory.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        row.pack_start(directory, True, True, 0)
        row.add(button("Install folder", pick_install))
        files.add(row)
    sources = {}
    hints = {"game": "Bodycount ISO or extracted disc folder", "update": "Title Update 1 ZIP or raw update"}

    def show_sources():
        for kind, widget in sources.items():
            path = source(kind)
            hint = detected[kind][1] if kind in detected else hints[kind]
            if path:
                hint = f"{hint}    /    {path.name}"
            widget.set_text(hint)
            widget.set_tooltip_text(str(path) if path else hint)
        if not checking or source("game"):
            movie.search(source("game"))
        refresh()

    def choose_sources():
        selected.clear()
        verify_sources()

    def scanned(done, result, stamp=None):
        nonlocal checking, checked_stamp
        if done is not monitor or job:
            return
        checking = result is None
        checked_stamp = stamp
        detected.clear()
        detected.update(result or {})
        progress.set_fraction(1 if verified() else 0)
        show_sources()
        if verified():
            prepare.grab_focus()

    def scan_progress(done, percent, text):
        if done is monitor and checking:
            progress.set_fraction(percent / 100)
            message(text)

    def watch_sources(done, choices):
        # Verification can read the entire ISO. Keep it off the GTK event loop
        # and never display results for files that changed during the scan.
        last = None

        def report(percent, text):
            nonlocal last
            if done.is_set():
                raise InterruptedError
            if last != (percent, text):
                last = percent, text
                GLib.idle_add(scan_progress, done, percent, text)

        previous = None
        while not done.is_set():
            if job:
                done.wait(1)
                continue
            try:
                stamp = source_stamp(choices.values())
                if stamp != previous:
                    if previous is not None:
                        GLib.idle_add(scanned, done, None)
                    previous = None
                    from setup_backend import detect_sources
                    result = detect_sources(choices.get("game"), choices.get("update"), report)
                    if not done.is_set() and stamp == source_stamp(choices.values()):
                        previous = stamp
                        GLib.idle_add(scanned, done, result, stamp)
            except (ImportError, OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(scanned, done, {"game": (None, str(error)), "update": (None, "Choose an update")})
            done.wait(1)

    def verify_sources():
        nonlocal monitor
        stop_scan()
        if existing_files():
            scanned(None, {"game": (None, "Installed Bodycount disc"), "update": (None, "Installed Title Update 1")})
            prepare.grab_focus()
            return
        monitor = threading.Event()
        scanned(monitor, None)
        threading.Thread(target=watch_sources, args=(monitor, selected.copy()), daemon=True).start()

    def pick(kind, directory=False):
        action = Gtk.FileChooserAction.SELECT_FOLDER if directory else Gtk.FileChooserAction.OPEN
        chooser = Gtk.FileChooserNative.new("Choose game files", window, action, "Choose", "Cancel")
        try:
            if chooser.run() == Gtk.ResponseType.ACCEPT and chooser.get_filename():
                selected[kind] = Path(chooser.get_filename())
                verify_sources()
        finally:
            chooser.destroy()

    for key in ("game", "update"):
        row = box()
        sources[key] = Gtk.Label(xalign=0)
        sources[key].set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        row.pack_start(sources[key], True, True, 0)
        if key == "game":
            row.add(button("Choose ISO", lambda: pick("game")))
            row.add(button("Choose folder", lambda: pick("game", True)))
        else:
            row.add(button("Choose update", lambda: pick("update")))
        files.add(row)
    note = label("", "hint")
    note.set_xalign(0)
    files.add(note)
    progress = Gtk.ProgressBar()
    progress.set_show_text(True)
    files.add(progress)

    def setup(check):
        nonlocal job, cancel
        if job or checking:
            return
        try:
            if not existing_files() and (not verified() or source_stamp(selected.values()) != checked_stamp):
                verify_sources()
                return
            cancel = tempfile.TemporaryDirectory()
            args = [*SETUP, "--check" if check else "--prepare", "--cancel-file", cancel.name + "/cancel"]
            if not check:
                for name in sources:
                    value = source(name)
                    if value:
                        args.extend(("--" + name, value))
            job = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   encoding="utf-8", errors="replace", env=dict(os.environ, RECOMPLAUNCHER="0"))
        except OSError as error:
            finish(1, str(error))
            return
        pages.set_sensitive(False)
        headline.set_text("VERIFYING INSTALLATION" if check else "PREPARING GAME")
        prepare.hide()
        verify.hide()
        progress.set_fraction(0)
        stop.show()
        stop.set_sensitive(True)

        def collect(process):
            error = None
            with process.stdout:
                for text in process.stdout:
                    tag, _, data = text.strip().partition(" ")
                    number, _, detail = data.partition(" ")
                    if tag == "PROGRESS" and number.isdecimal():
                        GLib.idle_add(progress.set_fraction, min(int(number), 100) / 100)
                        GLib.idle_add(message, detail)
                    elif text.strip():
                        error = text.strip()
            code = process.wait()
            GLib.idle_add(finish, code, (error or "Setup failed.") if code else None)
        threading.Thread(target=collect, args=(job,), daemon=True).start()

    def stop_setup():
        try:
            (Path(cancel.name) / "cancel").touch()
            stop.set_sensitive(False)
            message("Cancelling after the current step…")
        except OSError as error:
            message(str(error))

    stop = button("Cancel", stop_setup)
    footer.add(stop)
    controls = box()
    controls.add(button("Reset sources", choose_sources))
    prepare = button("Install", lambda: setup(False), True)
    verify = button("Verify files", lambda: setup(True))
    controls.pack_end(prepare, False, False, 0)
    controls.pack_end(verify, False, False, 0)
    files.add(controls)

    def close(*_):
        nonlocal closing
        if cancel:
            stop_setup()
            closing = not stop.get_sensitive()
            return True
        return False

    last = None
    held = set()
    confirm = (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space)

    def navigate(key, pad=False):
        nonlocal last
        if key in confirm:
            key = Gdk.KEY_Return
        if key not in (Gdk.KEY_Return, Gdk.KEY_Escape, Gdk.KEY_Left, Gdk.KEY_Up, Gdk.KEY_Right, Gdk.KEY_Down):
            return False
        if pad:
            controller_cursor(True)
        # Steam Input may emit a keyboard binding for the same physical press.
        now = time.monotonic()
        if last and last[:2] == (key, not pad) and now - last[2] < .12:
            return True
        last = key, pad, now
        layout.get_style_context().add_class("keys")
        window.set_focus_visible(True)
        focus = window.get_focus()
        if key == Gdk.KEY_Escape:
            switch("home")
        elif key == Gdk.KEY_Return:
            if isinstance(focus, Gtk.Button) and focus.is_sensitive() and focus.get_mapped():
                focus.clicked()
        elif focus == language and key in (Gdk.KEY_Left, Gdk.KEY_Right):
            step_language(-1 if key == Gdk.KEY_Left else 1)
        else:
            backward = key in (Gdk.KEY_Left, Gdk.KEY_Up)
            way = Gtk.DirectionType.TAB_BACKWARD if backward else Gtk.DirectionType.TAB_FORWARD
            if not pages.child_focus(way):
                window.set_focus(None)
                pages.child_focus(way)
        return True

    def key_press(_, event):
        if job or event.state & Gtk.accelerator_get_default_mod_mask():
            return False
        if event.keyval in confirm:
            if event.keyval in held:
                return True
            held.add(event.keyval)
        return navigate(event.keyval)

    try:
        art = backdrop()
    except GLib.Error:
        art = None

    shown = None

    def paint(force=False):
        nonlocal shown
        active = not job and window.get_mapped() and window.is_active() and pages.get_visible_child_name() == "home"
        moving = not prefs.get("reduce_motion") and Gtk.Settings.get_default().get_property("gtk-enable-animations")
        frame = movie.tick(active, moving)
        if frame is shown and not force and (frame or not active or not moving):
            return True
        if (frame is None) != (shown is None):
            # The disc's title loop contains its own wordmark.
            wordmark.set_visible(frame is None)
            title.set_valign(Gtk.Align.END if frame else Gtk.Align.CENTER)
            title.set_margin_bottom(40 if frame else 0)
        shown = frame
        if frame:
            background.set_from_pixbuf(frame)
        elif art:
            t = time.monotonic() * .65
            x = 40 + int(38 * math.sin(t)) if moving else 40
            y = 24 + int(21 * math.cos(t * 1.3)) if moving else 24
            background.set_from_pixbuf(art.new_subpixbuf(x, y, 880, 264))
        else:
            background.clear()
        return True

    def focus(*_):
        if window.is_active() and not job and not checking:
            movie.search(source("game"))

    window.connect("delete-event", close)
    window.connect("destroy", lambda *_: Gtk.main_quit())
    window.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
    follow_pointer(window)
    window.connect("scroll-event", point)
    window.connect("key-press-event", key_press)
    window.connect("key-release-event", lambda _, event: held.discard(event.keyval))
    window.connect("focus-out-event", lambda *_: held.clear())
    window.connect("notify::is-active", focus)
    paint(True)
    window.show_all()
    stop.hide()
    switch("home")
    gamepad(window, pages, navigate, controller_cursor)
    movie.search()
    timer = GLib.timeout_add(40, paint)
    try:
        Gtk.main()
    finally:
        stop_scan()
        GLib.source_remove(timer)
        movie.close()
    return 0


def main():
    global Gtk, GLib, Pango, Gdk, GdkPixbuf
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--play", action="store_true", help="Start the game directly")
    action.add_argument("--prepare", action="store_true", help="Prepare your disc and Title Update 1")
    action.add_argument("--check", action="store_true", help="Verify a prepared installation")
    parser.add_argument("--game", help="ISO or extracted disc folder")
    parser.add_argument("--update", help="TU1 ZIP or raw package")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("Python 3.10 or newer is required.")
    if args.game or args.update:
        if not args.prepare:
            parser.error("Use --game and --update with --prepare.")
    if args.prepare or args.check:
        return subprocess.call([*SETUP, *sys.argv[1:]])
    if not args.play:
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk, GLib, Pango, Gdk, GdkPixbuf
        except (ImportError, ValueError):
            pass
        else:
            if Gtk.init_check()[0]:
                return show(Gtk.Window())
    return launch().wait()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
