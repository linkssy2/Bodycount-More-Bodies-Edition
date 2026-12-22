"""Find the player's verified title loop without installing or changing the game."""
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import setup_backend as setup

TITLE = "data/gui/video/press_start.bik"


def movie(root, source=None):
    """Prefer the installed movie. For an ISO, cache only the one checked extent."""
    try:
        assets = root / "assets"
        installed = assets / "installed/disc" / TITLE
        if not installed.is_file():
            installed = assets / "disc" / TITLE
        if installed.is_file():
            path = installed
        else:
            source = Path(source) if source else setup.default_source(True)
            if not source.exists():
                return None
            path = source / TITLE if source.is_dir() else None

        size, expected = setup.manifest()["disc"][TITLE]
        if path is not None:
            setup.checked(path, (size, expected))
            return path

        with source.open("rb") as image:
            total = source.stat().st_size
            entries = setup.dvd.inventory(image, total)["entries"]
            entry = next((row for row in entries if row["path"] == TITLE and not row["directory"]), None)
            if not entry or entry["size"] != size:
                return None
            data = setup.dvd.read_at(image, total, entry["offset"], size)
        if setup.digest(data) != expected:
            return None
        cache = setup.local(root / "cache" / "launcher")
        cache.mkdir(parents=True, exist_ok=True)
        path = setup.local(cache / "press_start.bik")
        if path.is_file() and path.stat().st_size == size and setup.digest(path) == expected:
            return path
        with NamedTemporaryFile(dir=cache, delete=False) as out:
            temporary = Path(out.name)
            try:
                out.write(data)
                out.close()
                temporary.replace(path)
            finally:
                out.close()
                temporary.unlink(missing_ok=True)
        return path
    except (OSError, ValueError, KeyError, RuntimeError):
        # An unavailable or incomplete disc must never block access to setup.
        return None


if __name__ == "__main__":
    path = movie(setup.ROOT, sys.argv[1] if len(sys.argv) == 2 else None)
    if path:
        print(path)
