#!/usr/bin/env python3
"""Prepare or verify a native Linux Bodycount installation from a player-owned disc and TU1."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("BODYCOUNT_DATA") or HERE.parent)
PAYLOAD = HERE.parent / "support/payload"
sys.path[:0] = [str(HERE), str(PAYLOAD)]


def publish(path, data):
    with TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        staged.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        staged.replace(path)


def prepare_shaders(backend, progress):
    progress(98, "Reading shaders from the verified game files")
    backend.prepare_shader_inputs()
    backend.local(ROOT / "logs/shader-preparation.log")
    progress(99, "Compiling and verifying Vulkan shaders")
    result = subprocess.run([backend.local(PAYLOAD.parents[1] / "Bodycount"), "--prepare-shaders"], cwd=ROOT,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
    if result.returncode:
        raise ValueError(f"Vulkan shader preparation failed ({result.returncode}). See logs/shader-preparation.log.")
    for line in result.stdout.splitlines():
        progress(99, line)


def setup(args, progress):
    if PAYLOAD.resolve() != PAYLOAD or not (PAYLOAD / "setup_backend.py").is_file():
        raise ValueError("Restore support/payload from the Linux archive.")
    import setup_backend as backend
    from build_guest import ensure_guest

    prepare = args.action == "prepare"
    pending = backend.local(backend.PENDING)
    record = backend.local(backend.OVERLAYS)
    with backend.local(ROOT / ".launcher.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Close Bodycount or wait for setup to finish.") from None
        if prepare:
            backend.migrate_installed()
        marker = backend.local(backend.ASSETS / backend.READY)
        try:
            previous = json.loads(marker.read_bytes())
        except (FileNotFoundError, ValueError):
            previous = None
        if not isinstance(previous, dict):
            previous = {}
        if prepare:
            marker.unlink(missing_ok=True)
        elif not previous or pending.exists():
            raise ValueError("Choose Prepare game before checking this installation.")

        # A freshly extracted release may have new overlay tools. Recreate their
        # output privately and only replace files matching the last local record.
        try:
            generated = backend.prepare_assets(args, progress, upgrading=prepare)
        except backend.WrongInput:
            # Media selection failed before publishing anything. Keep a working install usable.
            if prepare and previous:
                publish(marker, previous)
            raise
        if generated is not None:
            publish(record, generated)
        else:
            if not record.is_file():
                raise ValueError("Missing PC menu record. Choose Prepare game.")
            hashes = json.loads(record.read_bytes())
            for name in backend.GUI:
                file = backend.local(backend.ASSETS / "pc/gui" / name)
                if not isinstance(hashes, dict) or backend.digest(file) != hashes.get("gui/" + name):
                    raise ValueError(f"PC menu changed. Preserve your edits and choose Prepare game. {name}")

        identity = ensure_guest(ROOT, backend.ASSETS, previous, prepare, progress)
        cache = backend.local(ROOT / "cache/shaders_spirv.bin")
        if prepare:
            prepare_shaders(backend, progress)
        if not cache.is_file() or cache.stat().st_size <= 8:
            raise ValueError("Missing Vulkan shader cache. Check write access and choose Prepare game.")
        if prepare:
            progress(99, "Finalizing Bodycount")
            publish(marker, identity)
            pending.unlink(missing_ok=True)
        progress(100, "Bodycount TU1 ready")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", dest="action", action="store_const", const="prepare")
    action.add_argument("--check", dest="action", action="store_const", const="verify")
    parser.add_argument("--game", type=lambda path: Path(path).expanduser() if path else None)
    parser.add_argument("--update", type=lambda path: Path(path).expanduser() if path else None)
    parser.add_argument("--cancel-file", type=Path)
    args = parser.parse_args()
    managed = os.environ.get("RECOMPLAUNCHER") == "1"
    last = None

    def progress(percent, message):
        nonlocal last
        if percent < 100 and args.cancel_file and args.cancel_file.exists():
            raise InterruptedError
        if last != (percent, message):
            prefix = f"progress {percent / 100:g}" if managed else f"PROGRESS {percent}"
            print(f"{prefix} {message}", flush=True)
            last = percent, message

    try:
        progress(0, "Checking installation")
        setup(args, progress)
    except (InterruptedError, KeyboardInterrupt):
        print("Cancelled.", file=sys.stderr)
        return 2
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, BadZipFile, ImportError) as error:
        if managed and hasattr(error, "field"):
            print(f"wrong-input {error.field} {error}", flush=True)
        else:
            print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
