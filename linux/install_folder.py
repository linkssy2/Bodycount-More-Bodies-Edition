"""Persistent writable game data for standalone and manager AppImage launches."""
import json
import mmap
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
NAME = "Bodycount-More-Bodies-Edition"
MARK = ".bodycount-install-id"


def xdg(key, fallback):
    base = Path(os.getenv(key, ""))
    return (base if base.is_absolute() else Path.home() / fallback) / NAME


def preference():
    return xdg("XDG_CONFIG_HOME", ".config") / "install-folder.json"


def default():
    return xdg("XDG_DATA_HOME", ".local/share")


def destination(folder):
    if not folder.is_absolute() or folder.is_symlink() or not folder.is_dir():
        raise ValueError("Choose an existing folder on a mounted drive.")
    folder = folder.resolve(strict=True)
    if folder.name == NAME or any((folder / f).is_file() for f in
            (MARK, "assets/installed/disc/default.xex", "assets/disc/default.xex", "Bodycount.sh")):
        return folder
    return folder / NAME


def selected():
    explicit = os.getenv("RECOMPLAUNCHER_DATA") or os.getenv("BODYCOUNT_DATA")
    if explicit:
        return Path(explicit)
    if os.getenv("RECOMPLAUNCHER") == "1":
        return default()
    try:
        record = json.loads(preference().read_text("utf-8"))
    except FileNotFoundError:
        return default()
    if not isinstance(record, dict) or not record.get("id") or not isinstance(record.get("path"), str):
        raise ValueError("Choose your install folder again.")
    path = Path(record["path"])
    marker = path / MARK
    if (not path.is_absolute() or path.resolve() != path or marker.is_symlink() or
            not marker.is_file() or marker.read_text("ascii") != record["id"]):
        raise ValueError(f"Reconnect your Bodycount drive or choose an install folder. Unavailable: {path}")
    return path


def probe(path):
    if not path.is_absolute() or path.parent == path or path.is_symlink():
        raise ValueError("Choose an absolute, writable game folder.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = path.resolve(strict=True)
    if os.statvfs(path).f_flag & os.ST_NOEXEC:
        raise ValueError("This drive blocks executable game code. Choose another drive.")
    sys.path.insert(0, str(HERE.parent / "support/payload/tools"))
    from extract_xdvdfs import publish_noreplace
    with tempfile.TemporaryDirectory(dir=path) as tmp:
        source = Path(tmp) / "write"
        source.write_bytes(b"Bodycount")
        target = source.with_name("read")
        publish_noreplace(source, target)
        with target.open("rb") as f, mmap.mmap(f.fileno(), 0, flags=mmap.MAP_PRIVATE,
                                              prot=mmap.PROT_READ | mmap.PROT_EXEC):
            pass
    return path


def remember(choice):
    path = probe(choice or default())
    config = preference()
    if choice is None:
        config.unlink(missing_ok=True)
        return
    marker = path / MARK
    if marker.is_symlink():
        raise ValueError("Install marker cannot be a symbolic link.")
    if not marker.exists():
        with marker.open("x", encoding="ascii") as f:
            f.write(secrets.token_hex(16))
    token = marker.read_text("ascii")
    if len(token) != 32 or not all(c in "abcdef0123456789" for c in token):
        raise ValueError("Invalid install marker. Choose another folder.")
    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=config.parent) as tmp:
        pending = Path(tmp) / config.name
        pending.write_text(json.dumps({"path": str(path), "id": token}) + "\n", encoding="utf-8")
        pending.replace(config)


def choose(Gtk, parent, current):
    dialog = Gtk.FileChooserDialog(title="Bodycount install folder", transient_for=parent,
                                   action=Gtk.FileChooserAction.SELECT_FOLDER)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use default", 11,
                       "Choose", Gtk.ResponseType.ACCEPT)
    if current and current.is_dir():
        dialog.set_current_folder(str(current))
    try:
        response = dialog.run()
        if response == 11:
            choice = None
        elif response == Gtk.ResponseType.ACCEPT and dialog.get_filename():
            choice = destination(Path(dialog.get_filename()))
        else:
            return False
    finally:
        dialog.destroy()
    target = choice or default()
    parent_dir = target
    while not parent_dir.exists() and parent_dir.parent != parent_dir:
        parent_dir = parent_dir.parent
    free = shutil.disk_usage(parent_dir).free / 2**30
    question = Gtk.MessageDialog(transient_for=parent, modal=True, buttons=Gtk.ButtonsType.OK_CANCEL,
                                 text="Use this Bodycount install folder?")
    question.format_secondary_text(f"{target}\n{free:.1f} GiB available. Allow 9 GiB for a new install.\n"
                                   "Existing files stay in their current location. The launcher will restart.")
    try:
        if question.run() != Gtk.ResponseType.OK:
            return False
    finally:
        question.destroy()
    remember(choice)
    return True


def main():
    args = sys.argv[1:]
    action = args[0] if args else ""
    if action in ("prepare", "launch"):
        os.environ["RECOMPLAUNCHER"] = "1"
        args[0] = "--prepare" if action == "prepare" else "--play"
    fixed = bool(os.getenv("RECOMPLAUNCHER_DATA") or os.getenv("BODYCOUNT_DATA")
                 or os.getenv("RECOMPLAUNCHER") == "1")
    if os.getenv("RECOMPLAUNCHER_DATA"):
        os.environ["RECOMPLAUNCHER"] = "1"
    while True:
        try:
            root = probe(selected())
            break
        except (OSError, ValueError) as error:
            if fixed or args:
                raise
            try:
                import gi
                gi.require_version("Gtk", "3.0")
                from gi.repository import Gtk
            except ImportError:
                raise error
            if not Gtk.init_check()[0]:
                raise error
            alert = Gtk.MessageDialog(text="Bodycount install folder unavailable")
            alert.format_secondary_text(str(error))
            alert.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Reconnect", Gtk.ResponseType.APPLY,
                              "Install folder", Gtk.ResponseType.ACCEPT)
            response = alert.run()
            alert.destroy()
            if response == Gtk.ResponseType.APPLY:
                continue
            if response != Gtk.ResponseType.ACCEPT or not choose(Gtk, None, None):
                return 1
    for name in ("assets", "support"):
        folder = root / name
        if folder.is_symlink():
            raise ValueError(f"Refusing a redirected folder: {folder}")
        folder.mkdir(exist_ok=True)
    os.environ["BODYCOUNT_DATA"] = str(root)
    os.environ["BODYCOUNT_LOCATION_PICKER"] = "0" if fixed else "1"
    os.execv(sys.executable, [sys.executable, "-I", "-B", str(HERE / "frontend.py"), *args])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
